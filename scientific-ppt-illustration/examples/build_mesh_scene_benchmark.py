# SPDX-License-Identifier: MIT
"""Compile two explicit mesh scenes and parameter probes, without Office UI."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from scene_compiler import SceneCompiler


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',type=Path,required=True)
    args=parser.parse_args(argv)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    records={}
    for stem,parameter,changed,target_name in (
        ('mesh-polyhedra','separation',4.8,'particles'),
        ('mesh-surface-patches','depth_gap',1.3,'patches')):
        source=ROOT/'examples/scenes'/(stem+'.json')
        original=json.loads(source.read_text())
        baseline=None
        for suffix,value in (('',original['parameters'][parameter]),('-probe',changed)):
            data=copy.deepcopy(original);data['parameters'][parameter]=value
            compiler=SceneCompiler();nodes=compiler.prepare(data)[3]
            mesh=next(node for node in nodes if node.identity==target_name).geometry
            compiled=compiler.compile(data)
            if baseline is None:baseline=mesh.bounds
            elif mesh.bounds==baseline:raise ValueError('parameter probe did not change projected bounds')
            target=out/(stem+suffix+'.pptx');compiled.canvas.save(target)
            report=audit(target,require_native=True)
            if report['errors'] or report['warnings']:raise ValueError(report)
            (out/(stem+suffix+'.scene.json')).write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
            (out/(stem+suffix+'-audit.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
            records[stem+suffix]={
                'source':'examples/scenes/'+source.name,
                'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
                'scene_sha256':compiled.source_sha256,
                'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                'probe_parameter':parameter,'probe_value':value,'projected_mesh_bounds':mesh.bounds,
                'mesh_shapes':mesh.shape_count,'mesh_path_commands':mesh.path_commands,
                'powerpoint_check_object':target_name,'audit_errors':0,'audit_warnings':0,
                'powerpoint_render':'not verified','visual_inspection':'not verified',
                'powerpoint_edit':'not verified','powerpoint_save_reopen':'not verified'}
    manifest={'schema_version':1,'generator':'examples/build_mesh_scene_benchmark.py',
        'scope':'Explicit conceptual polyhedra and triangulated patches; no measured or simulation data.',
        'cases':records}
    (out/'mesh-scene-benchmark.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(f'{len(records)} mesh scene files compiled -> {out}')


if __name__=='__main__':main()
