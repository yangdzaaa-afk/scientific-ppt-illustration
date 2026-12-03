# SPDX-License-Identifier: MIT
"""Import three original SVG documents with one strict vector-to-scene importer."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from svg_import import import_svg
from scene_compiler import SceneCompiler
from audit_pptx import audit

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args();out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    records={}
    for stem,title,scope in [
        ('microchannel','SVG document to native microchannel geometry','Nested groups, inherited strokes and rounded rectangles'),
        ('annular-sensor','A native sensor from an SVG document','Negative viewBox origin, opposite contours and independent paint opacity'),
        ('curved-interface','A native material interface from SVG','Filled sheared curves, local groups and explicit line joins')]:
        source=ROOT/'examples/svg'/(stem+'.svg');scene=import_svg(source.read_bytes())
        scene['objects'].extend([
            {'id':'Title','type':'text','geometry':{'x':48,'y':24,'width':1100,'height':62,'text':title},'style':{'font_size':26,'text_color':'354F60'}},
            {'id':'Scope','type':'text','geometry':{'x':50,'y':95,'width':1100,'height':48,'text':scope},'style':{'font_size':14,'text_color':'354F60'}},
            {'id':'Source','type':'text','geometry':{'x':50,'y':607,'width':1100,'height':40,'text':'Original conceptual SVG geometry; all imported parts and these annotations are native PowerPoint objects.'},'style':{'font_size':11,'text_color':'354F60'}}])
        compiled=SceneCompiler().compile(scene);target=out/(stem+'.pptx');compiled.canvas.save(target)
        result=audit(target,require_native=True)
        if result['errors'] or result['warnings']:raise ValueError(result)
        (out/(stem+'.scene.json')).write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
        mapping={}
        def visit(nodes):
            for node in nodes:
                original=node.get('metadata',{}).get('source_id')
                if original:mapping[original]=node['id']
                visit(node.get('children',[]))
        visit(scene['objects'])
        records[stem]={'source':'examples/svg/'+source.name,'svg_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'source_id_map':mapping,
            'render':'pending','visual_inspection':'pending','save_reopen':'pending'}
    manifest={'schema_version':1,'generator':'examples/build_svg_document_benchmark.py',
        'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'runtime_source_sha256':{'scripts/'+name:hashlib.sha256((ROOT/'scripts'/name).read_bytes()).hexdigest()
            for name in ('svg_import.py','svg_transforms.py','scene_compiler.py')},
        'cases':records,'scope':'Three developer-authored SVG documents; strict native geometry subset, not a complete SVG renderer or blind benchmark'}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('Three SVG documents -> '+str(out))

if __name__=='__main__':main()
