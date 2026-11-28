# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Reusable native contours retain their topology through local transforms."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx import Presentation
from pptx_primitives import Canvas, transform_path


FRAME=[
    ('M',0,0),('L',100,0),('L',100,100),('L',0,100),('Z',),
    ('M',20,20),('L',20,80),('L',80,80),('L',80,20),('Z',),
]


def contour_areas(commands):
    contours=[]
    for op,*values in commands:
        if op=='M': points=[tuple(values)]
        elif op=='L': points.append(tuple(values))
        elif op=='Z':
            contours.append(sum(x1*y2-x2*y1 for (x1,y1),(x2,y2)
                                in zip(points,points[1:]+points[:1]))/2)
    return contours


class PathTransformTests(unittest.TestCase):
    def test_scales_control_points_and_translates_without_changing_source(self):
        commands=[['M',1,2],['Q',3,4,5,6],['C',7,8,9,10,11,12],['Z']]
        before=copy.deepcopy(commands)
        result=transform_path(commands,origin=(10,20),scale=(2,3))
        self.assertEqual(result,[('M',12,26),('Q',16,32,20,38),
                                 ('C',24,44,28,50,32,56),('Z',)])
        self.assertEqual(commands,before)
        self.assertEqual(transform_path([('M',1,2)],scale=2),[('M',2,4)])

    def test_positive_rotation_is_clockwise_before_translation(self):
        result=transform_path([('M',1,0),('L',0,1)],origin=(10,20),scale=2,rotation=90)
        for command,expected in zip(result,[(10,22),(8,20)]):
            self.assertAlmostEqual(command[1],expected[0])
            self.assertAlmostEqual(command[2],expected[1])

    def test_mirroring_reverses_both_contours_and_keeps_hole_relationship(self):
        source=contour_areas(FRAME)
        transformed=transform_path(FRAME,scale=(-2,3),origin=(200,30),rotation=35)
        actual=contour_areas(transformed)
        self.assertEqual([c[0] for c in transformed],[c[0] for c in FRAME])
        for before,after in zip(source,actual):
            self.assertAlmostEqual(after,-6*before)
        self.assertLess(actual[0]*actual[1],0)

    def test_invalid_transform_or_commands_are_rejected(self):
        for options in ({'scale':0},{'scale':(1,0)},{'scale':float('nan')},
                        {'scale':(1,float('inf'))},{'scale':(1,2,3)},
                        {'scale':True},{'origin':(1,)},{'origin':(1,float('nan'))},
                        {'rotation':float('inf')}):
            with self.subTest(options=options),self.assertRaises(ValueError):
                transform_path(FRAME,**options)
        for commands in ([],[('L',0,0)],[('M',0,0),('Q',1,2)],
                         [('M',float('nan'),0)],[('M',0,0),('X',1,2)]):
            with self.subTest(commands=commands),self.assertRaises(ValueError):
                transform_path(commands)

    def test_native_shape_round_trip_keeps_curve_and_subpath_counts(self):
        commands=[('M',0,0),('Q',20,0,40,20),('C',60,40,40,60,0,60),
                  ('L',0,0),('Z',),('M',10,20),('L',10,40),('L',20,40),
                  ('L',20,20),('Z',)]
        c=Canvas()
        transformed=transform_path(commands,origin=(100,100),scale=2,rotation=15)
        c.path('Editable transformed component',transformed,'C5E5EA','4A6870')
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'transformed.pptx'
            c.save(path)
            shapes=Presentation(path).slides[0].shapes
            self.assertEqual(len(shapes),1)
            self.assertEqual(shapes[0].name,'Editable transformed component')
            geometry=shapes[0]._element.spPr.xpath('a:custGeom/a:pathLst/a:path')
            self.assertEqual(len(geometry),1)
            self.assertEqual([node.tag.rsplit('}',1)[-1] for node in geometry[0]],
                             ['moveTo','quadBezTo','cubicBezTo','lnTo','close',
                              'moveTo','lnTo','lnTo','lnTo','close'])


if __name__=='__main__':
    unittest.main()
