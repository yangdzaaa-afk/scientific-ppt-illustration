# SPDX-License-Identifier: MIT
"""Compile native region compositions and a parameter-driven second variant."""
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',type=Path,required=True);args=parser.parse_args()
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    source=ROOT/'examples/scenes/region-geometry.json'
    scene=json.loads(source.read_text());widened=copy.deepcopy(scene)
    widened['parameters'].update(plate_width=340,channel_width=34)
    compiled={name:SceneCompiler().compile(value) for name,value in [('baseline',scene),('widened',widened)]}
    for identity in ('channel-assembly','solid-channel','electrode-islands'):
        before,after=(compiled[name].layout.bounds[identity] for name in ('baseline','widened'))
        # Channel width changes its bounds too; all downstream geometry must
        # follow the newly evaluated boundary, rather than a hardcoded delta.
        if after[0]<=before[0]:raise ValueError('dependent did not follow enlarged plate: '+identity)
    cases={}
    for name,value in compiled.items():
        target=out/(name+'.pptx');value.canvas.save(target)
        report=audit(target,require_native=True)
        if report['errors'] or report['warnings']:raise ValueError(report)
        (out/(name+'.scene.json')).write_text(json.dumps(value.record(),ensure_ascii=False,indent=2)+'\n')
        topology={}
        for identity,expected in [('perforated-plate',3),('solid-channel',1),('electrode-islands',3)]:
            shape=value.objects[identity]
            closed=len(shape._element.xpath('.//a:close'))
            if closed!=expected:raise ValueError('unexpected ring count: '+identity)
            topology[identity]={'closed_subpaths':closed,'native_shape_id':shape.shape_id}
        cases[name]={'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
            'parameters':dict(value.parameters),'layout':value.record()['layout'],
            'topology':topology,'render':'pending','visual_inspection':'pending','save_reopen':'pending'}
    manifest={'schema_version':1,'generator':'examples/build_region_benchmark.py',
        'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'input_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'runtime_source_sha256':{str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (ROOT/'scripts/scene_compiler.py',ROOT/'scripts/scene_regions.py',ROOT/'scripts/planar_geometry.py')},
        'cases':cases,'dependency_regeneration':{'status':'pass','changed_parameters':['plate_width','channel_width']},
        'scope':'Conceptual region compositions; genuine apertures, stroke union and disconnected islands; no scientific simulation'}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('Two region scene variants -> '+str(out))


if __name__=='__main__':main()
