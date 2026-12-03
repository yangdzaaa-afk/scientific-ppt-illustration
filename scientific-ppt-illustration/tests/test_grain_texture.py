# SPDX-License-Identifier: MIT
"""Independent geometry, deterministic work caps, native emission and rollback."""
from dataclasses import replace
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"scripts"), str(ROOT/"examples")]
import grain_texture as grain
from grain_texture import (GrainBudget, GrainBudgetError, GrainError, GrainSpec,
                           draw_grain, emit_grain, prepare_grain)
from grain_texture_cases import assert_oracle, cases, domain_geometry, native_geometry, ring
from path_regions import PathRegion, RegionRecord, fill_path
from planar_geometry import PolygonRegion
from pptx_primitives import Canvas

HAS_SHAPELY = importlib.util.find_spec("shapely") is not None
GEOMETRY = unittest.skipUnless(HAS_SHAPELY, "optional Shapely/GEOS geometry backend")


def composite():
    return PathRegion((
        (ring(((0, 0), (88, 0), (88, 20), (65, 20), (65, 50), (88, 50), (88, 70), (0, 70))),
         (ring(((20, 22), (40, 22), (40, 44), (20, 44)), False),)),
        (ring(((105, 8), (150, 8), (150, 64), (105, 64))), ()),
    ), (), 100)


def spec():
    return GrainSpec("52737A", 442, 29, 1.4, 13)


class GrainTextureTests(unittest.TestCase):
    def test_strict_parameters_and_only_lower_budget_caps(self):
        self.assertEqual(GrainSpec("#aabbCC", 0, 9).color, "AABBCC")
        for values in (dict(color="red"), dict(seed=True), dict(seed=1<<65),
                       dict(spacing=float("nan")), dict(angle_degrees=float("inf")),
                       dict(width=.01), dict(width=3, spacing=10), dict(spacing=True),
                       dict(spacing=1<<4096)):
            kwargs = dict(color="123456", seed=1, spacing=10)
            kwargs.update(values)
            with self.subTest(values=values), self.assertRaises(GrainError):
                GrainSpec(**kwargs)
        for key, value in vars(GrainBudget()).items():
            for invalid in (0, True, value+1):
                with self.subTest(key=key, invalid=invalid), self.assertRaises(GrainBudgetError):
                    GrainBudget(**{key: invalid})

    def test_full_site_pair_and_cubic_work_reservation_precedes_allocation(self):
        for budget in (GrainBudget(max_sites=10), GrainBudget(max_pairs=10),
                       GrainBudget(max_bisector_checks=10)):
            with self.subTest(budget=budget), patch.object(grain, "_sites") as sites, \
                    patch.object(grain, "_voronoi_edges") as edges, \
                    patch.object(grain, "_clip_backend") as backend:
                with self.assertRaises(GrainBudgetError):
                    prepare_grain(composite(), spec(), budget=budget)
                sites.assert_not_called()
                edges.assert_not_called()
                backend.assert_not_called()
        with patch.object(grain, "_sites") as sites, patch.object(grain, "_clip_backend") as backend:
            with self.assertRaises(GrainBudgetError):
                prepare_grain(composite(), replace(spec(), spacing=.4001, width=.1))
            sites.assert_not_called()
            backend.assert_not_called()

    def test_finite_edge_and_aggregate_clip_preflight_precedes_geometry(self):
        for budget in (GrainBudget(max_edges=2), GrainBudget(max_clip_work_vertices=1)):
            with self.subTest(budget=budget), patch.object(grain, "_clip_backend") as backend, \
                    patch.object(grain, "_rectangle") as rectangle, \
                    patch.object(grain, "region_boolean") as boolean:
                with self.assertRaises(GrainBudgetError):
                    prepare_grain(composite(), spec(), budget=budget)
                backend.assert_not_called()
                rectangle.assert_not_called()
                boolean.assert_not_called()

    def test_duplicate_vertices_empty_source_and_source_cap_reject_before_geometry(self):
        duplicate = PathRegion(((ring(((0, 0), (30, 0), (30, 30), (0, 30), (30, 0))), ()),), (), 20)
        for source, budget in ((duplicate, GrainBudget()), (PathRegion((), (), 10), GrainBudget()),
                               (composite(), GrainBudget(max_source_vertices=4))):
            with self.subTest(source=source), patch.object(grain, "_clip_backend") as backend:
                with self.assertRaises(GrainError):
                    prepare_grain(source, spec(), budget=budget)
                backend.assert_not_called()

    def test_module_import_is_lazy_and_missing_backend_has_explicit_refusal(self):
        code = '''import builtins, sys
original = builtins.__import__
def guarded(name, *args, **kwargs):
    if name == "shapely" or name.startswith("shapely."):
        raise ImportError("test missing geometry")
    return original(name, *args, **kwargs)
builtins.__import__ = guarded
from grain_texture import *
from path_regions import PathRegion
r = PathRegion((((((0.,0.),(60.,0.),(60.,45.),(0.,45.))),()),),(),20)
try: prepare_grain(r, GrainSpec("123456",1,20))
except GrainError as e:
    assert "optional Shapely/GEOS backend" in str(e), str(e)
else: raise AssertionError("missing backend accepted")
print("lazy import and explicit refusal passed")'''
        env = dict(os.environ, PYTHONPATH=str(ROOT/"scripts"))
        result = subprocess.run([sys.executable, "-B", "-c", code], env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipIf(HAS_SHAPELY, "actual no-Shapely interpreter only")
    def test_office_actual_backend_absence_is_explicit(self):
        with self.assertRaisesRegex(GrainError, "optional Shapely/GEOS backend"):
            prepare_grain(composite(), spec())

    def test_injected_duplicate_or_overlapping_mother_points_reject_before_backend(self):
        original = grain._sites
        for delta in (0., .001):
            def overlapping(*args):
                points = original(*args)
                return points[:1] + ((points[0][0]+delta, points[0][1]),) + points[2:]
            with self.subTest(delta=delta), patch.object(grain,"_sites",side_effect=overlapping), \
                    patch.object(grain,"_clip_backend") as backend:
                with self.assertRaisesRegex(GrainError,"near-duplicate mother points"):
                    prepare_grain(composite(),spec())
                backend.assert_not_called()

    @GEOMETRY
    def test_composite_domain_independent_length_area_and_native_boundary_oracle(self):
        prepared = prepare_grain(composite(), spec())
        canvas = Canvas(180, 100)
        group = emit_grain(canvas, "Composite grains", prepared)
        evidence = assert_oracle(group, prepared)
        self.assertLess(evidence["centerline_hausdorff"], 1e-6)
        self.assertLess(evidence["centerline_length_error"], 1e-6)
        self.assertEqual(len({e.site_pair for e in prepared.edges}), len(prepared.edges))
        self.assertEqual(len(set(prepared.sites)), len(prepared.sites))
        for e in prepared.edges:
            self.assertLess(e.site_pair[0], e.site_pair[1])
        from shapely.geometry import Point
        from shapely.ops import unary_union
        actual = unary_union([native_geometry(s) for s in group.shapes])
        for point in ((30, 32), (80, 35), (97, 30)):
            self.assertFalse(actual.contains(Point(point)))
        # Exact production polygons before native quantization never leave the source.
        domain = domain_geometry(prepared.region)
        for piece in prepared.pieces:
            self.assertLess(domain_geometry(piece.region).difference(domain).area, 1e-9)

    @GEOMETRY
    def test_source_records_and_polygon_input_survive_snapshot_and_clipping(self):
        source = fill_path((("M",0,0),("L",120,0),("L",120,90),("L",0,90),("Z",)), tolerance=.1)
        prepared = prepare_grain(source, spec())
        self.assertEqual(prepared.region.records, source.records)
        self.assertTrue(all(source.records[0] in p.region.records for p in prepared.pieces))
        self.assertTrue(all(any(r.operation == "concept_voronoi_boundary" for r in p.region.records)
                            for p in prepared.pieces))
        polygon = PolygonRegion(((0,0),(120,0),(120,90),(0,90)))
        polygon_prepared = prepare_grain(polygon, spec())
        self.assertEqual(polygon_prepared.region.polygons, source.polygons)
        self.assertEqual(polygon_prepared.region.records[0].operation, "polygon_operand")

    @GEOMETRY
    def test_overlapping_or_touching_source_islands_are_rejected(self):
        for offset in (30, 60):
            source = PathRegion(((ring(((0,0),(60,0),(60,60),(0,60))),()),
                                 (ring(((offset,0),(offset+60,0),(offset+60,60),(offset,60))),())),(),100)
            with self.subTest(offset=offset), self.assertRaises(GrainError):
                prepare_grain(source, spec())

    @GEOMETRY
    def test_seed_and_angle_controls_are_stable_across_python_hash_seeds(self):
        first = prepare_grain(composite(), spec())
        self.assertEqual(first, prepare_grain(composite(), spec()))
        self.assertNotEqual(first.sites, prepare_grain(composite(), replace(spec(), seed=443)).sites)
        self.assertNotEqual(first.sites, prepare_grain(composite(), replace(spec(), angle_degrees=22)).sites)
        code = "from test_grain_texture import composite,spec; from grain_texture import prepare_grain; import hashlib; print(hashlib.sha256(repr(prepare_grain(composite(),spec())).encode()).hexdigest())"
        hashes = []
        for seed in ("1", "137", "999999"):
            env = dict(os.environ, PYTHONHASHSEED=seed,
                       PYTHONPATH=os.pathsep.join(map(str, (ROOT/"tests",ROOT/"scripts",ROOT/"examples"))))
            result = subprocess.run([sys.executable,"-B","-c",code], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            hashes.append(result.stdout.strip())
        self.assertEqual(len(set(hashes)), 1)

    @GEOMETRY
    def test_exact_output_caps_accept_and_one_lower_rejects(self):
        prepared = prepare_grain(composite(), spec())
        exact = replace(prepared.budget, max_sites=len(prepared.sites), max_pairs=prepared.pair_candidates,
                        max_bisector_checks=prepared.bisector_check_reservation, max_edges=len(prepared.edges),
                        max_clip_work_vertices=prepared.clip_work_vertex_reservation,
                        max_shapes=prepared.shape_count, max_commands=prepared.path_commands,
                        max_output_vertices=prepared.output_vertices)
        limited = prepare_grain(composite(), spec(), budget=exact)
        self.assertEqual(limited.sites, prepared.sites)
        self.assertEqual(limited.edges, prepared.edges)
        self.assertEqual(tuple(p.commands for p in limited.pieces), tuple(p.commands for p in prepared.pieces))
        self.assertEqual((limited.shape_count, limited.path_commands, limited.output_vertices),
                         (exact.max_shapes, exact.max_commands, exact.max_output_vertices))
        assert_oracle(emit_grain(Canvas(),"Exact caps",limited),limited)
        for key in ("max_sites", "max_pairs", "max_bisector_checks", "max_edges",
                    "max_clip_work_vertices", "max_shapes", "max_commands", "max_output_vertices"):
            with self.subTest(key=key), self.assertRaises(GrainBudgetError):
                prepare_grain(composite(), spec(), budget=replace(exact, **{key:getattr(exact,key)-1}))

    @GEOMETRY
    def test_plan_tampering_rejects_before_first_canvas_call(self):
        prepared = prepare_grain(composite(), spec())
        piece = prepared.pieces[0]
        plans = (replace(prepared, pieces=prepared.pieces*2), replace(prepared, edges=prepared.edges[::-1]),
                 replace(prepared, sites=prepared.sites[::-1]), replace(prepared, source_digest="forged"),
                 replace(prepared, shape_count=0), replace(prepared, centerline_length=0),
                 replace(prepared, source_area=0), replace(prepared, lattice_shape=(1,1)),
                 replace(prepared, pieces=(replace(piece, commands=piece.commands*2),)+prepared.pieces[1:]),
                 replace(prepared, pieces=(replace(piece, site_pair=(0,1)),)+prepared.pieces[1:]),
                 replace(prepared, pieces=list(prepared.pieces)),
                 replace(prepared, spec=replace(prepared.spec, color="FFFFFF")))
        canvas = Canvas()
        prior = canvas.rect("User content",1,1,4,4,"123456")
        before = canvas.slide._element.xml
        for forged in plans:
            with self.subTest(plan=forged.source_digest), patch.object(canvas,"path") as path, \
                    patch.object(canvas,"group") as group:
                with self.assertRaises(GrainError):
                    emit_grain(canvas,"Forged",forged)
                path.assert_not_called()
                group.assert_not_called()
                self.assertEqual(canvas.slide._element.xml,before)
                self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    @GEOMETRY
    def test_path_and_post_group_failure_roll_back_exact_user_nodes(self):
        prepared = prepare_grain(composite(), spec())
        for fail_at in ("path", "group"):
            canvas = Canvas()
            prior = canvas.rect("User content",1,1,4,4,"123456")
            second = canvas.text("User label","Preserve",20,5,90,20)
            before = canvas.slide._element.xml
            original = getattr(canvas,fail_at)
            count = 0
            def failure(*args, **kwargs):
                nonlocal count
                count += 1
                result = original(*args, **kwargs)
                if fail_at == "group" or count == 3:
                    raise RuntimeError("injected after native mutation")
                return result
            with patch.object(canvas,fail_at,side_effect=failure), self.assertRaises(RuntimeError):
                emit_grain(canvas,"Rollback",prepared)
            self.assertEqual(canvas.slide._element.xml,before)
            self.assertIs(canvas.slide.shapes[0]._element,prior._element)
            self.assertIs(canvas.slide.shapes[1]._element,second._element)

    @GEOMETRY
    def test_all_six_material_concepts_pass_independent_native_oracle(self):
        for case in cases():
            with self.subTest(case=case["name"]):
                prepared = prepare_grain(case["region"], case["spec"])
                group = emit_grain(Canvas(),case["name"],prepared)
                assert_oracle(group,prepared)

    @GEOMETRY
    def test_wrapper_emits_only_editable_filled_boundary_paths(self):
        canvas = Canvas()
        group = draw_grain(canvas,"Native boundaries",composite(),spec())
        ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        for shape in group.shapes:
            self.assertIsNotNone(shape._element.find(".//"+ns+"custGeom"))
            self.assertIsNotNone(shape._element.find(".//"+ns+"solidFill"))
            self.assertIsNone(shape._element.find(".//"+ns+"blip"))


if __name__ == "__main__":
    unittest.main()
