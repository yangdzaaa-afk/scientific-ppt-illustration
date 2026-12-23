# SPDX-License-Identifier: MIT
"""Place editable native character labels along an explicit polyline."""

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


def _validate(spec):
    page = spec.get("page", [1200, 675])
    if not isinstance(page, list) or len(page) != 2:
        raise ValueError("page must be [width, height]")
    page = [_number(value, "page") for value in page]
    if min(page) <= 0:
        raise ValueError("page dimensions must be positive")
    labels = spec.get("labels")
    if not isinstance(labels, list) or not labels:
        raise ValueError("Supply at least one path label")
    seen = set()
    prepared = []
    for row in labels:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError("Each path label needs a unique id")
        identity = row["id"].strip()
        if not identity or identity in seen:
            raise ValueError("Path label ids must be unique and nonempty")
        seen.add(identity)
        text = row.get("text")
        if not isinstance(text, str) or not text.strip() or any(ord(char) < 32 for char in text):
            raise ValueError(f"{identity}.text must be printable text")
        points = row.get("points")
        if not isinstance(points, list) or not 2 <= len(points) <= 64:
            raise ValueError(f"{identity}.points must contain 2..64 points")
        points = [
            [_number(point[0], f"{identity}.point"), _number(point[1], f"{identity}.point")]
            if isinstance(point, list) and len(point) == 2 else (_ for _ in ()).throw(ValueError(f"{identity}.points must be [x, y] pairs"))
            for point in points
        ]
        if any(value < 0 or value > page[index % 2] for point in points for index, value in enumerate(point)):
            raise ValueError(f"{identity}.points must be inside page")
        if any(points[index] == points[index + 1] for index in range(len(points) - 1)):
            raise ValueError(f"{identity}.points cannot contain zero-length segments")
        size = _number(row.get("size", 14), f"{identity}.size")
        spacing = _number(row.get("spacing", 2), f"{identity}.spacing")
        if not 1 <= size <= 144 or spacing < 0:
            raise ValueError(f"{identity}.size or spacing is out of range")
        font = row.get("font", "Arial")
        if not isinstance(font, str) or not font.strip() or any(ord(char) < 32 for char in font):
            raise ValueError(f"{identity}.font must be printable text")
        prepared.append({
            "id": identity,
            "text": text,
            "points": points,
            "size": size,
            "spacing": spacing,
            "color": _color(row.get("color", "354F66"), f"{identity}.color"),
            "font": font.strip(),
        })
    return page, prepared


def _path_position(points, lengths, distance):
    for index, length in enumerate(lengths):
        if distance <= length or index == len(lengths) - 1:
            start = points[index]
            end = points[index + 1]
            ratio = min(1, max(0, distance / length))
            dx, dy = end[0] - start[0], end[1] - start[1]
            angle = math.degrees(math.atan2(dy, dx))
            if angle > 90:
                angle -= 180
            elif angle < -90:
                angle += 180
            return [start[0] + dx * ratio, start[1] + dy * ratio], angle
        distance -= length
    raise ValueError("Path position is outside the polyline")


def _oriented_points(points):
    """Orient a path in its overall reading direction.

    The weighted horizontal displacement handles multi-segment paths without
    letting a short first segment decide the direction of a long route.
    """
    displacement = 0.0
    for start, end in zip(points, points[1:]):
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        displacement += (end[0] - start[0]) * length
    return list(reversed(points)) if displacement < 0 else points


def _character_widths(row):
    """Use measured FreeType advances when an explicit local font is available."""
    try:
        from font_metrics import measure_text, resolve_font

        face = resolve_font(
            row["font"], fallback_families=("Arial", "Liberation Sans", "DejaVu Sans")
        )
        measured = []
        for char in row["text"]:
            metrics = measure_text(
                char,
                face,
                size=row["size"],
                padding=(0, 0, 0, 0),
                layout_margin=0.01,
            )
            measured.append(max(2.0, float(metrics.line_advances[0])))
        return measured
    except (ImportError, OSError, ValueError):
        # Font measurement is an enhancement. Keep the existing deterministic
        # fallback when the requested font is unavailable in the host.
        return [row["size"] * (0.35 if char.isspace() else 0.6) for char in row["text"]]


def _draw(canvas, row):
    points = _oriented_points(row["points"])
    lengths = [math.hypot(points[index + 1][0] - points[index][0], points[index + 1][1] - points[index][1]) for index in range(len(points) - 1)]
    total = sum(lengths)
    widths = _character_widths(row)
    needed = sum(widths) + row["spacing"] * max(0, len(widths) - 1)
    if needed > total:
        raise ValueError(f"{row['id']} text does not fit the supplied path")
    distance = (total - needed) / 2
    for index, (char, width) in enumerate(zip(row["text"], widths, strict=True)):
        center, angle = _path_position(points, lengths, distance + width / 2)
        canvas.text(
            f"{row['id']} / char {index + 1}",
            char,
            center[0] - width / 2,
            center[1] - row["size"] * 0.7,
            max(width, 2),
            row["size"] * 1.4,
            size=row["size"],
            hex_color=row["color"],
            font_name=row["font"],
            text_rotation=angle,
            text_alignment="center",
        )
        distance += width + row["spacing"]


def build(config, output):
    started = perf_counter()
    config = Path(config).resolve(strict=True)
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    page, labels = _validate(json.loads(config.read_text(encoding="utf-8-sig")))
    validated = perf_counter()
    from pptx_primitives import Canvas

    canvas = Canvas(*page, portable=True)
    for row in labels:
        _draw(canvas, row)
    drawn = perf_counter()
    canvas.save(output)
    saved = perf_counter()
    return {
        "output": str(output),
        "labels": len(labels),
        "characters": sum(len(row["text"]) for row in labels),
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
