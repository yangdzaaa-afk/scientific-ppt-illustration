# SPDX-License-Identifier: MIT
"""Regression checks for authored native plates in the public gallery."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from pptx import Presentation

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "scientific-ppt-illustration" / "scripts"))
from native_diagrams import interface_geometry
from visual_scenes import Canvas, U, make_scene, run

gallery = root / "docs" / "gallery"


def spec(name):
    return json.loads((gallery / (name + ".json")).read_text(encoding="utf8"))[
        "slides"
    ][0]


def deck(name, tmp):
    file = run(gallery / (name + ".json"), tmp / "out")
    with ZipFile(file) as archive:
        assert not any(p.startswith("ppt/media/") for p in archive.namelist())
        assert b"Original" in archive.read("ppt/slides/slide1.xml")
    ppt = Presentation(file)
    assert len(ppt.slides) == 1
    assert (ppt.slide_width, ppt.slide_height) == (1200 * U, 675 * U)
    for s in ppt.slides[0].shapes:
        assert 0 <= s.left and s.left + s.width <= ppt.slide_width
        assert 0 <= s.top and s.top + s.height <= ppt.slide_height
    return ppt.slides[0]


def vertex(shape, i):
    path = shape._element.xpath(".//a:path")[0]
    p = path.xpath(".//*[local-name()='pt']")[i]
    return tuple(
        (offset + extent * float(p.get(k)) / int(path.get(dim))) / U
        for offset, extent, k, dim in [
            (shape.left, shape.width, "x", "w"),
            (shape.top, shape.height, "y", "h"),
        ]
    )


def test_separate_ports_and_layer_order(tmp_path):
    slide = deck("flow-cell", tmp_path)
    assert [s.name for s in list(slide.shapes)[:5]] == [
        "Anode flow field",
        "Anode porous layer",
        "Catalyst-coated membrane",
        "Cathode porous layer",
        "Cathode flow field",
    ]
    assert [s.name for s in slide.shapes[2].shapes] == [
        "Anode catalyst",
        "Membrane",
        "Cathode catalyst",
    ]
    for i, side, x, y in [(0, 1, 146, 241), (4, -1, 1055, 166)]:
        field = slide.shapes[i]
        channel = next(s for s in field.shapes if s.name.endswith("/ channel"))
        assert vertex(channel, 0) == pytest.approx((x, y), abs=0.001)
        assert vertex(channel, -1) == pytest.approx((x, y + 248), abs=0.001)
        assert len(channel._element.xpath(".//a:moveTo")) == 1
        assert len(channel._element.xpath(".//a:cubicBezTo")) == 14
        tips = [s for s in field.shapes if s.name.endswith(" / flow direction")]
        assert len(tips) == 8
        for j, tip in enumerate(tips):
            tx, ty = vertex(tip, 0)
            bx, by = vertex(tip, 2)
            assert side * (-1) ** j * (tx - bx) > 0
            assert (ty - by) / (tx - bx) == pytest.approx(-0.5)
        for port, sign in [(field.shapes[-2], 1), (field.shapes[-1], -1)]:
            arrow = next(s for s in port.shapes if s.name.endswith("/ direction"))
            assert (vertex(arrow, 1)[0] - vertex(arrow, 0)[0]) * side * sign > 0


def test_shared_vacancy_and_clear_label_lanes(tmp_path):
    slide = deck("interface", tmp_path)
    info = spec("interface")
    coords, edges, selected = interface_geometry(info)
    sub = tuple(info["substitution"]["index"])
    vac = tuple(info["vacancy"]["index"])
    assert {sub, vac} <= selected
    assert all(vac not in e for e in edges)
    assert sum(sub in edge for edge in edges) == 2
    assert not slide._element.xpath(".//a:tailEnd")
    assert len(coords) == 17 * 4 * 2
    main, detail = slide.shapes[1], slide.shapes[2]

    def atoms(group):
        return {
            s.name.split(" / ")[-1]: s
            for s in group.shapes
            if "Node " in s.name or "Substitution " in s.name or "Vacancy" in s.name
        }

    left, right = atoms(main), atoms(detail)
    assert len(right) == len(selected)
    assert len(left) == len(coords)
    assert set(right) < set(left) and "Node 11.1.0" not in left
    assert right["Vacancy"]._element.xpath(".//a:prstDash")
    ratio = right["Vacancy"].width / left["Vacancy"].width
    assert ratio > 1.5

    def xy(s):
        return ((s.left + s.width / 2) / U, (s.top + s.height / 2) / U)

    for key in right:
        for axis in range(2):
            assert (xy(right[key])[axis] - xy(right["Vacancy"])[axis]) == pytest.approx(
                ratio * (xy(left[key])[axis] - xy(left["Vacancy"])[axis]), abs=0.002
            )
    for group, key in [
        (slide.shapes[-3], "Substitution 10.1.1"),
        (slide.shapes[-2], "Vacancy"),
    ]:
        leader = next(s for s in group.shapes if s.name.endswith(" / leader"))
        assert vertex(leader, -1) == pytest.approx(xy(right[key]), abs=0.001)
        start, stop = vertex(leader, 0), vertex(leader, 1)
        for name, s in right.items():
            x, y = xy(s)
            if name != key and min(start[1], stop[1]) <= y <= max(start[1], stop[1]):
                assert abs(x - start[0]) > s.width / (2 * U) + 3


def test_malformed_inputs():
    for patch in [{"passes": 5}, {"links": []}, {"source": ""}]:
        with pytest.raises(ValueError):
            make_scene(Canvas(), {**spec("flow-cell"), **patch}, 1200, 675)
    scene = spec("interface")
    scene["vacancy"]["index"] = [2, 1, 0]
    with pytest.raises(ValueError, match="adjacent"):
        make_scene(Canvas(), scene, 1200, 675)
