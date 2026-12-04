# SPDX-License-Identifier: MIT
"""Annotation contract, independent final native checks and tampering tests."""
from dataclasses import replace,asdict
import importlib.util
from itertools import repeat
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from crystal_annotations import (AnnotationError,AnnotationBudgetError,AnnotationOptions,AnnotationBudget,
    FixedText,prepare_annotations,emit_annotated_crystal,export_curve_geometry)
from crystal_geometry import Lattice,BasisSite,Supercell,MillerPlane,CrystalStyle,prepare_crystal
from font_metrics import resolve_font,TextRun
from spatial_geometry import Camera
from pptx_primitives import Canvas
from pptx import Presentation
from audit_pptx import audit
from crystal_annotation_cases import cases,final_xml_oracle,N,metadata

GEOMETRY=importlib.util.find_spec('shapely') is not None


class ProtocolTests(unittest.TestCase):
    def test_geometry_dependency_refusal_is_explicit_and_import_stays_lazy(self):
        import builtins
        original=builtins.__import__
        def without_geometry(name,*args,**kwargs):
            if name=='shapely' or name.startswith('shapely.'):raise ImportError('blocked optional geometry')
            return original(name,*args,**kwargs)
        with patch('builtins.__import__',side_effect=without_geometry),self.assertRaisesRegex(ImportError,'optional Shapely geometry runtime'):
            prepare_annotations(None,None)

    def test_finite_budget_and_options_validation(self):
        for key in AnnotationBudget.__dataclass_fields__:
            for v in (0,-1,True,1.2,getattr(AnnotationBudget,key)+1):
                with self.subTest(key=key,v=v),self.assertRaises(ValueError):AnnotationBudget(**{key:v})
        for options in ({'canvas':(0,675)},{'leader_width_px':float('nan')},{'clearance_px':False},
            {'ordering':'unknown'},{'directions':('NE','NE')},{'gap_steps':repeat(1)}):
            with self.assertRaises(ValueError):AnnotationOptions(**options)
        with self.assertRaises(ValueError):FixedText('bad','text',(0,0,0,10))


@unittest.skipUnless(GEOMETRY,'optional Shapely geometry runtime')
class AnnotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font=resolve_font('Arial');cls.case=cases()[0]
        cls.plan=prepare_annotations(cls.case['crystal'],cls.font,fixed=cls.case['fixed'],options=cls.case['options'])

    def canvas(self):return Canvas(*self.plan.options.canvas)

    def test_complete_requests_source_geometry_and_obstacle_contract(self):
        p=self.plan
        self.assertEqual({r.identity for r in p.requests},{x.role+':'+x.key for x in p.crystal.primitives if x.text})
        self.assertFalse(p.unplaced);self.assertEqual(len(p.placements),len(p.requests))
        self.assertTrue(any(o.policy=='occludable_fill' for o in p.obstacles))
        self.assertTrue(any(o.role=='protected_text' for o in p.obstacles))
        self.assertEqual(p.crystal,self.case['crystal'])
        self.assertIn('obstacles',export_curve_geometry(p))
        with self.assertRaises(ValueError):export_curve_geometry(replace(p,obstacles=repeat(p.obstacles[0])))
        with self.assertRaises(ValueError):prepare_annotations(p.crystal,self.font,overrides=(('unknown:0','hidden source'),))

    def test_native_widths_text_frames_sources_and_sites_independent(self):
        canvas=self.canvas();group=emit_annotated_crystal(canvas,'Crystal labels',self.plan)
        oracle=final_xml_oracle(canvas.slide._element.xml.encode(),self.plan.crystal)
        self.assertEqual(oracle['errors'],[]);self.assertEqual(oracle['text_geometry_intersections'],[])
        self.assertEqual(oracle['leader_text_intersections'],[])
        self.assertEqual(oracle['native_objects'],self.plan.shape_count)
        self.assertEqual(oracle['path_commands'],self.plan.path_commands)
        self.assertEqual(oracle['gradient_stops'],0)
        geometry=group.shapes[0]
        own_meta=json.loads(geometry._element.xpath('./p:nvGrpSpPr/p:cNvPr/a:extLst/a:ext/*[local-name()="metadata"]')[0].text)
        self.assertEqual(own_meta['shape_count'],len(geometry.shapes)+1)
        self.assertEqual(own_meta['source_shape_count'],self.plan.crystal.shape_count)
        self.assertLess(oracle['max_site_projection_residual_px'],.003)
        self.assertGreater(oracle['cell_edges_checked'],0)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'labels.pptx';canvas.save(path)
            self.assertEqual(len(Presentation(path).slides),1)
            report=audit(path,require_native=True)
            self.assertEqual((report['errors'],report['warnings'],report['media_files']),([],[],[]))

    def test_ooxml_oracle_negative_moved_text_wide_line_and_source_identity(self):
        from lxml import etree
        for mutation in ('move_text','wide_line','identity'):
            canvas=self.canvas();emit_annotated_crystal(canvas,'Crystal labels',self.plan)
            root=etree.fromstring(canvas.slide._element.xml.encode());shapes=root.findall('.//p:sp',N)
            label=next(s for s in shapes if metadata(s).get('role')=='scientific_label')
            leader=next(s for s in shapes if metadata(s).get('role')=='scientific_leader')
            if mutation=='move_text':
                off=label.find('p:spPr/a:xfrm/a:off',N);off.set('x',str(int(off.get('x'))+100*10160))
            elif mutation=='wide_line':leader.find('p:spPr/a:ln',N).set('w',str(100*10160))
            else:
                node=label.xpath('.//*[local-name()="metadata"]')[0];data=json.loads(node.text);data['annotation_source']='atom_label:999';node.text=json.dumps(data)
            oracle=final_xml_oracle(etree.tostring(root),self.plan.crystal)
            self.assertTrue(oracle['errors'],mutation)

    def test_replaced_plan_cost_source_evidence_and_request_mutation_reject_before_canvas(self):
        p=self.plan
        variants=(replace(p,placements=p.placements*40),replace(p,crystal=replace(p.crystal,atoms=())),
            replace(p,crystal=replace(p.crystal,primitives=repeat(p.crystal.primitives[0]))),
            replace(p,placements=(replace(p.placements[0],frame=(0.,0.,10.,10.)),*p.placements[1:])),
            replace(p,requests=()),replace(p,obstacles=()),replace(p,counters=()),
            replace(p,budget=AnnotationBudget(max_shapes=p.shape_count-1)))
        for v in variants:
            canvas=self.canvas();prior=canvas.rect('Prior',0,0,10,10,'123456');xml=canvas.slide._element.xml
            with patch.object(canvas,'path',wraps=canvas.path) as call,self.assertRaises(ValueError):
                emit_annotated_crystal(canvas,'Reject',v)
            call.assert_not_called();self.assertEqual(canvas.slide._element.xml,xml)
            self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_strict_budget_low_caps_and_deterministic_replay(self):
        p=self.plan
        for key in ('max_labels','max_obstacles','max_candidates','max_route_calls','max_visibility_edges','max_search_states','max_checks','max_shapes','max_commands'):
            with self.subTest(key=key),self.assertRaises(ValueError):
                prepare_annotations(p.crystal,self.font,fixed=p.fixed,options=p.options,budget=AnnotationBudget(**{key:1}))
        other=prepare_annotations(p.crystal,self.font,fixed=p.fixed,options=p.options)
        self.assertEqual(asdict(other),asdict(p))
        costs=AnnotationBudget(max_shapes=p.shape_count,max_commands=p.path_commands)
        same=prepare_annotations(p.crystal,self.font,fixed=p.fixed,options=p.options,budget=costs)
        canvas=self.canvas();emit_annotated_crystal(canvas,'Exact caps',same)

    def test_infeasible_scientific_labels_reported_and_default_emit_refuses(self):
        options=replace(self.plan.options,ordering='source',gap_steps=(2,),directions=('N',))
        blocker=FixedText('full page','Explicitly protected',(1,1,599,599),10)
        with self.assertRaisesRegex(AnnotationError,'intersects scientific ink'):
            prepare_annotations(self.plan.crystal,self.font,fixed=(blocker,),options=options)
        plan=prepare_annotations(self.plan.crystal,self.font,options=options)
        self.assertTrue(plan.unplaced)
        self.assertEqual(len(plan.placements)+len(plan.unplaced),len(plan.requests))
        canvas=Canvas(*options.canvas);xml=canvas.slide._element.xml
        with self.assertRaisesRegex(AnnotationError,'unplaced scientific'):emit_annotated_crystal(canvas,'Reject',plan)
        self.assertEqual(canvas.slide._element.xml,xml)

    def test_injected_path_text_group_mutation_restores_prior_identity_xml(self):
        for operation in ('path','text','group'):
            canvas=self.canvas();prior=canvas.rect('Prior',0,0,10,10,'123456');xml=canvas.slide._element.xml
            original=getattr(canvas,operation);count=0
            def fail(*args,**kwargs):
                nonlocal count
                result=original(*args,**kwargs);count+=1
                if count==2:raise RuntimeError('injected mutation')
                return result
            with patch.object(canvas,operation,side_effect=fail),self.assertRaises(RuntimeError):emit_annotated_crystal(canvas,'Fail',self.plan)
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_six_cases_two_poses_and_publication_rich_text_native_oracle(self):
        for c in cases():
            with self.subTest(case=c['name']):
                plan=prepare_annotations(c['crystal'],self.font,fixed=c['fixed'],overrides=c['overrides'],options=c['options'])
                self.assertFalse(plan.unplaced)
                canvas=Canvas(*plan.options.canvas);emit_annotated_crystal(canvas,'Crystal labels',plan)
                result=final_xml_oracle(canvas.slide._element.xml.encode(),plan.crystal,overrides=c['overrides'])
                self.assertEqual(result['errors'],[])
                self.assertEqual(result['native_objects'],plan.shape_count)
                if c['publication_probe']:
                    values=[int(p.get('baseline')) for p in canvas.slide._element.xpath('.//a:rPr[@baseline]')]
                    self.assertTrue(any(v>0 for v in values));self.assertTrue(any(v<0 for v in values))


if __name__=='__main__':unittest.main()
