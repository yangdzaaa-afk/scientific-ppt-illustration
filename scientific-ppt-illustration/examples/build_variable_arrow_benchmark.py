# SPDX-License-Identifier: MIT
"""Native variable arrow probe, six A/B pages, and shared-source mechanism.

Run with the already installed optional-geometry interpreter. --probe writes
one narrow actual-PowerPoint input first. No raster is embedded in any deck.
"""
import argparse
from dataclasses import fields, is_dataclass, replace
from hashlib import sha256
import json
from math import atan2, cos, fsum, hypot, radians, sin
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from audit_pptx import audit
from native_color_field import ColorRamp
from planar_geometry import PolygonRegion
from pptx_primitives import Canvas, U
from route_paths import NamedObstacle
from variable_arrows import WidthProfile, prepare_variable_arrow, emit_variable_arrow
from variable_arrow_cases import build_cases, transform_spec, mechanism_scene


def json_value(value):
    if type(value) is PolygonRegion: return {'polygons': json_value(value.polygons), 'max_vertices': value.max_vertices}
    if is_dataclass(value): return {f.name: json_value(getattr(value, f.name)) for f in fields(value)}
    if type(value) in (tuple, list): return [json_value(v) for v in value]
    if type(value) is dict: return {k: json_value(v) for k, v in value.items()}
    return value


def write_json(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(json_value(value), stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write('\n')


def file_hash(path): return sha256(path.read_bytes()).hexdigest()


def group_point(shape, point):
    """Independent positive group xfrm/chOff/chExt chain, nearest ancestor first."""
    result = point
    for ancestor in shape._element.iterancestors():
        if ancestor.tag.rsplit('}', 1)[-1] != 'grpSp': continue
        frames = ancestor.xpath('./p:grpSpPr/a:xfrm')
        if len(frames) != 1: raise ValueError('incomplete ancestor group transform')
        frame = frames[0]
        if frame.get('rot', '0') != '0' or frame.get('flipH', '0') != '0' or frame.get('flipV', '0') != '0':
            raise ValueError('oracle domain requires unrotated positive group scale')
        rows = {r.tag.rsplit('}',1)[-1]: r for r in frame}
        off = tuple(int(rows['off'].get(k))/U for k in ('x','y'))
        ext = tuple(int(rows['ext'].get(k))/U for k in ('cx','cy'))
        child = tuple(int(rows['chOff'].get(k))/U for k in ('x','y'))
        child_ext = tuple(int(rows['chExt'].get(k))/U for k in ('cx','cy'))
        result = tuple(off[i]+(result[i]-child[i])*ext[i]/child_ext[i] for i in (0,1))
    return result


def shape_frame(shape):
    frames = shape._element.xpath('./p:spPr/a:xfrm')
    if len(frames) != 1: raise ValueError('one shape transform required')
    rows = {r.tag.rsplit('}',1)[-1]:r for r in frames[0]}
    origin = tuple(int(rows['off'].get(k))/U for k in ('x','y'))
    size = tuple(int(rows['ext'].get(k))/U for k in ('cx','cy'))
    low, high = group_point(shape, origin), group_point(shape, (origin[0]+size[0],origin[1]+size[1]))
    return (*low, high[0]-low[0], high[1]-low[1])


def decode_outline(shape):
    """Independent actual saved M/L/Z path grid -> EMU page coordinates."""
    paths = shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')
    frames = shape._element.xpath('./p:spPr/a:xfrm')
    if len(paths) != 1 or len(frames) != 1: raise ValueError('one native contour/frame required')
    path, frame = paths[0], frames[0]
    off, ext = frame[0], frame[1]
    origin = tuple(int(off.get(k))/U for k in ('x', 'y'))
    size = tuple(int(ext.get(k))/U for k in ('cx', 'cy'))
    grid = int(path.get('w')), int(path.get('h'))
    points = []
    if path[0].tag.rsplit('}', 1)[-1] != 'moveTo' or path[-1].tag.rsplit('}', 1)[-1] != 'close':
        raise ValueError('arrow is not a closed native path')
    for command in path[:-1]:
        if command.tag.rsplit('}', 1)[-1] not in ('moveTo', 'lnTo'): raise ValueError('unexpected arrow outline command')
        node = command[0]
        points.append(group_point(shape, tuple(origin[i]+int(node.get(k))*size[i]/grid[i] for i, k in enumerate(('x', 'y')))))
    return tuple(points), shape_frame(shape), len(path)


def dense_source(spec):
    """Power-basis/derivative and dense chord arc oracle, no producer helpers."""
    result = []; derivatives = []; curvature = []
    for curve in spec.shaft:
        p = curve.p0, curve.p1, curve.p2, curve.p3
        for i in range(2049):
            if result and i == 0: continue
            t = i/2048
            coefficients = tuple((p[0][j], 3*(p[1][j]-p[0][j]),
                3*(p[2][j]-2*p[1][j]+p[0][j]), p[3][j]-3*p[2][j]+3*p[1][j]-p[0][j]) for j in (0, 1))
            point = tuple(a+t*(b+t*(c+t*d)) for a, b, c, d in coefficients)
            d1 = tuple(b+2*c*t+3*d*t*t for a, b, c, d in coefficients)
            d2 = tuple(2*c+6*d*t for a, b, c, d in coefficients)
            speed = hypot(*d1)
            if speed <= 0: raise ValueError('source oracle zero speed')
            result.append(point); derivatives.append(d1)
            curvature.append(abs(d1[0]*d2[1]-d1[1]*d2[0])/speed**3)
    cumulative = [0.]
    for a, b in zip(result, result[1:]): cumulative.append(cumulative[-1]+hypot(b[0]-a[0], b[1]-a[1]))
    total = cumulative[-1]; left = []; right = []; widths = []
    a, b, c, d = spec.width.controls
    for point, derivative, distance in zip(result, derivatives, cumulative):
        u = distance/total; v = 1-u
        width = v**3*a+3*v*v*u*b+3*v*u*u*c+u**3*d; widths.append(width)
        norm = hypot(*derivative); nx, ny = -derivative[1]/norm, derivative[0]/norm
        left.append((point[0]+width*nx/2, point[1]+width*ny/2))
        right.append((point[0]-width*nx/2, point[1]-width*ny/2))
    target_norm = hypot(*spec.target_direction); dx, dy = (v/target_norm for v in spec.target_direction)
    base = spec.shaft[-1].p3
    tip = spec.tip if spec.tip is not None else (base[0]+dx*spec.head_length, base[1]+dy*spec.head_length)
    outline = (*left, (base[0]-dy*spec.head_width/2, base[1]+dx*spec.head_width/2),
        tip, (base[0]+dy*spec.head_width/2, base[1]-dx*spec.head_width/2), *reversed(right))
    return outline, result, widths, total, max(curvature)


def encoded_rgb(shape, point, frame):
    fill = shape._element.xpath('./p:spPr/a:gradFill')
    if len(fill) != 1 or fill[0].xpath('./a:path'): raise ValueError('one linear native gradient required')
    lin = fill[0].xpath('./a:lin')
    if len(lin) != 1 or lin[0].get('scaled') != '0': raise ValueError('unscaled affine gradient required')
    angle = radians(int(lin[0].get('ang'))/60000); dx, dy = cos(angle), sin(angle)
    x, y, w, h = frame
    corners = tuple(dx*a+dy*b for a, b in ((x, y), (x+w, y), (x, y+h), (x+w, y+h)))
    parameter = (dx*point[0]+dy*point[1]-min(corners))/(max(corners)-min(corners))
    rows = []
    for gs in fill[0].xpath('./a:gsLst/a:gs'):
        color = gs.xpath('./a:srgbClr')
        if len(color) != 1: raise ValueError('explicit RGB required')
        alpha = color[0].xpath('./a:alpha')
        if alpha and alpha[0].get('val') != '100000': raise ValueError('benchmark uses opaque band pigments')
        rgb = color[0].get('val'); rows.append((int(gs.get('pos'))/100000, tuple(int(rgb[i:i+2],16) for i in (0,2,4))))
    if rows[0][0] != 0 or rows[-1][0] != 1 or any(a[0] >= b[0] for a, b in zip(rows, rows[1:])):
        raise ValueError('native stop order/range invalid')
    parameter = max(0., min(1., parameter))
    for (a, ca), (b, cb) in zip(rows, rows[1:]):
        if parameter <= b:
            t = (parameter-a)/(b-a)
            return tuple(x+t*(y-x) for x, y in zip(ca, cb)), len(rows)
    return rows[-1][1], len(rows)


def oracle(shape, spec, plan):
    from shapely.geometry import LineString, Point, Polygon
    points, frame, commands = decode_outline(shape)
    actual = Polygon(points)
    outline, centerline, widths, length, curvature = dense_source(spec)
    ideal = Polygon(outline)
    if not actual.is_valid or not ideal.is_valid: raise ValueError('independent source/native outline topology invalid')
    error = actual.boundary.hausdorff_distance(ideal.boundary)
    certified_scope = dict(plan.evidence)['offset_chord_error_bound_px']+dict(plan.evidence)['native_vertex_displacement_px']
    if error > certified_scope+.003: raise ValueError('decoded outline exceeds independently checked error budget')
    lo, hi = dict(plan.evidence)['shaft_length_interval']
    if not lo-.0002 <= length <= hi+.0002: raise ValueError('independent dense arc length not in chord/control interval')
    for a, b in zip(spec.shaft, spec.shaft[1:]):
        if hypot(*(3*(a.p3[i]-a.p2[i])-3*(b.p1[i]-b.p0[i]) for i in (0, 1))) > 1e-7:
            raise ValueError('source C1 vector mismatch')
    target = spec.target_direction; target_norm = hypot(*target)
    end = spec.shaft[-1]; tangent = tuple(end.p3[i]-end.p2[i] for i in (0, 1))
    cosine = sum(tangent[i]*target[i] for i in (0, 1))/hypot(*tangent)/target_norm
    if cosine < cos(radians(spec.endpoint_angle_degrees))-.000001: raise ValueError('endpoint direction oracle disagrees')
    a, b = spec.paint_axis if spec.paint_axis is not None else (spec.shaft[0].p0, plan.tip)
    dx, dy = b[0]-a[0], b[1]-a[1]; norm = dx*dx+dy*dy
    knot_rows = spec.ramp.knots
    def source_rgb(point):
        u = ((point[0]-a[0])*dx+(point[1]-a[1])*dy)/norm
        if u <= knot_rows[0][0]: row = knot_rows[0][1]; return tuple(int(row[i:i+2], 16) for i in (0,2,4))
        for (p, cp), (q, cq) in zip(knot_rows, knot_rows[1:]):
            if u <= q:
                t = (u-p)/(q-p)
                return tuple(int(cp[i:i+2],16)+t*(int(cq[i:i+2],16)-int(cp[i:i+2],16)) for i in (0,2,4))
        row = knot_rows[-1][1]; return tuple(int(row[i:i+2],16) for i in (0,2,4))
    color_error = 0.; count = 0
    for point in centerline[::max(1, len(centerline)//100)]+[plan.tip]:
        actual_rgb, count = encoded_rgb(shape, point, frame)
        color_error = max(color_error, max(abs(x-y) for x, y in zip(actual_rgb, source_rgb(point))))
    if color_error > .6: raise ValueError('actual native affine color parameter differs from source model')
    if commands != dict(plan.costs)['path_commands'] or count != dict(plan.costs)['gradient_stops']:
        raise ValueError('saved exact cost mismatch')
    gaps = []
    for obstacle in spec.obstacles:
        gap = actual.distance(obstacle.region.to_geometry()); gaps.append((obstacle.source_id, gap))
        if gap+.002 < spec.clearance: raise ValueError('saved whole band violates independent obstacle clearance')
    return {'native_commands': commands, 'native_stops': count, 'source_dense_points': len(centerline),
        'max_boundary_distance_measured_px': error, 'source_length_dense_px': length,
        'source_width_range_dense_px': [min(widths), max(widths)], 'source_max_curvature_dense': curvature,
        'model_rgb_error_measured_255': color_error, 'area_symmetric_difference_ratio': actual.symmetric_difference(ideal).area/ideal.area,
        'native_obstacle_gaps': gaps, 'rendered_error_bound': None}


def draw_panel(canvas, case, scale, translation, role, background):
    spec = transform_spec(case['spec'], scale, translation)
    if role == 'A': spec = replace(spec, width=WidthProfile((spec.width.controls[0],)*4))
    body = tuple((x*scale+translation[0], y*scale+translation[1]) for x, y in case['body'])
    obstacle = NamedObstacle('protected-body', PolygonRegion(body))
    spec = replace(spec, obstacles=(obstacle,), clearance=2*scale)
    canvas.path(case['id']+' / body '+role+' '+str(scale), (('M', *body[0]), *(('L', *p) for p in body[1:]), ('Z',)),
        'BACFD7', '597A8A', .6*scale)
    plan = prepare_variable_arrow(spec)
    name = case['id']+' / '+role+' / band '+str(round(scale, 3))
    emit_variable_arrow(canvas, plan, name=name)
    x, y = translation
    for i, (text, xy) in enumerate(zip(case['labels'], ((14, 14), (305,14), (130,218)))):
        canvas.text(name+' / label '+str(i), text, x+xy[0]*scale, y+xy[1]*scale, 210*scale, 22*scale,
            10.2*scale, '244655')
    return name, spec, plan


def build(out_dir, *, probe=False, alternate=False):
    out = Path(out_dir).resolve()
    if out.exists() or out.is_symlink(): raise FileExistsError(out)
    out.mkdir(parents=True, exist_ok=False)
    start = perf_counter(); cases = build_cases()
    canvas = Canvas(1100, 720); pages = []; declarations = []
    selected = (cases[0], cases[2], cases[4]) if probe else cases
    if probe:
        canvas.text('title', 'Continuous width + one native gradient: narrow visual probe', 35, 18, 1040, 40, 23, '244655')
        canvas.text('A', 'A: same C1 source / uniform width', 35, 58, 490, 28, 14, '244655')
        canvas.text('B', 'B: same C1 source / arc-length width', 565, 58, 490, 28, 14, '244655')
        records = []
        for i, case in enumerate(selected):
            for role, x in (('A', 35), ('B', 565)):
                records.append(draw_panel(canvas, case, .75, (x, 85+i*195), role, 'FFFFFF'))
        declarations.append(records); pages.append({'id': 'narrow-probe', 'targets': [r[0] for r in records]})
    else:
        for page, case in enumerate(cases):
            if page: canvas.slide = canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
            canvas.text('title', case['title']+' / variant '+str(case['variant']+1), 35, 20, 1040, 42, 24, '244655')
            canvas.text('A', 'A  uniform width, same source and affine ramp', 35, 67, 500, 25, 13, '244655')
            canvas.text('B', 'B  continuous arc-length width, same source/ramp', 565, 67, 500, 25, 13, '244655')
            canvas.rect('color background', 20, 97 if alternate else 407, 1060, 305 if alternate else 230, 'E8F0F1', None)
            canvas.text('original', 'Original size / '+('colored' if alternate else 'white')+' background', 35, 100, 500, 24, 12, '244655')
            canvas.text('publication', 'Publication size x0.55 / '+('white' if alternate else 'colored')+' background', 35, 413, 650, 22, 12, '244655')
            records = []
            for scale, y in ((.98, 125), (.55, 457)):
                for role, x in (('A', 35), ('B', 565)):
                    records.append(draw_panel(canvas, case, scale, (x, y), role, 'FFFFFF' if scale == .98 else 'E8F0F1'))
            canvas.text('scope', 'Authored schematic directions and relative widths; no measured flux. Native gradient display remains uncalibrated.',
                        35, 670, 1040, 26, 11, '476878')
            declarations.append(records); pages.append({'id': case['id'], 'targets': [r[0] for r in records]})
    path = out/('variable-arrow-probe.pptx' if probe else ('variable-arrows-ab-alternate.pptx' if alternate else 'variable-arrows-ab.pptx'))
    canvas.presentation.save(str(path))
    from pptx import Presentation
    reopened = Presentation(str(path)); results = []
    for page, (slide, records) in enumerate(zip(reopened.slides, declarations), 1):
        named = {s.name: s for s in slide.shapes}
        rows = []
        for name, spec, plan in records:
            rows.append({'name': name, 'source': spec, 'plan': plan, 'oracle': oracle(named[name], spec, plan)})
        results.append({'page': page, 'records': rows})
    audit_result = audit(path, require_native=True)
    if audit_result['errors'] or audit_result['warnings'] or audit_result['media_files']:
        raise ValueError('native audit failed: '+repr(audit_result))
    write_json(out/'source-and-oracle.json', results)
    manifest = {'protocol': 'continuous-width-arc-length-native-v1', 'pages': pages,
        'pptx': str(path), 'pptx_sha256': file_hash(path), 'audit': audit_result,
        'source_oracle_sha256': file_hash(out/'source-and-oracle.json'),
        'powerpoint': {'render': 'NOT RUN', 'native_edit': 'NOT RUN', 'save_reopen': 'NOT RUN'},
        'source_files': {str(p.relative_to(ROOT)): file_hash(p) for p in
            (ROOT/'scripts/variable_arrows.py', ROOT/'scripts/scene_variable_arrows.py', Path(__file__), ROOT/'examples/variable_arrow_cases.py')},
        'elapsed_seconds': perf_counter()-start}
    if not probe and not alternate:
        from font_metrics import resolve_font
        from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
        from scene_variable_arrows import register_variable_arrow_scene
        registry = register_variable_arrow_scene(default_registry(), PreparedGeometry, font_faces={'sans': resolve_font('Arial')})
        source = mechanism_scene(); compiler = SceneCompiler(registry=registry)
        prepared = compiler.prepare(source)[3][1].geometry.payload
        compiled = compiler.compile(source); mechanism = out/'mechanism.pptx'
        compiled.canvas.presentation.save(str(mechanism))
        checked = audit(mechanism, require_native=True)
        if checked['errors'] or checked['warnings'] or checked['media_files']: raise ValueError('mechanism native audit failed')
        write_json(out/'mechanism.scene.json', source)
        write_json(out/'mechanism-prepared.json', prepared)
        # Actual saved band/head polygons versus decoded native text frames and
        # each other. This does not call layout, router or font metrics.
        saved = Presentation(str(mechanism))
        group = next(s for s in saved.slides[0].shapes if s.name == 'mechanism')
        named = {s.name: s for s in group.shapes}; from shapely.geometry import Polygon, box
        band_rows = []
        for edge in prepared.edges:
            shape = named['mechanism/edge:'+edge.edge_id+'/band']
            result = oracle(shape, edge.band.spec, edge.band)
            points, frame, commands = decode_outline(shape)
            band_rows.append((edge.edge_id, Polygon(points), result))
        actual_text = []
        def all_shapes(group):
            for shape in group.shapes:
                if shape.shape_type == 6: yield from all_shapes(shape)
                else: yield shape
        for shape in all_shapes(group):
            if shape.has_text_frame and shape.text.strip():
                x,y,w,h = shape_frame(shape); actual_text.append((shape.name, box(x,y,x+w,y+h)))
        text_hits = [(identity,name) for identity, area, result in band_rows for name, rectangle in actual_text if area.intersects(rectangle)]
        if text_hits: raise ValueError('independent saved mechanism text collision: '+repr(text_hits))
        pair_gaps = [(a[0],b[0],a[1].distance(b[1])) for i,a in enumerate(band_rows) for b in band_rows[i+1:]]
        if any(gap < 4*prepared.scale for _,_,gap in pair_gaps): raise ValueError('independent saved complete-arrow collision')
        write_json(out/'mechanism-independent-oracle.json', {'bands': [(i,r) for i,a,r in band_rows],
            'actual_native_text_frames': len(actual_text), 'band_text_intersections': text_hits, 'whole_band_pair_gaps': pair_gaps})
        manifest['mechanism'] = {'path': str(mechanism), 'sha256': file_hash(mechanism), 'audit': checked,
            'targets': ['mechanism', 'mechanism/edge:conversion/band', 'mechanism/edge:transfer/band'],
            'shape_count': prepared.shape_count, 'path_commands': prepared.path_commands,
            'selected': {e.edge_id: e.selected_strategy for e in prepared.edges}}
    manifest['elapsed_seconds'] = perf_counter()-start
    write_json(out/'benchmark-manifest.json', manifest)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--alternate', action='store_true', help='complementary original-color/publication-white matrix')
    args = parser.parse_args()
    result = build(args.out_dir, probe=args.probe, alternate=args.alternate)
    print(json.dumps({'pptx': result['pptx'], 'pages': len(result['pages']), 'seconds': result['elapsed_seconds']}))
