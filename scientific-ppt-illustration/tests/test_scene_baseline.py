# SPDX-License-Identifier: MIT
"""Explicit scope, retained overrides and repeatable accepted-state workflows."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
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
from scene_baseline import (accept_bundle, inspect_acceptance, load_bundle, main, migrate_bundle,
                            migration_report, plan_from_bundle, require_regeneration_safe,
                            seed_bundle, version_state)
from scene_update import UpdateRefused, apply_update, load_plan


def scene(variant=0):
    kind = 'rect' if variant == 0 else 'ellipse'
    return {'schema_version': 1, 'page': {'width': 900, 'height': 540},
            'metadata': {'scientific_scope': 'Conceptual process; no experimental dimensions inferred'},
            'objects': [
                {'id': 'cell', 'type': kind, 'geometry': {'x': 60, 'y': 180, 'width': 160, 'height': 90},
                 'style': {'fill': '7298AB'}},
                {'id': 'label', 'type': 'text', 'geometry': {'x': 60, 'y': 100, 'width': 420, 'height': 30,
                                                          'text': 'Conceptual sample inlet'}},
                {'id': 'note', 'type': 'text', 'geometry': {'x': 60, 'y': 330, 'width': 300, 'height': 30,
                                                         'text': 'User retained wording'}},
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
    mutation(root, objects, members)
    members[slides[0][1]] = E.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
    with destination.open('xb') as handle, ZipFile(handle, 'w') as archive:
        archive.comment = comment
        for name, value in members.items():
            info = next((i for i in infos if i.filename == name), name)
            archive.writestr(info, value)


def values(path):
    return {row['metadata'].get('scene_id'): row for _, _, root in _load(path)[-1] for row, _ in _shapes(root)}


class AcceptedBaselineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def seed(self, variant=0):
        source = scene(variant)
        pptx = self.root / f'generated-{variant}.pptx'
        SceneCompiler().compile(source).canvas.save(pptx)
        bundle = seed_bundle(source, pptx, self.root / f'seed-{variant}', actor='fixture author', reason='Accept exact generated source')
        return source, pptx, bundle

    def accept(self, bundle, candidate, name, *, plan=None, journal=None, writeback=()):
        report = inspect_acceptance(bundle.path, candidate, plan=plan, journal=journal)['save_report']
        return accept_bundle(bundle.path, candidate, self.root / name,
                              selected_tokens=[r['token'] for r in report['review_items']],
                              report_sha256=report['report_sha256'], actor='fixture reviewer',
                              reason='Explicitly retain the listed fixture changes', writeback=writeback,
                              plan=plan, journal=journal)

    def update(self, bundle, revised, latest, name):
        plan = plan_from_bundle(bundle.path, revised, latest)
        output = self.root / (name + '.pptx')
        plan_file = self.root / (name + '.plan.json')
        write_report(plan_file, plan.record())
        journal = apply_update(plan, output)
        return output, plan_file, output.with_suffix('.journal.json'), journal

    def test_seed_is_self_contained_and_not_arbitrary_pptx_truth(self):
        for variant in (0, 1):
            with self.subTest(variant=variant):
                source, original, bundle = self.seed(variant)
                self.assertEqual(bundle.manifest['revision'], 0)
                self.assertEqual(bundle.manifest['overrides'], {})
                self.assertTrue(bundle.manifest['full_regeneration_allowed'])
                self.assertEqual(require_regeneration_safe(bundle.path), source)
                self.assertEqual(load_bundle(bundle.path).sha256, bundle.sha256)
                altered = self.root / f'altered-seed-{variant}.pptx'
                patch_pptx(original, altered, [{'slide': 1, 'name': 'cell', 'move_mm': [1, 0]}])
                with self.assertRaisesRegex(ValueError, 'seed differs'):
                    seed_bundle(source, altered, self.root / f'bad-seed-{variant}', actor='author', reason='must fail')
                self.assertFalse((self.root / f'bad-seed-{variant}').exists())

    def test_two_rounds_source_colour_user_move_then_source_text_keep_namespace(self):
        for variant in (0, 1):
            with self.subTest(variant=variant):
                source, original, seed = self.seed(variant)
                latest = self.root / f'user-moved-{variant}.pptx'
                patch_pptx(original, latest, [{'slide': 1, 'name': 'cell', 'move_mm': [3, 2]},
                                            {'slide': 1, 'name': 'note', 'text': 'Preserve scientific annotation'}])
                revision1 = deepcopy(source)
                revision1['objects'][0]['style']['fill'] = '55AACC'
                output1, plan1, journal1, _ = self.update(seed, revision1, latest, f'round1-{variant}')
                accepted1 = self.accept(seed, output1, f'accepted1-{variant}', plan=plan1, journal=journal1)
                self.assertEqual(accepted1.scene, revision1)
                self.assertIn('position', accepted1.manifest['overrides']['cell']['local_properties'])
                revision2 = deepcopy(accepted1.scene)
                revision2['objects'][1]['geometry']['text'] = 'Revised label in second round'
                output2, plan2, journal2, _ = self.update(accepted1, revision2, accepted1.pptx, f'round2-{variant}')
                accepted2 = self.accept(accepted1, output2, f'accepted2-{variant}', plan=plan2, journal=journal2)
                self.assertEqual(values(accepted2.pptx)['cell']['bounds_emu'], values(latest)['cell']['bounds_emu'])
                self.assertEqual(values(accepted2.pptx)['note']['text'], 'Preserve scientific annotation')
                self.assertEqual(values(accepted2.pptx)['label']['text'], 'Revised label in second round')
                self.assertEqual(accepted2.manifest['identity_namespace'], seed.manifest['identity_namespace'])
                self.assertEqual(accepted2.manifest['revision'], 2)
                self.assertNotEqual(accepted2.manifest['source_scene_sha256'], seed.manifest['source_scene_sha256'])
                with self.assertRaisesRegex(ValueError, 'full regeneration'):
                    require_regeneration_safe(accepted2.path)
                self.assertEqual(original.read_bytes(), (accepted2.path / 'origin.pptx').read_bytes())
                self.assertEqual((accepted2.path / 'history/0001/update.plan.json').read_bytes(), plan1.read_bytes())
                self.assertEqual((accepted2.path / 'history/0001/update.journal.json').read_bytes(), journal1.read_bytes())

    def test_manual_finite_override_needs_explicit_scope_and_blocks_same_property(self):
        source, original, seed = self.seed()
        latest = self.root / 'position-override.pptx'
        patch_pptx(original, latest, [{'slide': 1, 'name': 'cell', 'move_mm': [2, 0]}])
        preview = inspect_acceptance(seed.path, latest)
        with self.assertRaisesRegex(ValueError, 'acceptance refused'):
            accept_bundle(seed.path, latest, self.root / 'no-scope', selected_tokens=[],
                          report_sha256=preview['save_report']['report_sha256'], actor='reviewer', reason='missing scope')
        self.assertFalse((self.root / 'no-scope').exists())
        accepted = self.accept(seed, latest, 'position-accepted')
        revised = deepcopy(source)
        revised['objects'][0]['geometry']['x'] += 20
        plan = plan_from_bundle(accepted.path, revised, accepted.pptx)
        self.assertEqual(plan.payload['status'], 'blocked')
        self.assertTrue(any(r['reason'] == 'accepted_override_property_requires_explicit_resolution'
                            for r in plan.payload['refusals']))
        with self.assertRaises(UpdateRefused):
            apply_update(plan, self.root / 'conflicting.pptx')

    def test_explicit_finite_writeback_moves_value_into_ir_then_allows_next_move(self):
        for variant in (0, 1):
            source, original, seed = self.seed(variant)
            latest = self.root / f'writeback-input-{variant}.pptx'
            patch_pptx(original, latest, [{'slide': 1, 'name': 'cell', 'move_mm': [2, 0]}])
            accepted = self.accept(seed, latest, f'writeback-{variant}', writeback=[{'scene_id': 'cell', 'property': 'position'}])
            self.assertNotIn('cell', accepted.manifest['overrides'])
            self.assertAlmostEqual(accepted.scene['objects'][0]['geometry']['x'], 60 + 72000 / 10160)
            revised = deepcopy(accepted.scene)
            revised['objects'][0]['geometry']['x'] += 10
            out, plan, journal, _ = self.update(accepted, revised, accepted.pptx, f'post-writeback-{variant}')
            result = self.accept(accepted, out, f'post-writeback-accepted-{variant}', plan=plan, journal=journal)
            self.assertEqual(result.scene, revised)

    def test_writeback_rejects_parameter_positions_or_unselected_missing_override(self):
        for expressions in (False, True):
            source = scene()
            if expressions:
                source['parameters'] = {'x': 60}
                source['objects'][0]['geometry']['x'] = 'x'
            original = self.root / f'writeback-source-{expressions}.pptx'
            SceneCompiler().compile(source).canvas.save(original)
            seed = seed_bundle(source, original, self.root / f'wb-seed-{expressions}', actor='author', reason='generated')
            latest = self.root / f'wb-latest-{expressions}.pptx'
            patch_pptx(original, latest, [{'slide': 1, 'name': 'cell', 'move_mm': [2, 0]}])
            selection = [{'scene_id': 'cell', 'property': 'position' if expressions else 'text'}]
            with self.assertRaisesRegex(ValueError, 'writeback|written back'):
                self.accept(seed, latest, f'bad-wb-{expressions}', writeback=selection)
            self.assertFalse((self.root / f'bad-wb-{expressions}').exists())

    def test_richtext_theme_group_and_path_overrides_survive_and_block_targets(self):
        source, original, seed = self.seed()
        latest = self.root / 'complex-overrides.pptx'
        def mutate(root, objects, parts):
            paragraph = objects['note'].find('p:txBody/a:p', N)
            run = paragraph.find('a:r', N)
            run.find('a:t', N).text = 'User retained '
            next_run = deepcopy(run)
            next_run.find('a:t', N).text = 'wording'
            paragraph.insert(1, next_run)
            fill = objects['cell'].find('p:spPr/a:solidFill', N)
            fill.remove(fill[0])
            E.SubElement(fill, '{' + N['a'] + '}schemeClr', val='accent1')
            offset = objects['assembly'].find('p:grpSpPr/a:xfrm/a:off', N)
            offset.set('x', str(int(offset.get('x')) + 15000))
            point = objects['profile'].find('.//a:cubicBezTo/a:pt', N)
            point.set('y', str(int(point.get('y')) + 1000))
        edit_xml(original, latest, mutate)
        accepted = self.accept(seed, latest, 'complex-accepted')
        self.assertTrue({'cell', 'note', 'profile', 'assembly'} <= set(accepted.manifest['overrides']))
        revised = deepcopy(accepted.scene)
        revised['objects'][1]['geometry']['text'] = 'Only this plain label changes'
        out, plan, journal, _ = self.update(accepted, revised, accepted.pptx, 'complex-safe')
        accepted2 = self.accept(accepted, out, 'complex-safe-accepted', plan=plan, journal=journal)
        self.assertEqual(compare_pptx(latest, accepted2.pptx)['manual_change_ids'], ['label'])
        for index, field, value in ((0, 'fill', '334455'), (2, 'text', 'Do not flatten')):
            changed = deepcopy(accepted2.scene)
            if field == 'fill':
                changed['objects'][index]['style']['fill'] = value
            else:
                changed['objects'][index]['geometry']['text'] = value
            self.assertEqual(plan_from_bundle(accepted2.path, changed, accepted2.pptx).payload['status'], 'blocked')

    def test_unknown_foreign_or_duplicate_identity_cannot_be_accepted(self):
        source, original, seed = self.seed()
        for mode in ('unknown', 'foreign', 'duplicate'):
            latest = self.root / (mode + '.pptx')
            def mutate(root, objects, parts):
                child = deepcopy(objects['cell'])
                child.find('p:nvSpPr/p:cNvPr', N).set('id', '999')
                if mode == 'unknown':
                    set_semantic_metadata(child, {})
                elif mode == 'foreign':
                    set_semantic_metadata(child, {'scene_id': 'foreign', 'source_sha256': 'f' * 64, 'scene_type': 'rect'})
                root.find('p:cSld/p:spTree', N).append(child)
            edit_xml(original, latest, mutate)
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.accept(seed, latest, mode + '-bundle')
            self.assertFalse((self.root / (mode + '-bundle')).exists())

    def test_manifest_member_lineage_and_override_tampering_fail(self):
        source, original, seed = self.seed()
        (seed.path / 'baseline.pptx').write_bytes(original.read_bytes() + b'modified')
        with self.assertRaisesRegex(ValueError, 'hash'):
            load_bundle(seed.path)
        (seed.path / 'baseline.pptx').write_bytes(original.read_bytes())
        record = json.loads((seed.path / 'manifest.json').read_text())
        record['payload']['full_regeneration_allowed'] = False
        record['bundle_sha256'] = _digest(record['payload'])
        (seed.path / 'manifest.json').write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, 'proof'):
            load_bundle(seed.path)

    def test_existing_bundle_and_concurrent_input_failure_protect_user_files(self):
        source, original, seed = self.seed()
        with self.assertRaises(FileExistsError):
            seed_bundle(source, original, seed.path, actor='author', reason='do not replace')
        before = (seed.path / 'manifest.json').read_bytes()
        target = self.root / 'raced-output'
        import scene_baseline
        real_rename = scene_baseline._rename_exclusive
        def race(stage, destination):
            destination.mkdir()
            (destination / 'user.txt').write_text('user owned')
            real_rename(stage, destination)
        with patch('scene_baseline._rename_exclusive', side_effect=race):
            with self.assertRaises(OSError):
                seed_bundle(source, original, target, actor='author', reason='race')
        self.assertEqual((target / 'user.txt').read_text(), 'user owned')
        self.assertEqual((seed.path / 'manifest.json').read_bytes(), before)
        self.assertEqual(list(self.root.glob('.accepted-baseline-*')), [])

    def test_stale_report_and_stale_bundle_runtime_require_explicit_new_migration(self):
        source, original, seed = self.seed()
        latest = self.root / 'migration-input.pptx'
        patch_pptx(original, latest, [{'slide': 1, 'name': 'cell', 'move_mm': [2, 0]}])
        preview = inspect_acceptance(seed.path, latest)
        with self.assertRaisesRegex(ValueError, 'stale acceptance'):
            accept_bundle(seed.path, latest, self.root / 'bad-report', selected_tokens=[],
                          report_sha256='0' * 64, actor='reviewer', reason='stale report')
        original_state = version_state()
        changed = deepcopy(original_state)
        changed['runtime_sha256']['scene_update.py'] = 'f' * 64
        with patch('scene_baseline.version_state', return_value=changed):
            with self.assertRaisesRegex(ValueError, 'stale bundle'):
                load_bundle(seed.path)
            report = migration_report(seed.path)
            self.assertNotEqual(report['status'], 'unsupported')
            migrated = migrate_bundle(seed.path, self.root / 'migrated', report_sha256=report['report_sha256'],
                                      actor='reviewer', reason='Reviewed runtime change; geometry proof unchanged')
            self.assertEqual(migrated.manifest['revision'], 1)
            self.assertEqual(migrated.pptx.read_bytes(), seed.pptx.read_bytes())
        with self.assertRaisesRegex(ValueError, 'stale bundle'):
            load_bundle(migrated.path)

    def test_accepted_context_blocks_regeneration_and_survives_bundle_relocation(self):
        source, original, seed = self.seed()
        latest = self.root / 'context.pptx'
        def background(root, objects, parts):
            bg = E.Element('{' + N['p'] + '}bg')
            properties = E.SubElement(bg, '{' + N['p'] + '}bgPr')
            E.SubElement(E.SubElement(properties, '{' + N['a'] + '}solidFill'), '{' + N['a'] + '}srgbClr', val='FFFEEE')
            root.find('p:cSld', N).insert(0, bg)
        edit_xml(original, latest, background)
        accepted = self.accept(seed, latest, 'context-accepted')
        self.assertTrue(accepted.manifest['package_context_overrides'])
        with self.assertRaisesRegex(ValueError, 'full regeneration'):
            require_regeneration_safe(accepted.path)
        relocated = self.root / 'relocated'
        shutil.copytree(accepted.path, relocated)
        latest.unlink()
        original.unlink()
        seed_dir = seed.path
        shutil.rmtree(seed_dir)  # Task-created fixture only; prove no external dependency.
        loaded = load_bundle(relocated)
        revised = deepcopy(loaded.scene)
        revised['objects'][1]['geometry']['text'] = 'Continued after relocating accepted bundle'
        out, plan, journal, _ = self.update(loaded, revised, loaded.pptx, 'relocated-update')
        final = self.accept(loaded, out, 'relocated-final', plan=plan, journal=journal)
        self.assertTrue(final.manifest['package_context_overrides'])

    def test_missing_internal_resource_and_missing_bundle_member_are_not_accepted(self):
        source, original, seed = self.seed()
        broken = self.root / 'missing-layout.pptx'
        with ZipFile(original) as old, ZipFile(broken, 'w') as new:
            for name in old.namelist():
                if name != 'ppt/slideLayouts/slideLayout7.xml':
                    new.writestr(name, old.read(name))
        with self.assertRaises(ValueError):
            self.accept(seed, broken, 'missing-resource-bundle')
        self.assertFalse((self.root / 'missing-resource-bundle').exists())
        (seed.path / 'origin.pptx').unlink()
        with self.assertRaisesRegex(ValueError, 'missing'):
            load_bundle(seed.path)

    def test_concurrent_input_change_after_bundle_publish_rolls_back_only_own_directory(self):
        source, original, seed = self.seed()
        target = self.root / 'late-race'
        import scene_baseline
        real_rename = scene_baseline._rename_exclusive
        def race(stage, destination):
            real_rename(stage, destination)
            with original.open('ab') as handle:
                handle.write(b'CONCURRENT USER INPUT')
        with patch('scene_baseline._rename_exclusive', side_effect=race):
            with self.assertRaisesRegex(ValueError, 'stale'):
                seed_bundle(source, original, target, actor='author', reason='late race')
        self.assertFalse(target.exists())
        self.assertTrue(original.read_bytes().endswith(b'CONCURRENT USER INPUT'))

    def test_rehashed_journal_cannot_substitute_a_different_retained_input(self):
        source, original, seed = self.seed()
        revised = deepcopy(source)
        revised['objects'][0]['style']['fill'] = 'AABB99'
        output, plan, journal, _ = self.update(seed, revised, seed.pptx, 'journal-binding')
        record = json.loads(journal.read_text())
        for field, value in (('retained_input', {'path': str(original), 'sha256': _file_hash(original)}),
                             ('revised_scene_sha256', 'f' * 64), ('accepted_bundle', {})):
            forged = deepcopy(record)
            forged['payload'][field] = value
            forged['journal_sha256'] = _digest(forged['payload'])
            path = self.root / (field + '.forged-journal.json')
            path.write_text(json.dumps(forged))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'journal/plan'):
                inspect_acceptance(seed.path, output, plan=plan, journal=path)

    def test_revision_and_bundle_byte_budgets_fail_before_publication(self):
        source, original, seed = self.seed()
        preview = inspect_acceptance(seed.path, seed.pptx)
        with patch('scene_baseline.MAX_REVISIONS', 1):
            with self.assertRaisesRegex(ValueError, 'revision budget'):
                accept_bundle(seed.path, seed.pptx, self.root / 'too-many-revisions', selected_tokens=[],
                    report_sha256=preview['save_report']['report_sha256'], actor='reviewer', reason='budget test')
        with patch('scene_baseline.MAX_BUNDLE_BYTES', 10):
            with self.assertRaisesRegex(ValueError, 'size budget'):
                seed_bundle(source, original, self.root / 'too-many-bytes', actor='author', reason='budget test')
        self.assertFalse((self.root / 'too-many-revisions').exists())
        self.assertFalse((self.root / 'too-many-bytes').exists())

    def test_cli_seed_inspect_accept_plan_and_apply_continue(self):
        source = scene()
        source_json = self.root / 'source.json'
        write_report(source_json, source)
        pptx = self.root / 'cli-original.pptx'
        SceneCompiler().compile(source).canvas.save(pptx)
        seed_path = self.root / 'cli-seed'
        main(['seed', '--scene', str(source_json), '--pptx', str(pptx), '--bundle', str(seed_path),
              '--actor', 'fixture author', '--reason', 'exact compiler fixture'])
        latest = self.root / 'cli-moved.pptx'
        patch_pptx(pptx, latest, [{'slide': 1, 'name': 'cell', 'move_mm': [2, 0]}])
        preview = self.root / 'cli-preview.json'
        main(['inspect', '--bundle', str(seed_path), '--candidate', str(latest), '--report', str(preview)])
        result = json.loads(preview.read_text())['save_report']
        selection = self.root / 'cli-selection.json'
        write_report(selection, {'report_sha256': result['report_sha256'],
                                'selected_tokens': [r['token'] for r in result['review_items']]})
        accepted = self.root / 'cli-accepted'
        main(['accept', '--bundle', str(seed_path), '--candidate', str(latest), '--selection', str(selection),
              '--output-bundle', str(accepted), '--actor', 'fixture reviewer', '--reason', 'keep declared fixture position'])
        revised = deepcopy(source)
        revised['objects'][1]['geometry']['text'] = 'CLI continuous source revision'
        revised_json = self.root / 'cli-revised.json'
        write_report(revised_json, revised)
        plan_file = self.root / 'cli.plan.json'
        main(['plan', '--bundle', str(accepted), '--revised-scene', str(revised_json),
              '--latest', str(accepted / 'baseline.pptx'), '--output-plan', str(plan_file)])
        output = self.root / 'cli-updated.pptx'
        apply_update(load_plan(plan_file), output)
        self.assertEqual(values(output)['cell']['bounds_emu'], values(latest)['cell']['bounds_emu'])
        self.assertEqual(values(output)['label']['text'], 'CLI continuous source revision')

    def test_unsupported_schema_produces_migration_conflict_report(self):
        source, original, seed = self.seed()
        record = json.loads((seed.path / 'manifest.json').read_text())
        record['schema_version'] = 999
        (seed.path / 'manifest.json').write_text(json.dumps(record))
        report = migration_report(seed.path)
        self.assertTrue(report['refusals'])
        self.assertTrue(any(r['reason'] == 'unsupported_schema' for r in report['refusals']))
        with self.assertRaises(ValueError):
            migrate_bundle(seed.path, self.root / 'invalid-migration', report_sha256=report['report_sha256'],
                           actor='reviewer', reason='unsupported schema must refuse')
        self.assertFalse((self.root / 'invalid-migration').exists())

    def test_changed_geometry_proof_produces_migration_conflict_without_writes(self):
        source, original, seed = self.seed()
        with patch('scene_baseline._source_comparison', side_effect=ValueError('current geometry no longer matches prior proof')):
            report = migration_report(seed.path)
            self.assertEqual(report['status'], 'refused')
            self.assertEqual(report['refusals'][-1]['reason'], 'bundle_revalidation_failed')
            with self.assertRaises(ValueError):
                migrate_bundle(seed.path, self.root / 'geometry-conflict-migration', report_sha256=report['report_sha256'],
                               actor='reviewer', reason='geometry cannot be silently migrated')
        self.assertFalse((self.root / 'geometry-conflict-migration').exists())


if __name__ == '__main__':
    unittest.main()
