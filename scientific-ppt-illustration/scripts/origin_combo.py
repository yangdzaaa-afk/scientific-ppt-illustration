# SPDX-License-Identifier: MIT
"""Editable stacked columns on the left, independent XY overlays on the right."""

import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

KINDS = {"line": "l", "scatter": "s", "line_symbol": "y"}


def column_roles(headers, item):
    """Resolve stack and right overlay columns by the same physical headers for reading and drawing."""
    stack, overlays = item.get("stack"), item.get("right")
    if (
        not isinstance(stack, list)
        or len(stack) < 2
        or not isinstance(overlays, list)
        or not overlays
        or not isinstance(item.get("right_title"), str)
        or not item["right_title"].strip()
        or any(not isinstance(col, str) or not col for col in stack)
        or any(
            not isinstance(p, dict)
            or p.keys() != {"column", "kind"}
            or not isinstance(p["column"], str)
            or p["kind"] not in KINDS
            for p in overlays
        )
        or set(item).intersection(
            {"curves", "template", "x_scale", "y_scale", "reverse_x"}
        )
    ):
        raise ValueError(
            "Specify at least two stack columns and one or more right overlays with a shared right_title on linear axes"
        )
    order = stack + [p["column"] for p in overlays]
    if (
        len(set(headers)) != len(headers)
        or len(set(order)) != len(order)
        or set(order) != set(headers[1:])
    ):
        raise ValueError(
            "Each distinct Y header must appear exactly once in stack or right"
        )
    return [headers.index(name) for name in stack], [headers.index(p["column"]) for p in overlays]


def organization(headers, data, item):
    stack, right = column_roles(headers, item)
    dx = np.diff(data[:, 0])
    if (
        not np.isfinite(data).all()
        or not len(dx)
        or (not (dx > 0).all() and not (dx < 0).all())
        or (data[:, stack] < 0).any()
    ):
        raise ValueError(
            "Use distinct monotone numeric X, finite values and non-negative stacked quantities"
        )
    return stack + right


def draw(sheet, graph, item, headers, data):
    from origin_native import origin_text

    ids = organization(headers, data, item)
    item["combo_columns"] = ids
    n = len(item["stack"])
    left = graph[0]
    for col in ids[:n]:
        if left.add_plot(sheet, col, 0, type=213) is None:
            raise ValueError("Origin refused stacked column")
    left.group()
    left.rescale()
    right = graph.add_layer(2)
    for col, spec in zip(ids[n:], item["right"], strict=True):
        if right.add_plot(sheet, col, 0, type=KINDS[spec["kind"]]) is None:
            raise ValueError("Origin refused right overlay")
    right.rescale("x")
    gaps = np.abs(np.diff(data[:, 0]))
    if (
        len(gaps) < 9
        and np.allclose(gaps, gaps[0])
        and abs(left.xlim[2]) < gaps[0] * 0.95
    ):
        left.set_xlim(left.xlim[0], left.xlim[1], float(gaps[0]))
    right.label("YR").text = origin_text(item["right_title"])
    right.lt_exec("legend.show=0;")
    left.activate()
    # Preserve stack order (bottom first). Keep native legend sample links.
    if item.get("legend") == "hide":
        left.lt_exec("legend.show=0;")
    else:
        left.lt_exec("legend -r;")
        entries = [str(i + 1) for i in range(n)] + [
            f"2.{i + 1}" for i in range(len(item["right"]))
        ]
        legend = left.label("Legend")
        legend.text = "\n".join(rf"\l({x}) %({x})" for x in entries)
        legend.set_float("fsize", 19)
        # Keep a band for the legend without changing any underlying quantities.
        for layer in graph:
            low, high, step = layer.ylim
            layer.set_ylim(
                low, high + (high - low) * min(0.8, 0.105 * len(entries)), step
            )
        left.activate()


def style(op, graph, item, headers, appearance):
    from colorsys import hls_to_rgb

    from origin_package import digest

    colors = appearance.get("colors")
    if not colors:
        hue = int(digest("|".join(headers).encode())[:4], 16) / 65536
        colors = [
            "#{:02X}{:02X}{:02X}".format(
                *tuple(
                    round(v * 255)
                    for v in hls_to_rgb(
                        (hue + 0.618 * i) % 1,
                        0.50 if name in item["stack"] else 0.25,
                        0.60,
                    )
                )
            )
            for i, name in enumerate(headers[1:])
        ]
    if len(colors) != len(headers) - 1 or len({c.upper() for c in colors}) != len(
        colors
    ):
        raise ValueError("Provide a distinct color for each Y column, in source order")
    item["colors"] = list(colors)
    plots = [p for layer in graph for p in layer.plot_list()]
    for p, col in zip(plots, item["combo_columns"], strict=True):
        p.color = colors[col - 1]
    right = graph[1]
    right.activate()
    if len(item["right"]) == 1:
        color = right.plot_list()[0].get_int("color")
        op.lt_exec(f"layer.y2.label.color={color};")
        right.label("YR").set_int("color", color)
    graph[0].activate()
    op.lt_exec("layer.unit=1;layer.left=20;layer.width=60;doc -uw;")


def verify_combo(op, graph, item, data):
    from openpyxl.utils import get_column_letter
    from origin_native import linked_right, origin_text
    from PIL import Image

    left, right = graph[0], graph[1]
    n = len(item["stack"])
    ids = item["combo_columns"]
    if (
        not linked_right(graph)
        or not np.allclose(left.xlim[:2], right.xlim[:2])
        or right.label("YR").text != origin_text(item["right_title"])
        or [p.group for p in left.plot_list()] != [1] + [2] * (n - 1)
        or [p.name for layer in graph for p in layer.plot_list()]
        != ["PanelData_" + get_column_letter(i + 1) for i in ids]
        or left.ylim[1] < data[:, ids[:n]].sum(axis=1).max() - 1e-9
        or ["#{:02X}{:02X}{:02X}".format(*tuple(p.color)) for p in right.plot_list()]
        != [item["colors"][j - 1].upper() for j in ids[n:]]
    ):
        raise ValueError(
            "Changed stacked grouping, limits, linked axes or overlay bindings"
        )
    # Grouped Origin plots report the group's palette index instead of each
    # segment's fill. Verify segment colors at their actual stack heights.
    left.activate()
    if op.lt_float("layer.unit") != 1:
        raise ValueError("Unexpected stacked layer units")
    x, y, w, h = [
        op.lt_float("layer." + k) / 100 for k in ("left", "top", "width", "height")
    ]
    with TemporaryDirectory() as d:
        file = Path(d) / "stack.png"
        graph.save_fig(str(file), width=1600)
        with Image.open(file) as im:
            pixels = np.asarray(im.convert("RGB"), dtype=int)
    height, width = pixels.shape[:2]
    xmin, xmax, _ = left.xlim
    ymin, ymax, _ = left.ylim
    xs = width * (x + w * (data[:, 0] - xmin) / (xmax - xmin))
    cumulative = np.zeros(len(xs))
    for col in ids[:n]:
        values = data[:, col]
        ys = height * (y + h * (ymax - cumulative - values / 2) / (ymax - ymin))
        cumulative += values
        if not values.any():
            continue
        rgb = np.array(list(bytes.fromhex(item["colors"][col - 1][1:])))
        for j in np.argsort(-values):
            if values[j] <= 0:
                break
            a, b = round(xs[j]), round(ys[j])
            region = pixels[max(0, b - 3) : b + 4, max(0, a - 10) : a + 11]
            if (np.abs(region - rgb).max(axis=2) < 4).any():
                break
        else:
            raise ValueError(
                f"Cannot verify visible fill and stack position of column {col + 1}"
            )
    item["verified_colors"] = list(item["colors"])


def event_positions(events, limits):
    lo, hi = limits
    result = []
    if not isinstance(events, list) or not events:
        raise ValueError("Supply one or more explicit events")
    for e in events:
        if (
            not isinstance(e, dict)
            or e.keys() - {"x", "label"}
            or type(e.get("x")) not in (float, int)
            or not lo < e["x"] < hi
            or not isinstance(e.get("label", ""), str)
            or any(x == e["x"] for x, _ in result)
        ):
            raise ValueError(
                "Event must have a unique interior X and optional text label"
            )
        result.append((e["x"], e.get("label", "")))
    return result


def add_events(layer, item, data):
    from origin_native import origin_text

    if item.get("kind", "line") not in KINDS or "curves" in item or "template" in item:
        raise ValueError("Events require shared numeric X on a standard XY graph")
    events = event_positions(item["events"], (data[:, 0].min(), data[:, 0].max()))
    layer.activate()
    low, high, _ = layer.ylim
    xmin, xmax, _ = layer.xlim
    objects = []
    for x, label in events:
        line = layer.add_line(x, low, x, high)
        line.width = 1.5
        line.type = 2
        note = None
        if label:
            note = layer.add_label(origin_text(label))
            note.set_int("attach", 2)
            note.set_float("fsize", 20)
            note.set_float("x1", x + 0.012 * (xmax - xmin))
            note.set_float("y1", high - 0.03 * (high - low))
        objects.append([line.obj.Name, note.obj.Name if note else None])
    item["event_objects"] = objects


def verify_events(layer, item):
    from origin_native import origin_text

    low, high, _ = layer.ylim
    for event, (line, note) in zip(item["events"], item["event_objects"], strict=True):
        obj = layer.label(line)
        if (
            not obj
            or obj.get_int("attach") != 2
            or not all(
                math.isclose(obj.get_float(k), v, abs_tol=1e-10)
                for k, v in zip(
                    ("x1", "y1", "x2", "y2"),
                    (event["x"], low, event["x"], high),
                    strict=True,
                )
            )
            or (note and layer.label(note).text != origin_text(event["label"]))
        ):
            raise ValueError("Event position or label changed")
