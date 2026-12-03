# SPDX-License-Identifier: MIT
"""Four-value decisions cannot bypass accepted-state or finite XML ownership."""
from copy import deepcopy
import dataclasses
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from edit_native import patch_pptx
from scene_compiler import SceneCompiler
from scene_baseline import seed_bundle, inspect_acceptance, accept_bundle, plan_from_bundle, load_bundle
from scene_diff import write_report
from scene_resolution import (ResolutionReport, ResolutionPlan, ResolutionJournal, preview_resolution,
                              resolve_report, apply_resolution, revert_resolution)
from scene_update import apply_update, UpdateRefused


def fixture():
    return {'schema_version': 1, 'page': {'width': 800, 'height': 500}, 'objects': [
        {'id': 'cell', 'type': 'rect', 'geometry': {'x': 60, 'y': 170, 'width': 150, 'height': 90}, 'style': {'fill': '88AABB'}},
        {'id': 'label', 'type': 'text', 'geometry': {'x': 60, 'y': 90, 'width': 360, 'height': 30, 'text': 'Sample stage'}},
        {'id': 'note', 'type': 'text', 'geometry': {'x': 60, 'y': 350, 'width': 600, 'height': 30, 'text': 'Preserve user note'}}]}


def choices(report, mapping=None):
    return {'report_sha256': report.sha256, 'actor': 'fixture reviewer', 'reason': 'Explicit fixture decision',
            'decisions': [{'token': r['token'], 'choice': (mapping or {}).get((r['scene_id'], r['property']), 'take_source')}
                          for r in report.payload['items']]}


def accept(parent, candidate, directory, plan=None, journal=None):
    report = inspect_acceptance(parent.path, candidate, plan=plan, journal=journal)['save_report']
    return accept_bundle(parent.path, candidate, directory, selected_tokens=[r['token'] for r in report['review_items']],
        report_sha256=report['report_sha256'], actor='fixture reviewer', reason='Review declared fixture differences',
        plan=plan, journal=journal)


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = fixture()
        self.original = self.root / 'original.pptx'
        SceneCompiler().compile(self.source).canvas.save(self.original)
        self.seed = seed_bundle(self.source, self.original, self.root / 'bundle0', actor='author', reason='generated fixture')
        self.latest = self.root / 'latest.pptx'
        patch_pptx(self.seed.pptx, self.latest, [{'slide': 1, 'name': 'cell', 'move_mm': [2, 1]},
                                              {'slide': 1, 'name': 'label', 'text': 'User annotation'}])
        self.revised = deepcopy(self.source)
        self.revised['objects'][0]['geometry']['x'] = 95
        self.revised['objects'][0]['style']['fill'] = '5599BB'
        self.revised['objects'][1]['geometry']['text'] = 'Source annotation'

    def test_protocol_preflight_default_blocked_keep_take_apply_revert_accept_and_continue(self):
        default = plan_from_bundle(self.seed.path, self.revised, self.latest)
        self.assertEqual(default.payload['status'], 'blocked')
        with self.assertRaises(UpdateRefused):
            apply_update(default, self.root / 'old-path-refused.pptx')
        report = preview_resolution(self.seed.path, self.revised, self.latest)
        self.assertEqual(report.payload['hard_refusals'], [])
        self.assertEqual({(r['scene_id'], r['property']) for r in report.payload['items']},
                         {('cell', 'position'), ('label', 'text')})
        selection = choices(report, {('cell', 'position'): 'keep_local'})
        plan = resolve_report(report, selection)
        path = self.root / 'resolved.plan.json'
        write_report(path, plan.record())
        output = self.root / 'updated.pptx'
        journal = apply_resolution(plan, output)
        self.assertEqual(journal['kind'], 'finite_resolution_journal')
        reverted = self.root / 'reverted.pptx'
        revert_resolution(output, output.with_suffix('.journal.json'), reverted)
        self.assertEqual(reverted.read_bytes(), self.latest.read_bytes())
        accepted = accept(self.seed, output, self.root / 'bundle1', path, output.with_suffix('.journal.json'))
        self.assertEqual(accepted.scene, self.revised)
        self.assertIn('position', accepted.manifest['overrides']['cell']['local_properties'])
        for name in ('resolution.report.json', 'resolution.selection.json', 'resolution.plan.json', 'resolution.base-plan.json'):
            self.assertTrue((accepted.path / name).is_file())
        next_scene = deepcopy(accepted.scene)
        next_scene['objects'][0]['geometry']['x'] += 10
        default2 = plan_from_bundle(accepted.path, next_scene, accepted.pptx)
        self.assertEqual(default2.payload['status'], 'blocked')
        report2 = preview_resolution(accepted.path, next_scene, accepted.pptx)
        item = report2.payload['items'][0]
        self.assertNotEqual(item['B'], item['A'])
        self.assertEqual(item['A'], item['C'])
        plan2 = resolve_report(report2, choices(report2))
        planpath2 = self.root / 'round2.plan.json'
        write_report(planpath2, plan2.record())
        output2 = self.root / 'round2.pptx'
        apply_resolution(plan2, output2)
        accepted2 = accept(accepted, output2, self.root / 'bundle2', planpath2, output2.with_suffix('.journal.json'))
        self.assertEqual(accepted2.scene, next_scene)
        self.assertNotIn('cell', accepted2.manifest['overrides'])
        self.assertEqual(load_bundle(accepted2.path).sha256, accepted2.sha256)

    def test_selection_is_complete_and_records_are_immutable_copies(self):
        report = preview_resolution(self.seed.path, self.revised, self.latest)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            report.canonical_payload = '{}'
        before = report.sha256
        report.payload['items'][0]['B'] = [-1, -2]
        self.assertEqual(report.sha256, before)
        selection = choices(report)
        for mutation in ('missing', 'extra', 'duplicate', 'unknown_key', 'invalid_choice', 'empty_actor', 'old_hash'):
            value = deepcopy(selection)
            if mutation == 'missing': value['decisions'].pop()
            elif mutation == 'extra': value['decisions'].append({'token': 'f' * 64, 'choice': 'keep_local'})
            elif mutation == 'duplicate': value['decisions'].append(value['decisions'][0])
            elif mutation == 'unknown_key': value['decisions'][0]['scene_id'] = 'cell'
            elif mutation == 'invalid_choice': value['decisions'][0]['choice'] = 'all'
            elif mutation == 'empty_actor': value['actor'] = ''
            else: value['report_sha256'] = '0' * 64
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                resolve_report(report, value)

    def test_same_report_two_choices_have_different_plans_and_old_loaders_refuse(self):
        from scene_update import UpdatePlan, revert_update
        report = preview_resolution(self.seed.path, self.revised, self.latest)
        take = resolve_report(report, choices(report))
        keep = resolve_report(report, choices(report, {('cell', 'position'): 'keep_local'}))
        self.assertNotEqual(take.sha256, keep.sha256)
        with self.assertRaises(ValueError):
            UpdatePlan.from_record(take.record())
        with self.assertRaises(ValueError):
            ResolutionPlan.from_record(report.record())
        output = self.root / 'new-protocol.pptx'
        apply_resolution(take, output)
        with self.assertRaisesRegex(ValueError, 'journal integrity'):
            revert_update(output, output.with_suffix('.journal.json'), self.root / 'old-revert-refused.pptx')
        self.assertFalse((self.root / 'old-revert-refused.pptx').exists())

    def test_duplicate_keys_nan_and_schema_boolean_are_not_resolution_records(self):
        report = preview_resolution(self.seed.path, self.revised, self.latest)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            ResolutionReport('{"a":1,"a":2}')
        with self.assertRaises(ValueError):
            ResolutionReport('{"number":NaN}')
        envelope = report.record(); envelope['schema_version'] = True
        with self.assertRaises(ValueError):
            ResolutionReport.from_record(envelope)

    def test_declared_source_file_is_bound_to_actual_D_scene_not_only_a_hash(self):
        from scene_diff import _file_hash
        file = self.root / 'revised.json'
        write_report(file, self.source)
        with self.assertRaisesRegex(ValueError, 'does not describe'):
            preview_resolution(self.seed.path, self.revised, self.latest, scene_files=[(file, _file_hash(file))])
        file2 = self.root / 'actual-revised.json'
        write_report(file2, self.revised)
        report = preview_resolution(self.seed.path, self.revised, self.latest, scene_files=[(file2, _file_hash(file2))])
        file2.write_text(json.dumps(self.source))
        with self.assertRaisesRegex(ValueError, 'stale'):
            resolve_report(report, choices(report))

    def test_keep_local_all_conflicts_is_exact_noop_but_source_advances(self):
        revised = deepcopy(self.revised)
        revised['objects'][0]['style']['fill'] = self.source['objects'][0]['style']['fill']
        report = preview_resolution(self.seed.path, revised, self.latest)
        selection = choices(report, {('cell', 'position'): 'keep_local', ('label', 'text'): 'keep_local'})
        plan = resolve_report(report, selection)
        self.assertEqual(plan.payload['status'], 'noop')
        output = self.root / 'noop.pptx'
        path = self.root / 'noop.plan.json'
        write_report(path, plan.record())
        apply_resolution(plan, output)
        self.assertEqual(output.read_bytes(), self.latest.read_bytes())
        accepted = accept(self.seed, output, self.root / 'noop-accepted', path, output.with_suffix('.journal.json'))
        self.assertEqual(accepted.scene, revised)
        self.assertTrue({'cell', 'label'} <= set(accepted.manifest['overrides']))

    def test_accepted_four_values_require_selection_even_current_equals_source(self):
        parent = accept(self.seed, self.latest, self.root / 'accepted-manual')
        a = next(r for r in preview_resolution(parent.path, self.revised, parent.pptx).payload['items'] if r['property'] == 'position')
        self.assertEqual(a['A'], a['C'])
        self.assertNotEqual(a['B'], a['A'])
        for mode in ('B', 'D', 'new'):
            current = self.root / ('current-' + mode + '.pptx')
            from edit_native import _load, _shapes, N
            from lxml import etree as E
            from zipfile import ZipFile
            _, infos, members, _, slides = _load(parent.pptx)
            shape = next(n for row, n in _shapes(slides[0][2]) if row['metadata'].get('scene_id') == 'cell')
            offset = shape.find('p:spPr/a:xfrm/a:off', N)
            target = a[mode] if mode in ('B', 'D') else [a['A'][0] + 12345, a['A'][1] + 45678]
            offset.set('x', str(target[0])); offset.set('y', str(target[1]))
            members[slides[0][1]] = E.tostring(slides[0][2])
            with ZipFile(current, 'w') as package:
                for info in infos: package.writestr(info, members[info.filename])
            report = preview_resolution(parent.path, self.revised, current)
            item = next(r for r in report.payload['items'] if r['property'] == 'position')
            self.assertEqual(item['C'], target)
            self.assertEqual(report.payload['hard_refusals'], [])
            for choice in ('keep_local', 'take_source'):
                plan = resolve_report(report, choices(report, {('cell', 'position'): choice}))
                output = self.root / (mode + '-' + choice + '.pptx')
                journal = apply_resolution(plan, output)
                result = next(r for r in journal['payload']['outcomes'] if r['property'] == 'position')
                self.assertEqual(result['actual'], item['C'] if choice == 'keep_local' else item['D'])

    def test_take_source_removes_only_selected_override_after_accept(self):
        parent = accept(self.seed, self.latest, self.root / 'existing-overrides')
        report = preview_resolution(parent.path, self.revised, parent.pptx)
        plan = resolve_report(report, choices(report, {('cell', 'position'): 'take_source', ('label', 'text'): 'keep_local'}))
        output = self.root / 'mixed.pptx'; path = self.root / 'mixed.plan.json'
        write_report(path, plan.record()); apply_resolution(plan, output)
        accepted = accept(parent, output, self.root / 'mixed-accepted', path, output.with_suffix('.journal.json'))
        self.assertNotIn('cell', accepted.manifest['overrides'])
        self.assertIn('text', accepted.manifest['overrides']['label']['local_properties'])
        self.assertFalse(accepted.manifest['full_regeneration_allowed'])

    def test_conflict_decision_does_not_accept_later_package_save(self):
        report = preview_resolution(self.seed.path, self.revised, self.latest)
        plan = resolve_report(report, choices(report))
        path = self.root / 'save.plan.json'; write_report(path, plan.record())
        output = self.root / 'before-save.pptx'; apply_resolution(plan, output)
        from zipfile import ZipFile
        saved = self.root / 'saved.pptx'
        with ZipFile(output) as old, ZipFile(saved, 'w') as new:
            for info in old.infolist():
                value = old.read(info.filename)
                if info.filename == 'docProps/core.xml':
                    value = value.replace(b'</cp:coreProperties>', b'<!--explicit saved context--></cp:coreProperties>')
                new.writestr(info, value)
        preview = inspect_acceptance(self.seed.path, saved, plan=path, journal=output.with_suffix('.journal.json'))
        self.assertTrue(preview['save_report']['review_items'])
        with self.assertRaisesRegex(ValueError, 'acceptance refused'):
            accept_bundle(self.seed.path, saved, self.root / 'unreviewed-save', selected_tokens=[],
                report_sha256=preview['save_report']['report_sha256'], actor='reviewer', reason='resolution not save permission',
                plan=path, journal=output.with_suffix('.journal.json'))
        accepted = accept(self.seed, saved, self.root / 'reviewed-save', path, output.with_suffix('.journal.json'))
        self.assertTrue(accepted.manifest['package_context_overrides'])

    def test_new_nonshape_comment_or_processing_instruction_needs_prior_acceptance(self):
        from zipfile import ZipFile
        from lxml import etree as E
        for kind in ('comment', 'processing_instruction'):
            target = self.root / (kind + '.pptx')
            with ZipFile(self.latest) as old, ZipFile(target, 'w') as new:
                for info in old.infolist():
                    data = old.read(info.filename)
                    if info.filename == 'ppt/slides/slide1.xml':
                        root = E.fromstring(data)
                        root.append(E.Comment('new package context') if kind == 'comment'
                                    else E.ProcessingInstruction('new-context', 'explicit review needed'))
                        data = E.tostring(root)
                    new.writestr(info, data)
            report = preview_resolution(self.seed.path, self.revised, target)
            self.assertTrue(any(r['reason'] == 'unaccepted_strict_slide_context_change' for r in report.payload['hard_refusals']))
            with self.assertRaisesRegex(ValueError, 'hard refusals'):
                resolve_report(report, choices(report))

    def test_slide_document_prolog_pi_is_never_silently_lost(self):
        from zipfile import ZipFile
        from lxml import etree as E
        target = self.root / 'prolog-context.pptx'
        with ZipFile(self.latest) as old, ZipFile(target, 'w') as new:
            for info in old.infolist():
                data = old.read(info.filename)
                if info.filename == 'ppt/slides/slide1.xml':
                    root = E.fromstring(data)
                    root.addprevious(E.ProcessingInstruction('user-document-note', 'preserve-before-root'))
                    data = E.tostring(root.getroottree())
                new.writestr(info, data)
        report = preview_resolution(self.seed.path, self.revised, target)
        self.assertTrue(report.payload['hard_refusals'])
        parent = accept(self.seed, target, self.root / 'prolog-accepted')
        report = preview_resolution(parent.path, self.revised, parent.pptx)
        self.assertTrue(any(r['reason'] == 'finite_editor_eligibility_refused' for r in report.payload['hard_refusals']))
        with self.assertRaisesRegex(ValueError, 'hard refusals'):
            resolve_report(report, choices(report))

    def test_staged_output_cannot_add_a_processing_instruction_outside_slide_root(self):
        from unittest.mock import patch
        from zipfile import ZipFile
        from lxml import etree as E
        from scene_resolution import patch_pptx as original_patch
        report = preview_resolution(self.seed.path, self.revised, self.latest)
        plan = resolve_report(report, choices(report))
        def altered(source, destination, operations, **kwargs):
            result = original_patch(source, destination, operations, **kwargs)
            other = destination.with_name('with-prolog.pptx')
            with ZipFile(destination) as old, ZipFile(other, 'w') as new:
                for info in old.infolist():
                    data = old.read(info.filename)
                    if info.filename == 'ppt/slides/slide1.xml':
                        root = E.fromstring(data)
                        root.addprevious(E.ProcessingInstruction('unowned-addition', 'must-refuse'))
                        data = E.tostring(root.getroottree())
                    new.writestr(info, data)
            other.replace(destination)
            return result
        output = self.root / 'must-not-publish.pptx'
        with patch('scene_resolution.patch_pptx', side_effect=altered), self.assertRaisesRegex(RuntimeError, 'document context'):
            apply_resolution(plan, output)
        self.assertFalse(output.exists())
        self.assertFalse(output.with_suffix('.journal.json').exists())


def preflight(directory):
    """Run the required minimal executable protocol before the full matrix."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    source = fixture()
    original = directory / 'original.pptx'
    SceneCompiler().compile(source).canvas.save(original)
    parent = seed_bundle(source, original, directory / 'bundle0', actor='fixture author', reason='preflight seed')
    latest = directory / 'latest.pptx'
    patch_pptx(parent.pptx, latest, [{'slide': 1, 'name': 'cell', 'move_mm': [2, 1]},
                                    {'slide': 1, 'name': 'label', 'text': 'User preflight annotation'}])
    revised = deepcopy(source)
    revised['objects'][0]['geometry']['x'] = 95
    revised['objects'][1]['geometry']['text'] = 'Source preflight annotation'
    default = plan_from_bundle(parent.path, revised, latest)
    assert default.payload['status'] == 'blocked'
    write_report(directory / 'old-blocked.plan.json', default.record())
    report = preview_resolution(parent.path, revised, latest)
    selection = choices(report, {('cell', 'position'): 'keep_local'})
    plan = resolve_report(report, selection)
    write_report(directory / 'report.json', report.record())
    write_report(directory / 'selection.json', selection)
    plan_path = directory / 'resolved.plan.json'
    write_report(plan_path, plan.record())
    output = directory / 'updated.pptx'
    journal = apply_resolution(plan, output)
    revert_resolution(output, output.with_suffix('.journal.json'), directory / 'reverted.pptx')
    assert (directory / 'reverted.pptx').read_bytes() == latest.read_bytes()
    accepted = accept(parent, output, directory / 'bundle1', plan_path, output.with_suffix('.journal.json'))
    next_source = deepcopy(accepted.scene)
    next_source['objects'][0]['geometry']['x'] += 10
    next_default = plan_from_bundle(accepted.path, next_source, accepted.pptx)
    assert next_default.payload['status'] == 'blocked'
    write_report(directory / 'accepted-override-blocked.plan.json', next_default.record())
    return {'status': 'pass', 'protocol': 'explicit-four-value-resolution-v1',
            'schema': 1, 'kinds': [ResolutionReport.kind, ResolutionPlan.kind, ResolutionJournal.kind],
            'old_blocked_sha256': default.sha256, 'accepted_override_blocked_sha256': next_default.sha256,
            'report_sha256': report.sha256, 'resolved_plan_sha256': plan.sha256,
            'call_chain': ['preview -> create_update_plan (records blocked base plan)',
                           'independent four-value eligibility -> resolve_report -> apply_resolution',
                           'scene_baseline._verified_update explicit kind dispatch -> verify_for_acceptance'],
            'unchanged_invariants': ['old validator replay/refusal', 'resource and identity health', 'finite editor ownership',
                                     'strict member/C14N preservation', 'exclusive publication/input hashes', 'save review tokens'],
            'source_semantics': 'Source advances to D; keep_local leaves C as a new D/C override, take_source sets only D leaf.',
            'hooks': ['baseline version_state includes scene_resolution', 'baseline explicit kind dispatch', 'baseline inventories embedded resolution evidence'],
            'runtime_compatibility': 'Old fingerprints remain stale; old schema/kind validators remain unchanged.',
            'retained_input_exact': journal['payload']['retained_input'],
            'output_directory': str(directory.resolve()), 'powerpoint': 'not_run'}


if __name__ == '__main__':
    unittest.main()
