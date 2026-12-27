# SPDX-License-Identifier: MIT
"""Source-declared SVG polygon fills -> one editable, quantization-checked path.

Only simple straight rings, with SVG implicit closure for fill only. Winding contributes per original
ring, not per unique edge: coincident boundaries may cancel or reinforce.
"""
from math import isfinite

from path_regions import COORDINATE_LIMIT, prepare_native
from planar_geometry import PolygonRegion, _signed_area
from svg_clip import transform_commands


def separated_on_axis(commands):
    """Sufficient, not necessary: even the control-point boxes are separated.

    An invertible affine transform cannot introduce overlap between disjoint
    source contours. Preserve legacy nonzero output for these independent
    marks, including existing curve and stroke control points. This is not a
    test for self-intersection *inside* one subpath.
    """
    boxes = []
    for op, *coords in commands:
        if op == 'M':
            x, y = coords
            boxes.append([x, y, x, y])
        else:
            b = boxes[-1]
            for x, y in zip(coords[::2],coords[1::2]):
                b[0], b[1], b[2], b[3] = min(b[0],x), min(b[1],y), max(b[2],x), max(b[3],y)
    for axis in (0,1):
        ordered = sorted(boxes,key=lambda b: b[axis])
        if all(a[axis+2] < b[axis] for a,b in zip(ordered,ordered[1:])):
            return True
    return False


def resolve_fill(commands, matrix, rule, max_output):
    if rule not in ('nonzero', 'evenodd'):
        raise ValueError('SVG compound fill requires an explicit fill-rule')
    if len(commands) > 128:
        raise ValueError('SVG compound fill exceeds 128-command budget')
    polygons = []
    signs = []
    points = None
    implicit_closures = 0

    def finish():
        if len(polygons) == 16:
            raise ValueError('SVG compound fill exceeds 16-ring budget')
        # Reject self-crossings, repeated edges and zero area; do not repair.
        region = PolygonRegion(points)
        polygons.append(region.to_geometry())
        signs.append(1 if _signed_area(points) > 0 else -1)

    for op, *xy in transform_commands(commands, matrix):
        if any(not isfinite(v) or abs(v) > COORDINATE_LIMIT for v in xy):
            raise ValueError('SVG compound fill exceeds the native coordinate range')
        if op == 'M':
            if points is not None:
                finish()
                implicit_closures += 1
            points = [tuple(xy)]
        elif op == 'L' and points is not None:
            points.append(tuple(xy))
        elif op == 'Z' and points is not None:
            finish()
            points = None
        else:
            raise ValueError('SVG compound fill supports simple straight rings starting at M only')
    # A terminal moveto with no following draw command is not a painted
    # subpath (SVG 2, painting: stroke). It also has no fill area. Exclude
    # only this trailing position from solid-fill ring construction, after
    # parsing/coordinate/work budgets; a real zero-length line or M...Z is
    # not equivalent and still receives the ordinary strict ring checks.
    empty_tail = points is not None and len(points)==1 and bool(polygons)
    if points is not None and not empty_tail:
        finish()
        implicit_closures += 1
    if not polygons:
        raise ValueError('SVG compound fill has no rings')

    from shapely.ops import polygonize, unary_union
    boundaries = unary_union([p.boundary for p in polygons])
    selected = []
    for index, face in enumerate(polygonize(boundaries)):
        if index >= 1024:
            raise ValueError('SVG compound fill exceeds 1024-face budget')
        probe = face.representative_point()
        # A noded face interior must have a well-defined source winding.
        if not face.contains(probe) or boundaries.intersects(probe):
            raise ValueError('SVG compound fill has ambiguous region membership')
        winding = sum(sign for p, sign in zip(polygons, signs) if p.contains(probe))
        if (winding != 0 if rule == 'nonzero' else winding % 2 != 0):
            selected.append(face)
    if not selected:
        raise ValueError('SVG compound fill cancels completely; no editable filled contour')
    region = PolygonRegion.from_geometry(unary_union(selected), max_vertices=4096)
    native = prepare_native(region, max_path_commands=max_output)
    evidence = {'fill_rule': rule, 'source_rings': len(polygons),
                'implicit_fill_closures': implicit_closures,
                'islands': region.island_count, 'holes': region.hole_count,
                'area_before_quantization': native.area_before,
                'area_after_quantization': native.area_after,
                'minimum_clearance': native.minimum_clearance}
    if empty_tail:
        evidence['unpainted_terminal_moveto'] = True
    return [list(row) for row in native.commands], evidence
