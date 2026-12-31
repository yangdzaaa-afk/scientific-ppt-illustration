"""Exercise opt-in deck delivery and a paired-column receipt, without Office."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from origin_caption_facts import collect, validate


def test_portable_cli(tmp_path):
    Image.new("RGB", (400, 300), "blue").save(tmp_path / "private.png")
    plan = {"figures": [{"panels": [{"id": "a", "image": "private.png"}]}]}
    source = tmp_path / "plan.json"
    for name in ("ordinary", "with-facts"):
        folder = tmp_path / name
        source.write_text(json.dumps(plan), encoding="utf-8")
        subprocess.run([sys.executable, SCRIPTS / "origin_figures.py", "build", source, folder],
                       check=True, capture_output=True)
        facts = folder / "panel-facts.json"
        if name == "ordinary":
            assert not facts.exists()
            plan["caption_facts"] = {"a": {"sample": "S1", "unit": "V vs RHE", "n": 3, "figure_id": 3}}
        else:
            text = facts.read_text(encoding="utf-8")
            assert "private" not in text and str(tmp_path) not in text
            data = json.loads(text)
            assert data["deck_sha256"] == sha256((folder / "figures.pptx").read_bytes()).hexdigest()
            row, = data["panels"]
            assert row["figure_id"] == "3" and row["page"] == 1 and "figure_id" in row["declared"]
            assert row["sample"] == "S1" and row["unit"] == "V vs RHE" and row["n"] == 3
            assert row["project_reopened"] is None and row["error_type"] is None


def test_column_receipt():
    panel = {"id": "a", "error_pairing": {"pairs": [{"y": 1, "yerr": 2, "role": "SD",
             "unit": "mA cm⁻²", "sheet": "private", "error_header": "private"}]}}
    sheets = [{"panels": [panel]}]
    result = collect(sheets, {}, "hash", {"a"})
    row, = result["panels"]
    assert "figure_id" not in row
    assert row["unit"] == "mA cm⁻²" and row["project_reopened"] is True
    assert row["error_type"] == "SD" and row["n"] is None and "private" not in str(result)
    with pytest.raises(ValueError):
        collect(sheets, {"a": {"error_type": "SEM"}}, "hash", set())
    panel["error_pairing"]["pairs"].append({"y": 3, "yerr": 4, "role": "SEM", "unit": "mA cm⁻²"})
    assert collect(sheets, {}, "hash", set())["panels"][0]["error_type"] is None
    validate({"a": {"unit": "mA/cm²"}}, [panel], False)
    assert "error_pairing" not in panel
    for invalid in ({"figure_id": True}, {"figure_id": "3b"}, {"n": True}, {"sample": "/tmp/private"}, {"error_source": "D:\\secret.xlsx"}):
        with pytest.raises(ValueError):
            validate({"a": invalid}, [panel], False)
