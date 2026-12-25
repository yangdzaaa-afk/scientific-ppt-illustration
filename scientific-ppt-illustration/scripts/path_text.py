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
        ribbon = row.get("ribbon")
        text = row.get("text", "")
        if ribbon is not None:
            if not isinstance(text, str) or any(ord(char) < 32 for char in text):
                raise ValueError(f"{identity}.text must be printable text")
        elif not isinstance(text, str) or not text.strip() or any(ord(char) < 32 for char in text):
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
        smooth = row.get("smooth")
        if smooth is not None:
            if not isinstance(smooth, dict) or set(smooth) - {"count", "tolerance"}:
                raise ValueError(f"{identity}.smooth accepts count and tolerance")
            count = smooth.get("count")
            if count is not None and (isinstance(count, bool) or not isinstance(count, int)
                                      or not 2 <= count <= 1000):
                raise ValueError(f"{identity}.smooth.count must be an integer in [2, 1000]")
            tolerance = _number(smooth.get("tolerance", 0.4), f"{identity}.smooth.tolerance")
            if tolerance < 0:
                raise ValueError(f"{identity}.smooth.tolerance must be nonnegative")
            from path_algorithms import resample_polyline, simplify_polyline
            points = [list(point) for point in
                      simplify_polyline(resample_polyline(points, count=count or 40),
                                        tolerance=tolerance)]
        ribbon = row.get("ribbon")
        if ribbon is not None:
            if not isinstance(ribbon, dict) or set(ribbon) - {"width", "tip_width", "head_width", "samples"}:
                raise ValueError(f"{identity}.ribbon accepts width, tip_width, head_width and samples")
            width = _number(ribbon.get("width", 12), f"{identity}.ribbon.width")
            tip = _number(ribbon.get("tip_width", 0), f"{identity}.ribbon.tip_width")
            head = _number(ribbon.get("head_width", width), f"{identity}.ribbon.head_width")
            if width <= 0 or tip < 0 or head <= 0:
                raise ValueError(f"{identity}.ribbon widths must be positive")
            from path_algorithms import variable_width_outline
            samples = row.get("ribbon", {}).get("samples")
            if samples is not None and (isinstance(samples, bool) or not isinstance(samples, int)
                                        or not 2 <= samples <= 1000):
                raise ValueError(f"{identity}.ribbon.samples must be an integer in [2, 1000]")
            bounds = [0.0, 0.0, float(page[0]), float(page[1])]
            centerline = [tuple(point) for point in points]
            if samples is not None:
                from path_algorithms import resample_polyline
                centerline = list(resample_polyline(centerline,count=samples))
            if "head_width" in ribbon:
                # Insert an explicit shoulder at 80% of arc length; otherwise
                # a two-point centerline would never sample the requested head.
                lengths = [math.dist(a,b) for a,b in zip(centerline,centerline[1:])]
                shoulder = 0.8*sum(lengths)
                walked = 0
                for idx, length in enumerate(lengths):
                    if walked < shoulder < walked+length:
                        a,b=centerline[idx:idx+2]
                        frac=(shoulder-walked)/length
                        centerline.insert(idx+1, tuple(v+frac*(w-v) for v,w in zip(a,b)))
                        break
                    walked += length
                def width_at(t):
                    return width+(head-width)*t/.8 if t<.8 else head+(tip-head)*(t-.8)/.2
            else:
                width_at = lambda t: width + (tip-width)*t
            outline = variable_width_outline(centerline, width_at)
            for command in outline:
                for index in range(1, len(command), 2):
                    x, y = command[index], command[index + 1]
                    if not bounds[0] <= x <= bounds[2] or not bounds[1] <= y <= bounds[3]:
                        raise ValueError(f"{identity}.ribbon leaves the page")
            prepared.append({"id": identity, "ribbon": outline, "fill": _color(row.get("color","354F66"), f"{identity}.color")})
        if ribbon is not None and not text:
            continue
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
        if "ribbon" in row:
            canvas.path(f"{row['id']} / ribbon", row["ribbon"], row["fill"])
        else:
            _draw(canvas, row)
    drawn = perf_counter()
    canvas.save(output)
    saved = perf_counter()
    return {
        "output": str(output),
        "labels": len({row["id"] for row in labels}),
        "characters": sum(len(row.get("text", "")) for row in labels),
        "ribbons": sum(1 for row in labels if "ribbon" in row),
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
