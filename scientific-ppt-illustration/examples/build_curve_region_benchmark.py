# SPDX-License-Identifier: MIT
"""Generate paired native-slide benchmarks for curved region operations."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
sys.path.insert(0,str(ROOT/'examples'))
from audit_pptx import audit
from path_regions import prepare_native, transform_region
from pptx_primitives import Canvas, transform_path
from curve_region_cases import build_cases


def add_header(canvas, title, note):
    if len(canvas.slide.shapes):
        canvas.slide=canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    canvas.text('Benchmark title',title,48,22,1100,48,size=24)
    canvas.text('Benchmark scope',note,51,78,1090,38,size=11)


def _slide(canvas, case, index):
    add_header(canvas,case['name'],
        'Two parameter variants in identical page coordinates; source curves, editable fills and Boolean outputs share each local frame.')
    columns=(35,615)
    variants=case['variants']
    rows=[]
    for column,(left,item) in enumerate(zip(columns,variants)):
        label=item['label']
        canvas.rect(f'{index} {column} panel',left,128,550,502,'F7F9FA','D8E1E4')
        canvas.text(f'{index} {column} variant',label,left+17,143,516,32,size=16)
        origin=(left+45,201)
        bx,by,bw,bh,bcolor=case['backdrop']
        canvas.rect(f'{index} {column} substrate',origin[0]+bx,origin[1]+by,bw,bh,bcolor)
        layers=item['display_layers']
        native_layers=[]
        for layer_number,(region,color) in enumerate(layers):
            transformed=transform_region(region,(1,0,0,1,*origin))
            native=prepare_native(transformed,min_feature=.001,max_path_commands=20000)
            if not native.commands:
                raise ValueError('benchmark native region unexpectedly empty')
            name=f'{case["name"]} / {label} / fill {layer_number+1}'
            canvas.path(name,list(native.commands),color,'536B72',1.1)
            native_layers.append({'area':native.area_after,'vertices':native.vertex_count,
                'path_count':native.path_count,'commands':len(native.commands),
                'max_vertex_displacement':native.max_vertex_displacement,
                'minimum_clearance':native.minimum_clearance})
        source_count=0;source_commands=0
        for path_number,(commands,color,width,path_label) in enumerate(item['source_paths']):
            final=transform_path(commands,origin=origin)
            canvas.path(f'{case["name"]} / {label} / source {path_label}',
                        final,None,color,width)
            source_count+=sum(row[0]=='M' for row in commands)
            source_commands+=len(commands)
        s=item['summary'];result=item['result']
        object_count=len(layers)+len(item['source_paths'])+2
        detail=(f'paths {source_count} · commands {source_commands} · samples {s["sampled_points"]}\n'
                f'islands {result.island_count} · holes {result.hole_count} · vertices {result.vertex_count}\n'
                f'area {s["operation_input_area"]:.1f} → {result.area:.1f} px²  ({s["area_delta"]:+.1f})\n'
                f'curve bound {s["curve_error_bound"]:.3f} · round bound {s["round_error_bound"]:.3f} px')
        canvas.text(f'{index} {column} metrics',detail,left+18,423,512,106,size=11)
        rows.append({'variant':label,'source_path_count':source_count,
            'source_command_count':source_commands,'sampled_vertices':s['sampled_points'],
            'curve_error_bound_px':s['curve_error_bound'],'round_error_bound_px':s['round_error_bound'],
            'islands':result.island_count,'holes':result.hole_count,'result_vertices':result.vertex_count,
            'area_before_or_clip_area':s['operation_input_area'],'area_after_boolean':result.area,
            'area_change':s['area_delta'],'native_path_objects':len(layers),
            'native_regions':native_layers,'native_total_path_commands':sum(row['commands'] for row in native_layers),
            'powerpoint_objects_per_variant':object_count,
            'reference_geometry':item['reference_geometry']})
    canvas.text(f'{index} coordinate note','Logical page px · conceptual geometry · no device dimensions or experimental claims',
                76,575,1040,25,size=10)
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    args=parser.parse_args()
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    canvas=Canvas(1200,675);cases=build_cases();metrics=[]
    for index,case in enumerate(cases,1):
        metrics.append({'name':case['name'],'variants':_slide(canvas,case,index)})
    target=out/'curve-region-benchmark.pptx'
    canvas.save(target)
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:
        raise ValueError(f'structural audit failed: {report}')
    if len(report['slides'])!=3 or report['package_image_usage']['pictures']:
        raise ValueError('benchmark must contain three native-only comparison pages')
    manifest={'schema_version':1,'generator':'examples/build_curve_region_benchmark.py',
        'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'cases_sha256':hashlib.sha256((ROOT/'examples/curve_region_cases.py').read_bytes()).hexdigest(),
        'path_regions_sha256':hashlib.sha256((ROOT/'scripts/path_regions.py').read_bytes()).hexdigest(),
        'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'slides':3,'metrics':metrics,'independent_probe':'pending',
        'audit':{'errors':len(report['errors']),'warnings':len(report['warnings']),
                 'pictures':report['package_image_usage']['pictures'],
                 'shapes':[slide['counts'].get('p:sp',0) for slide in report['slides']],
                 'custom_path_shapes':[slide['counts'].get('a:custGeom',0) for slide in report['slides']]},
        'powerpoint_render':'not run by generator','scope':'Developer-authored geometric fixtures only.'}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n')
    (out/'structure-audit.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(f'3 paired native curve/region cases -> {target}')
    print(json.dumps({'audit':manifest['audit'],'cases':metrics},indent=2,ensure_ascii=False))


if __name__=='__main__':
    main()
