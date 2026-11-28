# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Focused invariants for the material architecture geometry helpers."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from material_architectures import (cap_array_positions, core_shell_section_paths,
                                    hollow_hexagon_path, honeycomb_centers,
                                    regular_hexagon_path)


def _sample_contours(path, samples=30):
    contours = []
    points = []
    current = None
    for op, *values in path:
        if op == 'M':
            points = [tuple(values)]
            current = tuple(values)
        elif op == 'L':
            points.append(tuple(values))
            current = tuple(values)
        elif op == 'C':
            a = current
            b, c, d = tuple(values[:2]), tuple(values[2:4]), tuple(values[4:])
            for step in range(1, samples + 1):
                t = step / samples
                u = 1 - t
                points.append(tuple(u**3*x + 3*u*u*t*y + 3*u*t*t*z + t**3*w
                                   for x, y, z, w in zip(a, b, c, d)))
            current = d
        elif op == 'Z':
            contours.append(sum(a[0]*b[1] - b[0]*a[1]
                                for a, b in zip(points, points[1:] + points[:1])) / 2)
    return contours


class MaterialArchitectureTests(unittest.TestCase):
    def test_regular_and_hollow_hexagon_command_structure(self):
        solid = regular_hexagon_path(0, 0, 20)
        hollow = hollow_hexagon_path(0, 0, 20, 3)
        self.assertEqual(sum(command[0] == 'L' for command in solid), 5)
        self.assertEqual(sum(command[0] == 'M' for command in hollow), 2)
        self.assertEqual(sum(command[0] == 'Z' for command in hollow), 2)
        areas = _sample_contours(hollow)
        self.assertEqual(len(areas), 2)
        self.assertLess(areas[0] * areas[1], 0)
        self.assertAlmostEqual(abs(areas[1] / areas[0]),
                               (20 - 2*3/math.sqrt(3))**2 / 20**2, delta=.03)

    def test_honeycomb_layout_has_expected_count_and_shared_pitch(self):
        centers = honeycomb_centers((6, 6, 6, 5), radius=28, gap=0)
        self.assertEqual(len(centers), 23)
        self.assertEqual(len(set(centers)), len(centers))
        row_y = sorted(set(y for _, y in centers))
        self.assertEqual(len(row_y), 4)
        self.assertAlmostEqual(row_y[1] - row_y[0], 42)
        self.assertAlmostEqual(centers[6][0] - centers[0][0], math.sqrt(3)*28/2)

    def test_cap_array_is_ordered_four_by_six_grid(self):
        positions = cap_array_positions(rows=4, columns=6, center=(0, 0), spacing=(34, 34))
        self.assertEqual(len(positions), 24)
        self.assertEqual(len(set(positions)), 24)
        self.assertEqual(positions[0][1], positions[5][1])
        self.assertAlmostEqual(positions[1][0] - positions[0][0], 34)
        self.assertAlmostEqual(positions[6][1] - positions[0][1], 34)
        self.assertAlmostEqual(sum(x for x, _ in positions) / 24, 0)
        self.assertAlmostEqual(sum(y for _, y in positions) / 24, 0)

    def test_core_shell_regions_share_nested_radii_and_gap(self):
        result = core_shell_section_paths(0, 0, 92, 54, start_deg=15, sweep_deg=270)
        self.assertEqual(set(result) >= {'shell', 'core', 'cut_start', 'cut_end'}, True)
        self.assertEqual(len(_sample_contours(result['shell'])), 1)
        self.assertEqual(len(_sample_contours(result['core'])), 1)
        self.assertEqual(result['outer_radius'] > result['interface_radius'], True)
        self.assertEqual(result['sweep_deg'], 270)
        self.assertEqual(result['cut_start'][-1], ('Z',))
        self.assertEqual(result['cut_end'][-1], ('Z',))

    def test_invalid_dimensions_are_rejected(self):
        cases = [
            lambda: regular_hexagon_path(0, 0, 0),
            lambda: hollow_hexagon_path(0, 0, 20, 18),
            lambda: honeycomb_centers((0, 2), radius=20),
            lambda: cap_array_positions(rows=0),
            lambda: core_shell_section_paths(0, 0, 20, 20),
            lambda: core_shell_section_paths(0, 0, 20, 10, sweep_deg=0),
        ]
        for call in cases:
            with self.subTest(call=call), self.assertRaises(ValueError):
                call()


if __name__ == '__main__':
    unittest.main()
