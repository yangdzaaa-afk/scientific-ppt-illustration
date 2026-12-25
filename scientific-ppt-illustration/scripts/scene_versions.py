# SPDX-License-Identifier: MIT
"""Evidence-bound save review and runtime migration; never writes a PPTX.

Accepting a report acknowledges exact changed bytes and explicit shape fields.
It does not recover source parameters or declare an arbitrary file a scene IR.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import platform
import posixpath
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as E
from pptx.opc.constants import CONTENT_TYPE as CT

from audit_pptx import audit
from edit_native import N, META_NS, META_URI, IDENTITY_PATHS, _load, _shapes
from scene_registry import GENERATED_NATIVE_GROUP_KINDS
from scene_diff import _digest, _file_hash, _json, _unique_pairs, compare_pptx, write_report


SCHEMA_VERSION = 1
POLICY = 'explicit-pptx-save-acceptance-v1'
CLASSIFIER_VERSION = 'pptx-save-classifier-v1'
RUNTIME_FILES = ('scene_versions.py', 'scene_diff.py', 'scene_registry.py', 'edit_native.py', 'office_zip.py', 'audit_pptx.py')
SHA = re.compile(r'[0-9a-f]{64}')
CONTENT_NS = 'http://schemas.openxmlformats.org/package/2006/content-types'
MAX_XML_DIFFERENCES = 5000
XML_CONTENT_TYPES = {
    **{'{' + N['p'] + '}' + root: (content_type,) for root, content_type in (
        ('sld', CT.PML_SLIDE), ('sldLayout', CT.PML_SLIDE_LAYOUT),
        ('sldMaster', CT.PML_SLIDE_MASTER), ('notes', CT.PML_NOTES_SLIDE),
        ('notesMaster', CT.PML_NOTES_MASTER), ('handoutMaster', CT.PML_HANDOUT_MASTER),
        ('presentationPr', CT.PML_PRES_PROPS), ('viewPr', CT.PML_VIEW_PROPS),
        ('cmLst', CT.PML_COMMENTS), ('cmAuthorLst', CT.PML_COMMENT_AUTHORS))},
    '{' + N['p'] + '}presentation': (CT.PML_PRESENTATION_MAIN, CT.PML_TEMPLATE_MAIN,
                                    CT.PML_SLIDESHOW_MAIN, CT.PML_PRES_MACRO_MAIN),
    '{' + N['a'] + '}theme': (CT.OFC_THEME,),
    '{' + N['a'] + '}themeOverride': (CT.OFC_THEME_OVERRIDE,),
    '{' + N['a'] + '}tblStyleLst': (CT.PML_TABLE_STYLES,),
    '{http://schemas.openxmlformats.org/package/2006/relationships}Relationships': (CT.OPC_RELATIONSHIPS,),
    '{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties': (CT.OPC_CORE_PROPERTIES,),
    '{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Properties': (CT.OFC_EXTENDED_PROPERTIES,),
    '{http://schemas.openxmlformats.org/officeDocument/2006/custom-properties}Properties': (CT.OFC_CUSTOM_PROPERTIES,),
}


def runtime_manifest():
    """Files are mandatory: a missing implementation is not a new runtime."""
    root = Path(__file__).resolve().parent
    return {'schema_version': SCHEMA_VERSION, 'policy': POLICY,
            'classifier_version': CLASSIFIER_VERSION,
            'runtime_versions': {'python': platform.python_version(), 'lxml': list(E.LXML_VERSION)},
            'runtime_hashes': {name: _file_hash(root / name) for name in RUNTIME_FILES}}


def _refuse(rows, reason, **evidence):
    row = {'reason': reason, 'evidence': evidence}
    if row not in rows:
        rows.append(row)


def _seal(report):
    report['report_sha256'] = _digest(report)
    return json.loads(_json(report))


def _package(path, expected):
    """Read with bounded expansion; retain raw part hashes and all audit errors."""
    path = Path(path).expanduser().resolve()
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError('input SHA-256 mismatch: ' + str(path))
    if len(data) > 64_000_000:
        raise ValueError('PPTX exceeds 64 MB analysis budget')
    with ZipFile(path) as archive:
        infos = archive.infolist()
        if sum(info.file_size for info in infos) > 256_000_000:
            raise ValueError('PPTX expanded members exceed 256 MB analysis budget')
        if len({info.filename for info in infos}) != len(infos):
            raise ValueError('duplicate ZIP members')
        for info in infos:
            if (info.filename.startswith('/') or '\\' in info.filename
                    or posixpath.normpath(info.filename) != info.filename
                    or info.filename.startswith('../')):
                raise ValueError('noncanonical package member: ' + info.filename)
        members = {info.filename: archive.read(info) for info in infos}
        archive_metadata = [{'part': info.filename,
                             'date_time': list(info.date_time), 'compression': info.compress_type,
                             'create_system': info.create_system, 'create_version': info.create_version,
                             'extract_version': info.extract_version, 'flags': info.flag_bits,
                             'internal_attributes': info.internal_attr, 'external_attributes': info.external_attr,
                             'extra_hex': info.extra.hex(), 'comment_hex': info.comment.hex()}
                            for info in infos]
        comment = archive.comment
    errors, xml = [], {}
    for name, value in sorted(members.items()):
        if name.endswith(('.xml', '.rels')) or name == '[Content_Types].xml':
            try:
                node = E.fromstring(value, E.XMLParser(resolve_entities=False, no_network=True,
                                                      load_dtd=False, remove_comments=False))
                if node.getroottree().docinfo.doctype:
                    raise ValueError('DOCTYPE is unsupported')
                xml[name] = node
            except (E.XMLSyntaxError, ValueError) as error:
                errors.append({'part': name, 'reason': 'invalid_or_unsupported_xml', 'details': str(error)})
    types = xml.get('[Content_Types].xml')
    if types is None or types.tag != '{' + CONTENT_NS + '}Types':
        errors.append({'part': '[Content_Types].xml', 'reason': 'missing_or_invalid_content_types'})
    else:
        defaults, overrides = {}, {}
        for node in types:
            if node.tag == '{' + CONTENT_NS + '}Default':
                key, value, table = node.get('Extension'), node.get('ContentType'), defaults
            elif node.tag == '{' + CONTENT_NS + '}Override':
                key, value, table = node.get('PartName'), node.get('ContentType'), overrides
            else:
                errors.append({'part': '[Content_Types].xml', 'reason': 'unknown_content_type_element'})
                continue
            if not key or not value or key in table:
                errors.append({'part': '[Content_Types].xml', 'reason': 'invalid_or_duplicate_content_type', 'key': key})
            table[key] = value
        for name in sorted(members):
            if name != '[Content_Types].xml' and not name.endswith('/'):
                if not overrides.get('/' + name) and not defaults.get(name.rsplit('.', 1)[-1]):
                    errors.append({'part': name, 'reason': 'missing_content_type'})
        for name in sorted(overrides):
            if name and name.lstrip('/') not in members:
                errors.append({'part': name, 'reason': 'content_type_target_missing'})
        # A declaration's presence alone does not make a readable package:
        # assigning text/plain to a p:sld makes it a generic OPC Part. Check
        # the known XML contracts while retaining unknown extension parts.
        for name, node in xml.items():
            required_types = XML_CONTENT_TYPES.get(node.tag)
            declared = overrides.get('/' + name) or defaults.get(name.rsplit('.', 1)[-1])
            if required_types is not None and declared not in required_types:
                errors.append({'part': name, 'reason': 'content_type_root_mismatch',
                               'root': node.tag, 'declared': declared, 'expected': list(required_types)})
    # The existing native auditor probes every internal relationship target and
    # r:id/embed/link reference, including notes, media, theme and layout parts.
    try:
        native = audit(path)
        errors.extend({'part': None, 'reason': 'native_audit_failed', 'details': error}
                      for error in native['errors'])
    except (ValueError, KeyError, E.XMLSyntaxError, BadZipFile) as error:
        errors.append({'part': None, 'reason': 'native_audit_unreadable', 'details': str(error)})
    if _file_hash(path) != digest:
        raise ValueError('PPTX changed during save inspection')
    return {'path': str(path), 'sha256': digest, 'members': members, 'xml': xml,
            'comment': comment, 'archive_metadata': archive_metadata, 'resource_errors': errors}


def _xml_evidence(before, after):
    """Exact parsed XML evidence, including whitespace, comments and tails."""
    changes = []

    def emit(path, field, old, new):
        if old != new:
            if len(changes) >= MAX_XML_DIFFERENCES:
                raise ValueError('XML differences exceed review budget')
            changes.append({'path': path, 'field': field, 'before': old, 'after': new})

    def label(node):
        if node is None:
            return None
        return node.tag if isinstance(node.tag, str) else ('#comment' if node.tag is E.Comment else '#processing-instruction')

    def visit(a, b, path):
        emit(path, 'tag', label(a), label(b))
        for field in ('text', 'tail'):
            emit(path, field, getattr(a, field, None), getattr(b, field, None))
        emit(path, 'attributes', sorted(a.attrib.items()) if a is not None else None,
             sorted(b.attrib.items()) if b is not None else None)
        left, right = list(a) if a is not None else [], list(b) if b is not None else []
        for index in range(max(len(left), len(right))):
            visit(left[index] if index < len(left) else None,
                  right[index] if index < len(right) else None, path + '/' + str(index))

    visit(before, after, '/')
    return changes


def _known_empty_terminal(before, after):
    """Only exact empty terminal additions/removals on empty paragraphs qualify."""
    if before is None or after is None:
        return False
    cleaned, counts = [], []
    for original in (before, after):
        node, count = deepcopy(original), 0
        for paragraph in node.findall('.//a:p', N):
            if paragraph.xpath('./a:r | ./a:fld | ./a:br | .//a:t', namespaces=N):
                continue
            for terminal in list(paragraph.findall('a:endParaRPr', N)):
                # Tails are meaningful package evidence too; retain them.
                if not terminal.attrib and not len(terminal) and terminal.text is None and terminal.tail is None:
                    paragraph.remove(terminal)
                    count += 1
        cleaned.append(E.tostring(node, method='c14n', with_comments=True))
        counts.append(count)
    return counts[0] != counts[1] and cleaned[0] == cleaned[1]


def _review_item(inputs, *, kind, part, field, evidence, classification, scene_id=None, known=False):
    row = {'kind': kind, 'part': part, 'scene_id': scene_id, 'field': field,
           'classification': classification, 'known_normalization': known,
           'evidence': evidence, 'acceptance': 'explicit_token_required'}
    row['token'] = 'save-v1:' + _digest({'inputs': inputs, 'item': row})
    return row


def _identity_health(root, part, side, refusals, namespace, scene_ids):
    """The inventory must not skip malformed or unsupported shape containers."""
    tree = root.find('p:cSld/p:spTree', N)
    if tree is None:
        _refuse(refusals, 'missing_shape_tree', side=side, part=part)
        return

    def visit(container, *, component=False):
        permitted_properties = {'nvGrpSpPr', 'grpSpPr', 'extLst'}
        for node in container:
            if not isinstance(node.tag, str):
                continue
            local = E.QName(node).localname
            if node.tag != '{' + N['p'] + '}' + local or local not in set(IDENTITY_PATHS) | permitted_properties:
                _refuse(refusals, 'unrecognized_shape_tree_child', side=side, part=part,
                        tag=node.tag, path=node.getroottree().getpath(node))
                continue
            if local not in IDENTITY_PATHS:
                continue
            identities = node.findall(IDENTITY_PATHS[local], N)
            if len(identities) != 1:
                _refuse(refusals, 'missing_or_duplicate_native_identity', side=side, part=part,
                        path=node.getroottree().getpath(node), count=len(identities))
                continue
            extensions = [extension for extension in identities[0].findall('a:extLst/a:ext', N)
                          if extension.get('uri') == META_URI]
            values = [value for extension in extensions for value in extension.findall('{' + META_NS + '}metadata')]
            # A generated component owns child DrawingML as a single bounded
            # subtree. The outer scene identity and the exact component XML
            # are checked by compare_pptx. A child may have no SPI extension;
            # if it has one, duplicate/malformed values are still never valid.
            owns_children = component
            if not extensions and component:
                pass
            elif len(extensions) != 1 or len(values) != 1:
                _refuse(refusals, 'missing_or_nonunique_provenance', side=side, part=part,
                        shape_id=identities[0].get('id'), count=len(values))
            else:
                try:
                    metadata = json.loads(values[0].text or '{}', object_pairs_hook=_unique_pairs)
                    if not isinstance(metadata, dict):
                        raise ValueError('metadata must be an object')
                    if (isinstance(metadata.get('scene_id'), str)
                            and metadata['scene_id'] in scene_ids and metadata.get('source_sha256') == namespace
                            and metadata.get('scene_type') in GENERATED_NATIVE_GROUP_KINDS):
                        owns_children = True
                except (ValueError, TypeError) as error:
                    _refuse(refusals, 'invalid_or_ambiguous_provenance', side=side, part=part,
                            shape_id=identities[0].get('id'), details=str(error))
            if local == 'grpSp':
                visit(node, component=owns_children)

    visit(tree)


def inspect_save(before, after, expected_scene_sha256, scene_ids, *,
                 expected_before_sha256=None, expected_after_sha256=None):
    """Inspect exact files; known normalizations still require explicit review.

    Every changed member produces a review token, even when its XML was also
    analyzed by compare_pptx. Unknown identity/resource failures are hard refusals
    and cannot be converted to accepted overrides by selecting tokens.
    """
    if not isinstance(expected_scene_sha256, str) or not SHA.fullmatch(expected_scene_sha256):
        raise ValueError('expected_scene_sha256 must be a lowercase SHA-256')
    ids = list(scene_ids)
    if (not ids or any(not isinstance(value, str) or not value.strip() for value in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError('scene_ids must be nonempty unique stable identities')
    old = _package(before, expected_before_sha256)
    new = _package(after, expected_after_sha256)
    inputs = {key: {field: value[field] for field in ('path', 'sha256')}
              for key, value in (('before', old), ('after', new))}
    report = {'schema_version': SCHEMA_VERSION, 'kind': 'pptx_save_inspection',
              'manifest': runtime_manifest(), 'inputs': inputs,
              'expected_scene_sha256': expected_scene_sha256, 'scene_ids': sorted(ids),
              'review_items': [], 'refusals': [], 'strict_comparison': None,
              'resource_probes': {key: {'status': 'refused' if value['resource_errors'] else 'checked',
                                       'errors': value['resource_errors']}
                                  for key, value in (('before', old), ('after', new))}}
    refusals, items = report['refusals'], report['review_items']
    for side, package in (('before', old), ('after', new)):
        if package['resource_errors']:
            _refuse(refusals, 'invalid_package_or_missing_resource', side=side, errors=package['resource_errors'])
    try:
        manual = compare_pptx(before, after,
                              expected_source_sha256=old['sha256'], expected_edited_sha256=new['sha256'],
                              expected_scene_sha256=expected_scene_sha256, scene_ids=ids)
        report['strict_comparison'] = manual
        for key in ('unidentified_source_shapes', 'unidentified_edited_shapes',
                    'foreign_source_shapes', 'foreign_edited_shapes'):
            if manual[key]:
                _refuse(refusals, key, locators=manual[key])
        shapes = []
        for side, package in (('before', old), ('after', new)):
            _, _, _, _, slides = _load(package['path'])
            for _, part, root in slides:
                _identity_health(root, part, side, refusals, expected_scene_sha256, set(ids))
            included_parts = {part for _, part, _ in slides}
            package_slide_parts = {name for name in package['members']
                                   if re.fullmatch(r'ppt/slides/[^/]+\.xml', name)}
            if included_parts != package_slide_parts:
                _refuse(refusals, 'unreferenced_or_missing_slide_part', side=side,
                        parts=sorted(package_slide_parts ^ included_parts))
            shapes.append({row['metadata'].get('scene_id'): node
                           for _, _, root in slides for row, node in _shapes(root)})
        for row in manual['objects']:
            identity = row['scene_id']
            if identity not in ids or row['status'] not in ('unchanged', 'changed'):
                _refuse(refusals, 'unresolved_or_extra_identity', scene_id=identity, status=row['status'])
                continue
            for classified in row['field_classification']:
                field = classified['field']
                known = (classified['class'] == 'known_normalization'
                         and _known_empty_terminal(shapes[0].get(identity), shapes[1].get(identity)))
                category = 'known_normalization' if known else classified['class']
                if category == 'known_normalization' and not known:
                    category = 'override_or_refuse'
                items.append(_review_item(inputs, kind='shape_field',
                    part=row['after'][0]['locator']['part'], scene_id=identity, field=field,
                    classification=category, known=known,
                    evidence={'strict_field': deepcopy(classified), 'before': row['before'][0],
                              'after': row['after'][0], 'exact_empty_terminal_rule': known}))
    except (ValueError, KeyError, TypeError, E.XMLSyntaxError, BadZipFile) as error:
        _refuse(refusals, 'strict_identity_comparison_failed', details=str(error))
    for part in sorted(set(old['members']) | set(new['members'])):
        a, b = old['members'].get(part), new['members'].get(part)
        if a == b:
            continue
        evidence = {'before_sha256': hashlib.sha256(a).hexdigest() if a is not None else None,
                    'after_sha256': hashlib.sha256(b).hexdigest() if b is not None else None,
                    'before_bytes': len(a) if a is not None else None,
                    'after_bytes': len(b) if b is not None else None}
        known = _known_empty_terminal(old['xml'].get(part), new['xml'].get(part))
        if part in old['xml'] or part in new['xml']:
            try:
                evidence['xml_differences'] = _xml_evidence(old['xml'].get(part), new['xml'].get(part))
            except ValueError as error:
                _refuse(refusals, 'xml_review_budget_exceeded', part=part, details=str(error))
        classification = ('known_normalization' if known else 'explicit_core_properties_review'
                          if part == 'docProps/core.xml' else 'explicit_thumbnail_review'
                          if part.startswith('docProps/thumbnail.') else 'package_context_review')
        items.append(_review_item(inputs, kind='package_part', part=part, field='raw_member_bytes',
                                  evidence=evidence, classification=classification, known=known))
    if old['comment'] != new['comment']:
        items.append(_review_item(inputs, kind='package_metadata', part=None, field='zip_comment',
                                  evidence={'before_hex': old['comment'].hex(), 'after_hex': new['comment'].hex()},
                                  classification='package_context_review'))
    if old['archive_metadata'] != new['archive_metadata']:
        items.append(_review_item(inputs, kind='package_metadata', part=None, field='zip_member_metadata',
                                  evidence={'before': old['archive_metadata'], 'after': new['archive_metadata']},
                                  classification='zip_container_review'))
    if old['sha256'] != new['sha256'] and not items:
        # Same uncompressed bytes/member metadata can still have a different
        # DEFLATE representation or raw bytes outside the indexed members.
        items.append(_review_item(inputs, kind='package_metadata', part=None, field='raw_package_representation',
                                  evidence={'before_sha256': old['sha256'], 'after_sha256': new['sha256']},
                                  classification='zip_container_review'))
    for side, package in (('before', old), ('after', new)):
        if _file_hash(package['path']) != package['sha256']:
            raise ValueError('PPTX changed during save inspection: ' + side)
    report['status'] = 'refused' if refusals else 'review_required' if items else 'unchanged'
    return _seal(report)


def validate_acceptance(report, selected_tokens, *, recheck=True):
    """Validate all explicit choices and, by default, re-read their exact inputs.

    ``recheck=False`` only validates an in-memory report's integrity/choices; it
    is not sufficient for publishing an accepted baseline bundle.
    """
    refusals = []
    if (not isinstance(report, dict) or report.get('schema_version') != SCHEMA_VERSION
            or report.get('kind') != 'pptx_save_inspection'):
        return {'status': 'refused', 'accepted': False, 'refusals': [{'reason': 'unsupported_save_report'}],
                'accepted_tokens': [], 'pending_tokens': []}
    unsigned = deepcopy(report)
    digest = unsigned.pop('report_sha256', None)
    if not isinstance(digest, str) or _digest(unsigned) != digest:
        _refuse(refusals, 'report_integrity_mismatch')
    if report.get('manifest') != runtime_manifest():
        _refuse(refusals, 'stale_classifier_or_runtime')
    selected = list(selected_tokens)
    if any(not isinstance(token, str) for token in selected) or len(set(selected)) != len(selected):
        _refuse(refusals, 'invalid_or_duplicate_acceptance_tokens')
        selected = [token for token in selected if isinstance(token, str)]
    available = {item['token'] for item in report.get('review_items', [])}
    for token in sorted(set(selected) - available):
        _refuse(refusals, 'unknown_acceptance_token', token=token)
    refusals.extend(deepcopy(report.get('refusals', [])))
    if recheck and not refusals:
        try:
            current = inspect_save(report['inputs']['before']['path'], report['inputs']['after']['path'],
                report['expected_scene_sha256'], report['scene_ids'],
                expected_before_sha256=report['inputs']['before']['sha256'],
                expected_after_sha256=report['inputs']['after']['sha256'])
            if current['report_sha256'] != digest:
                _refuse(refusals, 'stale_or_forged_save_evidence')
        except (ValueError, OSError, BadZipFile) as error:
            _refuse(refusals, 'stale_or_unreadable_save_input', details=str(error))
    pending = sorted(available - set(selected))
    return {'status': 'refused' if refusals else 'review_required' if pending else 'accepted',
            'accepted': not refusals and not pending,
            'report_sha256': digest, 'accepted_tokens': sorted(set(selected) & available),
            'pending_tokens': pending, 'refusals': refusals, 'inputs_rechecked': recheck and not refusals}


def migration_dry_run(recorded, current=None):
    """Compare version/hash manifests without rewriting bundles or accepting them."""
    current = runtime_manifest() if current is None else deepcopy(current)
    changes, refusals = [], []
    keys = {'schema_version', 'policy', 'classifier_version', 'runtime_versions', 'runtime_hashes'}
    bundle_keys = {'schema_version', 'policy', 'classifier', 'runtime_sha256'}
    normalized = []
    for label, manifest in (('recorded', recorded), ('current', current)):
        if not isinstance(manifest, dict) or (set(manifest) - {'dependencies'}) not in (keys, bundle_keys):
            _refuse(refusals, 'invalid_version_manifest', side=label)
            continue
        if type(manifest['schema_version']) is not int or manifest['schema_version'] != SCHEMA_VERSION:
            _refuse(refusals, 'unsupported_schema', side=label, value=manifest['schema_version'])
        hashes = manifest.get('runtime_hashes', manifest.get('runtime_sha256'))
        classifier = manifest.get('classifier_version', manifest.get('classifier'))
        if (not isinstance(manifest['policy'], str) or not manifest['policy'].strip()
                or not isinstance(classifier, str) or not classifier.strip()):
            _refuse(refusals, 'invalid_policy_or_classifier', side=label)
        dependencies = manifest.get('dependencies')
        if dependencies is not None and (not isinstance(dependencies, dict)
                                         or any(not isinstance(key, str) or not key for key in dependencies)):
            _refuse(refusals, 'invalid_dependency_versions', side=label)
        if (not isinstance(hashes, dict) or not hashes
                or any(not isinstance(name, str) or not isinstance(value, str) or not SHA.fullmatch(value)
                       for name, value in hashes.items())):
            _refuse(refusals, 'invalid_runtime_hashes', side=label)
        normalized.append({'policy': manifest['policy'],
                           'classifier_version': classifier, 'dependencies': dependencies,
                           'runtime_versions': manifest.get('runtime_versions'), 'runtime_hashes': hashes})
    if not refusals:
        previous, target = normalized
        for key in ('policy', 'classifier_version', 'runtime_versions', 'dependencies'):
            if previous[key] != target[key]:
                changes.append({'field': key, 'before': deepcopy(previous[key]), 'after': deepcopy(target[key]),
                                'decision': 'explicit_accept_needed'})
        for name in sorted(set(previous['runtime_hashes']) | set(target['runtime_hashes'])):
            a, b = previous['runtime_hashes'].get(name), target['runtime_hashes'].get(name)
            if a != b:
                if b is None:
                    _refuse(refusals, 'missing_runtime_file', file=name)
                changes.append({'field': 'runtime_hashes', 'file': name, 'before': a, 'after': b,
                                'decision': 'refuse' if b is None else 'explicit_accept_needed'})
    return _seal({'schema_version': SCHEMA_VERSION, 'kind': 'scene_version_migration_dry_run',
                  'recorded': deepcopy(recorded), 'current': current, 'changes': changes,
                  'changed_files': [row['file'] for row in changes if row['field'] == 'runtime_hashes'],
                  'refusals': refusals, 'status': 'refused' if refusals else 'explicit_accept_needed' if changes else 'compatible',
                  'writes_performed': False})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    inspect = commands.add_parser('inspect-save')
    inspect.add_argument('--before', required=True)
    inspect.add_argument('--after', required=True)
    inspect.add_argument('--scene-sha256', required=True)
    inspect.add_argument('--scene-id', action='append', required=True)
    inspect.add_argument('--report', required=True)
    accept = commands.add_parser('validate-acceptance')
    accept.add_argument('--report', required=True)
    accept.add_argument('--token', action='append', default=[])
    accept.add_argument('--result', required=True)
    migrate = commands.add_parser('migration-dry-run')
    migrate.add_argument('--recorded', required=True)
    migrate.add_argument('--result', required=True)
    args = parser.parse_args(argv)
    if args.command == 'inspect-save':
        report = inspect_save(args.before, args.after, args.scene_sha256, args.scene_id)
        guards = [(item['path'], item['sha256']) for item in report['inputs'].values()]
        write_report(args.report, report, input_hashes=guards)
    else:
        source = Path(args.report if args.command == 'validate-acceptance' else args.recorded)
        digest = _file_hash(source)
        value = json.loads(source.read_text(encoding='utf-8'), object_pairs_hook=_unique_pairs)
        report = (validate_acceptance(value, args.token) if args.command == 'validate-acceptance'
                  else migration_dry_run(value))
        write_report(args.result, report, input_hashes=[(source, digest)])
    print(_json(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
