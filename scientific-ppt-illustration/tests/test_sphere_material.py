# SPDX-License-Identifier: MIT
"""Independent sphere/cap and native-editability checks, without a renderer.

The geometric oracle inverse-projects the front hemisphere and compares a
spherical half-space.  It does not reuse production cap/normal/path helpers.
XML checks establish native representation and costs, never visual quality.
"""
import copy
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'examples'))

from audit_pptx import audit
import material_compiler
from pptx import Presentation
from pptx_primitives import Canvas, U
from sphere_material import (SphereBudget, SphereFrame, SphereMaterial,
                             emit_sphere, normal_at, prepare_sphere,
                             prepare_spheres, project_cap)
from scene_compiler import PreparedGeometry, SceneCompiler, default_registry
from scene_sphere_material import register_sphere_material_scene
from build_sphere_material_benchmark import _rescale_alpha_stations, build_complete_fade_ab


def _unit(vector):
    length = math.sqrt(sum(value * value for value in vector))
    return tuple(value / length for value in vector)


def _dot(left, right):
    return sum(a * b for a, b in zip(left, right))


def _cross(left, right):
    return (left[1]*right[2]-left[2]*right[1],
            left[2]*right[0]-left[0]*right[2],
            left[0]*right[1]-left[1]*right[0])


def _screen(frame, world):
    right = _unit(frame.screen_right)
    view = _unit(frame.view_direction)
    return (_dot(world, right), _dot(world, _cross(view, right)), _dot(world, view))


def _world(frame, screen):
    right = _unit(frame.screen_right)
    view = _unit(frame.view_direction)
    down = _cross(view, right)
    return tuple(screen[0]*right[i]+screen[1]*down[i]+screen[2]*view[i]
                 for i in range(3))


def _page(frame, xy):
    return tuple(frame.center[i] + frame.radius*xy[i] for i in range(2))


def _local(frame, point):
    return tuple((point[i]-frame.center[i])/frame.radius for i in range(2))


def _samples(commands, steps=60):
    """Direct cubic evaluation independent of production path geometry."""
    points = []
    current = start = None
    for operation, *values in commands:
        if operation == 'M':
            current = start = tuple(values)
            points.append(current)
        elif operation == 'L':
            current = tuple(values)
            points.append(current)
        elif operation == 'C':
            a, b, c, d = current, values[:2], values[2:4], values[4:]
            for index in range(1, steps+1):
                t = index/steps
                u = 1-t
                points.append(tuple(u**3*a[i]+3*u*u*t*b[i]+
                                    3*u*t*t*c[i]+t**3*d[i] for i in (0, 1)))
            current = tuple(d)
        elif operation == 'Z':
            points.append(start)
            current = start
        else:
            raise AssertionError('unexpected non-cubic sphere command '+operation)
    return points


def _contains(points, point):
    """Even/odd ray crossing; test samples stay away from the boundary."""
    x, y = point
    inside = False
    for a, b in zip(points, points[1:]+points[:1]):
        if (a[1] > y) != (b[1] > y):
            crossing = a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1])
            if x < crossing:
                inside = not inside
    return inside


def _area(points):
    return abs(sum(a[0]*b[1]-b[0]*a[1]
                   for a, b in zip(points, points[1:]+points[:1])))/2


def _metadata(shape, group=False):
    query = './p:nvGrpSpPr/p:cNvPr' if group else './p:nvSpPr/p:cNvPr'
    return json.loads(shape._element.xpath(query)[0].get('descr'))


def _xml_commands(shape):
    path = shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')[0]
    transform = shape._element.xpath('./p:spPr/a:xfrm')[0]
    origin, extent = transform.xpath('./a:off')[0], transform.xpath('./a:ext')[0]
    x, y = int(origin.get('x'))/U, int(origin.get('y'))/U
    sx = int(extent.get('cx'))/U/int(path.get('w'))
    sy = int(extent.get('cy'))/U/int(path.get('h'))
    operations = {'moveTo': 'M', 'lnTo': 'L', 'cubicBezTo': 'C', 'close': 'Z'}
    result = []
    for node in path:
        result.append((operations[node.tag.rsplit('}', 1)[-1]],
                       *(coordinate for p in node for coordinate in
                         (x+int(p.get('x'))*sx, y+int(p.get('y'))*sy))))
    return tuple(result)


def _xml_stops(shape):
    result = []
    for stop in shape._element.xpath('./p:spPr/a:gradFill/a:gsLst/a:gs'):
        color = stop.xpath('./a:srgbClr')[0]
        alpha = color.xpath('./a:alpha')
        result.append((int(stop.get('pos'))/1000, color.get('val'),
                       int(alpha[0].get('val'))/1000 if alpha else 100))
    return tuple(result)


def _layer(plan, role):
    return next(layer for layer in plan.layers if layer.role == role)


def _mix_rgb(start, end, fraction):
    start = [int(start[index:index+2], 16) for index in (0, 2, 4)]
    end = [int(end[index:index+2], 16) for index in (0, 2, 4)]
    return ''.join(f'{round(a+(b-a)*fraction):02X}' for a, b in zip(start, end))


class SphereMaterialTests(unittest.TestCase):
    def test_near_axial_diffuse_source_over_continuously_loses_direction_dependence(self):
        frame = SphereFrame((100, 100), 40)
        def pixel(plan, point):
            layer = _layer(plan, 'diffuse')
            fill = layer.fill
            if fill.kind == 'linear':
                angle = math.radians(fill.angle)
                projection = point[0]*math.cos(angle)+point[1]*math.sin(angle)
                extent = abs(math.cos(angle))+abs(math.sin(angle))
                station = 50*(1+projection/extent)
            else:
                station = 100*math.hypot(*point)
            stops = fill.stops
            for a, b in zip(stops, stops[1:]):
                if station <= b[0]:
                    t = max(0, min(1, (station-a[0])/(b[0]-a[0]))) if b[0] != a[0] else 1
                    rgb = tuple(int(a[1][i:i+2],16)*(1-t)+int(b[1][i:i+2],16)*t for i in (0,2,4))
                    alpha = (a[2]*(1-t)+b[2]*t)/100
                    return tuple(c*alpha+80*(1-alpha) for c in rgb)
            raise AssertionError('uncovered station')
        axial = prepare_sphere(frame, SphereMaterial('metal', '476B86', light_direction=(0,0,1), specular_strength=0, edge_darkening=0))
        for epsilon in (1e-2,1e-4,1e-6,1e-8,1e-10,1e-12):
            plans = [prepare_sphere(frame, SphereMaterial('metal','476B86', light_direction=light, specular_strength=0, edge_darkening=0))
                     for light in ((epsilon,0,1),(0,epsilon,1),(-epsilon,0,1),(0,-epsilon,1))]
            for point in ((.75,0),(-.6,.2),(0,.8),(0,0)):
                values = [pixel(p, point) for p in plans]
                for value in values:
                    self.assertLessEqual(max(abs(a-b) for a,b in zip(value,pixel(axial,point))), 160*epsilon+1e-9)
            expected = .62*epsilon/math.sqrt(1+epsilon*epsilon)*100
            self.assertAlmostEqual(_layer(plans[0], 'diffuse').fill.stops[0][2], expected, places=12)
            if epsilon==1e-8:
                for i,plan in enumerate(plans):
                    group=emit_sphere(Canvas(),f'near-axis-{i}',plan)
                    shape=next(s for s in group.shapes if ' / diffuse-' in s.name)
                    self.assertTrue(all(stop[2]==0 for stop in _xml_stops(shape)))
        self.assertTrue(all(stop[2] == 0 for stop in _layer(axial,'diffuse').fill.stops))

    def test_rollback_restores_order_only_and_keeps_all_existing_group_descendants(self):
        plan = prepare_sphere(SphereFrame((300,200),40),SphereMaterial('metal','476B86'))
        for mode in ('order-only','group-descendants'):
            canvas = Canvas()
            rear = canvas.rect('Rear',20,20,100,100,'FF0000')
            front = canvas.rect('Front',70,70,100,100,'0000FF')
            group = canvas.group('Existing group',[rear,front]) if mode=='group-descendants' else None
            before = canvas.slide._element.xml
            handles = (rear._element, front._element)
            real = canvas.path; calls=[]
            def faulty(*args,**kwargs):
                result=real(*args,**kwargs)
                if not calls:
                    tree=rear._element.getparent()
                    tree.insert(tree.index(rear._element),front._element)
                    if group is not None:
                        group.name='Changed group';rear.name='Changed leaf'
                        raise RuntimeError('group mutation')
                calls.append(result)
                return result
            with self.subTest(mode=mode), patch.object(canvas,'path',side_effect=faulty), self.assertRaises((ValueError,RuntimeError)):
                emit_sphere(canvas,'Rejected',plan)
            self.assertEqual(canvas.slide._element.xml,before)
            children = group.shapes if group is not None else canvas.slide.shapes
            self.assertIs(children[0]._element,handles[0]);self.assertIs(children[1]._element,handles[1])
            self.assertEqual(rear.name,'Rear');self.assertEqual(front.name,'Front')
            if group is not None:
                self.assertIs(canvas.slide.shapes[0]._element,group._element)
                self.assertEqual(group.name,'Existing group')

    def test_specular_shape_fill_uses_actual_contour_and_zero_boundary_stop(self):
        for light,roughness in (((-.65,-.55,1),.15),((.9,-.2,.55),.7),((.9,.1,-.6),.8)):
            plan=prepare_sphere(SphereFrame((100,100),40),SphereMaterial('metal','8F9EAF',light_direction=light,roughness=roughness))
            canvas=Canvas();group=emit_sphere(canvas,'Boundary-fade',plan)
            layer=_layer(plan,'specular');self.assertEqual(getattr(layer.fill,'path_mode',None),'shape')
            shape=next(s for s in group.shapes if ' / specular-' in s.name)
            self.assertEqual(shape._element.xpath('./p:spPr/a:gradFill/a:path')[0].get('path'),'shape')
            stops=_xml_stops(shape);self.assertEqual(stops[-1][0],100);self.assertEqual(stops[-1][2],0)
            coords=[(row[i],row[i+1]) for row in layer.commands for i in range(1,len(row),2)]
            x0,y0=min(p[0] for p in coords),min(p[1] for p in coords)
            x1,y1=max(p[0] for p in coords),max(p[1] for p in coords)
            focus=(x0+layer.fill.focus[0]*(x1-x0),y0+layer.fill.focus[1]*(y1-y0))
            self.assertTrue(_contains(_samples(layer.commands),focus))

    def assert_cap_oracle(self, frame, axis, threshold, *, commands=None):
        axis = _screen(frame, _unit(axis))
        if commands is None:
            commands = project_cap(frame, _world(frame, axis), threshold)
        points = [_local(frame, point) for point in _samples(commands)]
        if commands:
            self.assertEqual(commands[0][0], 'M')
            self.assertEqual(commands[-1], ('Z',))
            self.assertTrue(all(command[0] in ('M', 'C', 'L', 'Z') for command in commands))
        for x, y in points:
            r2 = x*x+y*y
            self.assertLessEqual(r2, 1.001, 'cap escaped analytic silhouette')
            normal = (x, y, math.sqrt(max(0, 1-r2)))
            # Every boundary lies either on the small circle or visible limb.
            self.assertTrue(abs(_dot(normal, axis)-threshold) < .0035 or
                            abs(r2-1) < .001,
                            'cap boundary is neither n.axis=t nor visible limb')
        checked = 0
        for ix in range(-12, 13):
            for iy in range(-12, 13):
                x, y = ix/13, iy/13
                r2 = x*x+y*y
                if r2 >= .98:
                    continue
                value = _dot((x, y, math.sqrt(1-r2)), axis)-threshold
                if abs(value) <= .012:
                    continue
                self.assertEqual(_contains(points, (x, y)), value > 0,
                                 f'projected cap misclassified {(x, y)}, axis={axis}, threshold={threshold}')
                checked += 1
        self.assertGreater(checked, 400)
        return commands

    def test_cap_boundary_and_interior_agree_with_independent_sphere_normals(self):
        frames = (SphereFrame((123.5, 91.25), 42),
                  SphereFrame((45, 63), 17, view_direction=(1, 0, 1),
                              screen_right=(0, 2, 0)))
        for frame in frames:
            for screen_axis in ((0, 0, 1), (.6, -.2, .77),
                                (.94, .3, .08), (.8, -.1, -.5), (0, 0, -1)):
                for threshold in (0, .35, .88):
                    with self.subTest(frame=frame, axis=screen_axis, threshold=threshold):
                        self.assert_cap_oracle(frame, _world(frame, _unit(screen_axis)), threshold)

    def test_cap_degenerate_empty_full_and_limb_tangent_cases(self):
        frame = SphereFrame((100, 100), 40)
        full = self.assert_cap_oracle(frame, (0, 0, 1), 0)
        self.assertAlmostEqual(_area(_samples(full)), math.pi*40**2, delta=3)
        self.assertEqual(project_cap(frame, (0, 0, -1), .001), ())
        self.assertEqual(project_cap(frame, (0, 0, 1), 1), ())
        self.assertEqual(project_cap(frame, (1, 0, 0), 1), ())
        # Tangency and near-tangency are common with back lights: no false disk.
        for epsilon in (-1e-7, 0, 1e-7):
            with self.subTest(epsilon=epsilon):
                self.assert_cap_oracle(frame, (.8, 0, -.6), .8+epsilon)

    def test_normal_oracle_uses_declared_world_camera_and_rejects_outside(self):
        for frame in (SphereFrame((27, 19), 7),
                      SphereFrame((27, 19), 7, view_direction=(0, 3, 0),
                                  screen_right=(2, 0, 0))):
            for xy in ((0, 0), (.3, .4), (-.8, .1), (1, 0), (0, -1)):
                normal = normal_at(frame, _page(frame, xy))
                expected = _world(frame, (*xy, math.sqrt(max(0, 1-_dot(xy, xy)))))
                for actual, value in zip(normal, expected):
                    self.assertAlmostEqual(actual, value, places=11)
                self.assertAlmostEqual(_dot(normal, normal), 1, places=11)
            for xy in ((1.001, 0), (1, 1), (math.nan, 0), (0, math.inf)):
                with self.subTest(xy=xy), self.assertRaises(ValueError):
                    normal_at(frame, _page(frame, xy))

    def test_shared_half_vector_support_contains_peak_even_at_grazing_limb(self):
        frame = SphereFrame((100, 100), 45)
        for light in ((-.6, -.4, 1), (.98, .1, -.82), (-1, .05, -.99)):
            for roughness in (.05, .85):
                with self.subTest(light=light, roughness=roughness):
                    plan = prepare_sphere(frame, SphereMaterial('metal', '476B86',
                                          light_direction=light, roughness=roughness,
                                          specular_strength=.9))
                    half = _unit(tuple(a+b for a, b in zip(_unit(light), (0, 0, 1))))
                    peak = _page(frame, half[:2])
                    points = _samples(_layer(plan, 'specular').commands)
                    self.assertTrue(_contains(points, peak), 'specular cap excluded analytic half-vector peak')
                    self.assertAlmostEqual(_dot(normal_at(frame, peak), half), 1, places=10)
                    self.assert_cap_oracle(frame, half, math.cos(math.radians(10+50*roughness)),
                                           commands=_layer(plan, 'specular').commands)
                    for point in points:
                        x, y = _local(frame, point)
                        self.assertLessEqual(x*x+y*y, 1.001)
        back = prepare_sphere(frame, SphereMaterial('metal', '476B86', light_direction=(0, 0, -1)))
        self.assertNotIn('specular', [layer.role for layer in back.layers])

    def test_source_normals_light_half_and_diffuse_samples_have_independent_world_oracle(self):
        frames = (SphereFrame((80, 100), 34),
                  SphereFrame((80, 100), 34, view_direction=(1, 0, 1), screen_right=(0, 1, 0)))
        for frame in frames:
            for light in ((-.7, .4, 1), (.8, -.1, -.6)):
                for roughness in (.12, .89):
                    with self.subTest(frame=frame, light=light, roughness=roughness):
                        plan = prepare_sphere(frame, SphereMaterial('ceramic', '476B86',
                                              light_direction=light, roughness=roughness))
                        source = plan.source
                        unit_light = _unit(light)
                        screen_light = _screen(frame, unit_light)
                        half = _unit(tuple(a+b for a, b in zip(unit_light, _unit(frame.view_direction))))
                        for key, expected in (('light_world', unit_light), ('light_screen', screen_light),
                                              ('half_world', half), ('half_screen', _screen(frame, half)),
                                              ('view_world', _unit(frame.view_direction)),
                                              ('right_world', _unit(frame.screen_right))):
                            for actual, value in zip(source[key], expected):
                                self.assertAlmostEqual(actual, value, places=12)
                        self.assertAlmostEqual(source['specular_angle_degrees'], 10+50*roughness, places=12)
                        self.assertAlmostEqual(source['specular_threshold'], math.cos(math.radians(10+50*roughness)), places=12)
                        for sample in source['diffuse_samples']:
                            normal = tuple(sample['normal_screen'])
                            self.assertAlmostEqual(_dot(normal, normal), 1, places=12)
                            self.assertGreaterEqual(normal[2], 0)
                            lambert = max(0, _dot(normal, screen_light))
                            self.assertAlmostEqual(sample['lambert'], lambert, places=12)
                            dark = _mix_rgb('476B86', '101923', .42)
                            light_rgb = _mix_rgb('476B86', 'FFFFFF', .35)
                            self.assertEqual(sample['rgb'], _mix_rgb(dark, light_rgb, .18+.72*lambert))
                        source.clear()
                        self.assertIn('light_world', plan.source)
                        # The silhouette is a single smooth cubic contour.
                        points = [_local(frame, point) for point in _samples(_layer(plan, 'base').commands)]
                        for x, y in points:
                            self.assertAlmostEqual(math.hypot(x, y), 1, delta=1e-7)

    def test_roughness_changes_cap_extent_without_moving_silhouette_or_peak(self):
        frame = SphereFrame((180, 160), 51)
        for material in ('metal', 'matte-polymer', 'ceramic'):
            first = prepare_sphere(frame, SphereMaterial(material, '476B86', roughness=.08,
                                   light_direction=(-.6, -.3, 1), specular_strength=.7))
            second = prepare_sphere(frame, replace(first.material, roughness=.9))
            self.assertEqual(_layer(first, 'base').commands, _layer(second, 'base').commands)
            self.assertGreater(_area(_samples(_layer(second, 'specular').commands)),
                               _area(_samples(_layer(first, 'specular').commands)))
            self.assertEqual(first.bounds, second.bounds)

    def test_native_specular_gradient_focus_is_the_projected_half_vector_peak(self):
        for frame in (SphereFrame((180, 130), 45),
                      SphereFrame((180, 130), 45, view_direction=(0, 1, 0),
                                  screen_right=(0, 0, -1))):
            for screen_light in ((-.7, -.3, 1), (.7, .2, .02), (.9, -.1, -.7)):
                for roughness in (.08, .9):
                    with self.subTest(frame=frame, light=screen_light, roughness=roughness):
                        light = _world(frame, screen_light)
                        plan = prepare_sphere(frame, SphereMaterial('metal', '476B86',
                                              light_direction=light, roughness=roughness))
                        group = emit_sphere(Canvas(), 'Peak oracle', plan)
                        shape = next(shape for shape in group.shapes
                                     if _metadata(shape)['role'] == 'specular')
                        native = shape._element.xpath('./p:spPr/a:xfrm')[0]
                        origin = native.xpath('./a:off')[0]
                        extent = native.xpath('./a:ext')[0]
                        focus = shape._element.xpath('./p:spPr/a:gradFill/a:path/a:fillToRect')[0]
                        observed = (int(origin.get('x'))/U + int(extent.get('cx'))/U*int(focus.get('l'))/100000,
                                    int(origin.get('y'))/U + int(extent.get('cy'))/U*int(focus.get('t'))/100000)
                        half = _unit(tuple(a+b for a, b in zip(_unit(light), _unit(frame.view_direction))))
                        expected = _page(frame, _screen(frame, half)[:2])
                        for actual, value in zip(observed, expected):
                            self.assertAlmostEqual(actual, value, delta=.002)

    def test_world_light_mirror_and_camera_rotation_coordinate_the_same_cap(self):
        frame = SphereFrame((100, 100), 40)
        left = prepare_sphere(frame, SphereMaterial('ceramic', '476B86', light_direction=(-.7, -.2, 1)))
        right = prepare_sphere(frame, replace(left.material, light_direction=(.7, -.2, 1)))
        left_points = _samples(_layer(left, 'specular').commands)
        right_points = _samples(_layer(right, 'specular').commands)
        self.assertAlmostEqual(min(x for x, _ in left_points)+max(x for x, _ in right_points), 200, delta=.01)
        self.assertAlmostEqual(max(x for x, _ in left_points)+min(x for x, _ in right_points), 200, delta=.01)
        self.assertAlmostEqual(_area(left_points), _area(right_points), delta=.01)
        # Rotate both world basis and world light: page geometry must agree.
        rotated = SphereFrame(frame.center, frame.radius, view_direction=(1, 0, 0),
                              screen_right=(0, 1, 0))
        rotated_light = _world(rotated, (-.7, -.2, 1))
        same = prepare_sphere(rotated, replace(left.material, light_direction=rotated_light))
        for role in ('base', 'diffuse', 'specular', 'rim'):
            a, b = _layer(left, role), _layer(same, role)
            self.assertEqual(a.fill, b.fill)
            for ca, cb in zip(a.commands, b.commands):
                self.assertEqual(ca[0], cb[0])
                for x, y in zip(ca[1:], cb[1:]):
                    self.assertAlmostEqual(x, y, places=9)

    def test_three_materials_two_configs_native_paths_stops_cost_and_audit(self):
        canvas = Canvas(650, 450)
        old = canvas.text('Protected scientific label', 'x = 0.25', 8, 8, 180, 25)
        old_xml = old._element.xml
        plans = []
        for row, material in enumerate(('metal', 'matte-polymer', 'ceramic')):
            for column, (light, roughness) in enumerate((((-.6, -.4, 1), .12), ((.9, .3, .2), .85))):
                with self.subTest(material=material, column=column):
                    frame = SphereFrame((170+280*column, 95+130*row), 42)
                    plan = prepare_sphere(frame, SphereMaterial(material, '476B86',
                                          roughness=roughness, light_direction=light, opacity=61))
                    plans.append(plan)
                    group = emit_sphere(canvas, f'{material}-{column}', plan)
                    self.assertEqual(len(group.shapes), len(plan.layers))
                    self.assertEqual(_metadata(group, True)['plan_sha256'], plan.sha256)
                    self.assertEqual([layer.role for layer in plan.layers], ['base', 'diffuse', 'specular', 'rim'])
                    self.assertEqual(plan.cost.shapes, 1+len(group.shapes))
                    self.assertEqual(plan.cost.commands, sum(len(path) for path in group._element.xpath('.//a:pathLst/a:path')))
                    self.assertEqual(plan.cost.stops, len(group._element.xpath('.//a:gradFill/a:gsLst/a:gs')))
                    self.assertFalse(group._element.xpath('.//p:pic | .//a:blipFill | .//a:sp3d | .//a:scene3d'))
                    for layer, shape in zip(plan.layers, group.shapes):
                        self.assertEqual(_metadata(shape)['role'], layer.role)
                        self.assertEqual(_metadata(shape)['plan_sha256'], plan.sha256)
                        self.assertTrue(shape._element.xpath('./p:spPr/a:custGeom'))
                        actual_commands = _xml_commands(shape)
                        self.assertEqual(len(actual_commands), len(layer.commands))
                        for actual, requested in zip(actual_commands, layer.commands):
                            self.assertEqual(actual[0], requested[0])
                            for a, b in zip(actual[1:], requested[1:]):
                                self.assertAlmostEqual(a, b, delta=.001)
                        if layer.fill.kind != 'solid':
                            for actual, requested in zip(_xml_stops(shape), layer.fill.stops):
                                self.assertEqual(actual[1], requested[1])
                                self.assertAlmostEqual(actual[0], requested[0], delta=.00051)
                                self.assertAlmostEqual(actual[2], requested[2], delta=.00051)
                                self.assertLessEqual(actual[2], 61)
        self.assertIs(canvas.slide.shapes[0]._element, old._element)
        self.assertEqual(old._element.xml, old_xml)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)/'native-sphere.pptx'
            canvas.save(target)
            checked = audit(target, require_native=True)
            self.assertEqual(checked['errors'], [])
            self.assertEqual(checked['warnings'], [])
            self.assertEqual(len(Presentation(target).slides[0].shapes), 7)

    def test_parameter_scanner_has_ordered_finite_bounded_stops_and_finite_domain(self):
        rng = random.Random(1072026)
        for index in range(72):
            light = _unit(tuple(rng.uniform(-1, 1) for _ in range(3)))
            frame = SphereFrame((100, 100), (1, 19, 40)[index % 3])
            material = SphereMaterial(('metal', 'matte-polymer', 'ceramic')[index % 3], '476B86',
                        roughness=(0, .001, .3, .99, 1)[index % 5], light_direction=light,
                        specular_strength=(0, .9, 1)[index % 3], opacity=(0, 37, 100)[index % 3])
            with self.subTest(index=index, light=light):
                plan = prepare_sphere(frame, material)
                self.assertLessEqual(plan.cost.shapes, 5)
                for layer in plan.layers:
                    positions = [stop[0] for stop in layer.fill.stops]
                    self.assertEqual(positions, sorted(positions))
                    for position, rgb, alpha in layer.fill.stops:
                        self.assertTrue(math.isfinite(position) and 0 <= position <= 100)
                        self.assertRegex(rgb, r'^[0-9A-F]{6}$')
                        self.assertTrue(math.isfinite(alpha) and 0 <= alpha <= material.opacity)
                    for point in _samples(layer.commands, steps=12):
                        self.assertTrue(all(math.isfinite(value) for value in point))
                        x, y = _local(frame, point)
                        self.assertLessEqual(x*x+y*y, 1.001)
                emit_sphere(Canvas(), 'Scanner sphere', plan)

    def test_axial_and_near_back_light_tiny_valid_inputs_emit_or_explicitly_reject_collapsed_cap(self):
        accepted = rejected = 0
        for radius in (1, 4, 19):
            for light in ((0, 0, 1), (0, 0, -1), (.001, 0, -1), (.1, .02, -1)):
                for roughness in (0, 1):
                    canvas = Canvas()
                    old = canvas.rect('Protected original', 5, 5, 10, 10, '123456')
                    old_xml = old._element.xml
                    before = canvas.slide._element.xml
                    with self.subTest(radius=radius, light=light, roughness=roughness):
                        frame = SphereFrame((100, 100), radius)
                        material = SphereMaterial('metal', '476B86', light_direction=light,
                                                  roughness=roughness, specular_strength=1)
                        try:
                            plan = prepare_sphere(frame, material)
                        except ValueError as error:
                            self.assertIn('collapses at native path precision', str(error))
                            self.assertEqual(canvas.slide._element.xml, before)
                            rejected += 1
                        else:
                            emit_sphere(canvas, 'Boundary input', plan)
                            self.assertEqual(old._element.xml, old_xml)
                            self.assertIs(canvas.slide.shapes[0]._element, old._element)
                            accepted += 1
        self.assertGreater(accepted, 0)
        self.assertGreater(rejected, 0)

    def test_frozen_plan_hash_deep_records_and_tampering_protect_existing_canvas(self):
        plan = prepare_sphere(SphereFrame((100, 100), 40), SphereMaterial('metal', '476B86'))
        self.assertEqual(plan, prepare_sphere(plan.frame, plan.material))
        canonical = json.dumps(plan.record(), sort_keys=True, separators=(',', ':'),
                               ensure_ascii=False, allow_nan=False).encode()
        self.assertEqual(plan.sha256, hashlib.sha256(canonical).hexdigest())
        original_record = copy.deepcopy(plan.record())
        plan.record().clear()
        self.assertEqual(plan.record(), original_record)
        self.assertIsInstance(plan.layers, tuple)
        self.assertIsInstance(plan.layers[0].commands, tuple)
        self.assertIsInstance(plan.layers[0].fill.stops, tuple)
        for instance, name, value in ((plan, 'bounds', (0, 0, 1, 1)),
                                      (plan.layers[0], 'role', 'bad'),
                                      (plan.layers[0].fill, 'kind', 'bad')):
            with self.subTest(name=name), self.assertRaises(FrozenInstanceError):
                setattr(instance, name, value)
        forged = (replace(plan, bounds=(0, 0, 1, 1)),
                  replace(plan, layers=plan.layers[:-1]),
                  replace(plan, cost=replace(plan.cost, commands=plan.cost.commands+1)),
                  replace(plan, material=replace(plan.material, base_rgb='FF0011')))
        canvas = Canvas()
        old = canvas.rect('User content', 5, 5, 20, 20, '123456')
        before = canvas.slide._element.xml
        for changed in forged:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                emit_sphere(canvas, 'Reject forged plan', changed)
            self.assertEqual(canvas.slide._element.xml, before)
            self.assertIs(canvas.slide.shapes[0]._element, old._element)

    def test_each_budget_and_aggregate_budget_is_enforced_before_emission(self):
        request = (SphereFrame((100, 100), 40), SphereMaterial('ceramic', '476B86'))
        plan = prepare_sphere(*request)
        batch_budget = SphereBudget(**{'max_'+name: 2*getattr(plan.cost, name)
                                      for name in ('shapes', 'commands', 'stops', 'work')})
        for cost_name in ('shapes', 'commands', 'stops', 'work'):
            cost = getattr(plan.cost, cost_name)
            self.assertGreater(cost, 0)
            exact = replace(SphereBudget(), **{'max_'+cost_name: cost})
            with self.subTest(cost=cost_name):
                self.assertEqual(prepare_sphere(*request, budget=exact).cost, plan.cost)
                with self.assertRaises(ValueError):
                    prepare_sphere(*request, budget=replace(exact, **{'max_'+cost_name: cost-1}))
                aggregate = replace(batch_budget, **{'max_'+cost_name: 2*cost-1})
                with self.assertRaises(ValueError):
                    prepare_spheres([request, request], budget=aggregate)
                aggregate = replace(aggregate, **{'max_'+cost_name: 2*cost})
                self.assertEqual(len(prepare_spheres(iter((request, request)), budget=aggregate)), 2)
        with self.assertRaises(ValueError):
            prepare_spheres([])

    def test_invalid_frame_material_cap_and_budget_values_are_controlled_rejections(self):
        frame = SphereFrame((100, 100), 40)
        material = SphereMaterial('metal', '476B86')
        frame_changes = ({'center': [0]}, {'center': (0, math.nan)}, {'radius': 0},
                         {'radius': -1}, {'radius': True}, {'radius': math.inf},
                         {'view_direction': (0, 0, 0)}, {'view_direction': (1, 0, 1)},
                         {'screen_right': (0, 0, 1)}, {'screen_right': (True, 0, 0)},
                         {'screen_right': (math.inf, 0, 0)})
        for change in frame_changes:
            with self.subTest(frame=change), self.assertRaises(ValueError):
                replace(frame, **change)
        changes = ({'material': 'steel'}, {'material': []}, {'base_rgb': 'bad'},
                   {'roughness': -.1}, {'roughness': 1.1}, {'roughness': math.nan},
                   {'specular_strength': -1}, {'specular_strength': 1.1},
                   {'edge_darkening': -1}, {'opacity': -1}, {'opacity': 101},
                   {'light_direction': (0, 0, 0)}, {'light_direction': (1, 2)},
                   {'light_direction': (True, 0, 1)})
        for change in changes:
            with self.subTest(material=change), self.assertRaises(ValueError):
                replace(material, **change)
        for name in ('roughness', 'opacity', 'specular_strength', 'edge_darkening'):
            with self.subTest(boolean=name), self.assertRaises(ValueError):
                replace(material, **{name: True})
        for axis, threshold in (((0, 0, 0), .5), ((1, 0), .5),
                                ((1, 0, math.inf), .5), ((0, 0, 1), -.1),
                                ((0, 0, 1), 1.01), ((0, 0, 1), True)):
            with self.subTest(axis=axis, threshold=threshold), self.assertRaises(ValueError):
                project_cap(frame, axis, threshold)
        for budget in (None, True, {}, 8):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                prepare_sphere(frame, material, budget=budget)
        for name in ('max_shapes', 'max_commands', 'max_stops', 'max_work'):
            for value in (-1, True, 1.5):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    replace(SphereBudget(), **{name: value})

    def test_stale_missing_or_malformed_recipe_rejects_without_canvas_mutation(self):
        original = material_compiler.RECIPE_PATH.read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            resource = Path(directory)/'private-recipes.json'
            resource.write_bytes(original)
            with patch.object(material_compiler, 'RECIPE_PATH', resource):
                plan = prepare_sphere(SphereFrame((100, 100), 40), SphereMaterial('metal', '476B86'))
                for changed in (original+b'\n', b'{broken', None):
                    resource.write_bytes(original)
                    canvas = Canvas()
                    old = canvas.rect('Protected content', 5, 5, 20, 20, '123456')
                    before = canvas.slide._element.xml
                    if changed is None:
                        resource.unlink()
                    else:
                        resource.write_bytes(changed)
                    with self.subTest(changed=changed), self.assertRaises((ValueError, OSError)):
                        emit_sphere(canvas, 'Rejected stale', plan)
                    self.assertEqual(canvas.slide._element.xml, before)
                    self.assertIs(canvas.slide.shapes[0]._element, old._element)
                resource.write_bytes(original)
                emit_sphere(Canvas(), 'Restored exact resource', plan)

    def test_failed_path_or_group_emission_rolls_back_only_new_content(self):
        plan = prepare_sphere(SphereFrame((100, 100), 40), SphereMaterial('ceramic', '476B86'))
        for failure in ('path', 'group'):
            canvas = Canvas()
            old = canvas.rect('Original', 5, 5, 20, 20, '123456')
            before = canvas.slide._element.xml
            if failure == 'path':
                real = canvas.path
                calls = []
                def faulty(*args, **kwargs):
                    result = real(*args, **kwargs)
                    calls.append(result)
                    if len(calls) == 2:
                        raise RuntimeError('injected sphere failure')
                    return result
                injection = patch.object(canvas, 'path', side_effect=faulty)
            else:
                real = canvas.group
                def faulty(*args, **kwargs):
                    real(*args, **kwargs)
                    raise RuntimeError('injected sphere failure')
                injection = patch.object(canvas, 'group', side_effect=faulty)
            with self.subTest(failure=failure), injection, self.assertRaisesRegex(RuntimeError, 'injected'):
                emit_sphere(canvas, 'Failed component', plan)
            self.assertEqual(canvas.slide._element.xml, before)
            self.assertIs(canvas.slide.shapes[0]._element, old._element)

    def test_preexisting_shape_mutation_failure_restores_xml_and_live_shape_identity(self):
        plan = prepare_sphere(SphereFrame((180, 130), 40), SphereMaterial('ceramic', '476B86'))
        for failure in ('raised', 'detected'):
            canvas = Canvas()
            old = canvas.text('Original note', 'protected text', 5, 5, 140, 20)
            neighbor = canvas.rect('Original neighbor', 10, 40, 20, 20, '123456')
            old_element, neighbor_element = old._element, neighbor._element
            before = canvas.slide._element.xml
            real = canvas.path
            calls = []

            def faulty(*args, **kwargs):
                result = real(*args, **kwargs)
                calls.append(result)
                if len(calls) == 1:
                    old.name = 'Unexpected mutation'
                    old.left += 100
                    neighbor._element.getparent().insert(2, neighbor._element)
                    if failure == 'raised':
                        raise RuntimeError('injected prior-content mutation')
                return result

            with self.subTest(failure=failure), patch.object(canvas, 'path', side_effect=faulty):
                with self.assertRaises((ValueError, RuntimeError)):
                    emit_sphere(canvas, 'Rejected mutated component', plan)
            self.assertEqual(canvas.slide._element.xml, before)
            self.assertIs(canvas.slide.shapes[0]._element, old_element)
            self.assertIs(canvas.slide.shapes[1]._element, neighbor_element)
            self.assertEqual(old.name, 'Original note')
            self.assertEqual(old.text, 'protected text')

    def test_duplicate_or_invalid_component_name_does_not_mutate_existing_content(self):
        plan = prepare_sphere(SphereFrame((100, 100), 40), SphereMaterial('metal', '476B86'))
        canvas = Canvas()
        emit_sphere(canvas, 'Existing sphere', plan)
        before = canvas.slide._element.xml
        for name in ('Existing sphere', '', '   ', 'x'*121, None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                emit_sphere(canvas, name, plan)
            self.assertEqual(canvas.slide._element.xml, before)

    def test_explicit_scene_adapter_resolves_parameters_transform_and_preparation_cost(self):
        self.assertNotIn('sphere_material', default_registry().kinds)
        registry = register_sphere_material_scene(default_registry(), PreparedGeometry)
        self.assertIn('sphere_material', registry.kinds)
        source = {'schema_version': 1, 'page': {'width': 600, 'height': 400},
                  'parameters': {'cx': 120, 'cy': 100, 'radius': 36, 'alpha': 68,
                                 'lx': -.6, 'sy': 0, 'height': 2},
                  'objects': [{'id': 'domain', 'type': 'group',
                               'transform': {'translate': [14, 9], 'scale': 'height'},
                               'children': [{'id': 'sphere', 'type': 'sphere_material',
                                 'transform': {'translate': [3, 5], 'scale': .5},
                                 'geometry': {'frame': {'center': ['cx', 'cy'], 'radius': 'radius',
                                                        'view_direction': [0, 0, 1], 'screen_right': [1, 0, 0]},
                                              'material': {'material': 'ceramic', 'base_rgb': '476B86',
                                                           'opacity': 'alpha',
                                                           'light_direction': ['lx', 'sy', 1]}}}]}]}
        original = copy.deepcopy(source)
        compiled = SceneCompiler(registry=registry).compile(source)
        self.assertEqual(source, original)
        node = compiled.objects['sphere']
        self.assertEqual(len(node.shapes), 4)
        self.assertEqual(_metadata(node, True)['kind'], 'sphere_material_component')
        self.assertEqual(_metadata(node, True)['material']['opacity'], 68)
        self.assertEqual(tuple(_metadata(node, True)['frame']['center']), (140, 119))
        self.assertEqual(_metadata(node, True)['frame']['radius'], 36)
        prepared = SceneCompiler(registry=registry).prepare(source)[3][0].children[0]
        self.assertEqual(prepared.geometry.shape_count, 5)
        self.assertGreater(prepared.geometry.path_commands, 0)
        for options in ({'max_shapes': 4}, {'max_path_commands': 1}):
            with self.subTest(options=options), patch('scene_compiler.Canvas') as canvas:
                with self.assertRaises(ValueError):
                    SceneCompiler(registry=registry, **options).compile(source)
                canvas.assert_not_called()

    def test_explicit_scene_adapter_rejects_unknown_and_nonfinite_geometry_before_canvas(self):
        registry = register_sphere_material_scene(default_registry(), PreparedGeometry)
        base = {'schema_version': 1, 'page': {'width': 300, 'height': 200},
                'objects': [{'id': 'sphere', 'type': 'sphere_material', 'geometry': {
                    'frame': {'center': [100, 100], 'radius': 40},
                    'material': {'material': 'metal', 'base_rgb': '476B86'}}}]}
        mutations = (lambda value: value['objects'][0]['geometry']['frame'].update(camera='guessed'),
                     lambda value: value['objects'][0]['geometry'].update(camera='guessed'),
                     lambda value: value['objects'][0]['geometry']['material'].update(pbr_roughness=.2),
                     lambda value: value['objects'][0]['geometry']['frame'].update(radius='1/0'),
                     lambda value: value['objects'][0]['geometry']['frame'].update(screen_right=[0, 0, 1]))
        for mutation in mutations:
            source = copy.deepcopy(base)
            mutation(source)
            with self.subTest(source=source), patch('scene_compiler.Canvas') as canvas:
                with self.assertRaises(ValueError):
                    SceneCompiler(registry=registry).compile(source)
                canvas.assert_not_called()

    def test_empirical_alpha_support_preserves_order_and_zero_terminal(self):
        source = ((0, 'F8FBFB', 7186), (24000, 'F8FBFB', 6324),
                  (55000, 'F8FBFB', 3018), (82000, 'F8FBFB', 719),
                  (100000, 'F8FBFB', 0))
        expected = ((0, 'F8FBFB', 7186), (16800, 'F8FBFB', 6324),
                    (38500, 'F8FBFB', 3018), (57400, 'F8FBFB', 719),
                    (70000, 'F8FBFB', 0), (100000, 'F8FBFB', 0))
        self.assertEqual(_rescale_alpha_stations(source, .70), expected)
        for invalid in (0, 1, float('nan'), True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                _rescale_alpha_stations(source, invalid)
        for malformed in (source[:-1], (*source[:-1], (100000, 'F8FBFB', 1000)),
                          (*source[:2], source[1], *source[3:])):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                _rescale_alpha_stations(malformed, .70)

    def test_production_alpha_support_is_frozen_counted_and_matches_v4_rule(self):
        frame=SphereFrame((100,100),31)
        material=SphereMaterial('metal','8F9EAF',roughness=.7,light_direction=(.9,-.2,.55))
        v2=prepare_sphere(frame,material)
        scaled=prepare_sphere(frame,replace(material,specular_alpha_support_scale=.70))
        self.assertEqual(_layer(v2,'specular').fill.stops,
            _layer(prepare_sphere(frame,replace(material,specular_alpha_support_scale=1.0)),'specular').fill.stops)
        for a,b in zip(v2.layers,scaled.layers):
            self.assertEqual(a.commands,b.commands)
            if a.role!='specular':self.assertEqual(a,b)
        self.assertEqual(scaled.cost.shapes,v2.cost.shapes)
        self.assertEqual(scaled.cost.commands,v2.cost.commands)
        self.assertEqual(scaled.cost.stops,v2.cost.stops+1)
        self.assertEqual(scaled.cost.work,v2.cost.work+1)
        canvas=Canvas();group=emit_sphere(canvas,'Production alpha70',scaled)
        shape=next(s for s in group.shapes if ' / specular-' in s.name)
        actual=tuple((round(p*1000),rgb,round(alpha*1000)) for p,rgb,alpha in _xml_stops(shape))
        old=tuple((round(p*1000),rgb,round(alpha*1000)) for p,rgb,alpha in _layer(v2,'specular').fill.stops)
        self.assertEqual(actual,_rescale_alpha_stations(old,.70))
        self.assertEqual(scaled.source['specular_alpha_support_scale'],.70)
        self.assertFalse(scaled.source['specular_alpha_support_semantics']['boundary_guarantee'])
        self.assertEqual(_metadata(group, True)['material']['specular_alpha_support_scale'],.70)
        with self.assertRaises(ValueError):
            prepare_sphere(frame,scaled.material,budget=replace(SphereBudget(),max_stops=v2.cost.stops))
        before=canvas.slide._element.xml
        with self.assertRaises(ValueError):
            emit_sphere(canvas,'Forged',replace(scaled,material=material))
        self.assertEqual(canvas.slide._element.xml,before)
        for bad in (0, -1, 1.01, True, math.nan, math.inf):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                replace(material,specular_alpha_support_scale=bad)
        for collapsed in (1e-6,.999999999):
            with self.subTest(collapsed=collapsed),self.assertRaisesRegex(ValueError,'native precision'):
                prepare_sphere(frame,replace(material,specular_alpha_support_scale=collapsed))

    def test_scene_adapter_resolves_explicit_alpha_support_expression(self):
        registry=register_sphere_material_scene(default_registry(),PreparedGeometry)
        scene={'schema_version':1,'page':{'width':300,'height':200},'parameters':{'support':.70},
            'objects':[{'id':'sphere','type':'sphere_material','geometry':{
                'frame':{'center':[100,100],'radius':31},
                'material':{'material':'metal','base_rgb':'8F9EAF','specular_alpha_support_scale':'support'}}}]}
        compiled=SceneCompiler(registry=registry).compile(scene)
        self.assertEqual(_metadata(compiled.objects['sphere'],True)['material']['specular_alpha_support_scale'],.70)

    def test_publication_fade_ab_is_paired_native_and_explicitly_limited(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'sphere-ab'
            manifest = build_complete_fade_ab(output)
            self.assertEqual(manifest['support_scale'], .70)
            self.assertIn('not a general boundary guarantee', manifest['support_scale_basis'])
            self.assertEqual(len(manifest['artifacts']), 2)
            self.assertTrue(output.is_dir())
            self.assertEqual(len(list(output.glob('*.pptx'))), 2)
            for page in manifest['artifacts']:
                self.assertEqual(page['saved_native_audit']['errors'], 0)
                self.assertEqual(page['saved_native_audit']['warnings'], 0)
                self.assertEqual(page['saved_native_audit']['media'], 0)
                self.assertEqual(page['saved_native_audit']['specular_support_candidates'], 6)
                self.assertEqual(len(page['materials']), 3)
                self.assertTrue(all(row['geometry_equal_after_translation'] for row in page['materials']))
                self.assertTrue(all(row['A_specular_commands'] == row['B_specular_commands']
                                    and row['A_specular_stops'] == row['B_specular_stops_before_override']
                                    and row['B_stops_after_override'] == row['B_specular_stops_before_override'] + 1
                                    for row in page['materials']))
                self.assertEqual(page['PowerPoint']['render'], 'not run')
            with self.assertRaises(FileExistsError):
                build_complete_fade_ab(output)


if __name__ == '__main__':
    unittest.main()
