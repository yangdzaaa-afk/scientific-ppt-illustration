# SPDX-License-Identifier: MIT
"""End-to-end checks for bound, multi-file palette application."""
import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import palette_apply
from semantic_palette import load_palette


def deck(path, color):
    pptx = Presentation()
    for _ in range(2):
        slide = pptx.slides.add_slide(pptx.slide_layouts[6])
        for n, name in enumerate(["Cu/1", "Cu/2", "Ag/1"]):
            obj = slide.shapes.add_shape(MSO_SHAPE.OVAL, Mm(10 + n*20), Mm(10), Mm(10), Mm(10))
            obj.name = name
            obj.fill.solid()
            obj.fill.fore_color.rgb = RGBColor.from_string(color)
    pptx.save(path)


def fixture(root):
    deck(root / "a.pptx", "AABBCC")
    deck(root / "b.pptx", "00585B")
    return {
        "entities": [{"id": "Cu", "role": "catalyst"}, {"id": "Ag", "role": "catalyst"}],
        "existing": {"Cu": "#00585B", "Ag": "#FF9900"},
        "documents": {
            name: {"source": name, "palette_bindings": [{
                "entity": "Cu", "select": {"prefix": "Cu/"}, "except": {"names": ["Cu/2"]},
                "expected": 2,
            }]} for name in ("a.pptx", "b.pptx")
        },
    }


def run(root, request, name="bundle"):
    config = root / "job.json"
    config.write_text(json.dumps(request), encoding="utf-8")
    return palette_apply.apply(config, root / name)


def test_two_decks_keep_exclusions_and_reuse_saved_palette(tmp_path):
    spec = fixture(tmp_path)
    raw = {p.name: p.read_bytes() for p in tmp_path.glob("*.pptx")}
    report = run(tmp_path, spec)
    json.dumps(report)
    assert load_palette(tmp_path / "bundle/palette.json")["colors"] == spec["existing"]
    assert (tmp_path / "bundle/b.pptx").read_bytes() == raw["b.pptx"]
    for name, item in report["documents"].items():
        assert (tmp_path / name).read_bytes() == raw[name]
        assert item["source_sha256"] == sha256(raw[name]).hexdigest()
        assert item["sha256"] == sha256((tmp_path / "bundle" / name).read_bytes()).hexdigest()
        assert item["matched"] == 2
        assert item["changed"] == (2 if name == "a.pptx" else 0)
    for page in Presentation(tmp_path / "bundle/a.pptx").slides:
        assert [str(obj.fill.fore_color.rgb) for obj in page.shapes] == ["00585B", "AABBCC", "AABBCC"]
    again = run(tmp_path, {"semantic_palette": "bundle/palette.json",
                           "documents": spec["documents"]}, "next")
    assert again["documents"]["a.pptx"]["changed"] == 2
    with pytest.raises(FileExistsError):
        run(tmp_path, spec)
    assert (tmp_path / "bundle/b.pptx").read_bytes() == raw["b.pptx"]


@pytest.mark.parametrize("case", ["missing_count", "wrong_count", "duplicate", "entity", "stale",
                                  "path", "collision", "outside", "protected", "duplicate_source",
                                  "missing_exclusion", "missing_named", "duplicate_field"])
def test_bad_second_deck_never_publishes_first(tmp_path, case):
    spec = fixture(tmp_path)
    docs = spec["documents"]
    second = docs["b.pptx"]
    binding = second["palette_bindings"][0]
    if case == "missing_count":
        del binding["expected"]
    elif case == "wrong_count":
        binding["expected"] = 1
    elif case == "duplicate":
        second["palette_bindings"].append(binding)
    elif case == "entity":
        binding["entity"] = "unknown"
    elif case == "stale":
        second["expected_sha256"] = "0" * 64
    elif case == "path":
        docs["../unsafe.pptx"] = docs.pop("b.pptx")
    elif case == "collision":
        docs["A.pptx"] = docs.pop("b.pptx")
    elif case == "outside":
        binding["except"] = {"names": ["Ag/1"]}
        binding["expected"] = 4
    elif case == "missing_exclusion":
        binding["except"]["names"].append("Cu/3")
    elif case == "missing_named":
        binding["select"] = {"names": ["Cu/1", "Cu/2", "Cu/3"]}
    elif case == "duplicate_field":
        binding["fields"] = ["fill_rgb", "fill_rgb"]
    elif case == "protected":
        binding["field"] = "line_rgb"
    elif case == "duplicate_source":
        second["source"] = "a.pptx"
    original = (tmp_path / "a.pptx").read_bytes()
    with pytest.raises(ValueError):
        run(tmp_path, spec)
    assert (tmp_path / "a.pptx").read_bytes() == original
    assert {p.name for p in tmp_path.iterdir()} == {"a.pptx", "b.pptx", "job.json"}


@pytest.mark.parametrize("case", ["source", "candidate", "destination"])
def test_intervening_changes_abort_without_overwriting(tmp_path, case, monkeypatch):
    spec = fixture(tmp_path)
    patch = palette_apply.patch_pptx

    def interfere(source, target, *args, **kwargs):
        patch(source, target, *args, **kwargs)
        if case == "source":
            source.write_bytes(b"external change")
        elif case == "candidate":
            target.write_bytes(source.read_bytes())
        else:
            (tmp_path / "bundle").mkdir()

    monkeypatch.setattr(palette_apply, "patch_pptx", interfere)
    with pytest.raises((ValueError, FileExistsError)):
        run(tmp_path, spec)
    if case == "source":
        assert (tmp_path / "a.pptx").read_bytes() == b"external change"
    if case == "destination":
        assert not list((tmp_path / "bundle").iterdir())
    else:
        assert not (tmp_path / "bundle").exists()
