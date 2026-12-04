# SPDX-License-Identifier: MIT
"""Six complete native pages with real aperture/floor and fake-hole controls."""
import argparse
from dataclasses import asdict,replace
from hashlib import sha256
import json
from math import cos,sin,pi
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from audit_pptx import audit
from pptx_primitives import Canvas
from hollow_revolution import prepare_hollow,emit_hollow,HollowMaterial
from hollow_revolution_cases import cases,oracle,decode,NS
from spatial_geometry import Camera


def sha(path):return sha256(Path(path).read_bytes()).hexdigest()


def write(path,data):
    with path.open('x') as stream:json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)


def disk(canvas,name,x,y,r,fill):
    # Native polygon circle, deliberately qualified as a 2D false-hole control.
    pts=tuple((x+r*cos(2*pi*j/64),y+r*sin(2*pi*j/64)) for j in range(64))
    return canvas.path(name,(('M',*pts[0]),*(('L',*p) for p in pts[1:]),('Z',)),fill,None,0)


def draw(case):
    scale=.5 if case['publication'] else 1
    c=Canvas(1200*scale,750*scale);background=case['background']
    c.rect('Background',0,0,1200*scale,750*scale,background)
    def text(name,s,x,y,w,h,size=13,color='486777'):
        return c.text(name,s,x*scale,y*scale,w*scale,h*scale,size*scale,color)
    text('Title',case['title'],45,22,1110,48,27,'263F4B')
    text('Scope','Opaque conceptual geometry / common outer and inner profile / fixed orthographic view',48,78,1110,30,12)
    camera=replace(case['camera'],origin=tuple(x*scale for x in case['camera'].origin),scale=case['camera'].scale*scale)
    plan=prepare_hollow(case['source'],camera,material=case['material'])
    emit_hollow(c,'Hollow',plan)
    text('Model caption','Outer wall, inner wall and rim are distinct native roles.',50,520,650,32,14)
    text('Thickness',f'Radial separation >= {case["source"].radial_thickness:.3g} model units; bottom {case["source"].bottom_thickness:.3g}',
         50,560,680,31,12)
    text('Geometry qualifier','Round sections are bounded polygonal approximations; no transparent/refraction model.',50,605,685,46,11)
    text('Cost',f'{dict(plan.costs)["shapes"]} native body shapes / {dict(plan.costs)["path_commands"]} commands',50,671,650,28,12)
    # A true behind-object in the same page stacking context is seen only when
    # the complete mesh leaves the axial view unpainted. It is not a dark fill.
    probe_camera=Camera(azimuth=13,elevation=89,origin=(945*scale,260*scale),scale=62*scale)
    probe=prepare_hollow(case['source'],probe_camera,material=case['material'])
    r=max(o for _,o,_ in case['source'].stations)*62*scale
    c.rect('Behind aperture magenta',945*scale-r-8*scale,250*scale,2*r+16*scale,10*scale,'C4528D')
    c.rect('Behind aperture gold',945*scale-r-8*scale,262*scale,2*r+16*scale,10*scale,'E2B65C')
    emit_hollow(c,'Axial probe',probe)
    text('Aperture caption','Same source: near-axial aperture probe',760,125,390,34,14)
    text('Aperture result','Through: stripe remains visible' if case['source'].floor_index==0 else 'Bottomed: real floor blocks stripe',
         760,373,390,34,12)
    text('Baseline caption','False-hole control: painted disk',760,450,390,33,14)
    c.rect('Behind false hole magenta',945*scale-r-8*scale,560*scale,2*r+16*scale,10*scale,'C4528D')
    c.rect('Behind false hole gold',945*scale-r-8*scale,572*scale,2*r+16*scale,10*scale,'E2B65C')
    disk(c,'False hole solid control',945*scale,570*scale,r,'819AA5')
    disk(c,'False hole painted cavity',945*scale,570*scale,case['source'].stations[-1][2]*62*scale,'263A44')
    text('Baseline result','Same outer/inner radii; dark paint blocks the stripe.',760,669,390,44,11)
    return c,plan,probe,scale


def verify(path,plan,probe,scale):
    report=audit(path,require_native=True)
    if report['errors'] or report['warnings']:raise AssertionError(report)
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('ZIP CRC')
        for member in archive.namelist():
            if member.endswith(('.xml','.rels')):etree.fromstring(archive.read(member))
        xml=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    costs={'shapes':len(xml.xpath('.//p:sp | .//p:grpSp',namespaces=NS)),
        'commands':len(xml.xpath('.//a:pathLst/a:path/*',namespaces=NS)),
        'stops':len(xml.xpath('.//a:gsLst/a:gs',namespaces=NS))}
    expected={'shapes':dict(plan.costs)['shapes']+dict(probe.costs)['shapes']+17,
        'commands':dict(plan.costs)['path_commands']+dict(probe.costs)['path_commands']+130,'stops':0}
    if costs!=expected:raise AssertionError(('whole-page native cost mismatch',costs,expected))
    result=oracle(path,plan.source,plan.camera,plan.geometry.segments,'Hollow')
    axis_result=oracle(path,probe.source,probe.camera,probe.geometry.segments,'Axial probe',grid=21)
    from shapely.geometry import Point
    center=Point(945*scale,260*scale)
    covers=[role for role,g,_ in decode(path,'Axial probe') if g.contains(center)]
    if plan.source.floor_index==0:
        if covers:raise AssertionError('true through center is painted over')
    elif covers!=['floor']:raise AssertionError(('real cavity floor missing',covers))
    Presentation(path)
    return {'native_page_costs':costs,'main_source_to_OOXML':result,'axial_source_to_OOXML':axis_result,
        'behind_object_center_roles':covers,'false_hole_control':'two filled native paths; stripe behind dark disk is occluded',
        'audit':{'errors':0,'warnings':0,'media':0}}


def build(out):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    manifest={'protocol':'hollow_revolution_benchmark_v1','base_commit':'acb4ada93034decdd0fdd3c681f3e5a237c379eb',
        'source_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),ROOT/'examples/hollow_revolution_cases.py',
            ROOT/'scripts/hollow_revolution.py',ROOT/'scripts/scene_hollow_revolution.py',ROOT/'tests/test_hollow_revolution.py',
            ROOT/'references/hollow-revolution.md']},
        'readonly_dependency_hashes':{f'scripts/{name}.py':sha(ROOT/'scripts'/(name+'.py')) for name in
            ('spatial_geometry','mesh_visibility','mesh_processing','planar_geometry','path_regions','pptx_primitives','scene_compiler')},
        'powerpoint':{'render':'not run','visual':'not run','native_edit':'not run','save_independent_reopen':'not run'},'cases':[]}
    for case in cases():
        start=perf_counter();canvas,plan,probe,scale=draw(case);target=out/(case['name']+'.pptx');canvas.save(target)
        evidence=verify(target,plan,probe,scale)
        params=out/(case['name']+'-parameters.json')
        write(params,{'main':plan.record(),'axial_probe':probe.record(),'page_scale':scale,
            'background':case['background'],'scientific_scope':'authored conceptual profiles, no measured dimensions/material data',
            'false_hole_control':{'overall_outer_radius':max(o for _,o,_ in plan.source.stations),
                'painted_upper_mouth_radius':plan.source.stations[-1][2],
                'scope':'same source radius declarations; 2D filled control, no inner wall or true cavity geometry'}})
        mesh=out/(case['name']+'-world-mesh.json')
        write(mesh,{'source':asdict(plan.source),'vertices':plan.geometry.mesh.vertices,'faces':plan.geometry.mesh.faces,
            'face_roles':plan.geometry.face_roles,'world_axis':'Y','unit':plan.source.unit,
            'normal_convention':'out of material; inner normals toward cavity','source_sha256':plan.source_sha256})
        manifest['cases'].append({'name':case['name'],'pptx':target.name,'pptx_sha256':sha(target),
            'source':asdict(plan.source),'camera':asdict(plan.camera),'material':asdict(plan.material),
            'parameters':params.name,'parameters_sha256':sha(params),'world_mesh':mesh.name,'world_mesh_sha256':sha(mesh),
            'body_costs':dict(plan.costs),'probe_costs':dict(probe.costs),'page_scale':scale,'evidence':evidence,
            'generation_verification_seconds':perf_counter()-start,'edit_cost':'one role/color connected region = one native shape',
            'powerpoint_targets':['Hollow','Hollow / inner:','Hollow / top_rim:','Hollow / floor:',
                'Axial probe','Behind aperture magenta','False hole painted cavity']})
    write(out/'manifest.json',manifest)
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',required=True)
    args=parser.parse_args();result=build(args.out_dir)
    print(json.dumps({'out':str(Path(args.out_dir).resolve()),'native_core_pages':len(result['cases']),'powerpoint':'not run'}))
