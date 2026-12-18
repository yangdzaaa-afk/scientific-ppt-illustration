# SPDX-License-Identifier: MIT
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]
from origin_analysis import analyze, derive, deconvolve, pseudo_voigt_area
from origin_projects import aligned_boxes, group_members, patch_graph
from origin_special_demo import example


def test_special(tmp_path):
    raw = tmp_path / "raw"
    example(raw)
    out = tmp_path / "out"
    analyze(raw / "jobs.json", out)
    report = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
    r = report["adsorption"]["results"]
    assert r["area_m2_g"] == pytest.approx(2 * 0.162 * 602.214076)
    assert r["C"] == pytest.approx(100)
    vals = report["impedance"]["results"]["parameters"]
    assert vals == pytest.approx(dict(Rs=4, Rct=57, Q=2e-5, alpha=0.86), rel=0.015)
    a = np.loadtxt(out / "Wavelet.csv", delimiter=",")
    assert a.shape == (91, 281)
    assert np.linspace(0.5, 5, 91)[a[:, [80, 180]].argmax(axis=0)] == pytest.approx(
        [2, 3.5], abs=0.1
    )
    p = report["components"]["results"]
    assert p["parameters"]["A"]["center"] == pytest.approx(-1, abs=0.03)
    assert p["parameters"]["B"]["center"] == pytest.approx(1, abs=0.03)
    assert p["rank"] == p["free"] == 7
    req = json.loads((out / "request.json").read_text(encoding="utf-8"))
    panels = req["figures"][0]["panels"]
    assert panels[4]["kind"] == "contour"
    assert panels[3]["colors"] == report["impedance"]["input"]["residual_colors"]
    orig = np.loadtxt(raw / "diffraction.csv", delimiter=",", skiprows=1)
    stack = np.loadtxt(out / "Stack.csv", delimiter=",", skiprows=1)
    np.testing.assert_allclose(stack, orig + [0, 0, 1.15, 2.3])


def test_rc_sign():
    f = np.logspace(-2, 5, 61)
    z = 2 + 30 / (1 + 2j * np.pi * f * 30 * 0.001)
    job = dict(
        mode="eis_fit",
        frequency="f",
        real="a",
        imag="b",
        imaginary="-Im",
        circuit="Rs+(Rct||C)",
        initial=dict(Rs=3, Rct=33, C=0.002),
    )
    data = np.column_stack([f, z.real, -z.imag])
    before = data.copy()
    graphs, r = derive(job, ["f", "a", "b"], data)
    np.testing.assert_array_equal(data, before)
    assert r["parameters"] == pytest.approx(dict(Rs=2, Rct=30, C=0.001))
    np.testing.assert_allclose(graphs[0][2][:, -1], z.real)
    with pytest.raises(ValueError):
        derive(dict(job, imaginary="unknown"), ["f", "a", "b"], data)


def test_shirley():
    from origin_analysis import shirley

    x = np.linspace(0, 1, 401) ** 1.3
    p = 4 * np.sin(np.pi * x) ** 2
    expected = 0.25 + 0.15 * (x - np.sin(2 * np.pi * x) / (2 * np.pi))
    y = expected + p
    for order in (1, -1):
        actual = shirley(x[::order], y[::order])
        np.testing.assert_allclose(actual[::order], expected, atol=2e-6)
    with pytest.raises(ValueError):
        shirley(x, 2 + x)


def test_lorentzian_descending():
    x = np.linspace(6, -6, 151)
    y = pseudo_voigt_area(x, 2, 0.3, 1, 1)
    job = dict(
        model="lorentzian",
        baseline="zero",
        peaks=[dict(name="A", area=[1, 1, 4], fwhm=1, center=0.3)],
    )
    _, _, fit, info = deconvolve(x, y, job)
    np.testing.assert_allclose(fit, y)
    assert info["parameters"]["A"]["area"] == pytest.approx(2)
    with pytest.raises(ValueError):
        deconvolve(
            x,
            y,
            dict(job, baseline="polynomial", degree=2, windows=[[-6, -3], [-4, -1]]),
        )


@pytest.mark.parametrize(
    "mode,config",
    [
        ("wt_exafs", dict(k="a", chi="b", r_grid=[1, 2, 40], kweight=2, order=60)),
        ("bet", dict(relative_pressure="a", uptake_mmol_g="b", range=[0, 1])),
        ("xrd_waterfall", dict(x="a", series=["b", "b"], offset=1)),
    ],
)
def test_invalid(mode, config):
    with pytest.raises(ValueError):
        derive(
            dict(mode=mode, **config),
            ["a", "b"],
            np.column_stack([np.arange(30) ** 2, np.ones(30)]),
        )


def test_grid_margins():
    frames = [(0.1, 0.15, 0.7, 0.7, 1.5), (0.2, 0.1, 0.6, 0.8, 2)]
    boxes, target = aligned_boxes(frames, 3200, 2600)
    for (x, y, w, h, _), (left, top, pw, ph) in zip(frames, boxes):
        assert left >= -1e-8 and top >= -1e-8
        assert (
            left + x * pw,
            top + y * ph,
            left + (x + w) * pw,
            top + (y + h) * ph,
        ) == pytest.approx(target)
    with pytest.raises(ValueError):
        aligned_boxes(frames, 20, 20)


def test_group_and_link():
    from types import SimpleNamespace

    plots = [SimpleNamespace(name=i, group=g) for i, g in enumerate((0, 1, 2, 2, 1, 2))]
    assert group_members(plots, 3) == [1, 2, 3]
    assert group_members(plots, 4) == [4, 5]
    fake = SimpleNamespace(
        activate=lambda: None,
        get_int={"unit": 7, "link": 1, "x.link": 1, "y.link": 0}.get,
    )
    with pytest.raises(ValueError, match="parent"):
        patch_graph(
            [None, fake], dict(layer=1, linked=True, x={"range": [1, 2]}), False
        )


@pytest.mark.parametrize("angle", [270, 360])
def test_cutaway(angle):
    from porous_shell import porous_shell

    m = porous_shell([(0, 0.5, 1), (1, 0.7, 0.9), (2, 0.6, 0.8)], sweep_deg=angle)
    edges = Counter((i, j) for f in m.faces for i, j in zip(f, f[1:] + f[:1]))
    assert all(edges[b, a] == n == 1 for (a, b), n in edges.items())
    with pytest.raises(ValueError):
        porous_shell([(0, 0.5, 0.5), (1, 0.1, 1)])


def test_sites():
    from paired_sites_demo import example as paired
    from catalyst_states import draw_site_sequence
    from catalyst_states_demo import sample

    c = paired()
    xml = c.slide._element.xml
    assert "active_sites" in xml and "pair / selected 2" in xml
    with pytest.raises(ValueError):
        draw_site_sequence(
            c,
            "test",
            sample(),
            site=("M", (2, 2, 0)),
            states=[("A", "A"), ("B", "B")],
            active_sites={"A": [("wrong", (2, 2, 0))], "B": []},
            source="test",
            accent="123456",
            support="123456",
        )
    assert c.slide._element.xml == xml
