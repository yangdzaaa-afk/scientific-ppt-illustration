# SPDX-License-Identifier: MIT
"""Use a private, overlay-free PowerPoint export to check native labels and shafts."""
from copy import deepcopy
from math import ceil, floor, hypot
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image, ImageChops, ImageDraw

from edit_native import N, _parse, _shapes, _slide_order
from office_zip import rewrite
from reference_scene import _foreground, _runs


def managed(scene):
    """Manual labels and explicitly bent arrows keep their authored geometry."""
    edges = [e["id"] for e in scene.get("relations", []) if "bend" not in e]
    other = [k for k, v in scene.get("trail_links", {}).items() if v in edges]
    return list(scene.get("auto_labels", []))+edges+other


def _scope(scene, allowed):
    if allowed is None:
        return scene
    # Keep the rest visible in the underlay. Unrelated arrows and labels become
    # fixed obstacles, including those already placed in previous revisions.
    return dict(scene, auto_labels=[k for k in scene.get("auto_labels", []) if k in allowed],
                relations=[e for e in scene.get("relations", []) if e["id"] in allowed])


def _footprints(scene, region, size, scale):
    from pptx.util import Pt
    from pptx_primitives import U
    from reference_update import _shaft
    from reference_relations import trail_width
    x, y, w, h = region
    sx, sy = size[0]/w, size[1]/h

    def project(a, b):
        return (a-x)*sx, (b-y)*sy
    for key in scene.get("auto_labels", []):
        left, top, width, height = scene["label_boxes"][key]
        yield key, "label", (project(left, top), project(left+width, top+height)), 0, 0
    for edge in scene.get("relations", []):
        if "bend" in edge:
            continue
        path = [project(a, b) for a, b in _shaft(edge["path_px"]).coords]
        pen = Pt(edge.get("width_pt", 1.5))*sx/(scale*U)
        width = max(trail_width(edge)*sx, pen)
        # PowerPoint's default triangular tail extends backwards along the final
        # tangent. Measure it by the stroke, never by the width of a trail.
        head = 0 if edge.get("type") == "association" else 4*pen
        yield edge["id"], "arrow", path, max(2, ceil(width)), head


def _areas(scene, region, size, scale, *, clearance=0):
    for key, kind, points, thick, head in _footprints(scene, region, size, scale):
        xs, ys = zip(*points)
        pad = ceil(max(thick, head*1.2))+3+clearance
        l, t = max(0, floor(min(xs))-pad), max(0, floor(min(ys))-pad)
        r, b = min(size[0], ceil(max(xs))+pad), min(size[1], ceil(max(ys))+pad)
        roi = Image.new("L", (r-l, b-t))
        draw = ImageDraw.Draw(roi)
        local = [(a-l, c-t) for a, c in points]
        if kind == "label":
            (x0, y0), (x1, y1) = local
            draw.rectangle((x0-clearance, y0-clearance, x1+clearance, y1+clearance), 255)
        else:
            draw.line(local, 255, width=thick+2*clearance, joint="curve")
            if clearance:
                x0, y0 = local[0]
                d = thick/2+clearance
                draw.ellipse((x0-d, y0-d, x0+d, y0+d), 255)
            if head:
                u, v = local[-1]
                px, py = local[-2]
                length = hypot(u-px, v-py)
                if length:
                    dx, dy = (u-px)*head/length, (v-py)*head/length
                    triangle = [(u, v), (u-dx-dy/2, v-dy+dx/2),
                                (u-dx+dy/2, v-dy-dx/2)]
                    draw.polygon(triangle, 255)
                    if clearance:
                        draw.line(triangle+[triangle[0]], 255, width=2*clearance+1, joint="curve")
        yield key, kind, (l, t, r, b), roi


def _collisions(scene, region, scale, ink):
    hits = []
    for key, kind, bounds, roi in _areas(scene, region, ink.size, scale):
        area = ImageChops.darker(roi, ink.crop(bounds)).histogram()[255]
        if area >= max(6, roi.histogram()[255]*.008):
            hits.append({"id": key, "kind": kind, "pixels": area})
    return hits


def _obstacles(ink, region):
    """Merge occupied horizontal runs of a reduced mask into bounded source polygons."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    x, y, w, h = region
    thumb = ink.copy()
    thumb.thumbnail((220, 160), Image.Resampling.BOX)
    sx, sy = w/thumb.width, h/thumb.height
    data = thumb.tobytes()
    tiles = []
    for j in range(thumb.height):
        line = data[j*thumb.width:(j+1)*thumb.width]
        for a, b in _runs(line, lambda value: value >= 40):
            tiles.append(box(x+sx*a, y+sy*j, x+sx*b, y+sy*(j+1)))
    return unary_union(tiles).simplify(.3*min(sx, sy), preserve_topology=True)


def _verified(a, b, underlay, scenes, changed, region, scale):
    """Reject new obstruction, invisible overlays and changes outside affected footprints."""
    if a.size != b.size or b.size != underlay.size:
        return False
    delta = ImageChops.difference(a, b)
    ink = ImageChops.difference(underlay, b)
    for i, scene in enumerate(scenes):
        for key, _, bounds, roi in _areas(scene, region, a.size, scale, clearance=3):
            if key not in changed:
                continue
            if i == 1:
                visible = ink.crop(bounds).convert("L").point(lambda v: 255 if v >= 16 else 0)
                if ImageChops.darker(visible, roi).histogram()[255] < 5:
                    return False
            # A curved shaft can surround an unrelated scientific component.
            # Permit antialiasing beside the actual path, never the whole bounding box.
            delta.paste((0, 0, 0), bounds, roi)
    return delta.getbbox() is None and ImageChops.difference(a, b).getbbox() is not None


def repair_layout(source, first, candidate, render, report, feedback, pending, *, allowed=None):
    """Return None when no layout edit is needed, or the outcome of one verified patch."""
    from reference_update import _refresh
    from reference_feedback import inspect_labels
    from pptx_primitives import U
    from edit_native import EMU_PER_MM
    from figure_styles import apply_style

    background = first.parent.parent / "underlay.png"
    if not background.is_file():
        return None
    with Image.open(background) as im:
        underlay = im.convert("RGB")
    region = report["region_px"]
    scene = report["scene"]
    scale = report["width_mm"]*EMU_PER_MM/(U*region[2])
    mask = _foreground(underlay).point(lambda v: 255 if v > 48 else 0)
    visible = _scope(scene, allowed)
    hits = _collisions(visible, region, scale, mask)
    feedback["layout"] = {"before": hits, "status": "clear" if not hits else "review"}
    if not hits:
        return None
    original = [r["annotation"] for r in report["objects"]]
    feedback.update(status="retained_original", before=inspect_labels(first, original, region))
    obs = _obstacles(mask, region)
    if obs.is_empty or obs.area > .75*region[2]*region[3]:
        feedback["layout"]["reason"] = "insufficient free background"
        return None
    draft = deepcopy(report)
    with ZipFile(source) as src:
        part = _slide_order(set(src.namelist()), src.read)[0][1]
        root = _parse(src.read(part))
        update = _refresh(root, draft, {}, ink=obs,
                          redraw_edges=[r["id"] for r in hits if r["kind"] == "arrow"],
                          replace_labels=[r["id"] for r in hits if r["kind"] == "label"])
        if allowed is not None and not set(update["changed"]) <= allowed:
            feedback["layout"]["reason"] = "repair would change unrelated overlays"
            return False
        revised = [r["annotation"] for r in draft["objects"]]
        colors = {}
        if allowed is None:
            colors = {row["id"]: row["suggested_rgb"] for row in inspect_labels(background, revised, region)
                      if "suggested_rgb" in row and row["id"] in scene.get("auto_labels", [])}
        for row, node in _shapes(root):
            if row["metadata"].get("id") in colors:
                apply_style(row, node, {"text_rgb": colors[row["metadata"]["id"]]})
        for item in revised:
            if item["id"] in colors:
                item["color"] = colors[item["id"]]
        payload = ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)
        rewrite(src, candidate, {part: payload})
    second = render(candidate)
    corrected = _scope(draft["scene"], allowed)
    remaining = _collisions(corrected, region, scale, mask)
    feedback["layout"].update(after=remaining, changed=update["changed"])
    feedback["candidate"] = inspect_labels(second, revised, region)
    touched = set(update["changed"]) | set(colors)
    with Image.open(first) as a, Image.open(second) as b:
        if (remaining or any(r["status"] == "low_contrast" and r["id"] in touched
                             for r in feedback["candidate"])
                or not _verified(a.convert("RGB"), b.convert("RGB"), underlay,
                                 (visible, corrected), touched, region, scale)):
            feedback["layout"]["reason"] = "recheck failed, preserving the previous drawing"
            return False
    pending.update(draft)
    feedback.update(status="verified", updates=colors, changed_parts=[part])
    feedback["layout"]["status"] = "verified"
    return True


def review_drawing(target, drawing, feedback, *, check_layout, affected=None, get_app=None):
    """Review only the unpublished drawing. A revision cannot restyle existing text."""
    from edit_native import read_inventory
    from powerpoint_visual_review import review
    from reference_feedback import refine_labels

    scene = drawing["scene"]
    items = [r["annotation"] for r in drawing["objects"]]
    pending = {}
    isolate = managed(scene) if check_layout else []
    allowed = None
    if affected is not None:
        related = {k for k, v in scene.get("anchors", {}).items() if v in affected}
        isolate = [k for k in isolate if k in affected or k in related]
        allowed = set(isolate)
        feedback["scope"] = sorted(allowed)

    def refine(source, first, candidate, render):
        if isolate:
            outcome = repair_layout(source, first, candidate, render, drawing, feedback,
                                    pending, allowed=allowed)
            if outcome is not None:
                return outcome
        if affected is not None:
            return False
        return refine_labels(source, first, candidate, render, items, drawing["region_px"], feedback)

    folder = target.parent / "review"
    options = {"_owned_app": get_app()} if get_app else {}
    if isolate or (affected is None and any(obj["kind"] == "label" for obj in items)):
        options.update(refinement=refine, isolate=isolate)
    host = review(target, folder, **options)
    host["file"] = target.name
    if host.get("output_dir"):
        host["output_dir"] = "review"
    if not host.get("output_dir") or not host.get("refined_sha256"):
        if isolate and "layout" not in feedback:
            feedback["layout"] = {"status": "unconfirmed",
                                  "reason": host.get("underlay_error") or host.get("refinement_error")
                                  or host.get("error") or "no usable background export"}
        if feedback["status"] == "verified":
            feedback["status"] = "retained_original"
        if feedback.get("layout", {}).get("before"):
            feedback["layout"]["status"] = "review"
        return host
    revised = folder / "refined.pptx"
    inventory = read_inventory(revised, slide=1)
    if inventory["source_sha256"] != host["refined_sha256"]:
        raise ValueError("Revised deck differs from reviewed copy")
    if pending:
        rows = {r["shape_id"]: r for r in inventory["slides"][0]["shapes"]}
        for record in pending["objects"]:
            row = rows.get(record["shape_id"])
            if row is None or row["metadata"].get("id") != record["annotation"]["id"]:
                raise ValueError("Lost shape identity after preview patch")
            record["bounds_emu"] = row["bounds_emu"]
        drawing.update(scene=pending["scene"], objects=pending["objects"])
        feedback["layout"]["status"] = "applied"
    for record in drawing["objects"]:
        item = record["annotation"]
        if item["id"] in feedback["updates"]:
            item["color"] = feedback["updates"][item["id"]]
    revised.replace(target)  # The caller owns this unpublished staging directory.
    host["initial_sha256"] = host["source_sha256"]
    host["source_sha256"] = inventory["source_sha256"]
    feedback["status"] = "applied"
    return host
