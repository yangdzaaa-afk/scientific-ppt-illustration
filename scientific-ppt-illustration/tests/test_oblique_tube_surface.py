# SPDX-License-Identifier: MIT
"""Independent silhouette, shading-plan, budget and Canvas transaction checks."""
from dataclasses import replace
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts')]
from oblique_tube_surface import (ObliqueTube,ObliqueTubeBudget,ObliqueTubeTolerance,
    TubeGradient,ObliqueTubeError,ObliqueTubeBudgetError,prepare_oblique_tube,emit_oblique_tube)
from spatial_geometry import Camera
from surface_shading import SurfaceStyle
from pptx_primitives import Canvas
from audit_pptx import audit
from pptx import Presentation


def independent_project(camera,point):
    """Separate expanded camera equations; never calls Camera.project/coordinates."""
    az=math.radians(camera.azimuth);el=math.radians(camera.elevation)
    x,y,z=point
    u=x*math.cos(az)-z*math.sin(az)
    v=x*math.sin(az)*math.sin(el)+z*math.cos(az)*math.sin(el)-y*math.cos(el)
    return camera.origin[0]+camera.scale*u,camera.origin[1]+camera.scale*v


def bezier(p0,row,t):
    p1,p2,p3=tuple(zip(row[1::2],row[2::2]))
    q=1-t
    return tuple(q**3*p0[k]+3*q*q*t*p1[k]+3*q*t*t*p2[k]+t**3*p3[k] for k in range(2))


def layer_boundary_samples(layer,steps=24):
    result=[];current=None
    for row in layer.commands:
        op=row[0]
        if op=='M':current=(row[1],row[2]);result.append(current)
        elif op=='L':current=(row[1],row[2]);result.append(current)
        elif op=='C':
            result.extend(bezier(current,row,i/steps) for i in range(1,steps+1))
            current=(row[-2],row[-1])
    return result


def visible_ring_mesh(tube,camera,na=361,nt=161):
    """Dense independent front-side mesh plus the front cap disk sample grid."""
    az=math.radians(camera.azimuth);el=math.radians(camera.elevation)
    view=(math.sin(az)*math.cos(el),math.sin(el),math.cos(az)*math.cos(el))
    vertices=[]
    for i in range(nt):
        t=i/(nt-1);r=tube.radius_start+(tube.radius_end-tube.radius_start)*t
        x,y,z=tube.center;x+=tube.length*(t-.5)
        for j in range(na):
            theta=2*math.pi*j/(na-1)
            n=(-tube.slope,math.cos(theta),math.sin(theta))
            if sum(a*b for a,b in zip(n,view))>=-1e-10:
                vertices.append(independent_project(camera,(x,y+r*math.cos(theta),z+r*math.sin(theta))))
    near=1 if view[0]>0 else 0;t=near;r=tube.radius_start+(tube.radius_end-tube.radius_start)*t
    x,y,z=tube.center;x+=tube.length*(t-.5)
    for ir in range(41):
        rho=ir/40*r
        for j in range(na-1):
            theta=2*math.pi*j/(na-1)
            vertices.append(independent_project(camera,(x,y+rho*math.cos(theta),z+rho*math.sin(theta))))
    return vertices


def plan_support_error(actual,reference,directions=720):
    worst=0.
    for i in range(directions):
        theta=2*math.pi*i/directions;axis=(math.cos(theta),math.sin(theta))
        a=max(p[0]*axis[0]+p[1]*axis[1] for p in actual)
        b=max(p[0]*axis[0]+p[1]*axis[1] for p in reference)
        worst=max(worst,abs(a-b))
    return worst


class ObliqueTubeTests(unittest.TestCase):
    def setUp(self):
        self.camera=Camera(azimuth=35,elevation=24,origin=(600,320),scale=58)
        self.tube=ObliqueTube(8,1.1,.72,center=(.15,.1,-.2))

    def test_analytic_tangent_generators_and_dense_independent_ring_mesh(self):
        prepared=prepare_oblique_tube(self.tube,self.camera)
        lo,hi=prepared.theta_visible
        self.assertAlmostEqual(self._normal_dot(lo),0.,places=12)
        self.assertAlmostEqual(self._normal_dot(hi),0.,places=12)
        side=[layer for layer in prepared.layers if layer.role.startswith('lateral-gradient')]
        self.assertGreaterEqual(len(side),12)
        self.assertTrue(all(type(layer.fill) is TubeGradient and len(layer.fill.stops)==3 for layer in side))
        self.assertEqual(prepared.layers[-1].role,'near-end-face')
        self.assertEqual(prepared.near_end,1)
        native=[]
        for layer in prepared.layers:
            native.extend(layer_boundary_samples(layer))
        mesh=visible_ring_mesh(self.tube,self.camera)
        error=plan_support_error(native,mesh)
        self.assertLess(error,.18,msg=f'dense visible ring mesh support error={error}')

    def test_one_degree_cap_arcs_and_exact_command_shape_budgets(self):
        # A steep but valid convex frustum makes the analytically visible side
        # interval narrow enough to fit the shared one-degree arc limit.
        tube=ObliqueTube(8,1,13.8)
        tolerance=ObliqueTubeTolerance(max_arc_degrees=1.)
        initial=prepare_oblique_tube(tube,self.camera,tolerance=tolerance)
        cap=initial.layers[-1]
        cubic_count=sum(row[0]=='C' for row in cap.commands)
        self.assertEqual(cubic_count,360)
        self.assertLessEqual(360./cubic_count,tolerance.max_arc_degrees+1e-12)
        exact=ObliqueTubeBudget(max_strips=initial.budget.max_strips,
            max_commands=initial.path_commands,max_shapes=initial.shape_count)
        accepted=prepare_oblique_tube(tube,self.camera,tolerance=tolerance,budget=exact)
        self.assertEqual(accepted.path_commands,exact.max_commands)
        self.assertEqual(accepted.shape_count,exact.max_shapes)
        with self.assertRaisesRegex(ObliqueTubeBudgetError,'command budget'):
            prepare_oblique_tube(tube,self.camera,tolerance=tolerance,
                budget=replace(exact,max_commands=exact.max_commands-1))
        with self.assertRaisesRegex(ObliqueTubeBudgetError,'shape budget'):
            prepare_oblique_tube(tube,self.camera,tolerance=tolerance,
                budget=replace(exact,max_shapes=exact.max_shapes-1))

    def _normal_dot(self,theta):
        az=math.radians(self.camera.azimuth);el=math.radians(self.camera.elevation)
        view=(math.sin(az)*math.cos(el),math.sin(el),math.cos(az)*math.cos(el))
        n=(-self.tube.slope,math.cos(theta),math.sin(theta))
        return sum(a*b for a,b in zip(n,view))

    def test_reflection_reverses_near_end_and_axisymmetric_cone_profiles(self):
        reflected=replace(self.camera,azimuth=-35)
        plan=prepare_oblique_tube(self.tube,reflected)
        self.assertEqual(plan.near_end,0)
        self.assertLess(plan.theta_visible[0],plan.theta_visible[1])
        for tube in (ObliqueTube(8,1,1),ObliqueTube(8,.45,1.3)):
            self.assertGreater(prepare_oblique_tube(tube,self.camera).shape_count,4)

    def test_rejects_perspective_edge_on_axial_and_taper_occluded_views(self):
        probes=(Camera('perspective'),Camera(azimuth=0,elevation=0),Camera(azimuth=90,elevation=0),
                Camera(azimuth=35,elevation=24))
        for camera in probes[:3]:
            with self.subTest(camera=camera),self.assertRaises(ObliqueTubeError):prepare_oblique_tube(self.tube,camera)
        steep=ObliqueTube(1,1,100)
        with self.assertRaisesRegex(ObliqueTubeError,'no stable lateral silhouette'):
            prepare_oblique_tube(steep,probes[-1])
        for value in (False,0,-1,float('nan'),float('inf')):
            with self.subTest(value=value),self.assertRaises(ValueError):ObliqueTube(value,1,1)

    def test_budget_and_exact_immutable_plan_replay_reject_before_canvas(self):
        with self.assertRaises(ObliqueTubeBudgetError):
            prepare_oblique_tube(self.tube,self.camera,budget=ObliqueTubeBudget(max_strips=4))
        for budget in (ObliqueTubeBudget(max_commands=2),ObliqueTubeBudget(max_shapes=3)):
            with self.assertRaises(ObliqueTubeBudgetError):prepare_oblique_tube(self.tube,self.camera,budget=budget)
        canvas=Canvas(1200,675);old=canvas.rect('Existing',20,20,50,30,'FFFFFF');tree=canvas.slide.shapes._spTree
        before=tuple(tree);prepared=prepare_oblique_tube(self.tube,self.camera)
        modified=replace(prepared,layers=(replace(prepared.layers[0],role='forged'),*prepared.layers[1:]))
        with self.assertRaisesRegex(ObliqueTubeError,'deterministic preparation'):
            emit_oblique_tube(canvas,'Bad',modified)
        gradient=prepared.layers[1].fill
        excessive=replace(prepared,layers=(prepared.layers[0],replace(prepared.layers[1],
            fill=TubeGradient(0,tuple((*gradient.stops,*gradient.stops)))),*prepared.layers[2:]))
        with self.assertRaisesRegex(ObliqueTubeBudgetError,'gradient stop budget'):
            emit_oblique_tube(canvas,'Bad',excessive)
        self.assertEqual(tuple(tree),before);self.assertIs(old._element,before[-1])

    def test_canvas_group_failure_rolls_back_only_new_elements_and_native_audit(self):
        canvas=Canvas(1200,675);old=canvas.rect('Existing',24,30,40,25,'F0F0F0')
        tree=canvas.slide.shapes._spTree;before=tuple(tree);prepared=prepare_oblique_tube(self.tube,self.camera)
        with patch.object(canvas,'group',side_effect=RuntimeError('injected grouping failure')):
            with self.assertRaisesRegex(RuntimeError,'injected'):emit_oblique_tube(canvas,'Tube',prepared)
        self.assertEqual(tuple(tree),before);self.assertIs(old._element,before[-1])
        group=emit_oblique_tube(canvas,'Tube',prepared)
        self.assertEqual(group.name,'Tube')
        self.assertEqual(len(group.shapes),prepared.shape_count)
        self.assertGreater(len(group._element.xpath('.//a:gradFill')),0)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'tube.pptx';canvas.save(path)
            report=audit(path,require_native=True)
            self.assertEqual((report['errors'],report['warnings'],report['media_files']),( [],[],[]))
            self.assertEqual(len(Presentation(path).slides),1)


if __name__=='__main__':unittest.main()
