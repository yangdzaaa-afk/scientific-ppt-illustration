# SPDX-License-Identifier: MIT
"""Opaque output vs provenance diff, exact-class validation and runtime guards."""
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'tests')]
from scene_compiler import SceneCompiler
from scene_diff import diff_scenes,_scene_snapshot
from scene_diff_mesh import MESH_SCENE_COMPARISON
from scene_mesh import PreparedOpaqueMeshScene,PreparedProcessedMeshScene
from spatial_geometry import PreparedMeshScene
from mesh_visibility import PreparedOpaqueScene
from scene_update import _runtime_hashes,create_update_plan,apply_update
from scene_baseline import version_state,seed_bundle,load_bundle
from test_scene_mesh_visibility import example,hidden_scene,HAS_GEOMETRY


def snapshot(source,identity='surface'):return _scene_snapshot(source,SceneCompiler())['nodes'][identity]
def row(report,identity='surface'):return next(r for r in report['changes'] if r['scene_id']==identity)


class VisibilityRuntimeGuardTests(unittest.TestCase):
    def test_hash_membership_stale_plan_and_bundle_use_existing_guard(self):
        self.assertIn('mesh_visibility.py',_runtime_hashes())
        self.assertEqual(version_state()['runtime_sha256']['mesh_visibility.py'],_runtime_hashes()['mesh_visibility.py'])
        source={'schema_version':1,'page':{'width':800,'height':500},'objects':[
            {'id':'rect','type':'rect','geometry':{'x':50,'y':50,'width':100,'height':100}}]}
        revised=deepcopy(source);revised['objects'][0]['geometry']['x']=70
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);baseline=root/'base.pptx';SceneCompiler().compile(source).canvas.save(baseline)
            plan=create_update_plan(source,revised,baseline,baseline)
            bundle=seed_bundle(source,baseline,root/'bundle',actor='worker-test',reason='Runtime guard regression')
            old=version_state();original_hash=__import__('scene_update')._file_hash
            def changed_hash(path):return 'f'*64 if Path(path).name=='mesh_visibility.py' else original_hash(path)
            with patch('scene_update._file_hash',side_effect=changed_hash):
                new=version_state()
                self.assertNotEqual(new,old)
                self.assertEqual(new['runtime_sha256']['mesh_visibility.py'],'f'*64)
                with self.assertRaisesRegex(ValueError,'stale plan runtime'):apply_update(plan,root/'must-not-exist.pptx')
                with self.assertRaisesRegex(ValueError,'stale bundle'):load_bundle(root/'bundle')
            self.assertFalse((root/'must-not-exist.pptx').exists())
            self.assertEqual(load_bundle(root/'bundle').sha256,bundle.sha256)


@unittest.skipUnless(HAS_GEOMETRY,'optional Shapely visibility environment')
class SceneDiffMeshVisibilityTests(unittest.TestCase):
    def test_same_scene_noop_and_complete_versioned_output_and_source_evidence(self):
        source=example();self.assertEqual(diff_scenes(source,source)['changes'],[])
        node=snapshot(source,'compound');details=node['builtin_comparison']
        self.assertEqual(details['comparison_schema'],'builtin.mesh_scene/output-v2')
        self.assertEqual(details['mode'],'opaque_local_depth')
        self.assertEqual(details['raw_geometry'],source['objects'][1]['geometry'])
        raw=details['resolved_geometry'][0];processed=details['processed_geometry'][0]
        self.assertEqual(len(raw['faces']),3);self.assertEqual(len(processed['faces']),1)
        self.assertEqual(details['processing_reports'][0]['report']['face_map'],(0,0,0))
        report=details['visibility_report']
        rear=next(r for r in report['visible_regions'] if r['source']==('Rear panel',0))
        self.assertEqual(len(rear['polygons']),2);self.assertEqual(sum(len(h) for _,h in rear['polygons']),2)
        self.assertEqual(len(node['geometry']),details['preparation_cost']['shape_count']-1)
        self.assertEqual(len(node['style']['objects']),len(node['geometry']))
        self.assertTrue(any(g['kind']=='visible_source_edge' for g in node['geometry']))
        self.assertTrue(any(g['kind']=='depth_occlusion_cut' for g in node['geometry']))
        json.dumps(node,allow_nan=False)
        compiled=SceneCompiler().compile(source)
        self.assertEqual(diff_scenes(source,compiled.record())['changes'],[])

    def test_hidden_source_color_geometry_options_and_processing_mapping_are_declared_only(self):
        source=hidden_scene();source['objects'][0]['geometry']['layers'][0]['processing']={'clean':{'compact_unused':True}}
        mutations=[lambda g:g['layers'][0]['vertices'][0].__setitem__(0,-.9),
                   lambda g:g['layers'][0].update(fill='334455'),
                   lambda g:g['opaque_visibility'].update(tolerance={'depth':2e-8}),
                   lambda g:g['opaque_visibility'].update(budget={'max_pair_tests':1000}),
                   lambda g:g['layers'][0]['vertices'].append([9,9,-1])]
        for mutate in mutations:
            revised=deepcopy(source);mutate(revised['objects'][0]['geometry'])
            with self.subTest(mutate=mutate):
                report=diff_scenes(source,revised)
                self.assertEqual(report['affected_ids'],[])
                self.assertEqual(report['declared_changed_ids'],['surface'])
                self.assertEqual(report['dependency_candidates'],['surface'])
                self.assertTrue(any(c.startswith('builtin_') for c in row(report)['categories']))
        # Face/vertex source changes that cleaning removes still retain maps.
        revised=deepcopy(source);layer=revised['objects'][0]['geometry']['layers'][0]
        layer['vertices'].append(layer['vertices'][0][:]);layer['faces'].append([4,1,2,3])
        layer['processing']['clean'].update(weld_exact=True,remove_duplicate_faces=True)
        report=diff_scenes(source,revised)
        self.assertEqual(report['affected_ids'],[])
        self.assertIn('builtin_processing_reports',row(report)['categories'])
        self.assertEqual(snapshot(revised)['builtin_comparison']['processing_reports'][0]['report']['face_map'],(0,0))

    def test_numeric_dependencies_are_explicit_transitive_and_literal_fields_are_excluded(self):
        source=hidden_scene();source['parameters']={'w':.6,'copy':.6,'depth':1e-8,'grid':1e-5,'low':-2,
            'high':3,'pairs':100,'local_depth':1,'features':1,'ABCDEF':1,'Hidden':1,'unused':1}
        visibility=source['objects'][0]['geometry']['opaque_visibility']
        visibility.update(edge_mode='features',edge_color='ABCDEF',edge_width='w',depth_clip=['low','high'],
            tolerance={'depth':'depth','overlay_grid_px':'grid'},budget={'max_pair_tests':'pairs'})
        expected=['depth','grid','high','low','pairs','w']
        self.assertEqual(snapshot(source)['parameters'],expected)
        revised=deepcopy(source);revised['objects'][0]['geometry']['opaque_visibility']['edge_width']='copy'
        report=diff_scenes(source,revised)
        self.assertEqual(report['affected_ids'],[]);self.assertIn('parameter_dependencies',row(report)['categories'])
        revised=deepcopy(source);revised['parameters'].update(local_depth=2,features=2,ABCDEF=2,Hidden=2,unused=2)
        self.assertEqual(diff_scenes(source,revised)['changes'],[])
        revised=deepcopy(source);revised['parameters']['depth']=2e-8
        self.assertEqual(diff_scenes(source,revised)['dependency_candidates'],['surface'])

    def test_visible_options_intersection_camera_and_layout_change_appropriate_output(self):
        source=example();source['objects']=source['objects'][:1]
        mutations=[lambda g:g['layers'][0]['vertices'][1].__setitem__(2,1.5),
                   lambda g:g['camera'].update(azimuth=10),
                   lambda g:g['opaque_visibility'].update(edge_mode='none'),
                   lambda g:g['opaque_visibility'].update(edge_color='123456'),
                   lambda g:g['opaque_visibility'].update(depth_clip=[-.5,.5])]
        for mutate in mutations:
            revised=deepcopy(source);mutate(revised['objects'][0]['geometry'])
            # One vertex alone would make a quad nonplanar: move the matching
            # corner to preserve the declared planar scientific surface.
            if revised['objects'][0]['geometry']['layers'][0]['vertices'][1][2]==1.5:
                revised['objects'][0]['geometry']['layers'][0]['vertices'][2][2]=1.5
            with self.subTest(mutate=mutate):self.assertEqual(diff_scenes(source,revised)['affected_ids'],['crossing'])
        source=hidden_scene();source['objects'][0]['layout']={'target':'base','self_anchor':'left','target_anchor':'right','offset':[10,0]}
        source['objects'].append({'id':'base','type':'rect','geometry':{'x':100,'y':100,'width':50,'height':60}})
        revised=deepcopy(source);revised['objects'][1]['geometry']['width']=80
        self.assertEqual(diff_scenes(source,revised)['affected_ids'],['base','surface'])

    def test_unknown_payload_subclass_mismatch_report_source_index_and_cost_are_rejected(self):
        compiler=SceneCompiler();source,parameters,_,nodes,_=compiler.prepare(example());raw=source['objects'][1]['geometry'];node=nodes[1];payload=node.geometry.payload
        class Unknown(PreparedOpaqueMeshScene):pass
        unknown=Unknown(**payload.__dict__)
        bad=[unknown,replace(payload,visibility_options_json='{}'),replace(payload,processing_reports=()),
             replace(payload,statistics=()),replace(payload,visible_regions=(replace(payload.visible_regions[0],source=('Rear panel',99)),)+payload.visible_regions[1:])]
        name,result=payload.processing_reports[0]
        bad.append(replace(payload,processing_reports=((name,replace(result,face_map=(0,0,99))),)))
        bad.append(replace(payload,processing_reports=((name,replace(result,data=replace(result.data,
            vertices=tuple((x,y,z+.1) for x,y,z in result.data.vertices)))),)))
        bad.append(PreparedMeshScene(payload.faces,payload.bounds,0))
        bad.append(PreparedOpaqueScene(**{key:value for key,value in payload.__dict__.items()
            if key not in ('processing_reports','visibility_options_json','page_transform')}))
        for altered in bad:
            changed=replace(node,geometry=replace(node.geometry,payload=altered))
            with self.subTest(type=type(altered)),self.assertRaises(ValueError):MESH_SCENE_COMPARISON.snapshot(raw,changed,parameters,compiler)
        for cost in ({'shape_count':node.geometry.shape_count+1},{'path_commands':node.geometry.path_commands+1},{'shape_count':True}):
            changed=replace(node,geometry=replace(node.geometry,**cost))
            with self.subTest(cost=cost),self.assertRaisesRegex(ValueError,'preparation cost'):MESH_SCENE_COMPARISON.snapshot(raw,changed,parameters,compiler)

    def test_updater_keeps_mesh_replacement_outside_its_property_whitelist(self):
        source=hidden_scene();revised=deepcopy(source);revised['objects'][0]['geometry']['layers'][1]['vertices'][1][0]=2.1
        revised['objects'][0]['geometry']['layers'][1]['vertices'][2][0]=2.1
        with tempfile.TemporaryDirectory() as directory:
            baseline=Path(directory)/'base.pptx';SceneCompiler().compile(source).canvas.save(baseline)
            plan=create_update_plan(source,revised,baseline,baseline)
            self.assertFalse(plan.payload['operations'])
            self.assertTrue(plan.payload['refusals'])
            self.assertTrue(any(r['reason']=='source_component_reconstruction_not_supported' for r in plan.payload['refusals']))


if __name__=='__main__':unittest.main()
