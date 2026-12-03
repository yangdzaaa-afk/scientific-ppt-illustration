# SPDX-License-Identifier: MIT
"""Strict changes stay visible; normalization requires an exact narrow rule."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from edit_native import N, _load, _shapes, patch_pptx
from scene_compiler import SceneCompiler
from scene_diff import compare_pptx


class PropertyClassificationTests(unittest.TestCase):
    def test_only_attribute_free_empty_terminal_run_is_known_normalization(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source.pptx'
            SceneCompiler().compile({'schema_version': 1, 'page': {'width': 400, 'height': 300},
                                     'objects': [{'id': 'body', 'type': 'rect',
                                                  'geometry': {'x': 50, 'y': 50, 'width': 100, 'height': 80}}]}).canvas.save(source)
            _, infos, members, _, slides = _load(source)
            shape = next(_shapes(slides[0][2]))[1]
            paragraph = shape.find('p:txBody/a:p', N)
            terminal = E.SubElement(paragraph, '{' + N['a'] + '}endParaRPr')
            for name, attributes, expected in (('empty', {}, 'known_normalization'),
                                                ('sized', {'sz': '4200'}, 'override_or_refuse')):
                terminal.attrib.clear()
                terminal.attrib.update(attributes)
                members[slides[0][1]] = E.tostring(slides[0][2])
                edited = root / (name + '.pptx')
                with ZipFile(edited, 'w') as archive:
                    for info in infos:
                        archive.writestr(info, members[info.filename])
                result = compare_pptx(source, edited)['objects'][0]
                self.assertEqual(result['status'], 'changed')
                self.assertIn('text_encoding', result['fields'])
                classification = next(row for row in result['field_classification'] if row['field'] == 'text_encoding')
                self.assertEqual(classification['class'], expected)

    def test_position_and_text_encoding_remain_distinct_from_substantive_rotation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, edited = root / 'source.pptx', root / 'edited.pptx'
            SceneCompiler().compile({'schema_version': 1, 'page': {'width': 400, 'height': 300},
                                     'objects': [{'id': 'label', 'type': 'text',
                                                  'geometry': {'x': 50, 'y': 50, 'width': 200, 'height': 30, 'text': 'Original'}}]}).canvas.save(source)
            patch_pptx(source, edited, [{'slide': 1, 'name': 'label', 'move_mm': [1, 2], 'text': 'User edit'}])
            result = compare_pptx(source, edited)['objects'][0]
            values = {row['field']: row['class'] for row in result['field_classification']}
            self.assertEqual(values['text_encoding'], 'coupled_encoding')
            self.assertEqual(values['transform_encoding'], 'coupled_encoding')
            self.assertEqual(values['text'], 'finite_property_candidate')
            _, infos, members, _, slides = _load(edited)
            next(_shapes(slides[0][2]))[1].find('p:spPr/a:xfrm', N).set('rot', '1200000')
            members[slides[0][1]] = E.tostring(slides[0][2])
            rotated = root / 'rotated.pptx'
            with ZipFile(rotated, 'w') as archive:
                for info in infos:
                    archive.writestr(info, members[info.filename])
            result = compare_pptx(edited, rotated)['objects'][0]
            classification = next(row for row in result['field_classification'] if row['field'] == 'transform_encoding')
            self.assertEqual(classification['class'], 'override_or_refuse')


if __name__ == '__main__':
    unittest.main()
