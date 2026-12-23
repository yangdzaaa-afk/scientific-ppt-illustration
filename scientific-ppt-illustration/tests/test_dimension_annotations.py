# SPDX-License-Identifier: MIT

import json
import sys
from pathlib import Path

import pytest
from pptx import Presentation

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from dimension_annotations import build  # noqa: E402


def test_builds_native_horizontal_and_vertical_dimensions(tmp_path):
    config = tmp_path / "dimensions.json"
    config.write_text(json.dumps({
        "page": [600, 400],
        "dimensions": [
            {"id": "width", "axis": "x", "start": [80, 120], "end": [340, 120], "offset": 30, "label": "2.0 mm"},
            {"id": "height", "axis": "y", "start": [420, 80], "end": [420, 300], "offset": 35, "label": "5 mm", "text_rotation": 270},
        ],
    }), encoding="utf-8")
    output = tmp_path / "dimensions.pptx"
    result = build(config, output)
    assert result["dimensions"] == 2
    assert result["objects_per_dimension"] == 6
    assert result["timing_ms"]["total"] >= 0
    deck = Presentation(output)
    assert len(deck.slides) == 1
    names = [shape.name for shape in deck.slides[0].shapes]
    assert "width / dimension line" in names
    assert "width / label" in names
    assert "height / arrow 2" in names


def test_reversed_endpoints_keep_arrows_pointing_into_dimension(tmp_path):
    def arrow_xml(start, end):
        config = tmp_path / f"{start}.json"
        config.write_text(json.dumps({"page": [600, 400], "dimensions": [{
            "id": "width", "axis": "x", "start": [start, 120], "end": [end, 120],
            "offset": 30, "label": "2 mm",
        }]}), encoding="utf-8")
        output = tmp_path / f"{start}.pptx"
        build(config, output)
        shape = next(item for item in Presentation(output).slides[0].shapes if item.name == "width / arrow 1")
        return shape._element.xml

    forward, reverse = arrow_xml(80, 340), arrow_xml(340, 80)
    assert '<a:moveTo>\n            <a:pt x="0" y="3500"/>' in forward
    assert forward.split('<a:pathLst>', 1)[1].split('</a:pathLst>', 1)[0] == reverse.split('<a:pathLst>', 1)[1].split('</a:pathLst>', 1)[0]


@pytest.mark.parametrize("row", [
    {"id": "x", "axis": "x", "start": [80, 380], "end": [340, 380], "offset": 30, "label": "2 mm"},
    {"id": "y", "axis": "y", "start": [580, 80], "end": [580, 300], "offset": 30, "label": "5 mm"},
])
def test_rejects_offset_or_arrow_geometry_outside_page(tmp_path, row):
    config = tmp_path / "overflow.json"
    config.write_text(json.dumps({"page": [600, 400], "dimensions": [row]}), encoding="utf-8")
    with pytest.raises(ValueError, match="exceeds page"):
        build(config, tmp_path / "overflow.pptx")


@pytest.mark.parametrize("bad", [
    {"id": "x", "axis": "z", "start": [1, 1], "end": [2, 1], "label": "x"},
    {"id": "x", "axis": "x", "start": [1, 1], "end": [1, 1], "label": "x"},
    {"id": "x", "axis": "x", "start": [1, 1], "end": [2, 1], "label": "x", "color": "GGGGGG"},
])
def test_rejects_ambiguous_or_invalid_dimensions(tmp_path, bad):
    config = tmp_path / "bad.json"
    config.write_text(json.dumps({"page": [100, 100], "dimensions": [bad]}), encoding="utf-8")
    with pytest.raises(ValueError):
        build(config, tmp_path / "out.pptx")
