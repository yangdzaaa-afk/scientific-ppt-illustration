# SPDX-License-Identifier: MIT
"""Analytic normals/curves, independent dense samples, budgets and native IO."""
from dataclasses import asdict,replace,FrozenInstanceError
from itertools import repeat
import math
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from smooth_surface import (RadiusTube,BentRibbon,SurfaceBudget,SurfaceTolerance,SurfaceError,SurfaceBudgetError,
    prepare_surface,emit_surface,draw_surface,_gradient_color)
from surface_shading import SurfaceStyle,shade,rgb
from spatial_geometry import Camera
from pptx_primitives import Canvas
from audit_pptx import audit
from pptx import Presentation


def power(c,t):return c[0]+3*(c[1]-c[0])*t+3*(c[2]-2*c[1]+c[0])*t*t+(c[3]-3*c[2]+3*c[1]-c[0])*t*t*t


def native_point(row0,row,t):
    controls=(row0,*tuple(zip(row[1::2],row[2::2])))
    return tuple(power(tuple(p[k] for p in controls),t) for k in range(2))


class SmoothSurfaceTests(unittest.TestCase):
    def setUp(self):self.camera=Camera(azimuth=0,elevation=0,origin=(600,315),scale=60)
    def surfaces(self):
        return (RadiusTube(8,(.8,.4,.4,.8)),RadiusTube(10,(.5,.8,.65,.45),center=(.3,.2,.1)),
            BentRibbon(((-4,0,0),(-2,0,2),(2,0,-2),(4,0,.3)),1.2),
            BentRibbon(((-4,.2,.2),(-1.7,.2,-1),(1.6,.2,1.5),(4,.2,.6)),.8))

    def test_frozen_plan_and_strict_finite_inputs(self):
        for value in (False,0,-1,float('nan'),float('inf')):
            with self.subTest(value=value),self.assertRaises(ValueError):RadiusTube(value,(1,1,1,1))
        for values in ((1,0,1,1),(1,1,float('inf'),1),repeat(1)):
            with self.assertRaises(ValueError):RadiusTube(5,values)
        with self.assertRaisesRegex(ValueError,'constant-Y'):BentRibbon(((0,0,0),(1,1,0),(2,0,0),(3,0,0)),1)
        for cls in (SurfaceBudget,SurfaceTolerance,SurfaceStyle):
            for key in ({SurfaceBudget:'max_patches',SurfaceTolerance:'screen_px',SurfaceStyle:'ambient'}[cls],):
                with self.assertRaises(ValueError):cls(**{key:True})
        prepared=prepare_surface(self.surfaces()[2],self.camera)
        with self.assertRaises(FrozenInstanceError):prepared.bounds=(0,0,1,1)
        self.assertEqual(asdict(prepared),asdict(prepare_surface(self.surfaces()[2],self.camera)))
        for t,v in ((float('nan'),0),(.5,float('inf')),(True,0),(-.1,0),(.5,1.1)):
            with self.assertRaises(ValueError):self.surfaces()[0].point(t,v)

    def test_domain_rejects_oblique_tube_perspective_fold_cusp_and_backface(self):
        for camera in (Camera('perspective'),replace(self.camera,azimuth=2),replace(self.camera,elevation=1)):
            with self.assertRaises(ValueError):prepare_surface(self.surfaces()[0],camera)
        for controls in (((0,0,0),(1,0,0),(-1,0,1),(2,0,0)),((0,0,0),(0,0,0),(1,0,1),(2,0,0))):
            with self.assertRaisesRegex(ValueError,'derivative'):prepare_surface(BentRibbon(controls,1),self.camera)
        with self.assertRaises(ValueError):prepare_surface(self.surfaces()[2],replace(self.camera,elevation=100))

    def test_analytic_boundaries_match_independent_power_basis_and_native_error_bound(self):
        for surface in self.surfaces():
            p=prepare_surface(surface,self.camera);evidence=dict(p.evidence)
            body=p.patches[0];worst=0.
            for i in range(1001):
                t=i/1000
                if isinstance(surface,RadiusTube):
                    r=power(surface.radii,t);x=surface.center[0]+surface.length*(t-.5)
                    expected=(600+60*x,315-60*(surface.center[1]+r))
                else:
                    x=power(tuple(p[0] for p in surface.controls),t);y=surface.controls[0][1]+surface.width/2
                    expected=(600+60*x,315-60*y)
                actual=native_point(body.native_commands[0][1:],body.native_commands[1],t)
                worst=max(worst,math.dist(expected,actual))
            self.assertLessEqual(worst,evidence['native_control_displacement_bound_px']+1e-9)
            self.assertLessEqual(evidence['contour_chord_error_bound_px'],p.tolerance.screen_px/2)
            self.assertGreater(len(p.section_parameters),2)
            self.assertLessEqual(evidence['seam_rgb_measured'],p.tolerance.seam_rgb)
            self.assertLessEqual(evidence['native_cut_endpoint_gap_measured_px'],.003)

    def test_normals_match_finite_difference_cross_product_and_lighting_direction(self):
        for surface in self.surfaces():
            for t in (.1,.4,.8):
                for v in (-.7,0,.6):
                    dt=tuple((b-a)/2e-6 for a,b in zip(surface.point(t-1e-6,v),surface.point(t+1e-6,v)))
                    dv=tuple((b-a)/2e-6 for a,b in zip(surface.point(t,v-1e-6),surface.point(t,v+1e-6)))
                    cross=(dt[1]*dv[2]-dt[2]*dv[1],dt[2]*dv[0]-dt[0]*dv[2],dt[0]*dv[1]-dt[1]*dv[0])
                    cross=tuple(c/math.hypot(*cross) for c in cross)
                    expected=surface.normal(t,v)
                    self.assertLess(math.dist(cross,expected),1e-8)
        style=SurfaceStyle(light=(0,1,1),specular=0)
        self.assertGreater(sum(shade((0,1,0),(0,0,1),style)),sum(shade((0,-1,0),(0,0,1),style)))

    def test_constant_radius_over_one_model_unit_and_translated_axis_are_supported(self):
        surface=RadiusTube(8,(2,2,2,2),center=(0,3,.5));prepared=prepare_surface(surface,self.camera)
        self.assertEqual(dict(prepared.evidence)['gradient_regions'],1)
        self.assertLess(dict(prepared.evidence)['shade_rgb_measured'],10)

    def test_dense_shading_grid_and_two_lights_and_publication_scales(self):
        for surface in (self.surfaces()[0],self.surfaces()[2]):
            for light in ((-.3,.65,1),(.45,-.6,.8)):
                for scale in (25,70):
                    prepared=prepare_surface(surface,replace(self.camera,scale=scale),style=SurfaceStyle(light=light))
                    patches=[p for p in prepared.patches if p.role=='front-gradient'];worst=0.
                    for i in range(199):
                        t=(i+.217)/199;p=next(p for p in patches if p.interval[0]<=t<=p.interval[1])
                        for j in range(65):
                            v=math.cos(math.pi*j/64)
                            actual=shade(surface.normal(t,v),self.camera.view_direction,prepared.style)
                            estimated=_gradient_color(p,prepared.camera.project(surface.point(t,v))[:2])
                            worst=max(worst,max(abs(a-b) for a,b in zip(actual,estimated)))
                    self.assertLessEqual(worst,prepared.tolerance.shade_rgb)

    def test_ribbon_oblique_camera_stays_injective_and_has_correct_projected_width(self):
        surface=self.surfaces()[2];camera=replace(self.camera,azimuth=12,elevation=24)
        prepared=prepare_surface(surface,camera)
        self.assertEqual(dict(prepared.evidence)['ends'],'open edges of zero-thickness ruled sheet')
        self.assertEqual(prepared.patches[-2].role,'start-edge')
        width=surface.width*camera.scale*math.cos(math.radians(camera.elevation))
        line=prepared.patches[-2].commands
        self.assertAlmostEqual(line[1][2]-line[0][2],width)

    def test_each_budget_failure_is_before_canvas_and_preserves_prior_object(self):
        surface=self.surfaces()[0];canvas=Canvas();prior=canvas.rect('Prior',0,0,10,10,'123456');xml=canvas.slide._element.xml
        for key in SurfaceBudget.__dataclass_fields__:
            value=2 if key=='max_stops' else 1
            with self.subTest(key=key),patch.object(canvas,'path',side_effect=AssertionError('must not emit')):
                with self.assertRaises(ValueError):draw_surface(canvas,'Reject',surface,self.camera,budget=SurfaceBudget(**{key:value}))
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_flat_mode_and_exact_native_costs_metadata_save_and_audit(self):
        for mode in ('flat','shaded'):
            result=prepare_surface(self.surfaces()[0],self.camera,style=SurfaceStyle(mode=mode))
            canvas=Canvas();group=emit_surface(canvas,'Surface',result)
            self.assertEqual(result.shape_count,len(group.shapes)+1)
            self.assertEqual(result.path_commands,len(group._element.xpath('.//a:path/*')))
            if mode=='flat':self.assertEqual(len(group._element.xpath('.//a:gradFill')),0)
            else:self.assertGreater(len(group._element.xpath('.//a:gradFill')),0)
            self.assertTrue(all('Surface / ' in s.name for s in group.shapes))
            with tempfile.TemporaryDirectory() as directory:
                path=Path(directory)/'surface.pptx';canvas.save(path)
                report=audit(path,require_native=True)
                self.assertEqual((report['errors'],report['warnings'],report['media_files']),([],[],[]))
                self.assertEqual(len(Presentation(path).slides[0].shapes[0].shapes),len(group.shapes))

    def test_path_and_group_injected_failures_restore_xml_and_identity(self):
        prepared=prepare_surface(self.surfaces()[0],self.camera)
        for operation in ('path','group'):
            canvas=Canvas();prior=canvas.rect('Prior',0,0,10,10,'123456');xml=canvas.slide._element.xml
            original=getattr(canvas,operation);count=0
            def fail(*args,**kwargs):
                nonlocal count
                shape=original(*args,**kwargs);count+=1
                if operation=='group' or count==3:raise RuntimeError('injected after mutation')
                return shape
            with patch.object(canvas,operation,side_effect=fail),self.assertRaises(RuntimeError):emit_surface(canvas,'Fail',prepared)
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_replaced_plan_cannot_emit_repeated_patches_or_commands_over_budget(self):
        prepared=prepare_surface(self.surfaces()[0],self.camera)
        first=prepared.patches[1]
        cases=(('repeated patches',replace(prepared,patches=prepared.patches*30),'shape'),
            ('repeated commands',replace(prepared,patches=(replace(first,commands=first.commands*500),)),'command'),
            ('lower shape cap',replace(prepared,budget=SurfaceBudget(max_shapes=prepared.shape_count-1)),'shape'),
            ('lower command cap',replace(prepared,budget=SurfaceBudget(max_commands=prepared.path_commands-1)),'command'),
            ('repeated stops',replace(prepared,patches=(replace(first,stops=first.stops*40),)),'stop'))
        for label,tampered,message in cases:
            canvas=Canvas();prior=canvas.rect('Prior',0,0,10,10,'123456');xml=canvas.slide._element.xml
            with self.subTest(label=label),patch.object(canvas,'path',wraps=canvas.path) as path_call,patch.object(canvas,'group',wraps=canvas.group) as group_call:
                with self.assertRaisesRegex(SurfaceBudgetError,message):emit_surface(canvas,'Tampered',tampered)
                path_call.assert_not_called();group_call.assert_not_called()
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_replaced_plan_full_replay_rejects_within_budget_changes_before_output(self):
        prepared=prepare_surface(self.surfaces()[0],self.camera);first=prepared.patches[1]
        cases=(replace(prepared,patches=prepared.patches+(first,)),
            replace(prepared,patches=(prepared.patches[0],replace(first,color='FFFFFF'),*prepared.patches[2:])),
            replace(prepared,patches=(prepared.patches[0],replace(first,native_commands=()),*prepared.patches[2:])),
            replace(prepared,outline_commands=()),replace(prepared,section_parameters=(0.,1.)),
            replace(prepared,bounds=(0.,0.,1.,1.)),replace(prepared,evidence=()),
            replace(prepared,surface=replace(prepared.surface,length=prepared.surface.length+1)),
            replace(prepared,camera=replace(prepared.camera,origin=(50,60))),
            replace(prepared,style=replace(prepared.style,base='FFFFFF')),
            replace(prepared,patches=list(prepared.patches)))
        for index,tampered in enumerate(cases):
            canvas=Canvas();prior=canvas.rect('Prior',0,0,10,10,'123456');xml=canvas.slide._element.xml
            with self.subTest(index=index),patch.object(canvas,'path',wraps=canvas.path) as path_call,patch.object(canvas,'group',wraps=canvas.group) as group_call:
                with self.assertRaises(SurfaceError):emit_surface(canvas,'Tampered',tampered)
                path_call.assert_not_called();group_call.assert_not_called()
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

        # Legitimate plans at their exact emitted shape/command limits still
        # pass replay and produce precisely those native costs.
        budget=SurfaceBudget(max_shapes=prepared.shape_count,max_commands=prepared.path_commands)
        canonical=prepare_surface(prepared.surface,self.camera,budget=budget)
        canvas=Canvas();group=emit_surface(canvas,'Canonical',canonical)
        self.assertEqual(len(group.shapes)+1,budget.max_shapes)
        self.assertEqual(len(group._element.xpath('.//a:path/*')),budget.max_commands)

    def test_six_complete_diagrams_dense_actual_ooxml_oracle_and_costs(self):
        from smooth_surface_cases import cases,dense_oracle,reference_mesh
        from build_smooth_surface_benchmark import draw
        for case in cases():
            with self.subTest(case=case['name']):
                diagram,components=draw(case)
                for name,prepared,group in components:
                    oracle=dense_oracle(prepared,group,nt=97,nv=49)
                    self.assertLessEqual(oracle['RGB_shader_error_measured'],prepared.tolerance.shade_rgb)
                    self.assertLessEqual(oracle['native_outline_paired_error_measured_px'],.002)
                mesh,cost=reference_mesh(components[0][1])
                self.assertLess(components[0][1].shape_count,mesh.shape_count)
                self.assertLessEqual(cost['circle_projected_chord_bound_px'],components[0][1].tolerance.screen_px/2+1e-9)
                with tempfile.TemporaryDirectory() as directory:
                    path=Path(directory)/'figure.pptx';diagram.canvas.save(path)
                    report=audit(path,require_native=True)
                    self.assertEqual((report['errors'],report['warnings'],report['media_files']),([],[],[]))

    def test_exact_budget_cost_boundaries_critical_features_and_hashseed(self):
        surface=self.surfaces()[0];prepared=prepare_surface(surface,self.camera)
        self.assertIn(.5,dict(prepared.evidence)['critical_radius_or_centerline_height_parameters'])
        for name,cost in (('max_shapes',prepared.shape_count),('max_commands',prepared.path_commands)):
            with self.assertRaises(SurfaceBudgetError):prepare_surface(surface,self.camera,budget=SurfaceBudget(**{name:cost-1}))
            self.assertEqual(prepare_surface(surface,self.camera,budget=SurfaceBudget(**{name:cost})).shape_count,prepared.shape_count)
        source="""import hashlib,json
from smooth_surface import *
from spatial_geometry import Camera
p=prepare_surface(RadiusTube(8,(.8,.4,.4,.8)),Camera(azimuth=0,elevation=0,origin=(600,315),scale=60))
print(hashlib.sha256(json.dumps(p.record(),sort_keys=True).encode()).hexdigest())
"""
        values=[]
        for seed in ('0','1','671'):
            env=dict(os.environ,PYTHONHASHSEED=seed,PYTHONPATH=str(ROOT/'scripts'))
            values.append(subprocess.check_output([sys.executable,'-B','-c',source],env=env,text=True))
        self.assertEqual(len(set(values)),1)


if __name__=='__main__':unittest.main()
