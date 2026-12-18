# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]
from origin_advanced import exact_shap
from origin_advanced_demo import example
from origin_analysis import analyze, deconvolve, derive
from origin_curves import curve_table


def test_pipeline(tmp_path):
    root = tmp_path / "source"
    out = tmp_path / "out"
    example(root)
    analyze(root / "jobs.json", out)
    report = json.loads((out / "analysis.json").read_text(encoding="utf8"))
    drt = report["relax"]["results"]
    assert drt["rs_ohm"] == pytest.approx(3, abs=0.08)
    assert drt["rp_ohm"] == pytest.approx(19, abs=0.2)
    assert drt["max_density_tau_s"] == pytest.approx(0.003, abs=0.0003)
    assert report["repeat"]["results"]["df"] == 2
    assert report["explain"]["results"]["ranking"][0]["feature"] == "Displacement"
    linked = report["linked"]["results"]
    assert linked["rank"] == linked["free"] == 5
    assert linked["parameters"]["B"]["area"] == pytest.approx(2, abs=0.001)
    assert linked["parameters"]["B"]["center"] == pytest.approx(3.8, abs=0.001)
    assert linked["parameters"]["A"]["fwhm"] == linked["parameters"]["B"]["fwhm"]
    panels = json.loads((out / "request.json").read_text(encoding="utf8"))["figures"][
        0
    ]["panels"]
    assert len(panels) == 8
    for p in panels:
        _, values = curve_table(out / p["source"], p)
        assert np.isfinite(values).all()
        if p["id"] == "repeat":
            assert p["column_map"][0]["yerr"] == 2
            assert np.all(values[:, 2] > 0)
        if p["id"] == "relax":
            assert np.all(values[:, 1] >= 0)
            assert p["x_scale"] == "log10"


def test_drt_irls_and_series_inductance():
    f = np.geomspace(0.05, 1e5, 95)
    w = 2j * np.pi * f
    z = 7 + 45 / (1 + 0.1 * w) + 2e-5 * w
    z[45] += 100 + 50j
    data = np.column_stack([f, z.real, z.imag])
    names = ["f", "real", "imag"]
    spec = {
        "mode": "drt",
        "real": "real",
        "imag": "imag",
        "frequency": "f",
        "imaginary": "Im",
        "alpha": 0.00001,
        "huber_ohm": 0.2,
        "series_inductance": True,
    }
    before = data.copy()
    plots, info = derive(spec, names, data)
    np.testing.assert_array_equal(data, before)
    assert info["series_inductance_H"] == pytest.approx(2e-5, rel=0.05)
    assert info["rp_ohm"] == pytest.approx(45, rel=0.05)
    assert 46 in info["downweighted_rows_1based"]
    assert len(plots) == 3
    for invalid in (
        {"alpha": 0},
        {"imaginary": "unknown"},
        {"tau_seconds": [1, 0]},
        {"points": True},
    ):
        with pytest.raises(ValueError):
            derive(spec | invalid, names, data)
    with pytest.raises(ValueError):
        derive(spec, names, data[[0] * 20])


def test_nonlinear_exact_shap_and_provided():
    samples = np.array([[1.0, 3.0], [4.0, 2.0]])
    ref = np.zeros((2, 2))
    phi, base, pred = exact_shap(lambda x: x[:, 0] * x[:, 1], samples, ref)
    np.testing.assert_allclose(phi, [[1.5, 1.5], [4, 4]])
    np.testing.assert_allclose(phi.sum(axis=1) + base, pred)
    data = np.column_stack([samples, phi, base, pred])
    names = ["A", "B", "phi1", "phi2", "base", "pred"]
    spec = {
        "mode": "shap",
        "method": "provided",
        "features": names[:2],
        "contributions": {"A": "phi1", "B": "phi2"},
        "prediction": "pred",
        "base_column": "base",
        "axes": ["Contribution", "Level"],
    }
    plots, info = derive(spec, names, data)
    assert info["max_additivity_error"] == 0
    np.testing.assert_array_equal(plots[0][2][:, 0], phi[:, 0])
    data[0, -1] += 1
    with pytest.raises(ValueError, match="additivity"):
        derive(spec, names, data)
    with pytest.raises(ValueError):
        exact_shap(lambda x: x, samples, ref)
    with pytest.raises(ValueError):
        exact_shap(lambda x: x, np.zeros((2, 13)), np.zeros((3, 13)))


def test_asymmetric_weighted_peak_and_guards():
    x = np.linspace(-10, 10, 1001)
    sigma = np.where(x < 0, 0.5, 0.8)
    y = np.exp(-0.5 * (x / sigma) ** 2)
    names = ["x", "y", "s"]
    job = {
        "mode": "peaks",
        "baseline": "zero",
        "x": "x",
        "y": "y",
        "sigma_column": "s",
        "model": "split_gaussian",
        "peaks": [
            {
                "name": "P",
                "area": [0, 1, 10],
                "center": 0,
                "fwhm": [0.1, 1, 4],
                "right_fwhm": [0.1, 1, 4],
            }
        ],
        "axes": ["x", "y"],
        "residual_axis": "residual",
    }
    _, info = derive(job, names, np.column_stack([x, y, np.ones_like(x)]))
    assert info["parameters"]["P"]["area"] == pytest.approx(np.sqrt(np.pi / 2) * 1.3)
    assert info["reduced_chi_square"] < 1e-14
    spike = y.copy()
    spike[500] += 30
    _, _, _, robust = deconvolve(
        x, spike, job | {"loss": "huber", "loss_scale": 0.02}, sigma=np.ones_like(x)
    )
    assert robust["parameters"]["P"]["area"] == pytest.approx(
        np.sqrt(np.pi / 2) * 1.3, rel=0.002
    )
    assert robust["reduced_chi_square"] is None
    with pytest.raises(ValueError):
        deconvolve(x, y, job, sigma=np.zeros_like(x))
    with pytest.raises(ValueError):
        deconvolve(x, y, job | {"loss": "huber"})
    for tie in ({"tie": "A"}, {"tie": "P", "scale": -1}, {"tie": "P", "offset": 12}):
        p = job["peaks"][0] | {"name": "Q", "center": tie}
        with pytest.raises(ValueError):
            deconvolve(x, y, job | {"peaks": [*job["peaks"], p]})
