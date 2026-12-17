# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""PPTX 基础结构检查；不是全量 schema 校验，也不验证视觉或科学正确性。"""
import argparse
import json
import math
import posixpath
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZipFile

from lxml import etree as E
from native_scripts import count_scripts

from drawingml import CAMERA_PRESETS, LIGHT_DIRECTIONS, LIGHT_RIGS, MATERIAL_PRESETS, BEVEL_PRESETS, SCHEME_COLORS

N = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
}
REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
TAGS = ['p:sp', 'p:pic', 'p:grpSp', 'a:custGeom', 'a:sp3d', 'a:scene3d',
        'a:gradFill', 'a:blipFill', 'a:bevelT', 'a:bevelB', 'a:cubicBezTo',
        'a:softEdge', 'a:innerShdw']
PROPERTY_ORDER = {
    'xfrm': 0, 'prstGeom': 1, 'custGeom': 1,
    'noFill': 2, 'solidFill': 2, 'gradFill': 2, 'blipFill': 2,
    'pattFill': 2, 'grpFill': 2, 'ln': 3,
    'effectLst': 4, 'effectDag': 4, 'scene3d': 5, 'sp3d': 6, 'extLst': 7,
}
NUMERIC_ATTRIBUTES = {
    'xfrm': ('rot',), 'off': ('x', 'y'), 'ext': ('cx', 'cy'),
    'chOff': ('x', 'y'), 'chExt': ('cx', 'cy'),
    'rot': ('lat', 'lon', 'rev'), 'camera': ('fov', 'zoom'),
    'sp3d': ('extrusionH', 'contourW', 'z'),
    'bevelT': ('w', 'h'), 'bevelB': ('w', 'h'),
}
THREE_D_TAGS = ('scene3d','sp3d','camera','lightRig','bevelT','bevelB',
                'contourClr','extrusionClr','backdrop','flatTx','prstTxWarp')
LIMITATIONS = (
    'ZIP/XML, relationship references, selected DrawingML rules and unrotated '
    'top-level transform bounds only; not full OOXML schema validation. '
    'Group-local coordinates, rendered 3D extents, text overflow, appearance, '
    'scientific accuracy and actual editability require separate inspection. '
    'External relationship targets are counted but are not accessed.'
)


def _local(node):
    return E.QName(node).localname if isinstance(node.tag, str) else ''


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _node_summary(node):
    return {'type':_local(node),'attributes':dict(node.attrib),
            'children':[_node_summary(child) for child in node if isinstance(child.tag,str)]}


def _three_d_color_checks(name,root,out):
    choices=('srgbClr','scrgbClr','hslClr','sysClr','schemeClr','prstClr')
    for container in root.xpath('//a:contourClr | //a:extrusionClr',namespaces=N):
        children=[child for child in container if isinstance(child.tag,str)]
        if len(children)!=1 or _local(children[0]) not in choices:
            out['errors'].append(f'{name}: {_local(container)} requires one DrawingML color choice')
            continue
        color=children[0];kind=_local(color);value=color.get('val')
        if kind=='srgbClr' and (value is None or re.fullmatch('[0-9A-Fa-f]{6}',value) is None):
            out['errors'].append(f'{name}: {_local(container)} srgbClr.val must be six hexadecimal digits')
        if kind=='schemeClr' and value not in SCHEME_COLORS:
            out['errors'].append(f'{name}: {_local(container)} invalid schemeClr.val: {value!r}')
        for transform in color:
            if _local(transform) not in ('lumMod','lumOff'):
                continue
            value=transform.get('val');number=_number(value)
            if number is None or not number.is_integer():
                out['errors'].append(f'{name}: {_local(container)} {_local(transform)}.val must be an integer percentage')
            elif _local(transform)=='lumMod' and number<0:
                out['errors'].append(f'{name}: {_local(container)} lumMod.val must be non-negative')


def _relationship_source(name):
    if name == '_rels/.rels':
        return ''
    parent, basename = posixpath.split(name)
    if posixpath.basename(parent) != '_rels' or not basename.endswith('.rels'):
        return None
    return posixpath.join(posixpath.dirname(parent), basename[:-5])


def _relationships(xml, members, out):
    by_source = {}
    for name, root in xml.items():
        if not name.endswith('.rels'):
            continue
        source = _relationship_source(name)
        if source is None:
            continue
        relations = by_source.setdefault(source, {})
        for relation in root.findall('{' + REL_NS + '}Relationship'):
            rid, target = relation.get('Id'), relation.get('Target')
            if not rid or rid in relations:
                out['errors'].append(f'{name}: missing or duplicate relationship ID: {rid!r}')
            if rid:
                relations[rid] = relation
            if not target:
                out['errors'].append(f'{name}: {rid}: missing relationship Target')
                continue
            if relation.get('TargetMode') == 'External':
                out['external_relationships'].append({'source': source, 'id': rid, 'target': target})
                continue
            try:
                target_path = unquote(urlsplit(target).path)
            except ValueError:
                out['errors'].append(f'{name}: {rid}: invalid internal Target URI: {target!r}')
                continue
            resolved = (target_path.lstrip('/') if target_path.startswith('/') else
                        posixpath.join(posixpath.dirname(source), target_path))
            resolved = posixpath.normpath(resolved) if target_path else source
            if resolved not in members:
                out['errors'].append(f'{name}: {rid}: missing internal Target: {resolved}')
    for name, root in xml.items():
        if name.endswith('.rels'):
            continue
        relations = by_source.get(name, {})
        for node in root.iter():
            for attr in ('embed', 'link', 'id'):
                rid = node.get('{' + N['r'] + '}' + attr)
                if rid is not None and rid not in relations:
                    out['errors'].append(f'{name}: {_local(node)} r:{attr} references unknown relationship: {rid!r}')


def _drawingml_checks(name, root, out):
    for pr in root.xpath('//p:spPr | //p:grpSpPr', namespaces=N):
        kinds = [_local(node) for node in pr if isinstance(node.tag, str)]
        ranks = [PROPERTY_ORDER[kind] for kind in kinds if kind in PROPERTY_ORDER]
        if ranks != sorted(ranks):
            out['errors'].append(f'{name}: {_local(pr)} children out of DrawingML order: {kinds}')
        for rank in range(8):
            choices = [kind for kind in kinds if PROPERTY_ORDER.get(kind) == rank]
            if len(choices) > 1:
                out['errors'].append(f'{name}: duplicate or mutually exclusive shape properties: {choices}')
                if 'prstGeom' in choices and 'custGeom' in choices:
                    out['warnings'].append(f'{name}: both geometry types')
    enums = [('camera', 'prst', CAMERA_PRESETS), ('lightRig', 'rig', LIGHT_RIGS),
        ('lightRig', 'dir', LIGHT_DIRECTIONS), ('sp3d', 'prstMaterial', MATERIAL_PRESETS),
        ('bevelT', 'prst', BEVEL_PRESETS), ('bevelB', 'prst', BEVEL_PRESETS)]
    for tag, attr, allowed in enums:
        for node in root.findall('.//a:' + tag, N):
            value = node.get(attr)
            if value is not None and value not in allowed:
                out['errors'].append(f'{name}: invalid {tag}.{attr}: {value!r}')
    for tag, attrs in NUMERIC_ATTRIBUTES.items():
        for node in root.findall('.//a:' + tag, N):
            for attr in attrs:
                value = node.get(attr)
                if value is not None and _number(value) is None:
                    out['errors'].append(f'{name}: {tag}.{attr} must be a finite number: {value!r}')
                elif value is not None and attr in ('extrusionH','contourW','w','h','cx','cy') and float(value)<0:
                    out['errors'].append(f'{name}: {tag}.{attr} must be non-negative: {value!r}')
    for scene in root.findall('.//a:scene3d', N):
        kinds=[_local(node) for node in scene if isinstance(node.tag,str)]
        if kinds[:2] != ['camera','lightRig'] or kinds.count('camera')!=1 or kinds.count('lightRig')!=1:
            out['errors'].append(f'{name}: scene3d requires camera then lightRig')
    for camera in root.findall('.//a:camera',N):
        fov=_number(camera.get('fov'))
        if fov is not None and (not fov.is_integer() or not 0<=fov<10800000):
            out['errors'].append(f'{name}: camera.fov must be integer angle units in [0, 10800000)')
    for sp in root.findall('.//a:sp3d',N):
        order={'bevelT':0,'bevelB':1,'extrusionClr':2,'contourClr':3,'extLst':4}
        kinds=[_local(child) for child in sp if isinstance(child.tag,str)]
        ranks=[order[kind] for kind in kinds if kind in order]
        if ranks!=sorted(ranks) or len(kinds)!=len(set(kinds)):
            out['errors'].append(f'{name}: sp3d children out of order or duplicated: {kinds}')
        contour=_number(sp.get('contourW'))
        if contour is not None and not contour.is_integer():
            out['errors'].append(f'{name}: sp3d.contourW must be integer coordinate units')
    _three_d_color_checks(name,root,out)
    for pr in root.findall('.//p:grpSpPr', N):
        if pr.find('a:sp3d',N) is not None:
            out['errors'].append(f'{name}: group properties cannot contain shape sp3d')
        xf=pr.find('a:xfrm',N)
        if xf is not None and _local(pr.getparent())=='grpSp':
            child=xf.find('a:chExt',N)
            if child is not None and any(_number(child.get(a))==0 for a in ('cx','cy')):
                out['errors'].append(f'{name}: group child extent must be positive')


def _bounds(name, root, slide_size, out):
    if slide_size is None:
        return
    tree = root.find('p:cSld/p:spTree', N)
    if tree is None:
        return
    for shape in tree:
        # Group contents use a separate coordinate system, so do not descend.
        if _local(shape) not in ('sp', 'pic', 'cxnSp', 'graphicFrame'):
            continue
        xf = shape.find('p:spPr/a:xfrm', N)
        if xf is None:
            xf = shape.find('p:xfrm', N)
        if xf is None or _number(xf.get('rot', '0')) != 0:
            continue
        off, ext = xf.find('a:off', N), xf.find('a:ext', N)
        if off is None or ext is None:
            continue
        values = [_number(off.get('x')), _number(off.get('y')),
                  _number(ext.get('cx')), _number(ext.get('cy'))]
        if any(value is None for value in values):
            continue
        x, y, width, height = values
        if width < 0 or height < 0:
            out['errors'].append(f'{name}: negative transform extent')
        elif x < 0 or y < 0 or x + width > slide_size[0] or y + height > slide_size[1]:
            nv = shape.find('.//p:cNvPr', N)
            label = nv.get('name') if nv is not None else _local(shape)
            out['warnings'].append(f'{name}: top-level transform bounds outside slide: {label}')


def audit(path, *, require_native=False):
    out = {'file': str(path), 'slides': [], 'warnings': [], 'errors': [],
           'external_relationships': [], 'media_files': [], 'limitations': LIMITATIONS,
           'native_only_required':require_native}
    try:
        with ZipFile(path) as archive:
            bad = archive.testzip()
            if bad:
                out['errors'].append('ZIP CRC failed: ' + bad)
                return out
            members = set(archive.namelist())
            for required in ('[Content_Types].xml', '_rels/.rels', 'ppt/presentation.xml'):
                if required not in members:
                    out['errors'].append(f'Missing required PPTX part: {required}')
            xml = {}
            for name in sorted(members):
                if name.endswith(('.xml', '.rels')):
                    try:
                        xml[name] = E.fromstring(archive.read(name), parser=E.XMLParser(
                            resolve_entities=False, no_network=True))
                    except E.XMLSyntaxError as error:
                        out['errors'].append(f'{name}: XML parse error: {error}')
            _relationships(xml, members, out)
            for name, root in xml.items():
                if name.endswith('.xml'):
                    _drawingml_checks(name, root, out)
                    if name.startswith('ppt/') and count_scripts(root):
                        out['errors'].append(f'{name}: Unicode script characters in text, run native_scripts.py')
            presentation = xml.get('ppt/presentation.xml')
            size_node = presentation.find('p:sldSz', N) if presentation is not None else None
            slide_size = ([_number(size_node.get(key)) for key in ('cx', 'cy')]
                          if size_node is not None else None)
            if slide_size is not None and any(value is None for value in slide_size):
                out['errors'].append('ppt/presentation.xml: invalid slide size')
                slide_size = None
            names = sorted((name for name in xml if re.fullmatch(r'ppt/slides/slide\d+\.xml', name)),
                           key=lambda name: int(re.search(r'(\d+)\.xml', name)[1]))
            for name in names:
                root = xml[name]
                counts = {tag: len(root.xpath('//' + tag, namespaces=N)) for tag in TAGS}
                shapes = []
                for shape in root.xpath('//p:sp', namespaces=N):
                    nv, pr = shape.find('p:nvSpPr/p:cNvPr', N), shape.find('p:spPr', N)
                    if pr is None:
                        continue
                    geom, sp, scene = (pr.find('a:' + tag, N) for tag in ('custGeom', 'sp3d', 'scene3d'))
                    item = {'name': nv.get('name') if nv is not None else None,
                            'custom_geometry': geom is not None,
                            'gradient': pr.find('a:gradFill', N) is not None,
                            'picture_fill': pr.find('a:blipFill', N) is not None}
                    if sp is not None:
                        depth = _number(sp.get('extrusionH', '0'))
                        item['3d'] = {'attributes': dict(sp.attrib),
                                      'depth_pt': depth / 12700 if depth is not None else None,
                                      'bevels': [{'type': _local(node), **dict(node.attrib)}
                                                 for node in sp if _local(node) in ('bevelT', 'bevelB')],
                                      'children':[_node_summary(node) for node in sp if isinstance(node.tag,str)]}
                    if scene is not None:
                        item['scene'] = [{'type': _local(node), **dict(node.attrib),
                                          'children': [dict(child.attrib) for child in node]} for node in scene]
                    body=shape.find('p:txBody/a:bodyPr',N)
                    if body is not None:
                        text_settings=[_node_summary(node) for node in body if _local(node) in ('scene3d','sp3d','flatTx','prstTxWarp')]
                        if text_settings:
                            item['text_geometry']=text_settings
                    shapes.append(item)
                ids = [node.get('id') for node in root.xpath('//p:cNvPr', namespaces=N)]
                duplicates = [rid for rid, count in Counter(ids).items() if count > 1]
                if duplicates:
                    message = f'{name}: duplicate shape IDs: {duplicates}'
                    out['warnings'].append(message)
                    out['errors'].append(message)
                _bounds(name, root, slide_size, out)
                out['slides'].append({'xml': name, 'counts': counts, 'shapes': shapes})
            out['media_files'] = sorted(name for name in members if name.startswith('ppt/media/') and not name.endswith('/'))
            out['package_image_usage']={
                'pictures':sum(len(root.findall('.//p:pic',N)) for root in xml.values()),
                'picture_fills':sum(len(root.findall('.//a:blipFill',N)) for root in xml.values()),
                'blips':sum(len(root.findall('.//a:blip',N)) for root in xml.values()),
            }
            out['3d_mechanism_counts']={
                'package_xml':{tag:sum(len(root.findall('.//a:'+tag,N)) for root in xml.values()) for tag in THREE_D_TAGS},
                'slides':{tag:sum(len(xml[name].findall('.//a:'+tag,N)) for name in names) for tag in THREE_D_TAGS},
            }
            if require_native and (any(out['package_image_usage'].values()) or out['media_files']):
                out['errors'].append('Native-only output contains picture objects, picture fills, blips or presentation media')
            out['group_scenes']=[]
            for name in names:
                for group in xml[name].findall('.//p:grpSp',N):
                    nv=group.find('p:nvGrpSpPr/p:cNvPr',N)
                    scene=group.find('p:grpSpPr/a:scene3d',N)
                    if scene is not None:
                        camera=scene.find('a:camera',N)
                        light=scene.find('a:lightRig',N)
                        camera_rotation=scene.find('a:camera/a:rot',N)
                        light_rotation=scene.find('a:lightRig/a:rot',N)
                        out['group_scenes'].append({'part':name,'name':nv.get('name') if nv is not None else None,
                            'camera':dict(camera.attrib) if camera is not None else None,
                            'light':dict(light.attrib) if light is not None else None,
                            'camera_rotation':dict(camera_rotation.attrib) if camera_rotation is not None else None,
                            'light_rotation':dict(light_rotation.attrib) if light_rotation is not None else None})
    except (BadZipFile, OSError, RuntimeError) as error:
        out['errors'].append(f'Cannot read PPTX package: {error}')
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pptx')
    parser.add_argument('--out')
    parser.add_argument('--strict', action='store_true', help='return nonzero when structural errors are found')
    parser.add_argument('--native-only', action='store_true', help='reject picture objects/fills/blips and presentation media, including layout/master usage')
    args = parser.parse_args()
    if args.out:
        source, destination = Path(args.pptx), Path(args.out)
        same_file = source.resolve() == destination.resolve()
        if source.exists() and destination.exists():
            same_file = same_file or source.samefile(destination)
        if same_file:
            parser.error('--out must not overwrite the input PPTX')
    result = audit(args.pptx,require_native=args.native_only)
    serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        Path(args.out).write_text(serialized, encoding='utf-8')
        print('Audit saved:', args.out)
    else:
        print(serialized)
    return 1 if args.strict and result['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
