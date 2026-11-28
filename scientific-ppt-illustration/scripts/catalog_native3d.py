# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Read-only OOXML 3D census; emit metadata, signatures and representative pages.

This catalogs structural mechanisms, not PowerPoint appearance. It never copies
custom-path coordinates or images into the reports, and never rewrites the deck.
"""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import posixpath
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from lxml import etree as E

NS = {'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
P = '{' + NS['p'] + '}'
A = '{' + NS['a'] + '}'
REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'
OBJECTS = {'sp', 'pic', 'grpSp', 'cxnSp', 'graphicFrame', 'contentPart'}
FILL = {'noFill', 'solidFill', 'gradFill', 'blipFill', 'pattFill', 'grpFill'}
DEFAULTS_3D = {'z': '0', 'extrusionH': '0', 'contourW': '0',
               'prstMaterial': 'warmMatte'}
DEFAULTS_BEVEL = {'w': '76200', 'h': '76200', 'prst': 'circle'}


def local(node):
    return E.QName(node).localname


def compact(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def signature(value):
    return sha256(compact(value).encode()).hexdigest()


def tree(node):
    """Small property trees only; never serialize geometry/path XML here."""
    if node is None:
        return None
    return {'tag': local(node), 'attrs': dict(node.attrib),
            'children': [tree(child) for child in node]}


def relationship_source(name):
    if name == '_rels/.rels':
        return ''
    directory, filename = name.rsplit('/_rels/', 1)
    return directory + '/' + filename[:-5]


def relationship_target(source, target):
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc:
        return None
    path = unquote(parsed.path)
    return posixpath.normpath(path.lstrip('/') if path.startswith('/') else
                             posixpath.join(posixpath.dirname(source), path))


def relationship_map(xml):
    result = defaultdict(dict)
    for name, root in xml.items():
        if not name.endswith('.rels'):
            continue
        source = relationship_source(name)
        for relation in root:
            result[source][relation.get('Id')] = {
                'type': relation.get('Type', '').rsplit('/', 1)[-1],
                'mode': relation.get('TargetMode', 'Internal'),
                'target': relation.get('Target'),
                'part': None if relation.get('TargetMode') == 'External' else
                        relationship_target(source, relation.get('Target', ''))}
    return dict(result)


def identity(node):
    props = next((child for child in node if local(child).startswith('nv')), None)
    nonvisual = props.find(P + 'cNvPr') if props is not None else None
    return {'kind': local(node), 'id': nonvisual.get('id') if nonvisual is not None else None,
            'name': nonvisual.get('name') if nonvisual is not None else None}


def properties(node):
    return node.find(P + ('grpSpPr' if local(node) == 'grpSp' else 'spPr'))


def transform(node):
    pr = properties(node)
    return tree(pr.find(A + 'xfrm')) if pr is not None else None


def geometry(node):
    if local(node) == 'grpSp':
        return {'class': 'group', 'descendant_geometry_counts': dict(Counter(
            local(child) for child in node.iter() if local(child) in {'prstGeom', 'custGeom'}))}
    pr = properties(node)
    if pr is None:
        return {'class': 'group' if local(node) == 'grpSp' else 'none'}
    preset = pr.find(A + 'prstGeom')
    custom = pr.find(A + 'custGeom')
    if preset is not None:
        return {'class': 'preset', 'preset': preset.get('prst'),
                'adjustments': [dict(gd.attrib) for gd in preset.findall('a:avLst/a:gd', NS)]}
    if custom is None:
        return {'class': 'none'}
    paths = custom.findall('a:pathLst/a:path', NS)
    commands = Counter(local(command) for path in paths for command in path)
    moves = commands['moveTo']
    return {'class': 'custom-compound' if moves > 1 else 'custom-single',
            'path_count': len(paths), 'subpath_count': moves,
            'path_attributes': [dict(path.attrib) for path in paths],
            'commands': dict(commands),
            'connection_site_count': len(custom.findall('a:cxnLst/a:cxn', NS)),
            'guide_count': len(custom.findall('a:gdLst/a:gd', NS)),
            'geometry_sha256': sha256(E.tostring(custom, method='c14n')).hexdigest(),
            'note': 'Multiple subpaths are a hole candidate, not proof of a rendered hole.'}


def dependency(root, part, relationships):
    counts = Counter(local(node) for node in root.iter()
                     if local(node) in {'pic', 'blipFill', 'blip', 'graphicFrame', 'contentPart', 'oleObj'})
    refs = []
    for blip in root.iter(A + 'blip'):
        for attr in ('embed', 'link'):
            rid = blip.get('{' + NS['r'] + '}' + attr)
            if rid:
                refs.append({'id': rid, 'attribute': attr,
                             'relation': relationships.get(part, {}).get(rid)})
    return {'counts': dict(counts), 'image_or_foreign': bool(counts), 'references': refs}


def page_context(part, xml, relationships):
    """Track slide/layout/master/theme resources without attributing them to a child."""
    seen, pending, details, missing = set(), [part], [], []
    while pending:
        name = pending.pop(0)
        if name in seen:
            continue
        seen.add(name)
        root = xml.get(name)
        if root is None:
            missing.append(name)
            continue
        dep = dependency(root, name, relationships)
        image_rels = [r for r in relationships.get(name, {}).values() if r['type'] == 'image']
        details.append({'part': name, 'dependency': dep, 'image_relationships': image_rels})
        pending.extend(r['part'] for r in relationships.get(name, {}).values()
                       if r['type'] in {'slideLayout', 'slideMaster', 'theme'} and r['part'])
    return {'parts': details, 'missing_parts': missing, 'scan_complete': not missing,
            'image_or_foreign': any(d['dependency']['image_or_foreign']
             or d['image_relationships'] for d in details)}


def bevel(node):
    if node is None:
        return {'present': False, 'effective': None, 'explicit': None}
    return {'present': True, 'explicit': dict(node.attrib),
            'effective': {**DEFAULTS_BEVEL, **dict(node.attrib)}}


def spatial(node):
    if node is None:
        return None
    attrs = dict(node.attrib)
    return {'explicit': attrs, 'effective': {**DEFAULTS_3D, **attrs},
            'top': bevel(node.find(A + 'bevelT')), 'bottom': bevel(node.find(A + 'bevelB')),
            'tree': tree(node)}


def scene(node):
    if node is None:
        return None
    camera, light = node.find(A + 'camera'), node.find(A + 'lightRig')
    return {'tree': tree(node),
            'camera': dict(camera.attrib) if camera is not None else None,
            'camera_effective': {'fov': '0', 'zoom': '100000', **dict(camera.attrib)}
                if camera is not None else None,
            'camera_rotation': tree(camera.find(A + 'rot')) if camera is not None else None,
            'light': dict(light.attrib) if light is not None else None,
            'light_rotation': tree(light.find(A + 'rot')) if light is not None else None,
            'backdrop': tree(node.find(A + 'backdrop'))}


def fill_and_line(node):
    pr = properties(node)
    if pr is None:
        return {'fill': None, 'line': None, 'style': None}
    fill = next((child for child in pr if local(child) in FILL), None)
    return {'fill': tree(fill), 'line': tree(pr.find(A + 'ln')),
            'style': tree(node.find(P + 'style'))}


def number(value, default=0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def ratio_band(value):
    """Coarse scale-invariant bands keep tiny numeric edits from creating a mechanism."""
    if value == 0:
        return 'zero'
    if value < 0:
        return 'negative:' + ratio_band(-value)
    for edge, label in ((.01, '<1%'), (.05, '1-5%'), (.15, '5-15%'),
                        (.35, '15-35%'), (.75, '35-75%'), (1.5, '75-150%')):
        if value < edge:
            return label
    return '>=150%'


def short_side(node):
    pr = properties(node)
    extent = pr.find('a:xfrm/a:ext', NS) if pr is not None else None
    if extent is None:
        return None
    values = [abs(number(extent.get(k))) for k in ('cx', 'cy')]
    positive = [v for v in values if v > 0]
    return min(positive) if positive else None


def normalized_tree(node):
    """Keep property roles/alpha/gradient stops, discard concrete colour values."""
    if node is None:
        return None
    colour_types = {'srgbClr', 'schemeClr', 'scrgbClr', 'hslClr', 'sysClr', 'prstClr'}
    attrs = dict(node['attrs'])
    if node['tag'] in colour_types:
        attrs = {}
    return {'tag': node['tag'], 'attrs': attrs,
            'children': [normalized_tree(c) for c in node['children']]}


def scene_key(value):
    if value is None:
        return None
    def rotation(prop):
        if prop is None:
            return None
        return {key: round((number(val) / 60000) % 360, 4)
                for key, val in prop['attrs'].items()}
    camera = dict(value['camera_effective'] or {})
    if 'fov' in camera:
        camera['fov'] = round(number(camera['fov']) / 60000, 4)
    if 'zoom' in camera:
        camera['zoom'] = round(number(camera['zoom']) / 1000, 4)
    return {'camera': camera, 'camera_rotation_degrees': rotation(value['camera_rotation']),
            'light': value['light'], 'light_rotation_degrees': rotation(value['light_rotation']),
            'backdrop': value['backdrop']}


def normalized_effect(row, short):
    sp = row['spatial']
    effective = sp['effective'] if sp else DEFAULTS_3D
    # An absent bevel is distinct from a present node with default 6pt values.
    def bk(which):
        val = sp[which] if sp else {'present': False}
        if not val['present']:
            return None
        eff = val['effective']
        return {'type': eff['prst'], 'width': ratio_band(number(eff['w']) / short) if short else 'unknown',
                'height': ratio_band(number(eff['h']) / short) if short else 'unknown'}
    geom = row['geometry']
    commands = geom.get('commands', {})
    closes, moves = commands.get('close', 0), commands.get('moveTo', 0)
    line = row['paint']['line']
    return {'owner_kind': row['owner']['kind'], 'scope': row['scope'],
            'geometry': {'class': geom['class'], 'preset': geom.get('preset'),
                         'closure': 'preset' if geom['class'] == 'preset' else
                            'closed' if moves and closes >= moves else 'mixed' if closes else 'open',
                         'has_curves': any(geom.get('commands', {}).get(k) for k in
                                           ('cubicBezTo', 'quadBezTo', 'arcTo'))},
            'extrusion': ratio_band(number(effective['extrusionH']) / short) if short else
                         ('positive' if number(effective['extrusionH']) > 0 else 'zero'),
            'z_sign': 'negative' if number(effective['z']) < 0 else
                      'positive' if number(effective['z']) > 0 else 'zero',
            'bevel_top': bk('top'), 'bevel_bottom': bk('bottom'),
            'material': effective['prstMaterial'],
            'contour': number(effective['contourW']) > 0,
            'spatial_colours': [normalized_tree(c) for c in sp['tree']['children']
                                if c['tag'] in {'extrusionClr', 'contourClr'}] if sp else None,
            'scene_relation': row['scene_relation'], 'scene': scene_key(row['effective_scene_candidate']),
            'ancestor_scenes_nearest_first': [scene_key(a['scene'])
                for a in row['ancestor_groups_nearest_first'] if a['scene'] is not None],
            'fill': normalized_tree(row['paint']['fill']),
            'outline_width': ratio_band(number(line['attrs'].get('w')) / short) if line and short else None,
            '2d_rotation': bool(number((row['transform'] or {}).get('attrs', {}).get('rot'))),
            'flip_h': (row['transform'] or {}).get('attrs', {}).get('flipH', '0') in ('1', 'true'),
            'flip_v': (row['transform'] or {}).get('attrs', {}).get('flipV', '0') in ('1', 'true'),
            'route': row['native_route']}


def mechanism_tags(row):
    sp = row['spatial']
    eff = sp['effective'] if sp else DEFAULTS_3D
    top = sp['top']['effective'] if sp else None
    bottom = sp['bottom']['effective'] if sp else None
    has_bevel = bool(top or bottom)
    kind = row['owner']['kind']
    if row['scope'] not in {'spPr', 'grpSpPr'}:
        family = 'text-or-other-3d'
    elif kind == 'pic':
        family = 'picture-3d'
    elif kind == 'grpSp':
        family = 'group-scene'
    elif number(eff['extrusionH']) > 0:
        family = 'extrusion-with-bevel' if has_bevel else 'extrusion-only'
    elif has_bevel:
        family = 'bevel-without-extrusion'
    elif number(eff['z']) != 0:
        family = 'depth-position-without-extrusion'
    else:
        family = 'scene-or-surface-only'
    tags = [family, row['native_route'], row['geometry']['class'], row['scene_relation']]
    if row['geometry']['class'].startswith('custom'):
        tags.append('closed-path' if row['geometry'].get('commands', {}).get('close') else 'open-path')
    if top != bottom and has_bevel:
        tags.append('asymmetric-top-bottom')
    for name, val in (('top', top), ('bottom', bottom)):
        if val:
            tags.append(name + '-bevel:' + val['prst'])
            if number(val['w']) != number(val['h']):
                tags.append(name + '-unequal-width-height')
    if number(eff['contourW']) > 0:
        tags.append('contour-width')
    sc = row['effective_scene_candidate']
    if sc:
        camera = sc['camera'] or {}
        if camera.get('prst', '').startswith('perspective'):
            tags.append('perspective-camera')
        tags.extend('camera-' + k for k in camera if k != 'prst')
        if sc['camera_rotation'] is not None:
            tags.append('camera-rotation')
        if sc['light_rotation'] is not None:
            tags.append('light-rotation')
        if sc['backdrop'] is not None:
            tags.append('explicit-backdrop')
    return family, sorted(set(tags))


def enumerate_fields(value, prefix):
    if value is None:
        return
    yield prefix + '.present', True
    for key, val in value['attrs'].items():
        yield prefix + '@' + key, val
    for child in value['children']:
        yield from enumerate_fields(child, prefix + '/' + child['tag'])


def greedy_cover(page_features, universe=None):
    """Deterministic greedy set cover, followed by deletion of redundant pages.

    It is an inclusion-minimal heuristic cover, not a proven minimum-cardinality set.
    """
    universe = set().union(*page_features.values()) if universe is None else set(universe)
    remaining, chosen = set(universe), []
    while remaining:
        candidates = [(len(features & remaining), -page, page)
                      for page, features in page_features.items()]
        gain, _, page = max(candidates, default=(0, 0, None))
        if not gain:
            break
        chosen.append(page)
        remaining -= page_features[page]
    for page in list(reversed(chosen)):
        other = set().union(*(page_features[p] for p in chosen if p != page))
        if universe <= other:
            chosen.remove(page)
    return {'pages': chosen, 'covered': len(universe - remaining), 'total': len(universe),
            'uncovered': sorted(remaining),
            'method': 'greedy set cover + redundant-page deletion; no optimum guarantee'}


def catalog(path):
    source = Path(path).expanduser().resolve()
    before = source.stat()
    payload = source.read_bytes()
    digest = sha256(payload).hexdigest()
    with ZipFile(source) as package:
        members = package.namelist()
        crc = package.testzip()
        parser = E.XMLParser(resolve_entities=False, no_network=True)
        xml = {name: E.fromstring(package.read(name), parser=parser) for name in members
               if name.endswith(('.xml', '.rels'))}
    relations = relationship_map(xml)
    root = xml['ppt/presentation.xml']
    parts = []
    for identifier in root.findall('p:sldIdLst/p:sldId', NS):
        rel = relations['ppt/presentation.xml'][identifier.get('{' + NS['r'] + '}id')]
        parts.append(rel['part'])
    rows, slides = [], []
    direct_counts = Counter()
    for page, part in enumerate(parts, 1):
        slide = xml[part]
        deps, group_meta = {}, {}
        def owner_dependency(node):
            if node not in deps:
                deps[node] = dependency(node, part, relations)
            return deps[node]
        context = page_context(part, xml, relations)
        counts = Counter(('p:' if E.QName(node).namespace == NS['p'] else 'a:') + local(node) for node in slide.iter()
                         if local(node) in OBJECTS | {'sp3d', 'scene3d', 'blipFill', 'blip', 'custGeom', 'prstGeom'})
        direct_counts.update(counts)
        page_row = {'page': page, 'part': part, 'counts': dict(counts),
                    'context': context, 'effect_ids': []}
        slides.append(page_row)
        effect_parents = []
        seen = set()
        for effect in slide.xpath('.//a:sp3d | .//a:scene3d', namespaces=NS):
            pr = effect.getparent()
            if pr in seen:
                continue
            seen.add(pr)
            effect_parents.append(pr)
        for pr in effect_parents:
            owner = next((ancestor for ancestor in pr.iterancestors()
                          if local(ancestor) in OBJECTS), slide)
            ident = identity(owner)
            own_dep = owner_dependency(owner)
            ancestors = []
            for ancestor in owner.iterancestors():
                if ancestor.tag != P + 'grpSp':
                    continue
                if ancestor not in group_meta:
                    gp = properties(ancestor)
                    group_meta[ancestor] = {'owner': identity(ancestor), 'transform': transform(ancestor),
                        'scene': scene(gp.find(A + 'scene3d')) if gp is not None else None,
                        'dependency': owner_dependency(ancestor)}
                ancestors.append(group_meta[ancestor])
            own_scene = scene(pr.find(A + 'scene3d'))
            inherited = next((g['scene'] for g in ancestors if g['scene'] is not None), None)
            route = ('non-native-picture' if ident['kind'] == 'pic' else
                     'non-native-subtree' if own_dep['image_or_foreign'] else
                     'native-subtree-context-unresolved' if not context['scan_complete'] else
                     'native-subtree-in-image-context' if context['image_or_foreign'] else
                     'native-subtree')
            row = {'page': page, 'part': part,
                   'effect_id': f'{page}:{ident["id"] or ident["kind"]}:{local(pr)}:{len(rows)+1}',
                   'owner': ident, 'scope': local(pr),
                   'property_location': slide.getroottree().getpath(pr),
                   'geometry': geometry(owner), 'transform': transform(owner),
                   'spatial': spatial(pr.find(A + 'sp3d')), 'local_scene': own_scene,
                   'ancestor_groups_nearest_first': ancestors,
                   'effective_scene_candidate': own_scene if own_scene else inherited,
                   'scene_relation': 'local-and-group' if own_scene and inherited else
                       'local' if own_scene else 'nearest-group' if inherited else 'none',
                   'paint': fill_and_line(owner), 'dependency': own_dep, 'native_route': route,
                   'text': {'has_text': any((t.text or '').strip() for t in owner.iter(A + 't')),
                            'character_count': sum(len(t.text or '') for t in owner.iter(A + 't'))},
                   'shape_descendants': len(owner.findall('.//p:sp', NS))}
            row['mechanism_family'], row['mechanism_tags'] = mechanism_tags(row)
            direct_text = ''.join(t.text or '' for t in owner.findall('p:txBody//a:t', NS)).strip()
            row['text']['role'] = ('text-body-3d' if local(pr) == 'bodyPr' else
                'group-contains-text' if ident['kind'] == 'grpSp' and row['text']['has_text'] else
                'navigation-label-on-3d-shape' if direct_text in {'返回目录', '返回首頁', '返回首页', 'Back to contents'} else
                'shape-3d-with-text' if row['text']['has_text'] else 'none')
            exact = {'geometry': row['geometry']['class'], 'preset': row['geometry'].get('preset'),
                     'scope': row['scope'], 'kind': ident['kind'], 'spatial': row['spatial'],
                     'local_scene': own_scene, 'ancestor_scenes': [a['scene'] for a in ancestors],
                     'paint': row['paint'], 'transform': row['transform'],
                     'ancestor_transforms': [a['transform'] for a in ancestors]}
            norm = normalized_effect(row, short_side(owner))
            # Store exact parameters in the row. Hashes identify them without copying geometry.
            row['exact_parameter_signature'] = signature(exact)
            row['normalized_mechanism'] = norm
            row['normalized_signature'] = signature(norm)
            rows.append(row)
            page_row['effect_ids'].append(row['effect_id'])
    after = source.stat()
    summary = {'source': str(source), 'sha256': digest, 'size': before.st_size,
               'original_unchanged': before.st_mtime_ns == after.st_mtime_ns and
                    before.st_size == after.st_size and sha256(source.read_bytes()).hexdigest() == digest,
               'zip_crc_error': crc, 'slide_count': len(parts), 'slide_counts': dict(direct_counts),
               'media_count': sum(name.startswith('ppt/media/') and not name.endswith('/') for name in members),
               'effect_record_count': len(rows),
               'sp3d_scope_counts': dict(Counter(r['scope'] for r in rows if r['spatial'])),
               'scene3d_scope_counts': dict(Counter(r['scope'] for r in rows if r['local_scene'])),
               'sp3d_owner_counts': dict(Counter(r['owner']['kind'] for r in rows if r['spatial'])),
               'scene3d_owner_counts': dict(Counter(r['owner']['kind'] for r in rows if r['local_scene'])),
               'empty_sp3d_nodes': sum(not r['spatial']['tree']['attrs'] and not r['spatial']['tree']['children']
                    for r in rows if r['spatial']),
               'empty_scene3d_nodes': sum(not r['local_scene']['tree']['attrs'] and not r['local_scene']['tree']['children']
                    for r in rows if r['local_scene']),
               'incomplete_scene3d_nodes': sum(r['local_scene']['camera'] is None or r['local_scene']['light'] is None
                    for r in rows if r['local_scene']),
               'effect_records_without_shape_owner': sum(r['owner']['kind'] not in OBJECTS for r in rows),
               'text_roles': dict(Counter(r['text']['role'] for r in rows)),
               'families': dict(Counter(r['mechanism_family'] for r in rows)),
               'native_routes': dict(Counter(r['native_route'] for r in rows)),
               'extrusion': dict(Counter('missing' if 'extrusionH' not in r['spatial']['explicit'] else
                   'positive' if number(r['spatial']['effective']['extrusionH']) > 0 else 'explicit-zero'
                   for r in rows if r['spatial'])),
               'exact_parameter_signatures': len({r['exact_parameter_signature'] for r in rows}),
               'normalized_mechanism_signatures': len({r['normalized_signature'] for r in rows})}
    other_effects = []
    for part, root in xml.items():
        if part in parts or part.endswith('.rels'):
            continue
        for pr in set(effect.getparent() for effect in root.xpath('.//a:sp3d | .//a:scene3d', namespaces=NS)):
            other_effects.append({'part': part, 'scope': local(pr),
                'spatial': spatial(pr.find(A + 'sp3d')), 'local_scene': scene(pr.find(A + 'scene3d')),
                'note': 'Non-slide part; inspect layout/master/theme usage before treating as a visible component.'})
    summary['non_slide_sp3d_count'] = sum(r['spatial'] is not None for r in other_effects)
    summary['non_slide_scene3d_count'] = sum(r['local_scene'] is not None for r in other_effects)
    return {'schema_version': 1, 'summary': summary, 'slides': slides, 'effects': rows,
            'non_slide_effects': other_effects,
            'interpretation': {
                'structural_only': True, 'powerpoint_verified': False,
                'defaults': {'sp3d': DEFAULTS_3D, 'bevel_when_present': DEFAULTS_BEVEL},
                'inheritance': 'Nearest group is a structural scene candidate; rendered inheritance/overrides require PowerPoint.',
                'counting': 'One record per XML property container with sp3d and/or scene3d, not per physical visible object. A node with both counts once. Family counts are mutually exclusive; default-only empty sp3d is not evidence of visible volume.',
                'native_routes': 'native-subtree means only that this subtree has no explicit image/foreign dependency and no image resource was found in linked slide/layout/master/theme scans. It is a native candidate, not verified rendering or fully resolved style inheritance. Image context is conservative and not proof that every shape uses an image. Missing linked parts are unresolved.',
                'exact_signature': 'Raw 3D/scene/paint/xfrm state including ancestor scenes/transforms; excludes names, IDs and path coordinates.',
                'normalized_signature': 'Geometry class/preset, coarse size-relative extrusion/bevel bands, material, actual view/light angles and FOV (4 degree decimals), colour-free paint, z sign; excludes location and actual colours.',
                'geometry': 'Custom geometry is summarized and hashed. No third-party path coordinates are exported.',
                'limitations': 'Does not infer scientific meaning, real materials, true holes or visible intersections from XML.'}}


def coverage(result):
    fields = defaultdict(lambda: defaultdict(lambda: {'count': 0, 'pages': set(), 'examples': []}))
    combos = defaultdict(lambda: {'count': 0, 'pages': set(), 'examples': []})
    sigs = defaultdict(lambda: {'count': 0, 'pages': set(), 'examples': [], 'definition': None})
    core, normalized, raw_features = defaultdict(set), defaultdict(set), defaultdict(set)
    for row in result['effects']:
        values = []
        sp = row['spatial']
        if sp:
            values.extend(enumerate_fields(sp['tree'], 'sp3d'))
            values.extend(('sp3d.effective@' + key, val) for key, val in sp['effective'].items())
            for key in ('top', 'bottom'):
                values.append(('bevel.' + key + '.present', sp[key]['present']))
                if sp[key]['effective']:
                    values.extend(('bevel.' + key + '.effective@' + k, v) for k, v in sp[key]['effective'].items())
        if row['local_scene']:
            values.extend(enumerate_fields(row['local_scene']['tree'], 'scene3d'))
        if row['transform']:
            values.extend(enumerate_fields(row['transform'], 'xfrm'))
        for prefix in ('fill', 'line'):
            values.extend(enumerate_fields(row['paint'][prefix], prefix))
        for field, val in values:
            value = compact(val)
            cell = fields[field][value]
            cell['count'] += 1
            cell['pages'].add(row['page'])
            if len(cell['examples']) < 3:
                cell['examples'].append(row['effect_id'])
            raw_features[row['page']].add(field + '=' + value)
            # Core coverage includes enums, optional-property presence and mechanism tags,
            # but deliberately not every absolute length/position or colour component.
            if field.endswith('.present') or field.endswith(('@prst', '@prstMaterial', '@rig', '@dir',
                    '@fov', '@zoom', '@flipH', '@flipV', '@contourW')):
                core[row['page']].add(field + '=' + value)
        for tag in row['mechanism_tags']:
            core[row['page']].add('tag:' + tag)
        combo = {'geometry': row['normalized_mechanism']['geometry'],
                 'family': row['mechanism_family'], 'material': sp['effective']['prstMaterial'] if sp else None,
                 'bevel_top': sp['top']['effective']['prst'] if sp and sp['top']['effective'] else None,
                 'bevel_bottom': sp['bottom']['effective']['prst'] if sp and sp['bottom']['effective'] else None,
                 'scene': scene_key(row['effective_scene_candidate']), 'scope': row['scope']}
        key = compact(combo)
        cell = combos[key]
        cell['count'] += 1
        cell['pages'].add(row['page'])
        if len(cell['examples']) < 3:
            cell['examples'].append(row['effect_id'])
        skey = row['normalized_signature']
        cell = sigs[skey]
        cell['count'] += 1
        cell['pages'].add(row['page'])
        cell['definition'] = row['normalized_mechanism']
        if len(cell['examples']) < 3:
            cell['examples'].append(row['effect_id'])
        normalized[row['page']].add(skey)
    def finalized(mapping):
        return {key: {**val, 'pages': sorted(val['pages'])} for key, val in mapping.items()}
    native_pages = {s['page'] for s in result['slides'] if not s['context']['image_or_foreign']
                    and s['context']['scan_complete']}
    core_native = {p: fs for p, fs in core.items() if p in native_pages}
    native_universe = set().union(*core_native.values()) if core_native else set()
    return {'fields': {key: finalized(val) for key, val in sorted(fields.items())},
            'combinations': finalized(combos), 'normalized_signatures': finalized(sigs),
            'representatives': {'core_all_routes': greedy_cover(core),
                'core_native_pages': greedy_cover(core_native),
                'core_tokens_requiring_image_context': sorted(set().union(*core.values()) - native_universe),
                'all_normalized_signatures': greedy_cover(normalized),
                'all_raw_field_values': greedy_cover(raw_features)}}


def compact_catalog(result):
    """Deduplicate effects/ancestors; default artifact contains no expanded rows."""
    tables = {name: {} for name in ('spatial', 'scene', 'paint', 'geometry', 'xfrm', 'property', 'normalized')}
    lookup = {name: {} for name in tables}
    prefixes = {'spatial': 'd', 'scene': 's', 'paint': 'p', 'geometry': 'g', 'xfrm': 'x',
                'property': 'f', 'normalized': 'n'}
    def intern(kind, value):
        if value is None:
            return None
        key = compact(value)
        if key not in lookup[kind]:
            ident = prefixes[kind] + str(len(lookup[kind]))
            lookup[kind][key] = ident
            tables[kind][ident] = value
        return lookup[kind][key]
    records, groups, slim_normalized = [], {}, {}
    for row in result['effects']:
        ancestors = []
        for group in row['ancestor_groups_nearest_first']:
            key = str(row['page']) + ':' + str(group['owner']['id'])
            ancestors.append(key)
            if key not in groups:
                groups[key] = {'owner': group['owner'], 'xfrm': intern('xfrm', group['transform']),
                               'scene': intern('scene', (group['scene'] or {}).get('tree')),
                               'image_dependency': group['dependency'] if group['dependency']['image_or_foreign'] else None}
        prop = {'spatial': intern('spatial', (row['spatial'] or {}).get('tree')),
                'scene': intern('scene', (row['local_scene'] or {}).get('tree')),
                'paint': intern('paint', row['paint'])}
        normalized_key = row['normalized_signature']
        if normalized_key not in slim_normalized:
            slim_normalized[normalized_key] = {'signature': normalized_key,
                'definition': deepcopy(row['normalized_mechanism']), 'family': row['mechanism_family'],
                'tags': row['mechanism_tags']}
        records.append([row['effect_id'], row['page'], row['owner']['kind'], row['owner']['id'],
            row['owner']['name'], row['scope'], intern('geometry', row['geometry']),
            intern('property', prop), intern('scene', (row['effective_scene_candidate'] or {}).get('tree')),
            ancestors, intern('xfrm', row['transform']),
            intern('normalized', slim_normalized[normalized_key]),
            row['exact_parameter_signature'], row['native_route'], row['text'],
            row['dependency'] if row['dependency']['image_or_foreign'] else None])
    # Share normalized view/fill dictionaries too, rather than embedding them
    # in thousands of otherwise small mechanism descriptions.
    tables['view'], tables['surface'] = {}, {}
    view_lookup, surface_lookup = {}, {}
    for value in tables['normalized'].values():
        definition = value['definition']
        for key, table_name, lookup, prefix in (('scene', 'view', view_lookup, 'v'),
                                                ('fill', 'surface', surface_lookup, 'c')):
            item = definition.pop(key)
            serialized = compact(item)
            if serialized not in lookup:
                ident = prefix + str(len(lookup))
                lookup[serialized] = ident
                tables[table_name][ident] = item
            definition[key + '_id'] = lookup[serialized]
        definition['ancestor_view_ids_nearest_first'] = []
        for item in definition.pop('ancestor_scenes_nearest_first'):
            serialized = compact(item)
            if serialized not in view_lookup:
                ident = 'v' + str(len(view_lookup))
                view_lookup[serialized] = ident
                tables['view'][ident] = item
            definition['ancestor_view_ids_nearest_first'].append(view_lookup[serialized])
    return {'schema_version': 2, 'summary': result['summary'],
            'record_columns': ['effect_id', 'page', 'owner_kind', 'owner_id', 'owner_name', 'scope',
                'geometry_id', 'property_signature_id', 'effective_scene_candidate_id',
                'ancestor_group_ids_nearest_first', 'xfrm_id', 'normalized_id',
                'exact_parameter_signature', 'native_route', 'text', 'image_dependency'],
            'records': records, 'dictionaries': tables, 'groups': groups,
            'slides': [{'page': s['page'], 'part': s['part'], 'counts': s['counts'],
                        'context_image_or_foreign': s['context']['image_or_foreign'],
                        'context_scan_complete': s['context']['scan_complete'],
                        'context_missing_parts': s['context']['missing_parts'],
                        'context_parts': [p['part'] for p in s['context']['parts']]}
                       for s in result['slides']],
            'non_slide_effects': result['non_slide_effects'],
            'interpretation': result['interpretation']}


def coverage_summary(result, cov):
    """Small, readable mechanism map; no per-instance or full numeric-value table."""
    important = {k: v for k, v in cov['fields'].items() if k.endswith(('@prst', '@prstMaterial',
        '@rig', '@dir', '@fov', '@zoom', '@contourW', '@flipH', '@flipV')) and not k.startswith('xfrm/')}
    return {'summary': result['summary'], 'field_values': important,
            'mechanism_families': {family: {'count': count, 'pages': sorted({r['page']
                for r in result['effects'] if r['mechanism_family'] == family})}
                for family, count in result['summary']['families'].items()},
            'representatives': {k: v for k, v in cov['representatives'].items()
                                if k.startswith('core_')},
            'structural_only': True, 'powerpoint_verified': False}


def compare_atlas(result, manifest):
    """Compare declared atlas enum coverage; never equate it with visual coverage."""
    if isinstance(manifest, (str, Path)):
        manifest = json.loads(Path(manifest).read_text())
    observed = defaultdict(set)
    for row in result['effects']:
        sp, sc = row['spatial'], row['local_scene']
        if sp:
            observed['materials'].add(sp['effective']['prstMaterial'])
            observed['contour_width_pt'].add(round(number(sp['effective']['contourW']) / 12700, 6))
            for side in ('top', 'bottom'):
                if sp[side]['effective']:
                    observed['bevel_presets'].add(sp[side]['effective']['prst'])
        if sc:
            camera, rig = sc['camera'] or {}, sc['light'] or {}
            if camera.get('prst'):
                observed['cameras'].add(camera['prst'])
            if rig.get('rig'):
                observed['light_rigs'].add(rig['rig'])
            if 'fov' in camera:
                observed['fov_deg'].add(round(number(camera['fov']) / 60000, 6))
    declared = dict(manifest.get('coverage', {}))
    explicitly_declared = set(declared)
    atlas_pages = defaultdict(list)
    mechanism_to_field = {'bevel_type': 'bevel_presets', 'material': 'materials',
        'camera': 'cameras', 'light_rig': 'light_rigs', 'field_of_view': 'fov_deg',
        'theme_colors_contour': 'contour_width_pt'}
    for page in manifest.get('pages', []):
        field = mechanism_to_field.get(page.get('mechanism'))
        settings = page.get('settings')
        if field and isinstance(settings, list):
            if field not in explicitly_declared:
                declared[field] = list(set(declared.get(field, [])) | set(settings))
            for value in settings:
                atlas_pages[field + '=' + compact(value)].append(page.get('page'))
    comparisons = {}
    for field, required in observed.items():
        included = set(declared.get(field, []))
        comparisons[field] = {'observed_values': sorted(required), 'atlas_values': sorted(included),
            'missing': sorted(required - included), 'additional': sorted(included - required),
            'covered_count': len(required & included), 'observed_count': len(required),
            'atlas_pages_by_value': {compact(v): atlas_pages.get(field + '=' + compact(v), []) for v in sorted(included)}}
    return {'comparison_kind': 'manifest-declared parameter coverage',
            'matches_all_observed_values': all(not c['missing'] for c in comparisons.values()),
            'fields': comparisons, 'powerpoint_verified_by_this_tool': False,
            'limitation': 'Enum/FOV/contour coverage does not establish coverage of all geometries, ratios, z positions, rotations or parameter combinations.'}


def write_reports(result, cov, directory, *, detailed=False, atlas_coverage=None):
    dest = Path(directory).expanduser().resolve()
    source = Path(result['summary']['source'])
    if dest == source or source in dest.parents:
        raise ValueError('Report directory must not replace or sit inside the source file')
    dest.mkdir(parents=True, exist_ok=True)
    for name in ('catalog.json', 'coverage.json', 'coverage-summary.json', 'summary.md'):
        if (dest / name).exists():
            raise FileExistsError(str(dest / name) + ' already exists; use a new report directory')
    indexed = compact_catalog(result)
    small = coverage_summary(result, cov)
    if atlas_coverage is not None:
        small['atlas_coverage'] = atlas_coverage
    (dest / 'catalog.json').write_text(compact(indexed) + '\n')
    (dest / 'coverage.json').write_text(compact(cov) + '\n')
    (dest / 'coverage-summary.json').write_text(json.dumps(small, ensure_ascii=False, indent=2) + '\n')
    if detailed:
        with (dest / 'catalog-detailed.json').open('x') as output:
            json.dump(result, output, ensure_ascii=False, indent=2)
            output.write('\n')
    summary = result['summary']
    lines = ['# Native 3D structural catalog', '',
             'This is an OOXML census. No PowerPoint visual or edit verification was performed.', '',
             'Native subtree/page labels describe dependency candidates only. Layout/master/theme resources are '
             'scanned conservatively; style inheritance is not resolved into a final rendered fill. '
             'Effect families count XML property containers once each, not visible volumes.', '',
             '```json', json.dumps(summary, ensure_ascii=False, indent=2), '```', '',
             '## Representative pages', '',
             'The sets below use deterministic greedy coverage followed by deletion of redundant pages. '
             'They are inclusion-minimal heuristic covers, not mathematically proven minimum sets.', '']
    for key, val in cov['representatives'].items():
        if isinstance(val, dict):
            lines.extend([f'- {key}: {len(val["pages"])} pages, {val["covered"]}/{val["total"]} tokens. '
                          + ', '.join(map(str, val['pages']))])
    lines.extend(['', '## Newly observed optional controls', ''])
    for key in ('scene3d/camera@fov', 'scene3d/camera@zoom', 'sp3d@contourW'):
        values = cov['fields'].get(key, {})
        lines.append(f'- {key}: {sum(v["count"] for v in values.values())} explicit instances, {len(values)} values.')
        for value, cell in values.items():
            lines.append('  - ' + value + ': pages ' + ', '.join(map(str, cell['pages'])))
    lines.extend(['', '## Interpretation', '',
                  'Core coverage spans mechanism families, geometry/scene/material/bevel enumerations and property presence. '
                  'It also includes every observed FOV, zoom, contour width and 2D flip value. '
                  'Normalized coverage adds coarse size-relative parameter combinations. Raw coverage includes every observed explicit '
                  'field value, including repeated z positions and colours, which are not automatically distinct mechanisms.', '',
                  'A compound path is a hole candidate. Clear material is an appearance preset. '
                  'A nearest ancestor group scene is a structural inheritance candidate. Each needs PowerPoint verification.', '',
                  'catalog.json contains every effect scope with its owner, ancestors, geometry summary, 3D/scene state, '
                  'paint, dependencies and signatures. coverage.json maps all field values and parameter combinations to actual page numbers.'])
    (dest / 'summary.md').write_text('\n'.join(lines) + '\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pptx', type=Path)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--detailed', action='store_true', help='also write expanded catalog-detailed.json; may be large')
    parser.add_argument('--atlas-manifest', type=Path, help='compare declared atlas coverage with observed enum/FOV/contour values')
    args = parser.parse_args(argv)
    result = catalog(args.pptx)
    cov = coverage(result)
    atlas = compare_atlas(result, args.atlas_manifest) if args.atlas_manifest else None
    write_reports(result, cov, args.out_dir, detailed=args.detailed, atlas_coverage=atlas)
    print(json.dumps(result['summary'], ensure_ascii=False, indent=2))
    print('Reports:', args.out_dir.resolve())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
