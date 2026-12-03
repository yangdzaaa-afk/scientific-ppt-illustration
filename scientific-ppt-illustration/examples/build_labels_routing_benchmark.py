# SPDX-License-Identifier: MIT
"""Six native, paired annotation/routing pages plus a typography calibration deck."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import asdict

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from audit_pptx import audit
from label_layout import layout_labels
from path_regions import draw_path_region,prepare_native,transform_region
from planar_geometry import PolygonRegion
from pptx_primitives import Canvas
from route_paths import NamedObstacle,route_requests
from label_routing_cases import build_cases
from font_metrics import TextRun,measure_text,resolve_font


def _line(canvas,name,points,color='455B63',width=1.05,arrow=False):
    if len(points)<2:return None
    shape=canvas.path(name,[('M',*points[0]),*(('L',*p) for p in points[1:])],None,color,width)
    if arrow:
        from pptx_primitives import el
        line=shape._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}ln')
        line.append(el('tailEnd',type='triangle',w='sm',len='sm'))
    return shape


def _text(canvas,name,text,x,y,w,h,*,size,font_family='Arial',color='26383E'):
    shape=canvas.text(name,text,x,y,w,h,size=size,hex_color=color)
    from pptx.enum.text import MSO_AUTO_SIZE,MSO_ANCHOR,PP_ALIGN
    shape.text_frame.margin_left=shape.text_frame.margin_right=0
    shape.text_frame.margin_top=shape.text_frame.margin_bottom=0
    shape.text_frame.word_wrap=False;shape.text_frame.auto_size=MSO_AUTO_SIZE.NONE
    shape.text_frame.vertical_anchor=MSO_ANCHOR.TOP
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:run.font.name=font_family
    return shape


def _sample(canvas,name,metrics,x,y):
    from pptx.util import Pt
    from pptx.enum.text import PP_ALIGN
    from pptx_primitives import el
    shape=_text(canvas,name,'',x+metrics.padding[0]-metrics.text_bounds[0],
        y+metrics.padding[1]-metrics.text_bounds[1],
        metrics.box_size[0]-metrics.padding[0]-metrics.padding[2],
        metrics.box_size[1]-metrics.padding[1]-metrics.padding[3],size=metrics.size)
    lines={}
    for item in metrics.runs:lines.setdefault(item.line,[]).append(item)
    for index in range(len(metrics.line_advances)):
        p=shape.text_frame.paragraphs[0] if index==0 else shape.text_frame.add_paragraph()
        p.space_before=p.space_after=Pt(0);p.line_spacing=Pt(metrics.line_height*.8)
        line_runs=lines.get(index,())
        if line_runs and any(0x590<=ord(char)<=0x8ff for item in line_runs for char in item.text):
            p.alignment=PP_ALIGN.RIGHT;p._p.get_or_add_pPr().set('rtl','1')
        for item in line_runs:
            run=p.add_run();run.text=item.text;run.font.name=item.font.family;run.font.size=Pt(item.size)
            props=run._r.get_or_add_rPr()
            if item.baseline_shift:props.set('baseline',str(round(-item.baseline_shift/item.scale*100000)))
            # Explicit East Asian / complex-script names complement the Latin face.
            props.append(el('ea',typeface=item.font.family));props.append(el('cs',typeface=item.font.family))
    return shape


def _summary(canvas,case,variant,left,top):
    local_w,local_h=variant['canvas'];offset=(left,top)
    labels=variant['labels'];obstacles=variant['obstacles'];forbidden=variant['forbidden']
    placement=layout_labels(labels,obstacles=obstacles,forbidden=forbidden,canvas=(local_w,local_h),
        label_clearance=1.5,leader_cross_penalty=70,max_candidates=4000,max_shapes=500)
    obstacle_sources=[]
    for item in obstacles:
        if isinstance(item,NamedObstacle):obstacle_sources.append(item)
        else:obstacle_sources.append(NamedObstacle(item[0],item[1]))
    for item in placement.placements:
        x0,y0,x1,y1=item.frame
        obstacle_sources.append(NamedObstacle('label:'+item.label_id,PolygonRegion(((x0,y0),(x1,y0),(x1,y1),(x0,y1)))))
    routes=route_requests(variant['routes'],obstacles=tuple(obstacle_sources),clearance=3,
        corner_tolerance=.12,max_nodes=300,max_visibility_edges=80000,bend_penalty=2.5,
        existing_routes=tuple(('leader:'+p.label_id,p.leader_points) for p in placement.placements if len(p.leader_points)>1))
    metrics=[];native_path_objects=0;native_path_commands=0
    canvas.rect(case['name']+' / '+variant['name']+' / panel',left-7,top-35,local_w+14,local_h+217,'F7F9FA','D7E0E4')
    canvas.text(case['name']+' / '+variant['name']+' / caption',variant['name'],left,top-30,local_w,26,size=14)
    for drawing in variant['drawings']:
        region=transform_region(drawing.region,(1,0,0,1,*offset))
        native=prepare_native(region,min_feature=.0005,max_path_commands=30000)
        if not native.commands:continue
        draw_path_region(canvas,f'{drawing.name} | {case["name"]} | {variant["name"]}',
                         region,drawing.fill,drawing.line,drawing.width,min_feature=.0005,
                         max_path_commands=30000)
        native_path_objects+=1;native_path_commands+=len(native.commands)
        metrics.append({'id':drawing.name,'source_id':drawing.name,'area':native.area_after,
                        'islands':native.path_count,'holes':sum(len(h) for _,h in native.quantized_polygons),
                        'vertices':native.vertex_count,'path_commands':len(native.commands),
                        'max_quantization_displacement':native.max_vertex_displacement,
                        'minimum_clearance':native.minimum_clearance})
    for result in routes.routes:
        points=tuple((x+left,y+top) for x,y in result.points)
        if result.terminal_segment:
            end,tip=result.terminal_segment
            points=(*points,(tip[0]+left,tip[1]+top))
        _line(canvas,f'{case["name"]} / {variant["name"]} / {result.route_id} | {result.source_id} -> {result.target_id}',points,'405C71',1.05,arrow=bool(result.terminal_segment))
    route_metrics=[]
    for result in routes.routes:
        route_metrics.append({'route_id':result.route_id,'source_id':result.source_id,'target_id':result.target_id,
            'points':result.points,'length':result.length,'bends':result.bends,'cost':result.cost,'net_clearance':result.net_clearance,
            'clearance_polygon_error':result.round_error_bound,'terminal_segment':result.terminal_segment,
            'terminal_exempt_obstacle':result.terminal_exempt_obstacle,'crossings':result.crossings})
    for item in placement.placements:
        x,y=item.top_left;w=item.frame[2]-item.frame[0];h=item.frame[3]-item.frame[1]
        x+=left;y+=top
        chosen=next(label for label in labels if label.label_id==item.label_id)
        _sample(canvas,f'{case["name"]} / {variant["name"]} / {item.label_id} | {item.source_id} | {item.direction}',chosen.metrics,x,y)
        leader_points=tuple((px+left,py+top) for px,py in item.leader_points)
        if len(leader_points)>=2:_line(canvas,f'Leader | {case["name"]} / {variant["name"]} / {item.label_id} | {item.source_id}',leader_points,'536E78',.85)
    notes='\n'.join((f'Placed {len(placement.placements)}/{len(labels)} labels · unplaced {len(placement.unplaced)} · crossings {len(placement.crossing_pairs)}',
        f'Routes {len(routes.routes)}/{len(variant["routes"])} · route failures {len(routes.unplaced)} · nodes {routes.nodes_examined} · visibility checks {routes.visibility_edges_examined}',
        f'Native path objects {native_path_objects} · vertices {sum(o["vertices"] for o in metrics)} · commands {native_path_commands}',
        f'Font margin and ink box are FreeType estimates; fit uses rectangular label frame vs polygon obstacles.'))
    canvas.text(case['name']+' / '+variant['name']+' / report',notes,left,top+local_h+7,local_w,75,size=9,hex_color='354A50')
    labels_out=[]
    placements={p.label_id:p for p in placement.placements}
    for label in labels:
        p=placements.get(label.label_id)
        labels_out.append({'label_id':label.label_id,'source_id':label.source_id,
            'text':'\n'.join(run.text for run in label.metrics.runs),'font':label.metrics.font.family,
            'font_files':label.metrics.font_files,'font_size':label.metrics.size,'font_units':label.metrics.units,
            'ink_bounds_relative':label.metrics.ink_bounds,'text_bounds_relative':label.metrics.text_bounds,
            'box_size':label.metrics.box_size,'layout_margin_policy':label.metrics.layout_margin,
            'placement':None if p is None else {'direction':p.direction,'top_left':(p.top_left[0]+left,p.top_left[1]+top),
                'frame':tuple((value+(left if index%2==0 else top)) for index,value in enumerate(p.frame)),
                'score':p.score,'pinned':p.pinned,'violations':p.violations,
                'leader_points':tuple((a+left,b+top) for a,b in p.leader_points)}})
    # Separate final-output probes use Shapely predicates directly, not router helpers.
    from shapely.geometry import LineString,box
    contour_hits=[];label_hits=[];clearances=[]
    for item in placement.placements:
        for source in obstacles:
            identity,region=(source.source_id,source.region) if isinstance(source,NamedObstacle) else source
            if box(*item.frame).intersects(region.to_geometry()):contour_hits.append((item.label_id,identity))
    for result in routes.routes:
        line=LineString(result.points)
        for source in obstacle_sources:
            geometry=source.region.to_geometry()
            if line.relate(geometry)[0]!='F':label_hits.append((result.route_id,source.source_id))
            clearances.append(line.distance(geometry))
        if result.terminal_segment:
            terminal=LineString(result.terminal_segment)
            for source in obstacle_sources:
                if source.source_id==result.terminal_exempt_obstacle:continue
                geometry=source.region.to_geometry()
                if terminal.relate(geometry)[0]!='F':label_hits.append((result.route_id,source.source_id))
                clearances.append(terminal.distance(geometry))
    if contour_hits or label_hits:raise ValueError('independent final geometry probe failed')
    base_objects=len(variant['drawings'])
    annotation_objects=len(placement.placements)+len(routes.routes)+sum(len(p.leader_points)>=2 for p in placement.placements)
    return {'name':variant['name'],'labels':labels_out,
        'independent_probe':{'label_contour_hits':contour_hits,'route_obstacle_hits':label_hits,
            'measured_minimum_route_clearance':min(clearances) if clearances else None},
        'layout':{'placed':len(placement.placements),'unplaced':placement.unplaced,
            'total_cost':sum(p.score for p in placement.placements),
            'candidate_count':placement.candidates_examined,'candidate_budget':placement.candidate_budget,
            'stopped_by_budget':placement.stopped_by_budget,'leader_crossings':placement.crossing_pairs},
        'routes':route_metrics,'route_unplaced':routes.unplaced,
        'visibility_nodes':routes.nodes_examined,'visibility_edges_examined':routes.visibility_edges_examined,
        'native_objects':{'label_textboxes':len(placement.placements),'route_lines':len(routes.routes),
            'leaders':sum(len(p.leader_points)>=2 for p in placement.placements),
            'polygon_paths':native_path_objects,'polygon_path_commands':native_path_commands,
            'polygon_vertices':sum(o['vertices'] for o in metrics),
            'base_scene_objects_before_annotations':base_objects,
            'science_objects_after_annotations':base_objects+annotation_objects,
            'annotation_object_delta':annotation_objects},
        'geometry':{'objects':metrics,'path_count_before':native_path_objects,
            'path_count_after':native_path_objects,'hole_count_before':sum(o['holes'] for o in metrics),
            'hole_count_after':sum(o['holes'] for o in metrics),
            'area_before':sum(o['area'] for o in metrics),'area_after':sum(o['area'] for o in metrics)}}


def build_calibration(outdir):
    canvas=Canvas(1200,675);arial=resolve_font('Arial');han=resolve_font('Hiragino Sans GB');symbols=resolve_font('Apple Symbols')
    cases=(('Ascii / sizes 8–24 pt',('Channel CO2: 0.72 V','ΔG° = −1.25 eV')),
           ('English + Chinese + notation',('Porous electrode / 电极孔隙','Fe3O4 · H2O · 10 mA cm−2','pH 7.4 → 8.0')),
           ('Multiline frame and spacing',('Curved membrane aperture','Minimum clearance: 2.0 px','Species: H₂ + O₂ → H₂O')),
           ('Arabic: RAQM bidirectional shaping',()))
    samples=[]
    for page,(title,strings) in enumerate(cases):
        if page:canvas.slide=canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
        canvas.text(f'Calibration {page+1} title',title,45,30,1100,44,size=23)
        if page==0:
            for row,size in enumerate((8,10,12,14,16,20,24)):
                y=115+row*63;text=f'{strings[0]} · {size} pt'
                m=measure_text(text,arial,size=size)
                canvas.rect(f'calibration frame {size}',50,y,m.box_size[0],m.box_size[1],None,'94A7AC')
                name=f'PPT sample Arial {size}';_sample(canvas,name,m,50,y)
                samples.append({'page':page+1,'name':name,'frame':(50,y,*m.box_size),'metrics':asdict(m)})
                _text(canvas,f'predicted extent {size}',f'{m.box_size[0]} × {m.box_size[1]} logical px',750,y+8,360,24,size=11)
        elif page==1:
            for row,text in enumerate(strings):
                y=145+row*95;m=measure_text(text,han,fallback_faces=(arial,),size=20,padding=(5,3,5,3))
                canvas.rect(f'calibration frame {row+1}',50,y,m.box_size[0],m.box_size[1],None,'94A7AC')
                name=f'PPT sample mixed {row+1}';_sample(canvas,name,m,50,y)
                samples.append({'page':page+1,'name':name,'frame':(50,y,*m.box_size),'metrics':asdict(m)})
                _text(canvas,f'predicted mixed {row+1}',f'{m.box_size[0]} × {m.box_size[1]} · '+', '.join(family for _,_,family,_,_,_ in m.font_files),700,y+4,440,30,size=12)
        elif page==2:
            rich=(TextRun('CO'),TextRun('2',.7,.28),TextRun(' + Fe'),TextRun('3+',.7,-.4))
            multiline=(strings[0]+'\n'+strings[1],rich,strings[2])
            for row,text in enumerate(multiline):
                y=130+row*155;m=measure_text(text,han,fallback_faces=(arial,symbols),size=20,padding=(6,4,6,4),leading=1.35)
                canvas.rect(f'calibration frame multiline {row+1}',50,y,m.box_size[0],m.box_size[1],None,'94A7AC')
                name=f'PPT sample multiline {row+1}';_sample(canvas,name,m,50,y)
                samples.append({'page':page+1,'name':name,'frame':(50,y,*m.box_size),'metrics':asdict(m)})
                _text(canvas,f'predicted multiline {row+1}',f'{m.box_size[0]} × {m.box_size[1]} logical px; PowerPoint calibration pending',710,y+4,430,40,size=11)
        else:
            arabic=resolve_font('Geeza Pro');text='مرحبا بالعالم ١٢٣'
            run=TextRun(text,direction='rtl',language='ar')
            m=measure_text((run,),arabic,size=26,padding=(6,5,6,5))
            canvas.rect('calibration rtl frame',90,220,m.box_size[0],m.box_size[1],None,'94A7AC')
            name='PPT sample RTL Arabic';_sample(canvas,name,m,90,220)
            samples.append({'page':page+1,'name':name,'frame':(90,220,*m.box_size),'metrics':asdict(m)})
            _text(canvas,'RAQM measured Arabic','RAQM/FreeType shaped advance and ink bounds · '+str(m.box_size[0])+' × '+str(m.box_size[1])+' logical px',90,310,1030,45,size=14)
            _text(canvas,'RTL calibration note','Compare native PowerPoint bidi order, shaped forms, ink bbox, and textbox line height against the measurement record.',90,375,1030,45,size=12)
    target=outdir/'font-calibration-probe.pptx';canvas.save(target)
    (outdir/'font-calibration-metrics.json').write_text(json.dumps({'powerpoint_verified':False,'samples':samples},indent=2,ensure_ascii=False)+'\n')
    return target


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',required=True,type=Path);args=parser.parse_args()
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    canvas=Canvas(1200,675);case_results=[]
    for case_index,case in enumerate(build_cases(),1):
        if case_index>1:canvas.slide=canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
        canvas.text(f'Page {case_index} title',case['variants'][0]['title'],42,20,1110,35,size=22)
        canvas.text(f'Page {case_index} limitation',case['variants'][0]['note'],43,57,1110,27,size=9)
        variants=[]
        for variant_index,variant in enumerate(case['variants']):
            left=25+variant_index*590;top=145
            variants.append(_summary(canvas,case,variant,left,top))
        case_results.append({'case':case['name'],'variants':variants})
    target=out/'label-routing-benchmark.pptx';canvas.save(target)
    calibration=build_calibration(out)
    report=audit(target,require_native=True);calibration_audit=audit(calibration,require_native=True)
    if report['errors'] or report['warnings'] or calibration_audit['errors'] or calibration_audit['warnings']:
        raise ValueError('native label benchmark audit failed')
    probe={'schema_version':1,'files':{
        'label_routing_benchmark_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'font_calibration_probe_sha256':hashlib.sha256(calibration.read_bytes()).hexdigest(),
        'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
        'powerpoint_verified':False,'status':'structure_and_layout_generated; PowerPoint rendering pending',
        'benchmark':case_results,
        'limits':['Font advance and ink rectangles use identified local FreeType files; PowerPoint font substitution, textbox geometry, baseline, line breaking and fallback still need native calibration.',
                  'Text obstacles use measured rectangular frames. Polygon obstacles preserve true contours and holes. Layout is static; it does not reflow after interactive movement.',
                  'Routes use visibility-graph straight segments on clearance-buffered polygons; roundbuffer approximation error and actual minimum source clearance are reported. No cubic smoothing or automatic branch tree is generated.']}
    (out/'label-routing-report.json').write_text(json.dumps(probe,indent=2,ensure_ascii=False)+'\n')
    (out/'structure-audit.json').write_text(json.dumps({'labels':report,'font_calibration':calibration_audit},indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({'output':str(target),'calibration':str(calibration),
        'pages':[{'case':case['case'],'variants':[{'name':v['name'],'placed':v['layout']['placed'],
            'unplaced':len(v['layout']['unplaced']),'routes':len(v['routes']),'route_failures':len(v['route_unplaced'])} for v in case['variants']]}
                 for case in case_results],
        'audits':{'label_errors':len(report['errors']),'label_warnings':len(report['warnings']),
                  'calibration_errors':len(calibration_audit['errors']),'calibration_warnings':len(calibration_audit['warnings'])}},ensure_ascii=False))


if __name__=='__main__':main()
