# SPDX-License-Identifier: MIT
"""Focused deterministic clipping, budget, OOXML oracle, and rollback tests."""
from dataclasses import replace
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]

from path_regions import PathRegion
from pptx_primitives import Canvas
import procedural_texture
from procedural_texture import (
    TextureBudget, TextureBudgetError, TextureError, TextureSpec,
    draw_texture, emit_texture, prepare_texture,
)
from procedural_texture_cases import (
    assert_native_oracle, cases, domain_geometry, native_geometry_piece,
)


HAS_SHAPELY = importlib.util.find_spec("shapely") is not None


def shell(points):
    points = tuple((float(x), float(y)) for x, y in points)
    area = sum(a[0] * b[1] - b[0] * a[1]
               for a, b in zip(points, points[1:] + points[:1]))
    return points if area > 0 else tuple(reversed(points))


def composite_region():
    return PathRegion((
        (shell(((0, 0), (48, 0), (48, 12), (31, 12), (31, 38), (48, 38),
                (48, 50), (0, 50))),
         (tuple(reversed(shell(((10, 20), (22, 20), (22, 30), (10, 30))))),)),
        (shell(((58, 8), (83, 8), (83, 42), (58, 42))), ()),
    ), (), 1000)


class ProceduralTextureTests(unittest.TestCase):
    def test_color_parameters_and_budget_types_are_strict(self):
        valid = TextureSpec("brushed", "#aabbcc", 3, 18, 8, 1, jitter=0.2)
        self.assertEqual(valid.color, "AABBCC")
        for kwargs in (
            {"color": "##AABBCC"}, {"color": "red"}, {"seed": True},
            {"spacing": float("nan")}, {"width": 8, "spacing": 8},
            {"kind": "pores"},
        ):
            values = {"kind": "brushed", "color": "AABBCC", "seed": 1,
                      "angle_degrees": 0, "spacing": 8, "width": 1}
            values.update(kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaises(TextureError):
                TextureSpec(**values)
        with self.assertRaises(TextureBudgetError):
            TextureBudget(max_segments=True)

    @unittest.skipUnless(HAS_SHAPELY, "optional Shapely/GEOS clipping backend")
    def test_seed_stability_and_different_fiber_seed(self):
        case = next(case for case in cases() if case["kind"] == "fibers")
        first = prepare_texture(case["region"], case["spec"])
        repeated = prepare_texture(case["region"], case["spec"])
        changed = prepare_texture(case["region"], replace(case["spec"], seed=case["spec"].seed + 1))
        self.assertEqual(first, repeated)
        self.assertNotEqual(tuple(p.centerline for p in first.pieces),
                            tuple(p.centerline for p in changed.pieces))
        self.assertLessEqual(first.shape_count, first.budget.max_shapes)

    @unittest.skipUnless(HAS_SHAPELY, "optional Shapely/GEOS clipping backend")
    def test_native_shape_and_command_caps_are_hard(self):
        case = next(case for case in cases() if case["kind"] == "brushed")
        prepared = prepare_texture(case["region"], case["spec"])
        exact = TextureBudget(max_segments=prepared.candidate_segments,
                              max_shapes=prepared.shape_count,
                              max_commands=prepared.path_commands,
                              max_vertices=prepared.budget.max_vertices,
                              max_work_vertices=prepared.budget.max_work_vertices)
        self.assertEqual(prepare_texture(case["region"], case["spec"], budget=exact),
                         replace(prepared, budget=exact))
        for budget in (replace(exact, max_shapes=prepared.shape_count - 1),
                       replace(exact, max_commands=prepared.path_commands - 1)):
            with self.subTest(budget=budget), self.assertRaises(TextureBudgetError):
                prepare_texture(case["region"], case["spec"], budget=budget)

    @unittest.skipUnless(HAS_SHAPELY, "optional Shapely/GEOS clipping backend")
    def test_composite_hole_concavity_islands_and_native_area_oracle(self):
        region = composite_region()
        spec = TextureSpec("brushed", "CDE4ED", 991, 0, 3.8, 0.75, jitter=0.2)
        prepared = prepare_texture(region, spec)
        canvas = Canvas(120, 90)
        group = emit_texture(canvas, "Composite", prepared)
        actual = [native_geometry_piece(shape) for shape in group.shapes]
        from shapely.ops import unary_union
        from shapely.geometry import Point
        all_marks = unary_union(actual)
        domain = domain_geometry(region)
        self.assertEqual(region.island_count, 2)
        self.assertEqual(region.hole_count, 1)
        self.assertLess(all_marks.difference(domain).area, 0.025)
        # Raster-free probes confirm no mark crosses the concave notch or hole.
        self.assertFalse(all_marks.contains(Point(40, 25)))
        self.assertFalse(all_marks.contains(Point(16, 25)))
        self.assertLess(sum(poly.area for poly in actual) - all_marks.area, 0.025)
        oracle = assert_native_oracle(group, prepared)
        self.assertLess(oracle["symmetric_difference_area"],
                        oracle["quantization_area_allowance"])

    def test_candidate_and_native_budgets_fail_without_creating_shapes(self):
        region = composite_region()
        spec = TextureSpec("brushed", "FFFFFF", 1, 0, 2, 0.5)
        canvas = Canvas(120, 90)
        prior = canvas.rect("Prior", 1, 1, 3, 3, "123456")
        before = canvas.slide._element.xml
        for budget in (TextureBudget(max_segments=2), TextureBudget(max_vertices=4)):
            with self.subTest(budget=budget), patch.object(canvas, "path", wraps=canvas.path) as path:
                with self.assertRaises(TextureBudgetError):
                    prepare_texture(region, spec, budget=budget)
                path.assert_not_called()
            self.assertEqual(canvas.slide._element.xml, before)
            self.assertIs(canvas.slide.shapes[0]._element, prior._element)

    def test_candidate_grid_budget_rejects_before_offsets_or_geometry(self):
        region = PathRegion(((shell(((0, 0), (20, 0), (20, 20), (0, 20))), ()),), (), 16)
        budget = TextureBudget(max_segments=512)
        cases = (
            ("brushed", TextureSpec("brushed", "FFFFFF", 1, 0, 0.001, 0.0001,
                                     fiber_length=12, fiber_gap=3, jitter=0.0001), budget),
            ("fibers-row-count", TextureSpec("fibers", "FFFFFF", 1, 0, 0.001, 0.0001,
                                              fiber_length=12, fiber_gap=3, jitter=0.0001), budget),
            ("fibers-aggregate", TextureSpec("fibers", "FFFFFF", 1, 0, 8, 0.05,
                                              fiber_length=2, fiber_gap=0.2, jitter=0.01),
             TextureBudget(max_segments=10)),
        )
        for label, spec, case_budget in cases:
            with self.subTest(kind=label), \
                    patch.object(procedural_texture, "_unit",
                                 wraps=procedural_texture._unit) as unit, \
                    patch.object(procedural_texture, "_rectangle_region",
                                 wraps=procedural_texture._rectangle_region) as rectangle, \
                    patch.object(procedural_texture, "region_boolean",
                                 wraps=procedural_texture.region_boolean) as boolean:
                with self.assertRaises(TextureBudgetError):
                    prepare_texture(region, spec, budget=case_budget)
                unit.assert_not_called()
                rectangle.assert_not_called()
                boolean.assert_not_called()

    def test_nonfinite_candidate_ratio_is_rejected_before_floor_or_iteration(self):
        region = PathRegion(((shell(((0, 0), (20, 0), (20, 20), (0, 20))), ()),), (), 16)
        spec = TextureSpec("brushed", "FFFFFF", 1, 0, 1e-308, 1e-309)
        with patch.object(procedural_texture, "_unit",
                          wraps=procedural_texture._unit) as unit, \
                patch.object(procedural_texture, "_rectangle_region",
                             wraps=procedural_texture._rectangle_region) as rectangle:
            with self.assertRaises(TextureBudgetError):
                prepare_texture(region, spec)
            unit.assert_not_called()
            rectangle.assert_not_called()

    @unittest.skipIf(HAS_SHAPELY, "only exercises the no-Shapely refusal path")
    def test_optional_geometry_backend_refusal_is_explicit(self):
        with self.assertRaisesRegex(TextureError, "require the optional Shapely/GEOS backend"):
            prepare_texture(composite_region(),
                            TextureSpec("brushed", "FFFFFF", 1, 0, 4, 0.6))

    def test_emission_replays_plan_before_mutation(self):
        if not HAS_SHAPELY:
            self.skipTest("optional Shapely/GEOS clipping backend")
        case = next(case for case in cases() if case["kind"] == "brushed")
        prepared = prepare_texture(case["region"], case["spec"])
        tampered = replace(prepared, pieces=prepared.pieces + prepared.pieces[:1])
        canvas = Canvas()
        prior = canvas.rect("Prior", 1, 1, 3, 3, "123456")
        before = canvas.slide._element.xml
        with patch.object(canvas, "path", wraps=canvas.path) as path, \
                patch.object(canvas, "group", wraps=canvas.group) as group:
            with self.assertRaises(TextureError):
                emit_texture(canvas, "Tampered", tampered)
            path.assert_not_called()
            group.assert_not_called()
        self.assertEqual(canvas.slide._element.xml, before)
        self.assertIs(canvas.slide.shapes[0]._element, prior._element)

    @unittest.skipUnless(HAS_SHAPELY, "optional Shapely/GEOS clipping backend")
    def test_path_and_group_failures_rollback_exactly(self):
        case = next(case for case in cases() if case["kind"] == "brushed")
        prepared = prepare_texture(case["region"], case["spec"])
        self.assertGreaterEqual(len(prepared.pieces), 3)
        for operation in ("path", "group"):
            canvas = Canvas()
            prior = canvas.rect("Prior", 1, 1, 3, 3, "123456")
            before = canvas.slide._element.xml
            original = getattr(canvas, operation)
            calls = 0

            def fail_after_mutation(*args, **kwargs):
                nonlocal calls
                result = original(*args, **kwargs)
                calls += 1
                if operation == "group" or calls == 2:
                    raise RuntimeError("injected after native mutation")
                return result

            with patch.object(canvas, operation, side_effect=fail_after_mutation), \
                    self.assertRaisesRegex(RuntimeError, "injected after native mutation"):
                emit_texture(canvas, "Rollback", prepared)
            self.assertEqual(canvas.slide._element.xml, before)
            self.assertEqual(len(canvas.slide.shapes), 1)
            self.assertIs(canvas.slide.shapes[0]._element, prior._element)

    @unittest.skipUnless(HAS_SHAPELY, "optional Shapely/GEOS clipping backend")
    def test_seed_is_stable_across_python_hash_seeds(self):
        script = """import hashlib,sys
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,sys.argv[2])
from procedural_texture_cases import cases
from procedural_texture import prepare_texture
p=prepare_texture(cases()[2]['region'],cases()[2]['spec'])
print(hashlib.sha256(repr(p).encode()).hexdigest())
"""
        outputs = []
        for seed in ("1", "17", "2026"):
            env = dict(os.environ, PYTHONHASHSEED=seed)
            outputs.append(subprocess.check_output(
                [sys.executable, "-c", script, str(ROOT / "scripts"), str(ROOT / "examples")],
                env=env, text=True).strip())
        self.assertEqual(len(set(outputs)), 1)

    @unittest.skipUnless(HAS_SHAPELY, "optional Shapely/GEOS clipping backend")
    def test_three_complete_native_benchmarks(self):
        from build_procedural_texture_benchmark import main
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "benchmark"
            self.assertEqual(main(["--out-dir", str(out)]), 0)
            import json
            manifest = json.loads((out / "benchmark-manifest.json").read_text())
            self.assertEqual(manifest["totals"]["cases"], 3)
            self.assertEqual(manifest["totals"]["strict_audit_errors"], 0)
            self.assertEqual(manifest["totals"]["strict_audit_warnings"], 0)
            self.assertEqual(manifest["claims"]["output_media"], 0)
            self.assertEqual(tuple(row["candidate_segments"] for row in manifest["cases"]),
                             (32, 70, 120))
            for row in manifest["cases"]:
                self.assertGreater(row["texture_pieces"], 0)
                self.assertLessEqual(row["independent_native_oracle"]["outside_domain_area"],
                                     row["independent_native_oracle"]["quantization_area_allowance"])


if __name__ == "__main__":
    unittest.main()
