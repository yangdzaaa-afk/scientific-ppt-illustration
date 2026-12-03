# SPDX-License-Identifier: MIT
"""Analytic extrema, independent Bernstein error probes and refusal boundaries."""
from decimal import Decimal, localcontext
from math import comb, hypot, inf, nan, sqrt
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from path_geometry import (PathBudgetError, PathGeometryError, PathPrecisionError,
                           flatten_path, path_bounds)
from pptx_primitives import transform_path
from svg_paths import parse_svg_path


def bernstein(controls, t):
    n = len(controls) - 1
    return tuple(sum(comb(n, i) * (1-t)**(n-i) * t**i * p[axis]
                     for i, p in enumerate(controls)) for axis in (0, 1))


class PathGeometryTests(unittest.TestCase):
    def check_curve_error(self, commands, tolerance):
        result = flatten_path(commands, tolerance=tolerance)
        controls = {}
        current = start = None
        for i, row in enumerate(commands):
            points = tuple(zip(row[1::2], row[2::2]))
            if row[0] == 'M':
                current = start = points[0]
            elif row[0] == 'Z':
                controls[i] = (current, start)
                current = start
            else:
                controls[i] = (current, *points)
                current = points[-1]
        for subpath in result.subpaths:
            self.assertEqual(len(subpath.edges), len(subpath.points)-1)
            for a, b, edge in zip(subpath.points, subpath.points[1:], subpath.edges):
                self.assertLessEqual(edge.error_bound, tolerance)
                for step in range(41):
                    s = step / 40
                    actual = bernstein(controls[edge.command_index], edge.t0 + s*(edge.t1-edge.t0))
                    chord = tuple((1-s)*x + s*y for x, y in zip(a, b))
                    error = hypot(*(x-y for x, y in zip(actual, chord)))
                    self.assertLessEqual(error, edge.error_bound + 1e-10)
        return result

    def test_quadratic_extrema_and_control_hull_difference(self):
        self.assertEqual(path_bounds([('M', 0, 0), ('Q', 2, 4, 4, 0)]), (0, 0, 4, 2))
        self.assertEqual(path_bounds([('M', 0, 0), ('Q', 4, 2, 0, 4)]), (0, 0, 2, 4))

    def test_cubic_two_extrema_and_closed_endpoints(self):
        bounds = path_bounds([('M', 0, 0), ('C', 1, 6, -1, 6, 0, 0)])
        self.assertAlmostEqual(bounds[0], -sqrt(3)/6)
        self.assertAlmostEqual(bounds[2], sqrt(3)/6)
        self.assertAlmostEqual(bounds[3], 4.5)
        self.assertEqual(bounds[1], 0)

    def test_cubic_derivative_linear_constant_and_double_root(self):
        self.assertEqual(path_bounds([('M', 0, 0), ('C', 1, 2, 2, 2, 3, 0)]), (0, 0, 3, 1.5))
        self.assertEqual(path_bounds([('M', 0, 0), ('C', 1, 0, 2, 0, 3, 0)]), (0, 0, 3, 0))
        self.assertEqual(path_bounds([('M', -1, 0), ('C', 1, 0, -1, 0, 1, 0)]), (-1, 0, 1, 0))

    def test_bounds_degenerate_empty_move_anchors_and_close_continuation(self):
        self.assertIsNone(path_bounds([]))
        commands = parse_svg_path('M10 20L30 40ZM100 200L101 201ZL90 190M-2 -3')
        self.assertEqual(path_bounds(commands), (-2, -3, 101, 201))
        self.assertEqual(path_bounds([('M', 2, 3), ('Q', 2, 3, 2, 3)]), (2, 3, 2, 3))

    def test_extrema_near_endpoint_and_large_translation(self):
        commands = [('M', 0, 0), ('Q', 1e-8, 1, -1, 0)]
        self.assertGreater(path_bounds(commands)[2], 0)
        commands = [('M', 1e12, 1e12), ('Q', 1e12+2, 1e12+4, 1e12+4, 1e12)]
        self.assertEqual(path_bounds(commands), (1e12, 1e12, 1e12+4, 1e12+2))

    def test_bounds_large_dynamic_range_are_direction_invariant(self):
        # A forward derivative root may round to t=1, or its discriminant
        # may cancel. The reversed parameter u=1-t remains well resolved.
        for op in ('Q', 'C'):
            for a, b in ((1e30, 1e14), (1e100, 1e60), (1e300, 1e140)):
                with self.subTest(op=op, a=a, b=b), localcontext() as context:
                    context.prec = 110
                    da, db = Decimal(a), Decimal(b)
                    if op == 'Q':
                        xs = (-a, b, 0.0)
                        peak = float(db*db/(da+2*db))
                    else:
                        xs = (-a, 0.0, b, 0.0)
                        u = db/(2*db+(db*db+da*db).sqrt())
                        peak = float(3*db*u*(1-u)**2-da*u**3)
                    points = tuple((x, -x) for x in xs)
                    forward = [('M', *points[0]), (op, *(v for p in points[1:] for v in p))]
                    reverse_points = points[::-1]
                    reverse = [('M', *reverse_points[0]),
                               (op, *(v for p in reverse_points[1:] for v in p))]
                    bounds = path_bounds(forward)
                    self.assertEqual(bounds, path_bounds(reverse))
                    self.assertGreater(bounds[2], 0)
                    self.assertAlmostEqual(bounds[2]/peak, 1.0, delta=5e-15)
                    self.assertAlmostEqual(bounds[1]/-peak, 1.0, delta=5e-15)

    def test_bounds_contain_independent_samples(self):
        rng = random.Random(391)
        for degree in (2, 3):
            for _ in range(40):
                points = tuple((rng.uniform(-1e5, 1e5), rng.uniform(-1e5, 1e5)) for _ in range(degree+1))
                commands = [('M', *points[0]), ('Q' if degree == 2 else 'C', *(v for p in points[1:] for v in p))]
                box = path_bounds(commands)
                for step in range(201):
                    x, y = bernstein(points, step/200)
                    self.assertTrue(box[0]-1e-9 <= x <= box[2]+1e-9)
                    self.assertTrue(box[1]-1e-9 <= y <= box[3]+1e-9)

    def test_collinear_reversal_and_zero_midpoint_s_curve_are_not_dropped(self):
        for row in (('C', 100, 0, -100, 0, 0, 0), ('C', 100, 200, -100, -200, 0, 0)):
            result = self.check_curve_error([('M', 0, 0), row], .1)
            self.assertGreater(result.point_count, 10)
            self.assertGreater(max(p[0] for p in result.subpaths[0].points), 28)
            self.assertLess(min(p[0] for p in result.subpaths[0].points), -28)

    def test_controls_inside_chord_still_preserve_parameter_traversal(self):
        result = self.check_curve_error([('M', 0, 0), ('C', 1, 0, 0, 0, 1, 0)], .001)
        self.assertGreater(result.point_count, 2)

    def test_coincident_endpoints_loop_cusp_and_zero_length(self):
        for row in (('C', 100, 100, -100, 100, 0, 0),
                    ('C', 100, 100, 0, 0, 100, 100), ('Q', 100, 0, 0, 0)):
            self.check_curve_error([('M', 0, 0), row], .05)
        result = flatten_path([('M', 0, 0), ('L', 0, 0), ('Q', 0, 0, 0, 0), ('Z',)], tolerance=.1)
        self.assertTrue(result.subpaths[0].closed)
        self.assertEqual(len(result.subpaths[0].points), 3)

    def test_closed_hole_orientation_and_open_subpath_preserved(self):
        commands = parse_svg_path('M0 0H100V100H0ZM25 25V75H75V25ZM110 0Q150 100 200 0')
        result = self.check_curve_error(commands, .25)
        self.assertEqual([s.closed for s in result.subpaths], [True, True, False])
        areas = [sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(s.points, s.points[1:]))/2
                 for s in result.subpaths[:2]]
        self.assertGreater(areas[0]*-areas[1], 0)
        roundtrip = flatten_path(result.to_commands(), tolerance=.25)
        self.assertEqual([s.points for s in result.subpaths], [s.points for s in roundtrip.subpaths])

    def test_close_then_draw_and_repeated_close_and_move_only(self):
        result = flatten_path(parse_svg_path('M5 6L20 30ZZL8 9ZM40 50M60 70'), tolerance=.1)
        self.assertEqual([s.closed for s in result.subpaths], [True, True, True, False, False])
        self.assertEqual(result.subpaths[2].points, ((5, 6), (8, 9), (5, 6)))
        self.assertEqual(result.subpaths[-1].points, ((60, 70),))

    def test_scale_and_transform_before_evaluation(self):
        source = [('M', 0, 0), ('C', 20, 100, 80, -100, 100, 0)]
        counts = []
        for scale in (.001, 1, 1000):
            commands = transform_path(source, origin=(150, 200), scale=(scale, scale), rotation=27)
            counts.append(self.check_curve_error(commands, .02).point_count)
        self.assertLess(counts[0], counts[1])
        self.assertLess(counts[1], counts[2])
        a = flatten_path(source, tolerance=.1)
        b = flatten_path(transform_path(source, scale=(10, 10)), tolerance=1)
        self.assertEqual(a.point_count, b.point_count)

    def test_tighter_tolerance_and_independent_random_curve_error(self):
        rng = random.Random(512)
        for op, count in (('Q', 4), ('C', 6)):
            for _ in range(12):
                commands = [('M', 0, 0), (op, *(rng.uniform(-300, 300) for _ in range(count)))]
                loose = self.check_curve_error(commands, 2)
                fine = self.check_curve_error(commands, .05)
                self.assertGreaterEqual(fine.point_count, loose.point_count)

    def test_edge_provenance_covers_original_curve_parameter_once(self):
        result = flatten_path([('M', 0, 0), ('Q', 50, 80, 100, 0)], tolerance=.1)
        edges = result.subpaths[0].edges
        self.assertEqual((edges[0].t0, edges[-1].t1), (0, 1))
        self.assertTrue(all(a.t1 == b.t0 for a, b in zip(edges, edges[1:])))
        self.assertTrue(all(edge.command_index == 1 for edge in edges))
        self.assertEqual(result.point_count, result.subdivisions+2)
        self.assertEqual(result.max_error_bound, max(edge.error_bound for edge in edges))

    def test_all_budgets_are_hard_global_limits(self):
        curve = [('M', 0, 0), ('Q', 100, 200, 200, 0)]
        for kwargs, message in (({'max_depth': 0}, 'depth'), ({'max_subdivisions': 0}, 'subdivision'),
                                ({'max_points': 2}, 'point'), ({'max_commands': 1}, 'command')):
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(PathBudgetError, message):
                flatten_path(curve, tolerance=.01, **kwargs)
        first = flatten_path(curve, tolerance=1)
        for name, value in (('max_points', first.point_count), ('max_subdivisions', first.subdivisions)):
            with self.assertRaises(PathBudgetError):
                flatten_path(curve+curve, tolerance=1, **{name: value})
        with self.assertRaises(PathBudgetError):
            path_bounds(iter([('M', 0, 0)]*3), max_commands=2)

    def test_budget_boundaries_and_empty_result(self):
        result = flatten_path([], tolerance=1, max_points=1, max_subdivisions=0, max_depth=0)
        self.assertEqual((result.to_commands(), result.point_count, result.depth_reached), ((), 0, 0))
        line = [('M', 0, 0), ('L', 1, 1)]
        self.assertEqual(flatten_path(line, tolerance=1e-200, max_points=2, max_depth=0).point_count, 2)
        curve = [('M', 0, 0), ('Q', 1, 2, 2, 0)]
        result = flatten_path(curve, tolerance=.1)
        exact = flatten_path(curve, tolerance=.1, max_points=result.point_count,
                             max_subdivisions=result.subdivisions, max_depth=result.depth_reached)
        self.assertEqual(result, exact)

    def test_malformed_commands_nonfinite_and_nonreal_rejected(self):
        bad = (None, 'M0 0', [('L', 0, 0)], [('Z',)], [()], [('m', 0, 0)],
               [('M', 0)], [('M', 0, 0, 0)], [('M', '0', 0)], [('M', True, 0)],
               [('M', 0, nan)], [('M', inf, 0)], [('M', 0, 0), ('C', 0, 0)],
               [('M', 0, 0), ('Q', 0, 0, 1, -inf)], [('M', 0, 0), ('A', 1, 2)],
               [(x for x in ('M', 0, 0))], [('M', 10**500, 0)])
        for commands in bad:
            for function in (path_bounds, lambda x: flatten_path(x, tolerance=.1)):
                with self.subTest(commands=commands), self.assertRaises(PathGeometryError):
                    function(commands)

    def test_invalid_options_and_precision_refused(self):
        curve = [('M', 1e12, 1e12), ('C', 1e12+1, 1e12+2, 1e12+3, 1e12+4, 1e12+5, 1e12+6)]
        with self.assertRaises(PathPrecisionError):
            flatten_path(curve, tolerance=1e-9)
        options = ({'tolerance': 0}, {'tolerance': -1}, {'tolerance': nan}, {'tolerance': True},
                   {'max_points': 0}, {'max_points': 200001}, {'max_depth': -1},
                   {'max_depth': 53}, {'max_depth': True}, {'max_subdivisions': -1},
                   {'max_subdivisions': 1.5}, {'max_commands': 0}, {'max_commands': False})
        for kwargs in options:
            with self.subTest(kwargs=kwargs), self.assertRaises(PathGeometryError):
                flatten_path(curve, **({'tolerance': .1} | kwargs))


if __name__ == '__main__':
    unittest.main()
