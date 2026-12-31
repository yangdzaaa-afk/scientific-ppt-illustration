# SPDX-License-Identifier: MIT
"""Rectilinear routing in source pixels. The first and last legs are port normals."""
from heapq import heappop, heappush
from math import dist

NORMAL = {'top': (0, -1), 'left': (-1, 0), 'bottom': (0, 1), 'right': (1, 0)}


def port(box, side):
    x, y, w, h = box
    dx, dy = NORMAL[side]
    return x + w * (1 + dx) / 2, y + h * (1 + dy) / 2


def facing(box, point):
    return min(NORMAL, key=lambda side: dist(port(box, side), point))


def overlaps(a, b, margin=0):
    return all(a[i] < b[i] + b[i+2] + margin and b[i] < a[i] + a[i+2] + margin
               for i in (0, 1))


def hits(a, b, box, margin=0):
    """Clip even diagonal, explicitly authored segments against an open box."""
    low, high = 0., 1.
    for i in (0, 1):
        start, delta = a[i], b[i] - a[i]
        lo, hi = box[i] - margin, box[i] + box[i+2] + margin
        if not delta:
            if not lo < start < hi:
                return False
        else:
            u, v = (lo-start)/delta, (hi-start)/delta
            low, high = max(low, min(u, v)), min(high, max(u, v))
    return low < high


def points(edge, boxes):
    return [port(boxes[edge['from']], edge['source_port']),
            *map(tuple, edge['via']), port(boxes[edge['to']], edge['target_port'])]


def validate_route(edge, boxes):
    pts = points(edge, boxes)
    for a, b in zip(pts, pts[1:]):
        if dist(a, b) < 1e-5 or any(hits(a, b, box) for box in boxes.values()):
            raise ValueError(f"{edge['id']}: zero length or obstructed route")
    for a, b, side in ((pts[0], pts[1], edge['source_port']),
                       (pts[-1], pts[-2], edge['target_port'])):
        if sum((y-x)*d for x, y, d in zip(a, b, NORMAL[side])) <= 0:
            raise ValueError(f"{edge['id']}: route does not exit the selected port")


def _grid(start, end, boxes, limits, pad):
    """A* on obstacle extremities; preserve arrival axis for bend costs."""
    axes = []
    for i in (0, 1):
        coords = {start[i], end[i]}
        for box in boxes:
            coords.update((box[i]-pad, box[i]+box[i+2]+pad))
        axes.append(sorted(v for v in coords if 0 <= v <= limits[i]))
    xs, ys = axes
    origin = xs.index(start[0]), ys.index(start[1]), -1
    parents, costs = {origin: None}, {origin: 0}
    queue = [(0, 0, origin)]
    while queue:
        _, cost, state = heappop(queue)
        if cost > costs[state]:
            continue
        x, y, axis = state
        a = xs[x], ys[y]
        if a == end:
            route = []
            while state:
                x, y, _ = state
                route.append((xs[x], ys[y]))
                state = parents[state]
            return reversed(route)
        for i, j, next_axis in ((x-1, y, 0), (x+1, y, 0), (x, y-1, 1), (x, y+1, 1)):
            if not (0 <= i < len(xs) and 0 <= j < len(ys)):
                continue
            b = xs[i], ys[j]
            nxt = i, j, next_axis
            score = cost + dist(a, b) + (pad*2 if axis not in (-1, next_axis) else 0)
            if score >= costs.get(nxt, float('inf')):
                continue
            if any(hits(a, b, box, pad-1e-7) for box in boxes):
                continue
            parents[nxt], costs[nxt] = state, score
            heappush(queue, (score+dist(b, end), score, nxt))
    return None


def _corners(path):
    reduced = []
    for p in path:
        while len(reduced) >= 2 and any(reduced[-2][i] == reduced[-1][i] == p[i] for i in (0, 1)):
            reduced.pop()
        reduced.append(p)
    return [list(p) for p in reduced[1:-1]]


def reroute(edge, boxes, limits, name):
    """Keep an authored return lane when just its terminal bend can follow."""
    if edge['via']:
        source = edge['from'] == name
        side = edge['source_port' if source else 'target_port']
        tangent = int(side in ('left', 'right'))
        via = [list(p) for p in edge['via']]
        via[0 if source else -1][tangent] = port(boxes[name], side)[tangent]
        candidate = dict(edge, via=via)
        try:
            validate_route(candidate, boxes)
        except ValueError:
            pass
        else:
            path = points(candidate, boxes)
            if all(min(abs(a[0]-b[0]), abs(a[1]-b[1])) <= 1
                   for a, b in zip(path, path[1:])):
                edge['via'] = via
                return
    route(edge, boxes, limits)


def route(edge, boxes, limits):
    """Try full spacing, then fit tighter channels. Never change port or direction."""
    pins = []
    for key, side in (('from', 'source_port'), ('to', 'target_port')):
        pins.append((key, port(boxes[edge[key]], edge[side]), NORMAL[edge[side]]))
    (_, a, _), (_, b, _) = pins
    for ratio in (.04, .022, .010, .003):
        pad = min(limits)*ratio
        tips = []
        for key, pin, normal in pins:
            tip = tuple(x + d*pad for x, d in zip(pin, normal))
            if (not all(0 <= v <= lim for v, lim in zip(tip, limits))
                    or any(hits(pin, tip, box, pad-1e-7)
                           for name, box in boxes.items() if name != edge[key])):
                break
            tips.append(tip)
        else:
            path = _grid(*tips, boxes.values(), limits, pad)
            if path is not None:
                edge['via'] = _corners([a, *path, b])
                validate_route(edge, boxes)
                return
    raise ValueError(f"{edge['id']}: no free route between ports")
