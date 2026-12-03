# SPDX-License-Identifier: MIT
"""Geometry, frozen inputs, native optical alpha/order and failure preservation."""
from dataclasses import FrozenInstanceError,replace
from math import cos,exp,pi,sin
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from optical_layers import (Section,Glass,Liquid,View,Light,Budget,Insert,prepare_optical,
    emit_optical,rectangle,opacity_stack)
from scene_optical import plan_node
from scene_compiler import SceneCompiler
from pptx_primitives import Canvas
from build_optical_benchmark import decoded_commands,sample_commands,signed_area,xml_evidence,index_shapes
from pptx import Presentation
from optical_cases import cases


CYLINDER=Section('cylinder',(0,0,160,240),(8,0,152,228),.22)
WINDOW=Section('window',(0,0,220,240),(16,18,204,220),0)


def compiled(plan):
    return SceneCompiler().compile({'schema_version':1,'page':{'width':800,'height':700},'objects':[plan_node(plan,'Optical')]})


class OpticalTests(unittest.TestCase):
    def test_frozen_input_plan_determinism_and_exact_cost(self):
        plan=prepare_optical(CYLINDER,view=View((80,100)))
        self.assertEqual(plan,prepare_optical(CYLINDER,view=View((80,100))))
        with self.assertRaises(FrozenInstanceError):plan.liquid.level=.8
        with self.assertRaises(FrozenInstanceError):plan.layers[0].role='other'
        cost=dict(plan.cost);self.assertEqual(cost['layers'],len(plan.layers))
        self.assertEqual(cost['commands'],sum(len(layer.commands) for layer in plan.layers))
        c=compiled(plan);self.assertEqual(cost['shapes_including_group'],len(c.objects))
        self.assertEqual(len(plan.source_sha256),64);self.assertNotEqual(plan.source_sha256,plan.plan_sha256)

    def test_parameter_rejections_and_missing_optical_semantics(self):
        for factory in (lambda:Section('mesh',(0,0,160,240),(8,0,152,228)),
            lambda:Section('cylinder',(0,0,160,240),(9,0,152,228)),
            lambda:Section('cylinder',(0,0,160,240),(8,1,152,228)),
            lambda:Section('window',(0,0,220,240),(16,18,204,220),.1),
            lambda:Section('window',(0,0,220,240),[16,18,204,220],0),
            lambda:Glass(front_alpha=.8),lambda:Glass(index_proxy=float('nan')),
            lambda:Glass(tint='blue'),lambda:Liquid(level=True),lambda:Liquid(optical_depth=float('inf')),
            lambda:Light((0,0)),lambda:View(scale=0),lambda:Budget(max_layers=True),
            lambda:Budget(max_commands=20001)):
            with self.subTest(factory=factory),self.assertRaises(ValueError):factory()

    def test_liquid_contained_in_original_inner_silhouette_across_levels(self):
        # Independent analytic projected capsule containment, tolerating only
        # the known fixed cubic ellipse approximation + native coordinate grid.
        for section in (CYLINDER,WINDOW):
            for level in (0,.08,.35,.8,1):
                plan=prepare_optical(section,liquid=Liquid(level),view=View((80,100),1.2))
                c=compiled(plan);il,it,ir,ib=section.inner;radius=(ir-il)/2;center=(il+ir)/2
                layers={l.role:l for l in plan.layers}
                if level==0:
                    self.assertNotIn('liquid_bulk',layers);self.assertNotIn('meniscus',layers);continue
                native=decoded_commands(c.objects['Optical_liquid_bulk'])
                for points in sample_commands(native,steps=256):
                    for x,y in points:
                        x=(x-80)/1.2;y=(y-100)/1.2
                        if section.kind=='window':
                            self.assertTrue(il-.001<=x<=ir+.001 and it-.001<=y<=ib+.001)
                        else:
                            depth=radius*section.depth_ratio
                            if y<it or y>ib:
                                end=it if y<it else ib
                                # Normalized implicit ellipse avoids an unstable
                                # horizontal sqrt near the cap tips. Case bound
                                # includes fixed cubic circle + native rounding.
                                q=((x-center)/radius)**2+((y-end)/depth)**2
                                self.assertLessEqual(q,1.0008)
                            else:self.assertLessEqual(abs(x-center),radius+.001)
                expected_y=100+(ib-level*(ib-it))*1.2
                self.assertAlmostEqual(dict(plan.anchors)['liquid_left'][1],expected_y)
                meniscus=decoded_commands(c.objects['Optical_meniscus'])
                self.assertAlmostEqual(meniscus[0][1],80+il*1.2,delta=.001)
                self.assertAlmostEqual(meniscus[-1][-2],80+ir*1.2,delta=.001)
                self.assertAlmostEqual(meniscus[0][2],expected_y,delta=.001)
                self.assertAlmostEqual(meniscus[-1][-1],expected_y,delta=.001)

    def test_liquid_area_against_independent_rectangle_and_ellipse_oracle(self):
        for section in (CYLINDER,WINDOW):
            for level in (.18,.73):
                plan=prepare_optical(section,liquid=Liquid(level),view=View((80,100)))
                c=compiled(plan);native=decoded_commands(c.objects['Optical_liquid_bulk'])
                measured=sum(signed_area(points) for points in sample_commands(native,256))
                l,t,r,b=section.inner;radius=(r-l)/2
                expected=(r-l)*(b-t)*level+pi*radius**2*section.depth_ratio
                self.assertAlmostEqual(measured,expected,delta=max(.01,expected*.00035))

    def test_true_frame_hole_and_mouth_ring_winding(self):
        for section,role in ((CYLINDER,'mouth_ring'),(WINDOW,'window_frame')):
            plan=prepare_optical(section,view=View((90,100)));c=compiled(plan)
            parts=sample_commands(decoded_commands(c.objects['Optical_'+role]),256)
            self.assertEqual(len(parts),2)
            self.assertGreater(signed_area(parts[0]),0);self.assertLess(signed_area(parts[1]),0)
            if section.kind=='window':
                ol,ot,orr,ob=section.outer;il,it,ir,ib=section.inner
                self.assertAlmostEqual(sum(signed_area(p) for p in parts),(orr-ol)*(ob-ot)-(ir-il)*(ib-it),delta=.01)

    def test_alpha_math_xml_gradient_order_and_persisted_package(self):
        for section in (CYLINDER,WINDOW):
            material=Glass(rear_alpha=.07,front_alpha=.04)
            liquid=Liquid(.68,'52B9C0',.28,.9)
            plan=prepare_optical(section,glass=material,liquid=liquid,view=View((80,100)))
            expected_bottom=1-(1-.28)*exp(-.9*.68)
            self.assertAlmostEqual(dict(plan.evidence)['liquid_bottom_alpha'],expected_bottom)
            self.assertAlmostEqual(opacity_stack((.07,.04)),1-.93*.96)
            self.assertAlmostEqual(dict(plan.evidence)['fresnel_proxy_f0'],((1.47-1)/(1.47+1))**2)
            c=compiled(plan);before=xml_evidence(plan,'Optical',c.objects)
            with tempfile.TemporaryDirectory() as directory:
                path=Path(directory)/'native.pptx';c.canvas.save(path)
                after=xml_evidence(plan,'Optical',index_shapes(Presentation(path).slides[0].shapes))
                self.assertEqual(before,after)

    def test_insertion_slots_order_and_cavity_bounds(self):
        commands=rectangle((40,30,52,190))
        items=tuple(Insert(slot,commands,'80919A',slot=slot) for slot in ('behind_liquid','interior','in_front'))
        plan=prepare_optical(CYLINDER,inserts=items,view=View((80,100)))
        roles=[layer.role for layer in plan.layers]
        self.assertLess(roles.index('insert_behind_liquid_behind_liquid'),roles.index('liquid_bulk'))
        self.assertLess(roles.index('liquid_surface'),roles.index('insert_interior_interior'))
        self.assertLess(roles.index('insert_interior_interior'),roles.index('liquid_front'))
        self.assertGreater(roles.index('insert_in_front_in_front'),roles.index('front_wall'))
        outside=Insert('outside',rectangle((1,30,12,190)),'334455')
        with self.assertRaisesRegex(ValueError,'outside explicit cavity'):prepare_optical(CYLINDER,inserts=(outside,))
        above=Insert('above',rectangle((40,-30,52,190)),'334455',above_mouth=True)
        prepare_optical(CYLINDER,inserts=(above,))
        with self.assertRaises(ValueError):prepare_optical(CYLINDER,inserts=(replace(above,above_mouth=False),))

    def test_insert_degenerate_crossing_unknown_and_duplicate_refuse(self):
        for factory in (lambda:Insert('bad',(('M',0,0),('L',10,10),('L',0,10),('L',10,0),('Z',)),'ABCDEF'),
            lambda:Insert('bad',(('M',0,0),('L',10,10)),'ABCDEF'),
            lambda:Insert('bad',(('M',0,0),('L',10,10)),None,None),
            lambda:Insert('bad',(('M',0,0),('L',10,10)),None,'ABCDEF',slot='automatic'),
            lambda:Insert('bad',(('M',0,0),('L',10,10)),None,'ABCDEF',width=True)):
            with self.assertRaises(ValueError):factory()
        item=Insert('electrode',rectangle((40,30,52,190)),'ABCDEF')
        with self.assertRaisesRegex(ValueError,'duplicate'):prepare_optical(CYLINDER,inserts=(item,item))
        star=[(40+20*cos(2*pi*i/5),60+20*sin(2*pi*i/5)) for i in (0,2,4,1,3)]
        with self.assertRaisesRegex(ValueError,'simple and convex'):
            Insert('star',(('M',*star[0]),*(('L',*p) for p in star[1:]),('Z',)),'ABCDEF')

    def test_filled_insert_requires_single_terminal_closure(self):
        # The vertex list is a valid strictly convex pentagon. Inserting Z in
        # its middle changes path semantics even though discarding both Z rows
        # would recover that same convex list.
        vertices=((40,50),(60,40),(80,50),(80,80),(40,80))
        commands=(('M',*vertices[0]),*(('L',*point) for point in vertices[1:]),('Z',))
        for points in (vertices,tuple(reversed(vertices))):
            valid=(('M',*points[0]),*(('L',*point) for point in points[1:]),('Z',))
            insert=Insert('valid',valid,'ABCDEF')
            plan=prepare_optical(CYLINDER,inserts=(insert,),view=View((80,100)))
            self.assertIn('insert_interior_valid',[layer.role for layer in plan.layers])
            compiled(plan)
        bad=(*commands[:3],('Z',),*commands[3:])
        for invalid in (bad,(*commands,('Z',)),(*commands,('L',50,65))):
            with self.subTest(commands=invalid),self.assertRaisesRegex(ValueError,'one closed convex polygon'):
                Insert('invalid',invalid,'ABCDEF')
        # This fix does not narrow the separate opaque stroke-path protocol.
        Insert('stroke_only',bad,None,'ABCDEF')

    def test_light_and_thickness_change_geometry_consistently(self):
        left=prepare_optical(CYLINDER,light=Light((-.6,-.8)))
        right=prepare_optical(CYLINDER,light=Light((.6,-.8)))
        def points(plan,role):return next(layer for layer in plan.layers if layer.role==role).commands
        self.assertGreater(points(right,'light_highlight')[0][1],points(left,'light_highlight')[0][1])
        self.assertEqual(points(left,'liquid_bulk'),points(right,'liquid_bulk'))
        thick=prepare_optical(Section('cylinder',(0,0,160,240),(16,0,144,218),.22))
        self.assertNotEqual(points(left,'bottom_thickness'),points(thick,'bottom_thickness'))
        self.assertNotEqual(left.source_sha256,thick.source_sha256)

    def test_budget_failures_before_canvas_and_rollback_existing_objects(self):
        for budget in (Budget(max_layers=2),Budget(max_commands=20),Budget(max_inserts=1)):
            items=() if budget.max_inserts>1 else (Insert('a',rectangle((40,30,50,100)),'ABCDEF'),Insert('b',rectangle((60,30,70,100)),'ABCDEF'))
            with self.assertRaisesRegex(ValueError,'budget'):prepare_optical(CYLINDER,budget=budget,inserts=items)
        canvas=Canvas(800,700);original=canvas.rect('user',5,5,20,20,'123456')
        before=original._element.xml
        plan=prepare_optical(CYLINDER,view=View((80,100)))
        real=canvas.path;count=[0]
        def fail_after_creation(*args,**kwargs):
            result=real(*args,**kwargs);count[0]+=1
            if count[0]==4:raise RuntimeError('injected draw failure')
            return result
        with patch.object(canvas,'path',side_effect=fail_after_creation),self.assertRaises(RuntimeError):
            emit_optical(canvas,'Optical',plan)
        self.assertEqual(len(canvas.slide.shapes),1);self.assertEqual(original._element.xml,before)
        with self.assertRaisesRegex(ValueError,'integrity'):emit_optical(canvas,'Bad',replace(plan,cost=(('layers',0),)))
        with self.assertRaisesRegex(ValueError,'integrity'):emit_optical(canvas,'Bad',replace(plan,section=WINDOW))
        self.assertEqual(len(canvas.slide.shapes),1)
        component=emit_optical(canvas,'Optical',plan)
        self.assertEqual(component.shape.name,'Optical');self.assertEqual(len(component.roles),len(plan.layers))

    def test_asymmetric_window_anchors_zero_meniscus_and_native_minimum(self):
        section=Section('window',(0,0,240,260),(20,16,206,239),0)
        plan=prepare_optical(section,liquid=Liquid(.7,meniscus=0),view=View((30,80)))
        self.assertEqual(dict(plan.anchors)['mouth'],(143,96))
        c=compiled(plan);xml_evidence(plan,'Optical',c.objects)
        # Fixed native viewport must not silently expand tiny fill geometry.
        with self.assertRaisesRegex(ValueError,'native viewport'):
            prepare_optical(WINDOW,liquid=Liquid(.00001))

    def test_three_complete_scientific_figures_two_variants_native_audit(self):
        from audit_pptx import audit
        values=cases();self.assertEqual(len(values),3)
        self.assertEqual([len(plans) for _,_,plans in values],[2,2,4])
        for name,scene,plans in values:
            c=SceneCompiler().compile(scene)
            self.assertGreater(sum(node['type']=='text' for node in scene['objects']),6)
            for identity,plan in plans:xml_evidence(plan,identity,c.objects)
            with tempfile.TemporaryDirectory() as directory:
                target=Path(directory)/(name+'.pptx');c.canvas.save(target)
                result=audit(target,require_native=True)
                self.assertEqual(result['errors'],[]);self.assertEqual(result['warnings'],[])
                self.assertEqual(result['media_files'],[])


if __name__=='__main__':unittest.main()
