# SPDX-License-Identifier: MIT
"""Natural-language entry on RAW experimental data, without any JSON config.

The two reviewer scenarios, with ONLY (request text, raw data file, destination):

1. ``run_request("把 Ag K-edge XANES 近边区域放大，保留 Origin 原生联动。",
   sources=[raw_csv], destination=out_opju, allow_host=True)``
   where raw_csv is a two-column ``Energy_eV,Normalized_absorption`` CSV.
2. ``run_request("读取原始 XRD 数据，自动识别物相并生成带晶面标注和参考棒图的
   Origin 工程，样品是 Ag，基底是 Ti，使用 Cu Kα。", sources=[raw_xy],
   destination=out_opju, allow_host=True)``
   where raw_xy is a simulated Ag film on Ti substrate pattern (Cu Kα).

Fast tests drive the real parsing/planning and cache-free analysis while
replacing only the Origin COM build/edit step; the two ``real_origin_*`` tests
at the end run both scenarios end-to-end in a private, hidden Origin instance
(they skip only when Origin automation is not installed).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import route_support as rs  # noqa: E402
from scientific_ppt import run_request  # noqa: E402

XANES_REQUEST = "把 Ag K-edge XANES 近边区域放大，保留 Origin 原生联动。"
XRD_REQUEST = ("读取原始 XRD 数据，自动识别物相并生成带晶面标注和参考棒图的 Origin 工程，"
               "样品是 Ag，基底是 Ti，使用 Cu Kα。")
AG_EDGE_EV = 25514.0


# ---------------------------------------------------------------------------
# Synthetic raw data (known ground truth, written as ordinary user files)
# ---------------------------------------------------------------------------


def _gauss(x, center, fwhm, height):
    sigma = fwhm / 2.354820045
    return height * np.exp(-0.5 * ((x - center) / sigma) ** 2)


def ag_xanes_curve(edge=AG_EDGE_EV, shift=0.0, wl=(4.0, 4.0, 0.38), feats=((22.0, 7.0, 0.12),),
                   noise=0.001, seed=21):
    """Ag K-edge XANES: tanh edge + white line + one post-edge feature."""
    rng = np.random.default_rng(seed)
    x = np.arange(25460.0, 25620.0, 0.25)
    e = edge + shift
    y = 0.10 + 0.5 * (1.0 + np.tanh((x - e) / 1.1)) + np.where(x > e + 5, 0.0012 * (x - e - 5), 0.0)
    y = y + _gauss(x, e + wl[0], wl[1], wl[2])
    for de, fw, h in feats:
        y = y + _gauss(x, e + de, fw, h)
    return x, y + rng.normal(0, noise, x.size)


def write_xanes_csv(path, *, delimiter=",", header=("Energy_eV", "Normalized_absorption"), **kwargs):
    path = Path(path)
    x, y = ag_xanes_curve(**kwargs)
    with path.open("w", encoding="utf-8") as stream:
        stream.write(delimiter.join(header) + "\n")
        for a, b in zip(x, y):
            stream.write(f"{a:.4f}{delimiter}{b:.6f}\n")
    return path


def ag_on_ti_pattern(seed=5, shift=0.015, radiation="CuKa"):
    """Ag film lines + Ti substrate lines (library positions, Cu Kα) on a background."""
    from xrd_library import reference_peaks

    x = np.arange(30.0, 90.0, 0.02)
    y = 25.0 + 0.04 * (x - 30.0)
    for phase, scale, fwhm in (("Ag", 2.2, 0.16), ("Ti", 3.0, 0.14)):
        for row in reference_peaks({"phases": [phase], "range": [30, 90], "min_intensity": 3.0,
                                    "max_peaks": 30, "radiation": radiation})["references"]:
            y = y + scale * row["intensity"] * _gauss(x, row["angle"] + shift, fwhm, 1.0)
    return x, y + np.random.default_rng(seed).normal(0, 0.6, x.size)


def write_xrd_xy(path, **kwargs):
    path = Path(path)
    x, y = ag_on_ti_pattern(**kwargs)
    np.savetxt(path, np.column_stack([x, y]), fmt="%.4f", header="2theta intensity")
    return path


# ---------------------------------------------------------------------------
# Origin stand-ins for the fast tests
# ---------------------------------------------------------------------------


def fake_lens_build(seen):
    def build(source, output, region, window, axes=None, columns=None):
        from origin_lens import read_xy

        header, table = read_xy(Path(source))     # read now: temp copies are cleaned after the run
        seen.update(source=Path(source), output=Path(output), region=list(region),
                    window=list(window), columns=columns, header=list(header), series=len(table) - 1)
        Path(output).write_bytes(b"fake lens opju")
        return {"graph": "Graph1", "region": list(region), "series": len(table) - 1,
                "move_test": "passed", "window_drag": "passed"}
    return build


def fake_xrd_origin(monkeypatch, seen):
    import xrd_pipeline as xp

    def fake_build(plot_file, base):
        seen["plot"] = json.loads(Path(plot_file).read_text(encoding="utf-8"))
        Path(base).write_bytes(b"fake base opju")
        return base

    def fake_edit(base, spec, out):
        seen["edit"] = dict(spec)
        Path(out).write_text("native opju", encoding="utf-8")
        labels = [{"label": "Ag (111)", "composite": False},
                  {"label": "Ag (311) + Ti (20-21) (substrate)", "composite": True}]
        return {"labels": labels, "pending": [], "sticks": {"rows": []}, "data_verified": True}

    monkeypatch.setattr("origin_figures.build", fake_build)
    monkeypatch.setattr("origin_spectra.edit", fake_edit)
    monkeypatch.setattr(xp, "_single_graph_name", lambda p: "Graph1")
    monkeypatch.setattr(xp, "_first_dataset", lambda p: "PanelData_B")


def route_execution(state):
    node = next(n for n in state["nodes"] if n["action"].startswith("route:"))
    return node["metadata"]["execution"]


# ---------------------------------------------------------------------------
# Scenario 1 and 2: request + raw file only, no JSON anywhere
# ---------------------------------------------------------------------------


def test_scenario1_raw_xanes_csv_needs_only_request_and_file(tmp_path, monkeypatch):
    import origin_lens as ol

    raw = tmp_path / "Ag_K_edge_XANES.csv"
    write_xanes_csv(raw)
    original = raw.read_bytes()
    out = tmp_path / "Ag_K_edge_lens.opju"
    seen = {}
    monkeypatch.setattr(ol, "build", fake_lens_build(seen))

    state = run_request(XANES_REQUEST, sources=[raw], destination=out, allow_host=True)

    assert state["status"] == "succeeded", state["errors"]
    assert state["action_registry"]["missing_parameters"] == {}
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    # The region follows the measured near-edge features (edge 25514.09 eV,
    # white line 25518.02 eV), not the centre of the axis (~25540 eV).
    assert rep["region_source"] == "xanes_analysis"
    assert rep["mapping"]["question"] == "overall" and rep["mapping"]["inferred_question"] is False
    assert rep["mapping"]["edge"] == pytest.approx(AG_EDGE_EV + 0.09, abs=0.4)
    assert rep["mapping"]["white_line"] == pytest.approx(25518.02, abs=0.4)
    lo, hi = seen["region"][:2]
    assert lo < AG_EDGE_EV < 25518.0 < hi
    assert lo > 25480.0 and hi < 25600.0            # near-edge window, not the whole 25460-25620 axis
    assert seen["window"][2] == pytest.approx(28.0)
    assert seen["source"] == raw.resolve()          # valid CSV is used in place
    assert seen["columns"] is None                  # one sample: X column + every Y column
    assert rep["move_test"] == "passed" and rep["window_drag"] == "passed"
    # No JSON spec was written or needed; the raw file is untouched.
    execution = route_execution(state)
    assert execution["raw"] == str(raw.resolve())
    assert execution["technique"] == "XANES" and execution["question"] == "overall"
    assert "spec" not in execution
    assert raw.read_bytes() == original
    assert sorted(p.name for p in tmp_path.iterdir()) == [raw.name, out.name]


def test_scenario2_raw_xrd_scan_needs_only_request_and_file(tmp_path, monkeypatch):
    raw = tmp_path / "Ag_on_Ti_CuKa.xy"
    write_xrd_xy(raw)
    original = raw.read_bytes()
    out = tmp_path / "Ag_on_Ti_xrd.opju"
    seen = {}
    fake_xrd_origin(monkeypatch, seen)

    state = run_request(XRD_REQUEST, sources=[raw], destination=out, allow_host=True)

    assert state["status"] == "succeeded", state["errors"]
    assert state["action_registry"]["missing_parameters"] == {}
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    # Sample = Ag (explicit), substrate = Ti, radiation = Cu Kα, all from the sentence.
    assert rep["selected_phases"] == ["Ag"]
    assert rep["plotted_phases"] == ["Ag", "Ti"]
    assert rep["plotted_phase_fallback"] is False
    assert rep["sample_source"] == "phases"
    assert rep["sticks"] is True and rep["pipeline"][0] == "peak_finding"
    assert rep["labels_added"] == ["Ag (111)", "Ag (311) + Ti (20-21) (substrate)"]
    assert rep["composite_labels"] == ["Ag (311) + Ti (20-21) (substrate)"]
    edit = seen["edit"]
    # Sample AND substrate phases go to edit() together so labels keep phase names;
    # the substrate is still declared so its sticks row stays a grey substrate row.
    assert edit["phases"] == ["Ag", "Ti"]
    assert edit["substrate"] == ["Ti"]
    assert edit["radiation"] == "CuKa"
    assert edit["assign"] == "nearest" and "tolerance" not in edit
    assert edit["max_peaks"] == 8 and edit["annotate"] is True
    assert edit["sticks"]["phases"] == ["Ag", "Ti"]
    execution = route_execution(state)
    assert execution["raw"] == str(raw.resolve())
    assert (execution["phases"], execution["substrate"], execution["radiation"]) == (["Ag"], ["Ti"], "CuKa")
    assert execution["composition"] is None and execution["tolerance"] is None
    assert execution["annotate"] is True and execution["sticks"] is True and execution["max_peaks"] == 8
    assert "spec" not in execution
    assert raw.read_bytes() == original
    # Intermediates live in a private temp dir and are removed: nothing next to
    # the raw scan or the destination is created.  The output dir only gains the
    # requested OPJU (plus the Origin edit receipt written by origin_projects.edit).
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == sorted([raw.name, out.name])
    assert not (tmp_path / "Ag_on_Ti_CuKa_plotdata.csv").exists()
    assert not (tmp_path / "Ag_on_Ti_xrd_plot.json").exists()
    assert not (tmp_path / "Ag_on_Ti_xrd_base.opju").exists()


def test_raw_tsv_is_normalized_in_private_temp_and_cleaned(tmp_path, monkeypatch):
    import origin_lens as ol

    data = tmp_path / "raw"
    data.mkdir()
    raw = write_xanes_csv(data / "Ag_K_edge_XANES.tsv", delimiter="\t")
    original = raw.read_bytes()
    out = tmp_path / "lens.opju"
    seen = {}
    monkeypatch.setattr(ol, "build", fake_lens_build(seen))

    state = run_request(XANES_REQUEST, sources=[raw], destination=out, allow_host=True)

    assert state["status"] == "succeeded", state["errors"]
    temporary = seen["source"]
    assert temporary != raw.resolve() and not temporary.is_relative_to(data)
    assert not temporary.exists()                    # private temp copy was cleaned
    assert seen["header"] == ["Energy_eV", "Normalized_absorption"] and seen["series"] == 1
    assert seen["columns"] is None
    assert raw.read_bytes() == original
    assert sorted(p.name for p in data.iterdir()) == [raw.name]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["lens.opju", "raw"]
    # Same request with a plain CSV passes the original file straight through.
    csv = tmp_path / "plain.csv"
    write_xanes_csv(csv)
    out2 = tmp_path / "lens2.opju"
    state = run_request(XANES_REQUEST, sources=[csv], destination=out2, allow_host=True)
    assert state["status"] == "succeeded"
    assert seen["source"] == csv.resolve()


# ---------------------------------------------------------------------------
# Request-text parameter extraction
# ---------------------------------------------------------------------------


def test_xrd_request_text_supplies_pipeline_parameters(tmp_path):
    raw = write_xrd_xy(tmp_path / "Ag_on_Ti_CuKa.xy")

    plan = rs.raw_spectra_plan(XRD_REQUEST, [raw], "origin_spectra")
    assert plan["phases"] == ["Ag"] and plan["substrate"] == ["Ti"]
    assert plan["radiation"] == "CuKa" and plan["composition"] is None
    assert (plan["annotate"], plan["sticks"], plan["max_peaks"]) == (True, True, 8)
    assert plan["tolerance"] is None and plan["zero_shift"] is None

    request = ("读取原始 XRD 数据，自动识别物相并生成带晶面标注和参考棒图的 Origin 工程，"
               "样品是 Au&Ag-SiO2/Ti，基底是 Ti，使用 Cu Kα1，容差 0.2，零点偏移 0.05，最多标注 6 个峰")
    plan = rs.raw_spectra_plan(request, [raw], "origin_spectra")
    assert plan["composition"] == "Au&Ag-SiO2/Ti" and plan["phases"] is None
    assert plan["substrate"] == ["Ti"] and plan["radiation"] == "CuKa1"
    assert plan["tolerance"] == 0.2 and plan["zero_shift"] == 0.05 and plan["max_peaks"] == 6

    plan = rs.raw_spectra_plan("读取原始 XRD 数据，自动识别物相并生成棒图，样品是 Ag、Ti，基底 Ti，"
                               "使用 Co Kα，不要棒图，不标注", [raw], "origin_spectra")
    assert plan["phases"] == ["Ag", "Ti"] and plan["substrate"] == ["Ti"]
    assert plan["radiation"] == "CoKa"
    assert plan["sticks"] is False and plan["annotate"] is False

    assert rs.raw_spectra_plan("读取原始 XRD 数据，自动识别物相并生成标注和棒图，样品是 Ag，使用 Mo Kα",
                               [raw], "origin_spectra")["radiation"] == "MoKa"
    assert rs.raw_spectra_plan("读取原始 XRD 数据，自动识别物相并生成标注和棒图，样品是 Ag，铜靶",
                               [raw], "origin_spectra")["radiation"] == "CuKa"
    # No 样品/物相/组成 clause: elements named in the sentence bound the candidates.
    inferred = rs.raw_spectra_plan("读取原始 XRD 数据，自动识别物相并生成带晶面标注和参考棒图的 Origin 工程，"
                                   "Ag/Ti 样品，基底 Ti", [raw], "origin_spectra")
    assert inferred["composition"] == "AgTi" and inferred["sample_source"] == "inferred_elements"
    assert inferred["substrate"] == ["Ti"]


def test_xrd_plan_negative_inputs_are_specific(tmp_path):
    raw = write_xrd_xy(tmp_path / "scan.xy")
    with pytest.raises(ValueError, match="不在内置 XRD 物相库中"):
        rs.raw_spectra_plan("读取原始 XRD 数据，自动识别物相并生成晶面标注和棒图，样品是 Xx2O3",
                            [raw], "origin_spectra")
    with pytest.raises(ValueError, match="基底物相"):
        rs.raw_spectra_plan("读取原始 XRD 数据，自动识别物相并生成晶面标注和棒图，样品是 Ag，基底是 Zz",
                            [raw], "origin_spectra")
    with pytest.raises(ValueError, match="只支持 Cu/Co/Mo"):
        rs.raw_spectra_plan("读取原始 XRD 数据，自动识别物相并生成晶面标注和棒图，样品是 Ag，使用 Cr Kα",
                            [raw], "origin_spectra")
    with pytest.raises(ValueError, match="没有说明样品物相或组成"):
        rs.raw_spectra_plan("给这个 XRD 标注晶面", [raw], "origin_spectra")
    # An XANES energy axis is not a 2θ scan.
    xanes = write_xanes_csv(tmp_path / "Ag_K_edge_XANES.csv")
    with pytest.raises(ValueError, match="2θ"):
        rs.raw_spectra_plan(XRD_REQUEST, [xanes], "origin_spectra")
    # A JSON spec or OPJU is not raw table data: the old paths stay in charge.
    spec = tmp_path / "spec.json"
    spec.write_text("{}", encoding="utf-8")
    assert rs.raw_spectra_plan(XRD_REQUEST, [spec], "origin_spectra") is None
    assert rs.raw_spectra_plan(XANES_REQUEST, [tmp_path / "old.opju"], "origin_lens") is None
    assert rs.raw_spectra_plan(XRD_REQUEST, [], "origin_spectra") is None


def test_xanes_raw_plan_questions_region_and_reference(tmp_path):
    raw = write_xanes_csv(tmp_path / "Ag_K_edge_XANES.csv")
    plan = lambda text, paths=None: rs.raw_spectra_plan(text, paths or [raw], "origin_lens")

    assert plan("把 Ag K-edge XANES 近边区域放大，保留 Origin 原生联动")["question"] == "overall"
    assert plan("把 Ag K-edge XANES 白线放大，保留 Origin 联动")["question"] == "white_line"
    assert plan("把 Ag K-edge XANES 吸收边位移放大，保留 Origin 联动")["question"] == "edge_shift"
    assert plan("把 Ag K-edge XANES 特征峰放大，保留 Origin 联动")["question"] == "feature"
    # No explicit near-edge wording and no question cue: let xanes_zoom infer.
    inferred = plan("把 Ag K-edge XANES 谱图放大，保留 Origin 联动")
    assert inferred["question"] is None and inferred["technique"] == "XANES"
    # 差异/对比 needs a second (reference) spectrum.
    with pytest.raises(ValueError, match="参考"):
        plan("把 Ag K-edge XANES 差异对比放大，保留 Origin 联动")
    ref = write_xanes_csv(tmp_path / "Ag_foil.csv", shift=-1.5, seed=22)
    differ = plan("把 Ag K-edge XANES 与 foil 差异对比放大，保留 Origin 联动", [raw, ref])
    assert differ["question"] == "difference" and differ["reference"] == str(ref)
    # Explicit energy window -> explicit region from the data in that window.
    span = plan("把 Ag K-edge XANES 在 25512 至 25522 eV 放大，保留 Origin 联动")
    assert span["region"] is not None and span["region"][:2] == [25512.0, 25522.0]
    assert span["question"] is None
    window = [v for xv, v in zip(*ag_xanes_curve()) if 25512.0 <= xv <= 25522.0]
    assert span["region"][2] < min(window) and span["region"][3] > max(window)
    with pytest.raises(ValueError, match="不在数据范围"):
        plan("把 Ag K-edge XANES 在 1000 至 1010 eV 放大，保留 Origin 联动")
    # Detail-window diameter stated in the sentence.
    assert plan("把 Ag K-edge XANES 近边放大，放大窗直径 32%，保留 Origin 联动")["diameter"] == 32.0
    # A non-XANES technique needs an explicit energy window.
    with pytest.raises(ValueError, match="只支持 XANES"):
        plan("把 Ag 的 XPS 谱图放大，保留 Origin 联动")
    # With an explicit window inside the data, any technique can be magnified.
    explicit = plan("把 Ag 的 XPS 谱图在 25512 至 25522 eV 放大，保留 Origin 联动")
    assert explicit["technique"] == "XPS" and explicit["region"][:2] == [25512.0, 25522.0]


def test_lens_plan_multi_column_csv_defaults_to_all_columns_or_named_column(tmp_path):
    raw = tmp_path / "multi.csv"
    x, a = ag_xanes_curve()
    _, b = ag_xanes_curve(shift=0.8, seed=22)
    with raw.open("w", encoding="utf-8") as stream:
        stream.write("Energy_eV,Ag_sample,Ag_foil\n")
        for e, y1, y2 in zip(x, a, b):
            stream.write(f"{e:.4f},{y1:.6f},{y2:.6f}\n")
    plan = rs.raw_spectra_plan(XANES_REQUEST, [raw], "origin_lens")
    assert plan["columns"] is None and plan["question"] == "overall"
    named = rs.raw_spectra_plan("把 Ag K-edge XANES 白线放大，用第3列，保留 Origin 联动", [raw], "origin_lens")
    assert named["columns"] == [0, 2] and named["question"] == "white_line"
    with pytest.raises(ValueError, match="只有 3 列"):
        rs.raw_spectra_plan("把 Ag K-edge XANES 白线放大，用第5列", [raw], "origin_lens")


def test_multi_column_raw_csv_lens_uses_multi_sample_zoom(tmp_path, monkeypatch):
    import origin_lens as ol

    raw = tmp_path / "multi.csv"
    x, a = ag_xanes_curve()
    _, b = ag_xanes_curve(shift=0.8, seed=22)
    with raw.open("w", encoding="utf-8") as stream:
        stream.write("Energy_eV,Ag_sample,Ag_soaked\n")
        for e, y1, y2 in zip(x, a, b):
            stream.write(f"{e:.4f},{y1:.6f},{y2:.6f}\n")
    seen = {}
    monkeypatch.setattr(ol, "build", fake_lens_build(seen))
    out = tmp_path / "multi.opju"
    state = run_request("把 Ag K-edge XANES 吸收边位移放大，保留 Origin 原生联动。",
                        sources=[raw], destination=out, allow_host=True)
    assert state["status"] == "succeeded", state["errors"]
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["region_source"] == "xanes_analysis"
    assert rep["sample_names"] == ["Ag_sample", "Ag_soaked"]
    assert seen["columns"] is None                  # every Y column is drawn
    lo, hi = rep["region"][:2]
    assert lo < AG_EDGE_EV < hi < AG_EDGE_EV + 30.0  # window covers the shifted edge, not the whole axis


def test_lens_raw_flow_span_named_column_difference_and_host_boundary(tmp_path, monkeypatch):
    import origin_lens as ol

    x, a = ag_xanes_curve()
    _, b = ag_xanes_curve(shift=-1.5, seed=22)
    sample = write_xanes_csv(tmp_path / "Ag_K.csv")
    foil = write_xanes_csv(tmp_path / "Ag_foil.csv", shift=-1.5, seed=22)
    multi = tmp_path / "multi.csv"
    with multi.open("w", encoding="utf-8") as stream:
        stream.write("Energy_eV,Ag_sample,Ag_foil\n")
        for e, y1, y2 in zip(x, a, b):
            stream.write(f"{e:.4f},{y1:.6f},{y2:.6f}\n")
    seen = {}
    monkeypatch.setattr(ol, "build", fake_lens_build(seen))

    # Explicit energy window in the sentence -> passed through as the region.
    span_out = tmp_path / "span.opju"
    state = run_request("把 Ag K-edge XANES 在 25512 至 25522 eV 放大，保留 Origin 原生联动",
                        sources=[sample], destination=span_out, allow_host=True)
    assert state["status"] == "succeeded", state["errors"]
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["region"][:2] == [25512.0, 25522.0] and rep["region_source"] == "explicit"
    assert seen["region"][:2] == [25512.0, 25522.0]

    # Named column: the third column (Ag_foil, edge shifted by -1.5 eV) drives the white line.
    col_out = tmp_path / "col.opju"
    state = run_request("把 Ag K-edge XANES 白线放大，用第3列，保留 Origin 原生联动",
                        sources=[multi], destination=col_out, allow_host=True)
    assert state["status"] == "succeeded", state["errors"]
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["mapping"]["question"] == "white_line" and rep["params"]["columns"] == [0, 2]
    assert seen["columns"] == [0, 2] and rep["mapping"]["white_line"] == pytest.approx(25516.51, abs=0.4)
    assert rep["sample_names"] == ["Ag_foil"]

    # 差异/对比 with the reference spectrum as the second source.
    diff_out = tmp_path / "diff.opju"
    state = run_request("把 Ag K-edge XANES 与 foil 差异对比放大，保留 Origin 原生联动",
                        sources=[sample, foil], destination=diff_out, allow_host=True)
    assert state["status"] == "succeeded", state["errors"]
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["mapping"]["question"] == "difference" and rep["region_source"] == "xanes_analysis"
    assert rep["analysis"]["comparisons"] and rep["region"][0] < 25514.0 < rep["region"][1]
    assert seen["source"] == sample.resolve()

    # Raw data is the source; destination and host permission are still required.
    state = run_request(XANES_REQUEST, sources=[sample])
    assert state["status"] == "needs_input"
    assert state["action_registry"]["missing_parameters"] == {
        "route_1_origin_lens": ["destination", "allow_host"]}
    state = run_request(XRD_REQUEST, sources=[write_xrd_xy(tmp_path / "scan.xy")])
    assert state["status"] == "needs_input"
    assert state["action_registry"]["missing_parameters"] == {
        "route_1_origin_spectra": ["destination", "allow_host"]}


# ---------------------------------------------------------------------------
# Clear errors for unusable raw data
# ---------------------------------------------------------------------------


def test_non_spectral_first_column_gives_clear_error(tmp_path):
    bad = tmp_path / "labels.csv"
    bad.write_text("Sample,Value\nAg,1.0\nTi,2.0\nCu,3.0\nAg,4.0\nTi,5.0\n", encoding="utf-8")
    def raw_lens_issue(src, message):
        out=tmp_path/'no-native-result.opju'
        state=run_request(XANES_REQUEST,sources=[src],destination=out,allow_host=True)
        assert state['status']=='needs_input' and not out.exists()
        missing=state['action_registry']['missing_parameters']['route_1_origin_lens']
        assert len(missing)==1 and src.name in missing[0] and message in missing[0]
    raw_lens_issue(bad,"数值")
    with pytest.raises(ValueError, match="labels.csv") as error:
        run_request(XRD_REQUEST, sources=[bad], destination=tmp_path / "out.opju", allow_host=True)
    assert "数值" in str(error.value)
    non_monotonic = tmp_path / "jumbled.csv"
    non_monotonic.write_text("Energy_eV,Normalized_absorption\n"
                             + "\n".join(f"{e},{v}" for e, v in
                                         zip([1, 3, 2, 4, 5, 6, 7, 8], np.linspace(0, 1, 8)))
                             + "\n", encoding="utf-8")
    raw_lens_issue(non_monotonic,"单调")
    broken = tmp_path / "broken.csv"
    broken.write_text("Energy_eV,Normalized_absorption\n25500,0.1\n25501,0.2\n25502,NaN\n25503,0.4\n"
                      "25504,0.5\n25505,0.6\n", encoding="utf-8")
    raw_lens_issue(broken,"不是有限数值")
    with pytest.raises(ValueError, match="不在内置 XRD 物相库中"):
        run_request("读取原始 XRD 数据，自动识别物相并生成晶面标注和参考棒图的 Origin 工程，样品是 Xx2O3",
                    sources=[write_xrd_xy(tmp_path / "scan.xy")], destination=tmp_path / "o.opju",
                    allow_host=True)


# ---------------------------------------------------------------------------
# The old explicit-JSON paths keep working
# ---------------------------------------------------------------------------


def test_explicit_xanes_json_spec_still_works(tmp_path, monkeypatch):
    import origin_lens as ol

    raw = write_xanes_csv(tmp_path / "cu.csv")
    spec = tmp_path / "lens.json"
    spec.write_text(json.dumps({"source": "cu.csv", "question": "white_line", "technique": "XANES"}),
                    encoding="utf-8")
    seen = {}
    monkeypatch.setattr(ol, "build", fake_lens_build(seen))
    out = tmp_path / "cu-lens.opju"
    state = run_request("把 Ag K-edge XANES 近边区域放大，保留 Origin 原生联动", sources=[spec],
                        destination=out, allow_host=True)
    assert state["status"] == "succeeded", state["errors"]
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["mapping"]["question"] == "white_line" and rep["region_source"] == "xanes_analysis"
    assert seen["source"] == raw.resolve()
    execution = route_execution(state)
    assert execution["source"] == str(spec.resolve()) and "raw" not in execution


def test_explicit_xrd_pipeline_json_spec_still_works(tmp_path, monkeypatch):
    raw = write_xrd_xy(tmp_path / "scan.xy")
    spec = tmp_path / "xrd.json"
    spec.write_text(json.dumps({"screening": True, "scan": "scan.xy", "phases": ["Ag", "Ti"],
                                "substrate": ["Ti"], "max_peaks": 6}, ensure_ascii=False), encoding="utf-8")
    seen = {}
    fake_xrd_origin(monkeypatch, seen)
    out = tmp_path / "out.opju"
    state = run_request(XRD_REQUEST, sources=[spec], destination=out, allow_host=True)
    assert state["status"] == "succeeded", state["errors"]
    assert seen["edit"]["phases"] == ["Ag", "Ti"] and seen["edit"]["substrate"] == ["Ti"]
    assert seen["edit"]["max_peaks"] == 6
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["pipeline"][0] == "peak_finding" and rep["sticks"] is True
    execution = route_execution(state)
    assert execution["source"] == str(spec.resolve()) and "raw" not in execution


def test_edit_qualifies_labels_when_sample_phases_and_substrate_coexist(tmp_path, monkeypatch):
    """Regression for the label prefix fix in origin_spectra.edit()."""
    import origin_spectra as sp
    from test_xrd_overlap import DATASET, install_fake_origin, scan

    def run(phases):
        x, y = scan(77.45, phases=("Ag", "Ti"))
        work = tmp_path / f"work-{'-'.join(phases)}"
        work.mkdir()
        install_fake_origin(monkeypatch, work, x, y)
        source = tmp_path / "source.opju"
        source.write_bytes(b"trusted source")
        spec = {"technique": "XRD", "graph": "Graph1", "layer": 0, "dataset": DATASET,
                "phases": list(phases), "substrate": ["Ti"], "tolerance": 0.25, "prominence": 5.0}
        report = sp.edit(source, spec, tmp_path / f"out-{'-'.join(phases)}.opju")
        return [m["label"] for m in report["labels"]]

    labels = run(["Ag", "Ti"])
    assert "Ag (111)" in labels and "Ag (311) + Ti (20-21) (substrate)" in labels
    assert "Ti (10-11) (substrate)" in labels
    assert not any(label.startswith("(10-") or label.startswith("(20-") for label in labels)
    single = run(["Ag"])
    assert "Ag (111)" in single and "Ag (311) + Ti (20-21) (substrate)" in single
    assert "Ti (10-11) (substrate)" in single


# ---------------------------------------------------------------------------
# Real Origin end-to-end (no mocks): skipped only when Origin is unavailable
# ---------------------------------------------------------------------------


def origin_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import originpro
        import win32api  # noqa: F401
        import win32event  # noqa: F401
        import win32process  # noqa: F401
    except ImportError:
        return False
    if not getattr(originpro, "oext", False):
        return False
    if shutil.which("Origin64.exe") or shutil.which("Origin.exe"):
        return True
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(variable)
        if root and any(Path(root).glob("OriginLab/*/Origin64.exe")):
            return True
    return False


requires_origin = pytest.mark.skipif(not origin_available(), reason="Origin automation is not installed")


@requires_origin
def test_real_origin_scenario1_raw_xanes_lens(tmp_path):
    raw = write_xanes_csv(tmp_path / "Ag_K_edge_XANES.csv")
    out = tmp_path / "Ag_K_edge_lens.opju"
    state = run_request(XANES_REQUEST, sources=[raw], destination=out, allow_host=True)
    assert state["status"] == "succeeded", state["errors"]
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["move_test"] == "passed" and rep["window_drag"] == "passed"
    assert rep["region_source"] == "xanes_analysis"
    assert rep["mapping"]["question"] == "overall" and rep["mapping"]["inferred_question"] is False
    assert rep["mapping"]["edge"] == pytest.approx(AG_EDGE_EV + 0.09, abs=0.4)
    assert rep["mapping"]["white_line"] == pytest.approx(25518.02, abs=0.4)
    region = rep["region"]
    assert region[0] < AG_EDGE_EV < 25518.0 < region[1]
    assert rep["series"] == 1 and rep["graph"]
    assert out.is_file() and out.stat().st_size > 10_000
    assert sorted(p.name for p in tmp_path.iterdir()) == [raw.name, out.name]


@requires_origin
def test_real_origin_scenario2_raw_xrd_pipeline(tmp_path):
    raw = write_xrd_xy(tmp_path / "Ag_on_Ti_CuKa.xy")
    out = tmp_path / "Ag_on_Ti_xrd.opju"
    state = run_request(XRD_REQUEST, sources=[raw], destination=out, allow_host=True)
    assert state["status"] == "succeeded", state["errors"]
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["selected_phases"] == ["Ag"]
    assert rep["plotted_phases"] == ["Ag", "Ti"]
    assert rep["plotted_phase_fallback"] is False
    assert rep["peaks"] >= 10
    labels = rep["labels_added"]
    assert {"Ag (111)", "Ag (200)", "Ag (220)", "Ag (222)", "Ti (10-11) (substrate)"} <= set(labels)
    composite = [label for label in labels if label.startswith("Ag (311)")]
    assert composite == ["Ag (311) + Ti (20-21) (substrate)"]
    assert rep["composite_labels"] == composite
    assert not any(label.startswith("(10-") or label.startswith("(20-") for label in labels)
    rows = rep["origin_report"]["sticks"]["rows"]
    assert [row["phase"] for row in rows] == ["Ag", "Ti"]
    assert [row["substrate"] for row in rows] == [False, True]
    assert rep["origin_report"]["substrate"]["phases"][0]["name"] == "Ti"
    assert rep["origin_report"]["phases"][0]["name"] == "Ag"
    assert rep["origin_report"].get("data_verified") is True
    assert out.is_file() and out.stat().st_size > 10_000
