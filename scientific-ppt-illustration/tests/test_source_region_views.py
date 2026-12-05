# SPDX-License-Identifier: MIT
"""Native inverse-coordinate, topology, identity and multi-view propagation tests."""
from dataclasses import replace
import itertools
import json
from math import cos,sin
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile,ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'examples'))
from lxml import etree
from planar_geometry import PolygonRegion
from path_regions import fill_path
from pptx_primitives import Canvas
from scientific_components import ellipse_path
from source_region_views import (SourceRegion,SourceFeature,Selection,View,
    RegionViewStyle,RegionViewBudget,prepare_region_views,emit_region_views)
from build_source_region_views_benchmark import cases,rect,inspect_saved,decode_leaf,N,compose


class SourceRegionViewTests(unittest.TestCase):
    def setUp(self):
        self.case=cases()[0]
        _,self.source,self.selection,self.views,self.style=self.case

    def prepare(self,**kw):
        return prepare_region_views(self.source,self.selection,self.views,style=self.style,**kw)

    def test_shared_intersection_opens_one_hole_and_keeps_concavity(self):
        plan=self.prepare()
        # Independent rectangle-area accounting, not the production Boolean result.
        self.assertAlmostEqual(self.source.geometry.area,100*85-30*30-15*15-20*18)
        self.assertAlmostEqual(plan.selected_region.area,64*63-30*16-8*15-20*18)
        self.assertEqual(plan.selected_region.hole_count,1)
        self.assertEqual(plan.selected_region.island_count,1)
        self.assertEqual(plan.selection_bounds,(42.,18.,106.,81.))
        self.assertEqual(plan.source_bounds,(15.,10.,115.,95.))
        for view in plan.views:
            self.assertEqual(view.source_id,self.source.source_id)
            self.assertEqual(view.selection_id,self.selection.selection_id)
            self.assertEqual(view.selection_bounds,plan.selection_bounds)
            self.assertIs(type(view.ink_contour),PolygonRegion)
            self.assertTrue(view.ink_contour.to_geometry().covers(view.page_contour.to_geometry()))
        self.assertFalse(plan.view('detail-main').anchors[2].in_view)
        self.assertTrue(plan.view('overview').anchors[2].in_view)
        self.assertFalse(plan.view('overview').anchors[2].in_selection)

    def test_saved_independent_inverse_oracle_all_four_cases(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)
            for case in cases():
                report=compose(case,out)
                self.assertEqual(report['media'],0)
                self.assertEqual(report['audit_errors'],0)
                self.assertEqual(report['audit_warnings'],0)
                self.assertLess(report['oracle']['max_source_boundary_error'],.004)
                self.assertEqual(len(report['oracle']['views']),3)

    def test_public_native_contours_equal_saved_paths_and_markers(self):
        plan=self.prepare();c=Canvas();root=emit_region_views(c,'Source views',plan)
        for view in plan.views:
            group=next(s for s in root.shapes if s.name.endswith(' / '+view.view_id))
            for layer,shape in zip(view.layers,group.shapes):
                geometry=decode_leaf(shape._element)
                self.assertLess(geometry.symmetric_difference(layer.page_contour.to_geometry()).area,1e-8)
        # The frame center is explicitly a frame anchor, not a material-point claim.
        center=dict(plan.view('detail-main').selection_frame_anchors)['center']
        self.assertAlmostEqual(center[0],614.2);self.assertAlmostEqual(center[1],343.35)

    def test_parameter_chart_affine_and_multiple_islands_are_not_metric_zoom(self):
        _,source,selection,views,style=cases()[2]
        plan=prepare_region_views(source,selection,views,style=style)
        self.assertAlmostEqual(source.geometry.area,4803)
        self.assertAlmostEqual(plan.selected_region.area,3436)
        self.assertEqual(plan.selected_region.island_count,3)
        self.assertEqual(plan.selected_region.hole_count,1)
        self.assertIn('no length/area preservation',plan.record()['metric_claim'])
        self.assertEqual(plan.view('detail-reflected').view_kind,'parameter-chart')
        with self.assertRaisesRegex(ValueError,'parameter'):
            prepare_region_views(source,selection,(replace(views[1],view_kind='geometric-planar'),))

    def test_planar_similarity_rotation_and_reflection_accept_nonuniform_refuses(self):
        for matrix in ((0,2,-2,0,300,600),(-2,0,0,2,600,40),(2,0,0,-2,10,500)):
            request=replace(self.views[1],transform=matrix)
            plan=prepare_region_views(self.source,self.selection,(request,))
            self.assertEqual(plan.views[0].selection_contour.hole_count,1)
        for matrix in ((2,0,0,3,100,100),(2,.2,0,2,0,0),(1,0,.01,1,0,0)):
            with self.assertRaisesRegex(ValueError,'similarity'):
                prepare_region_views(self.source,self.selection,(replace(self.views[1],transform=matrix),))

    def test_source_selection_and_feature_changes_propagate_to_every_view(self):
        plan=self.prepare()
        _,other_source,_,_,_=cases()[1]
        changed=prepare_region_views(other_source,self.selection,self.views,style=self.style)
        self.assertNotEqual(plan.source_sha256,changed.source_sha256)
        for a,b in zip(plan.views,changed.views):
            self.assertNotEqual(a.page_contour.polygons,b.page_contour.polygons)
            self.assertNotEqual(a.selection_contour.polygons,b.selection_contour.polygons)
        new_selection=replace(self.selection,geometry=rect(55,20,50,60))
        cropped=prepare_region_views(self.source,new_selection,self.views,style=self.style)
        for a,b in zip(plan.views,cropped.views):
            self.assertNotEqual(a.selection_contour.polygons,b.selection_contour.polygons)
        features=(replace(self.source.features[0],point=(61,35)),*self.source.features[1:])
        moved=prepare_region_views(replace(self.source,features=features),self.selection,self.views,style=self.style)
        for a,b in zip(plan.views,moved.views):
            self.assertNotEqual(a.anchors[0].page_point,b.anchors[0].page_point)
        with tempfile.TemporaryDirectory() as t:
            for i,src in enumerate((self.source,other_source)):
                c=Canvas(1200,800);p=prepare_region_views(src,self.selection,self.views,style=self.style)
                emit_region_views(c,'Source views',p);path=Path(t)/f'propagation-{i}.pptx';c.save(path)
                inspect_saved(path,src,self.selection,self.views,self.style)

    def test_source_style_change_and_path_region_history_propagate(self):
        path=fill_path(self.source.geometry.to_commands(),tolerance=.05)
        src=replace(self.source,geometry=path)
        p=prepare_region_views(src,self.selection,self.views,style=replace(self.style,selection_rgb='E3A964'))
        self.assertIn('history',p.record()['source']['geometry'])
        self.assertTrue(all(next(layer for layer in v.layers if layer.role==('selected' if v.view_kind=='overview' else 'body')).fill_rgb=='E3A964' for v in p.views))
        self.assertNotEqual(p.source_sha256,self.prepare().source_sha256)

    def test_curved_path_region_with_irrational_rotation_has_measured_native_error(self):
        geometry=fill_path(ellipse_path(40,40,30,30)+ellipse_path(40,40,8,8,clockwise=False),tolerance=.04)
        source=SourceRegion('sampled-annulus',geometry,'planar','model units',
            (SourceFeature('explicit-point',(60,40)),))
        selection=Selection('cut-annulus',source.source_id,rect(35,10,50,65),'planar','model units')
        angle=.37
        views=(View('overview',source.source_id,selection.selection_id,'overview',
                    (1.234567,0,0,1.234567,31.12789,90.63217),'Schematic sampled curve'),
               View('rotated',source.source_id,selection.selection_id,'geometric-planar',
                    (2*cos(angle),2*sin(angle),-2*sin(angle),2*cos(angle),199.1253,137.8901),'Rotated similarity'))
        p=prepare_region_views(source,selection,views)
        self.assertEqual(p.selected_region.hole_count,0)
        with tempfile.TemporaryDirectory() as t:
            c=Canvas();emit_region_views(c,'Source views',p);path=Path(t)/'rotated.pptx';c.save(path)
            result=inspect_saved(path,source,selection,views,RegionViewStyle())
            self.assertGreater(result['max_source_boundary_error'],1e-8)
            self.assertLess(result['max_source_boundary_error'],.004)

    def test_identity_units_coordinate_mismatch_and_duplicates_refuse(self):
        bad_selections=(replace(self.selection,source_id='foreign'),replace(self.selection,units='mm'),
                        replace(self.selection,coordinate_kind='parameter'))
        for selection in bad_selections:
            with self.assertRaises(ValueError):prepare_region_views(self.source,selection,self.views)
        for views in ((self.views[0],self.views[0]),(replace(self.views[0],source_id='foreign'),),
                      (replace(self.views[0],selection_id='foreign'),)):
            with self.assertRaises(ValueError):prepare_region_views(self.source,self.selection,views)
        with self.assertRaises(ValueError):replace(self.source,features=(self.source.features[0],)*2)
        with self.assertRaises(ValueError):replace(self.source,source_id='bad/id')
        with self.assertRaises(ValueError):replace(self.views[0],display_scale_note='')
        with self.assertRaises(ValueError):self.prepare().view('unknown')

    def test_empty_tangent_hole_feature_and_native_collapse_refuse(self):
        for selection in (rect(300,300,10,10),rect(115,10,10,10)):
            with self.assertRaises(ValueError):
                prepare_region_views(self.source,replace(self.selection,geometry=selection),self.views)
        for point in ((40,35),(1000,1000)):
            with self.assertRaisesRegex(ValueError,'feature'):
                prepare_region_views(replace(self.source,features=(SourceFeature('bad-site',point),)),self.selection,self.views)
        with self.assertRaises(ValueError):
            prepare_region_views(self.source,self.selection,(replace(self.views[0],transform=(.00001,0,0,.00001,0,0)),))

    def test_numeric_and_sequence_bounds(self):
        for matrix in ((True,0,0,1,0,0),(10**1000,0,0,1,0,0),(1,0,0,1,float('nan'),0),(1,0,1,0,0,0),(1,0,1,1e-12,0,0)):
            with self.assertRaises(ValueError):replace(self.views[0],transform=matrix)
        with self.assertRaises(ValueError):SourceFeature('bad',(0,1,2))
        with self.assertRaises(ValueError):self.prepare(budget=RegionViewBudget(max_views=1))
        with self.assertRaises(ValueError):prepare_region_views(self.source,self.selection,itertools.repeat(self.views[0]))
        with self.assertRaises(ValueError):RegionViewBudget(max_views=9)
        with self.assertRaises(ValueError):RegionViewStyle(feature_radius_px=float('inf'))
        with self.assertRaises(ValueError):replace(self.source,provenance='not-a-tuple')

    def test_lazy_import_and_explicit_missing_backend_refusal_in_subprocess(self):
        code=r'''
import builtins,sys
sys.path.insert(0,sys.argv[1])
original=builtins.__import__
def blocked(name,*args,**kwargs):
    if name=='shapely' or name.startswith('shapely.'):raise ImportError('controlled isolation')
    return original(name,*args,**kwargs)
builtins.__import__=blocked
import source_region_views as m
builtins.__import__=original
from planar_geometry import PolygonRegion
r=PolygonRegion(((0,0),(10,0),(10,10),(0,10)))
s=m.SourceRegion('source',r,'planar','um')
q=m.Selection('selection','source',r,'planar','um')
v=m.View('detail','source','selection','geometric-planar',(10,0,0,10,20,30),'Schematic')
builtins.__import__=blocked
try:m.prepare_region_views(s,q,(v,))
except ImportError as e:
    assert 'Shapely' in str(e)
    print('lazy import and explicit backend refusal passed')
else:raise AssertionError('required backend was silently bypassed')
'''
        result=subprocess.run([sys.executable,'-B','-c',code,str(ROOT/'scripts')],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('explicit backend refusal passed',result.stdout)

    def test_exact_and_lowered_aggregate_budgets(self):
        p=self.prepare()
        budget=RegionViewBudget(max_views=3,max_features=3,
            max_input_vertices=self.source.geometry.vertex_count+self.selection.geometry.vertex_count,
            max_output_vertices=p.cost.vertices,max_shapes=p.cost.shapes,
            max_commands=p.cost.commands,max_work=p.cost.work)
        self.assertEqual(self.prepare(budget=budget).cost,p.cost)
        for key in ('max_output_vertices','max_shapes','max_commands','max_work','max_input_vertices','max_features'):
            with self.assertRaises(ValueError):self.prepare(budget=replace(budget,**{key:getattr(budget,key)-1}))

    def test_forged_prepared_payload_rejects_before_canvas(self):
        p=self.prepare();view=p.views[1]
        changed_views=(p.views[0],replace(view,page_contour=rect(0,0,20,20)),p.views[2])
        forged=(replace(p,cost=replace(p.cost,commands=0)),replace(p,source_sha256='0'*64),
            replace(p,views=changed_views),replace(p,selection_bounds=(0,0,1,1)),
            replace(p,views=(p.views[0],replace(view,anchors=()),p.views[2])),
            replace(p,views=(p.views[0],replace(view,layers=(replace(view.layers[0],commands=(('M',0,0),('L',10,0),('L',0,10),('Z',))),*view.layers[1:])),p.views[2])),
            replace(p,views=list(p.views)))
        c=Canvas();prior=c.rect('Prior',2,3,20,20,'8899AA');before=etree.tostring(c.slide._element)
        for fake in forged:
            with patch.object(c,'path',side_effect=AssertionError('Canvas must not be called')) as spy:
                with self.assertRaises(ValueError):emit_region_views(c,'Rejected',fake)
                self.assertEqual(spy.call_count,0)
            self.assertEqual(etree.tostring(c.slide._element),before)
            self.assertIs(c.slide.shapes[0]._element,prior._element)

    def test_failure_and_silent_mutation_restore_existing_nodes_order_and_handles(self):
        for at_group,throws in ((False,True),(False,False),(True,True)):
            c=Canvas();first=c.rect('Old leaf',20,20,30,30,'8899AA')
            nested=c.group('Old group',[first]);label=c.text('Old text','Keep me',100,20,100,30)
            before=etree.tostring(c.slide._element);old_nodes=tuple(c.slide._element.iter())
            target=c.group if at_group else c.path
            def mutate(*args,**kwargs):
                first.name='Tampered';label.text='Changed'
                tree=c.slide.shapes._spTree;tree.remove(nested._element);tree.append(nested._element)
                if throws:raise RuntimeError('injected')
                return target(*args,**kwargs)
            with patch.object(c,'group' if at_group else 'path',side_effect=mutate):
                with self.assertRaises((RuntimeError,ValueError)):emit_region_views(c,'Source views',self.prepare())
            self.assertEqual(etree.tostring(c.slide._element),before)
            self.assertEqual(tuple(c.slide._element.iter()),old_nodes)
            first.name='Still editable';self.assertEqual(nested.shapes[0].name,'Still editable')

    def test_saved_oracle_detects_position_colour_and_source_identity_corruption(self):
        with tempfile.TemporaryDirectory() as t:
            t=Path(t);c=Canvas();emit_region_views(c,'Source views',self.prepare());path=t/'valid.pptx';c.save(path)
            with ZipFile(path) as z:members={n:z.read(n) for n in z.namelist()}
            for mode in ('position','colour','identity','uniform-source-hash','missing-feature'):
                xml=etree.fromstring(members['ppt/slides/slide1.xml'])
                target=xml.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="Source views / detail-main / body"]]',namespaces=N)[0]
                if mode=='position':
                    off=target.find('p:spPr/a:xfrm/a:off',N);off.set('x',str(int(off.get('x'))+101600))
                elif mode=='colour':target.find('p:spPr/a:solidFill/a:srgbClr',N).set('val','FF0000')
                elif mode=='identity':
                    nv=target.find('p:nvSpPr/p:cNvPr',N);meta=json.loads(nv.get('descr'));meta['source_id']='foreign';nv.set('descr',json.dumps(meta))
                elif mode=='uniform-source-hash':
                    for nv in xml.xpath('.//p:cNvPr[@descr]',namespaces=N):
                        meta=json.loads(nv.get('descr'))
                        if 'source_sha256' in meta:meta['source_sha256']='0'*64
                        nv.set('descr',json.dumps(meta))
                else:
                    feature=xml.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="Source views / detail-main / feature:site-A"]]',namespaces=N)[0]
                    feature.getparent().remove(feature)
                bad=t/(mode+'.pptx')
                with ZipFile(bad,'w',ZIP_DEFLATED) as z:
                    for n,data in members.items():z.writestr(n,etree.tostring(xml) if n=='ppt/slides/slide1.xml' else data)
                with self.assertRaises(AssertionError):inspect_saved(bad,self.source,self.selection,self.views,self.style)

    def test_generator_refuses_existing_output_without_changing_user_file(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/'user-directory';out.mkdir();p=out/'keep.txt';p.write_bytes(b'user data')
            result=subprocess.run([sys.executable,'-B',str(ROOT/'examples/build_source_region_views_benchmark.py'),
                '--out-dir',str(out)],capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(p.read_bytes(),b'user data')
            self.assertEqual(tuple(out.iterdir()),(p,))


if __name__=='__main__':unittest.main()
