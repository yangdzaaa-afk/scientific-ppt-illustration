# SPDX-License-Identifier: MIT
"""Numeric projection, preparation budgets and native Scene IR mesh output."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from edit_native import read_inventory
from pptx import Presentation
from pptx_primitives import Canvas,U
from scene_compiler import SceneCompiler,PreparedGeometry,PreparationContext,Parameters,default_registry
from spatial_geometry import Camera,Mesh,MeshLayer,prepare_mesh_scene,emit_mesh_scene,draw_mesh_scene


def geometry():
    return {'layers':[{'name':'A','vertices':[[0,0,0],[10,0,0],[0,10,0]],'faces':[[0,1,2]]}],
            'camera':{'azimuth':0,'elevation':0,'origin':[100,200],'scale':2},
            'ambient':1,'seam_width':.1}


def scene(value=None):
    return {'schema_version':1,'page':{'width':800,'height':500},
            'objects':[{'id':'surface','type':'mesh_scene','geometry':geometry() if value is None else value}]}


def prepared(source):return SceneCompiler().prepare(source)[3][0].geometry


class SceneMeshTests(unittest.TestCase):
    def test_kernel_prepare_is_immutable_deterministic_and_matches_legacy_drawing(self):
        layers=(MeshLayer('A',Mesh(((0,0,0),(10,0,0),(0,10,0)),((0,1,2),))),)
        camera=Camera(azimuth=0,elevation=0,origin=(100,200),scale=2)
        first=prepare_mesh_scene(layers,camera,ambient=1,max_path_commands=4)
        self.assertEqual(first,prepare_mesh_scene(layers,camera,ambient=1))
        self.assertEqual(first.bounds,(100,180,120,200))
        self.assertEqual((first.shape_count,first.path_commands),(2,4))
        self.assertEqual(first.faces[0][3],(('M',100,200),('L',120,200),('L',100,180),('Z',)))
        self.assertIsInstance(first.faces[0][3],tuple)
        a,b=Canvas(),Canvas()
        emit_mesh_scene(a,'Test',first);draw_mesh_scene(b,'Test',layers,camera,ambient=1)
        self.assertEqual(a.slide._element.xml,b.slide._element.xml)
        with self.assertRaisesRegex(ValueError,'path command budget'):
            prepare_mesh_scene(layers,camera,max_path_commands=3)

    def test_numeric_projection_nested_transform_styles_and_model_distances(self):
        source=scene();source['parameters']={'gain':2,'gap':3}
        source['style']={'fill':'123456'}
        source['objects'][0]['geometry']['layers'][0]['vertices'][1][0]='gap + 7'
        source['objects'][0]['geometry']['camera'].update(
            projection='perspective',focal_distance='gap + 7',near=1)
        for vertex in source['objects'][0]['geometry']['layers'][0]['vertices']:vertex[2]=5
        mesh=source['objects'][0]
        mesh['transform']={'translate':[4,5],'scale':.5}
        source['objects']=[{'id':'parent','type':'group','transform':{'translate':[10,20],'scale':'gain'},
                            'children':[mesh]}]
        unchanged=copy.deepcopy(source)
        compiled=SceneCompiler().compile(source)
        # Parent and child produce scale=1 and translation=(18,30). Perspective
        # factor stays 10/(10-5)=2: model depth/near are not screen-scaled.
        self.assertEqual(compiled.layout.bounds['surface'],(118,190,158,230))
        face=compiled.objects['surface'].shapes[0]
        self.assertEqual((face.left,face.top,face.width,face.height),(118*U,190*U,40*U,40*U))
        self.assertEqual(str(face.fill.fore_color.rgb),'123456')
        self.assertEqual(face._element.xpath('./p:spPr/a:ln')[0].get('w'),str(round(.1*U)))
        self.assertEqual(source,unchanged)
        mesh['transform']['scale']=1
        doubled=SceneCompiler().compile(source)
        self.assertEqual(doubled.layout.bounds['surface'],(218,350,298,430))
        self.assertEqual(doubled.objects['surface'].shapes[0]._element.xpath('./p:spPr/a:ln')[0].get('w'),str(round(.2*U)))

    def test_root_anchor_second_prepare_translates_payload_without_changing_order(self):
        source=scene();source['parameters']={'gap':12}
        source['objects'][0]['layout']={'target':'base','self_anchor':'left','target_anchor':'right','offset':['gap',0]}
        source['objects'].append({'id':'base','type':'rect','geometry':{'x':300,'y':100,'width':80,'height':60}})
        compiled=SceneCompiler().compile(source)
        self.assertEqual(compiled.layout.bounds['surface'],(392,120,412,140))
        self.assertEqual(compiled.objects['surface'].left,392*U)
        self.assertEqual([item.name for item in compiled.canvas.slide.shapes],['surface','base'])
        source['objects'][-1]['geometry']['width']=100
        rebuilt=SceneCompiler().compile(source)
        self.assertEqual(rebuilt.objects['surface'].left-compiled.objects['surface'].left,20*U)
        self.assertEqual([shape.name for shape in compiled.objects['surface'].shapes],
                         [shape.name for shape in rebuilt.objects['surface'].shapes])
        self.assertEqual(prepared(source),prepared(source))

    def test_shared_scene_interleaves_layers_and_keeps_one_native_group(self):
        value=geometry();value['layers']=[]
        for name,depths,color in (('A',(0,20),'ABCDEF'),('B',(10,30),'654321')):
            vertices=[list(point) for depth in depths for point in ((0,0,depth),(10,0,depth),(0,10,depth))]
            value['layers'].append({'name':name,'vertices':vertices,'faces':[[0,1,2],[3,4,5]],'fill':color})
        result=SceneCompiler().compile(scene(value))
        group=result.objects['surface']
        self.assertEqual([shape.name for shape in group.shapes],[
            'surface / A / face 0','surface / B / face 0','surface / A / face 1','surface / B / face 1'])
        self.assertEqual([str(shape.fill.fore_color.rgb) for shape in group.shapes],['ABCDEF','654321']*2)
        self.assertEqual(len(result.canvas.slide.shapes),1)
        self.assertEqual(len(group._element.xpath('.//p:grpSp')),0)

    def test_successful_emit_preserves_existing_shape_identity_xml_and_order(self):
        compiler=SceneCompiler();node=compiler.prepare(scene())[3][0]
        canvas=Canvas();prior=canvas.rect('Existing',20,20,30,30,'112233')
        before=prior._element.xml
        group=compiler.registry.get('mesh_scene').emit(canvas,'surface',node.geometry.payload,node.style)
        self.assertIs(canvas.slide.shapes[0]._element,prior._element)
        self.assertEqual(prior._element.xml,before)
        self.assertEqual([shape.name for shape in canvas.slide.shapes],['Existing','surface'])
        self.assertEqual(len(group.shapes),1)

    def test_clipped_polygon_costs_are_after_projection_and_count_input_backfaces(self):
        value=geometry();value['camera'].update(projection='perspective',focal_distance=10,near=1)
        value['cull_backfaces']=False
        value['layers'][0].update(vertices=[[-1,-1,0],[1,-1,0],[0,1,11]])
        output=prepared(scene(value))
        self.assertEqual((output.shape_count,output.path_commands),(2,5))
        self.assertEqual(len(output.payload.faces[0][3]),5)
        value['layers'][0]['faces'].append([0,2,1]);value['max_faces']=1
        with self.assertRaisesRegex(ValueError,'input vertex or face budget'):prepared(scene(value))

    def test_all_mesh_and_scene_budgets_fail_before_canvas_or_emission(self):
        mutations=[lambda g:g.update(max_vertices=2),lambda g:g.update(max_faces=0),
                   lambda g:g.update(max_shapes=1),lambda g:g.update(max_path_commands=3),
                   lambda g:g['layers'].append(copy.deepcopy(g['layers'][0])),
                   lambda g:g.update(max_layers=33)]
        for mutate in mutations:
            value=geometry();mutate(value)
            with self.subTest(value=value),patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):
                SceneCompiler().compile(scene(value))
            canvas.assert_not_called()
        for options in ({'max_shapes':1},{'max_path_commands':3}):
            with self.subTest(options=options),patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):
                SceneCompiler(**options).compile(scene())
            canvas.assert_not_called()
        # Two adapters fit individually, but their declared total does not.
        source=scene();other=copy.deepcopy(source['objects'][0]);other['id']='other';source['objects'].append(other)
        for options,message in (({'max_shapes':3},'declared shape'),({'max_path_commands':7},'path command')):
            with self.subTest(options=options),patch('scene_compiler.Canvas') as canvas,self.assertRaisesRegex(ValueError,message):
                SceneCompiler(**options).compile(source)
            canvas.assert_not_called()
        self.assertEqual(len(SceneCompiler(max_shapes=4,max_path_commands=8).compile(source).objects),2)

    def test_declared_resources_include_parent_groups_and_connections(self):
        source=scene();source['objects']=[{'id':'parent','type':'group','children':source['objects']}]
        with self.assertRaisesRegex(ValueError,'declared shape'):SceneCompiler(max_shapes=2).prepare(source)
        self.assertEqual(len(SceneCompiler(max_shapes=3).compile(source).canvas.slide.shapes),1)
        source=scene();source['objects']+=[{'id':name,'type':'rect','geometry':{'x':x,'y':300,'width':40,'height':40}}
                                        for name,x in (('left',10),('right',100))]
        source['connections']=[{'id':'link','source':'left','target':'right'}]
        with self.assertRaisesRegex(ValueError,'declared shapes/connections'):
            SceneCompiler(max_shapes=4).prepare(source)
        self.assertEqual(len(SceneCompiler(max_shapes=5).compile(source).objects),4)

    def test_strict_schema_invalid_mesh_styles_and_unsafe_numbers_are_rejected(self):
        mutations=[lambda g:g.update(file='secret.obj'),lambda g:g.update(generator='module.fn'),
                   lambda g:g['camera'].update(rotation=[0,0,0]),lambda g:g['camera'].update(near=0),
                   lambda g:g['camera'].update(projection='oblique'),lambda g:g['camera'].update(origin=[1e308,0]),
                   lambda g:g['camera'].update(scale=1e308),lambda g:g['camera'].update(scale=.001),
                   lambda g:g['layers'][0].update(transform={'scale':2}),
                   lambda g:g['layers'][0].update(name='invalid\x01'),
                   lambda g:g['layers'][0].update(fill=['123456',50]),
                   lambda g:g['layers'][0].update(fill='not-rgb'),
                   lambda g:g['layers'][0].update(vertices=[[0,0,0],[1e10,0,0],[0,1,0]]),
                   lambda g:g['layers'][0].update(vertices=[[0,0,0],['__import__("os")',0,0],[0,1,0]]),
                   lambda g:g['layers'][0].update(vertices=[[0,0,0],[1,0,0],[2,0,0]]),
                   lambda g:g['layers'][0].update(faces=[[0,1,1]]),
                   lambda g:g['layers'][0].update(faces=[[0,1,True]]),
                   lambda g:g['layers'][0].update(faces=[[0,1,'2']]),
                   lambda g:g['layers'][0].update(faces=[[0,1,3]]),
                   lambda g:g.update(cull_backfaces=1),lambda g:g.update(light=[0,0,0]),
                   lambda g:g.update(seam_width=.6)]
        for mutate in mutations:
            value=geometry();mutate(value)
            with self.subTest(value=value),self.assertRaises(ValueError):prepared(scene(value))
        for style in ({'fill':None},{'fill':['112233',50]},{'fill':{'stops':[[0,'FFFFFF',100],[100,'112233',100]]}},
                      {'stroke':'112233'}):
            source=scene();source['style']=style
            with self.subTest(style=style),self.assertRaises(ValueError):prepared(source)
        source=scene();source['style']={'fill':None};source['objects'][0]['geometry']['layers'][0]['fill']='112233'
        self.assertEqual(prepared(source).payload.faces[0][-1],'112233')

    def test_empty_backfacing_and_collapsed_viewport_are_preflight_errors(self):
        value=geometry();value['layers'][0]['faces']=[[0,2,1]]
        with self.assertRaisesRegex(ValueError,'no visible faces'):prepared(scene(value))
        value=geometry();value['layers'][0]['vertices']=[[0,0,0],[.025,0,0],[0,10,0]]
        with self.assertRaisesRegex(ValueError,'path viewport'):prepared(scene(value))

    def test_registration_stays_optional_dependency_free_and_old_constructors_work(self):
        self.assertIn('mesh_scene',default_registry().kinds)
        self.assertEqual(PreparedGeometry(None,(0,0,1,1)).shape_count,1)
        context=PreparationContext(Parameters({}),(0,0),1)
        result=default_registry().get('mesh_scene').prepare(geometry(),context)
        self.assertEqual(result.shape_count,2)
        for count in (0,True,1.5):
            registry=default_registry()
            registry.register('invalid_cost',lambda g,c:PreparedGeometry(None,(0,0,1,1),shape_count=count),lambda *a:None)
            source=scene();source['objects']=[{'id':'bad','type':'invalid_cost'}]
            with self.assertRaisesRegex(ValueError,'shape_count'):SceneCompiler(registry).prepare(source)

    def test_two_json_cases_compile_save_reopen_and_native_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            for stem,target_name in (('mesh-polyhedra','particles'),('mesh-surface-patches','patches')):
                source=json.loads((ROOT/'examples/scenes'/(stem+'.json')).read_text())
                compiled=SceneCompiler().compile(source)
                target=Path(directory)/(stem+'.pptx');compiled.canvas.save(target)
                restored=Presentation(target)
                report=audit(target,require_native=True)
                self.assertEqual(report['errors'],[]);self.assertEqual(report['warnings'],[])
                self.assertEqual(report['media_files'],[])
                group=next(item for item in restored.slides[0].shapes if item.name==target_name)
                self.assertTrue(all(' / face ' in item.name for item in group.shapes))
                self.assertTrue(any(row.get('metadata',{}).get('scene_type')=='mesh_scene'
                                    for row in read_inventory(target)['slides'][0]['shapes']))


if __name__=='__main__':unittest.main()
