# SPDX-License-Identifier: MIT
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_analysis import derive
from origin_native import table
from origin_operando import operando


def spec(**options):
    return {
        "mode": "operando",
        "x": "shift",
        "series": ["a", "b", "c"],
        "axes": ["Shift (cm⁻¹)", "Intensity (a.u.)"],
        "condition_axis": "Time (s)",
        "conditions": [20, 10, 0],
        "baseline": "zero",
        "bands": [{"name": "Peak", "range": [0, 4]}],
        **options,
    }


def data():
    return {
        "shift": np.arange(4, -1, -1),
        "a": [1, 2, 4, 2, 1],
        "b": [1, 2, 4, 5, 1],
        "c": [1, 4, 3, 1, 1],
    }


def test_map_order_and_roundtrip(tmp_path):
    columns = data()
    graphs, r = operando(spec(), columns.__getitem__)
    assert [g[0] for g in graphs] == ["", "_map", "_area", "_position"]
    assert graphs[0][3]["reverse_x"]
    np.testing.assert_equal(graphs[0][2][:, 0], columns["shift"])
    assert graphs[1][3]["heatmap"] and graphs[1][3]["xymap"] == [0, 4, 0, 20]
    np.testing.assert_equal(graphs[1][2][0], columns["c"][::-1])
    assert [v["position"] for v in r["bands"]["Peak"]] == [2, 1, 3]
    for suffix, h, a, panel in graphs:
        path = tmp_path / f"trial{suffix}.csv"
        with path.open("w", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            if h:
                writer.writerow(h)
            writer.writerows(a)
        _, values = table(path, panel)
        assert np.isfinite(values).all()
        json.dumps(panel, allow_nan=False)
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("q", [[2, 3, 9], [1, 1, 2], [2, 4, 2]])
def test_no_interpolation(q):
    graphs, info = operando(spec(conditions=q), data().__getitem__)
    assert info["map"].startswith("omitted")
    assert [g[0] for g in graphs] == ["", "_area", "_position"]
    assert [row[0] for row in graphs[1][2]] == q
    assert graphs[1][3]["curves"][0]["kind"] == "scatter"


def test_real_grid_and_baseline_uncertainty():
    columns = data()
    x = np.array([0.0, 0.7, 2.0, 3.1, 4.0])
    uncertainty = np.array([0.1, 0.2, 0.3, 0.4, 0.5])
    y = np.array([1.0, 2.0, 6.0, 3.0, 2.0])
    columns.update(shift=x, a=y, s=uncertainty)
    job = spec(
        baseline="endpoints",
        bands=[{"name": "Peak", "range": [0.2, 3.8]}],
        sigma_columns=["s"] * 3,
    )
    _, r = operando(job, columns.__getitem__)
    assert r["map"].startswith("omitted")

    def independent_integral(sample):
        t = np.r_[0.2, x[1:-1], 3.8]
        v = np.interp(t, x, sample)
        return np.sum(np.diff(t) * (v[1:] + v[:-1]) / 2) - 3.6 * (v[-1] + v[0]) / 2

    result = r["bands"]["Peak"][0]
    assert result["signed_area"] == pytest.approx(independent_integral(y))
    assert result["area_se"] == pytest.approx(
        np.linalg.norm([independent_integral(row) for row in np.diag(uncertainty)])
    )
    assert result["position"] == 2


def test_negative_peaks_ambiguous_and_flat():
    columns = data()
    columns.update(a=[2, 1, 0, 1, 2], b=[2, 0, 0, 1, 2], c=[2, 2, 2, 2, 2], ref=[2] * 5)
    job = spec(
        baseline="column",
        baseline_column="ref",
        bands=[{"name": "Dip", "range": [0, 4], "polarity": "negative"}],
        sigma=1,
    )
    graphs, r = operando(job, columns.__getitem__)
    values = r["bands"]["Dip"]
    assert [d["status"] for d in values] == ["resolved", "tied_extrema", "no_contrast"]
    assert values[0]["signed_area"] == -4
    assert values[0]["area_se"] == pytest.approx(np.sqrt(3.5))
    assert values[1]["position"] is None
    assert graphs[-1][2][0] == (20, 2)
    assert graphs[-1][3]["curves"][0]["missing"] == "gap"
    assert graphs[0][2][0, 1] == 2


def test_no_false_positions():
    columns = data()
    columns.update(a=[1, 2, 3, 4, 5], b=[1] * 5, c=[2] * 5)
    graphs, r = operando(spec(), columns.__getitem__)
    assert r["bands"]["Peak"][0]["status"] == "window_boundary"
    assert "_position" not in [g[0] for g in graphs]


@pytest.mark.parametrize(
    "bad",
    [
        {"conditions": [1, 2]},
        {"conditions": [0, 1, np.nan]},
        {"series": ["a", "b", "b"]},
        {"sigma": -1},
        {"baseline": "guess"},
        {"bands": [{"name": "K", "range": [1, 5]}]},
    ],
)
def test_invalid(bad):
    with pytest.raises(ValueError):
        operando(spec(**bad), data().__getitem__)


def analysis(mode, columns, **params):
    _, result = derive(
        {"mode": mode, "axes": ["x", "y"], **params},
        list(columns),
        np.column_stack(list(columns.values())).astype(float),
    )
    json.dumps(result, allow_nan=False)
    return result


def test_inverse_calibration_and_range():
    r = analysis(
        "calibration",
        {"x": [0, 1, 2, 3], "y": [4, 3, 2, 1]},
        x="x",
        y="y",
        responses={"in": 2.5, "out": 5},
    )
    assert r["inverse"]["in"]["x"] == pytest.approx(1.5)
    assert r["inverse"]["out"] == {"x": None, "outside_calibration": True}
    assert r["slope_ci95"] == pytest.approx([-1, -1])
    assert r["residual_sd"] == pytest.approx(0)


def test_electrochemical_metrics():
    rpm = np.array([400, 900, 1600, 2500])
    current = -1 / (0.3 * (rpm * 2 * np.pi / 60) ** (-0.5) + 0.2)
    assert analysis("kl", {"rpm": rpm, "j": current}, rpm="rpm", current="j")[
        "kinetic_current_magnitude"
    ] == pytest.approx(5)
    r = analysis(
        "rrde",
        {"x": [1, 2, 3], "d": [-3, -3, -3], "r": [0.5, 2, 0]},
        x="x",
        disk="d",
        ring="r",
        collection=0.5,
    )
    assert r["outside_two_four_e_rows"] == [1]
    assert r["peroxide_pct"][1] > 100
    r = analysis(
        "mott", {"x": [0, 1, 2], "c": 1 / np.sqrt([1, 3, 5])}, x="x", capacitance="c"
    )
    assert r["x_intercept"] == pytest.approx(-0.5)


def test_scaled_xanes_and_reverse_edge():
    a = np.exp(-np.arange(6)) * 1e-10
    b = a[::-1]
    r = analysis(
        "xanes_lcf",
        {"x": np.arange(6), "a": a, "b": b, "y": 0.1 * a + 0.9 * b},
        x="x",
        y="y",
        series=["a", "b"],
    )
    assert r["fractions"]["a"] == pytest.approx(0.1, abs=1e-6)
    x = np.arange(8, -1, -1)
    r = analysis(
        "xanes_edge",
        {"x": x, "a": np.tanh(x - 4), "b": np.tanh(x - 5)},
        x="x",
        series=["a", "b"],
        conditions=[2, 3],
        window=[1, 7],
    )
    assert r == {"a": 4, "b": 5}
    with pytest.raises(ValueError, match="Ambiguous"):
        analysis(
            "peak_track",
            {"x": x, "a": x, "b": x},
            x="x",
            series=["a", "b"],
            conditions=[2, 3],
            window=[1, 7],
        )


def test_no_chromatographic_nuclear_quantitation():
    with pytest.raises(ValueError, match="NMR"):
        analysis(
            "chromatogram",
            {"x": [1, 2, 3], "y": [1, 1, 1]},
            x="x",
            y="y",
            regions={"a": [1, 2], "b": [2, 3]},
            nuclei={"a": 1, "b": 1},
            standard="a",
            standard_mmol=1,
        )
