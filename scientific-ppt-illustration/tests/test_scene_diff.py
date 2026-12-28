# SPDX-License-Identifier: MIT
"""Behavioral scene/PPTX diff tests using retained baselines and edited copies."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from edit_native import N, patch_pptx, set_semantic_metadata
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_diff import (analyze_regeneration, compare_pptx, diff_scenes, main,
                        write_report)


def scene():
    return {'schema_version': 1, 'page': {'width': 800, 'height': 500},
            'parameters': {'w': 80, 'gap': 24, 'unused': 10},
            'style': {'fill': 'AABBCC'},
            'objects': [
                {'id': 'feed', 'type': 'rect', 'geometry': {'x': 20, 'y': 80, 'width': 'w', 'height': 30}},
                {'id': 'cell', 'type': 'ellipse', 'geometry': {'x': 260, 'y': 80, 'width': 50, 'height': 30}},
                {'id': 'label', 'type': 'text',
                 'geometry': {'x': 0, 'y': 0, 'width': 100, 'height': 20, 'text': 'w'},
                 'layout': {'target': 'feed', 'self_anchor': 'left', 'target_anchor': 'right', 'offset': ['gap', 0]}},
                {'id': 'assembly', 'type': 'group', 'transform': {'translate': [420, 70]},
                 'children': [
                     {'id': 'plate', 'type': 'rect', 'geometry': {'x': 0, 'y': 0, 'width': 100, 'height': 20},
                      'style': {'fill': '223344'}},
                     {'id': 'port', 'type': 'ellipse', 'geometry': {'x': 20, 'y': 30, 'width': 30, 'height': 30}}]},
                {'id': 'curve', 'type': 'path',
                 'geometry': {'commands': [['M', 20, 220], ['C', 60, 170, 120, 270, 160, 220], ['L', 160, 240], ['Z']]}},
                {'id': 'fixed', 'type': 'text', 'geometry': {'x': 420, 'y': 200, 'width': 160, 'height': 24, 'text': 'Manual caption'}}],
            'connections': [{'id': 'transfer', 'source': 'feed', 'target': 'cell'}]}


def shape(root, identity):
    # Test fixture lookup is metadata based, independent of display names.
    for node in root.xpath('.//p:sp | .//p:grpSp | .//p:cxnSp', namespaces=N):
        if node.xpath('./*/p:cNvPr/a:extLst/a:ext/*[contains(text(), $value)]',
                      namespaces=N, value='"scene_id": "' + identity + '"'):
            return node
    raise AssertionError(identity)


def rewrite(source, destination, mutation):
    with ZipFile(source) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    root = E.fromstring(parts['ppt/slides/slide1.xml'])
    mutation(root)
    parts['ppt/slides/slide1.xml'] = E.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
    with destination.open('xb') as handle, ZipFile(handle, 'w') as archive:
        for name, data in parts.items():
            archive.writestr(name, data)


class SceneDiffTests(unittest.TestCase):
    def test_ir_record_and_compiled_inputs_match_without_emission(self):
        original = scene()
        compiled = SceneCompiler().compile(original)
        before = deepcopy(original)
        with patch.object(SceneCompiler, 'compile', side_effect=AssertionError('must only prepare')):
            self.assertEqual(diff_scenes(original, compiled.record())['affected_ids'], [])
            self.assertEqual(diff_scenes(compiled, original)['changes'], [])
        self.assertEqual(original, before)

    def test_parameter_anchor_and_connector_effective_impact_is_bounded(self):
        a, b = scene(), scene()
        b['parameters']['w'] = 110
        report = diff_scenes(a, b)
        self.assertEqual(report['affected_ids'], ['feed', 'label', 'transfer'])
        self.assertNotIn('fixed', report['dependency_candidates'])
        # Literal text equal to a parameter name is never a parameter reference.
        label = next(row for row in report['changes'] if row['scene_id'] == 'label')
        self.assertNotIn('w', label['parameters_before'])
        self.assertTrue(any(e['kind'] == 'layout' for e in report['dependency_edges']))
        b = scene()
        b['parameters']['unused'] = 21
        self.assertEqual(diff_scenes(a, b)['affected_ids'], [])

    def test_transitive_parameter_usage_and_same_value_dependency_change(self):
        a, b = scene(), scene()
        for value in (a, b):
            value['parameters'].update(raw=40, w='raw * 2', alternate=80)
        b['parameters']['raw'] = 45
        report = diff_scenes(a, b)
        feed = next(row for row in report['changes'] if row['scene_id'] == 'feed')
        self.assertEqual(feed['parameters_after'], ['raw', 'w'])
        b = deepcopy(a)
        b['objects'][0]['geometry']['width'] = 'alternate'
        report = diff_scenes(a, b)
        self.assertEqual(report['affected_ids'], [])
        self.assertIn('parameter_dependencies', report['changes'][0]['categories'])

    def test_rich_text_only_tracks_numeric_run_slots(self):
        a = scene()
        a['parameters'].update(Arial=12, FFFFFF=20, nominal=10, size='nominal * 2', opacity=90)
        obj = a['objects'][-1]
        obj['geometry'].update(text='A w', runs=[
            {'text': 'A ', 'font_name': 'Liberation Serif', 'color': '123ABC', 'size': 'size'},
            {'text': 'w', 'font_name': 'Arial', 'color': 'FFFFFF', 'alpha': 'opacity'}])
        b = deepcopy(a)
        b['parameters'].update(Arial=13, FFFFFF=21)
        self.assertEqual(diff_scenes(a, b)['changes'], [])
        b['parameters'].update(nominal=12, opacity=65)
        r = diff_scenes(a, b)
        self.assertEqual(r['affected_ids'], ['fixed'])
        self.assertEqual(r['changes'][0]['parameters_after'], ['nominal', 'opacity', 'size'])

    def test_groups_style_overrides_transform_and_replacement_closure(self):
        a, b = scene(), scene()
        b['objects'][3]['style'] = {'fill': 'F0E0D0'}
        report = diff_scenes(a, b)
        self.assertEqual(report['affected_ids'], ['port'])
        b = scene()
        b['objects'][3]['transform']['translate'][0] += 20
        self.assertEqual(diff_scenes(a, b)['affected_ids'], ['assembly', 'plate', 'port'])
        b = scene()
        b['objects'][3]['children'][0]['geometry']['width'] = 120
        report = diff_scenes(a, b)
        self.assertEqual(report['affected_ids'], ['assembly', 'plate'])
        self.assertEqual(report['replacement_ids'], ['assembly', 'plate', 'port'])

    def test_added_removed_type_order_and_page_changes(self):
        a, b = scene(), scene()
        b['objects'][0]['type'] = 'ellipse'
        report = diff_scenes(a, b)
        # Site 3 has different meanings on a rectangle and an ellipse.
        self.assertEqual(report['affected_ids'], ['feed', 'transfer'])
        self.assertIn('type', next(c for c in report['changes'] if c['scene_id'] == 'feed')['categories'])
        b = scene()
        removed = b['objects'].pop()
        b['objects'].append({**removed, 'id': 'new_label'})
        self.assertEqual(diff_scenes(a, b)['affected_ids'], ['fixed', 'new_label'])
        b = scene()
        b['objects'][3]['children'].reverse()
        self.assertEqual(diff_scenes(a, b)['affected_ids'], ['assembly', 'plate', 'port'])
        b = scene()
        b['page']['width'] = 900
        report = diff_scenes(a, b)
        self.assertTrue(report['page_changed'])
        self.assertEqual(report['affected_ids'], report['base_ids'])

    def test_unused_typography_does_not_mark_geometric_shapes_affected(self):
        a, b = scene(), scene()
        b['style']['font_size'] = 25
        b['style']['text_color'] = 'FEDCBA'
        self.assertEqual(diff_scenes(a, b)['affected_ids'], ['fixed', 'label'])

    def test_svg_and_region_numeric_slots_exclude_literal_data_and_enums(self):
        a = scene()
        a['objects'].append({'id': 'svg', 'type': 'svg_path',
                             'geometry': {'d': 'M 0 0 Q 30 50 60 0', 'matrix': [1, 0, 0, 1, 'w', 300]}})
        b = deepcopy(a)
        b['parameters']['w'] = 90
        self.assertIn('svg', diff_scenes(a, b)['affected_ids'])
        try:
            import shapely  # noqa: F401
        except ImportError:
            self.skipTest('region subcase needs the geometry interpreter')
        a['parameters']['M'] = 10
        a['objects'].append({'id': 'region', 'type': 'region', 'geometry':
                             {'op': 'polygon', 'outer': [['M', 300], [50, 300], [50, 340], ['M', 340]]}})
        b = deepcopy(a)
        b['parameters']['M'] = 15
        report = diff_scenes(a, b)
        changed = next(r for r in report['changes'] if r['scene_id'] == 'region')
        self.assertIn('M', changed['parameters_before'])
        self.assertIn('region', report['affected_ids'])

    def test_bad_records_and_unbounded_or_opaque_inputs_are_rejected(self):
        record = SceneCompiler().compile(scene()).record()
        record['source_scene']['parameters']['w'] = 20
        with self.assertRaisesRegex(ValueError, 'source_sha256'):
            diff_scenes(record, scene())
        record = SceneCompiler().compile(scene()).record()
        del record['objects']['feed']
        with self.assertRaisesRegex(ValueError, 'object map'):
            diff_scenes(record, scene())
        bad = scene()
        bad['parameters']['w'] = 'w + 1'
        with self.assertRaisesRegex(ValueError, 'cyclic'):
            diff_scenes(bad, scene())
        registry = default_registry()
        registry.register('custom', lambda g, c: PreparedGeometry(object(), (0, 0, 20, 20)), lambda *a: None)
        bad['parameters'] = {}
        bad['objects'] = [{'id': 'custom', 'type': 'custom'}]
        bad['connections'] = []
        with self.assertRaisesRegex(ValueError, 'built-in'):
            diff_scenes(bad, bad, compiler=SceneCompiler(registry))


class PptxEditDetectionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source, self.edited = self.root / 'source.pptx', self.root / 'edited.pptx'
        self.compiled = SceneCompiler().compile(scene())
        self.compiled.canvas.save(self.source)
        self.original_bytes = self.source.read_bytes()

    def result(self):
        report = compare_pptx(self.source, self.edited)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        return {row['scene_id']: row for row in report['objects']}

    def test_xml_reserialization_and_native_id_renumbering_do_not_guess_identity(self):
        def mutate(root):
            for node in root.xpath('.//p:cNvPr', namespaces=N):
                node.set('id', str(int(node.get('id')) + 1000))
            for node in root.xpath('.//a:stCxn | .//a:endCxn', namespaces=N):
                node.set('id', str(int(node.get('id')) + 1000))
        rewrite(self.source, self.edited, mutate)
        self.assertEqual(compare_pptx(self.source, self.edited)['manual_change_ids'], [])

    def test_move_size_text_fill_and_rename_are_attached_to_scene_ids(self):
        patch_pptx(self.source, self.edited, [
            {'slide': 1, 'name': 'feed', 'fill_rgb': 'FFCC00'},
            {'slide': 1, 'name': 'fixed', 'text': 'User revised text'}])
        resized = self.root / 'resized.pptx'
        def mutate(root):
            offset = shape(root, 'feed').find('p:spPr/a:xfrm/a:off', N)
            offset.set('x', str(int(offset.get('x')) + 72000))
            offset.set('y', str(int(offset.get('y')) + 108000))
            shape(root, 'feed').find('p:spPr/a:xfrm/a:ext', N).set('cx', '1000000')
            shape(root, 'feed').find('p:nvSpPr/p:cNvPr', N).set('name', 'User name unrelated to ID')
        rewrite(self.edited, resized, mutate)
        self.edited = resized
        rows = self.result()
        self.assertTrue({'move', 'size', 'explicit_fill', 'name'} <= set(rows['feed']['fields']))
        self.assertIn('text', rows['fixed']['fields'])
        self.assertEqual(rows['cell']['status'], 'unchanged')
        self.assertEqual(rows['feed']['before'][0]['scene_id'], rows['feed']['after'][0]['scene_id'])

    def test_group_motion_marks_children_even_with_unchanged_local_bounds(self):
        patch_pptx(self.source, self.edited, [{'slide': 1, 'name': 'assembly', 'move_mm': [4, 0]}])
        rows = self.result()
        for identity in ('plate', 'port'):
            self.assertEqual(rows[identity]['before'][0]['snapshot']['bounds_emu'],
                             rows[identity]['after'][0]['snapshot']['bounds_emu'])
            self.assertIn('ancestor_transform', rows[identity]['fields'])
            self.assertEqual(rows[identity]['inverse_geometry'], 'unsupported')

    def test_local_path_and_3d_override_are_detected_without_parameter_recovery(self):
        def mutate(root):
            point = shape(root, 'curve').find('.//a:cubicBezTo/a:pt', N)
            point.set('x', str(int(point.get('x')) + 777))
            E.SubElement(shape(root, 'feed').find('p:spPr', N), '{' + N['a'] + '}sp3d', extrusionH='123456')
        rewrite(self.source, self.edited, mutate)
        rows = self.result()
        self.assertIn('local_geometry_override', rows['curve']['fields'])
        self.assertIn('native3d_override', rows['feed']['fields'])
        self.assertEqual(rows['curve']['inverse_geometry'], 'unsupported')

    def test_gradient_fill_change_and_connector_attachment_change_are_not_missed(self):
        def mutate(root):
            properties = shape(root, 'feed').find('p:spPr', N)
            properties.remove(properties.find('a:solidFill', N))
            E.SubElement(properties, '{' + N['a'] + '}gradFill', rotWithShape='1')
            shape(root, 'transfer').find('p:nvCxnSpPr/p:cNvCxnSpPr/a:stCxn', N).set('idx', '2')
        rewrite(self.source, self.edited, mutate)
        rows = self.result()
        self.assertIn('explicit_fill', rows['feed']['fields'])
        self.assertIn('attachments', rows['transfer']['fields'])

    def test_missing_duplicate_and_changed_provenance_are_unresolved(self):
        def mutate(root):
            removed = shape(root, 'fixed')
            removed.getparent().remove(removed)
            duplicate = deepcopy(shape(root, 'feed'))
            duplicate.find('p:nvSpPr/p:cNvPr', N).set('id', '999')
            root.find('p:cSld/p:spTree', N).append(duplicate)
            set_semantic_metadata(shape(root, 'cell'), {'scene_id': 'cell', 'source_sha256': 'f' * 64, 'scene_type': 'ellipse'})
        rewrite(self.source, self.edited, mutate)
        rows = self.result()
        self.assertEqual(rows['fixed']['status'], 'missing')
        self.assertEqual(rows['feed']['status'], 'ambiguous')
        self.assertEqual(rows['cell']['status'], 'provenance_mismatch')
        self.assertEqual(len(rows['feed']['after']), 2)

    def test_identity_metadata_removal_never_falls_back_to_name_or_shape_id(self):
        def mutate(root):
            set_semantic_metadata(shape(root, 'feed'), {})
        rewrite(self.source, self.edited, mutate)
        report = compare_pptx(self.source, self.edited)
        self.assertEqual(next(r for r in report['objects'] if r['scene_id'] == 'feed')['status'], 'missing')
        self.assertTrue(report['unidentified_edited_shapes'])

    def test_non_scene_identity_properties_are_retained_in_change_detection(self):
        def mutate(root):
            shape(root, 'feed').find('p:nvSpPr/p:cNvPr', N).set('hidden', '1')
        rewrite(self.source, self.edited, mutate)
        self.assertIn('unsupported_identity_properties', self.result()['feed']['fields'])

    def test_scene_required_identity_missing_from_baseline_stays_unresolved(self):
        self.edited.write_bytes(self.original_bytes)
        report = compare_pptx(self.source, self.edited, scene_ids=['missing-from-baseline'])
        row = next(r for r in report['objects'] if r['scene_id'] == 'missing-from-baseline')
        self.assertEqual(row['status'], 'missing_baseline_identity')

    def test_regeneration_scope_reports_manual_edits_and_group_collateral(self):
        patch_pptx(self.source, self.edited, [
            {'slide': 1, 'name': 'feed', 'fill_rgb': 'FFAABB'},
            {'slide': 1, 'name': 'fixed', 'text': 'Preserve this manual caption'}])
        revised = scene()
        revised['parameters']['w'] = 100
        full = analyze_regeneration(scene(), revised, self.source, self.edited)
        self.assertEqual({r['scene_id'] for r in full['overwrite_risks']}, {'feed', 'fixed'})
        bounded = analyze_regeneration(scene(), revised, self.source, self.edited, scope='affected_objects')
        self.assertEqual([r['scene_id'] for r in bounded['overwrite_risks']], ['feed'])
        self.assertEqual([r['scene_id'] for r in bounded['manual_changes_outside_scope']], ['fixed'])
        self.assertTrue(bounded['has_conflicts'])

    def test_hash_mismatch_or_concurrent_file_change_refuses_a_result(self):
        self.edited.write_bytes(self.original_bytes)
        with self.assertRaisesRegex(ValueError, 'expected SHA-256'):
            compare_pptx(self.source, self.edited, expected_source_sha256='0' * 64)
        actual = hashlib.sha256(self.original_bytes).hexdigest()
        with patch('scene_diff._file_hash', side_effect=[actual, actual, '0' * 64]):
            with self.assertRaisesRegex(ValueError, 'changed during comparison'):
                compare_pptx(self.source, self.edited)

    def test_package_changes_outside_shapes_remain_visible_for_review(self):
        with ZipFile(self.source) as archive:
            parts = {name: archive.read(name) for name in archive.namelist()}
        parts['docProps/core.xml'] = parts['docProps/core.xml'].replace(b'</cp:coreProperties>', b'<!--changed--></cp:coreProperties>')
        with ZipFile(self.edited, 'w') as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
        report = analyze_regeneration(scene(), scene(), self.source, self.edited)
        self.assertEqual(report['manual_edits']['manual_change_ids'], [])
        self.assertEqual(report['manual_edits']['unanalyzed_changed_parts'], ['docProps/core.xml'])
        self.assertTrue(report['has_conflicts'])

    def test_slide_background_is_unreconciled_even_when_all_shapes_match(self):
        def mutate(root):
            background = E.Element('{' + N['p'] + '}bg')
            properties = E.SubElement(background, '{' + N['p'] + '}bgPr')
            fill = E.SubElement(properties, '{' + N['a'] + '}solidFill')
            E.SubElement(fill, '{' + N['a'] + '}srgbClr', val='FFEEDD')
            root.find('p:cSld', N).insert(0, background)
        rewrite(self.source, self.edited, mutate)
        report = analyze_regeneration(scene(), scene(), self.source, self.edited)
        self.assertEqual(report['manual_edits']['manual_change_ids'], [])
        self.assertEqual(report['manual_edits']['unanalyzed_slide_contexts'], ['ppt/slides/slide1.xml'])
        self.assertTrue(report['has_conflicts'])

    def test_deleted_unknown_baseline_shapes_still_require_review(self):
        cases = (
            ('unidentified', {}, 'unidentified_source_shapes'),
            ('invalid-provenance', {'scene_id': 'baseline-extra', 'source_sha256': 'invalid',
                                    'scene_type': 'rect'}, 'unidentified_source_shapes'),
            ('foreign', {'scene_id': 'baseline-extra', 'source_sha256': 'f' * 64,
                         'scene_type': 'rect'}, 'foreign_source_shapes'),
        )
        # The edited copy retains only the original compiler output: the extra
        # baseline shape was manually deleted without changing known objects.
        self.edited.write_bytes(self.original_bytes)
        for name, metadata, source_key in cases:
            baseline = self.root / (name + '-baseline.pptx')
            def mutate(root):
                extra = deepcopy(shape(root, 'feed'))
                identity = extra.find('p:nvSpPr/p:cNvPr', N)
                identity.set('id', '999')
                identity.set('name', 'Baseline extra')
                set_semantic_metadata(extra, metadata)
                root.find('p:cSld/p:spTree', N).append(extra)
            rewrite(self.source, baseline, mutate)
            for scope in ('full_scene', 'affected_objects'):
                with self.subTest(identity=name, scope=scope):
                    report = analyze_regeneration(scene(), scene(), baseline, self.edited, scope=scope)
                    manual = report['manual_edits']
                    self.assertEqual(manual['manual_change_ids'], [])
                    self.assertEqual(manual['changed_package_parts'], ['ppt/slides/slide1.xml'])
                    self.assertEqual(manual['unanalyzed_slide_contexts'], [])
                    self.assertEqual(manual['unanalyzed_changed_parts'], [])
                    self.assertTrue(report['has_conflicts'])
                    self.assertTrue(report['unidentified_shapes_require_review'])
                    self.assertEqual(manual[source_key][0]['shape_id'], 999)
                    self.assertEqual(manual['unidentified_edited_shapes'], [])
                    self.assertEqual(manual['foreign_edited_shapes'], [])

    def test_new_tagged_child_of_replaced_group_is_an_overwrite_risk(self):
        def mutate(root):
            child = deepcopy(shape(root, 'plate'))
            child.find('p:nvSpPr/p:cNvPr', N).set('id', '999')
            set_semantic_metadata(child, {'scene_id': 'user-child', 'source_sha256': self.compiled.source_sha256,
                                         'scene_type': 'rect'})
            shape(root, 'assembly').append(child)
        rewrite(self.source, self.edited, mutate)
        revised = scene()
        revised['objects'][3]['children'][0]['geometry']['width'] = 120
        report = analyze_regeneration(scene(), revised, self.source, self.edited, scope='affected_objects')
        self.assertIn('user-child', {r['scene_id'] for r in report['overwrite_risks']})
        self.assertNotIn('user-child', report['replacement_ids'])

    def test_unidentified_ancestor_is_uncertainty_not_a_guessed_motion(self):
        def mutate(root):
            set_semantic_metadata(shape(root, 'assembly'), {})
        rewrite(self.source, self.edited, mutate)
        rows = self.result()
        self.assertEqual(rows['plate']['status'], 'unresolved_hierarchy')
        self.assertIn('ancestor_identity_unresolved', rows['plate']['fields'])

    def test_report_publication_loses_output_race_without_replacing_file(self):
        output = self.root / 'raced.json'
        real_link = __import__('os').link
        def race(temporary, destination):
            destination.write_text('user data')
            real_link(temporary, destination)
        with patch('scene_diff.os.link', side_effect=race):
            with self.assertRaises(FileExistsError):
                write_report(output, {'new': 'report'})
        self.assertEqual(output.read_text(), 'user data')
        self.assertEqual(list(self.root.glob('.raced.json.*')), [])

    def test_cli_report_is_new_atomic_and_input_bound(self):
        self.edited.write_bytes(self.original_bytes)
        base, revised = self.root / 'base.json', self.root / 'revised.json'
        base.write_text(json.dumps(self.compiled.record()))
        revised.write_text(json.dumps(scene()))
        output = self.root / 'report.json'
        argv = ['analyze', '--base-scene', str(base), '--revised-scene', str(revised),
                '--source-pptx', str(self.source), '--edited-pptx', str(self.edited), '--report', str(output)]
        main(argv)
        report = json.loads(output.read_text())
        self.assertFalse(report['has_conflicts'])
        self.assertEqual(len(report['input_files']), 4)
        before = output.read_bytes()
        with self.assertRaises(FileExistsError):
            main(argv)
        self.assertEqual(output.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, 'must not be an input'):
            main(argv[:-1] + [str(base)])
        missing = self.root / 'not-published.json'
        with self.assertRaisesRegex(ValueError, 'changed before report'):
            write_report(missing, {}, input_hashes=[(base, '0' * 64)])
        self.assertFalse(missing.exists())
        self.assertEqual(list(self.root.glob('.not-published.json.*')), [])

    def test_scene_and_pptx_cli_modes_and_duplicate_json_validation(self):
        self.edited.write_bytes(self.original_bytes)
        a, b = self.root / 'a.json', self.root / 'b.json'
        a.write_text(json.dumps(scene()))
        b.write_text(json.dumps(scene()))
        main(['scene', '--base-scene', str(a), '--revised-scene', str(b), '--report', str(self.root / 'scene.json')])
        main(['pptx', '--source-pptx', str(self.source), '--edited-pptx', str(self.edited), '--report', str(self.root / 'pptx.json')])
        a.write_text('{"schema_version":1,"schema_version":1}')
        with self.assertRaisesRegex(ValueError, 'duplicate JSON'):
            main(['scene', '--base-scene', str(a), '--revised-scene', str(b), '--report', str(self.root / 'bad.json')])
        self.assertFalse((self.root / 'bad.json').exists())


if __name__ == '__main__':
    unittest.main()
