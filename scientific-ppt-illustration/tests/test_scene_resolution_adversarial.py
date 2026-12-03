# SPDX-License-Identifier: MIT
"""Independent failure probes for finite four-value conflict resolution.

All fixtures are generated here or by the public fixture helpers.  XML edits
simulate user edits; no test claims a PowerPoint application round trip.
"""
from copy import deepcopy
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import test_scene_resolution as fixtures
from test_scene_update import edit_xml, scene as component_scene
from edit_native import N, patch_pptx, set_semantic_metadata
from scene_compiler import SceneCompiler
from scene_baseline import seed_bundle, inspect_acceptance
from scene_diff import _digest, _file_hash, _json, write_report
from scene_resolution import (ResolutionReport, ResolutionPlan,
                              preview_resolution, resolve_report, apply_resolution,
                              revert_resolution)
import scene_resolution


def rewrite_package(source, destination, change=None, *, omit=(), extra=None, comment=None,
                    compress=False):
    """New-file package rewrite, preserving member bytes unless explicitly changed."""
    with ZipFile(source) as old, destination.open('xb') as handle, ZipFile(handle, 'w') as new:
        new.comment = old.comment if comment is None else comment
        for info in old.infolist():
            if info.filename in omit:
                continue
            data = old.read(info.filename)
            if change is not None:
                data = change(info.filename, data)
            if compress:
                new.writestr(info.filename, data, compress_type=ZIP_DEFLATED, compresslevel=1)
            else:
                new.writestr(info, data)
        for name, data in (extra or {}).items():
            new.writestr(name, data)


class ResolutionAdversarialTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.counter = 0

    def make(self, source=None):
        self.counter += 1
        directory = self.root / str(self.counter)
        directory.mkdir()
        source = deepcopy(source or fixtures.fixture())
        original = directory / 'original.pptx'
        canvas = SceneCompiler().compile(source).canvas
        canvas.save(original)
        parent = seed_bundle(source, original, directory / 'bundle0', actor='author', reason='adversarial generated seed')
        latest = directory / 'latest.pptx'
        operations = [{'slide': 1, 'name': 'label', 'text': 'User text'}]
        if not source.get('connections'):
            operations.append({'slide': 1, 'name': 'cell', 'move_mm': [2, -1]})
        patch_pptx(parent.pptx, latest, operations)
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['x'] += 35
        label = next(r for r in revised['objects'] if r['id'] == 'label')
        label['geometry']['text'] = 'Source text'
        return directory, source, parent, latest, revised

    def ready(self):
        directory, source, parent, latest, revised = self.make()
        report = preview_resolution(parent.path, revised, latest)
        self.assertEqual(report.payload['hard_refusals'], [])
        return directory, source, parent, latest, revised, report, resolve_report(report, fixtures.choices(report))

    def refuse_hard(self, parent, revised, latest, directory):
        before = latest.read_bytes()
        try:
            report = preview_resolution(parent.path, revised, latest)
        except ValueError:
            # Missing/invalid package resources may prevent a safe inventory.
            pass
        else:
            self.assertEqual(report.payload['status'], 'refused')
            self.assertTrue(report.payload['hard_refusals'])
            selection = fixtures.choices(report, {(r['scene_id'], r['property']): 'keep_local'
                                                  for r in report.payload['items']})
            with self.assertRaisesRegex(ValueError, 'hard refusals'):
                resolve_report(report, selection)
        self.assertEqual(latest.read_bytes(), before)
        self.assertFalse((directory / 'forbidden.pptx').exists())
        self.assertFalse((directory / 'forbidden.journal.json').exists())

    def test_soft_decisions_cannot_cancel_unsupported_source_changes(self):
        for kind in ('size', 'path', 'group', 'nested', 'native3d', 'mesh'):
            for step in (1, 7):
                with self.subTest(kind=kind, step=step):
                    source = component_scene()
                    directory, _, parent, latest, revised = self.make(source)
                    if kind == 'size': revised['objects'][0]['geometry']['width'] += step
                    elif kind == 'path': revised['objects'][3]['geometry']['commands'][1][2] += step
                    elif kind == 'group': revised['objects'][4]['transform']['translate'][0] += step
                    elif kind == 'nested': revised['objects'][4]['children'][0]['style'] = {'fill': '445566'}
                    elif kind == 'native3d': revised['objects'][0]['native3d'] = {'depth': step}
                    else:
                        revised['objects'].append({'id': 'surface', 'type': 'mesh_scene', 'geometry': {
                            'layers': [{'name': 'A', 'vertices': [[0, 0, 0], [10, 0, 0], [0, 10, 0]], 'faces': [[0, 1, 2]]}],
                            'camera': {'azimuth': step, 'elevation': 0, 'origin': [700, 300], 'scale': 2}, 'ambient': 1}})
                    report = preview_resolution(parent.path, revised, latest)
                    self.assertTrue(report.payload['items'], 'The mixed transaction must include a real finite conflict')
                    self.refuse_hard(parent, revised, latest, directory)

    def test_keep_local_does_not_authorize_unsupported_native_target(self):
        for kind in ('size', 'rotation', 'flip', 'native3d', 'path', 'richtext', 'theme', 'noFill'):
            for accepted in (False, True):
                with self.subTest(kind=kind, accepted=accepted):
                    directory, _, parent, latest, revised = self.make()
                    target = directory / 'unsupported.pptx'
                    def mutate(root, objects):
                        cell = objects['cell']; properties = cell.find('p:spPr', N)
                        transform = properties.find('a:xfrm', N)
                        if kind == 'size': transform.find('a:ext', N).set('cx', '1234567')
                        elif kind == 'rotation': transform.set('rot', '600000')
                        elif kind == 'flip': transform.set('flipH', '1')
                        elif kind == 'native3d': E.SubElement(properties, '{' + N['a'] + '}sp3d', z='100')
                        elif kind == 'path': properties.find('a:prstGeom', N).set('prst', 'roundRect')
                        elif kind == 'richtext':
                            paragraph = objects['label'].find('p:txBody/a:p', N)
                            run = deepcopy(paragraph.find('a:r', N)); run.find('a:t', N).text = ' second run'
                            paragraph.append(run)
                        else:
                            fill = properties.find('a:solidFill', N)
                            if kind == 'theme':
                                fill.remove(fill[0]); E.SubElement(fill, '{' + N['a'] + '}schemeClr', val='accent1')
                            else:
                                index = list(properties).index(fill); properties.remove(fill)
                                properties.insert(index, E.Element('{' + N['a'] + '}noFill'))
                    edit_xml(latest, target, mutate)
                    revised['objects'][0]['style']['fill'] = '00AA77'
                    if accepted:
                        parent = fixtures.accept(parent, target, directory / 'accepted-unsupported')
                        target = parent.pptx
                    self.refuse_hard(parent, revised, target, directory)

    def test_connections_groups_and_nested_targets_remain_hard(self):
        for kind in ('attached', 'nested'):
            for delta in (5, 11):
                with self.subTest(kind=kind, delta=delta):
                    source = component_scene()
                    if kind == 'attached':
                        source['connections'] = [{'id': 'flow', 'source': 'cell', 'target': 'marker'}]
                    directory, _, parent, latest, revised = self.make(source)
                    if kind == 'nested':
                        revised['objects'][4]['children'][0]['geometry']['x'] += delta
                    self.refuse_hard(parent, revised, latest, directory)

    def test_identity_gaps_duplicates_foreign_and_unknown_shapes_cannot_be_kept(self):
        for kind in ('missing', 'duplicate', 'foreign', 'unknown'):
            for target_id in ('cell', 'note'):
                with self.subTest(kind=kind, target_id=target_id):
                    directory, _, parent, latest, revised = self.make()
                    changed = directory / 'bad-identity.pptx'
                    def mutate(root, objects):
                        node = objects[target_id]
                        if kind == 'missing': node.getparent().remove(node)
                        elif kind == 'foreign': set_semantic_metadata(node, {'scene_id': target_id, 'source_sha256': 'f' * 64})
                        else:
                            extra = deepcopy(node)
                            extra.find('p:nvSpPr/p:cNvPr', N).set('id', '900')
                            if kind == 'unknown': set_semantic_metadata(extra, {})
                            root.find('p:cSld/p:spTree', N).append(extra)
                    edit_xml(latest, changed, mutate)
                    self.refuse_hard(parent, revised, changed, directory)

    def test_missing_resources_unknown_package_and_slide_context_are_hard(self):
        for kind in ('layout', 'relationship', 'new_member', 'core', 'slide_context', 'zip_comment'):
            with self.subTest(kind=kind):
                directory, _, parent, latest, revised = self.make()
                changed = directory / 'context.pptx'
                if kind == 'slide_context':
                    edit_xml(latest, changed, lambda root, _: root.find('p:cSld', N).set('name', 'new user slide context'))
                else:
                    omit = {'ppt/slideLayouts/slideLayout7.xml'} if kind == 'layout' else set()
                    if kind == 'relationship': omit = {'ppt/slides/_rels/slide1.xml.rels'}
                    rewrite_package(latest, changed, omit=omit,
                        extra={'custom/unknown.bin': b'unknown data'} if kind == 'new_member' else None,
                        comment=b'user ZIP comment' if kind == 'zip_comment' else None,
                        change=(lambda name, data: data.replace(b'</cp:coreProperties>', b'<!--save--></cp:coreProperties>')
                                if name == 'docProps/core.xml' else data) if kind == 'core' else None)
                self.refuse_hard(parent, revised, changed, directory)

    def test_report_and_plan_rehash_cannot_change_four_values_locator_or_operations(self):
        directory, _, _, _, _, report, plan = self.ready()
        for field in ('B', 'A', 'C', 'D', 'locator', 'token', 'namespace'):
            with self.subTest(field=field):
                body = report.payload; item = body['items'][0]
                if field in ('B', 'A', 'C', 'D'): item[field] = 'forged'
                elif field == 'locator': item[field]['shape_id'] = 999
                elif field == 'token': item[field] = '0' * 64
                else: item['identity_namespace'] = '0' * 64
                forged = ResolutionReport(_json(body))
                with self.assertRaises(ValueError): resolve_report(forged, fixtures.choices(forged))
        for field in ('operations', 'decisions', 'selection', 'guards', 'status'):
            with self.subTest(plan_field=field):
                body = plan.payload
                if field == 'operations': body[field][0]['operation']['move_mm'] = [0, 0]
                elif field == 'decisions': body[field][0]['choice'] = 'keep_local'
                elif field == 'selection': body[field]['decisions'][0]['choice'] = 'keep_local'
                elif field == 'guards': body[field] = []
                else: body[field] = 'noop'
                forged = ResolutionPlan(_json(body))
                output = directory / ('forged-' + field + '.pptx')
                with self.assertRaises(ValueError): apply_resolution(forged, output)
                self.assertFalse(output.exists()); self.assertFalse(output.with_suffix('.journal.json').exists())

    def test_cross_report_namespace_and_equivalent_file_tokens_do_not_replay(self):
        directory, source, parent, latest, revised, report, _ = self.ready()
        other_file = directory / 'same-content-other-path.pptx'; other_file.write_bytes(latest.read_bytes())
        other = preview_resolution(parent.path, revised, other_file)
        other_source = deepcopy(source); other_source['objects'][-1]['geometry']['text'] += ' new namespace'
        _, _, parent2, latest2, revised2 = self.make(other_source)
        namespace_report = preview_resolution(parent2.path, revised2, latest2)
        for target in (other, namespace_report):
            selected = fixtures.choices(report); selected['report_sha256'] = target.sha256
            with self.subTest(target=target.sha256), self.assertRaises(ValueError): resolve_report(target, selected)

    def test_stale_scene_file_latest_baseline_and_bundle_members_prevent_publication(self):
        for kind in ('scene_file', 'latest', 'baseline', 'history'):
            with self.subTest(kind=kind):
                directory, _, parent, latest, revised = self.make()
                scene_file = directory / 'source.json'; write_report(scene_file, revised)
                report = preview_resolution(parent.path, revised, latest,
                                            scene_files=[(scene_file, _file_hash(scene_file))])
                plan = resolve_report(report, fixtures.choices(report))
                member = {'scene_file': scene_file, 'latest': latest, 'baseline': parent.pptx,
                          'history': parent.path / 'scene.json'}[kind]
                member.write_bytes(member.read_bytes() + b' concurrent user change')
                output = directory / 'stale.pptx'
                with self.assertRaises(ValueError): apply_resolution(plan, output)
                self.assertFalse(output.exists()); self.assertFalse(output.with_suffix('.journal.json').exists())

    def test_runtime_and_dependency_staleness_prevent_resolve_and_apply(self):
        directory, _, _, _, _, report, plan = self.ready()
        for changed in ('runtime', 'dependency'):
            stale = deepcopy(report.payload['runtime']); stale[changed] = {'sha256': '0' * 64}
            with self.subTest(changed=changed), patch('scene_resolution._runtime', return_value=stale):
                with self.assertRaisesRegex(ValueError, 'runtime'): resolve_report(report, fixtures.choices(report))
                with self.assertRaisesRegex(ValueError, 'runtime'): apply_resolution(plan, directory / (changed + '.pptx'))
                self.assertFalse((directory / (changed + '.pptx')).exists())

    def test_unowned_member_comments_processing_instructions_and_tails_are_verified(self):
        directory, _, _, _, _, _, plan = self.ready()
        original = scene_resolution.patch_pptx
        for kind in ('member', 'comment', 'pi', 'tail', 'zip_comment'):
            with self.subTest(kind=kind):
                def corrupt(source, destination, operations, **kwargs):
                    result = original(source, destination, operations, **kwargs)
                    temporary = destination.with_name('corrupt.pptx')
                    if kind == 'member':
                        rewrite_package(destination, temporary, change=lambda n, d: d + b'\n' if n == 'docProps/core.xml' else d)
                    elif kind == 'zip_comment': rewrite_package(destination, temporary, comment=b'unowned comment')
                    else:
                        def mutate(root, objects):
                            if kind == 'comment': root.append(E.Comment('unowned comment'))
                            elif kind == 'pi': root.append(E.ProcessingInstruction('user-data', 'unowned processing instruction'))
                            else: objects['note'].tail = 'unowned mixed tail'
                        edit_xml(destination, temporary, mutate)
                    temporary.replace(destination)
                    return result
                output = directory / (kind + '.pptx')
                with patch('scene_resolution.patch_pptx', side_effect=corrupt), self.assertRaises(RuntimeError):
                    apply_resolution(plan, output)
                self.assertFalse(output.exists()); self.assertFalse(output.with_suffix('.journal.json').exists())
                self.assertFalse(list(directory.glob('.scene-resolution-*')))

    def test_new_file_and_symlink_outputs_are_never_overwritten(self):
        directory, _, _, _, _, _, plan = self.ready()
        user = directory / 'user-owned.bin'; user.write_bytes(b'User file must survive')
        for kind in ('pptx', 'journal', 'pptx_symlink', 'journal_symlink'):
            with self.subTest(kind=kind):
                output = directory / (kind + '.pptx'); journal = output.with_suffix('.journal.json')
                target = journal if kind.startswith('journal') else output
                if kind.endswith('symlink'): target.symlink_to(user)
                else: target.write_bytes(b'Existing user content')
                with self.assertRaises(FileExistsError): apply_resolution(plan, output)
                self.assertEqual(user.read_bytes(), b'User file must survive')
                self.assertEqual(target.read_bytes(), user.read_bytes() if target.is_symlink() else b'Existing user content')

    def test_second_publication_race_cleans_only_task_owned_first_file(self):
        directory, _, _, _, _, _, plan = self.ready()
        output = directory / 'race.pptx'; journal = output.with_suffix('.journal.json')
        link = os.link
        def race(source, target):
            if Path(target) == journal.resolve():
                journal.write_bytes(b'Concurrent user journal')
            return link(source, target)
        with patch('scene_update.os.link', side_effect=race), self.assertRaises(FileExistsError): apply_resolution(plan, output)
        self.assertFalse(output.exists())
        self.assertEqual(journal.read_bytes(), b'Concurrent user journal')
        self.assertFalse(list(directory.glob('.scene-resolution-*')))

    def test_postpublication_user_modification_is_not_deleted_or_reported_success(self):
        directory, _, _, _, _, _, plan = self.ready()
        output = directory / 'concurrent.pptx'; journal = output.with_suffix('.journal.json')
        link = os.link
        def race(source, target):
            result = link(source, target)
            if Path(target) == journal.resolve(): output.write_bytes(b'Concurrent user replacement')
            return result
        with patch('scene_update.os.link', side_effect=race), self.assertRaisesRegex(RuntimeError, 'concurrently'):
            apply_resolution(plan, output)
        self.assertEqual(output.read_bytes(), b'Concurrent user replacement')
        self.assertFalse(journal.exists())

    def test_retained_input_substitution_and_saved_output_revert_are_refused(self):
        for kind in ('substitute_retained', 'saved_output', 'journal_extra', 'outcomes'):
            with self.subTest(kind=kind):
                directory, _, _, latest, _, _, plan = self.ready()
                output = directory / 'applied.pptx'; record = apply_resolution(plan, output)
                journal = output.with_suffix('.journal.json')
                if kind == 'substitute_retained':
                    clone = directory / 'equivalent-latest.pptx'; clone.write_bytes(latest.read_bytes())
                    record['payload']['retained_input'] = {'path': str(clone), 'sha256': _file_hash(clone)}
                elif kind == 'saved_output':
                    saved = directory / 'repacked.pptx'; rewrite_package(output, saved, compress=True); saved.replace(output)
                elif kind == 'journal_extra': record['payload']['unapproved'] = 'forged'
                else: record['payload']['outcomes'][0]['actual'] = 'forged'
                if kind != 'saved_output':
                    record['sha256'] = _digest(record['payload']); journal.write_text(_json(record), encoding='utf-8')
                reverted = directory / 'reverted.pptx'
                with self.assertRaises(ValueError): revert_resolution(output, journal, reverted)
                self.assertFalse(reverted.exists()); self.assertFalse(reverted.with_suffix('.journal.json').exists())

    def test_repeated_apply_and_cross_parent_acceptance_preserve_originals(self):
        directory, _, parent, latest, _, _, plan = self.ready()
        output = directory / 'applied.pptx'; planpath = directory / 'plan.json'; write_report(planpath, plan.record())
        apply_resolution(plan, output); before = output.read_bytes()
        with self.assertRaises(FileExistsError): apply_resolution(plan, output)
        self.assertEqual(output.read_bytes(), before)
        source2 = fixtures.fixture(); source2['objects'][0]['style']['fill'] = 'AABBCC'
        _, _, other, _, _ = self.make(source2)
        with self.assertRaises(ValueError):
            inspect_acceptance(other.path, output, plan=planpath, journal=output.with_suffix('.journal.json'))
        reverted = directory / 'reverted.pptx'; revert_resolution(output, output.with_suffix('.journal.json'), reverted)
        self.assertEqual(reverted.read_bytes(), latest.read_bytes())
        self.assertEqual(parent.scene, fixtures.fixture())

    def test_rehashed_journal_cannot_drop_guards_forge_editor_or_repack_output(self):
        for kind in ('guards', 'native_editor', 'repacked_output'):
            with self.subTest(kind=kind):
                directory, _, _, _, _, _, plan = self.ready()
                output = directory / 'applied.pptx'; record = apply_resolution(plan, output)
                journal = output.with_suffix('.journal.json')
                if kind == 'guards': record['payload']['guards'] = []
                elif kind == 'native_editor': record['payload']['native_editor'] = {'validation': {'powerpoint': 'forged pass'}}
                else:
                    repacked = directory / 'repacked.pptx'; rewrite_package(output, repacked, compress=True)
                    self.assertNotEqual(_file_hash(repacked), _file_hash(output))
                    repacked.replace(output)
                    record['payload']['output']['sha256'] = _file_hash(output)
                record['sha256'] = _digest(record['payload']); journal.write_text(_json(record), encoding='utf-8')
                reverted = directory / 'must-refuse.pptx'
                with self.assertRaises(ValueError): revert_resolution(output, journal, reverted)
                self.assertFalse(reverted.exists()); self.assertFalse(reverted.with_suffix('.journal.json').exists())

    def test_explicitly_accepted_comments_pi_tails_and_zip_context_are_retained(self):
        for kind in ('slide_context', 'zip_context'):
            with self.subTest(kind=kind):
                directory, _, parent, latest, revised = self.make()
                annotated = directory / 'reviewed-context.pptx'
                if kind == 'zip_context': rewrite_package(latest, annotated, comment=b'Approved user archive comment')
                else:
                    def annotate(root, objects):
                        root.append(E.Comment('Retain unpublished note'))
                        root.append(E.ProcessingInstruction('user-note', 'Retain this instruction'))
                        objects['note'].tail = '\n  '
                    edit_xml(latest, annotated, annotate)
                parent = fixtures.accept(parent, annotated, directory / 'accepted-context')
                report = preview_resolution(parent.path, revised, parent.pptx)
                self.assertEqual(report.payload['hard_refusals'], [])
                plan = resolve_report(report, fixtures.choices(report))
                output = directory / 'context-retained.pptx'; apply_resolution(plan, output)
                with ZipFile(annotated) as old, ZipFile(output) as new:
                    self.assertEqual(old.comment, new.comment)
                    self.assertEqual(old.namelist(), new.namelist())
                    for name in old.namelist():
                        if name != 'ppt/slides/slide1.xml': self.assertEqual(old.read(name), new.read(name), name)
                    if kind == 'slide_context':
                        oldroot = E.fromstring(old.read('ppt/slides/slide1.xml'))
                        newroot = E.fromstring(new.read('ppt/slides/slide1.xml'))
                        self.assertEqual([E.tostring(n) for n in oldroot if not isinstance(n.tag, str)],
                                         [E.tostring(n) for n in newroot if not isinstance(n.tag, str)])
                        for root in (oldroot, newroot):
                            note = next(n for n in root.findall('p:cSld/p:spTree/p:sp', N)
                                        if n.find('p:nvSpPr/p:cNvPr', N).get('name') == 'note')
                            self.assertEqual(note.tail, '\n  ')

    def test_input_changed_after_edit_staging_is_refused_without_published_pair(self):
        directory, _, _, latest, _, _, plan = self.ready()
        patch_native = scene_resolution.patch_pptx
        def concurrent_edit(*args, **kwargs):
            result = patch_native(*args, **kwargs)
            latest.write_bytes(latest.read_bytes() + b'Concurrent user input change')
            return result
        output = directory / 'staging-race.pptx'
        with patch('scene_resolution.patch_pptx', side_effect=concurrent_edit), self.assertRaises(ValueError):
            apply_resolution(plan, output)
        self.assertTrue(latest.read_bytes().endswith(b'Concurrent user input change'))
        self.assertFalse(output.exists()); self.assertFalse(output.with_suffix('.journal.json').exists())
        self.assertFalse(list(directory.glob('.scene-resolution-*')))


if __name__ == '__main__':
    unittest.main()
