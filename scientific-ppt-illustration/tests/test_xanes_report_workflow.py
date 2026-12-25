# SPDX-License-Identifier: MIT
import hashlib
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import plan_request, run_request
from origin_spectra import raw_xanes_report


READ = "只核对这份 XANES 原始数据的吸收边，给我分析报告"


def data(path, header, unit=1):
    energy = np.linspace(8940, 9050, 461)
    y = .15 + .5 * (1 + np.tanh((energy - 8979) / .95))
    np.savetxt(path, np.stack([energy/unit, y], axis=1), delimiter=",", header=header, comments="")
    return path


def test_natural_raw_report_preserves_names_units_and_data(tmp_path):
    filename = data(tmp_path / "cu.csv", "Energy (keV),Cu foil absorption", 1000)
    before = filename.read_bytes()
    assert plan_request("帮我看看这条 XANES 的吸收边在哪里？", sources=[filename])["route"]["route"] == "xanes_report"
    state = run_request(READ, sources=[filename])
    assert state["status"] == "succeeded"
    node = state["artifacts"]["result_1"]
    d = node["metadata"]["report"]
    assert node["path"] is None and node["metadata"]["host_started"] is False
    assert node["metadata"]["completion_claim"] == "numerical_report_only"
    assert d["edge_eV"] == pytest.approx(8979, abs=.25)
    assert d["recommended_lens_region"][0] < d["edge_eV"] < d["recommended_lens_region"][1]
    assert d["source_rows"] == 461 and d["columns"] == ["Energy (keV)", "Cu foil absorption"]
    assert d["analysis_unit"] == "eV" and d["energy_scale_to_eV"] == 1000
    assert hashlib.sha256(before).hexdigest() == d["source_sha256"]
    assert filename.read_bytes() == before and list(tmp_path.iterdir()) == [filename]


def test_headerless_requires_roles_but_explicit_declaration_preserves_first_row(tmp_path):
    f = data(tmp_path / "foil.txt", "")
    for suffix in ("", "，横轴单位为 eV"):
        assert run_request(READ + suffix, sources=[f])["status"] == "failed"
    r = run_request(READ + "；横轴单位为 eV，第二列为吸收信号，不启动 Origin。", sources=[f])
    assert r["artifacts"]["result_1"]["metadata"]["report"]["source_rows"] == 461


@pytest.mark.parametrize("header,req", [
    ("Time(s),Intensity", READ), ("Energy_eV,I0", READ + "，第二列为吸收信号"),
    ("Energy_keV,mu", READ + "，横轴单位为 eV"),
    ("Energy_eV,mu,secondSample", READ),  # entire missing series, not a one-sample measurement
])
def test_unbound_or_contradictory_measurements_cannot_yield_report(tmp_path, header, req):
    f = data(tmp_path / "raw.csv", header)
    assert run_request(req, sources=[f])["status"] == "failed"


def test_raw_report_does_not_swallow_other_tasks_or_allow_changed_file(tmp_path):
    f = data(tmp_path / "raw.csv", "Energy_eV,Absorption")
    for text in (READ + "并重绘 PPT", READ + "，横轴单位为 meV", READ + "比较标准样", READ + "并创建放大圈",
                 "不要分析 XANES 的吸收边", READ + "，在 8974 至 8982 eV 内定位"):
        assert plan_request(text, sources=[f])["route"]["route"] != "xanes_report"
    with pytest.raises(ValueError, match="changed"):
        raw_xanes_report(f, expected_sha256="0" * 64)
    # Never parse a screenshot or an unselected multi-sheet workbook as XY.
    f = tmp_path / "raw.png"; f.write_bytes(b"not numerical data")
    assert run_request(READ, sources=[f])["status"] == "failed"


@pytest.mark.parametrize("descending", [False, True])
def test_blended_peaks_on_long_continuum_do_not_borrow_a_distant_halfheight_crossing(tmp_path, descending):
    x = np.arange(-35., 490., .2)
    edge = 1 / (1 + np.exp(-np.minimum(x, 50) / .7))
    continuum = .9 / (1 + np.exp(-(x-14) / 2)) * np.exp(-np.maximum(x-35, 0) / 250)
    y = edge + continuum + .29*np.exp(-.5*((x-26)/2.1)**2) + .33*np.exp(-.5*((x-35)/2.2)**2)
    table = np.column_stack([9000+x, y])
    f = tmp_path / "blended.csv"
    np.savetxt(f, table[::-1] if descending else table, delimiter=",", header="Energy_eV,Absorption", comments="")
    state = run_request("只分析 XANES 白线宽度和推荐放大区间，不启动 Origin", sources=[f])
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    wl = report["analysis"]["white_line"]
    assert wl["energy"] == pytest.approx(9035, abs=.25)
    assert wl["fwhm"] is None and 4. < wl["width_half_prominence_eV"] < 7.
    assert "display only" in report["region_reason"]
    lo, hi = report["recommended_lens_region"][:2]
    assert lo < wl["energy"] < hi and hi-lo == pytest.approx(2*wl["width_half_prominence_eV"], abs=.002)


def test_width_of_isolated_peak_can_cross_selection_window_and_nopeak_refuses():
    from origin_spectra import analyze_xanes, xanes_zoom
    x = np.arange(-30., 75., .1)
    step = 1/(1+np.exp(-x/.7))
    y = step + .6 * np.exp(-4*np.log(2)*((x-30)/6.)**2)
    # Window selects the apex; the physical right half-height crossing
    # sits outside that window but both sides are measured and isolated.
    cfg = {"near_edge_width": 32., "smoothing": 0}
    wl = analyze_xanes(x, y, cfg)["white_line"]
    assert wl["fwhm_status"] == "resolved_local_half_height"
    # Smooth-step plateau is ~1; the workflow reports a measured baseline,
    # not the analytical continuum. Evaluate the Gaussian at that stated level.
    halfheight = (wl["local_baseline"] + wl["mu"]) / 2
    expected = 6 * np.sqrt(np.log(.6/(halfheight-1.))/np.log(2))
    assert wl["fwhm"] == pytest.approx(expected, abs=.02)
    assert wl["fwhm"] == pytest.approx(6., rel=.05)
    assert wl["fwhm_crossings_eV"][0] < 32 < wl["fwhm_crossings_eV"][1]
    with pytest.raises(ValueError, match="No near-edge maximum"):
        xanes_zoom(x, step, {"question": "white_line"})
    # A scan ending before the peak never obtains a fabricated width.
    keep = x <= 29
    with pytest.raises(ValueError, match="No near-edge maximum"):
        xanes_zoom(x[keep], y[keep], {"question": "white_line", "smoothing": 0})
