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
