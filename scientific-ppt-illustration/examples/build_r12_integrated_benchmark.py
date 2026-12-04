# SPDX-License-Identifier: MIT
"""Two complete same-relation native R12 figures. Never controls Office."""
import argparse
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from audit_pptx import audit
from pptx_primitives import Canvas
from visual_region import emit_visual_region
from planar_shadows import emit_planar_shadows
from shadow_feather import emit_shadow_feather
from hollow_surface import emit_hollow_surface
from curved_color_field import emit_curved_color_field
from cylinder_bonds import emit_cylinder_bonds
from edit_native import set_semantic_metadata
from build_curve_scene_benchmark import record, native_path, native_text_box, polygon_from_path, metadata
from build_r11_integrated_benchmark import dense_native
from r12_integrated_cases import cases, prepare_world, prepare_structure, annotations

N = {'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
     'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}


def digest(path): return sha256(Path(path).read_bytes()).hexdigest()
def write(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(record(value), stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def draw_page(canvas, case, world, structure, node, registry):
    canvas.rect('Background',0,0,1400,850,case['background'])
    emit_visual_region(canvas,'Receiver',world['finish'])
    if world.get('feather') is None: emit_planar_shadows(canvas,'Projected shadow',world['shadow'])
    else: emit_shadow_feather(canvas,'Projected shadow',world['feather'])
    feed = emit_curved_color_field(canvas,'Bent feed',world['sweep'])
    marks = []
    for site in world['reference_sites']:
        x,y = site['page']
        shape = canvas.ellipse('Surface references / '+site['id'],x-2.8,y-2.8,5.6,5.6,'F3CC81','FFF5DB',.55)
        set_semantic_metadata(shape,{'role':'illustrative-surface-reference',**site}); marks.append(shape)
    mark_group = canvas.group('Surface references',marks)
    canvas.group('Bent feed assembly',[feed,mark_group])
    emit_hollow_surface(canvas,'Cavity',world['hollow'])
    emit_cylinder_bonds(canvas,'Water reference',structure['plan'])
    registry.get(node.kind).emit(canvas,'Annotations',node.geometry.payload,dict(node.style))


def native_cost(root):
    return {'shapes':len(root.findall('.//p:sp',N))+len(root.findall('.//p:grpSp',N)),
        'path_commands':len(root.findall('.//a:pathLst/a:path/*',N)),
        'gradient_stops':len(root.findall('.//a:gsLst/a:gs',N))}


def independent_figure_oracle(path, case, world, structure, payload):
    """Decode actual whole native ink/text through saved group transforms.

    Source-specific hollow ray/color, curved field cover and cylinder ray
    oracles are called separately. This check owns the composed ink relation,
    canonical text/parameter content, shadows, costs and semantic identity.
    """
    from shapely.geometry import Polygon, LineString, box
    from shapely.ops import unary_union
    with ZipFile(path) as archive:
        if archive.testzip(): raise AssertionError('ZIP CRC failed')
        for member in archive.namelist():
            if member.endswith(('.xml','.rels')): etree.fromstring(archive.read(member))
        root = etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    named = {s.find('p:nvSpPr/p:cNvPr',N).get('name'):s for s in root.findall('.//p:sp',N)}
    if len(named) != len(root.findall('.//p:sp',N)): raise AssertionError('duplicate native leaf names')
    texts = {name:box(*native_text_box(shape)) for name,shape in named.items()
        if any((t.text or '').strip() for t in shape.findall('p:txBody//a:t',N))}
    expected_text = {'Annotations/labels/label:'+text.local_id:text.text for text in payload.labels.texts}
    actual_text = {name:''.join(t.text or '' for t in named[name].findall('p:txBody//a:t',N)) for name in texts}
    if expected_text != actual_text: raise AssertionError('composed native text/source/parameters changed')
    bodies = []; shadow = []; arrows = []; leaders = []; receiver = None
    for name, shape in named.items():
        if shape.find('p:spPr/a:custGeom',N) is None: continue
        rows,width = native_path(shape)
        if name.startswith('Receiver / material/base'):
            receiver = polygon_from_path(rows); bodies.append(receiver)
        elif name.startswith(('Cavity /','Projected shadow /')):
            area = polygon_from_path(rows)
            (shadow if name.startswith('Projected shadow /') else bodies).append(area)
        elif name.startswith(('Bent feed /','Water reference /')):
            for points,closed in dense_native(rows,128):
                if closed:
                    area = Polygon(points)
                    if not area.is_valid: raise AssertionError('decoded component contour invalid '+name)
                    bodies.append(area)
        elif name.endswith('/band'):
            area = polygon_from_path(rows); arrows.append((name,area))
        elif '/leader:' in name:
            for points,closed in dense_native(rows):
                leaders.append((name,LineString(points).buffer(width/2,cap_style='round',join_style='round')))
    if receiver is None: raise AssertionError('missing same-region receiver material')
    receiver_error = receiver.hausdorff_distance(world['projected_receiver'].to_geometry())
    if receiver_error > .004: raise AssertionError('source/native receiver boundary mismatch')
    body = unary_union(bodies)
    for name,frame in texts.items():
        if not box(0,0,1400,850).covers(frame): raise AssertionError('native text outside page '+name)
        if frame.intersects(body): raise AssertionError('native text/body collision '+name)
    text_rows = tuple(texts.items())
    for i,(name,first) in enumerate(text_rows):
        for other,second in text_rows[i+1:]:
            if first.intersects(second): raise AssertionError('native text/text collision '+name+' / '+other)
    if len(arrows) != 1: raise AssertionError('expected one explicit complete variable arrow')
    body_gap = min(area.distance(body) for _,area in arrows)
    text_gap = min(area.distance(frame) for _,area in arrows for frame in texts.values())
    if body_gap < 5 or text_gap < 3: raise AssertionError(('whole native arrow clearance',body_gap,text_gap))
    for name,area in leaders:
        if area.intersects(body): raise AssertionError('full leader/body collision '+name)
        if any(area.intersects(frame) for frame in texts.values()): raise AssertionError('full leader/text collision '+name)
        if any(area.intersects(arrow) for _,arrow in arrows): raise AssertionError('full leader/band collision '+name)
    shadow_area = unary_union(shadow)
    leakage = shadow_area.difference(world['projected_receiver'].to_geometry()).area
    if leakage > world['shadow'].native_area_error_envelope+1e-7:
        raise AssertionError('same-world shadow escaped real receiver/hole domain')
    source = world['hollow'].source
    if source.center[1]+source.stations[0][0] != 0: raise AssertionError('hollow lost receiver contact')
    end = world['sweep'].sweep.cubics[-1][-1]
    separation = source.center[0]-source.stations[0][1]-(end[0]+case['radius'])
    if separation <= 0: raise AssertionError('feed/cavity relation changed to an intersection')
    # Preserve source-query mark position/meaning; marks remain illustrative.
    marker_error = 0.
    for site in world['reference_sites']:
        shape = named['Surface references / '+site['id']]
        x0,y0,x1,y1 = native_text_box(shape)
        marker_error = max(marker_error,((site['page'][0]-(x0+x1)/2)**2+(site['page'][1]-(y0+y1)/2)**2)**.5)
        if metadata(shape).get('world') != list(site['world']): raise AssertionError('surface mark world identity changed')
    if marker_error > .0002: raise AssertionError('surface query native mark moved')
    finish,sweep,hollow = world['finish'].cost, world['sweep'].cost,dict(world['hollow'].costs)
    molecule,shade = structure['plan'].cost,world['shadow'].cost
    arrow_stops = sum(len(edge.band.fill.stops) for edge in payload.edges if edge.band)
    expected_cost = {'shapes':finish.shapes+sweep.shapes+hollow['shapes']+molecule[0]+shade.shapes+payload.shape_count+6,
        'path_commands':finish.path_commands+sweep.commands+hollow['path_commands']+molecule[1]+shade.commands+payload.path_commands,
        'gradient_stops':finish.gradient_stops+sweep.stops+hollow['gradient_stops']+molecule[2]+arrow_stops}
    actual_cost = native_cost(root)
    if actual_cost != expected_cost: raise AssertionError(('composed native cost',actual_cost,expected_cost))
    effects = root.findall('.//a:softEdge',N)
    expected_effects = world['feather'].effect_count if world.get('feather') else 0
    if len(effects) != expected_effects or any(int(effect.get('rad')) != round(1.2*10160) for effect in effects):
        raise AssertionError('explicit same-source shadow effect count/radius changed')
    return {'native_cost':actual_cost,'texts':{name:list(frame.bounds) for name,frame in texts.items()},
        'text_body_intersections':0,'text_text_intersections':0,'leader_body_text_band_intersections':0,
        'whole_band_body_gap_px':body_gap,'whole_band_text_gap_px':text_gap,
        'receiver_native_boundary_distance_px':receiver_error,'shadow_receiver_or_hole_leakage_px2':leakage,
        'shadow_native_area_error_envelope_px2':world['shadow'].native_area_error_envelope,
        'shadow_feather':world['feather_decision'],'native_softEdge_count':len(effects),
        'world_relation':{'contact_y':0.,'floor_height':source.stations[source.floor_index][0],
            'radial_wall_thickness':source.radial_thickness,'feed_cavity_separation_model':separation,
            'receiver_holes':len(case['holes_uv']),'inset':'independent angstrom view; no adsorption pose'},
        'source_query_max_native_marker_error_px':marker_error,
        'scope':'Finite saved-XML/source/cost/collision measurements; not PowerPoint pixels or a universal geometry certificate.'}


def component_oracles(path, case, world, structure, payload):
    from hollow_surface_cases import oracle as hollow_oracle
    from build_curved_field_benchmark import saved_oracle as curved_oracle
    from cylinder_bond_cases import final_xml_oracle
    from build_variable_arrow_benchmark import oracle as band_oracle
    hollow = world['hollow']
    result = {'hollow':hollow_oracle(path,hollow.source,hollow.camera,hollow.geometry.segments,'Cavity',
        material=hollow.material,color_tolerance=hollow.options.color_error,expected_source_sha256=hollow.source_sha256),
        'curved_field':curved_oracle(path,[('Bent feed',world['sweep'])])}
    with ZipFile(path) as archive:
        result['cylinder_bonds'] = final_xml_oracle(archive.read('ppt/slides/slide1.xml'),structure['plan'])
    if result['cylinder_bonds']['errors']: raise AssertionError(result['cylinder_bonds'])
    presentation = Presentation(str(path))
    group = next(s for s in presentation.slides[0].shapes if s.name=='Annotations')
    result['variable_bands'] = {}
    for edge in payload.edges:
        shape = next(s for s in group.shapes if s.name=='Annotations/edge:'+edge.edge_id+'/band')
        result['variable_bands'][edge.edge_id] = band_oracle(shape,edge.band.spec,edge.band)
    return result


def build(out_dir, *, probe=False):
    output = Path(out_dir).expanduser().absolute()
    if output.exists() or output.is_symlink(): raise FileExistsError('new output directory required')
    output.mkdir(parents=True,exist_ok=False); started = perf_counter(); records = []; canvases = []
    for case in (cases()[:1] if probe else cases()):
        begin = perf_counter(); world = prepare_world(case); structure = prepare_structure(case)
        scene,node,registry,face = annotations(case,world,structure)
        canvas = Canvas(1400,850); draw_page(canvas,case,world,structure,node,registry)
        path = output/('r12-integrated-probe.pptx' if probe else case['id']+'.pptx')
        canvas.save(path); report = audit(path,require_native=True)
        if report['errors'] or report['warnings'] or report['media_files']: raise AssertionError(report)
        print('NATIVE PAGE READY '+str(path),flush=True)
        payload = node.geometry.payload
        figure = independent_figure_oracle(path,case,world,structure,payload)
        components = component_oracles(path,case,world,structure,payload)
        write(path.with_suffix('.parameters.json'),{'case':case,'source':world['source'],'annotation_scene':scene,
            'font':asdict(face),'hollow':world['hollow'].record(),'curved_field':world['sweep'].record(),
            'shadow':world['shadow'].record(),'structure':structure['record'],'cylinder_plan':structure['plan'].record(),
            'shadow_feather':world['feather'].record() if world.get('feather') else None,
            'visual_region_cost':asdict(world['finish'].cost),'annotations':payload,
            'scientific_scope':case['scope']})
        write(path.with_suffix('.evidence.json'),{'figure':figure,'components':components,
            'hollow_shadow_mesh_is_same':True,'sweep_shadow_source_is_same':True,'PowerPoint':'NOT RUN'})
        records.append({'id':case['id'],'pptx':path.name,'sha256':digest(path),'cost':figure['native_cost'],
            'shader_costs':{'hollow':dict(world['hollow'].costs),'curved_field':asdict(world['sweep'].cost),
                'receiver':asdict(world['finish'].cost),'cylinder_bonds':structure['plan'].cost},
            'generation_verification_seconds':perf_counter()-begin,
            'targets':{'root':['Cavity','Bent feed assembly','Receiver','Water reference','Annotations'],
                'band':'Annotations/edge:conceptual-transfer/band','parameter_text':'Annotations/labels/label:parameters',
                'atom':'Water reference / atom 1 / base-00','bond':'Water reference / bond 1 / cylinder 0'},
            'PowerPoint':{'render':'not run','visual':'not run','native_edit':'not run','save_reopen':'not run'}})
        canvases.append(canvas)
    if not probe:
        combined = Canvas(1400,850)
        for i,canvas in enumerate(canvases):
            if i: combined.slide = combined.presentation.slides.add_slide(combined.presentation.slide_layouts[6])
            for shape in canvas.slide.shapes: combined.slide.shapes._spTree.insert_element_before(deepcopy(shape._element),'p:extLst')
        path = output/'r12-integrated-two-variants.pptx'; combined.save(path)
        report = audit(path,require_native=True)
        if report['errors'] or report['warnings'] or report['media_files']: raise AssertionError(report)
        with ZipFile(path) as archive:
            for i,row in enumerate(records,1):
                with ZipFile(output/row['pptx']) as single:
                    if archive.read('ppt/slides/slide'+str(i)+'.xml') != single.read('ppt/slides/slide1.xml'):
                        raise AssertionError('combined page differs from independently verified native page')
    sources = [Path(__file__),ROOT/'examples/r12_integrated_cases.py',
        ROOT/'tests/test_r12_integrated.py',ROOT/'references/round12-integrated.md']
    dependencies = ['scripts/'+name+'.py' for name in ('curved_sweep','curved_color_field','hollow_surface','hollow_revolution',
        'cylinder_bonds','ball_stick_scene','sphere_material','visual_region','material_compiler','grain_texture',
        'planar_shadows','shadow_feather','spatial_geometry','native_color_field','path_geometry','path_regions','planar_geometry',
        'scene_variable_arrows','variable_arrows','scene_curve_arrows','scene_label','font_metrics','label_layout',
        'route_paths','curve_route_planner','curve_arrows','scene_compiler','pptx_primitives','advanced_drawingml')]
    dependencies += ['examples/'+name+'.py' for name in ('r11_integrated_cases','build_r11_integrated_benchmark',
        'build_hollow_surface_benchmark','hollow_surface_cases','build_curved_field_benchmark','cylinder_bond_cases',
        'build_variable_arrow_benchmark','build_curve_scene_benchmark','curved_sweep_cases')]
    dependencies += ['examples/data/'+name for name in ('r11-water.xyz','r11-water-bonds.json','r11-water-source.json')]
    dependencies.append('assets/material-recipes-v1.json')
    manifest = {'protocol':'r12-integrated-native-visual-v1','base':'17567c41cd0ad96657b8831c3656fd3fc80a01ad',
        'sources':{str(path.relative_to(ROOT)):digest(path) for path in sources},
        'readonly_dependencies':{name:digest(ROOT/name) for name in dependencies},'cases':records,
        'outputs':{path.name:digest(path) for path in sorted(output.iterdir()) if path.is_file()},
        'elapsed_seconds':perf_counter()-started,'PowerPoint':'NOT RUN',
        'scope':'Two parameter/background variants of one authored relation; retained independent RCSB HOH inset; no adsorption or kinetic claim.'}
    write(output/'benchmark-manifest.json',manifest)
    print(json.dumps({'out_dir':str(output),'pages':len(records),'seconds':manifest['elapsed_seconds']}),flush=True)
    return manifest


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True); parser.add_argument('--probe',action='store_true')
    args = parser.parse_args(); build(args.out_dir,probe=args.probe)
