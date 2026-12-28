# SPDX-License-Identifier: MIT
"""Bounded scene/version and native PPTX edit analysis; never merges or writes PPTX.

Identity is (source scene SHA-256, scene_id), not a shape name, native numeric
ID, or drawing order. The original PPTX must be the retained, unedited baseline.
"""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile

from edit_native import N, FILL_TAGS, META_URI, _identity, _load, _local, _shapes, read_inventory
from scene_compiler import CompiledScene, scene_connection_site
from scene_registry import GENERATED_NATIVE_GROUP_KINDS, NATIVE_COMPONENT_MODULES, compiler_for_scene
from scene_layout import resolve_layout
from scene_diff_mesh import MESH_SCENE_COMPARISON


LIMITS = [
    'Analysis only: no PPTX replacement, merge, or source parameter recovery.',
    'Baseline PPTX must be the retained unedited source; metadata is provenance, not authentication.',
    'Bounds are parent-local EMU; rotation, group transforms and local path/3D edits are not inverted.',
    'Explicit XML properties are compared; theme/inherited appearance and PowerPoint rendering are not evaluated.',
    'Current SceneCompiler regenerates the complete scene; affected_objects is only a proposed replacement scope.',
    'Package changes outside identified slide shapes are listed but not semantically reconciled.',
]
_SHA = re.compile(r'[0-9a-f]{64}')


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key: ' + key)
        result[key] = value
    return result


def _file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _references(value, parameters):
    """Only call for already validated numeric slots, never text/metadata/colors."""
    if isinstance(value, dict):
        return set().union(*(_references(v, parameters) for v in value.values())) if value else set()
    if isinstance(value, (list, tuple)):
        return set().union(*(_references(v, parameters) for v in value)) if value else set()
    if not isinstance(value, str):
        return set()
    tree = ast.parse(value.removeprefix('='), mode='eval')
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    pending = list(names)
    while pending:
        for name in parameters.dependencies.get(pending.pop(), ()):
            if name not in names:
                names.add(name)
                pending.append(name)
    return names


def _numeric_geometry(value):
    # Built-in geometry enums and literal text/path data are not expressions.
    if isinstance(value, dict):
        # _prepare_text validates run size and alpha as numeric; a typeface,
        # hex paint or literal words (even valid parameter names) are not.
        if isinstance(value.get('runs'), list):
            value = dict(value, runs=[{k: run[k] for k in ('size', 'alpha') if k in run}
                                      for run in value['runs']])
        return {k: ([row[1:] for row in v] if k == 'commands' else _numeric_geometry(v))
                for k, v in value.items()
                if k not in ('text', 'd', 'op', 'cap', 'join', 'end_marker')}
    if isinstance(value, list):
        return [_numeric_geometry(v) for v in value]
    return value


def _style_numbers(style):
    result = {k: v for k, v in style.items() if k in ('line_width', 'font_size', 'miter_limit') and v is not None}
    for key in ('fill', 'stroke'):
        fill = style.get(key)
        if isinstance(fill, list):
            result[key] = fill[1:]
        elif isinstance(fill, dict):
            result[key] = {'stops': [[s[0], s[2]] for s in fill['stops']],
                           'angle': fill.get('angle', 0), 'focus': fill.get('focus', []),
                           'page_fields': [fill[k] for k in ('page_linear','page_affine_rgb','page_affine_alpha') if k in fill]}
    return result


def _component_parameters(value, parameters):
    """Conservative references without treating labels, colors or enums as expressions."""
    if isinstance(value, dict):
        children = value.values()
    elif isinstance(value, (tuple, list)):
        children = value
    elif isinstance(value, str):
        names = set(re.findall(r'[A-Za-z][A-Za-z0-9_]*', value)) & parameters.values.keys()
        pending = list(names)
        while pending:
            for dependency in parameters.dependencies.get(pending.pop(), ()):
                if dependency not in names:
                    names.add(dependency)
                    pending.append(dependency)
        return names
    else:
        return set()
    names = set()
    for child in children:
        names.update(_component_parameters(child, parameters))
    return names


def _scene_snapshot(value, compiler=None):
    if isinstance(value, CompiledScene):
        value = value.record()
    if not isinstance(value, dict):
        raise ValueError('expected Scene IR or CompiledScene record')
    record = value if 'source_scene' in value else None
    source = record['source_scene'] if record is not None else value
    if not isinstance(source, dict) or not isinstance(source.get('objects'), list):
        raise ValueError('scene must contain an objects array')
    compiler = compiler or compiler_for_scene(source)
    # A guarded update never invokes hybrid/external renderers as a side effect.
    # Unknown and third-party adapters have no bounded comparison contract.
    basic = {'group', 'rect', 'ellipse', 'text', 'path', 'svg_path', 'region', 'mesh_scene'}
    seen = 0
    pending = list(source['objects'])
    while pending:
        seen += 1
        if seen + len(pending) - 1 > compiler.max_nodes:
            raise ValueError('scene node budget exceeded')
        raw = pending.pop()
        if not isinstance(raw, dict):
            raise ValueError('scene object must be a mapping')
        kind = raw.get('type')
        if not isinstance(kind, str):
            raise ValueError('scene object type must be a string')
        if kind not in basic:
            if kind not in NATIVE_COMPONENT_MODULES or getattr(
                    compiler.registry.get(kind).prepare, '__module__', None) != NATIVE_COMPONENT_MODULES[kind]:
                raise ValueError('diff requires a built-in geometry adapter for native comparison: ' + str(kind))
        children = raw.get('children', [])
        if not isinstance(children, list):
            raise ValueError('scene children must be an array')
        pending.extend(children)
    scene, parameters, page, prepared, digest = compiler.prepare(source)
    if record is not None and record.get('source_sha256') != digest:
        raise ValueError('record source_sha256 does not match source_scene')
    nodes, bounds, owners, raw_nodes = {}, {}, {}, {}
    edges = []

    def walk(raw, node, parent, root, index, inherited, inherited_refs):
        identity, kind = node.identity, node.kind
        component = kind in NATIVE_COMPONENT_MODULES
        style = {**inherited, **raw.get('style', {})}
        mesh_comparison = MESH_SCENE_COMPARISON if kind == 'mesh_scene' else None
        numeric_geometry = (mesh_comparison.numeric_slots(raw['geometry']) if mesh_comparison
                            else {} if component else _numeric_geometry(raw.get('geometry', {})))
        numeric = [raw.get('transform', {}), numeric_geometry,
                   {} if mesh_comparison else _style_numbers(style),
                   {k: v for k, v in raw.get('native3d', {}).items()
                       if k in ('depth', 'bevel_top', 'bevel_bottom', 'rotation', 'light_rotation')},
                   raw.get('layout', {}).get('offset', [])]
        # Inherited transforms matter, inherited overridden styles do not.
        transform_refs = inherited_refs | _references(raw.get('transform', {}), parameters)
        refs = transform_refs | _references(numeric, parameters)
        if component:
            refs |= _component_parameters(raw.get('geometry', {}), parameters)
        bounds[identity] = node.geometry.bounds
        owners[identity] = root
        raw_nodes[identity] = raw
        payload = node.geometry.payload
        comparison = mesh_comparison.snapshot(raw['geometry'], node, parameters, compiler) if mesh_comparison else None
        # The opt-in dash field must not perturb legacy component snapshots,
        # whose style uses the prepared mapping rather than a field allowlist.
        effective_style = {key: value for key, value in node.style.items()
                           if key != 'line_dash' or value is not None}
        if comparison is not None:
            payload, effective_style = comparison['geometry'], comparison['style']
        elif component:
            # Prepared native components have heterogeneous, opaque Python payloads.
            # Retain the source contract and conservatively treat any changed input
            # as requiring regeneration, not as a supported property mutation.
            payload = {'bounded_native_component': raw.get('geometry', {}),
                       'parameter_values': {name: parameters.values[name] for name in refs},
                       'registry_sans_family': scene.get('metadata', {}).get('registry_sans_family'),
                       **({'registry_han_family':scene['metadata']['registry_han_family']}
                          if (scene.get('metadata') or {}).get('registry_han_family') is not None else {}),
                       'shape_count': node.geometry.shape_count, 'path_commands': node.geometry.path_commands}
        elif kind == 'text':
            effective_style = {k: node.style[k] for k in ('font_size', 'text_color')}
        elif kind == 'group':
            effective_style = {}
        else:
            effective_style = {k: node.style[k] for k in
                               ('fill', 'stroke', 'line_width', 'line_cap', 'line_join', 'miter_limit')}
            if kind in ('path', 'svg_path') and node.style.get('line_dash') is not None:
                effective_style['line_dash'] = node.style['line_dash']
            if node.geometry.end_marker is not None:effective_style['end_marker']=node.geometry.end_marker
        nodes[identity] = {
            'type': kind, 'geometry': json.loads(_json(payload)),
            'bounds': list(node.geometry.bounds), 'style': json.loads(_json(effective_style)),
            'native3d': json.loads(_json(node.native)), 'metadata': node.metadata,
            'hierarchy': {'parent': parent, 'index': index,
                          'children': [c.identity for c in node.children]},
            'parameters': sorted(refs),
        }
        if comparison is not None:
            nodes[identity]['builtin_comparison'] = comparison['details']
        if parent is not None:
            edges.extend([{'object': identity, 'depends_on': parent, 'kind': 'parent'},
                          {'object': parent, 'depends_on': identity, 'kind': 'group_bounds'}])
        for i, (child, child_node) in enumerate(zip(raw.get('children', []), node.children)):
            walk(child, child_node, identity, root, i, style, transform_refs)

    for index, (raw, node) in enumerate(zip(scene['objects'], prepared)):
        walk(raw, node, None, node.identity, index, scene.get('style', {}), set())
    # prepare() returns final geometry; reuse layout validation to obtain its
    # dependency graph. Do not reapply its translations to the prepared nodes.
    bindings = {row['id']: row['layout'] for row in scene['objects'] if 'layout' in row}
    layout = resolve_layout(bounds, owners, bindings, parameters.numeric)
    for identity, dependencies in layout.dependencies.items():
        for dependency in dependencies:
            edges.append({'object': identity, 'depends_on': dependency, 'kind': 'layout'})
    scoped={}
    for connection in scene.get('connections', []):
        scope=connection.get('within_group')
        scoped.setdefault(scope,[]).append(connection)
        identity = connection['id']
        geometry = {k: connection.get(k, default) for k, default in
                    (('source', None), ('target', None), ('source_site', 3),
                     ('target_site', 1), ('kind', 'straight'))}
        endpoints = []
        for key in ('source', 'target'):
            target = nodes[geometry[key]]
            endpoints.append(list(scene_connection_site(target['type'],target['geometry'],geometry[key+'_site'])))
        geometry['endpoints_emu'] = endpoints
        nodes[identity] = {
            'type': 'connector', 'geometry': json.loads(_json(geometry)),
            'style': {'color': connection.get('color', '526976').lstrip('#').upper(),
                      'width_pt': parameters.numeric(connection.get('width_pt', 1.2)),
                      'tail': connection.get('tail', 'triangle'),
                      **({'head': connection['head']} if connection.get('head','none')!='none' else {})},
            'native3d': {}, 'metadata': connection.get('metadata', {}),
            'hierarchy': {'parent': scope, 'index': None, 'children': []},
            'parameters': sorted(_references(connection.get('width_pt', 1.2), parameters)),
        }
        raw_nodes[identity] = connection
        for key in ('source', 'target'):
            edges.append({'object': identity, 'depends_on': connection[key], 'kind': 'connection'})
        if scope is not None:
            edges.extend([{'object': identity, 'depends_on': scope, 'kind': 'parent'},
                          {'object': scope, 'depends_on': identity, 'kind': 'group_bounds'}])
    from scene_compiler import root_paint_order
    for scope, own in scoped.items():
        siblings=([n.identity for n in prepared] if scope is None else nodes[scope]['hierarchy']['children'])
        order=root_paint_order(siblings,own)
        if scope is not None:nodes[scope]['hierarchy']['children']=order
        for index,ident in enumerate(order):nodes[ident]['hierarchy']['index']=index
        for c in own:
            if 'paint_before' in c:nodes[c['id']]['hierarchy']['paint_before']=c['paint_before']
    if record is not None:
        mapping = record.get('objects')
        if not isinstance(mapping, dict) or set(mapping) != set(nodes):
            raise ValueError('record object map does not match source scene IDs')
    return {'source_sha256': digest, 'scene': scene, 'page': page, 'nodes': nodes,
            'raw': raw_nodes, 'parameters': parameters, 'edges': edges}


def _closure(seeds, edges):
    dependents = defaultdict(set)
    for edge in edges:
        dependents[edge['depends_on']].add(edge['object'])
    result, pending = set(seeds), list(seeds)
    while pending:
        for identity in dependents[pending.pop()] - result:
            result.add(identity)
            pending.append(identity)
    return result


def diff_scenes(base, revised, *, compiler=None):
    """Compare validated source IR or records without creating a Canvas/PPTX."""
    old, new = (_scene_snapshot(v, compiler) for v in (base, revised))
    changes, affected, declared = [], set(), set()
    parameter_changes = []
    for name in sorted(set(old['parameters'].definitions) | set(new['parameters'].definitions)):
        before = {k: v.get(name) for k, v in
                  (('definition', old['parameters'].definitions), ('value', old['parameters'].values))}
        after = {k: v.get(name) for k, v in
                 (('definition', new['parameters'].definitions), ('value', new['parameters'].values))}
        before['dependencies'] = sorted(old['parameters'].dependencies.get(name, ()))
        after['dependencies'] = sorted(new['parameters'].dependencies.get(name, ()))
        if before != after:
            parameter_changes.append({'parameter': name, 'before': before, 'after': after})
    changed_parameters = {row['parameter'] for row in parameter_changes}
    for identity in sorted(set(old['nodes']) | set(new['nodes'])):
        a, b = old['nodes'].get(identity), new['nodes'].get(identity)
        categories, actual = [], []
        if a is None or b is None:
            categories = actual = ['added' if a is None else 'removed']
        else:
            for key in ('type', 'geometry', 'bounds', 'style', 'native3d', 'metadata', 'hierarchy'):
                if a.get(key) != b.get(key):
                    actual.append(key)
            categories.extend(actual)
            # Comparison-only source/model/preparation evidence is distinct
            # from the emitted paths/styles above. In particular a hidden face
            # or inactive orthographic-camera setting must not imply output
            # replacement, but its change must remain visible to callers.
            old_comparison, new_comparison = a.get('builtin_comparison', {}), b.get('builtin_comparison', {})
            for key in sorted(set(old_comparison) | set(new_comparison)):
                if old_comparison.get(key) != new_comparison.get(key):
                    categories.append('builtin_' + key)
            if old_comparison.get('preparation_cost') != new_comparison.get('preparation_cost'):
                actual.append('preparation_cost')
                categories.append('preparation_cost')
            if a['parameters'] != b['parameters']:
                categories.append('parameter_dependencies')
            if changed_parameters & set(a['parameters'] + b['parameters']):
                categories.append('parameter_values_or_definitions')
            for key in ('geometry', 'transform', 'style', 'native3d', 'layout'):
                if old['raw'][identity].get(key) != new['raw'][identity].get(key) and key not in categories:
                    categories.append('source_' + key)
        if categories:
            declared.add(identity)
            changes.append({'scene_id': identity, 'categories': categories,
                            'effective_changes': actual,
                            'parameters_before': [] if a is None else a['parameters'],
                            'parameters_after': [] if b is None else b['parameters']})
        if actual:
            affected.add(identity)
    if old['page'] != new['page']:
        affected.update(old['nodes'])
        affected.update(new['nodes'])
    edges = old['edges'] + [e for e in new['edges'] if e not in old['edges']]
    # A future replacement of a group also replaces its descendants. This is
    # separate from the set whose evaluated geometry/properties actually differ.
    replacement = set(affected)
    for snapshot in (old, new):
        pending = list(replacement & set(snapshot['nodes']))
        while pending:
            for child in snapshot['nodes'][pending.pop()]['hierarchy']['children']:
                if child not in replacement:
                    replacement.add(child)
                    pending.append(child)
    return {'schema_version': 1, 'kind': 'scene_diff',
            'base_source_sha256': old['source_sha256'], 'revised_source_sha256': new['source_sha256'],
            'base_ids': sorted(old['nodes']), 'revised_ids': sorted(new['nodes']),
            'page_changed': old['page'] != new['page'], 'parameter_changes': parameter_changes,
            'changes': changes, 'declared_changed_ids': sorted(declared),
            'affected_ids': sorted(affected), 'replacement_ids': sorted(replacement),
            'dependency_candidates': sorted(_closure(declared | affected, edges)),
            'dependency_edges': edges, 'limits': LIMITS}


def _xml_value(node):
    """Prefix/attribute-order independent, with meaningful text kept verbatim."""
    if node is None:
        return None
    text = node.text if _local(node) == 't' or (node.text or '').strip() else None
    return [node.tag, sorted(node.attrib.items()), text,
            [_xml_value(child) for child in node if isinstance(child.tag, str)]]


def _xml_hash(nodes):
    return _digest([_xml_value(node) for node in nodes])


def _snapshot_shape(row, node):
    identity = deepcopy(_identity(node))
    for attribute in ('id', 'name', 'descr'):
        identity.attrib.pop(attribute, None)
    extensions = identity.find('a:extLst', N)
    if extensions is not None:
        for extension in list(extensions):
            if extension.get('uri') == META_URI:
                extensions.remove(extension)
        if not len(extensions):
            identity.remove(extensions)
    properties = node.find('p:grpSpPr' if row['group'] else 'p:spPr', N)
    transform = properties.find('a:xfrm', N) if properties is not None else node.find('p:xfrm', N)
    fills = [child for child in properties if _local(child) in FILL_TAGS] if properties is not None else []
    geometry = [child for child in properties if _local(child) in ('prstGeom', 'custGeom')] if properties is not None else []
    native = [child for child in properties if _local(child) in ('scene3d', 'sp3d')] if properties is not None else []
    residual = deepcopy(node)
    # Never conflate an identified child's edit with its group's own properties.
    for child in list(residual):
        if _local(child) in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
            residual.remove(child)
    for child in residual.xpath('./p:nvSpPr | ./p:nvGrpSpPr | ./p:nvCxnSpPr | ./p:nvPicPr | ./p:nvGraphicFramePr | ./p:txBody', namespaces=N):
        if _local(child) == 'txBody':
            residual.remove(child)
        else:
            for nonvisual_identity in child.findall('p:cNvPr', N):
                child.remove(nonvisual_identity)
            # Attachments are normalized to scene identities by the adapter.
            for attachment in child.xpath('.//a:stCxn | .//a:endCxn', namespaces=N):
                attachment.getparent().remove(attachment)
    residual_props = residual.find('p:grpSpPr' if row['group'] else 'p:spPr', N)
    if residual_props is not None:
        for child in list(residual_props):
            if _local(child) in FILL_TAGS | {'xfrm', 'prstGeom', 'custGeom', 'scene3d', 'sp3d'}:
                residual_props.remove(child)
    body = node.find('p:txBody', N)
    normalized_body = deepcopy(body)
    masked_body = deepcopy(body)
    plain_text_editable = False
    if body is not None:
        paragraphs = body.findall('a:p', N)
        plain_text_editable = (len(paragraphs) == 1 and len(paragraphs[0].findall('a:r', N)) == 1
                               and not paragraphs[0].findall('a:fld', N) and not paragraphs[0].findall('a:br', N))
        for paragraph in normalized_body.findall('a:p', N):
            if not paragraph.xpath('./a:r | ./a:fld | ./a:br | .//a:t', namespaces=N):
                for terminal in paragraph.findall('a:endParaRPr', N):
                    if not terminal.attrib and not len(terminal) and not (terminal.text or '').strip():
                        paragraph.remove(terminal)
        for text in masked_body.findall('.//a:t', N):
            text.text = '__SCENE_TEXT_CONTENT__'
    masked_transform = deepcopy(transform)
    if masked_transform is not None:
        for offset in masked_transform.findall('a:off', N):
            offset.attrib.pop('x', None)
            offset.attrib.pop('y', None)
    masked_fill = deepcopy(fills)
    for fill in masked_fill:
        for color in fill.findall('a:srgbClr', N):
            color.attrib.pop('val', None)
    return {'bounds_emu': row['bounds_emu'], 'text': row['text'],
            'plain_text_editable': plain_text_editable,
            'normalized_empty_text': _xml_hash([] if normalized_body is None else [normalized_body]),
            'text_without_content': _xml_hash([] if masked_body is None else [masked_body]),
            'transform_without_offset': _xml_hash([] if masked_transform is None else [masked_transform]),
            'fill_without_rgb': _xml_hash(masked_fill),
            'text_encoding': _xml_hash(node.findall('p:txBody', N)),
            'fill': row['fill'], 'fill_encoding': _xml_hash(fills),
            'transform': _xml_value(transform), 'geometry_encoding': _xml_hash(geometry),
            'native3d_encoding': _xml_hash(native), 'other_properties': _xml_hash([residual]),
            'identity_properties': _xml_hash([identity]),
            'name': row['name'], 'alt_text': row['alt_text'], 'type': row['type']}


def _ppt_snapshot(path, expected_hash):
    path = Path(path)
    if path.stat().st_size > 64_000_000:
        raise ValueError('PPTX exceeds 64 MB analysis budget')
    with ZipFile(path) as package:
        if sum(i.file_size for i in package.infolist()) > 256_000_000:
            raise ValueError('PPTX expanded members exceed 256 MB analysis budget')
    inventory = read_inventory(path)
    data, _, members, _, slides = _load(path)
    digest = hashlib.sha256(data).hexdigest()
    if inventory['source_sha256'] != digest or _file_hash(path) != digest:
        raise ValueError('PPTX changed during inventory')
    if expected_hash is not None and expected_hash != digest:
        raise ValueError('PPTX expected SHA-256 mismatch')
    rows, slide_contexts = [], {}
    shape_count = 0
    for index, part, root in slides:
        context = deepcopy(root)
        tree = context.find('p:cSld/p:spTree', N)
        if tree is not None:
            for child in list(tree):
                if _local(child) in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame'):
                    tree.remove(child)
            for identity in tree.findall('p:nvGrpSpPr/p:cNvPr', N):
                identity.attrib.pop('id', None)
                identity.attrib.pop('name', None)
        slide_contexts[part] = _xml_hash([context])
        local_rows = list(_shapes(root))
        shape_count += len(local_rows)
        if shape_count > 10000:
            raise ValueError('PPTX exceeds 10000 shape analysis budget')
        by_id = defaultdict(list)
        for row, node in local_rows:
            by_id[row['shape_id']].append(row)
        component_roots = {node for row, node in local_rows if row['group']
                           and row['metadata'].get('scene_type') in GENERATED_NATIVE_GROUP_KINDS
                           and isinstance(row['metadata'].get('scene_id'), str)
                           and re.fullmatch(r'[0-9a-f]{64}', str(row['metadata'].get('source_sha256')))}
        for row, node in local_rows:
            metadata = row['metadata']
            # The native generator emits these leaves as part of its one Scene IR
            # object. Do not synthesize identities from names or numeric shape IDs.
            # Hash every such subtree on its real wrapper instead. Malformed/foreign
            # provenance inside a component must still surface for review.
            # A source_sha256 alone often identifies the scientific input (e.g.
            # an XYZ atom or a CIF/POSCAR site), not a separate scene namespace.
            if (not {'scene_id', 'scene_type'}.intersection(metadata)
                    and any(p in component_roots for p in node.iterancestors())):
                continue
            parents = []
            for parent in row['parent_path']:
                candidates = by_id[parent['shape_id']]
                parent_meta = candidates[0]['metadata'] if len(candidates) == 1 else {}
                parents.append({'scene_id': parent_meta.get('scene_id'),
                                'source_sha256': parent_meta.get('source_sha256')})
            rows.append({'scene_id': metadata.get('scene_id'),
                         'source_sha256': metadata.get('source_sha256'),
                         'scene_type': metadata.get('scene_type'), 'parents': parents,
                         'locator': {'slide': index, 'part': part, 'shape_id': row['shape_id'], 'name': row['name']},
                         'snapshot': _snapshot_shape(row, node)})
            snapshot = rows[-1]['snapshot']
            if node in component_roots:
                snapshot['component_contents'] = _xml_hash([child for child in node
                    if _local(child) in ('sp', 'grpSp', 'cxnSp', 'pic', 'graphicFrame')])
            snapshot['z_index'] = node.getparent().index(node)
            snapshot['semantic_content'] = {k: v for k, v in metadata.items()
                                            if k not in ('scene_id', 'source_sha256', 'scene_type')}
            attachments = []
            for attachment in node.xpath('./p:nvCxnSpPr/p:cNvCxnSpPr/a:stCxn | ./p:nvCxnSpPr/p:cNvCxnSpPr/a:endCxn', namespaces=N):
                targets = by_id.get(int(attachment.get('id')), [])
                meta = targets[0]['metadata'] if len(targets) == 1 else {}
                attachments.append({'end': _local(attachment), 'site': attachment.get('idx'),
                                    'scene_id': meta.get('scene_id'), 'source_sha256': meta.get('source_sha256'),
                                    'unresolved_native_id': attachment.get('id') if not meta.get('scene_id') else None})
            snapshot['attachments'] = attachments
    return {'sha256': digest, 'rows': rows, 'slide_contexts': slide_contexts,
            'parts': {k: hashlib.sha256(v).hexdigest() for k, v in members.items()}}


def _identified(row):
    return (isinstance(row['scene_id'], str) and bool(row['scene_id'].strip())
            and isinstance(row['source_sha256'], str) and bool(_SHA.fullmatch(row['source_sha256'])))


def _property_changes(a, b):
    old, new = a['snapshot'], b['snapshot']
    fields = []
    if old.get('component_contents') != new.get('component_contents'):
        fields.append('native_component_contents')
    x, y = old['bounds_emu'], new['bounds_emu']
    if x is not None and y is not None:
        if x[:2] != y[:2]:
            fields.append('move')
        if x[2:] != y[2:]:
            fields.append('size')
    elif x != y:
        fields.append('bounds_encoding')
    if old['text'] != new['text']:
        fields.append('text')
    for key, label in (('text_encoding', 'text_encoding'), ('fill_encoding', 'explicit_fill'),
                       ('geometry_encoding', 'local_geometry_override'), ('native3d_encoding', 'native3d_override'),
                       ('transform', 'transform_encoding'), ('other_properties', 'unsupported_properties'),
                       ('name', 'name'), ('alt_text', 'alt_text'), ('type', 'shape_type')):
        if old[key] != new[key]:
            fields.append(label)
    for key in ('z_index', 'semantic_content', 'attachments'):
        if old[key] != new[key]:
            fields.append(key)
    if old['identity_properties'] != new['identity_properties']:
        fields.append('unsupported_identity_properties')
    if a['parents'] != b['parents'] or a['locator']['part'] != b['locator']['part']:
        fields.append('hierarchy_or_slide')
    if a['locator']['slide'] != b['locator']['slide']:
        fields.append('slide_order')
    if a['scene_type'] != b['scene_type']:
        fields.append('scene_type_metadata')
    return fields


def classify_property_changes(row):
    """Classify strict differences without suppressing any original field.

    Only the attribute-free terminal properties of an empty paragraph are a
    recognized neutral normalization. This exact addition was observed in the
    accepted PowerPoint 16.115.2 roundtrip, not inferred for arbitrary XML.
    """
    if len(row.get('before', ())) != 1 or len(row.get('after', ())) != 1:
        return [{'field': 'identity', 'class': 'refuse', 'reason': row['status']}]
    a, b = (row[key][0]['snapshot'] for key in ('before', 'after'))
    result = []
    for field in row['fields']:
        category, reason = 'override_or_refuse', 'Explicit difference retained; no generic normalization rule.'
        if field in ('move', 'text', 'explicit_fill'):
            category, reason = 'finite_property_candidate', 'Eligibility and three-way values must be checked by the update planner.'
        elif field == 'transform_encoding' and a['transform_without_offset'] == b['transform_without_offset']:
            category, reason = 'coupled_encoding', 'Only the explicit position offset changed.'
        elif field == 'text_encoding' and a['text_without_content'] == b['text_without_content']:
            category, reason = 'coupled_encoding', 'Only text node contents changed; run formatting is identical.'
        elif (field == 'text_encoding' and a['text'] == b['text'] and a['text'] in ('', None)
              and a['normalized_empty_text'] == b['normalized_empty_text']):
            category, reason = 'known_normalization', 'Only attribute-free a:endParaRPr on an empty paragraph changed; observed in PowerPoint 16.115.2 acceptance fixture.'
        elif field in ('name', 'alt_text', 'semantic_content'):
            category, reason = 'preserve_metadata', 'User-owned descriptive metadata is retained.'
        result.append({'field': field, 'class': category, 'reason': reason})
    return result


def compare_pptx(source, edited, *, expected_source_sha256=None, expected_edited_sha256=None,
                 expected_scene_sha256=None, scene_ids=None):
    """Detect edits to same-provenance shapes; ambiguity always stays unresolved."""
    old = _ppt_snapshot(source, expected_source_sha256)
    new = _ppt_snapshot(edited, expected_edited_sha256)
    namespaces = {r['source_sha256'] for r in old['rows'] if _identified(r)}
    if expected_scene_sha256 is None:
        if len(namespaces) != 1:
            raise ValueError('source PPTX needs one unambiguous scene hash or expected_scene_sha256')
        expected_scene_sha256 = next(iter(namespaces))
    if expected_scene_sha256 not in namespaces:
        raise ValueError('source PPTX does not contain the expected scene provenance')
    indexes = []
    for snapshot in (old, new):
        index = defaultdict(list)
        for row in snapshot['rows']:
            if _identified(row) and row['source_sha256'] == expected_scene_sha256:
                index[row['scene_id']].append(row)
        indexes.append(index)
    ids = set(indexes[0]) | set(indexes[1]) | set(scene_ids or ())
    objects = []
    for identity in sorted(ids):
        before, after = (index.get(identity, []) for index in indexes)
        fields, status = [], 'unchanged'
        if len(before) > 1 or len(after) > 1:
            status = 'ambiguous'
        elif not before:
            status = 'missing_baseline_identity' if identity in (scene_ids or ()) else 'added'
        elif not after:
            foreign = [r for r in new['rows'] if r['scene_id'] == identity]
            status = 'provenance_mismatch' if foreign else 'missing'
        else:
            fields = _property_changes(before[0], after[0])
            if fields:
                status = 'changed'
        objects.append({'scene_id': identity, 'status': status, 'fields': fields,
                        'before': before, 'after': after,
                        'inverse_geometry': 'unsupported' if any(f in fields for f in
                            ('local_geometry_override', 'native3d_override', 'transform_encoding', 'hierarchy_or_slide'))
                            else 'not_attempted'})
    by_id = {row['scene_id']: row for row in objects}
    # Parent-local bounds can stay identical when the entire assembly moves.
    for row in objects:
        if row['status'] not in ('unchanged', 'changed'):
            continue
        ancestors = row['before'][0]['parents'] + row['after'][0]['parents']
        changed, unresolved = [], []
        for parent in ancestors:
            found = by_id.get(parent['scene_id']) if parent['source_sha256'] == expected_scene_sha256 else None
            if found is None or found['status'] not in ('unchanged', 'changed'):
                unresolved.append(parent['scene_id'])
            elif any(f in found['fields'] for f in ('move', 'size', 'transform_encoding', 'hierarchy_or_slide', 'ancestor_transform')):
                changed.append(parent['scene_id'])
        if changed:
            row['fields'].append('ancestor_transform')
            row['status'] = 'changed'
            row['inverse_geometry'] = 'unsupported'
        if unresolved:
            row['fields'].append('ancestor_identity_unresolved')
            row['status'] = 'unresolved_hierarchy'
            row['inverse_geometry'] = 'unsupported'
    for row in objects:
        row['field_classification'] = classify_property_changes(row)
    changed_parts = sorted(k for k in set(old['parts']) | set(new['parts']) if old['parts'].get(k) != new['parts'].get(k))
    for path, digest in ((source, old['sha256']), (edited, new['sha256'])):
        if _file_hash(path) != digest:
            raise ValueError('PPTX changed during comparison')
    return {'schema_version': 1, 'kind': 'pptx_manual_edits', 'source_sha256': old['sha256'],
            'edited_sha256': new['sha256'], 'scene_source_sha256': expected_scene_sha256,
            'objects': objects, 'manual_change_ids': [r['scene_id'] for r in objects if r['status'] != 'unchanged'],
            'unidentified_source_shapes': [r['locator'] for r in old['rows'] if not _identified(r)],
            'unidentified_edited_shapes': [r['locator'] for r in new['rows'] if not _identified(r)],
            'foreign_source_shapes': [r['locator'] for r in old['rows'] if _identified(r) and r['source_sha256'] != expected_scene_sha256],
            'foreign_edited_shapes': [r['locator'] for r in new['rows'] if _identified(r) and r['source_sha256'] != expected_scene_sha256],
            'changed_package_parts': changed_parts,
            'unanalyzed_slide_contexts': sorted(k for k in set(old['slide_contexts']) | set(new['slide_contexts'])
                                               if old['slide_contexts'].get(k) != new['slide_contexts'].get(k)),
            'unanalyzed_changed_parts': [k for k in changed_parts if k not in
                {r['locator']['part'] for r in old['rows'] + new['rows']}],
            'limits': LIMITS}


def analyze_regeneration(base, revised, source, edited, *, scope='full_scene', accepted_bundle=None, **hashes):
    """Report which manual edits a full or proposed bounded replacement would lose."""
    if scope not in ('full_scene', 'affected_objects'):
        raise ValueError('scope must be full_scene or affected_objects')
    scene = diff_scenes(base, revised)
    namespace = scene['base_source_sha256']
    accepted = None
    if accepted_bundle is not None:
        from scene_baseline import load_bundle
        accepted = load_bundle(accepted_bundle)
        if (accepted.manifest['source_scene_sha256'] != namespace or
                accepted.pptx_sha256 != _file_hash(source)):
            raise ValueError('accepted bundle must match the scene and retained source PPTX')
        # Source writeback can change the scene hash without rewriting the
        # original native identity namespace. Only a verified bundle binds both.
        namespace = accepted.manifest['identity_namespace']
    manual = compare_pptx(source, edited, expected_scene_sha256=namespace,
                          scene_ids=scene['base_ids'], **hashes)
    replacement = set(scene['base_ids'] + scene['revised_ids']) if scope == 'full_scene' else set(scene['replacement_ids'])
    risks, outside = [], []
    unresolved = []
    baseline_extra = sorted(r['scene_id'] for r in manual['objects']
                            if r['before'] and r['scene_id'] not in scene['base_ids'])
    for row in manual['objects']:
        if row['status'] == 'unchanged':
            continue
        if row['status'] in ('ambiguous', 'provenance_mismatch', 'missing_baseline_identity', 'unresolved_hierarchy'):
            unresolved.append(row['scene_id'])
        parent_replaced = any(parent['scene_id'] in replacement and parent['source_sha256'] == scene['base_source_sha256']
                              for shape in row['before'] + row['after'] for parent in shape['parents'])
        (risks if row['scene_id'] in replacement or parent_replaced or
         (scope == 'full_scene' and row['status'] == 'added') else outside).append(
            {'scene_id': row['scene_id'], 'status': row['status'], 'fields': row['fields']})
    # Unknown baseline shapes may disappear entirely from the edited copy.
    # Both sides require review because these shapes have no matched identity
    # whose missing/changed status could otherwise expose the deletion.
    unidentified_risk = any(manual[key] for key in (
        'unidentified_source_shapes', 'unidentified_edited_shapes',
        'foreign_source_shapes', 'foreign_edited_shapes'))
    report = {'schema_version': 1, 'kind': 'regeneration_analysis', 'scope': scope,
            'scene_diff': scene, 'manual_edits': manual, 'replacement_ids': sorted(replacement),
            'overwrite_risks': risks, 'manual_changes_outside_scope': outside,
            'baseline_identity_mismatch_ids': baseline_extra,
            'unresolved_identity_ids': unresolved, 'unidentified_shapes_require_review': unidentified_risk,
            'has_conflicts': bool(risks or unresolved or unidentified_risk or baseline_extra or
                                  manual['unanalyzed_changed_parts'] or manual['unanalyzed_slide_contexts']),
            'limits': LIMITS}
    if accepted is not None:
        # A reviewed override may be unchanged between the retained and latest
        # decks. It must not vanish from the full regeneration loss warning.
        override_ids = sorted(set(accepted.manifest['overrides']) & replacement)
        package_context = accepted.manifest['package_context_overrides']
        report['accepted_baseline'] = {'bundle_sha256': accepted.sha256,
            'revision': accepted.manifest['revision'], 'identity_namespace': namespace,
            'replacement_override_ids': override_ids, 'package_context_overrides': package_context}
        report['has_conflicts'] |= bool(override_ids or (scope == 'full_scene' and package_context))
    return report


def write_report(path, report, *, input_hashes=()):
    """Publish a new JSON report atomically; never replace an existing path."""
    path = Path(path)
    if path.exists() or path.is_symlink():
        raise FileExistsError('report path exists')
    encoded = (_json(report) + '\n').encode()
    descriptor, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        for source, expected in input_hashes:
            if _file_hash(source) != expected:
                raise ValueError('input changed before report publication: ' + str(source))
        os.link(temporary, path)
    finally:
        os.unlink(temporary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('scene', 'pptx', 'analyze'):
        child = sub.add_parser(command)
        if command in ('scene', 'analyze'):
            child.add_argument('--base-scene', required=True, type=Path)
            child.add_argument('--revised-scene', required=True, type=Path)
        if command in ('pptx', 'analyze'):
            child.add_argument('--source-pptx', required=True, type=Path)
            child.add_argument('--edited-pptx', required=True, type=Path)
            child.add_argument('--expected-source-sha256')
            child.add_argument('--expected-edited-sha256')
        if command == 'pptx':
            child.add_argument('--expected-scene-sha256')
        if command == 'analyze':
            child.add_argument('--scope', choices=('full_scene', 'affected_objects'), default='full_scene')
        child.add_argument('--report', required=True, type=Path)
    args = parser.parse_args(argv)
    paths = [value for key, value in vars(args).items() if key in
             ('base_scene', 'revised_scene', 'source_pptx', 'edited_pptx')]
    inputs = [(p, _file_hash(p)) for p in paths]
    if any(args.report.resolve() == p.resolve() for p in paths):
        raise ValueError('report must not be an input path')
    if args.report.exists() or args.report.is_symlink():
        raise FileExistsError('report path exists')
    scenes = []
    if args.command in ('scene', 'analyze'):
        for path in (args.base_scene, args.revised_scene):
            if path.stat().st_size > 8_000_000:
                raise ValueError('scene/record file exceeds 8 MB budget')
            scenes.append(json.loads(path.read_text(), object_pairs_hook=_unique_pairs))
    hashes = {k: getattr(args, k) for k in ('expected_source_sha256', 'expected_edited_sha256')
              if hasattr(args, k)}
    if args.command == 'scene':
        report = diff_scenes(*scenes)
    elif args.command == 'pptx':
        report = compare_pptx(args.source_pptx, args.edited_pptx,
                              expected_scene_sha256=args.expected_scene_sha256, **hashes)
    else:
        report = analyze_regeneration(*scenes, args.source_pptx, args.edited_pptx, scope=args.scope, **hashes)
    report['input_files'] = [{'path': str(p.resolve()), 'sha256': digest} for p, digest in inputs]
    write_report(args.report, report, input_hashes=inputs)
    print(str(args.report))
    return report


if __name__ == '__main__':
    main()
