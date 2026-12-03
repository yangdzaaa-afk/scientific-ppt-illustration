# SPDX-License-Identifier: MIT
"""Independent analytic/finite-difference and serialized native anchor oracles."""
from dataclasses import replace
from itertools import repeat
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from material_compiler import GeometryFrame
from oblique_tube_surface import ObliqueTube
from smooth_surface import RadiusTube, BentRibbon
from spatial_geometry import Camera, transform_points
from surface_coordinates import (SurfaceMap, CoordinatePose, CoordinateBudget, CoordinateError,
                                 CoordinateSingularity, CoordinateBudgetError)


def norm(p):
    return math.sqrt(sum(x*x for x in p))


def power(c, t):
    return c[0]+3*(c[1]-c[0])*t+3*(c[2]-2*c[1]+c[0])*t*t+(c[3]-3*c[2]+3*c[1]-c[0])*t*t*t


def independent_point(g, u, v):
    """Power basis/trigonometry, without production map/source point helpers."""
    if type(g) is GeometryFrame:
        w, h = g.size
        if g.kind == 'plane':
            p = (w*(u-.5), h*(v-.5), 0)
        elif g.kind == 'cylinder_side':
            p = (w/2*math.sin(math.pi*(u-.5)), h*(v-.5), w/2*math.cos(math.pi*(u-.5)))
        else:
            a, b = 2*math.pi*(u-.5), math.pi*(v-.5)
            p = (w/2*math.sin(a)*math.cos(b), w/2*math.sin(b), w/2*math.cos(a)*math.cos(b))
        a = math.radians(g.rotation_deg)
        return (g.center[0]+p[0]*math.cos(a)-p[1]*math.sin(a),
                g.center[1]+p[0]*math.sin(a)+p[1]*math.cos(a), p[2])
    if type(g) is BentRibbon:
        return tuple(power(tuple(p[i] for p in g.controls), u)+(g.width*(v-.5) if i == 1 else 0) for i in range(3))
    if type(g) is RadiusTube:
        r, a = power(g.radii, u), math.pi*(v-.5)
        return (g.center[0]+g.length*(u-.5), g.center[1]+r*math.sin(a), g.center[2]+r*math.cos(a))
    r, a = g.radius_start+(g.radius_end-g.radius_start)*u, 2*math.pi*v
    return (g.center[0]+g.length*(u-.5), g.center[1]+r*math.cos(a), g.center[2]+r*math.sin(a))


class SurfaceCoordinateTests(unittest.TestCase):
    def maps(self):
        frames = [GeometryFrame(kind, (8, -5), (12, 12) if kind == 'sphere' else (12, 8), rotation_deg=27)
                  for kind in ('plane', 'cylinder_side', 'sphere')]
        surfaces = [RadiusTube(9, (.6, 1.2, .4, .9), center=(.2, -.1, .3)),
                    BentRibbon(((-4, .2, .1), (-2, .2, 2), (1.5, .2, -1), (4, .2, .4)), 1.3),
                    ObliqueTube(8, .6, 1.2, center=(.3, -.2, .1))]
        return tuple(SurfaceMap(g) for g in frames)+tuple(SurfaceMap(g, Camera(azimuth=34, elevation=23, scale=61, origin=(600, 325))) for g in surfaces)

    def assertVector(self, a, b, tolerance=1e-8):
        self.assertLessEqual(norm(tuple(x-y for x, y in zip(a, b))), tolerance, (a, b))

    def test_analytic_points_and_source_parameter_correspondence(self):
        for mapping in self.maps():
            g = mapping.geometry
            for u in (0., .137, .5, .873, 1.):
                for v in (0., .113, .5, .917, 1.):
                    s = mapping.evaluate(u, v, allow_singular=True)
                    self.assertVector(s.world, independent_point(g, s.u, s.v))
                    if type(g) is RadiusTube:
                        self.assertVector(s.world, g.point(u, math.sin(math.pi*(v-.5))))
                        self.assertVector(s.normal, g.normal(u, math.sin(math.pi*(v-.5))))
                    elif type(g) is BentRibbon:
                        self.assertVector(s.world, g.point(u, 2*v-1))
                        self.assertVector(s.normal, g.normal(u, 2*v-1))
                    elif type(g) is ObliqueTube:
                        self.assertVector(s.world, g.point(u, 2*math.pi*s.v))
                        self.assertVector(s.normal, g.normal(2*math.pi*s.v))

    def test_independent_centered_difference_frames_and_orientation(self):
        h = 1e-6
        for mapping in self.maps():
            for u in (.07, .31, .63, .94):
                for v in (.05, .28, .72, .95):
                    s = mapping.evaluate(u, v)
                    for axis, derivative in ((0, s.du), (1, s.dv)):
                        a, b = [u, v], [u, v]
                        a[axis] -= h; b[axis] += h
                        pa, pb = independent_point(mapping.geometry, *a), independent_point(mapping.geometry, *b)
                        numeric = tuple((y-x)/(2*h) for x, y in zip(pa, pb))
                        self.assertVector(derivative, numeric, 2e-7)
                    for tangent in (s.du, s.dv):
                        self.assertAlmostEqual(sum(x*y for x, y in zip(s.normal, tangent))/norm(tangent), 0, delta=2e-12)
                    for vector in (s.normal, s.frame_u, s.frame_v):
                        self.assertAlmostEqual(norm(vector), 1, delta=2e-12)
                    cross = (s.frame_u[1]*s.frame_v[2]-s.frame_u[2]*s.frame_v[1],
                             s.frame_u[2]*s.frame_v[0]-s.frame_u[0]*s.frame_v[2],
                             s.frame_u[0]*s.frame_v[1]-s.frame_u[1]*s.frame_v[0])
                    self.assertVector(cross, s.normal, 2e-12)

    def test_world_inverse_two_poses_and_three_cameras(self):
        for base in self.maps():
            for pose in (CoordinatePose(), CoordinatePose((2, -3, 5), (21, -35, 63), 1.7)):
                for camera in (None, Camera(azimuth=0, elevation=0), Camera(azimuth=-55, elevation=37, scale=7, origin=(-5, 13))):
                    if camera is None and type(base.geometry) is not GeometryFrame:
                        continue
                    mapping = SurfaceMap(base.geometry, camera, pose)
                    for u, v in ((0., .2), (.123, .789), (.7, .61), (1., .4), (.3, 0.), (.3, 1.)):
                        if type(base.geometry) is GeometryFrame and base.geometry.kind == 'sphere' and v in (0, 1):
                            continue
                        s = mapping.evaluate(u, v)
                        expected = transform_points((independent_point(base.geometry, s.u, s.v),), rotation=pose.rotation,
                                                    scale=pose.scale, translation=pose.translation)[0]
                        self.assertVector(s.world, expected, 3e-12)
                        inverse = mapping.inverse_world(s.world)
                        self.assertVector(mapping.point(inverse.u, inverse.v), s.world, 1e-8)
                        self.assertAlmostEqual(inverse.u, s.u, delta=1e-11)
                        self.assertAlmostEqual(inverse.v, s.v, delta=1e-11)
                        self.assertLessEqual(inverse.world_residual, 1e-7)

    def test_small_pose_scale_boundary_roundtrip_and_distinct_outside_reject(self):
        geometry = GeometryFrame('plane',(0,0),(100,80))
        camera = Camera(azimuth=0,elevation=0,scale=1e6,origin=(-9999400,10000325))
        mapping = SurfaceMap(geometry,camera,CoordinatePose((10,10,0),scale=1e-6))
        sample = mapping.evaluate(.3,0.)
        self.assertEqual(sample.projected,(580.,365.))
        inverse = mapping.inverse_world(sample.world)
        self.assertEqual(inverse.v,0.)
        self.assertEqual(inverse.world_residual,0.)
        # This point is close enough for the residual tolerance but clearly
        # outside the chart; world_tolerance must not become a domain epsilon.
        for outside in ((sample.world[0],sample.world[1]-1e-10,0.),
                        mapping.pose.point((-50-1e-4,0,0))):
            with self.assertRaises(CoordinateError):mapping.inverse_world(outside,world_tolerance=1e-2)
        for scale in (1e-6,1e-3,1.,1e3):
            for translation in ((0,0,0),(10,10,0),(-100,30,2)):
                equivalent = SurfaceMap(geometry,pose=CoordinatePose(translation,scale=scale))
                for u,v in ((0.,.3),(1.,.7),(.3,0.),(.7,1.)):
                    point = equivalent.point(u,v)
                    recovered = equivalent.inverse_world(point)
                    self.assertVector(equivalent.point(recovered.u,recovered.v),point,1e-10)
                    self.assertAlmostEqual(recovered.u,u,delta=1e-8)
                    self.assertAlmostEqual(recovered.v,v,delta=1e-8)

    def test_plane_normal_translation_does_not_widen_uv_roundoff(self):
        camera = Camera(azimuth=0,elevation=0,scale=1e9,origin=(600,325))
        for roll in (0.,27.,-38.):
            geometry = GeometryFrame('plane',(0,0),(.1,.1),rotation_deg=roll)
            reference = SurfaceMap(geometry,camera,CoordinatePose(scale=1e-6))
            for z in (0.,1e8,-1e8):
                mapping = SurfaceMap(geometry,camera,CoordinatePose((0,0,z),scale=1e-6))
                for u,v in ((0.,.5),(1.,.5),(.3,0.),(.7,1.)):
                    sample = mapping.evaluate(u,v)
                    self.assertEqual(sample.projected,reference.evaluate(u,v).projected)
                    recovered = mapping.inverse_world(sample.world)
                    self.assertAlmostEqual(recovered.u,u,delta=1e-12)
                    self.assertAlmostEqual(recovered.v,v,delta=1e-12)
                    self.assertVector(mapping.point(recovered.u,recovered.v),sample.world,1e-18)
                    if roll == 0. and u == 0.:
                        self.assertEqual(sample.projected,(550.,325.))
                boundary = mapping.evaluate(0.,.5)
                outside = tuple(p-1e-3*d for p,d in zip(boundary.world,boundary.du))
                with self.assertRaises(CoordinateError):mapping.inverse_world(outside,world_tolerance=1e-2)

    def test_ribbon_domain_is_invariant_under_compensated_source_translation(self):
        camera = Camera(scale=5e8,origin=(600,325))
        for shift in (0.,1000.,-1000.):
            geometry = BentRibbon(tuple((shift+x,0,0) for x in (0,1e-7,2e-7,3e-7)),1e-6)
            mapping = SurfaceMap(geometry,camera,CoordinatePose((-shift,0,0)))
            for outside in ((-9e-10,0,0),(-9e-10,2e-7,0),
                            (mapping.point(1.,.5)[0]+9e-10,0,0)):
                with self.assertRaises(CoordinateError):mapping.inverse_world(outside)
                with self.assertRaises(CoordinateError):mapping.inverse_world(outside,world_tolerance=1e-2)
            for u,v in ((0.,.5),(0.,.2),(1.,.5),(1.,.8)):
                point = mapping.point(u,v)
                recovered = mapping.inverse_world(point)
                self.assertEqual(recovered.u,u)
                self.assertVector(mapping.point(recovered.u,recovered.v),point,1e-12)
        # A large unrelated Y coordinate must not widen the X-domain guard.
        for shift in (0.,1000.):
            geometry = BentRibbon(tuple((shift+x,0,0) for x in (0,1e-7,2e-7,3e-7)),1e-6)
            mapping = SurfaceMap(geometry,Camera(scale=1),CoordinatePose((-shift,1e4,0)))
            with self.assertRaises(CoordinateError):mapping.inverse_world((-9e-12,1e4,0))

    def test_unresolved_endpoint_domain_refuses_instead_of_snapping(self):
        # At this source origin, the axis span is comparable to a few ULPs.
        # The inverse translation rounds an observable negative world x to the
        # exact local lower endpoint. A tolerance-only clamp would hide it.
        shift = 99999.
        geometry = BentRibbon(tuple((shift+x,0,0) for x in (0,1.1e-9,2.2e-9,3.3e-9)),1e-6)
        mapping = SurfaceMap(geometry,Camera(scale=5e8,origin=(600,325)),CoordinatePose((-shift,0,0)))
        with self.assertRaises(CoordinateError):mapping.inverse_world((-3e-12,0,0))
        collapsed = SurfaceMap(GeometryFrame('plane',(0,0),(.1,.1)),
                               pose=CoordinatePose((1e8,1e8,0),scale=1e-6))
        with self.assertRaises(CoordinateSingularity):collapsed.inverse_world(collapsed.point(0.,.5))

    def test_explicit_projection_and_derivative_jacobian(self):
        for base in self.maps():
            for camera in (Camera(azimuth=0, elevation=0, origin=(20, 30), scale=2),
                           Camera(azimuth=41, elevation=-28, origin=(500, 400), scale=13)):
                mapping = SurfaceMap(base.geometry, camera)
                s = mapping.evaluate(.31, .63)
                a, e = map(math.radians, (camera.azimuth, camera.elevation))
                x, y, z = s.world
                expected = (camera.origin[0]+camera.scale*(x*math.cos(a)-z*math.sin(a)),
                            camera.origin[1]+camera.scale*(x*math.sin(a)*math.sin(e)+z*math.cos(a)*math.sin(e)-y*math.cos(e)))
                self.assertVector(s.projected, expected, 2e-12)
                for axis, derivative in ((0, s.projected_du), (1, s.projected_dv)):
                    uv = [.31, .63]; uv[axis] += 1e-6
                    b = mapping.evaluate(*uv).projected
                    uv[axis] -= 2e-6
                    a = mapping.evaluate(*uv).projected
                    self.assertVector(derivative, tuple((y-x)/2e-6 for x, y in zip(a, b)), 1e-6)

    def test_pose_transforms_normal_and_derivatives_without_translation_leak(self):
        pose = CoordinatePose((110,-230,175),(32,-27,71),2.6)
        for base in self.maps():
            moved = replace(base,pose=pose)
            s, original = moved.evaluate(.31,.63), base.evaluate(.31,.63)
            expected = transform_points((original.normal,),rotation=pose.rotation)[0]
            self.assertVector(s.normal,expected,1e-12)
            for key in ('du','dv'):
                expected = transform_points((getattr(original,key),),rotation=pose.rotation,scale=pose.scale)[0]
                self.assertVector(getattr(s,key),expected,1e-11)
            for axis, derivative in ((0,s.du),(1,s.dv)):
                uv = [.31,.63];uv[axis] += 1e-6
                b = transform_points((independent_point(base.geometry,*uv),),rotation=pose.rotation,scale=pose.scale,translation=pose.translation)[0]
                uv[axis] -= 2e-6
                a = transform_points((independent_point(base.geometry,*uv),),rotation=pose.rotation,scale=pose.scale,translation=pose.translation)[0]
                self.assertVector(derivative,tuple((y-x)/2e-6 for x,y in zip(a,b)),3e-7)

    def test_seams_wrap_and_nonperiodic_rejection(self):
        sphere = self.maps()[2]
        for u in (-2.125, -.125, 1.875, 10.875):
            self.assertVector(sphere.point(u, .3, wrap=True), sphere.point(.875, .3))
            with self.assertRaises(CoordinateError):sphere.evaluate(u, .3)
        for mapping, pairs in ((sphere, ((0., .3), (1., .3))), (self.maps()[-1], ((.3, 0.), (.3, 1.)))):
            a, b = (mapping.evaluate(*p) for p in pairs)
            self.assertVector(a.world, b.world, 0)
            self.assertVector(a.normal, b.normal, 0)
            self.assertTrue(a.periodic_seam and b.periodic_seam)
        for mapping in (self.maps()[0], self.maps()[1], self.maps()[3], self.maps()[4]):
            with self.assertRaises(CoordinateError):mapping.evaluate(.3, .4, wrap=True)
        with self.assertRaises(CoordinateError):sphere.evaluate(.5, 1.1, wrap=True)

    def test_poles_are_points_and_normals_but_never_arbitrary_frames(self):
        mapping = self.maps()[2]
        for v in (0., 1.):
            points = [mapping.point(u, v) for u in (0., .17, .5, 1.)]
            for p in points:self.assertVector(p, points[0], 0)
            with self.assertRaises(CoordinateSingularity):mapping.evaluate(.4, v)
            sample = mapping.evaluate(.4, v, allow_singular=True)
            self.assertEqual(sample.singularities, ('sphere-pole',))
            self.assertIsNone(sample.frame_u);self.assertIsNone(sample.frame_v)
            self.assertEqual(sample.du, (0., 0., 0.))
            with self.assertRaises(CoordinateSingularity):mapping.inverse_world(sample.world)
        for v in (1e-8, 1-1e-8):
            self.assertIsNotNone(mapping.evaluate(.4, v).frame_u)

    def test_projection_rank_and_facing_are_separate_from_world_regularity(self):
        cylinder = SurfaceMap(GeometryFrame('cylinder_side', (0, 0), (12, 8)))
        self.assertEqual(cylinder.evaluate(.5, .5).facing, 'front')
        for u in (0., 1.):
            s = cylinder.evaluate(u, .5)
            self.assertTrue(s.projection_singular)
            self.assertEqual(s.facing, 'tangent')
            self.assertIsNotNone(s.frame_u)
        sphere = SurfaceMap(GeometryFrame('sphere', (0, 0), (12, 12)))
        self.assertEqual(sphere.evaluate(.5, .5).facing, 'front')
        self.assertEqual(sphere.evaluate(0., .5).facing, 'back')

    def test_offsurface_and_outside_domain_inverse_rejection(self):
        for mapping in self.maps():
            s = mapping.evaluate(.42, .62)
            off = tuple(x+.1*n for x, n in zip(s.world, s.normal))
            with self.assertRaises(CoordinateError):mapping.inverse_world(off)
            with self.assertRaises(CoordinateError):mapping.evaluate(-.01, .5)
        tube = self.maps()[3]
        p = list(tube.evaluate(.4, .4).world);p[0] += 100
        with self.assertRaises(CoordinateError):tube.inverse_world(tuple(p))

    def test_budget_preflight_and_ribbon_inverse_exhaustion(self):
        mapping = SurfaceMap(self.maps()[0].geometry, budget=CoordinateBudget(max_samples=2, max_candidates=1))
        with patch.object(SurfaceMap, 'evaluate', side_effect=AssertionError('must preflight')):
            with self.assertRaises(CoordinateBudgetError):mapping.sample_many(((.1,.2),)*3)
            with self.assertRaises(CoordinateBudgetError):mapping.sample_grid((.1,.2), (.3,.4))
            with self.assertRaises(CoordinateBudgetError):mapping.pick_projected((0,0), ((.1,.2),)*2, max_distance_px=100)
        self.assertEqual(len(mapping.sample_many(((.1,.2),(.3,.4)))), 2)
        for value in (repeat((.1,.2)), iter(())):
            with self.assertRaises(CoordinateBudgetError):mapping.sample_many(value)
        ribbon = replace(self.maps()[4], budget=CoordinateBudget(max_inverse_iterations=2))
        with self.assertRaises(CoordinateBudgetError):ribbon.inverse_world(ribbon.point(.372, .61))
        self.assertEqual(ribbon.inverse_world(ribbon.point(0., .61)).iterations, 0)
        for key, value in (('max_samples',4097),('max_candidates',257),('max_inverse_iterations',65),('max_samples',True)):
            with self.assertRaises(CoordinateBudgetError):CoordinateBudget(**{key:value})

    def test_discrete_candidate_lookup_ties_and_radius(self):
        mapping = self.maps()[0]
        p = mapping.evaluate(.42, .62).projected
        result = mapping.pick_projected((p[0]+.1,p[1]), ((.1,.2),(.42,.62),(.7,.8)), max_distance_px=.11)
        self.assertEqual(result.candidate_index, 1)
        self.assertAlmostEqual(result.distance_px, .1)
        with self.assertRaises(CoordinateError):mapping.pick_projected(p, ((.1,.2),), max_distance_px=.01)
        with self.assertRaises(CoordinateSingularity):mapping.pick_projected(p, ((.42,.62),(.42,.62)), max_distance_px=1)
        sphere = self.maps()[2]
        s = sphere.evaluate(0., .5)
        with self.assertRaises(CoordinateSingularity):sphere.pick_projected(s.projected, ((0.,.5),(1.,.5)), max_distance_px=1)
        # Distinct front/back world points have the same orthographic image.
        front = sphere.evaluate(.5,.5)
        with self.assertRaises(CoordinateSingularity):sphere.pick_projected(front.projected, ((.5,.5),(0.,.5)), max_distance_px=1)

    def test_strict_inputs_pose_camera_and_unsupported_geometry(self):
        for value in (True, float('nan'), float('inf'), '1'):
            with self.assertRaises(CoordinateError):self.maps()[0].evaluate(value, .5)
            with self.assertRaises(CoordinateError):CoordinatePose(scale=value)
        for scale in (0, -1):
            with self.assertRaises(CoordinateError):CoordinatePose(scale=scale)
        with self.assertRaises(CoordinateError):SurfaceMap({'kind':'sphere'})
        with self.assertRaises(CoordinateError):SurfaceMap(self.maps()[3].geometry)
        with self.assertRaises(CoordinateError):SurfaceMap(self.maps()[0].geometry, Camera(projection='perspective'))
        bad_camera = Camera();object.__setattr__(bad_camera, 'azimuth', True)
        with self.assertRaises(CoordinateError):SurfaceMap(self.maps()[0].geometry, bad_camera)
        with self.assertRaises(CoordinateError):SurfaceMap(BentRibbon(((0,0,0),(2,0,1),(1,0,2),(4,0,0)),1), Camera())
        with self.assertRaises(CoordinateError):self.maps()[0].evaluate(.3, .4, allow_singular=1)
        with self.assertRaises(CoordinateError):self.maps()[0].evaluate(.3, .4, wrap=1)
        bad = CoordinatePose();object.__setattr__(bad, 'scale', -1)
        with self.assertRaises(CoordinateError):SurfaceMap(self.maps()[0].geometry, pose=bad)

    def test_benchmark_native_coordinate_and_relation_oracles(self):
        from build_surface_coordinate_benchmark import build
        from surface_coordinate_cases import cases
        with tempfile.TemporaryDirectory() as tmp:
            report = build(Path(tmp)/'delivery')
            self.assertEqual(len(report['artifacts']), 6)
            self.assertGreaterEqual(report['anchor_count'], 36)
            self.assertLessEqual(report['maximum_native_anchor_error_px'], 1e-3)
            self.assertLessEqual(report['maximum_native_marker_error_px'], 1e-4)
            self.assertEqual(report['PowerPoint_render'], 'not run')
            self.assertEqual({c['kind'] for c in cases()}, {'catalysis','biointerface','flexible-device'})
            for artifact in report['artifacts']:
                self.assertEqual(artifact['native_audit'], {'errors':0,'warnings':0,'media':0})
            with self.assertRaises(FileExistsError):build(Path(tmp)/'delivery')


if __name__ == '__main__':
    unittest.main()
