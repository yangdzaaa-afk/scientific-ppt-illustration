# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Persistence and input atomicity for native guides, strokes and effects.

PowerPoint's rendering and actual handle movement are deliberately separate
integration checks; python-pptx reopening alone cannot establish those facts.
"""
from pathlib import Path
import sys
import tempfile
import unittest

from lxml import etree
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from advanced_drawingml import adjustable_frame, set_effects, set_stroke
from audit_pptx import audit
from native3d import native3d
from pptx_primitives import Canvas, gradient, paint

NS = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}


class AdvancedDrawingMLTests(unittest.TestCase):
    def test_frame_retains_adjustable_hole_and_connection_sites_after_reopen(self):
        canvas = Canvas(640, 360)
        frame = adjustable_frame(canvas, 'Cell / gasket', 45, 50, 240, 160,
                                 wall_fraction=.12, fill='A7C4CC')
        # Change the actual adjustable parameter, then restyle and resize;
        # there is no bitmap substitute or regenerated fixed inner polygon.
        geometry = frame._element.spPr.find('a:custGeom', NS)
        geometry.find('a:avLst/a:gd', NS).set('fmla', 'val 22000')
        paint(frame, ('C3D8DD', 80), '526976')
        frame.width *= 2
        native3d(frame, depth=5, bevel=(0, 0))
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'editable-frame.pptx'
            canvas.save(target)
            saved = Presentation(target).slides[0].shapes[0]
            self.assertEqual(saved.name, 'Cell / gasket')
            self.assertEqual(saved.width, frame.width)
            custom = saved._element.spPr.find('a:custGeom', NS)
            self.assertIsNone(saved._element.spPr.find('a:prstGeom', NS))
            self.assertEqual(custom.find('a:avLst/a:gd', NS).get('fmla'), 'val 22000')
            handle = custom.find('a:ahLst/a:ahXY', NS)
            self.assertEqual(handle.get('gdRefX'), 'wallAdj')
            self.assertIsNotNone(handle.find('a:pos', NS))
            self.assertEqual(len(custom.findall('a:cxnLst/a:cxn', NS)), 4)
            path = custom.find('a:pathLst/a:path', NS)
            self.assertEqual(len(path.findall('a:moveTo', NS)), 2)
            self.assertEqual(len(path.findall('a:close', NS)), 2)
            self.assertIsNotNone(saved._element.spPr.find('a:sp3d', NS))
            self.assertEqual(audit(target, require_native=True)['errors'], [])

    def test_invalid_frame_does_not_add_partial_shapes(self):
        cases = ({'wall_fraction': .01}, {'wall_fraction': .46},
                 {'wall_fraction': float('nan')}, {'wall_fraction': True},
                 {'w': 0}, {'fill': 'bad-color'},
                 {'stroke': gradient([(0, 'FFFFFF', 50), (100, '000000', float('nan'))])})
        for changes in cases:
            with self.subTest(changes=changes):
                canvas = Canvas()
                options = dict(x=20, y=30, w=160, h=100)
                options.update(changes)
                with self.assertRaises(ValueError):
                    adjustable_frame(canvas, 'Invalid frame', **options)
                self.assertEqual(len(canvas.slide.shapes), 0)

    def test_stroke_keeps_fill_and_3d_and_reopens_as_formatted_line(self):
        canvas = Canvas()
        shape = canvas.rect('Pipe', 30, 40, 180, 90, 'A7C4CC')
        native3d(shape, depth=9, bevel=(2, 1))
        original_fill = etree.tostring(shape._element.spPr.find('a:solidFill', NS))
        original_3d = etree.tostring(shape._element.spPr.find('a:sp3d', NS))
        self.assertIs(set_stroke(shape, ('526976', 65), width=1.75,
                                 cap='round', join='bevel', dash='dashDot',
                                 compound='dbl', tail='triangle', tail_width='lg'), shape)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'line.pptx'; canvas.save(target)
            restored = Presentation(target).slides[0].shapes[0]
            self.assertAlmostEqual(restored.line.width.pt, 1.75)
            self.assertEqual(str(restored.line.color.rgb), '526976')
            line = restored._element.spPr.find('a:ln', NS)
            self.assertEqual(line.get('cap'), 'rnd')
            self.assertEqual(line.get('cmpd'), 'dbl')
            self.assertEqual(line.find('a:tailEnd', NS).get('type'), 'triangle')
            self.assertEqual(line.find('a:solidFill/a:srgbClr/a:alpha', NS).get('val'), '65000')
            self.assertEqual(etree.tostring(restored._element.spPr.find('a:solidFill', NS)), original_fill)
            self.assertEqual(etree.tostring(restored._element.spPr.find('a:sp3d', NS)), original_3d)
            self.assertEqual(audit(target, require_native=True)['errors'], [])

    def test_invalid_stroke_and_effects_preserve_entire_shape(self):
        canvas = Canvas(); shape = canvas.rect('Protected', 20, 20, 100, 80, 'AABBCC')
        native3d(shape, depth=5)
        set_effects(shape, shadow={'opacity': 20})
        set_stroke(shape, '334455', cap='square')
        before = etree.tostring(shape._element)
        strokes = ({'cap': 'circle'}, {'join': 'arc'}, {'dash': 'dots'},
                   {'head': 'fishhook'}, {'tail_length': 'huge'}, {'compound': 'double'},
                   {'width': -1}, {'width': float('inf')}, {'width': 2000},
                   {'color': ('AABBCC', 101)}, {'color': 'GGGGGG'})
        effects = ({'soft_edge': -1}, {'soft_edge': float('nan')},
                   {'shadow': {'angle': float('inf')}}, {'shadow': {'blur': -1}},
                   {'shadow': {'color': 'wrong'}}, {'shadow': {'opacity': 101}},
                   {'shadow': {'rotate_with_shape': 1}}, {'shadow': {'unsupported': True}},
                   {'glow': {'radius': -1}}, {'glow': {'opacity': float('nan')}})
        for options in strokes:
            with self.subTest(stroke=options), self.assertRaises(ValueError):
                set_stroke(shape, **options)
            self.assertEqual(etree.tostring(shape._element), before)
        for options in effects:
            with self.subTest(effects=options), self.assertRaises(ValueError):
                set_effects(shape, **options)
            self.assertEqual(etree.tostring(shape._element), before)

    def test_simple_effects_survive_paint_and_reopen_without_changing_3d(self):
        canvas = Canvas(); shape = canvas.rect('Membrane', 60, 60, 160, 90, 'AABBCC')
        native3d(shape, depth=4, bevel=(1, 1))
        original_3d = etree.tostring(shape._element.spPr.find('a:sp3d', NS))
        set_effects(shape, shadow={'blur': 4, 'distance': 2, 'angle': -45,
                                   'color': '223344', 'opacity': 18},
                    glow={'radius': 2, 'opacity': 12}, soft_edge=.5)
        paint(shape, 'CCDDEE', '557788')
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'effects.pptx'; canvas.save(target)
            restored = Presentation(target).slides[0].shapes[0]
            effects = restored._element.spPr.find('a:effectLst', NS)
            self.assertEqual([node.tag.rsplit('}', 1)[-1] for node in effects],
                             ['glow', 'outerShdw', 'softEdge'])
            self.assertEqual(effects.find('a:outerShdw', NS).get('blurRad'), str(4 * 12700))
            self.assertEqual(effects.find('a:outerShdw', NS).get('dir'), str(315 * 60000))
            self.assertEqual(etree.tostring(restored._element.spPr.find('a:sp3d', NS)), original_3d)
            self.assertEqual(audit(target, require_native=True)['errors'], [])
        set_effects(shape)
        self.assertEqual(len(shape._element.spPr.find('a:effectLst', NS)), 0)
        self.assertIsNotNone(shape._element.spPr.find('a:scene3d', NS))


if __name__ == '__main__':
    unittest.main()
