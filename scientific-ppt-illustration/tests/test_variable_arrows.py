# SPDX-License-Identifier: MIT
"""Continuous width, full ink clearance, replay and existing-node ownership."""
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from math import hypot
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from curve_arrows import CubicSegment
from native_color_field import ColorRamp
from variable_arrows import (VariableArrowSpec, VariableArrowBudget, WidthProfile,
    prepare_variable_arrow, emit_variable_arrow, cubic_route, same)
from pptx_primitives import Canvas

HAS_SHAPELY = importlib.util.find_spec('shapely') is not None


def spec():
    return VariableArrowSpec('transfer', 'feed', 'product',
        (CubicSegment((30., 170.), (135., 35.), (295., 35.), (400., 170.)),),
        (105., -135.), (105., 135.), width=WidthProfile((3., 6., 18., 11.)),
        head_length=23, head_width=29, tolerance=.22, arc_tolerance=.01)


class ProtocolTests(unittest.TestCase):
    def test_import_and_registration_do_not_load_optional_backend(self):
        code = '''import sys
sys.path[:0]=[sys.argv[1]]
import variable_arrows, scene_variable_arrows
assert 'shapely' not in sys.modules
from scene_compiler import default_registry,PreparedGeometry
from font_metrics import resolve_font
r=scene_variable_arrows.register_variable_arrow_scene(default_registry(),PreparedGeometry,font_faces={'sans':resolve_font('Arial')})
assert 'variable_arrow_scene' in r.kinds
assert 'variable_arrow_scene' not in default_registry().kinds
assert 'shapely' not in sys.modules
'''
        completed = subprocess.run([sys.executable, '-B', '-c', code, str(ROOT/'scripts')], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_width_budget_and_bool_boundaries(self):
        for controls in ([1, 2, 3, 4], (1, 2, 3), (0, 1, 2, 3), (True, 1, 2, 3), (1, 2, float('nan'), 3)):
            with self.subTest(controls=controls), self.assertRaises(ValueError): WidthProfile(controls)
        for kwargs in ({'max_commands': 1101}, {'max_depth': True}, {'max_samples': 1}, {'max_work': 50001}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError): VariableArrowBudget(**kwargs)
        p = WidthProfile((2, 4, 8, 10))
        self.assertEqual((p.at(0), p.at(1)), (2, 10))
        self.assertAlmostEqual(p.at(.5), 6.)

    @unittest.skipIf(HAS_SHAPELY, 'missing-backend protocol belongs to no-Shapely interpreter')
    def test_optional_backend_refusal_is_explicit(self):
        with self.assertRaisesRegex(ImportError, 'Shapely|shapely|geometry'): prepare_variable_arrow(spec())


@unittest.skipUnless(HAS_SHAPELY, 'optional Shapely geometry runtime required')
class VariableBandTests(unittest.TestCase):
    def test_single_closed_path_native_gradient_and_saved_independent_oracle(self):
        from build_variable_arrow_benchmark import oracle
        from audit_pptx import audit
        from pptx import Presentation
        source = spec(); prepared = prepare_variable_arrow(source)
        self.assertEqual(dict(prepared.costs)['native_shapes'], 1)
        self.assertEqual(sum(row[0] == 'M' for row in prepared.commands), 1)
        self.assertEqual(prepared.commands[-1], ('Z',))
        self.assertTrue(all(row[0] in ('M', 'L', 'Z') for row in prepared.commands))
        self.assertLess(dict(prepared.evidence)['max_radius_curvature_bound'], .75)
        self.assertLessEqual(dict(prepared.evidence)['offset_chord_error_bound_px'], source.tolerance)
        canvas = Canvas(650, 400)
        shape = emit_variable_arrow(canvas, prepared, name='Full band')
        self.assertEqual(len(shape._element.xpath('./p:spPr/a:gradFill')), 1)
        self.assertEqual(len(shape._element.xpath('./p:spPr/a:ln/a:noFill')), 1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'native.pptx'; canvas.presentation.save(str(path))
            saved = Presentation(str(path)); result = oracle(saved.slides[0].shapes[0], source, prepared)
            self.assertLess(result['max_boundary_distance_measured_px'], source.tolerance)
            self.assertFalse(audit(path, require_native=True)['errors'])

    def test_arc_length_width_is_not_bezier_parameter(self):
        source = replace(spec(), shaft=(CubicSegment((30., 120.), (31., 120.), (370., 120.), (400., 120.)),),
            source_direction=(1., 0.), target_direction=(1., 0.))
        p = prepare_variable_arrow(source)
        # A nonuniform-speed straight cubic still uses physical x/length.
        for point, width in zip(p.centerline, p.widths):
            u = (point[0]-30)/370
            independent = (1-u)**3*3+3*(1-u)**2*u*6+3*(1-u)*u*u*18+u**3*11
            self.assertAlmostEqual(width, independent, places=7)
        self.assertTrue(any(abs(row[0]-row[1][1]) > .05 for row in p.arc_samples))

    def test_cubic_route_is_c1_and_rejects_bad_explicit_tangents(self):
        shaft = cubic_route(((30., 180.), (130., 75.), (300., 75.), (420., 180.)), (1., 0.), (1., 0.))
        for a, b in zip(shaft, shaft[1:]):
            self.assertEqual(a.p3, b.p0)
            self.assertLess(hypot(*(a.p3[i]-a.p2[i]-b.p1[i]+b.p0[i] for i in (0, 1))), 1e-10)
        source = replace(spec(), shaft=shaft, source_direction=(1., 0.), target_direction=(1., 0.))
        prepare_variable_arrow(source)
        with self.assertRaisesRegex(ValueError, 'endpoint tangent'):
            prepare_variable_arrow(replace(source, source_direction=(0., 1.)))
        bad = replace(shaft[1], p1=(shaft[1].p1[0]+1, shaft[1].p1[1]))
        with self.assertRaisesRegex(ValueError, 'C1'): prepare_variable_arrow(replace(source, shaft=(shaft[0], bad, *shaft[2:])))

    def test_low_derivative_join_rejects_relative_tangent_jump_and_accepts_equal_vectors(self):
        first = CubicSegment((-3., 0.), (-2., 0.), (-1e-8, 0.), (0., 0.))
        bad = CubicSegment((0., 0.), (1e-8, 6.25e-10), (2., .125), (3., .1875))
        source = VariableArrowSpec('low-join', 'source', 'target', (first, bad), (1., 0.), (1., .0625),
            WidthProfile((.3,)*4), head_length=1., head_width=1., clearance=0.)
        with self.assertRaisesRegex(ValueError, 'C1'):
            prepare_variable_arrow(source)
        equal = CubicSegment((0., 0.), (1e-8, 0.), (2., 0.), (3., 0.))
        prepared = prepare_variable_arrow(replace(source, shaft=(first, equal), target_direction=(1., 0.)))
        self.assertEqual(dict(prepared.costs)['native_shapes'], 1)
        # Equal direction alone is insufficient: derivative magnitudes must
        # also agree on the relative scale of the tiny endpoint handles.
        unequal_speed = replace(equal, p1=(1.001e-8, 0.))
        with self.assertRaisesRegex(ValueError, 'C1'):
            prepare_variable_arrow(replace(source, shaft=(first, unequal_speed), target_direction=(1., 0.)))

    def test_whole_band_head_and_true_hole_obstacles(self):
        from planar_geometry import PolygonRegion
        from route_paths import NamedObstacle
        c = CubicSegment((40., 100.), (130., 100.), (220., 100.), (310., 100.))
        source = replace(spec(), shaft=(c,), source_direction=(1., 0.), target_direction=(1., 0.),
            width=WidthProfile((4., 7., 13., 10.)), head_width=24.)
        wall = PolygonRegion(((0., 0.), (400., 0.), (400., 200.), (0., 200.)),
            (((25., 75.), (350., 75.), (350., 125.), (25., 125.)),))
        p = prepare_variable_arrow(replace(source, obstacles=(NamedObstacle('wall-with-hole', wall),)))
        self.assertGreater(dict(p.clearances)['wall-with-hole'], source.clearance)
        # Centerline is clear, but the visible band occupies this point.
        contact = PolygonRegion(((180., 103.), (184., 103.), (184., 107.), (180., 107.)))
        with self.assertRaisesRegex(ValueError, 'whole band/head'):
            prepare_variable_arrow(replace(source, obstacles=(NamedObstacle('near-flank', contact),)))
        head = PolygonRegion(((327., 96.), (330., 96.), (330., 104.), (327., 104.)))
        with self.assertRaisesRegex(ValueError, 'whole band/head'):
            prepare_variable_arrow(replace(source, obstacles=(NamedObstacle('head-hit', head),)))

    def test_regular_domain_cusp_and_geometry_rejections(self):
        cases = [replace(spec(), shaft=[spec().shaft[0]]), replace(spec(), head_width=10),
            replace(spec(), target_direction=(0., 0.)), replace(spec(), tip=(10., 10.)),
            replace(spec(), tolerance=True), replace(spec(), shaft=(CubicSegment((0., 0.), (0., 0.), (20., 20.), (30., 30.)),))]
        for source in cases:
            with self.subTest(source=source), self.assertRaises(ValueError): prepare_variable_arrow(source)
        tight = CubicSegment((10., 50.), (20., 10.), (40., 10.), (50., 50.))
        with self.assertRaisesRegex(ValueError, 'cusp'):
            prepare_variable_arrow(replace(spec(), shaft=(tight,), source_direction=(10., -40.), target_direction=(10., 40.),
                width=WidthProfile((40.,)*4), head_width=55., head_length=10.))

    def test_exact_cost_cap_tampered_frozen_payload_and_pre_canvas_rejection(self):
        source = spec(); p = prepare_variable_arrow(source); costs = dict(p.costs)
        exact = replace(source, budget=replace(source.budget, max_commands=costs['path_commands'], max_samples=costs['samples']))
        prepare_variable_arrow(exact)
        for budget in (replace(source.budget, max_commands=costs['path_commands']-1),
                       replace(source.budget, max_samples=costs['samples']-1), replace(source.budget, max_work=32)):
            with self.subTest(budget=budget), self.assertRaises(ValueError): prepare_variable_arrow(replace(source, budget=budget))
        canvas = Canvas(); prior = canvas.rect('User rectangle', 5, 5, 20, 20, '334455'); before = canvas.slide._element.xml
        for changed in (replace(p, commands=p.commands+p.commands), replace(p, widths=p.widths[:-1]),
                replace(p, evidence=()), replace(p, fill=replace(p.fill, angle_units=0)),
                replace(p, costs=(('native_shapes', 0),))):
            with self.subTest(changed=changed), patch.object(canvas, 'path') as spy, self.assertRaises(ValueError):
                emit_variable_arrow(canvas, changed, name='tampered')
            spy.assert_not_called(); self.assertEqual(canvas.slide._element.xml, before)
            self.assertIs(prior._element, canvas.slide.shapes[0]._element)

    def test_success_and_failure_preserve_nested_handles_and_paint_order(self):
        canvas = Canvas(); a = canvas.rect('A', 3, 3, 20, 20, '223344'); b = canvas.text('B', 'User text', 50, 5, 90, 30)
        group = canvas.group('User group', (a, b)); c = canvas.rect('C', 200, 3, 20, 20, '778899')
        original_nodes = tuple(canvas.slide._element.iter()); before = canvas.slide._element.xml
        original_path = canvas.path; prepared = prepare_variable_arrow(spec())
        def mutate(*args, **kwargs):
            result = original_path(*args, **kwargs)
            group.name = 'changed'; b.text = 'changed'
            parent = a._element.getparent(); parent.remove(a._element); parent.append(a._element)
            tree = canvas.slide.shapes._spTree; tree.remove(c._element); tree.insert(2, c._element)
            return result
        with patch.object(canvas, 'path', side_effect=mutate), self.assertRaisesRegex(ValueError, 'existing'):
            emit_variable_arrow(canvas, prepared, name='mutative-success')
        self.assertEqual(canvas.slide._element.xml, before)
        self.assertEqual(tuple(canvas.slide._element.iter()), original_nodes)
        def fail(*args, **kwargs):
            mutate(*args, **kwargs); raise RuntimeError('injected original failure')
        with patch.object(canvas, 'path', side_effect=fail), self.assertRaisesRegex(RuntimeError, 'original failure'):
            emit_variable_arrow(canvas, prepared, name='mutative-failure')
        self.assertEqual(canvas.slide._element.xml, before); self.assertEqual(tuple(canvas.slide._element.iter()), original_nodes)
        a.name = 'Handle still live'; self.assertIn('Handle still live', canvas.slide._element.xml)
        self.assertEqual(b.text, 'User text')
        emit_variable_arrow(canvas, prepared, name='good')
        self.assertEqual(tuple(canvas.slide.shapes._spTree)[:-1], (canvas.slide.shapes._spTree[0], canvas.slide.shapes._spTree[1], group._element, c._element))

    def test_all_six_pairs_have_shared_source_gradient_and_independent_native_oracle(self):
        from variable_arrow_cases import build_cases, transform_spec
        from build_variable_arrow_benchmark import oracle
        for case in build_cases():
            for scale in (.98, .55):
                source = transform_spec(case['spec'], scale, (40., 60.))
                p = prepare_variable_arrow(source); canvas = Canvas()
                shape = emit_variable_arrow(canvas, p, name=case['id'])
                result = oracle(shape, source, p)
                self.assertLess(result['model_rgb_error_measured_255'], .6)
                self.assertLess(result['max_boundary_distance_measured_px'], source.tolerance)


@unittest.skipUnless(HAS_SHAPELY, 'optional Shapely geometry runtime required')
class VariableSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scene_compiler import default_registry, PreparedGeometry
        from scene_variable_arrows import register_variable_arrow_scene
        from font_metrics import resolve_font
        cls.registry = register_variable_arrow_scene(default_registry(), PreparedGeometry, font_faces={'sans': resolve_font('Arial')})

    def prepare(self, source):
        from scene_compiler import SceneCompiler
        return SceneCompiler(registry=self.registry).prepare(source)[3][1].geometry.payload

    def test_scene_single_source_true_hole_labels_full_previous_band_and_costs(self):
        from variable_arrow_cases import mechanism_scene
        from scene_compiler import SceneCompiler
        source = mechanism_scene(); p = self.prepare(source)
        self.assertEqual(len(p.edges), 2); self.assertTrue(all(e.band for e in p.edges))
        ids = {o.source_id for o in p.edges[-1].band.spec.obstacles}
        self.assertTrue({'obstacle:interface', 'label:parameters', 'edge:conversion:actual-ink'} <= ids)
        self.assertEqual(len(p.obstacles[0].region.polygons[0][1]), 1)
        compiled = SceneCompiler(registry=self.registry).compile(source)
        group = compiled.objects['mechanism']
        self.assertEqual(1+len(group._element.xpath('.//p:sp | .//p:grpSp')), p.shape_count)
        self.assertEqual(len(group._element.xpath('.//a:moveTo | .//a:lnTo | .//a:cubicBezTo | .//a:close')), p.path_commands)
        from edit_native import _identity, _metadata
        obstacle_shape = next(shape for shape in group.shapes if shape.name == 'mechanism/obstacle:interface')
        self.assertEqual(_metadata(_identity(obstacle_shape._element))['source_id'], 'material:interface')
        self.assertEqual(_metadata(_identity(obstacle_shape._element))['local_id'], 'obstacle:interface')
        for edge in p.edges:
            feasible = [row for row in edge.attempts if row[3] is not None]
            self.assertEqual(edge.selected_strategy, min(feasible, key=lambda a: (a[3], a[0]))[0])

    def test_aggregate_retry_budget_cannot_publish_partial_winner(self):
        from variable_arrow_cases import mechanism_scene
        source = mechanism_scene(); geometry = source['objects'][1]['geometry']
        geometry['failure_policy'] = 'report'; geometry['variable_budgets'] = {'max_attempts': 1}
        p = self.prepare(source)
        self.assertTrue(all(e.band is None for e in p.edges))
        self.assertEqual(p.edges[0].attempts[0][1], 'feasible')
        self.assertEqual(p.edges[0].attempts[1][1], 'budget_refused')
        self.assertEqual(dict(p.reservations)['attempts'], 1)
        geometry['failure_policy'] = 'reject'
        with self.assertRaisesRegex(ValueError, 'unplaced'): self.prepare(source)

    def test_strict_new_schema_terminal_exemption_and_source_identity(self):
        from variable_arrow_cases import mechanism_scene
        for mutation in ('width', 'control', 'terminal', 'unknown', 'identity', 'budget'):
            source = mechanism_scene(); geometry = source['objects'][1]['geometry']; route = geometry['routes'][0]
            if mutation == 'width': route['width'] = 1
            if mutation == 'control': route['width_controls'] = [1, 2, 3]
            if mutation == 'terminal': route['target_ports'][0]['obstacle_id'] = 'interface'
            if mutation == 'unknown': route['infer_electron_pair'] = True
            if mutation == 'identity': route['source_id'] = 'missing-source'
            if mutation == 'budget': geometry['variable_budgets'] = {'max_attempts': 33}
            with self.subTest(mutation=mutation), self.assertRaises(ValueError): self.prepare(source)

    def test_adapter_complete_replay_and_group_failure_restore_original_nodes(self):
        from variable_arrow_cases import mechanism_scene
        source = mechanism_scene(); p = self.prepare(source)
        canvas = Canvas(); a = canvas.rect('A', 5, 5, 20, 20, '223344'); b = canvas.text('B', 'user', 40, 4, 70, 30)
        group = canvas.group('user', (a, b)); before = canvas.slide._element.xml; nodes = tuple(canvas.slide._element.iter())
        emitter = self.registry.get('variable_arrow_scene').emit
        style = json.loads(p.style_json)
        with patch.object(canvas, 'path') as spy, self.assertRaisesRegex(ValueError, 'replay'):
            emitter(canvas, 'bad', replace(p, path_commands=1), style)
        spy.assert_not_called()
        original_group = canvas.group
        def fail(name, children):
            group.name = 'changed'; b.text = 'mutated'
            original_group(name, children); raise RuntimeError('scene group failure')
        with patch.object(canvas, 'group', side_effect=fail), self.assertRaisesRegex(RuntimeError, 'scene group failure'):
            emitter(canvas, 'mechanism', p, style)
        self.assertEqual(canvas.slide._element.xml, before); self.assertEqual(tuple(canvas.slide._element.iter()), nodes)
        self.assertEqual(b.text, 'user')


if __name__ == '__main__': unittest.main()
