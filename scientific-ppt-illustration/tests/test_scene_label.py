# SPDX-License-Identifier: MIT
"""Strict Scene IR, native emission and transform tests for label_scene."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'examples'))
from audit_pptx import audit
from edit_native import _identity,_metadata
from font_metrics import FontFace,font_face,resolve_font
from label_scene_cases import build_cases
from scene_compiler import (GeneratorRegistry,PreparationContext,PreparedGeometry,
                            Parameters,SceneCompiler,default_registry)
from scene_label import register_label_scene,make_label_scene_preparer
from pptx_primitives import Canvas

HAS_SHAPELY=importlib.util.find_spec('shapely') is not None


def shell_scene(*,text='Pore / 孔径'):
    shell=[[0,0],[360,0],[360,250],[0,250]]
    hole=[[125,75],[235,75],[235,175],[125,175]]
    return {'schema_version':1,'page':{'width':1200,'height':675},
      'style':{'fill':'A9BDC4','stroke':'526E77','line_width':1,'text_color':'293F49'},
      'objects':[{'id':'plate','type':'group','transform':{'translate':[100,120],'scale':1.2},
        'children':[{'id':'body','type':'region','geometry':{'op':'polygon','outer':shell,'holes':[hole]},
          'metadata':{'source_id':'device:body'}},
          {'id':'labels','type':'label_scene','geometry':{'canvas':[360,250],
            'obstacles':[{'id':'shell','source_id':'device:body','outer':shell,'holes':[hole]}],
            'labels':[{'id':'pore','source_id':'device:pore','text':text,'anchor':[180,125],
              'fixed_top_left':[138,112],'leader_anchor':[132,125],
              'preferred':['N','S','E','W'],'font':{'family':'sans','fallbacks':['han']},'size':10}]}}]}]}


def simple_registry(fonts):
    registry=default_registry()
    register_label_scene(registry,PreparedGeometry,font_faces=fonts)
    return registry


def descendants(node):
    for child in node.children:
        yield child
        yield from descendants(child)


def label_node(prepared):
    for root in prepared[3]:
        for node in (root,*tuple(descendants(root))):
            if node.kind=='label_scene':return node
    raise AssertionError('label_scene node not found')


@unittest.skipUnless(HAS_SHAPELY,'optional Shapely geometry runtime is unavailable')
class SceneLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts={'sans':resolve_font('Arial'),'han':resolve_font('Hiragino Sans GB', fallback_families=('Microsoft YaHei','Noto Sans CJK SC'))}
        cls.registry=simple_registry(cls.fonts)

    def test_optional_shared_preparation_hook_preserves_default_payload(self):
        geometry=shell_scene()['objects'][0]['children'][1]['geometry']
        context=PreparationContext(Parameters({}),(100,120),1.2,
            {'fill':'A9BDC4','stroke':'526E77','line_width':1.2,'text_color':'293F49'})
        prepare=make_label_scene_preparer(PreparedGeometry,font_faces=self.fonts)
        default=prepare(geometry,context);captured=[]
        def hook(prepared,shared,actual_context):
            captured.append(shared)
            self.assertIs(actual_context,context)
            return prepared
        alternate=prepare(geometry,context,preparation_hook=hook)
        self.assertEqual(default,alternate)
        shared=captured[0]
        self.assertEqual({row.source_id for row in shared.obstacles},{'obstacle:shell','label:pore'})
        self.assertEqual(shared.routes,())
        self.assertEqual(shared.leaders[0].points,default.payload.paths[0].points)
        shell=next(item.region for item in shared.obstacles if item.source_id=='obstacle:shell')
        self.assertEqual(len(shell.polygons[0][1]),1)

    def test_end_to_end_true_hole_fallback_font_native_metadata_costs_and_audit(self):
        compiler=SceneCompiler(registry=self.registry)
        compiled=compiler.compile(shell_scene())
        adapter_group=compiled.objects['labels']
        payload=label_node(compiler._prepare(shell_scene())).geometry.payload
        costs=dict(payload.costs)
        self.assertEqual(costs['input_holes'],1)
        self.assertEqual(costs['input_ring_vertices'],8)
        self.assertEqual(costs['labels'],1)
        self.assertEqual(costs['output_leaders'],1)
        self.assertEqual(costs['native_shapes_including_group'],3)
        self.assertEqual(costs['path_commands'],2)
        expected=(100+138*1.2,120+112*1.2,
                  100+(138+payload.texts[0].metrics.box_size[0])*1.2,
                  120+(112+payload.texts[0].metrics.box_size[1])*1.2)
        self.assertTrue(all(abs(a-b)<1e-9 for a,b in zip(payload.texts[0].frame,expected)))
        frame,text_frame=payload.texts[0].frame,payload.texts[0].text_frame
        self.assertTrue(frame[0]-1e-9<=text_frame[0]<=text_frame[2]<=frame[2]+1e-9)
        self.assertTrue(frame[1]-1e-9<=text_frame[1]<=text_frame[3]<=frame[3]+1e-9)
        aliases={face.alias for face in payload.texts[0].fonts}
        self.assertEqual(aliases,{'sans','han'})
        self.assertEqual(adapter_group.name,'labels')
        actual_count=1+len(adapter_group._element.xpath('.//p:sp | .//p:grpSp | .//p:cxnSp'))
        self.assertEqual(actual_count,costs['native_shapes_including_group'])
        text_leaf=next(node for node in adapter_group._element.xpath('.//p:sp')
                       if '/label:pore' in node.xpath('./p:nvSpPr/p:cNvPr/@name')[0])
        text_meta=_metadata(_identity(text_leaf))
        self.assertEqual(text_meta['source_id'],'device:pore')
        self.assertEqual({row['alias'] for row in text_meta['font_evidence']},{'sans','han'})
        self.assertTrue(all(len(row['sha256'])==64 for row in text_meta['font_evidence']))
        self.assertTrue(any(row['fallback'] and row['requested_family']=='sans'
                            for row in text_meta['font_evidence']))
        east_asian=text_leaf.xpath('.//a:rPr/a:ea/@typeface')
        self.assertIn(self.fonts['han'].family,east_asian)
        leader=next(node for node in adapter_group._element.xpath('.//p:sp')
                    if '/leader:pore' in node.xpath('./p:nvSpPr/p:cNvPr/@name')[0])
        leader_meta=_metadata(_identity(leader));self.assertEqual(leader_meta['source_id'],'device:pore')
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp)/'hole-label.pptx';compiled.canvas.save(target)
            report=audit(target,require_native=True)
            self.assertEqual(report['errors'],[]);self.assertEqual(report['warnings'],[])
            self.assertEqual(report['package_image_usage']['pictures'],0)

    def test_three_scientific_families_and_two_variants_compile_with_true_geometry(self):
        rows=[]
        for case in build_cases():
            self.assertEqual(len(case['variants']),2)
            for variant in case['variants']:
                compiler=SceneCompiler(registry=self.registry)
                compiled=compiler.compile(variant['scene'])
                prepared=label_node(compiler._prepare(variant['scene']))
                payload=prepared.geometry.payload
                self.assertEqual(len(payload.texts),dict(payload.costs)['labels'])
                self.assertEqual(len(payload.paths),dict(payload.costs)['output_leaders']+
                                 dict(payload.costs)['output_routes'])
                self.assertGreaterEqual(dict(payload.costs)['input_ring_vertices'],3)
                group=compiled.objects[prepared.identity]
                self.assertEqual(1+len(group.shapes),dict(payload.costs)['native_shapes_including_group'])
                actual_commands=sum(len(shape._element.xpath(
                    './/a:moveTo | .//a:lnTo | .//a:cubicBezTo | .//a:quadBezTo | .//a:close'))
                    for shape in group.shapes if shape._element.xpath('.//a:custGeom'))
                self.assertEqual(actual_commands,dict(payload.costs)['path_commands'])
                for leaf in group.shapes:
                    meta=_metadata(_identity(leaf._element))
                    self.assertEqual(meta['local_id'],leaf.name.rsplit('/',1)[-1].split(':',1)[1])
                    self.assertTrue(meta.get('source_id'))
                rows.append((case['family'],variant['name'],dict(payload.costs)))
        self.assertEqual(len(rows),6)
        device=next(row for row in rows if row[0]=='device_with_hole')
        self.assertEqual(device[2]['input_holes'],1)
        self.assertTrue(any(row[0]=='crowded_material_islands' and row[2]['input_polygon_parts']>6 for row in rows))
        self.assertTrue(any(row[0]=='concept_network' and row[2]['output_routes']==4 for row in rows))

    def test_scene_local_ids_are_namespaced_and_every_leaf_keeps_source_identity(self):
        scene=shell_scene();scene['objects'][0]['children'][1]['id']='component-labels'
        compiled=SceneCompiler(registry=self.registry).compile(scene)
        group=compiled.objects['component-labels']
        names=[node.xpath('./p:nvSpPr/p:cNvPr/@name')[0] for node in group._element.xpath('.//p:sp')]
        self.assertEqual(names,['component-labels/label:pore','component-labels/leader:pore'])
        for element in group._element.xpath('.//p:sp'):
            metadata=_metadata(_identity(element))
            self.assertTrue(metadata['id'].startswith('component-labels/'))
            self.assertEqual(metadata['source_id'],'device:pore')

    def test_transformed_bounds_frames_paths_and_repeat_prepare_are_consistent(self):
        scene=shell_scene();compiler=SceneCompiler(registry=self.registry)
        first=compiler._prepare(scene);first_node=label_node(first)
        moved=copy.deepcopy(scene);moved['objects'][0]['transform']['translate']=[150,200]
        second=compiler._prepare(moved);second_node=label_node(second)
        dx,dy=50,80
        self.assertEqual(second_node.geometry.bounds,tuple(a+b for a,b in zip(first_node.geometry.bounds,(dx,dy,dx,dy))))
        for old,new in zip(first_node.geometry.payload.paths,second_node.geometry.payload.paths):
            self.assertEqual(new.points,tuple((x+dx,y+dy) for x,y in old.points))
        scaled=copy.deepcopy(scene);scaled['objects'][0]['transform']['scale']=1.5
        scaled_node=label_node(compiler._prepare(scaled))
        self.assertEqual(scaled_node.geometry.payload.scale,1.5)
        # An anchored root binding triggers the compiler's second extension prepare.
        anchored={'schema_version':1,'page':scene['page'],'objects':[
            {'id':'anchor','type':'rect','geometry':{'x':650,'y':300,'width':40,'height':30}},
            {'id':'labels','type':'label_scene','geometry':scene['objects'][0]['children'][1]['geometry'],
             'layout':{'target':'anchor','self_anchor':'center','target_anchor':'center','offset':[28,0]}}]}
        anchored_result=compiler._prepare(anchored);node=label_node(anchored_result)
        self.assertEqual(node.geometry.bounds,anchored_result[5].bounds['labels'])
        self.assertTrue(all(abs(a-b)<1e-8 for a,b in zip(node.geometry.bounds,
                         tuple(v+o for v,o in zip(label_node(compiler._prepare(
                             {'schema_version':1,'page':scene['page'],'objects':[scene['objects'][0]['children'][1]]})).geometry.bounds,
                             (anchored_result[5].translations['labels'][0],anchored_result[5].translations['labels'][1],
                              anchored_result[5].translations['labels'][0],anchored_result[5].translations['labels'][1]))))))

    def test_strict_nested_schema_bool_expression_and_bad_geometry_refuse(self):
        cases=[]
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['unexpected']=1;cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['canvas'][0]=True;cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['canvas'][0]=float('nan');cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['labels'][0]['anchor'][0]='__import__("os")';cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['obstacles'][0]['outer'][0]=[360,0];cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['labels'][0]['font']['family']='no-such-alias';cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['labels'][0]['text']='bad\x00text';cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['labels'][0].update(direction='rtl');cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['obstacles'].append(
            copy.deepcopy(bad['objects'][0]['children'][1]['geometry']['obstacles'][0]));cases.append(bad)
        bad=copy.deepcopy(shell_scene());bad['objects'][0]['children'][1]['geometry']['routes']=[{
            'id':'broken','source_id':'device:body','target_id':'device:pore','source_ports':[{'point':[1,1]}],
            'target_ports':[{'point':[2,2],'arrow_tip':[3,3],'obstacle_id':'missing'}]}];cases.append(bad)
        for scene in cases:
            with self.subTest(scene=scene),self.assertRaises((ValueError,TypeError)):
                SceneCompiler(registry=self.registry).prepare(scene)

    def test_failed_required_placement_and_route_budget_emit_nothing(self):
        geometry=copy.deepcopy(shell_scene()['objects'][0]['children'][1]['geometry'])
        geometry['obstacles']=[{'id':'solid','source_id':'solid','outer':[[0,0],[360,0],[360,250],[0,250]]}]
        geometry['labels'][0].pop('fixed_top_left');geometry['labels'][0].pop('leader_anchor')
        context=PreparationContext(Parameters({}),(0,0),1)
        registry=GeneratorRegistry();register_label_scene(registry,PreparedGeometry,font_faces=self.fonts)
        canvas=Canvas();before=len(canvas.slide.shapes)
        with self.assertRaisesRegex(ValueError,'placement failed'):
            registry.get('label_scene').prepare(geometry,context)
        self.assertEqual(len(canvas.slide.shapes),before)
        blocked=copy.deepcopy(shell_scene())
        blocked['objects'][0]['children'][1]['geometry']['labels'][0]['fixed_top_left']=[55,100]
        with self.assertRaisesRegex(ValueError,'violations'):
            SceneCompiler(registry=self.registry).prepare(blocked)
        wall_overlap=copy.deepcopy(shell_scene())
        wall_overlap['objects'][0]['children'][1]['geometry']['labels'][0]['fixed_top_left']=[112,112]
        with self.assertRaisesRegex(ValueError,'violations'):
            SceneCompiler(registry=self.registry).prepare(wall_overlap)
        blocked=copy.deepcopy(shell_scene())
        blocked['objects'][0]['children'][1]['geometry']['labels'][0]['fixed_top_left']=[55,100]
        with self.assertRaisesRegex(ValueError,'violations'):
            SceneCompiler(registry=self.registry).prepare(blocked)
        route_case=copy.deepcopy(build_cases()[2]['variants'][0]['scene'])
        adapter=next(row for row in route_case['objects'][1]['children'] if row['type']=='label_scene')
        adapter['geometry']['budgets']={'max_search_states':1}
        with self.assertRaises(ValueError):SceneCompiler(registry=self.registry).prepare(route_case)

    def test_declared_cost_budget_edges_refuse_before_output(self):
        mutations=(('max_obstacles',0),('max_forbidden',0),('max_labels',0),
                   ('max_routes',1),('max_ring_vertices',3),('max_total_ring_vertices',4),
                   ('max_characters',2),('max_shapes',1),('max_path_commands',1))
        for key,value in mutations:
            scene=(copy.deepcopy(build_cases()[2]['variants'][0]['scene']) if key in ('max_routes','max_forbidden')
                   else shell_scene())
            adapter=(next(row for row in scene['objects'][1]['children'] if row['type']=='label_scene')
                     if scene.get('metadata',{}).get('example_family')=='concept_network'
                     else scene['objects'][0]['children'][1])
            if key=='max_forbidden':
                adapter['geometry']['forbidden']=[{'id':'legend-zone','source_id':'legend',
                   'outer':[[5,5],[20,5],[20,20],[5,20]]}]
            adapter['geometry']['budgets']={key:value}
            with self.subTest(budget=key),self.assertRaises(ValueError):
                SceneCompiler(registry=self.registry).prepare(scene)
        scene=copy.deepcopy(shell_scene())
        scene['objects'][0]['children'][1]['geometry']['labels'][0].pop('fixed_top_left')
        scene['objects'][0]['children'][1]['geometry']['labels'][0].pop('leader_anchor')
        scene['objects'][0]['children'][1]['geometry']['labels'][0]['anchor']=[0,0]
        scene['objects'][0]['children'][1]['geometry']['budgets']={'max_candidates':1}
        with self.assertRaisesRegex(ValueError,'budget|placement'):
            SceneCompiler(registry=self.registry).prepare(scene)
        grid={'schema_version':1,'page':{'width':1200,'height':675},'objects':[
            {'id':'micro-route','type':'label_scene','geometry':{'canvas':[300,200],
             'obstacles':[],'labels':[
               {'id':'a','source_id':'source:a','text':'A','anchor':[20,20],'font':{'family':'sans'},'size':5},
               {'id':'b','source_id':'target:b','text':'B','anchor':[200,20],'font':{'family':'sans'},'size':5}],
             'routes':[{'id':'grid-edge','source_id':'source:a','target_id':'target:b',
               'source_ports':[{'point':[100,100]}],'target_ports':[{'point':[100.0002,100]}],
               'clearance':0,'width':1}]}}]}
        with self.assertRaisesRegex(ValueError,'native route segment collapses|cannot be represented'):
            SceneCompiler(registry=self.registry).prepare(grid)
        for key,value in (('max_route_nodes',1),('max_nodes',2),('max_visibility_edges',1),('max_search_states',1)):
            scene=copy.deepcopy(build_cases()[2]['variants'][0]['scene'])
            adapter=next(row for row in scene['objects'][1]['children'] if row['type']=='label_scene')
            if key=='max_route_nodes':adapter['geometry']['budgets']={key:value}
            else:adapter['geometry']['routes'][0][key]=value
            with self.subTest(route_budget=key),self.assertRaises(ValueError):
                SceneCompiler(registry=self.registry).prepare(scene)

    def test_unregistered_default_type_invalid_face_and_changed_hash_refuse(self):
        self.assertNotIn('label_scene',default_registry().kinds)
        invalid=GeneratorRegistry()
        with self.assertRaisesRegex(ValueError,'font'):
            register_label_scene(invalid,PreparedGeometry,font_faces={'bad':FontFace('/no/font.ttf','Bad','Regular')})
        real_arial=resolve_font('Arial')
        forged=FontFace(real_arial.path,'Invented Family','Invented Style',real_arial.index,
                        real_arial.requested_family,real_arial.fallback)
        with self.assertRaisesRegex(ValueError,'family/style does not match'):
            register_label_scene(GeneratorRegistry(),PreparedGeometry,font_faces={'sans':forged})
        with tempfile.TemporaryDirectory() as temp:
            copy_path=Path(temp)/'Arial.ttf';shutil.copyfile(self.fonts['sans'].path,copy_path)
            face=font_face(copy_path)
            registry=simple_registry({'copy':face})
            scene=shell_scene(text='Pore');geometry=scene['objects'][0]['children'][1]['geometry']
            geometry['labels'][0]['font']={'family':'copy'}
            prepared=SceneCompiler(registry=registry)._prepare(scene)
            label=next(node for node in prepared[3][0].children if node.kind=='label_scene')
            copy_path.write_bytes(copy_path.read_bytes()+b'changed')
            with self.assertRaisesRegex(ValueError,'hash changed'):
                registry.get('label_scene').emit(Canvas(),'label-scene',label.geometry.payload,
                    {'text_color':'333333','stroke':None})

    def test_multipart_holes_share_one_128_hole_region_limit(self):
        def holes(offset):
            rows=[]
            for index in range(65):
                x=5+(index%13)*10+offset;y=5+(index//13)*10
                rows.append([[x,y],[x+3,y],[x+3,y+3],[x,y+3]])
            return rows
        scene=shell_scene()
        geometry=scene['objects'][0]['children'][1]['geometry']
        geometry['obstacles']=[{'id':'multi','source_id':'device:multi','parts':[
            {'outer':[[0,0],[400,0],[400,400],[0,400]],'holes':holes(0)},
            {'outer':[[450,0],[850,0],[850,400],[450,400]],'holes':holes(450)}]}]
        with self.assertRaisesRegex(ValueError,'total hole count exceeds 128'):
            SceneCompiler(registry=self.registry).prepare(scene)

    def test_optional_scene_adapter_import_does_not_require_shapely(self):
        self.assertTrue(callable(register_label_scene))


@unittest.skipIf(HAS_SHAPELY,'the Office interpreter exercises this optional-dependency path')
class SceneLabelOptionalDependencyTests(unittest.TestCase):
    def test_import_and_registration_work_without_shapely_then_prepare_refuses(self):
        from scene_label import register_label_scene
        registry=default_registry()
        register_label_scene(registry,PreparedGeometry,font_faces={'sans':resolve_font('Arial')})
        scene={'canvas':[300,200],'obstacles':[],'labels':[
            {'id':'note','source_id':'source:note','text':'Label','anchor':[50,50],
             'font':{'family':'sans'},'size':10}]}
        with self.assertRaisesRegex(ImportError,'shapely|Shapely'):
            registry.get('label_scene').prepare(scene,PreparationContext(Parameters({}),(0,0),1))


if __name__=='__main__':unittest.main()
