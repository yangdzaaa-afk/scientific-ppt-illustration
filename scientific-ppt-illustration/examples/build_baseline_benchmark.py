# SPDX-License-Identifier: MIT
"""Three continuous-edit workflows, each with two variants, plus saved fixtures.

Fixture approvals are explicit decisions by this generator's author about its
own declared edits. The general CLI never selects review tokens automatically.
No PowerPoint process is started; generated save simulations are labeled.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_pptx import audit
from edit_native import N, _load, _shapes, patch_pptx
from scene_compiler import SceneCompiler
from scene_diff import _file_hash, compare_pptx, write_report
from scene_baseline import (accept_bundle, inspect_acceptance, load_bundle, plan_from_bundle,
                            require_regeneration_safe, seed_bundle)
from scene_update import UpdateRefused, apply_update, revert_update


def fixture(variant):
    return {'schema_version': 1, 'page': {'width': 900, 'height': 540},
            'metadata': {'scientific_scope': 'Conceptual sample process; no apparatus dimensions or simulation inferred.'},
            'style': {'text_color': '354F60'}, 'objects': [
                {'id': 'title', 'type': 'text', 'geometry': {'x': 45, 'y': 28, 'width': 810, 'height': 40,
                    'text': 'Continuous editing · explicit accepted baseline'}, 'style': {'font_size': 23}},
                {'id': 'cell', 'type': 'rect' if variant == 0 else 'ellipse',
                 'geometry': {'x': 75, 'y': 170, 'width': 175, 'height': 100}, 'style': {'fill': '83A8B9'}},
                {'id': 'label', 'type': 'text', 'geometry': {'x': 65, 'y': 115, 'width': 260, 'height': 30, 'text': 'Sample stage'}},
                {'id': 'note', 'type': 'text', 'geometry': {'x': 60, 'y': 420, 'width': 780, 'height': 35,
                                                         'text': 'Editable conceptual annotation'}},
                {'id': 'curve', 'type': 'path', 'geometry': {'commands': [
                    ['M', 320, 205], ['C', 380, 130, 420, 290, 485, 205], ['L', 485, 240], ['Z']]},
                 'style': {'fill': 'B8CED5', 'stroke': '6C8793'}},
                {'id': 'assembly', 'type': 'group', 'transform': {'translate': [570, 165]}, 'children': [
                    {'id': 'base', 'type': 'rect', 'geometry': {'x': 0, 'y': 80, 'width': 180, 'height': 28}},
                    {'id': 'window', 'type': 'ellipse', 'geometry': {'x': 40, 'y': 0, 'width': 100, 'height': 65},
                     'style': {'fill': '7FA0B3'}}]}]}


def mutate(source, destination, callback):
    _, infos, members, comment, slides = _load(source)
    root = slides[0][2]
    objects = {r['metadata'].get('scene_id'): n for r, n in _shapes(root)}
    callback(root, objects, members)
    members[slides[0][1]] = E.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
    with destination.open('xb') as handle, ZipFile(handle, 'w') as package:
        package.comment = comment
        for name, value in members.items():
            package.writestr(next((i for i in infos if i.filename == name), name), value)


def _seed(scene, folder, *, source_pptx=None):
    folder.mkdir(parents=True, exist_ok=False)
    source = folder / 'original.pptx'
    if source_pptx is None:
        SceneCompiler().compile(scene).canvas.save(source)
    else:
        with source.open('xb') as handle:
            handle.write(Path(source_pptx).read_bytes())
    write_report(folder / 'original.scene-ir.json', scene)
    return seed_bundle(scene, source, folder / 'bundle-0', actor='benchmark fixture author',
                       reason='Accept this generator-owned exact compiler output')


def _approve(bundle, candidate, destination, *, plan=None, journal=None, allowed_objects=None, reason):
    preview = inspect_acceptance(bundle.path, candidate, plan=plan, journal=journal)
    report = preview['save_report']
    if report['refusals']:
        raise AssertionError(report['refusals'])
    changed_objects = {r['scene_id'] for r in report['strict_comparison']['objects'] if r['status'] == 'changed'}
    if allowed_objects is not None and not changed_objects <= set(allowed_objects):
        raise AssertionError({'unexpected_fixture_changes': sorted(changed_objects - set(allowed_objects))})
    selection = {'report_sha256': report['report_sha256'],
                 'selected_tokens': [item['token'] for item in report['review_items']],
                 'writeback': [], 'fixture_scope': reason}
    write_report(destination.with_suffix('.preview.json'), preview)
    write_report(destination.with_suffix('.selection.json'), selection)
    return accept_bundle(bundle.path, candidate, destination, selected_tokens=selection['selected_tokens'],
                          report_sha256=selection['report_sha256'], actor='benchmark fixture author', reason=reason,
                          plan=plan, journal=journal)


def _update(bundle, revised, latest, folder, stem):
    source = folder / (stem + '.scene-ir.json')
    write_report(source, revised)
    plan = plan_from_bundle(bundle.path, revised, latest, scene_files=[(source, _file_hash(source))])
    write_report(folder / (stem + '.plan.json'), plan.record())
    output = folder / (stem + '.pptx')
    journal = output.with_suffix('.journal.json')
    apply_update(plan, output)
    reverted = folder / (stem + '.reverted.pptx')
    revert_update(output, journal, reverted)
    if reverted.read_bytes() != Path(latest).read_bytes():
        raise AssertionError('exact retained input revert failed')
    return output, folder / (stem + '.plan.json'), journal


def _calibration(folder, bundle, output, plan, journal, revised2):
    python = '/Users/yangz/Python/venvs/office/bin/python'
    saved = folder / 'main-powerpoint' / 'powerpoint-roundtrip.pptx'
    accepted = folder / 'main-accepted-save'
    report = folder / 'main-save.preview.json'
    selection = folder / 'main-reviewed.selection.json'
    return {'powerpoint_in_worker': 'not_run', 'input_bundle': str(bundle.path), 'input_pptx': str(output),
        'render_and_save': [python, '-B', str(ROOT / 'scripts/render_powerpoint.py'), str(output),
                            '--out-dir', str(saved.parent), '--roundtrip'],
        'inspect_saved_copy': [python, '-B', str(ROOT / 'scripts/scene_baseline.py'), 'inspect',
            '--bundle', str(bundle.path), '--candidate', str(saved), '--plan', str(plan), '--journal', str(journal), '--report', str(report)],
        'selection_instruction': 'Review each concrete field/part evidence item in save_report.review_items. Write selected_tokens and the exact report_sha256 to the new selection path; no wildcard approval.',
        'selection_path': str(selection),
        'accept_saved_copy': [python, '-B', str(ROOT / 'scripts/scene_baseline.py'), 'accept',
            '--bundle', str(bundle.path), '--candidate', str(saved), '--plan', str(plan), '--journal', str(journal),
            '--selection', str(selection), '--output-bundle', str(accepted), '--actor', 'main acceptance reviewer',
            '--reason', 'Reviewed actual PowerPoint save field and package evidence'],
        'next_plan': [python, '-B', str(ROOT / 'scripts/scene_baseline.py'), 'plan', '--bundle', str(accepted),
            '--revised-scene', str(revised2), '--latest', str(accepted / 'baseline.pptx'), '--output-plan', str(folder / 'main-next.plan.json')],
        'next_apply': [python, '-B', str(ROOT / 'scripts/scene_update.py'), 'apply', '--plan', str(folder / 'main-next.plan.json'),
                       '--output', str(folder / 'main-next.pptx')],
        'objects_for_native_check': ['cell', 'label', 'curve', 'assembly'],
        'checks': 'Render original and next output; move selected native objects on new copies and save/reopen. Confirm overrides and unrelated parts retained. No generic parameter inverse is claimed.'}


def continuous_cases(out):
    results = {}
    for variant in (0, 1):
        folder = out / ('finite-' + str(variant))
        source = fixture(variant)
        bundle0 = _seed(source, folder)
        latest = folder / 'manual-before-round1.pptx'
        patch_pptx(bundle0.pptx, latest, [{'slide': 1, 'name': 'cell', 'move_mm': [3 + variant, 2]},
                                         {'slide': 1, 'name': 'note', 'text': 'User annotation preserved across accepted revisions'}])
        revised1 = deepcopy(source)
        revised1['objects'][1]['style']['fill'] = '609BB4' if variant == 0 else 'B69560'
        output1, plan1, journal1 = _update(bundle0, revised1, latest, folder, 'round1')
        bundle1 = _approve(bundle0, output1, folder / 'bundle-1', plan=plan1, journal=journal1,
                           reason='Fixture source RGB applied; retain declared manual position and annotation')
        revised2 = deepcopy(bundle1.scene)
        revised2['objects'][2]['geometry']['text'] = 'Second accepted source label'
        output2, plan2, journal2 = _update(bundle1, revised2, bundle1.pptx, folder, 'round2')
        bundle2 = _approve(bundle1, output2, folder / 'bundle-2', plan=plan2, journal=journal2,
                           reason='Fixture second source text revision; preserve prior accepted overrides')
        if compare_pptx(output1, output2)['manual_change_ids'] != ['label']:
            raise AssertionError('second round changed unrelated content')
        try:
            require_regeneration_safe(bundle2.path)
        except ValueError:
            pass
        else:
            raise AssertionError('local override bundle was declared fully regenerable')
        calibration = _calibration(folder, bundle0, output1, plan1, journal1, folder / 'round2.scene-ir.json')
        write_report(folder / 'powerpoint-calibration.json', calibration)
        results[folder.name] = {'rounds': 2, 'final_bundle': str(bundle2.path), 'revision': bundle2.manifest['revision'],
                               'overrides': sorted(bundle2.manifest['overrides']), 'powerpoint': 'not_run'}

        folder = out / ('save-simulation-' + str(variant))
        bundle0 = _seed(source, folder)
        output1, plan1, journal1 = _update(bundle0, revised1, bundle0.pptx, folder, 'round1')
        saved = folder / 'simulated-saved.pptx'
        def save_changes(root, objects, parts):
            E.SubElement(objects['cell'].find('p:txBody/a:p', N), '{' + N['a'] + '}endParaRPr')
            core = E.fromstring(parts['docProps/core.xml'])
            core.find('{http://purl.org/dc/terms/}modified').text = f'2026-12-03T12:0{variant}:00Z'
            parts['docProps/core.xml'] = E.tostring(core, xml_declaration=True, encoding='UTF-8', standalone=True)
        mutate(output1, saved, save_changes)
        bundle1 = _approve(bundle0, saved, folder / 'bundle-1', plan=plan1, journal=journal1,
                           allowed_objects=['cell'], reason='Review only this generator-authored empty-paragraph/core save simulation')
        revised2 = deepcopy(bundle1.scene)
        revised2['objects'][2]['geometry']['text'] = 'Continued after explicit save acceptance'
        output2, plan2, journal2 = _update(bundle1, revised2, bundle1.pptx, folder, 'round2')
        bundle2 = _approve(bundle1, output2, folder / 'bundle-2', plan=plan2, journal=journal2,
                           reason='Second source update against the accepted simulated save')
        results[folder.name] = {'rounds': 2, 'revision': 2, 'final_bundle': str(bundle2.path),
                               'save_kind': 'file-level simulation; not PowerPoint',
                               'accepted_package_overrides': bundle2.manifest['package_context_overrides']}

        folder = out / ('conflict-and-override-' + str(variant))
        bundle0 = _seed(source, folder)
        current = folder / 'user-colour.pptx'
        patch_pptx(bundle0.pptx, current, [{'slide': 1, 'name': 'cell', 'fill_rgb': 'EE9966'}])
        conflict = plan_from_bundle(bundle0.path, revised1, current)
        write_report(folder / 'round1-conflict.plan.json', conflict.record())
        if conflict.payload['status'] != 'blocked':
            raise AssertionError('same property conflict was accepted')
        try:
            apply_update(conflict, folder / 'must-not-publish.pptx')
        except UpdateRefused:
            pass
        bundle1 = _approve(bundle0, current, folder / 'bundle-1', allowed_objects=['cell'],
                           reason='Fixture reviewer explicitly keeps user colour as a local override')
        revised2 = deepcopy(bundle1.scene)
        revised2['objects'][2]['geometry']['text'] = 'Second round keeps user colour'
        output2, plan2, journal2 = _update(bundle1, revised2, bundle1.pptx, folder, 'round2')
        bundle2 = _approve(bundle1, output2, folder / 'bundle-2', plan=plan2, journal=journal2,
                           reason='Safe second source text update after explicit conflict resolution')
        colour_attempt = deepcopy(bundle2.scene)
        colour_attempt['objects'][1]['style']['fill'] = '123456'
        blocked = plan_from_bundle(bundle2.path, colour_attempt, bundle2.pptx)
        write_report(folder / 'accepted-colour-target-blocked.plan.json', blocked.record())
        if blocked.payload['status'] != 'blocked' or (folder / 'must-not-publish.pptx').exists():
            raise AssertionError('accepted colour override failed to block target update')
        results[folder.name] = {'rounds': 2, 'first_attempt': 'blocked_without_output',
                               'resolution': 'explicit_local_override', 'second_update': 'ready',
                               'later_override_target_update': 'blocked', 'final_bundle': str(bundle2.path)}
    return results


def accepted_saved_cases(out, fixture_root):
    evidence = json.loads((ROOT / 'assets/validation/round2-integration-macos-20261203.json').read_text())
    expected = evidence['cases']['guarded-updates']['disjoint']['audits']
    source = json.loads((fixture_root / 'disjoint-update/base.scene-ir.json').read_text())
    revised1 = json.loads((fixture_root / 'disjoint-update/revised.scene-ir.json').read_text())
    originals = [('saved', fixture_root / 'disjoint-update/powerpoint/powerpoint-roundtrip.pptx', expected['roundtrip']['sha256']),
                 ('native-moved-saved', fixture_root / 'disjoint-update/native-edit/native-moved.pptx', expected['native_moved']['sha256'])]
    results = {}
    for kind, actual, digest in originals:
        if _file_hash(actual) != digest:
            raise ValueError('real accepted fixture hash mismatch: ' + str(actual))
        folder = out / ('actual-powerpoint-' + kind)
        bundle0 = _seed(source, folder, source_pptx=fixture_root / 'disjoint-update/baseline.pptx')
        latest = fixture_root / 'disjoint-update/latest-user-edited.pptx'
        output1, plan1, journal1 = _update(bundle0, revised1, latest, folder, 'round1')
        saved = folder / 'accepted-prior-powerpoint-save.pptx'
        with saved.open('xb') as handle:
            handle.write(actual.read_bytes())
        bundle1 = _approve(bundle0, saved, folder / 'bundle-1', plan=plan1, journal=journal1,
                           reason='Explicit generator fixture review of hash-bound prior PowerPoint 16.115.2 saved output; preserve all listed context and manual changes')
        revised2 = deepcopy(bundle1.scene)
        next(row for row in revised2['objects'] if row['id'] == 'cell-label')['geometry']['text'] = 'Third-round continuous update'
        output2, plan2, journal2 = _update(bundle1, revised2, bundle1.pptx, folder, 'round2')
        bundle2 = _approve(bundle1, output2, folder / 'bundle-2', plan=plan2, journal=journal2,
                           reason='Second finite update after explicitly accepting real saved PPTX')
        if compare_pptx(saved, output2)['manual_change_ids'] != ['cell-label']:
            raise AssertionError('actual saved unrelated content changed')
        results[folder.name] = {'rounds': 2, 'prior_fixture_sha256': digest,
                               'prior_powerpoint_evidence': 'previously_accepted',
                               'worker_powerpoint': 'not_run', 'final_bundle': str(bundle2.path),
                               'accepted_context_count': len(bundle1.manifest['package_context_overrides'])}
        if _file_hash(actual) != digest:
            raise AssertionError('supplied accepted fixture changed')
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--accepted-fixture-root', type=Path)
    args = parser.parse_args(argv)
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    results = continuous_cases(out)
    if args.accepted_fixture_root:
        results.update(accepted_saved_cases(out, args.accepted_fixture_root.resolve()))
    audits = {}
    for pptx in sorted(out.rglob('*.pptx')):
        result = audit(pptx, require_native=True)
        if result['errors'] or result['warnings']:
            raise ValueError({'path': str(pptx), 'audit': result})
        with ZipFile(pptx) as archive:
            if archive.testzip() is not None:
                raise ValueError('ZIP integrity failure')
        audits[str(pptx.relative_to(out))] = {'sha256': _file_hash(pptx), 'errors': 0, 'warnings': 0}
    manifest = {'schema_version': 1, 'generator_sha256': _file_hash(__file__), 'cases': results,
                'audits': audits, 'cost': {'elapsed_seconds': time.monotonic() - start,
                    'generated_pptx_count_including_retained_history': len(audits),
                    'output_bytes': sum(p.stat().st_size for p in out.rglob('*') if p.is_file())},
                'finite_coordinate_quantization': 'Nearest EMU from declared logical pixels; at most 0.5 EMU rounding per explicitly written coordinate.',
                'powerpoint_this_worker': 'not_run', 'scientific_scope': 'Conceptual fixture diagrams only',
                'objects_for_main_powerpoint': ['cell', 'label', 'note', 'curve', 'assembly', 'cell-label', 'readout-label']}
    write_report(out / 'integration-manifest.json', manifest)
    print('Continuous baseline workflows verified: ' + str(out))
    return manifest


if __name__ == '__main__':
    main()
