# SPDX-License-Identifier: MIT
"""Independent saved paths/colors, bounded refusal and native content safety."""
from dataclasses import replace
from functools import lru_cache
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile,ZIP_DEFLATED

from lxml import etree
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from hollow_surface import (SurfaceOptions,SurfaceBudget,HollowSurfaceError,
    HollowSurfaceBudgetError,prepare_hollow_surface,emit_hollow_surface)
from hollow_revolution import HollowProfile,HollowMaterial,prepare_hollow
from spatial_geometry import Camera
from pptx_primitives import Canvas
from hollow_surface_cases import cases,oracle,native_costs,decode,NS
from scene_hollow_surface import register_hollow_surface
from scene_compiler import (default_registry,PreparedGeometry,SceneCompiler,
    PreparationContext,Parameters)

HAS_GEOMETRY=importlib.util.find_spec('shapely') is not None


@lru_cache(maxsize=16)
def plan(index=0,scale=1.):
    case=cases()[index];camera=replace(case['camera'],scale=case['camera'].scale*scale,
        origin=tuple(v*scale for v in case['camera'].origin))
    return prepare_hollow_surface(case['source'],camera,material=case['material'])


def save_native(p,name='B'):
    folder=tempfile.TemporaryDirectory();path=Path(folder.name)/'native.pptx'
    canvas=Canvas();emit_hollow_surface(canvas,name,p);canvas.save(path)
    return folder,path


class Records(unittest.TestCase):
    def test_strict_records_and_unsupported_domain(self):
        for kwargs in ({'color_error':True},{'color_error':float('nan')},{'quantization_px':0},
                       {'min_feature_px':-1}):
            with self.assertRaises(HollowSurfaceError):SurfaceOptions(**kwargs)
        for kwargs in ({'max_shapes':True},{'max_gradient_stops':129},{'max_color_samples':0}):
            with self.assertRaises(HollowSurfaceBudgetError):SurfaceBudget(**kwargs)
        source=HollowProfile(((0,1,.7),(2,1,.7)))
        for camera in (Camera(elevation=0),Camera(elevation=81),Camera(projection='perspective')):
            with self.assertRaises(HollowSurfaceError):prepare_hollow_surface(source,camera)
        taper=HollowProfile(((0,1,.7),(2,1.1,.8)))
        with self.assertRaisesRegex(HollowSurfaceError,'constant'):prepare_hollow_surface(taper,Camera())

    def test_lazy_runtime_refusal(self):
        if HAS_GEOMETRY:self.skipTest('geometry runtime present')
        with self.assertRaisesRegex(ValueError,'Shapely'):
            prepare_hollow_surface(HollowProfile(((0,1,.7),(2,1,.7))),Camera())


@unittest.skipUnless(HAS_GEOMETRY,'optional Shapely geometry runtime')
class NativeGeometry(unittest.TestCase):
    def test_six_sources_both_scales_saved_ray_role_color_and_costs(self):
        for index,case in enumerate(cases()):
            for scale in (1.,.5):
                with self.subTest(case=case['name'],scale=scale):
                    p=plan(index,scale);folder,path=save_native(p)
                    try:
                        evidence=oracle(path,p.source,p.camera,p.geometry.segments,material=p.material,grid=19,color_tolerance=p.options.color_error)
                        cost=native_costs(path,'B');declared=dict(p.costs)
                        for key in ('shapes','path_commands','gradient_stops'):
                            self.assertEqual(cost[key],declared[key])
                        self.assertLess(evidence['max_encoded_channel_error'],3)
                        self.assertLess(evidence['native_source_boundary_hausdorff_px'],.002)
                        self.assertEqual(evidence['native_vertices_off_10emu_page_grid'],0)
                        self.assertLessEqual(declared['shapes'],5)
                        a=prepare_hollow(p.source,p.camera,material=p.material,options=p.geometry_options)
                        self.assertEqual(a.geometry,p.geometry)
                        self.assertEqual(a.anchors,p.anchors)
                        self.assertLess(declared['shapes'],dict(a.costs)['shapes'])
                    finally:folder.cleanup()

    def test_through_hole_and_actual_floor(self):
        from shapely.geometry import Point
        p=plan(2);folder,path=save_native(p)
        try:
            result=oracle(path,p.source,p.camera,p.geometry.segments,material=p.material,grid=17)
            self.assertEqual(result['native_holes'],1)
        finally:folder.cleanup()
        p=plan(5);folder,path=save_native(p)
        try:
            rows=decode(path,'B');floor=[r for r in rows if r['role']=='floor']
            self.assertEqual(len(floor),1)
            self.assertGreater(floor[0]['geometry'].area,1)
            self.assertEqual(dict(p.anchors)['cavity_floor_axis'][0][1],.4)
        finally:folder.cleanup()

    def test_translated_world_source_and_near_domain_views(self):
        from math import radians,cos,sin
        base=cases()[2]
        source=replace(base['source'],center=(.3,.2,-.4),source_id='concept:translated-hollow')
        for elevation in (5.,-57.):
            with self.subTest(elevation=elevation):
                camera=replace(base['camera'],elevation=elevation,azimuth=117)
                p=prepare_hollow_surface(source,camera,material=base['material'])
                folder,path=save_native(p)
                try:
                    result=oracle(path,source,camera,p.geometry.segments,material=p.material,grid=17,
                        color_tolerance=p.options.color_error)
                    self.assertLess(result['max_encoded_channel_error'],2)
                    self.assertEqual(p.geometry.source.center,(.3,.2,-.4))
                finally:folder.cleanup()
        # A valid scientific source may still refuse native quantization. Keep
        # the reproduced near-axial translated case as an explicit failure,
        # rather than silently renoding/snap-repairing a new edge crossing.
        with self.assertRaisesRegex(HollowSurfaceError,'nonlattice crossing'):
            prepare_hollow_surface(source,replace(base['camera'],elevation=-80.,azimuth=117),material=base['material'])

    def test_dense_endpoint_color_regression_keeps_original_view_light(self):
        # This exact lower view failed the first quarter-sample fit. Tighten
        # fitting headroom, preserving the acceptance target and authored source.
        p=plan(3)
        self.assertEqual((p.camera.azimuth,p.camera.elevation),(-32,-47))
        self.assertLess(dict(p.evidence)['color_dense_max_error_encoded_channels'],2.)
        self.assertLessEqual(max(len(p.fill.stops) for p in p.pieces if hasattr(p.fill,'stops')),33)

    def test_budgets_fail_before_mutation(self):
        p=plan()
        for budget in (SurfaceBudget(max_shapes=1),SurfaceBudget(max_path_commands=1),
                       SurfaceBudget(max_gradient_stops=2),SurfaceBudget(max_color_samples=2)):
            with self.subTest(budget=budget),self.assertRaises(ValueError):
                prepare_hollow_surface(p.source,p.camera,material=p.material,budget=budget)
        with self.assertRaisesRegex(HollowSurfaceError,'minimum feature'):
            prepare_hollow_surface(p.source,p.camera,material=p.material,options=SurfaceOptions(min_feature_px=1))

    def test_saved_native_tamper_refused(self):
        p=plan();folder,path=save_native(p)
        try:
            with ZipFile(path) as z:members={name:z.read(name) for name in z.namelist()}
            for kind in ('angle','color','path','source','uniform-source-hash'):
                root=etree.fromstring(members['ppt/slides/slide1.xml'])
                if kind=='angle':root.find('.//a:gradFill/a:lin',NS).set('ang','5400000')
                elif kind=='color':root.find('.//a:gradFill/a:gsLst/a:gs/a:srgbClr',NS).set('val','FF0000')
                elif kind=='path':
                    point=root.find('.//a:custGeom/a:pathLst/a:path/a:moveTo/a:pt',NS)
                    point.set('x',str(int(point.get('x'))+20000))
                elif kind=='source':
                    meta=root.xpath('//*[local-name()="metadata"]')[0]
                    data=json.loads(meta.text);data['source_id']='forged';meta.text=json.dumps(data)
                else:
                    for meta in root.xpath('//*[local-name()="metadata"]'):
                        data=json.loads(meta.text);data['source_sha256']='f'*64;meta.text=json.dumps(data)
                target=Path(folder.name)/(kind+'.pptx')
                with ZipFile(target,'w',ZIP_DEFLATED) as z:
                    for name,data in members.items():z.writestr(name,etree.tostring(root) if name=='ppt/slides/slide1.xml' else data)
                with self.subTest(kind=kind),self.assertRaises(AssertionError):
                    oracle(target,p.source,p.camera,p.geometry.segments,material=p.material,grid=17,
                        expected_source_sha256=p.source_sha256)
        finally:folder.cleanup()

    def test_frozen_replay_tamper_and_old_node_identity_success_exception(self):
        p=plan();c=Canvas()
        a=c.rect('prior A',2,2,20,10,'FFFFFF');b=c.rect('prior B',30,2,20,10,'AAAAAA')
        group=c.group('prior nested',[a,b]);nodes=tuple(c.slide._element.iter())
        old=etree.tostring(c.slide._element);order=tuple(c.slide.shapes._spTree)
        bad=replace(p,costs=tuple((k,v+1 if k=='shapes' else v) for k,v in p.costs))
        with self.assertRaisesRegex(HollowSurfaceError,'frozen'):emit_hollow_surface(c,'Bad',bad)
        self.assertEqual(etree.tostring(c.slide._element),old)
        original=c.path
        for mode in ('throw','silent'):
            def corrupt(*args,**kwargs):
                made=original(*args,**kwargs);a.name='corrupted'
                if b._element.getparent() is group._element:group._element.remove(b._element)
                if mode=='throw':raise RuntimeError('injected native failure')
                return made
            with patch.object(c,'path',side_effect=corrupt),self.assertRaises((RuntimeError,HollowSurfaceError)):
                emit_hollow_surface(c,'B',p)
            self.assertEqual(etree.tostring(c.slide._element),old)
            self.assertEqual(tuple(c.slide._element.iter()),nodes)
            self.assertIs(a._element.getparent(),group._element)
            self.assertIs(b._element.getparent(),group._element)
        emitted=emit_hollow_surface(c,'B',p)
        self.assertEqual(tuple(c.slide.shapes._spTree),order+(emitted._element,))
        for node in nodes:self.assertIn(node,tuple(c.slide._element.iter()))
        self.assertEqual(a.name,'prior A')

    def test_explicit_scene_adapter_strict_schema_transform_anchor_and_cost(self):
        registry=register_hollow_surface(default_registry(),PreparedGeometry)
        raw={'profile':{'stations':[[0,1,.7],[2,1,.7]],'source_id':'concept:scene-cylinder'},
             'camera':{'azimuth':23,'elevation':38,'origin':[200,300],'scale':60}}
        scene={'schema_version':1,'page':{'width':1000,'height':700},'objects':[{'id':'Body','type':'hollow_surface','geometry':raw}]}
        compiler=SceneCompiler(registry);node=compiler.prepare(scene)[3][0]
        p=node.geometry.payload
        self.assertEqual(dict(p.costs)['shapes'],node.geometry.shape_count)
        self.assertEqual(p.camera.origin,(200,300))
        self.assertEqual(dict(p.anchors)['upper_axis'][0],(0.,2.,0.))
        context=PreparationContext(Parameters({}),(23,31),1.5)
        transformed=registry.get('hollow_surface').prepare(raw,context).payload
        self.assertEqual(transformed.source,p.source)
        self.assertEqual(transformed.camera.origin,(323,481))
        self.assertEqual(transformed.camera.scale,90)
        self.assertEqual(dict(transformed.anchors)['upper_axis'][0],dict(p.anchors)['upper_axis'][0])
        self.assertNotEqual(dict(transformed.anchors)['upper_axis'][1],dict(p.anchors)['upper_axis'][1])
        import copy
        for mutation in ('unknown','bool','taper','budget'):
            bad=copy.deepcopy(scene);g=bad['objects'][0]['geometry']
            if mutation=='unknown':g['unknown']=1
            elif mutation=='bool':g['camera']['scale']=True
            elif mutation=='taper':g['profile']['stations'][1][1]=1.1
            else:g['budget']={'max_shapes':1}
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):compiler.prepare(bad)
        changed=copy.deepcopy(scene);changed['objects'][0]['geometry']['camera']['scale']=30
        q=compiler.prepare(changed)[3][0].geometry.payload
        self.assertNotEqual(p.bounds,q.bounds);self.assertEqual(p.source,q.source)
        self.assertNotEqual(dict(p.anchors)['upper_axis'][1],dict(q.anchors)['upper_axis'][1])
        with self.assertRaises(ValueError):default_registry().get('hollow_surface')


if __name__=='__main__':unittest.main()
