# SPDX-License-Identifier: MIT
"""Compare Origin EMF vector strokes and visible strings independently of OLE."""

import itertools
import math
import re
import struct
from collections import Counter
from hashlib import sha256


def colorbar_edge(records):
    # Origin auto-fits a vertical color key when its tick font changes.
    # Require a stack of contiguous rectangular swatches with a common span.
    spans = {}
    for kind, raw in records:
        if kind != 86 or len(raw) != 20:
            continue
        n, x, y, r, t, u, b, l, h = struct.unpack("<i8h", raw)
        if n == 4 and x == l < r == u and y == t and b == h:
            spans.setdefault((x, r), []).append(sorted((y, b)))
    candidates = []
    for (left, right), ranges in spans.items():
        ranges.sort()
        if len(ranges) >= 8 and all(
            abs(a[1] - b[0]) <= 1 for a, b in itertools.pairwise(ranges)
        ):
            candidates.append((left, right))
    return candidates[0] if len(candidates) == 1 else None


def aligned(data, kind, edge):
    if not edge or kind not in (54, 86, 87):
        return data
    if kind == 54:
        x, y = struct.unpack("<ii", data)
        return struct.pack("<ii", edge[0], y) if x == edge[1] else data
    if len(data) != (20 if kind == 86 else 12):
        return data
    coords = list(struct.unpack("<" + "h" * ((len(data) - 4) // 2), data[4:]))
    left, right = edge
    if kind == 86 and coords[::2] == [left, right, right, left]:
        coords[2] = coords[4] = left
    elif kind == 87 and coords[0] == right and coords[2] >= right:
        coords[0] = left
        coords[2] -= right - left
    else:
        return data
    return data[:4] + struct.pack("<" + "h" * len(coords), *coords)


def preview(data, height_mm, *, colorbar=False):
    if data[40:44] != b" EMF":
        raise ValueError("Expected an EMF preview")

    def number(buf, offset):
        return struct.unpack_from("<i", buf, offset)[0]

    height = number(data, 20) - number(data, 12)
    if height <= 0:
        raise ValueError("Empty EMF")
    # ENHMETAHEADER.rclBounds includes the bottom edge in device units.
    height += 1
    fonts, pens, stack = {}, {}, []
    strokes, words, sizes = sha256(), [], Counter()
    numeric = Counter()
    pen, font, scale = b"", None, 1
    vectors = []
    count = offset = 0
    while offset < len(data):
        kind, size = struct.unpack_from("<II", data, offset)
        if size < 8 or size % 4 or offset + size > len(data):
            raise ValueError("Malformed EMF record")
        record = data[offset : offset + size]
        offset += size
        if kind == 33:
            stack.append((pen, font, scale))
        elif kind == 34:
            index = number(record, 8)
            if index >= 0 or -index > len(stack):
                raise ValueError("Unsupported EMF restore")
            pen, font, scale = stack[index]
            del stack[index:]
        elif kind in (35, 36):
            mode = 4 if kind == 35 else number(record, 32)
            m = math.hypot(*struct.unpack_from("<ff", record, 16))
            scale = 1 if mode == 1 else m if mode == 4 else scale * m
        elif kind in (38, 95):
            pens[number(record, 8)] = record[12 if kind == 38 else 28 :]
        elif kind == 82:
            fonts[number(record, 8)] = (
                abs(number(record, 12)),
                number(record, 28),
                record[40:104].decode("utf-16-le", errors="replace").split("\0")[0],
            )
        elif kind == 37:
            handle = number(record, 8)
            if handle in pens:
                pen = pens[handle]
            elif handle in fonts:
                font = fonts[handle]
            elif handle in (-2147483642, -2147483641, -2147483640, -2147483629):
                pen = record[8:12]
        elif kind == 40:
            handle = number(record, 8)
            fonts.pop(handle, None)
            pens.pop(handle, None)
        elif kind in (3, 4, 7, 8, 27, 42, 43, 54, 86, 87, 90, 91):
            # Includes short reference sticks, tick marks and scale bars.
            header = struct.pack("<IId", kind, len(pen), scale) + pen
            raw = record[24:] if kind in (3, 4, 7, 8, 86, 87, 90, 91) else record[8:]
            vectors.append((kind, raw, header))
            count += 1
        elif kind in (83, 84):
            n, pos = number(record, 44), number(record, 48)
            length = n * (2 if kind == 84 else 1)
            if n < 0 or pos < 0 or pos + length > size:
                raise ValueError("Invalid EMF text")
            words.append(record[pos : pos + length])
            if font and n:
                h, weight, family = font
                pt = round(h * scale * height_mm * 72 / (25.4 * height), 2)
                sizes[family, weight, pt] += 1
                text = (
                    words[-1]
                    .decode("utf-16-le" if kind == 84 else "latin-1", "replace")
                    .strip()
                )
                if re.fullmatch(
                    r"[+\-\u2212]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+\-\u2212]?\d+)?%?",
                    text,
                ):
                    numeric[family, weight, pt] += 1
    edge = colorbar_edge((k, v) for k, v, _ in vectors) if colorbar else None
    geometry = sha256()
    for k, v, header in vectors:
        geometry.update(struct.pack("<II", k, len(v)) + v)
        strokes.update(header + aligned(v, k, edge))
    return {
        "colorbar_edge": edge,
        "strokes": strokes.hexdigest(),
        "geometry": geometry.hexdigest(),
        "count": count,
        "text": sha256(b"".join(words)).hexdigest(),
        "runs": len(words),
        "numeric_fonts": [
            {"font": k[0], "weight": k[1], "pt": k[2], "runs": v}
            for k, v in numeric.most_common()
        ],
        "estimated_fonts": [
            {"font": k[0], "weight": k[1], "pt": k[2], "runs": v}
            for k, v in sizes.most_common()
        ],
    }


def tick_scale(data):
    """Estimate pt per mm of displayed graph height from repeated numeric text."""
    try:
        rows = preview(data, 100)["numeric_fonts"]
    except (ValueError, struct.error, OverflowError):
        return None
    if not rows or rows[0]["runs"] < 3 or not 0 < rows[0]["pt"] < 1000:
        return None
    row = rows[0]
    return {
        "font": row["font"],
        "numeric_runs": row["runs"],
        "pt_per_mm": row["pt"] / 100,
    }


def check_preview(before, after):
    if not before["count"] or not before["runs"]:
        raise ValueError("Cannot verify vector strokes and visible text")
    x, y = before["colorbar_edge"], after["colorbar_edge"]
    if x != y and (not x or not y or x[0] != y[0] or abs(x[1] - y[1]) > 3):
        raise ValueError("Colorbar geometry changed")
    for field in ("strokes", "count", "text"):
        if before[field] != after[field]:
            raise ValueError(f"Origin preview changed {field}, review manually")
