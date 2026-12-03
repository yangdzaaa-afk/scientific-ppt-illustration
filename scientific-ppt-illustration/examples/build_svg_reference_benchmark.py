# SPDX-License-Identifier: MIT
"""Expand a reusable SVG sensor component into native editable PowerPoint groups."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from scene_compiler import SceneCompiler
from svg_import import import_svg


def source_map(nodes):
    mapping={}
    def visit(node):
        metadata=node.get('metadata',{})
        source_id=metadata.get('source_id')
        if source_id is not None:
            mapping.setdefault(source_id,[]).append({
                'scene_id':node['id'],
                'source_tag':metadata.get('source_tag'),
                'instance_path':metadata.get('instance_path',[]),
            })
        for child in node.get('children',[]):visit(child)
    for node in nodes:visit(node)
    return mapping


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args(argv)
    out=args.out_dir.resolve()
    out.mkdir(parents=True,exist_ok=False)

    source=ROOT/'examples/svg/local-components.svg'
    raw=source.read_bytes()
    scene=import_svg(raw)
    root=scene['objects'][0]
    placements=[node for node in root['children'] if node.get('metadata',{}).get('source_tag')=='use']
    if [node['metadata'].get('source_id') for node in placements]!=[
            'sensor-upstream','sensor-middle','sensor-downstream']:
        raise ValueError('expected three ordered sensor component instances')

    compiled=SceneCompiler().compile(scene)
    target=out/'svg-local-components.pptx'
    compiled.canvas.save(target)
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:
        raise ValueError('native PPTX audit failed: '+json.dumps(report,ensure_ascii=False))

    restored=Presentation(target)
    if len(restored.slides)!=1:raise ValueError('benchmark should produce one slide')
    native_root=restored.slides[0].shapes[0]
    if native_root.shape_type!=MSO_SHAPE_TYPE.GROUP:
        raise ValueError('imported SVG root must remain a native PowerPoint group')
    native_placements=list(native_root.shapes)[-len(placements):]
    if len(native_placements)!=3 or any(shape.shape_type!=MSO_SHAPE_TYPE.GROUP for shape in native_placements):
        raise ValueError('the three SVG use instances must remain native PowerPoint groups')
    if any(len(shape.shapes)!=1 or shape.shapes[0].shape_type!=MSO_SHAPE_TYPE.GROUP
           for shape in native_placements):
        raise ValueError('each use instance must retain its referenced source group')

    mapping=source_map(scene['objects'])
    repeated=mapping.get('cell-shell',[])
    if len(repeated)!=3 or len({tuple(item['instance_path']) for item in repeated})!=3:
        raise ValueError('source ID mapping must identify three distinct cell-shell instances')
    sidecar=out/'svg-local-components.scene.json'
    sidecar.write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
    manifest={
        'schema_version':1,
        'generator':'examples/build_svg_reference_benchmark.py',
        'source':'examples/svg/local-components.svg',
        'svg_sha256':hashlib.sha256(raw).hexdigest(),
        'pptx':'svg-local-components.pptx',
        'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'native_audit':{
            'errors':len(report['errors']),
            'warnings':len(report['warnings']),
            'package_image_usage':report['package_image_usage'],
            'repeated_component_groups':len(native_placements),
        },
        'source_id_map':mapping,
        'scope':'Original SVG component integration case; repeated local use references expanded as native editable groups. PowerPoint rendering and editing remain to be checked separately.',
    }
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('Three reusable SVG sensor instances -> '+str(target))


if __name__=='__main__':main()
