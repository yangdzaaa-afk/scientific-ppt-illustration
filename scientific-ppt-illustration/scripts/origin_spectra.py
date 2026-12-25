# SPDX-License-Identifier: MIT
"""Native spectral edits on a verified copy of a worksheet-backed Origin graph."""

import math
import re
from pathlib import Path

from lxml import etree
from origin_projects import (
    fingerprint,
    index,
    number,
    patch_graph,
    publish,
    stage,
    workspace,
)


def match_peaks(x, y, references, tolerance, prominence):
    import numpy as np
    from scipy.signal import find_peaks

    if (
        len(x) != len(y)
        or len(x) < 3
        or not np.isfinite([x, y]).all()
        or not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0))
    ):
        raise ValueError("Use a finite monotone two-theta scan")
    number(tolerance, 1e-9, 180)
    peaks = find_peaks(y, prominence=number(prominence, 0, 1e30))[0]
    matches, pending = [], []
    for ref in references:
        if not re.fullmatch(r"[\w .()+,−-]{1,64}", ref["label"]):
            raise ValueError("Use plain phase and Miller-index labels")
        angle = number(ref["angle"], 0, 180)
        selected = [int(i) for i in peaks if abs(x[i] - angle) <= tolerance + 1e-12]
        if len(selected) != 1:
            pending.append(
                {"reference": ref, "candidates": [float(x[i]) for i in selected]}
            )
            continue
        i = selected[0]
        matches.append(
            {
                "row": i + 1,
                "x": float(x[i]),
                "height": float(y[i]),
                "label": ref["label"],
            }
        )
    if len({r["row"] for r in matches}) != len(matches):
        raise ValueError("Multiple references identify the same peak")
    return matches, pending


def fill(op, folder, plot, rule, verify):
    op.set_lt_str("spiSpectrumC", str(Path(__file__).with_suffix(".c").resolve()))
    if op.lt_float('run.LoadOC("%(spiSpectrumC$)",16)') != 0:
        raise RuntimeError("Cannot load the Origin line format reader")
    path = folder / "fill.xml"
    path.unlink(missing_ok=True)
    op.set_lt_str("spiSpectrumXML", str(path))
    try:
        op.lt_float(f'spi_spectrum_fill({plot},"%(spiSpectrumXML$)",0)')
        tree = etree.parse(
            str(path), etree.XMLParser(resolve_entities=False, no_network=True)
        )
        values = {"Line/LineFillAreaAuto": 0, "Line/LineFillArea": int(rule["enabled"])}
        if "color" in rule:
            if not re.fullmatch("#[0-9a-fA-F]{6}", rule["color"]):
                raise ValueError("Expected #RRGGBB")
            values["Patterns/Above/Fill/FillColor"] = op.ocolor(
                tuple(bytes.fromhex(rule["color"][1:]))
            )
        for key, value in values.items():
            field = tree.find("Root/" + key)
            if field is None or (verify and int(field.text) != value):
                raise ValueError("Missing or changed fill property " + key)
            field.text = str(value)
        if not verify:
            tree.write(str(path), encoding="UTF-8", xml_declaration=True)
            op.lt_float(f'spi_spectrum_fill({plot},"%(spiSpectrumXML$)",1)')
    finally:
        op.set_lt_str("spiSpectrumC", "")
        op.set_lt_str("spiSpectrumXML", "")


def edit(source, spec, output):
    from origin_native import reopen
    from origin_package import digest
    from origin_panel_data import _plots, _same_plots

    if spec.get("technique") not in {"XPS", "XANES", "EXAFS", "XRD"}:
        raise ValueError("Specify XRD, XPS, XANES or EXAFS")
    if spec.keys() - {
        "graph",
        "layer",
        "technique",
        "dataset",
        "references",
        "tolerance",
        "prominence",
        "fill",
        "style",
        "plot",
        "x",
        "y",
        "source_sha256",
        "reference_source",
        "phases",
        "cifs",
        "radiation",
        "range",
        "min_intensity",
        "max_peaks",
    }:
        raise ValueError("Unsupported spectrum edit")
    if output.suffix.lower() != ".opju" or output.is_symlink():
        raise ValueError("Use a new OPJU")
    with workspace(output) as (op, folder):
        original = stage(source, folder)
        pin = digest(original.read_bytes())
        if spec.get("source_sha256", pin) != pin:
            raise ValueError("Source changed")
        graph = reopen(op, original, spec.get("graph"))
        name, j = graph.name, spec.get("layer", 0)
        before = fingerprint(op)
        layer = index(graph, j)
        layer.activate()
        ids = [p.name for p in layer.plot_list()]
        dataset = spec["dataset"]
        if ids.count(dataset) != 1:
            raise ValueError("Expected a unique dataset on this layer")
        i = ids.index(dataset)
        coordinates = _plots(op, graph)
        patch = {k: spec[k] for k in ("layer", "style", "x", "y") if k in spec}
        if spec.get("plot"):
            if spec["plot"].keys() - {
                "color",
                "line_pt",
                "symbol_size",
                "line_style",
                "group",
            }:
                raise ValueError("Unsupported curve property")
            patch["plots"] = [{"dataset": dataset, "index": i, **spec["plot"]}]
        changed = bool(patch.keys() - {"layer"})
        rule = spec.get("fill")
        if rule is not None and (
            type(rule.get("enabled")) is not bool or rule.keys() - {"enabled", "color"}
        ):
            raise ValueError("Specify enabled and optional fill color")
        references = spec.get("references")
        source_note = spec.get("reference_source")
        phase_summary = []
        if spec.get("phases"):
            if spec["technique"] != "XRD":
                raise ValueError("Library phases apply to XRD only")
            if references:
                raise ValueError("Use references or phases, not both")
            from xrd_library import reference_peaks

            xs, _ = coordinates[dataset]
            derived = reference_peaks({
                "phases": spec["phases"],
                "cifs": spec.get("cifs", []),
                "radiation": spec.get("radiation", "CuKa"),
                "range": spec.get("range", [max(0.0, min(xs) - 1), min(180.0, max(xs) + 1)]),
                "min_intensity": spec.get("min_intensity", 5.0),
                "max_peaks": spec.get("max_peaks", 8),
            })
            references = derived["references"]
            source_note = derived["reference_source"]
            phase_summary = derived["phases"]
        matches, pending = [], []
        if references:
            if (
                spec["technique"] != "XRD"
                or not str(source_note or "").strip()
            ):
                raise ValueError("Supply XRD two-theta reference provenance")
            matches, pending = match_peaks(
                *coordinates[dataset],
                references,
                spec.get("tolerance", 0.25),
                spec.get("prominence", 0),
            )
        if not matches and not changed and rule is None:
            raise ValueError(f"No unambiguous edits: {pending}")

        def apply(g, check):
            active = g[j]
            active.activate()
            if changed:
                patch_graph(g, patch, check, op)
            if rule is not None:
                fill(op, folder, i, rule, check)
            low, high = active.ylim[:2]
            span_y = high - low
            span_x = active.xlim[1] - active.xlim[0]
            placed = []
            for row in sorted(matches, key=lambda item: (item["x"], item["label"])):
                # Phase-prefixed labels are wider than bare Miller indices and
                # need extra clearance so the text does not sit on the peak.
                offset = 0.10 if len(row["label"]) > 8 else 0.06
                if any(abs(row["x"] - x) < 0.045 * span_x for x in placed):
                    offset += 0.07
                placed.append(row["x"])
                y = min(high - 0.04 * span_y, row["height"] + offset * span_y)
                if (
                    not low < row["height"] < y
                    or not active.xlim[0] <= row["x"] <= active.xlim[1]
                ):
                    raise ValueError("Peak label needs more axis headroom")
                if check:
                    obj = active.label(row["object"])
                    if (
                        not obj
                        or obj.text != row["label"]
                        or obj.get_int("attach") != 2
                        or any(
                            not math.isclose(
                                obj.get_float(k), v, abs_tol=abs(span) * 0.002
                            )
                            for k, v, span in (
                                ("x", row["x"], active.xlim[1] - active.xlim[0]),
                                ("y", y, high - low),
                            )
                        )
                    ):
                        raise ValueError("Native peak label changed")
                else:
                    obj = active.add_label(row["label"])
                    obj.set_int("attach", 2)
                    obj.set_float("x", row["x"])
                    obj.set_float("y", y)
                    row["object"] = obj.name

        apply(graph, False)
        result = folder / "revised.opju"
        if not op.save(str(result)):
            raise RuntimeError("Cannot save spectrum")
        graph = reopen(op, result, name)
        apply(graph, True)
        if (
            fingerprint(op) != before
            or not _same_plots(coordinates, _plots(op, graph))
            or digest(source.read_bytes()) != pin
        ):
            raise ValueError("Source data or bindings changed")
        op.new()
        publish(result, output)
    return {
        "graph": name,
        "layer": j,
        "dataset": dataset,
        "labels": matches,
        "pending": pending,
        "reference_source": source_note,
        **({"phases": phase_summary} if phase_summary else {}),
        "review_required": True,
        "data_verified": True,
    }
