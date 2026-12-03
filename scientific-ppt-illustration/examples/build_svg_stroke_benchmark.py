# SPDX-License-Identifier: MIT
"""Three paired scientific concepts: native stroke outline clipping and evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from svg_clip import ClipOptions
from svg_import import import_svg
from scene_compiler import SceneCompiler
from svg_stroke_oracle import compare,descendants,persisted_objects


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args(argv);started=perf_counter()
    source=ROOT/'examples/svg/stroke-clip-science.svg';raw=source.read_bytes()
    scene=import_svg(raw,clip_options=ClipOptions(tolerance=.4,stroke_round_tolerance=.4))
    for identity,y,text,size in (
        ('Title',16,'SVG STROKE CLIPPING  /  NATIVE PAINT ENTITIES',23),
        ('Subtitle',53,'Conceptual geometry · local stroke outlines → full affine transform → clip · no images',12),
        ('Tubes',83,'01  Clipped tubing     A: round local stroke     B: nonuniform stroke area + object bbox clip',15),
        ('Traces',309,'02  Conductive traces over perforated film     A: miter     B: reflected bevel; fill .38 / stroke .82 alpha',15),
        ('Fibers',564,'03  Curved fibers through separated material windows     A: round cap     B: square cap + shear',15),
        ('Footnote',786,'Sampled outlines; per-case numeric evidence is not ideal SVG or PowerPoint display certification. Main review pending.',10)):
        scene['objects'].append({'id':'Stroke'+identity,'type':'text',
            'geometry':{'x':45,'y':y,'width':1110,'height':30,'text':text},
            'style':{'font_size':size,'text_color':'365564'}})
    compiled=SceneCompiler().compile(scene);numerical=compare(scene,compiled)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    target=out/'svg-stroke-science.pptx';compiled.canvas.save(target)
    reopened=compare(scene,persisted_objects(target))
    if reopened!=numerical:raise ValueError('saved native package changed decoded geometry')
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:raise ValueError('native audit failed: '+str(report))
    (out/'svg-stroke-science.scene.json').write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
    leaves=list(descendants(scene['objects'][0]))
    manifest={'schema_version':1,'generator':'examples/build_svg_stroke_benchmark.py',
        'source':'examples/svg/stroke-clip-science.svg','source_sha256':hashlib.sha256(raw).hexdigest(),
        'pptx':target.name,'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'generation_seconds':perf_counter()-started,'native_paths':len(leaves),
        'source_paint_map':[{'scene_id':node['id'],**node['metadata']} for node in leaves],
        'clipping':scene['metadata']['clipping'],
        'independent_native_geometry':{'method':'4096-step smooth cubic offsets from analytic tangents/normals, independent round cap arcs, analytic rectangle joins and affine world outlines; actual DrawingML grid/EMU decode',
            'comparisons':numerical,'saved_pptx_reopened':True,
            'maximum_hausdorff_distance':max(row['hausdorff_distance'] for row in numerical),
            'scope':'case-specific polygon geometry/topology thresholds only, not universal SVG offset or rendered-pixel certification'},
        'native_audit':{'errors':report['errors'],'warnings':report['warnings'],
            'package_image_usage':report['package_image_usage'],'media_files':report['media_files']},
        'powerpoint_review_objects':[{'variant':row['variant'],'name':row['native_name'],'paint_role':row['paint_role'],
            'edit':'Move/recolor this native path independently; preserve companion paint entity, holes and separated islands.'} for row in numerical],
        'powerpoint_status':'not run; main serial render/edit/save/reopen required',
        'science_scope':'Original conceptual tubing, conductive traces and fibers; dimensions/colors/alpha are illustrative, not measured data.',
        'limitations':['SVG arc-to-cubic error is separate; stroke curve/round bounds do not certify Boolean or ideal source topology.',
            'Round disk sweeps have pre-Boolean bounds; miter/bevel/square/butt use sampled polyline semantics without universal ideal offset bound.',
            'Native collapse/clearance failures explicitly reject, including some valid smooth curves; no implicit repair/simplification.',
            'Gradients remain strict-rejected by default, native-approximation uncalibrated; clipped gradients reject.']}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(str(target));print(str(len(numerical))+' independent saved native paint-entity comparisons')


if __name__=='__main__':main()
