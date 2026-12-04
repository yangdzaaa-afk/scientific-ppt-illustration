# SPDX-License-Identifier: MIT
"""Real region-expression integration, native paint fields, cost and failure guards."""
from copy import deepcopy
from dataclasses import replace,asdict
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from material_compiler import MaterialSpec
from path_regions import PathRegion
from procedural_texture import TextureSpec
from grain_texture import GrainSpec
from pptx_primitives import Canvas
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_visual import register_visual_scene
import scene_regions
import visual_region as visual
from visual_region import (VisualBudget,VisualBudgetError,VisualError,VisualTexture,
                           SurfaceFinish,prepare_visual_region,emit_visual_region)
from visual_region_cases import cases,single_scene,independent_domains,assert_native_visual

HAS_GEOMETRY=importlib.util.find_spec('shapely') is not None
GEOMETRY=unittest.skipUnless(HAS_GEOMETRY,'optional Shapely/GEOS backend')


def compiler(**kwargs):
    registry=register_visual_scene(default_registry(),PreparedGeometry,**kwargs)
    return SceneCompiler(registry)


def body(scene):
    return next(row for row in scene['objects'] if row['id']=='body')


def plan(scene=None,**kwargs):
    source=single_scene('alloy',0) if scene is None else scene
    nodes=compiler(**kwargs).prepare(source)[3]
    return next(n.geometry.payload for n in nodes if n.identity=='body')


class VisualInputTests(unittest.TestCase):
    def test_registration_is_explicit_lazy_and_office_refusal_is_clear(self):
        self.assertNotIn('visual_region',default_registry().kinds)
        self.assertIn('visual_region',register_visual_scene(default_registry(),PreparedGeometry).kinds)
        code='''import builtins
original=builtins.__import__
def blocked(name,*args,**kwargs):
 if name=='shapely' or name.startswith('shapely.'):raise ImportError('blocked optional backend')
 return original(name,*args,**kwargs)
builtins.__import__=blocked
from test_visual_region import compiler,single_scene
from visual_region import VisualError
try:compiler().prepare(single_scene('alloy',0))
except VisualError as e:assert 'optional Shapely/GEOS backend' in str(e),str(e)
else:raise AssertionError('missing backend accepted')'''
        env=dict(os.environ,PYTHONPATH=os.pathsep.join(map(str,(ROOT/'tests',ROOT/'scripts',ROOT/'examples'))))
        result=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True,env=env)
        self.assertEqual(result.returncode,0,result.stderr)
        if not HAS_GEOMETRY:
            with self.assertRaisesRegex(VisualError,'optional Shapely/GEOS backend'):
                compiler().prepare(single_scene('alloy',0))

    def test_schema_style_pass_identity_and_controls_reject_before_region_backend(self):
        invalid=[('geometry',{'frame':{}}),('material',{'base_rgb':'FFFFFF'}),
                 ('material',{'contact_strength':.1}),('material',{'texture_strength':.1}),
                 ('material',{'light_direction':[0,0,0]}),('material',{'recipe':'glass'}),
                 ('pass',{'kind':'sphere-warp'}),('pass',{'seed':True}),('pass',{'seed':'42'}),
                 ('pass',{'width':float('nan')}),('pass',{'id':'bad/id'}),
                 ('pass',{'fiber_length':10})]
        for category,update in invalid:
            source=single_scene('alloy',0);target=body(source)['geometry']
            target=target if category=='geometry' else target['material'] if category=='material' else target['textures'][0]
            target.update(update)
            with self.subTest(category=category,update=update),patch.object(scene_regions,'_evaluate') as evaluate:
                with self.assertRaises(ValueError):compiler().prepare(source)
                evaluate.assert_not_called()
        for fill in (None,{'stops':[[0,'FFFFFF',100],[100,'000000',100]],'angle':0}):
            source=single_scene('alloy',0);body(source)['style']['fill']=fill
            with patch.object(scene_regions,'_evaluate') as evaluate,self.assertRaises(VisualError):compiler().prepare(source)
            evaluate.assert_not_called()
        source=single_scene('alloy',0)
        body(source)['geometry']['textures']*=2
        with patch.object(scene_regions,'_evaluate') as evaluate,self.assertRaisesRegex(VisualError,'duplicate'):
            compiler().prepare(source)
        evaluate.assert_not_called()
        source=single_scene('alloy',0);body(source)['geometry']['finish']={'coordinated':1}
        with patch.object(scene_regions,'_evaluate') as evaluate,self.assertRaises(VisualError):compiler().prepare(source)
        evaluate.assert_not_called()

    def test_budget_types_and_whole_expression_validation_precede_geometry(self):
        for key,value in vars(VisualBudget()).items():
            for bad in (True,-1,value+1):
                with self.subTest(key=key,bad=bad),self.assertRaises(VisualBudgetError):VisualBudget(**{key:bad})
        source=single_scene('alloy',0)
        body(source)['geometry']['region']['b']['surprise']=1
        with patch.object(scene_regions,'_evaluate') as evaluate,self.assertRaises(ValueError):compiler().prepare(source)
        evaluate.assert_not_called()
        source=single_scene('alloy',0);body(source)['geometry']['textures']*=3
        with patch.object(scene_regions,'_evaluate') as evaluate,self.assertRaises(ValueError):compiler().prepare(source)
        evaluate.assert_not_called()


@GEOMETRY
class VisualGeometryTests(unittest.TestCase):
    def test_coordinated_finish_adds_true_inner_edge_and_changes_native_layer_order(self):
        from shapely.ops import unary_union
        from visual_region_cases import native_domain
        source=single_scene('alloy',0)
        body(source)['geometry']['finish']=dict(coordinated=True,edge_width=1.2,edge_strength=.42,
            publication_scale=.5,min_texture_width=.5,min_texture_pitch=4,max_texture_coverage=.14)
        p=plan(source);compiled=compiler().compile(source);g=compiled.objects['body']
        self.assertEqual([s.name.split(' / ',1)[1] for s in g.shapes],list(p.edit_roles))
        self.assertLess(p.edit_roles.index('texture/brush'),p.edit_roles.index('material/specular'))
        domain=p.region.as_polygon_region().to_geometry()
        expected=domain.difference(domain.buffer(-p.finish.edge_width,join_style='mitre',mitre_limit=2))
        edge=native_domain(next(s for s in g.shapes if s.name.endswith('finish/inner-edge')))
        self.assertLess(edge.symmetric_difference(expected).area,.02)
        self.assertLess(edge.difference(domain).area,.01)
        self.assertAlmostEqual(p.finish.edge_width,1.5)  # scene scale once
        report=p.texture_report[0]
        self.assertAlmostEqual(report.publication_width,.75)
        self.assertAlmostEqual(report.publication_pitch,15)
        ink=unary_union([piece.region.as_polygon_region().to_geometry() for piece in p.passes[0].plan.pieces])
        self.assertAlmostEqual(report.coverage_fraction,ink.area/domain.area)
        self.assertEqual(report.editable_pieces,len(p.passes[0].plan.pieces))
        self.assertEqual(p.cost.shapes,plan().cost.shapes+1)
        self.assertNotEqual(p.source_digest,plan().source_digest)
        # A planning obstacle preserves the actual serialized compound contour;
        # it includes holes, rather than replacing the object with its bbox.
        obstacle=p.obstacle_region.as_polygon_region().to_geometry()
        base=native_domain(next(s for s in g.shapes if s.name.endswith('material/base')))
        self.assertTrue(base.equals_exact(obstacle,1e-10))
        self.assertEqual(dict(p.anchors)['top_left'],p.bounds[:2])
        self.assertEqual(dict(p.anchors)['center'],((p.bounds[0]+p.bounds[2])/2,(p.bounds[1]+p.bounds[3])/2))

    def test_finish_readability_budget_and_tamper_refusals_are_real(self):
        p=plan()
        for finish,match in ((SurfaceFinish(publication_scale=.1,min_texture_width=.5),'width'),
                             (SurfaceFinish(publication_scale=.1,min_texture_pitch=4),'pitch'),
                             (SurfaceFinish(max_texture_coverage=.01),'coverage')):
            with self.subTest(finish=finish),self.assertRaisesRegex(VisualError,match):
                prepare_visual_region(p.region,p.material,p.textures,finish=finish)
        finish=SurfaceFinish(coordinated=True,edge_width=1.2)
        with patch.object(visual,'offset') as offset,self.assertRaises(VisualBudgetError):
            prepare_visual_region(p.region,p.material,p.textures,finish=finish,
                budget=replace(p.budget,max_finish_work_vertices=p.region.vertex_count*6-1))
        offset.assert_not_called()
        two=(VisualTexture('horizontal',replace(p.textures[0].spec,angle_degrees=0)),
             VisualTexture('vertical',replace(p.textures[0].spec,angle_degrees=90)))
        both=prepare_visual_region(p.region,p.material,two)
        limit=max(r.coverage_fraction for r in both.texture_report)+.001
        self.assertGreater(both.total_texture_coverage,limit)
        with self.assertRaisesRegex(VisualError,'aggregate texture coverage'):
            prepare_visual_region(p.region,p.material,two,finish=SurfaceFinish(max_texture_coverage=limit))
        finished=prepare_visual_region(p.region,p.material,p.textures,finish=finish)
        exact=replace(finished.budget,max_finish_work_vertices=finished.cost.finish_work_vertices,
                      max_shapes=finished.cost.shapes,max_path_commands=finished.cost.path_commands,
                      max_output_vertices=finished.cost.output_vertices)
        capped=prepare_visual_region(p.region,p.material,p.textures,finish=finish,budget=exact)
        emit_visual_region(Canvas(),'Exact finish',capped)
        for forged in (replace(finished,edit_roles=finished.edit_roles[::-1]),
                       replace(finished,total_texture_coverage=0),replace(finished,edge=None),
                       replace(finished,texture_report=()),replace(finished,finish=SurfaceFinish())):
            canvas=Canvas()
            with patch.object(canvas,'path') as path,self.assertRaises(VisualError):emit_visual_region(canvas,'bad',forged)
            path.assert_not_called()
        canvas=Canvas();prior=canvas.rect('User content',1,1,5,5,'123456');before=canvas.slide._element.xml
        original=canvas.group;count=0
        def fail_after_ordering(*args,**kwargs):
            nonlocal count
            count+=1;result=original(*args,**kwargs)
            if count==2:raise RuntimeError('injected after finish ordering and final group')
            return result
        with patch.object(canvas,'group',side_effect=fail_after_ordering),self.assertRaises(RuntimeError):
            emit_visual_region(canvas,'Finish rollback',finished)
        self.assertEqual(canvas.slide._element.xml,before)
        self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_strict_ab_uses_identical_native_texture_at_two_publication_sizes(self):
        from build_visual_region_ab import pair_scene,compile_arm,_signature
        for kind in ('alloy','composite','ceramic'):
            for scale in (1.,.5):
                with self.subTest(kind=kind,scale=scale):
                    source=pair_scene(kind,scale);a,pa=compile_arm(source,True);b,pb=compile_arm(source,False)
                    self.assertEqual(pa,pb)
                    ga,gb=a.objects['surface'],b.objects['surface']
                    self.assertEqual(_signature(ga),_signature(gb))
                    self.assertGreater(pb.cost.shapes,1+len(ga._element.xpath('.//p:sp | .//p:grpSp')))
                    self.assertLess(pb.total_texture_coverage,.14)
                    self.assertGreaterEqual(pb.texture_report[0].publication_width,.45)
                    self.assertGreaterEqual(pb.texture_report[0].publication_pitch,4)

    def test_missing_texture_angle_uses_the_declared_zero_default(self):
        source=single_scene('alloy',0);body(source)['geometry']['textures'][0].pop('angle_degrees')
        p=plan(source)
        self.assertEqual(p.textures[0].spec.angle_degrees,0.)
        compiler().compile(source)

    def test_private_region_dependencies_are_called_and_preserve_semantics(self):
        source=single_scene('alloy',0)
        with patch.object(scene_regions,'_expression',wraps=scene_regions._expression) as expression, \
                patch.object(scene_regions,'_evaluate',wraps=scene_regions._evaluate) as evaluate:
            prepared=plan(source)
            self.assertGreaterEqual(expression.call_count,1)
            self.assertGreaterEqual(evaluate.call_count,1)
        self.assertEqual(prepared.region.hole_count,1)
        self.assertEqual(prepared.region.records[0].operation,'scene_region_expression')
        self.assertEqual(prepared.region.records[-1].operation,'transform')
        plain=deepcopy(source);body(plain)['type']='region';body(plain)['geometry']=body(source)['geometry']['region']
        nodes=SceneCompiler().prepare(plain)[3]
        ordinary=next(n for n in nodes if n.identity=='body')
        self.assertEqual(prepared.domain.commands,ordinary.geometry.payload)
        self.assertEqual(prepared.bounds,ordinary.geometry.bounds)

    def test_all_cases_independent_final_xml_domains_fields_and_costs(self):
        for case in cases():
            source=case['scene'];c=compiler();nodes=c.prepare(source)[3];compiled=c.compile(source)
            domains=independent_domains(source)
            for node in nodes:
                if node.kind=='visual_region':
                    with self.subTest(case=case['name'],node=node.identity):
                        evidence=assert_native_visual(compiled.objects[node.identity],node.geometry.payload,domains[node.identity])
                        self.assertEqual(evidence['actual_shapes'],node.geometry.shape_count)
                        self.assertEqual(evidence['actual_commands'],node.geometry.path_commands)
            if case['name']=='three-material-assembly':
                # The ordinary arrows stay inside the root-to-label gap;
                # fixed absolute arrows previously crossed the label boxes.
                for kind in ('alloy','composite','ceramic'):
                    root=compiled.objects['assembly-'+kind];arrow=compiled.objects[kind+'-direction'];label=compiled.objects[kind+'-label']
                    self.assertGreater(arrow.left,root.left+root.width)
                    self.assertLess(arrow.left+arrow.width,label.left)

    def test_zero_and_two_passes_with_transparent_material_and_outline(self):
        source=single_scene('alloy',0);node=body(source)
        node['style'].update(fill=['73929E',48],stroke=['304F5B',70],line_width=1.6)
        node['geometry']['textures']=[]
        p=plan(source)
        self.assertEqual(p.cost.shapes,len(p.material_plan.layers)+2)
        self.assertEqual(p.material.opacity,48)
        self.assertEqual(p.line_width,2.)
        c=compiler().compile(source)
        self.assertIsNotNone(c.objects['body'].shapes[-1]._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}noFill'))
        node['geometry']['textures']=[dict(id='rows',kind='brushed',color='CCDDEE',seed=8,spacing=24,width=1,angle_degrees=0),
                                      dict(id='grains',kind='grain',color='365A65',seed=779,spacing=95,width=1.3,angle_degrees=17)]
        p=plan(source)
        self.assertEqual(p.cost.texture_passes,2)
        self.assertEqual(p.cost.shapes,1+len(p.material_plan.layers)+sum(t.plan.shape_count for t in p.passes)+1)
        assert_native_visual(compiler().compile(source).objects['body'],p,independent_domains(source)['body'])

    def test_nested_scale_style_and_root_anchor_apply_once(self):
        base=single_scene('alloy',0)
        nested=deepcopy(base)
        node=body(nested);node.pop('style');node['transform']={'translate':[12,18],'scale':1.5}
        nested['objects']=[dict(id='assembly',type='group',transform=dict(translate=[90,100],scale=2),
                                style=dict(fill=['668A99',67]),children=[node])]
        prepared=compiler().prepare(nested)[3][0].children[0].geometry.payload
        self.assertEqual(prepared.bounds,(114.,136.,114.+480*3,136.+175*3))
        self.assertEqual(prepared.material.base_rgb,'668A99');self.assertEqual(prepared.material.opacity,67)
        self.assertEqual(prepared.passes[0].request.spec.spacing,24*3)
        self.assertAlmostEqual(prepared.passes[0].request.spec.width,1.2*3)
        self.assertEqual(prepared.passes[0].request.spec.angle_degrees,9)
        anchored=deepcopy(base);node=body(anchored);node.pop('transform')
        node['layout']=dict(target='anchor',self_anchor='top_left',target_anchor='bottom_right',offset=[17,21])
        anchored['objects'].insert(0,dict(id='anchor',type='rect',geometry=dict(x=30,y=40,width=50,height=20)))
        p=plan(anchored)
        self.assertEqual(p.bounds,(97.,81.,577.,256.))
        self.assertEqual(p.passes[0].request.spec.spacing,24)
        self.assertEqual(tuple(piece.source_index for piece in p.passes[0].plan.pieces),
                         tuple(piece.source_index for piece in plan({**base,'objects':[dict(body(base),transform={})]}).passes[0].plan.pieces))

    def test_source_expression_mutations_propagate_without_second_frame_or_clip(self):
        a=single_scene('alloy',0);b=single_scene('alloy',1)
        pa,pb=plan(a),plan(b)
        self.assertNotEqual(pa.bounds,pb.bounds)
        self.assertNotEqual(pa.region.polygons,pb.region.polygons)
        for p in (pa,pb):
            self.assertEqual(p.material_plan.frame.kind,'plane')
            left,top,right,bottom=p.bounds
            self.assertEqual(p.material_plan.frame.size,(right-left,bottom-top))
            self.assertTrue(all(item.plan.region==p.region for item in p.passes))

    def test_aggregate_exact_caps_and_one_lower_refuse(self):
        p=plan(single_scene('ceramic',0))
        keys={key:getattr(p.cost,key[4:]) for key in vars(p.budget) if key!='max_region_vertices'}
        exact=replace(p.budget,max_region_vertices=p.region.vertex_count,**keys)
        checked=prepare_visual_region(p.region,p.material,p.textures,budget=exact)
        self.assertEqual(checked.cost,p.cost)
        self.assertEqual(checked.domain.commands,p.domain.commands)
        emit_visual_region(Canvas(),'Exact budget',checked)
        for key in keys:
            if keys[key]<1:continue
            with self.subTest(key=key),self.assertRaises(ValueError):
                prepare_visual_region(p.region,p.material,p.textures,budget=replace(exact,**{key:keys[key]-1}))
        # Two individually valid passes cannot escape a combined work cap.
        p=plan();two=(VisualTexture('first',p.textures[0].spec),VisualTexture('second',p.textures[0].spec))
        with self.assertRaisesRegex(ValueError,'budget'):
            prepare_visual_region(p.region,p.material,two,budget=replace(p.budget,max_clip_work_vertices=p.cost.clip_work_vertices))

    def test_compiler_aggregates_multiple_visual_nodes_and_final_empty_domain_refuses(self):
        source=single_scene('alloy',0);first=deepcopy(body(source));second=deepcopy(first);second['id']='second'
        source['objects']=[first,second]
        p=plan(single_scene('alloy',0))
        registry=register_visual_scene(default_registry(),PreparedGeometry)
        with self.assertRaisesRegex(ValueError,'scene declared shape budget'):
            SceneCompiler(registry,max_shapes=p.cost.shapes*2-1).prepare(source)
        with self.assertRaisesRegex(ValueError,'scene path command budget'):
            SceneCompiler(registry,max_path_commands=p.cost.path_commands*2-1).prepare(source)
        source=single_scene('alloy',0)
        domain=body(source)['geometry']['region']
        body(source)['geometry']['region']={'op':'difference','a':domain['a'],'b':domain['a']}
        with self.assertRaises(ValueError):compiler().prepare(source)

    def test_native_paint_frame_mismatch_and_unsupported_layers_refuse(self):
        p=plan();production=visual.prepare_material
        def different(*args,**kwargs):
            result=production(*args,**kwargs)
            layer=result.layers[0]
            bad=replace(layer,commands=(('M',0,0),('L',10,0),('L',10,10),('L',0,10),('Z',)))
            return replace(result,layers=(bad,)+result.layers[1:])
        with patch.object(visual,'prepare_material',side_effect=different),self.assertRaisesRegex(VisualError,'paint frames'):
            prepare_visual_region(p.region,p.material)
        def same_bbox_other_contour(*args,**kwargs):
            result=production(*args,**kwargs);layer=result.layers[1];a,b,c,d,z=layer.commands
            # Triangular contour retains the source bbox but is not a supported
            # plane silhouette. A bbox-only test must not admit it.
            bad=replace(layer,commands=(a,b,d,z))
            return replace(result,layers=(result.layers[0],bad)+result.layers[2:])
        with patch.object(visual,'prepare_material',side_effect=same_bbox_other_contour),self.assertRaisesRegex(VisualError,'identical rectangular'):
            prepare_visual_region(p.region,p.material)
        with self.assertRaisesRegex(VisualError,'contact_strength'):
            prepare_visual_region(p.region,replace(p.material,contact_strength=.1))

    def test_unique_scene_id_and_stable_leaf_roles_are_preserved(self):
        c=compiler().compile(single_scene('ceramic',0));g=c.objects['body']
        texts=g._element.xpath('.//*[local-name()="metadata"]/text()')
        records=[json.loads(t) for t in texts]
        self.assertEqual([r['scene_id'] for r in records if 'scene_id' in r],['body'])
        ids=[r['local_id'] for r in records if 'local_id' in r]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertIn('material/base',ids);self.assertIn('texture/grains',ids)
        self.assertTrue(all(r['owner']=='body' for r in records if 'local_id' in r))
        self.assertNotIn('body / material/base',c.objects)

    def test_plan_tampering_rejects_before_canvas_and_failed_emission_restores_prior(self):
        p=plan();layer=p.material_plan.layers[2]
        mutations=(replace(p,cost=replace(p.cost,shapes=1)),replace(p,source_digest='forged'),
            replace(p,domain=replace(p.domain,commands=p.domain.commands*2)),
            replace(p,material_plan=replace(p.material_plan,layers=p.material_plan.layers[:2]+(
                replace(layer,fill=replace(layer.fill,angle=89)),)+p.material_plan.layers[3:])),
            replace(p,passes=()),replace(p,textures=list(p.textures)),replace(p,paint_frame=(0,)*6))
        canvas=Canvas();prior=canvas.rect('User content',1,1,5,5,'123456');before=canvas.slide._element.xml
        for forged in mutations:
            with patch.object(canvas,'path') as path,patch.object(canvas,'group') as group,self.assertRaises(VisualError):
                emit_visual_region(canvas,'Forged',forged)
            path.assert_not_called();group.assert_not_called()
        for method,number in (('path',2),('group',2)):
            original=getattr(canvas,method);calls=0
            def fail(*args,**kwargs):
                nonlocal calls
                calls+=1;result=original(*args,**kwargs)
                if calls==number:raise RuntimeError('injected after native mutation')
                return result
            with patch.object(canvas,method,side_effect=fail),self.assertRaises(RuntimeError):
                emit_visual_region(canvas,'Rollback',p)
            self.assertEqual(canvas.slide._element.xml,before)
            self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_three_hash_seeds_have_identical_prepared_payloads(self):
        code="from test_visual_region import plan,single_scene,body; import hashlib; s=single_scene('ceramic',1); body(s)['geometry']['finish']={'coordinated':True,'edge_width':1.2,'min_texture_width':.45,'max_texture_coverage':.14}; print(hashlib.sha256(repr(plan(s)).encode()).hexdigest())"
        hashes=[]
        for seed in ('1','137','999999'):
            env=dict(os.environ,PYTHONHASHSEED=seed,PYTHONPATH=os.pathsep.join(map(str,(ROOT/'tests',ROOT/'scripts',ROOT/'examples'))))
            result=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True,env=env)
            self.assertEqual(result.returncode,0,result.stderr);hashes.append(result.stdout.strip())
        self.assertEqual(len(set(hashes)),1)


if __name__=='__main__':unittest.main()
