# SPDX-License-Identifier: MIT
"""Compile explicit Scene IR visibility, maps, ray checks and declared diffs."""
import argparse
from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from scene_compiler import SceneCompiler
from scene_diff import _scene_snapshot,diff_scenes
from spatial_geometry import Camera,Mesh,MeshLayer,prepare_mesh_scene
from mesh_visibility_oracle import verify_visibility


def write(path,data):
    with path.open('x') as output:json.dump(data,output,ensure_ascii=False,indent=2,allow_nan=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--grid',type=int,default=81);args=parser.parse_args(argv)
    if not 11<=args.grid<=201:raise ValueError('ray grid must be 11..201')
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    source=json.loads((ROOT/'examples/scenes/mesh-opaque-visibility.json').read_text());records={}
    probe=deepcopy(source);probe['parameters'].update(hole_half_width=.55,tilt=1.4)
    variants=(('opaque-base',source),('opaque-probe',probe))
    sources=dict(variants)
    for name,data in list(variants):
        painter=deepcopy(data)
        for raw in painter['objects']:
            if raw['type']=='mesh_scene':raw['geometry'].pop('opaque_visibility');raw['geometry']['seam_width']=0
            elif raw['id']=='heading':raw['geometry']['text']='Scene IR / centroid painter comparison'
            elif raw['id']=='cross-caption':raw['geometry']['text']='Centroid ordering: one plane covers the full overlap.'
            elif raw['id']=='compound-caption':raw['geometry']['text']='Rear panel and front occluders: unsplit source faces.'
        sources[name.replace('opaque','centroid')]=painter
    for name,data in sources.items():
        start=perf_counter();compiler=SceneCompiler();prepared=compiler.prepare(data)
        compiled=compiler.compile(data);target=out/(name+'.pptx');compiled.canvas.save(target)
        elapsed=perf_counter()-start;report=audit(target,require_native=True)
        if report['errors'] or report['warnings'] or report['media_files']:raise ValueError(report)
        Presentation(target)
        evidence=_scene_snapshot(data,compiler);write(out/(name+'.scene.json'),compiled.record())
        write(out/(name+'-audit.json'),report)
        write(out/(name+'-comparison.json'),evidence['nodes'])
        nodes=[]
        for raw,node in zip(data['objects'],prepared[3]):
            if raw['type']!='mesh_scene':continue
            payload=node.geometry.payload;cost={'scene_id':node.identity,'shapes':node.geometry.shape_count,'commands':node.geometry.path_commands}
            actual=compiled.objects[node.identity]._element
            if cost['shapes']!=len(actual.xpath('.//p:sp | .//p:grpSp'))+1 or cost['commands']!=len(actual.xpath('.//a:path/*')):
                raise ValueError('declared and native costs differ')
            if name.startswith('opaque'):
                geometry=raw['geometry'];layers=[];processed=dict(payload.processing_reports)
                for layer in geometry['layers']:
                    mesh=processed[layer['name']].data.to_mesh() if layer['name'] in processed else Mesh(
                        tuple(tuple(prepared[1].numeric(v) for v in p) for p in layer['vertices']),tuple(map(tuple,layer['faces'])))
                    layers.append(MeshLayer(layer['name'],mesh,layer.get('fill','719CAC')))
                camera=Camera(**{key:tuple(value) if key=='origin' else value for key,value in geometry['camera'].items()})
                centroid=prepare_mesh_scene(layers,camera,ambient=1,seam_width=0)
                oracle=verify_visibility(layers,camera,payload,centroid,grid=args.grid)
                if any(oracle[k] for k in ('surface_source_mismatches','native_surface_source_mismatches','hidden_interval_mismatches')):
                    raise ValueError(oracle)
                cost['oracle']=oracle;write(out/(name+'-'+node.identity+'-visibility.json'),payload.scene_evidence())
                if node.identity=='compound':
                    rear=next(r for r in payload.visible_regions if r.source==('Rear panel',0))
                    cost['rear_islands']=len(rear.polygons);cost['rear_holes']=sum(len(h) for _,h in rear.polygons)
                    if (cost['rear_islands'],cost['rear_holes'])!=(2,2):raise ValueError('rear holes/islands changed')
            nodes.append(cost)
        records[name]={'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'bytes':target.stat().st_size,
            'compile_prepare_save_seconds':elapsed,'audit_errors':0,'audit_warnings':0,'media_files':0,
            'python_readback':'pass','objects':nodes,'powerpoint_render':'not run','powerpoint_edit':'not run','powerpoint_save_reopen':'not run'}
    write(out/'base-probe-diff.json',diff_scenes(source,probe))
    if diff_scenes(source,source)['changes']:raise ValueError('same-scene diff is not a no-op')
    write(out/'centroid-opaque-diff.json',diff_scenes(sources['centroid-base'],source))
    inputs=[Path(__file__),ROOT/'examples/scenes/mesh-opaque-visibility.json',ROOT/'scripts/scene_mesh.py',
        ROOT/'scripts/scene_diff_mesh.py',ROOT/'scripts/mesh_visibility.py',ROOT/'scripts/scene_update.py',ROOT/'examples/mesh_visibility_oracle.py']
    write(out/'benchmark-manifest.json',{'schema_version':1,'generator':'examples/build_scene_mesh_visibility.py',
        'scope':'Analytic conceptual surfaces; no physical union or experimental source claimed.',
        'source_sha256':{str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs},'variants':records})
    print(f'4 Scene IR variants, 2 ray-checked mesh objects each -> {out}')


if __name__=='__main__':main()
