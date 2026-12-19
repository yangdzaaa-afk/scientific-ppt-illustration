# SPDX-License-Identifier: MIT
"""Native overview/detail pairs and measured image profiles for Origin."""

import csv
import json
import math
import re
from itertools import zip_longest

import numpy as np
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx_primitives import Canvas, U, paint
from scipy import ndimage as ndi


def lines(specs, roi, pixels, step, centered):
    from origin_layers import series_colors

    if not isinstance(specs, list) or not 1 <= len(specs) <= 4:
        raise ValueError("Provide one to four named profile paths")
    names = [spec["name"] for spec in specs]
    if len(set(names)) != len(names) or not all(
        isinstance(n, str) and n.strip() for n in names
    ):
        raise ValueError("Provide distinct nonempty profile names")
    colors = series_colors(names)
    x, y, w, h = roi
    result = []
    for i, spec in enumerate(specs):
        color = spec.get("color", colors[i])
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Use RGB hex profile colors")
        ends = np.asarray([spec["start"], spec["end"]], float)
        if ends.shape != (2, 2) or not np.isfinite(ends).all():
            raise ValueError("Use finite profile endpoints")
        ends = ends - [x, y]
        if np.any(ends < 0) or np.any(ends > [w - 1, h - 1]):
            raise ValueError("Profile endpoints must be within the selected ROI")
        distance = math.dist(*ends)
        if distance == 0:
            raise ValueError("Coincident profile endpoints")
        # Use actual unfiltered samples along pixel rows/columns. For other
        # segments use bilinear samples no further apart than one pixel.
        n = math.ceil(distance) + 1
        exact = np.any(ends[0] == ends[1]) and np.array_equal(ends, np.rint(ends))
        if exact:
            positions = ends[0].astype(int) + np.arange(n)[:, None] * np.sign(
                ends[1] - ends[0]
            ).astype(int)
            values = pixels[positions[:, 1], positions[:, 0]]
            axis = np.arange(n, dtype=float)
        else:
            positions = np.linspace(*ends, n)
            values = ndi.map_coordinates(
                pixels, positions.T[::-1], order=1, prefilter=False
            )
            axis = np.linspace(0, distance, n)
        if centered:
            axis -= distance / 2
        result.append(
            {
                "name": names[i],
                "color": color,
                "local": ends,
                "distance": axis * step,
                "values": values,
                "sampling": "pixel_centers" if exact else "bilinear",
            }
        )
    if len({v["color"].lower() for v in result}) != len(result):
        raise ValueError("Use distinct profile colors")
    return result


def region(cfg, roi, pixels, read, shape, step):
    """Measure one selected connected component without extrapolating its edge."""
    from skimage.filters import threshold_otsu
    from skimage.measure import find_contours

    x, y, w, h = roi
    if ("mask" in cfg) == ("threshold" in cfg):
        raise ValueError("Select one explicit threshold or registered mask")
    selected = {}
    if "mask" in cfg:
        a = read(cfg["mask"])
        if (
            a.shape != shape
            or not np.isin(a, [0, 1, 255, 65535]).all()
            or np.unique(a[a > 0]).size != 1
            or "dark" in cfg
        ):
            raise ValueError(
                "Use a registered binary mask matching the source dimensions"
            )
        binary = a[y : y + h, x : x + w] > 0
    else:
        level = cfg["threshold"]
        if level == "otsu":
            # Preserve exact discrete gray levels in the histogram for integer samples.
            if (
                np.min(pixels) >= 0
                and np.max(pixels) <= 65535
                and np.array_equal(pixels, np.rint(pixels))
            ):
                level = float(threshold_otsu(pixels.astype(np.uint16)))
            else:
                level = float(threshold_otsu(pixels))
        if type(level) not in (int, float) or not math.isfinite(level):
            raise ValueError("Use a numeric threshold or otsu")
        binary = pixels <= level if cfg.get("dark", False) else pixels > level
        selected["threshold"] = level
    seed = cfg["seed"]
    if (
        len(seed) != 2
        or any(type(v) != int for v in seed)
        or not (x <= seed[0] < x + w and y <= seed[1] < y + h)
    ):
        raise ValueError("Seed must be an integer pixel center within the ROI")
    labels, _ = ndi.label(binary)
    number = labels[seed[1] - y, seed[0] - x]
    if not number:
        raise ValueError("The selected seed must lie in foreground")
    mask = labels == number
    if mask[[0, -1], :].any() or mask[:, [0, -1]].any():
        raise ValueError("The selected object meets the ROI boundary. Enlarge the ROI")
    area = int(mask.sum()) * step**2
    yy, xx = ndi.center_of_mass(mask)
    selected.update(
        pixel_count=int(mask.sum()),
        area=area,
        equivalent_diameter=2 * math.sqrt(area / math.pi),
        centroid_xy_px=[xx + x, yy + y],
    )
    # Retain holes. Contours are for display only. Area counts observed pixels.
    return selected, mask, find_contours(mask.astype(float), 0.5, fully_connected="low")


def write_graphs(cfg, root, profiles, unit):
    fields = []
    columns = []
    curves = []
    for i, trace in enumerate(profiles, 1):
        x, y = f"Distance{i}", f"Signal{i}"
        fields.extend([x, y])
        columns.extend([trace["distance"], trace["values"]])
        curves.append({"name": trace["name"], "x": x, "y": y, "kind": "line"})
    with (root / "profiles.csv").open("x", encoding="utf8", newline="") as stream:
        out = csv.writer(stream)
        out.writerow(fields)
        out.writerows(zip_longest(*columns))
    xlabel = "Offset from midpoint" if cfg.get("centered") else "Distance"
    graph = {
        "id": "profiles",
        "source": "profiles.csv",
        "axes": [f"{xlabel} ({unit})", cfg.get("signal_axis", "Gray value")],
        "curves": curves,
        "colors": [v["color"] for v in profiles],
        "legend": "auto" if len(profiles) > 1 else "hide",
    }
    drawing = {}
    for key, axis in (("xlim", "distance"), ("ylim", "values")):
        if key in cfg:
            a, b, c = cfg[key]
            if (
                not np.isfinite([a, b, c]).all()
                or c <= 0
                or not a < b
                or any(t[axis].min() < a or t[axis].max() > b for t in profiles)
            ):
                raise ValueError("Graph limits must contain all measurements")
            drawing[key] = [a, b, c]
    if drawing:
        graph["drawing"] = drawing
    request = {"figures": [{"panels": [graph]}]}
    (root / "request.json").write_text(
        json.dumps(request, ensure_ascii=False, indent=2), encoding="utf8"
    )
    deck = {
        "id": "overview",
        "native": "microscopy.pptx",
        "slide": 1,
        "label": cfg.get("label", "a"),
    }
    chart = {**graph, "label": cfg.get("profile_label", "b"), "legend": "hide"}
    combined = {
        "purpose": "paper",
        "figures": [{"panels": [deck, chart]}],
        "request": {
            "page": [160, 90],
            "columns": 2,
            "labels": True,
            "label_pt": 10,
            "aspect": 1.14,
            "margin": 3,
            "clearance": 2,
            "line_pt": 4,
            "font": "Arial",
            **cfg.get("layout", {}),
        },
    }
    (root / "compose.json").write_text(
        json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf8"
    )


def caption(canvas, name, value, x, y, w, h, size, *, bold=False, ink="21343D"):
    shape = canvas.text(name, value, x, y, w, h, size, ink)
    frame = shape.text_frame
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
    frame.word_wrap = False
    for p in frame.paragraphs:
        p.alignment = PP_ALIGN.LEFT
        if bold:
            for run in p.runs:
                run.font.bold = True
    return shape


def draw(source, shape, roi, step, unit, profiles, outline, measurement, out, cfg):
    if measurement:
        from skimage.measure import approximate_polygon

    # Pair layout. Each image has an independent affine map, but the two
    # pictures share one unmodified image part in the presentation.
    rows = math.ceil(len(profiles) / 2)
    width = 708
    canvas = Canvas(width, 532 + rows * 44 + (76 if measurement else 0), portable=True)
    accent = "FFC349"
    for i, (x, y, w, h) in enumerate([(0, 0, shape[1], shape[0]), roi]):
        origin = 364 * i
        scale = min(344 / w, 412 / h)
        left = origin + (344 - scale * w) / 2
        top = 42 + (412 - scale * h) / 2
        name = "Detail" if i else "Full field"
        shapes = [
            caption(canvas, name + " title", name, origin, 0, 344, 39, 24, bold=True)
        ]
        pic = canvas.slide.shapes.add_picture(
            str(source), *[round(v * U) for v in (left, top, w * scale, h * scale)]
        )
        pic.name = name + " image"
        shapes.append(pic)
        if not i:
            rx, ry, rw, rh = roi
            box = canvas.rect(
                "Detail bounds",
                left + rx * scale,
                top + ry * scale,
                rw * scale,
                rh * scale,
                None,
            )
            shapes.append(paint(box, None, accent, 3.6))
        else:
            pic.crop_left, pic.crop_top = x / shape[1], y / shape[0]
            pic.crop_right, pic.crop_bottom = (
                (shape[1] - x - w) / shape[1],
                (shape[0] - y - h) / shape[0],
            )
            commands = []
            for path in outline:
                points = approximate_polygon(path, tolerance=0.3 / scale)
                if len(points) < 4:
                    points = path
                commands.extend(
                    [
                        (
                            "M" if j == 0 else "L",
                            left + (u + 0.5) * scale,
                            top + (v + 0.5) * scale,
                        )
                        for j, (v, u) in enumerate(points)
                    ]
                )
                commands.append(("Z",))
            if commands:
                shapes.append(
                    canvas.path("Measured region", commands, None, accent, 2.7)
                )
            for t in profiles:
                line = [
                    (op, left + (u + 0.5) * scale, top + (v + 0.5) * scale)
                    for op, (u, v) in zip(("M", "L"), t["local"])
                ]
                members = [
                    canvas.path(t["name"] + " halo", line, None, ("FFFFFF", 85), 5.6),
                    canvas.path(t["name"] + " trace", line, None, t["color"], 3.5),
                ]
                # Direction matters for asymmetric profiles. A dot marks the
                # first sample without changing the measured segment length.
                x0, y0 = line[0][1:]
                x1, y1 = line[1][1:]
                size = min(5, math.dist((x0, y0), (x1, y1)) / 6)
                if (
                    size >= 2
                    and size < x0 - origin < 344 - size
                    and top + size < y0 < top + h * scale - size
                ):
                    members.append(
                        canvas.ellipse(
                            t["name"] + " start",
                            x0 - size,
                            y0 - size,
                            2 * size,
                            2 * size,
                            t["color"],
                            "FFFFFF",
                            1.5,
                        )
                    )
                shapes.append(canvas.group(t["name"] + " transect", members))
        target = w * step / 3
        power = 10 ** math.floor(math.log10(target))
        length = max(mult * power for mult in (0.5, 1, 2, 5) if mult * power <= target)
        if not i and "bar" in cfg:
            length = cfg["bar"]
        bar = length * scale / step
        if not (0 < bar <= min(170, w * scale)):
            raise ValueError("Bar must fit the calibrated field")
        shapes.append(canvas.rect(name + " scale bar", origin, 478, bar, 6, "21343D"))
        shapes.append(
            caption(
                canvas,
                name + " scale",
                f"{length:.6g} {unit}",
                origin + bar + 14,
                456,
                330 - bar,
                46,
                22,
            )
        )
        canvas.group(name, shapes)
    canvas.rect("Separator", 0, 506, width, 1.5, "CBD7DB")
    for i, trace in enumerate(profiles):
        top = 516 + 44 * (i // 2)
        left = 364 * (i % 2)
        canvas.group(
            trace["name"] + " key",
            [
                canvas.rect(
                    trace["name"] + " swatch", left, top + 17, 45, 5, trace["color"]
                ),
                caption(
                    canvas,
                    trace["name"] + " label",
                    trace["name"],
                    left + 60,
                    top,
                    284,
                    40,
                    23,
                ),
            ],
        )
    if measurement:
        top = 526 + rows * 44
        for i, (label, value) in enumerate(
            [
                ("Projected area", f"{measurement['area']:.3g} {unit}²"),
                (
                    "Equivalent diameter",
                    f"{measurement['equivalent_diameter']:.3g} {unit}",
                ),
            ]
        ):
            left = 364 * i
            canvas.group(
                label,
                [
                    caption(
                        canvas,
                        label + " caption",
                        label,
                        left,
                        top,
                        344,
                        33,
                        20,
                        ink="485F6C",
                    ),
                    caption(
                        canvas,
                        label + " value",
                        value,
                        left,
                        top + 32,
                        344,
                        44,
                        28,
                        bold=True,
                    ),
                ],
            )
    canvas.save(out / "microscopy.pptx")


def study(cfg, source, shape, root, read, info, step, unit, roi):
    pixels = read(cfg["source"], roi=roi)
    if not all(isinstance(cfg.get(k, False), bool) for k in ("centered", "dark")):
        raise ValueError("centered and dark must be boolean")
    profiles = lines(cfg["paths"], roi, pixels, step, cfg.get("centered", False))
    info["length_unit"] = unit
    info["profiles"] = {
        t["name"]: {
            "samples": len(t["values"]),
            "sampling": t["sampling"],
            "length": float(np.ptp(t["distance"])),
            "color": t["color"],
        }
        for t in profiles
    }
    outline = []
    measurement = None
    if any(k in cfg for k in ("threshold", "mask", "seed", "dark")):
        if "seed" not in cfg:
            raise ValueError("Supply one foreground seed in full-image coordinates")
        measurement, mask, outline = region(cfg, roi, pixels, read, shape, step)
        np.save(root / "roi_mask.npy", mask)
        info["region"] = measurement
    write_graphs(cfg, root, profiles, unit)
    draw(source, shape, roi, step, unit, profiles, outline, measurement, root, cfg)
