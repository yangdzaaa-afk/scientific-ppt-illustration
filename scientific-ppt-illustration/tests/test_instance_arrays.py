# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Placement geometry, bounded search and native semantic grouping behavior."""
from math import hypot, sqrt
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from instance_arrays import (Pose, DiskPose, PackingError, rectangular_array,
                             hex_lattice, radial_array, path_array, pack_disks, instantiate)
from pptx import Presentation
from pptx_primitives import Canvas


class InstanceArrayTests(unittest.TestCase):
    def test_rectangular_and_hex_centers_obey_pitch_and_semantic_order(self):
        grid = rectangular_array(2, 3, origin=(12, 8), pitch=(24, 30), rotation=15, scale=.8)
        self.assertEqual([(pose.x, pose.y) for pose in grid],
                         [(12, 8), (36, 8), (60, 8), (12, 38), (36, 38), (60, 38)])
        self.assertTrue(all(pose.rotation == 15 and pose.scale == .8 for pose in grid))
        staggered = hex_lattice(3, 3, pitch=20, origin=(5, 7))
        self.assertAlmostEqual(staggered[3].x, 15)
        self.assertAlmostEqual(staggered[3].y, 7 + 10 * sqrt(3))
        self.assertAlmostEqual(staggered[6].x, 5)
        self.assertAlmostEqual(hypot(staggered[3].x - staggered[0].x,
                                     staggered[3].y - staggered[0].y), 20)

    def test_radial_modes_keep_circle_centers_and_distinct_orientation(self):
        radial = radial_array(4, 10, center=(30, 40), start_deg=90)
        tangent = radial_array(4, 10, center=(30, 40), start_deg=90, orientation="tangential")
        fixed = radial_array(4, 10, center=(30, 40), start_deg=90, orientation="fixed", rotation_offset=12)
        for r, t, f in zip(radial, tangent, fixed):
            self.assertAlmostEqual(hypot(r.x - 30, r.y - 40), 10)
            self.assertEqual((r.x, r.y), (t.x, t.y))
            self.assertEqual((r.x, r.y), (f.x, f.y))
            self.assertEqual(t.rotation, r.rotation + 90)
            self.assertEqual(f.rotation, 12)

    def test_path_arc_length_and_outgoing_vertex_tangent(self):
        poses = path_array([(0, 0), (10, 0), (10, 20)], 4)
        self.assertEqual([(p.x, p.y) for p in poses], [(0, 0), (10, 0), (10, 10), (10, 20)])
        self.assertEqual([p.rotation for p in poses], [0, 90, 90, 90])
        self.assertEqual([(p.x, p.y) for p in path_array([(0, 0), (10, 0), (10, 20)], 3,
                                                        include_end=False)],
                         [(0, 0), (10, 0), (10, 10)])
        diagonal = path_array([(0, 0), (6, 8), (18, 8)], 3, rotation_offset=5)
        self.assertAlmostEqual(diagonal[0].rotation, 58.13010235415598)
        self.assertEqual((diagonal[1].x, diagonal[1].y), (7, 8))
        self.assertEqual(diagonal[1].rotation, 5)

    def test_path_and_coordinate_generators_have_bounded_consumption(self):
        def counted_points(limit=None):
            index = 0
            while limit is None or index < limit:
                consumed.append(index)
                yield (index, 0)
                index += 1

        for limit in (None, 20):
            with self.subTest(limit=limit):
                consumed = []
                with self.assertRaisesRegex(ValueError, "max_points"):
                    path_array(counted_points(limit), 2, max_points=4)
                self.assertEqual(consumed, [0, 1, 2, 3, 4])
        consumed = []
        self.assertEqual([(p.x, p.y) for p in path_array(counted_points(4), 2, max_points=4)],
                         [(0, 0), (3, 0)])

        def infinite_values():
            while True:
                consumed.append(1)
                yield 1

        for action, expected in (
                (lambda values: path_array([values, (10, 0)], 2), 3),
                (lambda values: rectangular_array(1, 1, origin=values), 3),
                (lambda values: pack_disks(1, bounds=values, radius_range=(1, 1)), 5)):
            consumed = []
            with self.assertRaises(ValueError):
                action(infinite_values())
            self.assertEqual(len(consumed), expected)

    def test_seeded_variable_disks_retain_gap_full_boundary_and_random_state(self):
        import random
        random.seed(909)
        state = random.getstate()
        settings = dict(bounds=(10, 20, 180, 120), radius_range=(3, 8),
                        min_gap=2, seed=224, max_attempts=3000)
        disks = pack_disks(32, **settings)
        self.assertEqual(disks, pack_disks(32, **settings))
        self.assertNotEqual(disks, pack_disks(32, **{**settings, "seed": 225}))
        self.assertEqual(random.getstate(), state)
        self.assertEqual(len(disks), 32)
        self.assertGreater(len({disk.radius for disk in disks}), 10)
        for index, disk in enumerate(disks):
            self.assertGreaterEqual(disk.x - disk.radius, 10)
            self.assertLessEqual(disk.x + disk.radius, 190)
            self.assertGreaterEqual(disk.y - disk.radius, 20)
            self.assertLessEqual(disk.y + disk.radius, 140)
            self.assertEqual(disk.pose(base_radius=2).scale, disk.radius / 2)
            for other in disks[:index]:
                self.assertGreaterEqual(hypot(disk.x - other.x, disk.y - other.y),
                                        disk.radius + other.radius + 2)

    def test_impossible_packing_exhausts_bound_and_never_returns_partial_success(self):
        with self.assertRaises(PackingError) as failure:
            pack_disks(2, bounds=(0, 0, 10, 10), radius_range=(5, 5), seed=1, max_attempts=30)
        self.assertEqual(failure.exception.requested, 2)
        self.assertEqual(failure.exception.placed, 1)
        self.assertEqual(failure.exception.attempts, 30)

    def test_semantic_native_instances_reopen_and_preserve_other_shapes(self):
        canvas = Canvas()
        protected = canvas.rect("User original", 10, 10, 30, 40, "AABBCC")
        before = protected._element.xml
        poses = radial_array(6, 80, center=(250, 220), orientation="tangential", scale=.7)
        calls = []
        def factory(c, name, x, y, rotation, scale):
            calls.append((name, x, y, rotation, scale))
            body = c.rect(name, x - 15 * scale, y - 5 * scale, 30 * scale, 10 * scale, "719AB8")
            body.rotation = rotation
            return body
        group = instantiate(canvas, "Tangential plate array", poses, factory, max_shapes=7)
        self.assertEqual(len(calls), 6)
        self.assertEqual(len(group.shapes), 6)
        self.assertEqual(protected._element.xml, before)
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "array.pptx"
            canvas.save(file)
            shapes = Presentation(file).slides[0].shapes
            self.assertEqual([shape.name for shape in shapes], ["User original", "Tangential plate array"])
            self.assertEqual([shape.name for shape in shapes[1].shapes],
                             [f"Tangential plate array / instance {i:04d}" for i in range(1, 7)])
            self.assertAlmostEqual(shapes[1].shapes[0].rotation, 90)

    def test_budget_invalid_poses_and_factory_failure_leave_no_partial_array(self):
        canvas = Canvas()
        original = canvas.rect("Original", 0, 0, 10, 10, "112233")
        before = canvas.slide._element.xml
        calls = []
        def factory(c, name, x, y, rotation, scale):
            calls.append(name)
            shape = c.ellipse(name, x, y, 10, 10, "445566")
            if len(calls) == 2:
                raise RuntimeError("synthetic factory failure")
            return shape
        with self.assertRaises(ValueError):
            instantiate(canvas, "Over budget", [Pose(0, 0), Pose(20, 0)], factory, max_instances=1)
        self.assertFalse(calls)
        self.assertEqual(canvas.slide._element.xml, before)
        with self.assertRaises(ValueError):
            instantiate(canvas, "Bad pose", [Pose(0, 0), (20, 0)], factory)
        self.assertFalse(calls)
        from itertools import repeat
        with self.assertRaises(ValueError):
            instantiate(canvas, "Unbounded input", repeat(Pose(0, 0)), factory, max_instances=3)
        self.assertFalse(calls)
        with self.assertRaises(RuntimeError):
            instantiate(canvas, "Factory fails", [Pose(0, 0), Pose(20, 0)], factory)
        self.assertEqual(canvas.slide._element.xml, before)
        self.assertEqual(original.name, "Original")

    def test_nested_factory_shape_budget_removes_only_its_new_shapes(self):
        canvas = Canvas()
        canvas.rect("Keep", 0, 0, 10, 10, "FFFFFF")
        def factory(c, name, x, y, rotation, scale):
            left = c.rect(name + " / left", x, y, 10, 10, "112233")
            right = c.rect(name + " / right", x + 10, y, 10, 10, "445566")
            return c.group(name, [left, right])
        with self.assertRaisesRegex(ValueError, "generated shape count"):
            instantiate(canvas, "Too many shapes", [Pose(0, 0), Pose(30, 0)], factory, max_shapes=5)
        self.assertEqual([shape.name for shape in canvas.slide.shapes], ["Keep"])

    def test_factory_regrouping_originals_is_rejected_and_restored_in_place(self):
        for fail_after_group in (False, True):
            with self.subTest(fail_after_group=fail_after_group):
                canvas = Canvas()
                part = canvas.rect("User part", 20, 30, 40, 50, "AABBCC")
                original = canvas.group("User assembly", [part])
                original_element, part_element = original._element, part._element
                tree = canvas.slide.shapes._spTree
                before = canvas.slide._element.xml

                def factory(c, name, x, y, rotation, scale):
                    fresh = c.rect(name + " / fresh", x, y, 10, 10, "112233")
                    group = c.group(name, [original, fresh])
                    if fail_after_group:
                        raise RuntimeError("factory failed after moving user assembly")
                    return group

                error = RuntimeError if fail_after_group else ValueError
                with self.assertRaises(error):
                    # The actual nested shape count also exceeds this budget.
                    instantiate(canvas, "Rejected array", [Pose(100, 100)], factory, max_shapes=2)
                self.assertEqual(canvas.slide._element.xml, before)
                self.assertIs(original._element, original_element)
                self.assertIs(part._element, part_element)
                self.assertIs(original_element.getparent(), tree)
                self.assertIs(part_element.getparent(), original_element)
                self.assertEqual((original.name, part.name), ("User assembly", "User part"))

    def test_factory_mutation_of_existing_nodes_is_rejected_and_restored(self):
        canvas = Canvas()
        original = canvas.rect("Original", 20, 30, 40, 50, "AABBCC")
        original.text = "User annotation"
        original_element = original._element
        properties = original_element.spPr
        original_fill = properties.xpath("a:solidFill")[0]
        original_paragraph = original.text_frame.paragraphs[0]._p
        original_run = original.text_frame.paragraphs[0].runs[0]._r
        before = canvas.slide._element.xml
        original_left = original.left

        def factory(c, name, x, y, rotation, scale):
            original.name = "Changed by factory"
            original.left += 1234
            original.rotation = 45
            original.text = "Changed annotation"
            properties.remove(original_fill)
            return c.rect(name, x, y, 10, 10, "112233")

        with self.assertRaisesRegex(ValueError, "existing objects"):
            instantiate(canvas, "Invalid array", [Pose(100, 100)], factory)
        self.assertEqual(canvas.slide._element.xml, before)
        self.assertIs(original._element, original_element)
        self.assertIs(original_element.spPr, properties)
        self.assertIs(properties.xpath("a:solidFill")[0], original_fill)
        self.assertIs(original.text_frame.paragraphs[0]._p, original_paragraph)
        self.assertIs(original.text_frame.paragraphs[0].runs[0]._r, original_run)
        self.assertEqual(original.text, "User annotation")
        self.assertEqual((original.name, original.left, original.rotation), ("Original", original_left, 0))
        self.assertEqual([shape.name for shape in canvas.slide.shapes], ["Original"])

    def test_factory_changes_to_another_existing_slide_restore_both_pages_and_pointer(self):
        for switch_back, fail in ((False, False), (False, True), (True, False)):
            with self.subTest(switch_back=switch_back, fail=fail):
                canvas = Canvas()
                first = canvas.slide
                canvas.rect("First page user object", 0, 0, 10, 10, "112233")
                second = canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
                canvas.slide = second
                protected = canvas.rect("Second page user object", 20, 30, 40, 50, "AABBCC")
                protected.text = "User text on another page"
                element = protected._element
                canvas.slide = first
                before = [slide._element.xml for slide in (first, second)]

                def factory(c, name, x, y, rotation, scale):
                    c.slide = second
                    protected.name = "Wrongly changed"
                    protected.text = "Wrongly replaced"
                    shape = c.rect(name, x, y, 10, 10, "445566")
                    if fail:
                        raise RuntimeError("failed on the other existing slide")
                    if switch_back:
                        c.slide = first
                        shape = c.rect(name, x, y, 10, 10, "778899")
                    return shape

                with self.assertRaises(RuntimeError if fail else ValueError):
                    instantiate(canvas, "Cross-page array", [Pose(100, 100)], factory)
                self.assertIs(canvas.slide, first)
                self.assertEqual([slide._element.xml for slide in (first, second)], before)
                self.assertIs(protected._element, element)
                self.assertIs(element.getparent(), second.shapes._spTree)
                self.assertEqual(protected.name, "Second page user object")
                self.assertEqual(protected.text, "User text on another page")

    def test_factory_slide_creation_is_rejected_and_only_new_slide_relations_are_removed(self):
        for fail in (False, True):
            with self.subTest(fail=fail):
                canvas = Canvas()
                first = canvas.slide
                second = canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
                entries = tuple(canvas.presentation.slides._sldIdLst)
                relations = dict(canvas.presentation.part.rels.items())
                before = [slide._element.xml for slide in (first, second)]

                def factory(c, name, x, y, rotation, scale):
                    new_slide = c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
                    # Keep the original canvas pointer so the list guard is tested.
                    if fail:
                        raise RuntimeError("failed after adding a slide")
                    return c.rect(name, x, y, 10, 10, "445566")

                with self.assertRaises(RuntimeError if fail else ValueError):
                    instantiate(canvas, "Unexpected new slide", [Pose(100, 100)], factory)
                self.assertIs(canvas.slide, first)
                self.assertEqual(tuple(canvas.presentation.slides._sldIdLst), entries)
                self.assertEqual(dict(canvas.presentation.part.rels.items()), relations)
                self.assertEqual([slide._element.xml for slide in (first, second)], before)
                self.assertEqual(list(canvas.presentation.slides), [first, second])
                with tempfile.TemporaryDirectory() as folder:
                    target = Path(folder) / "restored-slides.pptx"
                    canvas.save(target)
                    self.assertEqual(len(Presentation(target).slides), 2)

    def test_invalid_layout_parameters_are_rejected_before_placement(self):
        for fn, args, kwargs in [
            (rectangular_array, (3, 4), {"max_instances": 8}),
            (rectangular_array, (True, 4), {}),
            (rectangular_array, (2, 4), {"pitch": (0, 20)}),
            (hex_lattice, (2, 4), {"pitch": -1}),
            (radial_array, (4, 10), {"orientation": "unknown"}),
            (path_array, ([(0, 0), (0, 0)], 3), {}),
            (path_array, ([(0, 0), (10, 0), (0, 0)], 3), {}),
            (path_array, ([(0, 0), (10, 0)], 3), {"max_points": 1}),
            (path_array, ([(0, 0), (10, 0)], 3), {"max_points": True}),
            (pack_disks, (3,), {"bounds": (0, 0, 10, 10), "radius_range": (2, 7)}),
            (pack_disks, (3,), {"bounds": (0, 0, 10, 10), "radius_range": (1, 2), "seed": True}),
            (pack_disks, (3,), {"bounds": (0, 0, 10, 10), "radius_range": (1, 2), "max_attempts": 0}),
        ]:
            with self.subTest(fn=fn.__name__, kwargs=kwargs), self.assertRaises(ValueError):
                fn(*args, **kwargs)
        for values in ((0, 0, 0, 0), (float("nan"), 0, 0, 1)):
            with self.assertRaises(ValueError):
                Pose(*values)
        with self.assertRaises(ValueError):
            DiskPose(0, 0, 0)


if __name__ == "__main__":
    unittest.main()
