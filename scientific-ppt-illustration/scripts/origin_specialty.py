# SPDX-License-Identifier: MIT
"""Editable statistical plots bound to unmodified sample columns in Origin."""

import numpy as np
from origin_distributions import validate_compositions
from origin_native import origin_text

TEMPLATES = {
    "box": "Box",
    "violin": "ViolinBox",
    "raincloud": "HalfViolin",
    "ternary": "Ternary",
}


def samples(op, headers, data, item):
    kind = item["kind"]
    ternary = kind == "ternary"
    if ternary:
        validate_compositions(data, item["total"])
    if kind in ("violin", "raincloud") and np.any(np.ptp(data, axis=0) == 0):
        raise ValueError("KDE requires variation in each sample")
    if len(set(headers)) != len(headers):
        raise ValueError("Distinct sample names required")
    sheet = op.new_sheet()
    sheet.cols = len(headers)
    for i, (label, values) in enumerate(zip(headers, data.T, strict=True)):
        # Origin's ternary axes run towards right, top and left, respectively.
        sheet.from_list(
            i,
            values.tolist(),
            lname=origin_text(label),
            axis="ZXY"[i] if ternary else "Y",
        )
    graph = op.new_graph(template=item.get("template", TEMPLATES[kind]))
    layer = graph[0]
    if ternary:
        plots = [layer.add_plot(sheet, 2, 1, 0, type=245)]
    else:
        plots = [layer.add_plot(sheet, i, "#", type=206) for i in range(len(headers))]
    if not all(plots):
        raise ValueError(f"Origin could not bind {kind} data")
    layer.rescale()
    item["origin_plot_id"] = 245 if ternary else 206
    return sheet, graph


def finish_samples(op, layer, item, headers, appearance):
    layer.activate()
    if item.get("legend", "hide") == "hide" and layer.label("Legend"):
        layer.lt_exec("legend.show=0;")
    if item["kind"] == "ternary":
        label = layer.label("ZF")
        if "axis_pt" in appearance:
            layer.lt_exec(f"layer.z.thickness={appearance['axis_pt']};")
        if "tick_pt" in appearance:
            layer.lt_exec(f"layer.z.label.pt={appearance['tick_pt']};")
        if "title_pt" in appearance and label:
            label.set_float("fsize", appearance["title_pt"])
        if "font" in appearance:
            layer.lt_exec(f"layer.z.label.font=font({appearance['font']});")
            if label:
                label.set_int("font", int(op.lt_float(f"font({appearance['font']})")))
        return
    layer.set_xlim(0.5, len(headers) + 0.5, 1)
    if not item.get("template"):
        from origin_layers import series_colors

        palette = appearance.get("colors") or series_colors(headers)
        for i, plot in enumerate(layer.plot_list()):
            plot.color = palette[i % len(palette)]


def fit_frame(item, aspect):
    """Change only the logical panel box used to place an equilateral triangle."""
    x, y, right, bottom = item.setdefault("source_frame", list(item["frame"]))
    w, h = right - x, bottom - y
    width = min(item["size"][0], w * max(1, aspect / (w / h)))
    height = width / aspect
    if height > item["size"][1]:
        height = item["size"][1]
        width = height * aspect
    left = max(0, min((right + x - width) / 2, item["size"][0] - width))
    top = max(0, min((bottom + y - height) / 2, item["size"][1] - height))
    item["frame"] = [
        left,
        top,
        min(left + width, item["size"][0]),
        min(top + height, item["size"][1]),
    ]
    scale = item.setdefault("source_layer_mm", list(item["layer_mm"]))[1] / h
    item["layer_mm"] = [width * scale, height * scale]
