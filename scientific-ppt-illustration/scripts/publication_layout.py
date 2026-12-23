# SPDX-License-Identifier: MIT
"""Compare publication layouts before mutating any native PowerPoint object."""

from math import ceil, cos, floor, radians, sin, sqrt

from figure_panels import EMU
from origin_package import A, P


def compact_group(node, bounds):
    """Reframe unused margins in a native group without editing its children."""
    if node.tag != P + "grpSp":
        return None
    props = node.find(P + "grpSpPr")
    xf = props.find(A + "xfrm")
    if xf is None or len(props) != 1 or xf.attrib:
        return None
    off, extent = xf.find(A + "chOff"), xf.find(A + "chExt")
    if off is None or extent is None:
        return None
    corner = [int(off.get(k)) for k in ("x", "y")]
    size = [int(extent.get(k)) for k in ("cx", "cy")]
    if min(size) <= 0:
        return None
    edges = []
    for child in node:
        if child.tag in (P + "nvGrpSpPr", P + "grpSpPr", P + "extLst"):
            continue
        if child.tag not in (P + "grpSp", P + "sp", P + "cxnSp", P + "pic"):
            return None
        group = child.tag == P + "grpSp"
        child_xf = child.find(P + ("grpSpPr" if group else "spPr") + "/" + A + "xfrm")
        if child_xf is None:
            return None
        start, dims = child_xf.find(A + "off"), child_xf.find(A + "ext")
        if start is None or dims is None:
            return None
        x, y = (int(start.get(k)) for k in ("x", "y"))
        w, h = (int(dims.get(k)) for k in ("cx", "cy"))
        a = radians(int(child_xf.get("rot", 0)) / 60000)
        dw = (abs(w * cos(a)) + abs(h * sin(a)) - w) / 2
        dh = (abs(h * cos(a)) + abs(w * sin(a)) - h) / 2
        edges.append((x - dw, y - dh, x + w + dw, y + h + dh))
    if not edges:
        return None
    padding = 0.04 * min(
        max(r[k + 2] for r in edges) - min(r[k] for r in edges) for k in (0, 1)
    )
    left = [max(corner[i], floor(min(r[i] for r in edges) - padding)) for i in (0, 1)]
    right = [
        min(corner[i] + size[i], ceil(max(r[i + 2] for r in edges) + padding))
        for i in (0, 1)
    ]
    if any(
        min(r[i] for r in edges) < corner[i]
        or max(r[i + 2] for r in edges) > corner[i] + size[i]
        for i in (0, 1)
    ):
        return None
    dims = [right[i] - left[i] for i in (0, 1)]
    if min(dims) <= 0 or dims == size:
        return None
    scale = [bounds[i + 2] / size[i] for i in (0, 1)]
    box = [round(bounds[i] + (left[i] - corner[i]) * scale[i]) for i in (0, 1)]
    box.extend(round(dims[i] * scale[i]) for i in (0, 1))
    if min(box[2:]) <= 0:
        return None
    for i, k in enumerate(("x", "y")):
        off.set(k, str(left[i]))
        extent.set("c" + k, str(dims[i]))
    return box


def bind_evidence(items, report):
    """Keep a connected comparison together, respecting author-defined breaks."""
    positions = {r["id"]: i for i, r in enumerate(report["panels"])}
    for row, item in zip(report["panels"], items, strict=True):
        item["area_weight"] = row["weight"]
        if row["shared_axis"]:
            item["axis"] = row["shared_axis"]
            item["frame"] = row.get("plot_frame", [0, 0, 1, 1])
    for group in report["reading_blocks"]:
        indices = sorted(positions[name] for name in group)
        if indices[-1] - indices[0] + 1 != len(indices):
            raise ValueError(
                "preserve_order separates linked panels. Supply adjacent controls."
            )
        if report["columns"] == 1:
            continue  # Explicit single-column figures use consecutive rows.
        if sum(items[i]["span"] for i in indices) > report["columns"]:
            raise ValueError(
                "Provide enough columns for each linked comparison and its spans"
            )
        for i in indices[1:]:
            if items[i]["break_before"]:
                raise ValueError("A forced row break splits a linked comparison")
            items[i]["join_previous"] = True


def grid_items(items, columns):
    """Reserve an entire comparison in the row before placing its first panel."""
    if not any(item.get("join_previous") for item in items):
        return items
    blocks = []
    for item in items:
        if not item.get("join_previous"):
            blocks.append([])
        blocks[-1].append(item)
    result, used = [], 0
    for block in blocks:
        width = sum(item["span"] for item in block)
        if width > columns:
            raise ValueError("Too few columns for the linked comparison")
        if block[0]["break_before"] or used + width > columns:
            block[0] = dict(block[0], break_before=True)
            used = 0
        result.extend(block)
        used += width
    return result


def align_axes(items, slots):
    """Register the declared plot frames without cropping or stretching panels."""
    axes = {}
    for i, item in enumerate(items):
        if "axis" in item:
            axes.setdefault(item["axis"], []).append(i)
    for indices in axes.values():
        if len(indices) < 2:
            continue
        # For vertical stacks align horizontal spans. In a row, match plot heights.
        vertical = len({round(slots[i][1][1]) for i in indices}) > 1
        k = 0 if vertical else 1
        frames = [items[i]["frame"] for i in indices]
        leading = max(f[k] / f[k + 2] for f in frames)
        trailing = max((1 - f[k] - f[k + 2]) / f[k + 2] for f in frames)
        start = max(slots[i][0][k] for i in indices)
        stop = min(slots[i][0][k] + slots[i][0][k + 2] for i in indices)
        length = (stop - start) / (1 + leading + trailing)
        if length <= 0:
            raise ValueError("Shared plot frames have no common extent")
        for i in indices:
            body = slots[i][0]
            frame = items[i]["frame"]
            factor = length / (frame[k + 2] * body[k + 2])
            if factor > 1 + 1e-8 or body[3] * factor + 0.5 < items[i].get(
                "min_height", 0
            ):
                raise ValueError(
                    "Shared axis alignment would violate minimum print size"
                )
            body[1 - k] += (1 - factor) * body[3 - k] / 2
            body[2] *= factor
            body[3] *= factor
            body[k] = start + leading * length - frame[k] * body[k + 2]


def _sizes(node):
    """Resolve sizes actually scaled by _scale_text_and_strokes, including defaults."""
    for body in node.iter(P + "txBody"):
        fit = body.find(A + "bodyPr/" + A + "normAutofit")
        factor = int(fit.get("fontScale", 100000)) / 100000 if fit is not None else 1
        for para in body.iter(A + "p"):
            props = para.find(A + "pPr")
            level = int(props.get("lvl", "0")) + 1 if props is not None else 1
            defaults = [
                para.find(A + "pPr/" + A + "defRPr"),
                body.find(A + "lstStyle/" + A + f"lvl{level}pPr/" + A + "defRPr"),
                body.find(A + "lstStyle/" + A + "defPPr/" + A + "defRPr"),
            ]
            for run in para:
                if (
                    run.tag not in (A + "r", A + "fld")
                    or not run.findtext(A + "t", "").strip()
                ):
                    continue
                sources = [run.find(A + "rPr"), *defaults]
                value = next(
                    (s.get("sz") for s in sources if s is not None and s.get("sz")),
                    None,
                )
                yield int(value) * factor / 100 if value else None


def measure(items, print_scale, threshold, label_pt):
    for item in items:
        sizes = [pt for _, node in item["members"] for pt in _sizes(node)]
        known = [pt for pt in sizes if pt is not None]
        if known:
            item["native_pt"] = min(known)
            if threshold:
                item["min_height"] = max(
                    item.get("min_height", 0),
                    item["box"][3] * threshold / (print_scale * min(known)),
                )
        if item["label"]:
            labels = [label_pt] if label_pt else list(_sizes(item["label"][1]))
            if any(pt is not None for pt in labels):
                item["label_pt"] = min(pt for pt in labels if pt is not None)
                if item["label_pt"] * print_scale + 1e-8 < threshold:
                    raise ValueError(
                        "Panel label below min_native_pt at the requested print width"
                    )
            sizes.extend(labels)
        if None in sizes:
            item["unresolved_runs"] = sizes.count(None)


def projected(item, body, scale):
    result = {}
    if "native_pt" in item:
        result["native_pt"] = round(
            item["native_pt"] * body[2] / item["box"][2] * scale, 2
        )
    if "label_pt" in item:
        result["label_pt"] = round(item["label_pt"] * scale, 2)
    if item.get("unresolved_runs"):
        result["unresolved_runs"] = item["unresolved_runs"]
    return result


def _overlap(box, obstacle):
    x, y, w, h = box
    u, v, a, b = obstacle
    return max(0, min(x + w, u + a) - max(x, u)) * max(0, min(y + h, v + b) - max(y, v))


def _align_headings(items, slots):
    """Line up the first label of each row without disturbing any artwork."""
    by_row = {}
    for item, (_, label) in zip(items, slots, strict=True):
        if item["label"]:
            by_row.setdefault(round(label[1]), label)
    if by_row:
        left = min(box[0] for box in by_row.values())
        for box in by_row.values():
            box[2] += box[0] - left
            box[0] = left


def _score(items, slots, region, fixed, scale):
    x, y, width, height = region
    sizes, areas, weights = [], [], []
    ink = overlap = mx = my = 0
    for item, (body, label) in zip(items, slots, strict=True):
        u, v, w, h = body
        area = w * h
        ink += area
        mx += (u + w / 2 - x) * area
        my += (v + h / 2 - y) * area
        areas.append(area)
        weights.append(item.get("area_weight", 1) * item["span"])
        pt = projected(item, body, scale)
        sizes.extend(value for key, value in pt.items() if key.endswith("_pt"))
        for row, _ in item["members"]:
            tick = item.get("ticks", {}).get(row["shape_id"])
            if tick:
                sizes.append(
                    tick["pt_per_mm"]
                    * row["bounds_emu"][3]
                    * w
                    / item["box"][2]
                    / EMU
                    * scale
                )
        for obstacle in fixed:
            overlap += _overlap(body, obstacle)
            if item["label"]:
                overlap += _overlap(label, obstacle)
    coverage = ink / (width * height)
    balance = 1 - min(
        1, 2 * sqrt((mx / ink / width - 0.5) ** 2 + (my / ink / height - 0.5) ** 2)
    )
    smallest = min(area / weight for area, weight in zip(areas, weights, strict=True))
    fairness = smallest * sum(weights) / ink
    type_score = min(1, min(sizes) / 7) if sizes else 1
    # Prioritize unobstructed layouts, then usable area, legibility and balance.
    quality = 0.44 * coverage + 0.26 * fairness + 0.18 * type_score + 0.12 * balance
    score = quality - (1 + min(1, overlap / ink) if overlap > 0 else 0)
    return {
        "score": round(score, 6),
        "coverage": round(coverage, 4),
        "relative_min_area": round(fairness, 4),
        "balance": round(balance, 4),
        "min_measured_pt": round(min(sizes), 2) if sizes else None,
        "fixed_overlap_mm2": round(overlap * (scale / EMU) ** 2, 4),
    }


def choose(blocks, items, size, spec, fixed, scale, layout):
    """Rank bounded alternatives using the existing grid and balanced planners."""
    if spec.get("flow") != "publication":
        columns, slots, counts = layout(blocks, size, spec)
        align_axes(items, slots)
        return columns, slots, counts, None

    spans = sum(item["span"] for item in blocks)
    minimum = max(item["span"] for item in blocks)
    weights = spec.get("column_weights")
    limit = spec.get(
        "columns",
        len(weights) if isinstance(weights, list) else min(spans, max(minimum, 8)),
    )
    if type(limit) is not int or not minimum <= limit <= 100:
        raise ValueError(
            "Publication columns must cover all spans and be between 1 and 100"
        )
    if weights is not None and "row_gap_mm" in spec:
        raise ValueError(
            "Use row_gap_mm for flexible rows or column_weights for a fixed grid"
        )
    region = spec.get("region_mm", [0, 0, size[0] / EMU, size[1] / EMU])
    alternatives, seen, rejected = [], set(), []
    for n in [limit] if weights is not None else range(minimum, min(limit, spans) + 1):
        for flow in ("balanced", "grid"):
            if (flow == "grid" and "row_gap_mm" in spec) or (
                flow == "balanced" and weights is not None
            ):
                continue
            try:
                columns, slots, counts = layout(
                    blocks, size, dict(spec, columns=n, flow=flow)
                )
                align_axes(items, slots)
                if len(blocks) == len(items):
                    _align_headings(items, slots)
            except ValueError as exc:
                rejected.append(str(exc))
                continue
            key = tuple(tuple(round(v) for v in box) for slot in slots for box in slot)
            if key in seen:
                continue
            seen.add(key)
            metrics = _score(items, slots, [v * EMU for v in region], fixed, scale)
            info = {"flow": flow, "columns": columns, **metrics}
            if counts:
                info["row_counts"] = counts
            alternatives.append((info, columns, slots, counts))
    if not alternatives:
        raise ValueError(
            "No publication layout fits. " + " / ".join(dict.fromkeys(rejected))
        )
    alternatives.sort(key=lambda a: -a[0]["score"])
    info, columns, slots, counts = alternatives[0]
    return (
        columns,
        slots,
        counts,
        {
            "selected": info,
            "candidates": [row[0] for row in alternatives],
            "print_width_mm": round(size[0] * scale / EMU, 4),
            "measurement": "Geometric estimates, explicit run sizes and available Origin tick metrics",
        },
    )
