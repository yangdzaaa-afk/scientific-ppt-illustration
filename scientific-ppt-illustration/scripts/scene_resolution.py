# SPDX-License-Identifier: MIT
"""Explicit four-value finite property decisions, independent of guarded plans.

B = source, A = accepted native value, C = current value, D = revised source.
Only a revalidated accepted bundle can supply an A != B override proof.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import tempfile

from lxml import etree as E

from audit_pptx import audit
from edit_native import EMU_PER_MM, IDENTITY_PATHS, N, _edit, _load, _local, patch_pptx
from scene_compiler import SceneCompiler
from scene_diff import _digest, _file_hash, _json, _scene_snapshot, _unique_pairs, compare_pptx
from scene_update import (_check_inputs, _input, _outputs, _publish_pair, _raw_shapes,
                          _read_json, _source_delta, _target_eligibility, _verify_preservation,
                          create_update_plan)

SCHEMA = 1
POLICY = 'explicit-four-value-resolution-v1'
MAX_JSON = 24_000_000
LIMITS = [
    'Root 2D position vector, existing RGB value and existing single-run plain text only.',
    'keep_local retains C while source advances to D; it never silently writes C back into IR.',
    'take_source owns only the finite leaf; other shape and package content remains retained.',
    'Conflict decision tokens never accept save/package changes; those require the separate baseline review protocol.',
    'File revert restores the exact retained input to a new file, not an accepted revision rollback.',
    'No arbitrary geometry inverse, automatic merge, component reconstruction or PowerPoint application validation.',
]


def _stable_native_report(report):
    """Remove wall-clock diagnostics before storing deterministic journals."""
    if not isinstance(report, dict):
        return report
    return {key: value for key, value in report.items() if key != 'timings_ms'}


@dataclass(frozen=True)
class _Record:
    canonical_payload: str
    kind = ''

    def __post_init__(self):
        value = json.loads(self.canonical_payload, object_pairs_hook=_unique_pairs)
        if _json(value) != self.canonical_payload or len(self.canonical_payload.encode()) > MAX_JSON - 1000:
            raise ValueError('record must be canonical finite bounded JSON')

    @property
    def payload(self):
        return json.loads(self.canonical_payload)

    @property
    def sha256(self):
        return _digest(self.payload)

    def record(self):
        return {'schema_version': SCHEMA, 'kind': self.kind, 'sha256': self.sha256, 'payload': self.payload}

    @classmethod
    def from_record(cls, record):
        if (not isinstance(record, dict) or set(record) != {'schema_version', 'kind', 'sha256', 'payload'}
                or type(record['schema_version']) is not int or record['schema_version'] != SCHEMA
                or record['kind'] != cls.kind):
            raise ValueError('unsupported resolution record envelope')
        result = cls(_json(record['payload']))
        if result.sha256 != record['sha256']:
            raise ValueError('resolution integrity SHA-256 mismatch')
        return result


@dataclass(frozen=True)
class ResolutionReport(_Record):
    kind = 'finite_resolution_report'


@dataclass(frozen=True)
class ResolutionPlan(_Record):
    kind = 'finite_resolution_plan'


@dataclass(frozen=True)
class ResolutionJournal(_Record):
    kind = 'finite_resolution_journal'


def _runtime():
    from scene_baseline import version_state
    return version_state()


def _fail(rows, reason, scene_id=None, details=None):
    item = {'scene_id': scene_id, 'reason': reason, 'details': details}
    if item not in rows:
        rows.append(item)


def _value(snapshot, property_name):
    if property_name == 'position':
        return snapshot['bounds_emu'][:2]
    if property_name == 'fill_rgb':
        return snapshot['fill']['rgb']
    return snapshot['text']


def _operation(locator, property_name, current, desired):
    operation = {'slide': locator['slide'], 'shape_id': locator['shape_id']}
    if current != desired:
        if property_name == 'position':
            operation['move_mm'] = [(desired[i] - current[i]) / EMU_PER_MM for i in (0, 1)]
        else:
            operation[property_name] = desired
    return operation


def _prevalidate(shape_row, raw_shapes, operation):
    from edit_native import _shapes
    if len(operation) == 2:
        # keep/satisfied still requires the target to be writable by the same
        # finite protocol; callers pass an explicit no-change leaf below.
        return
    locator = shape_row['locator']
    row, shape = raw_shapes[(locator['slide'], locator['shape_id'])]
    document_root = shape.getroottree().getroot()
    if document_root.getprevious() is not None or document_root.getnext() is not None:
        raise ValueError('native editor cannot retain XML siblings outside the slide root')
    root = deepcopy(shape.getroottree().getroot())
    target = next(n for r, n in _shapes(root) if r['shape_id'] == locator['shape_id'])
    _edit(target, row, operation)


def _strict_slide_context(path):
    """Keep non-shape comments/PI/tails that visual diff hashes do not model."""
    result = {}
    for _, part, source in _load(path)[-1]:
        document = deepcopy(source.getroottree())
        root = document.getroot()
        tree = root.find('p:cSld/p:spTree', N)
        tails = []
        if tree is not None:
            for node in list(tree):
                if _local(node) in IDENTITY_PATHS:
                    tails.append(node.tail)
                    tree.remove(node)
        result[part] = {'context': E.tostring(document, method='c14n', with_comments=True).decode(),
                        'shape_tails': tails}
    return result


def _preservation(source, candidate, operations):
    proof = _verify_preservation(source, candidate, operations)
    if _strict_slide_context(source) != _strict_slide_context(candidate):
        raise RuntimeError('unowned slide document context, comment or processing instruction changed')
    return {**proof, 'whole_slide_document_context_exact': True}


def preview_resolution(bundle_path, revised_scene, latest, *, scene_files=()):
    """Recompute B/A/C/D and eligibility independently; never edits a PPTX."""
    from scene_baseline import load_bundle
    from scene_versions import inspect_save
    bundle = load_bundle(bundle_path)
    base_plan = create_update_plan(bundle.scene, revised_scene, bundle.pptx, latest,
                                   accepted_bundle=bundle.path, scene_files=scene_files)
    base = base_plan.payload
    guards = list(base['inputs'].values()) + base['scene_files']
    old, new = (_scene_snapshot(s, SceneCompiler()) for s in (bundle.scene, revised_scene))
    source_paths = set()
    for path, digest in scene_files:
        guard = _input(path, digest)
        if guard['path'] in source_paths:
            raise ValueError('duplicate resolution source file input')
        source_paths.add(guard['path'])
        supplied = _scene_snapshot(_read_json(path), SceneCompiler())
        if supplied['source_sha256'] != new['source_sha256']:
            raise ValueError('resolution source file does not describe the revised D scene')
    manual = compare_pptx(bundle.pptx, latest, expected_source_sha256=bundle.pptx_sha256,
                          expected_edited_sha256=base['inputs']['edited']['sha256'],
                          expected_scene_sha256=bundle.manifest['identity_namespace'], scene_ids=old['nodes'])
    health = inspect_save(bundle.pptx, latest, bundle.manifest['identity_namespace'], old['nodes'])
    hard, entries, automatic = [], [], []
    for refusal in health['refusals']:
        _fail(hard, 'package_or_identity_health_failed', details=refusal)
    for item in health['review_items']:
        if item['kind'] == 'package_metadata':
            _fail(hard, 'unaccepted_package_container_change', details={
                'field': item['field'], 'evidence': item['evidence']})
    if _strict_slide_context(bundle.pptx) != _strict_slide_context(latest):
        _fail(hard, 'unaccepted_strict_slide_context_change')
    for key in ('unidentified_source_shapes', 'unidentified_edited_shapes', 'foreign_source_shapes',
                'foreign_edited_shapes', 'unanalyzed_changed_parts', 'unanalyzed_slide_contexts'):
        if manual[key]:
            _fail(hard, key, details=manual[key])
    if base['scene_diff']['page_changed']:
        _fail(hard, 'source_page_size_change_not_supported')
    rows = {r['scene_id']: r for r in manual['objects']}
    for identity, row in rows.items():
        if identity not in old['nodes'] or row['status'] not in ('unchanged', 'changed'):
            _fail(hard, 'unresolved_or_extra_identity', identity, row['status'])
    accepted_raw = _raw_shapes(bundle.pptx, bundle.pptx_sha256)
    latest_raw = _raw_shapes(latest, base['inputs']['edited']['sha256'])
    for identity in base['scene_diff']['affected_ids']:
        restrictions = []
        candidates = _source_delta(identity, old['nodes'].get(identity), new['nodes'].get(identity), restrictions)
        hard.extend(restrictions)
        if not candidates or identity not in rows or rows[identity]['status'] not in ('unchanged', 'changed'):
            continue
        row = rows[identity]
        before, after = row['before'][0], row['after'][0]
        loc_a, loc_c = before['locator'], after['locator']
        shape_a = accepted_raw[(loc_a['slide'], loc_a['shape_id'])]
        shape_c = latest_raw[(loc_c['slide'], loc_c['shape_id'])]
        override = bundle.manifest['overrides'].get(identity)
        eligibility = []
        _target_eligibility(identity, old['nodes'][identity], shape_a, shape_c, row, eligibility, override)
        hard.extend(eligibility)
        if override is not None and override['block_all_source_updates']:
            _fail(hard, 'accepted_component_override_is_not_resolvable', identity, override['fields'])
        for property_name, (b, d) in candidates.items():
            a, c = (_value(r['snapshot'], property_name) for r in (before, after))
            proof = None if override is None else override['local_properties'].get(property_name)
            if a != b and (proof is None or proof != {'source': b, 'accepted': a}):
                _fail(hard, 'accepted_value_has_no_exact_source_override_proof', identity, property_name)
            if override is not None and property_name in override['blocked_properties']:
                _fail(hard, 'accepted_property_is_not_resolvable', identity, property_name)
            # Always check the take-source action even for a future keep-local
            # decision. A selection cannot make an ineligible target writable.
            probe = _operation(loc_c, property_name, c, d)
            if len(probe) == 2:
                if property_name == 'position':
                    probe['move_mm'] = [0, 0]
                else:
                    probe[property_name] = d
            for native_row in (before, after):
                raw = accepted_raw if native_row is before else latest_raw
                op = dict(probe, slide=native_row['locator']['slide'], shape_id=native_row['locator']['shape_id'])
                try:
                    _prevalidate(native_row, raw, op)
                except (ValueError, TypeError, OverflowError) as error:
                    _fail(hard, 'finite_editor_eligibility_refused', identity, {'property': property_name, 'error': str(error)})
            entry = {'identity_namespace': bundle.manifest['identity_namespace'], 'scene_id': identity,
                     'property': property_name, 'locator': loc_c, 'B': b, 'A': a, 'C': c, 'D': d,
                     'accepted_override_proof': proof, 'xml_evidence_sha256': _digest({'before': before, 'after': after}),
                     'original_refusals': [r for r in base['refusals'] if r['scene_id'] == identity],
                     'eligibility': 'root_2d_and_existing_finite_leaf_checked_in_A_and_C'}
            if proof is not None or (c != b and c != d):
                entries.append(entry)
            else:
                automatic.append({**entry, 'choice': 'already_satisfied' if c == d else 'take_source',
                                  'origin': 'nonconflicting_finite_source_change'})
    context = {'policy': POLICY, 'runtime': _runtime(), 'bundle': {'path': str(bundle.path), 'sha256': bundle.sha256,
                'revision': bundle.manifest['revision'], 'namespace': bundle.manifest['identity_namespace']},
               'base_plan': base_plan.record(), 'guards': guards, 'revised_scene': new['scene'],
               'source_files': [{'path': str(Path(p).resolve()), 'sha256': digest} for p, digest in scene_files]}
    for entry in entries:
        entry['token'] = _digest({'input_summary': _digest(context), 'item': entry})
    _check_inputs(guards)
    return ResolutionReport(_json({**context, 'items': entries, 'automatic': automatic,
                                   'hard_refusals': hard, 'limits': LIMITS,
                                   'status': 'refused' if hard else 'decision_required' if entries else 'no_conflict'}))


def _replay_report(report):
    if not isinstance(report, ResolutionReport):
        raise ValueError('expected immutable ResolutionReport')
    body = report.payload
    if body['policy'] != POLICY or body['runtime'] != _runtime():
        raise ValueError('stale resolution runtime or policy')
    _check_inputs(body['guards'])
    replay = preview_resolution(body['bundle']['path'], body['revised_scene'],
        body['base_plan']['payload']['inputs']['edited']['path'],
        scene_files=[(r['path'], r['sha256']) for r in body['source_files']])
    if replay.sha256 != report.sha256:
        raise ValueError('resolution report differs from independently recomputed evidence')
    return body


def resolve_report(report, selection):
    body = _replay_report(report)
    if (not isinstance(selection, dict) or set(selection) != {'report_sha256', 'actor', 'reason', 'decisions'}
            or selection['report_sha256'] != report.sha256
            or any(not isinstance(selection[k], str) or not selection[k].strip() or len(selection[k]) > limit
                   for k, limit in (('actor', 256), ('reason', 4096)))
            or not isinstance(selection['decisions'], list)):
        raise ValueError('explicit selection needs exact report SHA, actor, reason and decisions')
    choices = {}
    for decision in selection['decisions']:
        if (not isinstance(decision, dict) or set(decision) != {'token', 'choice'}
                or not isinstance(decision['token'], str) or decision['token'] in choices
                or decision['choice'] not in ('keep_local', 'take_source')):
            raise ValueError('unknown, duplicate or invalid decision')
        choices[decision['token']] = decision['choice']
    if set(choices) != {item['token'] for item in body['items']}:
        raise ValueError('every conflict token must be selected exactly once; no extra or wildcard tokens')
    if body['hard_refusals']:
        raise ValueError('hard refusals cannot be resolved: ' + _json(body['hard_refusals']))
    selection = {**selection, 'decisions': sorted(deepcopy(selection['decisions']), key=lambda r: r['token'])}
    decisions = body['automatic'] + [{**item, 'choice': choices[item['token']], 'origin': 'explicit_conflict_selection'}
                                     for item in body['items']]
    operations = {}
    for item in decisions:
        desired = item['C'] if item['choice'] == 'keep_local' else item['D']
        operation = _operation(item['locator'], item['property'], item['C'], desired)
        if len(operation) > 2:
            key = (operation['slide'], operation['shape_id'])
            operations.setdefault(key, {'scene_id': item['scene_id'], 'operation': dict(operation)})['operation'].update(operation)
    return ResolutionPlan(_json({'policy': POLICY, 'runtime': _runtime(), 'report': report.record(),
        'selection': selection, 'selection_sha256': _digest(selection), 'decisions': decisions,
        'operations': list(operations.values()), 'guards': body['guards'], 'status': 'ready' if operations else 'noop',
        'limits': LIMITS}))


def _validated_resolution(plan):
    if not isinstance(plan, ResolutionPlan):
        raise ValueError('expected independent immutable ResolutionPlan')
    body = plan.payload
    if body['policy'] != POLICY or body['runtime'] != _runtime():
        raise ValueError('stale resolution plan runtime')
    report = ResolutionReport.from_record(body['report'])
    replay = resolve_report(report, body['selection'])
    if replay.sha256 != plan.sha256:
        raise ValueError('resolved plan does not match recomputed decisions and operations')
    return body


def _outcomes(body, output):
    report = body['report']['payload']
    namespace = report['bundle']['namespace']
    from scene_diff import _ppt_snapshot
    rows = _ppt_snapshot(output, None)['rows']
    results = []
    for item in body['decisions']:
        matches = [r for r in rows if r['scene_id'] == item['scene_id'] and r['source_sha256'] == namespace]
        if len(matches) != 1:
            raise RuntimeError('output identity no longer uniquely matches resolution')
        actual = _value(matches[0]['snapshot'], item['property'])
        expected = item['C'] if item['choice'] == 'keep_local' else item['D']
        if actual != expected:
            raise RuntimeError('resolution outcome does not match keep/take decision')
        results.append({'scene_id': item['scene_id'], 'property': item['property'], 'choice': item['choice'],
                        'expected': expected, 'actual': actual})
    return results


def apply_resolution(plan, destination, *, journal=None, additional_inputs=()):
    body = _validated_resolution(plan)
    guards = body['guards'] + list(additional_inputs)
    destination, journal = _outputs(destination, journal, [r['path'] for r in guards])
    destination.parent.mkdir(parents=True, exist_ok=True)
    retained = body['report']['payload']['base_plan']['payload']['inputs']['edited']
    operations = [r['operation'] for r in body['operations']]
    with tempfile.TemporaryDirectory(prefix='.scene-resolution-', dir=destination.parent) as folder:
        candidate = Path(folder) / 'candidate.pptx'
        if operations:
            native = patch_pptx(retained['path'], candidate, operations, expected_sha256=retained['sha256'])
        else:
            candidate.write_bytes(Path(retained['path']).read_bytes())
            native = {'changes': [], 'validation': {'powerpoint': 'not performed'}}
        proof = _preservation(retained['path'], candidate, operations)
        outcomes = _outcomes(body, candidate)
        check = audit(candidate, require_native=True)
        if check['errors'] or check['warnings']:
            raise RuntimeError('resolution native audit failed: ' + _json(check))
        record = ResolutionJournal(_json({'policy': POLICY, 'action': 'apply', 'runtime': _runtime(),
            'resolved_plan': plan.record(), 'resolved_plan_sha256': plan.sha256,
            'selection_sha256': body['selection_sha256'], 'retained_input': retained, 'guards': guards,
            'output': {'path': str(destination), 'sha256': _file_hash(candidate)},
            'outcomes': outcomes, 'preservation': proof,
            'native_editor': _stable_native_report(native), 'limits': LIMITS})).record()
        journal_candidate = Path(folder) / 'journal.json'
        from scene_diff import write_report
        write_report(journal_candidate, record)
        _publish_pair(candidate, destination, journal_candidate, journal, guards)
    return record


def _verified_journal(record, *, expected_plan=None):
    journal = ResolutionJournal.from_record(record)
    body = journal.payload
    required = {'policy', 'action', 'runtime', 'resolved_plan', 'resolved_plan_sha256', 'selection_sha256',
                'retained_input', 'guards', 'output', 'outcomes', 'preservation', 'native_editor', 'limits'}
    if set(body) != required:
        raise ValueError('unsupported resolution apply journal fields')
    if body['policy'] != POLICY or body['action'] != 'apply' or body['runtime'] != _runtime():
        raise ValueError('journal is not a compatible resolution apply journal')
    plan = ResolutionPlan.from_record(body['resolved_plan'])
    plan_body = _validated_resolution(plan)
    expected_retained = plan_body['report']['payload']['base_plan']['payload']['inputs']['edited']
    if (plan.sha256 != body['resolved_plan_sha256'] or body['selection_sha256'] != plan_body['selection_sha256']
            or (expected_plan is not None and plan.sha256 != expected_plan.sha256)
            or body['retained_input'] != expected_retained
            or not isinstance(body['guards'], list)
            or body['guards'][:len(plan_body['guards'])] != plan_body['guards']):
        raise ValueError('resolution journal/plan/exact retained input binding mismatch')
    _check_inputs(body['guards'] + [body['output'], expected_retained])
    # A rehashed journal cannot relabel a recompressed/saved output as the
    # original application result. The finite editor is deterministic over
    # retained member bytes/ZipInfo; replay to an isolated fresh file and bind
    # its exact bytes and native report, rather than trusting supplied hashes.
    with tempfile.TemporaryDirectory(prefix='resolution-journal-proof-') as folder:
        replay = Path(folder) / 'replay.pptx'
        operations = [r['operation'] for r in plan_body['operations']]
        if operations:
            native = patch_pptx(expected_retained['path'], replay, operations, expected_sha256=expected_retained['sha256'])
        else:
            replay.write_bytes(Path(expected_retained['path']).read_bytes())
            native = {'changes': [], 'validation': {'powerpoint': 'not performed'}}
        if (_file_hash(replay) != body['output']['sha256'] or
                _stable_native_report(native) != _stable_native_report(body['native_editor'])):
            raise ValueError('resolution journal output/native report differs from exact application replay')
    proof = _preservation(expected_retained['path'], body['output']['path'],
                                  [r['operation'] for r in plan_body['operations']])
    outcomes = _outcomes(plan_body, body['output']['path'])
    if proof != body['preservation'] or outcomes != body['outcomes']:
        raise ValueError('resolution journal proof differs from recomputed output')
    return plan, body


def verify_for_acceptance(parent, plan_path, journal_path):
    plan_guard, journal_guard = _input(plan_path), _input(journal_path)
    plan = load_resolution_plan(plan_path)
    record = _read_json(journal_path, limit=MAX_JSON)
    _, body = _verified_journal(record, expected_plan=plan)
    report = plan.payload['report']['payload']
    if report['bundle']['sha256'] != parent.sha256 or report['bundle']['revision'] != parent.manifest['revision']:
        raise ValueError('resolution plan belongs to a different accepted parent/revision')
    output = Path(body['output']['path'])
    inputs = [plan_guard, journal_guard, body['output'], body['retained_input']] + body['guards']
    _check_inputs(inputs)
    # Sidecar evidence is taken from the verified immutable plan, not an
    # adjacent user-controlled file that might contain different choices.
    extra = {'update.plan.json': Path(plan_path), 'update.journal.json': Path(journal_path),
             'update-reference.pptx': output}
    return report['revised_scene'], output, inputs, extra


def archive_records(plan_path):
    """Expand immutable evidence into individually inventoried bundle members."""
    plan = load_resolution_plan(plan_path)
    body = _validated_resolution(plan)
    return {'resolution.report.json': body['report'], 'resolution.selection.json': body['selection'],
            'resolution.base-plan.json': body['report']['payload']['base_plan'],
            'resolution.plan.json': plan.record()}


def revert_resolution(output, source_journal, destination, *, journal=None):
    journal_guard = _input(source_journal)
    record = _read_json(source_journal, limit=MAX_JSON)
    _, body = _verified_journal(record)
    output_guard = _input(output, body['output']['sha256'])
    retained = _input(body['retained_input']['path'], body['retained_input']['sha256'])
    guards = [journal_guard, output_guard, retained] + body['guards']
    destination, journal = _outputs(destination, journal, [r['path'] for r in guards])
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.resolution-revert-', dir=destination.parent) as folder:
        candidate = Path(folder) / 'reverted.pptx'
        candidate.write_bytes(Path(retained['path']).read_bytes())
        if _file_hash(candidate) != retained['sha256']:
            raise RuntimeError('retained input changed during resolution revert')
        proof = _preservation(retained['path'], candidate, [])
        result = ResolutionJournal(_json({'policy': POLICY, 'action': 'revert', 'runtime': _runtime(),
            'reverts_journal_sha256': record['sha256'], 'guards': guards,
            'output': {'path': str(destination), 'sha256': retained['sha256']}, 'preservation': proof})).record()
        from scene_diff import write_report
        journal_candidate = Path(folder) / 'journal.json'
        write_report(journal_candidate, result)
        _publish_pair(candidate, destination, journal_candidate, journal, guards)
    return result


def load_resolution_plan(path):
    return ResolutionPlan.from_record(_read_json(path, limit=MAX_JSON))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    preview = sub.add_parser('preview')
    for name in ('bundle', 'revised-scene', 'latest', 'report'):
        preview.add_argument('--' + name, type=Path, required=True)
    resolve = sub.add_parser('resolve')
    for name in ('report', 'selection', 'plan'):
        resolve.add_argument('--' + name, type=Path, required=True)
    apply = sub.add_parser('apply')
    apply.add_argument('--plan', type=Path, required=True)
    apply.add_argument('--output', type=Path, required=True)
    apply.add_argument('--journal', type=Path)
    revert = sub.add_parser('revert')
    for name in ('output-pptx', 'source-journal', 'output'):
        revert.add_argument('--' + name, type=Path, required=True)
    revert.add_argument('--journal', type=Path)
    args = parser.parse_args(argv)
    from scene_diff import write_report
    if args.command == 'preview':
        source = _input(args.revised_scene)
        result = preview_resolution(args.bundle, _read_json(args.revised_scene), args.latest,
                                     scene_files=[(source['path'], source['sha256'])])
        guards = result.payload['guards']
        write_report(args.report, result.record(), input_hashes=[(r['path'], r['sha256']) for r in guards])
        return result.record()
    if args.command == 'resolve':
        guards = [_input(args.report), _input(args.selection)]
        result = resolve_report(ResolutionReport.from_record(_read_json(args.report, limit=MAX_JSON)),
                                 _read_json(args.selection))
        guards += result.payload['guards']
        write_report(args.plan, result.record(), input_hashes=[(r['path'], r['sha256']) for r in guards])
        return result.record()
    if args.command == 'apply':
        guard = _input(args.plan)
        return apply_resolution(load_resolution_plan(args.plan), args.output, journal=args.journal, additional_inputs=[guard])
    return revert_resolution(args.output_pptx, args.source_journal, args.output, journal=args.journal)


if __name__ == '__main__':
    main()
