# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Check rendered boundary geometry, rather than only path command reuse.

Bezier paths are flattened densely in their local coordinate system. These
checks catch inverted regions, loops and detached boundaries before export.
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples'))
import build_glassware as glass


def segments(commands):
    """Return (operation, start, controls, end), including implicit closure."""
    current = start = None
    for command in commands:
        op = command[0]
        points = [tuple(command[i:i + 2]) for i in range(1, len(command), 2)]
        if op == 'M':
            current = start = points[0]
        elif op == 'Z':
            if current != start:
                yield ('L', current, (), start)
            current = start
        else:
            yield (op, current, tuple(points[:-1]), points[-1])
            current = points[-1]


def flattened(commands, steps=100):
    points = []
    for op, start, controls, end in segments(commands):
        if not points:
            points.append(start)
        samples = steps if op in ('C', 'Q') else 1
        for index in range(1, samples + 1):
            t = index / samples
            if op == 'C':
                a, b = controls
                point = tuple((1 - t) ** 3 * start[j]
                              + 3 * (1 - t) ** 2 * t * a[j]
                              + 3 * (1 - t) * t ** 2 * b[j]
                              + t ** 3 * end[j] for j in range(2))
            elif op == 'Q':
                a, = controls
                point = tuple((1 - t) ** 2 * start[j]
                              + 2 * (1 - t) * t * a[j]
                              + t ** 2 * end[j] for j in range(2))
            else:
                point = end
            if math.dist(points[-1], point) > 1e-10:
                points.append(point)
    return points


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def distance_to_segment(point, a, b):
    delta = (b[0] - a[0], b[1] - a[1])
    length_squared = delta[0] ** 2 + delta[1] ** 2
    t = max(0, min(1, ((point[0] - a[0]) * delta[0]
                       + (point[1] - a[1]) * delta[1]) / length_squared))
    return math.dist(point, (a[0] + t * delta[0], a[1] + t * delta[1]))


def contains(polygon, point, tolerance=.005):
    """Boundary-inclusive ray test, allowing only flattening precision error."""
    inside = False
    for a, b in zip(polygon, polygon[1:]):
        if distance_to_segment(point, a, b) <= tolerance:
            return True
        if (a[1] > point[1]) != (b[1] > point[1]):
            x = a[0] + (point[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if x > point[0]:
                inside = not inside
    return inside


def intersections(polygon):
    """Nonadjacent crossings/touches; adjacent shared vertices are expected."""
    result = []
    edges = list(zip(polygon, polygon[1:]))
    for i, (a, b) in enumerate(edges):
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            c, d = edges[j]
            if (max(a[0], b[0]) < min(c[0], d[0]) - 1e-9
                    or max(c[0], d[0]) < min(a[0], b[0]) - 1e-9
                    or max(a[1], b[1]) < min(c[1], d[1]) - 1e-9
                    or max(c[1], d[1]) < min(a[1], b[1]) - 1e-9):
                continue
            ab_c, ab_d = cross(a, b, c), cross(a, b, d)
            cd_a, cd_b = cross(c, d, a), cross(c, d, b)
            proper = ab_c * ab_d < -1e-14 and cd_a * cd_b < -1e-14
            touching = any(distance_to_segment(p, q, r) < 1e-8 for p, q, r in
                           ((a, c, d), (b, c, d), (c, a, b), (d, a, b)))
            if proper or touching:
                result.append((i, j))
    return result


class GlasswareGeometryTests(unittest.TestCase):
    def test_shared_rim_has_identical_starts_and_bezier_controls(self):
        front = list(segments([('M', *glass.BODY[-1][-2:])] + glass.RIM_FRONT))
        for name, commands in (('lip', glass.LIP_OUTER),
                               ('body', glass.BODY + glass.BODY_TOP + [('Z',)]),
                               ('transition', glass.LIP_UNDERSIDE)):
            actual = list(segments(commands))
            for edge in front:
                self.assertIn(edge, actual, f'{name} changes a shared edge start or controls')

    def test_filled_regions_are_closed_and_simple(self):
        for name in ('LIP_OUTER', 'LIP_UNDERSIDE', 'INNER_OPENING',
                     'INNER_WALL', 'INNER_DEPTH', 'SPOUT_FOLD'):
            commands = getattr(glass, name)
            with self.subTest(region=name):
                self.assertEqual(commands[-1], ('Z',))
                points = flattened(commands)
                self.assertEqual(points[0], points[-1])
                self.assertFalse(intersections(points), f'{name} crosses or touches itself')

    def test_cavity_and_spout_stay_within_outer_lip(self):
        outer = flattened(glass.LIP_OUTER)
        for name in ('INNER_OPENING', 'SPOUT_FOLD'):
            outside = [p for p in flattened(getattr(glass, name)) if not contains(outer, p)]
            with self.subTest(region=name):
                self.assertFalse(outside, f'{name} leaves outer lip near {outside[:3]}')

    def test_inner_wall_and_depth_are_contained_by_cavity(self):
        cavity = flattened(glass.INNER_OPENING)
        for name in ('INNER_WALL', 'INNER_DEPTH'):
            outside = [p for p in flattened(getattr(glass, name)) if not contains(cavity, p)]
            with self.subTest(region=name):
                self.assertFalse(outside, f'{name} leaves cavity near {outside[:3]}')

    def test_depth_accent_is_inside_front_inner_wall_band(self):
        wall = flattened(glass.INNER_WALL)
        outside = [p for p in flattened(glass.INNER_DEPTH) if not contains(wall, p)]
        self.assertFalse(outside, f'depth accent leaves its wall band near {outside[:3]}')

    def test_front_band_uses_shared_cavity_boundary(self):
        cavity = list(segments(glass.INNER_OPENING))
        wall = list(segments(glass.INNER_WALL))
        for edge in segments([('M', *glass.INNER_WALL[0][-2:])] + glass.INNER_FRONT_EDGE):
            self.assertIn(edge, cavity)
            self.assertIn(edge, wall)

    def test_body_outline_stays_open_and_wall_shoulders_are_tangent(self):
        self.assertFalse(any(command[0] == 'Z' for command in glass.BODY))
        left = glass.LEFT_SHOULDER[-1]
        right = glass.RIGHT_SHOULDER[0]
        self.assertEqual(left[-2], left[-4], 'left shoulder must meet vertical wall tangentially')
        self.assertEqual(right[1], glass.BODY[-2][-2],
                         'right shoulder must leave vertical wall tangentially')


if __name__ == '__main__':
    unittest.main()
