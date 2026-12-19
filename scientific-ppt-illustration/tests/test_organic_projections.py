# SPDX-License-Identifier: MIT
import json
import sys
from itertools import combinations
from math import atan2, degrees
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from chemdraw_ole import SchemeScale
from organic_projections import (
    example_pages,
    render_projections,
    ring_vertices,
    substituent_vector,
)
from pptx_primitives import Canvas, U

SCALE = SchemeScale(42, 14, 1.5)


@pytest.mark.parametrize("kind", ["chair", "boat"])
def test_tetrahedral_directions(kind):
    sites = np.asarray(ring_vertices(kind))
    for i, origin in enumerate(sites):
        vectors = [sites[i - 1] - origin, sites[(i + 1) % 6] - origin]
        if kind == "chair":
            up = i % 2 == 0
            for pos, face in [
                ("axial", "up" if up else "down"),
                ("equatorial", "down" if up else "up"),
            ]:
                vectors.append(
                    substituent_vector(
                        kind, {"vertex": i + 1, "position": pos, "face": face}
                    )
                )
            assert np.sign(vectors[2][1]) == (1 if up else -1)
        elif i in (0, 3):
            vectors.extend(
                substituent_vector(kind, {"vertex": i + 1, "position": pos})
                for pos in ("flagpole", "outward")
            )
        for v in vectors:
            assert np.linalg.norm(v) == pytest.approx(1)
        for a, b in combinations(vectors, 2):
            assert np.dot(a, b) == pytest.approx(-1 / 3)


@pytest.mark.parametrize(
    "scheme,actual", [(SCALE, 14), (SchemeScale(14.4, 10, 0.6), 20)]
)
def test_example_roundtrip(tmp_path, scheme, actual):
    c = Canvas(800, 450, portable=True)
    for i, page in enumerate(json.loads(json.dumps(example_pages()))):
        if i:
            c.slide = c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
        groups = render_projections(c, page, scheme)
        assert len(groups) == len(page["entries"])
        for g in groups:
            assert 0 <= g.left and g.left + g.width <= 800 * U
            assert g.top > 45 * U and g.top + g.height < 400 * U
    out = tmp_path / "views.pptx"
    c.save(out)
    with ZipFile(out) as z:
        assert not any(
            name.startswith(("ppt/media/", "ppt/embeddings/")) for name in z.namelist()
        )
    deck = Presentation(out)
    for page in deck.slides:
        title = page.shapes[0]
        run = title.text_frame.paragraphs[0].runs[0]
        assert run.font.name == "Arial" and run.font.size.pt == 18
        assert title.left == 27 * U
        assert "projection schematic" in page._element.xml
    xml = deck.slides[2]._element
    baselines = xml.xpath(".//a:rPr[@baseline]")
    assert {"-25000", "30000"} == {p.get("baseline") for p in baselines}
    assert all(int(p.get("sz")) == actual * 100 for p in baselines)
    assert [n.get("val") for n in xml.xpath(".//a:prstDash")] == ["sysDot", "dash"]


def _entry(item, **params):
    c = Canvas(800, 450)
    return render_projections(
        c, dict(kind="projections", title="Test", entries=[item], **params), SCALE
    )[0]


def direction(s):
    path = s._element.xpath(".//a:path")[0]
    pts = s._element.xpath(".//a:pt")
    x, y = [
        (int(pts[-1].get(axis)) - int(pts[0].get(axis))) * scale / int(path.get(ext))
        for axis, scale, ext in [("x", s.width, "w"), ("y", s.height, "h")]
    ]
    return degrees(atan2(x, -y)) % 360


@pytest.mark.parametrize("angle", [0, 60, -60, 120, 180])
def test_newman_angles(angle):
    entry = {
        "kind": "newman",
        "front": ["A", "B", "C"],
        "back": ["D", "E", "F"],
        "dihedral": angle,
    }
    group = _entry(entry)
    shapes = {s.name: s for s in group.shapes}
    for side, offset in [("Front", 0), ("Back", angle)]:
        for i in range(3):
            theta = direction(shapes[f"{side} {i + 1}"])
            assert (theta - offset - 120 * i + 180) % 360 - 180 == pytest.approx(
                0, abs=0.01
            )
    if angle == 120:
        assert shapes["Front 1 label"].text == "A / F"
        assert shapes["Front 2 label"].text == "B / D"


def test_chair_all_vertices():
    for vertex in range(1, 7):
        face = "up" if vertex % 2 else "down"
        sub = {"vertex": vertex, "position": "axial", "face": face, "label": "F"}
        g = _entry({"kind": "chair", "substitutions": [sub]})
        line = next(s for s in g.shapes if s.name == f"C{vertex} axial")
        assert direction(line) == pytest.approx(0 if face == "up" else 180)
    assert (
        _entry({"kind": "interaction", "interaction": "contact", "labels": ["A", "B"]})
        .shapes[0]
        .name
        == "contact"
    )


@pytest.mark.parametrize(
    "item",
    [
        {
            "kind": "chair",
            "substitutions": [{"vertex": 1, "position": "axial", "label": "F"}],
        },
        {
            "kind": "chair",
            "substitutions": [
                {"vertex": 2, "position": "axial", "face": "up", "label": "F"}
            ],
        },
        {
            "kind": "chair",
            "substitutions": [
                {"vertex": 1, "position": "equatorial", "face": "up", "label": "Br"}
            ],
        },
        {
            "kind": "chair",
            "substitutions": [
                {"vertex": 2, "position": "axial", "face": "down", "label": "Br"}
            ]
            * 2,
        },
        {
            "kind": "chair",
            "substitutions": [
                {"vertex": True, "position": "axial", "face": "up", "label": "F"}
            ],
        },
        {
            "kind": "boat",
            "substitutions": [
                {"vertex": 1, "position": "axial", "face": "up", "label": "F"}
            ],
        },
        {
            "kind": "boat",
            "substitutions": [{"vertex": 2, "position": "flagpole", "label": "H"}],
        },
        {"kind": "chair", "substituents": []},
        {
            "kind": "newman",
            "front": ["H", "F", "Cl"],
            "back": ["F", "Cl"],
            "dihedral": 0,
        },
        {
            "kind": "newman",
            "front": ["H"] * 3,
            "back": ["H"] * 3,
            "dihedral": float("nan"),
        },
        {"kind": "interaction", "interaction": "hydrogen_bond", "labels": ["O", "N"]},
        {"kind": "interaction", "interaction": "bond", "labels": ["A", "B"]},
    ],
)
def test_unresolved_fails_before_emission(item):
    c = Canvas(800, 450)
    with pytest.raises(ValueError):
        render_projections(
            c,
            {
                "kind": "projections",
                "title": "Test",
                "entries": [{"kind": "chair"}, item],
            },
            SCALE,
        )
    assert len(c.slide.shapes) == 0
