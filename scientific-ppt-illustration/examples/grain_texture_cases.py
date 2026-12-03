# SPDX-License-Identifier: MIT
"""Concept materials and an independent GEOS Voronoi/serialized-path oracle."""
from dataclasses import replace
from math import hypot

from grain_texture import GrainSpec
from path_regions import PathRegion


def ring(points, ccw=True):
    points = tuple((float(x), float(y)) for x, y in points)
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
    return points if (area > 0) == ccw else tuple(reversed(points))


def cases():
    alloy = PathRegion(((ring(((165, 215), (1010, 215), (1040, 420), (185, 460))),
                         (ring(((480, 285), (700, 285), (700, 365), (480, 365)), False),)),), (), 100)
    ceramic = PathRegion(((ring(((170, 210), (1010, 210), (1010, 285), (795, 285),
                                (795, 370), (1010, 370), (1010, 455), (170, 455))), ()),), (), 100)
    particles = PathRegion((
        (ring(((160, 245), (425, 210), (520, 290), (480, 445), (205, 445))), ()),
        (ring(((615, 215), (1000, 230), (1040, 425), (650, 450))),
         (ring(((745, 300), (865, 300), (865, 365), (745, 365)), False),)),
    ), (), 100)
    base = (
        dict(name="alloy", title="Polycrystalline alloy collector with an open window",
             region=alloy, spec=GrainSpec("344C5A", 2207, 105, 1.8, 7), base="A9BFC9",
             feature="True through window", target=(590, 325), label=(735, 510),
             relation="Charge collection", arrow=((250, 510), (520, 510))),
        dict(name="ceramic", title="Concept ceramic support around a recessed channel",
             region=ceramic, spec=GrainSpec("8B7057", 779, 110, 1.7, 19), base="E5DCC9",
             feature="Open side channel", target=(910, 326), label=(800, 515),
             relation="Thermal pathway", arrow=((240, 510), (530, 510))),
        dict(name="active-islands", title="Separated polycrystalline active-material islands",
             region=particles, spec=GrainSpec("3B6D68", 9172, 100, 1.8, -11), base="B5D6C6",
             feature="Porous active island", target=(805, 330), label=(760, 515),
             relation="Inter-island transfer", arrow=((510, 330), (605, 330))),
    )
    return tuple(dict(case, name=case["name"] + suffix,
                      spec=case["spec"] if variant == 0 else replace(
                          case["spec"], seed=case["spec"].seed + 31,
                          angle_degrees=case["spec"].angle_degrees + 12,
                          spacing=case["spec"].spacing * 1.12))
                 for case in base for variant, suffix in ((0, "-a"), (1, "-b")))


def domain_geometry(region):
    from shapely.geometry import MultiPolygon, Polygon
    polygons = [Polygon(shell, holes) for shell, holes in region.polygons]
    return polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)


def oracle_geometry(prepared):
    """GEOS's independent Voronoi construction; never use production pair edges."""
    from shapely import voronoi_polygons
    from shapely.geometry import MultiPoint, box
    from shapely.ops import unary_union
    domain = domain_geometry(prepared.region)
    x0, y0, x1, y1 = domain.bounds
    margin = prepared.spec.spacing * 4
    network = voronoi_polygons(MultiPoint(prepared.sites),
                              extend_to=box(x0-margin, y0-margin, x1+margin, y1+margin),
                              only_edges=True)
    ink = unary_union([line.buffer(prepared.spec.width / 2, cap_style="flat", join_style="mitre")
                       for line in network.geoms]).intersection(domain)
    return network.intersection(domain), ink


def native_geometry(shape):
    """Read integer DrawingML vertices and the actual EMU transform, not the plan."""
    from shapely.geometry import MultiPolygon, Polygon
    from pptx_primitives import U
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    xfrm = shape._element.find(".//" + ns + "xfrm")
    off, ext = xfrm.find(ns + "off"), xfrm.find(ns + "ext")
    path = shape._element.find(".//" + ns + "path")
    x0, y0 = int(off.get("x")) / U, int(off.get("y")) / U
    w, h = int(ext.get("cx")) / U, int(ext.get("cy")) / U
    rings, active = [], None
    for command in path:
        op = command.tag.rsplit("}", 1)[1]
        if op in ("moveTo", "lnTo"):
            pt = command[0]
            point = (x0 + int(pt.get("x")) / int(path.get("w")) * w,
                     y0 + int(pt.get("y")) / int(path.get("h")) * h)
            if op == "moveTo":
                if active is not None:
                    raise AssertionError("native ink path is open")
                active = [point]
            else:
                active.append(point)
        elif op == "close":
            rings.append(tuple(active))
            active = None
        else:
            raise AssertionError("unexpected native ink command")
    if active is not None:
        raise AssertionError("native ink path is open")
    def area(points):
        return sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points, points[1:]+points[:1])) / 2
    shells, holes = [r for r in rings if area(r) > 0], [r for r in rings if area(r) < 0]
    polygons = [Polygon(s, [h for h in holes if Polygon(s).contains(Polygon(h).representative_point())])
                for s in shells]
    actual = polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
    if not actual.is_valid or actual.area <= 0:
        raise AssertionError("native path has invalid/zero topology")
    return actual


def assert_oracle(group, prepared):
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    centerlines, expected = oracle_geometry(prepared)
    domain = domain_geometry(prepared.region)
    planned_lines = unary_union([LineString(edge.endpoints).intersection(domain) for edge in prepared.edges])
    geometries = [native_geometry(shape) for shape in group.shapes]
    actual = unary_union(geometries)
    area_error = actual.symmetric_difference(expected).area
    outside = actual.difference(domain).area
    # Case-level path-grid/EMU allowance, not a display or ideal-curve certificate.
    allowance = max(.025, sum(p.length for p in geometries) * .0015)
    length_error = abs(prepared.centerline_length - centerlines.length)
    centerline_distance = planned_lines.hausdorff_distance(centerlines)
    overlap = sum(p.area for p in geometries) - actual.area
    if area_error > allowance or outside > allowance or length_error > 1e-6 or centerline_distance > 1e-6:
        raise AssertionError(dict(area_error=area_error, outside=outside, allowance=allowance,
                                  length_error=length_error, centerline_distance=centerline_distance))
    # Dense probes independently verify the nearest-site pair along finite edges.
    maximum_nearest_error = 0.
    for edge in prepared.edges:
        a, b = edge.endpoints
        i, j = edge.site_pair
        for step in range(17):
            t = step / 16
            p = (a[0] + t*(b[0]-a[0]), a[1] + t*(b[1]-a[1]))
            distances = [hypot(p[0]-site[0], p[1]-site[1]) for site in prepared.sites]
            error = max(abs(distances[i]-distances[j]), distances[i]-min(distances))
            maximum_nearest_error = max(maximum_nearest_error, error)
    if maximum_nearest_error > 1e-6:
        raise AssertionError("edge is not a nearest-site boundary")
    return dict(native_area=actual.area, oracle_area=expected.area,
                symmetric_difference_area=area_error, outside_domain_area=outside,
                quantization_area_allowance=allowance, junction_overlap_area=overlap,
                centerline_length=centerlines.length, centerline_length_error=length_error,
                centerline_hausdorff=centerline_distance,
                maximum_nearest_pair_error=maximum_nearest_error)
