# SPDX-License-Identifier: MIT
"""Six opaque visibility comparisons, independent ray oracles and native audits."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from mesh_visibility import prepare_opaque_scene,emit_opaque_scene
from pptx import Presentation
from pptx_primitives import Canvas
from spatial_geometry import prepare_mesh_scene,emit_mesh_scene
from mesh_visibility_fixtures import cases
from mesh_visibility_oracle import verify_visibility


def write(path,data):
    with path.open('x') as output:json.dump(data,output,ensure_ascii=False,indent=2,allow_nan=False)


def package(canvas,path):
    start=perf_counter();canvas.save(path);elapsed=perf_counter()-start
    report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise ValueError(report)
    restored=Presentation(path)
    return {'file':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'pptx_bytes':path.stat().st_size,
        'slides':len(restored.slides),'save_seconds':elapsed,'audit_errors':0,'audit_warnings':0,'media_files':0,
        'python_readback':'pass','powerpoint_render':'not verified','powerpoint_visual_inspection':'not verified',
        'powerpoint_edit':'not verified','powerpoint_save_reopen':'not verified'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--grid',type=int,default=81);args=parser.parse_args(argv)
    if not 11<=args.grid<=301:raise ValueError('oracle grid must be 11..301')
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    combined=Canvas(1200,675);records={}
    for number,(stem,layers,camera,note) in enumerate(cases()):
        camera=replace(camera,origin=(600,315))
        start=perf_counter();before=prepare_mesh_scene(layers,camera,seam_width=0);old_seconds=perf_counter()-start
        start=perf_counter();after=prepare_opaque_scene(layers,camera);new_seconds=perf_counter()-start
        start=perf_counter();oracle=verify_visibility(layers,camera,after,before,grid=args.grid);oracle_seconds=perf_counter()-start
        if any(oracle[key] for key in ('surface_source_mismatches','native_surface_source_mismatches','hidden_interval_mismatches')):
            raise ValueError((stem,oracle))
        if oracle['ray_outline_distance_measured_px']>.002 or oracle['ray_boundary_distance_measured_px']>.002:
            raise ValueError('native boundary error exceeds benchmark 0.002px measured threshold: '+stem)
        write(out/(stem+'-visibility.json'),after.record());write(out/(stem+'-oracle.json'),oracle)
        record={'scope':note,'camera':camera.__dict__,'source_vertices':sum(len(layer.mesh.vertices) for layer in layers),
            'source_faces':sum(len(layer.mesh.faces) for layer in layers),'centroid_prepare_seconds':old_seconds,
            'visibility_prepare_seconds':new_seconds,'oracle_seconds':oracle_seconds,'oracle':oracle,
            'visibility_statistics':dict(after.statistics),'before_native_objects':before.shape_count,
            'after_native_objects':after.shape_count,'before_path_commands':before.path_commands,
            'after_path_commands':after.path_commands,'depth_overlap_evidence_count':len(after.depth_evidence),'packages':{}}
        for suffix,prepared,emit in (('before',before,emit_mesh_scene),('after',after,emit_opaque_scene)):
            canvas=Canvas(1200,675);start=perf_counter();group=emit(canvas,stem+'-'+suffix,prepared);emit_seconds=perf_counter()-start
            canvas.text('Title',stem+' / '+suffix,45,25,1110,45,size=25)
            canvas.text('Scope',note,45,565,1110,50,size=15)
            canvas.text('Method','Centroid painter order' if suffix=='before' else 'Local depth regions + hidden source-edge intervals',45,625,1110,25,size=13)
            report=package(canvas,out/(stem+'-'+suffix+'.pptx'))
            report.update({'emit_seconds':emit_seconds,'mesh_group':group.name,'native_objects_including_group':prepared.shape_count})
            record['packages'][suffix]=report
        if number:combined.slide=combined.presentation.slides.add_slide(combined.presentation.slide_layouts[6])
        combined.text('Title',stem+' / centroid vs local depth',45,25,1110,45,size=25)
        for suffix,x,prepare,emit in (('before',310,prepare_mesh_scene,emit_mesh_scene),('after',880,prepare_opaque_scene,emit_opaque_scene)):
            view=replace(camera,origin=(x,320))
            prepared=prepare(layers,view,**({'seam_width':0} if suffix=='before' else {}))
            emit(combined,stem+'-'+suffix,prepared)
            combined.text(suffix+' cost',f'{suffix}: {prepared.shape_count} native objects / {prepared.path_commands} commands',x-245,520,500,35,size=14)
        combined.text('Scope',note,45,570,1110,50,size=14)
        combined.text('Oracle',f"Independent rays: local-depth source mismatches {oracle['surface_source_mismatches']}; centroid {oracle['centroid_source_mismatches']}; hidden-line mismatches {oracle['hidden_interval_mismatches']}",45,625,1110,25,size=12)
        records[stem]=record
        print(stem,after.shape_count,'objects;',oracle['samples_checked'],'rays;',oracle['centroid_source_mismatches'],'centroid mismatches',flush=True)
    comparison=package(combined,out/'opaque-visibility-comparison.pptx')
    manifest={'schema_version':1,'generator':'examples/build_mesh_visibility_benchmark.py',
        'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (
            Path(__file__),ROOT/'examples/mesh_visibility_fixtures.py',ROOT/'examples/mesh_visibility_oracle.py',
            ROOT/'scripts/mesh_visibility.py',ROOT/'scripts/spatial_geometry.py',ROOT/'scripts/path_regions.py',ROOT/'scripts/planar_geometry.py')},
        'scope':'Explicit analytic intersecting surfaces; no scientific data, solid Boolean or optical claim.',
        'comparison':comparison,'cases':records}
    write(out/'benchmark-manifest.json',manifest)
    print(f'6 comparisons + 12 same-camera before/after PPTX -> {out}')


if __name__=='__main__':main()
