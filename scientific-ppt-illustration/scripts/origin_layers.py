# SPDX-License-Identifier: MIT
"""Native Origin additions after primary layer sizing."""

import numpy as np
from origin_algorithms import compute_nice_linear_step as step
from origin_native import origin_text, style_graph


def series_colors(names):
    """Generate a restrained palette from the current series identities."""
    from colorsys import hls_to_rgb
    from hashlib import sha256

    keys = sorted(set(names))
    seed = int.from_bytes(sha256("|".join(keys).encode()).digest()[:2], "big") / 65536
    lookup = {}
    for i, key in enumerate(keys):
        hue = (seed + i / max(len(keys), 1)) % 1
        lookup[key] = "#%02X%02X%02X" % tuple(
            round(255 * v) for v in hls_to_rgb(hue, 0.36, 0.56)
        )
    return [lookup[n] for n in names]


def extra_layer(op, graph, rect):
    layer = graph.add_layer()
    layer.activate()
    layer.lt_exec("layer.unit=1;")
    for k, val in zip(("left", "top", "width", "height"), rect):
        layer.set_float(k, float(val))
    layer.lt_exec(f"layer.factor=1;layer.color={op.ocolor((255, 255, 255))};")
    for name in ("XB", "YL", "Legend"):
        if layer.label(name):
            layer.label(name).set_int("show", 0)
    return layer


def equal_limits(drawing, ratio):
    """Pad only the shorter coordinate range so circles and angles remain true."""
    x, y = (list(drawing[k]) for k in ("xlim", "ylim"))
    dx, dy = x[1] - x[0], y[1] - y[0]
    for limits, delta in ((x, ratio * dy - dx), (y, dx / ratio - dy)):
        if delta > 0:
            limits[0] -= delta / 2
            limits[1] += delta / 2
    return x, y


def equalize(op, layer, drawing):
    layer.activate()
    old = int(op.lt_float("layer.unit"))
    try:
        op.lt_exec("layer.unit=4;")
        ratio = op.lt_float("layer.width") / op.lt_float("layer.height")
    finally:
        op.lt_exec(f"layer.unit={old};")
    x, y = equal_limits(drawing, ratio)
    layer.set_xlim(*x)
    layer.set_ylim(*y)


def decorate(op, graph, item, data, opts, *, explicit_colors=None):
    layer = graph[0]
    layer.activate()
    d = item["drawing"]
    plots = layer.plot_list()
    colors = [p.color for p in plots]
    if explicit_colors is None:
        explicit_colors = bool(item.get("colors") or opts.get("colors"))
    if not item.get("colors") and d.get("groups"):
        groups = d["groups"]
        names = {g: item["curves"][groups.index(g)].get("name", str(g)) for g in groups}
        choices = opts.get("colors") if explicit_colors else None
        palette = (
            {g: choices[i % len(choices)] for i, g in enumerate(names)}
            if choices
            else dict(zip(names, series_colors(list(names.values()))))
        )
        for plot, group in zip(plots, groups, strict=True):
            plot.color = palette[group]
        colors = [p.color for p in plots]
    for i in d.get("muted", []):
        plots[i].color = "#C5CED4"
    for i in d.get("fills", []):
        c = op.ocolor(tuple(round(255 * 0.68 + v * 0.32) for v in plots[i].color))
        plots[i].set_fill_area(c, 9, c)
    sheet = op.find_sheet("w", "[PanelData]1")
    if "diameters" in d:
        sizes = np.asarray(d["diameters"], float)
        if len(sizes) != len(data) or not np.isfinite(sizes).all() or sizes.min() < 0:
            raise ValueError("Invalid diameter data")
        sheet.cols = 3
        sheet.from_list(2, sizes.tolist(), lname="Diameter (pt)", axis="N")
        plots[0].symbol_kind = 2
        for axis, values in zip(("x", "y"), data.T):
            if axis + "lim" in d:
                continue
            delta = 0.09 * (np.ptp(values) or 1)
            layer.axis(axis).set_limits(
                min(values) - delta,
                max(values) + delta,
                step(min(values) - delta, max(values) + delta),
            )
        plots[0].symbol_size = op.modi_col(1)
        plots[0].symbol_sizefactor = 1
    if d.get("equal_units"):
        equalize(op, layer, d)
    else:
        for axis in ("x", "y"):
            if axis + "lim" in d:
                layer.axis(axis).set_limits(*d[axis + "lim"])
    if d.get("hide_ticks"):
        layer.lt_exec(
            "layer.x.showlabels=0;layer.y.showlabels=0;layer.x.ticks=0;layer.y.ticks=0;"
        )
    labels = list(d.get("labels", []))
    if "categories" in d:
        from openpyxl.utils import get_column_letter

        categories = d["categories"]
        if (not isinstance(categories, list) or not categories or
                not all(isinstance(k, str) and k.strip() for k in categories)):
            raise ValueError("Supply category text, indexed from X = 1")
        # Origin's type 2 displays text in worksheet row X. Keep this auxiliary
        # column separate from the original numeric columns and bindings.
        column = sheet.cols
        sheet.cols = column + 1
        sheet.obj[column].SetDataFormat(op.po.DF_TEXT)
        sheet.from_list(column, [origin_text(k) for k in categories], lname="Category", axis="N")
        graph.activate()
        layer.activate()
        if "xlim" not in d:
            layer.set_xlim(0.5, len(categories)+0.5, 1)
        name = "PanelData_"+get_column_letter(column+1)
        layer.lt_exec(f"layer.x.showlabels=1;layer.x.ticks=0;layer.x.label.type=2;layer.x.label.dataset$={name};doc -uw;")
        item["category_column"] = column
    for x, y, text in labels:
        note = layer.add_label(origin_text(str(text)))
        note.set_int("attach", 2)
        note.set_float("fsize", opts.get("tick_pt", 24))
        if opts.get("font"):
            note.set_int("font", int(op.lt_float(f"font({opts['font']})")))
        note.set_float("x1", float(x))
        note.set_float("y1", float(y))
    if not {"inset", "broken_axis", "marginal"}.intersection(d):
        return
    layer.lt_exec("layer.unit=1;")
    left, top, w, h = [layer.get_float(k) for k in ("left", "top", "width", "height")]
    x, y = data[:, :2].T
    kind = {"scatter": "s", "line": "l", "line_symbol": "y", "column": "c"}[
        item["curves"][0]["kind"]
    ]
    if "inset" in d:
        a, b, c, e = map(float, d["inset"])
        if (
            not a < b
            or not c < e
            or not np.any((x >= a) & (x <= b) & (y >= c) & (y <= e))
        ):
            raise ValueError("Empty inset")
        for x1, y1, x2, y2 in [(a, c, b, c), (b, c, b, e), (b, e, a, e), (a, e, a, c)]:
            layer.add_line(x1, y1, x2, y2).type = 2
        xmin, xmax, _ = layer.xlim
        ymin, ymax, _ = layer.ylim

        xx = (x - xmin) / (xmax - xmin)
        yy = (ymax - y) / (ymax - ymin)
        if kind != "s":
            samples = max(2, min(30, 100000 // len(x)))
            xx = np.linspace(xx[:-1], xx[1:], samples)
            yy = np.linspace(yy[:-1], yy[1:], samples)
        roi_x = sorted(((a - xmin) / (xmax - xmin), (b - xmin) / (xmax - xmin)))
        roi_y = sorted(((ymax - c) / (ymax - ymin), (ymax - e) / (ymax - ymin)))

        def cost(pos):
            u, v, width, height = pos
            # Include the left and bottom tick labels, as well as the ROI itself.
            x0, x1 = u - 0.14, u + width + 0.04
            y0, y1 = v - 0.04, v + height + 0.11
            points = np.count_nonzero((xx > x0) & (xx < x1) & (yy > y0) & (yy < y1))
            overlap = max(0, min(x1, roi_x[1]) - max(x0, roi_x[0])) * max(
                0, min(y1, roi_y[1]) - max(y0, roi_y[0])
            )
            return points / xx.size + overlap, -width

        candidates = [
            (u, v, width, height)
            for width, height in ((0.40, 0.39), (0.36, 0.30))
            for u in (0.95 - width, 0.16)
            for v in (0.05, 0.88 - height)
        ]
        u, v, width, height = min(candidates, key=cost)
        l = extra_layer(op, graph, (left + u * w, top + v * h, width * w, height * h))
        l.add_plot(sheet, 1, 0, type=kind).color = colors[0]
        l.set_xlim(a, b, step(a, b, 3))
        l.set_ylim(c, e, step(c, e, 3))
    elif "broken_axis" in d:
        a, b = map(float, d["broken_axis"])
        if not min(y) < a < b < max(y) or np.any((y > a) & (y < b)):
            raise ValueError("Select a Y gap containing no samples")
        low, high, _ = layer.ylim
        layer.set_ylim(low, a, step(low, a, 4))
        layer.lt_exec("layer.unit=1;")
        layer.set_float("height", h * 0.435)
        layer.set_float("top", top + h * 0.565)
        layer.lt_exec("layer.factor=1;")
        l = extra_layer(op, graph, (left, top, w, h * 0.435))
        l.add_plot(sheet, 1, 0, type=kind).color = colors[0]
        l.set_xlim(*layer.xlim)
        l.set_ylim(b, high, step(b, high, 4))
        l.lt_exec("layer.x.showlabels=0;layer.x.ticks=0;")
        for t in (layer, l):
            low, high, _ = t.ylim
            start, end, _ = t.xlim
            for u in [start, end]:
                v = high if t is layer else low
                t.add_line(
                    u - 0.016 * (end - start),
                    v - 0.04 * (high - low),
                    u + 0.016 * (end - start),
                    v + 0.04 * (high - low),
                ).width = 3
    else:
        sheet.cols = 6
        layer.set_float("width", w * 0.76)
        layer.set_float("top", top + 0.24 * h)
        layer.set_float("height", h * 0.76)
        layer.lt_exec("layer.factor=1;")
        for j, (values, rect) in enumerate(
            [
                (x, (left, top, w * 0.76, h * 0.18)),
                (y, (left + w * 0.82, top + h * 0.24, w * 0.18, h * 0.76)),
            ]
        ):
            counts, edges = np.histogram(values, bins=d["marginal"])
            levels = np.r_[0, np.repeat(counts, 2), 0]
            coords = np.repeat(edges, 2)
            a, b = (levels, coords) if j else (coords, levels)
            sheet.from_list(2 + 2 * j, a.tolist(), axis="X")
            sheet.from_list(3 + 2 * j, b.tolist(), axis="Y")
            l = extra_layer(op, graph, rect)
            l.add_plot(sheet, 3 + 2 * j, 2 + 2 * j, type="l").color = colors[0]
            l.rescale()
            if j:
                l.set_ylim(*layer.ylim)
            else:
                l.set_xlim(*layer.xlim)
            l.lt_exec("layer.x.showlabels=0;layer.y.showlabels=0;")
    style_graph(op, graph, {k: v for k, v in opts.items() if k != "colors"})
    limits = [(l, l.xlim, l.ylim) for l in graph]
    if not item.get("template"):
        fresh_axes(graph, item, opts)
    for l, xlim, ylim in limits:
        l.set_xlim(*xlim)
        l.set_ylim(*ylim)
    if d.get("hide_ticks"):
        layer.lt_exec(
            "layer.x.showlabels=0;layer.y.showlabels=0;layer.x.ticks=0;layer.y.ticks=0;"
        )
    if "categories" in d:
        layer.lt_exec("layer.x.showlabels=1;layer.x.ticks=0;")
    if "broken_axis" in d:
        graph[1].lt_exec("layer.x.showlabels=0;layer.x.ticks=0;")
    if "marginal" in d:
        for l in list(graph)[1:]:
            l.lt_exec(
                "layer.x.showlabels=0;layer.y.showlabels=0;layer.x.ticks=0;layer.y.ticks=0;"
            )
    layer.activate()


def tick_weights(layer, item, opts):
    """New axes follow the frame weight unless the panel overrides it."""
    import math

    width = opts.get("axis_pt")
    if width is None:
        return
    for key, prop, factor in (
        ("major_tick_pt", "tickthickness", 1),
        ("minor_tick_pt", "mtickthickness", 0.8),
    ):
        value = item.get(key, opts.get(key, round(width*factor,3)))
        if type(value) not in (int,float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid {key}")
        axes = ("x","y","z") if item.get("kind") == "ternary" else ("x","y","x2","y2")
        layer.lt_exec("".join(f"layer.{axis}.{prop}={value};" for axis in axes))


def fresh_axes(graph, item, opts):
    """Apply configurable defaults to new graphs, preserving functional axis roles."""
    import json
    import math
    from pathlib import Path

    from origin_algorithms import resolve_origin_tick_bitmask
    from origin_curves import apply_axis_options

    defaults = json.loads(
        (Path(__file__).resolve().parents[1] / "assets/origin-layout.json").read_text(
            encoding="utf8"
        )
    )["new_graph"]
    settings = defaults | {k: item[k] for k in defaults if k in item}
    bold = settings["text_bold"]
    if type(bold) is not bool:
        raise ValueError("text_bold must be boolean")
    for key in ("symbol_pt", "tick_length_pt", "legend_pt"):
        if (
            type(settings[key]) not in (int, float)
            or not math.isfinite(settings[key])
            or not 0 < settings[key] <= 144
        ):
            raise ValueError(f"Invalid {key}")
    dual = item.get("kind") in ("dual_y", "stacked_combo")
    for i, layer in enumerate(graph):
        layer.activate()
        tick_weights(layer, item, opts)
        # Linked right axes retain the template's functional axis visibility.
        if item.get("kind") == "ternary":
            continue
        if not dual:
            layer.lt_exec(
                "layer.x.showaxes=3;layer.y.showaxes=3;layer.x2.ticks=0;layer.y2.ticks=0;"
            )
        if (
            not dual
            and not item.get("template")
            and not item.get("drawing", {}).get("diameters")
            and item.get("kind") not in ("contour", "box", "raincloud", "violin")
            and any(
                c.get("kind") in ("scatter", "line_symbol")
                for c in item.get("curves", [])
            )
        ):
            # Leave a symbol radius at either end without changing the observations.
            for name in ("x", "y"):
                if layer.axis(name).scale == 1 and name + "lim" not in item.get(
                    "drawing", {}
                ):
                    a, b, _ = getattr(layer, name + "lim")
                    layer.axis(name).set_limits(
                        a - 0.035 * (b - a), b + 0.035 * (b - a)
                    )
        apply_axis_options(layer, settings)
        if dual and i == 1:
            flag = resolve_origin_tick_bitmask(
                settings["tick_direction"], show_minor=settings["minor_ticks"]
            )
            layer.lt_exec(f"layer.y2.ticks={flag};")
        for axis in ("x", "y", "x2", "y2"):
            layer.lt_exec(f"layer.{axis}.label.bold={int(bold)};")
        for axis in ("y2",) if dual and i == 1 else ("x", "y"):
            layer.lt_exec(f"layer.{axis}.ticklength={settings['tick_length_pt']};")
        for name in ("XB", "YL", "XT", "YR"):
            title = layer.label(name)
            if title:
                title.set_int("bold", int(bold))
        legend = layer.label("Legend")
        if legend:
            legend.set_float("fsize", settings["legend_pt"])
            legend.set_int("bold", int(bold))
            if opts.get("font"):
                layer.lt_exec(f"Legend.font=font({opts['font']});")
        # Bubble diameters are a worksheet mapping, not a uniform symbol size.
        if item.get("kind") not in ("box", "violin", "raincloud", "contour") and "diameters" not in item.get("drawing", {}):
            for plot in layer.plot_list():
                plot.symbol_size = settings["symbol_pt"]
    graph[0].activate()
