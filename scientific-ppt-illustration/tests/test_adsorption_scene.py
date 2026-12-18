# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

base = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(base / "scripts"), str(base / "examples")]
from adsorption_path_demo import example, model
from adsorption_scene import draw_adsorption, transition, visible_segments
from pptx_primitives import Canvas, U


def test_occluder_and_reversed_view():
    start = (0, 0, 0)
    end = (10, 0, 0)
    assert visible_segments(start, end, [(5, 0, -3, 1)], 0) == [(0, 1)]
    assert visible_segments(start, end, [(5, 0, 3, 1)], 0) == [(0, 0.4), (0.6, 1)]
    assert visible_segments(start, end, [(5, 0, 3, 1)], 1) == [(0, 0.3), (0.7, 1)]
    assert visible_segments(start, (0, 0, 22), [], 0) == []
    # The segment pierces the foreground cap, then moves in front.
    part = visible_segments((0, 0, -10), (10, 0, 10), [(5, 0, 0, 2)], 0)
    assert part[1][0] == pytest.approx(0.5 + 2 / (500**0.5))


def test_lane_and_refusal():
    c = Canvas()
    view = SimpleNamespace(circles=[(100, 100, 15)])
    q = transition(
        c, "step", 20, 180, 100, [view], bounds=40, exclusions=[(60, 50, 80, 80)]
    )
    assert q.top / U >= 125
    with pytest.raises(ValueError, match="lane"):
        transition(c, "blocked", 20, 180, 100, [view], bounds=20)
    with pytest.raises(ValueError, match="reference"):
        transition(c, "unverified", 20, 180, 10, [], kind="experiment")


def test_complete_native_three_state_demo(tmp_path):
    c = example()
    path = tmp_path / "view.pptx"
    c.save(path)
    with ZipFile(path) as z:
        assert not any(p.startswith("ppt/media/") for p in z.namelist())
        raw = z.read("ppt/slides/slide1.xml")
        assert raw.count(b"<p:grpSp>") == 3
        assert raw.count(b" / contact ") == 4
        assert raw.count(b" / bond ") == 3
        assert raw.count(b"<a:gradFill") >= 150


def test_validation_before_emission():
    c = Canvas()
    atoms, links = model(0)
    with pytest.raises(ValueError, match="contact"):
        draw_adsorption(
            c,
            "view",
            atoms,
            links + [("C", "A", "contact")],
            origin=(150, 150),
            scale=30,
            source="Illustrative",
        )
    assert not len(c.slide.shapes)
