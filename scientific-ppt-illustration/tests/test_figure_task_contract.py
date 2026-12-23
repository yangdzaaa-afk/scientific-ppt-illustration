# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from figure_task_contract import prepare, validate  # noqa: E402


def request(folder, **changes):
    source = folder / "reference.pptx"
    source.write_bytes(b"reference-v1")
    data = {
        "task": "重建催化剂机理 Scheme",
        "delivery_mode": "Hybrid",
        "verification": "scientific",
        "scope": {"include": ["scheme", "catalyst_surface"], "exclude": ["data_audit"]},
        "constraints": ["保留三维材质和深度关系", "避免整页图片", "A4 physical size"],
        "sources": [source.name],
        "outputs": ["out/figure.pptx"],
        "panels": [
            {"id": "surface", "role": "catalyst_surface", "source": "reference.pptx",
             "box_mm": [10, 20, 80, 50], "editability": "Native"},
        ],
        "review": {"required": ["reference_comparison", "print_scale", "semantic_objects", "delivery_boundary"]},
    }
    data.update(changes)
    path = folder / "request.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path, source


def test_prepare_freezes_source_and_scope(tmp_path):
    request_path, source = request(tmp_path)
    contract_path = tmp_path / "contract.json"
    contract = prepare(request_path, contract_path)
    assert contract["schema"] == "scientific-ppt-figure-task-v1"
    assert contract["sources"][0]["sha256"]
    assert contract["scope"]["exclude"] == ["data_audit"]
    assert validate(contract_path)["valid"]


def test_changed_source_invalidates_contract(tmp_path):
    request_path, source = request(tmp_path)
    contract_path = tmp_path / "contract.json"
    prepare(request_path, contract_path)
    source.write_bytes(b"reference-v2")
    result = validate(contract_path)
    assert not result["valid"]
    assert any("source changed" in error for error in result["errors"])


def test_output_and_review_gates_are_checked(tmp_path):
    request_path, _ = request(tmp_path)
    contract_path = tmp_path / "contract.json"
    prepare(request_path, contract_path)
    result = validate(contract_path, require_outputs=True)
    assert not result["valid"]
    assert any("missing output" in error for error in result["errors"])

    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "figure.pptx").write_bytes(b"pptx")
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    contract["review"].update({"status": "pass", "completed": ["reference_comparison"]})
    contract_path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
    result = validate(contract_path, require_outputs=True)
    assert not result["valid"]
    assert any("completed gates" in error for error in result["errors"])


@pytest.mark.parametrize("bad", [
    {"scope": {"include": [], "exclude": []}},
    {"constraints": []},
    {"panels": []},
])
def test_missing_contract_decisions_fail_before_editing(tmp_path, bad):
    request_path, _ = request(tmp_path, **bad)
    with pytest.raises(ValueError):
        prepare(request_path, tmp_path / "contract.json")
