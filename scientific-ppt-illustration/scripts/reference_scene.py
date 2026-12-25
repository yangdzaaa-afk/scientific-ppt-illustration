# SPDX-License-Identifier: MIT
"""Visual hypotheses in source pixels and geometry for reviewed scientific relations."""
from __future__ import annotations

from itertools import groupby
from math import hypot
from statistics import median

from PIL import Image, ImageChops, ImageStat


def _rgb(image):
    rgba = image.convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", image.size, "white"), rgba).convert("RGB")


def _foreground(image):
    # Compare against a robust border estimate even on dark backgrounds.
    w, h = image.size
    samples = [image.getpixel(p) for i in range(32) for p in
               ((i*w//32, 0), (i*w//32, h-1), (0, i*h//32), (w-1, i*h//32))]
    background = tuple(round(median(c)) for c in zip(*samples))
    diff = ImageChops.difference(image, Image.new("RGB", image.size, background))
    r, g, b = diff.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def _runs(values, predicate):
    for valid, group in groupby(range(len(values)), lambda i: predicate(values[i])):
        if valid:
            indices = list(group)
            yield indices[0], indices[-1]+1


def _rule_context(mask, a, b):
    """A board rule is usually isolated; an axis, bond or slab often isn't."""
    w, h = mask.size
    pad = max(2, round(.012*min(w, h)))
    def occupied(l, r):
        strip = mask.crop((max(0,l), 0, min(w,r), h))
        return strip.resize((1,h), Image.Resampling.BOX).tobytes()
    mid = occupied(a,b)
    left, right = occupied(a-pad-1, a), occupied(b, b+pad+1)
    ink = sum(v > 96 for v in mid)
    if not ink:
        return 0.,0.,0.,0.
    crossing = sum(m>96 and l>128 and r>128 for m,l,r in zip(mid,left,right))/ink
    isolated = sum(m>96 and l<50 and r<50 for m,l,r in zip(mid,left,right))/ink
    uninterrupted = max((j-i for i,j in _runs(mid, lambda v: v>96)), default=0)/h
    return ink/h, crossing, isolated, uninterrupted


def _panel_signature(mask):
    """Evidence for a separately framed/axis-bearing plot or rectangular tile.

    Whitespace between sparse unlabeled illustration parts is fundamentally
    ambiguous. It remains a suggested cut, never proof of separate panels.
    """
    bounds = mask.getbbox()
    if not bounds:
        return False
    patch = mask.crop(bounds)
    w,h = patch.size
    if min(w,h) < 10:
        return False
    def profile(image):
        columns = image.resize((image.width,1),Image.Resampling.BOX).tobytes()
        high = list(_runs(columns, lambda v:v >= 142))
        # Narrow, long-range ink embedded in a nonuniform profile: e.g. an
        # axis/frame with small tick marks rather than an entire filled blob.
        return any(b-a <= max(4,.08*image.width) and
                   (min(columns[max(0,a-5):a], default=255)<112 or
                    min(columns[b:b+5], default=255)<112)
                   for a,b in high)
    if profile(patch) and profile(patch.transpose(Image.Transpose.TRANSPOSE)):
        return True
    # Photographic/solid rectangular panels have ink at their outer edges
    # as well as inside. An isolated disk can fill its bounding box at its
    # middle but does not satisfy both pairs of edge strips.
    cols = patch.resize((w,1),Image.Resampling.BOX).tobytes()
    rows = patch.resize((1,h),Image.Resampling.BOX).tobytes()
    return (sum(cols)/(255*w) > .68 and
            all(d[int(.04*(len(d)-1))]>155 and d[int(.96*(len(d)-1))]>155 for d in (cols,rows)))


def _cuts(mask, hypotheses):
    """Only promote a supported cut to default review regions."""
    w, h = mask.size
    if min(w, h) < 12:
        return []
    density = list(mask.resize((w, 1), Image.Resampling.BOX).tobytes())
    cuts = []
    # Exempt narrow uninterrupted near-edge common axes from gutter projection
    # only. A mid-body connector or interrupted trace is never removed.
    # Require independent plot evidence on each side to promote any gutter.
    gutter_mask = mask
    rows = mask.resize((1,h),Image.Resampling.BOX).tobytes()
    for top,bottom in _runs(rows, lambda v: v>=205):
        if not (bottom-top <= max(2,.015*h) and (bottom<=.12*h or top>=.83*h)):
            continue
        if gutter_mask is mask:
            gutter_mask=mask.copy()
        gutter_mask.paste(0,(0,top,w,bottom))
    gutters = list(gutter_mask.resize((w,1),Image.Resampling.BOX).tobytes())
    for kind, values, predicate in (("divider",density,lambda v:v>185),("gutter",gutters,lambda v:v<1)):
        for a, b in _runs(values, predicate):
            middle = (a+b)//2
            if not .14*w < middle < .86*w or min(a, w-b) < 2:
                continue
            if min(sum(density[:a]), sum(density[b:])) < w*4:
                continue
            if kind == "divider" and b-a > max(3,w*.02):
                continue
            if kind == "gutter" and b-a < max(3,w*.04):
                continue
            row = {"evidence":kind,"middle":middle,"width":b-a}
            if kind == "divider":
                coverage,crossing,isolated,continuity = _rule_context(mask,a,b)
                supported = crossing <= .12 and isolated >= .62 and continuity >= .68
                row.update(rule_coverage=round(coverage,3),uninterrupted_fraction=round(continuity,3),crossing_fraction=round(crossing,3),
                           isolated_fraction=round(isolated,3))
                reason = ("isolated_rule" if supported else "discontinuous_line_fragments" if continuity < .68
                          else "foreground_crosses_or_adjoins_rule")
                if supported and continuity < .92:
                    left = _panel_signature(mask.crop((0,0,a,h)))
                    right = _panel_signature(mask.crop((b,0,w,h)))
                    row.update(left_panel_evidence=left,right_panel_evidence=right)
                    if not (left and right):
                        supported,reason=False,"short_rule_without_independent_flanking_panels"
            else:
                left = _panel_signature(gutter_mask.crop((0,0,a,h)))
                right = _panel_signature(gutter_mask.crop((b,0,w,h)))
                supported = left and right
                row.update(left_panel_evidence=left,right_panel_evidence=right)
                reason = "independent_plot_or_tile_geometry" if supported else "blank_gap_alone_is_ambiguous"
            row.update(status="eligible" if supported else "review_only",reason=reason)
            hypotheses.append(row)
            if supported:
                cuts.append((kind,middle,row))
    chosen = []
    for kind, mid, row in cuts:
        if len(chosen) < 3 and all(abs(mid-p) > w*.16 for _, p in chosen):
            chosen.append((kind, mid))
            row["status"] = "used"
        else:
            row.update(status="review_only",reason="near_other_cut_or_budget")
    return sorted(chosen, key=lambda pair: pair[1])


def _components(mask):
    # Connected occupied tiles merge nearby glyphs without flood filling a full image.
    w, h = mask.size
    grid = mask.resize((min(w, 96), min(h, 80)), Image.Resampling.BOX)
    cells = {(i % grid.width, i // grid.width) for i, v in enumerate(grid.tobytes()) if v >= 30}
    blocks = []
    while cells:
        queue = [cells.pop()]
        for x, y in queue:
            for p in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                if p in cells:
                    cells.remove(p)
                    queue.append(p)
        if len(queue) < 3:
            continue
        xs, ys = zip(*queue)
        l, t, r, b = (round(min(xs)*w/grid.width), round(min(ys)*h/grid.height),
                      round((max(xs)+1)*w/grid.width), round((max(ys)+1)*h/grid.height))
        blocks.append((-len(queue), t, l, r, b))
    for _, t, l, r, b in sorted(blocks)[:8]:
        yield ("annotation_candidate" if b-t < .11*h else "subject_candidate", l, t, r, b)


def _axis_end_attachment(mask,start,stop):
    """A long orthogonal stroke at a rule endpoint may be its plot y-axis."""
    w,h=mask.size
    ink=mask.crop((0,start,w,stop)).resize((w,1),Image.Resampling.BOX).tobytes()
    runs=list(_runs(ink,lambda x:x>96))
    if not runs:return False
    l,r=max(runs,key=lambda pair:pair[1]-pair[0])
    length=max(8,round(.10*h))
    if start<length:return False
    for edge in (l,r-1):
        for x in range(max(0,edge-2),min(w,edge+3)):
            line=mask.crop((x,start-length,x+1,start)).tobytes()
            if sum(v>96 for v in line)>=.9*length:
                return True
    return False


def decompose(source):
    with Image.open(source) as raw:
        width, height = raw.size
        raw.thumbnail((768, 768))
        image = _rgb(raw)
    w, h = image.size
    mask = _foreground(image).point(lambda v: 255 if v > 52 else 0)
    # A full-width rule near the foot often belongs to a shared legend.
    rows = mask.resize((1, h), Image.Resampling.BOX).tobytes()
    end = h
    band_hypotheses=[]
    for start, stop in _runs(rows,lambda v:v>145):
        if not (.78*h < start < .955*h and stop-start <= max(3,.018*h)
                and min(rows[max(0,start-5):start],default=255)<65
                and max(rows[stop:],default=0)>20):
            continue
        _,crossing,isolated,length = _rule_context(mask.transpose(Image.Transpose.TRANSPOSE),start,stop)
        attached = _axis_end_attachment(mask,start,stop)
        used = length>=.78 and crossing<=.12 and isolated>=.55 and not attached
        band_hypotheses.append({"at_y_px":round(start*height/h),"status":"used" if used else "review_only",
                                "reason":"isolated_footer_rule" if used else
                                         "possible_plot_axis" if attached else "interrupted_or_connected_rule"})
        if used:
            end=start
            break
    body = mask.crop((0, 0, w, end))
    x_proposals, y_proposals = [], []
    cols = _cuts(body, x_proposals)
    bands = _cuts(body.transpose(Image.Transpose.TRANSPOSE), y_proposals)
    regions = {}
    blocks = []

    def box(l, t, r, b):
        x, y = round(l*width/w), round(t*height/h)
        return [x, y, round(r*width/w)-x, round(b*height/h)-y]

    if end < h:
        regions["shared-band-candidate"] = box(0, end, w, h)
    xs, ys = [0, *(v for _, v in cols), w], [0, *(v for _, v in bands), end]
    for j, (t, b) in enumerate(zip(ys, ys[1:])):
        for i, (l, r) in enumerate(zip(xs, xs[1:])):
            name = f"panel-{j+1}-{i+1}"
            regions[name] = box(l, t, r, b)
            for kind, x0, y0, x1, y1 in _components(body.crop((l, t, r, b))):
                blocks.append({"region": name, "kind": kind, "box_px": box(l+x0, t+y0, l+x1, t+y1)})
    from reference_arc_marks import circular_arc_hints
    return {"review_regions": regions, "blocks": blocks, "requires_review": True,
            "mark_detection": {"round_candidates": "isolated chromatic components only",
                               "circular_arc_hints": "bounded contrast-arc geometry only",
                               "counts_are_an_object_inventory": False,
                               "warning": "Candidates may overlap, miss occluded/neutral marks or include false positives. Inspect the original; geometry does not assign an element, bond or number of sites."},
            "circular_arc_hints": circular_arc_hints(image,mask,(width,height),regions),
            "partition_status": ("supported_cut_candidates" if cols or bands else "whole_body_for_review"),
            "shared_band_hypotheses": band_hypotheses,
            "cut_hypotheses": [dict(axis=axis, at_px=round(row["middle"]*ratio),
                                    span_px=round(row["width"]*ratio),
                                    **{k:v for k,v in row.items() if k not in ("middle","width")})
                               for axis,ratio,rows in (("x",width/w,x_proposals),("y",height/h,y_proposals))
                               for row in rows],
            **_round_marks(image, mask, regions, box),
            "cuts": [{"axis": axis, "at_px": round(pos*ratio), "evidence": kind}
                     for axis, ratio, cuts in (("x", width/w, cols), ("y", height/h, bands))
                     for kind, pos in cuts]}


def composition(image):
    """Measure visual weight, whitespace and local edge activity on an aligned crop."""
    image = image.copy()
    image.thumbnail((256, 256))
    weight = _foreground(image).point(lambda x: max(0, x-24))
    w, h = weight.size
    center = []
    for size in ((w, 1), (1, h)):
        projection = weight.resize(size, Image.Resampling.BOX).tobytes()
        center.append(round(sum((i+.5)*v for i, v in enumerate(projection)) /
                            (len(projection)*sum(projection)), 3) if sum(projection) else None)
    edges = []
    for dx, dy in ((1, 0), (0, 1)):
        if w > dx and h > dy:
            a = image.crop((0, 0, w-dx, h-dy))
            b = image.crop((dx, dy, w, h))
            edges.append(sum(ImageStat.Stat(ImageChops.difference(a, b)).mean)/3)
    return {"center_xy": center, "ink_fraction": round(sum(weight.histogram()[20:])/(w*h), 3),
            "edge_activity": round(sum(edges)/max(1, len(edges)), 2)}


def compare_composition(a, b):
    before, after = composition(a), composition(b)
    risks = []
    if before["ink_fraction"] >= .04 and after["ink_fraction"] < .5*before["ink_fraction"]:
        risks.append("inspect missing foreground or excess whitespace")
    if after["ink_fraction"] > .20+before["ink_fraction"]:
        risks.append("check crowding or lost whitespace")
    if before["edge_activity"] > 3 and after["edge_activity"] < .55*before["edge_activity"]:
        risks.append("check texture, linework and small labels")
    if all(x is not None for x in before["center_xy"]+after["center_xy"]):
        if hypot(*(x-y for x, y in zip(before["center_xy"], after["center_xy"]))) > .16:
            risks.append("check displaced visual weight")
    return {"source": before, "preview": after, "review": risks}


def select_material(item, image):
    """A visual finish never determines chemical identity or replaces authored RGB."""
    from figure_reconstruction import _box
    role = item.get("role", "")
    if item["kind"] == "sphere":
        x, y, w, h = _box(item["box_px"], [0, 0, *image.size])
    else:
        xs, ys = zip(*item["corners_px"])
        x, y, w, h = _box([min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys)], [0, 0, *image.size])
    # Exclude silhouette and background from the highlight estimate.
    patch = image.crop((int(x+.2*w), int(y+.2*h), int(x+.8*w)+1, int(y+.8*h)+1))
    patch.thumbnail((96, 96))
    luma = sorted(_rgb(patch).convert("L").tobytes())
    span = luma[int(.95*len(luma))]-luma[int(.05*len(luma))]
    if role in ("water_drop", "droplet"):
        profile = "water_drop"
    elif role == "porous_carbon":
        profile = "porous_carbon"
    elif role in ("metal", "metal_site", "reflective"):
        profile = "polished_surface"
    elif role in ("oxide", "ceramic", "polymer", "matte"):
        profile = "satin_surface"
    elif role in ("atom", "ion", "adsorbate"):
        profile = "atom"
    else:
        profile = "polished_surface" if span >= 90 else "satin_surface"
    return {"id": item["id"], "role": role, "appearance": profile, "luma_span": span}


def _bounds(item, region):
    from figure_reconstruction import _box, _points
    if item["kind"] == "path":
        return _points(item["path_px"], region)
    if item["kind"] == "surface":
        xs, ys = zip(*item["corners_px"])
        pad = max(item["diameters_px"])/2
        return [min(xs)-pad, min(ys)-pad, max(xs)-min(xs)+2*pad, max(ys)-min(ys)+2*pad]
    return _box(item.get("box_px"), region)


def _geometry(item, bounds, scale):
    from shapely.geometry import box, Point, LineString, Polygon
    from shapely.affinity import scale as stretch, rotate
    x, y, w, h = bounds
    if item["kind"] in ("sphere", "ellipse"):
        return stretch(Point(x+w/2, y+h/2).buffer(1, quad_segs=8), w/2, h/2)
    if item["kind"] == "surface":
        return Polygon(item["corners_px"]).buffer(max(item["diameters_px"])/2)
    if item["kind"] == "path":
        path = item["path_px"]
        if all(cmd[0] == "L" for cmd in path[1:]):
            line = LineString([cmd[1:] for cmd in path])
            return line.buffer(1.25*item.get("width_pt", 1)/scale, quad_segs=3)
        # Conservative hull for a curved or filled illustration path.
        from shapely.geometry import MultiPoint
        return MultiPoint([pt for _, *values in path for pt in zip(values[::2], values[1::2])]
                          ).convex_hull.buffer(1.25*item.get("width_pt", 1)/scale)
    return rotate(box(x, y, x+w, y+h), item.get("rotation", 0))


def _center(bounds):
    x, y, w, h = bounds
    return x+w/2, y+h/2


def _route(edge, bounds, geometry, previous, scale, region, lane):
    from shapely.geometry import LineString, box, Point
    from planar_geometry import PolygonRegion
    from route_paths import NamedObstacle, route_connector
    from reference_relations import trail_width
    first, last = edge["source"], edge["target"]
    a, b = _center(bounds[first]), _center(bounds[last])
    margin = max(3, 2.5*edge.get("width_pt", 1.5))/scale
    margin = max(margin, trail_width(edge)/2+1/scale)
    axis = LineString([a, b])
    if axis.length <= margin*2 or geometry[first].intersects(geometry[last]):
        raise ValueError(f"{edge['id']}: endpoints too close or overlapping")
    if lane:
        # Orient offsets in canonical ID order so opposing directions use distinct lanes.
        offset = lane*(1 if first < last else -1)*2.4*margin/axis.length
        dx, dy = (a[1]-b[1])*offset, (b[0]-a[0])*offset
        if not all(geometry[k].covers(Point(p[0]+dx, p[1]+dy)) for k, p in ((first, a), (last, b))):
            raise ValueError(f"{edge['id']}: insufficient port space for parallel relations")
        axis = LineString([(p[0]+dx, p[1]+dy) for p in (a, b)])
    # Clip both ends to the actual contour along the authored direction.
    def port(node, start):
        hit = axis.intersection(geometry[node].buffer(margin*1.4))
        if hit.geom_type != "LineString" or hit.is_empty:
            raise ValueError(f"{node}: use a single solid endpoint")
        return hit.coords[-1 if start else 0]
    start, end = port(first, True), port(last, False)
    if axis.project(Point(start)) >= axis.project(Point(end)):
        raise ValueError(f"{edge['id']}: no shaft space between endpoints")
    shaft = LineString([start, end])
    control = None
    x, y, w, h = region
    canvas = box(x+margin, y+margin, x+w-margin, y+h-margin)
    if not edge.get("bend") and all(shaft.distance(shape) > margin for shape in geometry.values()):
        points = (start, end)
    else:
        # Prefer a single gentle native quadratic over many tangent segments.
        # Its chord approximation error is bounded by half the control offset / n².
        dx, dy = (end[i]-start[i] for i in (0, 1))
        n = 48
        offsets = [edge["bend"]] if edge.get("bend") else [side*step*.05
                   for step in range(1, 17) for side in (1, -1)]
        for offset in offsets:
            ctrl = ((start[0]+end[0])/2-dy*offset, (start[1]+end[1])/2+dx*offset)
            if not box(x, y, x+w, y+h).covers(Point(ctrl)):
                continue
            samples = tuple(tuple((1-t)**2*s + 2*t*(1-t)*c + t*t*e
                                  for s, c, e in zip(start, ctrl, end))
                            for t in (i/n for i in range(n+1)))
            curve = LineString(samples)
            safe = margin+abs(offset)*shaft.length/(2*n*n)
            if canvas.covers(curve) and all(curve.distance(g) > safe for g in geometry.values()):
                return samples, ctrl
        if edge.get("bend"):
            raise ValueError(f"{edge['id']}: requested bend leaves canvas or intersects a blocker")
        obstacles = [NamedObstacle(key, PolygonRegion.from_geometry(box(*g.bounds)))
                     for key, g in geometry.items()]
        route = route_connector([start], [end], obstacles=obstacles, clearance=margin,
                                existing_routes=previous)[0]
        if route.status != "placed":
            raise ValueError(f"{edge['id']}: {route.reason}. Supply a reviewed path or move obstacles")
        points = route.points
    if not canvas.covers(LineString(points)):
        raise ValueError(f"{edge['id']}: route leaves canvas")
    return points, control


def _connect(edges, objects, bounds, geometry, scale, region, report):
    from shapely.geometry import LineString
    from collections import Counter
    from drawingml import finite_numbers
    from reference_relations import RELATIONS, trace_relations, transport_shapes, trail_width
    previous = []
    signatures = set()
    totals = Counter()
    lanes = Counter()
    for edge in edges:
        if (not isinstance(edge, dict) or set(edge)-{"id", "source", "target", "type", "condition",
                                                     "stroke", "width_pt", "dash", "species", "step", "trail", "bend"}
                or any(not isinstance(edge.get(k), str) or not edge[k].strip()
                       for k in ("id", "source", "target", "type"))
                or edge["type"] not in RELATIONS):
            raise ValueError("Supply reviewed relation id, source, target and supported type")
        totals[tuple(sorted((edge["source"], edge["target"])))] += 1
    report["mechanism"], warnings = trace_relations(edges, objects)
    report["risks"].extend(warnings)
    for edge in edges:
        key, first, last = edge["id"], edge["source"], edge["target"]
        finite_numbers([edge.get("width_pt", 1.5)], "width_pt")
        if edge.get("width_pt", 1.5) <= 0:
            raise ValueError("Expected positive relation width")
        if key in objects or first == last or any(
                p not in geometry or objects[p]["kind"] in ("path", "surface") for p in (first, last)):
            raise ValueError(f"{key}: use unique relation ID and distinct solid endpoints")
        condition = edge.get("condition", "")
        finite_numbers([edge.get("bend", 0)], "bend")
        if abs(edge.get("bend", 0)) > 1:
            raise ValueError("Use a signed bend no greater than 1 in magnitude")
        signature = (first, last, edge["type"], condition, edge.get("species", ""), edge.get("step", ""))
        if signature in signatures:
            raise ValueError(f"{key}: duplicate directed relation")
        signatures.add(signature)
        pair = tuple(sorted((first, last)))
        lane = lanes[pair] - (totals[pair]-1)/2
        lanes[pair] += 1
        points, control = _route(edge, bounds, geometry, previous, scale, region, lane)
        path = [["M" if i == 0 else "L", *p] for i, p in enumerate(points)]
        if control:
            path = [path[0], ["Q", *control, *points[-1]]]
        item = dict(id=key, kind="path", role=edge["type"], path_px=path,
                    arrow=edge["type"] != "association", stroke=edge.get("stroke", "255468"),
                    width_pt=edge.get("width_pt", 1.5))
        if "dash" in edge:
            item["dash"] = edge["dash"]
        line = LineString(points)
        for trail in transport_shapes(edge, line, item["stroke"], region, geometry):
            if trail["id"] in objects:
                raise ValueError(f"{key}: duplicate trail ID")
            objects[trail["id"]] = trail
            report.setdefault("trail_links", {})[trail["id"]] = key
        objects[key] = item
        mid = line.interpolate(.5, normalized=True)
        bounds[key] = [mid.x, mid.y, 0, 0]
        geometry[key] = line.buffer(max(1.25*item["width_pt"]/scale, trail_width(edge)/2), quad_segs=3)
        previous.append((key, points))
        report["relations"].append({**edge, "path_px": path})
    # A scientific identity and a transport assertion come from the author.
    # Flag opposing arrows, never collapse a potential reversible process.
    for a, b, typ, condition, species, step in sorted(signatures):
        if a < b and (b, a, typ, condition, species, step) in signatures:
            report["risks"].append({"risk": "confirm_reverse_process", "endpoints": [a, b]})


def _place(labels, bounds, geometry, region, scale):
    from shapely.affinity import translate
    from planar_geometry import PolygonRegion
    from label_layout import LabelSpec, layout_labels
    from font_metrics import resolve_font, measure_text, TextRun
    from native_scripts import scientific_segments
    from dataclasses import replace

    x, y, w, h = region
    obstacles = [(name, PolygonRegion.from_geometry(translate(shape, -x, -y)))
                 for name, shape in geometry.items()]
    specs = []
    for key, item in labels.items():
        node = item["anchor_id"]
        if not isinstance(node, str) or node not in bounds or item.get("rotation", 0):
            raise ValueError(f"{key}: use a known anchor and horizontal text, or pin box_px")
        face = resolve_font("Arial", fallback_families=("Liberation Sans", "DejaVu Sans"))
        runs = [TextRun(s, .8 if level else 1, -(level or 0)/100000)
                for s, level in scientific_segments(item["text"])]
        metrics = measure_text(runs, face, size=item["size_pt"])
        # Native text sizes are points, layout coordinates are source pixels.
        width, height = metrics.box_size
        metrics = replace(metrics, box_size=(width*(1.13 if item.get("bold") else 1.04)/scale, height/scale))
        cx, cy = _center(bounds[node])
        gap = min(bounds[node][2:])/2 + 5/scale
        specs.append(LabelSpec(key, node, metrics, (cx-x, cy-y), min_gap=gap,
                               preferred=("N", "S", "E", "W", "NE", "NW", "SE", "SW"), max_candidates=32))
    layout = layout_labels(specs, obstacles=obstacles, canvas=(w, h), label_clearance=2/scale)
    if layout.unplaced:
        raise ValueError(f"Unplaced labels {layout.unplaced}. Review layout or pin box_px")
    for placement in layout.placements:
        l, t, r, b = placement.frame
        labels[placement.label_id]["box_px"] = [x+l, y+t, r-l, b-t]


def prepare_scene(spec, source, size):
    """Resolve opt-in layout once, without mutating the caller's authored plan."""
    from figure_reconstruction import _box, EMU_PER_MM, U
    from drawingml import finite_numbers

    full = [0, 0, *size]
    region = _box(spec.get("region_px", full), full)
    report = {"materials": [], "anchors": {}, "relations": [], "risks": []}
    if "light_from" in spec:
        light = spec["light_from"]
        if not isinstance(light, list) or len(light) != 2:
            raise ValueError("Supply light_from [dx,dy]")
        finite_numbers(light, "light_from")
        if not hypot(*light):
            raise ValueError("Supply a nonzero light_from vector")
        report["light_from"] = light
    objects = {item["id"]: dict(item) for item in spec["objects"]}
    if len(objects) != len(spec["objects"]):
        raise ValueError("Duplicate object IDs")
    auto = [o for o in objects.values() if o["kind"] in ("sphere", "surface") and o.get("appearance") == "auto"]
    if auto:
        with Image.open(source) as image:
            for item in auto:
                decision = select_material(item, image)
                item["appearance"] = decision["appearance"]
                report["materials"].append(decision)
    edges = spec.get("relations", [])
    if not isinstance(edges, list):
        raise ValueError("relations must be a list")
    if any("relation_field" in item for item in objects.values()):
        from reference_relations import resolve_labels
        resolve_labels(objects, edges, report)
    labels = {}
    for key, item in objects.items():
        if item["kind"] == "label" and "anchor_id" in item:
            report["anchors"][key] = item.pop("anchor_id")
            if "box_px" not in item:
                labels[key] = dict(item, anchor_id=report["anchors"][key])
    fields = spec.get("particle_fields", [])
    if not isinstance(fields, list):
        raise ValueError("particle_fields must be a list")
    if edges or labels or fields:
        finite_numbers([spec.get("width_mm")], "width_mm")
        scale = spec["width_mm"]*EMU_PER_MM/U/region[2]
        if scale <= 0:
            raise ValueError("width_mm must be positive")
        bounds = {key: _bounds(item, region) for key, item in objects.items() if key not in labels}
        geometry = {key: _geometry(objects[key], box, scale) for key, box in bounds.items()
                    if objects[key].get("role") not in ("background", "decoration")}
        _connect(edges, objects, bounds, geometry, scale, region, report)
        if labels:
            _place(labels, bounds, geometry, region, scale)
            for key, item in labels.items():
                objects[key]["box_px"] = item["box_px"]
        if fields:
            for key in labels:
                geometry[key] = _geometry(objects[key], objects[key]["box_px"], scale)
            _particles(fields, objects, geometry, region)
            report["particle_fields"] = fields
    for key, node in report["anchors"].items():
        if not isinstance(node, str) or node not in objects or key == node:
            raise ValueError(f"{key}: unknown anchor")
    report["auto_labels"] = list(labels)
    report["label_boxes"] = {key: objects[key]["box_px"] for key in report["anchors"]}
    return list(objects.values()), report


def label_risks(items):
    labels = []
    risks = []
    for item in items:
        if item.get("kind") != "label" or not item.get("box_px"):
            continue
        x, y, w, h = item["box_px"]
        for other, (l, t, a, b) in labels:
            overlap = max(0, min(x+w, l+a)-max(x, l))*max(0, min(y+h, t+b)-max(y, t))
            if overlap > .15*min(w*h, a*b):
                risks.append({"risk": "possible_label_overlap", "ids": [other, item["id"]]})
        labels.append((item["id"], item["box_px"]))
        from semantic_palette import contrast_ratio
        color = item.get("color", "203946")
        ratio = contrast_ratio("#"+color.lstrip("#"), "#FFFFFF")
        if ratio < 4.5:
            risks.append({"risk": "check_label_on_white", "id": item["id"], "ratio": round(ratio, 2),
                          "check": "Verify against actual local background and final print size"})
    return risks


def _particles(fields, objects, geometry, region):
    """Seeded variable-radius exclusion sampling for authored, schematic populations."""
    from collections import defaultdict
    from math import floor
    from random import Random
    from shapely.geometry import Point
    from shapely.ops import unary_union
    from shapely.prepared import prep
    from drawingml import finite_numbers
    from figure_reconstruction import _box

    reserved = unary_union(list(geometry.values()))
    blocked = prep(reserved)
    grid = defaultdict(list)
    used = set()
    max_size = max_gap = 0
    for field in fields:
        if (not isinstance(field, dict) or set(field) - {"id", "box_px", "count", "seed", "fill",
                "diameters_px", "gap_px", "density", "appearance", "role", "schematic"}
                or field.get("schematic") is not True):
            raise ValueError("particle_fields require explicit schematic=true and supported fields")
        key = field.get("id")
        if not isinstance(key, str) or not key.strip() or key in objects or key in used:
            raise ValueError("Supply a unique particle field ID")
        used.add(key)
        diameters = field.get("diameters_px")
        if not isinstance(diameters, list) or len(diameters) != 2:
            raise ValueError("Supply [min,max] diameters_px")
        gap = field.get("gap_px", 3)
        finite_numbers([*diameters, gap], "particle sizes")
        count, seed = field.get("count"), field.get("seed", 0)
        density = field.get("density", "uniform")
        x, y, w, h = _box(field.get("box_px"), region)
        lo, hi = diameters
        if (type(seed) is not int or type(count) is not int or not 1 <= count <= 2000
                or density not in ("left", "right", "top", "bottom", "uniform")
                or not 0 < lo <= hi <= min(w, h) or gap < 0 or not field.get("fill")):
            raise ValueError("Invalid schematic particle field parameters")
        max_size = max(max_size, hi)
        max_gap = max(max_gap, gap)
    cell = max_size+max_gap
    # Give larger particles first choice of space. Preserve the requested paint order.
    batches = {}
    for field in sorted(fields, key=lambda f: -sum(f["diameters_px"])):
        key = field["id"]
        rng = Random(f"{key}/{field.get('seed', 0)}")
        x, y, w, h = field["box_px"]
        gap = field.get("gap_px", 3)
        density = field.get("density", "uniform")
        count = field["count"]
        sizes = sorted((rng.uniform(*field["diameters_px"])/2 for _ in range(count)), reverse=True)
        placed = []
        for i, radius in enumerate(sizes):
            for _ in range(1024):
                u, v = rng.random(), rng.random()
                if density != "uniform":
                    p = {"left": 1-u, "right": u, "top": 1-v, "bottom": v}[density]
                    if rng.random() > .08+.92*p*p:
                        continue
                cx = x+radius+u*(w-2*radius)
                cy = y+radius+v*(h-2*radius)
                gx, gy = floor(cx/cell), floor(cy/cell)
                if any(hypot(cx-a, cy-b) < radius+r+max(gap, g)
                       for j in range(gx-1, gx+2) for k in range(gy-1, gy+2)
                       for a, b, r, g in grid.get((j, k), ())):
                    continue
                if not reserved.is_empty:
                    point = Point(cx, cy)
                    if blocked.contains(point) or reserved.distance(point) <= radius+gap:
                        continue
                grid[gx, gy].append((cx, cy, radius, gap))
                name = f"{key}/{i}"
                if name in objects or name in used:
                    raise ValueError(f"Duplicate particle ID {name}")
                placed.append(dict(id=name, kind="sphere", role=field.get("role", "schematic_particle"),
                                   fill=field["fill"], appearance=field.get("appearance", "atom"),
                                   box_px=[cx-radius, cy-radius, radius*2, radius*2]))
                break
            else:
                raise ValueError(f"{key}: cannot fit all {count} particles with specified clearance")
        batches[key] = placed
    for field in fields:
        for particle in reversed(batches[field["id"]]):
            objects[particle["id"]] = particle


def _round_marks(image, mask, regions, box):
    """Find isolated chromatic disks. Only suggest a swatch when the match is distinct."""
    from PIL import ImageFilter
    from semantic_palette import ciede2000

    w, h = image.size
    red, green, blue = image.split()
    high = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    low = ImageChops.darker(ImageChops.darker(red, green), blue)
    chroma = ImageChops.difference(high, low).point(lambda v: 255 if v > 34 else 0)
    foreground = ImageChops.darker(mask, chroma)
    if min(w, h) >= 80:
        foreground = foreground.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    visible = bytearray(foreground.tobytes())
    palette = image.load()
    marks = []
    # Horizontal runs bound memory on busy, textured surfaces.
    for i in range(len(visible)):
        if not visible[i]:
            continue
        stack = [i]
        l = r = i % w
        t = b = i // w
        count = 0
        while stack:
            at = stack.pop()
            if not visible[at]:
                continue
            y = at // w
            a = visible.rfind(0, y*w, at)+1
            a = max(a, y*w)
            end = visible.find(0, at, (y+1)*w)
            if end < 0:
                end = (y+1)*w
            visible[a:end] = bytes(end-a)
            count += end-a
            l, r = min(l, a-y*w), max(r, end-y*w-1)
            t, b = min(t, y), max(b, y)
            for offset in (-w, w):
                if 0 <= a+offset < w*h:
                    k = visible.find(255, a+offset, end+offset)
                    while k != -1:
                        stack.append(k)
                        stop = visible.find(0, k, end+offset)
                        k = visible.find(255, stop, end+offset) if stop != -1 else -1
        width, height = r-l+1, b-t+1
        if (not .78 <= width/height <= 1.27 or min(width, height) < max(6, .018*min(w, h))
                or max(width, height) > .24*min(w, h) or not .41 < count/(width*height) < .9):
            continue
        rgb = [palette[x, y] for y in range(t, b+1) for x in range(l, r+1)
               if foreground.getpixel((x, y))]
        color = "#%02X%02X%02X" % tuple(round(median(c)) for c in zip(*rgb))
        bounds = box(l, t, r+1, b+1)
        cx, cy = bounds[0]+bounds[2]/2, bounds[1]+bounds[3]/2
        region = next(name for name, (x, y, a, d) in regions.items() if x <= cx < x+a and y <= cy < y+d)
        marks.append(dict(region=region, box_px=bounds, median_rgb=color))
    marks.sort(key=lambda row: -row["box_px"][2]*row["box_px"][3])
    band = "shared-band-candidate"
    swatches = sorted([m for m in marks if m["region"] == band][:16], key=lambda m: m["box_px"][0])
    body = [m for m in marks if m["region"] != band]
    for mark in body[:64]:
        scores = sorted((ciede2000(mark["median_rgb"], s["median_rgb"]), i)
                        for i, s in enumerate(swatches))
        if scores and scores[0][0] < 10 and (len(scores) == 1 or scores[1][0]-scores[0][0] > 3):
            mark.update(swatch_index=scores[0][1], delta_e00=round(scores[0][0], 2))
    return {"swatch_candidates": swatches, "round_candidates": body[:64], "truncated": len(body) > 64}
