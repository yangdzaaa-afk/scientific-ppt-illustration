# SPDX-License-Identifier: MIT
"""Executable scene semantics, native output, explicit adapters and budgets."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx import Presentation
from pptx_primitives import U
from audit_pptx import audit
from edit_native import read_inventory
from scene_compiler import (SceneCompiler,Parameters,PreparedGeometry,
                            default_registry,main)


def scene():
    return {'schema_version':1,'page':{'width':800,'height':500},
            'parameters':{'w':'h * 2','h':20},
            'style':{'fill':'AABBCC','stroke':'123456'},
            'objects':[{'id':'assembly','type':'group','transform':{'translate':[100,50],'scale':2},
                        'children':[{'id':'body','type':'rect','geometry':{'x':5,'y':10,'width':'w','height':'h'}},
                                    {'id':'port','type':'ellipse','geometry':{'x':55,'y':10,'width':10,'height':10},
                                     'style':{'fill':['334455',50]}},
                                    {'id':'caption','type':'text','geometry':{'x':5,'y':40,'width':100,'height':20,'text':'Test body'}}]}]}


class SceneCompilerTests(unittest.TestCase):
    def test_native_scene_does_not_load_optional_renderers(self):
        # pytest itself may have loaded these backends. Start a clean interpreter.
        program = """
import sys
before = set(sys.modules)
from scene_compiler import SceneCompiler
result = SceneCompiler().compile({
    "schema_version": 1, "page": {"width": 500, "height": 350},
    "objects": [{"id": "box", "type": "rect",
                 "geometry": {"x": 10, "y": 10, "width": 25, "height": 30},
                 "style": {"fill": "468795"}}]})
assert result.objects["box"].name == "box"
optional = {"numpy", "scipy", "rdkit", "vtk", "vtkmodules", "pyvista",
            "shapely", "matplotlib", "originpro", "rendered_scientific_3d"}
unexpected = (set(sys.modules) - before) & optional
assert not unexpected, sorted(unexpected)
"""
        subprocess.run([sys.executable, "-c", program], check=True,
                       cwd=Path(__file__).resolve().parents[1] / "scripts")

    def test_nested_coordinates_styles_and_parameters_survive_native_save(self):
        source=scene();before=copy.deepcopy(source)
        compiled=SceneCompiler().compile(source)
        self.assertEqual(source,before);self.assertEqual(compiled.parameters['w'],40)
        body=compiled.objects['body']
        self.assertEqual((body.left,body.top,body.width,body.height),(110*U,70*U,80*U,40*U))
        self.assertEqual(str(body.fill.fore_color.rgb),'AABBCC')
        self.assertEqual(body._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}ln').get('w'),str(2*U))
        self.assertEqual(len(compiled.canvas.slide.shapes),1)
        self.assertEqual(compiled.objects['caption'].text,'Test body')
        with tempfile.TemporaryDirectory() as directory:
            pptx=Path(directory)/'scene.pptx';compiled.canvas.save(pptx)
            self.assertEqual(len(Presentation(pptx).slides[0].shapes[0].shapes),3)
            result=audit(pptx,require_native=True)
            self.assertFalse(result['errors']);self.assertFalse(result['warnings'])
            rows=read_inventory(pptx)['slides'][0]['shapes']
            self.assertTrue(any(row.get('metadata',{}).get('scene_id')=='body' for row in rows))

    def test_parameters_have_dependency_order_and_refuse_code_cycles_and_overflow(self):
        self.assertEqual(Parameters({'a':'b + 2','b':3}).numeric('a / 2'),2.5)
        invalid=({'a':'a+1'},{'a':'b','b':'a'}, {'a':'__import__("os")'},
                 {'a':'(1).__class__'},{'a':'2**1000'},{'a':True},{'a':'1/0'},
                 {'a':'1e308*1e308'},{'a':'missing'},{'a':'1+'*100+'1'})
        for definitions in invalid:
            with self.subTest(definitions=definitions),self.assertRaises(ValueError):Parameters(definitions)
        for reverse in (False,True):
            chain={f'p{i:03d}':(1 if i==0 else f'p{i-1:03d}') for i in range(40)}
            if reverse:chain=dict(reversed(tuple(chain.items())))
            with self.assertRaisesRegex(ValueError,'depth'):Parameters(chain)

    def test_two_nested_uniform_transforms_apply_once_to_geometry_and_native_depth(self):
        s=scene();s['objects'][0]['children']=[{'id':'inner','type':'group',
             'transform':{'translate':[10,20],'scale':.5},'children':[
               {'id':'plate','type':'rect','geometry':{'x':5,'y':6,'width':50,'height':30},
                'native3d':{'depth':6,'material':'metal'}}]}]
        result=SceneCompiler().compile(s);body=result.objects['plate']
        self.assertEqual((body.left,body.top,body.width,body.height),(125*U,96*U,50*U,30*U))
        self.assertEqual(body._element.xpath('.//a:sp3d')[0].get('extrusionH'),'76200')

    def test_unknown_fields_duplicate_ids_and_invalid_geometry_are_rejected(self):
        mutations=[lambda s:s.update(unknown=1),
                   lambda s:s['objects'][0].update(unknown=1),
                   lambda s:s['objects'][0]['children'][0].update(id='assembly'),
                   lambda s:s['objects'][0]['children'][0]['geometry'].update(width=-1),
                   lambda s:s['objects'][0]['transform'].update(rotate=10),
                   lambda s:s['objects'][0]['transform'].update(scale=0),
                   lambda s:s['objects'][0]['children'][0].update(type='import_module'),
                   lambda s:s['objects'][0]['children'][0].update(native3d={'material':'invalid'}),
                   lambda s:s['objects'][0]['children'][0].update(native3d={'depth':1e308}),
                   lambda s:s['objects'][0]['children'][1].update(style={'fill':['334455',101]}),
                   lambda s:s['page'].update(width=1)]
        for mutation in mutations:
            s=scene();mutation(s)
            with self.subTest(scene=s),self.assertRaises(ValueError):SceneCompiler().compile(s)

    def test_native_3d_gradient_and_paths_are_existing_native_objects(self):
        s=scene();s['objects']=[
            {'id':'plate','type':'rect','geometry':{'x':30,'y':40,'width':90,'height':80},
             'native3d':{'depth':6,'material':'metal','rotation':[20,30,0]}},
            {'id':'curve','type':'path','geometry':{'commands':[['M',150,50],['C',200,20,240,100,280,50],['L',280,80],['Z']]},
             'style':{'fill':{'stops':[[0,'FFFFFF',100],[100,'336677',100]],'angle':90}}}]
        c=SceneCompiler().compile(s)
        self.assertEqual(c.objects['plate']._element.xpath('.//a:sp3d')[0].get('extrusionH'),'76200')
        self.assertEqual(len(c.objects['curve']._element.xpath('.//a:cubicBezTo')),1)
        self.assertEqual(len(c.objects['curve']._element.xpath('.//a:gradFill')),1)

    def test_node_depth_path_and_actual_adapter_output_budgets(self):
        with self.assertRaisesRegex(ValueError,'node budget'):SceneCompiler(max_nodes=3).compile(scene())
        with self.assertRaisesRegex(ValueError,'depth'):SceneCompiler(max_depth=1).compile(scene())
        s=scene();s['objects']=[{'id':'p','type':'path','geometry':{'commands':[['M',0,0],['L',10,10]]}}]
        with self.assertRaisesRegex(ValueError,'command budget'):SceneCompiler(max_path_commands=1).compile(s)
        registry=default_registry()
        def prepare(geometry,context):return PreparedGeometry(None,(10,10,40,40))
        def emit(canvas,name,payload,style):
            parts=[canvas.rect(name+str(i),10+i*10,10,10,10,'123456') for i in range(3)]
            return canvas.group(name,parts)
        registry.register('custom',prepare,emit)
        s['objects']=[{'id':'custom','type':'custom','geometry':{}}]
        with self.assertRaisesRegex(ValueError,'actual emitted'):SceneCompiler(registry,max_shapes=3).compile(s)
        result=SceneCompiler(registry,max_shapes=4).compile(s)
        self.assertEqual(len(result.objects['custom'].shapes),3)
        with self.assertRaises(ValueError):registry.register('custom',prepare,emit)

    def test_all_nodes_are_prepared_before_any_emission(self):
        registry=default_registry();calls=[]
        registry.register('probe',lambda g,c:PreparedGeometry(None,(10,10,20,20)),
                          lambda *args:calls.append('emitted'))
        s=scene();s['objects']=[{'id':'probe','type':'probe'},
                               {'id':'bad','type':'rect','geometry':{'x':0,'y':0,'width':-2,'height':20}}]
        with self.assertRaises(ValueError):SceneCompiler(registry).compile(s)
        self.assertEqual(calls,[])

    def test_extension_cannot_leave_unorganized_shapes_or_modify_prior_objects(self):
        for mutation in ('extra','change','regroup','reorder'):
            registry=default_registry()
            def emit(canvas,name,payload,style):
                old=canvas.slide.shapes[0]
                result=canvas.rect(name,100,100,20,20,'123456')
                if mutation=='extra':canvas.rect('orphan',200,100,20,20,'123456')
                elif mutation=='change':old.left+=100
                elif mutation=='regroup':return canvas.group(name,[old,result])
                else:canvas.slide.shapes._spTree.append(old._element)
                return result
            registry.register('extension',lambda g,c:PreparedGeometry(None,(100,100,120,120)),emit)
            s=scene();s['objects']=[s['objects'][0],{'id':'ext','type':'extension'}]
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                SceneCompiler(registry).compile(s)

    def test_cli_writes_new_pptx_and_complete_scene_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source.json';output=Path(directory)/'result.pptx'
            source.write_text(json.dumps(scene()))
            main(['--scene',str(source),'--validate-only'])
            main(['--scene',str(source),'--output',str(output)])
            record=json.loads(output.with_suffix('.scene.json').read_text())
            self.assertEqual(record['parameters'],{'h':20,'w':40})
            self.assertEqual(record['source_scene'],scene())
            self.assertEqual(set(record['objects']),{'assembly','body','port','caption'})
            with self.assertRaises(FileExistsError):main(['--scene',str(source),'--output',str(output)])
            source.write_text('{"schema_version":1,"schema_version":2}')
            with self.assertRaisesRegex(ValueError,'duplicate JSON key'):main(['--scene',str(source),'--validate-only'])

    def test_root_anchor_binding_recompiles_nested_groups_without_reordering(self):
        source={'schema_version':1,'page':{'width':800,'height':500},'parameters':{'gap':12},
          'objects':[
           {'id':'label','type':'text','geometry':{'x':0,'y':0,'width':100,'height':30,'text':'Label'},
            'layout':{'target':'port','self_anchor':'left','target_anchor':'right','offset':['gap',0]}},
           {'id':'module','type':'group','transform':{'translate':[0,0],'scale':2},
            'layout':{'target':'base','self_anchor':'left','target_anchor':'right','offset':[20,0]},
            'children':[{'id':'port','type':'ellipse','geometry':{'x':5,'y':10,'width':20,'height':20}}]},
           {'id':'base','type':'rect','geometry':{'x':100,'y':150,'width':80,'height':80}}]}
        compiled=SceneCompiler().compile(source)
        self.assertEqual([x.name for x in compiled.canvas.slide.shapes],['label','module','base'])
        self.assertEqual(compiled.layout.bounds['module'],(200,170,240,210))
        self.assertEqual(compiled.layout.bounds['label'],(252,175,352,205))
        self.assertEqual(compiled.layout.dependencies['label'],('module',))
        self.assertEqual(compiled.layout.dependencies['module'],('base',))
        moved=copy.deepcopy(source);moved['objects'][-1]['geometry']['width']=140
        rebuilt=SceneCompiler().compile(moved)
        self.assertEqual(rebuilt.layout.bounds['label'][0],compiled.layout.bounds['label'][0]+60)
        self.assertEqual(rebuilt.layout.bounds['base'][:2],compiled.layout.bounds['base'][:2])
        self.assertEqual(compiled.record()['source_scene'],source)
        self.assertEqual(compiled.record()['layout']['anchors']['port']['right'],(240,190))

    def test_bad_layout_fails_before_emission_and_adapters_must_translate_bounds(self):
        registry=default_registry();calls=[]
        registry.register('probe',lambda g,c:PreparedGeometry(None,(0,0,20,20)),
                          lambda *args:calls.append('emit'))
        source={'schema_version':1,'page':{'width':800,'height':500},'objects':[
            {'id':'a','type':'probe','layout':{'target':'b'}},
            {'id':'b','type':'rect','geometry':{'x':100,'y':100,'width':40,'height':40}}]}
        with self.assertRaisesRegex(ValueError,'preserve translation'):SceneCompiler(registry).compile(source)
        self.assertEqual(calls,[])
        for binding in ({'target':'unknown'},{'target':'a'},{'target':'b','unknown':1}):
            bad=copy.deepcopy(source);bad['objects'][0]['layout']=binding
            with self.assertRaises(ValueError):SceneCompiler(registry).compile(bad)
        nested=scene();nested['objects'][0]['children'][0]['layout']={'target':'port'}
        with self.assertRaisesRegex(ValueError,'root objects only'):SceneCompiler().compile(nested)

    def test_connectors_use_resolved_shapes_native_relations_and_record_mapping(self):
        source={'schema_version':1,'page':{'width':800,'height':500},'objects':[
           {'id':'target','type':'ellipse','geometry':{'x':0,'y':0,'width':60,'height':50},
            'layout':{'target':'source','self_anchor':'left','target_anchor':'right','offset':[100,30]}},
           {'id':'source','type':'rect','geometry':{'x':100,'y':150,'width':80,'height':50}}],
           'connections':[{'id':'flow','source':'source','target':'target','target_site':2,'color':'58798A','width_pt':1.4}]}
        result=SceneCompiler().compile(source);edge=result.objects['flow']
        self.assertEqual([s.name for s in result.canvas.slide.shapes],['target','source','flow'])
        self.assertEqual(edge._element.xpath('.//a:stCxn')[0].get('id'),str(result.objects['source'].shape_id))
        self.assertEqual(edge._element.xpath('.//a:endCxn')[0].get('id'),str(result.objects['target'].shape_id))
        self.assertEqual(edge._element.xpath('.//a:endCxn')[0].get('idx'),'2')
        self.assertEqual((edge.begin_x,edge.begin_y),(180*U,175*U))
        self.assertEqual((edge.end_x,edge.end_y),(280*U,205*U))
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'connected.pptx';result.canvas.save(target)
            restored=Presentation(target).slides[0].shapes[-1]
            self.assertEqual(restored._element.xpath('.//a:stCxn')[0].get('id'),str(result.objects['source'].shape_id))
            self.assertFalse(audit(target,require_native=True)['errors'])
        self.assertEqual(result.record()['connections'][0]['source'],'source')
        for mutation in ({'id':'source'},{'source_site':True},{'target':'missing'},{'width_pt':0},
                         {'tail':[]},{'color':'invalid'},{'source':'target','target':'target','source_site':2}):
            bad=copy.deepcopy(source);bad['connections'][0].update(mutation)
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):SceneCompiler().prepare(bad)
        bad=copy.deepcopy(source);bad['objects'][0]['native3d']={'depth':1}
        with self.assertRaisesRegex(ValueError,'root 2D'):SceneCompiler().prepare(bad)
        with self.assertRaisesRegex(ValueError,'budget'):SceneCompiler(max_shapes=2).prepare(source)

    def test_coincident_connector_check_matches_canvas_emu_rounding(self):
        x=.1;width=1.5/U
        source={'schema_version':1,'page':{'width':800,'height':500},'objects':[
            {'id':'a','type':'rect','geometry':{'x':x,'y':0,'width':width,'height':20}},
            {'id':'b','type':'rect','geometry':{'x':(round(x*U)+round(width*U))/U,
                'y':0,'width':20,'height':20}}],
            'connections':[{'id':'ab','source':'a','target':'b'}]}
        with self.assertRaisesRegex(ValueError,'endpoints coincide'):SceneCompiler().prepare(source)


if __name__=='__main__':unittest.main()
