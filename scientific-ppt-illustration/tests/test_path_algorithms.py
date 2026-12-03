# SPDX-License-Identifier: MIT
"""Visible-width and bounded-error invariants for sampled native path helpers."""
from math import dist
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from path_algorithms import resample_polyline, simplify_polyline, variable_width_outline
from pptx_primitives import Canvas
from pptx import Presentation


def area(commands):
    points=[command[1:] for command in commands if command[0] in ('M','L')]
    return abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1]))/2)


class PathAlgorithmTests(unittest.TestCase):
    def test_resampling_follows_arc_length_and_keeps_endpoints(self):
        samples=resample_polyline(((0,0),(30,0),(30,40)),count=8)
        self.assertEqual(samples[0],(0,0));self.assertEqual(samples[-1],(30,40))
        self.assertEqual(samples[3],(30,0))
        self.assertTrue(all(abs(dist(a,b)-10)<1e-9 for a,b in zip(samples,samples[1:])))

    def test_simplification_keeps_turn_and_removes_subtolerance_noise(self):
        points=((0,0),(5,.02),(10,0),(10,10),(10.01,15),(10,20))
        simple=simplify_polyline(points,tolerance=.1)
        self.assertEqual(simple,((0,0),(10,0),(10,20)))
        self.assertEqual(points[0],simple[0]);self.assertEqual(points[-1],simple[-1])

    def test_straight_variable_width_has_trapezoid_area(self):
        outline=variable_width_outline(((0,0),(100,0)),(10,30))
        self.assertAlmostEqual(area(outline),2000)
        self.assertEqual(outline[0],('M',0,5))
        self.assertEqual(outline[-1],('Z',))
        self.assertIn(('L',100,15),outline)

    def test_callable_width_tapers_and_survives_native_save(self):
        outline=variable_width_outline(((0,0),(100,0)),lambda t:20*(1-t),samples=21)
        self.assertAlmostEqual(area(outline),1000)
        self.assertIn(('L',100,0),outline)
        canvas=Canvas();canvas.path('Tapered editable ribbon',outline,'729EB3')
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'ribbon.pptx';canvas.save(output)
            shape=Presentation(output).slides[0].shapes[0]
            self.assertEqual(shape.name,'Tapered editable ribbon')
            self.assertEqual(len(shape._element.xpath('.//a:blip')),0)
            self.assertEqual(len(shape._element.xpath('.//a:custGeom')),1)

    def test_invalid_inputs_widths_reversal_and_budget_are_rejected(self):
        for points in (((0,0),(0,0)),((0,0),),(('x',0),(1,0))):
            with self.assertRaises(ValueError):resample_polyline(points)
        for widths in (-1,(10,),lambda t:float('nan')):
            with self.assertRaises(ValueError):variable_width_outline(((0,0),(100,0)),widths)
        with self.assertRaises(ValueError):variable_width_outline(((0,0),(10,0),(0,0)),2)
        with self.assertRaises(ValueError):variable_width_outline(((0,0),(10,0)),2,samples=2000)
        with self.assertRaises(ValueError):simplify_polyline(((0,0),(1,0)),tolerance=-.1)


if __name__=='__main__':unittest.main()
