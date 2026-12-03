# SPDX-License-Identifier: MIT
"""Compile three unrelated JSON compositions with one native scene compiler."""
import argparse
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
    records={}
    # This fixed regression set must not silently absorb unrelated new scenes.
    for stem in ('laminate-sensor','microfluidic-splitter','optical-path'):
        source=ROOT/'examples/scenes'/(stem+'.json')
        compiled=SceneCompiler().compile(json.loads(source.read_text()))
        target=out/(source.stem+'.pptx');compiled.canvas.save(target)
        report=audit(target,require_native=True)
        if report['errors'] or report['warnings']:raise ValueError(report)
        (out/(source.stem+'.scene.json')).write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
        records[source.stem]={'source':'examples/scenes/'+source.name,
           'json_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
           'scene_sha256':compiled.source_sha256,'objects':len(compiled.objects),
           'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
           'audit_errors':0,'audit_warnings':0,'render':'pending','visual_inspection':'pending','save_reopen':'pending'}
    manifest={'schema_version':1,'generator':'examples/build_scene_benchmark.py',
              'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'compiler_sha256':hashlib.sha256((ROOT/'scripts/scene_compiler.py').read_bytes()).hexdigest(),
              'cases':records,'scope':'Three JSON compositions, no dedicated scientific object templates or simulation data'}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(f'{len(records)} scene files compiled -> {out}')


if __name__=='__main__':main()
