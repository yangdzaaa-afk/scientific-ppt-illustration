# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Behavior checks for grouping, parameter validation and file protection."""
import sys
import getpass
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pptx import Presentation
from pptx_primitives import Canvas, native3d, project, paint, MATERIALS, radial_gradient


class PrimitivesTests(unittest.TestCase):
    def test_radial_gradient_keeps_native_focus_and_path_stops(self):
        c=Canvas()
        shape=c.ellipse('Sphere',0,0,50,50,radial_gradient(
            [(0,'FFFFFF',100),(45,'FFAA22',100),(100,'663300',100)],(.3,.2)))
        namespace='{http://schemas.openxmlformats.org/drawingml/2006/main}'
        path=shape._element.spPr.find(namespace+'gradFill/'+namespace+'path')
        self.assertEqual(path.get('path'),'circle')
        self.assertEqual(path.find(namespace+'fillToRect').get('l'),'30000')
        self.assertEqual(len(shape._element.spPr.findall('.//'+namespace+'gs')),3)

    def test_radial_gradient_rejects_invalid_focus(self):
        for focus in ((-.1,.2),(1.1,.5),(0,),(.5,.5,.5),(float('nan'),.5)):
            with self.subTest(focus=focus), self.assertRaises(ValueError):
                radial_gradient([(0,'FFFFFF',100),(100,'000000',100)],focus)

    def test_style_change_and_scaling_preserve_editable_hole_geometry(self):
        c=Canvas()
        shape=c.path('Reusable frame',[
            ('M',0,0),('L',200,0),('L',200,200),('L',0,200),('Z',),
            ('M',50,50),('L',50,150),('L',150,150),('L',150,50),('Z',),
        ],'AABBCC')
        namespace='{http://schemas.openxmlformats.org/drawingml/2006/main}'
        geometry=shape._element.spPr.find(namespace+'custGeom').xml
        shape_id=shape.shape_id
        paint(shape,MATERIALS['glass'],'556677')
        shape.width*=2
        shape.height*=2
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'restyled.pptx'
            c.save(path)
            restored=Presentation(path).slides[0].shapes[0]
            self.assertEqual(restored.shape_id,shape_id)
            self.assertEqual(restored._element.spPr.find(namespace+'custGeom').xml,geometry)
            self.assertIsNotNone(restored._element.spPr.find(namespace+'gradFill'))

    def test_invalid_3d_does_not_change_existing_shape(self):
        c = Canvas()
        shape = c.rect('Plate',10,10,100,200,'AABBCC')
        native3d(shape)
        before = shape._element.xml
        for params in ({'camera':'typo'}, {'material':'steel'}, {'light':'invalid'},
                       {'direction':'upper-left'}, {'rotation':(1,2)},
                       {'rotation':(0,float('nan'),0)}, {'depth':float('inf')},
                       {'bevel':(-1,2)}, {'extrusion_color':'bad'}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                native3d(shape,**params)
            self.assertEqual(shape._element.xml,before)

    def test_group_round_trip_preserves_children_geometry_and_order(self):
        c = Canvas()
        c.rect('Under',0,0,20,20,'FFFFFF')
        shapes = c.cylinder('Vessel',100,100,150,200,40,'DDEEFF','FFFFFF')
        c.rect('Over',400,0,20,20,'FFFFFF')
        bounds = [(s.left,s.top,s.width,s.height) for s in shapes]
        group = c.group('Vessel',reversed(shapes))
        self.assertEqual([s.name for s in c.slide.shapes],['Under','Vessel','Over'])
        self.assertEqual([(s.left,s.top,s.width,s.height) for s in group.shapes],bounds)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'grouped.pptx'
            c.save(path)
            restored = Presentation(path).slides[0].shapes
            self.assertEqual([s.name for s in restored],['Under','Vessel','Over'])
            self.assertEqual([s.name for s in restored[1].shapes],['Vessel / side','Vessel / cap'])
            self.assertEqual([(s.left,s.top,s.width,s.height) for s in restored[1].shapes],bounds)
            properties=Presentation(path).core_properties
            self.assertEqual(properties.author,getpass.getuser())
            self.assertEqual(properties.last_modified_by,getpass.getuser())
            self.assertEqual(properties.comments,'')

    def test_reject_non_contiguous_or_foreign_shapes_without_mutation(self):
        c = Canvas()
        a = c.rect('A',0,0,20,20,'FFFFFF')
        c.rect('Intervening',30,0,20,20,'FFFFFF')
        b = c.rect('B',60,0,20,20,'FFFFFF')
        before = c.slide._element.xml
        with self.assertRaises(ValueError):
            c.group('Would reorder',[a,b])
        other = Canvas().rect('Foreign',0,0,20,20,'FFFFFF')
        with self.assertRaises(ValueError):
            c.group('Wrong slide',[a,other])
        self.assertEqual(c.slide._element.xml,before)

    def test_save_refuses_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'existing.pptx'
            path.write_bytes(b'user original')
            with self.assertRaises(FileExistsError):
                Canvas().save(path)
            self.assertEqual(path.read_bytes(),b'user original')

    def test_invalid_geometry_does_not_create_shape(self):
        c = Canvas()
        for values in ((1,2,0,4), (1,float('nan'),3,4)):
            with self.assertRaises(ValueError):
                c.rect('Invalid',*values,'FFFFFF')
        with self.assertRaises(ValueError):
            c.path('Invalid',[('M',0,0),('L',float('inf'),1)],'FFFFFF')
        self.assertEqual(len(c.slide.shapes),0)
        with self.assertRaises(ValueError):
            project((0,0,0),scale=0)


if __name__ == '__main__':
    unittest.main()
