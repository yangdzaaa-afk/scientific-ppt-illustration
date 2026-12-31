# SPDX-License-Identifier: MIT
"""Focused contracts for fitted cubic shafts and native arrow footprints."""
import importlib.util
import math
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from curve_arrows import ArrowPort, CurveArrowSpec, emit_curve_arrow, prepare_curve_arrow
from planar_geometry import PolygonRegion
from route_paths import NamedObstacle, RouteResult, route_connector

HAS_SHAPELY = importlib.util.find_spec("shapely") is not None


def route(points, *, terminal=None, exempt=None, route_id="route"):
    length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
    return RouteResult(route_id, "source", "target", tuple(points), length, max(0, len(points) - 2),
                       50.0, 8, 0, 0, 0.0, (), terminal, exempt, "placed")


def direction(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = math.hypot(dx, dy)
    return dx / size, dy / size


def fit(points, *, terminal=None, exempt=None, obstacles=(), clearance=2, width=1.5,
        head_length=8, smoothing=2.5, tolerance=.02, route_id="route", **kwargs):
    result = route(points, terminal=terminal, exempt=exempt, route_id=route_id)
    tip = terminal[1] if terminal is not None else points[-1]
    src = ArrowPort(points[0], direction(points[0], points[1]))
    target = ArrowPort(tip, direction(terminal[0], terminal[1]) if terminal else direction(points[-2], points[-1]),
                       exempt)
    spec = CurveArrowSpec(result, src, target, tuple(obstacles), width=width, head_length=head_length,
                          head_width=7, clearance=clearance, smoothing=smoothing,
                          curve_tolerance=tolerance, **kwargs)
    return spec, prepare_curve_arrow(spec)


class ImportAndRefusalTests(unittest.TestCase):
    def test_module_imports_without_shapely_and_rejects_unplaced_routes_lazily(self):
        bad = RouteResult("r", "A", "B", (), 0, 0, None, 0, 0, 0, 0,
                          (), None, None, "unplaced", reason="no_path")
        spec = CurveArrowSpec(bad, ArrowPort((0,0),(1,0)), ArrowPort((10,0),(1,0)))
        with self.assertRaisesRegex(ValueError, "placed RouteResult"):
            prepare_curve_arrow(spec)


@unittest.skipUnless(HAS_SHAPELY, "optional Shapely geometry runtime is unavailable")
class CurveArrowTests(unittest.TestCase):
    def test_undirected_uses_full_checked_shaft_even_near_second_port(self):
        points=((10, 20), (50, 40), (101, 40))
        _, link=fit(points, directed=False)
        self.assertEqual(link.shaft[-1].p3,points[-1])
        self.assertEqual(link.head_polygon,())
        self.assertEqual(dict(link.costs)["native_shapes"],1)
        with self.assertRaisesRegex(ValueError,"collides with route"):
            fit(points, directed=False, forbidden_routes=(("cross", ((99, 35), (99, 45)), 1.),))
        with self.assertRaisesRegex(ValueError,"terminal exemption"):
            fit(points, directed=False, terminal=((101,40),(110,40)), exempt="terminal")
        with self.assertRaisesRegex(ValueError,"boolean"):
            fit(points, directed="false")

    def test_piecewise_cubics_are_c1_and_point_into_the_declared_target(self):
        _, prepared = fit(((10, 100), (50, 80), (85, 80), (125, 100)), head_length=9)
        self.assertGreaterEqual(len(prepared.shaft), 2)
        first = prepared.shaft[0]
        self.assertAlmostEqual(math.atan2(first.p1[1]-first.p0[1], first.p1[0]-first.p0[0]),
                               math.atan2(-20, 40), places=6)
        for left, right in zip(prepared.shaft, prepared.shaft[1:]):
            self.assertEqual(left.p3, right.p0)
            incoming = (left.p3[0]-left.p2[0], left.p3[1]-left.p2[1])
            outgoing = (right.p1[0]-right.p0[0], right.p1[1]-right.p0[1])
            self.assertAlmostEqual(incoming[0], outgoing[0], places=6)
            self.assertAlmostEqual(incoming[1], outgoing[1], places=6)
            self.assertGreater(incoming[0] * outgoing[0] + incoming[1] * outgoing[1], 0)
        pointing = direction(prepared.head_base, prepared.head_tip)
        expected = direction((85, 80), (125, 100))
        self.assertGreater(pointing[0] * expected[0] + pointing[1] * expected[1], .99)
        self.assertEqual(prepared.head_tip, (125, 100))

    def test_dense_independent_curve_and_ink_oracle_preserves_clearance(self):
        from shapely.geometry import LineString, Polygon
        obstacle = NamedObstacle("under-layer", PolygonRegion(((45, 0), (85, 0), (85, 65), (45, 65))))
        _, prepared = fit(((10, 90), (35, 100), (55, 100), (85, 90)),
                          terminal=((85, 90), (95, 90)), exempt="target-node",
                          obstacles=(obstacle, NamedObstacle("target-node",
                              PolygonRegion(((94, 84), (110, 84), (110, 96), (94, 96))))),
                          clearance=3, width=1.2, head_length=7, smoothing=1.5)
        # Independent Bernstein evaluation, deliberately separate from the
        # production flattening routine and its Shapely geometry.
        dense = []
        for segment in prepared.shaft:
            for index in range(2001):
                t = index / 2000
                u = 1 - t
                dense.append(tuple(u**3 * segment.p0[axis] + 3*u*u*t * segment.p1[axis] +
                                   3*u*t*t * segment.p2[axis] + t**3 * segment.p3[axis]
                                   for axis in (0, 1)))
        centerline = LineString(dense)
        stroke_footprint = centerline.buffer(prepared.width / 2, cap_style="round", join_style="round")
        blocker = obstacle.region.to_geometry()
        self.assertFalse(stroke_footprint.intersects(blocker))
        self.assertGreaterEqual(stroke_footprint.distance(blocker), prepared.clearance - .03)
        target = PolygonRegion(((94, 84), (110, 84), (110, 96), (94, 96))).to_geometry()
        head = Polygon(prepared.head_polygon)
        self.assertTrue(target.covers(__import__("shapely.geometry", fromlist=["Point"]).Point(prepared.head_tip)))
        self.assertTrue(head.intersects(target))
        self.assertLessEqual(prepared.curve_error_bound, .02)

    def test_smoothed_curve_rejects_clearance_lost_at_a_corner(self):
        obstacle = NamedObstacle("wall", PolygonRegion(((45, 0), (55, 0), (55, 30), (45, 30))))
        args = dict(points=((0, 20), (40, 20), (40, 35), (60, 35), (60, 20), (100, 20)),
                    obstacles=(obstacle,), clearance=3.5, width=1.0, smoothing=8.0, tolerance=.01,
                    head_length=6)
        with self.assertRaisesRegex(ValueError, "violates clearance"):
            fit(**args)

    def test_smoothed_footprint_must_clear_existing_route(self):
        points = ((10,50),(50,30),(90,50))
        source = replace(route(points), route_id="new-link")
        spec = CurveArrowSpec(source, ArrowPort(points[0],(40,-20)),
            ArrowPort(points[-1],(40,20)), clearance=2, smoothing=3, head_length=7,
            forbidden_routes=(("existing-link",((40,34),(60,34)),1),))
        with self.assertRaisesRegex(ValueError, "collides with route existing-link"):
            prepare_curve_arrow(spec)

    def test_accepts_an_existing_visibility_router_result(self):
        source, *_ = route_connector(((10,50),),((90,50),),obstacles=(),clearance=1)
        source = replace(source,route_id="routed",source_id="A",target_id="B")
        prepared = prepare_curve_arrow(CurveArrowSpec(source,ArrowPort((10,50),(1,0)),
            ArrowPort((90,50),(1,0)),clearance=1,smoothing=2,head_length=8))
        self.assertEqual(prepared.route_id,"routed")
        self.assertEqual(prepared.head_tip,(90,50))

    def test_endpoint_mismatch_and_explicit_budget_exhaustion_refuse(self):
        spec, _ = fit(((0, 0), (50, 0), (100, 0)))
        bad = replace(spec, source_port=ArrowPort((0, 0), (0, 1)))
        with self.assertRaisesRegex(ValueError, "source port tangent"):
            prepare_curve_arrow(bad)
        with self.assertRaisesRegex(ValueError, "sample budget"):
            prepare_curve_arrow(replace(spec, max_samples=2))
        with self.assertRaisesRegex(ValueError, "evaluation budget"):
            prepare_curve_arrow(replace(spec, max_evaluations=32))

    def test_trimmed_terminal_cubic_tangent_obeys_declared_angle_tolerance(self):
        with self.assertRaisesRegex(ValueError, "trimmed shaft terminal tangent"):
            fit(((10, 100), (60, 100), (70, 120)), smoothing=8, head_length=8)

    def test_emitter_uses_cubic_shaft_and_rolls_back_second_shape_failure(self):
        from pptx_primitives import Canvas
        spec, prepared = fit(((10, 50), (40, 35), (70, 35), (100, 50)))
        canvas = Canvas(140, 100)
        existing = canvas.rect("preserved", 5, 5, 10, 10, "FFFFFF")
        before = tuple(canvas.slide.shapes._spTree)
        original = canvas.path
        calls = 0

        def count_paths(*args, **kwargs):
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        forged = replace(prepared, head_polygon=((85.0, 90.0), (55.0, 30.0), (60.0, 30.0)))
        canvas.path = count_paths
        with self.assertRaisesRegex(ValueError, "does not match deterministic"):
            emit_curve_arrow(canvas, forged, name="forged-arrow")
        self.assertEqual(calls, 0)
        self.assertEqual(tuple(canvas.slide.shapes._spTree), before)
        calls = 0

        def fail_on_head(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("injected arrowhead emission failure")
            return original(*args, **kwargs)

        canvas.path = fail_on_head
        with self.assertRaisesRegex(RuntimeError, "injected"):
            emit_curve_arrow(canvas, prepared, name="network-link")
        self.assertEqual(tuple(canvas.slide.shapes._spTree), before)
        self.assertIs(canvas.slide.shapes[-1]._element, existing._element)
        canvas.path = original
        shaft, head = emit_curve_arrow(canvas, prepared, name="network-link")
        tags = {node.tag.rsplit("}", 1)[-1] for node in shaft._element.xpath(".//a:cubicBezTo")}
        self.assertIn("cubicBezTo", tags)
        self.assertGreaterEqual(len(head._element.xpath(".//a:lnTo")), 3)
        self.assertEqual(len(canvas.slide.shapes), 3)


if __name__ == "__main__":
    unittest.main()
