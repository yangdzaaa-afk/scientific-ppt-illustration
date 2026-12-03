# SPDX-License-Identifier: MIT
"""Build explicitly approximate native SVG gradient integration cases."""
import argparse
import hashlib
import json
from math import cos,sin,radians,sqrt
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from scene_compiler import SceneCompiler
from svg_import import import_svg


def apply(matrix,point):
    a,b,c,d,e,f=matrix;x,y=point
    return a*x+c*y+e,b*x+d*y+f


def reference_color(stops,t,fill_alpha=1):
    """Independent SVG sRGB/non-premultiplied reference; returns float RGBA."""
    if t<=stops[0][0]:left=right=stops[0];ratio=0
    elif t>=stops[-1][0]:left=right=stops[-1];ratio=0
    else:
        for left,right in zip(stops,stops[1:]):
            if t<=right[0]:
                ratio=(t-left[0])/(right[0]-left[0]);break
    def rgb(stop):return [int(stop[1][index:index+2],16) for index in (0,2,4)]
    first,second=rgb(left),rgb(right)
    return ([a+(b-a)*ratio for a,b in zip(first,second)],
            (left[2]+(right[2]-left[2])*ratio)*fill_alpha)


def compiled_color(stops,t):
    """Hypothetical SVG interpolation of encoded stops, not PowerPoint pixels."""
    ordered=sorted(stops,key=lambda row:row[0])
    if t<=ordered[0][0]/100:row=ordered[0];nextrow=row;ratio=0
    elif t>=ordered[-1][0]/100:row=ordered[-1];nextrow=row;ratio=0
    else:
        for row,nextrow in zip(ordered,ordered[1:]):
            lo,hi=row[0]/100,nextrow[0]/100
            if lo<=t<=hi:
                ratio=(t-lo)/(hi-lo);break
    a=[int(row[1][index:index+2],16) for index in (0,2,4)]
    b=[int(nextrow[1][index:index+2],16) for index in (0,2,4)]
    return ([x+(y-x)*ratio for x,y in zip(a,b)],
            (row[2]+(nextrow[2]-row[2])*ratio)/100)


def native_gradient_stops(compiled,node):
    shape=compiled.objects[node['id']]
    gradients=shape._element.xpath('.//a:gradFill')
    if len(gradients)!=1:raise ValueError(f'{node["id"]} did not compile to exactly one native gradient')
    result=[]
    for stop in gradients[0].xpath('./a:gsLst/a:gs'):
        colors=stop.xpath('./a:srgbClr')
        if len(colors)!=1:raise ValueError('native gradient stop must use one direct sRGB color')
        alpha=colors[0].xpath('./a:alpha')
        result.append([int(stop.get('pos'))/1000,colors[0].get('val'),
                       int(alpha[0].get('val'))/1000 if alpha else 100])
    return result


def compare_sample(record,actual_t,expected_t,native_t,source_stops,native_stops,fill_alpha):
    if abs(actual_t-expected_t)>1e-9:
        raise ValueError(f'gradient coordinate mismatch: expected {expected_t}, got {actual_t}')
    expected=reference_color(source_stops,expected_t,fill_alpha)
    actual=compiled_color(native_stops,native_t)
    for channel,(reference,value) in enumerate(zip(expected[0],actual[0])):
        if abs(reference-value)>.500001:
            raise ValueError(f'gradient RGB channel {channel} differs: expected {reference}, got {value}')
    if abs(expected[1]-actual[1])>.000051:
        raise ValueError(f'gradient alpha differs: expected {expected[1]}, got {actual[1]}')
    record.update(svg_parameter=expected_t,observed_svg_parameter=actual_t,
                  normalized_native_parameter=native_t,
                  source_srgb_model_rgba=[*expected[0],expected[1]],
                  encoded_stop_srgb_model_rgba=[*actual[0],actual[1]])


def _source_records(nodes):
    found={}
    def walk(node,path=()):
        metadata=node.get('metadata',{});source_id=metadata.get('source_id')
        if source_id is not None:
            found.setdefault(source_id,[]).append({'scene_id':node['id'],'type':node['type'],
                'instance_path':metadata.get('instance_path',[])})
        for child in node.get('children',[]):walk(child,path)
    for node in nodes:walk(node)
    return found


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    parser.add_argument('--gradient-mode',choices=('strict','native-approximation'),default='strict',
        help='explicitly choose native-approximation to generate uncalibrated native gradient output')
    args=parser.parse_args(argv)
    source=ROOT/'examples/svg/gradient-science.svg';raw=source.read_bytes()
    scene=import_svg(raw,gradient_mode=args.gradient_mode)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    root=scene['objects'][0]
    variants=[node for node in root['children'] if node.get('metadata',{}).get('source_tag')=='use']
    required=['concentration-variant-a','concentration-variant-b','film-variant-a',
              'film-variant-b','microstructure-variant-a','microstructure-variant-b']
    if [node['metadata'].get('source_id') for node in variants]!=required:
        raise ValueError('expected exactly three ordered pairs of scientific SVG component variants')

    scene['objects'].extend([
        {'id':'PaintBenchmarkTitle','type':'text','geometry':{'x':44,'y':17,'width':1110,'height':36,
            'text':'NATIVE SVG PAINT  /  EXPLICIT APPROXIMATION'},
         'style':{'font_size':21,'text_color':'294958'}},
        {'id':'ConcentrationLabel','type':'text','geometry':{'x':52,'y':57,'width':520,'height':26,
            'text':'01  Concentration band  ·  user-space linear field'},
         'style':{'font_size':15,'text_color':'385C69'}},
        {'id':'ConcentrationVariantA','type':'text','geometry':{'x':70,'y':78,'width':250,'height':22,
            'text':'A · reference scale'},'style':{'font_size':11,'text_color':'526F78'}},
        {'id':'ConcentrationVariantB','type':'text','geometry':{'x':670,'y':78,'width':250,'height':22,
            'text':'B · 0.84× transformed instance'},'style':{'font_size':11,'text_color':'526F78'}},
        {'id':'FilmLabel','type':'text','geometry':{'x':52,'y':259,'width':520,'height':26,
            'text':'02  Thin-film stack  ·  transformed object-bbox field'},
         'style':{'font_size':15,'text_color':'385C69'}},
        {'id':'FilmVariantA','type':'text','geometry':{'x':70,'y':280,'width':250,'height':22,
            'text':'A · reference thickness'},'style':{'font_size':11,'text_color':'526F78'}},
        {'id':'FilmVariantB','type':'text','geometry':{'x':670,'y':280,'width':260,'height':22,
            'text':'B · 0.84× transformed instance'},'style':{'font_size':11,'text_color':'526F78'}},
        {'id':'MicroLabel','type':'text','geometry':{'x':52,'y':467,'width':560,'height':26,
            'text':'03  Transparent pore array  ·  native circular path gradients'},
         'style':{'font_size':15,'text_color':'385C69'}},
        {'id':'MicroVariantA','type':'text','geometry':{'x':70,'y':488,'width':250,'height':22,
            'text':'A · reference spacing'},'style':{'font_size':11,'text_color':'526F78'}},
        {'id':'MicroVariantB','type':'text','geometry':{'x':670,'y':488,'width':260,'height':22,
            'text':'B · 0.84× transformed instance'},'style':{'font_size':11,'text_color':'526F78'}},
        {'id':'ConceptNote','type':'text','geometry':{'x':52,'y':642,'width':1080,'height':20,
            'text':'Conceptual geometry. Native gradient display differs from SVG; color/alpha interpolation is uncalibrated and has no certified error bound.'},
         'style':{'font_size':9,'text_color':'667B83'}},
    ])
    compiled=SceneCompiler().compile(scene);target=out/'svg-gradient-science.pptx'
    compiled.canvas.save(target)
    report=audit(target,require_native=True)
    if report['errors'] or report['warnings']:
        raise ValueError('native PPTX audit failed: '+json.dumps(report,ensure_ascii=False))
    presentation=Presentation(target)
    native_root=presentation.slides[0].shapes[0]
    if native_root.shape_type!=MSO_SHAPE_TYPE.GROUP:raise ValueError('SVG content must remain one editable group')
    native_variant_groups=[shape for shape in native_root.shapes if shape.shape_type==MSO_SHAPE_TYPE.GROUP]
    if len(native_variant_groups)!=6:raise ValueError('expected six editable component instance groups')
    if len(presentation.slides)!=1:raise ValueError('benchmark must have one review slide')

    nodes_by_source=_source_records(scene['objects'])
    scene_nodes={}
    def index_nodes(node):
        scene_nodes[node['id']]=node
        for child in node.get('children',[]):index_nodes(child)
    for node in scene['objects']:index_nodes(node)
    source_linear=[(0,'2D438C',.90),(.35,'21A5C5',.72),(.70,'9CCC65',.82),(1,'F4D35E',.90)]
    source_film=[(0,'47535C',1),(.18,'D6DEE1',1),(.34,'79868B',1),
                 (.55,'F5E4AD',1),(.73,'929FA3',1),(1,'36434B',1)]
    source_radial=[(0,'F7CD70',.35),(.42,'49B7B0',.62),(1,'275D77',.90)]
    samples=[]
    for variant in ('concentration-variant-a','concentration-variant-b'):
        node=next(scene_nodes[row['scene_id']] for row in nodes_by_source[variant])
        leaf=next(child for child in _descendants(node) if child.get('metadata',{}).get('source_id')=='concentration-field')
        evidence=leaf['metadata']['paint_gradient'];matrix=leaf['geometry']['matrix']
        for x in (95,190,285):
            page_point=apply(matrix,(x,30));t_ref=x/380;t_actual=evidence['field'][0]*page_point[0]+evidence['field'][1]*page_point[1]+evidence['field'][2]
            lo,hi=evidence['native_parameter_range'];native_t=(t_actual-lo)/(hi-lo)
            record={'case':'concentration-band','variant':variant,'source_id':'concentration-field',
                    'source_point':[x,30],'page_point':list(page_point)}
            compare_sample(record,t_actual,t_ref,native_t,source_linear,
                           native_gradient_stops(compiled,leaf),.80);samples.append(record)
    for variant in ('film-variant-a','film-variant-b'):
        node=next(scene_nodes[row['scene_id']] for row in nodes_by_source[variant])
        leaf=next(child for child in _descendants(node) if child.get('metadata',{}).get('source_id')=='film-active-layer')
        evidence=leaf['metadata']['paint_gradient'];matrix=leaf['geometry']['matrix']
        # Independent inverse of the authored 7-degree rotation about (0.5, 0.5).
        angle=radians(7);co,si=cos(angle),sin(angle)
        for fraction in (.2,.5,.8):
            x=370*fraction;y=34
            nx,ny=x/370,(y-24)/20
            t_ref=.5+co*(nx-.5)+si*(ny-.5)
            page_point=apply(matrix,(x,y));t_actual=evidence['field'][0]*page_point[0]+evidence['field'][1]*page_point[1]+evidence['field'][2]
            lo,hi=evidence['native_parameter_range'];native_t=(t_actual-lo)/(hi-lo)
            record={'case':'metal-film','variant':variant,'source_id':'film-active-layer',
                    'source_point':[x,y],'page_point':list(page_point)}
            compare_sample(record,t_actual,t_ref,native_t,source_film,
                           native_gradient_stops(compiled,leaf),1);samples.append(record)
    for variant in ('microstructure-variant-a','microstructure-variant-b'):
        node=next(scene_nodes[row['scene_id']] for row in nodes_by_source[variant])
        leaf=next(child for child in _descendants(node) if child.get('metadata',{}).get('source_id')=='pore-a')
        evidence=leaf['metadata']['paint_gradient'];center=evidence['center'];qxx,qxy,qyy=evidence['radial_metric']
        outer=evidence['native_parameter_range'][1]
        for fraction in (0,.3535533905932738,.7071067811865476):
            point=(center[0]+fraction*outer/sqrt(qxx),center[1])
            t_ref=fraction;t_actual=sqrt(max(0,qxx*(point[0]-center[0])**2+
                2*qxy*(point[0]-center[0])*(point[1]-center[1])+qyy*(point[1]-center[1])**2))/outer
            record={'case':'transparent-microstructure','variant':variant,'source_id':'pore-a',
                    'page_point':list(point)}
            compare_sample(record,t_actual,t_ref,t_actual,source_radial,
                           native_gradient_stops(compiled,leaf),1);samples.append(record)

    sidecar=out/'svg-gradient-science.scene.json'
    sidecar.write_text(json.dumps(compiled.record(),ensure_ascii=False,indent=2)+'\n')
    manifest={
        'schema_version':1,
        'generator':'examples/build_svg_gradient_benchmark.py',
        'source':'examples/svg/gradient-science.svg',
        'svg_sha256':hashlib.sha256(raw).hexdigest(),
        'pptx':'svg-gradient-science.pptx',
        'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'native_audit':{'errors':len(report['errors']),'warnings':len(report['warnings']),
            'package_image_usage':report['package_image_usage'],
            'native_shape_count':sum(row['counts']['p:sp'] for row in report['slides']),
            'native_group_count':sum(row['counts']['p:grpSp'] for row in report['slides']),
            'native_gradient_count':sum(row['counts']['a:gradFill'] for row in report['slides']),
            'component_instance_groups':len(native_variant_groups)},
        'source_id_map':nodes_by_source,
        'gradient_mode':args.gradient_mode,
        'rendered_svg_equivalence':'not established',
        'rendered_error_bound':None,
        'encoded_parameter_checks':{'sample_count':len(samples),'all_passed':True,
            'scope':'Affine field and encoded stops under an SVG sRGB model only; excludes actual PowerPoint interpolation and rendered pixel equivalence.',
            'samples':samples},
        'powerpoint_review_objects':[
            {'name':variant,'scene_id':next(row['scene_id'] for row in nodes_by_source[variant]),
             'purpose':'Inspect native grouped component and compare A/B parameter transform.'}
            for variant in required],
        'scope':'Three conceptual scientific SVG geometries with two local-use variants each. Native editable groups/paths use explicit uncalibrated gradient approximation; PowerPoint interpolation is not SVG-equivalent. Parameter checks are not rendered-color acceptance. Values are illustrative, not measured data.',
    }
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('Native-approximation mode; rendered error bound not established.')
    print('Three gradient cases × two variants -> '+str(target))


def _descendants(node):
    for child in node.get('children',[]):
        yield child
        yield from _descendants(child)


if __name__=='__main__':main()
