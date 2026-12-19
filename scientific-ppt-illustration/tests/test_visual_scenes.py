# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from visual_scenes import TYPES, Canvas, U, make_scene, run


def test_deck(tmp_path):
    source = tmp_path / "scene.json"
    slides = [{"components": [{"kind": kind}]} for kind in TYPES]
    slides.append(
        {
            "components": [{"kind": "valve", "label": "Feed"}, {"kind": "reactor"}],
            "links": [{"points": ["valve.right", "reactor.left"]}],
        }
    )
    source.write_text(json.dumps({"slides": slides}))
    out = run(source, tmp_path / "figure")
    with ZipFile(out) as z:
        assert not any(name.startswith("ppt/media/") for name in z.namelist())
    deck = Presentation(out)
    assert len(deck.slides) == len(slides)
    for i, kind in enumerate(TYPES):
        shape = deck.slides[i].shapes[0]
        assert shape.name == kind
        assert len(shape.shapes)
        assert shape.left >= 0 and shape.top >= 0
        assert shape.left + shape.width <= 1200 * U
        assert shape.top + shape.height <= 675 * U
    assert len(deck.slides[list(TYPES).index("flow_cell")].shapes[0].shapes) == 7
    assert deck.slides[-1]._element.xpath(".//a:tailEnd")
    assert deck.slides[-1].shapes[0].text == "Feed"
    with pytest.raises(FileExistsError):
        run(source, tmp_path / "figure")


def test_sites():
    c = Canvas()
    o = {
        "kind": "lattice",
        "rows": 3,
        "columns": 4,
        "vacancies": [[0, 1, 2]],
        "sites": [[0, 2, 1]],
    }
    make_scene(c, {"components": [o]}, 1200, 675)
    group = c.slide.shapes[0]
    names = {shape.name for shape in group.shapes}
    assert "Active site 0.2.1" in names
    assert "Node 0.1.2" not in names
    assert len(group.shapes) == 12
    assert len(group.shapes[0]._element.xpath(".//a:moveTo")) == 14


@pytest.mark.parametrize(
    "o",
    [
        {"kind": "lattice", "sites": [[0, 0, 0]], "vacancies": [[0, 0, 0]]},
        {"kind": "lattice", "sites": [[0, 55, 0]]},
        {"kind": "core_shell", "layers": 0},
        {"kind": "unknown"},
        {"kind": "mea", "box": [0, 0, 1350, 460]},
    ],
)
def test_invalid(tmp_path, o):
    source = tmp_path / "spec.json"
    source.write_text(json.dumps({"slides": [{"components": [o]}]}))
    with pytest.raises(ValueError):
        run(source, tmp_path / "new")
    assert not (tmp_path / "new").exists()


def test_dimensions_and_example():
    example = (
        (Path(__file__).resolve().parents[1] / "references" / "visual-scenes.md")
        .read_text(encoding="utf-8-sig")
        .split("~~~json")[1]
        .split("~~~")[0]
    )
    slide = json.loads(example)["slides"][0]
    slide["dimensions"] = [
        {"from": "cell.left", "to": "cell.right", "offset": 24, "text": "L"}
    ]
    c = Canvas()
    make_scene(c, slide, 1200, 675)
    assert c.slide.shapes[-1].text == "L"
    assert len(c.slide._element.xpath(".//a:tailEnd")) == 2
