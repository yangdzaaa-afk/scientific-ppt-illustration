# SPDX-License-Identifier: MIT
"""Advisory readback of evidence-bound overlap points, not a general 3D solver."""
from math import isfinite, hypot, dist
from zipfile import ZipFile

from lxml import etree

from edit_native import N, _shapes, _simple_stop_opacity
from pptx_primitives import U


def _sample(spec):
    def coords(p, n):
        if not isinstance(p, list) or len(p) != n or not all(
                type(x) in (int, float) and isfinite(x) for x in p):
            raise ValueError("Expected finite view coordinates")
        return p
    if "at" in spec:
        if "camera" in spec or "point" in spec:
            raise ValueError("Do not mix page and model coordinates")
        return coords(spec["at"], 2)
    from spatial_geometry import Camera
    if not isinstance(spec.get("camera"), dict):
        raise ValueError("Supply page coordinates or a camera and model point")
    try:
        p = Camera(**spec["camera"]).project(coords(spec.get("point"), 3))
    except TypeError as exc:
        raise ValueError("Invalid view camera") from exc
    return p[:2] if p else None


def _inside(entry, at):
    """Only untransformed flat native shapes. Do not accept a bounding box as a mask."""
    _, row, shape = entry
    xf = shape.find("p:spPr/a:xfrm", N)
    if (xf is None or row["parent_path"] or row["type"] != "sp" or
            any(xf.get(k, "0") not in ("0", "false") for k in ("rot", "flipH", "flipV"))
            or not row["bounds_emu"] or shape.find("p:spPr/a:scene3d", N) is not None):
        return None
    x, y, w, h = row["bounds_emu"]
    if min(w, h) <= 0:
        return None
    u, v = (at[0]*U - x)/w, (at[1]*U - y)/h
    if row.get("geometry") == "rect":
        return 0 < u < 1 and 0 < v < 1
    if row.get("geometry") == "ellipse":
        return hypot(u - .5, v - .5) < .5
    paths = shape.findall("p:spPr/a:custGeom/a:pathLst/a:path", N)
    if len(paths) != 1:
        return None
    path = paths[0]
    tags = [etree.QName(node).localname for node in path]
    if (len(tags) < 4 or tags[0] != "moveTo" or tags[-1] != "close" or
            set(tags[1:-1]) != {"lnTo"} or path.get("fill", "norm") != "norm"):
        return None
    # Winding of the actual saved straight-edged face at the sample.
    px, py = u*int(path.get("w")), v*int(path.get("h"))
    points = [(int(p.get("x")), int(p.get("y"))) for p in path.findall("*/a:pt", N)]
    winding = 0
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        cross = (bx-ax)*(py-ay) - (by-ay)*(px-ax)
        if abs(cross) < 1e-6 and min(ax,bx) <= px <= max(ax,bx) and min(ay,by) <= py <= max(ay,by):
            return None
        if ay <= py < by and cross > 0:
            winding += 1
        if by <= py < ay and cross < 0:
            winding -= 1
    return winding != 0


def _alpha(entry):
    """All stops must agree on the visibility class. No guesses from a mean."""
    _, row, shape = entry
    fill = row["fill"]
    if fill["type"] == "solidFill":
        values = [_simple_stop_opacity(shape.find("p:spPr/a:solidFill", N))]
    elif fill["type"] == "gradFill":
        values = [s["opacity"] for s in fill["stops"]]
    else:
        return None
    if not values or None in values:
        return None
    if min(values) == 100:
        return "opaque"
    if max(values) == 0:
        return "invisible"
    if min(values) > 0 and max(values) < 100:
        return "translucent"
    return None


def _registration(spec, entry, at):
    """Check an independently specified projected landmark, not just mask overlap."""
    anchor = spec.get("feature_anchor")
    if anchor is None:
        return None
    if (not isinstance(anchor, list) or len(anchor) != 2 or not all(
            type(x) in (float, int) and 0 <= x <= 1 for x in anchor)):
        raise ValueError("feature_anchor must be two fractions in the local feature box")
    tolerance = spec.get("anchor_tolerance")
    if type(tolerance) not in (float, int) or not isfinite(tolerance) or tolerance < 0:
        raise ValueError("Supply a nonnegative projected anchor_tolerance in page units")
    if _inside(entry, at) is None:
        return "inspect_anchor_in_render"
    x, y, w, h = entry[1]["bounds_emu"]
    error = hypot(x + w*anchor[0] - at[0]*U, y + h*anchor[1] - at[1]*U)
    if error > tolerance*U + 2:  # offset and extent independently rounded to integer EMU
        return "feature_anchor_shifted"


def _cover_depth(spec):
    """Intersect the feature ray with an independent model plane, not PPT z order."""
    from spatial_geometry import Camera, _subtract, _cross, _dot

    plane = spec.get("cover_plane")
    if plane is None:
        return None
    if not isinstance(plane, list) or len(plane) != 3 or "point" not in spec or "camera" not in spec:
        raise ValueError("cover_plane needs three model points, camera and feature point")
    cam = Camera(**spec["camera"])
    a, b, c = [cam.coordinates(pt) for pt in plane]
    n = _cross(_subtract(b, a), _subtract(c, a))
    norm = hypot(*n)
    if not isfinite(norm) or norm == 0:
        raise ValueError("cover_plane must span a plane")
    normal = tuple(x/norm for x in n)
    point = cam.coordinates(spec["point"])
    ray = (0., 0., 1.)
    if cam.projection == "perspective":
        ray = _subtract((0., 0., cam.focal_distance), point)
        ray = tuple(x/hypot(*ray) for x in ray)
    denom = _dot(normal, ray)
    if abs(denom) < 1e-10:
        return "inspect_edge_on_cover"
    t = _dot(normal, _subtract(a, point))/denom
    if not isfinite(t):
        raise ValueError("Nonfinite cover intersection")
    if abs(t) <= 1e-9 * max(1., dist(a, point)):
        return "feature_on_cover_plane"
    if t < 0:
        return "feature_in_front_of_plane"
    if cam.projection == "perspective" and point[2] + t*ray[2] >= cam.focal_distance - cam.near:
        return "cover_plane_clipped"
    return None


def review_saved_view(path, basis):
    """Check one slide after save; keep conditions outside the drawing."""
    if not isinstance(basis, list) or not 1 <= len(basis) <= 128:
        raise ValueError("view_basis must contain 1..128 observations")
    with ZipFile(path) as z:
        page = etree.fromstring(z.read("ppt/slides/slide1.xml"))
    by_id = {}
    stack = list(_shapes(page))
    for i, (row, shape) in enumerate(stack):
        key = (row.get("metadata") or {}).get("scene_id")
        if key:
            if key in by_id:
                raise ValueError("Ambiguous view identity")
            by_id[key] = i, row, shape
    issues = []
    for s in basis:
        if (not isinstance(s, dict) or not all(
                isinstance(s.get(k), str) and s[k].strip() for k in ("feature","cover","surface","locator"))
                or s.get("mode") not in ("opaque", "translucent") or s["cover"] == s["feature"]):
            raise ValueError("Specify distinct feature, cover, physical surface, mode and evidence locator")
        a, b = by_id.get(s["feature"]), by_id.get(s["cover"])
        pt = _sample(s)
        risk = []
        if pt is not None and (reason := _cover_depth(s)):
            risk.append(reason)
        if a is None or b is None:
            risk.append("missing_saved_object")
        elif pt is None:
            risk.append("point_clipped")
        else:
            drawn = (a[1]["metadata"].get("metadata") or {}).get("physical_surface")
            if drawn != s["surface"]:
                risk.append("surface_conflict" if drawn else "unbound_surface")
            hits = [_inside(e, pt) for e in (a,b)]
            if None in hits:
                risk.append("inspect_mask_in_render")
            elif not all(hits):
                risk.append("lost_overlap")
            if (s["mode"] == "translucent" and all(hits) and a[0] < b[0]
                    and any(_inside((i, row, shape), pt) is True and
                            _alpha((i, row, shape)) == "opaque"
                            for i, (row, shape) in enumerate(stack)
                            if i > a[0] and i != b[0])):
                risk.append("opaque_layer_blocks_reveal")
            registration = _registration(s, a, pt)
            if registration:
                risk.append(registration)
            if a[0] >= b[0]:
                risk.append("feature_in_front_of_cover")
            if _alpha(b) != s["mode"]:
                risk.append("cover_opacity_mismatch" if _alpha(b) else "inspect_cover_in_render")
            if _alpha(a) not in ("opaque", "translucent"):
                risk.append("inspect_feature_in_render")
        if risk:
            issues.append(dict(feature=s["feature"], cover=s["cover"], risks=risk))
    return dict(sampled=len(basis), count=len(issues), findings=issues[:8],
                scope="Saved pairs at designated points only. Inspect full rendering and physical basis separately.")
