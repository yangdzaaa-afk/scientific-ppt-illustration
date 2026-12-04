# SPDX-License-Identifier: MIT
"""Same-input B ribbons / C circular solids; native proof is separate from PPT."""
import argparse
from dataclasses import asdict,replace
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from cylinder_bond_cases import cases,final_xml_oracle,N
from cylinder_bonds import (CylinderSolid,CylinderBondOptions,prepare_finite_cylinder,
    prepare_cylinder_bonds,emit_cylinder_bonds,annotation_geometry)
from ball_stick_scene import BallStickOptions,BallStickCamera,prepare_ball_stick,emit_ball_stick
from pptx_primitives import Canvas
from audit_pptx import audit


def digest(path):return sha256(path.read_bytes()).hexdigest()


def write(path,value):
    with path.open('x',encoding='utf-8') as stream:json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)


def native_cost(group):
    nodes=tuple(group._element.iter())
    return (sum(n.tag.rsplit('}',1)[-1] in ('sp','grpSp') for n in nodes),
        sum(len(n) for n in nodes if n.tag=='{'+N['a']+'}path' and n.get('w') is not None),
        sum(n.tag=='{'+N['a']+'}gs' for n in nodes))


def finite_probe(canvas,origin=(875,525)):
    camera=BallStickCamera(0,0,origin,85)
    options=CylinderBondOptions(radius=.14,color='718698')
    surface=prepare_finite_cylinder(CylinderSolid((-1.4,0,-.7),(1.4,0,.7),.14),camera,options=options)
    side=canvas.path('Finite cylinder / side',surface.side_commands,{'stops':surface.fill.drawing_stops(),'angle':surface.fill.angle})
    cap=canvas.path('Finite cylinder / visible end disc',surface.cap_commands,surface.cap_color)
    canvas.group('Finite cylinder section', [side,cap])
    canvas.text('End disc caption','Closed end disc: true projected circle',680,560,450,27,12,'435A6A')
    return {'solid':asdict(surface.solid),'camera':asdict(camera),'surface':asdict(surface),
        'note':'Detached display probe; connected bond end discs are internal to endpoint spheres and omitted'}


def build_page(case,out,*,probe=False):
    started=perf_counter();options=case['options'];camera=case['camera']
    if probe:camera=replace(camera,origin=(865,300))
    c=prepare_cylinder_bonds(case['structure'],camera,case['displays'],options=options)
    b_camera=replace(camera,origin=(camera.origin[0]-570,camera.origin[1]))
    b_options=BallStickOptions(bond_width=2*options.radius,multiple_spacing=options.multiple_spacing,
        bond_color=options.color,light=options.light,chord_tolerance_px=options.chord_tolerance_px)
    b=prepare_ball_stick(case['structure'],b_camera,case['displays'],options=b_options)
    canvas=Canvas(1200,675);canvas.rect('Paper',0,0,1200,675,case['background'])
    canvas.text('Title',case['name']+' | Same source, circular cross-section and local depth',36,22,1130,38,22,'243A49')
    canvas.text('B title','B  R11 finite planar ribbons',52,80,500,28,14,'526977')
    canvas.text('C title','C  Finite circular cylinders / shared world light',625,80,550,28,14,'526977')
    bg=emit_ball_stick(canvas,'B '+case['name'],b);cg=emit_cylinder_bonds(canvas,'C '+case['name'],c)
    if native_cost(cg)!=c.cost[:3]:raise AssertionError('C actual native cost differs')
    extra=finite_probe(canvas) if probe else None
    y=440 if probe else 515
    rows=[('Source','RCSB CCD HOH ideal / CC0 / angstrom' if case['family']=='water' else 'Package-authored explicit concept / angstrom'),
        ('Common controls','Coordinates, topology, camera, radii, base RGB, world light, width and spacing'),
        ('C model','Circular side normals and full-width sphere joins; separated opaque display solids')]
    for i,(label,text) in enumerate(rows):
        if probe and i>0:continue
        canvas.text('Panel '+label,label+': '+text,50,y+30*i,1090,28,11,'243A49')
    if probe:canvas.text('Finite caption','Cross-section / end-disc probe',680,468,440,26,12,'435A6A')
    path=out/(case['name']+('-probe' if probe else '')+'.pptx');canvas.save(path)
    result=audit(path,require_native=True)
    if result['errors'] or result['warnings'] or result['media_files']:raise AssertionError(result)
    from lxml import etree
    from pptx import Presentation
    with ZipFile(path) as archive:
        if archive.testzip():raise AssertionError('ZIP CRC')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
        xml=archive.read('ppt/slides/slide1.xml')
    Presentation(path)
    oracle=final_xml_oracle(xml,c)
    if oracle['errors']:raise AssertionError(oracle)
    record={'file':path.name,'sha256':digest(path),'source':c.structure.record(),'camera':asdict(camera),
        'displays':[asdict(d) for d in c.displays],'options':asdict(options),'plan_sha256':c.sha256,
        'C_cost':c.cost,'B_cost':native_cost(bg),'source_aware_geometry':annotation_geometry(c),'oracle':oracle,
        'finite_probe':extra,'seconds':perf_counter()-started,'audit':{'errors':0,'warnings':0,'media':0},
        'same_inputs':'B/C differ only ribbon versus circular-solid bond geometry, its true surface visibility and normal-derived transverse lighting; atom source/material/light unchanged',
        'PowerPoint':{'render':'not run','native_edit':'not run','save_reopen':'not run'},
        'targets':{'root':'C '+case['name'],'bond':'C '+case['name']+' / bond 1 / cylinder 0',
            'atom':'C '+case['name']+' / atom 1 / base-00','move_px':[10,-6],'recolor':'E3A964'}}
    write(path.with_suffix('.json'),record)
    print(path.name,c.cost,oracle['checked_samples'],'samples',oracle['wrong_samples'],'wrong',flush=True)
    return record


def build_composition(out):
    """One complete explicit structure with source/key panel and section zoom.

    The nonbonded site and all declared multiple connections remain in their
    source coordinates; the detached section is labelled a display explanation.
    """
    case=cases()[4];camera=replace(case['camera'],origin=(420,320),scale=110)
    plan=prepare_cylinder_bonds(case['structure'],camera,case['displays'],options=case['options'])
    canvas=Canvas(1200,675);canvas.rect('Paper',0,0,1200,675,'F4F7FA')
    canvas.text('Title','Explicit multi-bond structure | Circular solids and local occlusion',38,24,1120,38,22,'243A49')
    group=emit_cylinder_bonds(canvas,'Explicit structure',plan)
    if native_cost(group)!=plan.cost[:3]:raise AssertionError('composition cost')
    if plan.bounds[2]>730 or plan.bounds[1]<100 or plan.bounds[3]>540:raise AssertionError('protected source panel collision')
    canvas.rect('Source panel',785,128,365,286,'E4ECF2')
    rows=[('Explicit scientific source',16),('7 atoms / 3 supplied bonds',12),('Bond orders: 3, 1, 2',12),
        ('Atom 5: nonbonded spectator',12),('World unit: angstrom',12),('Radii and width: display controls',12),
        ('No valence, phase or bonds inferred',12),('Same world light for balls and rods',12)]
    for i,(text,size) in enumerate(rows):canvas.text('Panel '+str(i),text,802,145+i*31,330,28,size,'243A49')
    # A finite end is only visible here because this is a detached explanatory
    # section. Actual connected bond end discs remain inside the endpoint balls.
    extra=finite_probe(canvas,origin=(945,500))
    canvas.text('Section label','Detached display section (magnified)',780,436,380,28,12,'435A6A')
    canvas.text('Source footer','Package-authored conceptual coordinates and explicit topology; not an experimental phase.',48,592,1090,28,12,'435A6A')
    canvas.text('Domain footer','C: separated opaque circular solids outside incident endpoint spheres; native gradient appearance uncalibrated.',48,624,1100,24,10,'526977')
    path=out/'explicit-structure-composition.pptx';canvas.save(path);native=audit(path,require_native=True)
    if native['errors'] or native['warnings'] or native['media_files']:raise AssertionError(native)
    with ZipFile(path) as archive:oracle=final_xml_oracle(archive.read('ppt/slides/slide1.xml'),plan)
    if oracle['errors']:raise AssertionError(oracle)
    record={'file':path.name,'sha256':digest(path),'source':plan.structure.record(),'camera':asdict(camera),
        'displays':[asdict(d) for d in plan.displays],'options':asdict(plan.options),'plan_sha256':plan.sha256,
        'cost':plan.cost,'oracle':oracle,'source_aware_geometry':annotation_geometry(plan),'section':extra,
        'PowerPoint':{'render':'not run','native_edit':'not run','save_reopen':'not run'},
        'targets':{'root':'Explicit structure','bond':'Explicit structure / bond 1 / cylinder 0','atom':'Explicit structure / atom 5 / base-00'}}
    write(path.with_suffix('.json'),record)
    return record


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--probe',action='store_true');args=parser.parse_args(argv)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    records=[build_page(c,out,probe=args.probe) for c in (cases()[:1] if args.probe else cases())]
    if not args.probe:records.append(build_composition(out))
    sources=[ROOT/p for p in ('scripts/cylinder_bonds.py','scripts/scene_cylinder_bonds.py','tests/test_cylinder_bonds.py',
        'examples/cylinder_bond_cases.py','examples/build_cylinder_bond_benchmark.py','references/cylindrical-bonds.md')]
    dependencies=[ROOT/p for p in ('scripts/ball_stick_scene.py','scripts/structure_data.py','scripts/sphere_material.py',
        'scripts/native_color_field.py','scripts/path_regions.py','scripts/planar_geometry.py','scripts/path_geometry.py',
        'scripts/pptx_primitives.py','scripts/material_compiler.py','assets/material-recipes-v1.json',
        'examples/data/r11-water.xyz','examples/data/r11-water-bonds.json','examples/data/r11-water-source.json')]
    write(out/'benchmark-manifest.json',{'base':'bd5bee40e07134c3bf2b714db401ffc5ac54face','records':records,
        'source_sha256':{str(p.relative_to(ROOT)):digest(p) for p in sources},
        'read_only_dependency_sha256':{str(p.relative_to(ROOT)):digest(p) for p in dependencies},
        'PowerPoint':'not run','scope':'Finite separated opaque circular cylinders; endpoint-sphere joins; empirical native lighting, no general CSG/transparency/perspective'})


if __name__=='__main__':main()
