# SPDX-License-Identifier: MIT
"""Compile six native, explicitly registered Scene IR label_scene examples."""
import argparse
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'examples'))
from audit_pptx import audit
from edit_native import _identity,_metadata
from font_metrics import resolve_font
from label_scene_cases import build_cases
from scene_compiler import PreparedGeometry,SceneCompiler,default_registry
from scene_label import register_label_scene


def _prepared_node(node):
    if node.kind=='label_scene':return node
    for child in node.children:
        found=_prepared_node(child)
        if found is not None:return found
    return None


def _write_new(path,value):
    with path.open('x',encoding='utf-8') as handle:
        json.dump(value,handle,ensure_ascii=False,allow_nan=False,indent=2)
        handle.write('\n')


def _transform_index(rows):
    result={}
    def visit(row,origin,scale):
        transform=row.get('transform',{});translate=transform.get('translate',[0,0]);local=transform.get('scale',1)
        if isinstance(local,bool) or not isinstance(local,(int,float)):
            raise ValueError('benchmark transform requires literal finite numeric values')
        current=(origin[0]+scale*translate[0],origin[1]+scale*translate[1]);factor=scale*local
        result[row['id']]=(current,factor)
        for child in row.get('children',()):visit(child,current,factor)
    for row in rows:visit(row,(0,0),1)
    return result


def _independent_probe(scene,adapter_node,payload,group):
    from shapely.geometry import LineString,Polygon,box
    identities=_transform_index(scene['objects'])
    origin,scale=identities[adapter_node.identity]
    # Read the original adapter input from the scene by identity without using
    # the prepared PolygonRegion/layout result as the collision oracle.
    def locate(rows):
        for row in rows:
            if row['id']==adapter_node.identity:return row['geometry']
            found=locate(row.get('children',()))
            if found is not None:return found
        return None
    raw=locate(scene['objects']);obstacles=[]
    for obstacle in raw.get('obstacles',()):
        parts=obstacle.get('parts',[{'outer':obstacle.get('outer'),'holes':obstacle.get('holes',[])}])
        polygons=[]
        for part in parts:
            def page_ring(ring):return tuple((origin[0]+scale*p[0],origin[1]+scale*p[1]) for p in ring)
            polygons.append(Polygon(page_ring(part['outer']),[page_ring(hole) for hole in part.get('holes',())]))
        geometry=polygons[0] if len(polygons)==1 else __import__('shapely.geometry',fromlist=['MultiPolygon']).MultiPolygon(polygons)
        if geometry.is_empty or not geometry.is_valid:raise ValueError('independent obstacle geometry is invalid')
        obstacles.append((obstacle['id'],obstacle['source_id'],geometry))
    frames={text.local_id:box(*text.frame) for text in payload.texts}
    label_hits=[];route_hits=[];route_clearances=[];crossings=[]
    for text_id,frame in frames.items():
        for local_id,source_id,obstacle in obstacles:
            if frame.relate(obstacle)[0]!='F':label_hits.append((text_id,local_id,source_id))
    route_lines=[];native_paths={};path_declaration={}
    for path in payload.paths:path_declaration[(path.role,path.local_id)]=path
    emu_per_px=10160
    for shape in group.shapes:
        path_rows=shape._element.xpath('.//a:custGeom/a:pathLst/a:path')
        if not path_rows:continue
        if len(path_rows)!=1:raise ValueError('native label_scene path must have one DrawingML path')
        native=path_rows[0];path_width=float(native.get('w'));path_height=float(native.get('h'))
        xfrm=shape._element.xpath('./p:spPr/a:xfrm')
        if len(xfrm)!=1 or min(path_width,path_height)<=0:
            raise ValueError('native path transform/viewport is missing or collapsed')
        off=xfrm[0].find('{http://schemas.openxmlformats.org/drawingml/2006/main}off')
        ext=xfrm[0].find('{http://schemas.openxmlformats.org/drawingml/2006/main}ext')
        if off is None or ext is None:raise ValueError('native path transform has no origin/extent')
        leaf_name=shape.name.rsplit('/',1)[-1]
        role,local_id=leaf_name.split(':',1)
        if role not in ('route','leader') or (role,local_id) not in path_declaration:
            raise ValueError('native path name has no declared route/leader mapping')
        native_points=[];commands=[]
        for command in native:
            op=command.tag.rsplit('}',1)[-1]
            if op not in ('moveTo','lnTo'):raise ValueError('label_scene native path contains an unsupported command')
            coords=command.find('{http://schemas.openxmlformats.org/drawingml/2006/main}pt')
            commands.append('M' if op=='moveTo' else 'L')
            native_points.append((int(off.get('x'))/emu_per_px+
                int(coords.get('x'))/path_width*int(ext.get('cx'))/emu_per_px,
                int(off.get('y'))/emu_per_px+
                int(coords.get('y'))/path_height*int(ext.get('cy'))/emu_per_px))
        if len(native_points)<2 or commands[0]!='M' or any(op!='L' for op in commands[1:]):
            raise ValueError('native label_scene route/leader has invalid M/L geometry')
        native_paths[(role,local_id)]=tuple(native_points)
    if set(native_paths)!=set(path_declaration):raise ValueError('native route/leader leaf count differs from declaration')
    for key,path in path_declaration.items():
        if len(native_paths[key])!=len(path.points):raise ValueError('native path point count differs from declaration')
    route_raw={row['id']:row for row in raw.get('routes',())}
    for path in payload.paths:
        page_points=native_paths[(path.role,path.local_id)]
        max_native_displacement=max(hypot(a[0]-b[0],a[1]-b[1]) for a,b in zip(page_points,path.points))
        line=LineString(page_points)
        if path.role=='leader':
            for local_id,source_id,obstacle in obstacles:
                if line.relate(obstacle)[0]!='F':route_hits.append((path.local_id,local_id,source_id))
            for text_id,frame in frames.items():
                if text_id!=path.local_id and line.relate(frame)[0]!='F':route_hits.append((path.local_id,'label:'+text_id))
        else:
            request=route_raw[path.local_id]
            exempt=dict(path.metadata).get('terminal_exempt_obstacle')
            shaft_points=page_points[:-1] if path.arrow else page_points
            shaft=LineString(shaft_points);route_lines.append((path.local_id,shaft))
            visible_ink=shaft.buffer(path.width/2,cap_style='round',join_style='round')
            for local_id,source_id,obstacle in obstacles:
                if visible_ink.intersects(obstacle):route_hits.append((path.local_id,local_id,source_id,'stroke'))
                distance=shaft.distance(obstacle);route_clearances.append((path.local_id,local_id,distance))
                required=request.get('clearance',0)*scale+path.width/2
                if distance+max_native_displacement+1e-8<required:
                    route_hits.append((path.local_id,local_id,'clearance',distance,required))
            if path.arrow:
                terminal=LineString(page_points[-2:]).buffer(path.width*2,cap_style='round',join_style='round')
                exempt_local_id=exempt.removeprefix('obstacle:') if exempt else None
                for local_id,source_id,obstacle in obstacles:
                    if local_id==exempt_local_id:continue
                    if terminal.relate(obstacle)[0]!='F':route_hits.append((path.local_id,local_id,source_id,'terminal'))
    for index,(first_id,first) in enumerate(route_lines):
        for second_id,second in route_lines[index+1:]:
            if first.crosses(second) or first.overlaps(second):crossings.append((first_id,second_id))
    if label_hits or route_hits or crossings:
        raise ValueError(f'independent label/route probe failed: labels={label_hits}, routes={route_hits}, crossings={crossings}')
    return {'label_obstacle_interior_hits':label_hits,'route_obstacle_or_label_hits':route_hits,
        'route_crossings':crossings,'route_net_clearances':route_clearances,
        'minimum_route_clearance':min((row[2] for row in route_clearances),default=None),
        'native_mapped_path_max_displacement':max((hypot(a[0]-b[0],a[1]-b[1])
            for key,path in path_declaration.items() for a,b in zip(path.points,native_paths[key])),default=0),
        'geometry_source':'independent Shapely reconstruction from source JSON rings and DrawingML local path points mapped through serialized EMU transforms'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args()
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    fonts={'sans':resolve_font('Arial'),'han':resolve_font('Hiragino Sans GB', fallback_families=('Microsoft YaHei',))}
    registry=default_registry()
    register_label_scene(registry,PreparedGeometry,font_faces=fonts)
    artifacts=[];source_hashes={};aggregate={'native_shapes':0,'label_scene_shapes':0,
        'path_commands':0,'routes':0,'leaders':0,'labels':0,'holes':0,'input_ring_vertices':0}
    for case_index,case in enumerate(build_cases(),1):
        for variant_index,variant in enumerate(case['variants'],1):
            scene=variant['scene'];raw=json.dumps(scene,sort_keys=True,ensure_ascii=False,
                                                   separators=(',',':'),allow_nan=False)
            source_digest=sha256(raw.encode()).hexdigest()
            source_hashes[f'{case_index:02d}-{variant_index:02d}']=source_digest
            compiler=SceneCompiler(registry=registry)
            prepared=compiler._prepare(scene)
            prepared_scene=prepared[3]
            adapter_node=next((_prepared_node(node) for node in prepared_scene
                               if _prepared_node(node) is not None),None)
            if adapter_node is None:raise ValueError('benchmark scene did not prepare a label_scene object')
            payload=adapter_node.geometry.payload
            compiled=compiler.compile(scene)
            independent_probe=_independent_probe(scene,adapter_node,payload,compiled.objects[adapter_node.identity])
            pptx_path=out/f'{case_index:02d}-{variant_index:02d}-{case["family"]}.pptx'
            sidecar_path=pptx_path.with_suffix('.scene.json')
            if pptx_path.exists() or sidecar_path.exists():raise FileExistsError(pptx_path)
            compiled.canvas.save(pptx_path)
            _write_new(sidecar_path,compiled.record())
            report=audit(pptx_path,require_native=True)
            if report['errors'] or report['warnings']:
                raise ValueError(f'{pptx_path.name} strict native audit failed')
            if report.get('package_image_usage',{}).get('pictures',0)!=0:
                raise ValueError('label_scene benchmark must not contain pictures or media')
            with ZipFile(pptx_path) as package:
                members=package.namelist()
                xml_parts=[package.read(member) for member in members if member.endswith('.xml')]
                embedded_objects=[member for member in members if '/embeddings/' in member.lower() or
                                   'oleobject' in member.lower()]
                ole_xml_objects=sum(data.count(b'<p:oleObj') for data in xml_parts)
                graphic_frames=sum(data.count(b'<p:graphicFrame') for data in xml_parts)
                if embedded_objects or ole_xml_objects or graphic_frames:
                    raise ValueError('label_scene benchmark must not contain embedded OLE objects')
            group=compiled.objects[adapter_node.identity]
            children=[]
            for shape in group.shapes:
                metadata=_metadata(_identity(shape._element))
                children.append({'name':shape.name,'local_id':metadata.get('local_id'),
                    'source_id':metadata.get('source_id'),'scene_type':metadata.get('scene_type'),
                    'font_evidence':metadata.get('font_evidence',[]),
                    'diagnostics':metadata.get('diagnostics',{})})
            cost=dict(payload.costs);bounds=list(adapter_node.geometry.bounds)
            if len(children)+1!=cost['native_shapes_including_group']:
                raise ValueError('manifest leaf count differs from PreparedGeometry shape declaration')
            native_shapes=len(compiled.canvas.slide._element.xpath(
                './/p:sp | .//p:grpSp | .//p:pic | .//p:cxnSp'))
            aggregate['native_shapes']+=native_shapes
            for key in ('native_shapes_including_group','path_commands','output_routes','output_leaders',
                        'labels','input_holes','input_ring_vertices'):
                target={'native_shapes_including_group':'label_scene_shapes','path_commands':'path_commands',
                        'output_routes':'routes','output_leaders':'leaders','labels':'labels',
                        'input_holes':'holes','input_ring_vertices':'input_ring_vertices'}[key]
                aggregate[target]+=cost[key]
            artifacts.append({'case':case['family'],'variant':variant['name'],
                'scene_id':adapter_node.identity,'source_sha256':source_digest,
                'pptx':pptx_path.name,'pptx_sha256':sha256(pptx_path.read_bytes()).hexdigest(),
                'sidecar':sidecar_path.name,'sidecar_sha256':sha256(sidecar_path.read_bytes()).hexdigest(),
                'page_count':len(compiled.canvas.presentation.slides),
                'strict_audit':{'errors':0,'warnings':0,'pictures':0,'media_files':len(report['media_files']),
                    'embedded_ole_parts':len(embedded_objects),'ole_objects':ole_xml_objects,
                    'graphic_frames':graphic_frames},
                'bounds_page_px':bounds,'declared_adapter_costs':cost,
                'independent_geometry_probe':independent_probe,
                'native_leaf_names_and_source_mapping':children,
                'scene_objects':{identity:{'name':shape.name,'shape_id':shape.shape_id}
                                 for identity,shape in compiled.objects.items()},
                'transform':next((row.get('transform',{}) for row in scene['objects']
                                  if row.get('type')=='group'),{}),
                'font_measurement_scope':'local FreeType/RAQM evidence; not PowerPoint glyph-bound calibration'})
    manifest={'schema_version':1,'benchmark':'Opt-in Scene IR polygon-aware labels and explicit routes',
        'explicit_registration':['default_registry()','register_label_scene(registry, PreparedGeometry, font_faces=...)',
                                 'SceneCompiler(registry=registry)'],
        'generator':'examples/build_label_scene_benchmark.py',
        'generator_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
        'cases_sha256':sha256(Path(__file__).with_name('label_scene_cases.py').read_bytes()).hexdigest(),
        'runtime_sha256':sha256((ROOT/'scripts/scene_label.py').read_bytes()).hexdigest(),
        'outputs':artifacts,'aggregate':aggregate,
        'verification_scope':['SceneCompiler.prepare/compile and native PPTX XML audit',
            'PolygonRegion obstacles preserve holes, concave parts and multipart geometry.',
            'PPTX/native rendering, typography calibration, editing and save/reopen are not performed here.'],
        'limits':['The extension is opt-in and absent from default_registry().',
            'Every required label and explicit route must succeed or preparation refuses.',
            'Font measures and margins use local FreeType/RAQM evidence, not PowerPoint glyph certification.',
            'Layout and routes are immutable compile-time snapshots; moving a PowerPoint shape does not recompute them.',
            'Examples are conceptual and contain no measured scientific data or claimed chemistry/material mechanism.'],
        'input_scene_sha256':source_hashes}
    manifest_path=out/'label-scene-manifest.json';_write_new(manifest_path,manifest)
    print(json.dumps({'output_directory':str(out),'manifest':str(manifest_path),
        'variants':len(artifacts),'native_shapes':aggregate['native_shapes'],
        'label_scene_shapes':aggregate['label_scene_shapes'],'path_commands':aggregate['path_commands'],
        'routes':aggregate['routes'],'leaders':aggregate['leaders'],'labels':aggregate['labels'],
        'strict_audit_errors':sum(a['strict_audit']['errors'] for a in artifacts),
        'strict_audit_warnings':sum(a['strict_audit']['warnings'] for a in artifacts)},ensure_ascii=False))


if __name__=='__main__':main()
