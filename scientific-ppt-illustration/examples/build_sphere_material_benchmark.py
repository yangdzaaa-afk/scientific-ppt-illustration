# SPDX-License-Identifier: MIT
"""Build strictly controlled native A/B spheres and complete research figures.

Use a new --out-dir. No PowerPoint process is started. Final ZIP/XML geometry,
normal-domain arithmetic and complete ink clearance are audited independently;
none of these checks is a rendered-image or interactive editing qualification.
"""
import argparse
from copy import deepcopy
from dataclasses import asdict, replace
import hashlib
from importlib.metadata import version
import json
from math import cos, fsum, hypot, isfinite, pi, sqrt
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from audit_pptx import audit
from font_metrics import measure_text, resolve_font
from material_compiler import GeometryFrame, MaterialSpec, emit_material, prepare_material
from pptx_primitives import Canvas, transform_path
from sphere_material import SphereFrame, SphereMaterial, emit_sphere, prepare_sphere
from sphere_material_cases import MATERIALS, atlas_cases, research_cases

N = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
     'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'}
U = 10160
SOURCE_FILES = ('examples/sphere_material_cases.py', 'examples/build_sphere_material_benchmark.py',
    'scripts/sphere_material.py', 'scripts/material_compiler.py', 'scripts/native_color_field.py',
    'scripts/scene_sphere_material.py',
    'scripts/pptx_primitives.py', 'scripts/curve_arrows.py', 'scripts/route_paths.py',
    'scripts/font_metrics.py', 'scripts/label_layout.py', 'scripts/audit_pptx.py',
    'assets/material-recipes-v1.json')
LIMITS = (
    'Original conceptual scenes; contacts, phase labels, parameters and arrows are caller-chosen diagram relations, not measured microstructure.',
    'Both methods are native vector appearance proxies, not PowerPoint PBR or measured optical materials.',
    'A and B share sphere diameter, default world view, world light, base RGB, roughness, specular strength, edge darkening, opacity, page and background.',
    'A retains its accepted recipe highlight_width; B derives its cap angle from roughness. Those method-specific controls are explicitly recorded, not claimed equivalent.',
    'A texture_strength and contact_strength are zero. Both methods have no cast shadow or inferred inter-object visibility.',
    'Publication cases uniformly scale page, sphere geometry, text positions and font sizes by .5; no sphere enlargement or font-only scaling.',
    'Saved XML, numerical samples and read-only python-pptx reopen do not qualify gradient interpolation, visual smoothness, PowerPoint pixels or interactive edits.',
    'Research figures require optional Shapely for the existing label and curve modules. Office explicitly reports omission if unavailable; it never falls back to unverified straight arrows.',
)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def unit(values):
    length = sqrt(fsum(v*v for v in values))
    if length <= 1e-12:
        raise ValueError('independent direction oracle has zero vector')
    return tuple(v/length for v in values)


def dot(a, b):
    return fsum(x*y for x, y in zip(a, b))


def cross(a, b):
    return a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]


def text_rows(case):
    scale = case['scale']
    rows = [dict(name='title', text=case['title'], position=[40*scale, 20*scale], size=21*scale, color='203C4E'),
            dict(name='subtitle', text=case['subtitle'], position=[42*scale, 64*scale], size=11*scale, color='486575')]
    if case['kind'] == 'atlas':
        rows.extend((dict(name='method-A', text='A  /  ACCEPTED MATERIAL COMPILER', position=[330*scale, 103*scale], size=11*scale, color='294653'),
                     dict(name='method-B', text='B  /  SHARED SPHERE NORMAL DOMAIN', position=[710*scale, 103*scale], size=11*scale, color='294653')))
        for index, recipe in enumerate(MATERIALS):
            y = (158+166*index)*scale
            rows.extend((dict(name='material-'+str(index), text=recipe['material'], position=[42*scale, y], size=14*scale, color='294653'),
                dict(name='rgb-'+str(index), text='#'+recipe['base_rgb'], position=[44*scale, y+30*scale], size=11*scale, color='486575'),
                dict(name='controls-'+str(index), text=f'rough = {case["configuration"]["roughness"]:.2f}  spec = {recipe["specular_strength"]:.2f}',
                     position=[44*scale, y+54*scale], size=10*scale, color='486575')))
        light = case['configuration']['light_direction']
        rows.append(dict(name='world-light', text='World L = ('+', '.join(f'{v:+.2f}' for v in light)+')  ·  view = (0, 0, 1)',
                         position=[42*scale, 606*scale], size=10*scale, color='486575'))
        rows.append(dict(name='scope', text='Visual proxies; inspect actual native PowerPoint render before judging smoothness or material quality.',
                         position=[42*scale, 638*scale], size=9*scale, color='627884'))
    else:
        rows.extend(case['labels'])
    return rows


def measured_rows(case, face):
    result = []
    for row in text_rows(case):
        metrics = measure_text(row['text'], face, size=row['size'], padding=(2, 2, 2, 2),
                               layout_margin=max(.5, case['scale']), leading=1.05)
        x, y = row['position']; w, h = metrics.box_size
        if x < 0 or y < 0 or x+w > case['page'][0] or y+h > case['page'][1]:
            raise AssertionError('measured text exceeds the declared page: '+row['name'])
        # Fixed measured frames are later checked with the existing label module.
        result.append({**row, 'frame': [x, y, x+w, y+h], 'metrics': metrics})
    return result


def emit_text(canvas, row):
    x0, y0, x1, y1 = row['frame']
    shape = canvas.text(row['name'], row['text'], x0, y0, x1-x0, y1-y0, row['size'], row['color'])
    frame = shape.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.word_wrap = False
    frame.auto_size = MSO_AUTO_SIZE.NONE
    return shape


def prepare_objects(case):
    result = []
    for row in case['spheres']:
        frame, material = row['frame'], row['material']
        started = time.perf_counter()
        if row['method'] == 'A':
            if frame['view_direction'] != [0, 0, 1] or frame['screen_right'] != [1, 0, 0]:
                raise ValueError('old compiler has no general world camera; this comparison requires the identical default view')
            plan = prepare_material(GeometryFrame('sphere', frame['center'], (2*frame['radius'],)*2),
                MaterialSpec(**material, texture_strength=0, contact_strength=0))
        else:
            plan = prepare_sphere(SphereFrame.from_record(frame), SphereMaterial.from_record(material))
        result.append({'declaration': row, 'plan': plan, 'prepare_seconds': time.perf_counter()-started})
    for row in case.get('planes', ()):
        started = time.perf_counter()
        plan = prepare_material(GeometryFrame('plane', row['center'], row['size']),
            MaterialSpec(**row['material'], texture_strength=0, contact_strength=0))
        result.append({'declaration': {**row, 'method': 'plane'}, 'plan': plan,
                       'prepare_seconds': time.perf_counter()-started})
    return result


def verify_pairs(case):
    if case['kind'] != 'atlas':
        return []
    pairs = {}
    for row in case['spheres']:
        pairs.setdefault(row['pair_id'], {})[row['method']] = row
    report = []
    for identity, pair in pairs.items():
        a, b = pair['A'], pair['B']
        shared_b = {key:value for key,value in b['material'].items() if key != 'specular_alpha_support_scale'}
        if (a['material'] != shared_b or a['frame']['radius'] != b['frame']['radius']
                or a['frame']['center'][1] != b['frame']['center'][1]
                or a['frame']['view_direction'] != b['frame']['view_direction']
                or a['frame']['screen_right'] != b['frame']['screen_right']):
            raise AssertionError('strict same-source comparison changed shared controls')
        delta = [v-u for u, v in zip(a['frame']['center'], b['frame']['center'])]
        if delta != case['alignment']['A_to_B_translation']:
            raise AssertionError('A/B alignment translation changed')
        report.append({'pair_id': identity, 'shared_material': a['material'], 'radius_px': a['frame']['radius'],
            'B_empirical_specular_alpha_support_scale':b['material'].get('specular_alpha_support_scale',1.0),
            'view_direction': a['frame']['view_direction'], 'screen_right': a['frame']['screen_right'],
            'A_to_B_translation_px': delta, 'background': case['background'], 'page_px': case['page'],
            'page_size_inches': [value/90 for value in case['page']], 'all_text_and_coordinate_scale': case['scale']})
    return report


def relationship_oracle(case):
    spheres = {row['name']: row for row in case['spheres']}
    planes = {row['name']: row for row in case.get('planes', ())}
    checks = []
    for relation in case.get('relationships', ()):
        if relation['kind'] == 'sphere_plane_contact':
            sphere, plane = spheres[relation['sphere']], planes[relation['plane']]
            bottom = sphere['frame']['center'][1]+sphere['frame']['radius']
            top = plane['center'][1]-plane['size'][1]/2
            residual = max(abs(bottom-relation['y']), abs(top-relation['y']))
            if abs(sphere['frame']['center'][0]-plane['center'][0])+sphere['frame']['radius'] > plane['size'][0]/2:
                raise AssertionError('declared supported sphere lies outside its support')
        else:
            upper, lower = planes[relation['upper']], planes[relation['lower']]
            bottom, top = upper['center'][1]+upper['size'][1]/2, lower['center'][1]-lower['size'][1]/2
            residual = max(abs(bottom-relation['y']), abs(top-relation['y']))
        if residual > 1e-9:
            raise AssertionError('independent declared-contact oracle failed')
        checks.append({**relation, 'contact_residual_px': residual})
    for leader in case.get('leaders', ()):
        x, y = leader['points'][0]
        if leader['target'] in spheres:
            frame = spheres[leader['target']]['frame']
            inside = hypot(x-frame['center'][0], y-frame['center'][1]) <= frame['radius']+1e-9
        else:
            plane = planes[leader['target']]
            inside = abs(x-plane['center'][0]) <= plane['size'][0]/2 and abs(y-plane['center'][1]) <= plane['size'][1]/2
        if not inside:
            raise AssertionError('semantic leader does not originate on its declared object')
        checks.append({'leader': leader['name'], 'declared_target': leader['target'], 'origin_on_target': True})
    return checks


def prepare_research(case, labels):
    from shapely.geometry import LineString
    from curve_arrows import ArrowPort, CurveArrowSpec, prepare_curve_arrow
    from label_layout import LabelSpec, layout_labels
    from planar_geometry import PolygonRegion
    from route_paths import NamedObstacle, RouteResult
    label_specs = tuple(LabelSpec(row['name'], 'text:'+row['name'], row['metrics'], tuple(row['position']),
                                 fixed_top_left=tuple(row['position'])) for row in labels)
    placed = layout_labels(label_specs, obstacles=(), canvas=case['page'], max_candidates=500, max_shapes=100)
    if placed.unplaced or any(p.violations for p in placed.placements):
        raise AssertionError(('fixed research label frames failed existing layout checks', placed))
    obstacles = []
    for row in labels:
        x0, y0, x1, y1 = row['frame']
        obstacles.append(NamedObstacle('text:'+row['name'], PolygonRegion(((x0,y0),(x1,y0),(x1,y1),(x0,y1)))))
    for row in case['leaders']:
        # Circumscribed buffer protects the entire round-cap ink footprint.
        region = LineString(row['points']).buffer(row['width']/2+.005, quad_segs=32)
        obstacles.append(NamedObstacle('leader:'+row['name'], PolygonRegion(tuple(region.exterior.coords)[:-1])))
    prepared = []
    for row in case['arrows']:
        points = tuple(tuple(p) for p in row['points'])
        length = fsum(hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(points, points[1:]))
        route = RouteResult(row['name'], row['source_id'], row['target_id'], points, length, len(points)-2,
                            None, len(points), 0, 0, 0, (), None, None, 'placed')
        source_direction = tuple(b-a for a, b in zip(points[0], points[1]))
        target_direction = tuple(b-a for a, b in zip(points[-2], points[-1]))
        forbidden = tuple((previous['declaration']['name'], previous['prepared'].centerline_samples,
                           previous['prepared'].width) for previous in prepared)
        spec = CurveArrowSpec(route, ArrowPort(points[0], source_direction), ArrowPort(points[-1], target_direction),
            obstacles=tuple(obstacles), width=row['width'], head_length=10, head_width=8,
            clearance=3, smoothing=3, curve_tolerance=.02, ink=row['ink'], forbidden_routes=forbidden)
        prepared.append({'declaration': row, 'prepared': prepare_curve_arrow(spec)})
    return prepared, {'method': 'font_metrics + pinned label_layout + curve_arrows complete text/leader ink obstacles',
        'font_boundaries': 'FreeType estimates, not PowerPoint glyph calibration',
        'labels': len(labels), 'leaders': len(case['leaders']), 'all_parameter_text_protected': True,
        'candidate_budget': placed.candidate_budget, 'candidates_examined': placed.candidates_examined,
        'curve_costs': {row['declaration']['name']: dict(row['prepared'].costs) for row in prepared}}


def identity(shape):
    tag = 'p:nvGrpSpPr/p:cNvPr' if shape.tag.rsplit('}',1)[-1] == 'grpSp' else 'p:nvSpPr/p:cNvPr'
    node = shape.find(tag, N)
    if node is None:
        raise AssertionError('native shape lacks direct identity')
    return node.get('name')


def native_commands(shape):
    props = shape.find('p:spPr', N)
    transform = props.find('a:xfrm', N)
    if any(transform.get(key) for key in ('rot', 'flipH', 'flipV')):
        raise AssertionError('benchmark contains unexpected local shape transform')
    off, ext = transform.find('a:off', N), transform.find('a:ext', N)
    origin = [int(off.get(key))/U for key in ('x','y')]
    size = [int(ext.get(key))/U for key in ('cx','cy')]
    paths = props.findall('a:custGeom/a:pathLst/a:path', N)
    if len(paths) != 1:
        raise AssertionError('one continuous native custom path required per layer')
    path = paths[0]; dimensions = [float(path.get(key)) for key in ('w','h')]
    if min(*size, *dimensions) <= 0:
        raise AssertionError('degenerate native path frame')
    commands = []
    for node in path:
        op = {'moveTo':'M','lnTo':'L','cubicBezTo':'C','quadBezTo':'Q','close':'Z'}.get(node.tag.rsplit('}',1)[-1])
        if op is None:
            raise AssertionError('unsupported native opcode')
        values = [origin[axis]+int(point.get(('x','y')[axis]))*size[axis]/dimensions[axis]
                  for point in node.findall('a:pt', N) for axis in (0,1)]
        commands.append((op, *values))
    return tuple(commands)


def dense_boundary(commands, panels=128):
    """Independent Bernstein evaluator, no production path or sphere helper."""
    points = []; current = start = None
    for op, *values in commands:
        pairs = tuple(zip(values[::2], values[1::2]))
        if op == 'M':
            current = start = pairs[0]; points.append(current)
        elif op == 'L':
            current = pairs[0]; points.append(current)
        elif op == 'C':
            controls = (current, *pairs)
            for index in range(1, panels+1):
                t = index/panels; u = 1-t
                points.append(tuple(u**3*controls[0][k]+3*u*u*t*controls[1][k]+3*u*t*t*controls[2][k]+t**3*controls[3][k] for k in (0,1)))
            current = pairs[-1]
        elif op == 'Q':
            raise AssertionError('sphere/curve benchmark unexpectedly emitted a quadratic')
        elif op == 'Z':
            if points[-1] != start:
                points.append(start)
            current = start
    return points


def fill_oracle(shape, layer):
    props = shape.find('p:spPr', N)
    gradients, solids = props.findall('a:gradFill', N), props.findall('a:solidFill', N)
    if len(gradients)+len(solids) != 1:
        raise AssertionError('layer must have exactly one explicit native fill')
    entries = gradients[0].findall('a:gsLst/a:gs', N) if gradients else solids
    rows = []
    for node in entries:
        colors = node.findall('a:srgbClr', N)
        if len(colors) != 1 or len(colors[0].get('val','')) != 6:
            raise AssertionError('layer fill must use one explicit RGB')
        rgb = colors[0].get('val'); int(rgb,16)
        alphas = colors[0].findall('a:alpha', N)
        if len(alphas)>1:
            raise AssertionError('ambiguous native alpha')
        alpha = int(alphas[0].get('val'))/1000 if alphas else 100
        position = int(node.get('pos'))/1000 if gradients else 0
        if not 0 <= alpha <= 100 or not 0 <= position <= 100:
            raise AssertionError('independent native alpha/stop range oracle failed')
        rows.append((position,rgb,alpha))
    if [r[0] for r in rows] != sorted(r[0] for r in rows) or len(rows) != len(layer.fill.stops):
        raise AssertionError('independent native stop count/order oracle failed')
    for actual, expected in zip(rows, layer.fill.stops):
        if actual[1] != expected[1] or abs(actual[0]-expected[0])>.00051 or abs(actual[2]-expected[2])>.00051:
            raise AssertionError('native fill differs from frozen layer values')
    if gradients:
        gradient = gradients[0]; linear = gradient.find('a:lin', N); radial = gradient.find('a:path', N)
        if layer.fill.kind == 'linear':
            if linear is None or radial is not None or int(linear.get('ang')) != round(layer.fill.angle%360*60000):
                raise AssertionError('native linear field orientation differs')
        else:
            focus = radial.find('a:fillToRect', N) if radial is not None else None
            expected_path = getattr(layer.fill,'path_mode','circle')
            if focus is None or linear is not None or radial.get('path') != expected_path:
                raise AssertionError('native radial field lost declared path domain/focus')
            expected = (layer.fill.focus[0], layer.fill.focus[1], 1-layer.fill.focus[0], 1-layer.fill.focus[1])
            if any(abs(int(focus.get(key))/100000-value)>.0000051 for key,value in zip(('l','t','r','b'),expected)):
                raise AssertionError('native radial focus differs')
    return len(rows) if gradients else 0


def source_and_cap_oracle(declaration, plan, encoded_layers):
    """Reconstruct world normals from final XML and caller source, not cap code."""
    frame, material = declaration['frame'], declaration['material']
    right, view = unit(frame['screen_right']), unit(frame['view_direction'])
    down = cross(view,right); light = unit(material['light_direction'])
    half = unit(tuple(l+v for l,v in zip(light,view)))
    threshold = cos((10+50*material['roughness'])*pi/180)
    source = plan.source
    for key, expected in (('right_world',right),('view_world',view),('down_world',down),('light_world',light),('half_world',half)):
        if max(abs(a-b) for a,b in zip(source[key],expected))>2e-12:
            raise AssertionError('independent world direction oracle failed: '+key)
    if abs(source['specular_threshold']-threshold)>2e-12:
        raise AssertionError('roughness-to-cap-angle source oracle failed')
    for row in source['diffuse_samples']:
        n = row['normal_screen']; lw = tuple(dot(light,axis) for axis in (right,down,view))
        if abs(fsum(v*v for v in n)-1)>2e-12 or abs(row['lambert']-max(0,dot(n,lw)))>2e-12:
            raise AssertionError('independent source normal/Lambert direction oracle failed')
    result = {'normalized_world_light':light, 'normalized_world_view':view, 'half_world':half,
              'roughness_angle_degrees':10+50*material['roughness'], 'threshold':threshold,
              'source_diffuse_normal_samples':len(source['diffuse_samples']), 'specular_boundary_samples':0,
              'max_cap_boundary_residual':0, 'max_disk_radius_excess':0,
              'method':'final native path + independent Bernstein sampling and visible-sphere normal reconstruction'}
    cx, cy = frame['center']; radius = frame['radius']
    for role, commands in encoded_layers:
        samples = dense_boundary(commands)
        radial_excess = max(max(0,hypot(x-cx,y-cy)/radius-1) for x,y in samples)
        result['max_disk_radius_excess'] = max(result['max_disk_radius_excess'],radial_excess)
        if radial_excess > .0015/radius+2e-7:
            raise AssertionError('saved native material boundary escapes declared sphere')
        if role != 'specular':
            continue
        residuals = []
        for x,y in samples:
            nx,ny = (x-cx)/radius,(y-cy)/radius
            r2 = nx*nx+ny*ny; nz = sqrt(max(0,1-r2))
            normal = tuple(nx*a+ny*b+nz*c for a,b,c in zip(right,down,view))
            cap_residual = abs(dot(normal,half)-threshold)
            # A clipped cap boundary consists of its small circle OR sphere limb.
            residuals.append(min(cap_residual,abs(r2-1)))
        maximum = max(residuals)
        if maximum > .003:
            raise AssertionError(('saved highlight boundary violates independent cap/limb oracle',maximum))
        result['specular_boundary_samples'] += len(samples)
        result['max_cap_boundary_residual'] = maximum
    return result


def saved_text_frame(shape):
    transform = shape.find('p:spPr/a:xfrm', N)
    origin, size = transform.find('a:off',N), transform.find('a:ext',N)
    x,y = (int(origin.get(k))/U for k in ('x','y'))
    w,h = (int(size.get(k))/U for k in ('cx','cy'))
    return x,y,x+w,y+h


def ink_oracle(root, case, arrows):
    from shapely.geometry import LineString, Polygon, box
    shapes = {identity(s):s for s in root.findall('.//p:sp',N)}
    texts = {name:box(*saved_text_frame(s)) for name,s in shapes.items()
             if any((node.text or '') for node in s.findall('p:txBody/a:p/a:r/a:t',N))}
    obstacles = dict(texts)
    leader_checks = []
    for row in case['leaders']:
        shape = shapes[row['name']]; points = dense_boundary(native_commands(shape))
        width = int(shape.find('p:spPr/a:ln',N).get('w'))/U
        footprint = LineString(points).buffer(width/2,quad_segs=64)
        gaps = {name:footprint.distance(region) for name,region in texts.items()}
        if min(gaps.values()) < 1.99:
            raise AssertionError(('saved complete leader ink invades a text frame',row['name'],gaps))
        leader_checks.append({'leader':row['name'],'all_text_frames_checked':len(texts),
                              'minimum_saved_ink_gap_px':min(gaps.values())})
        obstacles[row['name']] = footprint
    checks = []; previous = {}
    for row in arrows:
        name = row['declaration']['name']; shaft = shapes[name+' / shaft']; head = shapes[name+' / arrowhead']
        points = dense_boundary(native_commands(shaft),panels=2048)
        width = int(shaft.find('p:spPr/a:ln',N).get('w'))/U
        ink = LineString(points).buffer(width/2,quad_segs=64).union(Polygon(dense_boundary(native_commands(head))))
        gaps = {key:ink.distance(region) for key,region in {**obstacles,**previous}.items()}
        if min(gaps.values()) < 2.99:
            raise AssertionError(('saved complete curve ink invades text/leader/previous arrow clearance',name,gaps))
        checks.append({'arrow':name,'all_final_text_frames_checked':len(texts),'all_complete_leaders_checked':len(case['leaders']),
                       'sample_panels_per_cubic':2048,'minimum_saved_ink_gap_px':min(gaps.values()),'gaps_px':gaps})
        previous[name] = ink
    return {'all_parameter_and_label_frames_included':True,'required_clearance_px':3,'arrows':checks,
            'leaders':leader_checks,'leader_to_text_required_clearance_px':2,
            'method':'actual saved XML shaft stroke+head vs actual text frames and full leader stroke footprints; finite dense cubic sampling'}


def final_oracle(path, objects, case, arrows):
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise AssertionError('ZIP CRC failed')
        members = archive.namelist()
        if any(m.startswith('ppt/media/') for m in members):
            raise AssertionError('native benchmark acquired media')
        parser = etree.XMLParser(resolve_entities=False,no_network=True)
        xml = [etree.fromstring(archive.read(m),parser) for m in members if m.endswith(('.xml','.rels'))]
        if any(r.xpath('.//p:pic | .//a:blip | .//a:blipFill',namespaces=N) for r in xml):
            raise AssertionError('native benchmark contains raster/picture fill')
        root = etree.fromstring(archive.read('ppt/slides/slide1.xml'),parser)
    groups = {identity(g):g for g in root.findall('.//p:grpSp',N)}
    records = []
    for row in objects:
        declaration, plan = row['declaration'], row['plan']; name = declaration['name']
        group = groups[name]; children = group.findall('p:sp',N)
        transform = group.find('p:grpSpPr/a:xfrm',N)
        # Grouping must preserve absolute child coordinates; never ignore scaling.
        if any(transform.get(k) for k in ('rot','flipH','flipV')):
            raise AssertionError('material group acquired a transform')
        for a,b in (('off','chOff'),('ext','chExt')):
            if dict(transform.find('a:'+a,N).attrib) != dict(transform.find('a:'+b,N).attrib):
                raise AssertionError('material group coordinate system no longer equals page coordinates')
        if len(children) != len(plan.layers):
            raise AssertionError('saved semantic material roles differ')
        layers = []; stops = 0; commands = 0
        for shape,layer in zip(children,plan.layers):
            actual = native_commands(shape)
            if len(actual) != len(layer.commands) or any(a[0]!=b[0] for a,b in zip(actual,layer.commands)):
                raise AssertionError('native material path signature differs')
            error = max((abs(a-b) for actual_row,expected_row in zip(actual,layer.commands) for a,b in zip(actual_row[1:],expected_row[1:])),default=0)
            if error>.0012:
                raise AssertionError('native material coordinate quantization exceeded benchmark allowance')
            stops += fill_oracle(shape,layer); commands += len(actual)
            if declaration['method']=='B' and layer.role=='specular':
                gradient_path=shape.find('p:spPr/a:gradFill/a:path',N)
                stations=shape.findall('p:spPr/a:gradFill/a:gsLst/a:gs',N)
                terminal=stations[-1]
                alpha=terminal.find('a:srgbClr/a:alpha',N)
                if (gradient_path is None or gradient_path.get('path')!='shape' or int(terminal.get('pos'))!=100000
                        or alpha is None or int(alpha.get('val'))!=0):
                    raise AssertionError('specular actual-contour terminal zero-alpha contract failed')
            layers.append((layer.role,actual))
        record = {'name':name,'method':declaration['method'],'native_shapes_including_group':len(children)+1,
                  'native_path_commands':commands,'native_gradient_stops':stops,'editable_roles':[layer.role for layer in plan.layers]}
        if declaration['method'] == 'B':
            record['source_normal_and_highlight_boundary_oracle'] = source_and_cap_oracle(declaration,plan,layers)
        records.append(record)
    reopened = Presentation(path)
    if len(reopened.slides) != 1:
        raise AssertionError('benchmark artifact must have one native slide')
    all_native_counts = {'shapes':len(root.findall('.//p:sp',N))+len(root.findall('.//p:grpSp',N)),
        'leaf_shapes':len(root.findall('.//p:sp',N)),'groups':len(root.findall('.//p:grpSp',N)),
        'path_commands':sum(len(path) for path in root.findall('.//a:custGeom/a:pathLst/a:path',N)),
        'gradient_stops':len(root.findall('.//a:gradFill/a:gsLst/a:gs',N))}
    result = {'objects':records,'all_native_counts':all_native_counts,'xml_members_parsed':len(xml),'no_media_or_picture_fills':True,
              'read_only_python_pptx_reopen':'passed','PowerPoint_render':'not run','PowerPoint_edit':'not run'}
    if case['kind'] == 'research':
        result['complete_ink_protection'] = ink_oracle(root,case,arrows)
    return result


def build_one(stage, case, face):
    started = time.perf_counter(); labels = measured_rows(case,face)
    objects = prepare_objects(case); pairs = verify_pairs(case); relations = relationship_oracle(case)
    arrows, protection = (prepare_research(case,labels) if case['kind']=='research' else ([],None))
    canvas = Canvas(*case['page'])
    canvas.rect(case['id']+'-background',0,0,*case['page'],case['background'])
    # Planes precede spheres, preserving the explicitly chosen scene occlusion.
    for row in sorted(objects,key=lambda value:value['declaration']['method']!='plane'):
        emit_started = time.perf_counter()
        if row['declaration']['method']=='B':
            emit_sphere(canvas,row['declaration']['name'],row['plan'])
        else:
            emit_material(canvas,row['declaration']['name'],row['plan'])
        row['emit_seconds'] = time.perf_counter()-emit_started
    for row in case.get('leaders',()):
        canvas.path(row['name'],(('M',*row['points'][0]),*(('L',*p) for p in row['points'][1:])),None,'627E8A',row['width'])
    if arrows:
        from curve_arrows import emit_curve_arrow
        for row in arrows:
            emit_curve_arrow(canvas,row['prepared'],name=row['declaration']['name'])
    for row in labels:
        emit_text(canvas,row)
    path = stage/(case['id']+'.pptx'); canvas.save(path)
    structure = audit(path,require_native=True)
    if structure['errors'] or structure['warnings'] or structure['media_files']:
        raise AssertionError(('native audit failed',structure))
    final = final_oracle(path,objects,case,arrows)
    final_objects = {row['name']:row for row in final['objects']}
    plan_records = []
    for row in objects:
        declaration,plan = row['declaration'],row['plan']
        record = {'name':declaration['name'],'method':declaration['method'],'plan_sha256':plan.sha256,
                  'cost':asdict(plan.cost),'prepare_seconds':row['prepare_seconds'],'emit_seconds':row['emit_seconds'],
                  'editable_roles':[layer.role for layer in plan.layers],'plan':plan.record()}
        record['saved_native_cost'] = {key:final_objects[declaration['name']][key]
            for key in ('native_shapes_including_group','native_path_commands','native_gradient_stops')}
        if declaration['method']=='A':
            record['method_specific_highlight_width'] = plan.spec.highlight_width
            record['texture_strength'] = plan.spec.texture_strength
            record['contact_strength'] = plan.spec.contact_strength
        plan_records.append(record)
    params = {'case':case,'strict_pairs':pairs,'relationships_independent_arithmetic':relations,
        'plans':plan_records,'font':asdict(face),'text':[{key:value for key,value in row.items() if key!='metrics'}|{
            'font_sha256':row['metrics'].font_sha256,'metrics_source':row['metrics'].source} for row in labels],
        'label_and_curve_protection':protection,'final_native_xml_oracle':final,'limits':LIMITS}
    write(stage/(case['id']+'-parameters.json'),params)
    target = next(row for row in objects if row['declaration']['method']=='B')
    base_index = next(i for i,layer in enumerate(target['plan'].layers) if layer.role=='base')
    return {'id':case['id'],'kind':case['kind'],'pptx':path.name,'sha256':sha(path),'bytes':path.stat().st_size,
        'parameters':case['id']+'-parameters.json','parameters_sha256':sha(stage/(case['id']+'-parameters.json')),
        'elapsed_seconds':time.perf_counter()-started,'native_audit':{'errors':0,'warnings':0,'media':0},
        'material_objects':[{key:value for key,value in row.items() if key!='plan'} for row in plan_records],
        'strict_pair_count':len(pairs),'final_native_xml_oracle':final,
        'PowerPoint':{'render':'not run','visual_inspection':'not run','move_save_reopen':'not run',
            'move_group':target['declaration']['name'],'move_delta_logical_px':[10,-6],
            'recolor_leaf':target['declaration']['name']+f' / base-{base_index:02d}','recolor_rgb':'E3A964',
            'observe':['continuous sphere silhouette','light-coordinated highlight extent','no opaque cap rectangle',
                       'A/B identical scale/background','parameter text and full leaders remain clear']}}


def build(out_dir, *, require_research=False, specular_alpha_support_scale=1.0):
    requested = Path(out_dir).expanduser().absolute()
    if requested.is_symlink() or requested.exists():
        raise FileExistsError('benchmark output directory already exists')
    out = requested.resolve()
    source_before = {name:sha(ROOT/name) for name in SOURCE_FILES}
    face = resolve_font('Arial'); cases = list(atlas_cases()); omissions = []
    try:
        import shapely
    except ImportError:
        if require_research:
            raise ImportError('--require-research needs the verified geometry interpreter with Shapely')
        omissions = [{'id':case['id'],'status':'omitted','reason':'optional Shapely unavailable in this interpreter; existing curve/label modules require geometry runtime; no fallback emitted'}
                     for case in research_cases()]
    else:
        cases.extend(research_cases())
    specular_alpha_support_scale = SphereMaterial('metal','8F9EAF',
        specular_alpha_support_scale=specular_alpha_support_scale).specular_alpha_support_scale
    for case in cases:
        for row in case['spheres']:
            if row['method']=='B':
                row['material']['specular_alpha_support_scale']=specular_alpha_support_scale
    out.parent.mkdir(parents=True,exist_ok=True)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='sphere-benchmark-',dir=out.parent) as temporary:
        stage = Path(temporary)
        artifacts = [build_one(stage,case,face) for case in cases]
        source_after = {name:sha(ROOT/name) for name in SOURCE_FILES}
        if source_before != source_after:
            raise RuntimeError('benchmark source changed while preparing artifacts; no final output published')
        manifest = {'schema_version':1,'id':'sphere-material-same-source-ab-r10','source_sha256':source_before,
            'B_empirical_specular_alpha_support_scale':specular_alpha_support_scale,
            'runtime':{'python':sys.version,'executable':sys.executable,'platform':platform.platform(),
                       'python-pptx':version('python-pptx'),'lxml':version('lxml'),
                       'Shapely':getattr(sys.modules.get('shapely'),'__version__','unavailable')},
            'artifacts':artifacts,'omissions':omissions,'elapsed_seconds':time.perf_counter()-started,
            'PowerPoint_status':'not run','limits':LIMITS,
            'render_and_edit_protocol':['Use native PowerPoint to render every PPTX to a new directory and inspect the actual PNGs.',
                'Compare A left and B right at the same relative sphere center; compare both backgrounds and both roughness/light configurations.',
                'Open a task-created copy, move the named B group, save to a new PPTX, close only that copy and independently reopen.',
                'Optionally recolor the named base leaf only; this editability probe does not recompute the other material layers.',
                'Audit the saved file and record the actual renderer/version, edited names and preview hashes.']}
        write(stage/'manifest.json',manifest)
        # Reserve a new destination atomically, then publish only task-owned files.
        # A failed write removes this newly reserved destination, never an input.
        out.mkdir(exist_ok=False)
        reserved = out.stat()
        published = {}
        try:
            for path in stage.iterdir():
                os.link(path,out/path.name)
                published[path.name] = path.stat()
        except BaseException:
            # Only clean the directory and exact linked files owned by this
            # transaction. A concurrent replacement belongs to its writer.
            try:
                current = out.lstat()
                same_directory = (current.st_dev,current.st_ino) == (reserved.st_dev,reserved.st_ino)
                if same_directory:
                    for name, expected in published.items():
                        target = out/name
                        try:
                            actual = target.lstat()
                            if (actual.st_dev,actual.st_ino) == (expected.st_dev,expected.st_ino):
                                target.unlink()
                        except FileNotFoundError:
                            pass
                    try:
                        out.rmdir()
                    except OSError:
                        pass
            except FileNotFoundError:
                pass
            raise
    return manifest


def build_review_probes(out_dir, *, fade_candidates=False):
    """Narrow native diagnostics; no assertion of rendered smoothness.

    Circle versus shape uses the identical current source, cap commands and
    stop RGBA. Only a:path@path changes in the explicitly marked circle probe.
    This separates fill-domain behavior from the diffuse continuity correction.
    """
    out=Path(out_dir).expanduser().absolute()
    if out.is_symlink() or out.exists():
        raise FileExistsError('review probe directory already exists')
    sources={name:sha(ROOT/name) for name in SOURCE_FILES}
    out.parent.mkdir(parents=True,exist_ok=True)
    started=time.perf_counter();records=[]
    with tempfile.TemporaryDirectory(prefix='sphere-review-',dir=out.parent) as temp:
        stage=Path(temp)
        if fade_candidates:
            return _build_fade_probes(stage,out,sources,started)
        canvas=Canvas(1200,675)
        canvas.text('title','Axial continuity / same material, view and radius',35,20,1130,35,20)
        lights=(('Axial',(0,0,1)),('Epsilon X',(1e-8,0,1)),('Epsilon Y',(0,1e-8,1)),
                ('Small X',(1e-4,0,1)),('Small Y',(0,1e-4,1)))
        plans=[]
        for i,(label,light) in enumerate(lights):
            frame=SphereFrame((140+225*i,240),70)
            material=SphereMaterial('metal','476B86',light_direction=light,specular_strength=0,edge_darkening=0)
            plan=prepare_sphere(frame,material)
            emit_sphere(canvas,label,plan)
            canvas.text(label+' label',label,70+225*i,340,205,30,14)
            plans.append({'name':label,'plan':plan.record(),'sha256':plan.sha256})
        canvas.text('state','specular = 0; rim = 0; same source-over base. Directional alpha tends continuously to zero.',35,410,1130,60,13)
        path=stage/'axial-continuity.pptx';canvas.save(path)
        audit_result=audit(path,require_native=True)
        if audit_result['errors'] or audit_result['warnings'] or audit_result['media_files']:
            raise AssertionError('axial review probe failed native audit')
        records.append({'file':path.name,'sha256':sha(path),'plans':plans,'audit':audit_result,
                        'PowerPoint':'not run','observe':'Axial and epsilon X/Y must not retain direction-specific finite contrast.'})
        for config,background in (({'id':'left-gloss','light':(-.65,-.55,1),'roughness':.15},'FFFFFF'),
                                  ({'id':'right-broad','light':(.9,-.2,.55),'roughness':.70},'DFEAF0')):
            canvas=Canvas(1200,675);canvas.rect('background',0,0,1200,675,background)
            canvas.text('title','Same cap / only circle versus shape fill domain changes',35,20,1130,35,20)
            for x,title in ((370,'circle fill / complete sphere'),(700,'shape fill / complete sphere'),(1030,'shape fill / isolated cap')):
                canvas.text(title,title,x-145,75,290,40,11)
            probes=[]
            for row,recipe in enumerate(MATERIALS):
                canvas.text(recipe['material'],recipe['material'],25,165+166*row,190,35,13)
                aligned=[]
                for column,x in enumerate((370,700,1030)):
                    frame=SphereFrame((x,197+166*row),62)
                    material=SphereMaterial(**recipe,roughness=config['roughness'],light_direction=config['light'])
                    plan=prepare_sphere(frame,material);name=f'{recipe["material"]}-'+('circle','shape','isolated')[column]
                    if column<2:
                        group=emit_sphere(canvas,name,plan)
                        spec=next(s for s in group.shapes if ' / specular-' in s.name)
                        if column==0:
                            spec._element.xpath('./p:spPr/a:gradFill/a:path')[0].set('path','circle')
                            spec._element.xpath('./p:nvSpPr/p:cNvPr')[0].set('descr',json.dumps({
                                'kind':'explicit_review_probe_override','only_override':'a:path@path=circle',
                                'source_plan_sha256':plan.sha256,'PowerPoint':'not run'}))
                    else:
                        canvas.rect(name+' backing',x-78,197+166*row-78,156,156,'647480')
                        layer=next(layer for layer in plan.layers if layer.role=='specular')
                        spec=canvas.path(name,layer.commands,layer.fill.native())
                        spec._element.xpath('./p:spPr/a:gradFill/a:path')[0].set('path','shape')
                    layer=next(layer for layer in plan.layers if layer.role=='specular')
                    # Read the saved native data below; declare only the one
                    # fill-domain override rather than a valid old/new plan.
                    normalized=tuple((r[0],*(v-frame.center[(i-1)%2] for i,v in enumerate(r[1:],1))) for r in layer.commands)
                    aligned.append(normalized)
                    probes.append({'name':name,'source_plan':plan.record(),'source_plan_sha256':plan.sha256,
                                   'fill_domain':('circle' if column==0 else 'shape'),
                                   'only_fill_domain_override':column==0,'isolated_specular':column==2,
                                   'cap_normalized_commands':normalized,'rgba_stops':layer.fill.stops})
                if aligned[0]!=aligned[1] or aligned[0]!=aligned[2]:
                    # Absolute-coordinate subtraction has sub-ulp cancellation;
                    # assert the actual source geometry within 1e-10px.
                    if any(abs(a-b)>1e-10 for pair in zip(aligned,aligned[1:])
                           for ra,rb in zip(*pair) for a,b in zip(ra[1:],rb[1:])):
                        raise AssertionError('fill-domain probe changed cap geometry')
            canvas.text('scope','Same sphere radius 62, material/base/roughness/light/opacity and cap. Isolated cap uses a dark backing only.',35,615,1130,40,11)
            path=stage/('highlight-domain-'+config['id']+'.pptx');canvas.save(path)
            report=audit(path,require_native=True)
            if report['errors'] or report['warnings'] or report['media_files']:
                raise AssertionError('highlight review probe failed native audit')
            with ZipFile(path) as archive:
                root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
                shape_modes=[n.get('path') for n in root.findall('.//a:gradFill/a:path',N)]
                if shape_modes.count('shape')!=6:
                    raise AssertionError('review probe lost shape-domain fills')
            records.append({'file':path.name,'sha256':sha(path),'configuration':config,'background':background,
                            'probes':probes,'audit':report,'PowerPoint':'not run',
                            'observe':'Actual-contour shape fill must reach terminal zero alpha at the cap outline; inspect real render for remaining edge or banding.'})
        if {name:sha(ROOT/name) for name in SOURCE_FILES}!=sources:
            raise RuntimeError('probe source changed; no output published')
        manifest={'schema_version':1,'kind':'sphere-review-probes','source_sha256':sources,
                  'artifacts':records,'omissions':[],'elapsed_seconds':time.perf_counter()-started,'PowerPoint':'not run'}
        write(stage/'manifest.json',manifest)
        out.mkdir(exist_ok=False);reserved=out.stat();published={}
        try:
            for path in stage.iterdir():
                os.link(path,out/path.name);published[path.name]=path.stat()
        except BaseException:
            try:
                current=out.lstat()
                if (current.st_dev,current.st_ino)==(reserved.st_dev,reserved.st_ino):
                    for name,expected in published.items():
                        target=out/name
                        try:
                            actual=target.lstat()
                            if (actual.st_dev,actual.st_ino)==(expected.st_dev,expected.st_ino):target.unlink()
                        except FileNotFoundError:pass
                    try:out.rmdir()
                    except OSError:pass
            except FileNotFoundError:pass
            raise
    return manifest


def _build_fade_probes(stage,out,sources,started):
    """Preserve failed v2 and test one fill/effect variable at a time."""
    from advanced_drawingml import set_effects
    records=[]
    canvas=Canvas(1200,675);canvas.rect('background',0,0,1200,675,'DFEAF0')
    canvas.text('title','Native path gradient / locate color and alpha endpoints',30,20,1140,35,19)
    probes=[]
    for row,(kind,stops) in enumerate((('opaque red0 blue100',((0,'FF0000',100),(100,'0000FF',100))),
                                      ('white opaque0 clear100',((0,'FFFFFF',100),(100,'FFFFFF',0))),
                                      ('white clear0 opaque100',((0,'FFFFFF',0),(100,'FFFFFF',100))))):
        canvas.text('row-'+str(row),kind,25,155+170*row,290,40,11)
        for col,(path_mode,focus_mode) in enumerate((('circle','center'),('circle','half-vector'),('shape','half-vector'))):
            x,y=430+270*col,190+170*row
            frame=SphereFrame((x,y),62)
            plan=prepare_sphere(frame,SphereMaterial('metal','8F9EAF',roughness=.7,light_direction=(.9,-.2,.55)))
            layer=next(v for v in plan.layers if v.role=='specular')
            focus=(.5,.5) if focus_mode=='center' else layer.fill.focus
            canvas.rect(f'back-{row}-{col}',x-90,y-75,180,150,'647480')
            from pptx_primitives import radial_gradient
            shape=canvas.path(f'endpoint-{row}-{col}',layer.commands,radial_gradient(stops,focus))
            shape._element.xpath('./p:spPr/a:gradFill/a:path')[0].set('path',path_mode)
            canvas.text(f'column-{row}-{col}',path_mode+' / '+focus_mode,x-105,y-105,210,25,10)
            probes.append({'name':shape.name,'path_mode':path_mode,'focus_mode':focus_mode,'focus':focus,
                           'stops':stops,'cap_commands':layer.commands,'source':plan.record(),
                           'single_variables':'row changes only stops; each adjacent column changes only focus or path kind'})
    canvas.text('scope','Interpret actual center/edge colors before assuming which stop reaches the cap boundary.',30,625,1140,30,11)
    records.append(_save_fade_probe(stage,canvas,'endpoint-semantics',probes))
    for configuration,background in (({'id':'left-gloss','light':(-.65,-.55,1),'roughness':.15},'FFFFFF'),
                                     ({'id':'right-broad','light':(.9,-.2,.55),'roughness':.70},'DFEAF0')):
        canvas=Canvas(1200,675);canvas.rect('background',0,0,1200,675,background)
        canvas.text('title','Same native cap / alpha-support and soft-edge candidates',30,20,1140,35,19)
        probes=[]
        for col,title in enumerate(('Failed v2 / no extra fade','Only alpha stop domain x0.70','Only native softEdge')):
            canvas.text('column-'+str(col),title,320+290*col,70,270,30,11)
        for row,recipe in enumerate(MATERIALS):
            canvas.text('material-'+str(row),recipe['material'],25,165+166*row,250,30,13)
            normalized=[]
            for col,x in enumerate((450,740,1030)):
                y=197+166*row
                plan=prepare_sphere(SphereFrame((x,y),62),SphereMaterial(**recipe,roughness=configuration['roughness'],light_direction=configuration['light']))
                layer=next(v for v in plan.layers if v.role=='specular')
                canvas.rect(f'back-{row}-{col}',x-90,y-76,180,152,'647480')
                shape=canvas.path(f'{recipe["material"]}-'+('failed-v2','alpha70','soft-edge')[col],layer.commands,layer.fill.native())
                shape._element.xpath('./p:spPr/a:gradFill/a:path')[0].set('path','shape')
                alpha_end=100.;radius_px=0.
                if col==1:
                    alpha_end=70.
                    stations=shape._element.xpath('./p:spPr/a:gradFill/a:gsLst/a:gs')
                    for station in stations:station.set('pos',str(round(int(station.get('pos'))*.70)))
                    from copy import deepcopy
                    tail=deepcopy(stations[-1]);tail.set('pos','100000');stations[-1].getparent().append(tail)
                elif col==2:
                    coords=[(r[i],r[i+1]) for r in layer.commands for i in range(1,len(r),2)]
                    minimum=min(max(p[0] for p in coords)-min(p[0] for p in coords),max(p[1] for p in coords)-min(p[1] for p in coords))
                    radius_px=.12*minimum
                    set_effects(shape,soft_edge=radius_px*.8)
                relative=tuple((r[0],*(v-plan.frame.center[(i-1)%2] for i,v in enumerate(r[1:],1))) for r in layer.commands)
                normalized.append(relative)
                probes.append({'name':shape.name,'column':col,'only_override':('none, retained failed v2','all alpha stations x0.70; zero tail','native softEdge radius')[col],
                               'alpha_end_percent':alpha_end,'soft_edge_radius_px':radius_px,'soft_edge_radius_pt':radius_px*.8,
                               'cap_relative_commands':relative,'source':plan.record(),'PowerPoint':'not run'})
            if any(abs(a-b)>1e-10 for pair in zip(normalized,normalized[1:]) for ra,rb in zip(*pair) for a,b in zip(ra[1:],rb[1:])):
                raise AssertionError('fade probe changed source cap geometry')
        canvas.text('scope','Same cap/radius62, H focus, light, roughness and base. No added mesh/glints. Candidates are not visual acceptance.',30,625,1140,30,10)
        records.append(_save_fade_probe(stage,canvas,'fade-candidates-'+configuration['id'],probes))
    if {name:sha(ROOT/name) for name in SOURCE_FILES}!=sources:
        raise RuntimeError('fade probe source changed before publication')
    manifest={'schema_version':1,'kind':'sphere-fade-single-variable-probes','source_sha256':sources,
              'artifacts':records,'omissions':[],'elapsed_seconds':time.perf_counter()-started,'PowerPoint':'not run',
              'instruction':'Render endpoint semantics first, then isolated cap rows; failed v2 is intentionally retained. Neither candidate is a production visual pass.'}
    write(stage/'manifest.json',manifest)
    out.mkdir(exist_ok=False);reserved=out.stat();published={}
    try:
        for path in stage.iterdir():os.link(path,out/path.name);published[path.name]=path.stat()
    except BaseException:
        try:
            current=out.lstat()
            if (current.st_dev,current.st_ino)==(reserved.st_dev,reserved.st_ino):
                for name,expected in published.items():
                    try:
                        actual=(out/name).lstat()
                        if (actual.st_dev,actual.st_ino)==(expected.st_dev,expected.st_ino):(out/name).unlink()
                    except FileNotFoundError:pass
                try:out.rmdir()
                except OSError:pass
        except FileNotFoundError:pass
        raise
    return manifest


def _save_fade_probe(stage,canvas,identity,probes):
    path=stage/(identity+'.pptx');canvas.save(path);report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError('fade probe native audit failed')
    Presentation(path)
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('fade probe CRC failed')
        root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
        native_effects=[dict(v.attrib) for v in root.findall('.//a:softEdge',N)]
    return {'file':path.name,'sha256':sha(path),'bytes':path.stat().st_size,'probes':probes,'audit':report,
            'soft_edge_native_attributes':native_effects,'PowerPoint':'not run'}


def _rescale_alpha_stations(rows, support_scale):
    """Apply the measured probe rule to (position, RGB, alpha) station rows.

    The last zero-alpha shade is moved inward and duplicated at 100%. This is
    an empirical comparison candidate from two PowerPoint light/material
    configurations, not a derived distance-to-boundary law.
    """
    if (isinstance(support_scale, bool) or not isinstance(support_scale, (int, float))
            or not isfinite(support_scale) or not 0 < support_scale < 1):
        raise ValueError('alpha support scale must be finite and between zero and one')
    rows = tuple(rows)
    if len(rows) < 2:
        raise ValueError('alpha support needs at least two gradient stations')
    positions = []
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) != 3:
            raise ValueError('gradient station must be (position, RGB, alpha)')
        position, rgb, alpha = row
        if (type(position) is not int or not 0 <= position <= 100000
                or not isinstance(rgb, str) or len(rgb) != 6
                or any(char not in '0123456789abcdefABCDEF' for char in rgb)
                or type(alpha) is not int or not 0 <= alpha <= 100000):
            raise ValueError('gradient station is outside native DrawingML ranges')
        positions.append(position)
    if any(left >= right for left, right in zip(positions, positions[1:])):
        raise ValueError('gradient stations must be strictly increasing')
    if positions[-1] != 100000 or rows[-1][2] != 0:
        raise ValueError('alpha support requires a terminal transparent station at 100%')
    scaled_positions = [round(position * support_scale) for position in positions]
    if (any(left >= right for left, right in zip(scaled_positions, scaled_positions[1:]))
            or scaled_positions[-1] >= 100000):
        raise ValueError('alpha support scale collapses gradient stations')
    scaled = [(position, row[1], row[2]) for position, row in zip(scaled_positions, rows)]
    scaled.append((100000, rows[-1][1], rows[-1][2]))
    return tuple(scaled)


def _xp(element, expression):
    """Query python-pptx wrapped and plain lxml nodes with their proper API."""
    try:
        return element.xpath(expression, namespaces=N)
    except TypeError:
        return element.xpath(expression)


def _description(element):
    nodes = _xp(element, './p:nvSpPr/p:cNvPr|./p:nvGrpSpPr/p:cNvPr')
    if len(nodes) != 1:
        raise AssertionError('native shape metadata is missing or ambiguous')
    try:
        return nodes[0], json.loads(nodes[0].get('descr') or '{}')
    except json.JSONDecodeError as error:
        raise AssertionError('native shape description is not valid JSON') from error


def _specular_shape(group_element):
    matches = []
    for child in _xp(group_element, './p:sp'):
        _, descriptor = _description(child)
        if descriptor.get('kind') == 'sphere_material_layer' and descriptor.get('role') == 'specular':
            matches.append(child)
    if len(matches) != 1:
        raise AssertionError('sphere must have exactly one declared specular shape')
    return matches[0]


def _relative_commands(commands, center):
    result = []
    for row in commands:
        operation, *coordinates = row
        result.append((operation, *(value - center[index % 2] for index, value in enumerate(coordinates))))
    return result


def _same_commands(left, right, tolerance=1e-9):
    if len(left) != len(right):
        return False
    return all(a[0] == b[0] and len(a) == len(b)
               and all(abs(x-y) <= tolerance for x, y in zip(a[1:], b[1:]))
               for a, b in zip(left, right))


def _write_cap_reference(canvas, *, name, layer, source_center, target_center, support_scale=None):
    canvas.rect(name+' / dark isolation field', target_center[0]-35, target_center[1]-35,
                70, 70, '14202A')
    commands = transform_path(layer.commands, origin=(target_center[0]-source_center[0],
                                                        target_center[1]-source_center[1]))
    shape = canvas.path(name, commands, layer.fill.native())
    paths = _xp(shape._element, './p:spPr/a:gradFill/a:path')
    if len(paths) != 1:
        raise AssertionError('isolated specular reference lacks a radial fill path')
    paths[0].set('path', 'shape')
    c_nv_pr = _xp(shape._element, './p:nvSpPr/p:cNvPr')
    c_nv_pr[0].set('descr', json.dumps({'kind':'sphere_material_fade_reference',
        'role':'specular','specular_alpha_support_scale':support_scale or 1.0}, sort_keys=True))
    fade_report = {'support_scale':support_scale,'source':'frozen prepared fill; no XML stop override'} if support_scale is not None else None
    return {'name':name,'source_role':'specular','source_path_commands':len(layer.commands),
            'alpha_support_scale':support_scale,'fade_record':fade_report,
            'dark_reference_field':[target_center[0]-35,target_center[1]-35,70,70]}


def _save_complete_fade_page(path, expected_groups, expected_caps):
    report = audit(path, require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:
        raise AssertionError(('complete sphere fade page native audit failed', report))
    reopened = Presentation(path)
    if len(reopened.slides) != 1:
        raise AssertionError('complete fade comparison must contain one slide')
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise AssertionError('complete fade comparison ZIP CRC failed')
        root = etree.fromstring(archive.read('ppt/slides/slide1.xml'))
        media = [name for name in archive.namelist() if name.startswith('ppt/media/')]
    if media:
        raise AssertionError('complete fade comparison must remain native vector content')
    groups = {}
    for group in _xp(root, './/p:grpSp'):
        c_nv_pr, descriptor = _description(group)
        if descriptor.get('kind') == 'sphere_material_component':
            groups[c_nv_pr.get('name')] = descriptor
    if set(groups) != set(expected_groups):
        raise AssertionError('saved sphere group identities differ from the frozen comparison')
    for shape in _xp(root, './/p:sp'):
        c_nv_pr, descriptor = _description(shape)
        if descriptor.get('kind') == 'sphere_material_fade_reference':
            expected_caps.discard(c_nv_pr.get('name'))
    if expected_caps:
        raise AssertionError('saved isolated cap reference identities are missing')
    candidate_layers = []
    for shape in _xp(root, './/p:sp'):
        _, descriptor = _description(shape)
        ancestor = shape.getparent()
        is_group = etree.QName(ancestor).localname == 'grpSp'
        group_material = _description(ancestor)[1].get('material',{}) if is_group else {}
        support = descriptor.get('specular_alpha_support_scale', group_material.get('specular_alpha_support_scale',1.0))
        if descriptor.get('kind') in ('sphere_material_layer','sphere_material_fade_reference') and descriptor.get('role')=='specular' and support < 1:
            candidate_layers.append(descriptor)
    if len(candidate_layers) != 6:
        raise AssertionError('each material needs one full sphere and one isolated alpha-support candidate')
    for shape in _xp(root, './/p:sp'):
        _, descriptor = _description(shape)
        ancestor = shape.getparent()
        is_group = etree.QName(ancestor).localname == 'grpSp'
        group_material = _description(ancestor)[1].get('material',{}) if is_group else {}
        support = descriptor.get('specular_alpha_support_scale', group_material.get('specular_alpha_support_scale',1.0))
        if descriptor.get('kind') in ('sphere_material_layer','sphere_material_fade_reference') and descriptor.get('role')=='specular' and support < 1:
            fill_path = _xp(shape, './p:spPr/a:gradFill/a:path')
            stations = _xp(shape, './p:spPr/a:gradFill/a:gsLst/a:gs')
            if len(fill_path) != 1 or fill_path[0].get('path') != 'shape' or not stations:
                raise AssertionError('candidate no longer uses the actual specular shape domain')
            terminal_alpha = _xp(stations[-1], './a:srgbClr/a:alpha')
            if int(stations[-1].get('pos')) != 100000 or len(terminal_alpha) != 1 or int(terminal_alpha[0].get('val')) != 0:
                raise AssertionError('saved alpha-support cap must retain a transparent domain endpoint')
    return {'errors':0,'warnings':0,'media':0,'native_shapes':len(_xp(root, './/p:sp')),
            'native_groups':len(_xp(root, './/p:grpSp')),'specular_support_candidates':len(candidate_layers),
            'native_zip_crc':'passed','read_only_reopen':'passed','PowerPoint':'not run'}


def build_complete_fade_ab(out_dir, *, support_scale=0.70):
    """Build two publication-scale full-sphere A/B pages from one frozen source."""
    requested = Path(out_dir).expanduser().absolute()
    if requested.is_symlink() or requested.exists():
        raise FileExistsError('comparison output directory already exists')
    if (isinstance(support_scale, bool) or not isinstance(support_scale, (int, float))
            or not 0 < support_scale < 1):
        raise ValueError('support scale must be finite and between zero and one')
    source_before = {name:sha(ROOT/name) for name in SOURCE_FILES}
    configurations = (
        {'id':'left-gloss','light':(-.65,-.55,1),'roughness':.15,'background':'FFFFFF'},
        {'id':'right-broad','light':(.9,-.2,.55),'roughness':.70,'background':'DFEAF0'},
    )
    rows = []
    started = time.perf_counter()
    out = requested.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sphere-fade-ab-', dir=out.parent) as temp_name:
        stage = Path(temp_name)
        for configuration in configurations:
            page_started = time.perf_counter()
            canvas = Canvas(600,337.5)
            canvas.rect(configuration['id']+'-background',0,0,600,337.5,configuration['background'])
            canvas.text('title','SPHERE SPECULAR EDGE / '+configuration['id'],15,7,570,17,11)
            canvas.text('subtitle','publication scale · same geometry, light, roughness, base and page background',
                        15,25,570,12,6.5)
            canvas.text('a-heading','A / current v2 · full alpha support',62,43,192,13,7)
            canvas.text('a-isolated-heading','isolated cap',179,49,62,8,5)
            canvas.text('b-heading',f'B / alpha support × {support_scale:.2f}',361,43,223,13,7)
            canvas.text('b-isolated-heading','isolated cap',479,49,62,8,5)
            page_rows=[]
            expected_groups=[]
            expected_caps=set()
            for row_index, recipe in enumerate(MATERIALS):
                y = (96,180,264)[row_index]
                canvas.text('material-'+str(row_index),recipe['material'],2,y-4,60,11,5.5)
                material = SphereMaterial(**recipe, roughness=configuration['roughness'],
                                          light_direction=configuration['light'])
                frame_a = SphereFrame((100,y),31)
                frame_b = SphereFrame((400,y),31)
                prepare_started=time.perf_counter();plan_a = prepare_sphere(frame_a,material)
                prepare_a_seconds=time.perf_counter()-prepare_started
                prepare_started=time.perf_counter();plan_b = prepare_sphere(frame_b,
                    replace(material,specular_alpha_support_scale=support_scale))
                prepare_b_seconds=time.perf_counter()-prepare_started
                if (plan_a.material != replace(plan_b.material,specular_alpha_support_scale=1.0)
                        or plan_a.frame.radius != plan_b.frame.radius
                        or plan_a.cost.shapes != plan_b.cost.shapes or plan_a.cost.commands != plan_b.cost.commands
                        or plan_a.cost.stops+1 != plan_b.cost.stops
                        or tuple(layer.role for layer in plan_a.layers)
                        != tuple(layer.role for layer in plan_b.layers)):
                    raise AssertionError('A/B source material, dimensions, layer roles or native cost diverged')
                for layer_a,layer_b in zip(plan_a.layers,plan_b.layers):
                    if not _same_commands(_relative_commands(layer_a.commands,frame_a.center),
                                          _relative_commands(layer_b.commands,frame_b.center)):
                        raise AssertionError('A/B source geometry differs after removing only page translation')
                group_a_name = f'fade-ab-{configuration["id"]}-{recipe["material"]}-v2'
                group_b_name = f'fade-ab-{configuration["id"]}-{recipe["material"]}-alpha-support'
                group_a = emit_sphere(canvas,group_a_name,plan_a)
                group_b = emit_sphere(canvas,group_b_name,plan_b)
                layer_a = next(layer for layer in plan_a.layers if layer.role=='specular')
                layer_b = next(layer for layer in plan_b.layers if layer.role=='specular')
                new_stops = {'support_scale':support_scale,'source':'frozen SpherePlan; exact emit reprepare',
                    'candidate_stations':[(round(p*1000),rgb,round(alpha*1000)) for p,rgb,alpha in layer_b.fill.stops]}
                cap_a_name = group_a_name+' / isolated specular cap'
                cap_b_name = group_b_name+' / isolated specular cap'
                cap_a = _write_cap_reference(canvas,name=cap_a_name,layer=layer_a,
                    source_center=frame_a.center,target_center=(210,y))
                cap_b = _write_cap_reference(canvas,name=cap_b_name,layer=layer_b,
                    source_center=frame_b.center,target_center=(510,y),support_scale=support_scale)
                expected_caps.update((cap_a_name,cap_b_name))
                expected_groups.extend((group_a_name,group_b_name))
                page_rows.append({'material':recipe['material'],'base_rgb':material.base_rgb,
                    'frame_radius':31,'view_direction':list(frame_a.view_direction),
                    'screen_right':list(frame_a.screen_right),'world_light':list(material.light_direction),
                    'roughness':material.roughness,'specular_strength':material.specular_strength,
                    'edge_darkening':material.edge_darkening,'opacity':material.opacity,
                    'geometry_equal_after_translation':True,
                    'A_group':group_a_name,'B_group':group_b_name,
                    'source_layer_cost':asdict(plan_a.cost),
                    'A_specular_commands':len(layer_a.commands),'B_specular_commands':len(layer_b.commands),
                    'A_specular_stops':len(layer_a.fill.stops),'B_specular_stops_before_override':len(layer_a.fill.stops),
                    'B_stops_after_override':len(new_stops['candidate_stations']),
                    'specular_support_candidate':new_stops,
                    'isolated_references':[cap_a,cap_b],
                    'prepare_seconds':{'A':prepare_a_seconds,'B':prepare_b_seconds},
                    'source_plan_sha256':{'A':plan_a.sha256,'B':plan_b.sha256}})
            canvas.text('scope','Dark tiles isolate the native specular cap; they are references, not extra sphere layers.',
                        15,317,570,12,5.5)
            path=stage/(f'publication-{configuration["id"]}-fade-ab.pptx')
            canvas.save(path)
            saved_audit=_save_complete_fade_page(path,expected_groups,expected_caps)
            rows.append({'id':configuration['id'],'file':path.name,'sha256':sha(path),
                'bytes':path.stat().st_size,'page_points':[480,270],
                'page_logical_pixels':[600,337.5],'background':configuration['background'],
                'configuration':configuration,'materials':page_rows,'saved_native_audit':saved_audit,
                'elapsed_seconds':time.perf_counter()-page_started,
                'PowerPoint':{'render':'not run','visual_inspection':'not run','edit':'not run'}})
        source_after={name:sha(ROOT/name) for name in SOURCE_FILES}
        if source_before != source_after:
            raise RuntimeError('benchmark source changed while preparing artifacts; no final directory published')
        manifest={'schema_version':1,'kind':'sphere-publication-alpha-support-ab-candidate',
            'method':'explicit frozen SphereMaterial.specular_alpha_support_scale; identical geometry and existing layer order',
            'support_scale':support_scale,
            'support_scale_basis':('empirical candidate from actual PowerPoint 16.115.2 probe renders and finite pixel profiles; '
                'not derived from path-gradient fillToRect geometry and not a general boundary guarantee'),
            'measured_boundary_profiles':{
                'method':'RGB Linf difference between pixels three pixels inside and outside the cap boundary; finite local samples only',
                'metal_v2':{'left_gloss':[29,26],'right_broad':[11,16]},
                'metal_alpha_support_0_70':{'left_gloss':[7,3],'right_broad':[0,5]},
                'ceramic_v2':{'left_gloss':[19,17],'right_broad':[7,11]},
                'ceramic_alpha_support_0_70':{'left_gloss':[3,2],'right_broad':[0,3]},
                'evidence':'main-session work/round10-acceptance/sphere-fade-rendered-pixel-profiles.json; two light configurations, not a renderer model or error bound'},
            'limits':['Explicit production parameter; default 1.0 retains v2 appearance. Rebuilt files require final main-thread render.',
                'No claim is made for arbitrary cap geometry, focus, direction, background, material, PowerPoint version or rendered size.',
                'The fade remaps gradient station positions; it does not infer a physical sphere-cap boundary from fillToRect.',
                'SoftEdge, added meshes, fragmented shapes, fixed glints, source geometry, light, material or sphere scale are not changed.',
                'Dark tiles are diagnostic isolated-cap references; they are excluded from sphere component cost.'],
            'source_sha256':source_before,'artifacts':rows,'elapsed_seconds':time.perf_counter()-started,
            'PowerPoint_status':'not run by this builder; parent-thread render required',
            'render_instructions':['Render both files in native PowerPoint at publication size and inspect the full sphere on its page background.',
                'Check the dark isolated-cap reference for any remaining edge, banding, a vanishing highlight or abrupt support transition.',
                'Keep the comparison paired by configuration/material; neither XML endpoint nor prior two-configuration profiles establish general visual quality.']}
        write(stage/'manifest.json',manifest)
        out.mkdir(exist_ok=False)
        reserved=out.stat();published={}
        try:
            for item in stage.iterdir():
                os.link(item,out/item.name);published[item.name]=item.stat()
        except BaseException:
            try:
                current=out.lstat()
                if (current.st_dev,current.st_ino)==(reserved.st_dev,reserved.st_ino):
                    for name,expected in published.items():
                        try:
                            actual=(out/name).lstat()
                            if (actual.st_dev,actual.st_ino)==(expected.st_dev,expected.st_ino):(out/name).unlink()
                        except FileNotFoundError:pass
                    try:out.rmdir()
                    except OSError:pass
            except FileNotFoundError:pass
            raise
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,help='new directory; existing paths are rejected')
    parser.add_argument('--require-research',action='store_true',help='refuse if optional geometry runtime cannot build both complete diagrams')
    parser.add_argument('--review-probes',action='store_true',help='build narrow axial and circle/shape fill-domain diagnostics only')
    parser.add_argument('--fade-probes',action='store_true',help='build endpoint-semantics and single-variable alpha/softEdge probes only')
    parser.add_argument('--complete-fade-ab',action='store_true',help='build two publication-scale full-sphere A/B candidates with isolated cap references')
    parser.add_argument('--specular-alpha-support-scale',type=float,default=1.0,
                        help='B-only empirical alpha support; default 1.0 retains v2; .70 has limited PowerPoint evidence')
    args = parser.parse_args()
    modes=(args.review_probes,args.fade_probes,args.complete_fade_ab)
    if sum(bool(mode) for mode in modes)>1:
        parser.error('review probe modes are mutually exclusive')
    if args.complete_fade_ab:
        manifest=build_complete_fade_ab(args.out_dir)
    elif args.review_probes or args.fade_probes:
        manifest=build_review_probes(args.out_dir,fade_candidates=args.fade_probes)
    else:
        manifest=build(args.out_dir,require_research=args.require_research,
                       specular_alpha_support_scale=args.specular_alpha_support_scale)
    print(json.dumps({'output':str(Path(args.out_dir).resolve()),'artifacts':len(manifest['artifacts']),
                      'omitted':len(manifest.get('omissions',[])),'PowerPoint':'not run'},ensure_ascii=False))


if __name__ == '__main__':
    main()
