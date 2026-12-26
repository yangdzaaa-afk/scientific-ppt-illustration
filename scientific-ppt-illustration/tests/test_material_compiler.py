# SPDX-License-Identifier: MIT
"""Independent geometry/XML checks for the bounded native material compiler.

These checks do not claim PowerPoint rendering or PBR equivalence.  In
particular, alpha is checked per editable layer, not as a group opacity.
"""
import copy
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from audit_pptx import audit
import material_compiler as material_module
from material_compiler import (GeometryFrame, MaterialSpec, MaterialBudget,
                               prepare_material, prepare_materials, emit_material)
from pptx import Presentation
from pptx_primitives import Canvas, U
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_material import register_material_scene


def _samples(commands, steps=80):
    """Evaluate Beziers directly, without the production path helpers."""
    points = []
    current = start = None
    for op, *values in commands:
        if op == 'M':
            current = start = tuple(values)
            points.append(current)
        elif op == 'L':
            current = tuple(values)
            points.append(current)
        elif op == 'C':
            a, b, c, d = current, values[:2], values[2:4], values[4:]
            for n in range(1, steps + 1):
                t = n / steps
                s = 1 - t
                points.append(tuple(s**3*a[i] + 3*s*s*t*b[i] +
                                    3*s*t*t*c[i] + t**3*d[i] for i in (0, 1)))
            current = tuple(d)
        elif op == 'Z':
            points.append(start)
            current = start
        else:
            raise AssertionError('material path used an unsupported command: ' + op)
    return points


def _area(points):
    return abs(sum(a[0]*b[1] - b[0]*a[1]
                   for a, b in zip(points, points[1:] + points[:1])) / 2)


def _local(point, frame):
    angle = math.radians(frame.rotation_deg)
    x, y = point[0] - frame.center[0], point[1] - frame.center[1]
    return (math.cos(angle)*x + math.sin(angle)*y,
            -math.sin(angle)*x + math.cos(angle)*y)


def _metadata(shape, group=False):
    query = './p:nvGrpSpPr/p:cNvPr' if group else './p:nvSpPr/p:cNvPr'
    return json.loads(shape._element.xpath(query)[0].get('descr'))


def _xml_stops(shape):
    result = []
    for stop in shape._element.xpath('./p:spPr/a:gradFill/a:gsLst/a:gs'):
        color = stop.xpath('./a:srgbClr')[0]
        alpha = color.xpath('./a:alpha')
        result.append((int(stop.get('pos')) / 1000,
                       color.get('val'),
                       int(alpha[0].get('val')) / 1000 if alpha else 100))
    return tuple(result)


def _xml_commands(shape):
    """Recover page coordinates from emitted custom geometry and its viewport."""
    path = shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')[0]
    transform = shape._element.xpath('./p:spPr/a:xfrm')[0]
    origin = transform.xpath('./a:off')[0]
    extent = transform.xpath('./a:ext')[0]
    x, y = int(origin.get('x'))/U, int(origin.get('y'))/U
    sx = int(extent.get('cx'))/U/int(path.get('w'))
    sy = int(extent.get('cy'))/U/int(path.get('h'))
    operations = {'moveTo': 'M', 'lnTo': 'L', 'cubicBezTo': 'C', 'close': 'Z'}
    result = []
    for node in path:
        operation = operations[node.tag.rsplit('}', 1)[-1]]
        points = tuple(coordinate for p in node for coordinate in
                       (x+int(p.get('x'))*sx, y+int(p.get('y'))*sy))
        result.append((operation, *points))
    return result


def _base(plan):
    return next(layer for layer in plan.layers if layer.role == 'base')


def _blend(rgb, target, fraction):
    # Independent component arithmetic for the three explicitly sampled normals.
    source = [int(rgb[n:n+2], 16) for n in (0, 2, 4)]
    destination = [int(target[n:n+2], 16) for n in (0, 2, 4)]
    return ''.join(format(round(a*(1-fraction)+b*fraction), '02X')
                   for a, b in zip(source, destination))


def _highlight_x(plan):
    """Position of the specular support or its native radial focus."""
    layer = next(layer for layer in plan.layers if layer.role == 'specular')
    points = _samples(layer.commands)
    lo, hi = min(x for x, y in points), max(x for x, y in points)
    if layer.fill.kind == 'radial':
        return lo + layer.fill.focus[0]*(hi-lo)
    if layer.fill.kind == 'linear' and plan.frame.kind == 'cylinder_side':
        position = max(layer.fill.stops, key=lambda row: row[2])[0]
        return plan.frame.center[0] + ((position/100-.5)*plan.frame.size[0] *
                                       math.cos(math.radians(layer.fill.angle)))
    return (lo+hi)/2


def _scene(geometry=None):
    return {'schema_version': 1, 'page': {'width': 800, 'height': 500},
            'objects': [{'id': 'sample', 'type': 'material', 'geometry': geometry or {
                'frame': {'kind': 'sphere', 'center': [160, 150], 'size': [80, 80]},
                'material': {'material': 'ceramic', 'base_rgb': '386A98',
                             'contact_strength': 0}}}]}


class MaterialCompilerTests(unittest.TestCase):
    def test_wide_grazing_plane_highlight_prepares_and_emits_with_valid_stops(self):
        frame = GeometryFrame('plane', (100, 100), (80, 60))
        for material in ('metal', 'matte-polymer', 'ceramic'):
            for light in ((.8, 0, .1), (-.8, .2, .1), (1, -1, 0)):
                for width in (.03, .5, .75, .8):
                    for roughness in (0, .5, 1):
                        with self.subTest(material=material, light=light, width=width, roughness=roughness):
                            spec = MaterialSpec(material, '476B86', light_direction=light,
                                specular_strength=.9, highlight_width=width, roughness=roughness,
                                edge_darkening=0, contact_strength=0)
                            plan = prepare_material(frame, spec)
                            for layer in plan.layers:
                                positions = [stop[0] for stop in layer.fill.stops]
                                self.assertTrue(all(math.isfinite(pos) and 0 <= pos <= 100 for pos in positions))
                                self.assertEqual(positions, sorted(positions))
                            canvas = Canvas()
                            old = canvas.rect('user shape', 5, 5, 10, 10, '123456')
                            old_node, old_xml = old._element, old._element.xml
                            group = emit_material(canvas, 'resolved highlight', plan)
                            self.assertIs(canvas.slide.shapes[0]._element, old_node)
                            self.assertEqual(old_node.xml, old_xml)
                            self.assertEqual(len(group.shapes), plan.cost.layers)
                            for shape in group.shapes:
                                observed = _xml_stops(shape)
                                self.assertTrue(all(0 <= stop[0] <= 100 for stop in observed))
                                self.assertEqual([stop[0] for stop in observed], sorted(stop[0] for stop in observed))
                            if material == 'metal' and light == (.8, 0, .1) and width == .75 and roughness == 1:
                                with tempfile.TemporaryDirectory() as directory:
                                    target = Path(directory)/'wide-highlight.pptx'
                                    canvas.save(target)
                                    result = audit(target, require_native=True)
                                    self.assertEqual(result['errors'], [])
                                    self.assertEqual(result['warnings'], [])

    def test_benchmark_stop_oracle_independently_rejects_out_of_range_and_unordered_plans(self):
        with patch.object(sys, 'path', [str(ROOT/'examples'), *sys.path]):
            from build_material_benchmark import verify_plan_stops
        plan = prepare_material(GeometryFrame('plane', (100, 100), (80, 60)),
                                MaterialSpec('metal', '476B86'))
        checked = verify_plan_stops((('valid', plan),))
        self.assertEqual(checked[0]['layers_checked'], len(plan.layers))
        index = next(i for i, layer in enumerate(plan.layers) if layer.role == 'specular')
        layer = plan.layers[index]
        for positions in ((0, 28, 68, 108, 100), (0, 80, 40, 90, 100), (0, 28, math.nan, 90, 100)):
            forged_fill = replace(layer.fill, stops=tuple((pos, 'FFFFFF', 0) for pos in positions))
            forged = replace(plan, layers=(*plan.layers[:index], replace(layer, fill=forged_fill), *plan.layers[index+1:]))
            with self.subTest(positions=positions), self.assertRaisesRegex(ValueError, 'independent prepared-stop'):
                verify_plan_stops((('forged', forged),))

    def test_three_materials_three_geometries_two_variants_emit_only_native_paths(self):
        canvas = Canvas(1200, 900)
        declared_shapes = declared_commands = declared_stops = 0
        for variant, light in enumerate(((-.65, -.4, 1), (.65, .4, 1))):
            for row, material in enumerate(('metal', 'matte-polymer', 'ceramic')):
                for column, kind in enumerate(('plane', 'cylinder_side', 'sphere')):
                    with self.subTest(variant=variant, material=material, kind=kind):
                        center = (110 + 370*column, 95 + 130*row + 420*variant)
                        size = (120, 120) if kind == 'sphere' else (190, 85)
                        frame = GeometryFrame(kind, center, size, rotation_deg=11*variant)
                        spec = MaterialSpec(material, ('547C9E', 'B26639')[variant],
                                            opacity=(100, 61)[variant], light_direction=light)
                        plan = prepare_material(frame, spec)
                        group = emit_material(canvas, f'{kind}-{material}-{variant}', plan)
                        self.assertEqual(len(group.shapes), len(plan.layers))
                        self.assertEqual(_metadata(group, True)['kind'], 'native_material_component')
                        self.assertEqual(_metadata(group, True)['plan_sha256'], plan.sha256)
                        roles = [layer.role for layer in plan.layers]
                        self.assertEqual(roles.count('base'), 1)
                        self.assertLess(roles.index('contact'), roles.index('base'))
                        self.assertIn('diffuse', roles)
                        self.assertIn('specular', roles)
                        for layer, shape in zip(plan.layers, group.shapes):
                            metadata = _metadata(shape)
                            self.assertEqual(metadata['kind'], 'native_material_layer')
                            self.assertEqual(metadata['role'], layer.role)
                            self.assertEqual(metadata['plan_sha256'], plan.sha256)
                            self.assertEqual(metadata['material'], material)
                            self.assertTrue(shape._element.xpath('./p:spPr/a:custGeom'))
                            self.assertFalse(shape._element.xpath('.//a:blipFill | .//p:pic'))
                            self.assertEqual(layer.commands[0][0], 'M')
                            self.assertEqual(layer.commands[-1], ('Z',))
                            path = shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')[0]
                            self.assertEqual(len(path), len(layer.commands))
                            self.assertTrue(all(command[0] in ('M', 'L', 'C', 'Z')
                                                for command in layer.commands))
                            if layer.fill.kind != 'solid':
                                stops = _xml_stops(shape)
                                self.assertEqual(len(stops), len(layer.fill.stops))
                                self.assertEqual([p for p, c, a in stops],
                                                 sorted(p for p, c, a in stops))
                                for stop, expected in zip(stops, layer.fill.stops):
                                    self.assertAlmostEqual(stop[0], expected[0], delta=.00051)
                                    self.assertEqual(stop[1], expected[1])
                                    self.assertAlmostEqual(stop[2], expected[2], delta=.00051)
                                    self.assertLessEqual(stop[2], spec.opacity)
                        # Count actual XML, including the one semantic group.
                        self.assertEqual(plan.cost.shapes, 1 + len(group._element.xpath('./p:sp')))
                        self.assertEqual(plan.cost.layers, len(group._element.xpath('./p:sp')))
                        self.assertEqual(plan.cost.path_commands,
                                         sum(len(p) for p in group._element.xpath('.//a:pathLst/a:path')))
                        self.assertEqual(plan.cost.gradient_stops,
                                         len(group._element.xpath('.//a:gs')))
                        declared_shapes += plan.cost.shapes
                        declared_commands += plan.cost.path_commands
                        declared_stops += plan.cost.gradient_stops
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'native-materials.pptx'
            canvas.save(output)
            result = audit(output)
            self.assertEqual(result['errors'], [])
            with ZipFile(output) as package:
                self.assertFalse(any(name.startswith('ppt/media/') for name in package.namelist()))
            restored = Presentation(output).slides[0]
            self.assertEqual(len(restored.shapes), 18)
            self.assertEqual(declared_shapes, 18 + len(restored._element.xpath('.//p:sp')))
            self.assertEqual(declared_commands,
                             sum(len(p) for p in restored._element.xpath('.//a:pathLst/a:path')))
            self.assertEqual(declared_stops, len(restored._element.xpath('.//a:gs')))

    def test_base_color_and_alpha_have_an_independent_xml_oracle(self):
        for opacity in (0, 37.125, 100):
            with self.subTest(opacity=opacity):
                plan = prepare_material(GeometryFrame('plane', (100, 100), (80, 60)),
                                        MaterialSpec('metal', '125A9C', opacity=opacity))
                group = emit_material(Canvas(), 'Alpha specimen', plan)
                shape = next(shape for shape in group.shapes if _metadata(shape)['role'] == 'base')
                color = shape._element.xpath('./p:spPr/a:solidFill/a:srgbClr')[0]
                self.assertEqual(color.get('val'), '125A9C')
                nodes = color.xpath('./a:alpha')
                self.assertEqual(int(nodes[0].get('val')) if nodes else 100000,
                                 round(opacity*1000))
                for node in group._element.xpath('.//a:srgbClr'):
                    alpha = node.xpath('./a:alpha')
                    self.assertLessEqual(int(alpha[0].get('val')) if alpha else 100000,
                                         round(opacity*1000))

    def test_sphere_base_is_continuous_circle_and_all_overlays_stay_inside_disk(self):
        for rotation in (0, 37):
            for light in ((-.7, -.35, 1), (.7, .35, 1)):
                with self.subTest(rotation=rotation, light=light):
                    frame = GeometryFrame('sphere', (141, 89), (94, 94), rotation)
                    plan = prepare_material(frame, MaterialSpec('ceramic', '4787A2',
                                            light_direction=light, texture_strength=.2, seed=9))
                    commands = _base(plan).commands
                    self.assertEqual([row[0] for row in commands], ['M', 'C', 'C', 'C', 'C', 'Z'])
                    for point in _samples(commands):
                        x, y = _local(point, frame)
                        self.assertAlmostEqual(math.hypot(x, y), 47, delta=.02)
                    for layer in plan.layers:
                        if layer.role == 'contact':
                            continue  # Explicit external support cue, not sphere surface.
                        for point in _samples(layer.commands):
                            x, y = _local(point, frame)
                            self.assertLessEqual(math.hypot(x, y), 47.03,
                                                 msg=f'{layer.role} leaves analytic disk')

    def test_cylinder_diffuse_xml_matches_three_analytic_normal_samples(self):
        recipes = json.loads((ROOT / 'assets/material-recipes-v1.json').read_text())['recipes']
        for rotation in (0, 35):
            for material in ('metal', 'matte-polymer', 'ceramic'):
                with self.subTest(rotation=rotation, material=material):
                    frame = GeometryFrame('cylinder_side', (200, 180), (160, 90), rotation)
                    spec = MaterialSpec(material, '306A98', opacity=73,
                                        light_direction=(-.6, -.3, 1))
                    plan = prepare_material(frame, spec)
                    group = emit_material(Canvas(), 'Normal samples', plan)
                    shape = next(s for s in group.shapes if _metadata(s)['role'] == 'diffuse')
                    stops = _xml_stops(shape)
                    # 17 normal samples; the rolled viewport additionally
                    # needs the two constant endpoint pads. Test not just their
                    # colors/count but every actual material-coordinate station.
                    self.assertEqual(len(stops), 19 if rotation else 17)
                    if rotation:
                        self.assertEqual((stops[0][0],stops[-1][0]),(0.,100.))
                        self.assertEqual(stops[0][1:],stops[1][1:])
                        self.assertEqual(stops[-1][1:],stops[-2][1:])
                        stops=stops[1:-1]
                    direction_length = math.sqrt(.6**2 + .3**2 + 1)
                    theta = math.radians(rotation)
                    ux,uy=math.cos(theta),math.sin(theta)
                    x,y,w,h=(v/U for v in (shape.left,shape.top,shape.width,shape.height))
                    projections=[xx*ux+yy*uy for xx in (x,x+w) for yy in (y,y+h)]
                    lo,hi=min(projections),max(projections)
                    center=200*ux+180*uy
                    for i,(pct,_,_) in enumerate(stops):
                        physical=center+(i/16-.5)*160
                        self.assertAlmostEqual(pct,(physical-lo)/(hi-lo)*100,delta=.00051)
                    lx = (-.6*math.cos(theta) - .3*math.sin(theta))/direction_length
                    lz = 1/direction_length
                    dark = _blend('306A98', '101925', spec.edge_darkening)
                    lit = _blend('306A98', 'FFFFFF', .28 if material == 'metal' else .22)
                    for index, normal in ((0, (-1, 0)), (8, (0, 1)), (16, (1, 0))):
                        lambert = max(0, normal[0]*lx + normal[1]*lz)
                        self.assertEqual(stops[index][1], _blend(dark, lit, .18+.82*lambert))
                        self.assertAlmostEqual(stops[index][2],
                                               73*recipes[material]['diffuse_strength'], delta=.00051)
                    angle = int(shape._element.xpath('./p:spPr/a:gradFill/a:lin')[0].get('ang'))
                    self.assertEqual(angle, rotation*60000)

    def test_sphere_radial_diffuse_focus_remains_in_page_light_coordinates_after_roll(self):
        light = (-.6, .4, 1)
        length = math.sqrt(sum(value*value for value in light))
        expected = (.5+.30*light[0]/length, .5+.30*light[1]/length)
        for rotation in (0, 53):
            with self.subTest(rotation=rotation):
                plan = prepare_material(GeometryFrame('sphere', (200, 180), (100, 100), rotation),
                                        MaterialSpec('ceramic', '2D809A', light_direction=light))
                group = emit_material(Canvas(), 'Radial focus', plan)
                shape = next(s for s in group.shapes if _metadata(s)['role'] == 'diffuse')
                path = shape._element.xpath('./p:spPr/a:gradFill/a:path')[0]
                self.assertEqual(path.get('path'), 'circle')
                focus = path.xpath('./a:fillToRect')[0]
                for key, value in zip(('l', 't', 'r', 'b'),
                                      (*expected, 1-expected[0], 1-expected[1])):
                    self.assertEqual(int(focus.get(key)), round(value*100000))

    def test_plane_and_cylinder_base_are_exact_rotated_rectangles(self):
        for kind in ('plane', 'cylinder_side'):
            for rotation in (0, 31):
                with self.subTest(kind=kind, rotation=rotation):
                    frame = GeometryFrame(kind, (130, 90), (106, 62), rotation)
                    plan = prepare_material(frame, MaterialSpec('matte-polymer', '63A289'))
                    base = _samples(_base(plan).commands)
                    self.assertAlmostEqual(_area(base), 106*62, places=7)
                    for point in base:
                        x, y = _local(point, frame)
                        self.assertAlmostEqual(abs(x), 53, places=7)
                        self.assertAlmostEqual(abs(y), 31, places=7)
                    for layer in plan.layers:
                        if layer.role == 'contact':
                            continue  # Contact may extend below the declared surface.
                        for point in _samples(layer.commands):
                            x, y = _local(point, frame)
                            self.assertLessEqual(abs(x), 53.00001)
                            self.assertLessEqual(abs(y), 31.00001)

    def test_emitted_xml_geometry_has_the_declared_circle_and_rotated_rectangle(self):
        for kind in ('plane', 'sphere'):
            with self.subTest(kind=kind):
                frame = GeometryFrame(kind, (123.75, 91.5), (84, 84) if kind == 'sphere' else (84, 50), 29)
                plan = prepare_material(frame, MaterialSpec('metal', '4A8399', contact_strength=0))
                group = emit_material(Canvas(), 'XML geometry', plan)
                shape = next(s for s in group.shapes if _metadata(s)['role'] == 'base')
                points = _samples(_xml_commands(shape))
                if kind == 'sphere':
                    for x, y in points:
                        self.assertAlmostEqual(math.hypot(x-123.75, y-91.5), 42, delta=.02)
                else:
                    for point in points:
                        x, y = _local(point, frame)
                        self.assertAlmostEqual(abs(x), 42, delta=.001)
                        self.assertAlmostEqual(abs(y), 25, delta=.001)
                    self.assertAlmostEqual(_area(points), 84*50, delta=.2)

    def test_light_mirror_moves_specular_support_and_rotation_uses_world_light(self):
        for kind, size in (('sphere', (100, 100)), ('cylinder_side', (150, 90))):
            with self.subTest(kind=kind):
                frame = GeometryFrame(kind, (200, 180), size)
                left = prepare_material(frame, MaterialSpec('metal', '8297AB',
                                        light_direction=(-.7, -.3, 1)))
                right = prepare_material(frame, MaterialSpec('metal', '8297AB',
                                         light_direction=(.7, -.3, 1)))
                self.assertLess(_highlight_x(left), 200)
                self.assertGreater(_highlight_x(right), 200)
                self.assertAlmostEqual(_highlight_x(left) + _highlight_x(right), 400, places=6)
                # A half turn of the declared frame must not turn a page-left
                # light into a page-right highlight.
                rolled = prepare_material(replace(frame, rotation_deg=180),
                                          MaterialSpec('metal', '8297AB',
                                                       light_direction=(-.7, .3, 1)))
                self.assertLess(_highlight_x(rolled), 200)

    def test_material_recipe_changes_are_visible_in_native_fills_without_moving_base(self):
        frame = GeometryFrame('sphere', (100, 100), (90, 90))
        baseline = prepare_material(frame, MaterialSpec('metal', '256A9D'))
        original_base = _base(baseline).commands
        values = {}
        for material in ('metal', 'matte-polymer', 'ceramic'):
            plan = prepare_material(frame, MaterialSpec(material, '256A9D'))
            self.assertEqual(_base(plan).commands, original_base)
            values[material] = tuple((layer.role, layer.fill) for layer in plan.layers)
        self.assertEqual(len(set(values.values())), 3)
        altered = prepare_material(frame, MaterialSpec('metal', 'B86A30'))
        self.assertEqual(_base(altered).commands, original_base)
        changed_fills = sum(a.fill != b.fill for a, b in zip(baseline.layers, altered.layers))
        self.assertGreaterEqual(changed_fills, 2)

    def test_frozen_plan_deep_record_and_seed_are_deterministic(self):
        frame = GeometryFrame('sphere', (100, 100), (80, 80))
        spec = MaterialSpec('ceramic', '3C7A83', texture_strength=.2, seed=21)
        plan = prepare_material(frame, spec)
        self.assertEqual(plan, prepare_material(frame, spec))
        self.assertEqual(plan.sha256, prepare_material(frame, spec).sha256)
        self.assertRegex(plan.sha256, r'^[0-9a-f]{64}$')
        canonical = json.dumps(plan.record(), sort_keys=True, separators=(',', ':'),
                               ensure_ascii=False, allow_nan=False).encode()
        self.assertEqual(plan.sha256, hashlib.sha256(canonical).hexdigest())
        with self.assertRaises(FrozenInstanceError):
            plan.bounds = (0, 0, 1, 1)
        with self.assertRaises(FrozenInstanceError):
            plan.layers[0].role = 'changed'
        self.assertIsInstance(plan.layers, tuple)
        self.assertIsInstance(plan.layers[0].commands, tuple)
        self.assertIsInstance(plan.layers[0].fill.stops, tuple)
        saved_record = copy.deepcopy(plan.record())
        record = plan.record()
        record.clear()
        self.assertEqual(plan.record(), saved_record)
        json.dumps(saved_record, allow_nan=False)
        different_seed = prepare_material(frame, replace(spec, seed=22))
        self.assertNotEqual(plan.sha256, different_seed.sha256)
        self.assertNotEqual([layer.commands for layer in plan.layers if layer.role.startswith('texture')],
                            [layer.commands for layer in different_seed.layers if layer.role.startswith('texture')])

    def test_seed_only_changes_texture_geometry_and_provenance(self):
        for kind in ('plane', 'cylinder_side', 'sphere'):
            for texture in (0, .25):
                with self.subTest(kind=kind, texture=texture):
                    frame = GeometryFrame(kind, (130, 110), (80, 80), 90)
                    spec = MaterialSpec('metal', '397B9A', texture_strength=texture, seed=1)
                    first = prepare_material(frame, spec)
                    second = prepare_material(frame, replace(spec, seed=2))
                    # Plan/source identity records the explicit input seed;
                    # native appearance of all non-texture layers stays fixed.
                    stable_first = [layer for layer in first.layers if layer.role != 'texture']
                    stable_second = [layer for layer in second.layers if layer.role != 'texture']
                    self.assertEqual(stable_first, stable_second)
                    self.assertEqual(first.cost, second.cost)
                    self.assertEqual(first.bounds, second.bounds)
                    if texture:
                        self.assertNotEqual([layer.commands for layer in first.layers if layer.role == 'texture'],
                                            [layer.commands for layer in second.layers if layer.role == 'texture'])
                    else:
                        self.assertEqual(first.layers, second.layers)

    def test_tiny_valid_frames_keep_nonzero_geometry_after_native_quantization(self):
        for kind in ('plane', 'cylinder_side', 'sphere'):
            for rotation in (0, 90):
                with self.subTest(kind=kind, rotation=rotation):
                    frame = GeometryFrame(kind, (1, 1), (.1, .1), rotation)
                    spec = MaterialSpec('metal', '397B9A', texture_strength=.25,
                                        highlight_width=.03, roughness=0)
                    plan = prepare_material(frame, spec)
                    group = emit_material(Canvas(), 'Tiny valid specimen', plan)
                    for layer, shape in zip(plan.layers, group.shapes):
                        commands = _xml_commands(shape)
                        points = _samples(commands)
                        self.assertGreater(_area(points), 0, msg=layer.role+' collapsed to zero area')
                        for actual, requested in zip(commands, layer.commands):
                            self.assertEqual(actual[0], requested[0])
                            for coordinate, expected in zip(actual[1:], requested[1:]):
                                self.assertAlmostEqual(coordinate, expected, delta=.0007)

    def test_axial_back_light_and_roll90_have_finite_bounded_native_fills(self):
        for kind in ('plane', 'cylinder_side', 'sphere'):
            for rotation in (0, 90):
                frame = GeometryFrame(kind, (200, 180), (100, 100), rotation)
                for light in ((0, 0, 1), (0, 0, -1), (1e-8, 0, -1)):
                    with self.subTest(kind=kind, rotation=rotation, light=light):
                        plan = prepare_material(frame, MaterialSpec('metal', '397B9A',
                                                light_direction=light, opacity=69))
                        if light == (0, 0, -1):
                            self.assertNotIn('specular', [layer.role for layer in plan.layers])
                        for layer in plan.layers:
                            for position, rgb, alpha in layer.fill.stops:
                                self.assertTrue(math.isfinite(position) and math.isfinite(alpha))
                                self.assertGreaterEqual(alpha, 0)
                                self.assertLessEqual(alpha, 69)
                        group = emit_material(Canvas(), 'Axial/back light', plan)
                        self.assertFalse(group._element.xpath('.//a:sp3d | .//a:scene3d'))
                if kind == 'cylinder_side':
                    # Cylinder's local y axis has no front-side normal
                    # component.  A light exactly along that axis therefore
                    # has the same zero Lambert term at all sampled normals.
                    angle = math.radians(rotation)
                    axial_light = (-math.sin(angle), math.cos(angle), 0)
                    axial = prepare_material(frame, MaterialSpec('metal', '397B9A',
                                             light_direction=axial_light))
                    diffuse = next(layer for layer in axial.layers if layer.role == 'diffuse')
                    self.assertEqual(len({row[1] for row in diffuse.fill.stops}), 1)

    def test_recipe_change_missing_resource_and_invalid_content_reject_before_canvas_mutation(self):
        original_path = material_module.RECIPE_PATH
        original = original_path.read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            resource = Path(directory) / 'recipes.json'
            with patch.object(material_module, 'RECIPE_PATH', resource):
                resource.write_bytes(original)
                frame = GeometryFrame('plane', (100, 100), (90, 60))
                spec = MaterialSpec('metal', '397B9A')
                plan = prepare_material(frame, spec)
                # All mutations are to this test's private resource copy.
                for changed in (original+b'\n', b'{broken JSON', None):
                    with self.subTest(resource_change=changed is None):
                        resource.write_bytes(original)
                        canvas = Canvas()
                        existing = canvas.rect('User original', 5, 5, 20, 20, '112233')
                        before = canvas.slide._element.xml
                        if changed is None:
                            resource.unlink()
                        else:
                            resource.write_bytes(changed)
                        with self.assertRaises((ValueError, OSError)):
                            emit_material(canvas, 'Rejected stale resource', plan)
                        self.assertEqual(canvas.slide._element.xml, before)
                        self.assertIs(canvas.slide.shapes[0]._element, existing._element)
                resource.write_bytes(original)
                emit_material(Canvas(), 'Same exact resource accepted', plan)
        self.assertEqual(original_path.read_bytes(), original)

    def test_recipe_schema_is_exact_and_malformed_recipe_types_are_controlled_rejections(self):
        original = material_module.RECIPE_PATH.read_bytes()
        mutations = (lambda body: body.update(schema_version=True),
                     lambda body: body.update(schema_version=1.0),
                     lambda body: body.update(recipes=None),
                     lambda body: body.update(recipes=True),
                     lambda body: body.update(semantics={}),
                     lambda body: body.update(semantics=''),
                     lambda body: body['recipes']['metal'].update(roughness=True),
                     lambda body: body['recipes']['metal'].update(specular_strength=float('nan')))
        with tempfile.TemporaryDirectory() as directory:
            resource = Path(directory) / 'recipes.json'
            with patch.object(material_module, 'RECIPE_PATH', resource):
                for mutation in mutations:
                    body = json.loads(original)
                    mutation(body)
                    resource.write_text(json.dumps(body))
                    with self.subTest(body=body), self.assertRaises(ValueError):
                        MaterialSpec('metal', '397B9A')

    def test_unhashable_kinds_boolean_controls_and_nonbudget_objects_are_rejected(self):
        for kind in ([], {}, {'sphere'}, True, None):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                GeometryFrame(kind, (100, 100), (80, 80))
        frame = GeometryFrame('plane', (100, 100), (80, 60))
        spec = MaterialSpec('metal', '397B9A')
        for budget in (True, None, {}, [], 65):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                prepare_material(frame, spec, budget=budget)
            with self.subTest(batch_budget=budget), self.assertRaises(ValueError):
                prepare_materials([(frame, spec)], budget=budget)
        for field in ('opacity', 'specular_strength', 'highlight_width', 'edge_darkening',
                      'roughness', 'texture_strength', 'contact_strength', 'seed'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                replace(spec, **{field: True})

    def test_budget_matches_xml_and_each_individual_limit_is_enforced(self):
        frame = GeometryFrame('sphere', (100, 100), (100, 100))
        spec = MaterialSpec('metal', '748692', texture_strength=.2, seed=8)
        plan = prepare_material(frame, spec)
        self.assertGreater(plan.cost.texture_marks, 0)
        for cost_name, budget_name in (('layers', 'max_layers'), ('shapes', 'max_shapes'),
                                      ('path_commands', 'max_path_commands'),
                                      ('gradient_stops', 'max_gradient_stops'),
                                      ('texture_marks', 'max_texture_marks')):
            with self.subTest(limit=budget_name):
                exact = replace(MaterialBudget(), **{budget_name: getattr(plan.cost, cost_name)})
                prepare_material(frame, spec, budget=exact)
                too_small = replace(exact, **{budget_name: getattr(plan.cost, cost_name)-1})
                with self.assertRaises(ValueError):
                    prepare_material(frame, spec, budget=too_small)

    def test_aggregate_budget_is_not_applied_separately_to_each_request(self):
        request = (GeometryFrame('plane', (100, 100), (80, 50)),
                   MaterialSpec('metal', '759AB1', texture_strength=.1))
        plan = prepare_material(*request)
        for name in ('layers', 'shapes', 'path_commands', 'gradient_stops', 'texture_marks'):
            with self.subTest(limit=name):
                budget = replace(MaterialBudget(), **{'max_'+name: 2*getattr(plan.cost, name)-1})
                with self.assertRaises(ValueError):
                    prepare_materials([request, request], budget=budget)
                exact = replace(budget, **{'max_'+name: 2*getattr(plan.cost, name)})
                self.assertEqual(len(prepare_materials(iter((request, request)), budget=exact)), 2)
        with self.assertRaises(ValueError):
            prepare_materials([])

    def test_bad_geometry_material_numbers_and_budgets_are_rejected(self):
        valid_frame = GeometryFrame('plane', (100, 100), (80, 60))
        valid_spec = MaterialSpec('metal', '3A6C8F')
        frame_changes = ({'kind': 'torus'}, {'center': (0,)}, {'center': (0, math.nan)},
                         {'center': (1e308, 0)}, {'size': (0, 2)}, {'size': (-1, 2)},
                         {'size': (math.inf, 2)}, {'rotation_deg': math.nan},
                         {'kind': 'sphere', 'size': (80, 70)})
        for changes in frame_changes:
            with self.subTest(frame=changes), self.assertRaises(ValueError):
                prepare_material(replace(valid_frame, **changes), valid_spec)
        spec_changes = ({'material': 'steel'}, {'base_rgb': 'bad'}, {'base_rgb': '12345678'},
                        {'opacity': -1}, {'opacity': 101}, {'opacity': math.nan},
                        {'light_direction': (0, 0, 0)}, {'light_direction': (1, 2)},
                        {'light_direction': (1, math.inf, 1)}, {'light_direction': (True, 1, 1)},
                        {'specular_strength': -1}, {'specular_strength': 1.1},
                        {'highlight_width': 0}, {'highlight_width': math.inf},
                        {'edge_darkening': -1}, {'roughness': 1.1},
                        {'texture_strength': -.1}, {'texture_strength': 1.1},
                        {'seed': 1.5}, {'contact_strength': 1.1})
        for changes in spec_changes:
            with self.subTest(spec=changes), self.assertRaises(ValueError):
                prepare_material(valid_frame, replace(valid_spec, **changes))
        for key in ('max_layers', 'max_shapes', 'max_path_commands',
                    'max_gradient_stops', 'max_texture_marks'):
            for value in (-1, True, 1.5):
                with self.subTest(budget=key, value=value), self.assertRaises(ValueError):
                    prepare_material(valid_frame, valid_spec,
                                     budget=replace(MaterialBudget(), **{key: value}))

    def test_success_preserves_existing_shape_identity_xml_and_stacking_order(self):
        canvas = Canvas()
        existing = canvas.text('User note', 'preserve me', 5, 5, 120, 40)
        before = existing._element.xml
        plan = prepare_material(GeometryFrame('plane', (200, 200), (90, 70)),
                                MaterialSpec('ceramic', '4E889A'))
        group = emit_material(canvas, 'New material', plan)
        self.assertIs(canvas.slide.shapes[0]._element, existing._element)
        self.assertEqual(existing._element.xml, before)
        self.assertEqual([shape.name for shape in canvas.slide.shapes], ['User note', 'New material'])
        self.assertIs(canvas.slide.shapes[1]._element, group._element)

    def test_duplicate_or_invalid_emit_name_does_not_modify_existing_component(self):
        plan = prepare_material(GeometryFrame('plane', (200, 200), (90, 70)),
                                MaterialSpec('metal', '4E889A'))
        canvas = Canvas()
        emit_material(canvas, 'Existing specimen', plan)
        before = canvas.slide._element.xml
        for name in ('Existing specimen', '', '   ', 'x'*121):
            with self.subTest(name=name), self.assertRaises(ValueError):
                emit_material(canvas, name, plan)
            self.assertEqual(canvas.slide._element.xml, before)

    def test_emit_revalidates_tampered_plan_before_any_canvas_mutation(self):
        plan = prepare_material(GeometryFrame('plane', (100, 100), (80, 60)),
                                MaterialSpec('metal', '245C89'))
        invalid_plans = (replace(plan, bounds=(0, 0, 1, 1)),
                         replace(plan, cost=replace(plan.cost, shapes=plan.cost.shapes+1)),
                         replace(plan, layers=plan.layers[:-1]),
                         replace(plan, spec=replace(plan.spec, base_rgb='FF0011')))
        for invalid in invalid_plans:
            canvas = Canvas()
            canvas.rect('User original', 10, 10, 20, 20, '112233')
            before = canvas.slide._element.xml
            with self.subTest(plan=invalid), self.assertRaises(ValueError):
                emit_material(canvas, 'Rejected material', invalid)
            self.assertEqual(canvas.slide._element.xml, before)

    def test_emit_failure_rolls_back_only_new_shapes_even_after_group_creation(self):
        plan = prepare_material(GeometryFrame('sphere', (200, 200), (90, 90)),
                                MaterialSpec('ceramic', '54899D'))
        for failure in ('path', 'group'):
            with self.subTest(failure=failure):
                canvas = Canvas()
                old = canvas.rect('Original', 10, 10, 20, 20, '112233')
                before = canvas.slide._element.xml
                if failure == 'path':
                    real_path = canvas.path
                    calls = []
                    def faulty_path(*args, **kwargs):
                        result = real_path(*args, **kwargs)
                        calls.append(result)
                        if len(calls) == 2:
                            raise RuntimeError('simulated path emitter failure')
                        return result
                    injection = patch.object(canvas, 'path', side_effect=faulty_path)
                else:
                    real_group = canvas.group
                    def faulty_group(*args, **kwargs):
                        real_group(*args, **kwargs)
                        raise RuntimeError('simulated post-group failure')
                    injection = patch.object(canvas, 'group', side_effect=faulty_group)
                with injection, self.assertRaisesRegex(RuntimeError, 'simulated'):
                    emit_material(canvas, 'Failed new material', plan)
                self.assertEqual(canvas.slide._element.xml, before)
                self.assertIs(canvas.slide.shapes[0]._element, old._element)

    def test_scene_adapter_is_explicit_numeric_and_costed_before_canvas_creation(self):
        self.assertNotIn('material', default_registry().kinds)
        registry = register_material_scene(default_registry(), PreparedGeometry)
        self.assertIn('material', registry.kinds)
        source = _scene()
        source['parameters'] = {'radius': 40, 'gain': 2, 'alpha': 64}
        geometry = source['objects'][0]['geometry']
        geometry['frame']['size'] = ['radius * 2', 'radius * 2']
        geometry['material'].update(opacity='alpha', light_direction=['-gain / 4', -.6, 1])
        source['objects'][0]['transform'] = {'translate': [3, 4], 'scale': .5}
        source['objects'] = [{'id': 'assembly', 'type': 'group',
                              'transform': {'translate': [10, 20], 'scale': 'gain'},
                              'children': source['objects']}]
        unchanged = copy.deepcopy(source)
        result = SceneCompiler(registry=registry).compile(source)
        self.assertEqual(source, unchanged)
        # Effective scale 1, translation (16,28), including both transforms.
        plan = result.objects['sample']
        self.assertEqual((plan.left, plan.top, plan.width, plan.height),
                         tuple(value*U for value in (136, 138, 80, 80)))
        prepared = SceneCompiler(registry=registry).prepare(source)[3][0].children[0]
        self.assertGreater(prepared.geometry.path_commands, 0)
        self.assertEqual(prepared.geometry.shape_count, 1+len(plan.shapes))
        for options in ({'max_shapes': 1}, {'max_path_commands': 1}):
            with self.subTest(options=options), patch('scene_compiler.Canvas') as canvas:
                with self.assertRaises(ValueError):
                    SceneCompiler(registry=registry, **options).compile(source)
                canvas.assert_not_called()

    def test_scene_adapter_rejects_unknown_schema_and_does_not_mutate_canvas(self):
        registry = register_material_scene(default_registry(), PreparedGeometry)
        mutations = (lambda g: g.update(file='external.obj'),
                     lambda g: g['frame'].update(camera='guessed'),
                     lambda g: g['material'].update(pbr_roughness=.5),
                     lambda g: g['material'].update(light_direction=[0, 0, 0]),
                     lambda g: g['frame'].update(size=['__import__("os")', 80]))
        for mutation in mutations:
            source = _scene()
            mutation(source['objects'][0]['geometry'])
            with self.subTest(source=source), patch('scene_compiler.Canvas') as canvas:
                with self.assertRaises(ValueError):
                    SceneCompiler(registry=registry).compile(source)
                canvas.assert_not_called()

    def test_scene_root_anchor_binding_reprepares_material_in_the_final_location(self):
        registry = register_material_scene(default_registry(), PreparedGeometry)
        source = _scene()
        source['parameters'] = {'gap': 15}
        source['objects'][0]['layout'] = {'target': 'support', 'self_anchor': 'left',
                                         'target_anchor': 'right', 'offset': ['gap', 0]}
        source['objects'].append({'id': 'support', 'type': 'rect',
                                  'geometry': {'x': 300, 'y': 60, 'width': 100, 'height': 80}})
        result = SceneCompiler(registry=registry).compile(source)
        self.assertEqual(result.layout.bounds['sample'], (415, 60, 495, 140))
        self.assertEqual(result.objects['sample'].left, 415*U)
        metadata = _metadata(result.objects['sample'], True)
        self.assertEqual(metadata['frame']['center'], [455, 100])
        source['objects'][-1]['geometry']['width'] = 130
        moved = SceneCompiler(registry=registry).compile(source)
        self.assertEqual(moved.objects['sample'].left, 445*U)
        self.assertNotEqual(metadata['plan_sha256'],
                            _metadata(moved.objects['sample'], True)['plan_sha256'])


if __name__ == '__main__':
    unittest.main()
