# SPDX-License-Identifier: MIT
"""Compare schematic layouts while retaining all scientific identities and locked objects."""
from __future__ import annotations

from math import hypot
from copy import deepcopy

from reference_scene import _bounds, _center, _geometry, prepare_scene


def _proposals(boxes, region):
    x, y, w, h = region
    left, right = min(p[0] for p in boxes.values()), max(p[0]+p[2] for p in boxes.values())
    top, bottom = min(p[1] for p in boxes.values()), max(p[1]+p[3] for p in boxes.values())
    cx, cy = (left+right)/2, (top+bottom)/2
    dx, dy = x+w/2-cx, y+h/2-cy
    yield "original", boxes
    for name, sx, sy, amount in (("quarter-shift", 1, 1, .25), ("half-shift", 1, 1, .5), ("center", 1, 1, 1),
                                  ("spread", 1.09, 1.09, 1), ("compact", .90, .90, 1),
                                  ("wider", 1.12, .94, 1), ("taller", .94, 1.12, 1)):
        yield name, {k: [round(l+dx*amount+(l+a/2-cx)*(sx-1), 5),
                         round(t+dy*amount+(t+b/2-cy)*(sy-1), 5), a, b]
                     for k, (l, t, a, b) in boxes.items()}
    # Preserve each rank along the dominant axis. Leave orthogonal lanes intact.
    if len(boxes) >= 3:
        axis = int((bottom-top)/h > (right-left)/w)
        order = sorted(boxes, key=lambda k: _center(boxes[k])[axis])
        locations = sorted({_center(v)[axis] for v in boxes.values()})
        if len(locations) >= 3:
            regular = deepcopy(boxes)
            for name in order:
                position = _center(boxes[name])[axis]
                rank = locations.index(position)
                target = locations[0]+rank*(locations[-1]-locations[0])/(len(locations)-1)
                regular[name][axis] += target-position
            yield "even-ranks", regular


def _metrics(items, scene, region, scale, boxes):
    from reference_update import _shaft
    from shapely.strtree import STRtree
    x, y, w, h = region
    marks = []
    masses = []
    names = []
    lengths = []
    for item in items:
        key = item["id"]
        if item.get("role") in ("background", "decoration") or key in scene.get("trail_links", {}):
            continue
        if item["kind"] == "path" and item.get("arrow"):
            if any(part[0] == "C" for part in item["path_px"]):
                continue
            shaft = _shaft(item["path_px"])
            lengths.append(shaft.length/max(.001, hypot(*(a-b for a, b in zip(shaft.coords[0], shaft.coords[-1])))))
            continue
        geom = _geometry(item, _bounds(item, region), scale)
        marks.append(geom)
        # A text frame includes margins and leading. Estimate only its ink area.
        masses.append(geom.area*(.23 if item["kind"] == "label" else 1.))
        names.append(key)
    # Only interactions involving free objects matter. Do not penalise declared
    # overlaps inside a diagram, a foreground overlay or a projection.
    tree = STRtree(marks)
    overlap = crowding = 0.
    space = 4/scale
    for i, g in enumerate(marks):
        if names[i] not in boxes:
            continue
        for j in tree.query(g.buffer(space)):
            if i == j or (names[j] in boxes and i > j):
                continue
            other = marks[j]
            crowding += max(0., 1-g.distance(other)/space)
            if g.intersects(other):
                overlap += g.intersection(other).area/min(g.area, other.area)
    extents = [m.bounds for m in marks]
    outside = [min(b[0] for b in extents)-x, min(b[1] for b in extents)-y,
               x+w-max(b[2] for b in extents), y+h-max(b[3] for b in extents)]
    left, top, right, bottom = outside
    mass = sum(masses)
    xc = sum(g.centroid.x*m for g, m in zip(marks, masses))/mass
    yc = sum(g.centroid.y*m for g, m in zip(marks, masses))/mass
    shift = sum(hypot(item["box_px"][0]-boxes[item["id"]][0], item["box_px"][1]-boxes[item["id"]][1])
                for item in items if item["id"] in boxes)/(len(boxes)*hypot(w, h))
    return {"overlap": overlap, "crowding": crowding,
            "balance": hypot((xc-x)/w-.5, (yc-y)/h-.5),
            "uneven_margins": abs(left-right)/w+abs(top-bottom)/h,
            "edge_pressure": sum(max(0, 1-margin/space) for margin in outside),
            "detour": sum(v-1 for v in lengths)/max(1, len(lengths)), "displacement": shift}


def compose(spec, source, size):
    """Score measured locations after routing, lettering, and particle placement."""
    from figure_reconstruction import EMU_PER_MM, U, _box
    opts = spec.get("composition")
    if opts is None:
        return prepare_scene(spec, source, size)
    if not isinstance(opts, dict) or set(opts) - {"movable", "select"}:
        raise ValueError("Use composition.movable and optional select")
    ids = opts.get("movable")
    if (not isinstance(ids, list) or not ids or not all(isinstance(k, str) and k for k in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("List unique movable schematic IDs")
    initial = {o["id"]: o for o in spec["objects"]}
    if any(k not in initial or initial[k]["kind"] not in ("sphere", "rect", "ellipse", "image")
           or initial[k].get("role") in ("background", "decoration") for k in ids):
        raise ValueError("Only free, boxed schematic components may be moved")
    full = [0, 0, *size]
    region = _box(spec.get("region_px", full), full)
    boxes = {k: _box(initial[k]["box_px"], region) for k in ids}
    weights = {"overlap": 100, "crowding": 2, "balance": 2.3, "uneven_margins": 1.,
               "edge_pressure": 2., "detour": .7, "displacement": .85}
    history = []
    distinct = set()
    best = None
    for name, positions in _proposals(boxes, region):
        token = tuple(tuple(v) for v in positions.values())
        if token in distinct:
            continue
        distinct.add(token)
        request = dict(spec, objects=[dict(o, box_px=positions[o["id"]]) if o["id"] in positions else o
                                      for o in spec["objects"]])
        try:
            for rect in positions.values():
                _box(rect, region)
            objects, scene = prepare_scene(request, source, size)
            scale = spec["width_mm"]*EMU_PER_MM/U/region[2]
            metrics = _metrics(objects, scene, region, scale, boxes)
        except ValueError as error:
            history.append({"name": name, "rejected": str(error)})
            continue
        cost = round(sum(metrics[k]*v for k, v in weights.items()), 6)
        history.append({"name": name, "cost": cost, "positions": positions,
                        "metrics": {k: round(v, 6) for k, v in metrics.items()}})
        if (opts.get("select", name) == name and (best is None or cost < best[0])):
            best = cost, name, objects, scene
    if not best:
        raise ValueError(f"No feasible selected composition: {history}")
    _, name, objects, scene = best
    scene["composition"] = {"selected": name, "candidates": history, "weights": weights,
                            "review_required": True, "movable": ids}
    return objects, scene
