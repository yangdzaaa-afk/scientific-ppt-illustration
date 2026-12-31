# SPDX-License-Identifier: MIT
"""One editable, source-registered apparatus map, with surgical PPTX revisions."""
from copy import deepcopy
from io import BytesIO
from math import dist
import json
from pathlib import Path
import re
from zipfile import ZipFile

from lxml import etree as ET
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.util import Pt

from advanced_drawingml import set_stroke
from apparatus_map_routes import NORMAL, facing, hits, overlaps, points, reroute, route, validate_route
from office_output import save, serialize, xml
from office_zip import rewrite
from pptx_primitives import A, Canvas, U, el, paint

SCHEMA = 'apparatus-map-v1'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
NS = {'p': P, 'a': A}
TAG = '{urn:scientific-ppt-illustration:apparatus-map-v1}map'
SLIDE = 'ppt/slides/slide1.xml'
PRESETS = {'rect': MSO_SHAPE.RECTANGLE, 'ellipse': MSO_SHAPE.OVAL,
           'roundRect': MSO_SHAPE.ROUNDED_RECTANGLE, 'diamond': MSO_SHAPE.DIAMOND}
# Geometry alone never establishes the process depicted. Existing explicit
# physical roles keep their original directed rendering.
ROLES = ('directed', 'association', 'recycle', 'flow', 'electric', 'signal', 'leader')


def _require(test, message):
    if not test:
        raise ValueError(message)


def _num(value, low=0, high=100000):
    _require(type(value) in (int, float) and low <= value <= high, 'Invalid map dimension or style')
    return value


def _text(value, length=120):
    return (isinstance(value, str) and len(value) <= length and
            not re.search(r'[\x00-\x09\x0b-\x1f\ud800-\udfff\ufffe\uffff]', value))


def _fields(obj, required, optional=''):
    _require(isinstance(obj, dict) and set(required.split()) <= obj.keys()
             <= set((required+' '+optional).split()), 'Missing or unknown apparatus map fields')


def _boxes(spec):
    return {node['id']: node['box'] for node in spec['nodes']}


def _limits(spec):
    return spec['width'], spec['height']


def _scale(spec):
    # Retain 90 logical pixels/in when possible. PowerPoint supports 1–56 in.
    return min(max(1., 90/min(_limits(spec))), 5040/max(_limits(spec)))


def _details(spec):
    result = []
    for node in spec['nodes']:
        _fields(node, 'id box', 'label shape fill stroke text_color font_pt width_pt details')
        paths = node.get('details', [])
        _require(isinstance(paths, list) and len(result)+len(paths) <= 256, 'Too many details')
        for path in paths:
            _fields(path, 'id points', 'stroke width_pt fill')
            pts = path['points']
            minimum = 3 if 'fill' in path else 2
            _require(isinstance(pts, list) and minimum <= len(pts) <= 128, 'Invalid detail point count')
            for pt in pts:
                _require(isinstance(pt, list) and len(pt) == 2, 'Expected local [u,v] coordinates')
                for v in pt:
                    _num(v, 0, 1)
            result.append(path)
    return result


def _normalize(spec, *, stored=False):
    _fields(spec, 'schema sha256 width height nodes links')
    _require(spec['schema'] == SCHEMA and isinstance(spec['sha256'], str)
             and re.fullmatch('[0-9a-f]{64}', spec['sha256']), 'Invalid map schema or source digest')
    for dim in _limits(spec):
        _num(dim, 1)
    _require(max(_limits(spec)) <= 56*min(_limits(spec)), 'Unsupported slide aspect ratio')
    for key, low, high in (('nodes', 1, 64), ('links', 0, 128)):
        _require(isinstance(spec[key], list) and low <= len(spec[key]) <= high, 'Invalid map size')
    spec = deepcopy(spec)
    names = set()
    for item in spec['nodes'] + spec['links'] + _details(spec):
        name = item.get('id') if isinstance(item, dict) else None
        _require(_text(name) and name and name.strip() == name and '\n' not in name
                 and name.casefold() not in names, 'Invalid or duplicate map id')
        names.add(name.casefold())
        for key in ('fill', 'stroke', 'text_color', 'color'):
            if key in item:
                _require(isinstance(item[key], str) and re.fullmatch('[0-9a-fA-F]{6}', item[key]),
                         'Expected six-digit RGB')
        if 'width_pt' in item:
            _num(item['width_pt'], .05, 100)
    boxes = {}
    for node in spec['nodes']:
        _require(_text(node.setdefault('label', ''), 1024) and
                 node.setdefault('shape', 'rect') in tuple(PRESETS), 'Invalid node label or preset')
        _num(node.get('font_pt', 14), 1, 400)
        box = node['box']
        _require(isinstance(box, list) and len(box) == 4, 'Expected [x,y,width,height]')
        for i, limit in enumerate(_limits(spec)):
            _require(_num(box[i]) + _num(box[i+2], .1) <= limit, 'Node outside source canvas')
        _require(not any(overlaps(box, other) for other in boxes.values()), 'Overlapping nodes')
        boxes[node['id']] = box
    for edge in spec['links']:
        _fields(edge, 'id from to', 'role color source_port target_port via width_pt')
        _require(all(isinstance(edge[k], str) and edge[k] in boxes for k in ('from', 'to'))
                 and edge['from'] != edge['to'] and edge.setdefault('role', 'directed') in ROLES,
                 'Unknown endpoint, self-link or role')
        via = edge.get('via', [])
        _require(isinstance(via, list) and len(via) <= 256, 'Invalid via list')
        for pt in via:
            _require(isinstance(pt, list) and len(pt) == 2, 'Expected [x,y] waypoint')
            for v, limit in zip(pt, _limits(spec)):
                _num(v, 0, limit)
        if stored:
            _require({'source_port', 'target_port', 'via'} <= edge.keys(), 'Incomplete stored route')
        for field, key, other, index in (('source_port', 'from', 'to', 0), ('target_port', 'to', 'from', -1)):
            x, y, w, h = boxes[edge[other]]
            edge.setdefault(field, facing(boxes[edge[key]], via[index] if via else (x+w/2, y+h/2)))
            _require(edge[field] in tuple(NORMAL), 'Invalid port')
        if not via and not stored:
            route(edge, boxes, _limits(spec))
        else:
            validate_route(edge, boxes)
    return spec


def _arrow(edge):
    return 'none' if edge['role'] in ('leader', 'association') else 'triangle'


def _geometry(edge, boxes, unit):
    """Exact local EMU path, including reversed legs and ports inside its bounds."""
    return _path([(round(x*unit), round(y*unit)) for x, y in points(edge, boxes)])


def _detail_geometry(node, detail, scale):
    # Round the anchor and local pixels separately so revisions only translate,
    # never resample a path by one EMU.
    x, y, w, h = [round(v*scale*U) for v in node['box']]
    return _path([(x + round(w*u), y + round(h*v)) for u, v in detail['points']],
                 filled='fill' in detail)


def _path(path, *, filled=False):
    _require(all(a != b for a, b in zip(path, path[1:])), 'Sub-EMU route')
    xs, ys = zip(*path)
    x, y = min(xs), min(ys)
    w, h = max(1, max(xs)-x), max(1, max(ys)-y)
    xfrm = el('xfrm')
    xfrm.extend([el('off', x=x, y=y), el('ext', cx=w, cy=h)])
    geom = el('custGeom')
    geom.extend([el(tag) for tag in ('avLst', 'gdLst', 'ahLst', 'cxnLst')])
    geom.append(el('rect', l='l', t='t', r='r', b='b'))
    paths = el('pathLst')
    line = el('path', w=w, h=h, fill='norm' if filled else 'none')
    for i, (px, py) in enumerate(path):
        command = el('lnTo' if i else 'moveTo')
        command.append(el('pt', x=px-x, y=py-y))
        line.append(command)
    if filled:
        area = sum(a*d-b*c for (a, b), (c, d) in zip(path, path[1:]+path[:1]))
        _require(area, 'Degenerate detail polygon')
        line.append(el('close'))
    paths.append(line)
    geom.append(paths)
    return xfrm, geom


def _payload(spec, ids):
    return json.dumps({'map': spec, 'ids': ids}, ensure_ascii=False, separators=(',', ':'))


def _destination(output):
    output = Path(output)
    _require(output.suffix.lower() == '.pptx' and not output.exists() and not output.is_symlink(),
             'Expected a new .pptx path')
    return output


def build_map(spec: dict, output: Path) -> dict:
    output = _destination(output)
    spec = _normalize(spec)
    scale = _scale(spec)
    canvas = Canvas(spec['width']*scale, spec['height']*scale)
    nodes = {n['id']: n for n in spec['nodes']}
    ids = {}
    for name, node in nodes.items():
        shape = canvas._shape(PRESETS[node['shape']], name, *(v*scale for v in node['box']))
        ids[name] = shape.shape_id
        paint(shape, node.get('fill', 'E7F0F4'))
        set_stroke(shape, node.get('stroke', '244350'), width=node.get('width_pt', 1.2))
        frame = shape.text_frame
        frame.text = node['label']
        frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.word_wrap = False
        for paragraph in frame.paragraphs:
            paragraph.alignment = PP_ALIGN.CENTER
            for run in paragraph.runs:
                run.font.size = Pt(node.get('font_pt', 14))
                run.font.name = 'Arial'
                run.font.color.rgb = RGBColor.from_string(node.get('text_color', '172930'))
        for detail in node.get('details', []):
            mark = canvas._shape(MSO_SHAPE.RECTANGLE, detail['id'], 0, 0, 1, 1)
            ids[detail['id']] = mark.shape_id
            mark._element.spPr[:] = _detail_geometry(node, detail, scale)
            paint(mark, detail.get('fill'))
            set_stroke(mark, detail.get('stroke', '244350'), width=detail.get('width_pt', 1.2))
            mark._element.spPr.append(el('effectLst'))
    boxes = _boxes(spec)
    for edge in spec['links']:
        # Attached cxnSp elements let Office reroute even explicit custGeom
        # paths: an entire U-shaped return can collapse to one reversed line.
        # Use an editable open freeform. The embedded map owns both port IDs.
        shape = canvas._shape(MSO_SHAPE.RECTANGLE, edge['id'], 0, 0, 1, 1)
        ids[edge['id']] = shape.shape_id
        shape._element.spPr[:] = _geometry(edge, boxes, U*scale)
        paint(shape, None)
        set_stroke(shape, edge.get('color', '244350'), width=edge.get('width_pt', 2),
                   tail=_arrow(edge), tail_width='lg', tail_length='lg')
        shape._element.spPr.append(el('effectLst'))
    ext = ET.SubElement(canvas.slide._element, f'{{{P}}}extLst')
    entry = ET.SubElement(ext, f'{{{P}}}ext', uri='urn:scientific-ppt-illustration:'+SCHEMA)
    ET.SubElement(entry, TAG).text = _payload(spec, ids)
    save(canvas.presentation, output, new=True)
    return {'map': spec, 'changed': list(ids)}


def _one(root, path):
    found = root.findall(path, NS)
    _require(len(found) == 1, f'Missing or ambiguous binding: {path}')
    return found[0]


def _signature(element):
    return element.tag, dict(element.attrib), tuple(map(_signature, element))


def _verify_path(style, expected_xfrm, expected_path):
    for path, expected in (('a:xfrm', expected_xfrm), ('a:custGeom/a:pathLst', expected_path[-1])):
        _require(_signature(_one(style, path)) == _signature(expected), 'Changed path geometry')
    _require(not style.findall('a:prstGeom', NS), 'Replaced path geometry')


def _verify_edge(shape, edge, boxes, unit):
    _require(shape.tag == f'{{{P}}}sp', 'Expected an editable route')
    # Recompute the absolute path from the bound nodes and their port names;
    # changing either endpoint, any bend or the line transform invalidates it.
    style = _one(shape, 'p:spPr')
    expected_xfrm, expected_path = _geometry(edge, boxes, unit)
    _verify_path(style, expected_xfrm, expected_path)
    for marker, tip in (('headEnd', 'none'), ('tailEnd', _arrow(edge))):
        markers = style.findall('a:ln/a:'+marker, NS)
        _require(len(markers) <= 1 and (markers[0].get('type') if markers else 'none') == tip,
                 'Changed arrow direction')


def _load(archive):
    if SLIDE not in archive.namelist():
        return None
    _require(archive.namelist().count(SLIDE) == 1 and archive.getinfo(SLIDE).file_size <= 16*1024*1024,
             "Need one unambiguous, bounded apparatus slide")
    root = xml(archive.read(SLIDE))
    if root.find('.//'+TAG) is None:
        return None
    entry = _one(root, 'p:extLst/p:ext/'+TAG)
    data = json.loads(entry.text or '')
    _fields(data, 'map ids')
    spec = _normalize(data['map'], stored=True)
    scale = _scale(spec)
    unit = U*scale
    presentation = xml(archive.read('ppt/presentation.xml'))
    from edit_native import _slide_order
    order = _slide_order(set(archive.namelist()), archive.read)
    _require(order and order[0] == (1, SLIDE) and len({p for _,p in order}) == len(order),
             'The mapped slide must still be first')
    for _, part in order[1:]:
        _require(archive.getinfo(part).file_size <= 16*1024*1024 and
                 xml(archive.read(part)).find('.//'+TAG) is None, 'Multiple apparatus maps: select one drawing')
    size = _one(presentation, 'p:sldSz')
    _require(all(size.get(key) == str(round(v*scale*U)) for key, v in zip(('cx', 'cy'), _limits(spec))),
             'Slide size no longer matches map')
    nodes = {n['id']: n for n in spec['nodes']}
    ids = data['ids']
    names = {e['id'] for e in spec['nodes'] + spec['links'] + _details(spec)}
    _require(isinstance(ids, dict) and ids.keys() == names
             and all(type(v) is int and v > 0 for v in ids.values()), 'Invalid map bindings')
    tree = _one(root, 'p:cSld/p:spTree')
    shapes = {}
    seen = set()
    for prop in tree.findall('.//p:cNvPr', NS):
        number, name = prop.get('id'), prop.get('name')
        _require(number and number not in seen, 'Duplicate or missing shape id')
        seen.add(number)
        if name in ids:
            shape = prop.getparent().getparent()
            _require(name not in shapes and number == str(ids[name]) and shape.getparent() is tree,
                     'Ambiguous, replaced or grouped shape')
            shapes[name] = shape
    _require(shapes.keys() == ids.keys(), 'Missing named shape')
    for name, node in nodes.items():
        shape = shapes[name]
        _require(shape.tag == f'{{{P}}}sp' and
                 _one(shape, 'p:spPr/a:prstGeom').get('prst') == node['shape']
                 and not shape.findall('p:spPr/a:custGeom', NS), 'Changed node preset')
        transform = _one(shape, 'p:spPr/a:xfrm')
        off, ext = _one(transform, 'a:off'), _one(transform, 'a:ext')
        x, y, w, h = [str(round(v*scale*U)) for v in node['box']]
        _require(not transform.attrib and dict(off.attrib) == {'x': x, 'y': y}
                 and dict(ext.attrib) == {'cx': w, 'cy': h}, 'Changed node geometry: '+name)
        for detail in node.get('details', []):
            mark = shapes[detail['id']]
            _require(mark.tag == f'{{{P}}}sp', 'Expected native detail')
            xfrm, geom = _detail_geometry(node, detail, scale)
            _verify_path(_one(mark, 'p:spPr'), xfrm, geom)
        # Text and paint belong to the editor. Resolve labels against visible runs,
        # not names cached before a manual relabeling.
        paragraphs = shape.findall('p:txBody/a:p', NS)
        node['label'] = '\n'.join(''.join(t.text or '' for t in p.findall('.//a:t', NS)) for p in paragraphs)
        _require(_text(node['label'], 1024), 'Invalid live label')
    boxes = _boxes(spec)
    for edge in spec['links']:
        _verify_edge(shapes[edge['id']], edge, boxes, unit)
    return spec, root, entry, ids, shapes


def read_map(source: Path) -> dict | None:
    with ZipFile(source) as archive:
        loaded = _load(archive)
        return loaded[0] if loaded else None


def _offsets(box, limits, dx, dy, direction):
    if direction is None:
        delta = tuple(0 if v is None else _num(v, -100000) for v in (dx, dy))
        _require(any(delta), 'Provide a nonzero offset or a direction')
        yield delta
        return
    _require(dx is dy is None and direction in ('left', 'right', 'up', 'down'),
             'Use one direction only, or explicit offsets')
    axis = int(direction in ('up', 'down'))
    sign = 1 if direction in ('right', 'down') else -1
    free = (limits[axis]-box[axis]-box[axis+2] if sign > 0 else box[axis])
    # Prefer a moderate displacement but allow jumping over a blocked interval.
    step = max(1, limits[axis]/100)
    desired = min(box[axis+2]*.6, limits[axis]*.12, free*.65)
    for amount in sorted((i*step for i in range(1, 101) if i*step < free-step),
                         key=lambda v: abs(v-desired)):
        yield (0, sign*amount) if axis else (sign*amount, 0)


def _plan(spec, name, dx, dy, direction):
    boxes, limits = _boxes(spec), _limits(spec)
    original = boxes.pop(name)
    attached, fixed = [], []
    for edge in spec['links']:
        (attached if name in (edge['from'], edge['to']) else fixed).append(edge)
    stable = [points(edge, boxes) for edge in fixed]
    original_vias = [edge['via'] for edge in attached]
    available = {**boxes, name:original}
    headroom = {edge['id']:dist(*points(edge, available)[-2:]) for edge in attached}
    for delta in _offsets(original, limits, dx, dy, direction):
        moved = [original[0]+delta[0], original[1]+delta[1], *original[2:]]
        margin = min(limits)*.012 if direction else 0
        if (any(moved[i] < 0 or moved[i]+moved[i+2] > limit for i, limit in enumerate(limits))
                or any(overlaps(moved, other, margin) for other in boxes.values())
                or any(hits(a, b, moved, margin) for path in stable for a, b in zip(path, path[1:]))):
            continue
        try:
            for edge, via in zip(attached, original_vias):
                edge['via'] = via
                current = {**boxes, name: moved}
                reroute(edge, current, limits, name)
                if direction and _arrow(edge) != 'none':
                    # The terminal leg must still have room for its arrowhead.
                    # Prefer moving less, not routing a turn through the arrow.
                    path = points(edge, current)
                    need = min(limits)*.036
                    if dist(*path[-2:])+1e-7 < min(need, headroom[edge['id']], edge.get('width_pt', 2)*7.5/_scale(spec)):
                        raise ValueError("Insufficient room for a visible arrowhead")
        except ValueError:
            if direction is None:
                raise
            continue
        original[:] = moved
        return delta, attached
    raise ValueError('No free position with the requested displacement')


def move_part(source: Path, output: Path, target: str, *, dx: float | None = None,
              dy: float | None = None, direction: str | None = None) -> dict:
    output = _destination(output)
    with ZipFile(source) as archive:
        loaded = _load(archive)
        _require(loaded and isinstance(target, str) and target.strip(), 'Missing map or target')
        spec, root, entry, ids, shapes = loaded
        matches = [n for n in spec['nodes'] if target in (n['id'], n['label'])]
        _require(len(matches) == 1, 'Unknown or ambiguous target')
        node = matches[0]
        name, unit = node['id'], U*_scale(spec)
        (dx, dy), attached = _plan(spec, name, dx, dy, direction)
        off = _one(shapes[name], 'p:spPr/a:xfrm/a:off')
        coords = {key: str(round(value*_scale(spec)*U)) for key, value in zip(('x', 'y'), node['box'])}
        _require(dict(off.attrib) != coords, 'Sub-EMU displacement')
        offset = {key: int(coords[key])-int(off.get(key)) for key in coords}
        off.attrib.update(coords)
        marks = [detail['id'] for detail in node.get('details', [])]
        for mark in marks:
            origin = _one(shapes[mark], 'p:spPr/a:xfrm/a:off')
            for key, delta in offset.items():
                origin.set(key, str(int(origin.get(key))+delta))
        boxes = _boxes(spec)
        for edge in attached:
            style = _one(shapes[edge['id']], 'p:spPr')
            xfrm, geom = _geometry(edge, boxes, unit)
            style.replace(_one(style, 'a:xfrm'), xfrm)
            old = _one(style, 'a:custGeom')
            old.replace(_one(old, 'a:pathLst'), geom[-1])
        entry.text = _payload(spec, ids)
        result = BytesIO()
        rewrite(archive, result, {SLIDE: serialize(root)})
    with output.open('xb') as stream:
        stream.write(result.getbuffer())
    rerouted = [e['id'] for e in attached]
    return {'target': name, 'dx': dx, 'dy': dy, 'rerouted': rerouted,
            'changed': [name, *marks, *rerouted], 'map': spec}
