# SPDX-License-Identifier: MIT
"""Build six conceptual scientific native clipped components and numerical evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from svg_import import import_svg
from svg_clip import ClipOptions
from scene_compiler import SceneCompiler
from svg_clip_oracle import compare,descendants,persisted_objects


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args(argv)
    source=ROOT/'examples/svg/clip-science.svg';raw=source.read_bytes()
    tolerance=.025
    scene=import_svg(raw,clip_options=ClipOptions(tolerance=tolerance))
    for identity,x,y,width,text,size in [
        ('Title',45,16,1110,'SVG CLIPPING  /  EDITABLE NATIVE CONTOURS',23),
        ('Subtitle',47,52,1100,'Conceptual science · sampled contours · no images · values are illustrative',12),
        ('Channels',48,86,1110,'01  Microchannel windows        A: union of local windows        B: object-bbox window + transform',15),
        ('Films',48,295,1110,'02  Perforated layers               A: local units + rotation             B: bbox units + reflection',15),
        ('Particles',48,565,1110,'03  Particle regions                 A: window with a hole                    B: ellipse in group bbox',15),
        ('Footnote',48,787,1100,'Clipped paths: pure fills; visible strokes / clipped gradients are rejected. Actual PowerPoint review pending.',10)]:
        scene['objects'].append({'id':'Clip'+identity,'type':'text',
            'geometry':{'x':x,'y':y,'width':width,'height':30,'text':text},
            'style':{'font_size':size,'text_color':'365564'}})
    compiled=SceneCompiler().compile(scene)
    numerical=compare(scene,compiled,tolerance)
    # Protect all prior artifacts. All geometry and numeric validation precedes publication.
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    target=out/'svg-clip-science.pptx';compiled.canvas.save(target)
    saved_numerical=compare(scene,persisted_objects(target),tolerance)
    if saved_numerical!=numerical:raise ValueError('saved package changed native contour comparisons')
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:raise ValueError('native-only audit failed: '+str(report))
    (out/'svg-clip-science.scene.json').write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
    leaves=list(descendants(scene['objects'][0]))
    selected=[]
    for variant in ('microchannel-variant-a','microchannel-variant-b','film-variant-a','film-variant-b',
                    'particles-variant-a','particles-variant-b'):
        rows=[r for r in numerical if r['variant']==variant]
        selected.append({'variant':variant,'native_object_name':rows[0]['scene_id'],
            'source_id':rows[0]['source_id'],'edit':'Move the native path, then recolor its fill; film body must retain two real holes.'})
    manifest={'generator':'examples/build_svg_clip_benchmark.py','source_sha256':hashlib.sha256(raw).hexdigest(),
        'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'pptx':target.name,
        'scope':'Three original scientific concepts, two variants each; not measured data.',
        'cost':scene['metadata']['clipping']['cost'],'clipped_native_paths':len(leaves),
        'source_to_scene':[{'scene_id':n['id'],**n['metadata']} for n in leaves],
        'omissions':scene['metadata']['clipping']['omissions'],
        'independent_numerical_oracle':{'method':'dense analytic cubic/circle/ellipse and hand-authored rectangles, independent transforms; actual native grid and EMU decode',
            'source_samples':4096,'comparisons':numerical,
            'saved_package_reopened_and_compared':True,
            'maximum_hausdorff_distance':max(r['hausdorff_distance'] for r in numerical),
            'scope':'sampled polygon geometry and topology only; neither source-curve topology certification nor actual PowerPoint rendering'},
        'native_audit':{'errors':report['errors'],'warnings':report['warnings'],
            'package_image_usage':report['package_image_usage'],'media_files':report['media_files']},
        'powerpoint_status':'not performed by worker; main must render and test edits',
        'powerpoint_review_objects':selected}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(str(target));print('Independent native contour comparisons: '+str(len(numerical)))


if __name__=='__main__':main()
