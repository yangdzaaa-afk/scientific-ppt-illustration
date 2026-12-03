# SPDX-License-Identifier: MIT
"""Three same-camera surface-processing comparisons, with native cost audits."""
import argparse
from collections import defaultdict
import hashlib
import json
from math import hypot
from pathlib import Path
import sys
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from mesh_processing import process_mesh,measure_mesh_error
from pptx import Presentation
from pptx_primitives import Canvas
from scene_compiler import SceneCompiler
from spatial_geometry import Camera,Mesh,MeshLayer,draw_mesh_scene,prepare_mesh_scene
from mesh_processing_fixtures import cases


COLORS={'Surface':'719CAC','Blue region':'719CAC','Terracotta region':'BC7964','Folded region':'9CAC9A'}


def layers(data):
    regions=defaultdict(list)
    for face,material in zip(data.faces,data.face_materials):regions[material or 'Surface'].append(face)
    return tuple(MeshLayer(name,Mesh(data.vertices,tuple(faces)),COLORS[name]) for name,faces in regions.items())


def features(stem,data):
    if stem=='thin-annulus':
        return {'inner_radius':min(hypot(x,z) for x,y,z in data.vertices),
                'outer_radius':max(hypot(x,z) for x,y,z in data.vertices),
                'thickness':max(p[1] for p in data.vertices)-min(p[1] for p in data.vertices)}
    if stem=='folded-material':
        return {'ridge_vertices':tuple(p for p in data.vertices if p[0]==p[1]==0),
                'material_regions':sorted(set(data.face_materials))}
    return {'axis_extents':tuple((min(p[i] for p in data.vertices),max(p[i] for p in data.vertices)) for i in range(3))}


def dump(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    args=parser.parse_args(argv);out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    comparison=Canvas(1200,675);records={}
    for number,(stem,data,options,camera_options,note) in enumerate(cases()):
        start=perf_counter();processed=process_mesh(data,**options);processing_seconds=perf_counter()-start
        camera=Camera(origin=(600,350),**camera_options)
        error=measure_mesh_error(data,processed.data,camera=camera,max_samples=100,max_tests=500000)
        before_features,after_features=features(stem,data),features(stem,processed.data)
        if stem in ('thin-annulus','folded-material') and before_features!=after_features:
            raise ValueError('key feature changed: '+stem)
        record={'scope':note,'processing_options':options,'processing_seconds':processing_seconds,
                'error_measurement':error.record(),'features_before':before_features,'features_after':after_features,
                'processing':processed.record(),'variants':{}}
        for suffix,current in (('before',data),('after',processed.data)):
            variant_layers=layers(current);prepared=prepare_mesh_scene(variant_layers,camera,seam_width=.25)
            scene={'schema_version':1,'page':{'width':1200,'height':675},'objects':[
                {'id':stem+'-'+suffix,'type':'mesh_scene','geometry':{
                    'camera':{'origin':[600,350],**camera_options},'seam_width':.25,
                    'layers':[{'name':layer.name,'vertices':layer.mesh.vertices,'faces':layer.mesh.faces,'fill':layer.fill}
                              for layer in variant_layers]}},
                {'id':'title','type':'text','geometry':{'x':50,'y':35,'width':1100,'height':50,'text':stem+' / '+suffix},'style':{'font_size':27}},
                {'id':'scope','type':'text','geometry':{'x':50,'y':565,'width':1100,'height':65,'text':note},'style':{'font_size':16}}]}
            start=perf_counter();compiled=SceneCompiler().compile(scene);target=out/(stem+'-'+suffix+'.pptx')
            compiled.canvas.save(target);seconds=perf_counter()-start
            native=audit(target,require_native=True)
            if native['errors'] or native['warnings']:raise ValueError(native)
            restored=Presentation(target)
            if restored.slides[0].shapes[0].name!=stem+'-'+suffix:raise ValueError('save/readback group changed')
            dump(out/(stem+'-'+suffix+'.scene.json'),compiled.record())
            dump(out/(stem+'-'+suffix+'-audit.json'),native)
            record['variants'][suffix]={'vertices':len(current.vertices),'faces':len(current.faces),
                'mesh_native_objects':prepared.shape_count,'mesh_path_commands':prepared.path_commands,
                'pptx_bytes':target.stat().st_size,'compile_save_seconds':seconds,
                'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'python_readback':'pass',
                'powerpoint_render':'not verified','powerpoint_edit':'not verified','powerpoint_save_reopen':'not verified',
                'powerpoint_check_object':stem+'-'+suffix}
        dump(out/(stem+'-processing.json'),record)
        records[stem]=record
        if number:comparison.slide=comparison.presentation.slides.add_slide(comparison.presentation.slide_layouts[6])
        comparison.text('Title',stem+' / controlled surface processing',50,25,1100,50,size=26)
        for suffix,current,x in (('before',data,315),('after',processed.data,865)):
            view=Camera(origin=(x,340),**camera_options)
            draw_mesh_scene(comparison,stem+'-'+suffix,layers(current),view,seam_width=.25)
            stats=record['variants'][suffix]
            comparison.text(suffix+' cost',f"{suffix}: {stats['vertices']} vertices / {stats['faces']} faces / {stats['mesh_native_objects']} native objects",
                            x-245,520,500,40,size=15)
        comparison.text('Scope',note,50,580,1100,55,size=15)
        comparison.text('Metric',f"Measured surface: {error.max_distance_3d_measured:.5g} model units; sampled outline: {error.max_outline_px_measured:.4g} px",
                        50,630,1100,28,size=12)
    target=out/'mesh-processing-comparison.pptx';comparison.save(target)
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:raise ValueError(report)
    dump(out/'comparison-audit.json',report)
    hook_source=json.loads((ROOT/'examples/scenes/mesh-processing.json').read_text())
    hook_compiler=SceneCompiler();hook_node=hook_compiler.prepare(hook_source)[3][0]
    hook_compiled=hook_compiler.compile(hook_source);hook_target=out/'mesh-processing-hook.pptx'
    hook_compiled.canvas.save(hook_target);hook_audit=audit(hook_target,require_native=True)
    if hook_audit['errors'] or hook_audit['warnings']:raise ValueError(hook_audit)
    dump(out/'hook-audit.json',hook_audit);dump(out/'mesh-processing-hook.scene.json',hook_compiled.record())
    dump(out/'mesh-processing-hook.processing.json',hook_node.geometry.payload.processing_reports[0][1].record())
    dump(out/'benchmark-manifest.json',{'schema_version':1,'generator':'examples/build_mesh_processing_benchmark.py',
        'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'fixture_sha256':hashlib.sha256((ROOT/'examples/mesh_processing_fixtures.py').read_bytes()).hexdigest(),
        'runtime_source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT/'scripts/mesh_processing.py',ROOT/'scripts/scene_mesh.py',ROOT/'scripts/spatial_geometry.py',ROOT/'scripts/scene_compiler.py')},
        'scope':'Analytic illustrative fixtures only; no experiment, simulation or material specification inferred.',
        'comparison_slides':3,'powerpoint_render':'not verified','cases':records,
        'explicit_scene_hook':{'file':hook_target.name,'powerpoint_check_object':'processed-sheet','audit_errors':0,'audit_warnings':0}})
    print(f'3 comparisons / 6 same-camera files -> {out}')


if __name__=='__main__':main()
