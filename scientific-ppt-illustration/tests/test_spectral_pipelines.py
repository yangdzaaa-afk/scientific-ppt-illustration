# SPDX-License-Identifier: MIT
"""Chained user commands: XANES region -> Origin magnifier, raw XRD scan -> screening -> Origin plot."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from route_support import task_parameters  # noqa: E402
from scientific_ppt import plan_request, route, run_request  # noqa: E402

XANES_REQUEST = "把 Ag K-edge XANES 近边区域放大，保留 Origin 原生联动"
XRD_REQUEST = "读取原始 XRD 数据，自动识别物相并生成带晶面标注和参考棒图的 Origin 工程"


def _xanes_curve():
    from test_spectra_analysis import cu_xanes
    x = np.arange(8940.0, 9080.0, 0.25)
    return x, cu_xanes(x)


def test_xanes_request_carries_automatic_region_pipeline():
    result = route(XANES_REQUEST)
    assert result["route"] == "origin_lens"
    pipeline = result["parameters"]["magnification"]["pipeline"]
    assert pipeline["auto_region"] is True
    assert pipeline["builder"] == "origin_lens.magnify_from_data"
    assert pipeline["question"] in {"overall", "white_line", "edge_shift", "feature", "difference"}
    assert "origin_spectra.xanes_zoom" in pipeline["handoff"]
    assert "origin_lens.window_for_region" in pipeline["handoff"]
    # the scientific question changes the chained zoom, not a fixed geometry
    assert route("把 Cu K-edge XANES 白线放大，保留 Origin 联动")["parameters"]["magnification"]["pipeline"]["question"] == "white_line"
    assert route("把 Cu K-edge XANES 吸收边位移放大，保留 Origin 联动")["parameters"]["magnification"]["pipeline"]["question"] == "edge_shift"


def test_xanes_magnify_from_data_uses_recommended_region(tmp_path, monkeypatch):
    import origin_lens as ol

    x, y = _xanes_curve()
    data = tmp_path / "cu.csv"
    with data.open("w", encoding="utf-8") as fh:
        fh.write("Energy_eV,Normalized_absorption\n")
        for a, b in zip(x, y):
            fh.write(f"{a:.4f},{b:.6f}\n")
    called = {}

    def fake_build(source, output, region, window, axes=None):
        called.update(source=Path(source), output=Path(output), region=list(region), window=list(window))
        output.write_text("opju", encoding="utf-8")
        return {"graph": "Graph1", "region": list(region), "series": 1, "move_test": "passed", "window_drag": "passed"}

    monkeypatch.setattr(ol, "build", fake_build)
    report = ol.magnify_from_data(data, tmp_path / "out.opju", technique="XANES", question="white_line")
    assert report["region_source"] == "xanes_analysis"
    assert report["mapping"]["question"] == "white_line"
    assert called["window"][2] == pytest.approx(28.0)
    # region sits on the white line (8996 eV), not the geometric centre of the axis (~9010 eV)
    lo, hi = report["region"][:2]
    assert lo < 8996.0 < hi
    assert abs((lo + hi) / 2 - 9010.0) > 2.0
    assert "empty" not in report["mapping"]["reason"].lower()


def test_xrd_request_carries_pipeline_steps():
    result = route(XRD_REQUEST)
    assert result["route"] == "origin_spectra"
    xrd = result["parameters"]["xrd"]
    assert xrd["pipeline"] is True
    assert {"peak_finding", "phase_screening", "annotate_hkl", "reference_sticks", "native_origin"} <= set(xrd["steps"])
    # a simple annotation request does not become a pipeline
    single = route("给这个 XRD 标注晶面")
    assert single["route"] == "origin_spectra"
    assert "pipeline" not in (single["parameters"].get("xrd") or {})


def test_xrd_pipeline_screens_and_plots(tmp_path, monkeypatch):
    import xrd_pipeline as xp

    x = np.arange(30.0, 90.0, 0.02)
    y = 20 + 0.05 * (x - 30) + 0.0004 * (x - 30) ** 2
    for pos, i in [(38.146, 100), (44.337, 48), (64.501, 30)]:
        y += 0.55 * i * np.exp(-0.5 * ((x - (pos + 0.02)) / 0.11) ** 2)
    for pos, i in [(35.126, 25), (40.204, 100), (53.03, 14), (63.02, 15)]:
        y += i * np.exp(-0.5 * ((x - (pos - 0.02)) / 0.11) ** 2)
    y += np.random.default_rng(3).normal(0, 0.6, x.size)
    scan = tmp_path / "CuAgTiO2.xy"
    np.savetxt(scan, np.column_stack([x, y]), fmt="%.4f", header="2theta intensity")

    seen = {}

    def fake_build(plot_file, base):
        seen["plot"] = json.loads(Path(plot_file).read_text(encoding="utf-8"))
        Path(base).write_bytes(b"fake opju")
        return base

    def fake_edit(base, spec, out):
        seen["edit"] = dict(spec)
        Path(out).write_text("native opju", encoding="utf-8")
        return {"labels": [{"label": "Ag (111)"}], "pending": [], "sticks": {"rows": []}, "data_verified": True}

    monkeypatch.setattr("origin_figures.build", fake_build)
    monkeypatch.setattr("origin_spectra.edit", fake_edit)
    monkeypatch.setattr(xp, "_single_graph_name", lambda p: "Graph1")
    monkeypatch.setattr(xp, "_first_dataset", lambda p: "PanelData_B")
    report = xp.run(scan, tmp_path / "out.opju", composition="Cu&Ag-TiO2/Ti", substrate=["Ti"], max_peaks=8)
    assert report["pipeline"] == ["peak_finding", "phase_screening", "native_plot", "annotate_hkl", "reference_sticks"]
    assert report["peaks"] >= 5
    assert "Ag" in report["selected_phases"]
    assert report["plotted_phase_fallback"] is False
    assert seen["edit"]["phases"] == report["selected_phases"]
    assert set(seen["edit"]["substrate"]) == {"Ti"}
    assert seen["edit"]["sticks"]["phases"] == report["plotted_phases"]
    assert seen["edit"]["assign"] == "nearest"  # no explicit tolerance -> flat-top tolerant mode
    assert set(report["labels_added"]) == {"Ag (111)"}


def test_unified_entry_runs_xanes_chain(monkeypatch, tmp_path):
    x, y = _xanes_curve()
    csv_path = tmp_path / "cu.csv"
    with csv_path.open("w", encoding="utf-8") as fh:
        fh.write("Energy_eV,Normalized_absorption\n")
        for a, b in zip(x, y):
            fh.write(f"{a:.4f},{b:.6f}\n")
    spec = tmp_path / "lens.json"
    spec.write_text(json.dumps({"source": "cu.csv", "question": "white_line", "technique": "XANES"}),
                    encoding="utf-8")

    import origin_lens as ol

    def fake_build(source, output, region, window, axes=None):
        Path(output).write_text("opju", encoding="utf-8")
        return {"graph": "Graph1", "region": list(region), "series": 1, "move_test": "passed", "window_drag": "passed"}

    monkeypatch.setattr(ol, "build", fake_build)
    out = tmp_path / "cu-lens.opju"
    state = run_request(XANES_REQUEST, sources=[spec], destination=out, allow_host=True)
    assert state["status"] == "succeeded", state.get("errors")
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["region_source"] == "xanes_analysis"
    assert rep["mapping"]["question"] == "white_line"
    assert rep["move_test"] == "passed"


def test_unified_entry_runs_xrd_pipeline(tmp_path, monkeypatch):
    x = np.arange(30.0, 90.0, 0.05)
    y = 20 + 0.1 * (x - 30) + 0.6 * 100 * np.exp(-0.5 * ((x - 38.14) / 0.12) ** 2) + 100 * np.exp(-0.5 * ((x - 40.2) / 0.12) ** 2)
    scan = tmp_path / "scan.xy"
    np.savetxt(scan, np.column_stack([x, y]), fmt="%.4f", header="2theta intensity")
    spec = tmp_path / "xrd.json"
    spec.write_text(json.dumps({"screening": True, "scan": "scan.xy", "phases": ["Ag", "Ti"],
                                "substrate": ["Ti"], "max_peaks": 6}, ensure_ascii=False), encoding="utf-8")

    def fake_build(plot_file, base):
        Path(base).write_bytes(b"fake opju")
        return base

    def fake_edit(base, edit_spec, out):
        Path(out).write_text("native", encoding="utf-8")
        return {"labels": [{"label": "Ag (111)"}], "pending": [], "sticks": {"rows": []}, "data_verified": True}

    monkeypatch.setattr("origin_figures.build", fake_build)
    monkeypatch.setattr("origin_spectra.edit", fake_edit)
    import xrd_pipeline as xp
    monkeypatch.setattr(xp, "_single_graph_name", lambda p: "Graph1")
    monkeypatch.setattr(xp, "_first_dataset", lambda p: "PanelData_B")
    out = tmp_path / "out.opju"
    state = run_request(XRD_REQUEST, sources=[spec], destination=out, allow_host=True)
    assert state["status"] == "succeeded", state.get("errors")
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["pipeline"][0] == "peak_finding"
    assert rep["sticks"] is True
    assert rep["labels_added"]
