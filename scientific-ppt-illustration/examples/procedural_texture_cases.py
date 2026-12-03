# SPDX-License-Identifier: MIT
"""Three schematic material domains for native vector texture validation."""
from path_regions import PathRegion
from procedural_texture import TextureSpec


def _signed_area(ring):
    return sum(a[0] * b[1] - b[0] * a[1]
               for a, b in zip(ring, ring[1:] + ring[:1])) / 2.0


def _ring(points, ccw=True):
    result = tuple((float(x), float(y)) for x, y in points)
    if (_signed_area(result) > 0) != ccw:
        result = tuple(reversed(result))
    return result


def cases():
    perforated_metal = PathRegion((
        (_ring(((175, 235), (265, 195), (940, 195), (1020, 250),
                (1005, 420), (920, 472), (250, 462), (165, 402))),
         (_ring(((475, 282), (705, 282), (705, 370), (475, 370)), False),)),
    ), (), 1000)
    notched_ceramic = PathRegion((
        (_ring(((205, 205), (925, 205), (925, 286), (735, 286),
                (735, 360), (925, 360), (925, 452), (225, 452),
                (165, 385), (165, 258))), ()),
    ), (), 1000)
    fiber_composite = PathRegion((
        (_ring(((140, 235), (515, 205), (580, 250), (560, 392),
                (465, 435), (155, 410))), ()),
        (_ring(((650, 215), (1010, 235), (1040, 370), (965, 430),
                (650, 398))), ()),
    ), (), 1000)
    return (
        {
            "name": "perforated-alloy",
            "title": "Brushed alloy plate with a true through opening",
            "kind": "brushed",
            "region": perforated_metal,
            "spec": TextureSpec("brushed", "DDE5E9", 24117, 4.0, 10.5, 1.35,
                                jitter=0.65),
            "base": "536A78",
            "label": "Machined opening",
            "leader": ((590, 326), (710, 520)),
            "note": "Parallel surface marks are a schematic appearance cue.",
        },
        {
            "name": "notched-ceramic",
            "title": "Concave ceramic support with an inset channel",
            "kind": "brushed",
            "region": notched_ceramic,
            "spec": TextureSpec("brushed", "F7F2D9", 8803, 92.0, 11.0, 1.1,
                                jitter=0.45),
            "base": "9B8157",
            "label": "Concave channel",
            "leader": ((820, 323), (1040, 500)),
            "note": "The empty notch remains outside the clipped native strokes.",
        },
        {
            "name": "fiber-matrix",
            "title": "Separated polymer composite with directional fibres",
            "kind": "fibers",
            "region": fiber_composite,
            "spec": TextureSpec("fibers", "D6F1E4", 51729, 11.0, 50.0, 1.5,
                                fiber_length=42.0, fiber_gap=18.0, jitter=0.8),
            "base": "356E68",
            "label": "Fibre bundle islands",
            "leader": ((800, 318), (965, 520)),
            "note": "Fibre length and spacing are illustrative, not measured statistics.",
        },
    )


def domain_geometry(region):
    from shapely.geometry import MultiPolygon, Polygon
    pieces = [Polygon(shell, holes) for shell, holes in region.polygons]
    return pieces[0] if len(pieces) == 1 else MultiPolygon(pieces)


def expected_texture(spec, prepared):
    """Independent flat-ended stroke oracle over every generated candidate."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    source = domain_geometry(prepared.region)
    strokes = [LineString((p0, p1)).buffer(spec.width / 2.0,
               cap_style="flat", join_style="mitre")
               for _row, _column, p0, p1 in prepared.candidates]
    return unary_union(strokes).intersection(source)


def assert_native_oracle(group, prepared, tolerance=None):
    """Compare serialized native paths with an independently built clip oracle."""
    from shapely.ops import unary_union
    actual_pieces = [native_geometry_piece(shape) for shape in group.shapes]
    actual = unary_union(actual_pieces)
    expected = expected_texture(prepared.spec, prepared)
    error = actual.symmetric_difference(expected).area
    overlap = sum(piece.area for piece in actual_pieces) - actual.area
    outside = actual.difference(domain_geometry(prepared.region)).area
    # Canvas.path stores local vertices on a 0.001 px path grid and shape
    # placement on the EMU grid. Bound the area comparison allowance from the
    # independently decoded outline perimeter; this is a case-level
    # quantization allowance, not an ideal-geometry or Office-render bound.
    precision_allowance = max(0.025, sum(piece.length for piece in actual_pieces) * 0.0015)
    threshold = precision_allowance if tolerance is None else tolerance
    if error > threshold or overlap > 0.025 or outside > threshold:
        raise AssertionError({"symmetric_difference_area": error,
                              "overlap_area": overlap, "outside_domain_area": outside,
                              "quantization_area_allowance": threshold})
    return {"symmetric_difference_area": error,
            "overlap_area": overlap, "outside_domain_area": outside,
            "quantization_area_allowance": threshold,
            "native_area": actual.area, "oracle_area": expected.area}


def native_geometry_piece(shape):
    """Decode one path shape using its OOXML transform, without production IR."""
    from shapely.geometry import MultiPolygon, Polygon
    from pptx_primitives import U
    element = shape._element
    xfrm = element.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm")
    off = xfrm.find("{http://schemas.openxmlformats.org/drawingml/2006/main}off")
    ext = xfrm.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ext")
    path = element.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}path")
    x0, y0 = int(off.get("x")) / U, int(off.get("y")) / U
    width, height = int(ext.get("cx")) / U, int(ext.get("cy")) / U
    path_w, path_h = float(path.get("w")), float(path.get("h"))
    rings, active = [], None
    for child in path:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "moveTo":
            if active:
                rings.append(active)
            point = child[0]
            active = [(x0 + int(point.get("x")) / path_w * width,
                       y0 + int(point.get("y")) / path_h * height)]
        elif tag == "lnTo":
            point = child[0]
            active.append((x0 + int(point.get("x")) / path_w * width,
                           y0 + int(point.get("y")) / path_h * height))
        elif tag == "close":
            if active:
                rings.append(active)
                active = None
    if active:
        rings.append(active)
    shells = [ring for ring in rings if _signed_area(tuple(ring)) > 0]
    holes = [ring for ring in rings if _signed_area(tuple(ring)) < 0]
    polygons = []
    for shell in shells:
        shell_polygon = Polygon(shell)
        polygon = Polygon(shell, [hole for hole in holes if shell_polygon.contains(
            Polygon(hole).representative_point())])
        if not polygon.is_valid or polygon.area <= 0:
            raise AssertionError("serialized native piece has invalid topology")
        polygons.append(polygon)
    if not polygons:
        raise AssertionError("serialized native piece has no shell")
    return polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
