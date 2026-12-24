# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import iteration_preview


def test_iteration_preview_reuses_unchanged_decks(tmp_path, monkeypatch):
    source = tmp_path / "candidate.pptx"
    source.write_bytes(b"pptx-v1")
    config = tmp_path / "decks.json"
    config.write_text(json.dumps({"decks": [{"source": source.name, "slides": [1]}]}), encoding="utf-8")
    calls = []

    def fake_preview_batch(raw_config, raw_output):
        calls.append((Path(raw_config), Path(raw_output)))
        raw_output.mkdir()
        deck = raw_output / "deck-01"
        deck.mkdir()
        (deck / "page-1.png").write_bytes(b"preview")

    monkeypatch.setattr("figure_panels.preview_batch", fake_preview_batch)
    first = iteration_preview.preview(config, tmp_path / "first", cache_dir=tmp_path / "cache")
    second = iteration_preview.preview(config, tmp_path / "second", cache_dir=tmp_path / "cache")
    assert len(calls) == 1
    assert first["cache_misses"] == 1 and first["cache_hits"] == 0
    assert second["cache_hits"] == 1 and second["cache_misses"] == 0
    assert (tmp_path / "second" / "deck-01" / "page-1.png").read_bytes() == b"preview"


def test_iteration_preview_cache_key_changes_with_source(tmp_path):
    first = tmp_path / "a.pptx"
    second = tmp_path / "b.pptx"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    item_a = {"source": first, "slides": [1], "width_px": 1600, "roundtrip": False}
    item_b = {"source": second, "slides": [1], "width_px": 1600, "roundtrip": False}
    assert iteration_preview._key(item_a) != iteration_preview._key(item_b)


def test_corrupt_partial_duplicate_and_renderer_change(tmp_path, monkeypatch):
    source = tmp_path / "input.pptx"
    source.write_bytes(b"source")
    config = tmp_path / "decks.json"
    config.write_text(json.dumps({"decks": [{"source": source.name, "slides": [1, 3],
                                             "roundtrip": True}] * 2}))
    def render(config, folder):
        assert len(json.loads(config.read_text())["decks"]) == 1
        deck = folder / "deck-01"
        deck.mkdir(parents=True)
        for name in ("page-1.png", "page-3.png", "powerpoint-roundtrip.pptx"):
            (deck / name).write_bytes(b"preview")
    monkeypatch.setattr("figure_panels.preview_batch", render)
    def run(i):
        return iteration_preview.preview(config, tmp_path / str(i))
    first = run(1)
    assert first["rendered_jobs"] == 1
    cache = tmp_path / ".preview-cache" / first["decks"][0]["cache_key"]
    assert run(2)["cache_hits"] == 2
    (cache / "page-3.png").unlink()
    assert run(3)["rendered_jobs"] == 1
    (cache / "page-1.png").write_bytes(b"corrupt")
    assert run(4)["rendered_jobs"] == 1
    (cache / "powerpoint-roundtrip.pptx").unlink()
    assert run(5)["rendered_jobs"] == 1
    monkeypatch.setenv("SPI_PREVIEW_ENV", "fonts-changed")
    assert run(6)["rendered_jobs"] == 1
