# SPDX-License-Identifier: MIT
"""Plan one or two coupled cycles and explicit transfers in Canvas coordinates."""

from itertools import pairwise
from math import cos, hypot, isfinite, pi, sin, tan

from organic_routes import _annotation, _inside, _overlap, _Plan, _text


def _unit(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = hypot(dx, dy)
    if d < 1e-8:
        raise ValueError("Arrow needs distinct endpoints")
    return dx / d, dy / d


def _shift(a, v, d):
    return a[0] + v[0] * d, a[1] + v[1] * d


def _point(curve, t):
    a, b, c, d = curve
    u = 1 - t
    return tuple(
        u**3 * i + 3 * u * u * t * j + 3 * u * t * t * k + t**3 * l
        for i, j, k, l in zip(a, b, c, d, strict=True)
    )


def _tangent(curve, t):
    a, b, c, d = curve
    u = 1 - t
    return tuple(
        u * u * (j - i) + 2 * u * t * (k - j) + t * t * (l - k)
        for i, j, k, l in zip(a, b, c, d, strict=True)
    )


def _clip(curve, box, reverse):
    lo, hi = 0, 1
    for _ in range(18):
        t = (lo + hi) / 2
        if _inside(_point(curve, 1 - t if reverse else t), box, 9):
            lo = t
        else:
            hi = t
    return 1 - hi if reverse else hi


def _segment(curve, start, end):
    a, b = _point(curve, start), _point(curve, end)
    c = _shift(a, _tangent(curve, start), end - start)
    d = _shift(b, _tangent(curve, end), start - end)
    return a, c, d, b


def _offset(commands, offset):
    """Sample only the separated shafts. PowerPoint retains a single editable path."""
    points = [commands[0][1:]]
    for op, *v in commands[1:]:
        if op == "C":
            curve = (points[-1], v[:2], v[2:4], v[4:])
            points.extend(_point(curve, t / 32) for t in range(1, 33))
        else:
            points.append(tuple(v))
    result = []
    for i, p in enumerate(points):
        dx, dy = _unit(points[max(i - 1, 0)], points[min(i + 1, len(points) - 1)])
        result.append((p[0] - offset * dy, p[1] + offset * dx))
    return result


def harpoons(commands):
    paths = []
    for direction in (1, -1):
        row = _offset(commands, -2.1 * direction)[::direction]
        paths.append(("M", *row[0]))
        paths.extend(("L", *v) for v in row[1:])
        x, y = row[-1]
        dx, dy = _unit(row[-2], row[-1])
        paths.append(("L", x - 7 * dx + 3.4 * dy, y - 7 * dy - 3.4 * dx))
    return paths


def _position(pair, area):
    if (
        not isinstance(pair, (tuple, list))
        or len(pair) != 2
        or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in pair)
    ):
        raise ValueError("Use normalized [x,y] within the drawing area")
    return area[0] + pair[0] * area[2], area[1] + pair[1] * area[3]


def _box(node, point):
    x, y = point
    return x - node.width / 2, y - node.h / 2, x + node.width / 2, y + node.below


def _fits(area, box):
    x, y, w, h = area
    return x <= box[0] and y <= box[1] and box[2] <= x + w and box[3] <= y + h


def _rings(nodes, cycles, area, stretch):
    left, top, w, h = area
    contours = {}
    shared = set(cycles[0]).intersection(cycles[1]) if len(cycles) == 2 else set()
    if len(shared) > 1:
        raise ValueError("At most one shared node in automatic two-ring layouts")
    positions = {}
    centers = []
    for j, cycle in enumerate(cycles):
        if shared:
            head = cycle.index(next(iter(shared)))
            cycle = cycle[head:] + cycle[:head]
        count = len(cycle)
        step = 2 * pi / count
        angle = pi * j if len(cycles) == 2 else (-pi / 2 if count > 2 else 0)
        if len(cycles) == 2:
            rx = w * (0.195 if shared else 0.151) * stretch
            cx = left + w / 2 + (-1 if not j else 1) * (rx if shared else w * 0.252)
        else:
            cx = left + w / 2
            rx = w * 0.32 * stretch
        reserve = max(nodes[k].below for k in cycle)
        above = max(nodes[k].h / 2 for k in cycle)
        # Shared junctions must have a single centre, even for dissimilar rings.
        if shared:
            reserve = max(v.below for v in nodes.values())
            above = max(v.h / 2 for v in nodes.values())
        cy = top + (h + above - reserve) / 2
        ry = (h - above - reserve) * 0.43 * stretch
        centers.append((cx, cy))
        for i, k in enumerate(cycle):
            a = angle + i * step
            b = a + step
            p = cx + rx * cos(a), cy + ry * sin(a)
            q = cx + rx * cos(b), cy + ry * sin(b)
            f = 4 / 3 * tan(step / 4)
            positions[k] = p
            contours[k, cycle[(i + 1) % count]] = (
                p,
                (p[0] - f * rx * sin(a), p[1] + f * ry * cos(a)),
                (q[0] + f * rx * sin(b), q[1] - f * ry * cos(b)),
                q,
            )
    return positions, contours, centers


def _place(nodes, page, area, stretch):
    plan = _Plan()
    cycles = page.get("cycles", [])
    used, contours, centers = _rings(nodes, cycles, area, stretch)
    pinned = set()
    for k, node in nodes.items():
        if "pos" in node.item:
            used[k] = _position(node.item["pos"], area)
            pinned.add(k)
    if not used:
        raise ValueError("Supply cycles or explicit node positions")
    boxes = {}
    for k, p in used.items():
        box = _box(nodes[k], p)
        if not _fits(area, box) or any(_overlap(box, b, 12) for b in boxes.values()):
            return
        boxes[k] = box
    labels = page.get("cycle_labels", [""] * len(cycles))
    if len(labels) != len(cycles):
        raise ValueError("Use one cycle label for each ring")
    occupied = list(boxes.values())
    for i, (label, (x, y)) in enumerate(zip(labels, centers, strict=True)):
        if not label:
            continue
        block = _text(label, area[2] / len(cycles) * 0.38, 11, True)
        box = (
            x - block.width / 2,
            y - block.height / 2,
            x + block.width / 2,
            y + block.height / 2,
        )
        if not _fits(area, box) or any(_overlap(box, b) for b in occupied):
            return
        occupied.append(box)
        plan.labels.append((f"Cycle {i + 1}", block, x, box[1]))
    # Auxiliary branch nodes prefer free positions near already placed partners.
    edges = page["edges"]
    for k, node in nodes.items():
        if k in used:
            continue
        partners = [
            used[b]
            for e in edges
            for a, b in ((e["source"], e["target"]), (e["target"], e["source"]))
            if a == k and b in used
        ]
        candidates = []
        for i in range(1, 20):
            for j in range(1, 12):
                p = _position((i / 20, j / 12), area)
                box = _box(node, p)
                if _fits(area, box) and not any(_overlap(box, b, 30) for b in occupied):
                    cost = sum(
                        abs(hypot(p[0] - x, p[1] - y) - 155) for x, y in partners
                    )
                    candidates.append((cost, box, p))
        if not candidates:
            return
        _, boxes[k], used[k] = min(candidates)
        occupied.append(boxes[k])
    plan.nodes.update(used)
    samples = {}
    # Reserve ring geometry first, then route inter-cycle transfers.
    for i in sorted(
        range(len(edges)),
        key=lambda i: (edges[i]["source"], edges[i]["target"]) not in contours,
    ):
        e = edges[i]
        a, b = e["source"], e["target"]
        p, q = used[a], used[b]
        u, v = _unit(p, q)
        d = hypot(q[0] - p[0], q[1] - p[1])
        curves = []
        if (
            (a, b) in contours
            and a not in pinned
            and b not in pinned
            and "bend" not in e
        ):
            curves.append(contours[a, b])
        if "bend" in e:
            bends = [e["bend"]]
        else:
            two = any(other["source"] == b and other["target"] == a for other in edges)
            bends = (
                [24, 48, 80, 120, -32, -72]
                if two
                else [0, 32, -32, 65, -65, 105, -105, 155, -155]
            )
        for bend in bends:
            if type(bend) not in (int, float) or not isfinite(bend):
                raise ValueError("bend must be a finite signed length in logical px")
            side = (-v, u)
            curves.append(
                (
                    p,
                    _shift(_shift(p, (u, v), d / 3), side, bend * 4 / 3),
                    _shift(_shift(q, (u, v), -d / 3), side, bend * 4 / 3),
                    q,
                )
            )
        best = None
        for curve in curves:
            lo, hi = _clip(curve, boxes[a], False), _clip(curve, boxes[b], True)
            if lo >= hi:
                continue
            segment = _segment(curve, lo, hi)
            xy = [_point(segment, k / 48) for k in range(49)]
            if any(
                not _inside(
                    point, (area[0], area[1], area[0] + area[2], area[1] + area[3])
                )
                or any(_inside(point, r, 6) for r in occupied)
                for point in xy
            ):
                continue
            if sum(hypot(y[0] - x[0], y[1] - x[1]) for x, y in pairwise(xy)) < 18:
                continue
            hits = sum(
                any(
                    abs(x - u0) < 5 and abs(y - v0) < 5
                    for line in samples.values()
                    for u0, v0 in line
                )
                for x, y in xy
            )
            if hits > 8:
                continue
            if best is None or hits < best[0]:
                best = hits, xy, segment
            if not hits:
                break
        if best is None:
            return
        _, samples[i], (p, c, d, q) = best
        plan.arrows[i] = [("M", *p), ("C", *c, *d, *q)]
    # Fixed labels first. Remaining labels use either local normal of their own arrow.
    for i in sorted(samples, key=lambda i: "label_pos" not in edges[i]):
        e = edges[i]
        if not _place_label(plan, e, i, area, occupied, samples):
            return
    return plan


def _place_label(plan, e, i, area, occupied, samples):
    line = samples[i]
    for limit in (145, 95, 68):
        blocks = _annotation(e, limit)
        w = max(b.width for b in blocks)
        h = sum(b.height for b in blocks)
        if not w:
            return True
        candidates = []
        if "label_pos" in e:
            candidates.append(_position(e["label_pos"], area))
        else:
            for extra in (0, 10, 20):
                for k in (24, 19, 29, 14, 34, 10, 38):
                    a, b = _unit(line[k - 1], line[k + 1])
                    distance = (abs(b) * w + abs(a) * h) / 2 + 10 + extra
                    candidates.extend(
                        _shift(line[k], (-b, a), sign * distance) for sign in (-1, 1)
                    )
        for x, y in candidates:
            box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            if not _fits(area, box) or any(_overlap(box, b, 4) for b in occupied):
                continue
            if any(_inside(p, box, 6) for row in samples.values() for p in row):
                continue
            occupied.append(box)
            plan.labels.extend(
                [
                    (f"Step {i + 1}", blocks[0], x, box[1]),
                    (f"Outcome {i + 1}", blocks[1], x, box[1] + blocks[0].height),
                ]
            )
            return True
    return False


def network(page, nodes, area):
    cycles = page.get("cycles", [])
    if not isinstance(cycles, list) or len(cycles) > 2:
        raise ValueError("Use one or two explicit cycles, or supply node positions")
    links = {(e["source"], e["target"]) for e in page["edges"]}
    for ring in cycles:
        if (
            not isinstance(ring, list)
            or len(ring) < 2
            or len(set(ring)) != len(ring)
            or any(pair not in links for pair in pairwise(ring + [ring[0]]))
        ):
            raise ValueError(
                "Each cycle needs distinct ids and all directed closing steps"
            )
    for stretch in (1, 0.9, 1.08, 0.8, 0.7):
        plan = _place(nodes, page, area, stretch)
        if plan:
            return plan
    raise ValueError(
        "Network overlaps at this scale. Adjust pos, bend, label_pos or canvas size"
    )
