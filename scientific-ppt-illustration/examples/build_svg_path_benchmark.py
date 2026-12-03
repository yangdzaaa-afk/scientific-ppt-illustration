# SPDX-License-Identifier: MIT
"""Compile SVG path-data compositions through the same bounded scene compiler."""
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
    source=ROOT/'examples/scenes/svg-path-geometry.json'
    scene=json.loads(source.read_text());changed=copy.deepcopy(scene)
    changed['parameters'].update(ring_stretch=1.2,shear=0.45)
    variants={name:SceneCompiler().compile(value) for name,value in [('baseline',scene),('transformed',changed)]}
    for identity in ('curved-film','film-body','film-trace'):
        before,after=(variants[name].layout.bounds[identity] for name in ('baseline','transformed'))
        if any(abs(a-b)>1e-8 for a,b in zip(after,(before[0]+26,before[1],before[2]+26,before[3]))):
            raise ValueError('SVG dependency did not follow enlarged electrode: '+identity)
    cases={}
    for name,value in variants.items():
        target=out/(name+'.pptx');value.canvas.save(target)
        result=audit(target,require_native=True)
        if result['errors'] or result['warnings']:raise ValueError(result)
        (out/(name+'.scene.json')).write_text(json.dumps(value.record(),ensure_ascii=False,indent=2)+'\n')
        topology={}
        for identity in ('annular-electrode','film-body','film-trace','deformed-droplet'):
            shape=value.objects[identity]
            topology[identity]={'closed_subpaths':len(shape._element.xpath('.//a:close')),
                               'cubic_segments':len(shape._element.xpath('.//a:cubicBezTo'))}
        if topology['annular-electrode']!={'closed_subpaths':2,'cubic_segments':16}:
            raise ValueError('arc expansion or aperture changed')
        cases[name]={'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
            'parameters':dict(value.parameters),'layout':value.record()['layout'],'topology':topology,
            'render':'pending','visual_inspection':'pending','save_reopen':'pending'}
    paths=('scene_compiler.py','scene_svg_paths.py','svg_paths.py')
    manifest={'schema_version':1,'generator':'examples/build_svg_path_benchmark.py',
        'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'input_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'runtime_source_sha256':{'scripts/'+name:hashlib.sha256((ROOT/'scripts'/name).read_bytes()).hexdigest() for name in paths},
        'cases':cases,'dependency_regeneration':{'status':'pass','changed_parameters':['ring_stretch','shear'],'film_translation_logical_px':26},
        'scope':'SVG path data only, no complete SVG XML/CSS/text/clip importer; conceptual geometry, no scientific simulation'}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('Two SVG path scene variants -> '+str(out))


if __name__=='__main__':main()
