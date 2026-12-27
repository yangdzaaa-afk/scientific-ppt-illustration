# -*- coding: utf-8 -*-
"""Integrated XRD pipeline: raw XY scan -> peak finding -> phase screening -> native Origin labels/sticks.

Used by ``origin_spectra.py pipeline`` and the unified request entry for the user
sentence "读取原始 XRD 数据，自动识别物相并生成带晶面标注和参考棒图的 Origin 工程".
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping

SAMPLE_FORMATS = (".csv", ".tsv", ".txt", ".xy", ".dat", ".xlsx")


def _read_scan(path: Path, columns: tuple[int, int] = (0, 1), *, with_header=False):
    path = Path(path)
    if path.suffix.lower() in {".opju", ".opj"}:
        raise ValueError("Raw-scan input must be a numeric table, not an OPJU project. "
                         "Export its 2theta/intensity columns or use the existing-project edit route.")
    # CSV/TSV/TXT/XY/DAT/XLSX share the validating raw-table reader so headers,
    # delimiters and non-numeric cells give one clear error message.
    from route_support import _read_raw_table

    table = _read_raw_table(path)
    from spectral_inputs import check_twotheta, check_xrd_observation

    check_twotheta(table["header"][columns[0]])
    check_xrd_observation(table["header"][columns[1]])
    cols = table["columns"]
    xy = list(cols[columns[0]]), list(cols[columns[1]])
    return (*xy, [table["header"][i] for i in columns]) if with_header else xy


def _write_csv(path: Path, xs, ys, header=("2theta", "Intensity")):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(zip(xs, ys))


def _candidate_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [dict(row) for row in result.get("candidates", [])]


def run(scan, output, *, composition=None, phases=None, substrate=None, radiation=None,
        tolerance=None, shift=None, zero_shift=None, top=None, annotate=True, sticks=True,
        max_peaks=8, label_pt=None, print_width_mm=None, rotation=0, colors=None,
        origin_plot=None, plot_list=None, keep_intermediate=None, resolve=None, co_label=None,
        candidate_only=False):
    """Execute the screening + native Origin edit chain on one raw scan."""
    from origin_spectra import edit, identify_scan

    scan = Path(scan)
    output = Path(output)
    if output.suffix.lower() != ".opju" or output.exists() or output.is_symlink():
        raise ValueError("Supply a new OPJU output path")
    if candidate_only:
        from route_support import xrd_chart_source_table
        scan_table = xrd_chart_source_table(scan, native=True, radiation=radiation)
        x, y = scan_table["columns"]
        headers = scan_table["header"]
        from xrd_library import select, card_receipts, radiation as components
        if not phases or composition or substrate or not radiation or len(phases) > 12:
            raise ValueError("Candidate-only XRD requires explicit library IDs and radiation, not element expansion")
        cards, unknown = select({"phases":phases})
        if unknown or set(phases)!={row["id"] for row in cards}:
            raise ValueError("Candidate-only XRD requires exact library IDs")
        candidate_evidence = {"declared_candidate_ids":list(phases), "declared_candidate_cards":card_receipts(cards),
                              "radiation_components_angstrom":components({"radiation":radiation}), "phase_confirmation":"none"}
    else:
        x, y, headers = _read_scan(scan, with_header=True)

    spec: dict[str, Any] = {}
    if composition:
        spec["composition"] = composition
    if phases:
        spec["phases"] = list(phases)
    if substrate:
        spec["substrate"] = list(substrate)
    for key, value in (("radiation", radiation), ("tolerance", tolerance), ("shift", shift),
                       ("zero_shift", zero_shift), ("top", top), ("resolve", resolve), ("co_label", co_label)):
        if value is not None:
            spec[key] = value
    try:
        scan_result = identify_scan(x, y, spec, scan.parent)
    except TypeError:
        scan_result = identify_scan(x, y, spec)
    candidates = _candidate_rows(scan_result)
    assessment = scan_result.get("assessment", {})
    supported = [c.get("name") or c.get("phase") or c.get("id") for c in candidates
                 if c.get("status") == "supported"]
    # Phase selection: user-specified phases always win; otherwise the phases the
    # scan supports (strongest first), and if none are supported the best candidate
    # is kept only as an Origin plotting fallback while the report flags it.
    selected = list(phases) if phases else [p for p in supported if p]
    if candidate_only:
        # Named candidates constrain screening; unlike reviewed/known phases, they
        # are not a licence to print hkl for chance coincidences or widen to elements.
        supported_ids = {c.get("id") for c in candidates if c.get("status") == "supported"}
        selected = [card for card in phases if card in supported_ids]
        if not selected:
            raise ValueError("No supported XRD candidate among the declared cards; no hkl labels or Origin output")
    fallback = False
    if not selected:
        if not candidates:
            raise ValueError("No candidate phase found for the scan; supply phases or composition explicitly")
        if annotate:
            raise ValueError("No supported phase for automatic hkl labels. Review candidate and unassigned peaks; "
                             "request reference sticks only or supply explicitly reviewed phases.")
        best = max(candidates, key=lambda c: float(c.get("score") or 0))
        selected = [best.get("name") or best.get("phase") or best.get("id")]
        fallback = True
    substrate_names = list(substrate) if substrate else []
    plot_phases = list(dict.fromkeys([p for p in selected if p not in substrate_names] + substrate_names))

    # ---- Native Origin plot (from the raw data, private working copy) ----
    # Intermediates (plot CSV, plot request, unlabelled base project) are written
    # to a private temporary directory and removed after the final project exists;
    # nothing next to the destination is created, overwritten or deleted.
    # ``keep_intermediate`` (explicit directory) copies them out only when asked.
    import shutil
    import tempfile

    if keep_intermediate:
        workdir = Path(keep_intermediate)
        workdir.mkdir(parents=True, exist_ok=True)
        if any(workdir.iterdir()):
            raise FileExistsError(f"keep_intermediate directory must be new or empty: {workdir}")
        keep_dir = workdir
    else:
        keep_dir = None
        workdir = Path(tempfile.mkdtemp(prefix="spi-xrd-"))
    try:
        csv_path = workdir / (scan.stem + "_plotdata.csv")
        _write_csv(csv_path, x, y, headers)
        plot_spec = origin_plot or {
            "journal": {"width": 85},
            "figures": [{"panels": [{
                "id": "xrd", "title": scan.stem + " XRD", "source": str(csv_path),
                "axes": ["2θ (°)", headers[1] if headers[1] not in ("Y", "Y1") else "Intensity (unit not supplied)"]}]}],
        }
        plot_file = workdir / (output.stem + "_plot.json")
        plot_file.write_text(json.dumps(plot_spec, ensure_ascii=False, indent=2), encoding="utf-8")
        base = workdir / (output.stem + "_base.opju")
        from origin_figures import build as origin_build

        origin_build(plot_file, base)
        graph_name = plot_list or _single_graph_name(base)
    except Exception:
        if keep_dir is None:
            shutil.rmtree(workdir, ignore_errors=True)
        raise

    # ---- Native labels + reference sticks on the Origin copy ----
    # Sample phases and the substrate are looked up in ONE multi-phase call so
    # every native label keeps its phase name (Ag (111), ...); the substrate
    # role is still declared separately, so its lines stay a grey (substrate)
    # row and are discounted from sample-phase evidence by identify_scan.
    edit_spec: dict[str, Any] = {
        "technique": "XRD", "graph": graph_name, "layer": 0, "dataset": _first_dataset(base),
        "phases": plot_phases, "annotate": bool(annotate), "max_peaks": int(max_peaks),
    }
    # A flat-top peak has two local maxima within the tolerance; when the user gave
    # no tolerance, "nearest" (with the alternative kept in pending) suits noisy scans.
    if tolerance is None:
        edit_spec["assign"] = "nearest"
    for key, value in (("tolerance", tolerance), ("prominence", None), ("zero_shift", zero_shift),
                       ("rotation", rotation), ("label_pt", label_pt), ("print_width_mm", print_width_mm),
                       ("substrate", substrate_names), ("colors", colors), ("radiation", radiation),
                       ("resolve", resolve), ("co_label", co_label)):
        if value is not None and value != [] and value != "":
            edit_spec[key] = value
    if sticks:
        edit_spec["sticks"] = {"phases": plot_phases, "height": 0.1, "row_step": 0.14}
    try:
        report = edit(base, edit_spec, output)
    finally:
        if keep_dir is None:
            shutil.rmtree(workdir, ignore_errors=True)
    final_phases = [p for p in plot_phases if p]
    return {
        "technique": "XRD",
        "scan": str(scan),
        "output": str(output),
        "pipeline": ["peak_finding", "phase_screening", "native_plot", "annotate_hkl", "reference_sticks"],
        "peaks": len(scan_result.get("peaks", [])),
        "candidates": [{k: c.get(k) for k in (
            "name", "phase", "status", "score", "id", "matched_count",
            "independent_non_substrate_reflections", "strongest_reference_missing",
            "missing_strong", "missing_count")} for c in candidates[:top or 5]],
        "assessment": assessment,
        "radiation": radiation if radiation is not None else "CuKa",
        "radiation_source": "explicit" if radiation is not None else "default_assumption",
        "screening_range_deg": scan_result.get("span"),
        "source_columns": headers,
        "selected_phases": selected,
        "plotted_phases": final_phases,
        "plotted_phase_fallback": fallback,
        "labels_added": [m.get("label") for m in report.get("labels", [])],
        "composite_labels": [m.get("label") for m in report.get("labels", []) if m.get("composite")],
        "sticks": bool(sticks),
        "review_required": True,
        **(candidate_evidence if candidate_only else {}),
        "phase_selection_note": ("按指定卡片限定候选；仅标注受支持候选，不确认物相。" if candidate_only else
                                 "用户指定物相，直接标注。" if phases else
                                 "由原始扫描自动筛出的支持物相，候选只是证据不是结论；请核对组成与全部峰。" if not fallback else
                                 "未得到受支持物相，仅以最高分候选绘图，须人工确认。"),
        "origin_report": report,
        "intermediate": ({"data": str(csv_path), "plot_request": str(plot_file), "base_opju": str(base)}
                         if keep_dir is not None else
                         {"kept": False, "note": "intermediates lived in a private temp dir; pass keep_intermediate=<new dir> to keep them"}),
    }


def portable_peak_figure(scan, output, spec, expected_sha256):
    """One measured trace and provisional, point-bound hkl labels; never an Origin OLE."""
    from hashlib import sha256
    from tempfile import TemporaryDirectory
    import numpy as np
    from pptx import Presentation
    from pptx.enum.chart import XL_DATA_LABEL_POSITION
    from pptx.util import Pt
    from cli_runtime import publish_new_directory
    from origin_spectra import identify_scan
    from xrd_library import select, radiation, card_receipts
    from origin_algorithms import compute_nice_linear_step
    from route_support import xrd_chart_source_table
    from pptx_primitives import Canvas, U
    from panel_delivery import _chart
    from shared_axis_xy import SharedAxisXY
    from reference_chart_figure import verify_chart_tables
    from edit_native import set_semantic_metadata
    import re

    scan, out = Path(scan), Path(output)
    if out.exists() or out.is_symlink() or out.suffix:
        raise ValueError("Supply a new output directory, not a PPTX to overwrite")
    if sha256(scan.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError("Frozen scan changed")
    table = xrd_chart_source_table(scan, radiation=spec["radiation"], allow_windows=True)
    names, cols = table["header"][:2], table["columns"][:2]
    windows=table.get("scan_windows")
    candidates, unknown = select({"phases": spec["phases"]})
    if unknown or not candidates or len(candidates) > 12:
        raise ValueError("Select 1–12 identified library phases, not an unbounded material search")
    x, y = cols
    found = identify_scan(x,y,spec,scan_windows=windows) if windows else identify_scan(x,y,spec)
    offered = {}
    for candidate in found["candidates"]:
        for m in candidate["matched"]:
            k = m["observed_index"]
            if k is not None:
                offered.setdefault(k, []).append((candidate, m))
    labels = []
    for i, peak in sorted(enumerate(found["peaks"]), key=lambda p: -p[1]["height"]):
        matches = offered.get(i, [])
        if len(matches) != 1 or len(labels) >= 8:
            continue
        c, m = matches[0]
        if (c["status"] != "supported" or m["shared_with"] or m.get("possible_references") or len(m.get("hkl_families",[m["hkl"]]))!=1 or not peak["confirmed"]
                or m["observed_shoulder"] or m["observed_overlap"] or m["substrate_overlap"]):
            continue
        if abs(peak["angle"] - m["observed"]) > .001:
            raise ValueError("Candidate match index is not bound to the measured peak")
        idx = peak["row"] - 1  # one-based data row, excluding header
        if x[idx] != peak["sample_angle"] or y[idx] != peak["raw_height"]:
            raise ValueError("Peak label does not index the unchanged source row")
        if any(abs(x[idx] - lab["source_angle_deg"]) < .05 * (max(x)-min(x)) for lab in labels):
            continue  # close pairs stay in the full report; no overlapping slide labels
        label = (c["name"] + " " if len(candidates)>1 else "") + m["hkl"]
        labels.append({"data_index": idx, "source_angle_deg": x[idx], "source_intensity": y[idx],
                       "fitted_apex_deg": peak["angle"], "phase": c["id"], "hkl": m["hkl"], "text": label})
    if windows:
        for label in labels:
            idx=label["data_index"]
            pos,next_run=next((n,v) for n,v in enumerate(windows) if v[1]<=idx<v[2])
            label.update(series_index=pos,series_point_index=idx-next_run[1],scan_window=next_run[0])
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)/"figure"; stage.mkdir()
        cv = Canvas(940, 600, portable=True)
        title = "XRD | " + (scan.stem if len(scan.stem) < 56 else scan.stem[:52] + "…")
        cv.text("Sample", title, 45, 14, 855, 45, size=25, bold=True, font_name="Arial")
        status = ("Candidate hkl (not phase confirmation)" if labels else
                  "No unambiguous supported labels; source trace retained")
        refs = ", ".join(f'{p["name"]} [{p["id"]}]' for p in candidates)
        if len(refs) > 70:
            refs = f"{len(candidates)} candidates (see xrd-report.json)"
        cv.text("Assignment status", status + "  |  " + refs, 45, 66, 855, 32, size=14, font_name="Arial")
        if windows:
            cv.text("Acquired windows",f"{len(windows)} sampled angular windows | Gaps not measured",45,95,855,26,size=12,font_name="Arial")
        chart_id = "measured_xrd"
        panel = {"id": chart_id, "kind": "line", "axes": ["2θ (°)", names[1]], "colors":["#205491"],
                 "workbook_layout":"source_columns"}
        data = np.column_stack(cols)
        if windows:
            from shared_axis_xy import IndependentAxisXY
            header=[names[0],*[f"{names[1]} | window {k}" for k,a,b in windows]]
            plotted=[data[a:b] for k,a,b in windows]
            panel.pop("workbook_layout");panel.update(legend="hide",xy_tables=True)
            shape=_chart(cv,panel,header,None,940,600,xy_rowsets=plotted,xy_data=IndependentAxisXY(header[0]))
        else:
            header,plotted=names,data
            shape=_chart(cv,panel,names,data,940,600,xy_data=SharedAxisXY(names[0]))
        set_semantic_metadata(shape, {"id": chart_id, "role": "quantitative_chart",
                                      "source_file": scan.name, "source_sha256": expected_sha256,
                                      "candidate_phase_ids": [p["id"] for p in candidates]})
        shape.left,shape.top = round(40*U),round((128 if windows else 105)*U)
        shape.width,shape.height = round(850*U),round((432 if windows else 455)*U)
        chart = shape.chart
        for axis, bounds in ((chart.category_axis, (min(x), max(x))),
                             (chart.value_axis, (min(y), max(y) + .18*(max(y)-min(y))))):
            a, b = bounds
            step = compute_nice_linear_step(a, b, 8)
            if step:
                axis.minimum_scale, axis.maximum_scale = math.floor(a/step)*step, math.ceil(b/step)*step
                axis.major_unit = step
        for curve in chart.series:curve.format.line.width = Pt(1.2)
        for item in labels:
            curve=chart.series[item.get("series_index",0)]
            label=curve.points[item.get("series_point_index",item["data_index"])].data_label
            label.text_frame.text = item["text"]
            label.text_frame.paragraphs[0].font.size = Pt(11)
            # At an end of the measured domain, a centered label can cross the Y ticks.
            fraction=(item["source_angle_deg"]-min(x))/(max(x)-min(x))
            label.position=(XL_DATA_LABEL_POSITION.RIGHT if fraction<.035 else
                            XL_DATA_LABEL_POSITION.LEFT if fraction>.965 else XL_DATA_LABEL_POSITION.ABOVE)
        if windows:
            from shared_axis_xy import longest_cache_first
            longest_cache_first(chart,plotted)
        deck = stage/"figure.pptx"; cv.save(deck)
        checked = verify_chart_tables(deck, [(panel, header, plotted)])
        if windows:checked[chart_id]["rows"]=sum(checked[chart_id]["series_rows"])
        reopened = next(s.chart for s in Presentation(deck).slides[0].shapes if s.has_chart)
        got={(n,int(d.xpath("./c:idx")[0].get("val"))):"".join(t.text or "" for t in d.xpath("./c:tx/c:rich//a:t"))
             for n,curve in enumerate(reopened.series) for d in curve._element.xpath("./c:dLbls/c:dLbl")}
        if got!={(p.get("series_index",0),p.get("series_point_index",p["data_index"])):p["text"] for p in labels}:
            raise ValueError("Native data-label text/index is not bound to the supplied curve")
        report = {"source": scan.name, "source_sha256": expected_sha256, "source_columns": names,
                  "source_rows": len(x), "figure_sha256": sha256(deck.read_bytes()).hexdigest(),
                  "backend":"native_pptx_xy_chart", "source_order_preserved":True, "workbook_readback":checked,
                  "radiation_components_angstrom": radiation(spec), "library_sources":card_receipts(candidates),
                  "labels":labels, "screening":found, "review_required":True,
                  "label_scope":"Unambiguous, supported measured peaks only, strongest first with slide spacing. All peaks, shoulders and unassigned signals remain in the report and raw chart. No phase fractions or automatic phase confirmation.",
                  "host_started":False, "origin_ole":False, "visual_validation":"not_run"}
        if windows:
            report.update(source_columns=table["header"],acquired_windows=found["peak_finding"]["per_window"],
                          window_scope="Native XY series are separated at explicit scan_window boundaries; adjacent X/Y columns per window. No reference absence credited in unsampled gaps or tolerance-wide window edges.")
        (stage/"xrd-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), "utf8")
        if sha256(scan.read_bytes()).hexdigest() != expected_sha256:
            raise ValueError("Source changed during build")
        publish_new_directory(stage, out)
    return report


def _single_graph_name(path: Path) -> str:
    from origin_panel_data import _plots
    from origin_native import reopen
    from origin_spectra import index, workspace, stage

    out = Path(str(path) + ".probe.opju")
    if out.exists():
        out.unlink()
    try:
        with workspace(out) as (op, folder):
            original = stage(Path(path), folder)
            graph = reopen(op, original, None)
            return graph.name
    finally:
        if out.exists():
            try:
                out.unlink()
            except OSError:
                pass


def _first_dataset(path: Path) -> str:
    from origin_panel_data import _plots
    from origin_native import reopen
    from origin_spectra import workspace, stage

    out = Path(str(path) + ".probe2.opju")
    if out.exists():
        out.unlink()
    try:
        with workspace(out) as (op, folder):
            original = stage(Path(path), folder)
            graph = reopen(op, original, None)
            names = list(_plots(op, graph))
            if not names:
                raise ValueError("The built Origin graph has no plottable dataset")
            return names[0]
    finally:
        if out.exists():
            try:
                out.unlink()
            except OSError:
                pass


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scan", type=Path)
    parser.add_argument("output", type=Path, help="new OPJU")
    parser.add_argument("--phases", nargs="*")
    parser.add_argument("--composition")
    parser.add_argument("--substrate", nargs="*")
    parser.add_argument("--radiation")
    parser.add_argument("--tolerance", type=float)
    parser.add_argument("--shift", type=float)
    parser.add_argument("--zero-shift", type=float)
    parser.add_argument("--top", type=int)
    parser.add_argument("--max-peaks", type=int, default=8)
    parser.add_argument("--label-pt", type=float)
    parser.add_argument("--print-width-mm", type=float)
    parser.add_argument("--rotation", type=int, choices=(0, 90), default=0)
    parser.add_argument("--resolve", type=float, help="2theta resolution for unresolved overlap attribution")
    parser.add_argument("--no-co-label", action="store_true", help="do not write composite labels for unresolved overlaps")
    parser.add_argument("--no-sticks", action="store_true")
    parser.add_argument("--no-annotate", action="store_true")
    parser.add_argument("--report", type=Path, help="optional JSON report path")
    args = parser.parse_args(argv)
    if args.report:
        from spectral_inputs import new_output

        new_output(args.report, args.scan, args.output)
    report = run(args.scan, args.output, phases=args.phases, composition=args.composition,
                 substrate=args.substrate, radiation=args.radiation, tolerance=args.tolerance,
                 shift=args.shift, zero_shift=args.zero_shift, top=args.top,
                 max_peaks=args.max_peaks, label_pt=args.label_pt, print_width_mm=args.print_width_mm,
                 rotation=args.rotation, sticks=not args.no_sticks, annotate=not args.no_annotate,
                 resolve=args.resolve, co_label=None if not args.no_co_label else False)
    if args.report:
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
    print(json.dumps({k: report[k] for k in ("output", "pipeline", "peaks", "selected_phases",
                                             "plotted_phases", "labels_added", "review_required")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
