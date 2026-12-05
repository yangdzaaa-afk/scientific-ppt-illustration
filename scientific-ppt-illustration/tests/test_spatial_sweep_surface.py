# SPDX-License-Identifier: MIT
"""Independent geometry, source replay, native precision and content protection."""
from dataclasses import asdict,replace
from itertools import repeat
import json
from math import pi,sqrt
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile,ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
import numpy as np
from lxml import etree
from pptx_primitives import Canvas
from spatial_geometry import Camera
from spatial_sweep_surface import (SpatialSweep,SpatialSweepTolerance,SpatialSweepBudget,SweepAppearance,
    prepare_spatial_sweep,emit_spatial_sweep,bishop_frame,surface_point)
from spatial_sweep_cases import cases
from build_spatial_sweep_benchmark import ReferenceSurface,saved_oracle,build,N
from audit_pptx import audit


class SpatialSweepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=cases();cls.plans=tuple(prepare_spatial_sweep(r['source'],r['camera'],appearance=r['appearance']) for r in cls.rows)

    def test_four_nonplanar_variable_radius_sources_and_pose_contract(self):
        self.assertEqual(len(self.plans),4)
        for row,plan in zip(self.rows,self.plans):
            with self.subTest(row=row['id']):
                controls=np.array(row['source'].cubics[0]);triple=np.linalg.det(np.array((controls[1]-controls[0],controls[2]-controls[0],controls[3]-controls[0])))
                self.assertGreater(abs(triple),.05)
                self.assertGreater(max(map(max,row['source'].radii))-min(map(min,row['source'].radii)),.05)
                self.assertEqual(plan.evidence['PowerPoint']['render'],'not run')
                self.assertLessEqual(plan.cost.patches,48)
                self.assertLessEqual(plan.evidence['curvature_radius_conservative_bound'],.25)
                self.assertLessEqual(plan.evidence['radius_slope_conservative_bound'],.12)
                self.assertLessEqual(plan.evidence['measured_encoded_color_rgb'],plan.tolerance.color_rgb)
                self.assertLessEqual(plan.evidence['measured_field_interface_rgb'],plan.tolerance.seam_rgb)

    def test_saved_native_dense_reference_mesh_ray_normals_and_field(self):
        with tempfile.TemporaryDirectory() as d:
            for row,plan in zip(self.rows,self.plans):
                with self.subTest(row=row['id']):
                    canvas=Canvas(width=1180,height=540);emit_spatial_sweep(canvas,'Sweep',plan);path=Path(d)/(row['id']+'.pptx');canvas.save(path)
                    result=saved_oracle(path,plan,'Sweep',dense=False)
                    self.assertEqual(result['native_ray_role_mismatches'],0)
                    self.assertLess(result['normal_cross_tangents_residual'],1e-7)
                    self.assertLess(result['Bishop_RK4_vs_DOP853_residual'],1e-6)
                    self.assertLess(result['measured_dense_mesh_contour_distance_px'],.13)
                    result=audit(path,require_native=True)
                    self.assertFalse(result['errors']);self.assertFalse(result['warnings']);self.assertFalse(result['media_files'])

    def test_straight_taper_normal_has_correct_axial_component(self):
        s=SpatialSweep((((-3,0,0),(-1,0,0),(1,0,0),(3,0,0)),),((.2,.3,.4,.5),));camera=Camera(azimuth=25,elevation=-15,scale=50)
        slope=.05
        for t in (.01,.25,.5,.9):
            for fraction in (-1,-.5,0,.7,1):
                world,n,_=surface_point(s,camera,0,t,fraction)
                self.assertAlmostEqual(n[0],-slope/sqrt(1+slope*slope),places=11)
                center=np.array((-3+6*t,0,0));r=.2+.3*t
                self.assertAlmostEqual(np.linalg.norm(np.array(world)-center),r,places=11)
                if abs(fraction)==1:self.assertLess(abs(np.dot(n,camera.view_direction)),1e-12)

    def test_bishop_zero_curvature_and_c1_join_without_frenet_flip(self):
        straight=SpatialSweep((((-3,0,0),(-1,0,0),(1,0,0),(3,0,0)),),((.3,.3,.3,.3),))
        for t in np.linspace(0,1,19):
            f=bishop_frame(straight,0,float(t));self.assertEqual(f.normal,(0,1,0));self.assertEqual(f.binormal,(0,0,1))
        s=self.rows[2]['source'];left=bishop_frame(s,0,1);right=bishop_frame(s,1,0)
        self.assertLess(np.linalg.norm(np.array(left.normal)-right.normal),1e-12)
        ref=ReferenceSurface(s)
        for i in range(2):
            previous=None
            for t in np.linspace(0,1,41):
                frame=bishop_frame(s,i,float(t));_,T,Nf,B,r=ref.frame(i,t)
                self.assertLess(np.linalg.norm(np.array(frame.normal)-Nf),1e-6)
                self.assertLess(abs(np.dot(frame.normal,frame.tangent)),1e-12)
                if previous is not None:self.assertGreater(np.dot(previous,frame.normal),.999)
                previous=frame.normal

    def test_independent_finite_difference_parametric_normals(self):
        s=self.rows[0]['source'];ref=ReferenceSurface(s);camera=self.rows[0]['camera'];h=1e-5
        for t in (.1,.3,.5,.8):
            for theta in (.2,1.4,2.7,4.9):
                world,n=ref.section(0,t,theta)
                along=(ref.section(0,t+h,theta)[0]-ref.section(0,t-h,theta)[0])/(2*h)
                around=(ref.section(0,t,theta+h)[0]-ref.section(0,t,theta-h)[0])/(2*h)
                actual=np.cross(around,along);actual/=np.linalg.norm(actual)
                self.assertLess(np.linalg.norm(actual-n),1e-8)

    def test_full_c1_radius_and_surface_normal_join_rules(self):
        s=self.rows[2]['source'];bad=list(s.cubics);c=list(bad[1]);c[1]=tuple(x+1e-4 for x in c[1]);bad[1]=tuple(c)
        with self.assertRaisesRegex(ValueError,'parameter C1'):replace(s,cubics=tuple(bad))
        bad=(s.radii[0],(.481,.48,.36,.36))
        with self.assertRaisesRegex(ValueError,'radius'):replace(s,radii=bad)
        with self.assertRaisesRegex(ValueError,'curvature-discontinuous'):replace(s,radii=((.4,.4,.44,.48),(.48,.52,.36,.36)))

    def test_input_finite_caps_bool_nan_and_iterators(self):
        source=self.rows[0]['source']
        for kwargs in ({'radii':((.3,.3,False,.3),)},{'radii':((.3,float('nan'),.3,.3),)},
                       {'radii':((.3,.3,0,.3),)},{'cubics':repeat(source.cubics[0])},
                       {'initial_normal':(2.7,.6,.2)},{'cubics':(((0,0,0),(0,0,0),(1,0,0),(2,0,0)),)}):
            with self.subTest(kwargs=str(kwargs)[:70]):
                with self.assertRaises(ValueError):replace(source,**kwargs)
        for kwargs in ({'max_patches':49},{'max_shapes':101},{'max_work':True}):
            with self.assertRaises(ValueError):SpatialSweepBudget(**kwargs)
        for kwargs in ({'color_rgb':float('inf')},{'contour_px':0},{'seam_rgb':True}):
            with self.assertRaises(ValueError):SpatialSweepTolerance(**kwargs)
        for kwargs in ({'steps':False},{'steps':513}):
            with self.assertRaises(ValueError):bishop_frame(source,0,.5,**kwargs)

    def test_near_end_on_reversal_curvature_radius_slope_and_perspective_reject(self):
        row=self.rows[0];source=row['source'];camera=row['camera']
        invalid=[(source,replace(camera,projection='perspective')),
                 (source,replace(camera,azimuth=90,elevation=0)),
                 (replace(source,cubics=((((0,0,0),(1,0,0),(-1,1,0),(0,2,1))),)),camera),
                 (replace(source,radii=((2,2,2,2),)),camera),
                 (replace(source,radii=((.1,2,.1,.1),)),camera),
                 (source,replace(camera,scale=.1))]
        for s,c in invalid:
            with self.subTest(source=str(s)[:50],camera=c):
                with self.assertRaises(ValueError):prepare_spatial_sweep(s,c,appearance=row['appearance'])

    def test_world_chord_reverse_rejects_even_when_screen_is_forward(self):
        source=SpatialSweep((((0,0,0),(2,0,-3),(4,0,4),(6,0,6)),),((.12,.12,.12,.12),))
        chord=np.array((6.,0.,6.));chord/=np.linalg.norm(chord)
        start_derivative=3*(np.array(source.cubics[0][1])-source.cubics[0][0])
        self.assertLess(float(start_derivative@chord),0.)
        with self.assertRaisesRegex(ValueError,'world.*forward'):
            prepare_spatial_sweep(source,Camera(azimuth=0,elevation=0,scale=40))

    def test_native_rounding_collapsed_channel_is_rejected_not_repaired(self):
        from shapely.geometry import Polygon
        from spatial_sweep_surface import _native_curve_guard
        points=((0,0),(3,0),(3,3),(2,3),(2,1),(1.9998,1),(1.9998,3),(0,3))
        self.assertTrue(Polygon(points).is_valid)
        commands=(('M',*points[0]),*(('L',*p) for p in points[1:]),('Z',))
        with self.assertRaisesRegex(ValueError,'native curve guard'):
            _native_curve_guard(commands,lambda n:None)

    def test_exact_cost_caps_and_finite_rejection_before_canvas(self):
        p=self.plans[1]
        exact=SpatialSweepBudget(**{'max_'+k:v for k,v in asdict(p.cost).items()})
        accepted=prepare_spatial_sweep(p.sweep,p.camera,appearance=p.appearance,tolerance=p.tolerance,budget=exact)
        self.assertEqual(p.cost,accepted.cost)
        for key in asdict(p.cost):
            kwargs=asdict(exact);kwargs['max_'+key]=getattr(p.cost,key)-1
            with self.subTest(key=key),self.assertRaises(ValueError):prepare_spatial_sweep(p.sweep,p.camera,appearance=p.appearance,tolerance=p.tolerance,budget=SpatialSweepBudget(**kwargs))

    def test_plan_tampering_cost_layers_source_and_evidence_reject_before_path(self):
        p=self.plans[1];canvas=Canvas();old=canvas.rect('Existing',1,2,10,20,'ABCD12');xml=canvas.slide._element.xml
        field=next(l for l in p.layers if l.role=='side-field');index=p.layers.index(field)
        layers=list(p.layers);layers[index]=replace(field,fill=replace(field.fill,stops=((0,'000000'),(100000,'FFFFFF'))))
        for bad in (replace(p,cost=replace(p.cost,shapes=1)),replace(p,layers=p.layers*20),replace(p,layers=tuple(layers)),
                    replace(p,canonical_evidence='{}'),replace(p,sweep=replace(p.sweep,radii=((.4,.4,.4,.4),))),
                    replace(p,camera=replace(p.camera,azimuth=22))):
            with patch.object(canvas,'path',wraps=canvas.path) as spy,self.assertRaises(ValueError):emit_spatial_sweep(canvas,'Bad',bad)
            spy.assert_not_called();self.assertEqual(xml,canvas.slide._element.xml);self.assertIs(canvas.slide.shapes[0]._element,old._element)

    def _content(self):
        c=Canvas();a=c.rect('Prior A',20,20,30,40,'BBAA44');b=c.text('Prior text','User content',100,30,130,25);g=c.group('Nested',[a,b]);x=c.rect('Other',190,20,30,30,'CC33AA')
        return c,g,a,b,x

    def test_failed_path_restores_recursive_xml_identity_order_and_handles(self):
        c,g,a,b,x=self._content();before=c.slide._element.xml;nodes=tuple(c.slide._element.iter());original=c.path;count=0
        def injected(*args,**kwargs):
            nonlocal count
            count+=1
            if count==2:
                a.name='Changed';b.text_frame.text='Changed';g._element.remove(a._element);g._element.append(a._element);c.slide.shapes._spTree.remove(x._element)
                c.slide._element.set('showMasterSp','0');c.slide.shapes._spTree.set('changed','1')
                raise RuntimeError('injected path failure')
            return original(*args,**kwargs)
        with patch.object(c,'path',side_effect=injected),self.assertRaisesRegex(RuntimeError,'injected'):emit_spatial_sweep(c,'New',self.plans[1])
        self.assertEqual(before,c.slide._element.xml);self.assertEqual(nodes,tuple(c.slide._element.iter()));a.name='Still usable';self.assertEqual(g.shapes[0].name,'Still usable')

    def test_silent_order_or_equal_xml_node_replacement_is_rejected_and_restored(self):
        from copy import deepcopy
        for mode in ('order','identity'):
            c,g,a,b,x=self._content();before=c.slide._element.xml;nodes=tuple(c.slide._element.iter());original=c.group
            def injected(*args,**kwargs):
                result=original(*args,**kwargs)
                if mode=='order':g._element.remove(a._element);g._element.append(a._element)
                else:
                    parent=a._element.getparent();index=parent.index(a._element);parent.remove(a._element);parent.insert(index,deepcopy(a._element))
                return result
            with patch.object(c,'group',side_effect=injected),self.assertRaisesRegex(ValueError,'existing Canvas'):emit_spatial_sweep(c,'New',self.plans[1])
            self.assertEqual(before,c.slide._element.xml);self.assertEqual(nodes,tuple(c.slide._element.iter()))

    def test_normal_emit_only_appends_and_duplicate_identity_refuses(self):
        c,g,a,b,x=self._content();old=tuple(c.slide.shapes._spTree);nodes=tuple(g._element.iter());blob=etree.tostring(g._element)
        result=emit_spatial_sweep(c,'Sweep',self.plans[1]);self.assertEqual(tuple(c.slide.shapes._spTree),(*old,result._element));self.assertEqual(tuple(g._element.iter()),nodes);self.assertEqual(etree.tostring(g._element),blob)
        with self.assertRaisesRegex(ValueError,'duplicate'):emit_spatial_sweep(c,'Sweep',self.plans[1])

    def test_saved_oracle_detects_native_path_and_color_damage(self):
        with tempfile.TemporaryDirectory() as d:
            p=self.plans[1];c=Canvas();emit_spatial_sweep(c,'Sweep',p);path=Path(d)/'original.pptx';c.save(path)
            with ZipFile(path) as z:members={n:z.read(n) for n in z.namelist()}
            for mode in ('path','color','identity'):
                root=etree.fromstring(members['ppt/slides/slide1.xml'])
                group=root.xpath('//p:grpSp[p:nvGrpSpPr/p:cNvPr/@name="Sweep"]',namespaces=N)[0]
                if mode=='path':group.find('p:sp/p:spPr/a:xfrm/a:off',N).set('x','0')
                elif mode=='color':group.find('.//a:gradFill/a:gsLst/a:gs/a:srgbClr',N).set('val','FF00FF')
                else:group.find('p:sp/p:nvSpPr/p:cNvPr',N).set('descr','{}')
                candidate=Path(d)/(mode+'.pptx')
                with ZipFile(candidate,'w',ZIP_DEFLATED) as z:
                    for n,data in members.items():z.writestr(n,etree.tostring(root) if n=='ppt/slides/slide1.xml' else data)
                with self.assertRaises((AssertionError,KeyError)):saved_oracle(candidate,p,'Sweep',dense=False)

    def test_missing_geometry_dependency_is_controlled_explicit_refusal(self):
        import builtins
        original=builtins.__import__;p=self.plans[1]
        def blocked(name,*a,**k):
            if name=='shapely' or name.startswith('shapely.'):raise ImportError('controlled no-Shapely probe')
            return original(name,*a,**k)
        with patch('builtins.__import__',side_effect=blocked),self.assertRaisesRegex(ImportError,'controlled'):prepare_spatial_sweep(p.sweep,p.camera,appearance=p.appearance)

    def test_repeat_replay_record_isolation_and_python_hashseed_determinism(self):
        p=self.plans[1];record=p.record();record['layers'].clear();self.assertTrue(p.layers)
        self.assertEqual(prepare_spatial_sweep(p.sweep,p.camera,appearance=p.appearance),p)
        script="import sys; sys.path[:0]=['scripts','examples']; from spatial_sweep_cases import cases; from spatial_sweep_surface import prepare_spatial_sweep; r=cases()[1]; print(prepare_spatial_sweep(r['source'],r['camera'],appearance=r['appearance']).sha256)"
        import os
        values=[subprocess.check_output([sys.executable,'-B','-c',script],cwd=ROOT,env={**os.environ,'PYTHONHASHSEED':seed},text=True).strip() for seed in ('0','1','471')]
        self.assertEqual(values,[p.sha256]*3)

    def test_benchmark_existing_or_dangling_destination_preserves_user_content(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/'user';folder.mkdir();f=folder/'owned.txt';f.write_text('preserve',encoding='utf-8')
            with self.assertRaises(FileExistsError):build(folder)
            self.assertEqual(f.read_text(),'preserve')
            link=Path(d)/'dangling';link.symlink_to(Path(d)/'absent',target_is_directory=True)
            with self.assertRaises(FileExistsError):build(link)
            self.assertTrue(link.is_symlink())


if __name__=='__main__':unittest.main()
