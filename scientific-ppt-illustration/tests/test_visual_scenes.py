# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from visual_scenes import TYPES, Canvas, U, make_scene, rounded_path, run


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


def mechanism_spec():
    src = Path(__file__).resolve().parents[1] / "assets" / "site-mechanism-example.json"
    return json.loads(src.read_text(encoding="utf-8"))["slides"][0]


def test_site_comparison(tmp_path):
    spec = mechanism_spec()

    def render():
        c = Canvas()
        make_scene(c, spec, 1200, 675)
        return {s.name: s for s in c.slide.shapes}

    items = render()
    model = spec["site_views"]
    assert len(items["host"].shapes) == len(model["atoms"])
    for name in ["hop", "exit"]:
        assert {s.name.split(" / ")[1] for s in items[name].shapes} == set(
            model["selection"]
        )

    def atom(view, key="A"):
        return next(s for s in items[view].shapes if s.name == view + " / " + key)

    def top(view, key="A"):
        obj = atom(view, key)
        return ((obj.left + obj.width / 2) / U, obj.top / U)

    assert atom("hop").width == atom("exit").width > atom("host").width
    for key in model["selection"]:
        assert top("hop", key)[0] == top("exit", key)[0]
        assert top("hop", key)[1] + 306 == pytest.approx(top("exit", key)[1])
    for name, head, dash in [
        ("Magnify 1", None, "dash"),
        ("Flow 3", "triangle", None),
        ("Mechanism 4", "stealth", "sysDot"),
    ]:
        line = items[name]._element
        for tag, field, expected in [
            ("tailEnd", "type", head),
            ("prstDash", "val", dash),
        ]:
            nodes = line.xpath(f".//a:{tag}")
            assert [n.get(field) for n in nodes] == ([expected] if expected else [])
    assert "proposed" in items["Mechanism 4"]._element.xml
    before = {v: top(v) for v in ["host", "hop", "exit"]}
    next(row for row in model["atoms"] if row[0] == "A")[1][0] += 0.4
    items = render()
    for v in before:
        assert top(v)[0] > before[v][0]
    assert path_point(items["Flow 3"], -1) == pytest.approx(top("host"), abs=0.002)
    assert path_point(items["Mechanism 4"], 0) == pytest.approx(top("hop"), abs=0.002)
    assert path_point(items["Mechanism 4"], -1) == pytest.approx(
        top("hop", "B"), abs=0.002
    )
    assert path_point(items["Mechanism 5"], 0) == pytest.approx(top("exit"), abs=0.002)
    text = items["Label 9"]
    assert (text.left + text.width / 2) / U == pytest.approx(top("hop")[0], abs=0.002)


@pytest.mark.parametrize(
    "issue", ["selection", "scale", "evidence", "association", "arrow"]
)
def test_site_guards(issue):
    spec = mechanism_spec()
    model = spec["site_views"]
    if issue == "selection":
        model["selection"].append("missing")
    elif issue == "scale":
        model["details"][-1]["box"][-1] = 150
    elif issue == "evidence":
        spec["links"][-1]["evidence"] = "experiment"
    elif issue == "association":
        spec["links"][0]["points"][0] = "host.A"
    else:
        spec["links"][0]["arrow"] = True
    with pytest.raises(ValueError):
        make_scene(Canvas(), spec, 1200, 675)


def test_smooth_short_elbow():
    # Neighbouring arcs meet halfway, with no backtracking or zero-length line.
    cmd = rounded_path([(0, 0), (12, 0), (12, 8), (40, 8)], 25)
    assert [p[0] for p in cmd] == ["M", "L", "C", "C", "L"]
    assert cmd[1] == ("L", 8, 0)
    assert cmd[2][-2:] == (12, 4)
    assert cmd[2][4] < 4 < cmd[3][2]
    assert cmd[2][2] == 0 and cmd[2][3] == cmd[3][1] == 12
    assert cmd[3][-2:] == (16, 8)
    with pytest.raises(ValueError, match="U-turn"):
        rounded_path([(0, 0), (12, 0), (0, 0)], 5)


def path_point(line, index):
    path = line._element.xpath(".//a:path")[0]
    pt = path.xpath(".//*[local-name()='pt']")[index]
    return tuple(
        (offset + extent * int(pt.get(key)) / int(path.get(area))) / U
        for offset, extent, key, area in [
            (line.left, line.width, "x", "w"),
            (line.top, line.height, "y", "h"),
        ]
    )


def placed(group, x, y):
    # Independently read the native child-coordinate transform from the slide.
    t = group._element.xpath("p:grpSpPr/a:xfrm")[0]
    return tuple(
        (offset + extent * (v - int(t[2].get(key))) / int(t[3].get("c" + key))) / U
        for offset, extent, v, key in [
            (group.left, group.width, x, "x"),
            (group.top, group.height, y, "y"),
        ]
    )


def test_routed_example(tmp_path):
    example = (
        Path(__file__).resolve().parents[1] / "assets" / "visual-scenes-example.json"
    )
    out = run(example, tmp_path / "render")
    deck = Presentation(out)
    with ZipFile(out) as z:
        assert not any(name.startswith("ppt/media/") for name in z.namelist())
    items = {s.name: s for s in deck.slides[0].shapes}
    chip = items["chip"]
    channel = {s.name: s for s in chip.shapes}
    assert len(channel["Channel / outlet"]._element.xpath(".//a:cubicBezTo")) >= 12
    for suffix, n, index in [("inlet_a", 3, -1), ("inlet_b", 4, -1), ("outlet", 5, 0)]:
        bore = channel[f"Bore / {suffix}"]
        center = placed(chip, bore.left + bore.width / 2, bore.top + bore.height / 2)
        line = items[f"Link {n}"]
        assert path_point(line, index) == pytest.approx(center, abs=0.002)
        assert len(line._element.xpath(".//a:moveTo")) == 1
        assert len(line._element.xpath(".//a:cubicBezTo")) == 2
        assert len(line._element.xpath(".//a:tailEnd")) == 1
    tank = items["tank"]
    nozzle = next(s for s in tank.shapes if s.name == "Feed line")
    assert path_point(items["Link 5"], -1) == pytest.approx(
        placed(tank, nozzle.left, nozzle.top + nozzle.height / 2), abs=0.002
    )
    parts = {s.name: s for s in deck.slides[1].shapes}
    rim = next(s for s in parts["bundle"].shapes if s.name == "Rim 0")
    assert len(rim._element.xpath(".//a:close")) == 2
    assert len(rim._element.xpath(".//a:gradFill")) == 1
    field = parts["stack"].shapes[0]
    channel = next(s for s in field.shapes if s.name.endswith(" / channel"))
    assert len(channel._element.xpath(".//a:cubicBezTo")) == 14
    rear = parts["stack"].shapes[-1].shapes[-1]
    assert rear.name.endswith(" / rear channel")
    assert rear._element.xpath(".//a:prstDash[@val='dash']")


@pytest.mark.parametrize("angle,front", [(36, 1), (-36, 0)])
def test_lattice_occlusion(angle, front):
    c = Canvas()
    make_scene(
        c,
        {"components": [{"kind": "lattice", "elevation": angle, "layers": 2}]},
        1200,
        675,
    )
    assert c.slide.shapes[0].shapes[-1].name.startswith(f"Node {front}.")


def test_electrode_after_caption_and_resize():
    c = Canvas()
    make_scene(
        c,
        {
            "components": [{"kind": "h_cell", "label": "H cell", "scale": 0.64}],
            "links": [
                {
                    "points": ["h_cell.reference", [440, 20]],
                    "route": "vh",
                    "arrow": False,
                }
            ],
        },
        1200,
        675,
    )
    group = c.slide.shapes[1]
    electrode = next(
        s for s in group.shapes[-2].shapes if s.name.endswith(" / Reference")
    )
    assert path_point(c.slide.shapes[-1], 0) == pytest.approx(
        placed(group, electrode.left + electrode.width / 2, electrode.top), abs=0.002
    )
    assert not c.slide._element.xpath(".//a:tailEnd")


@pytest.mark.parametrize("level", [0.18, 0.75])
def test_reactor_layers(level):
    c = Canvas()
    make_scene(c, {"components": [{"kind": "reactor", "level": level}]}, 1200, 675)
    parts = {s.name: s for s in c.slide.shapes[0].shapes}
    order = list(parts)
    assert "Head outlet" not in parts
    assert (
        order.index("Impeller")
        < order.index("Liquid / side")
        < order.index("Front glass / side")
    )
    cap = parts["Liquid / cap"]
    assert parts["Impeller"].top > cap.top + cap.height / 2
    assert parts["Liquid / side"]._element.xpath(".//a:alpha")


@pytest.mark.parametrize(
    "link",
    [
        {"points": ["reactor.gas", [200, 100]]},
        {"points": ["reactor.drain", [200, 100]], "radius": -1},
        {"points": ["reactor.drain", [200, 100]], "route": "unknown"},
        {"points": ["reactor.drain", [200, 100], [200, 200]], "route": "hv"},
    ],
)
def test_invalid_link(link):
    with pytest.raises(ValueError):
        make_scene(
            Canvas(), {"components": [{"kind": "reactor"}], "links": [link]}, 1200, 675
        )
