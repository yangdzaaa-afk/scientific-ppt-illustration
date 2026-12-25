# SPDX-License-Identifier: MIT
"""Hash-bound, finite three-way scene updates, journals and explicit revert.

Only root 2D position, existing explicit RGB fill and single-run text may be
updated. All writes create new files. Source namespaces and user XML are kept.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZipFile

from lxml import etree as E

from audit_pptx import audit
from edit_native import N, EMU_PER_MM, _edit, _load, _shapes, patch_pptx
from pptx_primitives import U
from scene_diff import (_digest, _file_hash, _json, _scene_snapshot, _unique_pairs,
                        compare_pptx, diff_scenes, write_report)


POLICY = 'guarded-native-update-v1'
RUNTIME_FILES = ('scene_update.py', 'scene_diff.py', 'scene_diff_mesh.py', 'scene_compiler.py', 'scene_registry.py',
                 'mesh_visibility.py',
                 'scene_mesh.py', 'mesh_processing.py', 'spatial_geometry.py', 'edit_native.py', 'office_zip.py', 'audit_pptx.py',
                 'scene_layout.py', 'native_connections.py', 'pptx_primitives.py',
                 'chemistry.py', 'native_scripts.py')
LIMITS = [
    'Root 2D rect/ellipse/text only: position, existing explicit RGB fill, one-paragraph one-run text.',
    'No addition/deletion, size, layer reordering, group, rotation, path, 3D, mesh, rich-text reconstruction or connector rerouting.',
    'Unknown identities and package/slide context changes block the entire plan; unsupported manual changes elsewhere are retained as overrides.',
    'Plan and journal hashes provide integrity and stale-input checks, not signatures or authentication.',
    'Shape source namespace remains the accepted baseline namespace; journal records revised scene provenance separately.',
    'Revert requires the retained input and the exact unmodified output from this tool.',
    'Ordinary failures roll back task-created publications; two separate paths are not a crash-atomic filesystem transaction.',
    'PowerPoint display, native editing and save/reopen remain separate checks.',
]


class UpdateRefused(ValueError):
    pass


def _runtime_hashes():
    root = Path(__file__).resolve().parent
    return {name: _file_hash(root / name) for name in RUNTIME_FILES if (root / name).is_file()}


@dataclass(frozen=True)
class UpdatePlan:
    """Immutable canonical payload; callers receive copies, never mutable state."""
    canonical_payload: str

    def __post_init__(self):
        payload = json.loads(self.canonical_payload, object_pairs_hook=_unique_pairs)
        if _json(payload) != self.canonical_payload:
            raise ValueError('plan payload must be canonical JSON')

    @property
    def payload(self):
        return json.loads(self.canonical_payload)

    @property
    def sha256(self):
        return hashlib.sha256(self.canonical_payload.encode()).hexdigest()

    def record(self):
        return {'schema_version': 1, 'kind': 'guarded_update_plan',
                'plan_sha256': self.sha256, 'payload': self.payload}

    @classmethod
    def from_record(cls, record):
        if (not isinstance(record, dict) or set(record) != {'schema_version', 'kind', 'plan_sha256', 'payload'}
                or record['schema_version'] != 1 or record['kind'] != 'guarded_update_plan'):
            raise ValueError('unsupported plan envelope')
        plan = cls(_json(record['payload']))
        if plan.sha256 != record['plan_sha256']:
            raise ValueError('plan integrity SHA-256 mismatch')
        return plan


def _refusal(items, identity, reason, details=None):
    row = {'scene_id': identity, 'reason': reason}
    if details is not None:
        row['details'] = details
    if row not in items:
        items.append(row)


def _input(path, expected=None):
    path = Path(path).expanduser().resolve()
    digest = _file_hash(path)
    if expected is not None and digest != expected:
        raise ValueError('input SHA-256 mismatch: ' + str(path))
    return {'path': str(path), 'sha256': digest}


def _check_inputs(inputs):
    for item in inputs:
        if _file_hash(item['path']) != item['sha256']:
            raise ValueError('stale plan/input changed: ' + item['path'])


def _raw_shapes(path, expected):
    data, _, _, _, slides = _load(path)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('input changed while reading shapes')
    result = {}
    for slide, part, root in slides:
        for row, shape in _shapes(root):
            key = (slide, row['shape_id'])
            if key in result:
                raise ValueError('duplicate native shape IDs cannot be safely patched')
            result[key] = (row, shape)
    return result


def _fill_token(value):
    if isinstance(value, str):
        return value, 100
    if isinstance(value, list) and len(value) == 2:
        return value[0], value[1]
    return None


def _source_delta(identity, a, b, refusals):
    """Only emitted finite properties; no attempt to invert arbitrary geometry."""
    candidates = {}
    if a is None or b is None:
        _refusal(refusals, identity, 'source_addition_or_deletion_not_supported')
        return candidates
    if a == b:
        return candidates
    if a['type'] != b['type'] or a['type'] not in ('rect', 'ellipse', 'text'):
        _refusal(refusals, identity, 'source_component_reconstruction_not_supported', {'type': b['type']})
        return candidates
    if a['hierarchy']['parent'] is not None or b['hierarchy']['parent'] is not None:
        _refusal(refusals, identity, 'nested_source_update_not_supported')
    for key in ('hierarchy', 'metadata', 'native3d'):
        if a[key] != b[key]:
            _refusal(refusals, identity, 'unsupported_source_' + key)
    if a['native3d'] or b['native3d']:
        _refusal(refusals, identity, 'native3d_source_update_not_supported')
    old, new = a['geometry'], b['geometry']
    if old[2:4] != new[2:4]:
        _refusal(refusals, identity, 'source_size_change_not_supported')
    if old[:2] != new[:2]:
        candidates['position'] = ([round(v * U) for v in old[:2]], [round(v * U) for v in new[:2]])
    if a['type'] == 'text':
        if old[4] != new[4]:
            candidates['text'] = (old[4], new[4])
        if a['style'] != b['style']:
            _refusal(refusals, identity, 'source_text_format_change_not_supported')
    else:
        before, after = dict(a['style']), dict(b['style'])
        old_fill, new_fill = before.pop('fill'), after.pop('fill')
        if before != after:
            _refusal(refusals, identity, 'source_stroke_or_style_change_not_supported')
        if old_fill != new_fill:
            x, y = _fill_token(old_fill), _fill_token(new_fill)
            if x is None or y is None or x[1] != y[1]:
                _refusal(refusals, identity, 'source_fill_encoding_or_opacity_change_not_supported')
            else:
                candidates['fill_rgb'] = (x[0], y[0])
    return candidates


def _target_eligibility(identity, source_node, base_shape, edited_shape, manual_row, refusals,
                        accepted_override=None):
    old_row, old = base_shape
    new_row, new = edited_shape
    for row, shape in (base_shape, edited_shape):
        if row['type'] != 'sp' or row['parent_path']:
            _refusal(refusals, identity, 'target_must_be_a_root_native_2d_shape')
        properties = shape.find('p:spPr', N)
        transform = properties.find('a:xfrm', N) if properties is not None else None
        if transform is None or any(transform.get(k, '0') != '0' for k in ('rot', 'flipH', 'flipV')):
            _refusal(refusals, identity, 'rotated_or_flipped_target_not_supported')
        if properties is not None and any(properties.find('a:' + k, N) is not None for k in ('scene3d', 'sp3d')):
            _refusal(refusals, identity, 'target_has_native3d_override')
        preset = properties.find('a:prstGeom', N) if properties is not None else None
        expected = {'rect': 'rect', 'ellipse': 'ellipse'}.get(source_node['type'])
        if expected is not None and (preset is None or preset.get('prst') != expected):
            _refusal(refusals, identity, 'target_local_geometry_does_not_match_supported_preset')
    expected_bounds = [round(v * U) for v in source_node['geometry'][:4]]
    actual_bounds = old_row['bounds_emu']
    position_accepted = (accepted_override is not None and
                         'position' in accepted_override.get('local_properties', {}) and
                         actual_bounds is not None and actual_bounds[2:] == expected_bounds[2:])
    if actual_bounds != expected_bounds and not position_accepted:
        _refusal(refusals, identity, 'baseline_position_or_size_does_not_match_source',
                 {'expected_emu': expected_bounds, 'actual_emu': old_row['bounds_emu']})
    blocked = set(manual_row['fields']) & {
        'size', 'bounds_encoding', 'local_geometry_override', 'native3d_override', 'shape_type',
        'hierarchy_or_slide', 'slide_order', 'ancestor_transform', 'ancestor_identity_unresolved',
        'attachments', 'z_index', 'scene_type_metadata', 'unsupported_properties', 'unsupported_identity_properties'}
    if blocked:
        _refusal(refusals, identity, 'target_has_unsupported_manual_override', sorted(blocked))
    if 'transform_encoding' in manual_row['fields']:
        a, b = (manual_row[k][0]['snapshot'] for k in ('before', 'after'))
        if a['transform_without_offset'] != b['transform_without_offset']:
            _refusal(refusals, identity, 'target_has_non_position_transform_override')


def create_update_plan(base, revised, baseline, edited, *, expected_baseline_sha256=None,
                       expected_edited_sha256=None, scene_files=(), accepted_bundle=None):
    """Compute an immutable, all-or-nothing plan using accepted base and latest file."""
    inputs = {'baseline': _input(baseline, expected_baseline_sha256),
              'edited': _input(edited, expected_edited_sha256)}
    scene_inputs = [_input(path, digest) for path, digest in scene_files]
    old, new = (_scene_snapshot(value) for value in (base, revised))
    accepted = None
    namespace = old['source_sha256']
    if accepted_bundle is not None:
        from scene_baseline import load_bundle
        accepted = load_bundle(accepted_bundle)
        if (accepted.scene != old['scene'] or accepted.pptx_sha256 != inputs['baseline']['sha256']):
            raise ValueError('accepted bundle does not match source scene and PPTX baseline')
        namespace = accepted.manifest['identity_namespace']
        scene_inputs.extend(accepted.input_files)
    difference = diff_scenes(base, revised)
    manual = compare_pptx(baseline, edited, expected_source_sha256=inputs['baseline']['sha256'],
                          expected_edited_sha256=inputs['edited']['sha256'],
                          expected_scene_sha256=namespace, scene_ids=old['nodes'])
    refusals, decisions, operations, preserved = [], [], [], []
    for key in ('unidentified_source_shapes', 'unidentified_edited_shapes', 'foreign_source_shapes', 'foreign_edited_shapes'):
        if manual[key]:
            _refusal(refusals, None, key, manual[key])
    if manual['unanalyzed_changed_parts']:
        _refusal(refusals, None, 'package_context_changed', manual['unanalyzed_changed_parts'])
    if manual['unanalyzed_slide_contexts']:
        _refusal(refusals, None, 'slide_context_changed', manual['unanalyzed_slide_contexts'])
    for path in (baseline, edited):
        errors = audit(path)['errors']
        if errors:
            _refusal(refusals, None, 'input_structural_audit_failed', errors)
    if difference['page_changed']:
        _refusal(refusals, None, 'source_page_size_change_not_supported')
    base_raw = _raw_shapes(baseline, inputs['baseline']['sha256'])
    edited_raw = _raw_shapes(edited, inputs['edited']['sha256'])
    manual_by_id = {row['scene_id']: row for row in manual['objects']}
    for identity, row in manual_by_id.items():
        if identity not in old['nodes'] or row['status'] not in ('unchanged', 'changed'):
            _refusal(refusals, identity, 'unresolved_or_extra_identity', row['status'])
        if 'native_component_contents' in row['fields']:
            _refusal(refusals, identity, 'generated_component_contents_changed_requires_review')
        if row['status'] != 'unchanged':
            preserved.append({'scene_id': identity, 'status': row['status'], 'fields': row['fields'],
                              'field_classification': row['field_classification'],
                              'reason': 'Manual XML is retained except individually planned finite property changes.'})
    for identity in difference['affected_ids']:
        a, b = old['nodes'].get(identity), new['nodes'].get(identity)
        candidates = _source_delta(identity, a, b, refusals)
        if not candidates:
            continue
        row = manual_by_id.get(identity)
        if row is None or row['status'] not in ('unchanged', 'changed'):
            continue
        before, after = row['before'][0], row['after'][0]
        old_shape = base_raw[(before['locator']['slide'], before['locator']['shape_id'])]
        new_shape = edited_raw[(after['locator']['slide'], after['locator']['shape_id'])]
        override = accepted.manifest['overrides'].get(identity) if accepted is not None else None
        if override is not None:
            if override['block_all_source_updates']:
                _refusal(refusals, identity, 'accepted_local_component_override_blocks_source_update', override['fields'])
            for property_name in candidates:
                if property_name in override['local_properties'] or property_name in override['blocked_properties']:
                    _refusal(refusals, identity, 'accepted_override_property_requires_explicit_resolution', property_name)
        _target_eligibility(identity, a, old_shape, new_shape, row, refusals, override)
        operation = {'slide': after['locator']['slide'], 'shape_id': after['locator']['shape_id']}
        for property_name, (base_value, desired) in candidates.items():
            if property_name == 'position':
                baseline_value = before['snapshot']['bounds_emu'][:2]
                current = after['snapshot']['bounds_emu'][:2]
            elif property_name == 'fill_rgb':
                baseline_value = before['snapshot']['fill']['rgb']
                current = after['snapshot']['fill']['rgb']
                if not new_shape[0]['fill']['locally_editable_rgb']:
                    _refusal(refusals, identity, 'latest_fill_is_not_explicit_rgb')
            else:
                baseline_value = before['snapshot']['text']
                current = after['snapshot']['text']
            status = 'apply'
            if baseline_value != base_value:
                status = 'refused'
                _refusal(refusals, identity, 'baseline_property_does_not_match_source', property_name)
            elif current == desired:
                status = 'already_satisfied'
            elif current != base_value:
                status = 'conflict'
                _refusal(refusals, identity, 'same_property_changed_by_source_and_user', property_name)
            decisions.append({'scene_id': identity, 'property': property_name, 'base': base_value,
                              'current': current, 'desired': desired, 'status': status})
            if status == 'apply':
                if property_name == 'position':
                    operation['move_mm'] = [(desired[i] - current[i]) / EMU_PER_MM for i in (0, 1)]
                else:
                    operation[property_name] = desired
        if len(operation) > 2:
            try:
                preview = deepcopy(new_shape[1].getroottree().getroot())
                preview_target = next(shape for candidate_row, shape in _shapes(preview)
                                      if candidate_row['shape_id'] == new_shape[0]['shape_id'])
                _edit(preview_target, new_shape[0], operation)
            except (ValueError, TypeError, OverflowError) as error:
                _refusal(refusals, identity, 'native_editor_prevalidation_refused', str(error))
            operations.append({'scene_id': identity, 'operation': operation})
    _check_inputs(list(inputs.values()) + scene_inputs)
    payload = {
        'policy': POLICY, 'runtime_sha256': _runtime_hashes(), 'inputs': inputs, 'scene_files': scene_inputs,
        'base_scene': old['scene'], 'revised_scene': new['scene'],
        'base_scene_sha256': old['source_sha256'], 'revised_scene_sha256': new['source_sha256'],
        'scene_diff': difference, 'decisions': decisions, 'operations': operations,
        'preserved_manual_changes': preserved, 'refusals': refusals,
        'status': 'blocked' if refusals else ('ready' if operations else 'noop'), 'limits': LIMITS,
    }
    if accepted is not None:
        payload['accepted_bundle'] = {'path': str(accepted.path), 'bundle_sha256': accepted.sha256,
                                      'revision': accepted.manifest['revision'],
                                      'identity_namespace': namespace}
    encoded = _json(payload)
    if len(encoded.encode()) > 15_900_000:
        raise ValueError('update plan exceeds 16 MB envelope budget')
    return UpdatePlan(encoded)


def _validated_plan(plan):
    if not isinstance(plan, UpdatePlan):
        raise ValueError('expected immutable UpdatePlan; use UpdatePlan.from_record or load_plan')
    body = plan.payload
    if body.get('policy') != POLICY or body.get('runtime_sha256') != _runtime_hashes():
        raise ValueError('stale plan runtime/policy changed; create a new plan')
    _check_inputs(list(body['inputs'].values()) + body['scene_files'])
    accepted_path = body.get('accepted_bundle', {}).get('path')
    # Bundle members are reloaded independently. Do not pass their checks a
    # second time as source files, since the canonical replay includes them.
    bundle_inputs = set()
    if accepted_path is not None:
        from scene_baseline import load_bundle
        bundle = load_bundle(accepted_path)
        bundle_inputs = {r['path'] for r in bundle.input_files}
        if bundle.sha256 != body['accepted_bundle']['bundle_sha256']:
            raise ValueError('accepted bundle changed after plan creation')
    replay = create_update_plan(body['base_scene'], body['revised_scene'],
                                body['inputs']['baseline']['path'], body['inputs']['edited']['path'],
                                expected_baseline_sha256=body['inputs']['baseline']['sha256'],
                                expected_edited_sha256=body['inputs']['edited']['sha256'],
                                scene_files=[(r['path'], r['sha256']) for r in body['scene_files']
                                             if r['path'] not in bundle_inputs], accepted_bundle=accepted_path)
    if replay.sha256 != plan.sha256:
        raise ValueError('plan does not match recomputed three-way analysis')
    if body['status'] == 'blocked':
        raise UpdateRefused('update plan blocked: ' + _json(body['refusals']))
    return body


def _mask_target(shape, operation):
    node = deepcopy(shape)
    if 'move_mm' in operation:
        offset = node.find('p:spPr/a:xfrm/a:off', N)
        offset.set('x', '__OWNED_X__')
        offset.set('y', '__OWNED_Y__')
    if 'fill_rgb' in operation:
        node.find('p:spPr/a:solidFill/a:srgbClr', N).set('val', '__OWNED_RGB__')
    if 'text' in operation:
        node.find('p:txBody/a:p/a:r/a:t', N).text = '__OWNED_TEXT__'
    return node


def _verify_preservation(source, candidate, operations):
    """Independently mask only owned leaves; every other XML value must match."""
    _, _, old_parts, old_comment, old_slides = _load(source)
    _, _, new_parts, new_comment, new_slides = _load(candidate)
    if set(old_parts) != set(new_parts) or old_comment != new_comment:
        raise RuntimeError('package members or comment changed unexpectedly')
    selected = {(op['slide'], op['shape_id']): op for op in operations}
    old_roots = {i: (part, root) for i, part, root in old_slides}
    new_roots = {i: (part, root) for i, part, root in new_slides}
    if set(old_roots) != set(new_roots):
        raise RuntimeError('slide inventory changed unexpectedly')
    allowed_parts = {old_roots[slide][0] for slide, _ in selected}
    byte_unchanged = []
    for part in old_parts:
        if part not in allowed_parts:
            if old_parts[part] != new_parts[part]:
                raise RuntimeError('unrelated member changed: ' + part)
            byte_unchanged.append(part)
    changed = []
    for slide in old_roots:
        old_part, old_root = old_roots[slide]
        new_part, new_root = new_roots[slide]
        if old_part != new_part:
            raise RuntimeError('slide part mapping changed')
        for root in (old_root, new_root):
            for row, node in list(_shapes(root)):
                operation = selected.get((slide, row['shape_id']))
                if operation:
                    node.getparent().replace(node, _mask_target(node, operation))
        # Preservation is stricter than visual diff classification: comments,
        # processing instructions, mixed-content tails and formatting whitespace
        # are user content too. Native patching must retain all of them.
        if (E.tostring(old_root, method='c14n', with_comments=True)
                != E.tostring(new_root, method='c14n', with_comments=True)):
            raise RuntimeError('unowned shape properties or slide context changed')
        if old_parts[old_part] != new_parts[new_part]:
            changed.append(old_part)
    old_shapes = _raw_shapes(source, _file_hash(source))
    new_shapes = _raw_shapes(candidate, _file_hash(candidate))
    if set(old_shapes) != set(new_shapes):
        raise RuntimeError('shape inventory changed')
    properties = []
    for key, operation in selected.items():
        before, after = old_shapes[key][0], new_shapes[key][0]
        for field in set(operation) - {'slide', 'shape_id'}:
            if field == 'move_mm':
                expected = [before['bounds_emu'][i] + round(operation[field][i] * EMU_PER_MM) for i in (0, 1)]
                actual = after['bounds_emu'][:2]
            elif field == 'fill_rgb':
                expected, actual = operation[field], after['fill']['rgb']
            else:
                expected, actual = operation[field], after['text']
            if expected != actual:
                raise RuntimeError('planned property value was not applied: ' + field)
        properties.append({'slide': key[0], 'shape_id': key[1],
                           'fields': sorted(set(operation) - {'slide', 'shape_id'}),
                           'before': before, 'after': after})
    return {'changed_parts': sorted(changed), 'byte_identical_unrelated_parts': sorted(byte_unchanged),
            'all_unowned_xml_values_identical': True, 'properties': properties}


def _outputs(destination, journal, protected):
    destination = Path(destination).expanduser()
    journal = Path(journal).expanduser() if journal is not None else destination.with_suffix('.journal.json')
    for path in (destination, journal):
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
        if path.resolve() in {Path(p).resolve() for p in protected}:
            raise ValueError('output must not be an input')
    destination, journal = destination.resolve(), journal.resolve()
    if destination == journal or destination.suffix.lower() != '.pptx' or journal.suffix.lower() != '.json':
        raise ValueError('choose distinct new .pptx and .json output paths')
    if destination.parent != journal.parent:
        raise ValueError('PPTX and journal must share a destination directory')
    return destination, journal


def _publish_pair(candidate, destination, journal_candidate, journal, inputs):
    _check_inputs(inputs)
    linked = []
    try:
        for source, target in ((candidate, destination), (journal_candidate, journal)):
            expected = _file_hash(source)
            os.link(source, target)
            stat = source.stat()
            linked.append((target, stat.st_dev, stat.st_ino, expected))
        _check_inputs(inputs)
        for target, device, inode, expected in linked:
            stat = target.lstat()
            if (stat.st_dev, stat.st_ino) != (device, inode) or _file_hash(target) != expected:
                raise RuntimeError('published file changed concurrently; transaction not confirmed: ' + str(target))
    except BaseException:
        # Remove only links created by this transaction, and only while their
        # identity and bytes still match. Concurrent user replacements survive.
        for target, device, inode, expected in reversed(linked):
            try:
                stat = target.lstat()
                if (stat.st_dev, stat.st_ino) == (device, inode) and _file_hash(target) == expected:
                    target.unlink()
            except FileNotFoundError:
                pass
        raise


def _journal(payload):
    record = {'schema_version': 1, 'kind': 'guarded_update_journal',
              'journal_sha256': _digest(payload), 'payload': payload}
    if len(_json(record).encode()) > 16_000_000:
        raise ValueError('journal exceeds 16 MB input/output budget')
    return record


def apply_update(plan, destination, *, journal=None, additional_inputs=()):
    """Revalidate/replay a plan, stage a patch and proof, then publish a new pair."""
    body = _validated_plan(plan)
    inputs = list(body['inputs'].values()) + body['scene_files'] + list(additional_inputs)
    _check_inputs(inputs)
    destination, journal = _outputs(destination, journal, [r['path'] for r in inputs])
    destination.parent.mkdir(parents=True, exist_ok=True)
    source = Path(body['inputs']['edited']['path'])
    operations = [r['operation'] for r in body['operations']]
    with tempfile.TemporaryDirectory(prefix='.scene-update-', dir=destination.parent) as directory:
        candidate = Path(directory) / 'candidate.pptx'
        if operations:
            native_report = patch_pptx(source, candidate, operations, expected_sha256=body['inputs']['edited']['sha256'])
        else:
            candidate.write_bytes(source.read_bytes())
            native_report = {'changes': [], 'validation': {'powerpoint': 'not performed'}}
        proof = _verify_preservation(source, candidate, operations)
        errors = audit(candidate)['errors']
        if errors:
            raise RuntimeError('candidate structural audit failed: ' + _json(errors))
        after_hash = _file_hash(candidate)
        record = _journal({'policy': POLICY, 'action': 'apply', 'runtime_sha256': _runtime_hashes(),
                           'plan_sha256': plan.sha256, 'inputs': inputs,
                           'retained_input': body['inputs']['edited'],
                           'output': {'path': str(destination), 'sha256': after_hash},
                           'base_scene_sha256': body['base_scene_sha256'],
                           'revised_scene_sha256': body['revised_scene_sha256'],
                           'decisions': body['decisions'], 'preserved_manual_changes': body['preserved_manual_changes'],
                           'refusals': body['refusals'], 'native_editor': native_report,
                           'preservation': proof, 'limits': LIMITS})
        if 'accepted_bundle' in body:
            record['payload']['accepted_bundle'] = body['accepted_bundle']
            record['journal_sha256'] = _digest(record['payload'])
        journal_candidate = Path(directory) / 'journal.json'
        write_report(journal_candidate, record)
        _publish_pair(candidate, destination, journal_candidate, journal, inputs)
    return record


def revert_update(output, source_journal, destination, *, journal=None):
    """Restore the exact retained input to a new file; refuse later output edits."""
    source_journal = Path(source_journal).resolve()
    journal_input = _input(source_journal)
    envelope = _read_json(source_journal, limit=16_000_000)
    _check_inputs([journal_input])
    if (set(envelope) != {'schema_version', 'kind', 'journal_sha256', 'payload'}
            or envelope['schema_version'] != 1 or envelope['kind'] != 'guarded_update_journal'
            or envelope['journal_sha256'] != _digest(envelope['payload'])):
        raise ValueError('journal integrity/envelope mismatch')
    body = envelope['payload']
    if body.get('action') != 'apply' or body.get('policy') != POLICY or body.get('runtime_sha256') != _runtime_hashes():
        raise ValueError('journal is not a compatible apply journal')
    edited_output = _input(output, body['output']['sha256'])
    retained = _input(body['retained_input']['path'], body['retained_input']['sha256'])
    inputs = [edited_output, retained, journal_input]
    destination, journal = _outputs(destination, journal, [r['path'] for r in inputs])
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.scene-revert-', dir=destination.parent) as directory:
        candidate = Path(directory) / 'reverted.pptx'
        candidate.write_bytes(Path(retained['path']).read_bytes())
        if _file_hash(candidate) != retained['sha256'] or audit(candidate)['errors']:
            raise RuntimeError('retained input could not be verified for revert')
        proof = _verify_preservation(retained['path'], candidate, [])
        record = _journal({'policy': POLICY, 'action': 'revert', 'runtime_sha256': _runtime_hashes(),
                           'reverts_journal_sha256': envelope['journal_sha256'], 'inputs': inputs,
                           'output': {'path': str(destination), 'sha256': retained['sha256']},
                           'preservation': proof, 'limits': LIMITS})
        journal_candidate = Path(directory) / 'revert-journal.json'
        write_report(journal_candidate, record)
        _publish_pair(candidate, destination, journal_candidate, journal, inputs)
    return record


def _read_json(path, *, limit=8_000_000):
    path = Path(path)
    if path.stat().st_size > limit:
        raise ValueError('JSON input exceeds bounded file size')
    return json.loads(path.read_text(), object_pairs_hook=_unique_pairs)


def load_plan(path):
    return UpdatePlan.from_record(_read_json(path, limit=16_000_000))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    plan_parser = sub.add_parser('plan')
    for name in ('base-scene', 'revised-scene', 'baseline-pptx', 'edited-pptx', 'plan'):
        plan_parser.add_argument('--' + name, required=True, type=Path)
    plan_parser.add_argument('--expected-baseline-sha256')
    plan_parser.add_argument('--expected-edited-sha256')
    apply_parser = sub.add_parser('apply')
    apply_parser.add_argument('--plan', type=Path, required=True)
    apply_parser.add_argument('--output', type=Path, required=True)
    apply_parser.add_argument('--journal', type=Path)
    revert_parser = sub.add_parser('revert')
    revert_parser.add_argument('--output-pptx', type=Path, required=True)
    revert_parser.add_argument('--source-journal', type=Path, required=True)
    revert_parser.add_argument('--output', type=Path, required=True)
    revert_parser.add_argument('--journal', type=Path)
    args = parser.parse_args(argv)
    if args.command == 'plan':
        scene_files = [(path, _file_hash(path)) for path in (args.base_scene, args.revised_scene)]
        plan = create_update_plan(_read_json(args.base_scene), _read_json(args.revised_scene),
                                  args.baseline_pptx, args.edited_pptx,
                                  expected_baseline_sha256=args.expected_baseline_sha256,
                                  expected_edited_sha256=args.expected_edited_sha256, scene_files=scene_files)
        inputs = list(plan.payload['inputs'].values()) + plan.payload['scene_files']
        if args.plan.resolve() in {Path(r['path']).resolve() for r in inputs}:
            raise ValueError('plan must not be an input path')
        write_report(args.plan, plan.record(), input_hashes=[(r['path'], r['sha256']) for r in inputs])
        print(plan.payload['status'] + ': ' + str(args.plan))
        return plan.record()
    if args.command == 'apply':
        plan_input = _input(args.plan)
        plan = load_plan(args.plan)
        _check_inputs([plan_input])
        return apply_update(plan, args.output, journal=args.journal, additional_inputs=[plan_input])
    return revert_update(args.output_pptx, args.source_journal, args.output, journal=args.journal)


if __name__ == '__main__':
    main()
