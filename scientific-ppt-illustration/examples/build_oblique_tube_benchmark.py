# SPDX-License-Identifier: MIT
"""Build labelled native PPTX plates and an independent dense ring-mesh audit."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from oblique_tube_surface import prepare_oblique_tube,emit_oblique_tube
from oblique_tube_cases import cases
from pptx_primitives import Canvas
from audit_pptx import audit
from pptx import Presentation
from lxml import etree


def projection(camera,point):
    """Expanded projection equations, independent of Camera.project()."""
    az=math.radians(camera.azimuth);el=math.radians(camera.elevation)
    x,y,z=point
    return (camera.origin[0]+camera.scale*(x*math.cos(az)-z*math.sin(az)),
            camera.origin[1]+camera.scale*(x*math.sin(az)*math.sin(el)+z*math.cos(az)*math.sin(el)-y*math.cos(el)))


def mesh_visible_points(tube,camera,axial=161,angular=721,disk_radial=41):
    """Independent front-visible dense ring mesh and visible end-face samples."""
    az=math.radians(camera.azimuth);el=math.radians(camera.elevation)
    view=(math.sin(az)*math.cos(el),math.sin(el),math.cos(az)*math.cos(el))
    slope=(tube.radius_end-tube.radius_start)/tube.length;points=[]
    cx,cy,cz=tube.center
    for i in range(axial):
        t=i/(axial-1);radius=tube.radius_start+t*(tube.radius_end-tube.radius_start)
        x=cx+tube.length*(t-.5)
        for j in range(angular):
            theta=2*math.pi*j/(angular-1);normal=(-slope,math.cos(theta),math.sin(theta))
            if sum(a*b for a,b in zip(normal,view))>=-1e-12:
                points.append(projection(camera,(x,cy+radius*math.cos(theta),cz+radius*math.sin(theta))))
    near=1 if view[0]>0 else 0;radius=tube.radius_end if near else tube.radius_start
    x=cx+tube.length*(near-.5)
    for i in range(disk_radial):
        radial=radius*i/(disk_radial-1)
        for j in range(angular-1):
            theta=2*math.pi*j/(angular-1)
            points.append(projection(camera,(x,cy+radial*math.cos(theta),cz+radial*math.sin(theta))))
    return points


def native_boundary(layer,steps=32):
    result=[];current=None
    for row in layer.commands:
        if row[0]=='M':current=(row[1],row[2]);result.append(current)
        elif row[0]=='L':current=(row[1],row[2]);result.append(current)
        elif row[0]=='C':
            controls=(current,*tuple(zip(row[1::2],row[2::2])))
            for i in range(1,steps+1):
                t=i/steps;q=1-t
                result.append(tuple(q**3*controls[0][k]+3*q*q*t*controls[1][k]+3*q*t*t*controls[2][k]+t**3*controls[3][k] for k in range(2)))
            current=controls[-1]
    return result


def support_oracle(prepared):
    mesh=mesh_visible_points(prepared.tube,prepared.camera)
    native=[p for layer in prepared.layers for p in native_boundary(layer)]
    worst=0.
    for i in range(1440):
        theta=2*math.pi*i/1440;nx,ny=math.cos(theta),math.sin(theta)
        a=max(p[0]*nx+p[1]*ny for p in native)
        b=max(p[0]*nx+p[1]*ny for p in mesh)
        worst=max(worst,abs(a-b))
    return {'oracle':'independent 161 x 721 front-visible circular ring mesh + near-cap disk; independent expanded camera; support envelope against pre-quantized prepared cubic-plan boundaries',
            'mesh_ring_vertices':161*721,'mesh_disk_samples':41*720,'support_directions':1440,
            'pre_quantized_plan_support_error_measured_px':worst,
            'native_control_displacement_bound_px':dict(prepared.evidence)['native_control_displacement_bound_px'],
            'kind':'dense measured support-function difference for pre-quantized plan commands; native quantization evidence is separate; neither is a global Hausdorff certificate or PowerPoint pixel error'}


def add_text(canvas,name,text,x,y,w,h,size=16,color='334B59'):
    shape=canvas.text(name,text,x,y,w,h,size,hex_color=color)
    return shape


def line(canvas,name,a,b,color='8398A3',width=1.2):
    return canvas.path(name,(('M',*a),('L',*b)),None,color,width)


def arrow(canvas,name,a,b,color='F7FBFC',width=2.5):
    dx=b[0]-a[0];dy=b[1]-a[1];length=math.hypot(dx,dy);ux,uy=dx/length,dy/length
    line(canvas,name+' shaft',a,(b[0]-9*ux,b[1]-9*uy),color,width)
    p1=(b[0]-12*ux+4.5*uy,b[1]-12*uy-4.5*ux)
    p2=(b[0]-12*ux-4.5*uy,b[1]-12*uy+4.5*ux)
    canvas.path(name+' arrowhead',(('M',*b),('L',*p1),('L',*p2),('Z',)),color)


def draw(case):
    canvas=Canvas(1200,675)
    canvas.rect('Background',0,0,1200,675,'F8FAFB')
    add_text(canvas,'Title',case['title'],58,27,1080,48,29,'263F4D')
    add_text(canvas,'Subtitle',case['subtitle'],61,80,1080,29,15,'607C8B')
    prepared=[]
    for name,tube,camera,style in case['tubes']:
        plan=prepare_oblique_tube(tube,camera,style=style)
        group=emit_oblique_tube(canvas,name,plan)
        prepared.append((name,plan,group))
    for index,(label,text_pos,target,color) in enumerate(case['labels']):
        x,y=text_pos
        add_text(canvas,f'Label {index+1}',label,x,y,245,30,16,color)
        sx=x+min(190,max(40,len(label)*7.2));sy=y+18
        line(canvas,f'Leader {index+1}',(sx,sy),target,color,1.1)
        canvas.ellipse(f'Leader dot {index+1}',target[0]-2.2,target[1]-2.2,4.4,4.4,color)
    if case['kind']=='flow':
        arrow(canvas,'Axial flow',(391,332),(510,332))
        arrow(canvas,'Axial flow 2',(667,332),(779,332))
        add_text(canvas,'Flow note','FLOW / REACTION',498,376,230,28,13,'F1F5F6')
    elif case['kind']=='cartridge':
        arrow(canvas,'Feed direction',(392,334),(505,334),'FFFFFF',2.2)
        canvas.rect('Electrical contact',1000,475,15,77,'BD7D45','855431')
        add_text(canvas,'Contact note','Electrical contact',846,562,250,24,13,'607C8B')
    else:
        arrow(canvas,'Transport direction',(425,383),(579,383))
        canvas.ellipse('Collector terminal',889,330,39,39,'D8E6EA','567684',width=1.4)
        add_text(canvas,'Scale note','Illustrative geometry · not a manufacturing drawing',346,603,520,25,12,'758B95')
    return canvas,prepared


def package(canvas,path):
    canvas.save(path)
    report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:
        raise AssertionError(report)
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('PPTX CRC error')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
    reopened=Presentation(path)
    return {'sha256':sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size,
            'slides':len(reopened.slides),'native_audit':{'errors':0,'warnings':0,'media_files':0},
            'zip_crc':'pass','xml_relationship_parse':'pass','python_pptx_readback':'pass',
            'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',type=Path,required=True)
    args=parser.parse_args(argv);out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    manifest={'protocol':'analytic_oblique_tube_benchmark_v1','cases':[],'limits':[
        'straight-axis circular frustum with positive endpoint radii and affine radius profile',
        'finite orthographic cameras only; perspective and nearly edge-on end caps refused',
        'opaque single-body visibility only; no transparency, arbitrary sweep or ray tracing',
        'RGB gradients are editable approximations, not calibrated PowerPoint pixels',
        'dense ring support oracle is measured, not a universal geometry error bound']}
    for case in cases():
        canvas,components=draw(case);component_records=[]
        for name,plan,group in components:
            oracle=support_oracle(plan)
            if oracle['pre_quantized_plan_support_error_measured_px']>.22:
                raise AssertionError((name,oracle))
            component_records.append({'name':name,'parameters':{'tube':asdict(plan.tube),'camera':asdict(plan.camera),
                    'style':asdict(plan.style),'tolerance':asdict(plan.tolerance),'budget':asdict(plan.budget)},
                'evidence':dict(plan.evidence),'layer_roles':[layer.role for layer in plan.layers],
                'gradient_angles':[layer.native_gradient_angle for layer in plan.layers],
                'oracle':oracle,
                'shapes':plan.shape_count,'path_commands':plan.path_commands,
                'native_gradients':len(plan.layers),
                'near_end':plan.near_end,'theta_visible':plan.theta_visible})
        path=out/(case['name']+'.pptx');file_record=package(canvas,path)
        slide_shapes=len(canvas.slide.shapes);slide_commands=len(canvas.slide._element.xpath('.//a:path/*'))
        case_record={'name':case['name'],'title':case['title'],'file':path.name,'components':component_records,
            'slide_native_shapes':slide_shapes,'slide_path_commands':slide_commands,'package':file_record}
        manifest['cases'].append(case_record)
    data=json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False).encode()
    (out/'benchmark-manifest.json').write_bytes(data)
    print(json.dumps({'out_dir':str(out),'cases':len(manifest['cases']),
        'pptx_sha256':{row['file']:row['package']['sha256'] for row in manifest['cases']},
        'max_pre_quantized_plan_support_error_px':max(component['oracle']['pre_quantized_plan_support_error_measured_px'] for row in manifest['cases'] for component in row['components'])},indent=2))


if __name__=='__main__':main()
