# SPDX-License-Identifier: MIT
"""Explicit Scene adapter transforms, endpoint composition, costs and replay."""
import copy
from dataclasses import asdict,replace
from itertools import repeat
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from pptx_primitives import Canvas
from scene_compiler import (SceneCompiler,PreparedGeometry,PreparationContext,Parameters,default_registry)
from spatial_sweep_surface import (SpatialSweepBudget,prepare_spatial_sweep,emit_spatial_sweep)
from scene_spatial_sweep import register_spatial_sweep_scene
from build_scene_spatial_sweep_benchmark import make_scene,prepared_nodes,saved_scene_oracle,registry
from audit_pptx import audit


class SceneSpatialSweepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene=make_scene(0);cls.compiler=SceneCompiler(registry=registry());cls.nodes=prepared_nodes(cls.compiler,cls.scene)
        cls.geometry=cls.scene['objects'][2]['children'][0]['children'][0]['geometry']
        cls.parameters=Parameters(cls.scene['parameters'])
        cls.context=PreparationContext(cls.parameters,(75,115),1)

    def test_opt_in_registration_alias_duplicate_and_budget_type(self):
        self.assertNotIn('spatial_sweep',default_registry().kinds)
        registered=register_spatial_sweep_scene(default_registry(),PreparedGeometry,kind='spatial_sweep_custom')
        self.assertIn('spatial_sweep_custom',registered.kinds)
        with self.assertRaises(ValueError):register_spatial_sweep_scene(registered,PreparedGeometry,kind='spatial_sweep_custom')
        with self.assertRaises(ValueError):register_spatial_sweep_scene(default_registry(),PreparedGeometry,budget={})
        with self.assertRaises(ValueError):register_spatial_sweep_scene(default_registry(),None)
        with self.assertRaises(ValueError):default_registry().get('spatial_sweep')

    def test_numeric_fields_resolve_without_mutating_source_or_world_units(self):
        geometry=copy.deepcopy(self.geometry);before=copy.deepcopy(geometry)
        geometry['sweep']['cubics'][0][0]=['-4','start_y','0']
        geometry['sweep']['initial_normal']=['0','1','0']
        geometry['tolerance']={'contour_px':'fit','color_rgb':'14','seam_rgb':'10','cover_width_px':'.55'}
        ctx=PreparationContext(Parameters({**self.scene['parameters'],'start_y':0,'fit':.06}),(23,17),1.2)
        prepared=registry().get('spatial_sweep').prepare(geometry,ctx);plan=prepared.payload
        self.assertEqual(plan.sweep.cubics[0][0],(-4,0,0));self.assertEqual(plan.sweep.radii[0],(.45,.55,.4,.5))
        self.assertEqual(plan.appearance.light,(-.4,.7,1));self.assertEqual(plan.camera.origin,(311,197));self.assertEqual(plan.camera.scale,45.6)
        self.assertEqual(prepared.shape_count,plan.cost.shapes);self.assertEqual(prepared.path_commands,plan.cost.commands);self.assertEqual(prepared.bounds,plan.bounds)
        self.assertEqual(before,self.geometry)
        self.assertEqual(geometry['sweep']['cubics'][0][0],['-4','start_y','0'])

    def test_nested_uniform_page_transform_changes_camera_only(self):
        scene=copy.deepcopy(self.scene);scene['parameters']['page_scale']=1.1
        source_root=scene['objects'][2];source_root['transform']['translate']=[11,19]
        domain=source_root['children'][0];domain['transform']={'translate':[23,17],'scale':.9}
        feed=domain['children'][0];feed['transform']={'translate':[7,5],'scale':.8}
        node=prepared_nodes(self.compiler,scene)['Feed'];plan=node.geometry.payload
        total_scale=1.1*.9*.8
        origin=(11+1.1*23+1.1*.9*7+total_scale*240,19+1.1*17+1.1*.9*5+total_scale*150)
        for actual,expected in zip(plan.camera.origin,origin):self.assertAlmostEqual(actual,expected,places=10)
        self.assertAlmostEqual(plan.camera.scale,38*total_scale,places=10)
        self.assertEqual(plan.sweep,self.nodes['Feed'].geometry.payload.sweep)
        self.assertEqual(plan.appearance,self.nodes['Feed'].geometry.payload.appearance)
        for endpoint,index in (('start',0),('end',-1)):
            self.assertEqual(dict(plan.anchors)[endpoint],plan.camera.project(plan.sweep.cubics[index][index])[:2])

    def test_root_bbox_anchor_reprepare_translates_endpoint_anchors(self):
        baseline=self.nodes['Apparatus'].geometry.bounds;cx=(baseline[0]+baseline[2])/2;cy=(baseline[1]+baseline[3])/2
        scene=copy.deepcopy(self.scene);scene['objects'].insert(0,{'id':'Reference','type':'rect','geometry':{'x':cx+12,'y':cy-16,'width':10,'height':10},'style':{'fill':'DDDDDD'}})
        scene['objects'][3]['layout']={'target':'Reference','self_anchor':'center','target_anchor':'center'}
        nodes=prepared_nodes(self.compiler,scene);compiled=self.compiler.compile(scene)
        self.assertEqual(tuple(round(v,8) for v in compiled.layout.translations['Apparatus']),(17,-11))
        for identity in ('Feed','Product'):
            old=self.nodes[identity].geometry.payload;new=nodes[identity].geometry.payload
            for (name,p),(same,q) in zip(old.anchors,new.anchors):
                self.assertEqual(name,same);self.assertAlmostEqual(q[0]-p[0],17,places=8);self.assertAlmostEqual(q[1]-p[1],-11,places=8)
            self.assertEqual(old.sweep,new.sweep);self.assertEqual(old.appearance,new.appearance)
        label=compiled.layout.anchors['Feed label']['bottom_left'];target=compiled.layout.anchors['Feed']['top_left']
        self.assertAlmostEqual(label[0],target[0]);self.assertAlmostEqual(label[1],target[1]-18)

    def test_existing_scene_arithmetic_rebinds_explicit_end_link_after_parameter_change(self):
        scene=copy.deepcopy(self.scene)
        scene['parameters'].update({'page_scale':.88,'view_scale':40,'radius_factor':.88,'receiver_x':815})
        before=copy.deepcopy(scene);compiled=self.compiler.compile(scene)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'changed.pptx';compiled.canvas.save(path);result=saved_scene_oracle(path,scene,self.compiler,dense=False)
        self.assertLess(result['saved_anchor_error_px'],.0015);self.assertLess(max(result['saved_endpoint_tangent_angle_degrees']),.05)
        self.assertEqual(scene,before)
        self.assertAlmostEqual(result['world_radii']['Feed'][0][0],.45*.88)
        self.assertEqual(result['world_lights']['Product'],(-.4,.7,1))

    def test_actual_scene_compile_two_variants_cost_metadata_audit_and_saved_source_oracle(self):
        with tempfile.TemporaryDirectory() as directory:
            for variant in (0,1):
                scene=make_scene(variant);original=copy.deepcopy(scene)
                with patch('scene_compiler.Canvas',wraps=Canvas) as constructor:compiled=self.compiler.compile(scene)
                constructor.assert_called_once();self.assertEqual(scene,original)
                self.assertTrue({'Feed','Product','Endpoint transfer','Transfer shaft','Transfer head','Feed label','Product label'}<=set(compiled.objects))
                path=Path(directory)/(str(variant)+'.pptx');compiled.canvas.save(path)
                report=audit(path,require_native=True);self.assertFalse(report['errors']);self.assertFalse(report['warnings']);self.assertFalse(report['media_files'])
                evidence=saved_scene_oracle(path,scene,self.compiler,dense=False)
                self.assertEqual(evidence['native_shapes'],evidence['declared_shapes']);self.assertEqual(evidence['path_commands'],evidence['declared_commands'])
                identity=compiled.objects['Feed']._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0]
                meta=json.loads(identity.xpath('./a:extLst/a:ext/*')[0].text)
                self.assertEqual(meta['scene_id'],'Feed');self.assertEqual(meta['scene_type'],'spatial_sweep')

    def test_unknown_schema_dimensions_generators_and_numeric_bool_refuse(self):
        invalid=[]
        for section in ('sweep','camera','appearance','tolerance'):
            g=copy.deepcopy(self.geometry);g.setdefault(section,{})['unrecognized']=1;invalid.append(g)
        g=copy.deepcopy(self.geometry);g['budget']={'max_patches':999};invalid.append(g)
        g=copy.deepcopy(self.geometry);g['sweep']['cubics']=repeat(g['sweep']['cubics'][0]);invalid.append(g)
        g=copy.deepcopy(self.geometry);g['sweep']['cubics'][0][0]=[1,2];invalid.append(g)
        g=copy.deepcopy(self.geometry);g['sweep']['radii'][0][0]=True;invalid.append(g)
        g=copy.deepcopy(self.geometry);g['camera']['origin']=[1,2,3];invalid.append(g)
        g=copy.deepcopy(self.geometry);g['appearance']['light']=[1,2];invalid.append(g)
        g=copy.deepcopy(self.geometry);g['appearance']=[];invalid.append(g)
        g=copy.deepcopy(self.geometry);g['tolerance']=None;invalid.append(g)
        for g in invalid:
            with self.subTest(geometry=str(g)[:70]),self.assertRaises(ValueError):registry().get('spatial_sweep').prepare(g,self.context)

    def test_unsupported_transform_projection_native3d_and_context_refuse_before_canvas(self):
        invalid=[]
        for transform in ({'rotate':20},{'scale':[1,2]},{'scale':-1},{'shear':[.1,0]},{'matrix':[1,0,0,1,0,0]}):
            scene=copy.deepcopy(self.scene);scene['objects'][2]['transform']=transform;invalid.append(scene)
        scene=copy.deepcopy(self.scene);scene['objects'][2]['children'][0]['children'][0]['native3d']={'depth':10};invalid.append(scene)
        scene=copy.deepcopy(self.scene);scene['objects'][2]['children'][0]['children'][0]['geometry']['camera']['projection']='perspective';invalid.append(scene)
        for scene in invalid:
            with patch('scene_compiler.Canvas') as constructor,self.assertRaises(ValueError):self.compiler.compile(scene)
            constructor.assert_not_called()
        for scale in (0,-1,float('nan'),True):
            with self.assertRaises(ValueError):registry().get('spatial_sweep').prepare(self.geometry,replace(self.context,scale=scale))

    def test_aggregate_and_registration_budgets_are_checked_before_canvas(self):
        shapes=sum(1 if n.kind=='group' else n.geometry.shape_count for n in self.nodes.values())
        commands=sum(n.geometry.path_commands for n in self.nodes.values() if n.kind!='group')
        exact=SceneCompiler(registry=registry(),max_shapes=shapes,max_path_commands=commands);self.assertIsNotNone(exact.compile(self.scene))
        for kwargs in ({'max_shapes':shapes-1},{'max_path_commands':commands-1}):
            with patch('scene_compiler.Canvas') as constructor,self.assertRaises(ValueError):SceneCompiler(registry=registry(),**kwargs).compile(self.scene)
            constructor.assert_not_called()
        for budget in (SpatialSweepBudget(max_patches=0),SpatialSweepBudget(max_shapes=1),SpatialSweepBudget(max_commands=1)):
            with patch('scene_compiler.Canvas') as constructor,self.assertRaises(ValueError):SceneCompiler(registry=register_spatial_sweep_scene(default_registry(),PreparedGeometry,budget=budget)).compile(self.scene)
            constructor.assert_not_called()

    def test_adapter_emit_replay_rejects_forged_payload_before_any_path(self):
        plan=self.nodes['Feed'].geometry.payload;canvas=Canvas();leaf=canvas.rect('Existing',1,2,30,40,'123456');before=canvas.slide._element.xml
        for forged in (replace(plan,cost=replace(plan.cost,shapes=0)),replace(plan,layers=plan.layers*20),replace(plan,canonical_evidence='{}')):
            with patch.object(canvas,'path',wraps=canvas.path) as path,self.assertRaises(ValueError):registry().get('spatial_sweep').emit(canvas,'Bad',forged,{})
            path.assert_not_called();self.assertEqual(canvas.slide._element.xml,before);self.assertIs(canvas.slide.shapes[0]._element,leaf._element)

    def test_adapter_emit_preserves_kernel_identity_transaction_on_late_failure(self):
        plan=self.nodes['Feed'].geometry.payload;canvas=Canvas();leaf=canvas.rect('Existing leaf',1,2,30,40,'123456');group=canvas.group('User group',[leaf]);before=canvas.slide._element.xml;nodes=tuple(canvas.slide._element.iter());original=canvas.path;count=0
        def injected(*a,**k):
            nonlocal count
            count+=1
            if count==2:leaf.name='changed';canvas.slide._element.set('showMasterSp','0');raise RuntimeError('injected native failure')
            return original(*a,**k)
        with patch.object(canvas,'path',side_effect=injected),self.assertRaisesRegex(RuntimeError,'injected native'):registry().get('spatial_sweep').emit(canvas,'Bad',plan,{})
        self.assertEqual(before,canvas.slide._element.xml);self.assertEqual(nodes,tuple(canvas.slide._element.iter()));leaf.name='Still usable';self.assertEqual(group.shapes[0].name,'Still usable')

    def test_adapter_emit_is_kernel_geometry_without_added_layers_or_style_repaint(self):
        plan=self.nodes['Feed'].geometry.payload;a,b=Canvas(),Canvas()
        direct=emit_spatial_sweep(a,'Same',plan);adapted=registry().get('spatial_sweep').emit(b,'Same',plan,{'fill':'FF0000','stroke':'00FF00'})
        self.assertEqual(direct._element.xml,adapted._element.xml)


if __name__=='__main__':unittest.main()
