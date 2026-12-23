# SPDX-License-Identifier: MIT

import json
import sys
from pathlib import Path

import pytest
from pptx import Presentation

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from path_text import build  # noqa: E402
from query_capabilities import query, read_catalog  # noqa: E402


def test_builds_editable_characters_along_polyline(tmp_path):
    config = tmp_path / "path-text.json"
    config.write_text(json.dumps({
        "page": [600, 400],
        "labels": [{"id": "flow", "text": "CO₂ flow", "points": [[80, 280], [240, 180], [460, 250]], "size": 16, "spacing": 3}],
    }), encoding="utf-8")
    output = tmp_path / "path-text.pptx"
    result = build(config, output)
    assert result["labels"] == 1
    assert result["characters"] == 8
    deck = Presentation(output)
    assert len(deck.slides[0].shapes) == 8
    assert deck.slides[0].shapes[0].name == "flow / char 1"
    assert deck.slides[0].shapes[-1].name == "flow / char 8"
    assert any(shape.rotation for shape in deck.slides[0].shapes)


def test_reverses_right_to_left_path_for_readable_character_order(tmp_path):
    config = tmp_path / "reverse-path-text.json"
    config.write_text(json.dumps({
        "page": [600, 400],
        "labels": [{"id": "reverse", "text": "ABC", "points": [[500, 200], [100, 200]], "size": 16}],
    }), encoding="utf-8")
    output = tmp_path / "reverse-path-text.pptx"
    build(config, output)
    shapes = list(Presentation(output).slides[0].shapes)
    assert [shape.text for shape in shapes] == ["A", "B", "C"]
    assert [shape.left for shape in shapes] == sorted(shape.left for shape in shapes)


@pytest.mark.parametrize("bad", [
    {"id": "x", "text": "label", "points": [[1, 1], [1, 1]]},
    {"id": "x", "text": "label", "points": [[1, 1], [2, 1]], "color": "GGGGGG"},
    {"id": "x", "text": "label", "points": [[1, 1], [2, 1]], "font": ""},
])
def test_rejects_degenerate_path_text(tmp_path, bad):
    config = tmp_path / "bad.json"
    config.write_text(json.dumps({"page": [100, 100], "labels": [bad]}), encoding="utf-8")
    with pytest.raises(ValueError):
        build(config, tmp_path / "out.pptx")


@pytest.mark.parametrize("term", ["曲线文字", "path text", "curved label"])
def test_capability_aliases_find_path_text(term):
    matches = query(read_catalog(), text=term)
    assert matches and matches[0]["id"] == "C057"
