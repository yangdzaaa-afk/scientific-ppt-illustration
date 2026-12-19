# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_analysis import analyze, derive
from origin_native import table


def process(root, job, headers, values):
    raw = root / "raw.csv"
    np.savetxt(raw, values, delimiter=",", header=headers, comments="")
    config = root / "jobs.json"
    config.write_text(json.dumps({"jobs": [dict(job, id="trial", source=raw.name)]}))
    output = root / "out"
    analyze(config, output)
    panels = json.loads((output / "request.json").read_text("utf8"))["figures"][0][
        "panels"
    ]
    report = json.loads((output / "analysis.json").read_text("utf8"))["trial"][
        "results"
    ]
    return {p["id"]: (p, table(output / p["source"], p)[1]) for p in panels}, report


def spectrum(**params):
    return dict(
        dict(
            mode="spectral_metrics",
            x="x",
            y="y",
            axes=["Wavenumber (cm⁻¹)", "Absorbance"],
            baseline="zero",
            bands=[{"name": "A", "range": [0, 5]}],
        ),
        **params,
    )


@pytest.mark.parametrize("direction", [1, -1])
@pytest.mark.parametrize("polarity", ["negative", "positive"])
def test_irregular_triangular_band(direction, polarity):
    # Triangle of height 5, with vertices at x=0.5, 2 and 8.5.
    x = np.array([0, 1, 1.5, 2, 2.7, 3, 5, 7, 9])[::direction]
    sign = 1 if polarity == "positive" else -1
    y = 1.5 + 0.02 * x + sign * 5 * np.minimum((x - 0.5) / 1.5, (8.5 - x) / 6.5)
    raw = np.column_stack([x, y])
    job = spectrum(
        baseline="endpoints",
        bands=[dict(name="A", range=[0.5, 8.5], polarity=polarity)],
    )
    plots, info = derive(job, ["x", "y"], raw.copy())
    np.testing.assert_array_equal(plots[0][2], raw)
    assert plots[0][3]["reverse_x"] == (direction == -1)
    metrics = info["bands"]["A"]
    assert metrics["area"] == pytest.approx(20)
    assert metrics["signed_area"] == pytest.approx(20 * sign)
    assert metrics["centroid_position"] == pytest.approx(11 / 3)
    assert metrics["maximum_position"] == 2
    assert metrics["fwhm"] == pytest.approx(4)


@pytest.mark.parametrize(
    ("y", "status"),
    [
        ([0, 1, 3, 3, 2, 1], "tied_extrema"),
        ([0, 1, 2, 3, 4, 5], "window_boundary"),
        ([1, 1, 1, 1, 1, 1], "no_contrast"),
    ],
)
def test_ambiguous_peaks(y, status):
    _, info = derive(spectrum(), ["x", "y"], np.column_stack([np.arange(6), y]))
    result = info["bands"]["A"]
    assert result["maximum_position"] is None and result["fwhm"] is None
    assert result["position_status"] == result["fwhm_status"] == status


def test_band_bounds_are_coordinates():
    data = np.column_stack([np.arange(12), np.ones(12)])
    for intervals in [[[-0.5, 6]], [[0, 5.8], [5.6, 11]]]:
        with pytest.raises(ValueError):
            derive(
                spectrum(
                    bands=[dict(name=str(i), range=v) for i, v in enumerate(intervals)]
                ),
                ["x", "y"],
                data,
            )


def test_operando_map_preserves_grid_and_exports_area_errors(tmp_path):
    x = np.array([9, 7, 5, 3, 2, 1, 0])
    y = np.array([0, 2, 4, 8, 5, 3, 0])
    data = np.column_stack([x, y, 2 * y, 0.1 * x])
    bands = [dict(name="A", range=[0.5, 8]), dict(name="B", range=[0, 3])]
    job = dict(
        mode="operando",
        x="x",
        series=["a", "b"],
        conditions=[20, 10],
        condition_axis="Time (s)",
        axes=["Shift (cm⁻¹)", "Intensity (a.u.)"],
        baseline="endpoints",
        sigma_columns=["s", "s"],
        bands=bands,
        map_grid=[1, 7, 7],
    )
    panels, report = process(tmp_path, job, "x,a,b,s", data)
    _, raw = panels["trial"]
    np.testing.assert_array_equal(raw, data[:, [0, 1, 0, 2]])
    panel, values = panels["trial_map"]
    assert panel["xymap"] == [1, 7, 10, 20] and panel["reverse_x"]
    np.testing.assert_allclose(
        values[0], np.interp(np.arange(1, 8), x[::-1], 2 * y[::-1])
    )
    panel, values = panels["trial_area"]
    for label, col in zip(("A", "B"), panel["column_map"], strict=True):
        assert col["yerr"] >= 0
        np.testing.assert_array_equal(values[:, col["x"]], [20, 10])
        np.testing.assert_allclose(
            values[:, col["yerr"]], [v["area_se"] for v in report["bands"][label]]
        )
    _, one = derive(
        spectrum(baseline="endpoints", sigma_column="s", bands=bands[:1]),
        ["x", "y", "z", "s"],
        data,
    )
    assert one["bands"]["A"]["area_se"] == pytest.approx(values[0, 2])
    assert one["bands"]["A"]["area"] == pytest.approx(values[0, 1])


def test_ols_native_binding_preserves_duplicates(tmp_path):
    data = np.array([[4, 9], [0, 1], [2, 5.2], [2, 4.8], [1, 3]])
    job = dict(
        mode="calibration",
        x="c",
        y="response",
        axes=["Concentration (mM)", "Intensity"],
        responses={"max": 9.0},
    )
    panels, info = process(tmp_path, job, "c,response", data)
    panel, values = panels["trial"]
    assert panel["axes"] == job["axes"]
    np.testing.assert_array_equal(values[:, :2], data)
    np.testing.assert_array_equal(values[:, 2], np.sort(data[:, 0]))
    np.testing.assert_allclose(values[:, 3], 2 * values[:, 2] + 1)
    assert info["inverse"]["max"]["x"] == pytest.approx(4)


def test_rrde_distinct_total_current_units():
    job = dict(
        mode="rrde",
        x="v",
        disk="d",
        ring="r",
        axes=["Potential (V vs. RHE)", "n"],
        collection=0.5,
        disk_unit="mA",
        ring_unit="µA",
    )
    data = np.array([[0.3, -3, 500], [0.2, -1, 0]])
    plots, r = derive(job, ["v", "d", "r"], data)
    assert r["n"] == pytest.approx([3, 4])
    assert r["peroxide_pct"] == pytest.approx([50, 0])
    assert plots[1][3]["axes"][1] == "H₂O₂ selectivity (%)"
    for bad in ({"disk_unit": "mA/cm²"}, {"ring": "d"}, {"collection": 1.5}):
        with pytest.raises(ValueError):
            derive(job | bad, ["v", "d", "r"], data)


def test_gitt_voltage_axis_and_model():
    data = np.array([[600, 0.01, 0.05, 3.2], [300, -0.01, -0.05, 3.1]])
    job = dict(
        mode="gitt_diffusion",
        duration_s="t",
        delta_steady_v="s",
        delta_transient_v="d",
        area_cm2=1.5,
        active_mass_g=0.01,
        molar_volume_cm3_mol=20,
        molar_mass_g_mol=100,
    )
    keys = ["t", "s", "d", "v"]
    base, info = derive(job, keys, data)
    assert "Weppner" in info["model"] and "cm²" in base[0][3]["axes"][1]
    plots, _ = derive(
        job | dict(x="v", axes=["Voltage (V)", "D (cm² s⁻¹)"]), keys, data
    )
    np.testing.assert_allclose(plots[0][2][:, 0], data[:, 3])
    assert plots[0][2][1, 1] == pytest.approx(2 * plots[0][2][0, 1], abs=1e-19)


def test_eis_capacitive_model_rejects_wrong_sign():
    job = dict(
        mode="eis_fit",
        frequency="f",
        real="r",
        imag="z",
        imaginary="Im",
        circuit="Rs+(Rct||C)",
        initial=dict(Rs=1, Rct=10, C=0.01),
    )
    with pytest.raises(ValueError, match="capacitive"):
        derive(
            job,
            ["f", "r", "z"],
            np.column_stack([np.arange(1, 6), np.arange(5), np.ones(5)]),
        )
