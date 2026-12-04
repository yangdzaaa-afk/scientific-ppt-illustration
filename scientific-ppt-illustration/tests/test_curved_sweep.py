# SPDX-License-Identifier: MIT
"""Independent source/OOXML tests; no rendered-appearance qualification."""
import copy
from dataclasses import asdict, replace, FrozenInstanceError
from itertools import repeat
import json
from math import pi, sqrt
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from curved_sweep import (CurvedSweep,SweepAppearance,SweepTolerance,SweepBudget,
                          prepare_curved_sweep,emit_curved_sweep,surface_point)
from curved_sweep_cases import cases,source_mesh,spine_sample
from build_curved_sweep_benchmark import saved_oracle,source_surface,build,decode_path
from pptx_primitives import Canvas
from audit_pptx import audit
from spatial_geometry import Camera
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_curved_sweep import register_curved_sweep_scene


class CurvedSweepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=cases()
        cls.plans=tuple(prepare_curved_sweep(c['sweep'],c['camera'],appearance=c['appearance']) for c in cls.rows)

    def test_three_concepts_two_variants_saved_geometry_normal_color_oracle(self):
        with tempfile.TemporaryDirectory() as directory:
            for case,plan in zip(self.rows,self.plans):
                with self.subTest(case=case['id']):
                    canvas=Canvas();group=emit_curved_sweep(canvas,case['id'],plan)
                    path=Path(directory)/(case['id']+'.pptx');canvas.save(path)
                    native=audit(path,require_native=True)
                    self.assertFalse(native['errors']);self.assertFalse(native['warnings']);self.assertFalse(native['media_files'])
                    result=saved_oracle(path,plan,case['id'])
                    self.assertLess(result['measured_saved_silhouette_px'],.082)
                    self.assertLess(result['independent_source_silhouette_n_dot_view_max'],1e-12)
                    self.assertEqual(result['commands'],plan.cost.commands)
                    self.assertEqual(result['stops'],plan.cost.stops)
                    self.assertTrue(any(s.name.startswith(case['id']+' / continuous-side') for s in group.shapes))

    def test_world_normals_endpoints_and_reflected_or_rotated_plane_sources(self):
        sweep=self.rows[0]['sweep'];camera=self.rows[0]['camera']
        for transformed in (sweep,replace(sweep,plane_u=(-1,0,0)),
                            replace(sweep,plane_origin=(1,2,3),plane_u=(0,1,0),plane_v=(-1,0,0))):
            for t in (0,.13,.5,.81,1):
                for phi in (-pi/2,-.9,0,.8,pi/2):
                    world,normal,point=surface_point(transformed,camera,0,t,phi)
                    expected,native_n,screen,tangent=source_surface(transformed,camera,0,t,phi)
                    self.assertLess(max(abs(x-y) for x,y in zip(world,expected)),1e-12)
                    self.assertLess(max(abs(x-y) for x,y in zip(point,screen)),1e-10)
                    self.assertLess(abs(sum(x*y for x,y in zip(normal,tangent))),1e-12)
                    self.assertLess(abs(sum(x*x for x in normal)-1),1e-12)
            plan=prepare_curved_sweep(transformed,camera)
            self.assertEqual(dict(plan.anchors)['start'],camera.project(spine_sample(transformed,0,0)[0])[:2])

    def test_mesh_reference_is_same_raw_source_and_explicitly_discrete(self):
        sweep=self.rows[0]['sweep'];mesh=source_mesh(sweep,longitudinal=24,radial=12)
        self.assertEqual(len(mesh.vertices),25*12+2)
        for ring,t in ((0,0),(12,.5),(24,1)):
            center,tangent,_,_=spine_sample(sweep,0,t)
            for p in mesh.vertices[ring*12:ring*12+12]:
                radial=tuple(a-b for a,b in zip(p,center))
                self.assertAlmostEqual(sqrt(sum(x*x for x in radial)),sweep.radius)
                self.assertAlmostEqual(sum(x*y for x,y in zip(radial,tangent)),0)
        for kwargs in ({'radial':2},{'longitudinal':False},{'radial':1000}):
            with self.assertRaises(ValueError):source_mesh(sweep,**kwargs)

    def test_curvature_bound_and_finite_measured_targets_are_distinct(self):
        for plan in self.plans:
            self.assertLessEqual(plan.evidence['curvature_ratio_conservative_bound'],.35)
            self.assertLessEqual(plan.evidence['measured_fit_contour_px'],plan.tolerance.contour_px)
            self.assertLessEqual(plan.evidence['measured_fit_color_rgb'],plan.tolerance.color_rgb)
            self.assertLessEqual(plan.evidence['measured_interface_rgb'],plan.tolerance.seam_rgb)
            self.assertIn('no general self-occlusion proof',plan.evidence['visibility_guard'])
        # Dense independent curvature measurement stays below the conservative bound.
        s=self.rows[0]['sweep'];bound=self.plans[0].evidence['curvature_ratio_conservative_bound']
        c=s.cubics[0]
        for j in range(201):
            t=j/200;u=1-t
            d=[3*(u*u*(c[1][k]-c[0][k])+2*u*t*(c[2][k]-c[1][k])+t*t*(c[3][k]-c[2][k])) for k in (0,1)]
            a=[6*(u*(c[2][k]-2*c[1][k]+c[0][k])+t*(c[3][k]-2*c[2][k]+c[1][k])) for k in (0,1)]
            ratio=s.radius*abs(d[0]*a[1]-d[1]*a[0])/(sum(x*x for x in d)**1.5)
            self.assertLessEqual(ratio,bound+1e-12)

    def test_frozen_records_replay_tamper_before_canvas_and_budget_costs(self):
        plan=self.plans[0];canvas=Canvas();note=canvas.text('Kept','original',1,1,100,20)
        before=canvas.slide._element.xml
        for forged in (replace(plan,cost=replace(plan.cost,stops=0)),
                       replace(plan,appearance=replace(plan.appearance,light=(1,1,1))),
                       replace(plan,layers=plan.layers[1:])):
            with patch.object(canvas,'path',wraps=canvas.path) as path,self.assertRaises(ValueError):
                emit_curved_sweep(canvas,'Rejected',forged)
            path.assert_not_called();self.assertEqual(canvas.slide._element.xml,before)
            self.assertIs(canvas.slide.shapes[0]._element,note._element)
        with self.assertRaises(FrozenInstanceError):plan.cost=replace(plan.cost,stops=0)
        record=plan.record();record['sweep']['radius']=999;self.assertNotEqual(record,plan.record())
        for field in ('shapes','commands','stops','patches','work'):
            budget=replace(plan.budget,**{'max_'+field:getattr(plan.cost,field)-1})
            with self.subTest(field=field),self.assertRaises(ValueError):
                prepare_curved_sweep(plan.sweep,plan.camera,appearance=plan.appearance,budget=budget)
        tight=SweepBudget(**{'max_'+k:v for k,v in asdict(plan.cost).items()})
        self.assertEqual(prepare_curved_sweep(plan.sweep,plan.camera,appearance=plan.appearance,budget=tight).cost,plan.cost)

    def test_existing_recursive_node_identity_xml_order_and_failed_emission(self):
        plan=self.plans[0]
        for mode in ('success','reorder','group-child','raise-after-group'):
            canvas=Canvas();rear=canvas.rect('Rear',1,1,20,20,'123456');front=canvas.rect('Front',4,4,20,20,'654321')
            old=canvas.group('Existing',[rear,front]);before=canvas.slide._element.xml
            nodes=(old._element,rear._element,front._element)
            if mode=='success':
                emit_curved_sweep(canvas,'Sweep',plan)
                self.assertIs(canvas.slide.shapes[0]._element,nodes[0]);self.assertEqual(rear.name,'Rear')
                continue
            if mode=='raise-after-group':
                real=canvas.group
                def broken(*args,**kwargs):real(*args,**kwargs);raise RuntimeError('after group')
                injection=patch.object(canvas,'group',side_effect=broken)
            else:
                real=canvas.path;calls=[]
                def broken(*args,**kwargs):
                    value=real(*args,**kwargs)
                    if not calls:
                        parent=rear._element.getparent();parent.insert(parent.index(rear._element),front._element)
                        if mode=='group-child':old.name='mutation';rear.name='mutation';raise RuntimeError('child')
                    calls.append(value);return value
                injection=patch.object(canvas,'path',side_effect=broken)
            with injection,self.assertRaises((ValueError,RuntimeError)):
                emit_curved_sweep(canvas,'Rejected',plan)
            self.assertEqual(canvas.slide._element.xml,before)
            self.assertIs(canvas.slide.shapes[0]._element,nodes[0])
            self.assertIs(old.shapes[0]._element,nodes[1]);self.assertIs(old.shapes[1]._element,nodes[2])
            self.assertEqual(rear.name,'Rear');self.assertEqual(old.name,'Existing')

    def test_shared_native_ring_coordinates_are_identical_without_stroke_cover(self):
        plan=self.plans[0];canvas=Canvas();group=emit_curved_sweep(canvas,'Sweep',plan)
        patches=[s for s in group.shapes if ' / side-gradient-' in s.name]
        for left,right in zip(patches,patches[1:]):
            a,b=decode_path(left._element),decode_path(right._element)
            # Forward end ring of left versus reverse start ring of right.
            end=[a[j] for j in range(2,10)]
            start=[b[j] for j in range(11,19)]
            # Endpoints are exact shared page-lattice points even though frames differ.
            self.assertEqual(tuple(round(v*10160) for v in a[1][-2:]),tuple(round(v*10160) for v in b[0][1:]))
            self.assertEqual(tuple(round(v*10160) for v in end[-1][-2:]),tuple(round(v*10160) for v in b[10][-2:]))
            def segments(begin,rows):
                result=[]
                for row in rows:
                    result.append((begin,row[1:3],row[3:5],row[5:7]));begin=row[5:7]
                return result
            forward=segments(a[1][-2:],end)
            backward=segments(b[10][-2:],start)
            for c,d in zip(forward,reversed(backward)):
                for p,q in zip(c,reversed(d)):
                    self.assertEqual(tuple(round(v*10160) for v in p),tuple(round(v*10160) for v in q))
            for shape in (left,right):
                nofill=shape._element.xpath('./p:spPr/a:ln/a:noFill')
                self.assertEqual(len(nofill),1)

    def test_input_regular_projection_curvature_and_loop_rejections(self):
        s=self.rows[0]['sweep'];camera=self.rows[0]['camera']
        changes=({'radius':0},{'radius':True},{'cubics':repeat(s.cubics[0])},
                 {'plane_u':(2,0,0)},{'plane_v':(1,0,0)},{'plane_origin':(0,0,float('nan'))})
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):replace(s,**change)
        for sweep in (CurvedSweep((((0,0),(0,0),(1,0),(2,0)),),.1),
                      CurvedSweep((((0,0),(1,2),(-1,2),(0,0)),),.1),
                      CurvedSweep((((-1,0),(-.5,2),(.5,2),(1,0)),),2)):
            with self.assertRaises(ValueError):prepare_curved_sweep(sweep,camera)
        badchain=(((0,0),(1,0),(2,0),(3,0)),((3,0),(5,0),(6,0),(7,0)))
        with self.assertRaisesRegex(ValueError,'C1'):CurvedSweep(badchain,.1)
        for cam in (replace(camera,projection='perspective'),replace(camera,azimuth=80),
                    replace(camera,scale=.1),Camera(azimuth=-20,elevation=18,scale=48)):
            with self.subTest(camera=cam),self.assertRaises(ValueError):prepare_curved_sweep(s,cam)
        for bad in (True,float('inf'),-1):
            with self.assertRaises(ValueError):SweepBudget(max_work=bad)

    def test_default_emitter_does_not_apply_optional_color_undercoats(self):
        plan=self.plans[0];canvas=Canvas()
        with patch('curved_color_field.prepare_curved_color_field',side_effect=AssertionError('unexpected opt-in')):
            group=emit_curved_sweep(canvas,'Legacy default',plan)
        self.assertEqual(len(group.shapes)+1,plan.cost.shapes)
        self.assertTrue(all('field-interface-undercoat' not in shape.name for shape in group.shapes))
        meta=json.loads(group._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].get('descr'))
        self.assertNotIn('color_field',meta['evidence'])
        solid=group.shapes[0]._element.xpath('./p:spPr/a:solidFill/a:srgbClr')[0].get('val')
        self.assertEqual(solid,plan.appearance.base_rgb)

    def test_small_join_derivatives_reject_relative_tangent_and_speed_mismatch(self):
        # Each segment is straight with zero curvature; an absolute 1e-9
        # handle test used to accept a 3.576 degree direction discontinuity.
        counterexample=((((-3,0),(-2,0),(-1e-8,0),(0,0))),
                        (((0,0),(1e-8,6.25e-10),(2,.125),(3,.1875))))
        with self.assertRaisesRegex(ValueError,'C1'):
            CurvedSweep(counterexample,.05)
        # G1 still does not satisfy the full parameter derivative C1 contract.
        same_direction=counterexample[:1]+(((0,0),(1.0625e-8,0),(2,0),(3,0)),)
        with self.assertRaisesRegex(ValueError,'C1'):
            CurvedSweep(same_direction,.05)

    def test_equal_small_join_derivatives_keep_continuous_surface_and_native_output(self):
        camera=Camera(azimuth=25,elevation=8,scale=48,origin=(400,300))
        for handle in (1e-8,5e-8):
            cubics=(((-3,0),(-2,0),(-handle,0),(0,0)),
                    ((0,0),(handle,0),(2,0),(3,0)))
            sweep=CurvedSweep(cubics,.05)
            plan=prepare_curved_sweep(sweep,camera,appearance=SweepAppearance(ambient=1))
            for phi in (-pi/2,0,pi/2):
                left=surface_point(sweep,camera,0,1,phi)[2]
                right=surface_point(sweep,camera,1,0,phi)[2]
                self.assertEqual(left,right)
            canvas=Canvas();emit_curved_sweep(canvas,'Legal low derivative',plan)
            self.assertEqual(plan.cost.patches,2)

    def test_opt_in_scene_parameters_scale_and_metadata(self):
        self.assertNotIn('curved_sweep',default_registry().kinds)
        registry=register_curved_sweep_scene(default_registry(),PreparedGeometry)
        sweep=self.rows[0]['sweep'];camera=replace(self.rows[0]['camera'],origin=(200,150),scale=30)
        record=asdict(sweep);record['radius']='radius'
        scene={'schema_version':1,'page':{'width':800,'height':600},'parameters':{'radius':sweep.radius},
            'objects':[{'id':'domain','type':'group','transform':{'translate':[20,10],'scale':1.2},'children':[
                {'id':'bend','type':'curved_sweep','geometry':{'sweep':record,'camera':asdict(camera),'appearance':{'light':[-.4,.7,1]}}}]}]}
        before=copy.deepcopy(scene);compiled=SceneCompiler(registry=registry).compile(scene)
        self.assertEqual(before,scene)
        group=compiled.objects['bend'];meta=json.loads(group._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].get('descr'))
        self.assertEqual(meta['source']['sweep']['radius'],sweep.radius)
        self.assertEqual(meta['source']['camera']['origin'],[260,190])
        self.assertEqual(meta['source']['camera']['scale'],36)
        with patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):
            SceneCompiler(registry=registry,max_shapes=2).compile(scene)
        canvas.assert_not_called()

    def test_benchmark_existing_output_and_failure_leave_no_partial_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'output';output.mkdir();sentinel=output/'keep';sentinel.write_text('owned')
            with self.assertRaises(FileExistsError):build(output)
            self.assertEqual(sentinel.read_text(),'owned')
            output=Path(directory)/'failed'
            with patch('build_curved_sweep_benchmark.cases',return_value=self.rows[:1]),\
                 patch('build_curved_sweep_benchmark.saved_oracle',side_effect=RuntimeError('fixture fail')):
                with self.assertRaisesRegex(RuntimeError,'fixture fail'):build(output)
            self.assertFalse(output.exists())


if __name__=='__main__':unittest.main()
