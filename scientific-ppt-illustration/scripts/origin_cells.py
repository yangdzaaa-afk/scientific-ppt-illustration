# SPDX-License-Identifier: MIT
"""A native Origin heatmap and its two ordered branch-coordinate worksheets."""

import math

import numpy as np
from origin_native import origin_text, style_graph


def branches(tree, order):
    """Reconstruct U links in matrix cell coordinates without a second clustering."""
    n = len(order)
    if sorted(order) != list(range(n)) or len(tree) != n - 1:
        raise ValueError("Each matrix cell must have one leaf")
    nodes = {v: (i, 0.0, i, i) for i, v in enumerate(order, 1)}
    points = []
    for k, (a, b, height, count) in enumerate(tree):
        if (
            a not in nodes
            or b not in nodes
            or a == b
            or not math.isfinite(height)
            or height < 0
        ):
            raise ValueError("Invalid hierarchy")
        x1, y1, i, m = nodes.pop(a)
        x2, y2, j, r = nodes.pop(b)
        if m + 1 != j or r - i + 1 != count:
            raise ValueError("Tree order and matrix order disagree")
        nodes[n + k] = ((x1 + x2) / 2, height, i, r)
        points.extend([(x1, y1), (x1, height), (x2, height), (x2, y2), (x2, np.nan)])
    return np.asarray(points[:-1])


def annotate(op, layer, title, x, y, opts, *, white=False, rotation=0):
    note = layer.add_label(origin_text(title))
    note.set_int("attach", 2)
    note.set_float("fsize", opts.get("tick_pt", 24))
    if opts.get("font"):
        note.set_int("font", int(op.lt_float(f"font({opts['font']})")))
    if white:
        note.set_int("color", op.ocolor((255, 255, 255)))
    if rotation:
        note.set_float("rotate", rotation)
    note.set_float("x1", x)
    note.set_float("y1", y)


def decorate_cells(op, graph, item, data, opts):
    from origin_layers import extra_layer

    l = graph[0]
    l.activate()
    cells = item["cells"]
    rows, cols = data.shape
    if [len(cells["rows"]), len(cells["columns"])] != [rows, cols]:
        raise ValueError("Cell labels must follow the matrix dimensions")
    l.lt_exec("layer.unit=1;")
    x, y, w, h = [l.get_float(k) for k in ("left", "top", "width", "height")]
    if "trees" in cells:
        l.set_float("top", y + h * 0.2)
        l.set_float("left", x + w * 0.2)
        l.set_float("width", w * 0.8)
        l.set_float("height", h * 0.8)
        l.lt_exec("layer.factor=1;")
        for j, (tree, order) in enumerate(
            zip(cells["trees"], cells["orders"], strict=True)
        ):
            pts = branches(tree, order)
            extent = max(pts[:, 1][np.isfinite(pts[:, 1])])
            lim = 1.025 * (extent or 1.0)
            categories = (0.5, len(order) + 0.5, 1)
            if j:
                coords = pts
                rect = (x + w * 0.2, y, w * 0.8, h * 0.18)
            else:
                coords = np.column_stack((-pts[:, 1], pts[:, 0]))
                rect = (x, y + 0.2 * h, w * 0.18, h * 0.8)
            sheet = op.new_sheet()
            sheet.get_book().name = "ColumnTree" if j else "RowTree"
            sheet.cols = 2
            for k, values in enumerate(coords.T):
                sheet.from_list(
                    k,
                    values.tolist(),
                    axis="XY"[k],
                    lname=("Cell" if k != j else "Height" if j else "Negative height"),
                )
            branch = extra_layer(op, graph, rect)
            p = branch.add_plot(sheet, 1, 0, type="l")
            p.color = "#35485B"
            p.set_float("line.width", max(1, opts.get("axis_pt", 3) * 0.62))
            branch.set_xlim(*(categories if j else (-lim, 0)))
            branch.set_ylim(*((0, lim) if j else categories))
            branch.lt_exec(
                "layer.border=0;layer.x.showaxes=0;layer.y.showaxes=0;layer.x.showlabels=0;layer.y.showlabels=0;"
            )
        style_graph(
            op,
            graph,
            {
                k: v
                for k, v in opts.items()
                if k in ("tick_pt", "font", "title_pt", "axis_pt", "colorbar_pt")
            },
        )
    l.activate()
    l.set_xlim(0.5, cols + 0.5, 1)
    l.set_ylim(0.5, rows + 0.5, 1)
    l.lt_exec(
        "layer.x.showlabels=0;layer.y.showlabels=0;layer.x.ticks=0;layer.y.ticks=0;"
    )
    for tag in ("XB", "YL"):
        if l.label(tag):
            l.label(tag).set_int("show", 0)
    # Thin text only, retaining every leaf, matrix entry and label in the record.
    size = opts.get("tick_pt", 24) / 24
    height = 0.078 * rows * size
    char = 0.032 * cols * size
    stride = max(1, math.ceil(height))
    for i, v in enumerate(cells["rows"], 1):
        if (i - 1) % stride == 0:
            gap = (0.25 * cols if "trees" in cells else 0) + 0.032 * cols
            annotate(
                op, l, str(v), 0.5 - gap - len(str(v)) * char, i + 0.40 * height, opts
            )
    vertical = max(len(str(v)) for v in cells["columns"]) * char > 0.9
    for i, v in enumerate(cells["columns"], 1):
        if (i - 1) % max(1, math.ceil(cols * 0.062 * size)) == 0:
            annotate(
                op,
                l,
                str(v),
                i - (char if vertical else len(str(v)) * char / 2),
                0.5 - 0.018 * rows,
                opts,
                rotation=-90 if vertical else 0,
            )
    if cells.get("numbers") and max(rows, cols) <= 10:
        mid = (data.min() + data.max()) / 2
        for (i, j), v in np.ndenumerate(data):
            txt = f"{v:g}"
            annotate(
                op,
                l,
                txt,
                j + 1 - len(txt) * char / 2,
                i + 1 + 0.4 * height,
                opts,
                white=v > mid,
            )
