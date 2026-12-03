# SPDX-License-Identifier: MIT
"""End-to-end finite updates, conflicts, conservative refusals and retained PPT fixtures.

Uses existing conceptual scenes. Never starts PowerPoint or modifies supplied
fixtures. --accepted-fixture-root optionally reads the previously accepted
scene-diff output directory and verifies its tracked acceptance SHA-256.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_pptx import audit
from edit_native import N, _load, _shapes, patch_pptx, set_semantic_metadata
from scene_compiler import SceneCompiler
from scene_diff import _file_hash, compare_pptx, diff_scenes, write_report
from scene_update import UpdateRefused, apply_update, create_update_plan, revert_update


def _copy_new(source, destination):
    with destination.open('xb') as handle:
        handle.write(Path(source).read_bytes())


def _objects(scene):
    return {row['id']: row for row in scene['objects']}


def _mutate_copy(source, destination, mutate):
    _, infos, members, comment, slides = _load(source)
    root = slides[0][2]
    objects = {row['metadata'].get('scene_id'): node for row, node in _shapes(root)}
    mutate(root, objects)
    members[slides[0][1]] = E.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
    with destination.open('xb') as handle, ZipFile(handle, 'w') as package:
        package.comment = comment
        for info in infos:
            package.writestr(info, members[info.filename])


def _compile(scene, folder):
    folder.mkdir(parents=True, exist_ok=False)
    compiled = SceneCompiler().compile(scene)
    baseline = folder / 'baseline.pptx'
    compiled.canvas.save(baseline)
    write_report(folder / 'baseline.scene.json', compiled.record())
    return baseline


def _run_case(folder, base, revised, baseline, latest, *, expect):
    folder.mkdir(parents=True, exist_ok=True)
    write_report(folder / 'base.scene-ir.json', base)
    write_report(folder / 'revised.scene-ir.json', revised)
    files = [(p, _file_hash(p)) for p in (folder / 'base.scene-ir.json', folder / 'revised.scene-ir.json')]
    plan = create_update_plan(base, revised, baseline, latest, scene_files=files)
    write_report(folder / 'update.plan.json', plan.record())
    if plan.payload['status'] != expect:
        raise AssertionError({'case': folder.name, 'status': plan.payload['status'], 'refusals': plan.payload['refusals']})
    output = folder / 'updated.pptx'
    if expect == 'blocked':
        try:
            apply_update(plan, output)
        except UpdateRefused:
            pass
        else:
            raise AssertionError('blocked plan was applied')
        if output.exists() or output.with_suffix('.journal.json').exists():
            raise AssertionError('failed case published partial output')
    else:
        apply_update(plan, output)
        reverted = folder / 'reverted.pptx'
        revert_update(output, output.with_suffix('.journal.json'), reverted)
        if reverted.read_bytes() != Path(latest).read_bytes():
            raise AssertionError('revert did not restore exact retained input')
        repeated = create_update_plan(base, revised, baseline, output, scene_files=files)
        if repeated.payload['status'] != 'noop':
            raise AssertionError('desired values were applied twice')
        write_report(folder / 'already-satisfied.plan.json', repeated.record())
        apply_update(repeated, folder / 'noop-copy.pptx')
        if (folder / 'noop-copy.pptx').read_bytes() != output.read_bytes():
            raise AssertionError('noop changed bytes')
    return {'status': plan.payload['status'], 'plan_sha256': plan.sha256,
            'refusals': plan.payload['refusals'], 'decisions': plan.payload['decisions'],
            'preserved_manual_ids': [r['scene_id'] for r in plan.payload['preserved_manual_changes']],
            'output': str(output) if expect != 'blocked' else None}


def _workflow(folder, baseline, latest, objects, *, accepted_fixture_root=None):
    python = '/Users/yangz/Python/venvs/office/bin/python'
    updater = str(ROOT / 'scripts/scene_update.py')
    renderer = str(ROOT / 'scripts/render_powerpoint.py')
    result = {
        'working_directory': str(ROOT),
        'generate': [python, '-B', str(Path(__file__).resolve()), '--out-dir', str(folder.parent / 'fresh-reproduction')],
        'plan': [python, '-B', updater, 'plan', '--base-scene', str(folder / 'base.scene-ir.json'),
                 '--revised-scene', str(folder / 'revised.scene-ir.json'), '--baseline-pptx', str(baseline),
                 '--edited-pptx', str(latest), '--plan', str(folder / 'main-verification.plan.json')],
        'apply': [python, '-B', updater, 'apply', '--plan', str(folder / 'main-verification.plan.json'),
                  '--output', str(folder / 'main-verification-updated.pptx')],
        'render': [python, '-B', renderer, str(folder / 'main-verification-updated.pptx'),
                   '--out-dir', str(folder / 'main-powerpoint-render'), '--roundtrip'],
        'revert': [python, '-B', updater, 'revert', '--output-pptx', str(folder / 'main-verification-updated.pptx'),
                   '--source-journal', str(folder / 'main-verification-updated.journal.json'),
                   '--output', str(folder / 'main-verification-reverted.pptx')],
        'native_edit_objects': objects,
        'native_edit_instruction': 'Main session: move each selected output shape via the existing native API on a new copy, save, reopen, verify non-target content. Do not use computer-use or alter these retained fixtures.',
        'expected_boundary': 'Render/save may normalize a copy. A journal revert requires the exact original tool output; later PowerPoint-saved edits must be refused by hash.',
        'powerpoint_in_this_worker': 'not_run',
    }
    if accepted_fixture_root is not None:
        result['generate'].extend(['--accepted-fixture-root', str(accepted_fixture_root)])
    return result


def _accepted_fixture(out, supplied_root):
    accepted = json.loads((ROOT / 'assets/validation/parallel-integration-macos-20261203.json').read_text())
    evidence = accepted['cases']['scene-diff']
    saved = supplied_root / 'baseline-powerpoint/powerpoint-roundtrip.pptx'
    expected = evidence['audits']['roundtrip']['sha256']
    if _file_hash(saved) != expected:
        raise ValueError('supplied saved fixture does not match tracked acceptance hash')
    original = supplied_root / 'baseline.pptx'
    if _file_hash(original) != evidence['audits']['generated']['sha256']:
        raise ValueError('supplied original fixture does not match tracked acceptance hash')
    before_hashes = {str(p): _file_hash(p) for p in (saved, original, supplied_root / 'baseline.scene.json')}
    folder = out / 'accepted-powerpoint-baseline'
    folder.mkdir()
    baseline = folder / 'accepted-saved-baseline.pptx'
    _copy_new(saved, baseline)
    base = json.loads((supplied_root / 'baseline.scene.json').read_text())['source_scene']
    revised = deepcopy(base)
    _objects(revised)['inlet-label']['geometry']['text'] = 'Feed from guarded source update'
    latest = folder / 'latest-simulated-edit-on-saved-file.pptx'
    patch_pptx(baseline, latest, [{'slide': 1, 'name': 'outlet-label', 'text': 'User branch A annotation'}],
               expected_sha256=expected)
    result = _run_case(folder, base, revised, baseline, latest, expect='ready')
    normalization = compare_pptx(original, saved)
    write_report(folder / 'original-to-accepted-save.report.json', normalization)
    result['inherited_powerpoint_evidence'] = {'version': accepted['powerpoint_version'],
                                             'fixture_sha256': expected, 'render': 'previously_accepted',
                                             'new_worker_powerpoint_operation': 'not_run'}
    result['known_normalization_fields'] = sum(c['class'] == 'known_normalization'
        for row in normalization['objects'] for c in row['field_classification'])
    result['unignored_package_context_changes'] = normalization['unanalyzed_changed_parts']
    native = supplied_root / 'native-edit/native-moved.pptx'
    if native.is_file():
        if _file_hash(native) != evidence['audits']['native_moved']['sha256']:
            raise ValueError('native moved fixture does not match tracked acceptance hash')
        before_hashes[str(native)] = _file_hash(native)
        native_copy = folder / 'accepted-native-moved.pptx'
        _copy_new(native, native_copy)
        native_plan = create_update_plan(base, revised, baseline, native_copy)
        write_report(folder / 'actual-native-move.plan.json', native_plan.record())
        result['actual_native_move_plan_status'] = native_plan.payload['status']
        result['actual_native_move_plan_refusals'] = native_plan.payload['refusals']
        # This specific moved file already has its own accepted SHA/audit in
        # the prior evidence. Select it explicitly as the accepted PPTX state;
        # do not globally waive the changes against a different baseline.
        native_case = folder / 'explicit-accepted-native-state'
        result['explicit_accepted_native_state'] = _run_case(native_case, base, revised,
                                                             native_copy, native_copy, expect='ready')
        native_result = compare_pptx(native_copy, native_case / 'updated.pptx')
        if native_result['manual_change_ids'] != ['inlet-label']:
            raise AssertionError('accepted native group move was altered')
        result['explicit_accepted_native_state']['preserved_actual_powerpoint_move'] = 'chip'
        result['explicit_accepted_native_state']['accepted_sha256'] = before_hashes[str(native)]
        write_report(native_case / 'main-powerpoint-workflow.json',
                     _workflow(native_case, native_copy, native_copy, ['inlet-label', 'chip'],
                               accepted_fixture_root=supplied_root))
    write_report(folder / 'main-powerpoint-workflow.json', _workflow(folder, baseline, latest,
                 ['inlet-label', 'outlet-label', 'chip'], accepted_fixture_root=supplied_root))
    for path, digest in before_hashes.items():
        if _file_hash(path) != digest:
            raise AssertionError('supplied fixture was modified')
    result['supplied_fixtures_unchanged'] = before_hashes
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--accepted-fixture-root', type=Path)
    args = parser.parse_args(argv)
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    base = json.loads((ROOT / 'examples/scenes/anchored-flow.json').read_text())
    success = out / 'disjoint-update'
    baseline = _compile(base, success)
    revised = deepcopy(base)
    _objects(revised)['cell']['style']['fill'][0] = '6699BB'
    _objects(revised)['cell-label']['geometry']['text'] = 'Updated measurement cell'
    _objects(revised)['Source']['geometry']['x'] += 12
    latest = success / 'latest-user-edited.pptx'
    patch_pptx(baseline, latest, [{'slide': 1, 'name': 'feed-label', 'text': 'User named inlet', 'move_mm': [-2, 1]}])
    cases = {'disjoint-update': _run_case(success, base, revised, baseline, latest, expect='ready')}
    write_report(success / 'main-powerpoint-workflow.json', _workflow(success, baseline, latest, ['cell', 'cell-label', 'Source']))
    conflict = out / 'same-property-conflict'
    conflict.mkdir()
    conflict_latest = conflict / 'latest-user-edited.pptx'
    patch_pptx(baseline, conflict_latest, [{'slide': 1, 'name': 'cell', 'fill_rgb': 'DD7755'}])
    cases[conflict.name] = _run_case(conflict, base, revised, baseline, conflict_latest, expect='blocked')
    group = out / 'group-rebuild-refused'
    group_revised = deepcopy(base)
    _objects(group_revised)['sensor']['children'][0]['geometry']['width'] += 30
    cases[group.name] = _run_case(group, base, group_revised, baseline, latest, expect='blocked')
    rich = out / 'rich-text-refused'
    rich.mkdir()
    rich_latest = rich / 'latest-rich-text.pptx'
    def rich_text(root, objects):
        paragraph = objects['cell-label'].find('p:txBody/a:p', N)
        run = paragraph.find('a:r', N)
        run.find('a:t', N).text = 'Measurement '
        second = deepcopy(run)
        second.find('a:t', N).text = 'cell'
        paragraph.insert(list(paragraph).index(run) + 1, second)
    _mutate_copy(baseline, rich_latest, rich_text)
    cases[rich.name] = _run_case(rich, base, revised, baseline, rich_latest, expect='blocked')
    unknown = out / 'unknown-baseline-deletion-refused'
    unknown.mkdir()
    unknown_baseline = unknown / 'baseline-with-unknown.pptx'
    def unknown_object(root, objects):
        child = deepcopy(objects['cell'])
        child.find('p:nvSpPr/p:cNvPr', N).set('id', '9000')
        set_semantic_metadata(child, {})
        root.find('p:cSld/p:spTree', N).append(child)
    _mutate_copy(baseline, unknown_baseline, unknown_object)
    cases[unknown.name] = _run_case(unknown, base, revised, unknown_baseline, latest, expect='blocked')
    context = out / 'package-context-refused'
    context.mkdir()
    context_latest = context / 'latest-background.pptx'
    def background(root, objects):
        bg = E.Element('{' + N['p'] + '}bg')
        fill = E.SubElement(E.SubElement(bg, '{' + N['p'] + '}bgPr'), '{' + N['a'] + '}solidFill')
        E.SubElement(fill, '{' + N['a'] + '}srgbClr', val='F2F4F5')
        root.find('p:cSld', N).insert(0, bg)
    _mutate_copy(baseline, context_latest, background)
    cases[context.name] = _run_case(context, base, revised, baseline, context_latest, expect='blocked')
    paths = out / 'path-rebuild-refused'
    path_base = json.loads((ROOT / 'examples/scenes/microfluidic-splitter.json').read_text())
    path_baseline = _compile(path_base, paths)
    path_revised = deepcopy(path_base)
    _objects(path_revised)['chip']['children'][1]['geometry']['commands'][2][3] += 20
    cases[paths.name] = _run_case(paths, path_base, path_revised, path_baseline, path_baseline, expect='blocked')
    mesh = json.loads((ROOT / 'examples/scenes/mesh-polyhedra.json').read_text())
    mesh_revised = deepcopy(mesh)
    mesh_revised['parameters']['separation'] += .4
    mesh_report = diff_scenes(mesh, mesh_revised)
    write_report(out / 'mesh-comparison.report.json', mesh_report)
    if not mesh_report['affected_ids']:
        raise AssertionError('mesh adapter missed changed visible geometry')
    if args.accepted_fixture_root:
        cases['accepted-powerpoint-baseline'] = _accepted_fixture(out, args.accepted_fixture_root.resolve())
    audits = {}
    for path in sorted(out.rglob('*.pptx')):
        result = audit(path, require_native=True)
        if result['errors'] or result['warnings']:
            raise ValueError({'file': str(path), 'audit': result})
        with ZipFile(path) as package:
            if package.testzip() is not None:
                raise AssertionError('ZIP integrity failure')
            for name in package.namelist():
                if name.endswith(('.xml', '.rels')):
                    E.fromstring(package.read(name))
        audits[str(path.relative_to(out))] = {'sha256': _file_hash(path), 'errors': 0, 'warnings': 0,
                                              'zip_integrity': 'pass', 'xml_parts_parse': 'pass'}
    manifest = {'schema_version': 1, 'generator_sha256': _file_hash(__file__), 'cases': cases,
                'audits': audits, 'mesh_adapter_actual_affected_ids': mesh_report['affected_ids'],
                'scientific_scope': 'Existing conceptual flow and microfluidic diagrams; no inferred device parameters or simulation.',
                'powerpoint_in_this_worker': 'not_run',
                'pending_powerpoint_objects': ['cell', 'cell-label', 'Source', 'inlet-label', 'outlet-label', 'chip']}
    write_report(out / 'integration-manifest.json', manifest)
    print('Guarded update cases verified: ' + str(out))
    return manifest


if __name__ == '__main__':
    main()
