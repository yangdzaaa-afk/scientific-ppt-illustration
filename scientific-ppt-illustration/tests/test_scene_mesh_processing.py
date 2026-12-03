# SPDX-License-Identifier: MIT
"""Explicit processing hook, safe context transforms and saved native output."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from audit_pptx import audit
from mesh_processing import MeshData,process_mesh
from mesh_processing_fixtures import thin_annulus
from pptx import Presentation
from scene_compiler import SceneCompiler
from scene_mesh import PreparedProcessedMeshScene
from spatial_geometry import Camera,MeshLayer,prepare_mesh_scene


def scene():
    vertices=[[x*20,y*20,0] for y in range(3) for x in range(3)]
    faces=[]
    for y in range(2):
        for x in range(2):
            a=y*3+x;faces.extend(([a,a+1,a+4],[a,a+4,a+3]))
    return {'schema_version':1,'page':{'width':800,'height':500},'parameters':{'tolerance':.1},
            'objects':[{'id':'surface','type':'mesh_scene','geometry':{
                'camera':{'origin':[100,200],'azimuth':0,'elevation':0},'seam_width':.1,
                'layers':[{'name':'Patch','vertices':vertices,'faces':faces}]}}]}


class SceneMeshProcessingTests(unittest.TestCase):
    def test_explicit_merge_reduces_cost_and_saves_one_native_group(self):
        source=scene();original=copy.deepcopy(source)
        baseline=SceneCompiler().prepare(source)[3][0].geometry
        self.assertFalse(isinstance(baseline.payload,PreparedProcessedMeshScene))
        source['objects'][0]['geometry']['layers'][0]['processing']={'merge_coplanar':{}}
        node=SceneCompiler(max_shapes=5).prepare(source)[3][0]
        self.assertLess(node.geometry.shape_count,baseline.shape_count)
        report=node.geometry.payload.processing_reports[0][1]
        self.assertEqual(report.before.face_count,8);self.assertLess(report.after.face_count,8)
        self.assertTrue(all(v is not None for v in report.face_map))
        self.assertEqual(source['objects'][0]['geometry']['layers'][0]['vertices'],original['objects'][0]['geometry']['layers'][0]['vertices'])
        result=SceneCompiler(max_shapes=5).compile(source)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'processed.pptx';result.canvas.save(path)
            restored=Presentation(path).slides[0].shapes
            self.assertEqual(len(restored),1);self.assertEqual(restored[0].name,'surface')
            native=audit(path,require_native=True)
            self.assertEqual(native['errors'],[]);self.assertEqual(native['warnings'],[]);self.assertEqual(native['media_files'],[])

    def test_parameter_model_error_and_root_anchor_reprepare_are_deterministic(self):
        source=scene();layer=source['objects'][0]['geometry']['layers'][0]
        layer['processing']={'simplify':{'target_faces':6,'max_error':'tolerance'}}
        source['objects'][0]['transform']={'translate':[4,5],'scale':2}
        source['objects'][0]['layout']={'target':'base','self_anchor':'left','target_anchor':'right','offset':[12,0]}
        source['objects'].append({'id':'base','type':'rect','geometry':{'x':350,'y':200,'width':60,'height':40}})
        first=SceneCompiler().prepare(source)[3][0].geometry
        second=SceneCompiler().prepare(source)[3][0].geometry
        self.assertEqual(first,second)
        self.assertEqual(first.bounds,(422,180,502,260))
        report=first.payload.processing_reports[0][1]
        self.assertEqual(dict(report.stages[0].details)['max_error'],.1)
        source['objects'][0].pop('layout');source['objects'][0]['transform']['scale']=1
        unscaled=SceneCompiler().prepare(source)[3][0].geometry.payload.processing_reports[0][1]
        self.assertEqual(report.data,unscaled.data)

    def test_strict_processing_input_and_budgets_fail_before_canvas(self):
        specifications=[{'load':'mesh.obj'},{'clean':{'weld_exact':1}},
            {'simplify':{'target_faces':2}},{'simplify':{'target_faces':True,'max_error':1}},
            {'merge_coplanar':{'arbitrary':1}},{'max_work':2},
            {'face_materials':['a']},{'max_work':10000001},
            {'simplify':{'target_faces':2,'max_error':'__import__("os")'}}]
        for specification in specifications:
            source=scene();source['objects'][0]['geometry']['layers'][0]['processing']=specification
            with self.subTest(specification=specification),patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):
                SceneCompiler().compile(source)
            canvas.assert_not_called()
        source=scene();source['objects'][0]['geometry'].update(max_faces=2)
        source['objects'][0]['geometry']['layers'][0]['processing']={'merge_coplanar':{}}
        with self.assertRaisesRegex(ValueError,'input vertex or face budget'):SceneCompiler().prepare(source)

    def test_cleanup_mapping_is_composed_with_later_merge(self):
        source=scene();layer=source['objects'][0]['geometry']['layers'][0]
        layer['vertices'].extend([layer['vertices'][0][:],[99,99,99]])
        layer['faces'].append([9,1,4]);layer['processing']={
            'clean':{'weld_exact':True,'remove_duplicate_faces':True,'compact_unused':True},'merge_coplanar':{}}
        report=SceneCompiler().prepare(source)[3][0].geometry.payload.processing_reports[0][1]
        self.assertEqual(report.vertex_map[9],report.vertex_map[0]);self.assertIsNone(report.vertex_map[10])
        self.assertEqual(report.face_map[-1],report.face_map[0]);self.assertEqual(len(report.stages),2)

    def test_existing_projection_precision_guard_is_preserved_for_near_edge_on_faces(self):
        data=thin_annulus()
        with self.assertRaisesRegex(ValueError,'path viewport'):
            prepare_mesh_scene((MeshLayer('ring',data.to_mesh()),),Camera(azimuth=28,elevation=28,scale=100))
        prepared=prepare_mesh_scene((MeshLayer('ring',data.to_mesh()),),Camera(azimuth=32,elevation=28,scale=100))
        self.assertGreater(prepared.shape_count,1)


if __name__=='__main__':unittest.main()
