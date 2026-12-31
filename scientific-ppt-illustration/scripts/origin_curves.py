# SPDX-License-Identifier: MIT
"""Explicit ragged XY and symmetric Y-error bindings. No fitting or interpolation."""

import csv
from contextlib import contextmanager

import numpy as np
from origin_algorithms import match_sheet_name, resolve_strict_col_index


@contextmanager
def sheets(path, item, cached=None):
    if cached is not None:
        yield lambda key: cached
        return
    if path.suffix.lower() == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            cache = {}

            def fetch(key):
                if key is None:
                    if len(book.sheetnames) != 1:
                        raise ValueError("Select a worksheet per curve")
                    key = 0
                name = match_sheet_name(book.sheetnames, key)
                if name not in cache:
                    cache[name] = list(book[name].values)
                return name, cache[name]

            yield fetch
        finally:
            book.close()
    else:
        delim = item.get(
            "delimiter", "\t" if path.suffix.lower() in (".txt", ".tsv") else ","
        )
        with path.open(encoding=item.get("encoding", "utf-8-sig"), newline="") as f:
            rows = list(csv.reader(f, delimiter=delim))

        def text_rows(key):
            if key is not None:
                raise ValueError("Text files have no worksheets")
            return None, rows

        yield text_rows


def blank(v):
    return v is None or isinstance(v, str) and not v.strip()


def curve_table(path, item, *, _polar_prepared=False, _cached=None):
    headers, columns, bindings = [], [], []
    from polarization_sources import active as is_polarization, binding as polarization_binding
    polar = [] if is_polarization(item) else None
    if polar is not None and not _polar_prepared:
        from polarization_voltage import resolve
        resolve(item,path,{})
    pairing = None
    with sheets(path, item, _cached) as fetch:
        if item.get("auto_yerr"):
            from origin_errors import pair_curves
            specs, pairing = pair_curves(fetch, item)
        else:
            specs = item["curves"]
        if not isinstance(specs, list) or not specs or item.get("kind") == "contour":
            raise ValueError("curves requires one or more XY selections")
        for spec in specs:
            if (
                set(spec)
                - {"sheet", "header_row", "x", "y", "yerr", "name", "missing", "kind"}
                or not {"x", "y"} <= spec.keys()
            ):
                raise ValueError("Expected x, y and optional yerr selections")
            if spec.get("kind", "line") not in (
                "scatter",
                "line",
                "line_symbol",
                "column",
            ):
                raise ValueError("Unsupported curve kind")
            name, rows = fetch(spec.get("sheet", item.get("sheet")))
            h = spec.get("header_row", item.get("header_row", 1))
            if type(h) is not int or not 1 <= h < len(rows):
                raise ValueError("header_row is 1-based")
            names = ["" if blank(v) else str(v) for v in rows[h - 1]]
            roles = ["x", "y"] + (["yerr"] if "yerr" in spec else [])
            ix = [resolve_strict_col_index(names, spec[k]) for k in roles]
            if len(set(ix)) != len(ix):
                raise ValueError("Duplicate column within a curve")
            if (not pairing and len(ix) == 3 and path.suffix.lower() == ".xlsx"
                    and "technique" not in item):
                from origin_errors import check_explicit
                check_explicit(names[ix[1]], names[ix[2]])
            if polar is not None:
                polar.append(polarization_binding(item, names[ix[0]], names[ix[1]], names[ix[2]] if len(ix)==3 else None))
            policy = spec.get("missing", item.get("missing", "reject"))
            if policy not in ("reject", "gap"):
                raise ValueError("Unknown missing policy")
            values = [[r[i] if i < len(r) else None for i in ix] for r in rows[h:]]
            while values and all(blank(v) for v in values[-1]):
                values.pop()
            if len(values) < 2:
                raise ValueError("Too few rows in curve")
            a = np.empty((len(values), len(ix)))
            for k, row in enumerate(values):
                for j, value in enumerate(row):
                    if (
                        blank(value)
                        and policy == "gap"
                        and j
                        and blank(row[1])
                        and all(blank(v) for v in row[1:])
                    ):
                        a[k, j] = np.nan
                        continue
                    try:
                        if isinstance(value, bool):
                            raise TypeError
                        a[k, j] = float(value)
                        if not np.isfinite(a[k, j]) or j == 2 and a[k, j] < 0:
                            raise ValueError
                    except (TypeError, ValueError) as exc:
                        raise ValueError(
                            f"Invalid {roles[j]} at row {k + h + 1} of {name or path.name}"
                        ) from exc
            if np.isfinite(a[:, 1]).sum() < (
                1 if spec.get("kind") == "scatter" and "drawing" in item else 2
            ):
                raise ValueError("Too few complete pairs")
            if polar is not None:
                from polarization_voltage import convert
                if polar[-1].get("family") in ("gitt","nyquist","tafel"):
                    from gitt_trace import scaled
                    for j,role in enumerate(roles):a[:,j]=scaled(a[:,j],polar[-1],role)
                else:a[:,0]=convert(a[:,0],polar[-1])
            start = len(columns)
            for j, i in enumerate(ix):
                title = polar[-1]["plot_x"] if j==0 and polar is not None else spec.get("name", names[i]) if j == 1 else names[i]
                if polar is not None and polar[-1].get("family") in ("gitt","nyquist","tafel") and j:
                    if polar[-1]["family"]=="nyquist":from nyquist_trace import alias
                    elif polar[-1]["family"]=="tafel":from tafel_trace import alias
                    else:from gitt_trace import alias
                    title=(alias(spec["name"],polar[-1]) if "name" in spec else polar[-1]["plot_y"]) if j==1 else polar[-1]["plot_yerr"]
                if not isinstance(title, str) or not title.strip():
                    raise ValueError("Missing column name")
                headers.append(title.strip())
                columns.append(a[:, j])
            bindings.append(
                {
                    "sheet": name,
                    "kind": spec.get("kind"),
                    "header_row": h,
                    "source_columns": ix,
                    "rows": len(a),
                    "gaps": int(np.isnan(a[:, 1]).sum()),
                    "x": start,
                    "y": start + 1,
                    "yerr": start + 2 if len(ix) == 3 else -1,
                }
            )
    data = np.full((max(map(len, columns)), len(columns)), np.nan)
    for i, col in enumerate(columns):
        data[: len(col), i] = col
    if polar is not None:
        if polar and polar[0].get("family")=="nyquist":
            from nyquist_trace import verify_labels
            verify_labels([headers[b["y"]] for b in bindings])
        item["polarization_basis"] = polar
    if pairing:
        from origin_errors import check_formats
        check_formats(path, bindings)
        # Leave inferred yerr out of the request: on re-read, check identity
        # again rather than treating last time's ordinal as user authority.
        item.setdefault("curves", [{"x": s["x"], "y": s["y"]} for s in specs])
        item["error_pairing"] = pairing
        if len(bindings) == 1:
            item.setdefault("axes", headers[:2])
    item["column_map"] = bindings
    return headers, data


def apply_axis_options(layer, item):
    from origin_algorithms import compute_nice_linear_step, resolve_origin_tick_bitmask

    if "tick_direction" in item or "minor_ticks" in item:
        flag = resolve_origin_tick_bitmask(
            item.get("tick_direction", "in"), show_minor=item.get("minor_ticks", True)
        )
        layer.lt_exec(f"layer.x.ticks={flag};layer.y.ticks={flag};")
    cap = item.get("max_ticks")
    if cap is not None:
        if type(cap) is not int or not 3 <= cap <= 30:
            raise ValueError("max_ticks must be 3..30")
        for axis in ("x", "y"):
            if layer.axis(axis).scale != 1:
                continue
            a, b, _ = getattr(layer, axis + "lim")
            step = compute_nice_linear_step(a, b, cap)
            if step:
                getattr(layer, "set_" + axis + "lim")(step=step)


def validate_scales(data, bindings, item):
    for axis in ("x", "y"):
        scale = item.get(axis + "_scale", "linear")
        if scale not in ("linear", "log10"):
            raise ValueError("Use linear or log10")
        if scale == "log10":
            for mapping in bindings:
                vals = data[:, mapping[axis]]
                if axis == "y" and mapping["yerr"] >= 0:
                    vals = vals - data[:, mapping["yerr"]]
                if np.any(vals <= 0):
                    raise ValueError(f"Nonpositive {axis} or error limit on log axis")
