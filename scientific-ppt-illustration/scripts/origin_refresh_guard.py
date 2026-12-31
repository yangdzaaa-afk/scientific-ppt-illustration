"""Read native XY ownership and measure clipping without changing any axes."""

import math
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import numpy as np


@contextmanager
def probe(op):
    names = ("Helper", "X", "Y", "Err", "Rows")
    saved = {"spiRefresh" + n: op.get_lt_str("spiRefresh" + n) for n in names}
    try:
        op.set_lt_str("spiRefreshHelper", str(Path(__file__).with_suffix(".c").resolve()))
        if op.lt_float('run.LoadOC("%(spiRefreshHelper$)",16)') != 0:
            raise ValueError("Cannot inspect native Origin worksheet ownership")
        yield
    finally:
        for name, value in saved.items():
            op.set_lt_str(name, value or "")


def ownership(op, sheet, x, y, name):
    from origin_projects import column_formulas

    formula = column_formulas(sheet)[y]
    if not isinstance(formula, str) or formula:
        raise ValueError("Select a measured Y column without a worksheet formula")
    sheet.activate()
    status = op.lt_float(f"spi_refresh_source({x},{y},{sheet.rows})")
    if isinstance(status, (float, int)) and 1 < status <= sheet.rows + 1:
        raise ValueError(f"Cell formula, link or unknown reference at Y row {int(status)-1}")
    if status != 1:
        raise ValueError({
            -2: "Origin mirror column",
            -3: "Origin write protection or analysis lock",
            -4: "Origin analysis output",
            -5: "Column shared with a dependent operation",
        }.get(status, "Cannot verify Origin column protection"))
    xn = op.get_lt_str("spiRefreshX")
    if not xn or op.get_lt_str("spiRefreshY") != name:
        raise ValueError("Native worksheet and graph datasets differ")
    if op.lt_float("wks.hasDC") != 0:
        raise ValueError("External data connector present or unverified")
    if op.lt_float("wks.db.auto") != 0 or any(sheet.get_str(k) != "" for k in ("db.conn", "db.sql")):
        raise ValueError("External database query present or unverified")
    return dict(x_dataset=xn, y_dataset=name, checked_rows=sheet.rows,
                checks=["column_formula", "cell_references", "write_protection",
                        "incoming_operations", "outgoing_operations", "mirror",
                        "data_connector", "database_query", "project_plot_bindings"])


def lens_state(graph):
    from origin_lens import verify

    if not any(layer.label(n) for layer in graph for n in ("SampleRing", "DetailRing")):
        return None
    if len(graph) != 2:
        raise ValueError("Cannot identify the linked magnifier")
    region = verify(graph)
    return dict(region=region, events=[
        layer.label(n).get_str("script") for layer, n in zip(graph, ("SampleRing", "DetailRing"))
    ])


_PLOT_FAILURE = {
    -1: "Project.ActiveLayer is not a graph layer",
    -2: "index outside DataPlots.Count",
    -3: "DataPlots(index) unavailable",
    -4: "DataPlot.GetDataRange",
    -5: "XYRange.GetXColumn",
    -6: "XYRange.GetYColumn",
    -7: "multiple Y columns",
    -8: "X/Y row mismatch",
    -9: "GetDatasetNames(Y,X,Err)",
    -10: "empty Y error name",
    -11: "Y/error row mismatch",
    -12: "multiple Y error columns",
    -13: "GetDatasetNames(Y,X)",
    -14: "GetNamesOfDatasets failed",
    -15: "no Y error column but range does not have exactly two datasets",
    -16: "range datasets differ from named X/Y",
    -17: "empty X name",
    -18: "empty Y name",
    -19: "LT_set_str(X)",
    -20: "LT_set_str(Y)",
    -21: "LT_set_str(Err)",
    -22: "LT_set_str(Rows)",
}


def bindings(op, graph):
    """Read actual native ranges; pairing by adjacency or equivalent values is unsafe."""
    from origin_panel_data import DATASET

    curves = []
    for i, layer in enumerate(graph):
        layer.activate()
        if any(layer.get_int(axis + ".breaks.count") != 0 for axis in "xy"):
            raise ValueError("Cannot certify visibility with axis breaks")
        primary, errors = {}, {}
        for j, plot in enumerate(layer.plot_list()):
            pid = layer.get_int(f"plot{j+1}.pid")
            where = f"{graph.name} layer={i} plot={j} dataset={plot.name} pid={pid}"
            if pid not in (200, 201, 202, 231):
                raise ValueError(f"{where}: unsupported plot type")
            status = op.lt_float(f"spi_refresh_plot({j})")
            if status != 1:
                reason = _PLOT_FAILURE.get(status, "unknown native probe result")
                raise ValueError(f"{where}: spi_refresh_plot returned {status}: {reason}")
            x, y, err, rows = (op.get_lt_str("spiRefresh" + k) for k in ("X", "Y", "Err", "Rows"))
            if not all(DATASET.fullmatch(n or "") for n in (x, y)):
                raise ValueError(f"{where}: invalid worksheet X/Y names {x!r}, {y!r}")
            if err == "-" and pid != 231:
                err = ""
            elif not DATASET.fullmatch(err or ""):
                raise ValueError(f"{where}: missing or invalid Y error identity {err!r}")
            if pid == 231:
                if plot.name != err or y in errors:
                    raise ValueError(f"{where}: unverified Y error binding {err!r} for {y!r}")
                errors[y] = (x, err, rows)
            else:
                if plot.name != y or y in primary:
                    raise ValueError(f"{where}: repeated or mismatched Y binding {y!r}")
                primary[y] = dict(layer=i, plot=j, dataset=y, x=x, error=err, rows=rows,
                                  group=plot.group, pid=pid,
                                  xlim=list(layer.xlim[:2]), ylim=list(layer.ylim[:2]))
        for y, (x, err, rows) in errors.items():
            curve = primary.get(y)
            if not curve or curve["x"] != x or curve["rows"] != rows or curve["error"] not in ("", err):
                raise ValueError("Cannot pair Y error with its measured curve")
            curve["error"] = err
        curves.extend(primary.values())
    graph[0].activate()
    return dict(curves=curves, lens=lens_state(graph))


def inspect_project(op, graph, sheet, x, y, name):
    with probe(op):
        proof = ownership(op, sheet, x, y, name)
        from origin_panel_data import DATASET
        if not DATASET.fullmatch(name):
            raise ValueError("Unknown native dataset")
        selected = None
        for page in op.graph_list("p"):
            page.activate()
            if page.name != graph.name:
                for layer in page:
                    layer.activate()
                    for j, plot in enumerate(layer.plot_list()):
                        if plot.name == name or op.lt_float(f'spi_refresh_other({j},"{name}")') != 1:
                            raise ValueError(f"Dataset shared with graph {page.name} or ownership unverified")
                continue
            selected = bindings(op, page)
            uses = []
            for c in selected["curves"]:
                if name in (c["x"], c["error"]):
                    raise ValueError("Y dataset is also shared as X or error")
                if name == c["dataset"]:
                    uses.append(c)
            if (not uses or len(uses) != (2 if selected["lens"] else 1)
                    or any(c["x"] != proof["x_dataset"] for c in uses)):
                raise ValueError("Unverified X or shared Y outside a linked magnifier")
        graph.activate()
        graph[0].activate()
        if selected is None:
            raise ValueError("Cannot verify project graph list")
        return proof, selected


def native_values(headers, data, sheet, x, y, claims):
    """Unannotated XY files retain the existing native-coordinate contract."""
    from manuscript_quantities import HEADER_UNIT, _unit

    labels = list(sheet.get_labels("U"))
    long_names = sheet.get_labels("L")

    def unit(label):
        match = HEADER_UNIT.search(label.strip())
        return (match[1] or match[2]).strip() if match else ""

    # New SPI graphs often carry the units in the worksheet long name.
    # Never use tick labels or an axis title to infer source coordinates.
    for col in (x, y):
        stated = unit(long_names[col])
        labels[col] = labels[col].strip()
        if stated and _unit(stated):
            if labels[col] and _unit(labels[col]) != _unit(stated):
                raise ValueError("Conflicting worksheet long name and units")
            labels[col] = labels[col] or stated

    csv_units = [unit(h) for h in headers]
    if not csv_units[1] and _unit(headers[1]):
        csv_units[1] = headers[1].strip()
    for j, col in enumerate((x, y)):
        source = csv_units[j]
        dest = labels[col].strip()
        if not source or source == dest:
            continue
        a, b = _unit(source), _unit(dest)
        if not a or not b or a[0] != b[0] or a[2] != b[2] or (j == 0 and a != b):
            raise ValueError("CSV and native worksheet coordinate units conflict")
        ratio = Decimal(a[1]) / Decimal(b[1])
        data[:, j] = [float(Decimal(str(v)) * ratio) for v in data[:, j]]
    if not np.isfinite(data).all():
        raise ValueError("Nonfinite converted data")
    if labels[y] and any(_unit(c["unit"]) != _unit(labels[y]) for c in claims):
        raise ValueError("Claim units must match the native Y column")
    return dict(csv_y_unit=csv_units[1], native_y_unit=labels[y])


def _outside(x, y, error, xlim, ylim):
    # Relative to actual bounds only: a fixed absolute epsilon hides nanoamp excursions.
    def beyond(v, limits):
        lo, hi = sorted(map(float, limits))
        if not math.isfinite(lo) or not math.isfinite(hi) or lo == hi:
            raise ValueError("Unverified axis limits")
        return (v < np.nextafter(lo, -np.inf)) | (v > np.nextafter(hi, np.inf))

    out_x = beyond(x, xlim)
    def rows(v):
        return (np.flatnonzero(out_x | beyond(v, ylim)) + 1).tolist()

    points = rows(y)
    ends = [] if error is None else [
        [row, side] for side, values in (("minus", y-error), ("plus", y+error))
        for row in rows(values)
    ]
    return dict(point_count=len(points), point_rows=points,
                endpoint_count=len(ends), error_endpoints=ends)


def visibility(state, before, after):
    reports = []
    for c in state["curves"]:
        name, error = c["dataset"], c["error"]
        x, old = before[name]
        _, new = after[name]
        err = None
        if error:
            if error not in before or not np.array_equal(before[error][0], x):
                raise ValueError("Y error lacks matching sampled X")
            err = before[error][1]
            if len(err) != len(x) or not np.isfinite(err).all() or np.any(err < 0):
                raise ValueError("Expected finite nonnegative Y error")
        if (c["rows"] not in ("0:-1", f"0:{len(x)-1}") or
                not all(np.isfinite(v).all() for v in (x, old, new))):
            raise ValueError("Expected complete finite plotted ranges")
        first, last = (_outside(x, v, err, c["xlim"], c["ylim"]) for v in (old, new))
        old_points = set(first["point_rows"])
        old_ends = set(map(tuple, first["error_endpoints"]))
        points = [i for i in last["point_rows"] if i not in old_points]
        ends = [e for e in last["error_endpoints"] if tuple(e) not in old_ends]
        detail = bool(state["lens"] and c["layer"] == 1)
        reports.append(dict(c, intentional_zoom=detail, before=first, after=last,
                            error_model="symmetric_y_envelope" if error else None,
                            newly_outside=dict(point_count=len(points), point_rows=points,
                                               endpoint_count=len(ends), error_endpoints=ends),
                            needs_review=not detail and bool(points or ends)))
    return reports
