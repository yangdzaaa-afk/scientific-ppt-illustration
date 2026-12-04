# SPDX-License-Identifier: MIT
"""Native effect-only equivalence, admission guard, bounded replay and identity."""
from dataclasses import asdict, replace
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'examples'), str(ROOT / 'tests')]
from lxml import etree
from pptx import Presentation
from advanced_drawingml import set_effects
from planar_geometry import PolygonRegion
from planar_shadows import ShadowLight, ShadowBudget, emit_planar_shadows
from pptx_primitives import Canvas
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_shadow_feather import register_shadow_feather_scene
from shadow_feather import ShadowFeatherOptions, prepare_shadow_feather, emit_shadow_feather
from test_planar_shadows import plan, scene_geometry

HAS_SHAPELY = importlib.util.find_spec('shapely') is not None
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'


def hard(**kwargs):
    return plan(light=ShadowLight(((-.25, 1, -.25),)), **kwargs)


def feather(radius=1.2, **kwargs):
    return prepare_shadow_feather(hard(**kwargs), options=ShadowFeatherOptions(radius))


class ProtocolTests(unittest.TestCase):
    def test_options_and_explicit_registration(self):
        for value in (True, -1, 4.01, float('inf'), float('nan'), 1e-10):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ShadowFeatherOptions(value)
        for value in (.49, 1.01, True, float('nan')):
            with self.assertRaises(ValueError):
                ShadowFeatherOptions(min_core_area_fraction=value)
        for value in (0, 128, True, 1.5):
            with self.assertRaises(ValueError):
                ShadowFeatherOptions(max_effects=value)
        with self.assertRaises(ValueError):
            default_registry().get('shadow_feather')
        registry = register_shadow_feather_scene(default_registry(), PreparedGeometry)
        self.assertIsNotNone(registry.get('shadow_feather'))
        with self.assertRaises(ValueError):
            registry.get('planar_shadows')
        if not HAS_SHAPELY:
            with self.assertRaisesRegex(ImportError, 'Shapely'):
                SceneCompiler(registry=registry).compile(self.scene())

    @staticmethod
    def scene():
        geometry = scene_geometry()
        geometry['feather'] = {'radius_page_px':'radius'}
        return {'schema_version':1, 'parameters':{'radius':1.2},
                'page':{'width':1000, 'height':675},
                'objects':[{'id':'shadow', 'type':'shadow_feather', 'geometry':geometry}]}


@unittest.skipUnless(HAS_SHAPELY, 'optional Shapely geometry runtime')
class FeatherTests(unittest.TestCase):
    def test_zero_radius_exact_legacy_xml_and_multi_direction(self):
        p = plan()
        wrapped = prepare_shadow_feather(p)
        self.assertEqual(wrapped.effect_count, 0)
        self.assertEqual(wrapped.components, ())
        a, b = Canvas(), Canvas()
        emit_planar_shadows(a, 'Shadow', p)
        emit_shadow_feather(b, 'Shadow', wrapped)
        self.assertEqual(etree.tostring(a.slide._element), etree.tostring(b.slide._element))
        with self.assertRaisesRegex(ValueError, 'one directional'):
            prepare_shadow_feather(p, options=ShadowFeatherOptions(1.2))

    def test_saved_path_rgb_alpha_frame_equal_effect_only_and_reopen(self):
        baseline = hard()
        wrapped = prepare_shadow_feather(baseline, options=ShadowFeatherOptions(1.2))
        a, b = Canvas(), Canvas()
        ga = emit_planar_shadows(a, 'Shadow', baseline)
        gb = emit_shadow_feather(b, 'Shadow', wrapped)
        self.assertEqual((wrapped.shape_count, wrapped.path_commands),
                         (baseline.cost.shapes, baseline.cost.commands))
        self.assertEqual(wrapped.effect_count, len(gb.shapes))
        for sa, sb in zip(ga.shapes, gb.shapes):
            pa, pb = etree.fromstring(etree.tostring(sa._element.spPr)), etree.fromstring(etree.tostring(sb._element.spPr))
            effect = pb.find(A + 'effectLst/' + A + 'softEdge')
            self.assertEqual(int(effect.get('rad')), 12192)
            for pr in (pa, pb):
                for child in tuple(pr):
                    if child.tag == A + 'effectLst':
                        pr.remove(child)
            self.assertEqual(etree.tostring(pa), etree.tostring(pb))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'effect.pptx'; b.save(path)
            reopened = Presentation(path)
            self.assertEqual(etree.tostring(b.slide._element), etree.tostring(reopened.slides[0]._element))
            second = Path(directory) / 'resaved.pptx'; reopened.save(second)
            with ZipFile(path) as za, ZipFile(second) as zb:
                self.assertEqual(za.read('ppt/slides/slide1.xml'), zb.read('ppt/slides/slide1.xml'))

    def test_thin_component_rejection_not_silent_omission(self):
        thin = PolygonRegion(((-4, -.01), (4, -.01), (4, .01), (-4, .01)))
        with self.assertRaisesRegex(ValueError, 'erases|area loss'):
            feather(domain=thin)
        p = hard(domain=thin)
        self.assertTrue(p.layers)
        self.assertEqual(prepare_shadow_feather(p).baseline, p)

    def test_topology_area_guard_and_effect_budget(self):
        from planar_shadow_cases import cases, occluders
        from planar_shadows import prepare_planar_shadows
        for case in cases():
            p = prepare_planar_shadows(case['receiver'], case['domain'], occluders(case), case['camera'],
                                      light=ShadowLight((case['light'].directions[1],)), style=case['style'])
            wrapped = prepare_shadow_feather(p, options=ShadowFeatherOptions(1.2))
            self.assertEqual(len(wrapped.components), len(p.layers))
            self.assertTrue(all(x.core_area_fraction >= .5 for x in wrapped.components))
            if len(p.layers) > 1:
                with self.assertRaisesRegex(ValueError, 'effect budget'):
                    prepare_shadow_feather(p, options=ShadowFeatherOptions(1.2, max_effects=1))
            if 'perforated' in case['id']:
                with self.assertRaisesRegex(ValueError, 'area loss'):
                    prepare_shadow_feather(p, options=ShadowFeatherOptions(2.4))
        # The existing shape/command budget remains binding before effects.
        with self.assertRaisesRegex(ValueError, 'output budget'):
            hard(budget=ShadowBudget(max_shapes=1))

    def test_full_replay_before_canvas_and_corrupt_payloads(self):
        p = feather()
        variants = (replace(p, effect_count=0), replace(p, radius_emu=0),
                    replace(p, source_sha256='0' * 64), replace(p, components=()),
                    replace(p, baseline=replace(p.baseline, source_sha256='0' * 64)),
                    replace(p, baseline=replace(p.baseline, layers=p.baseline.layers * 2)),
                    replace(p, components=list(p.components)))
        for bad in variants:
            c = Canvas(); old = c.rect('User', 1, 2, 20, 30, '556677')
            xml = etree.tostring(c.slide._element)
            with self.subTest(bad=bad.source_sha256), patch.object(c, 'path') as spy:
                with self.assertRaises(ValueError):
                    emit_shadow_feather(c, 'Shadow', bad)
                spy.assert_not_called()
            self.assertEqual(etree.tostring(c.slide._element), xml)
            self.assertIs(c.slide.shapes[0]._element, old._element)

    def test_effect_failures_and_success_mutation_restore_every_old_identity(self):
        for fail in (False, True):
            c = Canvas()
            x = c.rect('Leaf', 5, 6, 30, 40, '123456')
            text = c.text('Text', 'Original', 10, 20, 200, 40)
            nested = c.group('Nested', [x, text])
            comment = etree.Comment('original comment')
            instruction = etree.ProcessingInstruction('original', 'value')
            nested._element.extend((comment, instruction))
            other = c.rect('Other', 70, 80, 30, 40, 'ABCDEF')
            outer = c.group('Outer', [nested, other])
            before = etree.tostring(c.slide._element)
            nodes = tuple(c.slide._element.iter())
            def mutation(shape, **kwargs):
                set_effects(shape, **kwargs)
                x.name = 'Mutated'
                text.text_frame.paragraphs[0].runs[0].text = 'Changed'
                outer._element.insert(2, other._element)
                nested._element.remove(text._element)
                comment.text = 'changed comment'
                instruction.target = 'changed'
                if fail:
                    raise RuntimeError('effect injected')
            with patch('shadow_feather.set_effects', side_effect=mutation):
                with self.assertRaises((ValueError, RuntimeError)):
                    emit_shadow_feather(c, 'Shadow', feather())
            self.assertEqual(before, etree.tostring(c.slide._element))
            self.assertEqual(nodes, tuple(c.slide._element.iter()))
            self.assertEqual(x.name, 'Leaf')
            self.assertEqual(text.text_frame.text, 'Original')
            x.name = 'Still editable'; self.assertEqual(x.name, 'Still editable')

    def test_native_path_group_failure_and_normal_append(self):
        for method in ('path', 'group'):
            c = Canvas(); old = c.rect('User', 1, 2, 20, 30, '556677')
            before = etree.tostring(c.slide._element)
            original = getattr(c, method)
            def fail(*args, **kwargs):
                original(*args, **kwargs)
                raise RuntimeError('canvas failure')
            with patch.object(c, method, side_effect=fail), self.assertRaises(RuntimeError):
                emit_shadow_feather(c, 'Shadow', feather())
            self.assertEqual(before, etree.tostring(c.slide._element))
            self.assertIs(c.slide.shapes[0]._element, old._element)
        result = emit_shadow_feather(c, 'Shadow', feather())
        self.assertIs(c.slide.shapes[0]._element, old._element)
        self.assertIs(c.slide.shapes[1]._element, result._element)

    def test_scene_numeric_page_radius_cost_and_unknown_fields(self):
        registry = register_shadow_feather_scene(default_registry(), PreparedGeometry)
        compiler = SceneCompiler(registry=registry)
        scene = ProtocolTests.scene()
        result = compiler.compile(scene)
        effect = result.canvas.slide._element.find('.//' + A + 'softEdge')
        self.assertEqual(effect.get('rad'), '12192')
        scene['objects'][0]['transform'] = {'translate':[10, 5], 'scale':2}
        scaled = compiler.compile(scene)
        effect_scaled = scaled.canvas.slide._element.find('.//' + A + 'softEdge')
        self.assertEqual(effect_scaled.get('rad'), '12192')
        with self.assertRaisesRegex(ValueError, 'budget'):
            SceneCompiler(registry=registry, max_shapes=1).compile(scene)
        scene['objects'][0]['geometry']['feather']['blur'] = 1
        with self.assertRaises(ValueError):
            compiler.compile(scene)

    def test_scene_registered_guard_cannot_be_lowered(self):
        registry = register_shadow_feather_scene(default_registry(), PreparedGeometry,
            options=ShadowFeatherOptions(min_core_area_fraction=.8))
        scene = ProtocolTests.scene()
        scene['objects'][0]['geometry']['feather']['min_core_area_fraction'] = .5
        with self.assertRaisesRegex(ValueError, 'cannot lower'):
            SceneCompiler(registry=registry).compile(scene)


if __name__ == '__main__':
    unittest.main()
