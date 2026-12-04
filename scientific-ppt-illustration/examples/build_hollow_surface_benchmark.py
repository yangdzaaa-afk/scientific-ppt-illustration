# SPDX-License-Identifier: MIT
"""Same-source flat/continuous native hollow surfaces; worker never runs Office."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from pptx_primitives import Canvas
from hollow_revolution import HollowProfile,HollowMaterial,prepare_hollow,emit_hollow
from hollow_surface import prepare_hollow_surface,emit_hollow_surface
from spatial_geometry import Camera
from audit_pptx import audit
from hollow_surface_cases import cases,oracle,native_costs


def sha(path):return sha256(Path(path).read_bytes()).hexdigest()


def write(path,data):
    with Path(path).open('x') as stream:json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)


def probe(out):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    source=HollowProfile(((0,1.5,1.05),(3.3,1.5,1.05)),source_id='concept:probe-conduit')
    material=HollowMaterial()
    camera=Camera(azimuth=23,elevation=38,origin=(290,465),scale=85)
    c=Canvas(1100,650);c.rect('Background',0,0,1100,650,'FFFFFF')
    c.text('Title','Same-source hollow cylinder / continuous native field probe',30,20,1040,50,25,'263F4B')
    c.text('A caption','A  flat sector RGB',65,88,450,32,19,'263F4B')
    c.text('B caption','B  merged role / continuous field',610,88,450,32,19,'263F4B')
    a=prepare_hollow(source,camera,material=material)
    b=prepare_hollow_surface(source,replace(camera,origin=(camera.origin[0]+535,camera.origin[1])),material=material)
    for x in (camera.origin[0],camera.origin[0]+535):
        c.rect('Behind aperture magenta '+str(x),x-85,165,170,8,'C4528D')
        c.rect('Behind aperture gold '+str(x),x-85,177,170,8,'E2B65C')
    emit_hollow(c,'A',a);emit_hollow_surface(c,'B',b)
    c.text('Source qualifier','Same stations, source sectors, camera angles, scale, world light, base RGB and ambient. Only source normal field and region encoding change.',35,545,1030,43,12,'486777')
    c.text('Native costs',f'A {dict(a.costs)["shapes"]} shapes / {dict(a.costs)["path_commands"]} commands; B {dict(b.costs)["shapes"]} shapes / {dict(b.costs)["path_commands"]} commands / {dict(b.costs)["gradient_stops"]} stops',35,598,1030,28,13,'486777')
    target=out/'hollow-surface-probe.pptx';c.save(target)
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:raise AssertionError(report)
    params=out/'probe-parameters.json'
    write(params,{'A':a.record(),'B':b.record(),'PowerPoint':'not run','comparison_scope':'same geometric source; analytic smooth normals replace sector normals; no increased sectors/strokes'})
    manifest={'protocol':'hollow_surface_probe_v1','base_commit':'bd5bee40e07134c3bf2b714db401ffc5ac54face',
        'pptx':target.name,'pptx_sha256':sha(target),'parameters':params.name,'parameters_sha256':sha(params),
        'source_hashes':{str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'scripts/hollow_surface.py',Path(__file__))},
        'audit':{'errors':0,'warnings':0,'media':0},'A_costs':dict(a.costs),'B_costs':dict(b.costs),
        'PowerPoint':{'render':'not run','visual':'not run','edit':'not run'},
        'targets':['A','B','B / outer:','B / inner:','B / top_rim:','Behind aperture magenta'],
        'judge':'Compare inner/outer vertical facets and bright seams under same view/light; true aperture; rim contact. Do not accept solely from XML.'}
    write(out/'manifest.json',manifest)
    return manifest


def draw_case(case):
    """Six core pages each contain original and half-size same-source A/B."""
    c=Canvas(1200,980);c.rect('Background',0,0,1200,980,case['background'])
    c.text('Title',case['title'],38,20,1120,48,25,'263F4B')
    c.text('Scope','Authored conceptual opaque geometry / same source, view, light and RGB on A and B',40,76,1120,28,12,'486777')
    c.text('A caption','A  flat source sector RGB',58,113,500,30,17,'263F4B')
    c.text('B caption','B  continuous native role field',650,113,500,30,17,'263F4B')
    plans=[]
    for suffix,scale,y in (('',1.,480),(' publication',.5,830)):
        for name,x in (('A',300),('B',900)):
            camera=replace(case['camera'],origin=(x,y),scale=case['camera'].scale*scale)
            p=prepare_hollow(case['source'],camera,material=case['material']) if name=='A' else prepare_hollow_surface(case['source'],camera,material=case['material'])
            top=camera.project((0,case['source'].stations[-1][0],0))[1]
            r=case['source'].stations[-1][2]*camera.scale
            for i,color in enumerate(('C4528D','E2B65C')):
                c.rect(name+suffix+' behind aperture '+str(i),x-r-4,top+(-4+i*10)*scale,2*r+8,5*scale,color)
            (emit_hollow if name=='A' else emit_hollow_surface)(c,name+suffix,p)
            plans.append((name+suffix,p,scale))
        if suffix:
            c.text('Publication caption','Same source at half page scale: native geometry and color are reprepared',40,600,1120,32,13,'486777')
    p=plans[1][1]
    c.text('Material qualifier','Analytic cylinder normals + opaque Lambert RGB proxy; no transparency, refraction, measured material or pixel calibration.',40,890,1120,28,11,'486777')
    c.text('Cost',f'Original A {dict(plans[0][1].costs)["shapes"]} shapes; B {dict(p.costs)["shapes"]} shapes / {dict(p.costs)["path_commands"]} commands / {dict(p.costs)["gradient_stops"]} stops. Same source sectors: {p.geometry.segments}.',40,930,1120,28,12,'486777')
    return c,plans


def verify_case(target,plans):
    from zipfile import ZipFile
    from lxml import etree
    from pptx import Presentation
    from hollow_surface_cases import NS
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:raise AssertionError(report)
    results={}
    for name,p,scale in plans:
        smooth=name.startswith('B')
        e=oracle(target,p.source,p.camera,p.geometry.segments,name,material=p.material,
            grid=31,smooth=smooth,color_tolerance=p.options.color_error if smooth else 3.,expected_source_sha256=p.source_sha256)
        actual=native_costs(target,name);cost=dict(p.costs)
        for key in ('shapes','path_commands','gradient_stops'):
            if cost[key]!=actual[key]:raise AssertionError(('body native cost',name,key,cost,actual))
        results[name]=e
    with ZipFile(target) as archive:
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
        root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    actual={'shapes':len(root.findall('.//p:sp',NS))+len(root.findall('.//p:grpSp',NS)),
        'path_commands':len(root.findall('.//a:pathLst/a:path/*',NS)),
        'gradient_stops':len(root.findall('.//a:gsLst/a:gs',NS))}
    # One background + seven explanatory text boxes + eight behind stripes.
    expected={'shapes':sum(dict(p.costs)['shapes'] for _,p,_ in plans)+16,
        'path_commands':sum(dict(p.costs)['path_commands'] for _,p,_ in plans),
        'gradient_stops':sum(dict(p.costs)['gradient_stops'] for _,p,_ in plans)}
    if actual!=expected:raise AssertionError(('whole page cost',actual,expected))
    # Camera origin differs only by page placement. Both sizes keep physical
    # source/world light/material fixed; both A/B use identical closed meshes.
    for a,b in ((plans[0][1],plans[1][1]),(plans[2][1],plans[3][1])):
        if a.source!=b.source or a.material!=b.material or a.geometry!=b.geometry:
            raise AssertionError('A/B source mesh or shader inputs differ')
    Presentation(target)
    return {'native_page_costs':actual,'bodies':results,'audit':{'errors':0,'warnings':0,'media':0}}


def integrated(out):
    """Reuse verified R11 whole-figure APIs with a declared cylindrical source.

    The original tapered R11 source is not silently reinterpreted. This new
    constant-radius profile is explicit in the saved source and shadow mesh.
    """
    from dataclasses import asdict
    from zipfile import ZipFile
    from lxml import etree
    from r11_integrated_cases import cases as integrated_cases,prepare_world
    from build_r11_integrated_benchmark import prepare_structure,annotations,oracle as figure_oracle
    from planar_geometry import PolygonRegion
    from visual_region import emit_visual_region
    from planar_shadows import emit_planar_shadows
    from curved_sweep import emit_curved_sweep
    from ball_stick_scene import emit_ball_stick
    from edit_native import set_semantic_metadata
    from hollow_surface_cases import NS
    case={**integrated_cases()[0],'id':'continuous-cavity-feed',
        'title':'Continuous native walls around a true open cavity',
        'subtitle':'Shared world camera and light · actual hollow source shadow · native labels and C1 direction',
        'stations':((0,1.28,0),(.25,1.28,1.02),(2.5,1.28,1.02))}
    world=prepare_world(case);original=world['hollow']
    b=prepare_hollow_surface(original.source,world['camera'],material=original.material)
    if b.geometry!=original.geometry:raise AssertionError('integrated shadow/body source mesh mismatch')
    world['hollow']=b
    actual=PolygonRegion.from_polygons(b.outline_polygons)
    world['obstacles']=tuple((i,s,PolygonRegion.from_geometry(actual.to_geometry().buffer(.1,join_style=2)))
        if i=='cavity' else (i,s,r) for i,s,r in world['obstacles'])
    world['source']['planning_obstacle_contracts']['cavity']='Actual continuous native visible regions, holes preserved, plus .1px native guard.'
    world['source']['continuous_hollow']=b.record()
    world['source']['profile_adaptation']='New explicit constant outer1.28/inner1.02 profile; original R11 taper not supported by this adapter.'
    structure=prepare_structure(case)
    scene,node,registry,face=annotations(case,world,structure=structure)
    c=Canvas(1400,850);c.rect('Background',0,0,1400,850,case['background'])
    emit_visual_region(c,'Receiver',world['finish']);emit_planar_shadows(c,'Projected shadow',world['shadow'])
    feed=emit_curved_sweep(c,'Bent feed',world['sweep']);marks=[]
    for site in world['reference_sites']:
        x,y=site['page'];shape=c.ellipse('Surface references / '+site['id'],x-2.8,y-2.8,5.6,5.6,'F3CC81','FFF5DB',.55)
        set_semantic_metadata(shape,{'role':'illustrative-surface-reference',**site});marks.append(shape)
    mark_group=c.group('Surface references',marks);c.group('Bent feed assembly',[feed,mark_group])
    emit_hollow_surface(c,'Cavity',b);emit_ball_stick(c,'Water reference',structure['plan'])
    registry.get(node.kind).emit(c,'Annotations',node.geometry.payload,dict(node.style))
    target=out/'integrated-continuous-cavity.pptx';c.save(target)
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:raise AssertionError(report)
    evidence=figure_oracle(target,case,world,node.geometry.payload,structure)
    color_evidence=oracle(target,b.source,b.camera,b.geometry.segments,'Cavity',material=b.material,
        color_tolerance=b.options.color_error,expected_source_sha256=b.source_sha256)
    with ZipFile(target) as z:root=etree.fromstring(z.read('ppt/slides/slide1.xml'))
    costs={'shapes':len(root.findall('.//p:sp',NS))+len(root.findall('.//p:grpSp',NS)),
        'path_commands':len(root.findall('.//a:pathLst/a:path/*',NS)),
        'gradient_stops':len(root.findall('.//a:gs',NS))}
    structure_cost=dict(zip(('shapes','commands','stops','pair_tests'),structure['plan'].cost))
    expected={'shapes':1+world['finish'].cost.shapes+world['sweep'].cost.shapes+5+dict(b.costs)['shapes']+
        structure_cost['shapes']+node.geometry.shape_count+world['shadow'].cost.shapes,
        'path_commands':world['finish'].cost.path_commands+world['sweep'].cost.commands+dict(b.costs)['path_commands']+
        structure_cost['commands']+node.geometry.path_commands+world['shadow'].cost.commands,
        'gradient_stops':world['finish'].cost.gradient_stops+world['sweep'].cost.stops+structure_cost['stops']+dict(b.costs)['gradient_stops']}
    if costs!=expected:raise AssertionError(('integrated cost',costs,expected))
    write(out/'integrated-parameters.json',{'source':world['source'],'scene':scene,'font':asdict(face),
        'structure':structure['record'],'hollow':b.record(),'shadow':world['shadow'].record()})
    write(out/'integrated-evidence.json',{'figure':evidence,'hollow_source_color':color_evidence,'costs':costs,
        'PowerPoint':'not run','same_source_mesh_for_shadow':True,'no_native_dynamic_relayout':True})
    return {'name':'integrated-continuous-cavity','pptx':target.name,'pptx_sha256':sha(target),'costs':costs,
        'targets':['Cavity','Cavity / outer:','Cavity / inner:','Cavity / top_rim:','Projected shadow','Receiver','Annotations'],
        'scientific_scope':'Authored schematic; source HOH inset unchanged from retained RCSB data; no adsorption/transport/reaction claim.'}


def build(out):
    """Run only after main has judged the initial native probe in PowerPoint."""
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False);started=perf_counter();rows=[]
    for case in cases():
        start=perf_counter();canvas,plans=draw_case(case);target=out/(case['name']+'.pptx');canvas.save(target)
        evidence=verify_case(target,plans)
        write(out/(case['name']+'-parameters.json'),{'scientific_scope':case['scientific_scope'],
            'background':case['background'],'plans':{name:p.record() for name,p,_ in plans},
            'same_source_AB':True,'PowerPoint':'not run'})
        write(out/(case['name']+'-evidence.json'),evidence)
        b=plans[1][1]
        write(out/(case['name']+'-world-mesh.json'),{'source':asdict(b.source),
            'mesh':asdict(b.geometry.mesh),'roles':b.geometry.face_roles,'world_axis':'Y','unit':b.source.unit,
            'normal_convention':'out of material; inner wall normals toward cavity'})
        rows.append({'name':case['name'],'pptx':target.name,'pptx_sha256':sha(target),
            'A':dict(plans[0][1].costs),'B':dict(b.costs),
            'A_publication':dict(plans[2][1].costs),'B_publication':dict(plans[3][1].costs),
            'generation_verification_seconds':perf_counter()-start,
            'targets':['A','B','B / outer:','B / inner:','B / top_rim:','B publication'],
            'edit_cost':'One connected role region = one native editable shape; outer/inner stop edits each affect one role.'})
    full=integrated(out)
    own=[ROOT/'scripts'/n for n in ('hollow_surface.py','scene_hollow_surface.py')]
    own.extend(ROOT/'examples'/n for n in ('hollow_surface_cases.py','build_hollow_surface_benchmark.py'))
    own.extend((ROOT/'tests/test_hollow_surface.py',ROOT/'references/hollow-surfaces.md'))
    deps=['scripts/'+n+'.py' for n in ('hollow_revolution','scene_hollow_revolution','spatial_geometry','mesh_visibility',
        'native_color_field','path_regions','planar_geometry','pptx_primitives','scene_compiler','planar_shadows','visual_region',
        'curved_sweep','font_metrics','scene_curve_arrows','ball_stick_scene')]
    deps.extend('examples/'+n+'.py' for n in ('hollow_revolution_cases','r11_integrated_cases','build_r11_integrated_benchmark'))
    manifest={'protocol':'hollow_surface_benchmark_v1','base_commit':'bd5bee40e07134c3bf2b714db401ffc5ac54face',
        'source_hashes':{str(p.relative_to(ROOT)):sha(p) for p in own},
        'readonly_dependency_hashes':{n:sha(ROOT/n) for n in deps},
        'outputs':{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()},
        'cases':rows,'integrated':full,'elapsed_seconds':perf_counter()-started,
        'PowerPoint':{'render':'not run','visual':'not run','edit':'not run','save_reopen':'not run'},
        'limits':['Opaque constant outer/inner world-Y radii, orthographic5..80deg absolute elevation.',
            'Actual polygonal source visibility/outline; analytic smooth normal field is an explicit visual proxy.',
            'Finite encoded RGB probes and global lattice do not certify PowerPoint pixel interpolation/antialias seams.',
            'No taper, perspective, transparency or automatic native edit re-layout.']}
    write(out/'manifest.json',manifest);return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',required=True);parser.add_argument('--probe',action='store_true')
    args=parser.parse_args()
    result=probe(args.out_dir) if args.probe else build(args.out_dir)
    print(json.dumps({'out':str(Path(args.out_dir).resolve()),'pages':1 if args.probe else len(result['cases'])+1,'PowerPoint':'not run'}))
