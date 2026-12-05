# SPDX-License-Identifier: MIT
"""Two parameter variants of a wholly SceneCompiler-authored spatial diagram."""
import argparse
from dataclasses import asdict
import hashlib
import json
from math import acos,cos,degrees,hypot,radians,sin
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
import scene_compiler
import scene_layout
import spatial_sweep_surface
import scene_spatial_sweep
import native_color_field
import curved_sweep
import pptx_primitives
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_spatial_sweep import register_spatial_sweep_scene
from spatial_sweep_cases import cases
from build_spatial_sweep_benchmark import decode_path,native_polygon,saved_oracle,N
from audit_pptx import audit

OWNED=('scripts/scene_spatial_sweep.py','tests/test_scene_spatial_sweep.py',
       'examples/build_scene_spatial_sweep_benchmark.py','references/scene-spatial-sweep.md')
RUNTIME=(scene_compiler,scene_layout,spatial_sweep_surface,scene_spatial_sweep,
         native_color_field,curved_sweep,pptx_primitives)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(v,f,indent=2,ensure_ascii=False,allow_nan=False);f.write('\n')
def registry():return register_spatial_sweep_scene(default_registry(),PreparedGeometry)
def term(value):return '('+(value.lstrip('=') if isinstance(value,str) else repr(value))+')'
def projection_expression(point,camera):
    """Existing arithmetic-only Scene expressions; literal orthographic angles."""
    a,e=radians(camera['azimuth']),radians(camera['elevation']);x,y,z=map(term,point)
    origin=camera.get('origin',(0,0));scale=term(camera.get('scale',1))
    return (f'{term(origin[0])}+{scale}*({x}*{cos(a)!r}-{z}*{sin(a)!r})',
            f'{term(origin[1])}+{scale}*({x}*{sin(a)*sin(e)!r}+{z}*{cos(a)*sin(e)!r}-{y}*{cos(e)!r})')


def make_scene(variant=0):
    if type(variant) is not int or variant not in (0,1):raise ValueError('variant must be 0 or 1')
    rows=cases();sources=(asdict(rows[0]['source']),asdict(rows[2]['source']))
    for source in sources:source['radii']=[[f'{r!r}*radius_factor' for r in row] for row in source['radii']]
    cameras=({'azimuth':25,'elevation':-15,'origin':[240,150],'scale':'view_scale'},
             {'azimuth':35,'elevation':-25,'origin':['receiver_x',310],'scale':'view_scale'})
    from_point=projection_expression(sources[0]['cubics'][-1][-1],cameras[0]);from_previous=projection_expression(sources[0]['cubics'][-1][-2],cameras[0])
    to_point=projection_expression(sources[1]['cubics'][0][0],cameras[1]);to_next=projection_expression(sources[1]['cubics'][0][1],cameras[1])
    parameters={'page_scale':1 if variant==0 else .88,'view_scale':38 if variant==0 else 40,
        'radius_factor':1 if variant==0 else .88,'receiver_x':770 if variant==0 else 815,
        'bridge_handle':.7,'head_length':9,'head_width':7,'light_x':-.4,'light_y':.7,'light_z':1,'ambient':.5}
    # Factor repeated projections into the established finite parameter DAG;
    # each arithmetic expression stays below the compiler's AST/length caps.
    for stem,values in (('feed_end',from_point),('feed_previous',from_previous),('product_start',to_point),('product_next',to_next)):
        for axis,value in zip(('x','y'),values):parameters[stem+'_'+axis]=value
    from_point=('feed_end_x','feed_end_y');from_previous=('feed_previous_x','feed_previous_y')
    to_point=('product_start_x','product_start_y');to_next=('product_next_x','product_next_y')
    control1=tuple(f'{term(p)}+bridge_handle*({term(p)}-{term(q)})' for p,q in zip(from_point,from_previous))
    control2=tuple(f'{term(p)}-bridge_handle*({term(q)}-{term(p)})' for p,q in zip(to_point,to_next))
    p0=sources[1]['cubics'][0][0];p1=sources[1]['cubics'][0][1]
    # Source endpoint direction is fixed world geometry in this example;
    # page scale, view scale, separation and radius remain Scene parameters.
    a,e=radians(35),radians(-25);d=tuple(b-a for a,b in zip(p0,p1))
    dx=d[0]*cos(a)-d[2]*sin(a);dy=d[0]*sin(a)*sin(e)+d[2]*cos(a)*sin(e)-d[1]*cos(e);length=hypot(dx,dy);dx/=length;dy/=length
    head=[['M',*to_point],['L',f'{term(to_point[0])}-head_length*{dx!r}-head_width*{dy!r}/2',f'{term(to_point[1])}-head_length*{dy!r}+head_width*{dx!r}/2'],
          ['L',f'{term(to_point[0])}-head_length*{dx!r}+head_width*{dy!r}/2',f'{term(to_point[1])}-head_length*{dy!r}-head_width*{dx!r}/2'],['Z']]
    scene={'schema_version':1,'page':{'width':1180,'height':660},
        'parameters':parameters,
        'metadata':{'scientific_scope':'Two explicit conceptual solid conduits; link denotes transfer between projected end-section centers, not a fused tube or measured flow.'},
        'objects':[{'id':'Background','type':'rect','geometry':{'x':0,'y':0,'width':1180,'height':660},'style':{'fill':'FFFFFF' if variant==0 else 'EAF1F4'}},
            {'id':'Title','type':'text','geometry':{'x':40,'y':28,'width':1100,'height':40,'text':'Coupled nonplanar transport paths'},'style':{'font_size':25,'text_color':'203849'}},
            {'id':'Apparatus','type':'group','transform':{'translate':[55,105],'scale':'page_scale'},'children':[
                {'id':'Conduits','type':'group','transform':{'translate':[20,10]},'children':[
                    {'id':identity,'type':'spatial_sweep','geometry':{'sweep':source,'camera':camera,
                        'appearance':{'base_rgb':rgb,'light':['light_x','light_y','light_z'],'ambient':'ambient'}},
                        'metadata':{'role':role}}
                    for identity,source,camera,rgb,role in zip(('Feed','Product'),sources,cameras,('82A7BA','B69870'),('feed conduit','product conduit'))]+[
                    {'id':'Endpoint transfer','type':'group','metadata':{'source':'Feed.end','target':'Product.start','protocol':'arithmetic projections of the same literal source endpoints/camera angles'},'children':[
                        {'id':'Transfer shaft','type':'path','geometry':{'commands':[['M',*from_point],['C',*control1,*control2,*to_point]]},'style':{'fill':None,'stroke':'365B70','line_width':1.8}},
                        {'id':'Transfer head','type':'path','geometry':{'commands':head},'style':{'fill':'365B70','stroke':None}}]},
                    {'id':'Transfer label','type':'text','geometry':{
                        'x':f'({term(from_point[0])}+{term(to_point[0])})/2-130','y':f'({term(from_point[1])}+{term(to_point[1])})/2+140',
                        'width':190,'height':28,'text':'Inter-conduit transfer'},'style':{'font_size':14,'text_color':'365B70'}}]}]},
            {'id':'Feed label','type':'text','geometry':{'x':0,'y':0,'width':'200*page_scale','height':'28*page_scale','text':'Variable-radius feed conduit'},
             'style':{'font_size':'15*page_scale','text_color':'365B70'},'layout':{'target':'Feed','self_anchor':'bottom_left','target_anchor':'top_left','offset':[0,'-18*page_scale']}},
            {'id':'Product label','type':'text','geometry':{'x':0,'y':0,'width':'215*page_scale','height':'28*page_scale','text':'Nonplanar receiving conduit'},
             'style':{'font_size':'15*page_scale','text_color':'6D583B'},'layout':{'target':'Product','self_anchor':'top_right','target_anchor':'bottom_right','offset':[0,'18*page_scale']}},
            {'id':'Scope','type':'text','geometry':{'x':40,'y':600,'width':1100,'height':28,
                'text':'Schematic solid circular sections; the arrow denotes coupling between end-section centers.'},'style':{'font_size':14,'text_color':'53697A'}}]}
    return json.loads(json.dumps(scene,allow_nan=False))


def prepared_nodes(compiler,scene):
    _,_,_,nodes,_=compiler.prepare(scene);result={}
    def walk(node):
        result[node.identity]=node
        for child in node.children:walk(child)
    for node in nodes:walk(node)
    return result


def saved_scene_oracle(path,scene,compiler,*,dense=False):
    nodes=prepared_nodes(compiler,scene);plans={identity:nodes[identity].geometry.payload for identity in ('Feed','Product')}
    with ZipFile(path) as z:root=etree.fromstring(z.read('ppt/slides/slide1.xml'))
    actual_shapes=len(root.xpath('//p:sp | //p:grpSp | //p:cxnSp',namespaces=N))
    actual_commands=sum(len(p) for p in root.findall('.//a:custGeom/a:pathLst/a:path',N))
    declared_shapes=sum(1 if n.kind=='group' else n.geometry.shape_count for n in nodes.values())
    declared_commands=sum(n.geometry.path_commands for n in nodes.values() if n.kind!='group')
    if (actual_shapes,actual_commands)!=(declared_shapes,declared_commands):raise AssertionError('Scene adapter aggregate cost mismatch')
    def shape(identity):
        matches=root.xpath('//p:sp[p:nvSpPr/p:cNvPr/@name=$name]',namespaces=N,name=identity)
        if len(matches)!=1:raise AssertionError('unique Scene leaf required: '+identity)
        return matches[0]
    shaft=decode_path(shape('Transfer shaft'));head=decode_path(shape('Transfer head'))
    start=dict(plans['Feed'].anchors)['end'];end=dict(plans['Product'].anchors)['start']
    error=max(hypot(a-b,c-d) for (a,c),(b,d) in ((shaft[0][1:],start),(shaft[-1][-2:],end),(head[0][1:],end)))
    if error>.0015:raise AssertionError('saved link does not meet transformed scientific endpoint anchors')
    def projected_derivative(plan,index,end):
        controls=plan.sweep.cubics[index];d=tuple(controls[3][k]-controls[2][k] for k in range(3)) if end else tuple(controls[1][k]-controls[0][k] for k in range(3))
        a,e=radians(plan.camera.azimuth),radians(plan.camera.elevation)
        return d[0]*cos(a)-d[2]*sin(a),d[0]*sin(a)*sin(e)+d[2]*cos(a)*sin(e)-d[1]*cos(e)
    angles=[]
    for actual,expected in ((tuple(shaft[1][k+1]-shaft[0][k+1] for k in range(2)),projected_derivative(plans['Feed'],-1,True)),
                            (tuple(shaft[1][k+5]-shaft[1][k+3] for k in range(2)),projected_derivative(plans['Product'],0,False))):
        angles.append(degrees(acos(max(-1,min(1,sum(a*b for a,b in zip(actual,expected))/(hypot(*actual)*hypot(*expected)))))))
    if max(angles)>.05:raise AssertionError('saved link endpoint tangent loses source direction')
    from shapely.geometry import LineString,Point,Polygon,box
    from shapely.ops import unary_union
    bodies=[]
    for identity in ('Feed','Product'):
        group=root.xpath('//p:grpSp[p:nvGrpSpPr/p:cNvPr/@name=$name]',namespaces=N,name=identity)[0]
        for leaf in group.findall('p:sp',N):
            meta=json.loads(leaf.find('p:nvSpPr/p:cNvPr',N).get('descr'))
            if meta['role']=='continuous-side' or meta['role'].endswith('cap'):bodies.append(native_polygon(decode_path(leaf)))
    body=unary_union(bodies);p0=shaft[0][1:];c=shaft[1];points=[]
    for j in range(513):
        t=j/512;s=1-t
        points.append(tuple(s**3*p0[k]+3*s*s*t*c[k+1]+3*s*t*t*c[k+3]+t**3*c[k+5] for k in range(2)))
    width=int(shape('Transfer shaft').find('p:spPr/a:ln',N).get('w'))/10160
    link_ink=LineString(points).buffer(width/2,cap_style='round').union(native_polygon(head))
    # Only explicit source/target attachment neighborhoods are exempt.
    attachment=Point(start).buffer(18).union(Point(end).buffer(18))
    body_link_area=body.intersection(link_ink.difference(attachment)).area
    text_body=text_link=0
    for identity in ('Feed label','Product label','Transfer label'):
        xfrm=shape(identity).find('p:spPr/a:xfrm',N);o=xfrm.find('a:off',N);e=xfrm.find('a:ext',N)
        x,y=int(o.get('x'))/10160,int(o.get('y'))/10160;w,h=int(e.get('cx'))/10160,int(e.get('cy'))/10160
        frame=box(x,y,x+w,y+h);text_body+=int(frame.intersects(body));text_link+=int(frame.intersects(link_ink))
    if text_body or text_link or body_link_area>1e-6:raise AssertionError(f'diagram ink/frame collision outside declared endpoint attachments: text_body={text_body}, text_link={text_link}, body_link_area={body_link_area}')
    suboracles={identity:saved_oracle(path,plan,identity,dense=dense) for identity,plan in plans.items()}
    return {'native_shapes':actual_shapes,'path_commands':actual_commands,'declared_shapes':declared_shapes,'declared_commands':declared_commands,
        'saved_anchor_error_px':error,'saved_endpoint_tangent_angle_degrees':angles,'sources':suboracles,
        'label_frame_body_hits':text_body,'label_frame_link_hits':text_link,'link_body_area_outside_18px_endpoint_attachments':body_link_area,
        'kernel_anchors':{identity:dict(plan.anchors) for identity,plan in plans.items()},
        'world_radii':{identity:plan.sweep.radii for identity,plan in plans.items()},
        'world_lights':{identity:plan.appearance.light for identity,plan in plans.items()},
        'PowerPoint':{'render':'not run','edit':'not run','save_reopen':'not run'}}


def build(out_dir):
    destination=Path(out_dir).absolute()
    if destination.exists() or destination.is_symlink():raise FileExistsError(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    owned={name:sha(ROOT/name) for name in OWNED}
    runtime={m.__name__:{'path':str(Path(m.__file__).resolve()),'sha256':sha(m.__file__)} for m in RUNTIME}
    staging=Path(tempfile.mkdtemp(prefix='.scene-spatial-',dir=destination.parent));started=time.perf_counter();artifacts=[]
    try:
        for variant in (0,1):
            scene=make_scene(variant);compiler=SceneCompiler(registry=registry());compiled=compiler.compile(scene)
            name=f'scene-spatial-{variant+1}';path=staging/(name+'.pptx');compiled.canvas.save(path);Presentation(path)
            report=audit(path,require_native=True)
            if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
            evidence=saved_scene_oracle(path,scene,compiler,dense=True)
            write(staging/(name+'.scene.json'),compiled.record());write(staging/(name+'-oracle.json'),evidence)
            artifacts.append({'file':path.name,'sha256':sha(path),'scene_source_sha256':compiled.source_sha256,'oracle':evidence,
                'PowerPoint':{'root':'Apparatus','sources':['Feed','Product'],'link':'Endpoint transfer',
                    'field':'Feed / side-field-*','cap':'Product / end-cap-*',
                    'actions':'Move Apparatus in a separate copy; independently recolor a field or visible cap, save then reopen. Manual source movement does not reroute the explicit path.',
                    'render':'not run','edit':'not run','save_reopen':'not run'}})
        if owned!={name:sha(ROOT/name) for name in OWNED} or any(sha(row['path'])!=row['sha256'] for row in runtime.values()):raise ValueError('source changed during Scene benchmark')
        write(staging/'benchmark-manifest.json',{'schema_version':1,'task':'R13 explicit spatial sweep Scene adapter','source_sha256':owned,'runtime':runtime,
            'artifacts':artifacts,'seconds':time.perf_counter()-started,'python':sys.executable,'PowerPoint':'not run',
            'contract':'All objects pass through SceneCompiler; same source endpoint/camera arithmetic drives explicit anchor link. World radii/light are independent of uniform page transforms.'})
        destination.mkdir()
        for source in staging.iterdir():os.link(source,destination/source.name)
        return destination
    finally:shutil.rmtree(staging)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',required=True);args=parser.parse_args();print(build(args.out_dir))
