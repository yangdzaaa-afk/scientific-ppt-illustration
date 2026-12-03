# SPDX-License-Identifier: MIT
"""Six two-round workflows for explicit, finite conflict resolution.

This generator approves only its own declared fixture changes. It never starts
PowerPoint, modifies supplied fixtures, or chooses decisions for external files.
The saved-context workflows require SHA-bound round-two acceptance fixtures.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
from zipfile import ZipFile

from lxml import etree as E
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_pptx import audit
from edit_native import patch_pptx
from scene_baseline import (accept_bundle, inspect_acceptance, load_bundle,
                            plan_from_bundle, require_regeneration_safe, seed_bundle)
from scene_compiler import SceneCompiler
from scene_diff import _file_hash, write_report
from scene_resolution import (apply_resolution, preview_resolution, resolve_report,
                              revert_resolution)
from scene_update import apply_update

N = {'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
     'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
META = '{urn:scientific-ppt-illustration:semantic}metadata'
PIXEL_EMU = 10160  # Established Canvas unit; independent direct-coordinate oracle.


def _copy_new(source, destination):
    with Path(destination).open('xb') as handle:
        handle.write(Path(source).read_bytes())


def _parts(path):
    with ZipFile(path) as package:
        if package.testzip() is not None:
            raise AssertionError('ZIP CRC failure')
        return ({name: package.read(name) for name in package.namelist()},
                package.infolist(), package.comment)


def _xml(data):
    return E.fromstring(data, E.XMLParser(resolve_entities=False, no_network=True,
                                         remove_comments=False, remove_pis=False))


def _objects(path):
    """Independent XML reader: only provenance identities match objects.

    This deliberately does not use edit_native inventory, scene_diff snapshots,
    resolution decisions or shape names to establish identity or actual values.
    """
    parts, _, _ = _parts(path)
    result = {}
    for part, data in parts.items():
        if not (part.startswith('ppt/slides/slide') and part.endswith('.xml')):
            continue
        root = _xml(data)
        for node in root.iter():
            if not isinstance(node.tag, str) or E.QName(node).localname not in ('sp', 'grpSp', 'cxnSp'):
                continue
            # A group search must use its own cNvPr rather than a child's data.
            identity = node.find({'sp': 'p:nvSpPr/p:cNvPr', 'grpSp': 'p:nvGrpSpPr/p:cNvPr',
                                  'cxnSp': 'p:nvCxnSpPr/p:cNvPr'}[E.QName(node).localname], N)
            metadata = identity.find('.//' + META) if identity is not None else None
            if metadata is None:
                raise AssertionError('fixture shape lacks provenance')
            record = json.loads(metadata.text)
            key = (record['source_sha256'], record['scene_id'])
            if key in result:
                raise AssertionError('fixture identity is not unique')
            transform = node.find('p:spPr/a:xfrm', N)
            if transform is None:
                transform = node.find('p:grpSpPr/a:xfrm', N)
            off = transform.find('a:off', N) if transform is not None else None
            rgb = node.find('p:spPr/a:solidFill/a:srgbClr', N)
            result[key] = {'node': node, 'part': part, 'name': identity.get('name'),
                'shape_id': int(identity.get('id')),
                'position': [int(off.get('x')), int(off.get('y'))] if off is not None else None,
                'fill_rgb': rgb.get('val') if rgb is not None else None,
                'text': ''.join(node.xpath('./p:txBody/a:p//a:t/text()', namespaces=N))}
    return result


def _values(path):
    return {scene_id: {key: value for key, value in row.items() if key != 'node'}
            for (_, scene_id), row in _objects(path).items()}


def _mutate(source, destination, callback):
    parts, infos, comment = _parts(source)
    rows = _objects(source)
    roots = {part: _xml(data) for part, data in parts.items()
             if part.startswith('ppt/slides/slide') and part.endswith('.xml')}
    by_id = {}
    for root in roots.values():
        for node in root.iter():
            if not isinstance(node.tag, str) or E.QName(node).localname not in ('sp', 'grpSp', 'cxnSp'):
                continue
            path = {'sp': 'p:nvSpPr/p:cNvPr', 'grpSp': 'p:nvGrpSpPr/p:cNvPr',
                    'cxnSp': 'p:nvCxnSpPr/p:cNvPr'}[E.QName(node).localname]
            metadata = node.find(path, N).find('.//' + META)
            by_id[json.loads(metadata.text)['scene_id']] = node
    callback(roots, by_id, parts)
    for part, root in roots.items():
        parts[part] = E.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
    with Path(destination).open('xb') as handle, ZipFile(handle, 'w') as package:
        package.comment = comment
        for info in infos:
            package.writestr(info, parts[info.filename])
    if set(rows) != set(_objects(destination)):
        raise AssertionError('fixture mutation changed provenance')


def fixture(variant, family):
    """Conceptual components, not inferred apparatus dimensions or a simulation."""
    return {'schema_version': 1, 'page': {'width': 900, 'height': 540},
        'metadata': {'scientific_scope': 'Conceptual finite-edit fixture; no physical scale or simulation'},
        'style': {'fill': 'BCD2DA', 'stroke': None, 'text_color': '354F60'}, 'objects': [
            {'id': 'title', 'type': 'text', 'geometry': {'x': 40, 'y': 28, 'width': 820,
                'height': 40, 'text': family + ' · explicit finite decisions'}, 'style': {'font_size': 24}},
            {'id': 'cell', 'type': 'rect' if variant == 0 else 'ellipse',
             'geometry': {'x': 75 + 15 * variant, 'y': 190, 'width': 180, 'height': 105},
             'style': {'fill': '83A8B9'}},
            {'id': 'label', 'type': 'text', 'geometry': {'x': 65, 'y': 125, 'width': 290,
                'height': 32, 'text': 'Sample stage'}, 'style': {'font_size': 18}},
            {'id': 'note', 'type': 'text', 'geometry': {'x': 45, 'y': 455, 'width': 810,
                'height': 35, 'text': 'Local annotation retained independently'}, 'style': {'font_size': 14}},
            {'id': 'curve', 'type': 'path', 'geometry': {'commands': [
                ['M', 350, 205], ['C', 400, 140, 450, 285, 505, 205], ['L', 505, 245], ['Z']]},
             'style': {'fill': 'B8CED5', 'stroke': '6C8793'}},
            {'id': 'assembly', 'type': 'group', 'transform': {'translate': [590, 185]}, 'children': [
                {'id': 'base', 'type': 'rect', 'geometry': {'x': 0, 'y': 80, 'width': 175, 'height': 28}},
                {'id': 'window', 'type': 'ellipse', 'geometry': {'x': 40, 'y': 0, 'width': 95,
                    'height': 65}, 'style': {'fill': '7FA0B3'}}]}]}


def _nodes(scene):
    return {node['id']: node for node in scene['objects']}


def _source_leaf(scene, identity, prop):
    """Direct fixture-source oracle, independent of compiler/resolver snapshots."""
    node = _nodes(scene)[identity]
    geometry = node.get('geometry', {})
    if prop == 'position':
        if node.get('layout') or node.get('transform'):
            return None
        values = [geometry.get('x'), geometry.get('y')]
        if not all(type(value) in (int, float) for value in values):
            return None
        return [round(value * PIXEL_EMU) for value in values]
    if prop == 'text':
        return geometry.get('text') if node['type'] == 'text' else None
    fill = node.get('style', {}).get('fill')
    if isinstance(fill, str):
        return fill
    return fill[0] if isinstance(fill, list) and len(fill) == 2 else None


def _seed(scene, folder, source_pptx=None):
    folder.mkdir(parents=True, exist_ok=False)
    original = folder / 'original.pptx'
    if source_pptx is None:
        SceneCompiler().compile(scene).canvas.save(original)
    else:
        _copy_new(source_pptx, original)
    write_report(folder / 'original.scene-ir.json', scene)
    return seed_bundle(scene, original, folder / 'bundle-0', actor='resolution fixture author',
                       reason='Exact generated fixture with independently checked provenance')


def _approve(bundle, candidate, destination, *, reason, plan=None, journal=None):
    preview = inspect_acceptance(bundle.path, candidate, plan=plan, journal=journal)
    save = preview['save_report']
    if save['refusals'] or preview['source_comparison'].get('refusals'):
        raise AssertionError(preview)
    # Fixture-only explicit author decisions about each declared input change.
    selection = {'report_sha256': save['report_sha256'],
                 'selected_tokens': [row['token'] for row in save['review_items']], 'writeback': []}
    write_report(destination.with_suffix('.preview.json'), preview)
    write_report(destination.with_suffix('.selection.json'), selection)
    accepted = accept_bundle(bundle.path, candidate, destination,
        selected_tokens=selection['selected_tokens'], report_sha256=selection['report_sha256'],
        actor='resolution fixture author', reason=reason, plan=plan, journal=journal)
    # Loading again checks all archived history bytes rather than a returned object alone.
    loaded = load_bundle(accepted.path)
    if loaded.sha256 != accepted.sha256:
        raise AssertionError('accepted bundle reload differs')
    for member, digest in bundle.manifest['files'].items():
        historical = (accepted.path / member if member.startswith('history/') else
                      accepted.path / 'history' / f"{bundle.manifest['revision']:04d}" / member)
        if not historical.is_file() or _file_hash(historical) != digest:
            raise AssertionError('old revision member was replaced: ' + member)
    old_manifest = accepted.path / 'history' / f"{bundle.manifest['revision']:04d}" / 'manifest.json'
    if _file_hash(old_manifest) != _file_hash(bundle.path / 'manifest.json'):
        raise AssertionError('old revision manifest was replaced')
    return accepted, {'review_items': save['review_items'], 'selected_tokens': selection['selected_tokens'],
                      'candidate_sha256': _file_hash(candidate), 'bundle_sha256': accepted.sha256}


def _expect_failure(folder, label, callback, *, outputs=()):
    try:
        callback()
    except (ValueError, TypeError, KeyError, OSError) as error:
        result = {'expected_refusal': True, 'exception': type(error).__name__, 'message': str(error),
                  'no_published_outputs': all(not Path(path).exists() for path in outputs)}
        if not result['no_published_outputs']:
            raise AssertionError('failure published output: ' + label)
        write_report(folder / (label + '.failure.json'), result)
        return result
    raise AssertionError('operation unexpectedly accepted: ' + label)


def _preserved(before, after, properties):
    """Independent whole-package and comment-preserving XML masked comparison."""
    left, _, left_comment = _parts(before)
    right, _, right_comment = _parts(after)
    if set(left) != set(right) or left_comment != right_comment:
        raise AssertionError('package members or ZIP comment changed')
    old, new = _objects(before), _objects(after)
    if set(old) != set(new):
        raise AssertionError('identity set changed')
    target_parts = set()
    def mask(node, attrs):
        if 'position' in attrs:
            off = node.find('p:spPr/a:xfrm/a:off', N)
            off.set('x', 'OWNED'); off.set('y', 'OWNED')
        if 'fill_rgb' in attrs:
            node.find('p:spPr/a:solidFill/a:srgbClr', N).set('val', 'OWNED')
        if 'text' in attrs:
            runs = node.findall('p:txBody/a:p/a:r/a:t', N)
            if len(runs) != 1:
                raise AssertionError('fixture text ceased to be simple')
            runs[0].text = 'OWNED'
    for key in old:
        scene_id = key[1]
        attrs = properties.get(scene_id, set())
        if attrs:
            target_parts.add(old[key]['part'])
        a, b = deepcopy(old[key]['node']), deepcopy(new[key]['node'])
        for node in (a, b):
            mask(node, attrs)
        if E.tostring(a, method='c14n', with_comments=True) != E.tostring(b, method='c14n', with_comments=True):
            raise AssertionError('unowned shape XML changed: ' + scene_id)
        # These nodes share their original slide roots. Mask all authorized
        # leaves, then compare the entire root to cover PI, tail and context.
        mask(old[key]['node'], attrs)
        mask(new[key]['node'], attrs)
    for part in target_parts:
        a = next(row['node'].getroottree().getroot() for row in old.values() if row['part'] == part)
        b = next(row['node'].getroottree().getroot() for row in new.values() if row['part'] == part)
        if E.tostring(a, method='c14n', with_comments=True) != E.tostring(b, method='c14n', with_comments=True):
            raise AssertionError('unowned slide context changed: ' + part)
    for part in left:
        if part not in target_parts and left[part] != right[part]:
            raise AssertionError('unrelated package member changed: ' + part)
    return {'identities': len(old), 'untouched_parts_exact': len(left) - len(target_parts),
            'zip_comment_exact': True, 'unowned_shape_xml_c14n_with_comments_exact': True,
            'unowned_entire_slide_xml_c14n_with_comments_exact': True,
            'new_media': sorted(set(p for p in right if p.startswith('ppt/media/')) -
                                set(p for p in left if p.startswith('ppt/media/')))}


def _selection(report, choices):
    actual = {(row['scene_id'], row['property']) for row in report.payload['items']}
    if actual != set(choices):
        raise AssertionError({'expected_choice_items': sorted(choices), 'actual': sorted(actual),
                              'hard_refusals': report.payload['hard_refusals']})
    return {'report_sha256': report.sha256, 'actor': 'resolution fixture author',
        'reason': 'Explicit fixture author choice for every exact report token',
        'decisions': [{'token': row['token'], 'choice': choices[(row['scene_id'], row['property'])]}
                      for row in report.payload['items']]}


def _round(bundle, revised, latest, folder, stem, choices, *, save_simulation=False):
    source = folder / (stem + '.scene-ir.json')
    write_report(source, revised)
    files = [(source, _file_hash(source))]
    default = plan_from_bundle(bundle.path, revised, latest, scene_files=files)
    write_report(folder / (stem + '.default-blocked.plan.json'), default.record())
    if default.payload['status'] != 'blocked':
        raise AssertionError('old default path silently resolved a conflict')
    _expect_failure(folder, stem + '-default-apply',
        lambda: apply_update(default, folder / (stem + '.must-not-publish.pptx')),
        outputs=[folder / (stem + '.must-not-publish.pptx'), folder / (stem + '.must-not-publish.journal.json')])
    report = preview_resolution(bundle.path, revised, latest, scene_files=files)
    if report.payload['hard_refusals']:
        raise AssertionError(report.payload['hard_refusals'])
    write_report(folder / (stem + '.resolution-report.json'), report.record())
    selection = _selection(report, choices)
    write_report(folder / (stem + '.resolution-selection.json'), selection)
    plan = resolve_report(report, selection)
    plan_path = folder / (stem + '.resolved.plan.json')
    write_report(plan_path, plan.record())
    _expect_failure(folder, stem + '-incomplete-selection', lambda: resolve_report(report,
        {**selection, 'decisions': selection['decisions'][:-1]}))
    _expect_failure(folder, stem + '-duplicate-selection', lambda: resolve_report(report,
        {**selection, 'decisions': selection['decisions'] + selection['decisions'][:1]}))
    _expect_failure(folder, stem + '-forged-token', lambda: resolve_report(report,
        {**selection, 'decisions': [{'token': '0' * 64, 'choice': 'keep_local'}] + selection['decisions'][1:]}))
    # Same immutable report, different explicit choices must produce a new plan.
    alternative = deepcopy(selection)
    alternative['decisions'][0]['choice'] = ('take_source' if alternative['decisions'][0]['choice'] == 'keep_local' else 'keep_local')
    other = resolve_report(report, alternative)
    if other.sha256 == plan.sha256:
        raise AssertionError('different explicit choices produced the same plan')
    write_report(folder / (stem + '.alternative.plan.json'), other.record())
    output = folder / (stem + '.pptx')
    journal = output.with_suffix('.journal.json')
    apply_resolution(plan, output)
    before_values, after_values, accepted_values = _values(latest), _values(output), _values(bundle.pptx)
    properties = {}
    for identity in _nodes(bundle.scene):
        for prop in ('position', 'fill_rgb', 'text'):
            old = _source_leaf(bundle.scene, identity, prop)
            new = _source_leaf(revised, identity, prop)
            if old != new:
                if old is None or new is None:
                    raise AssertionError('fixture oracle cannot uniquely evaluate changed source leaf')
                properties.setdefault(identity, set()).add(prop)
    actual_decisions = []
    for item in report.payload['items']:
        identity, prop = item['scene_id'], item['property']
        oracle = {'B': _source_leaf(bundle.scene, identity, prop),
                  'A': accepted_values[identity][prop], 'C': before_values[identity][prop],
                  'D': _source_leaf(revised, identity, prop)}
        if any(item[key] != value for key, value in oracle.items()):
            raise AssertionError({'report_four_values_disagree_with_independent_sources': identity,
                                  'property': prop, 'oracle': oracle, 'item': item})
        expected = oracle['C'] if choices[(identity, prop)] == 'keep_local' else oracle['D']
        if after_values[identity][prop] != expected:
            raise AssertionError({'scene_id': identity, 'property': prop,
                                  'expected': expected, 'actual': after_values[identity][prop]})
        actual_decisions.append({'scene_id': identity, 'property': prop, 'choice': choices[(identity, prop)],
                                 'B': item['B'], 'A': item['A'], 'C': item['C'], 'D': item['D'],
                                 'actual_xml': after_values[identity][prop]})
    for identity in before_values:
        for prop in ('position', 'fill_rgb', 'text'):
            expected = before_values[identity][prop]
            if prop in properties.get(identity, set()) and choices.get((identity, prop)) != 'keep_local':
                expected = _source_leaf(revised, identity, prop)
            if after_values[identity][prop] != expected:
                raise AssertionError({'unexpected_final_property': identity, 'property': prop,
                                      'expected': expected, 'actual': after_values[identity][prop]})
    preservation = _preserved(latest, output, properties)
    reverted = folder / (stem + '.reverted.pptx')
    revert_resolution(output, journal, reverted)
    if reverted.read_bytes() != Path(latest).read_bytes():
        raise AssertionError('resolution revert did not restore exact retained input')
    output_digest = _file_hash(output)
    _expect_failure(folder, stem + '-existing-output', lambda: apply_resolution(plan, output))
    if _file_hash(output) != output_digest:
        raise AssertionError('repeat apply changed existing output')
    candidate = output
    if save_simulation:
        candidate = folder / (stem + '.simulated-save.pptx')
        def core_change(roots, objects, parts):
            core = _xml(parts['docProps/core.xml'])
            core.find('{http://purl.org/dc/terms/}modified').text = '2026-12-03T19:41:00Z'
            parts['docProps/core.xml'] = E.tostring(core, xml_declaration=True, encoding='UTF-8', standalone=True)
        _mutate(output, candidate, core_change)
        # A new save context cannot be smuggled into a conflict choice.
        unknown = preview_resolution(bundle.path, revised, candidate, scene_files=files)
        write_report(folder / (stem + '.unaccepted-save.resolution-report.json'), unknown.record())
        if not unknown.payload['hard_refusals']:
            raise AssertionError('new package context entered resolution without acceptance')
        _expect_failure(folder, stem + '-save-context-resolution',
                        lambda: resolve_report(unknown, _selection(unknown,
                            {(row['scene_id'], row['property']): 'keep_local' for row in unknown.payload['items']})))
    accepted, acceptance = _approve(bundle, candidate, folder / (stem + '.accepted'), plan=plan_path,
        journal=journal, reason='Explicit source advance plus fixture local choices and individually reviewed save evidence')
    if accepted.scene != revised:
        raise AssertionError('accepted source did not advance to D')
    if _values(accepted.pptx) != after_values:
        raise AssertionError('accepted candidate finite XML changed')
    try:
        require_regeneration_safe(accepted.path)
    except ValueError:
        regeneration = 'blocked_with_retained_overrides'
    else:
        raise AssertionError('fixture manual overrides lost regeneration protection')
    return accepted, {'round': stem, 'default_status': default.payload['status'],
        'report_sha256': report.sha256, 'plan_sha256': plan.sha256,
        'input': str(latest), 'output': str(output), 'journal': str(journal),
        'plan': str(plan_path), 'source': str(source), 'candidate': str(candidate),
        'actual_decisions': actual_decisions, 'before_values': before_values, 'after_values': after_values,
        'changed_finite_properties': {key: sorted(value) for key, value in properties.items()},
        'preservation': preservation, 'revert_exact': True, 'acceptance': acceptance,
        'final_revision': accepted.manifest['revision'], 'accepted_bundle': str(accepted.path),
        'regeneration': regeneration}


def _calibration(folder, parent, first, revised2, object_names):
    python = sys.executable
    resolver = str(ROOT / 'scripts/scene_resolution.py')
    baseline = str(ROOT / 'scripts/scene_baseline.py')
    saved = folder / 'main-powerpoint' / 'powerpoint-roundtrip.pptx'
    saved_bundle = folder / 'main-save-accepted'
    actual_report = folder / 'main-next.resolution-report.json'
    actual_selection = folder / 'main-next.reviewed-resolution-selection.json'
    actual_plan = folder / 'main-next.resolved.plan.json'
    next_output = folder / 'main-next.pptx'
    return {'powerpoint_in_worker': 'not_run', 'working_directory': str(ROOT),
        'source_parent_bundle': str(parent.path), 'representative_objects': object_names,
        'input': first['output'], 'expected_first_round': first['actual_decisions'],
        'render_save': [python, '-B', str(ROOT / 'scripts/render_powerpoint.py'), first['output'],
                        '--out-dir', str(saved.parent), '--roundtrip'],
        'native_edit_instruction': 'On a new copy, move cell (or readout-label), edit label text or explicit RGB, save and reopen with the native API. Keep original tool output for exact revert. Inspect every actual save token before accepting.',
        'inspect_save': [python, '-B', baseline, 'inspect', '--bundle', str(parent.path),
            '--candidate', str(saved), '--plan', first['plan'], '--journal', first['journal'],
            '--report', str(folder / 'main-save.preview.json')],
        'save_selection_template': {'path': str(folder / 'main-save.reviewed-selection.json'),
            'report_sha256': '<actual save_report.report_sha256>', 'selected_tokens': ['<each concrete reviewed save token>'], 'writeback': []},
        'accept_save': [python, '-B', baseline, 'accept', '--bundle', str(parent.path), '--candidate', str(saved),
            '--plan', first['plan'], '--journal', first['journal'], '--selection', str(folder / 'main-save.reviewed-selection.json'),
            '--output-bundle', str(saved_bundle), '--actor', 'main acceptance reviewer',
            '--reason', 'Reviewed concrete native edit and PowerPoint save evidence'],
        'next_preview': [python, '-B', resolver, 'preview', '--bundle', str(saved_bundle),
            '--revised-scene', str(revised2), '--latest', str(saved_bundle / 'baseline.pptx'), '--report', str(actual_report)],
        'next_default_plan_expected_blocked': [python, '-B', baseline, 'plan', '--bundle', str(saved_bundle),
            '--revised-scene', str(revised2), '--latest', str(saved_bundle / 'baseline.pptx'),
            '--output-plan', str(folder / 'main-next.default-blocked.plan.json')],
        'resolution_selection_template': {'path': str(actual_selection), 'report_sha256': '<actual resolution report SHA>',
            'actor': 'main acceptance reviewer', 'reason': 'Reviewed four values and each exact conflict token',
            'decisions': [{'token': '<actual per-item token>', 'choice': '<keep_local or take_source>'}]},
        'next_resolve': [python, '-B', resolver, 'resolve', '--report', str(actual_report),
                         '--selection', str(actual_selection), '--plan', str(actual_plan)],
        'next_apply': [python, '-B', resolver, 'apply', '--plan', str(actual_plan), '--output', str(next_output)],
        'next_inspect': [python, '-B', baseline, 'inspect', '--bundle', str(saved_bundle),
            '--candidate', str(next_output), '--plan', str(actual_plan), '--journal', str(next_output.with_suffix('.journal.json')),
            '--report', str(folder / 'main-next.acceptance-preview.json')],
        'next_save_selection_template': {'path': str(folder / 'main-next.reviewed-save-selection.json'),
            'report_sha256': '<actual next save_report.report_sha256>', 'selected_tokens': ['<each concrete reviewed save token>'], 'writeback': []},
        'next_accept': [python, '-B', baseline, 'accept', '--bundle', str(saved_bundle),
            '--candidate', str(next_output), '--plan', str(actual_plan),
            '--journal', str(next_output.with_suffix('.journal.json')),
            '--selection', str(folder / 'main-next.reviewed-save-selection.json'),
            '--output-bundle', str(folder / 'main-next.accepted'), '--actor', 'main acceptance reviewer',
            '--reason', 'Reviewed fresh second-round resolution and actual save evidence'],
        'revert_first_exact_tool_output': [python, '-B', resolver, 'revert', '--output-pptx', first['output'],
            '--source-journal', first['journal'], '--output', str(folder / 'main-first.reverted.pptx')],
        'revert_next': [python, '-B', resolver, 'revert', '--output-pptx', str(next_output),
            '--source-journal', str(next_output.with_suffix('.journal.json')), '--output', str(folder / 'main-next.reverted.pptx')],
        'boundary': 'Conflict tokens and save-review tokens are distinct. A saved/recompressed output cannot use exact journal revert. This workflow does not inverse-model path/group/mesh parameters.'}


def finite_cases(out):
    results = {}
    for family in ('fluid', 'materials'):
        for variant in (0, 1):
            name = family + ('-rect' if variant == 0 else '-ellipse')
            folder = out / name
            scene = fixture(variant, family)
            parent = _seed(scene, folder)
            preparation = None
            if family == 'materials':
                complex_edit = folder / 'simulated-local-group-path.pptx'
                def complex_changes(roots, objects, parts):
                    off = objects['assembly'].find('p:grpSpPr/a:xfrm/a:off', N)
                    off.set('x', str(int(off.get('x')) + 72000 + variant * 36000))
                    point = objects['curve'].find('p:spPr/a:custGeom/a:pathLst/a:path/a:cubicBezTo/a:pt', N)
                    point.set('y', str(int(point.get('y')) - 48000 - variant * 12000))
                    objects['curve'].append(E.Comment('Declared local path override remains byte protected'))
                _mutate(parent.pptx, complex_edit, complex_changes)
                parent, preparation = _approve(parent, complex_edit, folder / 'prepared-local-overrides',
                    reason='Fixture-only review of explicitly declared group position, path control point and comment overrides')
            initial_parent = parent
            latest = folder / 'simulated-local-before-round1.pptx'
            operations = [{'slide': 1, 'name': 'cell', 'move_mm': [4 + variant, -2 - variant]},
                          {'slide': 1, 'name': 'note', 'text': 'User note survives both resolved source revisions'}]
            revised1 = deepcopy(scene)
            nodes = _nodes(revised1)
            nodes['cell']['geometry']['x'] += 35 + 5 * variant
            nodes['cell']['geometry']['y'] += 18 + variant
            nodes['cell']['style']['fill'] = '528DA8' if variant == 0 else 'A98B58'
            if family == 'fluid':
                operations.append({'slide': 1, 'name': 'label', 'text': 'User stage wording'})
                nodes['label']['geometry']['text'] = 'Source stage wording 1'
                choices1 = {('cell', 'position'): 'keep_local' if variant == 0 else 'take_source',
                            ('label', 'text'): 'take_source' if variant == 0 else 'keep_local'}
            else:
                operations.append({'slide': 1, 'name': 'cell', 'fill_rgb': 'D18D63'})
                choices1 = {('cell', 'position'): 'keep_local' if variant == 0 else 'take_source',
                            ('cell', 'fill_rgb'): 'take_source' if variant == 0 else 'keep_local'}
            patch_pptx(parent.pptx, latest, operations)
            first_bundle, first = _round(parent, revised1, latest, folder, 'round1', choices1)
            revised2 = deepcopy(first_bundle.scene)
            nodes = _nodes(revised2)
            nodes['cell']['geometry']['x'] += 21
            nodes['cell']['geometry']['y'] -= 11
            nodes['cell']['style']['fill'] = '3D748E' if variant == 0 else '8C6F42'
            if family == 'fluid':
                nodes['label']['geometry']['text'] = 'Source stage wording 2'
                choices2 = {('cell', 'position'): 'keep_local'} if variant == 0 else {('label', 'text'): 'keep_local'}
            else:
                nodes['label']['geometry']['text'] = 'Second source material label'
                choices2 = {('cell', 'position'): 'keep_local'} if variant == 0 else {('cell', 'fill_rgb'): 'keep_local'}
            final, second = _round(first_bundle, revised2, first_bundle.pptx, folder, 'round2', choices2)
            if _values(final.pptx)['note']['text'] != 'User note survives both resolved source revisions':
                raise AssertionError('unrelated manual note was lost')
            if family == 'materials':
                blocked = deepcopy(final.scene)
                _nodes(blocked)['assembly']['transform']['translate'][1] += 15
                _nodes(blocked)['curve']['geometry']['commands'][1][1] += 12
                _nodes(blocked)['cell']['geometry']['x'] += 7
                report = preview_resolution(final.path, blocked, final.pptx)
                write_report(folder / 'group-path-target.hard-refusal-report.json', report.record())
                if not report.payload['hard_refusals']:
                    raise AssertionError('unsupported group/path target was offered for resolution')
                _expect_failure(folder, 'group-path-keep-local-cannot-bypass',
                    lambda: resolve_report(report, _selection(report,
                        {(r['scene_id'], r['property']): 'keep_local' for r in report.payload['items']})))
            calibration = _calibration(folder, initial_parent, first, folder / 'round2.scene-ir.json',
                                       ['cell', 'label', 'note', 'curve', 'assembly'])
            write_report(folder / 'powerpoint-calibration.json', calibration)
            results[name] = {'family': family, 'variant': variant, 'rounds': [first, second],
                'preparation': preparation, 'final_bundle': str(final.path),
                'lineage': json.loads((final.path / 'lineage.json').read_text()),
                'powerpoint_this_round': 'not_run', 'simulation': 'XML/native-editor fixture mutations, not PowerPoint'}
    return results


def saved_cases(out, fixture_root):
    evidence_path = ROOT / 'assets/validation/round2-integration-macos-20261203.json'
    evidence = json.loads(evidence_path.read_text())
    expected = evidence['cases']['guarded-updates']['disjoint']['audits']
    source_path = fixture_root / 'disjoint-update/base.scene-ir.json'
    baseline = fixture_root / 'disjoint-update/baseline.pptx'
    scene = json.loads(source_path.read_text())
    source_inputs = {str(source_path): _file_hash(source_path), str(baseline): _file_hash(baseline)}
    originals = [('saved-context-roundtrip', 'roundtrip', fixture_root / 'disjoint-update/powerpoint/powerpoint-roundtrip.pptx'),
                 ('saved-context-native-moved', 'native_moved', fixture_root / 'disjoint-update/native-edit/native-moved.pptx')]
    results = {}
    for variant, (name, kind, actual) in enumerate(originals):
        if _file_hash(actual) != expected[kind]['sha256']:
            raise ValueError('real PowerPoint fixture does not match root evidence: ' + str(actual))
        source_inputs[str(actual)] = _file_hash(actual)
        folder = out / name
        parent = _seed(scene, folder, baseline)
        saved = folder / 'inherited-actual-powerpoint-save.pptx'
        _copy_new(actual, saved)
        # This is explicit acceptance of a SHA-identified historical file, not
        # migration by editing an old bundle fingerprint or automatic waiver.
        parent, preparation = _approve(parent, saved, folder / 'prepared-real-save-accepted',
            reason='Fixture author reviewed every prior real PowerPoint save and finite/manual source difference by exact root-evidence SHA')
        latest = folder / 'simulated-local-before-round1.pptx'
        patch_pptx(parent.pptx, latest, [{'slide': 1, 'name': 'readout-label', 'text': 'User readout wording'}])
        # A writer can change the inherited PowerPoint ZIP representation as
        # well as the declared text. Review this generator-owned candidate in
        # the save protocol first; conflict tokens cannot approve its container.
        source_before_latest_acceptance = deepcopy(parent.scene)
        parent, latest_acceptance = _approve(parent, latest,
            folder / 'prepared-local-editor-context-accepted',
            reason='Fixture author separately reviewed the declared readout text and every ZIP member metadata change made while writing this inherited PowerPoint file')
        if parent.scene != source_before_latest_acceptance:
            raise AssertionError('accepting fixture latest unexpectedly advanced source B')
        if _values(parent.pptx) != _values(latest):
            raise AssertionError('accepted fixture latest values changed')
        initial_parent = parent
        revised1 = deepcopy(parent.scene)
        nodes = _nodes(revised1)
        nodes['cell-label']['geometry']['text'] = 'Source saved-stage wording 1'
        nodes['readout-label']['geometry']['text'] = 'Source readout wording 1'
        nodes['Scope']['geometry']['text'] = 'Source annotation changes without rebuilding saved native shapes'
        choices1 = {('cell-label', 'text'): 'keep_local' if variant == 0 else 'take_source',
                    ('readout-label', 'text'): 'take_source' if variant == 0 else 'keep_local'}
        first_bundle, first = _round(parent, revised1, latest, folder, 'round1', choices1, save_simulation=True)
        revised2 = deepcopy(first_bundle.scene)
        nodes = _nodes(revised2)
        nodes['cell-label']['geometry']['text'] = 'Source saved-stage wording 2'
        nodes['readout-label']['geometry']['text'] = 'Source readout wording 2'
        nodes['Source']['geometry']['text'] = 'Second source revision retains explicitly accepted PowerPoint context'
        choices2 = {('cell-label', 'text'): 'keep_local'} if variant == 0 else {('readout-label', 'text'): 'keep_local'}
        final, second = _round(first_bundle, revised2, first_bundle.pptx, folder, 'round2', choices2)
        if not final.manifest['package_context_overrides']:
            raise AssertionError('inherited saved package overrides were lost')
        write_report(folder / 'powerpoint-calibration.json', _calibration(folder, initial_parent, first,
            folder / 'round2.scene-ir.json', ['cell-label', 'readout-label', 'Source', 'sensor']))
        results[name] = {'family': 'saved-context', 'variant': kind, 'rounds': [first, second],
            'preparation': preparation, 'latest_fixture_acceptance': latest_acceptance,
            'latest_fixture_accepted_bundle': str(initial_parent.path),
            'latest_fixture_acceptance_keeps_source_B': True, 'final_bundle': str(final.path),
            'lineage': json.loads((final.path / 'lineage.json').read_text()),
            'historical_powerpoint_fixture': {'path': str(actual), 'sha256': expected[kind]['sha256'],
                'root_evidence': str(evidence_path), 'root_evidence_sha256': _file_hash(evidence_path),
                'powerpoint_version': evidence.get('powerpoint_version'), 'status': 'inherited_prior_real_save'},
            'simulation': 'New text/core mutations are file-level simulations', 'powerpoint_this_round': 'not_run'}
    for path, digest in source_inputs.items():
        if _file_hash(path) != digest:
            raise AssertionError('read-only supplied fixture changed: ' + path)
    return results, source_inputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--accepted-fixture-root', type=Path, required=True,
                        help='Read-only root of hash-verified round2 updates-delivery acceptance outputs')
    args = parser.parse_args(argv)
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    source_hashes = {str(path): _file_hash(path) for path in (Path(__file__), ROOT / 'scripts/scene_resolution.py',
        ROOT / 'scripts/scene_baseline.py', ROOT / 'scripts/scene_update.py', ROOT / 'scripts/scene_versions.py')}
    cases = finite_cases(out)
    saved, inputs = saved_cases(out, args.accepted_fixture_root.resolve())
    cases.update(saved)
    audits, cache = {}, {}
    for pptx in sorted(out.rglob('*.pptx')):
        digest = _file_hash(pptx)
        if digest not in cache:
            result = audit(pptx, require_native=True)
            if result['errors'] or result['warnings'] or result['media_files']:
                raise AssertionError({'path': str(pptx), 'audit': result})
            with ZipFile(pptx) as package:
                if package.testzip() is not None:
                    raise AssertionError('ZIP integrity failure')
                for part in package.namelist():
                    if part.endswith(('.xml', '.rels')):
                        _xml(package.read(part))
            Presentation(pptx)  # Read-only package loader; no save or Office process.
            cache[digest] = {'errors': 0, 'warnings': 0, 'native_only': True,
                             'new_media': 0, 'zip_xml_parse': 'pass', 'python_pptx_readonly': 'pass'}
        audits[str(pptx.relative_to(out))] = {'sha256': digest, **cache[digest]}
    for path, digest in source_hashes.items():
        if _file_hash(path) != digest:
            raise AssertionError('runtime changed during benchmark: ' + path)
    failures = [str(path.relative_to(out)) for path in sorted(out.rglob('*.failure.json'))]
    summary = {'schema_version': 1, 'status': 'pass', 'interpreter': sys.executable,
        'command': [sys.executable, '-B', str(Path(__file__).resolve()), '--out-dir', str(out),
                    '--accepted-fixture-root', str(args.accepted_fixture_root.resolve())],
        'source_sha256': source_hashes, 'fixture_sha256': inputs, 'cases': cases,
        'failure_artifacts': failures, 'successful_resolution_rounds': sum(len(row['rounds']) for row in cases.values()),
        'powerpoint_worker': 'not_run', 'scientific_scope': 'Conceptual diagrams, finite native edits only',
        'coordinate_error': 'Direct coordinates round once to integer EMU; <=0.5 EMU per explicitly written coordinate',
        'cost': {'elapsed_seconds': time.monotonic() - started, 'unique_pptx_hashes': len(cache),
            'pptx_files_including_retained_history': len(audits),
            'independent_two_round_workflows': len(cases),
            'output_bytes': sum(p.stat().st_size for p in out.rglob('*') if p.is_file())}}
    write_report(out / 'verification-summary.json', summary)
    probe = cases['fluid-rect']['rounds'][0]
    write_report(out / 'protocol-preflight.json', {'schema_version': 1, 'status': 'pass',
        'protocol': 'explicit-four-value-resolution-v1',
        'kinds': ['finite_resolution_report', 'finite_resolution_plan', 'finite_resolution_journal'],
        'source_sha256': source_hashes,
        'call_chain': ['preview_resolution -> plan_from_bundle/create_update_plan records default blocked',
                       'resolve_report -> apply_resolution -> exact revert_resolution',
                       'scene_baseline inspect/accept -> explicit kind dispatch -> new source and local overrides'],
        'actual_default_blocked_plan': str(out / 'fluid-rect/round1.default-blocked.plan.json'),
        'actual_report': str(out / 'fluid-rect/round1.resolution-report.json'),
        'actual_report_sha256': probe['report_sha256'], 'actual_resolved_plan': probe['plan'],
        'actual_resolved_plan_sha256': probe['plan_sha256'], 'journal': probe['journal'],
        'acceptance_bundle': probe['accepted_bundle'], 'retained_input_reverted_exact': probe['revert_exact'],
        'repeat_default_blocked': cases['fluid-rect']['rounds'][1]['default_status'] == 'blocked',
        'source_semantics': 'Source advances to D; keep_local preserves C and records a new D/C override without writeback.',
        'runtime_compatibility': 'Old fingerprints remain stale; old schema/kind default validators retain strict rejection.',
        'powerpoint': 'not_run'})
    write_report(out / 'integration-manifest.json', {'schema_version': 1, 'source_sha256': source_hashes,
        'fixture_sha256': inputs, 'cases': cases, 'audits': audits, 'cost': summary['cost'],
        'history_not_counted_as_independent_powerpoint_pages': True, 'powerpoint_this_worker': 'not_run'})
    write_report(out / 'powerpoint-calibration.json', {'schema_version': 1, 'powerpoint_this_worker': 'not_run',
        'cases': {name: str(out / name / 'powerpoint-calibration.json') for name in cases},
        'main_order': ['Render fluid-rect and fluid-ellipse round1 to compare mixed keep/take decisions.',
            'On new copies move cell and edit label or RGB, save/reopen; inspect concrete save tokens.',
            'Accept the actual saved candidate, then preview/resolve a fresh report and apply/accept round2.',
            'Repeat representative materials and saved-context cases; never overwrite retained outputs.']})
    print('Six two-round finite resolution workflows verified: ' + str(out))
    return summary


if __name__ == '__main__':
    main()
