# SPDX-License-Identifier: MIT
"""Independent analytic, serialized-area, finite-budget and transaction probes.

The oracle below expands the source equations and decodes integer DrawingML.
It never calls production point/projection/edge-bound helpers. Dense sampling is
an independent numerical probe, not a replacement for the compiler's bound or
an assertion about PowerPoint rendering.
"""
from dataclasses import FrozenInstanceError, replace
import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]

from oblique_tube_surface import ObliqueTube
from pptx_primitives import Canvas
from spatial_geometry import Camera
from surface_coordinates import SurfaceMap
from surface_texture import (
    SurfaceTextureBudget, SurfaceTextureBudgetError, SurfaceTextureError,
    SurfaceTextureOptions, UVMark, emit_surface_texture,
    prepare_surface_texture,
)


HAS_SHAPELY = importlib.util.find_spec("shapely") is not None
NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
PNS = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
META = "{urn:scientific-ppt-illustration:semantic}metadata"


def analytic_point(tube, u, v):
    theta = 2 * math.pi * v
    radius = tube.radius_start + (tube.radius_end - tube.radius_start) * u
    return (tube.center[0] + tube.length * (u - .5),
            tube.center[1] + radius * math.cos(theta),
            tube.center[2] + radius * math.sin(theta))


def analytic_projection(camera, point):
    az, el = map(math.radians, (camera.azimuth, camera.elevation))
    x, y, z = point
    return (camera.origin[0] + camera.scale * (x * math.cos(az) - z * math.sin(az)),
            camera.origin[1] + camera.scale * (x * math.sin(az) * math.sin(el)
                + z * math.cos(az) * math.sin(el) - y * math.cos(el)))


def analytic_differential(tube, camera, u, v):
    """Source derivatives, outward normal, facing and page area density."""
    theta = 2 * math.pi * v
    radius = tube.radius_start + (tube.radius_end - tube.radius_start) * u
    dr = tube.radius_end - tube.radius_start
    du = (tube.length, dr * math.cos(theta), dr * math.sin(theta))
    dv = (0., -2 * math.pi * radius * math.sin(theta),
          2 * math.pi * radius * math.cos(theta))
    length = math.sqrt(1 + (dr / tube.length) ** 2)
    normal = (-dr / tube.length / length, math.cos(theta) / length,
              math.sin(theta) / length)
    az, el = map(math.radians, (camera.azimuth, camera.elevation))
    view = (math.sin(az) * math.cos(el), math.sin(el),
            math.cos(az) * math.cos(el))
    facing = sum(a * b for a, b in zip(normal, view))
    def projected_vector(vector):
        x, y, z = vector
        return (camera.scale * (x * math.cos(az) - z * math.sin(az)),
                camera.scale * (x * math.sin(az) * math.sin(el)
                    + z * math.cos(az) * math.sin(el) - y * math.cos(el)))
    pu, pv = projected_vector(du), projected_vector(dv)
    determinant = abs(pu[0] * pv[1] - pu[1] * pv[0])
    return normal, facing, pu, pv, determinant


def area(ring):
    return sum(a[0] * b[1] - b[0] * a[1]
               for a, b in zip(ring, ring[1:] + ring[:1])) / 2


def analytic_surface_area(tube, polygons):
    """Green-theorem integral of the affine radius over UV polygon areas."""
    measure = moment = 0.
    for shell, holes in polygons:
        for ring in (shell, *holes):
            for a, b in zip(ring, ring[1:] + ring[:1]):
                cross = a[0] * b[1] - b[0] * a[1]
                measure += cross / 2
                moment += (a[0] + b[0]) * cross / 6
    return (2 * math.pi * tube.length * math.sqrt(1 + tube.slope ** 2)
            * (tube.radius_start * measure
               + (tube.radius_end - tube.radius_start) * moment))


def polygon_geometry(polygons):
    from shapely.geometry import MultiPolygon, Polygon
    items = [Polygon(shell, holes) for shell, holes in polygons]
    return items[0] if len(items) == 1 else MultiPolygon(items)


def native_rings(shape):
    """Decode a native leaf's actual EMU placement and integer local grid."""
    properties = shape._element.find(PNS + "spPr")
    transform = properties.find(NS + "xfrm")
    if transform.get("rot") or transform.get("flipH") or transform.get("flipV"):
        raise AssertionError("unexpected native leaf transform")
    offset, extent = transform.find(NS + "off"), transform.find(NS + "ext")
    x, y = int(offset.get("x")) / 10160, int(offset.get("y")) / 10160
    width, height = int(extent.get("cx")) / 10160, int(extent.get("cy")) / 10160
    paths = properties.findall(NS + "custGeom/" + NS + "pathLst/" + NS + "path")
    if len(paths) != 1:
        raise AssertionError("texture leaf must contain one native compound path")
    path = paths[0]
    local_width, local_height = int(path.get("w")), int(path.get("h"))
    rings, active = [], None
    for command in path:
        opcode = command.tag.rsplit("}", 1)[-1]
        if opcode in ("moveTo", "lnTo"):
            if len(command) != 1:
                raise AssertionError("unexpected point count")
            point = command[0]
            decoded = (x + int(point.get("x")) * width / local_width,
                       y + int(point.get("y")) * height / local_height)
            if opcode == "moveTo":
                if active is not None:
                    raise AssertionError("open prior texture ring")
                active = [decoded]
            elif active is None:
                raise AssertionError("line before move")
            else:
                active.append(decoded)
        elif opcode == "close" and active is not None:
            rings.append(tuple(active)); active = None
        else:
            raise AssertionError("unexpected nonpolygonal/open texture command")
    if active is not None:
        raise AssertionError("open final texture ring")
    return tuple(rings)


def native_geometry(shape):
    from shapely.geometry import MultiPolygon, Polygon
    rings = native_rings(shape)
    shells = [r for r in rings if area(r) > 0]
    holes = [r for r in rings if area(r) < 0]
    polygons = [Polygon(s, [h for h in holes
                    if Polygon(s).contains(Polygon(h).representative_point())]) for s in shells]
    result = polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
    if not result.is_valid or result.area <= 0:
        raise AssertionError("serialized texture topology is invalid")
    return result


def independent_clips(plan):
    """Rebuild the guard rectangle and periodic copies directly from sources."""
    from shapely.geometry import Polygon, box
    az, el = map(math.radians, (plan.camera.azimuth, plan.camera.elevation))
    vx, vy, vz = math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el)
    slope = (plan.tube.radius_end - plan.tube.radius_start) / plan.tube.length
    midpoint = math.atan2(vz, vy)
    half = math.acos((slope * vx + plan.options.min_facing * math.sqrt(1 + slope ** 2))
                     / math.hypot(vy, vz))
    domain = (plan.options.axial_inset, 1 - plan.options.axial_inset,
              (midpoint - half) / (2 * math.pi), (midpoint + half) / (2 * math.pi))
    clip = box(domain[0], domain[2], domain[1], domain[3])
    expected = {}
    for mark in plan.marks:
        # A deliberately wider independent enumeration than the compiler's
        # sufficient five copies; no source lies beyond its declared range.
        for shift in range(-3, 4):
            outer = tuple((u, v + shift) for u, v in mark.outer)
            holes = tuple(tuple((u, v + shift) for u, v in h) for h in mark.holes)
            image = Polygon(outer, holes).intersection(clip)
            if not image.is_empty and image.area > 0:
                expected[(mark.mark_id, shift)] = image
    return domain, expected


def dense_analytic_image(tube, camera, uv_geometry, steps=384):
    """High-resolution reference built from source polygon edges, not plan UV."""
    from shapely.geometry import MultiPolygon, Polygon
    def image_ring(ring):
        source = tuple(ring.coords)[:-1]
        points = []
        for a, b in zip(source, source[1:] + source[:1]):
            for step in range(steps):
                t = step / steps
                uv = tuple(x + t * (y - x) for x, y in zip(a, b))
                points.append(analytic_projection(camera, analytic_point(tube, *uv)))
        return points
    source = [uv_geometry] if uv_geometry.geom_type == "Polygon" else uv_geometry.geoms
    polygons = [Polygon(image_ring(p.exterior), [image_ring(h) for h in p.interiors]) for p in source]
    image = polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
    if not image.is_valid:
        raise AssertionError("dense source-formula image is invalid")
    return image


def assert_independent_clip_image(test, plan, group):
    domain, expected = independent_clips(plan)
    test.assertLess(math.dist(domain, plan.uv_domain), 1e-13)
    test.assertEqual({(p.mark_id, p.turn_shift) for p in plan.pieces}, set(expected))
    for piece, shape in zip(plan.pieces, list(group.shapes)[1:]):
        source = expected[(piece.mark_id, piece.turn_shift)]
        clipped = polygon_geometry(piece.uv_polygons)
        test.assertLess(source.symmetric_difference(clipped).area, 1e-13)
        ideal = dense_analytic_image(plan.tube, plan.camera, source)
        actual = native_geometry(shape)
        allowance = plan.options.tolerance_px + plan.options.quantization_px + .001
        test.assertLessEqual(actual.hausdorff_distance(ideal), allowance)
        test.assertLessEqual(actual.symmetric_difference(ideal).area,
                             2 * allowance * ideal.length + math.pi * allowance ** 2)


def point_segment_distance(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0., min(1., ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy)
                         / (dx * dx + dy * dy)))
    return math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy)


def assert_serialized_piece(test, plan, piece, shape, samples=32):
    """Probe each sampled UV edge against its final serialized chord."""
    rings = native_rings(shape)
    uv_rings = tuple(r for shell, holes in piece.sampled_uv_polygons for r in (shell, *holes))
    test.assertEqual(len(rings), len(uv_rings))
    worst = 0.
    jacobians = []
    for ring, uv_ring in zip(rings, uv_rings):
        test.assertEqual(len(ring), len(uv_ring))
        for i, (a, b) in enumerate(zip(uv_ring, uv_ring[1:] + uv_ring[:1])):
            p, q = ring[i], ring[(i + 1) % len(ring)]
            expected = analytic_projection(plan.camera, analytic_point(plan.tube, *a))
            test.assertLessEqual(math.dist(p, expected), piece.quantization_displacement_px + 1e-9)
            _, facing, _, _, jacobian = analytic_differential(plan.tube, plan.camera, *a)
            test.assertGreaterEqual(facing, plan.options.min_facing - 2e-12)
            jacobians.append(jacobian)
            for step in range(samples + 1):
                t = step / samples
                uv = tuple(x + t * (y - x) for x, y in zip(a, b))
                expected = analytic_projection(plan.camera, analytic_point(plan.tube, *uv))
                worst = max(worst, point_segment_distance(expected, p, q))
    test.assertLessEqual(worst, piece.geometric_error_bound_px + piece.quantization_displacement_px + 1e-9)
    test.assertLessEqual(piece.geometric_error_bound_px, plan.options.tolerance_px)
    test.assertAlmostEqual(min(jacobians), piece.jacobian_abs_range[0], delta=1e-6)
    test.assertAlmostEqual(max(jacobians), piece.jacobian_abs_range[1], delta=1e-6)
    actual = native_geometry(shape)
    test.assertAlmostEqual(actual.area, piece.native_screen_area, delta=1e-7)
    test.assertAlmostEqual(analytic_surface_area(plan.tube, piece.uv_polygons),
                           piece.source_surface_area, delta=1e-10)
    test.assertEqual(sum(len(poly.interiors) for poly in
        ([actual] if actual.geom_type == "Polygon" else actual.geoms)), piece.hole_count)
    test.assertLess(actual.symmetric_difference(polygon_geometry(piece.native_polygons)).area, 1e-7)
    return worst


def rectangle(mark_id="stripe", u0=.2, u1=.8, v0=.23, v1=.27):
    return UVMark(mark_id, "concept:" + mark_id,
                  ((u0, v0), (u1, v0), (u1, v1), (u0, v1)))


class SurfaceTextureValidationTests(unittest.TestCase):
    def test_strict_finite_records_and_immutable_input(self):
        mark = rectangle()
        with self.assertRaises(FrozenInstanceError):
            mark.opacity = 4
        invalid = (
            {"mark_id": ""}, {"source_id": "bad\x00id"}, {"color": "abcdef"},
            {"opacity": True}, {"opacity": float("nan")}, {"opacity": 36},
            {"outer": ((.2, .2), (.3, .2), (.2, float("inf")))},
            {"outer": ((.2, .2), (.3, .2), (.2, .2))},
            {"outer": ((.2, -.1), (.3, -.1), (.3, .9), (.2, .9))},
            {"outer": iter(mark.outer)}, {"holes": iter(())},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(ValueError):
                replace(mark, **values)
        for values in ({"tolerance_px": True}, {"quantization_px": float("nan")},
                       {"min_facing": 0}, {"axial_inset": .6}, {"max_coverage": .5}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                SurfaceTextureOptions(**values)
        for values in ({"max_marks": True}, {"max_points": 0}, {"max_depth": 21},
                       {"max_commands": 13001}):
            with self.subTest(values=values), self.assertRaises(SurfaceTextureBudgetError):
                SurfaceTextureBudget(**values)

    def test_duplicate_ids_generator_and_input_budget_preflight(self):
        tube = ObliqueTube(8, 1, 1)
        camera = Camera(azimuth=20, elevation=0, scale=60)
        mark = rectangle()
        for marks, budget, expected in (
            ((mark, mark), SurfaceTextureBudget(), SurfaceTextureError),
            (iter((mark,)), SurfaceTextureBudget(), SurfaceTextureBudgetError),
            ((mark,), SurfaceTextureBudget(max_input_vertices=3), SurfaceTextureBudgetError),
            ((mark, replace(mark, mark_id="other")), SurfaceTextureBudget(max_marks=1), SurfaceTextureBudgetError),
        ):
            with self.subTest(marks=marks), self.assertRaises(expected):
                prepare_surface_texture(tube, camera, marks, budget=budget)

    @unittest.skipIf(HAS_SHAPELY, "only exercises explicit optional backend refusal")
    def test_missing_geometry_backend_refuses_lazily(self):
        # Import and all immutable input schemas above remain usable in Office.
        with self.assertRaisesRegex(SurfaceTextureError, "Shapely|geometry backend"):
            prepare_surface_texture(ObliqueTube(8, 1, 1),
                Camera(azimuth=20, elevation=0, scale=60), (rectangle(),))


@unittest.skipUnless(HAS_SHAPELY, "optional Shapely/GEOS area backend")
class SurfaceTextureGeometryTests(unittest.TestCase):
    def setUp(self):
        self.tube = ObliqueTube(8, 1.1, .72, center=(.15, .1, -.2))
        self.camera = Camera(azimuth=35, elevation=24, origin=(600, 320), scale=58)

    def prepare(self, marks=None, **kwargs):
        return prepare_surface_texture(self.tube, self.camera,
            (rectangle(),) if marks is None else marks, **kwargs)

    def test_shared_chart_normals_jacobian_and_mirrored_pose(self):
        for tube, camera in ((self.tube, self.camera),
                (replace(self.tube, radius_start=.72, radius_end=1.1), replace(self.camera, azimuth=-35))):
            plan = prepare_surface_texture(tube, camera, (rectangle(v0=.18, v1=.32),))
            mapping = SurfaceMap(tube, camera)
            group = emit_surface_texture(Canvas(), "Independent chart", plan)
            self.assertEqual(plan.body.tube, plan.tube)
            self.assertEqual(plan.body.camera, plan.camera)
            for u, v in ((.15, .21), (.5, .25), (.85, .29)):
                sample = mapping.evaluate(u, v)
                normal, facing, du, dv, determinant = analytic_differential(tube, camera, u, v)
                self.assertLess(math.dist(sample.world, analytic_point(tube, u, v)), 1e-12)
                self.assertLess(math.dist(sample.projected, analytic_projection(camera, sample.world)), 1e-10)
                self.assertLess(math.dist(sample.normal, normal), 1e-12)
                self.assertLess(math.dist(sample.projected_du, du), 1e-10)
                self.assertLess(math.dist(sample.projected_dv, dv), 1e-10)
                expected_density = camera.scale ** 2 * 2 * math.pi * tube.length * (
                    tube.radius_start + (tube.radius_end - tube.radius_start) * u) * math.sqrt(1 + tube.slope ** 2) * facing
                self.assertAlmostEqual(determinant, expected_density, delta=1e-8)
            for piece, shape in zip(plan.pieces, list(group.shapes)[1:]):
                assert_serialized_piece(self, plan, piece, shape)

    def test_finite_uv_width_narrows_instead_of_fixed_page_width(self):
        tube = ObliqueTube(8, 1, 1)
        camera = Camera(azimuth=12, elevation=0, origin=(600, 320), scale=80)
        marks = (rectangle("central", v0=.23, v1=.27),
                 rectangle("flank", v0=.39, v1=.43))
        plan = prepare_surface_texture(tube, camera, marks)
        group = emit_surface_texture(Canvas(), "Finite UV width", plan)
        heights = []
        for piece, shape in zip(plan.pieces, list(group.shapes)[1:]):
            assert_serialized_piece(self, plan, piece, shape)
            bounds = native_geometry(shape).bounds
            heights.append(bounds[3] - bounds[1])
        self.assertEqual(len(heights), 2)
        # At elevation zero page y=-r*cos(theta), independently of axial u.
        self.assertAlmostEqual(heights[1] / heights[0], math.sin(2 * math.pi * .41), delta=.0002)
        self.assertLess(heights[1], .6 * heights[0])

    def test_periodic_seam_keeps_continuous_region_and_true_hole(self):
        camera = Camera(azimuth=45, elevation=85, origin=(600, 320), scale=65)
        tube = ObliqueTube(8, 1, .9)
        mark = UVMark("seam-window", "concept:periodic-window",
            ((.2, .90), (.8, .90), (.8, 1.10), (.2, 1.10)),
            (((.4, .97), (.4, 1.03), (.6, 1.03), (.6, .97)),))
        plan = prepare_surface_texture(tube, camera, (mark,))
        self.assertEqual(len(plan.pieces), 1)
        self.assertEqual(plan.pieces[0].turn_shift, -1)
        self.assertEqual(plan.pieces[0].hole_count, 1)
        group = emit_surface_texture(Canvas(), "Periodic through window", plan)
        assert_independent_clip_image(self, plan, group)
        shape = list(group.shapes)[1]
        assert_serialized_piece(self, plan, plan.pieces[0], shape, samples=64)
        from shapely.geometry import Point
        hole_point = analytic_projection(camera, analytic_point(tube, .5, 0.))
        self.assertFalse(native_geometry(shape).covers(Point(hole_point)))
        self.assertEqual(dict(plan.costs)["holes"], 1)

    def test_independent_source_clipping_covers_axial_and_facing_boundaries(self):
        mark = UVMark("axial-cut", "concept:finite-domain",
            ((-.15, .20), (1.15, .20), (1.15, .25), (-.15, .25)),
            (((.4, .215), (.4, .235), (.6, .235), (.6, .215)),))
        edge = rectangle("facing-cut", u0=.3, u1=.6, v0=.40, v1=.55)
        plan = self.prepare((mark, edge))
        group = emit_surface_texture(Canvas(), "Independent domain crop", plan)
        assert_independent_clip_image(self, plan, group)
        for piece, shape in zip(plan.pieces, list(group.shapes)[1:]):
            assert_serialized_piece(self, plan, piece, shape)

    def test_end_cap_chord_overpaint_rejects_and_refined_native_stays_outside(self):
        from shapely.geometry import Polygon
        tube = ObliqueTube(1, 1, 1)
        loose = SurfaceTextureOptions(tolerance_px=.25, axial_inset=.001)
        for azimuth, u0, u1, near in ((45, .6, 1.1, 1), (-45, -.1, .4, 0)):
            camera = Camera(azimuth=azimuth, elevation=0, origin=(300, 300), scale=60)
            mark = rectangle("end-probe", u0=u0, u1=u1, v0=.18, v1=.32)
            # The source UV curve is outside the cap, but its coarse native
            # chord can cut across the cap. Both camera directions must refuse
            # this admitted-source / inadmissible-output counterexample.
            with self.subTest(azimuth=azimuth, mode="coarse"), self.assertRaises(SurfaceTextureError):
                prepare_surface_texture(tube, camera, (mark,), options=loose)
            # The material's native cap outline also occupies half its stroke
            # width. Increase the explicit inset as well as refining chords.
            fine = replace(loose, tolerance_px=.01, axial_inset=.01)
            plan = prepare_surface_texture(tube, camera, (mark,), options=fine)
            group = emit_surface_texture(Canvas(), "Refined cap exclusion", plan)
            assert_independent_clip_image(self, plan, group)
            cap = Polygon([analytic_projection(camera, analytic_point(tube, near, i / 16384))
                           for i in range(16384)])
            for piece, shape in zip(plan.pieces, list(group.shapes)[1:]):
                assert_serialized_piece(self, plan, piece, shape, samples=64)
                actual = native_geometry(shape)
                self.assertLess(actual.intersection(cap).area, 1e-10)
                self.assertGreater(actual.distance(cap), .01)
                ideal = dense_analytic_image(tube, camera, polygon_geometry(piece.uv_polygons), steps=1024)
                self.assertLess(ideal.intersection(cap).area, 1e-10)
                self.assertGreater(ideal.distance(cap), .03)

    def test_baseline_width_metadata_matches_actual_spine_or_marker(self):
        sys.path.insert(0, str(ROOT / "examples"))
        from build_surface_texture_benchmark import render_case
        from surface_texture_cases import cases
        for family, nominal in (("brushed-electrode", 3), ("functional-fiber", 8)):
            case = next(c for c in cases() if c["family"] == family)
            for scale in (1., .5):
                canvas, _plan = render_case(case, scale, "FFFFFF", "A")
                group = next(s for s in canvas.slide.shapes if s.name == "Specimen")
                marks = [s for s in group.shapes if s.name.startswith("Specimen / fixed-page-mark:")]
                self.assertTrue(marks)
                for shape in marks:
                    metadata = json.loads(next(n.text for n in shape._element.iter() if n.tag == META))
                    self.assertEqual(metadata["page_width_px"], nominal * scale)
                    if family == "functional-fiber":
                        extent = shape._element.find(PNS + "spPr/" + NS + "xfrm/" + NS + "ext")
                        actual = int(extent.get("cx")) / 10160
                    else:
                        line = shape._element.find(PNS + "spPr/" + NS + "ln")
                        actual = int(line.get("w")) / 10160
                    self.assertAlmostEqual(actual, metadata["page_width_px"], delta=.0001)

    def test_source_formula_dense_error_and_scale_adaptation(self):
        mark = UVMark("slant", "concept:slanted-band",
            ((.15, .18), (.75, .22), (.85, .30), (.25, .27)))
        point_counts = []
        for scale in (28, 140):
            plan = prepare_surface_texture(self.tube, replace(self.camera, scale=scale), (mark,))
            group = emit_surface_texture(Canvas(), "Adaptive slanted area", plan)
            for piece, shape in zip(plan.pieces, list(group.shapes)[1:]):
                assert_serialized_piece(self, plan, piece, shape, samples=64)
            point_counts.append(dict(plan.costs)["sampled_points"])
        self.assertGreater(point_counts[1], point_counts[0])

    def test_guard_domain_exact_density_integral_and_backface_absence(self):
        front = rectangle(v0=.12, v1=.38, u0=.35, u1=.65)
        back = rectangle("back", v0=.70, v1=.75)
        plan = self.prepare((front, back))
        self.assertEqual(plan.clipped_marks, ("back",))
        u0, u1, v0, v1 = plan.uv_domain
        for v in (v0, v1):
            self.assertAlmostEqual(analytic_differential(self.tube, self.camera, .5, v)[1],
                                   plan.options.min_facing, delta=1e-12)
        # Independent composite midpoint quadrature of |det d(screen)/d(u,v)|.
        total = 0.
        n = 160
        for i in range(n):
            u = u0 + (i + .5) * (u1 - u0) / n
            for j in range(n):
                v = v0 + (j + .5) * (v1 - v0) / n
                total += analytic_differential(self.tube, self.camera, u, v)[4]
        numeric = total * (u1 - u0) * (v1 - v0) / (n * n)
        exact = dict(plan.evidence)["guarded_screen_area_px2"]
        self.assertAlmostEqual(numeric / exact, 1., delta=2e-5)
        expected = sum(p.native_screen_area for p in plan.pieces) / exact
        self.assertEqual(expected, dict(plan.evidence)["native_pigment_coverage"])

    def test_invalid_topology_overlap_and_unresolvable_native_features_refuse(self):
        invalid_marks = (
            (UVMark("bow", "concept:bow", ((.2, .2), (.8, .3), (.2, .3), (.8, .2))),),
            (UVMark("outside-hole", "concept:bad-hole", rectangle().outer,
                (((.4, .4), (.6, .4), (.6, .45), (.4, .45)),)),),
            (rectangle(), rectangle("overlap")),
        )
        for marks in invalid_marks:
            with self.subTest(marks=marks), self.assertRaises(ValueError):
                self.prepare(marks)
        for options in (SurfaceTextureOptions(min_feature_px=10),
                        SurfaceTextureOptions(quantization_px=.00001),
                        SurfaceTextureOptions(max_coverage=.001)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.prepare(options=options)
        with self.assertRaisesRegex(SurfaceTextureError, "front chart"):
            prepare_surface_texture(self.tube, Camera(azimuth=89, elevation=0, scale=60), (rectangle(),))
        with self.assertRaises(ValueError):
            prepare_surface_texture(self.tube, replace(self.camera, projection="perspective"), (rectangle(),))

    def test_hard_resource_limits_and_deterministic_exact_caps(self):
        plan = self.prepare()
        self.assertEqual(plan, self.prepare())
        costs = dict(plan.costs)
        exact = SurfaceTextureBudget(max_marks=1, max_input_vertices=4,
            max_pieces=costs["texture_pieces"], max_points=costs["sampled_points"],
            max_commands=costs["path_commands"], max_subdivisions=max(1, costs["subdivisions"]),
            max_shapes=costs["shapes"], max_stops=max(1, costs["gradient_stops"]))
        exact_plan = self.prepare(budget=exact)
        self.assertEqual(exact_plan.pieces, plan.pieces)
        self.assertEqual(exact_plan.costs, plan.costs)
        for key, amount in (("max_points", costs["sampled_points"] - 1),
                            ("max_commands", costs["path_commands"] - 1),
                            ("max_shapes", costs["shapes"] - 1),
                            ("max_stops", costs["gradient_stops"] - 1),
                            ("max_subdivisions", 1), ("max_depth", 1)):
            if amount < 1:
                continue
            with self.subTest(budget=key), self.assertRaises(ValueError):
                self.prepare(budget=replace(exact, **{key: amount}))

    def test_final_xml_costs_metadata_roundtrip_and_no_images(self):
        from pptx import Presentation
        from audit_pptx import audit
        plan = self.prepare()
        canvas = Canvas()
        group = emit_surface_texture(canvas, "Native mapped pigment", plan)
        nodes = list(group._element.iter())
        self.assertEqual(sum(n.tag in (PNS + "sp", PNS + "grpSp") for n in nodes), dict(plan.costs)["shapes"])
        self.assertEqual(sum(len(n) for n in nodes if n.tag == NS + "path"), dict(plan.costs)["path_commands"])
        self.assertEqual(sum(n.tag == NS + "gs" for n in nodes), dict(plan.costs)["gradient_stops"])
        self.assertFalse(any(n.tag in (PNS + "pic", NS + "blip", NS + "blipFill") for n in nodes))
        for piece, shape in zip(plan.pieces, list(group.shapes)[1:]):
            assert_serialized_piece(self, plan, piece, shape)
            metadata = json.loads(next(n.text for n in shape._element.iter() if n.tag == META))
            self.assertEqual(metadata["source_id"], piece.source_id)
            self.assertEqual(metadata["mark_id"], piece.mark_id)
            self.assertEqual(metadata["edit_cost_shapes"], 1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "native.pptx"
            canvas.save(path)
            reopened = Presentation(path)
            second_group = reopened.slides[0].shapes[0]
            for piece, shape in zip(plan.pieces, list(second_group.shapes)[1:]):
                assert_serialized_piece(self, plan, piece, shape)
            report = audit(path, require_native=True)
            self.assertEqual((report["errors"], report["warnings"], report["media_files"]), ([], [], []))

    def test_independent_serialized_oracle_catches_native_vertex_tampering(self):
        plan = self.prepare()
        group = emit_surface_texture(Canvas(), "Serialized negative probe", plan)
        shape = list(group.shapes)[1]
        assert_serialized_piece(self, plan, plan.pieces[0], shape)
        point = shape._element.find(".//" + NS + "custGeom/" + NS + "pathLst/"
                                    + NS + "path/" + NS + "moveTo/" + NS + "pt")
        point.set("x", str(int(point.get("x")) + 4000))
        with self.assertRaises(AssertionError):
            assert_serialized_piece(self, plan, plan.pieces[0], shape)

    def test_replay_refuses_tampering_and_failure_preserves_prior_xml(self):
        plan = self.prepare()
        piece = plan.pieces[0]
        variants = (
            replace(plan, source_digest="0" * 64),
            replace(plan, pieces=(replace(piece, source_id="forged:source"),)),
            replace(plan, pieces=(replace(piece, geometric_error_bound_px=0),)),
            replace(plan, costs=tuple((k, v + 1 if k == "shapes" else v) for k, v in plan.costs)),
            replace(plan, uv_domain=(0., 1., 0., 1.)),
        )
        canvas = Canvas()
        prior = canvas.rect("User-owned prior", 1, 2, 3, 4, "123456")
        before = canvas.slide._element.xml
        for changed in variants:
            with self.subTest(changed=changed), self.assertRaises(SurfaceTextureError):
                emit_surface_texture(canvas, "Tampered output", changed)
            self.assertEqual(canvas.slide._element.xml, before)
            self.assertIs(canvas.slide.shapes[0]._element, prior._element)
        real_path = canvas.path
        count = 0
        def fail_mid_emit(*args, **kwargs):
            nonlocal count
            count += 1
            if count == 3:
                raise RuntimeError("injected native write failure")
            return real_path(*args, **kwargs)
        with patch.object(canvas, "path", side_effect=fail_mid_emit):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                emit_surface_texture(canvas, "Atomic output", plan)
        self.assertEqual(canvas.slide._element.xml, before)
        self.assertIs(canvas.slide.shapes[0]._element, prior._element)
        self.assertEqual(plan.record()["powerpoint"], "not run")

    def test_existing_xml_topology_and_nested_handles_survive_emit_mutations(self):
        from lxml import etree
        plan = self.prepare()
        for mode in ("raise", "return"):
            with self.subTest(mode=mode):
                canvas = Canvas()
                prior = canvas.rect("User rectangle", 10, 15, 60, 35, "123456")
                first = canvas.rect("Nested first", 90, 10, 25, 20, "654321")
                second = canvas.rect("Nested second", 120, 10, 25, 20, "ABCDEF")
                nested = canvas.group("User inner group", (first, second))
                third = canvas.rect("Outer sibling", 160, 10, 25, 20, "ABC123")
                outer = canvas.group("User outer group", (nested, third))
                text = canvas.text("User text", "Original text", 10, 80, 200, 30)
                text_leaf = text._element.find(".//" + NS + "t")
                old = tuple(canvas.slide._element.iter())
                topology = tuple((node, tuple(node)) for node in old)
                before = etree.tostring(canvas.slide._element)
                real_path = canvas.path
                calls = 0
                def mutate_prior(*args, **kwargs):
                    nonlocal calls
                    result = real_path(*args, **kwargs)
                    calls += 1
                    if calls == 1:
                        prior.name = "Changed existing rectangle"
                        first.name = "Changed retained nested leaf"
                        first._element.spPr.set("unexpected", "changed")
                        first._element.append(etree.Element("injected-child"))
                        text_leaf.text = "Unexpected replacement"
                        text_leaf.tail = "Unexpected tail"
                        nested._element.remove(second._element)
                        outer._element.append(first._element)
                        canvas.slide.shapes._spTree.remove(prior._element)
                        canvas.slide.shapes._spTree.insert(2, outer._element)
                        if mode == "raise":
                            raise RuntimeError("injected prior content change")
                    return result
                expected_error = RuntimeError if mode == "raise" else SurfaceTextureError
                with patch.object(canvas, "path", side_effect=mutate_prior):
                    with self.assertRaises(expected_error):
                        emit_surface_texture(canvas, "Protected output", plan)
                self.assertEqual(etree.tostring(canvas.slide._element), before)
                self.assertEqual(tuple(canvas.slide._element.iter()), old)
                for node, children in topology:
                    self.assertEqual(tuple(node), children)
                self.assertEqual(prior.name, "User rectangle")
                self.assertEqual(first.name, "Nested first")
                self.assertIs(first._element.getparent(), nested._element)
                self.assertIs(second._element.getparent(), nested._element)
                self.assertIs(nested._element.getparent(), outer._element)
                self.assertIs(text._element.find(".//" + NS + "t"), text_leaf)
                self.assertEqual(text.text, "Original text")
                # Retained Python leaf handles must still edit the restored
                # actual slide, rather than stale copies of replaced nodes.
                first.name = "Edited through retained handle"
                self.assertEqual(outer.shapes[0].shapes[0].name, first.name)

    def test_successful_emit_preserves_prior_nodes_and_only_appends_its_root(self):
        from lxml import etree
        canvas = Canvas()
        first = canvas.rect("User-owned", 1, 2, 30, 40, "123456")
        group = canvas.group("User group", (first,))
        nodes = tuple(group._element.iter())
        before = etree.tostring(group._element)
        original_order = tuple(canvas.slide.shapes._spTree)
        output = emit_surface_texture(canvas, "Appended output", self.prepare())
        self.assertEqual(tuple(canvas.slide.shapes._spTree), original_order + (output._element,))
        self.assertEqual(tuple(group._element.iter()), nodes)
        self.assertEqual(etree.tostring(group._element), before)
        self.assertIs(first._element.getparent(), group._element)


if __name__ == "__main__":
    unittest.main()
