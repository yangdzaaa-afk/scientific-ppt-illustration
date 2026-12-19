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


def test_gitt_diffusion_reports_explicit_pulse_coefficients():
    tau = np.array([600.0, 900.0])
    steady = np.array([0.01, 0.02])
    transient = np.array([0.1, 0.2])
    values = np.column_stack([tau, steady, transient])
    job = {
        "mode": "gitt_diffusion",
        "duration_s": "duration",
        "delta_steady_v": "steady",
        "delta_transient_v": "transient",
        "active_mass_g": 0.01,
        "molar_mass_g_mol": 100.0,
        "molar_volume_cm3_mol": 20.0,
        "area_cm2": 1.5,
        "axes": ["Pulse number", "D (cm² s⁻¹)"],
    }
    plots, info = derive(job, ["duration", "steady", "transient"], values)
    expected = 4 / (np.pi * tau) * (0.01 * 20 / (100 * 1.5)) ** 2 * (
        steady / transient
    ) ** 2
    np.testing.assert_allclose(info["diffusion_cm2_s"], expected)
    np.testing.assert_allclose(plots[0][2][:, 1], expected)


def test_spectral_metrics_integrate_declared_raman_bands():
    x = np.linspace(100, 200, 101)
    y = 2 + 0.2 * (x - 100) / 100
    y += np.exp(-0.5 * ((x - 130) / 5) ** 2)
    y += 0.5 * np.exp(-0.5 * ((x - 170) / 7) ** 2)
    raw = np.column_stack([x, y])
    job = {
        "mode": "spectral_metrics",
        "x": "shift",
        "y": "intensity",
        "baseline": "endpoints",
        "bands": [
            {"name": "A", "range": [110, 150]},
            {"name": "B", "range": [150.5, 190]},
        ],
        "ratios": [{"numerator": "A", "denominator": "B"}],
        "axes": ["Raman shift (cm⁻¹)", "Intensity (a.u.)"],
    }
    plots, info = derive(job, ["shift", "intensity"], raw)
    a, b = info["bands"]["A"], info["bands"]["B"]
    assert a["maximum_position"] == pytest.approx(130)
    assert b["maximum_position"] == pytest.approx(170)
    assert a["area"] > b["area"]
    assert a["fwhm"] == pytest.approx(2.35482 * 5, rel=0.03)
    assert info["area_ratios"]["A/B area ratio"] == pytest.approx(a["area"] / b["area"])
    assert plots[0][2].shape == (101, 2)


def test_spectral_metrics_reject_overlapping_windows():
    job = {
        "mode": "spectral_metrics",
        "x": "x",
        "y": "y",
        "baseline": "zero",
        "bands": [
            {"name": "A", "range": [1, 7]},
            {"name": "B", "range": [5, 9]},
        ],
        "axes": ["Shift", "Intensity"],
    }
    with pytest.raises(ValueError, match="overlap"):
        derive(job, ["x", "y"], np.column_stack([np.arange(10.0), np.ones(10)]))


def test_quantitative_spectroscopy_and_gitt_flow_through_analyze(tmp_path):
    np.savetxt(
        tmp_path / "gitt.csv",
        [[600, 0.01, 0.1], [900, 0.02, 0.2]],
        delimiter=",",
        header="duration_s,delta_Es_V,delta_Et_V",
        comments="",
    )
    x = np.linspace(100, 200, 101)
    y = 2 + np.exp(-0.5 * ((x - 150) / 6) ** 2)
    np.savetxt(
        tmp_path / "raman.csv",
        np.column_stack([x, y]),
        delimiter=",",
        header="shift,intensity",
        comments="",
    )
    config = {
        "jobs": [
            {
                "id": "gitt",
                "mode": "gitt_diffusion",
                "source": "gitt.csv",
                "duration_s": "duration_s",
                "delta_steady_v": "delta_Es_V",
                "delta_transient_v": "delta_Et_V",
                "active_mass_g": 0.01,
                "molar_mass_g_mol": 100.0,
                "molar_volume_cm3_mol": 20.0,
                "area_cm2": 1.5,
                "axes": ["Pulse", "D (cm² s⁻¹)"],
            },
            {
                "id": "raman",
                "mode": "spectral_metrics",
                "source": "raman.csv",
                "x": "shift",
                "y": "intensity",
                "baseline": "endpoints",
                "bands": [{"name": "A", "range": [120, 180]}],
                "axes": ["Raman shift (cm⁻¹)", "Intensity (a.u.)"],
            },
        ]
    }
    jobfile = tmp_path / "jobs.json"
    jobfile.write_text(json.dumps(config), encoding="utf-8")
    output = tmp_path / "analysis"
    analyze(jobfile, output)
    report = json.loads((output / "analysis.json").read_text(encoding="utf-8"))
    request = json.loads((output / "request.json").read_text(encoding="utf-8"))
    assert report["gitt"]["results"]["pulses"] == 2
    assert report["raman"]["results"]["bands"]["A"]["area"] > 0
    assert [panel["id"] for panel in request["figures"][0]["panels"]] == [
        "gitt",
        "raman",
    ]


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
