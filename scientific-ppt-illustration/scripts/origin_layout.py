# SPDX-License-Identifier: MIT
"""Layout in mm. Frame and ink bounds are relative to the original page."""

from math import isfinite
from statistics import median

FIELDS = {
    "page",
    "page_width_mm",
    "flow",
    "width",
    "height",
    "columns",
    "aspect",
    "frame_width",
    "frame_height",
    "clearance",
    "gap",
    "min_gap",
    "row_gap",
    "row_pitch",
    "column_gaps",
    "label_offset",
    "labels",
    "label_pt",
    "font",
    "margin",
    "min_tick_pt",
    "compact",
    "colors",
    "tick_pt",
    "colorbar_pt",
    "title_pt",
    "axis_pt",
    "major_tick_pt",
    "minor_tick_pt",
    "line_pt",
}


def resolve(config, inferred=None):
    """Highest priority last. Keep the provenance of every individual decision."""
    values, origins = {}, {}
    for source, fields in [("measured", inferred or {})] + [
        (s, config.get(s, {}))
        for s in (
            "publication_defaults",
            "layout_defaults",
            "project",
            "profile",
            "journal",
            "request",
        )
    ]:
        for k, v in fields.items():
            if k not in FIELDS:
                raise ValueError(f"Unknown option {source}.{k}")
            if v is not None:
                values[k], origins[k] = v, source
    for k in ("label_offset", "column_gaps"):
        if k in values and (
            not isinstance(values[k], list)
            or len(values[k])
            != (2 if k == "label_offset" else values.get("columns", 0) - 1)
            or any(
                type(n) not in (int, float)
                or not isfinite(n)
                or (k == "column_gaps" and n < 0)
                for n in values[k]
            )
        ):
            raise ValueError(f"Invalid {k}")
    for k in values.keys() - {
        "page",
        "flow",
        "labels",
        "compact",
        "font",
        "colors",
        "column_gaps",
        "label_offset",
    }:
        v = values[k]
        if (
            type(v) not in (float, int)
            or not isfinite(v)
            or v < 0
            or (not v and k not in ("margin", "gap", "min_gap", "row_gap", "clearance"))
        ):
            raise ValueError(f"Invalid {k}")
    if values.get("flow", "grid") not in ("grid", "balanced"):
        raise ValueError("Choose grid or balanced flow")
    if "labels" in values and not isinstance(values["labels"], bool):
        raise ValueError("labels must be boolean")
    if "columns" in values and type(values["columns"]) is not int:
        raise ValueError("columns must be an integer")
    if type(values.get("compact", False)) is not bool:
        raise ValueError("compact must be boolean")
    if values.get("compact"):
        for key in ("row_pitch", "column_gaps"):
            if origins.get(key) == "layout_defaults":
                values.pop(key)
                origins.pop(key)
    return values, origins


def pack(items, cols):
    rows = [[]]
    col = 0
    for item in items:
        span = item.get("span", 1)
        if type(span) is not int or not 1 <= span <= cols:
            raise ValueError("Invalid column span")
        if col + span > cols or (col and item.get("break_before")):
            rows.append([])
            col = 0
        rows[-1].append((col, span, item))
        col += span
    return rows


def geometry(panel):
    # Input is in a common coordinate system for page, frame and ink.
    w, h = panel["size"]
    x, y, r, b = panel["frame"]
    l, t, u, v = panel["ink"]
    if not (
        0 <= x < r <= w and 0 <= y < b <= h and 0 <= l < u <= w and 0 <= t < v <= h
    ):
        raise ValueError(f"Bad layer/ink bounds: {panel['id']}")
    return (
        (r - x) / (b - y),
        [
            (x - min(l, x)) / (b - y),
            (y - min(t, y)) / (b - y),
            (max(u, r) - r) / (b - y),
            (max(v, b) - b) / (b - y),
        ],
    )


def _boxed(items, opts, page):
    """Fit whole graph pages and authored slides, never stretch or cut a frame."""
    from figure_panels import contain

    frames = {}
    boxes = []
    header = (
        opts.get("label_pt", 9) * 1.4 * 25.4 / 72 if opts.get("labels", True) else 0
    )
    margin = opts.get("margin", 0)
    for item in items:
        box = item.get("box_mm")
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(type(n) in (int, float) and isfinite(n) for n in box)
        ):
            raise ValueError(
                "Set box_mm [x, y, width, height] for every panel on the page"
            )
        x, y, w, h = box
        pad = header if item.get("label", True) else 0
        if (
            w <= 0
            or h <= pad
            or min(x, y) < margin
            or x + w > page[0] - margin + 1e-7
            or y + h > page[1] - margin + 1e-7
        ):
            raise ValueError(f"{item['id']}: invalid box_mm inside page margins")
        if any(
            min(a + c, x + w) - max(a, x) > 1e-7
            and min(b + d, y + h) - max(b, y) > 1e-7
            for a, b, c, d in boxes
        ):
            raise ValueError("Overlapping panel boxes")
        boxes.append(box)
        left, top, width, _ = contain(item["size"], [x, y + pad, w, h - pad])
        l, t, r, b = item["frame"]
        scale = width / item["size"][0]
        frames[item["id"]] = [
            left + l * scale,
            top + t * scale,
            (r - l) * scale,
            (b - t) * scale,
        ]
    return {
        "frames": frames,
        "layer_height": min(v[3] for v in frames.values()),
        "mode": "box_mm",
    }


def _balanced(items, opts, region):
    from panel_flow import balanced

    if {
        "aspect",
        "frame_width",
        "frame_height",
        "column_gaps",
        "label_offset",
        "row_pitch",
    } & opts.keys():
        raise ValueError(
            "Balanced flow uses natural panel aspects and row heights. Omit fixed grid settings."
        )
    gap = opts.get("gap", opts.get("min_gap", opts.get("clearance", 2)))
    row_gap = opts.get("row_gap", gap)
    header = (
        opts.get("label_pt", 9) * 1.4 * 25.4 / 72 if opts.get("labels", True) else 0
    )
    panels = []
    for item in items:
        geometry(item)
        tick = (item.get("preview_tick") or {}).get("pt_per_mm")
        minimum = opts.get("min_tick_pt", 0) / tick if tick else 0
        panels.append(
            dict(item, aspect=item["size"][0] / item["size"][1], min_height=minimum)
        )
    counts, slots = balanced(
        panels,
        region,
        gap,
        row_gap,
        header,
        opts.get("columns"),
    )
    frames = {}
    labels = {}
    for item, (body, label) in zip(items, slots, strict=True):
        l, t, r, b = item["frame"]
        scale = body[3] / item["size"][1]
        frames[item["id"]] = [
            body[0] + l * scale,
            body[1] + t * scale,
            (r - l) * scale,
            (b - t) * scale,
        ]
        labels[item["id"]] = label
    return {
        "mode": "balanced",
        "columns": max(counts),
        "row_counts": counts,
        "frames": frames,
        "label_boxes_mm": labels,
        "layer_height": min(f[3] for f in frames.values()),
    }


def plan(items, opts):
    """Try viable column counts, maximizing layer height subject to visible bounds."""
    if not items or len({i["id"] for i in items}) != len(items):
        raise ValueError("Missing or duplicate panels")
    page = opts.get("page")
    if not page:
        raise ValueError("Provide a page or infer one from the presentation")
    pw, ph = page
    if not all(isfinite(x) and x > 0 for x in page):
        raise ValueError("Invalid page")
    if any("box_mm" in item for item in items):
        if opts.get("flow") == "balanced":
            raise ValueError("Choose box_mm placement or balanced flow")
        return _boxed(items, opts, page)
    margin = opts.get("margin", 0)
    width = opts.get("width", pw - 2 * margin)
    height = opts.get("height", ph - 2 * margin)
    if not (0 < width <= pw - 2 * margin and 0 < height <= ph - 2 * margin):
        raise ValueError("Figure exceeds page. Resolve conflicting constraints.")
    if opts.get("flow") == "balanced":
        return _balanced(
            items, opts, [(pw - width) / 2, (ph - height) / 2, width, height]
        )
    aspects = [geometry(i)[0] for i in items if i.get("span", 1) == 1]
    ratio = opts.get(
        "aspect", median(aspects or [geometry(i)[0] / i.get("span", 1) for i in items])
    )
    fw, fh = opts.get("frame_width"), opts.get("frame_height")
    if fw and fh:
        if "aspect" in opts and abs(fw / fh - ratio) > 1e-5:
            raise ValueError("Frame and aspect conflict")
        ratio = fw / fh
    fixed = fh or (fw / ratio if fw else None)
    clear = opts.get("clearance", min(width, height) * 0.012)
    label = opts.get("label_pt", 9) * 25.4 / 72 if opts.get("labels", True) else 0
    if any(
        type(i.get("span", 1)) is not int or not 1 <= i.get("span", 1) <= 100
        for i in items
    ):
        raise ValueError("Invalid span")
    n = sum(i.get("span", 1) for i in items)
    candidates = (
        [opts["columns"]]
        if "columns" in opts
        else range(max(i.get("span", 1) for i in items), n + 1)
    )
    best = None
    for count in candidates:
        rows = pack(items, count)

        def fit(h, rows=rows, count=count):
            gaps = list(
                opts.get(
                    "column_gaps",
                    [opts.get("gap", opts.get("min_gap", clear))] * (count - 1),
                )
            )
            offset = opts.get("label_offset") if label else None
            top, bottom, left, right = [], [], 0, 0
            for row in rows:
                before = 0
                above = below = 0
                for c, span, item in row:
                    l, t, r, b = [v * h for v in geometry(item)[1]]
                    if offset:
                        l = max(l, label * 0.45 - offset[0])
                        t = max(t, label * 0.7 - offset[1])
                    above, below = max(above, t), max(below, b)
                    if c:
                        need = before + l + clear
                        if "gap" in opts and need > opts["gap"] + 1e-6:
                            return None
                        gaps[c - 1] = max(gaps[c - 1], need)
                    else:
                        left = max(l, left)
                    before = r
                    if c + span == count:
                        right = max(right, r)
                    else:
                        # A partially filled row can extend into an empty cell.
                        right = max(right, r - (count - c - span) * h * ratio)
                top.append(above if offset else above + label * 1.45)
                bottom.append(below)
            if min(gaps or [clear]) < clear or opts.get("row_gap", clear) < clear:
                return None
            tw = count * h * ratio + sum(gaps) + left + right
            pitches = [
                max(
                    opts.get("row_pitch", 0),
                    h + bottom[j] + top[j + 1] + opts.get("row_gap", clear),
                )
                for j in range(len(rows) - 1)
            ]
            th = top[0] + sum(pitches) + h + bottom[-1]
            if tw > width + 1e-7 or th > height + 1e-7:
                return None
            positions = {}
            y = (ph - th) / 2 + top[0]
            for j, row in enumerate(rows):
                for c, span, item in row:
                    x = (pw - tw) / 2 + left + c * h * ratio + sum(gaps[:c])
                    w = span * h * ratio + sum(gaps[c : c + span - 1])
                    positions[item["id"]] = [x, y, w, h]
                if j < len(pitches):
                    y += pitches[j]
            # Only visible ink consumes column gaps. Blank page margins may enter
            # the outside gutter, but the actual OLE box must stay on the slide.
            xmin, ymin = pw, ph
            xmax = ymax = 0
            for panel in items:
                x, y, w, _ = positions[panel["id"]]
                l, t, r, b = panel["frame"]
                sw, sh = panel["size"]
                factor = h / (b - t)
                xmin = min(xmin, x - l * factor)
                ymin = min(ymin, y - t * factor)
                xmax = max(xmax, x + w + (sw - r) * factor)
                ymax = max(ymax, y + h + (sh - b) * factor)
            # Allow for Office coordinate rounding without moving visible content
            # outside the user-specified publication area.
            pad = 0.01
            dx = max(pad - xmin, min(0, pw - pad - xmax))
            dy = max(pad - ymin, min(0, ph - pad - ymax))
            if (
                xmax - xmin > pw - 2 * pad
                or ymax - ymin > ph - 2 * pad
                or abs(dx) > (pw - tw) / 2 - margin + 1e-6
                or abs(dy) > (ph - th) / 2 - margin + 1e-6
            ):
                return None
            for box in positions.values():
                box[0] += dx
                box[1] += dy
            return {
                "columns": count,
                "gaps": gaps,
                "row_pitches": pitches,
                "layer_height": h,
                "frames": positions,
            }

        low, high = 0, height
        if fixed is None:
            for _ in range(42):
                mid = (low + high) / 2
                if fit(mid):
                    low = mid
                else:
                    high = mid
        result = fit(fixed or low)
        if (
            result
            and result["layer_height"] > 0.01
            and (best is None or best["layer_height"] < result["layer_height"])
        ):
            best = result
    if not best:
        raise ValueError("No fit. Check requested frame, margins, gaps and labels.")
    return best


def compact_page(items, opts, page):
    """Trim inferred page margins while preserving measured marks and OLE extents."""
    size = list(page)
    if not ("frame_height" in opts or "frame_width" in opts):
        return size

    def fits():
        try:
            plan(items, opts | {"page": size})
        except ValueError as exc:
            if str(exc).startswith(("No fit.", "Figure exceeds page.")):
                return False
            raise
        return True

    if not fits():
        return size
    # Binary search only unconstrained dimensions. Preserve an outside gutter.
    for axis, key in enumerate(("width", "height")):
        if key in opts or (key == "width" and "page_width_mm" in opts):
            continue
        limit = size[axis]
        lo, hi = 0, limit
        for _ in range(22):
            size[axis] = (lo + hi) / 2
            if fits():
                hi = size[axis]
            else:
                lo = size[axis]
        size[axis] = min(limit, hi + opts.get("clearance", 0) * 2)
    return size if fits() else list(page)


def place(item, target):
    """Compute a single uniform page scale. Never distort an existing graph."""
    x, y, w, h = target
    l, t, r, b = item["frame"]
    s = h / (b - t)
    pw, ph = item["size"]
    if abs((r - l) * s - w) > max(0.03, w * 0.003):
        raise ValueError(f"{item['id']}: reframe in Origin before placing")
    return [x - s * l, y - s * t, pw * s, ph * s]
