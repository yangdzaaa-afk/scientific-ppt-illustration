# SPDX-License-Identifier: MIT
"""Bounded native coverage/provenance and protection; no renderer claims."""
from dataclasses import asdict,replace,FrozenInstanceError
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from curved_sweep import prepare_curved_sweep,emit_curved_sweep,SweepAppearance
from curved_color_field import (CurvedFieldOptions,CurvedFieldPlan,prepare_curved_color_field,emit_curved_color_field)
from curved_field_cases import cases,probe_cases
from pptx_primitives import Canvas
from build_curved_field_benchmark import saved_oracle,build,decode_path,decode_color
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_curved_sweep import register_curved_sweep_scene

HAS_GEOMETRY=importlib.util.find_spec('shapely') is not None


class CurvedColorFieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case=probe_cases()[0]

    def prepare(self,case=None,**kwargs):
        case=case or self.case
        return prepare_curved_color_field(case['sweep'],case['camera'],appearance=case['appearance'],**kwargs)

    def test_underlay_only_is_source_ambient_no_extra_geometry_or_stops(self):
        for row in cases():
            with self.subTest(case=row['id']):
                plan=self.prepare(row,options=CurvedFieldOptions(mode='ambient-underlay'))
                self.assertEqual(plan.cost,plan.baseline.cost)
                self.assertEqual(plan.layers[1:],plan.baseline.layers[1:])
                self.assertEqual(plan.contour,plan.baseline.contour)
                expected=''.join(f'{round(int(row["appearance"].base_rgb[j:j+2],16)*row["appearance"].ambient):02X}' for j in (0,2,4))
                self.assertEqual(plan.layers[0].fill,expected)
                canvas=Canvas();emit_curved_color_field(canvas,row['id'],plan)

    @unittest.skipUnless(HAS_GEOMETRY,'optional Shapely interior-clip runtime')
    def test_three_concepts_two_scales_saved_containment_field_and_exact_original_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            for row in cases():
                with self.subTest(case=row['id']):
                    plan=self.prepare(row);canvas=Canvas(*row['page']);emit_curved_color_field(canvas,row['id'],plan)
                    path=Path(temporary)/(row['id']+'.pptx');canvas.save(path)
                    result=saved_oracle(path,[(row['id'],plan)])['objects'][0]
                    self.assertGreater(result['cover_count'],0)
                    self.assertLess(result['max_saved_cover_vs_owner_RGB'],1.5)
                    self.assertGreaterEqual(result['min_saved_cover_clearance_px'],plan.options.guard_px-.003)
                    self.assertEqual(plan.cost.patches,plan.baseline.cost.patches)
                    self.assertEqual(plan.contour,plan.baseline.contour)
                    original=[l for l in plan.layers if l.role in ('side-gradient','start-disk','end-disk')]
                    self.assertEqual(original,list(plan.baseline.layers[1:]))

    @unittest.skipUnless(HAS_GEOMETRY,'optional Shapely interior-clip runtime')
    def test_cover_native_cost_options_and_provenance_are_frozen_and_budgeted(self):
        plan=self.prepare();evidence=plan.evidence['color_field'];covers=evidence['covers']
        self.assertEqual(len(covers),plan.baseline.cost.patches-1)
        self.assertEqual(plan.cost.shapes,plan.baseline.cost.shapes+len(covers))
        self.assertEqual(plan.cost.commands,plan.baseline.cost.commands+sum(c['commands'] for c in covers))
        self.assertEqual(plan.cost.stops,plan.baseline.cost.stops+sum(c['stops'] for c in covers))
        with self.assertRaises(FrozenInstanceError):plan.options=CurvedFieldOptions(mode='ambient-underlay')
        record=plan.record();record['options']['width_px']=99;self.assertNotEqual(record,plan.record())
        for key,value in (('max_covers',len(covers)-1),('max_shapes',plan.cost.shapes-1),
                          ('max_commands',plan.cost.commands-1),('max_stops',plan.cost.stops-1),('max_work',plan.cost.work-1)):
            with self.subTest(key=key),self.assertRaises(ValueError):self.prepare(options=replace(plan.options,**{key:value}))
        exact=replace(plan.options,max_covers=len(covers),max_shapes=plan.cost.shapes,max_commands=plan.cost.commands,
                      max_stops=plan.cost.stops,max_work=plan.cost.work)
        self.assertEqual(self.prepare(options=exact).cost,plan.cost)

    def test_options_invalid_unknown_and_dependency_rejections_are_before_canvas(self):
        for values in ({'width_px':True},{'guard_px':0},{'flatten_px':float('nan')},
                       {'max_shapes':-1},{'mode':'thick-outline'},{'guard_px':.01,'flatten_px':.01}):
            with self.subTest(values=values),self.assertRaises(ValueError):CurvedFieldOptions(**values)
        # Only interior clipping needs Shapely; this is a local missing-runtime
        # branch test, not an assertion that the host lacks the optional package.
        with patch.dict(sys.modules,{'shapely':None}):
            with self.assertRaises(ImportError):self.prepare()
            self.prepare(options=CurvedFieldOptions(mode='ambient-underlay'))

    def test_tamper_replay_no_partial_canvas_and_existing_recursive_identity(self):
        plan=self.prepare(options=CurvedFieldOptions(mode='ambient-underlay'))
        for mode in ('tamper','order','group-failure'):
            canvas=Canvas();a=canvas.rect('Rear',1,1,30,30,'121212');b=canvas.rect('Front',5,5,30,30,'AAAAAA')
            old=canvas.group('Owned',[a,b]);nodes=(old._element,a._element,b._element);before=canvas.slide._element.xml
            if mode=='tamper':
                with patch.object(canvas,'path',wraps=canvas.path) as path,self.assertRaises(ValueError):
                    emit_curved_color_field(canvas,'Forged',replace(plan,cost=replace(plan.cost,stops=0)))
                path.assert_not_called()
            elif mode=='order':
                real=canvas.path;calls=[]
                def changed(*args,**kwargs):
                    value=real(*args,**kwargs)
                    if not calls:
                        parent=a._element.getparent();parent.insert(parent.index(a._element),b._element)
                    calls.append(value);return value
                with patch.object(canvas,'path',side_effect=changed),self.assertRaises(ValueError):emit_curved_color_field(canvas,'Rejected',plan)
            else:
                real=canvas.group
                def changed(*args,**kwargs):
                    real(*args,**kwargs);old.name='Changed';a.name='Changed leaf';raise RuntimeError('group failure')
                with patch.object(canvas,'group',side_effect=changed),self.assertRaises(RuntimeError):emit_curved_color_field(canvas,'Rejected',plan)
            self.assertEqual(canvas.slide._element.xml,before)
            self.assertIs(canvas.slide.shapes[0]._element,nodes[0]);self.assertIs(old.shapes[0]._element,nodes[1]);self.assertIs(old.shapes[1]._element,nodes[2])

    @unittest.skipUnless(HAS_GEOMETRY,'optional Shapely interior-clip runtime')
    def test_cover_plan_tamper_and_scene_extra_cost_reject_before_canvas(self):
        plan=self.prepare();canvas=Canvas();old=canvas.rect('Owned',1,1,20,20,'123456');before=canvas.slide._element.xml
        cover=plan.layers[1];wrong=replace(cover,fill=plan.baseline.layers[1].fill)
        forged=replace(plan,layers=(plan.layers[0],wrong,*plan.layers[2:]))
        with patch.object(canvas,'path',wraps=canvas.path) as path,self.assertRaises(ValueError):
            emit_curved_color_field(canvas,'Forged cover field',forged)
        path.assert_not_called();self.assertEqual(canvas.slide._element.xml,before)
        self.assertIs(canvas.slide.shapes[0]._element,old._element)
        registry=register_curved_sweep_scene(default_registry(),PreparedGeometry);row=self.case
        source={'schema_version':1,'page':{'width':1200,'height':675},'objects':[{'id':'bend','type':'curved_sweep',
            'geometry':{'sweep':asdict(row['sweep']),'camera':asdict(row['camera']),
                        'appearance':asdict(row['appearance']),'color_field':{'mode':'interior-cover'}}}]}
        # Baseline alone fits, but actual undercoat component does not.
        self.assertLess(plan.baseline.cost.shapes,plan.cost.shapes)
        with patch('scene_compiler.Canvas') as native,self.assertRaises(ValueError):
            SceneCompiler(registry=registry,max_shapes=plan.baseline.cost.shapes).compile(source)
        native.assert_not_called()

    def test_explicit_scene_option_resolves_parameter_and_keeps_default_unchanged(self):
        registry=register_curved_sweep_scene(default_registry(),PreparedGeometry)
        row=self.case;source={'schema_version':1,'page':{'width':1200,'height':675},'parameters':{'width':.55},
            'objects':[{'id':'bend','type':'curved_sweep','geometry':{'sweep':asdict(row['sweep']),
                'camera':asdict(row['camera']),'appearance':asdict(row['appearance']),
                'color_field':{'mode':'ambient-underlay','width_px':'width'}}}]}
        compiled=SceneCompiler(registry=registry).compile(source)
        group=compiled.objects['bend'];meta=json.loads(group._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].get('descr'))
        self.assertEqual(meta['evidence']['color_field']['options']['width_px'],.55)
        self.assertEqual(meta['evidence']['color_field']['options']['mode'],'ambient-underlay')
        with patch('scene_compiler.Canvas') as canvas,self.assertRaises(ValueError):SceneCompiler(registry=registry,max_shapes=2).compile(source)
        canvas.assert_not_called()
        source['objects'][0]['geometry']['color_field']['max_shapes']=500
        with self.assertRaises(ValueError):SceneCompiler(registry=registry).compile(source)
        del source['objects'][0]['geometry']['color_field']
        compiled=SceneCompiler(registry=registry).compile(source)
        meta=json.loads(compiled.objects['bend']._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].get('descr'))
        self.assertNotIn('color_field',meta['evidence'])

    def test_benchmark_failure_and_existing_paths_are_protected(self):
        with tempfile.TemporaryDirectory() as temporary:
            output=Path(temporary)/'keep';output.mkdir();(output/'content').write_text('owned')
            with self.assertRaises(FileExistsError):build(output,mode='ambient-underlay')
            self.assertEqual((output/'content').read_text(),'owned')
            with patch('build_curved_field_benchmark.cases',return_value=cases()[:1]),\
                 patch('build_curved_field_benchmark.saved_oracle',side_effect=RuntimeError('audit fail')):
                with self.assertRaises(RuntimeError):build(Path(temporary)/'failed',mode='ambient-underlay')
            self.assertFalse((Path(temporary)/'failed').exists())


if __name__=='__main__':unittest.main()
