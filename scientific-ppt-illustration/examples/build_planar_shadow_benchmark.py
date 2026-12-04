# SPDX-License-Identifier: MIT
"""Six native A/B pages and independent saved-OOXML ray visibility evidence."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from math import cos, sin, radians, hypot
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
from planar_geometry import PolygonRegion
from path_regions import prepare_native
from planar_shadows import prepare_planar_shadows,emit_planar_shadows
from planar_shadow_cases import cases,occluders
from spatial_geometry import MeshLayer,prepare_mesh_scene,emit_mesh_scene

NS={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


def native_shapes(path, group_name):
    """Decode integer path viewports and all group transforms, no production math."""
    with ZipFile(path) as archive:
        root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    groups=root.xpath('//p:grpSp[p:nvGrpSpPr/p:cNvPr/@name=$name]',namespaces=NS,name=group_name)
    if len(groups)!=1: raise AssertionError('shadow group identity')
    def transform(shape,point):
        parent=shape.getparent()
        while parent is not None:
            if parent.tag=='{'+NS['p']+'}grpSp':
                xfrm=parent.find('p:grpSpPr/a:xfrm',NS)
                off=xfrm.find('a:off',NS);ext=xfrm.find('a:ext',NS);chOff=xfrm.find('a:chOff',NS);chExt=xfrm.find('a:chExt',NS)
                point=tuple(float(off.get(axis))/10160+(point[i]-float(chOff.get(axis))/10160)*float(ext.get(size))/float(chExt.get(size)) for i,(axis,size) in enumerate((('x','cx'),('y','cy'))))
            parent=parent.getparent()
        return point
    result=[]
    for shape in groups[0].findall('.//p:sp',NS):
        name=shape.find('p:nvSpPr/p:cNvPr',NS).get('name')
        count=int(name.split(' / coverage ')[1].split(' of ')[0])
        pr=shape.find('p:spPr',NS);xfrm=pr.find('a:xfrm',NS)
        off=xfrm.find('a:off',NS);ext=xfrm.find('a:ext',NS)
        rings=[];ring=[]
        path_node=pr.find('a:custGeom/a:pathLst/a:path',NS)
        for command in path_node:
            kind=etree.QName(command).localname
            if kind=='close':
                rings.append(tuple(ring));ring=[];continue
            if kind not in ('moveTo','lnTo'):raise AssertionError('unexpected native command')
            point=command.find('a:pt',NS)
            p=(float(off.get('x'))/10160+float(point.get('x'))/float(path_node.get('w'))*float(ext.get('cx'))/10160,
               float(off.get('y'))/10160+float(point.get('y'))/float(path_node.get('h'))*float(ext.get('cy'))/10160)
            ring.append(transform(shape,p))
        if ring:raise AssertionError('unclosed native shadow')
        color=pr.find('a:solidFill/a:srgbClr',NS)
        alpha_node=color.find('a:alpha',NS)
        result.append({'name':name,'count':count,'rings':tuple(rings),'alpha':int(alpha_node.get('val'))/100000 if alpha_node is not None else 1.,'rgb':color.get('val')})
    return result


def inside_ring(point,ring):
    x,y=point;inside=False
    for a,b in zip(ring,ring[1:]+ring[:1]):
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:inside=not inside
    return inside


def ink(point,rings):
    return inside_ring(point,rings[0]) and not any(inside_ring(point,r) for r in rings[1:])


def boundary_distance(point,rings):
    best=float('inf')
    for ring in rings:
        for a,b in zip(ring,ring[1:]+ring[:1]):
            dx,dy=b[0]-a[0],b[1]-a[1];t=max(0,min(1,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/(dx*dx+dy*dy)))
            best=min(best,hypot(point[0]-a[0]-t*dx,point[1]-a[1]-t*dy))
    return best


def independent_project(camera,p):
    az,el=radians(camera.azimuth),radians(camera.elevation)
    return (camera.origin[0]+camera.scale*(p[0]*cos(az)-p[2]*sin(az)),
            camera.origin[1]+camera.scale*(p[0]*sin(az)*sin(el)+p[2]*cos(az)*sin(el)-p[1]*cos(el)))


def ray_triangle(point,direction,a,b,c):
    """Independent Moller-Trumbore nonnegative world ray; accepts sheet faces."""
    def sub(x,y):return tuple(u-v for u,v in zip(x,y))
    def dot(x,y):return sum(u*v for u,v in zip(x,y))
    def cross(x,y):return (x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0])
    e1,e2=sub(b,a),sub(c,a);h=cross(direction,e2);det=dot(e1,h)
    if abs(det)<1e-12:return False
    f=1/det;s=sub(point,a);u=f*dot(s,h)
    if u< -1e-10 or u>1+1e-10:return False
    q=cross(s,e1);v=f*dot(direction,q)
    if v< -1e-10 or u+v>1+1e-10:return False
    return f*dot(e2,q)>=-1e-10


def saved_oracle(path,case,plan,group_name='Projected shadow',grid=(77,59)):
    """Source rays vs saved coverage and alpha; boundary band explicitly omitted."""
    shapes=native_shapes(path,group_name)
    all_rings=tuple(r for s in shapes for r in s['rings'])
    source_domain=case['domain'].polygons
    uv=tuple(p for shell,holes in source_domain for ring in (shell,*holes) for p in ring)
    lo=(min(p[0] for p in uv),min(p[1] for p in uv));hi=(max(p[0] for p in uv),max(p[1] for p in uv))
    mismatch=0;alpha_error=0.;tested=0;omitted=0;holes=0;lit=0;shadowed=0;counts={}
    for ix in range(grid[0]):
        for iy in range(grid[1]):
            q=(lo[0]+(ix+.371)/grid[0]*(hi[0]-lo[0]),lo[1]+(iy+.613)/grid[1]*(hi[1]-lo[1]))
            receiver=case['receiver']
            point=tuple(receiver.origin[i]+q[0]*receiver.u[i]+q[1]*receiver.v[i] for i in range(3))
            page=independent_project(case['camera'],point)
            if boundary_distance(page,all_rings)<.004:
                omitted+=1;continue
            in_domain=any(inside_ring(q,shell) and not any(inside_ring(q,h) for h in holes_) for shell,holes_ in source_domain)
            expected=0
            if in_domain:
                for direction in case['light'].directions:
                    blocked=False
                    for _,mesh,_ in case['objects']:
                        for face in mesh.faces:
                            if any(ray_triangle(point,direction,mesh.vertices[face[0]],mesh.vertices[face[j]],mesh.vertices[face[j+1]]) for j in range(1,len(face)-1)):
                                blocked=True;break
                        if blocked:break
                    expected+=int(blocked)
            else:holes+=1
            active=[s for s in shapes if ink(page,s['rings'])]
            actual=max((s['count'] for s in active),default=0)
            # Reject actual positive-area repeated alpha, even equal levels.
            if len(active)>1 or actual!=expected:mismatch+=1
            alpha=1.
            for s in active:alpha*=1-s['alpha']
            alpha=1-alpha;target=case['style'].opacity*expected/len(case['light'].directions)
            alpha_error=max(alpha_error,abs(alpha-target));tested+=1
            lit+=int(expected==0 and in_domain);shadowed+=int(expected>0)
            counts[str(expected)]=counts.get(str(expected),0)+1
    if mismatch or alpha_error>5.00001e-6:raise AssertionError({'ray/native_mismatch':mismatch,'alpha_error':alpha_error})
    from shapely.geometry import Polygon
    native=[Polygon(s['rings'][0],s['rings'][1:]) for s in shapes]
    overlaps=sum(a.intersection(b).area for i,a in enumerate(native) for b in native[i+1:])
    vertices=tuple(p for s in shapes for ring in s['rings'] for p in ring)
    planned=tuple(p for layer in plan.layers for shell,holes_ in layer.quantized_polygons for ring in (shell,*holes_) for p in ring)
    native_residual=max(hypot(x-a,y-b) for (x,y),(a,b) in zip(vertices,planned))
    if len(vertices)!=len(planned) or native_residual>1e-9:raise AssertionError('actual XML differs from promised native mapping')
    return {'world_ray_samples':tested,'boundary_band_omitted':omitted,'boundary_band_page_px':.004,
            'ray_native_coverage_mismatch':mismatch,'maximum_alpha_error':alpha_error,'coverage_histogram':counts,
            'outside_receiver_samples':holes,'lit_receiver_samples':lit,'shadowed_samples':shadowed,
            'native_pair_overlap_area_px2':overlaps,'native_mapping_residual_px':native_residual,
            'scope':'independent finite rays/point-in-triangle and saved DrawingML; measured, not whole-domain or PowerPoint pixels'}


def write(path,data):
    with path.open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)


def sha(path):return sha256(path.read_bytes()).hexdigest()


def package(canvas,path):
    canvas.save(path);report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('ZIP CRC')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
    read=Presentation(path)
    return {'file':path.name,'sha256':sha(path),'bytes':path.stat().st_size,'slides':len(read.slides),
            'native_audit':{'errors':0,'warnings':0,'media':0},'ZIP_CRC':'pass','XML_parse':'pass','Python_readback':'pass',
            'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run'}


def draw_panel(canvas,case,with_shadow,shift):
    camera=replace(case['camera'],origin=(case['camera'].origin[0]+shift,case['camera'].origin[1]))
    name='B' if with_shadow else 'A'
    # Explicit layer contract: receiver -> shadow group -> complete opaque mesh.
    screen=[]
    for shell,holes in case['domain'].polygons:
        def project(ring):return tuple(camera.project(case['receiver'].world(p))[:2] for p in ring)
        screen.append((project(shell),tuple(project(h) for h in holes)))
    native=prepare_native(PolygonRegion.from_polygons(screen))
    canvas.path(name+' / Receiver',native.commands,case['receiver_rgb'],None)
    plan=prepare_planar_shadows(case['receiver'],case['domain'],occluders(case),camera,light=case['light'],style=case['style'])
    if with_shadow:emit_planar_shadows(canvas,'Projected shadow',plan)
    mesh=prepare_mesh_scene(tuple(MeshLayer(n,m,color) for n,m,color in case['objects']),camera,light=case['light'].directions[0],seam_width=0)
    emit_mesh_scene(canvas,name+' / Opaque components',mesh)
    anchor=camera.project(case['label_world'])[:2]
    tx=80+shift;ty=162
    canvas.text(name+' / Label',case['label'],tx,ty,400,30,16,'344E60')
    canvas.path(name+' / Label leader',(('M',tx+245,ty+30),('L',*anchor)),None,'7C919D',1.1)
    canvas.text(name+' / Comparison','B  /  Projected visibility shadow' if with_shadow else 'A  /  Same scene without cast shadow',72+shift,540,490,36,18,'2C4756')
    # One editable scientific relationship arrow outside the projected geometry.
    x=122+shift;y=485
    canvas.path(name+' / Transfer arrow',(('M',x,y),('L',x+210,y)),None,'6B8797',2)
    canvas.path(name+' / Transfer arrowhead',(('M',x+210,y),('L',x+199,y-5),('L',x+199,y+5),('Z',)),'6B8797')
    canvas.text(name+' / Transfer label','Conceptual transfer',x+20,y+8,240,28,13,'6B8797')
    return plan,mesh


def build(out_dir):
    out_dir=Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():raise FileExistsError(out_dir)
    # Lazy optional-backend refusal occurs before creating any output directory.
    source_cases=cases()
    out_dir.mkdir(parents=True)
    records=[];started=perf_counter()
    for case in source_cases:
        start=perf_counter();canvas=Canvas(1200,675)
        canvas.rect('Background',0,0,1200,675,case['background'])
        canvas.text('Title',case['title'],52,28,1100,44,27,'283F50')
        canvas.text('Parameters',case['subtitle'],56,82,1080,32,16,'6B7D88')
        plan_a,mesh_a=draw_panel(canvas,case,False,0)
        plan_b,mesh_b=draw_panel(canvas,case,True,580)
        canvas.text('Boundary statement','Three equal-weight directional samples; schematic finite visibility quadrature, not a physical area emitter.',56,608,1090,32,13,'6B7D88')
        path=out_dir/(case['id']+'.pptx');entry=package(canvas,path)
        adjusted=dict(case);adjusted['camera']=plan_b.camera
        oracle=saved_oracle(path,adjusted,plan_b)
        # Identical A/B mesh path commands/colors except declared x translation.
        with ZipFile(path) as archive:
            root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
        def mesh_signature(prefix):
            group=root.xpath('//p:grpSp[p:nvGrpSpPr/p:cNvPr/@name=$name]',namespaces=NS,name=prefix+' / Opaque components')[0]
            values=[];frames=[]
            for shape in group.findall('.//p:sp',NS):
                pr=shape.find('p:spPr',NS)
                values.append((etree.tostring(pr.find('a:custGeom',NS)).decode(),pr.find('a:solidFill/a:srgbClr',NS).get('val')))
                frame=pr.find('a:xfrm',NS);off=frame.find('a:off',NS);ext=frame.find('a:ext',NS)
                frames.append(tuple(int(n.get(k)) for n,k in ((off,'x'),(off,'y'),(ext,'cx'),(ext,'cy'))))
            return values,frames
        sig_a,frames_a=mesh_signature('A');sig_b,frames_b=mesh_signature('B')
        if sig_a!=sig_b:raise AssertionError('A/B mesh geometry/paint differs')
        if any((b[0]-a[0],b[1]-a[1],b[2]-a[2],b[3]-a[3])!=(580*10160,0,0,0) for a,b in zip(frames_a,frames_b)):
            raise AssertionError('A/B world geometry changed beyond page comparison translation')
        shadow_group=root.xpath('//p:grpSp[p:nvGrpSpPr/p:cNvPr/@name="Projected shadow"]',namespaces=NS)[0]
        actual_shadow_shapes=1+len(shadow_group.findall('.//p:sp',NS))
        actual_shadow_commands=sum(len(p) for p in shadow_group.findall('.//a:custGeom/a:pathLst/a:path',NS))
        if (actual_shadow_shapes,actual_shadow_commands)!=(plan_b.cost.shapes,plan_b.cost.commands):
            raise AssertionError('declared shadow cost differs from saved XML')
        parameters={'id':case['id'],'receiver':asdict(case['receiver']),'domain':case['domain'].polygons,
                    'objects':[{'name':n,'mesh':asdict(m),'rgb':c} for n,m,c in case['objects']],
                    'camera_A':asdict(plan_a.camera),'camera_B':asdict(plan_b.camera),'light':asdict(case['light']),
                    'style':asdict(case['style']),'background':case['background'],'A_B_difference':'only projected shadow and horizontal comparison placement'}
        write(out_dir/(case['id']+'-parameters.json'),parameters)
        write(out_dir/(case['id']+'-shadow-plan.json'),plan_b.record())
        entry.update({'id':case['id'],'shadow_cost':asdict(plan_b.cost),'native_overlap_px2':plan_b.native_overlap_area,
                      'whole_page_shapes_and_groups':len(root.xpath('//p:sp | //p:grpSp',namespaces=NS)),
                      'whole_page_custom_path_commands':sum(len(p) for p in root.findall('.//a:custGeom/a:pathLst/a:path',NS)),
                      'same_mesh_render_cost_A_B':{'shapes':mesh_a.shape_count,'commands':mesh_a.path_commands},
                      'native_receiver_leakage_px2':plan_b.native_receiver_leakage_area,'native_area_error_envelope_px2':plan_b.native_area_error_envelope,
                      'max_vertex_displacement_px':max(l.max_vertex_displacement for l in plan_b.layers),
                      'alpha_levels':sorted({l.native_alpha for l in plan_b.layers}),'oracle':oracle,
                      'same_mesh_custom_geometry_and_rgb':'byte-equal serialized A/B custom geometry and color',
                      'generation_save_audit_oracle_seconds':perf_counter()-start,
                      'PowerPoint_targets':{'root':'Projected shadow','leaf': 'Projected shadow / coverage '+str(plan_b.layers[0].count)+' of '+str(plan_b.cost.samples)+' / island 1',
                          'move_root_px':[10,-6],'recolor_leaf_rgb':'E3A964','save_reopen':'new independent copy; no automatic shadow recomputation'}})
        records.append(entry)
    source_names=('scripts/planar_shadows.py','scripts/scene_planar_shadows.py','tests/test_planar_shadows.py','examples/planar_shadow_cases.py','examples/build_planar_shadow_benchmark.py','references/planar-shadows.md')
    source_hashes={p:sha(ROOT/p) for p in source_names if (ROOT/p).exists()}
    dependency_names=('scripts/spatial_geometry.py','scripts/planar_geometry.py','scripts/path_regions.py',
                      'scripts/path_geometry.py','scripts/pptx_primitives.py','scripts/drawingml.py',
                      'scripts/advanced_drawingml.py','scripts/scene_compiler.py','scripts/audit_pptx.py')
    manifest={'schema':1,'title':'Real planar receiver shadows, six native same-scene A/B pages','artifacts':records,
              'source_sha256':source_hashes,'total_generation_seconds':perf_counter()-started,
              'read_only_dependency_sha256':{p:sha(ROOT/p) for p in dependency_names},
              'scope':'opaque face-soup union shadows on one planar receiver; no global scene visibility or physical area-light calibration',
              'PowerPoint':'not run','artifact_sha256':{p.name:sha(p) for p in sorted(out_dir.iterdir()) if p.is_file()}}
    write(out_dir/'benchmark-manifest.json',manifest)
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',required=True)
    args=parser.parse_args();result=build(args.out_dir)
    print(json.dumps({'pages':len(result['artifacts']),'seconds':result['total_generation_seconds'],'out_dir':str(Path(args.out_dir).resolve())}))
