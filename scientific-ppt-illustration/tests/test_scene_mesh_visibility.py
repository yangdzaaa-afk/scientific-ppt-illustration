# SPDX-License-Identifier: MIT
"""Strict Scene IR visibility, source mappings, exact costs and transactions."""
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from audit_pptx import audit
from edit_native import _metadata,_identity
from pptx import Presentation
from pptx_primitives import Canvas
from scene_compiler import SceneCompiler,default_registry
from scene_mesh import PreparedOpaqueMeshScene,PreparedProcessedMeshScene
from spatial_geometry import Camera,Mesh,MeshLayer,PreparedMeshScene
from mesh_visibility import prepare_opaque_scene
from mesh_visibility_oracle import verify_visibility

HAS_GEOMETRY=importlib.util.find_spec('shapely') is not None


def read_semantic_metadata(shape):return _metadata(_identity(shape._element))


def example():return json.loads((ROOT/'examples/scenes/mesh-opaque-visibility.json').read_text())


def hidden_scene():
    source=example();source['objects']=source['objects'][:1];source['parameters']={}
    source['objects'][0]['id']='surface';source['objects'][0]['geometry']={
        'camera':{'azimuth':0,'elevation':0,'origin':[300,250],'scale':40},'ambient':1,
        'opaque_visibility':{'mode':'local_depth','edge_mode':'none'},'layers':[
            {'name':'Hidden','vertices':[[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]],'faces':[[0,1,2,3]],'fill':'719CAC'},
            {'name':'Front','vertices':[[-2,-2,1],[2,-2,1],[2,2,1],[-2,2,1]],'faces':[[0,1,2,3]],'fill':'BC7964'}]}
    return source


def model_layers(geometry,parameters):
    return tuple(MeshLayer(layer['name'],Mesh(tuple(tuple(parameters.numeric(v) for v in p) for p in layer['vertices']),
        tuple(map(tuple,layer['faces']))),layer.get('fill','719CAC')) for layer in geometry['layers'])


@unittest.skipUnless(HAS_GEOMETRY,'optional Shapely visibility environment')
class SceneMeshVisibilityTests(unittest.TestCase):
    def test_json_compound_holes_islands_and_raw_to_processed_mapping(self):
        source=example();original=deepcopy(source);nodes=SceneCompiler().prepare(source)[3]
        crossing,compound=(node.geometry.payload for node in nodes[:2])
        self.assertIs(type(crossing),PreparedOpaqueMeshScene);self.assertIs(type(compound),PreparedOpaqueMeshScene)
        rear=next(r for r in compound.visible_regions if r.source==('Rear panel',0))
        self.assertEqual(len(rear.polygons),2);self.assertEqual(sum(len(holes) for _,holes in rear.polygons),2)
        self.assertEqual(sum(row[0]=='Z' for row in rear.commands),4)
        report=dict(compound.processing_reports)['Rear panel']
        self.assertEqual(report.face_map,(0,0,0));self.assertEqual(report.vertex_map[4],report.vertex_map[0])
        self.assertIsNone(report.vertex_map[5]);self.assertEqual(len(report.data.faces),1)
        self.assertEqual(source,original)

    def test_independent_rays_agree_for_both_scene_ir_objects_and_default_crossing_fails(self):
        source,parameters,_,nodes,_=SceneCompiler().prepare(example())
        for raw,node in zip(source['objects'][:2],nodes[:2]):
            payload=node.geometry.payload;geometry=raw['geometry']
            layers=[]
            reports=dict(payload.processing_reports)
            for layer in geometry['layers']:
                mesh=reports[layer['name']].data.to_mesh() if layer['name'] in reports else model_layers({'layers':[layer]},parameters)[0].mesh
                layers.append(MeshLayer(layer['name'],mesh,layer.get('fill','719CAC')))
            camera=Camera(**{k:tuple(v) if k=='origin' else v for k,v in geometry['camera'].items()})
            from spatial_geometry import prepare_mesh_scene
            default=prepare_mesh_scene(layers,camera,seam_width=0)
            oracle=verify_visibility(layers,camera,payload,default,grid=37,edge_samples=17)
            self.assertEqual(oracle['surface_source_mismatches'],0);self.assertEqual(oracle['native_surface_source_mismatches'],0)
            self.assertEqual(oracle['hidden_interval_mismatches'],0)
            if raw['id']=='crossing':self.assertGreater(oracle['centroid_source_mismatches'],0)

    def test_hidden_projected_faces_consume_no_emitted_shape_or_command_slots(self):
        source=hidden_scene();geometry=SceneCompiler().prepare(source)[3][0].geometry
        self.assertEqual(len(geometry.payload.projected_faces),2)
        self.assertEqual(len(geometry.payload.visible_regions),1)
        self.assertEqual((geometry.shape_count,geometry.path_commands),(2,5))
        compiled=SceneCompiler(max_shapes=2,max_path_commands=5).compile(source)
        self.assertEqual(len(compiled.canvas.slide._element.xpath('.//p:sp | .//p:grpSp')),2)
        self.assertEqual(len(compiled.canvas.slide._element.xpath('.//a:path/*')),5)
        for settings in ({'max_shapes':1},{'max_path_commands':4}):
            with patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):SceneCompiler(**settings).compile(source)
            canvas.assert_not_called()

    def test_costs_equal_actual_recursive_native_objects_and_commands(self):
        source=example();prepared=SceneCompiler().prepare(source)[3];compiled=SceneCompiler().compile(source)
        for node in prepared[:2]:
            group=compiled.objects[node.identity]
            self.assertEqual(node.geometry.shape_count,len(group._element.xpath('.//p:sp | .//p:grpSp'))+1)
            self.assertEqual(node.geometry.path_commands,len(group._element.xpath('.//a:path/*')))
        total=sum(node.geometry.shape_count for node in prepared)
        self.assertEqual(total,len(compiled.canvas.slide._element.xpath('.//p:sp | .//p:grpSp')))
        SceneCompiler(max_shapes=total).compile(source)
        with patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):SceneCompiler(max_shapes=total-1).compile(source)
        canvas.assert_not_called()

    def test_layout_reprepare_and_parent_transform_preserve_model_depth_and_reports(self):
        source=example();mesh=source['objects'][1];source['objects']=[mesh]
        mesh['geometry']['opaque_visibility']['depth_clip']=[-4,4]
        mesh['transform']={'translate':[5,10],'scale':1.5}
        mesh['layout']={'target':'base','self_anchor':'left','target_anchor':'right','offset':[20,0]}
        source['objects'].append({'id':'base','type':'rect','geometry':{'x':100,'y':200,'width':80,'height':100}})
        one=SceneCompiler().prepare(source)[3][0].geometry.payload
        revised=deepcopy(source);revised['objects'][-1]['geometry']['width']=110
        two=SceneCompiler().prepare(revised)[3][0].geometry.payload
        self.assertAlmostEqual(two.bounds[0]-one.bounds[0],30)
        self.assertEqual(one.processing_reports,two.processing_reports)
        self.assertEqual(one.depth_clip,(-4,4));self.assertEqual(one.tolerances.depth,1e-8)
        self.assertAlmostEqual(one.edge_width,.9)
        nested=example();child=nested['objects'][0];child.pop('layout',None)
        nested['objects']=[{'id':'parent','type':'group','transform':{'translate':[20,30],'scale':.8},'children':[child]}]
        payload=SceneCompiler().prepare(nested)[3][0].children[0].geometry.payload
        self.assertEqual(payload.page_transform,(20,30,.8));self.assertEqual(payload.depth_clip,(-5,5))

    def test_strict_options_bad_fills_and_visibility_budget_fail_before_canvas(self):
        bad=[{'mode':'centroid'},{'mode':'local_depth','unknown':1},
             {'mode':'local_depth','edge_width':True},{'mode':'local_depth','edge_mode':'=features'},
             {'mode':'local_depth','edge_color':'edge_px'},{'mode':'local_depth','depth_clip':None},
             {'mode':'local_depth','depth_clip':[2,-2]},{'mode':'local_depth','depth_clip':[0,True]},
             {'mode':'local_depth','tolerance':{'depth':True}},
             {'mode':'local_depth','tolerance':{'unknown':1}},
             {'mode':'local_depth','budget':{'max_pair_tests':True}},
             {'mode':'local_depth','budget':{'max_faces':1}},
             {'mode':'local_depth','budget':{'max_pair_tests':1}},
             {'mode':'local_depth','budget':{'max_work_vertices':1}},
             {'mode':'local_depth','budget':{'max_edge_face_tests':1}},
             {'mode':'local_depth','budget':{'max_output_vertices':3}},
             {'mode':'local_depth','budget':{'max_shapes':1}},
             {'mode':'local_depth','budget':{'max_path_commands':1}},
             {'mode':'local_depth','budget':{'max_pair_tests':200001}},
             {'mode':'local_depth','budget':{'unexpected':3}}]
        for option in bad:
            source=example();source['objects']=source['objects'][:2]
            source['objects'][1]['geometry']['opaque_visibility']=option
            with self.subTest(option=option),patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):SceneCompiler().compile(source)
            canvas.assert_not_called()
        with patch('scene_mesh.MAX_VISIBILITY_REPORT_BYTES',10),patch('scene_compiler.Canvas') as canvas,self.assertRaisesRegex(ValueError,'evidence exceeds'):
            SceneCompiler().compile(hidden_scene())
        canvas.assert_not_called()
        for mutate in (lambda g:g['camera'].update(projection='perspective'),lambda g:g.update(seam_width=.1),
                       lambda g:g['layers'][0].update(fill=['719CAC',50]),
                       lambda g:g['layers'][0]['faces'][0].__setitem__(0,'0')):
            source=hidden_scene();mutate(source['objects'][0]['geometry'])
            with self.subTest(mutate=mutate),patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):SceneCompiler().compile(source)
            canvas.assert_not_called()

    def test_emitter_failure_and_success_preserve_existing_xml_and_semantic_identity(self):
        source=example();node=SceneCompiler().prepare(source)[3][1];emit=default_registry().get('mesh_scene').emit
        for operation in ('path','group'):
            canvas=Canvas();prior=canvas.rect('Existing',10,10,20,20,'112233');before=canvas.slide._element.xml
            original=getattr(canvas,operation);calls=0
            def fail(*args,**kwargs):
                nonlocal calls
                result=original(*args,**kwargs);calls+=1
                if operation=='group' or calls==2:raise RuntimeError('injected adapter failure')
                return result
            with patch.object(canvas,operation,side_effect=fail),self.assertRaises(RuntimeError):emit(canvas,node.identity,node.geometry.payload,node.style)
            self.assertEqual(canvas.slide._element.xml,before);self.assertIs(canvas.slide.shapes[0]._element,prior._element)
        compiled=SceneCompiler().compile(source);group=compiled.objects['compound'];metadata=read_semantic_metadata(group)
        self.assertEqual(metadata,{'scene_id':'compound','scene_type':'mesh_scene','source_sha256':compiled.source_sha256,'metadata':source['objects'][1]['metadata']})
        self.assertEqual(len(group._element.xpath('./p:nvGrpSpPr/p:cNvPr/a:extLst/a:ext')),1)
        self.assertTrue(any(read_semantic_metadata(shape).get('role')=='visible_source_edge' for shape in group.shapes))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'scene.pptx';compiled.canvas.save(path)
            report=audit(path,require_native=True)
            self.assertEqual(report['errors'],[]);self.assertEqual(report['warnings'],[]);self.assertEqual(report['media_files'],[])
            self.assertEqual(Presentation(path).slides[0].shapes[1].name,'compound')


if __name__=='__main__':unittest.main()
