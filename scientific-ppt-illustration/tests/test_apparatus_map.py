# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

from pptx import Presentation
from pptx.dml.color import RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from apparatus_map import TAG, build_map, move_part, read_map
from pptx_primitives import U


def example():
    return {
        'schema': 'apparatus-map-v1', 'sha256': '1'*64, 'width': 860, 'height': 480,
        'nodes': [
            dict(id='s', label='分离器', box=[630, 100, 140, 70], shape='roundRect'),
            dict(id='p', label='泵', box=[45, 100, 110, 70], shape='ellipse'),
            dict(id='k', label='K', box=[300, 65, 100, 145], shape='diamond'),
            dict(id='aux', label='T', box=[300, 240, 100, 50]),
        ],
        'links': [
            {'id': 'feed', 'from': 'p', 'to': 's'},
            {'id': 'back', 'from': 's', 'to': 'p', 'role': 'recycle', 'color': '116699',
             'source_port': 'bottom', 'target_port': 'bottom', 'via': [[700, 380], [100, 380]]},
            {'id': 'note', 'from': 'k', 'to': 'aux', 'role': 'leader'},
        ]
    }


def by_name(deck):
    return {shape.name: shape for shape in deck.slides[0].shapes}


def vertices(shape):
    return [(round((shape.left+int(p.get('x')))/U, 4),
             round((shape.top+int(p.get('y')))/U, 4))
            for p in shape._element.xpath('p:spPr/a:custGeom/a:pathLst/a:path/*/a:pt')]


class MapTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source, self.edit, self.result, self.next = [
            Path(folder.name)/(name+'.pptx') for name in ('source', 'edit', 'result', 'next')]

    def test_edit_and_reopen_twice_preserving_handwork(self):
        report = build_map(example(), self.source)
        self.assertEqual(json.loads(json.dumps(report['map'])), read_map(self.source))
        deck = Presentation(self.source)
        shapes = by_name(deck)
        self.assertEqual(vertices(shapes['feed'])[0], (155, 135))
        self.assertTrue(any(y < 65 or y > 210 for x, y in vertices(shapes['feed'])))
        self.assertEqual(shapes['note']._element.xpath('.//a:tailEnd/@type'), ['none'])
        shapes['k'].text = 'New K'
        shapes['p'].text = '循环泵'
        shapes['k'].fill.solid()
        shapes['k'].fill.fore_color.rgb = RGBColor(39, 40, 41)
        shapes['back'].line.color.rgb = RGBColor(90, 110, 130)
        deck.slides.add_slide(deck.slide_layouts[6])
        deck.save(self.edit)
        raw = self.edit.read_bytes()
        old = by_name(Presentation(self.edit))
        report = move_part(self.edit, self.result, '循环泵', dx=60)
        self.assertEqual(report['changed'], ['p', 'feed', 'back'])
        self.assertEqual(self.edit.read_bytes(), raw)
        with ZipFile(self.edit) as a, ZipFile(self.result) as b:
            self.assertEqual(a.namelist(), b.namelist())
            for part in a.namelist():
                if part != 'ppt/slides/slide1.xml':
                    self.assertEqual(a.read(part), b.read(part))
        new = by_name(Presentation(self.result))
        for name in ('s', 'k', 'aux', 'note'):
            self.assertEqual(old[name]._element.xml, new[name]._element.xml)
        self.assertEqual(new['p'].left, old['p'].left+60*U)
        self.assertEqual(vertices(new['back']), [(700, 170), (700, 380), (160, 380), (160, 170)])
        self.assertEqual(new['back'].line.color.rgb, RGBColor(90, 110, 130))
        self.assertEqual(report['map']['links'][1]['to'], 'p')
        self.assertEqual(report['map']['links'][1]['target_port'], 'bottom')
        self.assertEqual(new['back']._element.xpath('.//a:tailEnd/@type'), ['triangle'])
        self.assertEqual(read_map(self.result), report['map'])
        move_part(self.result, self.next, 'p', direction='down')
        self.assertGreater(read_map(self.next)['nodes'][1]['box'][1], 100)
        self.assertEqual(read_map(self.next)['links'][1]['role'], 'recycle')

    def test_return_is_an_open_freeform_not_an_auto_routed_connector(self):
        # Attached connectors may display as a single straight segment despite
        # exact bend coordinates in the XML. Keep both bends in an open shape.
        build_map(example(), self.source)
        move_part(self.source, self.result, 'p', dx=45)
        for file, x in ((self.source, 100), (self.result, 145)):
            deck = Presentation(file)
            shape = by_name(deck)['back']
            self.assertEqual(shape._element.tag.split('}')[-1], 'sp')
            self.assertEqual(vertices(shape), [(700, 170), (700, 380), (x, 380), (x, 170)])
            self.assertEqual(shape._element.xpath('.//a:path/@fill'), ['none'])
            self.assertFalse(shape._element.xpath('.//a:close'))
            self.assertEqual(shape._element.xpath('.//a:headEnd/@type'), ['none'])
            self.assertEqual(shape._element.xpath('.//a:tailEnd/@type'), ['triangle'])
            self.assertEqual(shape._element.xpath('.//a:tailEnd/@w'), ['lg'])
            self.assertEqual(shape._element.xpath('.//a:tailEnd/@len'), ['lg'])

    def test_avoid_new_obstacle_keep_ports(self):
        build_map(example(), self.source)
        move_part(self.source, self.edit, 'p', dx=420)
        shapes = by_name(Presentation(self.edit))
        self.assertEqual(vertices(shapes['feed']), [(575, 135), (630, 135)])
        move_part(self.edit, self.result, 'p', dx=-400, dy=5)
        pts = vertices(by_name(Presentation(self.result))['feed'])
        self.assertEqual(pts[0], (175, 140))
        self.assertEqual(pts[-1], (630, 135))
        for (x, y), (xx, yy) in zip(pts, pts[1:]):
            self.assertTrue(x == xx or y == yy)
            self.assertTrue(max(x, xx) <= 300 or min(x, xx) >= 400 or
                            max(y, yy) <= 65 or min(y, yy) >= 210)

    def test_refuse_stale_or_ambiguous_and_no_overwrite(self):
        build_map(example(), self.source)
        for change in ('position', 'direction', 'label', 'geometry', 'id', 'binding'):
            with self.subTest(change=change):
                deck = Presentation(self.source)
                shapes = by_name(deck)
                edge = shapes['back']._element
                if change == 'position':
                    shapes['p'].left += U
                elif change == 'direction':
                    edge.xpath('.//a:tailEnd')[0].set('type', 'none')
                elif change == 'label':
                    shapes['s'].text = '泵'
                elif change == 'geometry':
                    edge.xpath('.//a:lnTo/a:pt')[0].set('y', '20')
                elif change == 'id':
                    shapes['aux'].name = 'p'
                else:
                    metadata = deck.slides[0]._element.find('.//'+TAG)
                    payload = json.loads(metadata.text)
                    payload['map']['links'][1]['target_port'] = 'left'
                    metadata.text = json.dumps(payload)
                deck.save(self.edit)
                with self.assertRaises(ValueError):
                    move_part(self.edit, self.result, '泵', dx=5)
                self.assertFalse(self.result.exists())
        old = self.source.read_bytes()
        with self.assertRaises(ValueError):
            move_part(self.source, self.source, 'p', dx=10)
        self.assertEqual(old, self.source.read_bytes())

    def test_invalid_geometry_input(self):
        for patch in ({'box': [-1, 1, 4, 10]}, {'box': [12, 7, 0, 34]}, {'stroke': 'bad'},
                      {'id': 'p'}, {'shape': 'invalid'}, {'font_pt': float('nan')}):
            spec = example()
            spec['nodes'][0].update(patch)
            with self.assertRaises(ValueError):
                build_map(spec, self.source)
            self.assertFalse(self.source.exists())
        build_map(example(), self.source)
        for args in ({'dx': True}, {'dx': 280}, {'dy': -120}, {'dy': float('inf')},
                     {'dx': 0}, {'dx': 1, 'direction': 'right'}):
            with self.assertRaises(ValueError):
                move_part(self.source, self.result, 'p', **args)
            self.assertFalse(self.result.exists())
        Presentation().save(self.result)
        self.assertIsNone(read_map(self.result))

    def test_internal_detail_motion_and_binding(self):
        spec = example()
        spec['nodes'][1]['details'] = [
            dict(id='level', fill='9DB1CE', points=[[.3, .7], [.7, .7], [.5, .85]]),
            dict(id='tick', points=[[.4, .15], [.6, .15]], stroke='5970F0', width_pt=1.4)]
        spec['nodes'][0]['details'] = [dict(id='bar', points=[[.3, .2], [.8, .2]])]
        build_map(spec, self.source)
        deck = Presentation(self.source)
        before = by_name(deck)
        self.assertEqual(len(before['level']._element.xpath('.//a:close')), 1)
        self.assertFalse(before['tick']._element.xpath('.//a:close'))
        before['level'].fill.fore_color.rgb = RGBColor(70, 21, 154)
        deck.save(self.edit)
        report = move_part(self.edit, self.result, 'p', dx=18.25, dy=4)
        self.assertEqual(report['changed'], ['p', 'level', 'tick', 'feed', 'back'])
        self.assertEqual(read_map(self.result), report['map'])
        after = by_name(Presentation(self.result))
        self.assertEqual(after['level'].fill.fore_color.rgb, RGBColor(70, 21, 154))
        self.assertEqual(before['bar']._element.xml, after['bar']._element.xml)
        for name in ('level', 'tick'):
            self.assertEqual(after[name].left-before[name].left, 18.25*U)
            self.assertEqual(after[name].top-before[name].top, 4*U)
        before['tick'].name = 'different'
        deck.save(self.edit)
        with self.assertRaises(ValueError):
            move_part(self.edit, self.next, 'p', dx=18)
        self.assertFalse(self.next.exists())

    def test_invalid_detail(self):
        for item in (dict(id='p', points=[[0, 0], [1, 1]]),
                     dict(id='x', points=[[0, 0], [1, 1]], fill='123456'),
                     dict(id='x', points=[[0, 1], [2, 3]])):
            spec = example()
            spec['nodes'][0]['details'] = [item]
            with self.assertRaises(ValueError):
                build_map(spec, self.source)
            self.assertFalse(self.source.exists())
