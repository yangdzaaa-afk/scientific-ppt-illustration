# SPDX-License-Identifier: MIT
"""Explicit accepted scene/PPTX bundles for finite, repeatable editing.

A bundle is an immutable new directory. Local overrides are retained as
overrides, never silently promoted to source geometry or full-regeneration truth.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import importlib.metadata
import json
import os
import platform
from pathlib import Path
import shutil
import tempfile

from lxml import etree as E

from cli_runtime import publish_new_directory as _rename_exclusive
from edit_native import _load
from pptx_primitives import U
from scene_registry import compiler_for_scene
from scene_diff import (_digest, _file_hash, _identified, _json, _ppt_snapshot,
                        _property_changes, _scene_snapshot, _unique_pairs, diff_scenes, write_report)
from scene_update import (_check_inputs, _input, _read_json, _runtime_hashes,
                          _validated_plan, _verify_preservation, create_update_plan, load_plan)


SCHEMA = 1
POLICY = 'accepted-scene-baseline-v1'
MAX_REVISIONS = 32
MAX_BUNDLE_BYTES = 256_000_000
LIMITS = [
    'Finite source edits only; local overrides are not a model recovered from PowerPoint.',
    'Unknown, duplicate, missing or foreign scene identities and missing internal package resources cannot be accepted.',
    'Every save/context change needs a content-bound review token; no global core/thumbnail/theme waiver.',
    'A bundle with local overrides is not safe for full regeneration from its source IR.',
    'Lineage and hashes establish integrity and declared acceptance, not identity authentication or scientific validity.',
    'Maximum 32 accepted revisions and 256 MB total bundle bytes; history is retained rather than pruned.',
    'PowerPoint rendering, native editing and save/reopen are separate validation activities.',
]


def version_state():
    from scene_versions import CLASSIFIER_VERSION
    files = _runtime_hashes()
    for name in ('scene_baseline.py', 'scene_versions.py', 'scene_resolution.py',
                 'sphere_portable.py','sphere_portable_issue.py','sphere_paint_replay.py'):
        files[name] = _file_hash(Path(__file__).with_name(name))
    return {'schema_version': SCHEMA, 'policy': POLICY, 'classifier': CLASSIFIER_VERSION,
            'runtime_sha256': files, 'dependencies': {'python': platform.python_version(),
                'implementation': platform.python_implementation(),
                'lxml': importlib.metadata.version('lxml'),
                'python-pptx': importlib.metadata.version('python-pptx')}}


def _envelope(payload):
    return {'schema_version': SCHEMA, 'kind': 'accepted_scene_bundle',
            'bundle_sha256': _digest(payload), 'payload': payload}


@dataclass(frozen=True)
class AcceptedBaseline:
    path: Path
    canonical_manifest: str

    @property
    def manifest(self):
        return json.loads(self.canonical_manifest)['payload']

    @property
    def sha256(self):
        return json.loads(self.canonical_manifest)['bundle_sha256']

    @property
    def scene(self):
        return _read_json(self.path / 'scene.json')

    @property
    def pptx(self):
        return self.path / 'baseline.pptx'

    @property
    def pptx_sha256(self):
        return self.manifest['files']['baseline.pptx']

    @property
    def input_files(self):
        return [{'path': str(self.path / key), 'sha256': digest} for key, digest in
                {'manifest.json': _file_hash(self.path / 'manifest.json'), **self.manifest['files']}.items()]


def _source_comparison(scene, pptx, namespace):
    """Compare actual shapes against a fresh compiler output in memory.

    The actual namespace remains the original namespace. Remapping is applied
    only to the generated comparison rows, never to the PPTX metadata.
    """
    compiled = compiler_for_scene(scene).compile(scene)
    with tempfile.TemporaryDirectory(prefix='scene-baseline-probe-') as folder:
        reference = Path(folder) / 'source.pptx'
        compiled.canvas.save(reference)
        expected = _ppt_snapshot(reference, None)
    actual = _ppt_snapshot(pptx, None)
    indexed = {}
    for row in actual['rows']:
        if not _identified(row) or row['source_sha256'] != namespace:
            raise ValueError('unknown or foreign identity cannot enter an accepted baseline')
        if row['scene_id'] in indexed:
            raise ValueError('non-unique identity cannot enter an accepted baseline')
        indexed[row['scene_id']] = row
    expected_rows = {r['scene_id']: r for r in expected['rows']}
    if set(indexed) != set(expected_rows) or None in expected_rows:
        raise ValueError('accepted baseline identities do not cover exactly the source objects')
    comparison, overrides = [], {}
    source = _scene_snapshot(scene)
    for identity, before in sorted(expected_rows.items()):
        before['source_sha256'] = namespace
        for parent in before['parents']:
            parent['source_sha256'] = namespace
        after = indexed[identity]
        fields = _property_changes(before, after)
        if not fields:
            continue
        a, b = before['snapshot'], after['snapshot']
        local = {}
        node = source['nodes'][identity]
        if node['type'] in ('rect', 'ellipse', 'text') and node['hierarchy']['parent'] is None:
            if a['bounds_emu'] is not None and b['bounds_emu'] is not None and a['bounds_emu'][:2] != b['bounds_emu'][:2]:
                local['position'] = {'source': a['bounds_emu'][:2], 'accepted': b['bounds_emu'][:2]}
            if (node['type'] != 'text' and a['fill']['rgb'] is not None and b['fill']['rgb'] is not None
                    and a['fill']['rgb'] != b['fill']['rgb']):
                local['fill_rgb'] = {'source': a['fill']['rgb'], 'accepted': b['fill']['rgb']}
            if node['type'] == 'text' and a['text'] != b['text']:
                local['text'] = {'source': a['text'], 'accepted': b['text']}
        coupled = {'move', 'text', 'explicit_fill', 'name', 'alt_text', 'semantic_content'}
        if a['transform_without_offset'] == b['transform_without_offset']:
            coupled.add('transform_encoding')
        if a['text_without_content'] == b['text_without_content']:
            coupled.add('text_encoding')
        if a['text'] in ('', None) and a['text'] == b['text'] and a['normalized_empty_text'] == b['normalized_empty_text']:
            coupled.add('text_encoding')
        blocked_properties = []
        if a['text_without_content'] != b['text_without_content'] and 'text_encoding' not in coupled:
            blocked_properties.append('text')
        if a['fill_without_rgb'] != b['fill_without_rgb'] or not b['fill']['locally_editable_rgb']:
            if 'explicit_fill' in fields:
                blocked_properties.append('fill_rgb')
        structural = set(fields) - coupled - {'text_encoding', 'explicit_fill'}
        override = {'fields': fields, 'local_properties': local, 'blocked_properties': blocked_properties,
                    'block_all_source_updates': bool(structural),
                    'snapshot_sha256': _digest(after), 'reason': 'Explicit accepted PPTX local override; source remains independent.'}
        overrides[identity] = override
        comparison.append({'scene_id': identity, 'fields': fields, 'before': before, 'after': after,
                           'override': override})
    # Even a background, theme, note, comment or unknown extension can be
    # lost by regeneration. Compare all generated package members, excluding
    # only the two clock timestamps. Keep non-source-equivalent context bound.
    with tempfile.TemporaryDirectory(prefix='scene-context-proof-') as folder:
        generated = Path(folder) / 'source.pptx'
        compiled.canvas.save(generated)
        _, _, generated_parts, generated_comment, _ = _load(generated)
    _, _, actual_parts, actual_comment, _ = _load(pptx)
    context = []
    for part in sorted(set(generated_parts) | set(actual_parts)):
        a, b = generated_parts.get(part), actual_parts.get(part)
        if part == 'docProps/core.xml' and a is not None and b is not None:
            a, b = _core_without_dates(a), _core_without_dates(b)
        elif part.startswith('ppt/slides/slide') and part.endswith('.xml') and a is not None and b is not None:
            # Shape differences have detailed object records, but retaining
            # full slide bytes also protects comments, PI/tails and context.
            a = E.tostring(E.fromstring(a), method='c14n', with_comments=True)
            b = E.tostring(E.fromstring(b), method='c14n', with_comments=True)
        if a != b:
            context.append({'part': part, 'source_sha256': None if a is None else hashlib.sha256(a).hexdigest(),
                            'accepted_sha256': None if b is None else hashlib.sha256(b).hexdigest()})
    if generated_comment != actual_comment:
        context.append({'part': 'ZIP_COMMENT', 'source_sha256': hashlib.sha256(generated_comment).hexdigest(),
                        'accepted_sha256': hashlib.sha256(actual_comment).hexdigest()})
    result = {'source_scene_sha256': source['source_sha256'], 'identity_namespace': namespace,
            'objects': comparison, 'overrides': overrides,
            'identity_map': {key: row['locator'] for key, row in sorted(indexed.items())},
            'dependency_edges': diff_scenes(scene, scene)['dependency_edges'],
            'package_context_overrides': context,
            'full_regeneration_allowed': not bool(overrides or context)}
    return json.loads(_json(result))


def _core_without_dates(data):
    root = E.fromstring(data)
    for child in root:
        if child.tag in ('{http://purl.org/dc/terms/}created', '{http://purl.org/dc/terms/}modified'):
            child.text = '__GENERATED_DATE__'
    return E.tostring(root, method='c14n', with_comments=True)


def _seed_evidence(scene, pptx):
    """Only a compiler-equivalent initial state may establish the origin."""
    _, _, parts, comment, slides = _load(pptx)
    compiler=compiler_for_scene(scene)
    owners=[]
    from sphere_portable import NS,N
    pr=parts['ppt/presentation.xml']
    if NS.encode("ascii") in pr and E.fromstring(pr,E.XMLParser(resolve_entities=False,no_network=True)).xpath('./p:extLst/p:ext[@uri=$uri]',namespaces=N,uri=NS):
        if len(slides)!=1:raise ValueError("Portable sphere seed must be one issued slide")
        from sphere_portable_issue import compile_seed_comparison
        compiled,owners=compile_seed_comparison(compiler,scene,pr,slides[0][2])
    else:
        compiled=compiler.compile(scene)
    with tempfile.TemporaryDirectory(prefix='scene-seed-proof-') as folder:
        expected = Path(folder) / 'expected.pptx'
        compiled.canvas.save(expected)
        _, _, expected_parts, expected_comment, _ = _load(expected)
    if set(parts) != set(expected_parts) or comment != expected_comment:
        raise ValueError('seed is not compiler-equivalent; establish a generated seed then explicitly accept changes')
    for name in parts:
        a, b = parts[name], expected_parts[name]
        if name == 'docProps/core.xml':
            a, b = _core_without_dates(a), _core_without_dates(b)
        if a != b:
            raise ValueError('seed differs from compiler output in ' + name + '; use explicit acceptance')
    return compiled.source_sha256,tuple(owners)


def _verify_seed(scene,pptx):
    return _seed_evidence(scene,pptx)[0]


def _load_integrity(path):
    path = Path(path).expanduser().resolve()
    record = _read_json(path / 'manifest.json', limit=24_000_000)
    if (set(record) != {'schema_version', 'kind', 'bundle_sha256', 'payload'}
            or type(record['schema_version']) is not int or record['schema_version'] != SCHEMA
            or record['kind'] != 'accepted_scene_bundle' or record['bundle_sha256'] != _digest(record['payload'])):
        raise ValueError('bundle manifest envelope/hash is invalid')
    manifest = record['payload']
    if manifest.get('policy') != POLICY:
        raise ValueError('unsupported bundle policy')
    files = manifest.get('files', {})
    required = {'scene.json', 'baseline.pptx', 'origin.scene.json', 'origin.pptx', 'lineage.json',
                'acceptance.json', 'source-comparison.json'}
    if not required <= set(files) or len(files) > 2048:
        raise ValueError('bundle member manifest is incomplete or exceeds budget')
    total = 0
    for name, digest in files.items():
        relative = Path(name)
        target = path / relative
        if relative.is_absolute() or '..' in relative.parts or target.is_symlink() or not target.is_file():
            raise ValueError('missing or unsafe bundle member: ' + name)
        total += target.stat().st_size
        if total > MAX_BUNDLE_BYTES or _file_hash(target) != digest:
            raise ValueError('bundle member hash/budget conflict: ' + name)
    present = {p.relative_to(path).as_posix() for p in path.rglob('*') if p.is_file() or p.is_symlink()}
    if present != set(files) | {'manifest.json'}:
        raise ValueError('bundle contains unmanifested files')
    bundle = AcceptedBaseline(path, _json(record))
    comparison = _source_comparison(bundle.scene, bundle.pptx, manifest['identity_namespace'])
    if (comparison != _read_json(path / 'source-comparison.json', limit=24_000_000)
            or manifest['overrides'] != comparison['overrides']
            or manifest['identity_map'] != comparison['identity_map']
            or manifest['package_context_overrides'] != comparison['package_context_overrides']
            or manifest['full_regeneration_allowed'] != comparison['full_regeneration_allowed']
            or manifest['source_scene_sha256'] != comparison['source_scene_sha256']):
        raise ValueError('bundle source/property/override proof is inconsistent')
    origin = _read_json(path / 'origin.scene.json')
    if _verify_seed(origin, path / 'origin.pptx') != manifest['identity_namespace']:
        raise ValueError('bundle origin namespace is inconsistent')
    lineage = _read_json(path / 'lineage.json', limit=24_000_000)
    if (not lineage or len(lineage) > MAX_REVISIONS or manifest['revision'] != len(lineage) - 1
            or manifest['lineage_sha256'] != _digest(lineage)):
        raise ValueError('bundle revision lineage is inconsistent')
    previous = None
    for index, entry in enumerate(lineage):
        if entry['revision'] != index or entry['previous_entry_sha256'] != previous:
            raise ValueError('broken revision lineage chain')
        previous = _digest(entry)
    if lineage[-1]['pptx_sha256'] != bundle.pptx_sha256 or lineage[-1]['scene_sha256'] != comparison['source_scene_sha256']:
        raise ValueError('lineage head does not match accepted state')
    acceptance = _read_json(path / 'acceptance.json', limit=24_000_000)
    if lineage[-1]['acceptance_sha256'] != _digest(acceptance):
        raise ValueError('lineage acceptance proof is inconsistent')
    _identity_review(acceptance['actor'], acceptance['reason'])
    if manifest['revision'] > 0:
        historical = _read_json(path / 'history' / f"{manifest['revision'] - 1:04d}" / 'manifest.json', limit=24_000_000)
        if (historical.get('bundle_sha256') != manifest['parent_bundle_sha256']
                or historical.get('bundle_sha256') != _digest(historical['payload'])
                or lineage[-1]['parent_bundle_sha256'] != historical['bundle_sha256']):
            raise ValueError('parent manifest/lineage proof is inconsistent')
    historical_parent = None
    for index in range(manifest['revision']):
        folder = path / 'history' / f'{index:04d}'
        record = _read_json(folder / 'manifest.json', limit=24_000_000)
        previous_manifest = record['payload']
        if (record['bundle_sha256'] != _digest(previous_manifest)
                or previous_manifest['revision'] != index
                or previous_manifest['parent_bundle_sha256'] != historical_parent):
            raise ValueError('historical manifest chain is inconsistent')
        for name in previous_manifest['files']:
            if name.startswith('history/'):
                continue
            if _file_hash(folder / name) != previous_manifest['files'][name]:
                raise ValueError('historical revision member hash is inconsistent')
        historical_acceptance = _read_json(folder / 'acceptance.json', limit=24_000_000)
        if (lineage[index]['acceptance_sha256'] != _digest(historical_acceptance)
                or lineage[index]['pptx_sha256'] != previous_manifest['files']['baseline.pptx']
                or lineage[index]['scene_sha256'] != previous_manifest['source_scene_sha256']
                or _digest(_read_json(folder / 'scene.json')) != previous_manifest['source_scene_sha256']):
            raise ValueError('historical lineage/provenance proof is inconsistent')
        historical_parent = record['bundle_sha256']
    if acceptance['kind'] == 'explicit_review':
        stored_report = deepcopy(acceptance['report'])
        report_hash = stored_report.pop('report_sha256', None)
        tokens = {item['token'] for item in stored_report['review_items']}
        decision = acceptance['decision']
        if (report_hash != _digest(stored_report) or stored_report['refusals']
                or decision['accepted'] is not True or set(decision['accepted_tokens']) != tokens
                or decision['report_sha256'] != report_hash or decision['pending_tokens'] or decision['refusals']):
            raise ValueError('stored explicit scope did not accept every required evidence token')
    from scene_versions import inspect_save
    health = inspect_save(bundle.pptx, bundle.pptx, manifest['identity_namespace'], comparison['identity_map'])
    if health['refusals']:
        raise ValueError('bundle package/identity integrity failed: ' + _json(health['refusals']))
    return bundle


def load_bundle(path, *, allow_stale=False):
    bundle = _load_integrity(path)
    if not allow_stale and bundle.manifest['versions'] != version_state():
        raise ValueError('stale bundle versions; inspect migration and explicitly migrate to a new bundle')
    return bundle


def _identity_review(actor, reason):
    if (not isinstance(actor, str) or not actor.strip() or len(actor) > 256 or
            not isinstance(reason, str) or not reason.strip() or len(reason) > 4096):
        raise ValueError('explicit acceptance actor and reason are required')
    return {'actor': actor, 'reason': reason}


def _publish(destination, scene, pptx, origin_scene, origin_pptx, acceptance, comparison, lineage,
             *, actor, reason, parent=None, extra_files=None, inputs=(), versions=None):
    destination = Path(destination).expanduser()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    _identity_review(actor, reason)
    with tempfile.TemporaryDirectory(prefix='.accepted-baseline-', dir=destination.parent) as temporary:
        stage = Path(temporary) / 'bundle'
        stage.mkdir()
        if parent is not None:
            for name in parent.manifest['files']:
                if name.startswith('history/'):
                    target = stage / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((parent.path / name).read_bytes())
            for name in ['manifest.json'] + [key for key in parent.manifest['files'] if not key.startswith('history/')]:
                target = stage / 'history' / f"{parent.manifest['revision']:04d}" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((parent.path / name).read_bytes())
        for name, value in {'scene.json': scene, 'origin.scene.json': origin_scene, 'acceptance.json': acceptance,
                            'source-comparison.json': comparison, 'lineage.json': lineage}.items():
            write_report(stage / name, value)
        for name, source in {'baseline.pptx': pptx, 'origin.pptx': origin_pptx}.items():
            with (stage / name).open('xb') as handle:
                handle.write(Path(source).read_bytes())
        for name, source in (extra_files or {}).items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as handle:
                handle.write(Path(source).read_bytes())
        update_plan = (extra_files or {}).get('update.plan.json')
        if update_plan is not None and _read_json(update_plan, limit=24_000_000).get('kind') == 'finite_resolution_plan':
            from scene_resolution import archive_records
            for name, value in archive_records(update_plan).items():
                write_report(stage / name, value)
        members = {p.relative_to(stage).as_posix(): _file_hash(p) for p in sorted(stage.rglob('*')) if p.is_file()}
        if sum(p.stat().st_size for p in stage.rglob('*') if p.is_file()) > MAX_BUNDLE_BYTES:
            raise ValueError('bundle size budget exceeded')
        payload = {'policy': POLICY, 'revision': len(lineage) - 1,
                   'parent_bundle_sha256': None if parent is None else parent.sha256,
                   'identity_namespace': comparison['identity_namespace'],
                   'source_scene_sha256': comparison['source_scene_sha256'],
                   'identity_map': comparison['identity_map'], 'overrides': comparison['overrides'],
                   'package_context_overrides': comparison['package_context_overrides'],
                   'full_regeneration_allowed': comparison['full_regeneration_allowed'],
                   'regeneration_decision': 'source_equivalent' if comparison['full_regeneration_allowed'] else 'refuse_full_regeneration_with_local_overrides',
                   'lineage_sha256': _digest(lineage), 'versions': versions or version_state(),
                   'acceptance': _identity_review(actor, reason), 'files': members, 'limits': LIMITS}
        write_report(stage / 'manifest.json', _envelope(payload))
        _check_inputs(inputs)
        validated = _load_integrity(stage)
        stage_stat = stage.stat()
        _rename_exclusive(stage, destination)
        try:
            _check_inputs(inputs)
            published = _load_integrity(destination)
            if published.sha256 != validated.sha256:
                raise RuntimeError('published bundle changed concurrently')
        except BaseException:
            # Remove only this transaction's unmodified directory. Preserve
            # any concurrent user changes, including replacement directories.
            try:
                present_stat = destination.lstat()
                if ((present_stat.st_dev, present_stat.st_ino) == (stage_stat.st_dev, stage_stat.st_ino)
                        and _load_integrity(destination).sha256 == validated.sha256):
                    shutil.rmtree(destination)
            except (FileNotFoundError, ValueError):
                pass
            raise
    return load_bundle(destination)


def seed_bundle(scene, pptx, destination, *, actor, reason, additional_inputs=()):
    _identity_review(actor, reason)
    source = _scene_snapshot(scene)['scene']
    input_file = _input(pptx)
    namespace,owners = _seed_evidence(source,pptx)
    comparison = _source_comparison(source, pptx, namespace)
    differences=comparison['overrides']
    if owners:
        # The ordinary compiler cannot preserve these optional native marks
        # on full regeneration. Keep their conservative protected override
        # and package-context records; no user/manual differences are approved.
        if (set(differences)!=set(owners) or comparison['full_regeneration_allowed']
                or any(v['fields']!=['unsupported_identity_properties'] or v['local_properties'] or not v['block_all_source_updates']
                       for v in differences.values())
                or {r['part'] for r in comparison['package_context_overrides']}!={'ppt/presentation.xml','ppt/slides/slide1.xml'}):
            raise ValueError("Portable seed has differences beyond original compiler-issued owner marks")
    elif differences:
        raise ValueError('seed contains source/finite property inconsistencies')
    acceptance = {'kind': 'compiler_equivalent_seed', 'selected_scope': 'exact_compiler_output',
                  'origin_sha256': input_file['sha256'], **_identity_review(actor, reason)}
    if owners:
        acceptance['preserved_original_issuance_owners']=sorted(owners)
    lineage = [{'revision': 0, 'event': 'seed', 'previous_entry_sha256': None,
                'parent_bundle_sha256': None, 'scene_sha256': comparison['source_scene_sha256'],
                'pptx_sha256': input_file['sha256'], 'acceptance_sha256': _digest(acceptance)}]
    return _publish(destination, source, pptx, source, pptx, acceptance, comparison, lineage,
                    actor=actor, reason=reason, inputs=[input_file] + list(additional_inputs))


def _verified_update(parent, plan_path, journal_path):
    # Explicit protocol dispatch; resolution records never masquerade as an
    # old guarded plan or relax the old validator's refusal rules.
    if _read_json(plan_path, limit=24_000_000).get('kind') == 'finite_resolution_plan':
        from scene_resolution import verify_for_acceptance
        return verify_for_acceptance(parent, plan_path, journal_path)
    plan_input, journal_input = _input(plan_path), _input(journal_path)
    plan = load_plan(plan_path)
    body = _validated_plan(plan)
    association = body.get('accepted_bundle')
    if association is None or association['bundle_sha256'] != parent.sha256:
        raise ValueError('advancing source revisions requires a plan bound to this accepted bundle')
    record = _read_json(journal_path, limit=16_000_000)
    if (set(record) != {'schema_version', 'kind', 'journal_sha256', 'payload'} or record['schema_version'] != 1
            or record.get('kind') != 'guarded_update_journal' or record.get('journal_sha256') != _digest(record['payload'])
            or record['payload'].get('action') != 'apply' or record['payload'].get('plan_sha256') != plan.sha256
            or record['payload'].get('policy') != body['policy']
            or record['payload'].get('runtime_sha256') != _runtime_hashes()
            or record['payload'].get('retained_input') != body['inputs']['edited']
            or record['payload'].get('base_scene_sha256') != body['base_scene_sha256']
            or record['payload'].get('revised_scene_sha256') != body['revised_scene_sha256']
            or record['payload'].get('accepted_bundle') != association):
        raise ValueError('update journal/plan/runtime binding is invalid')
    journal = record['payload']
    output = _input(journal['output']['path'], journal['output']['sha256'])
    retained = _input(journal['retained_input']['path'], journal['retained_input']['sha256'])
    _verify_preservation(retained['path'], output['path'], [r['operation'] for r in body['operations']])
    _check_inputs([plan_input, journal_input, output, retained])
    return body['revised_scene'], Path(output['path']), [plan_input, journal_input, output, retained], {
        'update.plan.json': Path(plan_path), 'update.journal.json': Path(journal_path),
        'update-reference.pptx': Path(output['path'])}


def inspect_acceptance(bundle_path, candidate, *, plan=None, journal=None):
    from scene_versions import inspect_save
    parent = load_bundle(bundle_path)
    scene, reference = parent.scene, parent.pptx
    if (plan is None) != (journal is None):
        raise ValueError('supply both plan and apply journal for source advancement')
    if plan is not None:
        scene, reference, _, _ = _verified_update(parent, plan, journal)
    report = inspect_save(reference, candidate, parent.manifest['identity_namespace'], parent.manifest['identity_map'])
    try:
        source_comparison = _source_comparison(scene, candidate, parent.manifest['identity_namespace'])
    except ValueError as error:
        source_comparison = {'refusals': [{'reason': 'source_identity_or_geometry_comparison_failed', 'details': str(error)}]}
    return {'kind': 'baseline_acceptance_preview', 'bundle_sha256': parent.sha256,
            'next_scene_sha256': _scene_snapshot(scene)['source_sha256'],
            'save_report': report, 'source_comparison': source_comparison}


def _writeback(scene, comparison, selected):
    result = deepcopy(scene)
    nodes = {row['id']: row for row in result['objects']}
    changes = []
    seen = set()
    for item in selected:
        if not isinstance(item, dict) or set(item) != {'scene_id', 'property'}:
            raise ValueError('writeback selections need exact scene_id/property')
        identity, property_name = item['scene_id'], item['property']
        if (identity, property_name) in seen:
            raise ValueError('duplicate writeback property')
        seen.add((identity, property_name))
        override = comparison['overrides'].get(identity)
        raw = nodes.get(identity)
        if (override is None or property_name not in override['local_properties'] or raw is None
                or raw['type'] not in ('rect', 'ellipse', 'text') or raw.get('transform') or raw.get('layout')
                or raw.get('native3d') or override['block_all_source_updates']
                or property_name in override['blocked_properties']):
            raise ValueError('writeback is not uniquely supported for ' + str(item))
        if any(e['depends_on'] == identity for e in comparison['dependency_edges']):
            raise ValueError('writeback with dependent layout/connection objects requires explicit geometric reconciliation')
        value = override['local_properties'][property_name]['accepted']
        geometry = raw['geometry']
        if property_name == 'position':
            if any(type(geometry[key]) not in (int, float) for key in ('x', 'y')):
                raise ValueError('parameter/expression position cannot be uniquely written back')
            geometry['x'], geometry['y'] = [v / U for v in value]
        elif property_name == 'fill_rgb':
            fill = raw.get('style', {}).get('fill', result.get('style', {}).get('fill', 'A8BBC6'))
            if not isinstance(fill, str):
                raise ValueError('writeback requires an opaque source RGB string')
            raw.setdefault('style', {})['fill'] = value
        elif property_name == 'text':
            if raw['type'] != 'text' or any(character in value for character in '\n\r\t'):
                raise ValueError('text writeback requires a single plain source line')
            geometry['text'] = value
        else:
            raise ValueError('unsupported writeback property')
        changes.append({**item, 'values': override['local_properties'][property_name]})
    return result, changes


def accept_bundle(bundle_path, candidate, destination, *, selected_tokens, report_sha256, actor, reason,
                  writeback=(), plan=None, journal=None, additional_inputs=()):
    from scene_versions import validate_acceptance
    parent = load_bundle(bundle_path)
    if parent.manifest['revision'] + 1 >= MAX_REVISIONS:
        raise ValueError('accepted revision budget exceeded')
    _identity_review(actor, reason)
    input_files = parent.input_files + [_input(candidate)] + list(additional_inputs)
    scene, reference, extra = parent.scene, parent.pptx, {}
    if (plan is None) != (journal is None):
        raise ValueError('source advancement requires both plan and journal')
    if plan is not None:
        scene, reference, update_inputs, extra = _verified_update(parent, plan, journal)
        input_files.extend(update_inputs)
    preview = inspect_acceptance(bundle_path, candidate, plan=plan, journal=journal)
    report = preview['save_report']
    if report['report_sha256'] != report_sha256:
        raise ValueError('stale acceptance report; inspect current files again')
    decision = validate_acceptance(report, selected_tokens)
    if not decision['accepted']:
        raise ValueError('acceptance refused: ' + _json(decision))
    before_comparison = preview['source_comparison']
    if before_comparison.get('refusals'):
        raise ValueError('source comparison refused: ' + _json(before_comparison['refusals']))
    scene, source_changes = _writeback(scene, before_comparison, writeback)
    comparison = _source_comparison(scene, candidate, parent.manifest['identity_namespace'])
    acceptance = {'kind': 'explicit_review', 'previous_bundle_sha256': parent.sha256,
                  'report': report, 'decision': decision, 'writeback': source_changes,
                  'reference_sha256': _file_hash(reference), 'candidate_sha256': _file_hash(candidate),
                  **_identity_review(actor, reason)}
    lineage = _read_json(parent.path / 'lineage.json', limit=24_000_000)
    lineage.append({'revision': len(lineage), 'event': 'source_update_and_accept' if plan is not None else 'manual_save_accept',
                    'previous_entry_sha256': _digest(lineage[-1]), 'parent_bundle_sha256': parent.sha256,
                    'scene_sha256': comparison['source_scene_sha256'], 'pptx_sha256': _file_hash(candidate),
                    'acceptance_sha256': _digest(acceptance)})
    return _publish(destination, scene, candidate, _read_json(parent.path / 'origin.scene.json'),
                    parent.path / 'origin.pptx', acceptance, comparison, lineage,
                    actor=actor, reason=reason, parent=parent, extra_files=extra, inputs=input_files)


def plan_from_bundle(bundle_path, revised, latest, *, scene_files=()):
    bundle = load_bundle(bundle_path)
    return create_update_plan(bundle.scene, revised, bundle.pptx, latest, accepted_bundle=bundle.path,
                              scene_files=scene_files)


def require_regeneration_safe(bundle_path):
    bundle = load_bundle(bundle_path)
    if not bundle.manifest['full_regeneration_allowed']:
        raise ValueError('full regeneration would discard accepted local overrides; use finite bundle updates')
    return bundle.scene


def migration_report(bundle_path):
    from scene_versions import migration_dry_run
    envelope = _read_json(Path(bundle_path) / 'manifest.json', limit=24_000_000)
    if envelope.get('bundle_sha256') != _digest(envelope.get('payload')):
        raise ValueError('invalid bundle integrity; cannot inspect migration')
    if envelope.get('schema_version') != SCHEMA:
        recorded = deepcopy(envelope['payload']['versions'])
        recorded['schema_version'] = envelope.get('schema_version')
        report = migration_dry_run(recorded, version_state())
        report.pop('report_sha256', None)
        report.update(bundle_sha256=envelope['bundle_sha256'], bundle_path=str(Path(bundle_path).resolve()))
        report['report_sha256'] = _digest(report)
        return report
    try:
        bundle = load_bundle(bundle_path, allow_stale=True)
    except ValueError as error:
        report = migration_dry_run(envelope['payload']['versions'], version_state())
        report.pop('report_sha256', None)
        report['refusals'].append({'reason': 'bundle_revalidation_failed', 'details': str(error)})
        report.update(status='refused', bundle_sha256=envelope['bundle_sha256'],
                      bundle_path=str(Path(bundle_path).resolve()))
        report['report_sha256'] = _digest(report)
        return report
    report = migration_dry_run(bundle.manifest['versions'], version_state())
    report.pop('report_sha256', None)
    report['bundle_sha256'] = bundle.sha256
    report['bundle_path'] = str(bundle.path)
    report['report_sha256'] = _digest(report)
    return report


def migrate_bundle(bundle_path, destination, *, report_sha256, actor, reason):
    parent = load_bundle(bundle_path, allow_stale=True)
    report = migration_report(bundle_path)
    if report_sha256 != report['report_sha256']:
        raise ValueError('stale migration report')
    if report.get('refusals') or report.get('status') == 'unsupported':
        raise ValueError('unsupported version migration')
    if parent.manifest['revision'] + 1 >= MAX_REVISIONS:
        raise ValueError('accepted revision budget exceeded')
    comparison = _source_comparison(parent.scene, parent.pptx, parent.manifest['identity_namespace'])
    acceptance = {'kind': 'explicit_version_migration', 'report': report, **_identity_review(actor, reason)}
    lineage = _read_json(parent.path / 'lineage.json', limit=24_000_000)
    lineage.append({'revision': len(lineage), 'event': 'runtime_migration', 'previous_entry_sha256': _digest(lineage[-1]),
                    'parent_bundle_sha256': parent.sha256, 'scene_sha256': comparison['source_scene_sha256'],
                    'pptx_sha256': parent.pptx_sha256, 'acceptance_sha256': _digest(acceptance)})
    return _publish(destination, parent.scene, parent.pptx, _read_json(parent.path / 'origin.scene.json'),
                    parent.path / 'origin.pptx', acceptance, comparison, lineage, actor=actor, reason=reason,
                    parent=parent, inputs=parent.input_files)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    seed = sub.add_parser('seed')
    seed.add_argument('--scene', type=Path, required=True)
    seed.add_argument('--pptx', type=Path, required=True)
    seed.add_argument('--bundle', type=Path, required=True)
    for command in ('inspect', 'accept'):
        child = sub.add_parser(command)
        child.add_argument('--bundle', type=Path, required=True)
        child.add_argument('--candidate', type=Path, required=True)
        child.add_argument('--plan', type=Path)
        child.add_argument('--journal', type=Path)
        if command == 'inspect':
            child.add_argument('--report', type=Path, required=True)
        else:
            child.add_argument('--selection', type=Path, required=True)
            child.add_argument('--output-bundle', type=Path, required=True)
    plan_parser = sub.add_parser('plan')
    plan_parser.add_argument('--bundle', type=Path, required=True)
    plan_parser.add_argument('--revised-scene', type=Path, required=True)
    plan_parser.add_argument('--latest', type=Path, required=True)
    plan_parser.add_argument('--output-plan', type=Path, required=True)
    for command in ('migration-report', 'migrate'):
        child = sub.add_parser(command)
        child.add_argument('--bundle', type=Path, required=True)
        if command == 'migration-report':
            child.add_argument('--report', type=Path, required=True)
        else:
            child.add_argument('--report-sha256', required=True)
            child.add_argument('--output-bundle', type=Path, required=True)
    for child in (seed, sub.choices['accept'], sub.choices['migrate']):
        child.add_argument('--actor', required=True)
        child.add_argument('--reason', required=True)
    args = parser.parse_args(argv)
    if args.command == 'seed':
        input_scene = _input(args.scene)
        result = seed_bundle(_read_json(args.scene), args.pptx, args.bundle, actor=args.actor, reason=args.reason,
                             additional_inputs=[input_scene])
        _check_inputs([input_scene])
        return result
    if args.command == 'inspect':
        result = inspect_acceptance(args.bundle, args.candidate, plan=args.plan, journal=args.journal)
        guards = list(result['save_report']['inputs'].values()) + load_bundle(args.bundle).input_files
        if args.plan is not None:
            guards.extend([_input(args.plan), _input(args.journal)])
        write_report(args.report, result, input_hashes=[(r['path'], r['sha256']) for r in guards])
        return result
    if args.command == 'accept':
        selection_input = _input(args.selection)
        selection = _read_json(args.selection)
        result = accept_bundle(args.bundle, args.candidate, args.output_bundle,
                               selected_tokens=selection['selected_tokens'], report_sha256=selection['report_sha256'],
                               writeback=selection.get('writeback', []), plan=args.plan, journal=args.journal,
                               actor=args.actor, reason=args.reason, additional_inputs=[selection_input])
        _check_inputs([selection_input])
        return result
    if args.command == 'plan':
        source = _input(args.revised_scene)
        result = plan_from_bundle(args.bundle, _read_json(args.revised_scene), args.latest,
                                  scene_files=[(source['path'], source['sha256'])])
        write_report(args.output_plan, result.record(), input_hashes=[(r['path'], r['sha256']) for r in
                     list(result.payload['inputs'].values()) + result.payload['scene_files']])
        return result
    if args.command == 'migration-report':
        result = migration_report(args.bundle)
        write_report(args.report, result)
        return result
    return migrate_bundle(args.bundle, args.output_bundle, report_sha256=args.report_sha256,
                          actor=args.actor, reason=args.reason)


if __name__ == '__main__':
    main()
