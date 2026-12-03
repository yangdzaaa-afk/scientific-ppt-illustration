# SPDX-License-Identifier: MIT
"""Compile baseline and resized anchor-driven scenes; assert dependency motion."""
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
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    args=parser.parse_args();out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    source=ROOT/'examples/scenes/anchored-flow.json';scene=json.loads(source.read_text())
    baseline=SceneCompiler().compile(scene)
    resized_source=copy.deepcopy(scene);resized_source['parameters']['feed_width']+=90
    resized=SceneCompiler().compile(resized_source)
    moved=('cell','outlet','sensor','sensor-window','cell-label','readout-label','outlet-label')
    for identity in moved:
        before,after=baseline.layout.bounds[identity],resized.layout.bounds[identity]
        if any(abs(a-b)>1e-8 for a,b in zip(after,(before[0]+90,before[1],before[2]+90,before[3]))):
            raise ValueError('dependent did not follow feed width: '+identity)
    if baseline.layout.bounds['feed'][:2]!=resized.layout.bounds['feed'][:2]:raise ValueError('feed origin changed')
    cases={}
    for name,compiled in (('baseline',baseline),('resized',resized)):
        target=out/(name+'.pptx');compiled.canvas.save(target)
        result=audit(target,require_native=True)
        if result['errors'] or result['warnings']:raise ValueError(result)
        (out/(name+'.scene.json')).write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
        cases[name]={'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
             'parameters':dict(compiled.parameters),'layout':compiled.record()['layout'],
             'connections':compiled.record()['connections'],'objects':len(compiled.objects),
             'render':'pending','visual_inspection':'pending','save_reopen':'pending'}
    manifest={'schema_version':1,'generator':'examples/build_anchor_benchmark.py',
        'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'input_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'runtime_source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in (ROOT/'scripts/scene_compiler.py',ROOT/'scripts/scene_layout.py',ROOT/'scripts/native_connections.py')},
        'cases':cases,'dependency_regeneration':{'status':'pass','changed_parameter':'feed_width','delta':90,'moved_objects':moved},
        'scope':'Conceptual scene; anchor constraints during recompilation and true native 2D connectors'}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('Two anchor-driven scene variants -> '+str(out))


if __name__=='__main__':main()
