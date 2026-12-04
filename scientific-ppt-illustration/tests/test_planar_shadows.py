# SPDX-License-Identifier: MIT
"""Independent rays, actual DrawingML, finite budgets and prior-node protection."""
from dataclasses import asdict, replace
import importlib.util
import json
from math import sin,cos,radians
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from pptx_primitives import Canvas
from planar_geometry import PolygonRegion
from spatial_geometry import Camera,Mesh
from planar_shadows import (ReceiverPlane,ShadowLight,ShadowStyle,ShadowBudget,
    ShadowOccluder,prepare_planar_shadows,emit_planar_shadows)
from scene_planar_shadows import register_planar_shadow_scene
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from build_planar_shadow_benchmark import native_shapes,saved_oracle,ink,package
from planar_shadow_cases import cases,occluders,box

HAS_SHAPELY=importlib.util.find_spec('shapely') is not None


def sheet(height=1,x=0):
    return Mesh(((x-1,height,-1),(x+1,height,-1),(x+1,height,1),(x-1,height,1)),((0,1,2,3),))


def region():return PolygonRegion(((-4,-3),(4,-3),(4,3),(-4,3)))


def plan(*,mesh=None,light=None,domain=None,camera=None,budget=None,opacity=.4):
    return prepare_planar_shadows(ReceiverPlane(),domain if domain is not None else region(),
        (ShadowOccluder('sheet',mesh if mesh is not None else sheet(),'independent-sheet'),),
        camera if camera is not None else Camera(azimuth=0,elevation=45,origin=(400,330),scale=40),
        light=light if light is not None else ShadowLight(((-.5,1,-.25),(-.25,1,-.25),(0,1,-.25))),
        style=ShadowStyle('223344',opacity),budget=budget if budget is not None else ShadowBudget())


def scene_geometry():
    return {'receiver':{'origin':[0,0,0],'u':[1,0,0],'v':[0,0,-1]},
        'domain':[{'outer':[[-4,-3],[4,-3],[4,3],[-4,3]]}],
        'occluders':[{'id':'sheet','source':'test','vertices':sheet().vertices,'faces':sheet().faces}],
        'camera':{'azimuth':0,'elevation':45,'origin':[400,330],'scale':40},
        'light':{'directions':[[-.3,.8,.6]]},'style':{'rgb':'233344','opacity':.4}}


class ProtocolTests(unittest.TestCase):
    def test_import_registration_and_optional_refusal(self):
        registry=default_registry();register_planar_shadow_scene(registry,PreparedGeometry)
        self.assertIsNotNone(registry.get('planar_shadows'))
        with self.assertRaises(ValueError):default_registry().get('planar_shadows')
        if not HAS_SHAPELY:
            with self.assertRaisesRegex(ImportError,'Shapely'):
                SceneCompiler(registry=registry).compile({'schema_version':1,'page':{'width':1000,'height':675},'objects':[{'id':'shadow','type':'planar_shadows','geometry':scene_geometry()}]})

    def test_typed_input_rejections_without_optional_backend(self):
        for value in ((0,0,0),(True,1,0),(float('nan'),1,0)):
            with self.subTest(value=value),self.assertRaises(ValueError):ShadowLight((value,))
        for dirs in ((),tuple((0,1,0) for _ in range(10))):
            with self.assertRaises(ValueError):ShadowLight(dirs)
        with self.assertRaises(ValueError):ReceiverPlane(u=(2,0,0))
        with self.assertRaises(ValueError):ReceiverPlane(v=(1,0,0))
        for opacity in (0,-1,1.1,True,float('nan')):
            with self.assertRaises(ValueError):ShadowStyle(opacity=opacity)
        for cap in (0,129,True,1.5):
            with self.assertRaises(ValueError):ShadowBudget(max_shapes=cap)
        with self.assertRaises(ValueError):ShadowOccluder('',sheet(),'source')


@unittest.skipUnless(HAS_SHAPELY,'optional Shapely geometry runtime')
class ShadowTests(unittest.TestCase):
    def test_hard_sheet_exact_projection_and_saved_alpha(self):
        p=plan(light=ShadowLight(((-.5,1,-.25),)))
        self.assertEqual(p.cost.samples,1);self.assertEqual(len(p.layers),1)
        self.assertEqual(p.layers[0].count,1);self.assertEqual(p.layers[0].native_alpha,40000)
        # World y=1 projects to x+.5,z+.25; camera az0/elev45.
        expected=(380.,330.+(-.75)*sin(radians(45))*40,460.,330.+1.25*sin(radians(45))*40)
        for a,b in zip(p.bounds,expected):self.assertAlmostEqual(a,b,9)
        c=Canvas();emit_planar_shadows(c,'Projected shadow',p)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'shadow.pptx';package(c,path)
            shapes=native_shapes(path,'Projected shadow')
            self.assertEqual(shapes[0]['alpha'],.4)
            self.assertTrue(ink((420,330),shapes[0]['rings']))

    def test_overlapping_blockers_union_once_per_sample(self):
        original=plan()
        duplicate=prepare_planar_shadows(original.receiver,region(),
            (ShadowOccluder('first',sheet(),'first'),ShadowOccluder('second',sheet(),'second')),
            original.camera,light=original.light,style=original.style)
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        for count in (1,2,3):
            def area(p):return unary_union([Polygon(s,h) for layer in p.layers if layer.count==count for s,h in layer.polygons])
            self.assertEqual(area(original).symmetric_difference(area(duplicate)).area,0)
        self.assertEqual({l.native_alpha for l in original.layers},{l.native_alpha for l in duplicate.layers})
        self.assertEqual(original.native_overlap_area,0)
        self.assertEqual(duplicate.native_overlap_area,0)
        c=Canvas();emit_planar_shadows(c,'Projected shadow',duplicate)
        case={'receiver':original.receiver,'domain':region(),'objects':(('first',sheet(),'000000'),('second',sheet(),'000000')),'camera':original.camera,'light':original.light,'style':original.style}
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'duplicate.pptx';package(c,path)
            evidence=saved_oracle(path,case,duplicate,grid=(51,43))
            self.assertEqual(evidence['ray_native_coverage_mismatch'],0)

    def test_soft_count_partition_and_equal_weight_not_sourceover(self):
        p=plan(opacity=.8)
        self.assertEqual({x.count for x in p.layers},{1,2,3})
        self.assertEqual(p.native_overlap_area,0)
        for layer in p.layers:
            self.assertAlmostEqual(layer.alpha,.8*layer.count/3)
        c=Canvas();emit_planar_shadows(c,'Projected shadow',p)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'soft.pptx';package(c,path)
            actual=native_shapes(path,'Projected shadow')
            self.assertEqual({x['alpha'] for x in actual},{.26667,.53333,.8})
            self.assertNotAlmostEqual(.8*2/3,1-(1-.8/3)**2)

    def test_contact_and_gap_penumbra_width(self):
        contact=plan(mesh=sheet(0));low=plan(mesh=sheet(.5));high=plan(mesh=sheet(2))
        self.assertEqual({x.count for x in contact.layers},{3})
        self.assertEqual(len(contact.layers),1)
        self.assertGreater(high.bounds[2]-high.bounds[0],low.bounds[2]-low.bounds[0])
        self.assertAlmostEqual(high.bounds[2]-high.bounds[0]-(contact.bounds[2]-contact.bounds[0]),40.,8)
        self.assertEqual(contact.layers[0].alpha,.4)

    def test_receiver_holes_and_islands_saved_rays(self):
        domain=PolygonRegion.from_polygons(((((-3,-2),(1,-2),(1,2),(-3,2)),(((-.5,-.5),(-.5,.5),(.5,.5),(.5,-.5)),)),(((2,-2),(3,-2),(3,2),(2,2)),())))
        p=plan(domain=domain,mesh=box(-2.5,.5,-1.5,5,.3,3))
        c=Canvas();emit_planar_shadows(c,'Projected shadow',p)
        case={'receiver':p.receiver,'domain':domain,'objects':(('box',p.occluders[0].mesh,'000000'),),'camera':p.camera,'light':p.light,'style':p.style}
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'holes.pptx';package(c,path)
            evidence=saved_oracle(path,case,p,grid=(67,47))
            self.assertGreater(evidence['outside_receiver_samples'],0)
            self.assertEqual(evidence['ray_native_coverage_mismatch'],0)

    def test_world_rotation_translation_camera_covariance(self):
        p=plan(light=ShadowLight(((-.3,.8,.6),)))
        angle=radians(28);offset=(1.5,.4,-.7)
        def rotate(v):return (v[0]*cos(angle)+v[2]*sin(angle),v[1],-v[0]*sin(angle)+v[2]*cos(angle))
        def point(v):return tuple(a+b for a,b in zip(rotate(v),offset))
        rec=ReceiverPlane(point(p.receiver.origin),rotate(p.receiver.u),rotate(p.receiver.v))
        mesh=Mesh(tuple(point(v) for v in p.occluders[0].mesh.vertices),p.occluders[0].mesh.faces)
        # Shift Camera origin to cancel the translated world projection.
        camera=replace(p.camera,azimuth=p.camera.azimuth+28,origin=(0,0))
        shift=camera.project(offset)
        camera=replace(camera,origin=(p.camera.origin[0]-shift[0],p.camera.origin[1]-shift[1]))
        transformed=prepare_planar_shadows(rec,region(),(ShadowOccluder('sheet',mesh,'rotated'),),camera,
            light=ShadowLight(tuple(rotate(v) for v in p.light.directions)),style=p.style)
        for a,b in zip(p.bounds,transformed.bounds):self.assertAlmostEqual(a,b,8)
        self.assertAlmostEqual(p.layers[0].area,transformed.layers[0].area,7)
        self.assertEqual(p.layers[0].quantized_polygons,transformed.layers[0].quantized_polygons)

    def test_face_and_plane_domain_rejections(self):
        with self.assertRaisesRegex(ValueError,'below receiver'):plan(mesh=sheet(-.1))
        with self.assertRaisesRegex(ValueError,'below receiver'):
            plan(mesh=Mesh(((-1,-.1,-1),(1,.5,-1),(1,.5,1)),((0,1,2),)))
        concave=Mesh(((0,1,0),(2,1,0),(1,1,.5),(2,1,2),(0,1,2)),((0,1,2,3,4),))
        with self.assertRaisesRegex(ValueError,'convex'):plan(mesh=concave)
        crossing=Mesh(((0,1,0),(2,1,2),(0,1,2),(2,1,0)),((0,1,2,3),))
        with self.assertRaises(ValueError):plan(mesh=crossing)
        with self.assertRaisesRegex(ValueError,'orthographic'):plan(camera=Camera(projection='perspective'))
        with self.assertRaisesRegex(ValueError,'edge-on'):plan(camera=Camera(elevation=0))
        with self.assertRaisesRegex(ValueError,'back-facing'):plan(camera=Camera(elevation=-25))
        for direction in ((1,0,0),(0,-1,0),(1,1e-9,0)):
            with self.subTest(direction=direction),self.assertRaisesRegex(ValueError,'light'):plan(light=ShadowLight((direction,)))
        with self.assertRaisesRegex(ValueError,'positive area'):plan(domain=PolygonRegion.empty())
        with self.assertRaisesRegex(ValueError,'miss receiver'):plan(mesh=sheet(1,20))

    def test_budget_preflight_exact_cost_and_only_lower_caps(self):
        for kwargs in ({'max_vertices':3},{'max_faces':1,'max_projected_vertices':3},{'max_samples':1},{'max_booleans':2},{'max_intermediate_vertices':4},{'max_commands':4},{'max_shapes':1}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):plan(budget=ShadowBudget(**kwargs))
        p=plan();caps=replace(p.budget,max_shapes=p.cost.shapes,max_commands=p.cost.commands,max_booleans=p.cost.reserved_booleans)
        q=plan(budget=caps)
        self.assertEqual(p.layers,q.layers)
        self.assertLessEqual(p.cost.booleans,p.cost.reserved_booleans)
        with self.assertRaises(ValueError):ShadowBudget(max_samples=10)
        with self.assertRaises(ValueError):ShadowBudget(max_faces=True)

    def test_corrupt_plan_replay_precedes_canvas_calls(self):
        p=plan();c=Canvas();prior=c.rect('Prior',3,3,20,20,'ABCDEF');before=c.slide._element.xml
        bad=(replace(p,layers=p.layers*2),replace(p,cost=replace(p.cost,commands=1)),
             replace(p,layers=(replace(p.layers[0],native_alpha=1),)+p.layers[1:]),
             replace(p,source_sha256='0'*64),replace(p,bounds=(0,0,10,10)),
             replace(p,budget=replace(p.budget,max_commands=1)),replace(p,frame=(0,0,100,100)),
             replace(p,native_receiver_leakage_area=42),replace(p,layers=list(p.layers)))
        for corrupt in bad:
            with self.subTest(corrupt=corrupt.source_sha256),patch.object(c,'path',side_effect=AssertionError('Canvas called')) as spy:
                with self.assertRaises(ValueError):emit_planar_shadows(c,'Shadow',corrupt)
                spy.assert_not_called();self.assertEqual(c.slide._element.xml,before)
                self.assertIs(c.slide.shapes[0]._element,prior._element)

    def test_rollback_and_silent_mutation_protect_all_prior_nodes(self):
        for mode in ('raise','silent','order','replace-identical','group-fail'):
            with self.subTest(mode=mode):
                c=Canvas();a=c.rect('Outer leaf',2,2,20,20,'AABBCC');b=c.text('Text','prior',25,25,100,20)
                inner=c.group('Inner',(a,b));d=c.rect('Sibling',140,2,30,20,'8899AA');outer=c.group('Outer',(inner,d))
                c.slide._element.append(etree.Comment('prior comment'));c.slide._element.append(etree.ProcessingInstruction('prior','keep'))
                nodes=tuple(c.slide._element.iter());before=etree.tostring(c.slide._element);original=c.path;changed=False
                def corrupt(*args,**kwargs):
                    nonlocal changed
                    result=original(*args,**kwargs)
                    if changed:return result
                    changed=True
                    if mode=='replace-identical':
                        from copy import deepcopy
                        a._element.getparent().replace(a._element,deepcopy(a._element))
                    elif mode=='order':inner._element.insert(2,b._element)
                    else:
                        outer.name='mutated';a.name='changed';b.text_frame.paragraphs[0].runs[0].text='modified'
                        a._element.getparent().remove(a._element);outer._element.insert(2,d._element)
                    if mode in ('raise','order'):raise RuntimeError('original failure')
                    return result
                if mode=='group-fail':
                    target=patch.object(c,'group',side_effect=RuntimeError('group failure'))
                else:target=patch.object(c,'path',side_effect=corrupt)
                with target:
                    with self.assertRaises((RuntimeError,ValueError)):emit_planar_shadows(c,'Shadow',plan())
                self.assertEqual(etree.tostring(c.slide._element),before)
                self.assertEqual(tuple(c.slide._element.iter()),nodes)
                a.name='Edited after rollback';self.assertEqual(a.name,'Edited after rollback')

    def test_success_appends_one_root_preserving_handles_order(self):
        c=Canvas();a=c.rect('User',1,1,20,20,'AABBCC');b=c.text('Text','Keep',25,25,100,20);g=c.group('Group',(a,b))
        state=etree.tostring(g._element);nodes=tuple(g._element.iter())
        result=emit_planar_shadows(c,'Shadow',plan())
        self.assertEqual(len(c.slide.shapes),2);self.assertEqual(c.slide.shapes[1].name,'Shadow')
        self.assertEqual(etree.tostring(g._element),state);self.assertEqual(tuple(g._element.iter()),nodes)
        a.name='Edit remains live';self.assertEqual(g.shapes[0].name,'Edit remains live')

    def test_scene_adapter_parameters_nested_scale_anchor_and_cost(self):
        registry=default_registry();register_planar_shadow_scene(registry,PreparedGeometry)
        geometry=scene_geometry();geometry['occluders'][0]['vertices']=[list(p) for p in sheet().vertices]
        geometry['occluders'][0]['vertices'][0][1]='height'
        compiler=SceneCompiler(registry=registry)
        source={'schema_version':1,'page':{'width':1200,'height':675},'parameters':{'height':1},'objects':[
            {'id':'assembly','type':'group','transform':{'translate':[10,15],'scale':1.2},'children':[{'id':'shadow','type':'planar_shadows','geometry':geometry}]}]}
        compiled=compiler.compile(source)
        shadow=compiled.objects['shadow'];self.assertGreater(len(shadow.shapes),0)
        self.assertEqual(shadow.name,'shadow')
        broken=json.loads(json.dumps(source));broken['objects'][0]['children'][0]['geometry']['unknown']=1
        with self.assertRaises(ValueError):compiler.prepare(broken)
        broken=json.loads(json.dumps(source));broken['objects'][0]['children'][0]['geometry']['style']['opacity']=True
        with self.assertRaises(ValueError):compiler.prepare(broken)
        anchored={'schema_version':1,'page':{'width':1200,'height':675},'objects':[
            {'id':'target','type':'rect','geometry':{'x':40,'y':250,'width':100,'height':40}},
            {'id':'shadow','type':'planar_shadows','geometry':scene_geometry(),
             'layout':{'target':'target','self_anchor':'left','target_anchor':'right','offset':[30,0]}}]}
        anchored_result=compiler.compile(anchored)
        record=anchored_result.record()
        self.assertIsNotNone(anchored_result.objects['shadow'])
        self.assertIn('shadow',record['objects'])
        self.assertAlmostEqual(anchored_result.layout.bounds['shadow'][0],170.,8)
        self.assertAlmostEqual((anchored_result.layout.bounds['shadow'][1]+anchored_result.layout.bounds['shadow'][3])/2,270.,8)

    def test_nine_samples_and_native_alpha_quantization(self):
        p=plan(light=ShadowLight(tuple((-.5,1,-.25) for _ in range(9))),opacity=.123456)
        self.assertEqual(p.cost.samples,9)
        self.assertEqual({x.count for x in p.layers},{9})
        self.assertEqual({x.native_alpha for x in p.layers},{12346})
        self.assertLessEqual(p.max_alpha_quantization_error,5e-6)
        c=Canvas();emit_planar_shadows(c,'Projected shadow',p)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'nine.pptx';package(c,path)
            self.assertEqual({s['alpha'] for s in native_shapes(path,'Projected shadow')},{.12346})

    def test_retained_five_direction_sliver_refuses_before_canvas(self):
        case=cases()[0]
        light=ShadowLight(((-.85,2,-.8),(-1.05,2,-.8),(-.65,2,-.8),(-.85,2,-1),(-.85,2,-.6)))
        with self.assertRaisesRegex(ValueError,'Invalid polygon'):
            prepare_planar_shadows(case['receiver'],case['domain'],occluders(case),case['camera'],light=light,style=case['style'])

    def test_parent_camera_light_contract_six_meshes(self):
        for case in cases():
            p=prepare_planar_shadows(case['receiver'],case['domain'],occluders(case),replace(case['camera'],azimuth=45,elevation=25),light=ShadowLight(((-.3,.8,.6),)),style=case['style'])
            self.assertGreater(len(p.layers),0)
            self.assertEqual(p.receiver.normal,(0.,1.,0.))

    def test_six_scientific_cases_saved_xml_rays_audit_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            total=0
            for case in cases():
                p=prepare_planar_shadows(case['receiver'],case['domain'],occluders(case),case['camera'],light=case['light'],style=case['style'])
                c=Canvas();emit_planar_shadows(c,'Projected shadow',p)
                path=Path(d)/(case['id']+'.pptx');package(c,path)
                evidence=saved_oracle(path,case,p,grid=(37,31));total+=evidence['world_ray_samples']
                self.assertEqual(evidence['ray_native_coverage_mismatch'],0)
                self.assertLessEqual(p.native_overlap_area,.02);self.assertLessEqual(p.native_receiver_leakage_area,.1)
                reopened=Presentation(path);again=Path(d)/(case['id']+'-again.pptx');reopened.save(again)
                self.assertEqual(native_shapes(path,'Projected shadow'),native_shapes(again,'Projected shadow'))
            self.assertGreater(total,6000)


if __name__=='__main__':unittest.main()
