# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Geometry/assembly behavior, including low-fill and true-hole invariants."""
import sys
import tempfile
import unittest
from pathlib import Path
from pptx import Presentation

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import Canvas,U
from scientific_components import (Component,align_component,attached_connector,
    axis_positions,interdigitated,plate_profile,transparent_vessel)


class ComponentTests(unittest.TestCase):
    def test_plate_holes_are_opposite_winding_and_survive_style(self):
        path=plate_profile(100,160,round_holes=((15,15,5),(85,145,5)),window=(30,40,40,80))
        self.assertEqual(sum(p[0]=='M' for p in path),4)
        self.assertEqual(sum(p[0]=='Z' for p in path),4)
        # Explicit rectangle directions differ; round holes have negative y
        # derivative on the first segment, opposite to outside in screen y.
        self.assertEqual(path[1],('L',100,0))
        start=next(i for i,p in enumerate(path) if p==('M',20,15))
        self.assertLess(path[start+1][2],15)
        c=Canvas();s=c.path('frame',path,'AABBCC')
        geom=s._element.spPr.custGeom.xml
        s.width=round(s.width*1.2)
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'saved.pptx';c.save(f)
            self.assertEqual(Presentation(f).slides[0].shapes[0]._element.spPr.custGeom.xml,geom)

    def test_invalid_and_overlapping_apertures_rejected(self):
        for args in ({'round_holes':((4,4,5),)},
                     {'round_holes':((20,20,10),(25,20,10))},
                     {'round_holes':((25,30,10),),'window':(30,20,40,40)}):
            with self.assertRaises(ValueError):plate_profile(100,100,**args)

    def test_axis_positions_spacing_and_anchor_alignment(self):
        points=axis_positions((1,2,3),(0,0,5),4,12)
        self.assertEqual(points,[(1,2,3),(1,2,15),(1,2,27),(1,2,39)])
        c=Canvas();shape=c.rect('part',20,30,50,60,'ABCDEF')
        part=align_component(Component(shape,{'in':(20,60),'out':(70,60)}),'in',(100,200))
        self.assertEqual((shape.left,shape.top),(100*U,170*U))
        self.assertEqual(part.point('out'),(150,200))

    def test_vessel_low_fill_and_layer_order(self):
        for level in (0,.001,.5,1):
            c=Canvas();part=transparent_vessel(c,'cell',10,100,150,200,level=level,
                electrodes=(('working',.5,10,20,150,'223344'),))
            names=[s.name for s in part.shape.shapes]
            self.assertLess(names.index('cell / rear wall / side'),names.index('cell / working'))
            self.assertLess(names.index('cell / working'),names.index('cell / front wall / side'))
            if level:
                self.assertLess(names.index('cell / liquid / side'),names.index('cell / working'))
                liquid=next(s for s in part.shape.shapes if s.name=='cell / liquid / side')
                self.assertGreater(liquid.height,0)
        c=Canvas()
        with self.assertRaises(ValueError):transparent_vessel(c,'bad',0,0,9,100)
        self.assertEqual(len(c.slide.shapes),0)

    def test_comb_gap_validation_and_semantic_groups(self):
        c=Canvas()
        with self.assertRaises(ValueError):interdigitated(c,'bad',0,0,pitch=20,tooth_width=9,gap=3)
        self.assertEqual(len(c.slide.shapes),0)
        result=interdigitated(c,'sensor',10,20,teeth=4,pitch=28,tooth_width=8,gap=5)
        self.assertEqual(len(result.shape.shapes),2)
        self.assertEqual([len(g.shapes) for g in result.shape.shapes],[5,5])

    def test_liquid_projection_ratio_is_independent_of_level(self):
        for level in (.001,.2,.6,1):
            c=Canvas();part=transparent_vessel(c,'cell',10,100,150,200,level=level)
            cap=next(s for s in part.shape.shapes if s.name=='cell / liquid / cap')
            self.assertAlmostEqual(cap.height/cap.width,.24,places=5)
            # Surface stays between the projected mouth and projected base,
            # including a thin but nonzero liquid layer at low fill.
            self.assertGreaterEqual(cap.top,round((100-18)*U))
            self.assertLessEqual(cap.top+cap.height,round((300+18)*U))

    def test_connector_sites_and_target_ids_roundtrip(self):
        c=Canvas();a=c.rect('A',10,10,30,40,'AABBCC');b=c.rect('B',100,10,30,40,'AABBCC')
        before=len(c.slide.shapes)
        for invalid in (1.0,True,-1,4):
            with self.assertRaises(ValueError):attached_connector(c,'invalid',a,b,source_site=invalid)
        self.assertEqual(len(c.slide.shapes),before)
        line=attached_connector(c,'relation',a,b)
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'relation.pptx';c.save(f)
            line=Presentation(f).slides[0].shapes[2]
            self.assertEqual(line._element.xpath('p:nvCxnSpPr/p:cNvCxnSpPr/a:stCxn')[0].get('id'),str(a.shape_id))


if __name__=='__main__':unittest.main()
