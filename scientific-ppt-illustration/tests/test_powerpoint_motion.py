# SPDX-License-Identifier: MIT

from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import set_semantic_metadata
import powerpoint_motion as motion
from pptx_primitives import Canvas


def test_timing_is_transplanted_into_original_pptx(tmp_path, monkeypatch):
    canvas = Canvas()
    dot = canvas.ellipse("C", 40, 50, 32, 32, "2E475C")
    group = canvas.group("Molecule", [dot])
    set_semantic_metadata(group, {"id": "co"})
    canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    source, output = tmp_path / "original.pptx", tmp_path / "animated.pptx"
    canvas.save(source)
    stamp = source.read_bytes()

    def author(path, operations):
        assert len(operations) == 1 and operations[0]["shape_id"] == group.shape_id
        row = operations[0]
        with ZipFile(path) as deck:
            data = {n: deck.read(n) for n in deck.namelist()}
        part = "ppt/slides/slide1.xml"
        root = etree.fromstring(data[part])
        timing = etree.SubElement(root, motion.P + "timing")
        effect = etree.SubElement(timing, motion.P + "animMotion", path=row["path"])
        behavior = etree.SubElement(effect, motion.P + "cBhvr")
        etree.SubElement(behavior, motion.P + "cTn", dur="2000")
        target = etree.SubElement(behavior, motion.P + "tgtEl")
        etree.SubElement(target, motion.P + "spTgt", spid=str(group.shape_id))
        data[part] = etree.tostring(root)
        data["unrelated"] = b"Host-local change to discard"
        with ZipFile(path, "w") as deck:
            for n, value in data.items():
                deck.writestr(n, value)

    monkeypatch.setattr(motion, "_author", author)
    op = {
        "slide": 1,
        "semantic_id": "co",
        "points_mm": [[0, 0], [20, -15], [50, 0]],
        "seconds": 2,
    }
    result = motion.apply(source, [op], output)
    assert "L" in result["motions"][0]["path"]
    assert source.read_bytes() == stamp
    with ZipFile(source) as a, ZipFile(output) as b:
        assert a.namelist() == b.namelist()
        assert [p for p in a.namelist() if a.read(p) != b.read(p)] == result[
            "changed_parts"
        ]
    assert not list(tmp_path.glob(".motion-*"))


def test_motion_refuses_bad_offsets_and_nested_targets_before_office(tmp_path):
    canvas = Canvas()
    shape = canvas.ellipse("Nested", 50, 50, 30, 30, "D38D40")
    canvas.group("Whole molecule", [shape])
    source, out = tmp_path / "source.pptx", tmp_path / "unused.pptx"
    canvas.save(source)
    with pytest.raises(ValueError, match="top-level"):
        motion.apply(
            source, [{"slide": 1, "name": "Nested", "points_mm": [[0, 0], [5, 5]]}], out
        )
    with pytest.raises(ValueError, match="Start"):
        motion.apply(
            source,
            [{"slide": 1, "name": "Whole molecule", "points_mm": [[1, 0], [5, 5]]}],
            out,
        )
    assert not out.exists()


@pytest.mark.parametrize("selector", [
    {"text_equals": "Motion label"},
    {"text_contains": "Motion"},
    {"role": "moving_component"},
])
def test_motion_supports_semantic_text_and_role_selectors(tmp_path, selector):
    canvas = Canvas()
    label = canvas.text("Label", "Motion label", 10, 10, 60, 12)
    set_semantic_metadata(label, {"role": "moving_component"})
    source = tmp_path / "source.pptx"
    canvas.save(source)
    package = motion._load(source)
    rows = {index: list(motion._shapes(root)) for index, _, root in package[-1]}
    operation = {"slide": 1, **selector, "points_mm": [[0, 0], [10, 5]]}
    result = motion._operations([operation], rows, 180, 100)
    assert result[0]["name"] == "Label"
