# SPDX-License-Identifier: MIT
"""Explicit save acceptance cannot launder unknown identities or stale evidence."""
from copy import deepcopy
import json
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from edit_native import N, META_NS, _identity, _load, _shapes, patch_pptx
from scene_compiler import SceneCompiler
from scene_diff import _digest, _file_hash
from scene_versions import (inspect_save, validate_acceptance, migration_dry_run,
                            runtime_manifest, main)


def fixture_scene():
    return {'schema_version': 1, 'page': {'width': 500, 'height': 350}, 'objects': [
        {'id': 'body', 'type': 'rect', 'geometry': {'x': 30, 'y': 50, 'width': 90, 'height': 60},
         'style': {'fill': '7289AB'}},
        {'id': 'label', 'type': 'text', 'geometry': {'x': 30, 'y': 20, 'width': 180, 'height': 22, 'text': 'Accepted state'}},
        {'id': 'curve', 'type': 'path', 'geometry': {'commands': [['M', 170, 100], ['L', 220, 80], ['L', 210, 150], ['Z']]}},
        {'id': 'assembly', 'type': 'group', 'children': [
            {'id': 'child', 'type': 'ellipse', 'geometry': {'x': 300, 'y': 100, 'width': 30, 'height': 30}}]}]}


def rewrite(source, output, mutation):
    _, infos, members, comment, slides = _load(source)
    shapes = {row['metadata'].get('scene_id'): node for _, _, root in slides for row, node in _shapes(root)}
    mutation(members, slides, shapes)
    for _, part, root in slides:
        members[part] = E.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)
    with output.open('xb') as handle, ZipFile(handle, 'w') as archive:
        archive.comment = comment
        by_name = {info.filename: info for info in infos}
        for name, content in members.items():
            archive.writestr(by_name.get(name, name), content)


class SaveInspectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.before, self.after = self.root / 'before.pptx', self.root / 'after.pptx'
        compiled = SceneCompiler().compile(fixture_scene())
        self.sha = compiled.source_sha256
        self.ids = list(compiled.objects)
        compiled.canvas.save(self.before)
        self.original = self.before.read_bytes()

    def inspect(self, after=None):
        return inspect_save(self.before, after or self.after, self.sha, self.ids)

    def accept_all(self, report):
        return validate_acceptance(report, [row['token'] for row in report['review_items']])

    def test_empty_terminal_addition_and_removal_require_explicit_tokens(self):
        def mutation(members, slides, shapes):
            E.SubElement(shapes['body'].find('p:txBody/a:p', N), '{' + N['a'] + '}endParaRPr')
        rewrite(self.before, self.after, mutation)
        for source, target in ((self.before, self.after), (self.after, self.before)):
            with self.subTest(direction=source.name):
                report = inspect_save(source, target, self.sha, self.ids)
                self.assertEqual(report['status'], 'review_required')
                self.assertTrue(report['review_items'])
                self.assertTrue(all(row['known_normalization'] for row in report['review_items']))
                self.assertFalse(validate_acceptance(report, [])['accepted'])
                self.assertTrue(self.accept_all(report)['accepted'])
                self.assertEqual(report, json.loads(json.dumps(report)))
        self.assertEqual(self.before.read_bytes(), self.original)

    def test_formatted_terminal_and_extra_comment_are_never_known_normalization(self):
        for mode in ('formatted', 'comment'):
            output = self.root / (mode + '.pptx')
            def mutation(members, slides, shapes):
                terminal = E.SubElement(shapes['body'].find('p:txBody/a:p', N), '{' + N['a'] + '}endParaRPr')
                if mode == 'formatted':
                    terminal.set('sz', '2300')
                else:
                    shapes['body'].append(E.Comment('Unmodeled user extension evidence'))
            rewrite(self.before, output, mutation)
            report = self.inspect(output)
            self.assertFalse(any(row['known_normalization'] for row in report['review_items']))
            self.assertTrue(self.accept_all(report)['accepted'])
            self.assertTrue(any(row['evidence'].get('xml_differences') for row in report['review_items']))

    def test_core_and_thumbnail_are_only_accepted_as_individual_parts(self):
        for part in ('docProps/core.xml', 'docProps/thumbnail.jpeg'):
            output = self.root / (part.rsplit('/', 1)[-1] + '.pptx')
            def mutation(members, slides, shapes):
                if part.endswith('.xml'):
                    root = E.fromstring(members[part])
                    root.set('reviewed-save', 'specific change')
                    members[part] = E.tostring(root)
                else:
                    members[part] += b'changed thumbnail fixture'
            rewrite(self.before, output, mutation)
            report = self.inspect(output)
            row = next(row for row in report['review_items'] if row['part'] == part)
            self.assertFalse(row['known_normalization'])
            self.assertFalse(validate_acceptance(report, [])['accepted'])
            self.assertTrue(self.accept_all(report)['accepted'])

    def test_theme_and_slide_context_unknown_changes_remain_reviewable_evidence(self):
        for mode in ('theme', 'slide_context'):
            output = self.root / (mode + '.pptx')
            def mutation(members, slides, shapes):
                if mode == 'theme':
                    root = E.fromstring(members['ppt/theme/theme1.xml'])
                    root.set('name', 'User theme override')
                    members['ppt/theme/theme1.xml'] = E.tostring(root)
                else:
                    slides[0][2].set('showMasterSp', '0')
            rewrite(self.before, output, mutation)
            report = self.inspect(output)
            self.assertFalse(report['refusals'])
            self.assertTrue(any(row['classification'] == 'package_context_review' for row in report['review_items']))
            self.assertTrue(self.accept_all(report)['accepted'])

    def test_zip_metadata_and_unindexed_raw_package_changes_need_explicit_review(self):
        for mode in ('zip_comment', 'zip_member_time', 'trailing_bytes'):
            output = self.root / (mode + '.pptx')
            if mode == 'trailing_bytes':
                output.write_bytes(self.original + b'raw container evidence')
            else:
                with ZipFile(self.before) as source, output.open('xb') as handle, ZipFile(handle, 'w') as target:
                    target.comment = b'explicit container comment' if mode == 'zip_comment' else source.comment
                    for info in source.infolist():
                        if mode == 'zip_member_time':
                            info.date_time = (2024, 2, 3, 4, 5, 6)
                        target.writestr(info, source.read(info.filename))
            report = self.inspect(output)
            self.assertEqual(report['status'], 'review_required')
            self.assertTrue(any(row['kind'] == 'package_metadata' for row in report['review_items']))
            self.assertFalse(validate_acceptance(report, [])['accepted'])
            self.assertTrue(self.accept_all(report)['accepted'])

    def test_richtext_group_and_path_fields_are_explicit_overrides(self):
        for mode in ('richtext', 'group', 'path'):
            output = self.root / (mode + '.pptx')
            def mutation(members, slides, shapes):
                if mode == 'richtext':
                    paragraph = shapes['label'].find('p:txBody/a:p', N)
                    paragraph.append(deepcopy(paragraph.find('a:r', N)))
                elif mode == 'group':
                    shapes['assembly'].find('p:grpSpPr/a:xfrm/a:off', N).set('x', '1200000')
                else:
                    shapes['curve'].find('.//a:pt', N).set('x', '1')
            rewrite(self.before, output, mutation)
            report = self.inspect(output)
            fields = [row['field'] for row in report['review_items'] if row['kind'] == 'shape_field']
            self.assertIn({'richtext': 'text_encoding', 'group': 'transform_encoding', 'path': 'local_geometry_override'}[mode], fields)
            self.assertTrue(self.accept_all(report)['accepted'])

    def test_foreign_unknown_and_duplicate_identities_are_hard_refusals(self):
        for mode in ('foreign', 'unknown', 'duplicate', 'extra'):
            output = self.root / (mode + '.pptx')
            def mutation(members, slides, shapes):
                node = shapes['body']
                metadata = _identity(node).find('.//{' + META_NS + '}metadata')
                if mode in ('foreign', 'extra'):
                    value = json.loads(metadata.text)
                    value['source_sha256' if mode == 'foreign' else 'scene_id'] = ('f' * 64 if mode == 'foreign' else 'invented')
                    metadata.text = json.dumps(value)
                elif mode == 'unknown':
                    metadata.getparent().remove(metadata)
                else:
                    copy = deepcopy(node)
                    _identity(copy).set('id', '999')
                    node.getparent().append(copy)
            rewrite(self.before, output, mutation)
            report = self.inspect(output)
            self.assertEqual(report['status'], 'refused')
            self.assertFalse(self.accept_all(report)['accepted'])
        self.assertEqual(self.before.read_bytes(), self.original)

    def test_missing_resources_relationship_references_and_content_types_refuse(self):
        for mode in ('target', 'reference', 'content_type'):
            output = self.root / (mode + '.pptx')
            def mutation(members, slides, shapes):
                if mode == 'target':
                    del members['ppt/theme/theme1.xml']
                elif mode == 'reference':
                    E.SubElement(shapes['body'], '{urn:example}evidence').set('{' + N['r'] + '}id', 'rIdMissing')
                else:
                    members['unregistered.payload'] = b'no content type'
            rewrite(self.before, output, mutation)
            report = self.inspect(output)
            self.assertTrue(report['resource_probes']['after']['errors'])
            self.assertFalse(self.accept_all(report)['accepted'])

    def test_known_xml_part_content_type_must_match_its_root(self):
        for part in ('ppt/slides/slide1.xml', 'ppt/presentation.xml', 'ppt/theme/theme1.xml'):
            output = self.root / (Path(part).stem + '-wrong-type.pptx')
            def mutation(members, slides, shapes):
                types = E.fromstring(members['[Content_Types].xml'])
                next(node for node in types if node.get('PartName') == '/' + part).set('ContentType', 'text/plain')
                members['[Content_Types].xml'] = E.tostring(types)
            rewrite(self.before, output, mutation)
            report = self.inspect(output)
            with self.subTest(part=part):
                self.assertTrue(any(row['reason'] == 'content_type_root_mismatch'
                                    for row in report['resource_probes']['after']['errors']))
                self.assertFalse(self.accept_all(report)['accepted'])

    def test_uninventoried_shape_containers_and_duplicate_provenance_refuse(self):
        for mode in ('missing_native_identity', 'unsupported_container', 'duplicate_metadata', 'duplicate_json_key'):
            output = self.root / (mode + '.pptx')
            def mutation(members, slides, shapes):
                identity = _identity(shapes['body'])
                if mode == 'missing_native_identity':
                    identity.getparent().remove(identity)
                elif mode == 'unsupported_container':
                    E.SubElement(slides[0][2].find('p:cSld/p:spTree', N), '{urn:unknown}nativeObject')
                elif mode == 'duplicate_metadata':
                    extension = identity.find('a:extLst/a:ext', N)
                    extension.getparent().append(deepcopy(extension))
                else:
                    metadata = identity.find('.//{' + META_NS + '}metadata')
                    metadata.text = metadata.text[:-1] + ', "scene_id": "body"}'
            rewrite(self.before, output, mutation)
            report = self.inspect(output)
            self.assertEqual(report['status'], 'refused')
            self.assertFalse(self.accept_all(report)['accepted'])

    def test_tampered_report_stale_file_and_unknown_tokens_fail_without_writes(self):
        patch_pptx(self.before, self.after, [{'slide': 1, 'name': 'body', 'move_mm': [1, 2]}])
        report = self.inspect()
        for forged in (False, True):
            tampered = deepcopy(report)
            tampered['review_items'][0]['classification'] = 'known_normalization'
            if forged:
                tampered.pop('report_sha256')
                tampered['report_sha256'] = _digest(tampered)
            result = self.accept_all(tampered)
            self.assertFalse(result['accepted'])
        self.assertFalse(validate_acceptance(report, ['global-ignore-context'])['accepted'])
        self.assertFalse(validate_acceptance(report, [report['review_items'][0]['token']] * 2)['accepted'])
        self.after.write_bytes(self.after.read_bytes() + b'concurrent save')
        self.assertFalse(self.accept_all(report)['accepted'])
        self.assertEqual(self.before.read_bytes(), self.original)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ['after.pptx', 'before.pptx'])

    def test_deterministic_roundtrip_json_and_hash_preconditions(self):
        patch_pptx(self.before, self.after, [{'slide': 1, 'name': 'body', 'move_mm': [1, 2]}])
        a, b = self.inspect(), self.inspect()
        self.assertEqual(a, b)
        self.assertTrue(self.accept_all(json.loads(json.dumps(a)))['accepted'])
        for key in ('expected_before_sha256', 'expected_after_sha256'):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                inspect_save(self.before, self.after, self.sha, self.ids, **{key: '0' * 64})
        self.assertEqual(self.before.read_bytes(), self.original)

    def test_cli_rejects_existing_report_and_keeps_inputs(self):
        self.after.write_bytes(self.original)
        target = self.root / 'report.json'
        command = ['inspect-save', '--before', str(self.before), '--after', str(self.after),
                   '--scene-sha256', self.sha, '--report', str(target)]
        for identity in self.ids:
            command += ['--scene-id', identity]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(command), 0)
        original_report = target.read_bytes()
        with self.assertRaises((ValueError, FileExistsError)):
            main(command)
        self.assertEqual(target.read_bytes(), original_report)
        self.assertEqual(self.before.read_bytes(), self.original)

    @unittest.skipUnless(os.environ.get('SCENE_SAVE_BEFORE') and os.environ.get('SCENE_SAVE_AFTER')
                         and os.environ.get('SCENE_SAVE_SCENE_SHA') and os.environ.get('SCENE_SAVE_IDS'),
                         'explicit real PowerPoint before/after fixture paths not supplied')
    def test_optional_real_powerpoint_saved_fixture_is_hash_bound(self):
        before, after = Path(os.environ['SCENE_SAVE_BEFORE']), Path(os.environ['SCENE_SAVE_AFTER'])
        hashes = [_file_hash(path) for path in (before, after)]
        report = inspect_save(before, after, os.environ['SCENE_SAVE_SCENE_SHA'],
                              os.environ['SCENE_SAVE_IDS'].split(','),
                              expected_before_sha256=hashes[0], expected_after_sha256=hashes[1])
        self.assertTrue(report['review_items'] or report['status'] == 'unchanged')
        self.assertEqual([_file_hash(path) for path in (before, after)], hashes)
        self.assertEqual(self.accept_all(report)['accepted'], not report['refusals'])


class MigrationDryRunTests(unittest.TestCase):
    def test_bundle_version_state_adapter_keeps_hash_changes_explicit(self):
        before = {'schema_version': 1, 'policy': 'accepted-scene-baseline-v1',
                  'classifier': 'pptx-save-classifier-v1', 'runtime_sha256': {'scene_diff.py': '0' * 64}}
        self.assertEqual(migration_dry_run(before, before)['status'], 'compatible')
        after = deepcopy(before)
        after['runtime_sha256']['scene_diff.py'] = '1' * 64
        report = migration_dry_run(before, after)
        self.assertEqual(report['status'], 'explicit_accept_needed')
        self.assertEqual(report['changed_files'], ['scene_diff.py'])

    def test_optional_dependency_versions_add_change_and_removal_require_acceptance(self):
        for mode in ('add', 'change', 'remove'):
            recorded, current = runtime_manifest(), runtime_manifest()
            if mode != 'add':
                recorded['dependencies'] = {'python': 'CPython 3.12.14', 'lxml': '6.1.3', 'python-pptx': '1.0.2'}
            if mode != 'remove':
                current['dependencies'] = {'python': 'CPython 3.12.14', 'lxml': '6.1.4', 'python-pptx': '1.0.2'}
            report = migration_dry_run(recorded, current)
            self.assertEqual(report['status'], 'explicit_accept_needed')
            self.assertTrue(any(row['field'] == 'dependencies' for row in report['changes']))


    def test_compatible_manifest_and_json_roundtrip_have_no_changes(self):
        manifest = runtime_manifest()
        for recorded in (manifest, json.loads(json.dumps(manifest))):
            report = migration_dry_run(recorded)
            self.assertEqual(report['status'], 'compatible')
            self.assertFalse(report['writes_performed'])

    def test_policy_classifier_runtime_and_file_changes_require_explicit_acceptance(self):
        for field in ('policy', 'classifier_version', 'runtime_versions', 'runtime_hashes'):
            manifest = runtime_manifest()
            if field == 'runtime_versions':
                manifest[field]['python'] = '3.11.0'
            elif field == 'runtime_hashes':
                manifest[field]['scene_diff.py'] = '0' * 64
            else:
                manifest[field] += '-previous'
            original = deepcopy(manifest)
            report = migration_dry_run(manifest)
            self.assertEqual(report['status'], 'explicit_accept_needed')
            self.assertEqual(manifest, original)
            self.assertTrue(report['changes'])

    def test_schema_missing_file_and_invalid_hash_cannot_be_accepted(self):
        for mode in ('old_schema', 'future_schema', 'missing_file', 'invalid_hash'):
            manifest, current = runtime_manifest(), runtime_manifest()
            if mode in ('old_schema', 'future_schema'):
                manifest['schema_version'] = 0 if mode == 'old_schema' else 99
            elif mode == 'missing_file':
                del current['runtime_hashes']['scene_diff.py']
            else:
                manifest['runtime_hashes']['scene_diff.py'] = 'not-a-hash'
            self.assertEqual(migration_dry_run(manifest, current)['status'], 'refused')


if __name__ == '__main__':
    unittest.main()
