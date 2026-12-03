# SPDX-License-Identifier: MIT
"""Build seven native material review slides and independently audit the PPTX.

Use a new --out-dir.  This generator never starts PowerPoint.  Its XML and
python-pptx checks verify structure and encoded values, not rendered appearance.
"""
import argparse
from dataclasses import asdict
import hashlib
from importlib.metadata import version
import json
from math import cos, hypot, isfinite, radians, sin
from pathlib import Path
import platform
import re
import sys
import time
import traceback
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from audit_pptx import audit
from material_compiler import (GeometryFrame, MaterialSpec, MaterialBudget,
                               MaterialCost, LayerPlan, prepare_materials, emit_material)
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx_primitives import Canvas
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_material import register_material_scene
from scientific_components import polyline
from lxml import etree
from material_cases import PAGE_SIZE, MATERIALS, GEOMETRIES, sample_cases, research_cases, scene_ir_case

NS = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'}
EMU_PER_PIXEL = 10160
PAGE_BUDGET = MaterialBudget(max_layers=220, max_shapes=240,
    max_path_commands=2400, max_gradient_stops=1600, max_texture_marks=180)
SOURCE_FILES = ('examples/build_material_benchmark.py', 'examples/material_cases.py',
    'scripts/material_compiler.py', 'scripts/scene_material.py',
    'scripts/pptx_primitives.py', 'scripts/scene_compiler.py',
    'scripts/scientific_components.py', 'scripts/audit_pptx.py',
    'assets/material-recipes-v1.json')
SCIENTIFIC_LIMITS = (
    'Original conceptual diagrams; coordinates, phase fractions, texture, transport arrows and radii are not measurements.',
    'Materials are native vector appearance approximations on caller-declared analytic frames, not PowerPoint PBR.',
    'cylinder_side is a front orthographic axial side band with no inferred end caps; sphere uses four continuous cubic spans.',
    'Light direction controls appearance in the declared frame; no ray-traced visibility, cast shadows or arbitrary three-dimensional recovery.',
    'Opacity multiplies individual layer coverage; overlapping material layers are not a group-transmittance model.',
    'Native gradient encoding is checked; renderer interpolation, actual texture quality, visual judgment and interactive edits require PowerPoint.',
)


def write_json(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def total_cost(plans):
    return {key: sum(getattr(plan.cost, key) for plan in plans)
            for key in MaterialCost.__dataclass_fields__}


def text(canvas, name, content, x, y, w=1100, h=30, size=13, color='4B6372'):
    return canvas.text(name, content, x, y, w, h, size, color)


def header(canvas, case):
    canvas.rect(case['id']+'-background', 0, 0, *PAGE_SIZE, case['background'])
    text(canvas, case['id']+'-title', case['title'], 40, 20, size=22, color='203C4E')
    text(canvas, case['id']+'-subtitle', case['subtitle'], 43, 64, w=1100, h=36, size=12)
    text(canvas, case['id']+'-scope', case['scope'], 43, 619, w=1110, h=42, size=10, color='627884')


def prepare_case(case):
    requests = tuple((GeometryFrame.from_record(row['frame']), MaterialSpec.from_record(row['material']))
                     for row in case['components'])
    return prepare_materials(requests, budget=PAGE_BUDGET)


def draw_case(canvas, case, plans):
    header(canvas, case)
    if case['type'] == 'samples':
        for col, label in enumerate(('PLANE', 'CYLINDER SIDE', 'SPHERE')):
            text(canvas, case['id']+'-column-'+str(col), label, 220+325*col, 115, 255, 28, 14, '294C60')
        for row, material in enumerate(MATERIALS):
            sample = case['components'][3*row]['material']
            text(canvas, case['id']+'-material-'+str(row), material, 40, 163+159*row, 170, 28, 14, '294C60')
            text(canvas, case['id']+'-rgb-'+str(row), '#'+sample['base_rgb'], 42, 191+159*row, 160, 20, 11)
            text(canvas, case['id']+'-opacity-'+str(row), f'layer opacity {sample["opacity"]}%',
                 42, 213+159*row, 165, 22, 10)
        text(canvas, case['id']+'-light', 'L = '+', '.join(f'{v:+.2f}' for v in case['light']),
             838, 91, 320, 22, 10)
    for row, plan in zip(case['components'], plans):
        emit_material(canvas, row['name'], plan)
    if case['type'] == 'concept':
        for row in case['labels']:
            polyline(canvas, case['id']+'-leader-'+row['name'], row['leader'], '5C7786', 1)
            text(canvas, case['id']+'-label-'+row['name'], row['text'], *row['at'], w=265, h=42, size=12)
        for row in case['arrows']:
            polyline(canvas, case['id']+'-arrow-'+row['name'], row['points'], row['color'], row['width'], arrow=True)
        for name, label, at, size in case['notes']:
            text(canvas, case['id']+'-'+name, label, *at, w=730, h=35, size=size)
    return {'id': case['id'], 'type': case['type'], 'title': case['title'],
        'background': case['background'], 'material_cost': total_cost(plans),
        'material_components': len(plans), 'aggregate_budget': asdict(PAGE_BUDGET),
        'relationships': case.get('relationships', []),
        'objects': [{'name': row['name'], 'frame': asdict(plan.frame), 'material': asdict(plan.spec),
                     'plan_sha256': plan.sha256} for row, plan in zip(case['components'], plans)]}


def verify_relationships(case):
    """Independent bounds/distance arithmetic for each conceptual contact."""
    objects = {row['name']: row for row in case['components']}
    checks = []
    for relation in case.get('relationships', []):
        a, b = (objects[relation[key]]['frame'] for key in ('a', 'b'))
        if relation['kind'] == 'sphere_tangency':
            distance = hypot(a['center'][0]-b['center'][0], a['center'][1]-b['center'][1])
            radius_sum = (a['size'][0]+b['size'][0])/2
            if abs(distance-radius_sum) > 1e-9:
                raise ValueError('declared particle tangency is not satisfied')
            checks.append({**relation, 'observed_distance': distance, 'radius_sum': radius_sum})
        else:
            interface = relation['interface_y']
            first = (a['center'][1]-a['size'][1]/2, a['center'][1]+a['size'][1]/2)
            second = (b['center'][1]-b['size'][1]/2, b['center'][1]+b['size'][1]/2)
            if min(abs(value-interface) for value in first) > 1e-9 or min(abs(value-interface) for value in second) > 1e-9:
                raise ValueError('declared interface does not touch both analytic frames')
            if abs(first[0]-second[1]) > 1e-9 and abs(first[1]-second[0]) > 1e-9:
                raise ValueError('declared contact frames overlap or are separated vertically')
            x_overlap = min(a['center'][0]+a['size'][0]/2, b['center'][0]+b['size'][0]/2)-max(
                a['center'][0]-a['size'][0]/2, b['center'][0]-b['size'][0]/2)
            if x_overlap <= 1e-9:
                raise ValueError('declared interface frames do not overlap horizontally')
            checks.append({**relation, 'observed_a_y': list(first), 'observed_b_y': list(second),
                           'observed_x_overlap': x_overlap})
    for label in case.get('labels', []):
        target = objects[label['target']]
        if target['material']['material'] != label['phase']:
            raise ValueError('phase label does not match target material: '+label['name'])
        frame = target['frame']; x, y = label['leader'][0]
        dx, dy = x-frame['center'][0], y-frame['center'][1]
        if frame['kind'] == 'sphere':
            inside = hypot(dx, dy) <= frame['size'][0]/2+1e-9
        else:
            theta = radians(frame.get('rotation_deg', 0))
            lx, ly = dx*cos(theta)+dy*sin(theta), -dx*sin(theta)+dy*cos(theta)
            inside = abs(lx) <= frame['size'][0]/2+1e-9 and abs(ly) <= frame['size'][1]/2+1e-9
        if not inside:
            raise ValueError('phase label leader does not start on its declared target: '+label['name'])
        checks.append({'kind': 'phase_label', 'label': label['name'], 'target': label['target'],
                       'declared_phase': label['phase'], 'observed_phase': target['material']['material'],
                       'leader_origin_on_target': True})
    return checks


def prepared_scene_plans(compiler, scene):
    plans = []
    def visit(node):
        if isinstance(node.geometry.payload, LayerPlan):
            plans.append((node.identity, node.geometry.payload))
        for child in node.children:
            visit(child)
    for node in compiler.prepare(scene)[3]:
        visit(node)
    return tuple(plans)


def verify_plan_stops(named_plans):
    """Independent range/order oracle before emission, without fill helpers."""
    checks = []
    for name, plan in named_plans:
        count = 0
        for layer in plan.layers:
            positions = [stop[0] for stop in layer.fill.stops]
            if (any(type(pos) not in (int, float) or not isfinite(pos) or not 0 <= pos <= 100 for pos in positions)
                    or positions != sorted(positions)
                    or (layer.fill.kind != 'solid' and len(positions) < 2)):
                raise ValueError('independent prepared-stop range/order oracle failed: '+name+' / '+layer.role)
            count += len(positions)
        checks.append({'name': name, 'layers_checked': len(plan.layers), 'stations_checked': count,
                       'range': [0, 100], 'order': 'nondecreasing'})
    return checks


def _native_identity(node):
    path = './p:nvGrpSpPr/p:cNvPr' if node.tag.rsplit('}', 1)[-1] == 'grpSp' else './p:nvSpPr/p:cNvPr'
    found = node.find(path, NS)
    if found is None:
        raise ValueError('native object lacks a direct identity')
    return found


def _encoded_fill(shape):
    """Decode direct DrawingML fill without using the compiler's fill helpers."""
    props = shape.find('p:spPr', NS)
    solids, gradients = props.findall('a:solidFill', NS), props.findall('a:gradFill', NS)
    if len(solids)+len(gradients) != 1:
        raise ValueError('material layer must have one explicit native fill')
    result = []
    if solids:
        entries = [(0, solids[0])]
        kind = 'solid'
    else:
        gradient = gradients[0]
        entries = [(int(node.get('pos'))/1000, node) for node in gradient.findall('a:gsLst/a:gs', NS)]
        kind = 'radial' if gradient.find('a:path', NS) is not None else 'linear'
        if len(entries) < 2 or any(not 0 <= row[0] <= 100 for row in entries):
            raise ValueError('invalid native gradient station positions')
        if any(left[0] > right[0] for left, right in zip(entries, entries[1:])):
            raise ValueError('native gradient stations are unordered')
    for pos, entry in entries:
        colors = entry.findall('a:srgbClr', NS)
        if len(colors) != 1 or not re.fullmatch('[0-9A-F]{6}', colors[0].get('val', '')):
            raise ValueError('material fill requires direct six-digit sRGB values')
        alpha = colors[0].findall('a:alpha', NS)
        if len(alpha) > 1:
            raise ValueError('ambiguous native alpha')
        opacity = int(alpha[0].get('val'))/1000 if alpha else 100
        if not 0 <= opacity <= 100:
            raise ValueError('native alpha out of bounds')
        result.append([pos, colors[0].get('val'), opacity])
    return kind, result


def _native_commands(shape):
    props = shape.find('p:spPr', NS)
    transform = props.find('a:xfrm', NS)
    if transform is None or any(transform.get(name) for name in ('rot', 'flipH', 'flipV')):
        raise ValueError('benchmark layer unexpectedly has a transform')
    off, extent = transform.find('a:off', NS), transform.find('a:ext', NS)
    ox, oy = (int(off.get(key))/EMU_PER_PIXEL for key in ('x', 'y'))
    width, height = (int(extent.get(key))/EMU_PER_PIXEL for key in ('cx', 'cy'))
    paths = props.findall('a:custGeom/a:pathLst/a:path', NS)
    if len(paths) != 1:
        raise ValueError('each material layer must have exactly one native custom path')
    path = paths[0]
    pw, ph = float(path.get('w')), float(path.get('h'))
    if min(pw, ph, width, height) <= 0:
        raise ValueError('degenerate encoded path extent')
    result = []
    operations = {'moveTo': 'M', 'lnTo': 'L', 'cubicBezTo': 'C', 'quadBezTo': 'Q', 'close': 'Z'}
    for command in path:
        op = operations.get(command.tag.rsplit('}', 1)[-1])
        if op is None:
            raise ValueError('unexpected path opcode')
        points = [coordinate for point in command.findall('a:pt', NS)
                  for coordinate in (ox+int(point.get('x'))*width/pw, oy+int(point.get('y'))*height/ph)]
        if any(not isfinite(v) for v in points):
            raise ValueError('nonfinite decoded path')
        result.append([op, *points])
    return result


def _gradient_geometry(shape, layer, plan):
    """Verify native field direction/focus, including an independent light oracle."""
    if layer.fill.kind == 'solid':
        return None
    fill = shape.find('p:spPr/a:gradFill', NS)
    if fill.get('rotWithShape') != '1':
        raise ValueError('material native gradient lost its declared shape orientation')
    if layer.fill.kind == 'linear':
        linear = fill.find('a:lin', NS)
        if linear is None or fill.find('a:path', NS) is not None or linear.get('scaled') != '0':
            raise ValueError('linear material gradient geometry is missing or ambiguous')
        expected_angle = round(layer.fill.angle % 360*60000)
        if int(linear.get('ang')) != expected_angle:
            raise ValueError('native gradient angle differs from the frozen field')
        if plan.frame.kind == 'cylinder_side' and layer.role in ('diffuse', 'specular'):
            if expected_angle != round(plan.frame.rotation_deg % 360*60000):
                raise ValueError('independent cylinder local-axis oracle failed')
        return {'kind': 'linear', 'angle_drawingml': int(linear.get('ang'))}
    path = fill.find('a:path', NS)
    focus = path.find('a:fillToRect', NS) if path is not None else None
    if path is None or path.get('path') != 'circle' or focus is None or fill.find('a:lin', NS) is not None:
        raise ValueError('radial material gradient geometry is missing or ambiguous')
    x, y = layer.fill.focus
    expected = dict(zip(('l', 't', 'r', 'b'), (round(x*100000), round(y*100000),
                                             round((1-x)*100000), round((1-y)*100000))))
    observed = {key: int(focus.get(key)) for key in expected}
    if observed != expected:
        raise ValueError('native radial focus differs from the frozen field')
    if plan.frame.kind == 'sphere' and layer.role == 'diffuse':
        lx, ly, lz = plan.spec.light_direction
        length = (lx*lx+ly*ly+lz*lz)**.5
        light_focus = (.5+.30*lx/length, .5+.30*ly/length)
        if abs(observed['l']/100000-light_focus[0]) > .0000051 or abs(observed['t']/100000-light_focus[1]) > .0000051:
            raise ValueError('independent sphere world-light focus oracle failed')
    return {'kind': 'radial', 'fill_to_rect': observed}


def _silhouette_oracle(frame):
    """Independent analytic formula; does not invoke material geometry code."""
    cx, cy = frame['center']; width, height = frame['size']
    if frame['kind'] == 'sphere':
        radius = width/2; k = .5522847498307936
        return [['M', cx+radius, cy],
            ['C', cx+radius, cy+k*radius, cx+k*radius, cy+radius, cx, cy+radius],
            ['C', cx-k*radius, cy+radius, cx-radius, cy+k*radius, cx-radius, cy],
            ['C', cx-radius, cy-k*radius, cx-k*radius, cy-radius, cx, cy-radius],
            ['C', cx+k*radius, cy-radius, cx+radius, cy-k*radius, cx+radius, cy], ['Z']]
    theta = radians(frame.get('rotation_deg', 0))
    points = []
    for x, y in ((-width/2, -height/2), (width/2, -height/2), (width/2, height/2), (-width/2, height/2)):
        points.append([cx+x*cos(theta)-y*sin(theta), cy+x*sin(theta)+y*cos(theta)])
    return [['M', *points[0]], *[['L', *point] for point in points[1:]], ['Z']]


def _compare_commands(actual, expected, tolerance=.0012):
    if len(actual) != len(expected):
        raise ValueError('encoded path command count differs')
    maximum = 0
    for a, b in zip(actual, expected):
        if a[0] != b[0] or len(a) != len(b):
            raise ValueError('encoded path command signature differs')
        maximum = max(maximum, *(abs(x-y) for x, y in zip(a[1:], b[1:])), 0)
    if maximum > tolerance:
        raise ValueError(f'encoded path coordinate error {maximum} exceeds {tolerance}')
    return maximum


def final_xml_oracle(path, page_plans, pages):
    """ZIP/XML + read-only python-pptx checks of the final artifact, not a plan echo."""
    result = {'method': 'independent final ZIP/XML arithmetic and python-pptx read-only reopen',
              'coordinate_tolerance_logical_px': .0012, 'pages': [],
              'rendered_pixels': 'not checked', 'powerpoint': 'not run'}
    with ZipFile(path) as package:
        if package.testzip() is not None:
            raise ValueError('ZIP CRC failed')
        members = package.namelist()
        media = [name for name in members if name.startswith('ppt/media/')]
        if media:
            raise ValueError('benchmark contains media')
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        xml = {name: etree.fromstring(package.read(name), parser)
               for name in members if name.endswith(('.xml', '.rels'))}
        if any(root.xpath('.//p:pic | .//a:blip | .//a:blipFill', namespaces=NS) for root in xml.values()):
            raise ValueError('benchmark contains picture objects or picture fills')
        for index, (plans, page) in enumerate(zip(page_plans, pages), 1):
            # Slide part numbering follows creation order: adapter first, then six direct pages.
            part_index = 1 if index == len(pages) else index+1
            root = xml[f'ppt/slides/slide{part_index}.xml']
            groups = {_native_identity(node).get('name'): node
                      for node in root.findall('p:cSld/p:spTree/p:grpSp', NS)}
            if len(groups) != len(plans):
                raise ValueError('unexpected material group count')
            objects = []
            for name, plan in plans:
                group = groups.get(name)
                if group is None:
                    raise ValueError('expected semantic material group missing: '+name)
                transform = group.find('p:grpSpPr/a:xfrm', NS)
                if transform is None:
                    raise ValueError('native material group transform missing')
                for direct, child, keys in (('off', 'chOff', ('x', 'y')), ('ext', 'chExt', ('cx', 'cy'))):
                    a, b = (transform.find('a:'+key, NS) for key in (direct, child))
                    if a is None or b is None or any(a.get(key) != b.get(key) for key in keys):
                        raise ValueError('benchmark must start with identity group transforms')
                layers = group.findall('p:sp', NS)
                if len(layers) != plan.cost.layers or group.findall('p:grpSp', NS):
                    raise ValueError('material descendants do not match frozen layer cost')
                observed_commands = observed_stops = observed_texture = 0
                role_counts = {}; encoded_layers = []; max_error = 0
                for sequence, (shape, layer) in enumerate(zip(layers, plan.layers)):
                    identity = _native_identity(shape)
                    info = json.loads(identity.get('descr', '{}'))
                    if info.get('kind') != 'native_material_layer' or info.get('role') != layer.role or info.get('plan_sha256') != plan.sha256:
                        raise ValueError('layer semantic role/hash mismatch')
                    if identity.get('name') != f'{name} / {layer.role}-{sequence:02d}':
                        raise ValueError('layer name/order mismatch')
                    kind, encoded_stops = _encoded_fill(shape)
                    gradient_geometry = _gradient_geometry(shape, layer, plan)
                    if kind != layer.fill.kind or len(encoded_stops) != len(layer.fill.stops):
                        raise ValueError('encoded fill type/station count differs from frozen plan')
                    for observed, frozen in zip(encoded_stops, layer.fill.stops):
                        if observed[1] != frozen[1] or abs(observed[0]-frozen[0]) > .000501 or abs(observed[2]-frozen[2]) > .000501:
                            raise ValueError('encoded RGB, alpha or stop station differs from frozen plan')
                    decoded = _native_commands(shape)
                    max_error = max(max_error, _compare_commands(decoded, layer.commands))
                    observed_commands += len(decoded)
                    observed_stops += len(encoded_stops) if kind != 'solid' else 0
                    observed_texture += layer.role == 'texture'
                    role_counts[layer.role] = role_counts.get(layer.role, 0)+1
                    if layer.role == 'base':
                        if kind != 'solid' or encoded_stops[0][1] != plan.spec.base_rgb or abs(encoded_stops[0][2]-plan.spec.opacity) > .000501:
                            raise ValueError('independent caller base RGB/opacity oracle failed')
                        max_error = max(max_error, _compare_commands(decoded, _silhouette_oracle(asdict(plan.frame))))
                    encoded_layers.append({'name': identity.get('name'), 'role': layer.role,
                        'fill_kind': kind, 'rgba_stops': encoded_stops, 'gradient_geometry': gradient_geometry,
                        'path_commands': len(decoded)})
                observed = {'layers': len(layers), 'shapes': len(layers)+1,
                    'path_commands': observed_commands, 'gradient_stops': observed_stops,
                    'texture_marks': observed_texture}
                if observed != asdict(plan.cost) or role_counts.get('base') != 1 or role_counts.get('diffuse') != 1:
                    raise ValueError('independent native costs or required roles failed')
                objects.append({'name': name, 'material': plan.spec.material, 'geometry': plan.frame.kind,
                    'plan_sha256': plan.sha256, 'observed_cost': observed, 'roles': role_counts,
                    'maximum_coordinate_error': max_error, 'encoded_layers': encoded_layers})
            counts = {'shapes': len(root.findall('.//p:sp', NS)),
                      'groups': len(root.findall('.//p:grpSp', NS)),
                      'custom_paths': len(root.findall('.//a:custGeom/a:pathLst/a:path', NS)),
                      'path_commands': sum(len(node) for node in root.findall('.//a:custGeom/a:pathLst/a:path', NS)),
                      'gradient_stops': len(root.findall('.//a:gradFill/a:gsLst/a:gs', NS))}
            result['pages'].append({'page': index, 'id': page['id'], 'part': f'ppt/slides/slide{part_index}.xml',
                                    'all_native_counts': counts, 'material_objects': objects})
        result['xml_members_parsed'] = len(xml)
        result['media_files'] = media
    presentation = Presentation(path)
    if len(presentation.slides) != 7:
        raise ValueError('benchmark must have exactly seven review slides')
    for slide, plans in zip(presentation.slides, page_plans):
        groups = {shape.name: shape for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.GROUP}
        if set(groups) != {name for name, _ in plans}:
            raise ValueError('read-only python-pptx semantic group inventory differs')
        for name, plan in plans:
            if len(groups[name].shapes) != plan.cost.layers:
                raise ValueError('read-only python-pptx descendants differ')
    result['python_pptx_reopen'] = 'passed; seven slides and expected native semantic groups'
    result['status'] = 'passed'
    return result


def calibration(pages, page_plans):
    checks = []
    for page_number in (1, 2, 3, 4, 5, 6, 7):
        names = [name for name, _ in page_plans[page_number-1]]
        target = names[2] if page_number <= 4 else names[0]
        plan = dict(page_plans[page_number-1])[target]
        base_index = next(index for index, layer in enumerate(plan.layers) if layer.role == 'base')
        checks.append({'page': page_number, 'id': pages[page_number-1]['id'],
            'move_group': target, 'move_delta_logical_px': [12, -6],
            'recolor_leaf': f'{target} / base-{base_index:02d}', 'suggested_rgb': 'E3A964',
            'observe': ['continuous silhouette and specular/edge layers', 'correct relative light direction',
                        'labels/contact relations legible', 'no opaque highlight rectangle or imported image'],
            'powerpoint_render': 'not run', 'visual_inspection': 'not run',
            'move_recolor_save_reopen': 'not run'})
    return {'status': 'not run', 'artifact': 'material-benchmark.pptx',
        'steps': ['Render the original deck in native PowerPoint to a new output directory.',
                  'Review all seven pages, especially 1↔2 and 3↔4 background pairs and opposite light signs.',
                  'Use a task-created copy; move each named material group and recolor only the named base layer.',
                  'Save to a new PPTX, close only the task copy, reopen that saved file and inspect the edits.',
                  'Audit the saved copy again; record renderer/version and actual edited object names.'],
        'checks': checks,
        'boundary': 'Changing a single base leaf is an editability probe; it does not recompute the other material layers or write back Scene IR.'}


def build(out):
    started = time.perf_counter()
    cases = [*sample_cases(), *research_cases()]
    scene = scene_ir_case()
    registry = register_material_scene(default_registry(), PreparedGeometry)
    compiler = SceneCompiler(registry=registry, max_shapes=700, max_path_commands=7000)
    adapter_started = time.perf_counter()
    adapter_plans = prepared_scene_plans(compiler, scene)
    adapter_stop_checks = verify_plan_stops(adapter_plans)
    compiled = compiler.compile(scene)
    adapter_elapsed = time.perf_counter()-adapter_started
    canvas = compiled.canvas
    pages = []; page_plans = []; plans_record = []; relationship_oracle = []; stop_oracle = []
    for case in cases:
        page_started = time.perf_counter()
        plans = prepare_case(case)
        stop_checks = verify_plan_stops(tuple((row['name'], plan) for row, plan in zip(case['components'], plans)))
        canvas.slide = canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
        page = draw_case(canvas, case, plans)
        page['page'] = len(pages)+1
        page['prepare_and_emit_seconds'] = time.perf_counter()-page_started
        page['source_parameters_sha256'] = hashlib.sha256(json.dumps(
            case, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        pages.append(page)
        page_plans.append(tuple((row['name'], plan) for row, plan in zip(case['components'], plans)))
        plans_record.append({'page': page['page'], 'id': case['id'],
            'components': [{'name': row['name'], 'sha256': plan.sha256, 'plan': plan.record()}
                           for row, plan in zip(case['components'], plans)]})
        relationship_oracle.append({'id': case['id'], 'checks': verify_relationships(case)})
        stop_oracle.append({'id': case['id'], 'checks': stop_checks})
    scene_page = {'page': 7, 'id': 'scene-ir-anchors', 'type': 'adapter',
        'title': 'Explicit Scene IR parameter and anchor adapter',
        'background': 'F8F8F4', 'material_components': len(adapter_plans),
        'material_cost': total_cost([plan for _, plan in adapter_plans]),
        'source_scene_sha256': compiled.source_sha256,
        'prepare_and_emit_seconds': adapter_elapsed,
        'layout_dependencies': compiled.record()['layout']['dependencies'],
        'objects': [{'name': name, 'frame': asdict(plan.frame), 'material': asdict(plan.spec),
                     'plan_sha256': plan.sha256} for name, plan in adapter_plans]}
    pages.append(scene_page); page_plans.append(adapter_plans)
    stop_oracle.append({'id': scene_page['id'], 'checks': adapter_stop_checks})
    plans_record.append({'page': 7, 'id': scene_page['id'],
        'components': [{'name': name, 'sha256': plan.sha256, 'plan': plan.record()} for name, plan in adapter_plans]})
    # The adapter's original slide becomes page seven without copying its objects or relationships.
    initial = canvas.presentation.slides._sldIdLst[0]
    canvas.presentation.slides._sldIdLst.remove(initial)
    canvas.presentation.slides._sldIdLst.append(initial)
    write_json(out/'parameters.json', {'schema_version': 1, 'cases': cases, 'adapter_scene': scene,
                                       'limits': SCIENTIFIC_LIMITS})
    write_json(out/'frozen-plans.json', {'schema_version': 1, 'pages': plans_record})
    write_json(out/'adapter.scene.json', scene)
    write_json(out/'adapter.compiled.json', compiled.record())
    write_json(out/'relationship-oracle.json', {'schema_version': 1, 'status': 'passed', 'cases': relationship_oracle})
    write_json(out/'plan-stop-oracle.json', {'schema_version': 1, 'status': 'passed',
        'method': 'Independent iteration over every prepared layer stop before emission; finite [0,100] and nondecreasing',
        'pages': stop_oracle})
    target = out/'material-benchmark.pptx'
    canvas.save(target)
    native_report = audit(target, require_native=True)
    write_json(out/'native-audit.json', native_report)
    if native_report['errors'] or native_report['warnings']:
        raise ValueError('native audit failed: '+json.dumps(native_report, ensure_ascii=False))
    oracle = final_xml_oracle(target, page_plans, pages)
    write_json(out/'drawingml-oracle.json', oracle)
    for page, observed in zip(pages, oracle['pages']):
        page['all_native_counts'] = observed['all_native_counts']
        page['powerpoint'] = {'render': 'not run', 'visual_inspection': 'not run',
                               'move_recolor_save_reopen': 'not run'}
    write_json(out/'powerpoint-calibration.json', calibration(pages, page_plans))
    source_shas = {name: file_sha(ROOT/name) for name in SOURCE_FILES}
    output_shas = {path.name: file_sha(path) for path in sorted(out.iterdir()) if path.is_file()}
    write_json(out/'benchmark-manifest.json', {'schema_version': 1,
        'generator': 'examples/build_material_benchmark.py', 'source_sha256': source_shas,
        'artifact': target.name, 'pptx_sha256': file_sha(target),
        'output_sha256_excluding_this_manifest': output_shas,
        'elapsed_seconds_before_manifest': time.perf_counter()-started,
        'runtime': {'executable': sys.executable, 'python': platform.python_version(),
                    'python_pptx': version('python-pptx'), 'lxml': version('lxml')},
        'pages': pages, 'total_material_components': sum(page['material_components'] for page in pages),
        'total_material_cost': {key: sum(page['material_cost'][key] for page in pages)
                                for key in MaterialCost.__dataclass_fields__},
        'native_audit': {'errors': 0, 'warnings': 0, 'media': 0},
        'drawingml_oracle': 'passed', 'relationship_oracle': 'passed',
        'prepared_stop_oracle': 'passed; every layer checked before emission',
        'powerpoint': 'not run', 'limits': SCIENTIFIC_LIMITS})
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    try:
        target = build(out)
    except BaseException as error:
        write_json(out/'failure.json', {'status': 'failed', 'error_type': type(error).__name__,
            'message': str(error), 'traceback': traceback.format_exc(), 'python': sys.executable,
            'command': [str(Path(__file__).resolve()), '--out-dir', str(out)],
            'reproduce': 'Rerun this command with a different, nonexistent output directory.',
            'source_sha256': {name: file_sha(ROOT/name) for name in SOURCE_FILES if (ROOT/name).exists()},
            'powerpoint': 'not run'})
        raise
    print(f'7 native slides, 4 sample matrices, 2 scientific compositions and 1 explicit adapter -> {target}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
