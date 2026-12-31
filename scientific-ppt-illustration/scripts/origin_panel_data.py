# SPDX-License-Identifier: MIT
"""Refresh one measured series per panel in copies of existing Origin projects."""

import ctypes
import json
import re
from shutil import copyfile
from zipfile import ZipFile

from origin_package import scan

DATASET = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:@\d+)?")


def read_updates(value, root, panels):
    from figure_revision import _fields
    from manuscript_quantities import _number, _unit

    if not isinstance(value, dict) or not value or value.keys() - panels.keys():
        raise ValueError("Map data updates to registered Origin panel keys")
    updates = {}
    claim_ids = set()
    for key, spec in value.items():
        if "origin" not in panels[key]:
            raise ValueError(f"{key}: select a registered Origin panel")
        required = ("project", "graph", "book", "sheet", "x", "y", "dataset", "data")
        _fields(spec, required, ("claims",))
        if any(not isinstance(spec[k], str) or not spec[k].strip() for k in required):
            raise ValueError(f"{key}: supply explicit files and Origin short names")
        if spec["x"] == spec["y"] or not DATASET.fullmatch(spec["dataset"]):
            raise ValueError(f"{key}: select distinct X/Y columns and a native dataset")
        project, data = (
            (root / spec[k]).resolve(strict=True) for k in ("project", "data")
        )
        if not project.is_file() or project.suffix.lower() != ".opju":
            raise ValueError(f"{key}: select an existing OPJU project")
        if not data.is_file() or data.suffix.lower() not in {".csv", ".tsv"}:
            raise ValueError(f"{key}: supply a two-column XY CSV or TSV")
        claims = spec.get("claims", [])
        if not isinstance(claims, list):
            raise ValueError(f"{key}: claims must be a list")
        for claim in claims:
            _fields(claim, ("id", "row", "unit", "observations"), ("tolerance",))
            name = claim["id"]
            tolerance = _number(claim.get("tolerance", 0))
            if (
                not isinstance(name, str)
                or not name.strip()
                or name in claim_ids
                or type(claim["row"]) is not int
                or claim["row"] < 1
                or not isinstance(claim["unit"], str)
                or not _unit(claim["unit"])
                or tolerance is None
                or tolerance < 0
                or not isinstance(claim["observations"], list)
                or not claim["observations"]
                or any(not isinstance(obs, dict) for obs in claim["observations"])
            ):
                raise ValueError(
                    f"{key}: each claim needs a unique ID, row, unit and Word observations"
                )
            claim_ids.add(name)
        updates[key] = dict(spec, project=project, data=data, claims=claims)
    return updates


def _plots(op, graph, state=None):
    """Read graph datasets even when an OLE carries no visible worksheets."""
    import numpy as np

    names = list(dict.fromkeys(p.name for layer in graph for p in layer.plot_list()))
    if not names or any(not DATASET.fullmatch(name) for name in names):
        raise ValueError("Use qualified native XY datasets")
    xnames = {}
    if state is not None:
        for curve in state["curves"]:
            for key in (curve["dataset"], curve["error"]):
                if key:
                    if xnames.setdefault(key, curve["x"]) != curve["x"]:
                        raise ValueError("One dataset uses multiple X bindings")
        if set(names) - xnames.keys():
            raise ValueError("Native plot and worksheet names differ")
        # Some hosts expose the Y error only in the primary XYRange.
        names = list(xnames)
    probe = op.new_sheet()
    try:
        probe.cols = 2 * len(names)
        result = {}
        for i, name in enumerate(names):
            xname = xnames.get(name, f"xof({name})")
            probe.lt_exec(f"col({2 * i + 1})={xname};col({2 * i + 2})={name};")
            x, y = (np.asarray(probe.to_list(2 * i + j), dtype=float) for j in (0, 1))
            if len(x) < 2 or len(x) != len(y):
                raise ValueError(f"Cannot verify plotted XY coordinates for {name}")
            result[name] = (x, y)
        return result
    finally:
        probe.get_book().destroy()
        graph[0].activate()


def _same_plots(expected, actual):
    import numpy as np

    return expected.keys() == actual.keys() and all(
        np.array_equal(x, y, equal_nan=True)
        for name in expected
        for x, y in zip(expected[name], actual[name], strict=True)
    )


def _appearance(op, graph):
    from origin_revision import invariants, structure

    # Serialize missing Origin properties consistently (Origin returns NaN).
    return json.dumps((structure(op, graph), invariants(op, graph, {})), sort_keys=True)


def _sheet(op, spec):
    sheets = [
        sheet
        for book in op.pages("w")
        if book.name == spec["book"]
        for sheet in book
        if sheet.name == spec["sheet"]
    ]
    if len(sheets) != 1:
        raise ValueError("Origin sheet short names did not identify one worksheet")
    sheet = sheets[0]
    columns = {sheet.obj[i].Name: i for i in range(sheet.cols)}
    if spec["x"] not in columns or spec["y"] not in columns:
        raise ValueError("Origin X/Y column short names did not match")
    return sheet, columns[spec["x"]], columns[spec["y"]]


def _prepare(op, spec, project, baseline, appearance, original_state=None):
    import numpy as np
    from origin_native import select_graph, table
    from origin_projects import fingerprint
    from origin_refresh_guard import inspect_project, native_values, visibility

    headers, data = table(spec["data"], {})
    name = spec["dataset"]
    if data.shape[1] != 2 or name not in baseline:
        raise ValueError(
            "Supply two XY columns and a dataset present in the bound panel"
        )
    old_x, old_y = baseline[name]
    if not np.isfinite(old_y).all() or not np.array_equal(data[:, 0], old_x):
        raise ValueError(
            "Use a finite measured series with the same X values and row order"
        )
    if any(claim["row"] > len(old_y) for claim in spec["claims"]):
        raise ValueError("Claim row lies outside the plotted dataset")
    op.new()
    copyfile(spec["project"], project)
    if not op.open(str(project)):
        raise ValueError("Cannot open Origin project copy")
    graph = select_graph(op, spec["graph"])
    sheet, x, y = _sheet(op, spec)
    protection, state = inspect_project(op, graph, sheet, x, y, name)
    if (
        (original_state is not None and state != original_state)
        or not _same_plots(baseline, _plots(op, graph, state))
        or _appearance(op, graph) != appearance
    ):
        raise ValueError(
            "Source project graph differs from the currently embedded panel"
        )
    if not np.array_equal(sheet.to_list(x), old_x) or not np.array_equal(
        sheet.to_list(y), old_y
    ):
        raise ValueError(
            "The selected worksheet columns are not the complete plotted series"
        )
    units = native_values(headers, data, sheet, x, y, spec["claims"])
    new_y = data[:, 1]
    changed = int(np.count_nonzero(old_y != new_y))
    if not changed:
        raise ValueError("The selected dataset has no numerical change")
    expected = baseline | {name: (old_x, new_y)}
    report = visibility(state, baseline, expected)
    excluded = {(spec["book"], spec["sheet"], y)}
    protected = fingerprint(op, ignore_values=excluded)
    sheet.from_list(y, new_y.tolist())
    op.lt_exec("doc -uw;")
    if not op.save(str(project)):
        raise ValueError("Cannot save revised Origin project copy")
    op.new()
    if not op.open(str(project)):
        raise ValueError("Cannot reopen revised Origin project copy")
    graph = select_graph(op, spec["graph"])
    sheet, x, y = _sheet(op, spec)
    if (
        inspect_project(op, graph, sheet, x, y, name) != (protection, state)
        or fingerprint(op, ignore_values=excluded) != protected
        or _appearance(op, graph) != appearance
        or not _same_plots(expected, _plots(op, graph, state))
    ):
        raise ValueError(
            "Reopened project changed an unselected dataset, graph property or value"
        )
    samples = [
        dict(
            claim,
            x=float(old_x[claim["row"] - 1]),
            before=float(old_y[claim["row"] - 1]),
            after=float(new_y[claim["row"] - 1]),
        )
        for claim in spec["claims"]
    ]
    return (
        graph,
        expected,
        {
            "dataset": name,
            "points": len(old_y),
            "changed_points": changed,
            "protection": protection,
            "units": units,
            "visibility": report,
            "claims": samples,
        },
    )


def bind_colors(bindings, panels, palette, updates):
    """Map each named dataset to one approved color, including repeated detail layers."""
    if not isinstance(bindings, dict) or not bindings or not palette:
        raise ValueError("Supply Origin panel bindings and a semantic palette")
    for key, mapping in bindings.items():
        if ("origin" not in panels.get(key, {}) or not isinstance(mapping, dict) or not mapping
                or any(not DATASET.fullmatch(name) or not isinstance(entity, str)
                       or entity not in palette["colors"] for name, entity in mapping.items())):
            raise ValueError(f"Unknown Origin panel, dataset or entity: {key}")
        updates.setdefault(key, {})["series_colors"] = {
            name: "#" + palette["colors"][entity].lstrip("#").upper() for name, entity in mapping.items()
        }


def _plot_colors(graph):
    return [(i, p.name, "#" + bytes(p.color).hex().upper())
            for i, layer in enumerate(graph) for p in layer.plot_list()]


def _recolor(op, graph, project, colors):
    from origin_native import select_graph
    from origin_projects import fingerprint

    before = fingerprint(op)
    original = _plot_colors(graph)
    if colors.keys() - {row[1] for row in original}:
        raise ValueError("Palette dataset missing from embedded panel")
    expected = [(i, name, colors.get(name, color)) for i, name, color in original]
    graph_name = graph.name
    for layer in graph:
        layer.activate()
        for plot in layer.plot_list():
            if plot.name in colors:
                plot.color = colors[plot.name]
    graph[0].activate()
    if not op.save(str(project)):
        raise ValueError("Origin could not save recolored project")
    op.new()
    if not op.open(str(project)):
        raise ValueError("Cannot reopen the recolored Origin project")
    graph = select_graph(op, graph_name)
    if _plot_colors(graph) != expected or fingerprint(op) != before:
        raise ValueError("Recolor changed data, formulas, bindings or unselected colors")
    return graph, expected


def stage_updates(deck, page, panels, updates, work):
    """Return a checked donor, destination mapping, and reports for revised projects."""
    from office_session import powerpoint_session
    from origin_decks import opened
    from origin_figures import clipboard_snapshot, restore, transfer
    from origin_projects import worksheet_rows
    from origin_refresh_guard import bindings, probe
    from origin_session import origin_session

    work.mkdir()
    rows = scan(deck)
    donor = work / "donor.pptx"
    pairs, records, expected_plots, appearances = {}, {}, {}, {}
    colors, sheets, states = {}, {}, {}
    sequence = ctypes.windll.user32.GetClipboardSequenceNumber
    with origin_session() as op:
        with powerpoint_session() as app:
            clipboard = clipboard_snapshot()
            initial = sequence()
            clipboard_state = [initial]
            doc = app.Presentations.Add(False)
            try:
                with ZipFile(deck) as package:
                    for i, (key, spec) in enumerate(updates.items(), 1):
                        target = f"{page}/{panels[key]['name']}"
                        old = opened(op, package, rows[target], work)
                        appearance = _appearance(op, old)
                        project = work / f"panel-{i}.opju"
                        state = None
                        if "data" in spec:
                            with probe(op):
                                state = bindings(op, old)
                        baseline = _plots(op, old, state)
                        if "data" in spec:
                            graph, expected, report = _prepare(op, spec, project, baseline, appearance, state)
                        else:
                            graph, expected, report = old, baseline, {"claims": []}
                        if "series_colors" in spec:
                            graph, wanted = _recolor(op, graph, project, spec["series_colors"])
                            appearance = _appearance(op, graph)
                            report["series_colors"] = spec["series_colors"]
                        saved = {tuple(row[:2]): json.dumps(row[2:], default=str) for row in worksheet_rows(op)}
                        if not saved:
                            raise ValueError("Origin source contains no worksheets")
                        graph.activate()
                        size = [op.lt_float("page.width"), op.lt_float("page.height")]
                        title = f"Panel{i}"
                        slide = doc.Slides.Add(i, 12)
                        pasted = transfer(graph, slide, {"size": size}, clipboard_state)
                        pasted.Name = title
                        del pasted, slide
                        pair = f"{i}/{title}"
                        states[pair] = state
                        sheets[pair] = saved
                        if "series_colors" in spec:
                            colors[pair] = wanted
                        pairs[target] = pair
                        expected_plots[pair] = expected
                        appearances[pair] = appearance
                        records[key] = dict(report, project=project, panel=target)
                doc.SaveAs(str(donor), 24)
            finally:
                try:
                    doc.Saved = True
                    doc.Close()
                    del doc
                finally:
                    if clipboard_state[0] != initial:
                        restore(clipboard, clipboard_state[0])
        incoming = scan(donor)
        with ZipFile(donor) as package:
            for pair, expected in expected_plots.items():
                graph = opened(op, package, incoming[pair], work)
                embedded = {tuple(row[:2]): json.dumps(row[2:], default=str) for row in worksheet_rows(op)}
                if not embedded or any(sheets[pair].get(k) != v for k, v in embedded.items()):
                    raise ValueError(f"{pair}: worksheet values or formulas changed during embedding")
                if pair in colors and _plot_colors(graph) != colors[pair]:
                    raise ValueError(f"{pair}: embedded Origin series colors differ")
                state = states[pair]
                if state is not None:
                    with probe(op):
                        if bindings(op, graph) != state:
                            raise ValueError(f"{pair}: native ranges, groups or lens changed")
                if (
                    not _same_plots(expected, _plots(op, graph, state))
                    or _appearance(op, graph) != appearances[pair]
                ):
                    raise ValueError(
                        f"{pair}: Origin data or style changed while embedding"
                    )
        op.new()
    return donor, pairs, records
