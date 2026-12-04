# SPDX-License-Identifier: MIT
"""Seven full native Scene IR diagrams and independent final-XML ink oracles."""
import argparse
import ast
from dataclasses import fields,is_dataclass
import hashlib
import json
from math import acos,degrees,hypot
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from audit_pptx import audit
from font_metrics import resolve_font,measure_text,TextRun
from planar_geometry import PolygonRegion
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_curve_arrows import register_curve_arrow_scene
from curve_scene_cases import build_cases

N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
   'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
EMU=10160.


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,value):
    with Path(path).open('x') as stream:json.dump(value,stream,indent=2,ensure_ascii=False,allow_nan=False)


def record(value):
    if type(value) is PolygonRegion:return {'polygons':record(value.polygons),'max_vertices':value.max_vertices}
    if is_dataclass(value):return {f.name:record(getattr(value,f.name)) for f in fields(value)}
    if isinstance(value,(list,tuple)):return [record(x) for x in value]
    if isinstance(value,dict):return {k:record(v) for k,v in value.items()}
    if isinstance(value,Path):return str(value)
    return value


def numeric(value,parameters):
    if isinstance(value,(int,float)) and not isinstance(value,bool):return float(value)
    expression=ast.parse(value.lstrip('='),mode='eval').body
    def run(node):
        if isinstance(node,ast.Constant):return float(node.value)
        if isinstance(node,ast.Name):return numeric(parameters[node.id],parameters)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):return -run(node.operand)
        if isinstance(node,ast.BinOp):
            a,b=run(node.left),run(node.right)
            if isinstance(node.op,ast.Add):return a+b
            if isinstance(node.op,ast.Sub):return a-b
            if isinstance(node.op,ast.Mult):return a*b
            if isinstance(node.op,ast.Div):return a/b
        raise AssertionError('oracle example expression is unsupported')
    return run(expression)


def metadata(shape):
    rows=shape.xpath('./p:nvSpPr/p:cNvPr/a:extLst/a:ext/* | ./p:nvGrpSpPr/p:cNvPr/a:extLst/a:ext/*',namespaces=N)
    rows=[item for item in rows if item.tag.rsplit('}',1)[-1]=='metadata']
    return json.loads(rows[0].text) if rows else {}


def through_groups(shape,point):
    for group in shape.iterancestors('{'+N['p']+'}grpSp'):
        tr=group.find('p:grpSpPr/a:xfrm',N)
        off,ext,ch,ce=(tr.find('a:'+tag,N) for tag in ('off','ext','chOff','chExt'))
        point=tuple(float(off.get(k))+(x-float(ch.get(k)))*float(ext.get(d))/float(ce.get(d))
                    for x,k,d in zip(point,('x','y'),('cx','cy')))
    return tuple(x/EMU for x in point)


def native_path(shape):
    path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',N)
    transform=shape.find('p:spPr/a:xfrm',N)
    off,ext=transform.find('a:off',N),transform.find('a:ext',N)
    def point(p):
        xy=tuple(float(off.get(k))+float(p.get(k))/float(path.get(s))*float(ext.get(d))
                 for k,s,d in (('x','w','cx'),('y','h','cy')))
        return through_groups(shape,xy)
    rows=[]
    for command in path:
        tag=command.tag.rsplit('}',1)[-1]
        if tag=='close':rows.append(('Z',))
        else:rows.append(({'moveTo':'M','lnTo':'L','cubicBezTo':'C'}[tag],*(point(p) for p in command)))
    line=shape.find('p:spPr/a:ln',N)
    width=float(line.get('w','0'))/EMU if line is not None else 0.
    for group in shape.iterancestors('{'+N['p']+'}grpSp'):
        tr=group.find('p:grpSpPr/a:xfrm',N)
        ext,ce=tr.find('a:ext',N),tr.find('a:chExt',N)
        sx,sy=float(ext.get('cx'))/float(ce.get('cx')),float(ext.get('cy'))/float(ce.get('cy'))
        if abs(sx-sy)>1e-12:raise AssertionError('anisotropic group output')
        width*=sx
    return tuple(rows),width


def native_text_box(shape):
    transform=shape.find('p:spPr/a:xfrm',N);off,ext=transform.find('a:off',N),transform.find('a:ext',N)
    a=through_groups(shape,(float(off.get('x')),float(off.get('y'))))
    b=through_groups(shape,(float(off.get('x'))+float(ext.get('cx')),float(off.get('y'))+float(ext.get('cy'))))
    return *a,*b


def polygon_from_path(rows):
    from shapely.geometry import Polygon,LineString
    from shapely.ops import polygonize,unary_union
    rings=[];points=[]
    for row in rows:
        if row[0]=='M':points=[row[1]]
        elif row[0]=='L':points.append(row[1])
        elif row[0]=='Z':
            if points[-1]!=points[0]:points.append(points[0])
            rings.append(tuple(points))
        else:raise AssertionError('obstacle/head should have only linear contours')
    signed=[]
    for ring in rings:
        area=sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(ring,ring[1:]))
        signed.append((1 if area>0 else -1,Polygon(ring)))
    # Interpret the saved contours' actual nonzero winding, including holes.
    cells=tuple(polygonize(unary_union([LineString(ring) for ring in rings])))
    filled=[cell for cell in cells if sum(sign for sign,p in signed if p.covers(cell.representative_point()))!=0]
    result=unary_union(filled)
    if not result.is_valid or result.is_empty:raise AssertionError('invalid saved native fill')
    return result


def angle(a,b):
    return degrees(acos(max(-1.,min(1.,sum(x*y for x,y in zip(a,b))/hypot(*a)/hypot(*b)))))


def oracle(path,source,payload,compiled):
    """Independent source rings, font frames and Bernstein final-XML geometry."""
    from shapely.geometry import Polygon,LineString,Point,box
    from shapely.ops import unary_union
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('ZIP CRC')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
        slide=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    leaves=slide.xpath('.//p:sp',namespaces=N)
    named={item.find('p:nvSpPr/p:cNvPr',N).get('name'):item for item in leaves}
    root=source['objects'][1];identity=root['id'];geometry=root['geometry'];params=source.get('parameters',{})
    scale=numeric(root['transform']['scale'],params)
    translation=tuple(numeric(x,params) for x in root['transform']['translate'])
    if compiled.layout is not None:
        delta=compiled.layout.translations[identity];translation=tuple(a+b for a,b in zip(translation,delta))
    point=lambda p:tuple(t+scale*numeric(x,params) for t,x in zip(translation,p))
    obstacles={};outline_errors=[]
    for row in geometry['obstacles']:
        parts=row.get('parts',[row])
        expected=unary_union([Polygon([point(p) for p in part['outer']],[[point(p) for p in hole] for hole in part.get('holes',[])]) for part in parts])
        shape=named[identity+'/obstacle:'+row['id']]
        rows,width=native_path(shape);native=polygon_from_path(rows)
        error=expected.hausdorff_distance(native);outline_errors.append(error)
        if error>.002:raise AssertionError('native obstacle differs from source rings')
        obstacles['obstacle:'+row['id']]=native.buffer(width/2,quad_segs=64) if width else native
    labels={};text_errors=[];actual_text_frames={}
    label_rows={row['id']:row for row in geometry['labels']}
    for text in payload.labels.texts:
        leaf=named[identity+'/labels/label:'+text.local_id];meta=metadata(leaf)
        frame=tuple(meta['diagnostics']['layout_frame'])
        actual=native_text_box(leaf)
        if not (frame[0]-.0001<=actual[0]<=actual[2]<=frame[2]+.0001 and frame[1]-.0001<=actual[1]<=actual[3]<=frame[3]+.0001):
            raise AssertionError('native text frame leaves its routing protection')
        row=label_rows[text.local_id]
        if ''.join(leaf.xpath('.//a:t/text()',namespaces=N))!=row['text']:
            raise AssertionError('native protected label text differs from source')
        if 'fixed_top_left' in row:
            metrics=measure_text((TextRun(row['text']),),resolve_font('Arial'),size=numeric(row['size'],params))
            x,y=point(row['fixed_top_left']);expected=(x,y,x+metrics.box_size[0]*scale,y+metrics.box_size[1]*scale)
            error=max(abs(a-b) for a,b in zip(frame,expected));text_errors.append(error)
            if error>1e-8:raise AssertionError('protected label frame differs from independently measured source')
        rectangle=box(*frame)
        if any(rectangle.intersects(obs) for obs in obstacles.values()):raise AssertionError('label overlaps actual obstacle ink')
        labels['label:'+text.local_id]=rectangle
        actual_text_frames['label:'+text.local_id]=box(*actual)
    exclusions=dict(obstacles)
    for row in geometry.get('forbidden',[]):
        parts=row.get('parts',[row])
        exclusions['forbidden:'+row['id']]=unary_union([Polygon([point(p) for p in part['outer']],
            [[point(p) for p in hole] for hole in part.get('holes',[])]) for part in parts])
    leaders={}
    for name,leaf in named.items():
        if not name.startswith(identity+'/labels/leader:'):continue
        rows,width=native_path(leaf)
        points=[row[1] for row in rows if row[0] in ('M','L')]
        leaders[name]=LineString(points).buffer(width/2,cap_style='round',join_style='round',quad_segs=64)
        owner='label:'+metadata(leaf)['local_id']
        for label_identity,text in actual_text_frames.items():
            if leaders[name].intersects(text):raise AssertionError(('actual leader crosses native text',name,label_identity))
        for label_identity,frame in labels.items():
            if label_identity!=owner and leaders[name].intersects(frame):raise AssertionError(('actual leader crosses label protection',name,label_identity))
    for i,(name,ink) in enumerate(leaders.items()):
        for other,second in tuple(leaders.items())[i+1:]:
            if ink.intersects(second):raise AssertionError(('actual leaders overlap',name,other))
    clearances=[];c1_errors=[];directions=[];shafts=[];heads=[];leader_clearances=[]
    route_rows={row['id']:row for row in geometry['routes']}
    for edge in payload.routing.edges:
        if edge.arrow is None:continue
        row=route_rows[edge.edge_id];selected=row['strategies'][edge.selected_strategy]
        si,ti=selected.get('source_port_index',0),selected.get('target_port_index',0)
        source_port,target_port=row['source_ports'][si],row['target_ports'][ti]
        source_direction=tuple(numeric(x,params) for x in row['source_direction'])
        target_direction=tuple(numeric(x,params) for x in row['target_direction'])
        shaft_rows,width=native_path(named[identity+'/edge:'+edge.edge_id+'/shaft'])
        head_rows,head_width=native_path(named[identity+'/edge:'+edge.edge_id+'/head'])
        if head_width!=0 or width<=0:raise AssertionError('native shaft/head role style mismatch')
        if abs(width-numeric(row['width'],params)*scale)>.00005:raise AssertionError('native width differs')
        dense=[];curves=[];start=shaft_rows[0][1]
        for command in shaft_rows[1:]:
            if command[0]!='C':raise AssertionError('polyline fallback in saved arrow')
            controls=(start,*command[1:]);curves.append(controls)
            for i in range(1201):
                t=i/1200;s=1-t
                dense.append(tuple(s**3*controls[0][k]+3*s*s*t*controls[1][k]+3*s*t*t*controls[2][k]+t**3*controls[3][k] for k in (0,1)))
            start=controls[-1]
        for a,b in zip(curves,curves[1:]):
            derivative_a=tuple(3*(x-y) for x,y in zip(a[3],a[2]));derivative_b=tuple(3*(x-y) for x,y in zip(b[1],b[0]))
            error=hypot(*(x-y for x,y in zip(derivative_a,derivative_b)));c1_errors.append(error)
            if error>.02:raise AssertionError('native parametric C1 join exceeds quantization allowance')
        source_angle=angle(tuple(x-y for x,y in zip(curves[0][1],curves[0][0])),source_direction)
        target_angle=angle(tuple(x-y for x,y in zip(curves[-1][3],curves[-1][2])),target_direction)
        if max(source_angle,target_angle)>numeric(row.get('endpoint_angle_tolerance',8),params)+.15:raise AssertionError('endpoint tangent mismatch')
        if hypot(*(a-b for a,b in zip(curves[0][0],point(source_port['point']))))>.002:raise AssertionError('native source endpoint moved')
        head=polygon_from_path(head_rows);tip=head_rows[0][1]
        expected_tip=point(target_port.get('arrow_tip',target_port['point']))
        if hypot(*(a-b for a,b in zip(tip,expected_tip)))>.002:raise AssertionError('native head tip differs from source')
        centerline=LineString(dense)
        if not centerline.is_simple:raise AssertionError('native shaft self intersects')
        ink=centerline.buffer(width/2,cap_style='round',join_style='round',quad_segs=64)
        required=numeric(row.get('clearance',0),params)*scale
        target_exemption='obstacle:'+target_port['obstacle_id'] if 'obstacle_id' in target_port else None
        for obstacle_id,obstacle in {**exclusions,**labels}.items():
            shaft_gap=ink.distance(obstacle);head_gap=head.distance(obstacle)
            if shaft_gap+.012<required:raise AssertionError(('actual shaft width collision',edge.edge_id,obstacle_id,shaft_gap,required))
            if obstacle_id!=target_exemption and (head.intersects(obstacle) or head_gap+.012<required):
                raise AssertionError(('actual head footprint collision',edge.edge_id,obstacle_id,head_gap,required))
            clearances.append(dict(edge=edge.edge_id,obstacle=obstacle_id,shaft=shaft_gap,head=head_gap,required=required,head_exempt=obstacle_id==target_exemption))
        for leader_id,leader in leaders.items():
            shaft_gap,head_gap=ink.distance(leader),head.distance(leader)
            if min(shaft_gap,head_gap)+.012<required:raise AssertionError(('actual other leader collision',edge.edge_id,leader_id))
            leader_clearances.append(dict(edge=edge.edge_id,leader=leader_id,shaft=shaft_gap,head=head_gap,required=required))
        for old_ink,old_head in zip(shafts,heads):
            if min(ink.distance(old_ink),ink.distance(old_head),head.distance(old_ink),head.distance(old_head))+.012<required:
                raise AssertionError('complete arrow ink footprints violate spacing')
        canvas=box(*point((0,0)),*point(geometry['canvas']))
        if not canvas.buffer(.002).covers(ink.union(head)):raise AssertionError('native arrow leaves declared canvas')
        shafts.append(ink);heads.append(head);directions.append(dict(edge=edge.edge_id,source_angle=source_angle,target_angle=target_angle))
    adapter=slide.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@name="'+identity+'"]]',namespaces=N)[0]
    actual_shapes=1+len(adapter.xpath('.//p:sp | .//p:grpSp',namespaces=N))
    actual_commands=len(adapter.xpath('.//a:moveTo | .//a:lnTo | .//a:cubicBezTo | .//a:close',namespaces=N))
    if (actual_shapes,actual_commands)!=(payload.shape_count,payload.path_commands):raise AssertionError('saved native costs differ')
    return dict(all_clear=True,actual_shapes=actual_shapes,actual_commands=actual_commands,
        maximum_obstacle_coordinate_error=max(outline_errors,default=0),maximum_label_frame_error=max(text_errors,default=0),
        maximum_C1_derivative_difference=max(c1_errors,default=0),directions=directions,clearances=clearances,
        leader_clearances=leader_clearances,
        all_leaders_clear_of_all_other_labels_and_native_text=True,all_leader_width_pairs_clear=True,
        sampling='1201 independent Bernstein points per actual serialized cubic; measured ink clearance, not a universal error bound')


def build(out_dir):
    out=Path(out_dir).resolve();out.mkdir(parents=True,exist_ok=False);start=perf_counter()
    registry=register_curve_arrow_scene(default_registry(),PreparedGeometry,font_faces={'sans':resolve_font('Arial')})
    compiler=SceneCompiler(registry=registry);artifacts=[];targets=[];retry_count=0
    for source in build_cases():
        prepared=compiler.prepare(source)[3][1];payload=prepared.geometry.payload
        compiled=compiler.compile(source);path=out/(prepared.identity+'.pptx');compiled.canvas.save(path)
        evidence=oracle(path,source,payload,compiled)
        report=audit(path,require_native=True)
        if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
        reopened=Presentation(path);copy=out/(prepared.identity+'-python-reopened.pptx');reopened.save(copy)
        if oracle(copy,source,payload,compiled)!=evidence:raise AssertionError('Python saved native geometry changed')
        write(out/(prepared.identity+'.scene.json'),compiled.record())
        write(out/(prepared.identity+'-plan.json'),record(payload))
        retry_count+=sum(e.selected_strategy is not None and any(
            a.strategy_index<e.selected_strategy and a.status in ('route_refused','curve_refused')
            for a in e.attempts) for e in payload.routing.edges)
        attempts=[dict(edge=e.edge_id,status=e.status,selected=e.selected_strategy,attempts=[dict(index=a.strategy_index,status=a.status,reason=a.reason) for a in e.attempts]) for e in payload.routing.edges]
        artifacts.append(dict(file=path.name,sha256=sha(path),bytes=path.stat().st_size,
            python_reopened=copy.name,python_reopened_sha256=sha(copy),native_audit={'errors':0,'warnings':0,'media':0},
            oracle=evidence,attempts=attempts,reservations=dict(payload.routing.reservations),
            leader_reservations=dict(payload.routing.leader_reservations),combined_reservations=dict(payload.routing.combined_reservations),
            PowerPoint_render='not run'))
        edge=next(e for e in payload.routing.edges if e.arrow is not None)
        targets.append(dict(file=str(path),root=prepared.identity,shaft=prepared.identity+'/edge:'+edge.edge_id+'/shaft',
            head=prepared.identity+'/edge:'+edge.edge_id+'/head',label=prepared.identity+'/labels/label:'+payload.labels.texts[0].local_id,
            actions=['Render and check labels/holes/curve clearance at publication scale.','In a new copy move the root +12/-6 px; save and reopen.',
                     'In a separate copy move/recolor the selected head or label; save/reopen. Manual edits do not rerun layout.'],
            PowerPoint_render='not run',PowerPoint_native_edit='not run',PowerPoint_save_reopen='not run'))
    files=['scripts/curve_route_planner.py','scripts/scene_curve_arrows.py','scripts/scene_label.py',
           'tests/test_scene_curve_arrows.py','tests/test_scene_label.py','examples/curve_scene_cases.py',
           'examples/build_curve_scene_benchmark.py','references/curve-arrow-scene.md']
    report=dict(schema=1,artifacts=artifacts,first_fail_then_success_edges=retry_count,
        source_sha256={p:sha(ROOT/p) for p in files if (ROOT/p).is_file()},elapsed_seconds=perf_counter()-start,
        PowerPoint_render='not run',PowerPoint_native_edit='not run',PowerPoint_save_reopen='not run')
    write(out/'powerpoint-calibration.json',targets);write(out/'benchmark-manifest.json',report)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args();result=build(args.out_dir)
    print(json.dumps({'figures':len(result['artifacts']),'retry_successes':result['first_fail_then_success_edges'],'seconds':result['elapsed_seconds']}))
