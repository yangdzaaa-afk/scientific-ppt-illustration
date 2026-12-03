# SPDX-License-Identifier: MIT
"""Build bounded native capability probes, not a claim of complete Office coverage."""
from __future__ import annotations

import argparse
import hashlib
import json
from math import sin,cos,pi
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import Canvas,gradient,radial_gradient,MATERIALS
from advanced_drawingml import adjustable_frame,set_stroke,set_effects
from spatial_geometry import Camera,Mesh,draw_mesh,revolve_profile,loft_sections,transform_points
from path_algorithms import variable_width_outline,resample_polyline,simplify_polyline
from projected_illustration import native_metal_sphere
from edit_native import set_semantic_metadata
from audit_pptx import audit


def page(canvas,title,description):
    if len(canvas.slide.shapes):
        canvas.slide=canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    canvas.text('Title',title,48,24,1110,52,size=25)
    canvas.text('Subtitle',description,50,82,1100,62,size=13)


def label(canvas,name,text,x,y,width=300):
    canvas.text(name,text,x,y,width,60,size=14)


def build():
    c=Canvas(1200,675)
    page(c,'Adjustable frame and real aperture','One normalized wall adjustment, shared edge geometry and a background probe')
    for index,fraction in enumerate((.08,.15,.28)):
        x=80+index*370
        c.rect(f'Background probe {index}',x+65,170,105,290,'F0BC75')
        adjustable_frame(c,f'Frame {index}',x,200,240,230,wall_fraction=fraction)
        label(c,f'Frame label {index}',f'wall_fraction = {fraction:.2f}',x,485)
    label(c,'Scope','Rectangular handle only. Interactive handle dragging requires a separate edit check.',55,570,1090)

    page(c,'Native stroke properties','Independent dash, endpoint and compound-line settings; lengths are drawing points')
    for index,(dash,compound,end) in enumerate((('solid','sng','triangle'),('dash','sng','stealth'),
                                               ('dashDot','sng','diamond'),('solid','dbl','none'),
                                               ('solid','thickThin','arrow'))):
        y=185+index*78
        shape=c.path(f'Stroke {index}',[('M',340,y),('L',1060,y)],None)
        set_stroke(shape,'537A8B',width=3 if compound!='sng' else 1.8,cap='round',join='round',
                   dash=dash,compound=compound,tail=end)
        label(c,f'Stroke label {index}',f'{dash} / {compound} / {end}',60,y-18,270)

    page(c,'Native effects in a controlled comparison','Baseline, outside shadow, glow and soft edge use the same base circle')
    cases=[{},dict(shadow={'color':'233F4B','opacity':24,'blur':7,'distance':7,'angle':45}),
           dict(glow={'color':'6BAEC7','opacity':35,'radius':7}),dict(soft_edge=5)]
    for index,options in enumerate(cases):
        x=75+index*290
        shape=c.ellipse(f'Effect sample {index}',x,235,180,180,'91B4C1')
        set_effects(shape,**options)
        label(c,f'Effect label {index}',('Baseline','Outside shadow','Glow','Soft edge')[index],x,470,230)

    page(c,'One model, two mathematical cameras','Surface of revolution with opaque planar faces and a fixed light direction')
    profile=((45,0),(58,65),(48,100),(22,142),(22,188))
    mesh=revolve_profile(profile,segments=24)
    draw_mesh(c,'Orthographic vessel',mesh,Camera(origin=(315,490),scale=1.55),fill='A6BFCA')
    draw_mesh(c,'Perspective vessel',mesh,Camera(projection='perspective',origin=(880,490),scale=1.55,
                                              focal_distance=500),fill='A6BFCA')
    label(c,'Ortho label','Orthographic',170,535)
    label(c,'Perspective label','Perspective, focal distance 500',720,535,390)

    page(c,'Section loft and a chosen rotation pivot','Corresponding convex rings generate native face paths; no solid Boolean solver')
    sections=[]
    for height,radius,angle in ((0,65,0),(75,48,20),(165,75,-10)):
        ring=tuple((radius*sin(2*pi*i/6),height,radius*cos(2*pi*i/6)) for i in range(6))
        sections.append(transform_points(ring,rotation=(0,angle,0)))
    mesh=loft_sections(sections,caps=True)
    draw_mesh(c,'Original loft',mesh,Camera(origin=(320,480),scale=1.6),fill='BAA68F')
    rotated=Mesh(transform_points(mesh.vertices,pivot=(0,80,0),rotation=(0,0,22)),mesh.faces)
    draw_mesh(c,'Pivoted loft',rotated,Camera(origin=(880,480),scale=1.6),fill='BAA68F')
    label(c,'Loft label','Convex end caps and corresponding rings',110,555,490)
    label(c,'Pivot label','22 degrees about a local pivot',690,555,450)

    page(c,'Variable-width paths from a centerline','Arc-length sampling and bounded polyline simplification precede native closed bands')
    for index in range(3):
        y=220+index*120
        points=tuple((100+1000*t/60,y+24*sin(2*pi*t/60)) for t in range(61))
        points=simplify_polyline(points,tolerance=.4)
        widths=(lambda t:25) if index==0 else (lambda t:36*(1-t)) if index==1 else (lambda t:10+25*sin(pi*t))
        path=variable_width_outline(points,widths,samples=80)
        c.path(f'Variable band {index}',path,gradient([(0,'89AEBE',100),(50,'DCE9ED',100),(100,'658B9F',100)],90))
        label(c,f'Band label {index}',('Constant width','Tapered end','Wide center')[index],75,y+35,450)

    page(c,'Native material and layered highlights','Zero-extrusion metal beads and existing editable gradient recipes')
    for index,(material,color) in enumerate((('metal','B88763'),('softmetal','AEBCC4'),('matte','91AFB7'))):
        native_metal_sphere(c,f'Native bead {index}',230+index*360,315,80,color,material=material)
        label(c,f'Bead label {index}',material,160+index*360,460,240)
    label(c,'Material note','Appearance recipes express illustration choices, not measured optical constants.',60,570,1060)

    page(c,'A source for conservative local editing','The editor changes one named electrode while preserving manually adjusted neighboring objects')
    vessel=c.rect('User-positioned vessel',220,230,560,270,('AFCBD5',30),'6B8995')
    vessel.rotation=3
    electrode=c.rect('Working electrode',495,185,40,260,'A8B4BB','526976')
    set_semantic_metadata(electrode,{'id':'electrode_01','type':'electrode','material_id':'metal',
                                      'evidence':'conceptual test fixture'})
    caption=c.text('Editable label','Working electrode',760,225,330,45,size=18)
    c.formula_text('Protected formula','SO_4^2-',760,310,250,50,size=24)
    label(c,'Edit note','Targeted edits must retain the vessel rotation and the separate rich formula.',65,555,1070)
    return c


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args(argv)
    destination=args.out_dir.resolve()
    destination.mkdir(parents=True,exist_ok=False)
    canvas=build()
    target=destination/'capability-benchmark.pptx'
    canvas.save(target)
    report=audit(target,require_native=True)
    (destination/'structure-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    manifest={'schema_version':1,'source':'examples/build_capability_benchmark.py',
              'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'runtime_source_sha256':{
                  str(path.relative_to(Path(__file__).resolve().parents[1])):
                      hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in sorted((Path(__file__).resolve().parents[1]/'scripts').glob('*.py'))},
              'pptx':target.name,'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
              'slide_count':len(canvas.presentation.slides),'render_status':'not performed by builder',
              'visual_inspection':'pending','interactive_editing':'pending',
              'scope':'Eight bounded probes; not exhaustive validation of 110 requested capabilities.',
              'cases':['adjustable_frame','stroke','simple_effects','shared_camera_revolve',
                       'loft_pivot','variable_width','native_bead','targeted_editing_source']}
    (destination/'benchmark-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    if report['errors']:
        raise RuntimeError('Structural audit failed: '+repr(report['errors']))
    print(f'{len(canvas.presentation.slides)} native probe pages -> {target}')


if __name__=='__main__':
    main()
