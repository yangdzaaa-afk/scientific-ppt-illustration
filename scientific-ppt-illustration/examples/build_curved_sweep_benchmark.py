# SPDX-License-Identifier: MIT
"""Six same-source native A/B pages; no Office process or bitmap renderer."""
import argparse
from dataclasses import asdict, replace
import hashlib
import json
from math import sqrt, sin, cos, pi, radians
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from audit_pptx import audit
from pptx_primitives import Canvas
from curved_sweep import prepare_curved_sweep, emit_curved_sweep
from curved_sweep_cases import cases, source_mesh, spine_sample
from spatial_geometry import draw_mesh

N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
   'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
SOURCES=('scripts/curved_sweep.py','scripts/scene_curved_sweep.py',
         'examples/curved_sweep_cases.py','examples/build_curved_sweep_benchmark.py',
         'scripts/native_color_field.py','scripts/spatial_geometry.py','scripts/pptx_primitives.py')


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):
    with Path(path).open('x',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False);stream.write('\n')


def _dot(a,b):return sum(x*y for x,y in zip(a,b))
def _cross(a,b):return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
def _unit(v):
    length=sqrt(_dot(v,v));return tuple(x/length for x in v)


def source_surface(sweep,camera,segment,t,phi):
    """Independent frame from raw Bernstein spine, not production query/fit."""
    center,tangent,_,_=spine_sample(sweep,segment,t)
    view=camera.view_direction;e=_unit(_cross(tangent,view))
    f=_unit(tuple(v-tg*_dot(tangent,view) for v,tg in zip(view,tangent)))
    n=tuple(a*sin(phi)+b*cos(phi) for a,b in zip(e,f))
    world=tuple(c+sweep.radius*x for c,x in zip(center,n))
    return world,n,camera.project(world)[:2],tangent


def decode_path(shape):
    tr=shape.find('p:spPr/a:xfrm',N);off=tr.find('a:off',N);ext=tr.find('a:ext',N)
    origin=(int(off.get('x'))/10160,int(off.get('y'))/10160)
    extent=(int(ext.get('cx'))/10160,int(ext.get('cy'))/10160)
    path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',N)
    gw,gh=int(path.get('w')),int(path.get('h'));rows=[]
    for node in path:
        op={'moveTo':'M','lnTo':'L','cubicBezTo':'C','close':'Z'}[etree.QName(node).localname]
        coordinates=[]
        for p in node:
            coordinates.extend((origin[0]+int(p.get('x'))*extent[0]/gw,
                                origin[1]+int(p.get('y'))*extent[1]/gh))
        rows.append((op,*coordinates))
    return tuple(rows)


def decode_color(shape,point):
    tr=shape.find('p:spPr/a:xfrm',N);off=tr.find('a:off',N);ext=tr.find('a:ext',N)
    x,y=int(off.get('x'))/10160,int(off.get('y'))/10160
    w,h=int(ext.get('cx'))/10160,int(ext.get('cy'))/10160
    fill=shape.find('p:spPr/a:gradFill',N);lin=fill.find('a:lin',N)
    if lin.get('scaled')!='0':raise AssertionError('unexpected scaled gradient')
    angle=radians(int(lin.get('ang'))/60000);dx,dy=cos(angle),sin(angle)
    values=[dx*a+dy*b for a,b in ((x,y),(x+w,y),(x,y+h),(x+w,y+h))]
    fraction=max(0,min(1,(dx*point[0]+dy*point[1]-min(values))/(max(values)-min(values))))
    stops=[]
    for node in fill.find('a:gsLst',N):
        rgb=node.find('a:srgbClr',N)
        if rgb is None or rgb.find('a:alpha',N) is not None:raise AssertionError('not an opaque explicit RGB gradient')
        color=rgb.get('val');stops.append((int(node.get('pos'))/100000,tuple(int(color[i:i+2],16) for i in (0,2,4))))
    if not all(0<=p<=1 for p,_ in stops) or any(a[0]>=b[0] for a,b in zip(stops,stops[1:])):
        raise AssertionError('stop domain/order oracle failed')
    for (a,ca),(b,cb) in zip(stops,stops[1:]):
        if fraction<=b:
            ratio=(fraction-a)/(b-a);return tuple(u+(v-u)*ratio for u,v in zip(ca,cb))
    return stops[-1][1]


def _bezier(c,t):
    s=1-t
    return tuple(s**3*c[0][j]+3*s*s*t*c[1][j]+3*s*t*t*c[2][j]+t**3*c[3][j] for j in (0,1))


def saved_oracle(path,plan,group_name):
    """Decode saved OOXML; compare actual silhouettes/fills to independent source."""
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('ZIP CRC failure')
        root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
        if any(n.startswith('ppt/media/') for n in archive.namelist()):raise AssertionError('unexpected media')
        for name in archive.namelist():
            if name.endswith('.xml'):etree.fromstring(archive.read(name))
    groups=root.findall('.//p:grpSp',N)
    targets=[g for g in groups if g.find('p:nvGrpSpPr/p:cNvPr',N).get('name')==group_name]
    if len(targets)!=1:raise AssertionError('native sweep identity missing or ambiguous')
    group=targets[0];gt=group.find('p:grpSpPr/a:xfrm',N)
    if (gt.find('a:off',N).attrib!=gt.find('a:chOff',N).attrib
            or gt.find('a:ext',N).attrib!=gt.find('a:chExt',N).attrib):
        raise AssertionError('unaccounted group transform')
    shapes=group.findall('p:sp',N)
    if len(shapes)+1!=plan.cost.shapes:raise AssertionError('actual native shape count differs from plan')
    commands=stops=0;geometry=0.;color=0.;unit_error=0.;silhouette_dot=0.;end_disk_error=0.
    intervals=[l.interval for l in plan.layers if l.role=='side-gradient']
    contour=decode_path(shapes[0]);count=len(intervals)
    negatives=[];current=contour[0][1:]
    for row in contour[1:count+1]:
        if row[0]!='C':raise AssertionError('continuous silhouette was flattened')
        negatives.append((current,row[1:3],row[3:5],row[5:7]));current=row[5:7]
    positives=[];start=count+9
    current=contour[start-1][-2:]
    for row in contour[start:start+count]:
        positives.append((current,row[1:3],row[3:5],row[5:7]));current=row[5:7]
    for sign,cubics,entries in ((-1,negatives,intervals),(1,positives,list(reversed(intervals)))):
        for cubic,(segment,a,b) in zip(cubics,entries):
            for j in range(19):
                f=j/18;t=a+(b-a)*(f if sign<0 else 1-f)
                _,n,p,tangent=source_surface(plan.sweep,plan.camera,segment,t,sign*pi/2)
                q=_bezier(cubic,f)
                geometry=max(geometry,sqrt(sum((x-y)**2 for x,y in zip(p,q))))
                unit_error=max(unit_error,abs(_dot(n,n)-1),abs(_dot(n,tangent)))
                silhouette_dot=max(silhouette_dot,abs(_dot(n,plan.camera.view_direction)))
    patch_shapes=[]
    light=_unit(plan.appearance.light);base=tuple(int(plan.appearance.base_rgb[i:i+2],16) for i in (0,2,4))
    for shape,layer in zip(shapes,plan.layers):
        rows=decode_path(shape);commands+=len(rows)
        original=layer.commands
        if len(rows)!=len(original):raise AssertionError('saved command count differs')
        for actual,source in zip(rows,original):
            if actual[0]!=source[0] or any(abs(a-b)>.00071 for a,b in zip(actual[1:],source[1:])):
                raise AssertionError('saved native geometry exceeds shared lattice displacement')
        fill=shape.find('p:spPr/a:gradFill',N)
        if fill is not None:stops+=len(fill.find('a:gsLst',N))
        if layer.role in ('start-disk','end-disk'):
            segment,t=(0,0) if layer.role=='start-disk' else (len(plan.sweep.cubics)-1,1)
            center,_,normal,binormal=spine_sample(plan.sweep,segment,t)
            origin=plan.camera.project(center)[:2]
            a=plan.camera.coordinates(normal)[:2];b=plan.camera.coordinates(binormal)[:2]
            determinant=a[0]*b[1]-a[1]*b[0]
            if abs(determinant)<.025-1e-10:raise AssertionError('native end disk became degenerate')
            current=rows[0][1:]
            for row in rows[1:-1]:
                cubic=(current,row[1:3],row[3:5],row[5:7]);current=row[5:7]
                for k in range(17):
                    p=_bezier(cubic,k/16)
                    x,y=((p[j]-origin[j])/(plan.sweep.radius*plan.camera.scale) for j in (0,1))
                    u=(x*b[1]-y*b[0])/determinant;v=(a[0]*y-a[1]*x)/determinant
                    end_disk_error=max(end_disk_error,abs(u*u+v*v-1))
        if layer.role=='side-gradient':
            segment,a,b=layer.interval;patch_shapes.append(shape)
            for f in (0,.17,.51,.83,1):
                for j in range(21):
                    _,n,p,_=source_surface(plan.sweep,plan.camera,segment,a+(b-a)*f,-pi/2+pi*j/20)
                    br=plan.appearance.ambient+(1-plan.appearance.ambient)*max(0,_dot(n,light))
                    color=max(color,max(abs(x-y*br) for x,y in zip(decode_color(shape,p),base)))
    seam=0.
    for a,b,interval in zip(patch_shapes,patch_shapes[1:],intervals):
        segment,_,t=interval
        for j in range(41):
            _,_,p,_=source_surface(plan.sweep,plan.camera,segment,t,-pi/2+pi*j/40)
            seam=max(seam,max(abs(x-y) for x,y in zip(decode_color(a,p),decode_color(b,p))))
    if geometry>plan.tolerance.contour_px+.002:raise AssertionError('independent saved silhouette oracle failed')
    if end_disk_error>.003:raise AssertionError('independent saved circular end disk oracle failed')
    # A different finite grid can exceed the producer fit grid near ramp corners.
    if color>plan.tolerance.color_rgb+2.5 or seam>plan.tolerance.seam_rgb+2.5:
        raise AssertionError(('independent saved RGB measurement failed',color,seam,plan.tolerance))
    if commands!=plan.cost.commands or stops!=plan.cost.stops:raise AssertionError('actual path/stop billing differs')
    # All label/arrow geometry is deliberately separated below the full subject.
    text_frames=[]
    for shape in root.findall('.//p:sp',N):
        if not shape.findall('p:txBody//a:t',N):continue
        tr=shape.find('p:spPr/a:xfrm',N);off=tr.find('a:off',N);ext=tr.find('a:ext',N)
        y=int(off.get('y'))/10160;h=int(ext.get('cy'))/10160
        if y>200 and y<plan.bounds[3]+18:raise AssertionError('text frame approaches tube subject')
        text_frames.append((y,h))
    if plan.bounds[3]>=435:raise AssertionError('tube reaches protected flow arrow area')
    return {'saved_shapes':len(shapes)+1,'commands':commands,'stops':stops,
        'independent_source_normal_unit_orthogonality_max':unit_error,
        'independent_source_silhouette_n_dot_view_max':silhouette_dot,
        'measured_saved_end_disk_circle_residual':end_disk_error,
        'measured_saved_silhouette_px':geometry,'measured_saved_color_rgb':color,
        'measured_saved_interface_rgb':seam,'text_frames_checked':len(text_frames),
        'scope':'finite source and final-OOXML measurements; not renderer calibration',
        'PowerPoint':'not run'}


def _text(canvas,name,text,x,y,w,h,size):
    shape=canvas.text(name,text,x,y,w,h,size,'294653');frame=shape.text_frame
    frame.margin_left=frame.margin_right=frame.margin_top=frame.margin_bottom=0
    frame.word_wrap=False;frame.auto_size=MSO_AUTO_SIZE.NONE
    return shape


def build(out_dir):
    requested=Path(out_dir).expanduser().absolute()
    if requested.exists() or requested.is_symlink():raise FileExistsError('new benchmark output directory required')
    out=requested.resolve();out.parent.mkdir(parents=True,exist_ok=True)
    sources={name:sha(ROOT/name) for name in SOURCES};started=time.perf_counter();records=[]
    with tempfile.TemporaryDirectory(prefix='curved-sweep-',dir=out.parent) as temporary:
        stage=Path(temporary)
        for case in cases():
            before=time.perf_counter();plan=prepare_curved_sweep(case['sweep'],case['camera'],appearance=case['appearance'])
            prepare_seconds=time.perf_counter()-before
            canvas=Canvas(1200,675);canvas.rect('background',0,0,1200,675,case['background'])
            _text(canvas,'title',case['title']+' / continuous circular sweep',35,22,1120,38,23)
            _text(canvas,'subtitle','Same cubic, radius, world view/light, RGB, page and background; original conceptual geometry',35,67,1120,25,12)
            _text(canvas,'A-heading','A / sampled native mesh',80,130,450,30,17)
            _text(canvas,'B-heading','B / continuous silhouette + finite gradients',650,130,520,30,17)
            before=time.perf_counter();mesh=source_mesh(case['sweep']);mesh_prepare_seconds=time.perf_counter()-before
            a_camera=replace(case['camera'],origin=(330,300))
            before=time.perf_counter();mesh_group=draw_mesh(canvas,case['id']+'-mesh',mesh,a_camera,
                fill=case['appearance'].base_rgb,light=case['appearance'].light,ambient=case['appearance'].ambient,
                seam_width=0,max_shapes=1800)
            mesh_emit_seconds=time.perf_counter()-before
            name=case['id']+'-continuous'
            before=time.perf_counter();group=emit_curved_sweep(canvas,name,plan);emit_seconds=time.perf_counter()-before
            # Full native diagram: a separate chosen flow/force arrow, input/output
            # and parameters; its whole footprint is below both subjects.
            for prefix,x in (('A',330),('B',870)):
                _text(canvas,prefix+'-source','input / chosen centerline',x-210,445,200,22,11)
                _text(canvas,prefix+'-sink','output / constant radius',x+30,445,210,22,11)
                canvas.path(prefix+'-flow-shaft',(('M',x-150,495),('C',x-50,495,x+30,495,x+145,495)),None,'986A45',2)
                canvas.path(prefix+'-flow-head',(('M',x+150,495),('L',x+139,489),('L',x+139,501),('Z',)),'986A45')
                _text(canvas,prefix+'-flow-label','Chosen transport / loading direction',x-140,516,300,22,11)
            _text(canvas,'parameters',f'r = {case["sweep"].radius:.3f} model units  |  view az/el = {case["camera"].azimuth:g}/{case["camera"].elevation:g} deg  |  schematic geometry',35,575,1120,25,11)
            _text(canvas,'scope','B: continuous tube envelope; finite measured shading. A: discrete mesh. PowerPoint rendering / editing not run by worker.',35,625,1120,24,10)
            path=stage/(case['id']+'.pptx');canvas.save(path)
            report=audit(path,require_native=True)
            if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(('native audit failed',report))
            Presentation(path);oracle=saved_oracle(path,plan,name)
            counts_a={'shapes_including_group':len(mesh_group.shapes)+1,
                      'commands':sum(len(p) for p in mesh_group._element.xpath('.//a:custGeom/a:pathLst/a:path')),'stops':0}
            params={'case':{k:(asdict(v) if k in ('sweep','camera','appearance') else v) for k,v in case.items()},
                    'plan':plan.record(),'plan_sha256':plan.sha256,'saved_oracle':oracle,
                    'source_mesh':{'entry_point':'curved_sweep_cases.source_mesh','longitudinal_per_cubic':24,'radial':12,
                                   'vertices':len(mesh.vertices),'triangles':len(mesh.faces),'units':'same world model units as continuous source',
                                   'accuracy':'discrete reference, no exact-envelope equivalence guarantee'},
                    'baseline_camera':asdict(a_camera)}
            parameter_path=stage/(case['id']+'-parameters.json');write(parameter_path,params)
            # Standalone meshes can be passed directly to main's receiver shadow API.
            mesh_path=stage/(case['id']+'-source-mesh.json');write(mesh_path,{'vertices':mesh.vertices,'faces':mesh.faces,
                'sweep':asdict(case['sweep']),'camera':asdict(case['camera']),'light':case['appearance'].light,
                'scope':'discrete same-source reference, not continuous exact geometry'})
            records.append({'id':case['id'],'pptx':path.name,'sha256':sha(path),'bytes':path.stat().st_size,
                'parameters':parameter_path.name,'parameters_sha256':sha(parameter_path),
                'source_mesh':mesh_path.name,'source_mesh_sha256':sha(mesh_path),
                'A_native_cost':counts_a,'B_cost':asdict(plan.cost),
                'times_seconds':{'B_prepare':prepare_seconds,'B_emit_including_replay':emit_seconds,
                                 'A_mesh_prepare':mesh_prepare_seconds,'A_emit':mesh_emit_seconds},
                'editable_roles':sorted(set(l.role for l in plan.layers)),
                'PowerPoint':{'render':'not run','edit':'not run','move_group':name,
                              'recolor_leaf':group.shapes[1].name,'inspect':'continuous silhouette/end disks, curved light proxy, possible patch bands; no pixel smoothness assertion'},
                'native_audit':{'errors':0,'warnings':0,'media':0},'independent_saved_oracle':oracle})
        if sources!={name:sha(ROOT/name) for name in SOURCES}:raise RuntimeError('benchmark source changed before publication')
        manifest={'schema_version':1,'task':'R11 continuous curved sweep','base_commit':'acb4ada93034decdd0fdd3c681f3e5a237c379eb',
                  'source_sha256':sources,'artifacts':records,'elapsed_seconds':time.perf_counter()-started,
                  'runtime':{'executable':sys.executable,'python':sys.version,'platform':platform.platform()},
                  'PowerPoint':'not run','limits':list(plan.record()['limits']),
                  'visual_qualification':'All new pages need actual PowerPoint PNG review and edit/save/independent reopen by main.'}
        write(stage/'manifest.json',manifest)
        out.mkdir(exist_ok=False);reserved=out.stat();published={}
        try:
            for path in stage.iterdir():os.link(path,out/path.name);published[path.name]=path.stat()
        except BaseException:
            try:
                actual=out.lstat()
                if (actual.st_dev,actual.st_ino)==(reserved.st_dev,reserved.st_ino):
                    for name,expected in published.items():
                        target=out/name
                        if target.exists() and target.stat().st_ino==expected.st_ino:target.unlink()
                    try:out.rmdir()
                    except OSError:pass
            except FileNotFoundError:pass
            raise
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',required=True)
    args=parser.parse_args();result=build(args.out_dir)
    print(json.dumps({'output':str(Path(args.out_dir).absolute()),'pages':len(result['artifacts']),'PowerPoint':'not run'}))
