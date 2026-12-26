# SPDX-License-Identifier: MIT
"""Regression for real measured coordinates, not just the matrix Z shape or min/max."""
import csv
from fractions import Fraction
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG / "scripts"))
from origin_distributions import linear_matrix_axis, matrix
from origin_native import verify_table
from scientific_ppt import run_request

Q = "按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"


@pytest.mark.parametrize("mode", ["map", "phase_map"])
@pytest.mark.parametrize("physical_units", [False, True])
@pytest.mark.parametrize("regular", [False, True])
def test_true_cli_matrix_location_is_unit_invariant(tmp_path, mode, physical_units, regular):
    source, config, out = (tmp_path/n for n in ("raw.csv", "jobs.json", "out"))
    if mode == "map":
        xx = [0, 40 if regular else 10, 80]
        # Decimal text is exact: same three physical delays, expressed in fs or seconds.
        x = [f"{v}e-15" if physical_units else str(v) for v in xx]
        y = ["1.5", "1.6", "1.7"]
        titles = ["Delay (s)" if physical_units else "Delay (fs)", "Energy (eV)"]
    else:
        yy = [0, 55 if regular else 20, 110]
        x = ["15", "25", "35"]
        y = [f"{v}e-14" if physical_units else f"{v/100:g}" for v in yy]
        titles = ["Temperature (°C)", "Concentration (mol/L)" if physical_units else "Concentration (pmol/L)"]
    # Keep an independently known off-diagonal control also, to expose an X/Y swap.
    indices = [(2, 1), (1, 1), (2, 0), (0, 1), (1, 2), (0, 0), (2, 2), (1, 0), (0, 2)]
    values = [[int(i == j == 1) if mode == "phase_map" else 100 if i == j == 1 else 3*j+i
               for i in range(3)] for j in range(3)]
    with source.open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["x", "y", "z"])
        for i, j in indices:
            w.writerow([x[i], y[j], values[j][i]])
    job = dict(id="Map", mode=mode, source=source.name, x="x", y="y", z="z", axes=titles)
    if mode == "phase_map":
        job["phases"] = ["alpha", "beta"]
    config.write_text(json.dumps({"jobs": [job]}))
    source_bytes, config_bytes = source.read_bytes(), config.read_bytes()
    state = run_request(Q, sources=[config], destination=out)
    assert (source.read_bytes(), config.read_bytes()) == (source_bytes, config_bytes)
    if not regular:
        assert state["status"] == "failed" and "uniformly spaced" in str(state["nodes"])
        assert not out.exists()
        return
    assert state["status"] == "succeeded"
    panel = json.loads((out/"request.json").read_text())["figures"][0]["panels"][0]
    assert panel["axes"] == titles and panel["kind"] == "contour"
    with (out/panel["source"]).open() as f:
        assert [[float(v) for v in r] for r in csv.reader(f)] == values
    # Origin's first/last coordinates label the cell centers, not bin boundaries.
    for i, axis in enumerate([x, y]):
        start, stop = [Fraction(str(v)) for v in panel["xymap"][2*i:2*i+2]]
        assert [start, (start+stop)/2, stop] == list(map(Fraction, axis))


@pytest.mark.parametrize("axis", [[0, 0, 2e-15], [0, -1e-15, 2e-15], [0, np.inf, 2], [0, np.nan, 2]])
def test_close_repeated_reversed_and_nonfinite_never_form_an_ascending_axis(axis):
    with pytest.raises(ValueError, match="uniformly spaced"):
        matrix(["x", "y"], [[1, 2, 3], [4, 5, 6]], x=axis)


@pytest.mark.parametrize("scale", [1e-15, 1., 1e12])
def test_grid_registration_tolerance_scales_with_a_cell_not_axis_units(scale):
    assert linear_matrix_axis(np.array([0., 1.+4e-8, 2.])*scale)
    assert not linear_matrix_axis(np.array([0., 1.+4e-6, 2.])*scale)


def test_small_per_step_drift_cannot_accumulate_beyond_grid_registration():
    x = np.r_[0, np.cumsum(np.r_[np.ones(50), np.full(50, 1.00000008)])]
    assert np.allclose(np.diff(x), 1, rtol=1e-7, atol=0)
    assert not linear_matrix_axis(x)
    from origin_operando import operando
    spec = dict(x="x", series=["a", "b"], conditions=[0, 1], condition_axis="T (s)",
                axes=["Position", "Intensity"], heatmap=True)
    raw = {"x": x[::-1], "a": np.arange(len(x)), "b": np.arange(len(x))*2}
    rows, result = operando(spec, raw.__getitem__)
    assert len(rows) == 1 and result["map"] == "omitted_nonuniform_or_repeated_coordinates"
    assert np.array_equal(rows[0][2][:, 0], x[::-1])


@pytest.mark.parametrize("expected, actual, ok", [
    ([0., 8e-14, 1.5, 1.7], [0., 8e-14, 1.5, 1.7], True),
    ([0., 8e-14, 1.5, 1.7], [0., 0., 1.5, 1.7], False),
    ([0., 8e-14, 1.5, 1.7], [4e-15, 8.4e-14, 1.5, 1.7], False),
    ([15., 35., 0., 1.1e-12], [15., 35., 6e-13, 5e-13], False),
    ([1e7, 1e7+4e-6, 0, 1], [1e7+2e-6, 1e7+6e-6, 0, 1], False),
    ([0., 1., 0., 1.], [0., 1.+2e-16, 0., 1.], True),
    ([0., 1., 0., 1.], [0., np.nan, 0., 1.], False),
])
def test_readback_checks_actual_coordinates_even_if_z_is_identical(expected, actual, ok):
    data = np.arange(15.).reshape(3, 5)
    # Sheet API boundary only. This is not a claim to have opened Origin.
    sheet = SimpleNamespace(xymap=actual, to_np2d=lambda: data.copy())
    op = SimpleNamespace(find_sheet=lambda kind, name: sheet if (kind, name)==("m", "[PanelData]1") else None)
    args = op, Path("frozen-matrix.csv"), dict(id="map", kind="contour", xymap=expected), data
    if ok:
        assert verify_table(*args)["shape"] == [3, 5]
    else:
        with pytest.raises(ValueError, match="matrix coordinates"):
            verify_table(*args)


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("SPI_TEST_PRIVATE_ORIGIN") != "1",
                    reason="requires explicitly authorized private Windows OriginPro")
def test_private_origin_reopens_true_small_unit_matrix_without_losing_grid(tmp_path):
    from origin_native import prepare, reopen
    from origin_session import origin_session

    csv_path = tmp_path/"map.csv"
    csv_path.write_text("1,2,3\n4,100,6\n7,8,9\n")
    project = tmp_path/"time.opju"
    panel = dict(id="time", kind="contour", heatmap=True, axes=["Delay (s)", "Energy (eV)"],
                 xymap=[0., 8e-14, 1.5, 1.7])
    with origin_session() as op:
        graph, _ = prepare(op, panel, csv_path, project, {}, {}, native_only=True)
        reopen(op, project, graph.name)
        actual = verify_table(op, csv_path, panel, return_values=True)
        assert actual[1, 1] == 100
        lo, hi, ylo, yhi = op.find_sheet("m", "[PanelData]1").xymap
        assert (lo+hi)/2 == pytest.approx(4e-14, rel=1e-12, abs=0)
        assert (ylo+yhi)/2 == pytest.approx(1.6)
    assert project.is_file()
