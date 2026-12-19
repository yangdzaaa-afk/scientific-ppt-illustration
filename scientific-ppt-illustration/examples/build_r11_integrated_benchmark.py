# SPDX-License-Identifier: MIT
"""R11 whole-figure composition using existing generic native APIs only."""
import argparse
from dataclasses import asdict, is_dataclass
import getpass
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
from font_metrics import resolve_font
from edit_native import set_semantic_metadata
from hollow_revolution import emit_hollow
from curved_sweep import emit_curved_sweep
from planar_shadows import emit_planar_shadows
from pptx_primitives import Canvas
from scene_compiler import SceneCompiler, PreparedGeometry, default_registry
from scene_curve_arrows import register_curve_arrow_scene, external_curve_geometry
from visual_region import emit_visual_region
from r11_integrated_cases import cases, prepare_world
from build_curve_scene_benchmark import native_path, native_text_box, polygon_from_path, metadata

NS = {'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}


def record(value):
    if is_dataclass(value): return record(asdict(value))
    if isinstance(value, (tuple, list)): return [record(v) for v in value]
    if isinstance(value, dict): return {k:record(v) for k,v in value.items()}
    return value


def write_new(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(record(value), stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write('\n')


def label(identity, text, xy, size, *, fixed=True, **extra):
    row = {'id':identity, 'source_id':'text:'+identity, 'text':text,
           'anchor':xy, 'font':{'family':'sans'}, 'size':size, **extra}
    if fixed: row['fixed_top_left'] = xy
    return row


def prepare_structure(case):
    """Unchanged sourced atom/bond data in an explicitly separate local view."""
    from math import cos,sin,pi
    from shapely.geometry import MultiPoint
    from planar_geometry import PolygonRegion
    from structure_data import read_xyz
    from ball_stick_scene import (AtomDisplay,BallStickCamera,BallStickOptions,
                                 prepare_ball_stick,annotation_geometry)
    source_path=ROOT/'examples/data/r11-water-source.json'
    provenance=json.loads(source_path.read_text(encoding='utf-8'))
    structure=read_xyz(ROOT/'examples/data/r11-water.xyz',
        bonds_path=ROOT/'examples/data/r11-water-bonds.json',length_unit='angstrom',
        provenance=(provenance['source_url'],provenance['source_kind'],provenance['license'],
                    provenance['license_url'],
                    'Original retrieved text SHA256 '+sha256(provenance['original_text'].encode()).hexdigest()))
    camera=BallStickCamera(20,25,(1110,320),115)
    displays=tuple(AtomDisplay(a.index,.22 if a.element=='O' else .14,
        'D85D51' if a.element=='O' else 'DAE4E9','matte-polymer') for a in structure.atoms)
    options=BallStickOptions(bond_width=.055,light=case['light'])
    plan=prepare_ball_stick(structure,camera,displays,options=options)
    geometry=annotation_geometry(plan)
    # A .1px outward guard also covers the native cubic circle approximation
    # and the module's .002px quantization allowance, without moving atoms.
    outer_radius=(max(d.radius for d in displays)*camera.scale+.1)/cos(pi/8)
    coarse=MultiPoint([(a.projected[0]+outer_radius*cos(j*pi/4),
                       a.projected[1]+outer_radius*sin(j*pi/4))
                      for a in plan.atoms for j in range(8)]).convex_hull
    raw_points=[p for row in (*geometry['atoms'],*geometry['bonds'])
                for outer,holes in row['contour'] for ring in (outer,*holes) for p in ring]
    if not coarse.covers(MultiPoint(raw_points)):
        raise AssertionError('molecule obstacle misses actual atom/ribbon native contours')
    # Independent exact transcription check against the retained RCSB SDF text;
    # this is not a coordinate generator or distance-based bond inference.
    lines=provenance['original_text'].splitlines()
    original_atoms=tuple((line[31:34].strip(),tuple(float(line[i:i+10]) for i in (0,10,20)))
                         for line in lines[4:7])
    original_bonds=tuple(tuple(int(line[i:i+3]) for i in (0,3,6)) for line in lines[7:9])
    if tuple((a.element,a.position) for a in structure.atoms)!=original_atoms:
        raise AssertionError('inset changed retained source atom coordinates')
    if tuple((b.a,b.b,b.order) for b in structure.bonds)!=original_bonds:
        raise AssertionError('inset changed retained source explicit bond table')
    return {'plan':plan,'obstacle':('water-reference','independent:water-reference',PolygonRegion.from_geometry(coarse)),
        'labels':[label('water-title','Water · molecular reference',(1002,213),15),
                  label('water-source','RCSB CCD HOH ideal coordinates',(1002,402),11),
                  label('water-context','Independent inset; no adsorption pose',(1002,433),10.5)],
        'record':{'structure':structure.record(),'source_provenance':provenance,
            'display_camera':asdict(camera),'basis_right_down_view':camera.basis,
            'light':options.light,'displays':[asdict(d) for d in displays],
            'scope':'Independent local angstrom structure, not an assembly component or adsorption pose.',
            'screen_convention':'BallStickCamera default down=view cross right; assembly Camera has opposite screen-Y. Local view recorded explicitly; atomic world coordinates unchanged.',
            'source_atom_table_exact_to_retained_rcsb_text':True,
            'explicit_bond_table_exact_to_retained_rcsb_text':True}}


def annotations(case, world, *, structure=None):
    """All title/parameter/source frames and full arrow ink share one planner."""
    from shapely.geometry import Point
    from shapely.ops import unary_union, nearest_points
    obstacles = list(world['obstacles'])
    if structure is not None: obstacles.append(structure['obstacle'])
    merged = unary_union([r.to_geometry() for _,_,r in obstacles])
    def access(target):
        p = nearest_points(merged.boundary, Point(target))[0]
        dx,dy=target[0]-p.x,target[1]-p.y
        length=(dx*dx+dy*dy)**.5
        return (p.x+6*dx/length,p.y+6*dy/length)
    labels = [
        label('title', case['title'], (64, 37), 28),
        label('subtitle', case['subtitle'], (67, 99), 15),
        label('parameters',
              f"Schematic model units   r(feed) = {case['radius']:.2f}   |   wall(radial) = {world['hollow'].source.radial_thickness:.2f}   |   floor = {world['hollow'].source.bottom_thickness:.2f}",
              (78, 760), 12),
        label('scope', 'Schematic only. Grain ink and surface marks are illustrative; marks do not assert atoms or adsorption.', (78, 803), 10.5),
        label('feed-label', 'Curved feed', (365, 245), 17, fixed=False,
              preferred=['N','NW','W'], min_gap=12),
        label('cavity-label', 'Open cavity', (862, 348), 17, fixed=False,
              preferred=['E','NE','N'], min_gap=14),
        label('receiver-label', 'Grained metal receiver', (420, 690), 16, fixed=False,
              preferred=['S','SW','W'], leader_anchor=access((420,690)), min_gap=14),
        label('direction-label', 'Conceptual transfer', (474, 178), 14),
    ]
    if structure is not None: labels.extend(structure['labels'])
    # Free-space conceptual direction, deliberately ending outside the cavity.
    # The same physical regions are still hard obstacles for the shaft/head.
    routes = [{'id':'conceptual-transfer', 'source_id':'world:bent-feed', 'target_id':world['hollow'].source.source_id,
        'source_ports':[{'point':(520,250)}], 'target_ports':[{'point':(650,295)}],
        'source_direction':(1,0), 'target_direction':(1,0), 'clearance':7,
        'width':2.7, 'head_length':10, 'head_width':9, 'smoothing':12,
        'lead_length':40, 'curve_tolerance':.06, 'ink':'B27A42',
        'strategies':[{'routing_margin':0},{'routing_margin':8}],
        'max_nodes':500, 'max_visibility_edges':150000, 'max_search_states':30000,
        'max_curve_evaluations':60000, 'max_curve_samples':256,
        'max_curve_segments':128, 'max_curve_commands':1024}]
    geometry = external_curve_geometry(canvas=(1400,850), obstacle_regions=obstacles,
                                       labels=labels, routes=routes)
    geometry['leader_width']=.9
    geometry['budgets']={'max_route_nodes':2000,'max_visibility_edges':1000000,
                         'max_search_states':200000}
    scene = {'schema_version':1, 'page':case['page'],
             'style':{'fill':'B7C8CF','stroke':None,'line_width':.65,'text_color':'294A58'},
             'objects':[{'id':'Annotations','type':'curve_arrow_scene','geometry':geometry}]}
    face = resolve_font('Arial')
    registry=register_curve_arrow_scene(default_registry(), PreparedGeometry,
                                        font_faces={'sans':face})
    compiler=SceneCompiler(registry)
    node=compiler.prepare(scene)[3][0]
    if node.geometry.payload.unplaced: raise AssertionError('required arrow unplaced')
    return scene, node, registry, face


def dense_native(rows, count=256):
    """Finite saved-XML Bernstein probe, never used to construct figure ink."""
    paths=[];points=[]
    for row in rows:
        if row[0]=='M':
            if points: paths.append((points,False))
            points=[row[1]]
        elif row[0]=='L': points.append(row[1])
        elif row[0]=='C':
            p0=points[-1];p1,p2,p3=row[1:]
            for i in range(1,count+1):
                t=i/count;s=1-t
                points.append(tuple(s**3*p0[k]+3*s*s*t*p1[k]+3*s*t*t*p2[k]+t**3*p3[k] for k in (0,1)))
        elif row[0]=='Z': paths.append((points,True));points=[]
        else: raise AssertionError('unexpected saved path command')
    if points: paths.append((points,False))
    return paths


def oracle(path, case, world, payload, structure):
    """Actual saved native frames/paths vs authored regions and full text ink."""
    from shapely.geometry import Polygon, LineString, box
    from shapely.ops import unary_union
    with ZipFile(path) as archive:
        if archive.testzip() is not None: raise AssertionError('ZIP CRC')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')): etree.fromstring(archive.read(name))
        root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
        presentation=etree.fromstring(archive.read('ppt/presentation.xml'))
        size=presentation.find('p:sldSz',NS)
        if (int(size.get('cx')),int(size.get('cy')))!=(1400*10160,850*10160):
            raise AssertionError('saved page size differs from explicit figure intent')
        core=etree.fromstring(archive.read('docProps/core.xml'))
        creator=core.findtext('{http://purl.org/dc/elements/1.1/}creator')
        modifier=core.findtext('{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}lastModifiedBy')
        if creator!=getpass.getuser() or modifier!=getpass.getuser():
            raise AssertionError('file metadata author is not current workstation user')
        app=etree.fromstring(archive.read('docProps/app.xml'))
        app_ns='{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}'
        application=app.findtext(app_ns+'Application')
        if application!='Microsoft Office PowerPoint':
            raise AssertionError('unexpected PowerPoint application metadata')
    named={s.find('p:nvSpPr/p:cNvPr',NS).get('name'):s for s in root.findall('.//p:sp',NS)}
    texts={name:box(*native_text_box(s)) for name,s in named.items()
           if any((t.text or '').strip() for t in s.findall('p:txBody//a:t',NS))}
    expected_text={f'Annotations/labels/label:{text.local_id}':text.text for text in payload.labels.texts}
    actual_text={name:''.join(t.text or '' for t in named[name].findall('p:txBody//a:t',NS)) for name in texts}
    if actual_text!=expected_text:
        raise AssertionError('native text or parameter value differs from canonical source')
    bodies=[];receiver=None;shadow=[];arrows=[];leaders=[]
    for name,s in named.items():
        if s.find('p:spPr/a:custGeom',NS) is None: continue
        rows,width=native_path(s)
        paths=dense_native(rows)
        if name.startswith('Receiver / material/base'):
            receiver=polygon_from_path(rows);bodies.append(receiver)
        elif name.startswith('Cavity /'):
            bodies.append(polygon_from_path(rows))
        elif name.startswith('Bent feed /'):
            for points,closed in paths:
                if closed: bodies.append(Polygon(points))
        elif name.startswith('Water reference /'):
            if '/ bond ' in name: bodies.append(polygon_from_path(rows))
            elif '/ base-00' in name:
                bodies.extend(Polygon(points) for points,closed in paths if closed)
        elif name.startswith('Projected shadow /'):
            shadow.append(polygon_from_path(rows))
        elif '/shaft' in name or '/arrowhead' in name or '/leader:' in name:
            ink=unary_union([Polygon(points) if closed else LineString(points).buffer(width/2,cap_style='round',join_style='round')
                             for points,closed in paths])
            if '/leader:' in name: leaders.append((name,ink))
            else: arrows.append((name,ink))
    if receiver is None: raise AssertionError('missing native receiver base')
    expected=world['projected_receiver'].to_geometry()
    receiver_error=expected.hausdorff_distance(receiver)
    if receiver_error>.004: raise AssertionError('receiver native/shared source mismatch')
    body=unary_union(bodies)
    for name,frame in texts.items():
        if not box(0,0,1400,850).covers(frame): raise AssertionError(('saved text outside page',name))
        if body.intersects(frame): raise AssertionError(('native text crosses body',name))
    text_rows=tuple(texts.items())
    for i,(a,first) in enumerate(text_rows):
        for b,second in text_rows[i+1:]:
            if first.intersects(second): raise AssertionError(('native texts overlap',a,b))
    min_body=min((ink.distance(body) for _,ink in arrows),default=None)
    min_text=min((ink.distance(frame) for _,ink in arrows for frame in texts.values()),default=None)
    if min_body is None or min_body<5 or min_text<3: raise AssertionError(('arrow clearance',min_body,min_text))
    for name,ink in leaders:
        if ink.intersects(body): raise AssertionError(('leader crosses body',name))
        for text_name,frame in texts.items():
            if ink.intersects(frame): raise AssertionError(('leader crosses text',name,text_name))
    shadow_shape=unary_union(shadow)
    leakage=shadow_shape.difference(expected).area if shadow else 0
    limit=world['shadow'].native_area_error_envelope
    if leakage>limit+1e-7: raise AssertionError('shadow leaves receiver or enters aperture')
    source=world['hollow'].source
    floor_y=source.center[1]+source.stations[source.floor_index][0]
    if source.center[1]+source.stations[0][0]!=0: raise AssertionError('cavity does not contact receiver')
    # The source endpoint remains outside the body's largest radial footprint.
    end=world['sweep'].sweep.cubics[-1][-1]
    clear_x=(source.center[0]-max(row[1] for row in source.stations))-(end[0]+case['radius'])
    if clear_x<=0: raise AssertionError('feed no longer separate from cavity')
    atoms=[]
    for group in root.findall('.//p:grpSp',NS):
        meta=metadata(group)
        if meta.get('kind')=='ball_stick_atom':
            atoms.append((meta['identity'],tuple(meta['world']),meta['source_sha256']))
    expected_atoms=tuple((a.index,a.position,structure['plan'].structure.source_sha256)
                         for a in structure['plan'].structure.atoms)
    if tuple(sorted(atoms))!=expected_atoms:
        raise AssertionError('saved inset atom source identity/world changed')
    # Separate direct Bernstein/cross-product equations for the public surface
    # query's three reference marks; do not call surface_point here.
    from math import cos,sin,radians,sqrt
    def dot(a,b):return sum(x*y for x,y in zip(a,b))
    def unit(p):
        length=sqrt(dot(p,p));return tuple(x/length for x in p)
    def cross(a,b):return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
    az,el=map(radians,(case['camera']['azimuth'],case['camera']['elevation']))
    view=(sin(az)*cos(el),sin(el),cos(az)*cos(el));site_errors=[]
    for site in world['reference_sites']:
        c=case['cubics'][site['segment']];t=site['t'];s=1-t
        p=tuple(s**3*c[0][k]+3*s*s*t*c[1][k]+3*s*t*t*c[2][k]+t**3*c[3][k] for k in (0,1))+(0.,)
        d=tuple(3*(s*s*(c[1][k]-c[0][k])+2*s*t*(c[2][k]-c[1][k])+t*t*(c[3][k]-c[2][k])) for k in (0,1))+(0.,)
        tangent=unit(d);e=unit(cross(tangent,view))
        f=unit(tuple(v-dot(tangent,view)*q for v,q in zip(view,tangent)))
        phi=site['phi_radians'];normal=tuple(sin(phi)*x+cos(phi)*y for x,y in zip(e,f))
        point=tuple(x+case['radius']*n for x,n in zip(p,normal))
        if max(abs(x-y) for x,y in zip(point,site['world']))>1e-12 or max(abs(x-y) for x,y in zip(normal,site['normal']))>1e-12:
            raise AssertionError('stored surface query world/normal differs from independent formula')
        x,y,z=point;scale=case['camera']['scale'];ox,oy=case['camera']['origin']
        expected=(ox+scale*(x*cos(az)-z*sin(az)),oy+scale*(x*sin(az)*sin(el)+z*cos(az)*sin(el)-y*cos(el)))
        shape=named['Surface references / '+site['id']]
        x0,y0,x1,y1=native_text_box(shape);actual=((x0+x1)/2,(y0+y1)/2)
        error=sum((a-b)**2 for a,b in zip(expected,actual))**.5
        if error>.0002:raise AssertionError('native surface reference mark moved off its queried surface position')
        meta=metadata(shape)
        if tuple(meta['world'])!=tuple(site['world']) or tuple(meta['normal'])!=tuple(site['normal']):
            raise AssertionError('saved surface mark source metadata changed')
        site_errors.append(error)
    return {'receiver_native_hausdorff_measured_px':receiver_error,
        'page_emu':[1400*10160,850*10160],
        'file_metadata':{'author':creator,'last_modifier':modifier,'application':application,
                         'total_time_minutes':app.findtext(app_ns+'TotalTime'),
                         'time_scope':'Canvas personal estimate of equivalent human effort, not elapsed runtime'},
        'native_text_frames':{n:list(g.bounds) for n,g in texts.items()},
        'native_text_body_intersections':0,'native_text_text_intersections':0,
        'native_text_content_and_parameter_values_match_source':True,
        'native_arrow_body_clearance_px':min_body,'native_arrow_text_clearance_px':min_text,
        'native_leader_body_text_intersections':0,
        'shadow_receiver_or_hole_leakage_px2':leakage,
        'shadow_finite_quantization_envelope_px2':limit,
        'scientific_relations':{'cavity_receiver_contact_y':0,'real_floor_world_y':floor_y,
            'floor_thickness_model':source.bottom_thickness,
            'feed_cavity_conservative_x_clearance_model':clear_x,
            'receiver_holes':len(case['holes_uv']),
            'source_shadow_meshes_are_same_hollow_geometry_and_same_sweep_source':True},
        'inset_saved_atom_source_world_matches_unchanged_original':True,
        'surface_reference_marks':{'count':len(site_errors),'max_native_position_error_px':max(site_errors),
            'world_normal_independent_bernstein_cross_product':True,
            'scope':'Geometric query references only, not atom or adsorption sites.'},
        'annotation_shapes':payload.shape_count,'annotation_commands':payload.path_commands,
        'scope':'Finite saved-OOXML measurements; not PowerPoint rendering or a general error certificate.'}


def build(out_dir):
    out_dir=Path(out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True,exist_ok=False)
    started=perf_counter();artifacts=[]
    for case in cases():
        world=prepare_world(case)
        structure=prepare_structure(case)
        structure_cost=dict(zip(('shapes','commands','stops','pair_tests'),structure['plan'].cost))
        world['source']['independent_structure_inset']=structure['record']
        scene,node,registry,face=annotations(case,world,structure=structure)
        write_new(out_dir/(case['id']+'.plans.json'),{'hollow':world['hollow'].record(),
            'sweep':world['sweep'].record(),'shadow':world['shadow'].record(),
            'structure':structure['plan'].record()})
        for enabled in (False,True):
            identity=case['id']+('-shadow-on' if enabled else '-shadow-off')
            canvas=Canvas(1400,850)
            canvas.rect('Background',0,0,1400,850,case['background'])
            emit_visual_region(canvas,'Receiver',world['finish'])
            if enabled: emit_planar_shadows(canvas,'Projected shadow',world['shadow'])
            feed_group=emit_curved_sweep(canvas,'Bent feed',world['sweep'])
            marks=[]
            for site in world['reference_sites']:
                x,y=site['page']
                shape=canvas.ellipse('Surface references / '+site['id'],x-2.8,y-2.8,5.6,5.6,'F3CC81','FFF5DB',.55)
                set_semantic_metadata(shape,{'role':'illustrative-surface-reference',**site})
                marks.append(shape)
            reference_group=canvas.group('Surface references',marks)
            assembly=canvas.group('Bent feed assembly',[feed_group,reference_group])
            set_semantic_metadata(assembly,{'role':'curved-feed-with-geometric-reference-marks',
                'source_plan_sha256':world['sweep'].sha256,
                'reference_scope':'Geometric references only; not atoms or adsorption sites.'})
            emit_hollow(canvas,'Cavity',world['hollow'])
            from ball_stick_scene import emit_ball_stick
            emit_ball_stick(canvas,'Water reference',structure['plan'])
            registry.get(node.kind).emit(canvas,'Annotations',node.geometry.payload,dict(node.style))
            path=out_dir/(identity+'.pptx');canvas.save(path)
            report=audit(path,require_native=True)
            if report['errors'] or report['warnings']: raise AssertionError(report)
            evidence=oracle(path,case,world,node.geometry.payload,structure)
            Presentation(path)
            with ZipFile(path) as archive:
                slide=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
                media=[n for n in archive.namelist() if n.startswith('ppt/media/')]
            if media: raise AssertionError('raster/media substitute')
            costs={'native_shapes_including_groups':len(slide.findall('.//p:sp',NS))+len(slide.findall('.//p:grpSp',NS)),
                   'native_paths':len(slide.findall('.//a:custGeom/a:pathLst/a:path',NS)),
                   'native_path_commands':sum(len(p) for p in slide.findall('.//a:custGeom/a:pathLst/a:path',NS)),
                   'gradient_stops':len(slide.findall('.//a:gs',NS)),
                   'receiver':asdict(world['finish'].cost), 'cavity':dict(world['hollow'].costs),
                   'feed':asdict(world['sweep'].cost),
                   'surface_reference_marks_and_wrapper':{'shapes':5,'path_commands':0,'gradient_stops':0},
                   'structure_inset':structure_cost,
                   'shadow':asdict(world['shadow'].cost) if enabled else None,
                   'annotations':{'shapes':node.geometry.shape_count,'commands':node.geometry.path_commands}}
            expected_shapes=(1+world['finish'].cost.shapes+world['sweep'].cost.shapes+5+
                dict(world['hollow'].costs)['shapes']+structure_cost['shapes']+
                node.geometry.shape_count+(world['shadow'].cost.shapes if enabled else 0))
            expected_commands=(world['finish'].cost.path_commands+world['sweep'].cost.commands+
                dict(world['hollow'].costs)['path_commands']+structure_cost['commands']+
                node.geometry.path_commands+(world['shadow'].cost.commands if enabled else 0))
            expected_stops=(world['finish'].cost.gradient_stops+world['sweep'].cost.stops+
                            structure_cost['stops'])
            if (expected_shapes!=costs['native_shapes_including_groups'] or
                    expected_commands!=costs['native_path_commands'] or expected_stops!=costs['gradient_stops']):
                raise AssertionError(('component declared cost differs from actual native XML',expected_shapes,expected_commands,expected_stops,costs))
            costs['component_cost_sum_matches_actual_native_xml']=True
            write_new(out_dir/(identity+'.parameters.json'),world['source'])
            write_new(out_dir/(identity+'.annotation-scene.json'),scene)
            write_new(out_dir/(identity+'.evidence.json'),{'oracle':evidence,'costs':costs,
                'audit':report,'font':asdict(face),'shadow_enabled':enabled,
                'powerpoint':{'render':'not run','native_edit':'not run','save_reopen':'not run'},
                'targets':{'root':['Receiver','Bent feed assembly','Cavity','Water reference','Annotations'],
                    'leaf':['Receiver / material/base',
                            next(s.get('name') for s in slide.findall('.//p:cNvPr',NS) if s.get('name','').startswith('Bent feed / ')),
                            next(s.get('name') for s in slide.findall('.//p:cNvPr',NS) if s.get('name','').startswith('Cavity / inner:')),
                            'Water reference / atom 1 / base-00'],
                    'edit_probe':{'root_move_px':[12,-6],'leaf_recolor':'E3A964',
                                  'save':'new independent path; reopen and inspect; do not overwrite generator output'}},
                'limitations':['Authored concept, no measured equipment or inferred chemistry.',
                    'Receiver shading and grains are visual proxies.',
                    'One directional hard shadow; same-source finite mesh, not a continuous swept-solid shadow certificate.',
                    'Hollow boundary uses explicit planar meridional stations and finite azimuth sectors.',
                    'Curved sweep shows native gradient patches with known possible PowerPoint seams.',
                    'Font evidence is local FreeType/RAQM, not PowerPoint calibration.',
                    'Native edits do not automatically replan geometry, shadows or labels.']})
            artifacts.append({'id':identity,'pptx':path.name,'sha256':sha256(path.read_bytes()).hexdigest(),
                              'costs':costs,'shadow_enabled':enabled})
        # Exact XML A/B guard ignores only the deliberately absent shadow root.
        roots=[]
        for suffix in ('off','on'):
            with ZipFile(out_dir/(case['id']+'-shadow-'+suffix+'.pptx')) as archive:
                root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
            for group in root.findall('.//p:grpSp',NS):
                identity=group.find('p:nvGrpSpPr/p:cNvPr',NS)
                if identity is not None and identity.get('name')=='Projected shadow': group.getparent().remove(group)
            # Shape IDs differ after the inserted shadow; compare every other
            # byte after removing those mechanical identity attributes only.
            for item in root.findall('.//p:cNvPr',NS): item.attrib.pop('id',None)
            roots.append(etree.tostring(root))
        if roots[0]!=roots[1]: raise AssertionError('shadow off/on changed nonshadow native content')
    source_paths = [Path(__file__),Path(__file__).with_name('r11_integrated_cases.py'),
        ROOT/'examples/curved_sweep_cases.py',ROOT/'examples/build_curve_scene_benchmark.py',
        *[ROOT/'scripts'/name for name in ('curved_sweep.py','hollow_revolution.py',
            'planar_shadows.py','visual_region.py','grain_texture.py','material_compiler.py',
            'scene_curve_arrows.py','scene_label.py','curve_route_planner.py','curve_arrows.py',
            'route_paths.py','label_layout.py','font_metrics.py','pptx_primitives.py',
            'structure_data.py','ball_stick_scene.py','sphere_material.py')],
        ROOT/'assets/material-recipes-v1.json',
        *[ROOT/'examples/data'/name for name in ('r11-water.xyz','r11-water-bonds.json','r11-water-source.json')]]
    sources={str(p.relative_to(ROOT)):sha256(p.read_bytes()).hexdigest() for p in source_paths}
    output_names=[case['id']+'.plans.json' for case in cases()]
    output_names.extend(row['id']+suffix for row in artifacts for suffix in
                        ('.pptx','.parameters.json','.annotation-scene.json','.evidence.json'))
    output_hashes={name:sha256((out_dir/name).read_bytes()).hexdigest() for name in output_names}
    write_new(out_dir/'benchmark-manifest.json',{'protocol':'r11-native-whole-figure-v1',
        'source_hashes':sources,'output_hashes':output_hashes,'artifacts':artifacts,
        'shadow_ab_nonshadow_native_xml_equal':True,
        'elapsed_seconds':perf_counter()-started,
        'command':'python -B examples/build_r11_integrated_benchmark.py --out-dir <new-directory>',
        'structure_inset':'RCSB CCD HOH ideal database structure; unchanged atom coordinates and explicit bonds; independent local view',
        'powerpoint':'not run'})
    return out_dir


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',type=Path,required=True)
    print(build(parser.parse_args().out_dir))
