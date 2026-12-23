# SPDX-License-Identifier: MIT
"""Create native engineering dimensions for supplied scientific schematics.

Coordinates are logical pixels. The module only annotates explicit endpoints
and labels. It does not infer scale, measure an image, or change a device
geometry.
"""

from __future__ import annotations

import argparse
import json
import math
from time import perf_counter
from pathlib import Path


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    return float(value)


def _color(value, label):
    if not isinstance(value, str) or len(value.lstrip("#")) != 6:
        raise ValueError(f"{label} must be six-digit RGB")
    value = value.lstrip("#")
    try:
        int(value, 16)
    except ValueError as error:
        raise ValueError(f"{label} must be six-digit RGB") from error
    return value.upper()


def _point(value, label):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{label} must be [x, y]")
    return [_number(item, label) for item in value]


def _validate(spec):
    page = spec.get("page", [1200, 675])
    if not isinstance(page, list) or len(page) != 2:
        raise ValueError("page must be [width, height]")
    page = [_number(value, "page") for value in page]
    if min(page) <= 0:
        raise ValueError("page dimensions must be positive")
    dimensions = spec.get("dimensions")
    if not isinstance(dimensions, list) or not dimensions:
        raise ValueError("Supply at least one dimension")
    seen = set()
    prepared = []
    for row in dimensions:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError("Each dimension needs a unique id")
        identity = row["id"].strip()
        if not identity or identity in seen:
            raise ValueError("Dimension ids must be unique and nonempty")
        seen.add(identity)
        axis = row.get("axis", "x")
        if axis not in {"x", "y"}:
            raise ValueError(f"{identity}.axis must be x or y")
        start, end = _point(row.get("start"), f"{identity}.start"), _point(row.get("end"), f"{identity}.end")
        if axis == "x":
            if start[1] != end[1] or start[0] == end[0]:
                raise ValueError(f"{identity} requires distinct horizontal endpoints")
        elif start[0] != end[0] or start[1] == end[1]:
            raise ValueError(f"{identity} requires distinct vertical endpoints")
        if any(value < 0 or value > page[index % 2] for index, value in enumerate(start + end)):
            raise ValueError(f"{identity} endpoints must be inside page")
        label = row.get("label")
        if not isinstance(label, str) or not label.strip() or any(ord(char) < 32 for char in label):
            raise ValueError(f"{identity}.label must be printable text")
        offset = _number(row.get("offset", 24), f"{identity}.offset")
        line_width = _number(row.get("line_width", 1.2), f"{identity}.line_width")
        arrow_size = _number(row.get("arrow_size", 7), f"{identity}.arrow_size")
        text_size = _number(row.get("text_size", 12), f"{identity}.text_size")
        if offset <= 0 or line_width <= 0 or arrow_size <= 0 or text_size <= 0:
            raise ValueError(f"{identity} style dimensions must be positive")
        color = _color(row.get("color", "354F66"), f"{identity}.color")
        prepared.append({
            "id": identity,
            "axis": axis,
            "start": start,
            "end": end,
            "label": label,
            "offset": offset,
            "line_width": line_width,
            "arrow_size": arrow_size,
            "text_size": text_size,
            "color": color,
            "text_rotation": _number(row.get("text_rotation", 270 if axis == "y" else 0), f"{identity}.text_rotation"),
        })
        _validate_geometry(page, prepared[-1])
    return page, prepared


def _line(canvas, name, points, color, width):
    return canvas.path(name, [("M", *points[0]), ("L", *points[1])], None, color, width)


def _triangle(canvas, name, tip, base_a, base_b, color):
    return canvas.path(name, [("M", *tip), ("L", *base_a), ("L", *base_b), ("Z",)], color, None, 0)


def _label_box(row, axis, first, second, offset):
    """Return the same text box used for drawing, before rotation."""
    if axis == "x":
        length = second - first
        return [
            first + length / 2 - max(24, len(row["label"]) * row["text_size"] * 0.35),
            offset - row["text_size"] * 1.4,
            max(48, len(row["label"]) * row["text_size"] * 0.7),
            row["text_size"] * 1.4,
        ]
    length = second - first
    return [
        offset - row["text_size"] * 0.8,
        first + length / 2 - max(24, len(row["label"]) * row["text_size"] * 0.35),
        row["text_size"] * 1.6,
        max(48, len(row["label"]) * row["text_size"] * 0.7),
    ]


def _rotated_bounds(box, angle):
    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
    radians = math.radians(angle)
    cosine, sine = abs(math.cos(radians)), abs(math.sin(radians))
    width = box[2] * cosine + box[3] * sine
    height = box[2] * sine + box[3] * cosine
    return [cx - width / 2, cy - height / 2, width, height]


def _inside_box(box, page, margin=0.0):
    return (
        box[0] >= margin
        and box[1] >= margin
        and box[0] + box[2] <= page[0] - margin
        and box[1] + box[3] <= page[1] - margin
    )


def _validate_geometry(page, row):
    """Reject offset, arrow, line and rotated-label geometry outside the page."""
    start, end = row["start"], row["end"]
    size, margin = row["arrow_size"], row["line_width"] / 2
    if row["axis"] == "x":
        first, second = sorted((start[0], end[0]))
        offset_line = start[1] + row["offset"]
        points = [
            (start[0], start[1]), (start[0], offset_line),
            (end[0], end[1]), (end[0], offset_line),
            (first, offset_line), (second, offset_line),
            (first + size, offset_line - size / 2),
            (first + size, offset_line + size / 2),
            (second - size, offset_line - size / 2),
            (second - size, offset_line + size / 2),
        ]
        label = _label_box(row, "x", first, second, offset_line)
    else:
        first, second = sorted((start[1], end[1]))
        offset_line = start[0] + row["offset"]
        points = [
            (start[0], start[1]), (offset_line, start[1]),
            (end[0], end[1]), (offset_line, end[1]),
            (offset_line, first), (offset_line, second),
            (offset_line - size / 2, first + size),
            (offset_line + size / 2, first + size),
            (offset_line - size / 2, second - size),
            (offset_line + size / 2, second - size),
        ]
        label = _label_box(row, "y", first, second, offset_line)
    if any(
        x < margin or y < margin or x > page[0] - margin or y > page[1] - margin
        for x, y in points
    ):
        raise ValueError(f"{row['id']} dimension geometry exceeds page")
    if not _inside_box(_rotated_bounds(label, row["text_rotation"]), page):
        raise ValueError(f"{row['id']} label exceeds page")


def _draw_dimension(canvas, row):
    start, end = row["start"], row["end"]
    offset, size = row["offset"], row["arrow_size"]
    color, width = row["color"], row["line_width"]
    if row["axis"] == "x":
        y = start[1] + offset
        left, right = sorted((start[0], end[0]))
        _line(canvas, row["id"] + " / extension 1", [(start[0], start[1]), (start[0], y)], color, width)
        _line(canvas, row["id"] + " / extension 2", [(end[0], end[1]), (end[0], y)], color, width)
        _line(canvas, row["id"] + " / dimension line", [(left, y), (right, y)], color, width)
        _triangle(canvas, row["id"] + " / arrow 1", [left, y], [left + size, y - size / 2], [left + size, y + size / 2], color)
        _triangle(canvas, row["id"] + " / arrow 2", [right, y], [right - size, y - size / 2], [right - size, y + size / 2], color)
        box = _label_box(row, "x", left, right, y)
    else:
        x = start[0] + offset
        top, bottom = sorted((start[1], end[1]))
        _line(canvas, row["id"] + " / extension 1", [(start[0], start[1]), (x, start[1])], color, width)
        _line(canvas, row["id"] + " / extension 2", [(end[0], end[1]), (x, end[1])], color, width)
        _line(canvas, row["id"] + " / dimension line", [(x, top), (x, bottom)], color, width)
        _triangle(canvas, row["id"] + " / arrow 1", [x, top], [x - size / 2, top + size], [x + size / 2, top + size], color)
        _triangle(canvas, row["id"] + " / arrow 2", [x, bottom], [x - size / 2, bottom - size], [x + size / 2, bottom - size], color)
        box = _label_box(row, "y", top, bottom, x)
    canvas.text(row["id"] + " / label", row["label"], *box, size=row["text_size"], hex_color=color, text_rotation=row["text_rotation"], text_alignment="center")


def build(config, output):
    started = perf_counter()
    config = Path(config).resolve(strict=True)
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    spec = json.loads(config.read_text(encoding="utf-8-sig"))
    page, dimensions = _validate(spec)
    validated = perf_counter()
    from pptx_primitives import Canvas

    canvas = Canvas(*page, portable=True)
    for row in dimensions:
        _draw_dimension(canvas, row)
    drawn = perf_counter()
    canvas.save(output)
    saved = perf_counter()
    return {
        "output": str(output),
        "dimensions": len(dimensions),
        "objects_per_dimension": 6,
        "timing_ms": {
            "validate": round((validated - started) * 1000, 3),
            "draw": round((drawn - validated) * 1000, 3),
            "save": round((saved - drawn) * 1000, 3),
            "total": round((saved - started) * 1000, 3),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(build(args.config, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
