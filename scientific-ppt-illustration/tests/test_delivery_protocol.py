# SPDX-License-Identifier: MIT
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from delivery_protocol import DeliveryTransaction


def test_atomic_publish_and_rollback_restore_original_files(tmp_path):
    candidate_a = tmp_path / "a.new"
    candidate_b = tmp_path / "b.new"
    destination_a = tmp_path / "a.txt"
    destination_b = tmp_path / "b.txt"
    candidate_a.write_text("new-a", encoding="utf-8")
    candidate_b.write_text("new-b", encoding="utf-8")
    destination_a.write_text("old-a", encoding="utf-8")
    destination_b.write_text("old-b", encoding="utf-8")
    manifest = tmp_path / "delivery.json"
    tx = DeliveryTransaction.prepare(
        [{"id": "a", "candidate": candidate_a, "destination": destination_a},
         {"id": "b", "candidate": candidate_b, "destination": destination_b}],
        manifest,
    )
    result = tx.publish()
    assert result["status"] == "published"
    assert destination_a.read_text(encoding="utf-8") == "new-a"
    assert destination_b.read_text(encoding="utf-8") == "new-b"
    restored = tx.rollback()
    assert restored["status"] == "rolled_back"
    assert destination_a.read_text(encoding="utf-8") == "old-a"
    assert destination_b.read_text(encoding="utf-8") == "old-b"


def test_atomic_failure_rolls_back_and_reports_each_entry(tmp_path, monkeypatch):
    candidate_a = tmp_path / "a.new"
    candidate_b = tmp_path / "b.new"
    destination_a = tmp_path / "a.txt"
    destination_b = tmp_path / "b.txt"
    candidate_a.write_text("new-a", encoding="utf-8")
    candidate_b.write_text("new-b", encoding="utf-8")
    destination_a.write_text("old-a", encoding="utf-8")
    destination_b.write_text("old-b", encoding="utf-8")
    tx = DeliveryTransaction.prepare(
        [{"id": "a", "candidate": candidate_a, "destination": destination_a},
         {"id": "b", "candidate": candidate_b, "destination": destination_b}],
        tmp_path / "delivery.json",
    )
    original = tx._publish_one
    calls = {"count": 0}

    def fail_second(row, backup_dir):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("simulated host write failure")
        return original(row, backup_dir)

    monkeypatch.setattr(tx, "_publish_one", fail_second)
    result = tx.publish()
    assert result["status"] == "rolled_back"
    assert destination_a.read_text(encoding="utf-8") == "old-a"
    assert destination_b.read_text(encoding="utf-8") == "old-b"
    assert any("simulated host write failure" in item for item in result["errors"])
    assert result["entries"][0]["status"] == "rolled_back"
    assert result["entries"][1]["status"] == "failed"


def test_best_effort_keeps_success_and_reports_failure(tmp_path, monkeypatch):
    candidate_a = tmp_path / "a.new"
    candidate_b = tmp_path / "b.new"
    destination_a = tmp_path / "a.txt"
    destination_b = tmp_path / "b.txt"
    candidate_a.write_text("new-a", encoding="utf-8")
    candidate_b.write_text("new-b", encoding="utf-8")
    tx = DeliveryTransaction.prepare(
        [{"id": "a", "candidate": candidate_a, "destination": destination_a},
         {"id": "b", "candidate": candidate_b, "destination": destination_b}],
        tmp_path / "delivery.json",
        mode="best_effort",
    )
    original = tx._publish_one

    def fail_b(row, backup_dir):
        if row["id"] == "b":
            raise RuntimeError("second file failed")
        return original(row, backup_dir)

    monkeypatch.setattr(tx, "_publish_one", fail_b)
    result = tx.publish()
    assert result["status"] == "failed"
    assert result["entries"][0]["status"] == "published"
    assert result["entries"][1]["status"] == "failed"
    assert destination_a.read_text(encoding="utf-8") == "new-a"
    assert not destination_b.exists()


def test_candidate_change_is_rejected_before_publish(tmp_path):
    candidate = tmp_path / "candidate.txt"
    destination = tmp_path / "destination.txt"
    candidate.write_text("before", encoding="utf-8")
    tx = DeliveryTransaction.prepare(
        [{"id": "one", "candidate": candidate, "destination": destination}],
        tmp_path / "delivery.json",
    )
    candidate.write_text("after", encoding="utf-8")
    result = tx.publish()
    assert result["status"] == "failed"
    assert "candidate changed" in result["errors"][0]
    assert not destination.exists()


def test_recover_reconciles_interrupted_publish(tmp_path):
    candidate = tmp_path / "candidate.txt"
    destination = tmp_path / "destination.txt"
    manifest = tmp_path / "delivery.json"
    candidate.write_text("ready", encoding="utf-8")
    tx = DeliveryTransaction.prepare(
        [{"id": "one", "candidate": candidate, "destination": destination}], manifest
    )
    destination.write_text("ready", encoding="utf-8")
    tx.payload["status"] = "committing"
    tx.entries[0]["status"] = "committing"
    tx.save()
    recovered = DeliveryTransaction.load(manifest, verify=False).recover()
    assert recovered["status"] == "published"
    assert recovered["entries"][0]["status"] == "published"


def test_finalize_cleans_backups_only_after_success(tmp_path):
    candidate = tmp_path / "candidate.txt"
    destination = tmp_path / "destination.txt"
    manifest = tmp_path / "delivery.json"
    candidate.write_text("ready", encoding="utf-8")
    tx = DeliveryTransaction.prepare(
        [{"id": "one", "candidate": candidate, "destination": destination}], manifest
    )
    tx.publish()
    backup_dir = Path(tx.payload["backup_dir"])
    assert backup_dir.is_dir()
    finalized = tx.finalize()
    assert finalized["status"] == "published"
    assert finalized["backup_dir"] is None
    assert not backup_dir.exists()


def test_prepare_does_not_overwrite_existing_manifest(tmp_path):
    candidate = tmp_path / "candidate.txt"
    destination = tmp_path / "destination.txt"
    manifest = tmp_path / "delivery.json"
    candidate.write_text("ready", encoding="utf-8")
    manifest.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        DeliveryTransaction.prepare(
            [{"id": "one", "candidate": candidate, "destination": destination}], manifest
        )
    assert manifest.read_text(encoding="utf-8") == "keep"

