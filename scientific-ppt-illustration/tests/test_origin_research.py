# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]
from origin_analysis import analyze, deconvolve, derive
from origin_curves import curve_table
from origin_projects import number, patch_graph
from origin_research_demo import example


def test_research(tmp_path):
    example(tmp_path / "raw")
    jobs = tmp_path / "raw/jobs.json"
    out = tmp_path / "data"
    analyze(jobs, out)
    report = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
    spec = report["spectrum"]["results"]
    assert spec["rank"] == spec["free"] == 6
    assert spec["parameters"]["A"]["area"] == pytest.approx(4, abs=0.001)
    assert spec["parameters"]["B"]["center"] == pytest.approx(530.5, abs=0.001)
    panels = json.loads((out / "request.json").read_text(encoding="utf-8"))["figures"][
        0
    ]["panels"]
    assert len(panels) == 9
    for panel in panels:
        _, data = curve_table(out / panel["source"], panel)
        assert np.isfinite(data).all()
    assert panels[0]["curves"][0]["kind"] == "scatter"
    assert panels[0]["curves"][1]["kind"] == "line"
    assert panels[1]["legend"] == "hide"
    step = np.loadtxt(out / "steps.csv", delimiter=",", skiprows=1)
    np.testing.assert_array_equal(step[::2, 1:], step[1::2, 1:])
    parity = np.loadtxt(out / "parity.csv", delimiter=",", skiprows=1)
    np.testing.assert_array_equal(parity[:, 2], parity[:, 3])
    pc = report["scores"]["results"]
    loadings = np.array(pc["components"])
    np.testing.assert_allclose(loadings @ loadings.T, np.eye(2), atol=1e-12)
    assert sum(pc["variance_ratio"]) <= 1
    with pytest.raises(FileExistsError):
        analyze(jobs, out)


def test_analysis_guards():
    with pytest.raises(ValueError):
        deconvolve(np.array([1, 3, 2]), np.zeros(3), {"model": "pseudo_voigt"})
    with pytest.raises(ValueError):
        deconvolve(
            np.arange(10.0),
            np.zeros(10),
            {
                "model": "pseudo_voigt",
                "baseline": "zero",
                "peaks": [{"name": "P", "fwhm": 0, "eta": 0.3, "area": 1, "center": 2}],
            },
        )
    with pytest.raises(ValueError):
        derive(
            {"mode": "pca", "features": ["a", "b"], "standardize": True},
            ["a", "b"],
            np.ones((3, 2)),
        )
    with pytest.raises(ValueError):
        number(float("nan"), 0, 1)
    with pytest.raises(ValueError):
        patch_graph([], {"unknown": 1}, False)


@pytest.mark.parametrize("mode", ["dos", "pdos", "bands"])
def test_energy(mode):
    raw = np.array([[1.0, 2.0], [2.0, 3.0], [3.0, 4.0]])
    before = raw.copy()
    job = {
        "mode": mode,
        "energy": "a",
        "distance": "a",
        "series": ["b"],
        "fermi": 2,
        "axes": ["X", "Y"],
    }
    plots, info = derive(job, ["a", "b"], raw)
    expected = before.copy()
    expected[:, int(mode == "bands")] -= 2
    np.testing.assert_array_equal(plots[0][2], expected)
    np.testing.assert_array_equal(raw, before)
    assert info["energy_subtracted"] == 2
