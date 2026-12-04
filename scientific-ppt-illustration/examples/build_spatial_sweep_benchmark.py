# SPDX-License-Identifier: MIT
"""Four same-source A/B pages and independent dense mathematical/OOXML checks."""
import argparse
from dataclasses import asdict,replace
import hashlib
import json
from math import atan2,cos,pi,radians,sin,sqrt
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import brentq
from shapely.geometry import Polygon,Point
from shapely.ops import unary_union
from lxml import etree
from pptx import Presentation
from pptx_primitives import Canvas
from spatial_geometry import Mesh,draw_mesh
from spatial_sweep_surface import prepare_spatial_sweep,emit_spatial_sweep
from spatial_sweep_cases import cases
from audit_pptx import audit

N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
SOURCES=('scripts/spatial_sweep_surface.py','examples/spatial_sweep_cases.py','examples/build_spatial_sweep_benchmark.py',
         'tests/test_spatial_sweep_surface.py','references/spatial-sweep-surfaces.md',
         'scripts/curved_sweep.py','scripts/native_color_field.py','scripts/spatial_geometry.py','scripts/path_geometry.py','scripts/pptx_primitives.py')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(v,f,indent=2,ensure_ascii=False,allow_nan=False);f.write('\n')
def unit(a):return a/np.linalg.norm(a)


class ReferenceSurface:
    """Independent power basis + adaptive DOP853 Bishop ODE, no production query."""
    def __init__(self,source):
        self.source=source;self.coefficients=[];self.radius=[];self.solutions=[];self.visible_cache={}
        for c,r in zip(source.cubics,source.radii):
            c=np.array(c);r=np.array(r)
            self.coefficients.append(np.array((c[0],3*(c[1]-c[0]),3*(c[2]-2*c[1]+c[0]),c[3]-3*c[2]+3*c[1]-c[0])))
            self.radius.append(np.array((r[0],3*(r[1]-r[0]),3*(r[2]-2*r[1]+r[0]),r[3]-3*r[2]+3*r[1]-r[0])))
        T=self.state(0,0)[1];n=np.array(source.initial_normal);n=unit(n-T*np.dot(n,T))
        for i in range(len(self.coefficients)):
            def derivative(t,n):
                _,T,Tprime,_,_,_=self.state(i,t)
                return -np.dot(Tprime,n)*T
            result=solve_ivp(derivative,(0,1),n,method='DOP853',rtol=2e-12,atol=2e-13,dense_output=True,max_step=1/32)
            if not result.success:raise AssertionError('independent Bishop integration failed')
            self.solutions.append(result.sol);n=result.y[:,-1]
    def state(self,i,t):
        p=self.coefficients[i];r=self.radius[i]
        C=p[0]+t*(p[1]+t*(p[2]+t*p[3]));D=p[1]+t*(2*p[2]+3*t*p[3]);A=2*p[2]+6*t*p[3]
        speed=np.linalg.norm(D);T=D/speed;Tp=(A-T*np.dot(T,A))/speed
        radius=r[0]+t*(r[1]+t*(r[2]+t*r[3]));rd=r[1]+t*(2*r[2]+3*t*r[3])
        return C,T,Tp,radius,rd,D
    def frame(self,i,t):
        C,T,Tp,r,rd,D=self.state(i,t);n=self.solutions[i](t);n=unit(n-T*np.dot(T,n));b=unit(np.cross(T,n))
        return C,T,n,b,r
    def section(self,i,t,theta):
        C,T,N,B,r=self.frame(i,t);_,_,Tp,_,rd,D=self.state(i,t)
        u=N*cos(theta)+B*sin(theta);u_theta=-N*sin(theta)+B*cos(theta)
        # Cross actual parametric tangents, rather than the production normal expression.
        Xt=D+rd*u-r*np.dot(Tp,u)*T;Xtheta=r*u_theta
        normal=unit(np.cross(Xtheta,Xt))
        return C+r*u,normal
    def visible(self,camera,i,t,fraction):
        key=(camera,i,t)
        if key not in self.visible_cache:
            C,T,N,B,r=self.frame(i,t);V=np.array(camera.view_direction)
            e=unit(np.cross(T,V));f=unit(V-T*np.dot(T,V))
            def angle(phi):
                u=e*sin(phi)+f*cos(phi)
                return atan2(np.dot(u,B),np.dot(u,N))
            def normaldot(phi):return np.dot(self.section(i,t,angle(phi))[1],V)
            lo=brentq(normaldot,-pi,0,xtol=2e-14);hi=brentq(normaldot,0,pi,xtol=2e-14)
            self.visible_cache[key]=(N,B,e,f,lo,hi)
        N,B,e,f,lo,hi=self.visible_cache[key]
        def theta(phi):
            u=e*sin(phi)+f*cos(phi)
            return atan2(np.dot(u,B),np.dot(u,N))
        return self.section(i,t,theta(lo+(hi-lo)*(fraction+1)/2))
    def mesh(self,longitudinal=24,radial=20):
        if type(longitudinal) is not int or not 4<=longitudinal<=160 or type(radial) is not int or not 8<=radial<=128:raise ValueError('bounded independent mesh samples required')
        rows=[(i,j/longitudinal) for i in range(len(self.coefficients)) for j in range(longitudinal)]+[(len(self.coefficients)-1,1.)]
        vertices=[tuple(self.section(i,t,2*pi*j/radial)[0]) for i,t in rows for j in range(radial)];faces=[];roles=[]
        for k in range(len(rows)-1):
            for j in range(radial):
                a=k*radial+j;b=k*radial+(j+1)%radial;c=(k+1)*radial+j;d=(k+1)*radial+(j+1)%radial
                faces.extend(((a,b,c),(b,d,c)));roles.extend(('side','side'))
        for ring,reverse,role in ((0,True,'start-cap'),(len(rows)-1,False,'end-cap')):
            center=len(vertices);vertices.append(tuple(self.state(*rows[ring])[0]))
            for j in range(radial):
                a=ring*radial+j;b=ring*radial+(j+1)%radial
                faces.append((center,b,a) if reverse else (center,a,b));roles.append(role)
        return Mesh(tuple(vertices),tuple(faces)),tuple(roles)


def decode_path(shape):
    x=shape.find('p:spPr/a:xfrm',N);o=x.find('a:off',N);e=x.find('a:ext',N)
    origin=np.array((int(o.get('x')),int(o.get('y'))))/10160;extent=np.array((int(e.get('cx')),int(e.get('cy'))))/10160
    path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',N);grid=np.array((int(path.get('w')),int(path.get('h'))));rows=[]
    for node in path:
        op={'moveTo':'M','lnTo':'L','cubicBezTo':'C','close':'Z'}[etree.QName(node).localname];values=[]
        for point in node:values.extend(origin+np.array((int(point.get('x')),int(point.get('y'))))*extent/grid)
        rows.append((op,*map(float,values)))
    return tuple(rows)


def native_polygon(commands):
    points=[];last=None
    for row in commands:
        if row[0]=='M':last=np.array(row[1:]);points.append(tuple(last))
        elif row[0]=='L':last=np.array(row[1:]);points.append(tuple(last))
        elif row[0]=='C':
            control=np.array((last,row[1:3],row[3:5],row[5:7]));p0=control[0];p1=3*(control[1]-control[0]);p2=3*(control[2]-2*control[1]+control[0]);p3=control[3]-3*control[2]+3*control[1]-control[0]
            ts=np.linspace(0,1,97)[1:];points.extend(map(tuple,p0+ts[:,None]*(p1+ts[:,None]*(p2+ts[:,None]*p3))));last=control[3]
    p=Polygon(points)
    if p.is_empty or not p.is_valid:raise AssertionError('saved native polygon is not simple')
    return p


def color_decoder(shape):
    tr=shape.find('p:spPr/a:xfrm',N);o=tr.find('a:off',N);e=tr.find('a:ext',N)
    x,y=int(o.get('x'))/10160,int(o.get('y'))/10160;w,h=int(e.get('cx'))/10160,int(e.get('cy'))/10160
    g=shape.find('p:spPr/a:gradFill',N);lin=g.find('a:lin',N)
    if lin.get('scaled')!='0':raise AssertionError('unknown native gradient scaling')
    q=radians(int(lin.get('ang'))/60000);direction=np.array((cos(q),sin(q)))
    corners=np.array(((x,y),(x+w,y),(x,y+h),(x+w,y+h)));values=corners@direction;low,span=float(min(values)),float(max(values)-min(values))
    positions=[];colors=[]
    for stop in g.findall('a:gsLst/a:gs',N):
        clr=stop.find('a:srgbClr',N);value=clr.get('val');positions.append(int(stop.get('pos'))/100000);colors.append(tuple(int(value[j:j+2],16) for j in (0,2,4)))
        alpha=clr.find('a:alpha',N)
        if alpha is not None and alpha.get('val')!='100000':raise AssertionError('unexpected nonopaque color field')
    colors=np.array(colors)
    def sample(point):
        u=np.clip((np.asarray(point)@direction-low)/span,0,1)
        return np.array([np.interp(u,positions,colors[:,j]) for j in range(3)])
    return sample


def saved_oracle(path,plan,root_name,*,dense=True):
    """Decode actual path/angle/stops, compare independent source and ray mesh."""
    ref=ReferenceSurface(plan.sweep)
    with ZipFile(path) as z:
        if z.testzip() is not None:raise AssertionError('ZIP CRC failure')
        for name in z.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(z.read(name))
        root=etree.fromstring(z.read('ppt/slides/slide1.xml'))
    groups=root.xpath('//p:grpSp[p:nvGrpSpPr/p:cNvPr/@name=$name]',namespaces=N,name=root_name)
    if len(groups)!=1:raise AssertionError('unique native component root required')
    group=groups[0];shapes=group.findall('p:sp',N);commands=stops=0;side=None;caps={};fields=[];covers=[]
    grid_displacement=0.;cap_residual=0.
    for shape,layer in zip(shapes,plan.layers):
        name=shape.find('p:nvSpPr/p:cNvPr',N);metadata=json.loads(name.get('descr'))
        if metadata['role']!=layer.role or metadata['plan_sha256']!=plan.sha256:raise AssertionError('saved role/source identity mismatch')
        actual=decode_path(shape);commands+=len(actual);stops+=len(shape.findall('p:spPr/a:gradFill/a:gsLst/a:gs',N))
        if not isinstance(layer.fill,str):
            gs=shape.findall('p:spPr/a:gradFill/a:gsLst/a:gs',N)
            actual_stops=tuple((int(s.get('pos')),s.find('a:srgbClr',N).get('val')) for s in gs)
            angle=shape.find('p:spPr/a:gradFill/a:lin',N)
            if actual_stops!=layer.fill.stops or int(angle.get('ang'))!=layer.fill.angle_units:raise AssertionError('saved native field stations differ from frozen field')
        elif shape.find('p:spPr/a:solidFill/a:srgbClr',N).get('val')!=layer.fill:raise AssertionError('saved solid role color differs from source plan')
        if len(actual)!=len(layer.commands):raise AssertionError('saved command cost mismatch')
        for raw,encoded in zip(layer.commands,actual):
            if raw[0]!=encoded[0]:raise AssertionError('saved native command type mismatch')
            grid_displacement=max(grid_displacement,max((abs(x-y) for x,y in zip(raw[1:],encoded[1:])),default=0))
            for value in encoded[1:]:
                if abs(value*1016-round(value*1016))>1e-7:raise AssertionError('saved path left shared 10EMU grid')
        poly=native_polygon(actual)
        if layer.role=='continuous-side':side=poly
        elif layer.role.endswith('cap'):
            caps[layer.role]=poly;i,t,sign=(0,0,-1) if layer.role=='start-cap' else (len(plan.sweep.cubics)-1,1,1)
            C,T,Nf,B,r=ref.frame(i,t);center=np.array(plan.camera.project(C)[:2])
            axes=np.column_stack((np.array(plan.camera.coordinates(Nf)[:2]),np.array(plan.camera.coordinates(B)[:2])))*r*plan.camera.scale
            inverse=np.linalg.inv(axes)
            for xy in poly.exterior.coords:
                uv=inverse@(np.array(xy)-center);cap_residual=max(cap_residual,abs(float(np.dot(uv,uv)-1)))
            base=np.array(tuple(int(plan.appearance.base_rgb[j:j+2],16) for j in (0,2,4)));L=unit(np.array(plan.appearance.light))
            expected=base*(plan.appearance.ambient+(1-plan.appearance.ambient)*max(0,float(np.dot(sign*T,L))))
            color=shape.find('p:spPr/a:solidFill/a:srgbClr',N).get('val');actual=np.array(tuple(int(color[j:j+2],16) for j in (0,2,4)))
            if max(abs(actual-expected))>.500001:raise AssertionError('end cap shading differs from independent cut-plane normal')
        elif layer.role=='side-field':fields.append((layer.interval,color_decoder(shape),actual))
        elif layer.role=='field-undercoat':covers.append(poly)
        if shape.findall('p:spPr/a:ln/a:solidFill',N):raise AssertionError('unrequested outline masks the surface')
    if len(shapes)+1!=plan.cost.shapes or commands!=plan.cost.commands or stops!=plan.cost.stops:raise AssertionError('actual native costs mismatch')
    if grid_displacement>.0005:raise AssertionError('native control quantization exceeds shared-grid budget')
    for p in covers:
        if not side.covers(p) or p.distance(side.boundary)<.023:raise AssertionError('saved internal undercoat expands silhouette')
    color_error=0.;normal_residual=0.;source_position_error=0.;silhouette_residual=0.;rmf_error=0.
    from spatial_sweep_surface import bishop_frame,surface_point
    for i in range(len(plan.sweep.cubics)):
        for t in np.linspace(0,1,33):
            f=bishop_frame(plan.sweep,i,float(t));C,T,Nf,B,r=ref.frame(i,t)
            rmf_error=max(rmf_error,float(np.linalg.norm(np.array(f.normal)-Nf)))
            for fraction in (-1,-.73,-.1,.51,1):
                world,n,_=surface_point(plan.sweep,plan.camera,i,float(t),fraction);target,actual=ref.visible(plan.camera,i,float(t),fraction)
                source_position_error=max(source_position_error,float(np.linalg.norm(np.array(world)-target)))
                normal_residual=max(normal_residual,float(np.linalg.norm(np.array(n)-actual)))
                if abs(fraction)==1:silhouette_residual=max(silhouette_residual,abs(float(np.dot(actual,plan.camera.view_direction))))
    base=np.array(tuple(int(plan.appearance.base_rgb[j:j+2],16) for j in (0,2,4)));L=unit(np.array(plan.appearance.light))
    for (i,a,b),decoder,_ in fields:
        for t in np.linspace(a,b,7):
            for fraction in np.linspace(-1,1,49):
                world,n=ref.visible(plan.camera,i,float(t),float(fraction));point=plan.camera.project(world)[:2]
                expected=base*(plan.appearance.ambient+(1-plan.appearance.ambient)*max(0,float(np.dot(n,L))))
                color_error=max(color_error,float(max(abs(decoder(point)-expected))))
    if normal_residual>1e-7 or source_position_error>1e-7 or rmf_error>1e-6 or silhouette_residual>1e-8 or cap_residual>.002:raise AssertionError('independent source normal/frame/silhouette/cap mismatch')
    # Independent mesh projects the entire closed source, including end disks.
    mesh,roles=ref.mesh(longitudinal=96 if dense else 40,radial=96 if dense else 40)
    coords=np.array([plan.camera.project(v) for v in mesh.vertices]);tri=coords[np.array(mesh.faces)];polygons=[]
    for points in tri:
        p=Polygon(points[:,:2])
        if p.area>1e-10:polygons.append(p)
    reference=unary_union(polygons);native=unary_union([side,*caps.values()])
    def exteriors(region):
        parts=tuple(region.geoms) if region.geom_type=='MultiPolygon' else (region,)
        return unary_union([p.exterior for p in parts]),sum(Polygon(r).area for p in parts for r in p.interiors),sum(len(p.interiors) for p in parts)
    native_outer,native_hole_area,native_holes=exteriors(native);reference_outer,reference_hole_area,reference_holes=exteriors(reference)
    # Overlay may produce arbitrarily narrow internal slits/microholes with a
    # long boundary. Measure sampled boundary-to-FILLED-SET distances in both
    # directions, and report the complete boundary Hausdorff separately. No
    # region is filled, repaired, buffered or discarded for these measurements.
    def samples(line):
        parts=tuple(line.geoms) if hasattr(line,'geoms') else (line,)
        return (Point(p) for part in parts for p in part.coords)
    distance=max(max((p.distance(reference) for p in samples(native_outer)),default=0),
                 max((p.distance(native) for p in samples(reference_outer)),default=0))
    area_difference=float(native.symmetric_difference(reference).area)
    full_boundary_distance=float(native.boundary.hausdorff_distance(reference.boundary))
    # Ray plane depth from independent dense triangles, preserving cap ownership.
    A=tri[:,0,:2];B=tri[:,1,:2];C=tri[:,2,:2];ab=B-A;ac=C-A;det=ab[:,0]*ac[:,1]-ab[:,1]*ac[:,0]
    valid=abs(det)>1e-10;ray_count=mismatch=0;skipped=0
    for x in np.linspace(native.bounds[0],native.bounds[2],37):
        for y in np.linspace(native.bounds[1],native.bounds[3],19):
            p=Point(x,y)
            if p.distance(native.boundary)<.15:skipped+=1;continue
            q=np.array((x,y))-A;u=np.zeros(len(tri));v=np.zeros(len(tri))
            u[valid]=(q[valid,0]*ac[valid,1]-q[valid,1]*ac[valid,0])/det[valid]
            v[valid]=(ab[valid,0]*q[valid,1]-ab[valid,1]*q[valid,0])/det[valid]
            inside=valid&(u>=-1e-9)&(v>=-1e-9)&(u+v<=1+1e-9);hits=np.where(inside)[0]
            ray_count+=1
            if not len(hits):
                mismatch+=int(native.covers(p));continue
            depth=tri[:,0,2]+u*(tri[:,1,2]-tri[:,0,2])+v*(tri[:,2,2]-tri[:,0,2]);owner=roles[int(hits[np.argmax(depth[hits])])]
            native_owner=next((role for role,poly in caps.items() if poly.covers(p)),'side' if side.covers(p) else 'outside')
            mismatch+=int(owner!=native_owner)
    if mismatch or distance>.13 or color_error>plan.tolerance.color_rgb+2.5:raise AssertionError(f'independent saved sweep oracle failed: ray={mismatch}, contour={distance}, RGB={color_error}, area={area_difference}, native={native.geom_type}:{native.area}:{native.bounds}, reference={reference.geom_type}:{reference.area}:{reference.bounds}, holes={native_holes}/{reference_holes}')
    return {'shapes':len(shapes)+1,'commands':commands,'stops':stops,'max_native_control_displacement_px':grid_displacement,
        'measured_dense_mesh_contour_distance_px':distance,'contour_metric':'symmetric sampled external-boundary to filled-set distance; not full-boundary Hausdorff',
        'measured_dense_mesh_area_difference_px2':area_difference,
        'full_union_boundary_distance_including_microholes_px':full_boundary_distance,
        'reference_overlay_holes':{'count':reference_holes,'total_area_px2':reference_hole_area},
        'native_overlay_holes':{'count':native_holes,'total_area_px2':native_hole_area},
        'independent_mesh':{'longitudinal':96 if dense else 40,'radial':96 if dense else 40,'faces':len(mesh.faces)},
        'source_position_residual_model':source_position_error,'normal_cross_tangents_residual':normal_residual,
        'Bishop_RK4_vs_DOP853_residual':rmf_error,'silhouette_normal_dot_view_residual':silhouette_residual,
        'saved_end_cap_ellipse_squared_radius_residual':cap_residual,
        'measured_saved_encoded_color_rgb':color_error,'rays':ray_count,'boundary_guarded_rays':skipped,'native_ray_role_mismatches':mismatch,
        'error_semantics':'measured finite source/OOXML/mesh comparisons, not a global Hausdorff or PowerPoint-pixel guarantee'}


def build(out_dir):
    destination=Path(out_dir).absolute()
    if destination.exists() or destination.is_symlink():raise FileExistsError(destination)
    destination.parent.mkdir(parents=True,exist_ok=True);before={s:sha(ROOT/s) for s in SOURCES};started=time.perf_counter();artifacts=[]
    # This staging directory is task-owned and never shares an already visible
    # output directory. Final publication is exclusive; no overwrite/cleanup of
    # any concurrent user directory.
    staging=Path(tempfile.mkdtemp(prefix='.spatial-sweep-',dir=destination.parent))
    try:
        for row in cases():
            source=row['source'];camera=row['camera'];appearance=row['appearance'];plan=prepare_spatial_sweep(source,camera,appearance=appearance)
            canvas=Canvas(width=1180,height=540);canvas.rect('Background',0,0,1180,540,row['background'])
            canvas.text('Title',row['title'],35,24,1100,35,size=24,hex_color='203849')
            canvas.text('A label','A  same source / flat mesh',45,91,480,26,size=17,hex_color='435A6A')
            canvas.text('B label','B  spatial cubic + continuous radius',625,91,510,26,size=17,hex_color='435A6A')
            ref=ReferenceSurface(source);mesh,_=ref.mesh(24,20)
            a_camera=replace(camera,origin=(camera.origin[0]-570,camera.origin[1]))
            A=draw_mesh(canvas,'A mesh',mesh,a_camera,fill=appearance.base_rgb,light=appearance.light,ambient=appearance.ambient,seam_width=0,max_shapes=4000)
            B=emit_spatial_sweep(canvas,'B spatial sweep',plan)
            canvas.text('A costs',f'{len(A.shapes)+1} shapes / discrete 24x20 per segment',45,422,510,23,size=13,hex_color='435A6A')
            canvas.text('B costs',f'{plan.cost.shapes} shapes / {plan.cost.commands} commands / {plan.cost.stops} stops',625,422,520,23,size=13,hex_color='435A6A')
            canvas.text('Parameters',f"az={camera.azimuth:g}, el={camera.elevation:g} | positive cubic radius | world light=(-.4,.7,1), ambient=.5",35,461,1110,23,size=13,hex_color='435A6A')
            canvas.text('Scope','Concept geometry; native gradient pixels uncalibrated. PowerPoint visual/edit validation: NOT RUN.',35,495,1110,21,size=12,hex_color='53697A')
            path=staging/(row['id']+'.pptx');canvas.save(path)
            native=audit(path,require_native=True)
            if native['errors'] or native['warnings'] or native['media_files']:raise AssertionError(native)
            oracle=saved_oracle(path,plan,'B spatial sweep');Presentation(path)
            params={**{k:v for k,v in row.items() if k not in ('source','camera','appearance')},'source':asdict(source),'camera':asdict(camera),'appearance':asdict(appearance),'plan':plan.record(),
                'A_sampling':{'longitudinal':24,'radial':20,'source':'independent power basis / adaptive Bishop reference'},'A_B_contract':'identical source/view/light/background/scale, horizontal translation only'}
            write(staging/(row['id']+'-parameters.json'),params);write(staging/(row['id']+'-oracle.json'),oracle)
            targets={'root':'B spatial sweep','field':next(s.name for s in B.shapes if '/ side-field-' in s.name),'cap':next((s.name for s in B.shapes if '-cap-' in s.name),None),
                'native_actions':'in a separate copy: move root +10,-6px; independently move/recolor a field/cap; save then close/reopen the task-created copy','PowerPoint':'not run'}
            artifacts.append({'file':path.name,'sha256':sha(path),'A_shapes':len(A.shapes)+1,'B_cost':asdict(plan.cost),'oracle':oracle,'PowerPoint':targets})
        if before!={s:sha(ROOT/s) for s in SOURCES}:raise ValueError('source changed during benchmark')
        write(staging/'benchmark-manifest.json',{'schema_version':1,'base':'cb8f9bd3eec31ad1194143b977ed19fa65ce12f0','source_sha256':before,'artifacts':artifacts,'generation_seconds':time.perf_counter()-started,
            'PowerPoint':'render/edit/save-reopen not run','environment':{'python':sys.executable,'numpy':np.__version__},'limits':'finite regular non-overlapping front-sheet domain; no arbitrary self-occlusion or pixel calibration'})
        # mkdir is the exclusive publication claim. Only this task's verified
        # staging files are linked; partial failure is left for inspection.
        destination.mkdir()
        for source in staging.iterdir():os.link(source,destination/source.name)
        return destination
    finally:
        shutil.rmtree(staging)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out-dir',required=True);args=p.parse_args();print(build(args.out_dir))
