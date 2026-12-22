# SPDX-License-Identifier: MIT
"""Scale verification survives ordinary recropping, group and source changes."""

import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Mm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx, read_inventory
from micrograph_scale import run
from origin_package import digest


@pytest.fixture
def setup(tmp_path):
    image = tmp_path / "tem.png"
    Image.new("RGB", (800, 400), "grey").save(image)
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_picture(str(image), Mm(10), Mm(10), Mm(100), Mm(50)).name = "TEM"
    deck.save(tmp_path / "raw.pptx")
    src = tmp_path / "inset.pptx"
    patch_pptx(
        tmp_path / "raw.pptx",
        src,
        [
            {
                "slide": 1,
                "name": "TEM",
                "inset": {
                    "name": "detail",
                    "roi": [0.25, 0.25, 0.5, 0.5],
                    "box_mm": [120, 10, 100, 50],
                },
            }
        ],
    )
    spec = {
        "image": {"name": "TEM"},
        "slide": 1,
        "id": "a",
        "step": 0.5,
        "unit": "nm",
        "bar": 100,
        "sha256": digest(image.read_bytes()),
    }
    detail = dict(
        spec, image={"name": "detail"}, id="b", overview={"name": "TEM"}, bar=50
    )
    return src, [spec, detail], tmp_path / "result.pptx"


def test_bound_native_scale_and_overview(setup):
    src, specs, out = setup
    before = src.read_bytes()
    scan = run(src)
    assert len(scan["panels"]) == 2 and scan["panels"][1]["roi_px"] == [
        200,
        100,
        400,
        200,
    ]
    applied = run(src, specs, out)
    assert src.read_bytes() == before
    assert [r["expected_mm"] for r in applied["panels"]] == [25, 25]
    assert run(out, specs)["review"] == []
    items = {r["name"]: r for r in read_inventory(out)["slides"][0]["shapes"]}
    assert items["b.frame"]["bounds_emu"] == [Mm(35), Mm(22.5), Mm(50), Mm(25)]
    assert items["a.bar"]["bounds_emu"][2] == Mm(25)
    assert items["b.label"]["text"] == "50 nm"
    assert items["b.bar"]["metadata"]["source_sha256"] == specs[0]["sha256"]
    with ZipFile(src) as old, ZipFile(out) as new:
        assert set(old.namelist()) == set(new.namelist())
        assert [k for k in old.namelist() if old.read(k) != new.read(k)] == [
            "ppt/slides/slide1.xml"
        ]
    with pytest.raises(FileExistsError):
        run(src, specs, out)
    with pytest.raises(ValueError, match="already exists"):
        run(out, specs, out.parent / "duplicate.pptx")


def test_read_only_tampering_review(setup):
    src, specs, out = setup
    run(src, specs, out)
    deck = Presentation(out)
    shapes = {s.name: s for s in deck.slides[0].shapes}
    shapes["b.bar"].width = Mm(22)
    shapes["b.label"].text = "55 nm"
    shapes["detail"].crop_left = 0.1
    shapes["detail"].crop_right = 0.4
    broken = out.parent / "broken.pptx"
    deck.save(broken)
    old = broken.read_bytes()
    findings = run(broken, specs)["review"]
    assert len(findings) == 1
    assert {
        "incorrect_label",
        "incorrect_length",
        "frame_geometry_changed",
        "bar_binding_changed",
    } <= set(findings[0]["issues"])
    assert broken.read_bytes() == old


@pytest.mark.parametrize(
    "key,value",
    [
        ("step", 0),
        ("bar", -1),
        ("bar", 800),
        ("sha256", "stale"),
        ("unit", "px"),
        ("image", {"name": "missing"}),
        ("overview", {"name": "detail"}),
    ],
)
def test_atomic_failure(setup, key, value):
    src, specs, out = setup
    specs[1][key] = value
    with pytest.raises(ValueError):
        run(src, specs, out)
    assert not out.exists()


def test_crop_stretch_and_group_calibration(setup):
    src, specs, out = setup
    deck = Presentation(src)
    slide = deck.slides[0]
    shapes = {s.name: s for s in slide.shapes}
    group = slide.shapes.add_group_shape([shapes["TEM"]])
    group.width = Mm(80)
    group.height = Mm(40)
    group.name = "Overview"
    shapes["detail"].width = Mm(95)
    changed = src.parent / "changed.pptx"
    deck.save(changed)
    assert len(run(changed, specs)["review"]) == 2
    assert any(r["stretched"] for r in run(changed)["panels"])
    result = run(changed, specs[:1], out)
    assert result["panels"][0]["expected_mm"] == pytest.approx(20)
    assert run(out, specs[:1])["review"] == []


def test_existing_visual_micro_group(tmp_path):
    from visual_micro import draw

    image = tmp_path / "panel.png"
    Image.new("RGB", (800, 400), "grey").save(image)
    deck = tmp_path / "raw.pptx"
    draw([{"file": image, "name": "TEM", "step": 0.5, "unit": "nm", "bar": 100}], deck)
    spec = {
        "image": {"name": "TEM", "within": "TEM"},
        "slide": 1,
        "id": "field",
        "step": 0.5,
        "unit": "nm",
        "bar": 100,
        "sha256": digest(image.read_bytes()),
        "existing": {
            "bar": {"within": "TEM", "name": "Calibrated bar"},
            "label": {"within": "TEM", "name": "Calibration"},
        },
    }
    assert run(deck, [spec])["review"] == []
    assert "incorrect_length" in run(deck, [dict(spec, bar=50)])["review"][0]["issues"]


def test_same_source_requires_compatible_pitch(setup):
    src, specs, out = setup
    specs[1].update(unit="µm", bar=0.05)
    with pytest.raises(ValueError, match="Conflicting calibration"):
        run(src, specs, out)
    assert not out.exists()
    specs[1]["step"] = 0.0005
    assert not run(src, specs, out)["review"]
    assert run(out, specs)["panels"][1]["observed_length"] == pytest.approx(0.05)


def test_invisible_bar_detected(setup):
    src, specs, out = setup
    run(src, specs, out)
    ppt = Presentation(out)
    bar = next(shape for shape in ppt.slides[0].shapes if shape.name == "a.bar")
    bar.fill.background()
    revised = out.parent / "invisible.pptx"
    ppt.save(revised)
    assert "invisible_bar" in run(revised, specs)["review"][0]["issues"]
