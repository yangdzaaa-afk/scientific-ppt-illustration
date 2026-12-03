# SPDX-License-Identifier: MIT
"""Three-way property ownership, stale inputs, exact preservation and revert."""
from copy import deepcopy
import dataclasses
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from edit_native import N, _load, _shapes, patch_pptx, set_semantic_metadata
from scene_compiler import SceneCompiler
from scene_diff import _digest, _file_hash, compare_pptx, write_report
from scene_update import (UpdatePlan, UpdateRefused, apply_update, create_update_plan,
                          load_plan, main, revert_update)


def scene():
    return {'schema_version': 1, 'page': {'width': 900, 'height': 540},
            'parameters': {'gap': 40},
            'objects': [
                {'id': 'cell', 'type': 'rect', 'geometry': {'x': 60, 'y': 180, 'width': 160, 'height': 90},
                 'style': {'fill': '7298AB'}},
                {'id': 'marker', 'type': 'ellipse', 'geometry': {'x': 280, 'y': 180, 'width': 70, 'height': 70},
                 'style': {'fill': 'CCAA77'}},
                {'id': 'label', 'type': 'text', 'geometry': {'x': 60, 'y': 100, 'width': 420, 'height': 30,
                                                          'text': 'Conceptual sample inlet'}},
                {'id': 'profile', 'type': 'path', 'geometry':
                 {'commands': [['M', 450, 190], ['C', 510, 110, 570, 280, 650, 190], ['L', 650, 230], ['Z']]},
                 'style': {'fill': 'AABBCC'}},
                {'id': 'assembly', 'type': 'group', 'transform': {'translate': [450, 320]}, 'children': [
                    {'id': 'plate', 'type': 'rect', 'geometry': {'x': 0, 'y': 0, 'width': 160, 'height': 25}},
                    {'id': 'port', 'type': 'ellipse', 'geometry': {'x': 30, 'y': 45, 'width': 30, 'height': 30}}]}]}


def edit_xml(source, destination, mutation):
    _, infos, members, comment, slides = _load(source)
    root = slides[0][2]
    objects = {row['metadata'].get('scene_id'): shape for row, shape in _shapes(root)}
    mutation(root, objects)
    members[slides[0][1]] = E.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
    with destination.open('xb') as handle, ZipFile(handle, 'w') as archive:
        archive.comment = comment
        for info in infos:
            archive.writestr(info, members[info.filename])


def inventory(path):
    return {row['metadata'].get('scene_id'): row
            for _, _, root in _load(path)[-1] for row, _ in _shapes(root)}


class GuardedUpdateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.base = scene()
        self.revised = deepcopy(self.base)
        self.baseline = self.root / 'baseline.pptx'
        compiled = SceneCompiler().compile(self.base)
        compiled.canvas.slide.notes_slide.notes_text_frame.text = 'Unpublished user notes retained exactly'
        compiled.canvas.save(self.baseline)
        self.before = self.baseline.read_bytes()
        self.edited = self.root / 'edited.pptx'
        self.edited.write_bytes(self.before)
        self.output = self.root / 'updated.pptx'

    def plan(self):
        return create_update_plan(self.base, self.revised, self.baseline, self.edited)

    def refuse(self, plan):
        self.assertEqual(plan.payload['status'], 'blocked')
        with self.assertRaises(UpdateRefused):
            apply_update(plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.output.with_suffix('.journal.json').exists())
        self.assertEqual(self.baseline.read_bytes(), self.before)

    def test_disjoint_properties_and_elsewhere_manual_edits_are_preserved(self):
        self.edited.unlink()
        patch_pptx(self.baseline, self.edited, [
            {'slide': 1, 'name': 'cell', 'move_mm': [3, 2]},
            {'slide': 1, 'name': 'label', 'text': 'User caption with meaningful wording'},
            {'slide': 1, 'name': 'marker', 'fill_rgb': 'AA2211'}])
        latest = self.edited.read_bytes()
        self.revised['objects'][0]['style']['fill'] = '55AACC'
        plan = self.plan()
        self.assertEqual(plan.payload['status'], 'ready')
        self.assertEqual([r['property'] for r in plan.payload['decisions']], ['fill_rgb'])
        journal = apply_update(plan, self.output)
        before, after = inventory(self.edited), inventory(self.output)
        self.assertEqual(after['cell']['bounds_emu'], before['cell']['bounds_emu'])
        self.assertEqual(after['cell']['fill']['rgb'], '55AACC')
        self.assertEqual(after['label'], before['label'])
        self.assertEqual(after['marker'], before['marker'])
        self.assertEqual(self.edited.read_bytes(), latest)
        self.assertEqual(self.baseline.read_bytes(), self.before)
        self.assertTrue(journal['payload']['preservation']['all_unowned_xml_values_identical'])
        with ZipFile(self.edited) as old, ZipFile(self.output) as new:
            for name in old.namelist():
                if name != 'ppt/slides/slide1.xml':
                    self.assertEqual(old.read(name), new.read(name), name)

    def test_position_rgb_and_simple_text_all_apply_in_one_transaction(self):
        self.revised['objects'][0]['geometry']['x'] = 90
        self.revised['objects'][0]['style']['fill'] = '11AA55'
        self.revised['objects'][2]['geometry']['text'] = 'Revised source caption'
        plan = self.plan()
        self.assertEqual(plan.payload['status'], 'ready')
        apply_update(plan, self.output)
        rows = inventory(self.output)
        self.assertEqual(rows['cell']['bounds_emu'][0], 90 * 10160)
        self.assertEqual(rows['cell']['fill']['rgb'], '11AA55')
        self.assertEqual(rows['label']['text'], 'Revised source caption')

    def test_same_property_conflict_blocks_every_operation(self):
        self.edited.unlink()
        patch_pptx(self.baseline, self.edited, [{'slide': 1, 'name': 'cell', 'fill_rgb': 'FF0000'}])
        self.revised['objects'][0]['style']['fill'] = '0000FF'
        self.revised['objects'][2]['geometry']['text'] = 'Otherwise safe source edit'
        plan = self.plan()
        self.assertTrue(any(r['reason'] == 'same_property_changed_by_source_and_user' for r in plan.payload['refusals']))
        self.refuse(plan)

    def test_already_satisfied_is_noop_and_repeating_plan_never_applies_move_twice(self):
        self.revised['objects'][0]['geometry']['x'] = 90
        plan = self.plan()
        apply_update(plan, self.output)
        with self.assertRaises(FileExistsError):
            apply_update(plan, self.output)
        second = create_update_plan(self.base, self.revised, self.baseline, self.output)
        self.assertEqual(second.payload['status'], 'noop')
        self.assertEqual(second.payload['decisions'][0]['status'], 'already_satisfied')
        copy = self.root / 'noop-copy.pptx'
        apply_update(second, copy)
        self.assertEqual(copy.read_bytes(), self.output.read_bytes())

    def test_immutable_plan_copies_and_tamper_evidence(self):
        self.revised['objects'][0]['style']['fill'] = '112233'
        plan = self.plan()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            plan.canonical_payload = '{}'
        exposed = plan.payload
        exposed['operations'][0]['operation']['fill_rgb'] = 'FFFFFF'
        self.assertEqual(plan.payload['operations'][0]['operation']['fill_rgb'], '112233')
        record = plan.record()
        record['payload']['operations'][0]['operation']['fill_rgb'] = '000000'
        with self.assertRaisesRegex(ValueError, 'integrity'):
            UpdatePlan.from_record(record)
        record['plan_sha256'] = _digest(record['payload'])
        with self.assertRaisesRegex(ValueError, 'recomputed'):
            apply_update(UpdatePlan.from_record(record), self.output)
        self.assertFalse(self.output.exists())

    def test_stale_input_or_runtime_rejects_before_any_publication(self):
        self.revised['objects'][0]['style']['fill'] = '112233'
        plan = self.plan()
        with patch('scene_update._runtime_hashes', return_value={'different': 'runtime'}):
            with self.assertRaisesRegex(ValueError, 'runtime'):
                apply_update(plan, self.output)
        self.edited.write_bytes(self.before + b'user concurrent edit')
        with self.assertRaisesRegex(ValueError, 'stale'):
            apply_update(plan, self.output)
        self.assertFalse(self.output.exists())

    def test_size_group_path_and_native3d_source_updates_are_refused(self):
        for kind in ('size', 'group', 'path', '3d', 'nested'):
            self.revised = deepcopy(self.base)
            if kind == 'size':
                self.revised['objects'][0]['geometry']['width'] = 180
            elif kind == 'group':
                self.revised['objects'][4]['transform']['translate'][0] += 10
            elif kind == 'path':
                self.revised['objects'][3]['geometry']['commands'][1][2] += 10
            elif kind == '3d':
                self.revised['objects'][0]['native3d'] = {'depth': 6}
            else:
                self.revised['objects'][4]['children'][0]['style'] = {'fill': '445566'}
            with self.subTest(kind=kind):
                self.refuse(self.plan())

    def test_rich_text_is_preserved_by_refusal(self):
        self.edited.unlink()
        def mutate(root, objects):
            paragraph = objects['label'].find('p:txBody/a:p', N)
            run = paragraph.find('a:r', N)
            text = run.find('a:t', N)
            text.text = 'Conceptual '
            second = deepcopy(run)
            second.find('a:t', N).text = 'sample inlet'
            paragraph.insert(list(paragraph).index(run) + 1, second)
        edit_xml(self.baseline, self.edited, mutate)
        latest = self.edited.read_bytes()
        self.revised['objects'][2]['geometry']['text'] = 'New text'
        self.refuse(self.plan())
        self.assertEqual(self.edited.read_bytes(), latest)

    def test_unrelated_path_and_group_motion_are_overrides_not_reconstructed(self):
        self.edited.unlink()
        def mutate(root, objects):
            point = objects['profile'].find('.//a:cubicBezTo/a:pt', N)
            point.set('y', str(int(point.get('y')) + 500))
            offset = objects['assembly'].find('p:grpSpPr/a:xfrm/a:off', N)
            offset.set('x', str(int(offset.get('x')) + 20000))
        edit_xml(self.baseline, self.edited, mutate)
        self.revised['objects'][0]['style']['fill'] = '123456'
        plan = self.plan()
        self.assertEqual(plan.payload['status'], 'ready')
        journal = apply_update(plan, self.output)
        strict = compare_pptx(self.edited, self.output)
        self.assertEqual(strict['manual_change_ids'], ['cell'])
        preserved = {r['scene_id'] for r in journal['payload']['preserved_manual_changes']}
        self.assertTrue({'profile', 'assembly', 'plate', 'port'} <= preserved)

    def test_unknown_baseline_object_deleted_and_package_context_refuse(self):
        unknown = self.root / 'with-unknown.pptx'
        def mutate(root, objects):
            child = deepcopy(objects['marker'])
            child.find('p:nvSpPr/p:cNvPr', N).set('id', '900')
            set_semantic_metadata(child, {})
            root.find('p:cSld/p:spTree', N).append(child)
        edit_xml(self.baseline, unknown, mutate)
        self.baseline = unknown
        self.before = unknown.read_bytes()
        self.revised['objects'][0]['style']['fill'] = '123456'
        self.refuse(self.plan())
        self.baseline = self.root / 'baseline.pptx'
        self.before = self.baseline.read_bytes()
        context_copy = self.root / 'context.pptx'
        with ZipFile(self.edited) as source, ZipFile(context_copy, 'w') as target:
            for name in source.namelist():
                value = source.read(name)
                if name == 'docProps/core.xml':
                    value = value.replace(b'</cp:coreProperties>', b'<!--user metadata--></cp:coreProperties>')
                target.writestr(name, value)
        self.edited = context_copy
        self.refuse(self.plan())

    def test_duplicate_identity_or_target_rotation_cannot_be_guessed(self):
        self.edited.unlink()
        def duplicate(root, objects):
            child = deepcopy(objects['cell'])
            child.find('p:nvSpPr/p:cNvPr', N).set('id', '900')
            root.find('p:cSld/p:spTree', N).append(child)
        edit_xml(self.baseline, self.edited, duplicate)
        self.revised['objects'][0]['style']['fill'] = '123456'
        self.refuse(self.plan())
        self.edited.unlink()
        edit_xml(self.baseline, self.edited,
                 lambda root, objects: objects['cell'].find('p:spPr/a:xfrm', N).set('rot', '600000'))
        self.refuse(self.plan())

    def test_unrelated_member_corruption_by_patch_is_detected_without_output(self):
        self.revised['objects'][0]['style']['fill'] = '123456'
        plan = self.plan()
        real_patch = patch_pptx
        def bad_patch(source, destination, operations, **kwargs):
            report = real_patch(source, destination, operations, **kwargs)
            alternate = destination.with_name('corrupt.pptx')
            with ZipFile(destination) as old, ZipFile(alternate, 'w') as new:
                for name in old.namelist():
                    value = old.read(name)
                    if name == 'docProps/core.xml':
                        value = value.replace(b'</cp:coreProperties>', b'<!--corrupt--></cp:coreProperties>')
                    new.writestr(name, value)
            os.replace(alternate, destination)
            return report
        with patch('scene_update.patch_pptx', side_effect=bad_patch):
            with self.assertRaisesRegex(RuntimeError, 'unrelated member'):
                apply_update(plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.output.with_suffix('.journal.json').exists())

    def test_second_publication_failure_rolls_back_only_task_output(self):
        self.revised['objects'][0]['style']['fill'] = '123456'
        plan = self.plan()
        real_link = os.link
        journal = self.output.with_suffix('.journal.json')
        def race(source, target):
            if Path(target).resolve() == journal.resolve():
                journal.write_text('concurrent user file')
            real_link(source, target)
        with patch('scene_update.os.link', side_effect=race):
            with self.assertRaises(FileExistsError):
                apply_update(plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(journal.read_text(), 'concurrent user file')
        self.assertEqual(list(self.root.glob('.scene-update-*')), [])

    def test_same_slide_comments_and_mixed_extension_tails_are_protected(self):
        self.edited.unlink()
        def add_content(root, objects):
            objects['marker'].append(E.Comment('unpublished user comment'))
            extension = E.SubElement(objects['marker'], '{urn:user-notes}note')
            extension.text = 'prefix'
            child = E.SubElement(extension, '{urn:user-notes}emphasis')
            child.text = 'important'
            child.tail = 'TAIL USER PAYLOAD'
        edit_xml(self.baseline, self.edited, add_content)
        self.revised['objects'][0]['style']['fill'] = '123456'
        plan = self.plan()
        # The unknown extension is an unchanged, unrelated manual override.
        self.assertEqual(plan.payload['status'], 'ready')
        real_patch = patch_pptx
        def corrupt(source, destination, operations, **kwargs):
            report = real_patch(source, destination, operations, **kwargs)
            temporary = destination.with_name('corrupt-content.pptx')
            def remove_content(root, objects):
                for comment in objects['marker'].xpath('./comment()'):
                    comment.getparent().remove(comment)
                objects['marker'].find('{urn:user-notes}note/{urn:user-notes}emphasis').tail = None
            edit_xml(destination, temporary, remove_content)
            os.replace(temporary, destination)
            return report
        with patch('scene_update.patch_pptx', side_effect=corrupt):
            with self.assertRaisesRegex(RuntimeError, 'unowned shape properties'):
                apply_update(plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.output.with_suffix('.journal.json').exists())

    def test_revert_restores_exact_input_and_refuses_later_edits(self):
        self.revised['objects'][0]['style']['fill'] = '123456'
        self.revised['objects'][2]['geometry']['text'] = 'Changed caption'
        apply_update(self.plan(), self.output)
        reverted = self.root / 'reverted.pptx'
        revert_update(self.output, self.output.with_suffix('.journal.json'), reverted)
        self.assertEqual(reverted.read_bytes(), self.edited.read_bytes())
        self.output.write_bytes(self.output.read_bytes() + b'changed after application')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            revert_update(self.output, self.output.with_suffix('.journal.json'), self.root / 'must-not-exist.pptx')
        self.assertFalse((self.root / 'must-not-exist.pptx').exists())

    def test_concurrent_modification_of_published_output_is_not_confirmed_or_deleted(self):
        self.revised['objects'][0]['style']['fill'] = '123456'
        plan = self.plan()
        real_link = os.link
        for target_name in ('pptx', 'journal'):
            destination = self.root / (target_name + '-race.pptx')
            journal = destination.with_suffix('.journal.json')
            changed_path = destination if target_name == 'pptx' else journal
            def race(source, target):
                real_link(source, target)
                if Path(target).resolve() == changed_path.resolve():
                    with Path(target).open('ab') as handle:
                        handle.write(b'CONCURRENT USER CONTENT')
            with self.subTest(target=target_name), patch('scene_update.os.link', side_effect=race):
                with self.assertRaisesRegex(RuntimeError, 'changed concurrently'):
                    apply_update(plan, destination)
            self.assertTrue(changed_path.exists())
            self.assertTrue(changed_path.read_bytes().endswith(b'CONCURRENT USER CONTENT'))
            unchanged_task_path = journal if target_name == 'pptx' else destination
            self.assertFalse(unchanged_task_path.exists())

    def test_existing_outputs_and_symlinks_remain_untouched(self):
        self.revised['objects'][0]['style']['fill'] = '123456'
        plan = self.plan()
        journal = self.output.with_suffix('.journal.json')
        journal.write_text('existing journal')
        with self.assertRaises(FileExistsError):
            apply_update(plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(journal.read_text(), 'existing journal')
        journal.unlink()
        self.output.symlink_to(self.root / 'absent-user-file')
        with self.assertRaises(FileExistsError):
            apply_update(plan, self.output)
        self.assertTrue(self.output.is_symlink())

    def test_concurrent_input_change_after_links_rolls_back_outputs(self):
        self.revised['objects'][0]['style']['fill'] = '123456'
        plan = self.plan()
        real_link = os.link
        journal = self.output.with_suffix('.journal.json')
        def race(source, target):
            real_link(source, target)
            if Path(target).resolve() == journal.resolve():
                with self.edited.open('ab') as handle:
                    handle.write(b'USER CHANGED INPUT')
        with patch('scene_update.os.link', side_effect=race):
            with self.assertRaisesRegex(ValueError, 'stale'):
                apply_update(plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(journal.exists())
        self.assertTrue(self.edited.read_bytes().endswith(b'USER CHANGED INPUT'))

    def test_revert_requires_retained_input_and_untampered_journal(self):
        self.revised['objects'][0]['style']['fill'] = '123456'
        apply_update(self.plan(), self.output)
        journal = self.output.with_suffix('.journal.json')
        original_journal = journal.read_bytes()
        envelope = json.loads(original_journal)
        envelope['payload']['retained_input']['sha256'] = '0' * 64
        journal.write_text(json.dumps(envelope))
        with self.assertRaisesRegex(ValueError, 'integrity'):
            revert_update(self.output, journal, self.root / 'tampered-revert.pptx')
        self.assertFalse((self.root / 'tampered-revert.pptx').exists())
        journal.write_bytes(original_journal)
        self.edited.write_bytes(self.before + b'LATEST USER INPUT')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            revert_update(self.output, journal, self.root / 'stale-revert.pptx')
        self.assertFalse((self.root / 'stale-revert.pptx').exists())

    def test_cli_plan_apply_revert_and_scene_file_hash_binding(self):
        base_json, revised_json = self.root / 'base.json', self.root / 'revised.json'
        base_json.write_text(json.dumps(self.base))
        self.revised['objects'][0]['style']['fill'] = '123456'
        revised_json.write_text(json.dumps(self.revised))
        plan_path = self.root / 'plan.json'
        main(['plan', '--base-scene', str(base_json), '--revised-scene', str(revised_json),
              '--baseline-pptx', str(self.baseline), '--edited-pptx', str(self.edited), '--plan', str(plan_path)])
        self.assertEqual(load_plan(plan_path).payload['status'], 'ready')
        main(['apply', '--plan', str(plan_path), '--output', str(self.output)])
        reverted = self.root / 'cli-reverted.pptx'
        main(['revert', '--output-pptx', str(self.output), '--source-journal',
              str(self.output.with_suffix('.journal.json')), '--output', str(reverted)])
        self.assertEqual(reverted.read_bytes(), self.edited.read_bytes())
        revised_json.write_text(json.dumps(self.base))
        with self.assertRaisesRegex(ValueError, 'stale'):
            apply_update(load_plan(plan_path), self.root / 'stale.pptx')
        self.assertFalse((self.root / 'stale.pptx').exists())


if __name__ == '__main__':
    unittest.main()
