# SPDX-License-Identifier: MIT
"""Same-source A/B: old first-feasible selection vs scored native C1 arrows."""
from copy import deepcopy
import argparse
import hashlib
import json
from math import acos,fsum,hypot
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from audit_pptx import audit
from font_metrics import resolve_font
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_curve_arrows import register_curve_arrow_scene,external_curve_geometry
from surface_coordinates import SurfaceMap
from material_compiler import GeometryFrame
from planar_geometry import PolygonRegion
from curve_scene_cases import build_cases,label,edge
from build_curve_scene_benchmark import (write,sha,record,oracle,native_path,polygon_from_path,
                                         native_text_box,metadata,N,numeric)


def ab_sources():
    result=[]
    for family,index,position in (('reaction',0,[310,190]),('device',1,[165,15]),('network',5,[310,90])):
        source=deepcopy(build_cases()[index]);geometry=source['objects'][1]['geometry']
        geometry['labels'].append(label('parameters','parameters:run','T = 298 K   p = 1 bar',position))
        if family!='device':
            guide=label('site-guide','guide:site','Surface site',[20,228]);guide['leader_anchor']=[95,205]
            geometry['labels'].append(guide)
        result.append((family,source))
    return tuple(result)


def composition_example():
    """Caller-owned entity contour + surface-map ports + one parameter label.

    The external entity and adapter live in one ordinary Scene group. All
    positions are in its shared local coordinates; root anchors move the group.
    This sample external body has no outline stroke, so its exact filled region
    is already its complete ink footprint. Other callers must supply theirs.
    """
    body=PolygonRegion(((210,80),(295,80),(295,190),(210,190)),
                       (((230,110),(275,110),(275,155),(230,155)),))
    mapping=SurfaceMap(GeometryFrame('cylinder_side',(40,140),(20,20)))
    surface=mapping.evaluate(.5,.5)
    route=edge('external-transfer','entity:surface','entity:readout',surface.projected,(460,140),strategies=(0,8,16))
    geometry=external_curve_geometry(canvas=[500,270],obstacle_regions=(('device-body','entity:device',body),),
        labels=[label('source','entity:surface','Surface point',[15,20]),
                label('readout','entity:readout','Readout',[395,20]),
                label('parameters','parameters:experiment','T = 298 K',[320,205])],routes=[route])
    geometry['routes'][0]['curve_tolerance']=.1
    outer,holes=body.polygons[0]
    source={'schema_version':1,'page':{'width':1200,'height':675},
        'style':{'fill':'B7CDD5','stroke':None,'text_color':'294653','line_width':.8},
        'objects':[{'id':'composition-title','type':'text','geometry':{'x':45,'y':25,'width':1100,'height':45,
            'text':'External native entity + surface point ports + protected parameters'},'style':{'font_size':23}},
            {'id':'external-assembly','type':'group','transform':{'translate':[130,130],'scale':1.7},
             'layout':{'target':'composition-title','self_anchor':'top','target_anchor':'bottom','offset':[0,55]},
             'children':[{'id':'external-body','type':'region','geometry':{'op':'polygon','outer':[list(p) for p in outer],
                 'holes':[[list(p) for p in hole] for hole in holes]},'metadata':{'source_id':'entity:device'}},
                 {'id':'external-links','type':'curve_arrow_scene','geometry':geometry,
                  'metadata':{'port_source':'SurfaceMap explicit chart point','world_point':list(surface.world),
                              'projected_point':list(surface.projected)}}]}]}
    return source


def _curves(shape):
    rows,width=native_path(shape);start=rows[0][1];result=[]
    for row in rows[1:]:
        if row[0]!='C':raise AssertionError('A/B selected shaft contains a polyline')
        result.append((start,*row[1:]));start=row[-1]
    return tuple(result),width


def _power_row(c,t):
    # Independent power-basis Horner evaluator and analytic derivatives.
    coefficients=tuple((p[0],3*(p[1]-p[0]),3*(p[2]-2*p[1]+p[0]),p[3]-3*p[2]+3*p[1]-p[0]) for p in zip(*c))
    point=tuple(((d*t+b)*t+a)*t+z for z,a,b,d in coefficients)
    first=tuple((3*d*t+2*b)*t+a for _,a,b,d in coefficients)
    second=tuple(6*d*t+2*b for _,_,b,d in coefficients)
    speed=hypot(*first)
    if speed<=1e-12:raise AssertionError('independent native curvature sample has zero speed')
    cross=abs(first[0]*second[1]-first[1]*second[0])
    return point,speed,cross/speed**2,cross**2/speed**5,cross/speed**3


def final_quality(path,source,payload):
    """Saved native ink, denser fixed Simpson and exact declared penalty weights.

    2048/4096 panels per cubic independently check the production adaptive
    integration. Differences are measured sensitivity, not error certificates.
    Geometry distances use actual encoded line widths, not prepared controls.
    """
    from shapely.geometry import LineString,Polygon,box
    with ZipFile(path) as archive:slide=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    named={s.find('p:nvSpPr/p:cNvPr',N).get('name'):s for s in slide.findall('.//p:sp',N)}
    root=source['objects'][1];identity=root['id'];scale=float(root['transform']['scale'])
    labels={};leaders={}
    for name,shape in named.items():
        if name.startswith(identity+'/labels/label:'):
            labels['label:'+name.rsplit(':',1)[1]]=box(*metadata(shape)['diagnostics']['layout_frame'])
        elif name.startswith(identity+'/labels/leader:'):
            rows,width=native_path(shape);points=[row[1] for row in rows if row[0] in ('M','L')]
            leaders['leader:'+name.rsplit(':',1)[1]]=LineString(points).buffer(width/2,cap_style='round',join_style='round',quad_segs=64)
    previous=[];results=[]
    for edge in payload.routing.edges:
        if edge.arrow is None:continue
        curves,width=_curves(named[identity+'/edge:'+edge.edge_id+'/shaft'])
        head_rows,_=native_path(named[identity+'/edge:'+edge.edge_id+'/head']);head=polygon_from_path(head_rows)
        head_points=[row[1] for row in head_rows if row[0] in ('M','L')][:3]
        head_axis=hypot(*(head_points[0][k]-(head_points[1][k]+head_points[2][k])/2 for k in (0,1)))
        integrals=[];dense=[];maximum_curvature=0.
        for panels in (2048,4096):
            sums=[0.,0.,0.]
            for curve in curves:
                rows=[_power_row(curve,i/panels) for i in range(panels+1)]
                for k in range(3):
                    values=[r[k+1] for r in rows]
                    sums[k]+=(values[0]+values[-1]+4*fsum(values[1:-1:2])+2*fsum(values[2:-1:2]))/(3*panels)
                if panels==4096:
                    dense.extend(r[0] for r in (rows if not dense else rows[1:]))
                    maximum_curvature=max(maximum_curvature,max(r[4] for r in rows)*scale)
            for a,b in zip(curves,curves[1:]):
                x=tuple(v-u for u,v in zip(a[2],a[3]));y=tuple(v-u for u,v in zip(b[0],b[1]))
                sums[1]+=acos(max(-1.,min(1.,fsum(p*q for p,q in zip(x,y))/hypot(*x)/hypot(*y))))
            integrals.append(tuple(sums))
        coarse,fine=integrals
        shaft=LineString(dense).buffer(width/2,cap_style='round',join_style='round',quad_segs=64);ink=shaft.union(head)
        proximity=[]
        for name,region in (*labels.items(),*leaders.items(),*previous):
            gap=ink.distance(region)/scale;proximity.append((name,gap,max(0.,1-gap/20)**2))
        length=(fine[0]+head_axis)/scale
        chord=hypot(*(a-b for a,b in zip(curves[0][0],head_points[0])))/scale
        components={'length':length/100,'turning':2*fine[1],'bending':15*fine[2]*scale,
                    'detour':4*max(0.,length/chord-1),'near_text_or_ink':3*fsum(p[2] for p in proximity)}
        metrics={'shaft_length_local_px':fine[0]/scale,'path_length_local_px':length,'detour_ratio':length/chord,
                 'total_turn_radians':fine[1],'bending_energy_inverse_local_px':fine[2]*scale,
                 'maximum_sampled_curvature_inverse_local_px':maximum_curvature,
                 'length_2048_4096_delta_local_px':abs(fine[0]-coarse[0])/scale,
                 'turn_2048_4096_delta_radians':abs(fine[1]-coarse[1]),
                 'bending_2048_4096_delta_inverse_local_px':abs(fine[2]-coarse[2])*scale}
        production=dict(edge.selected_quality.metrics)
        checks={'length_difference_local_px':abs(metrics['shaft_length_local_px']-production['shaft_length_local_px']),
                'turn_difference_radians':abs(metrics['total_turn_radians']-production['total_turn_radians']),
                'bending_difference_inverse_local_px':abs(metrics['bending_energy_inverse_local_px']-production['bending_energy_inverse_local_px'])}
        if checks['length_difference_local_px']>.005 or checks['turn_difference_radians']>.02 or checks['bending_difference_inverse_local_px']>.02:
            raise AssertionError(('production adaptive vs independent dense curvature',checks))
        results.append({'edge':edge.edge_id,'selected_strategy':edge.selected_strategy,'metrics':metrics,'score':fsum(components.values()),
            'weighted_components':components,'production_metric_crosscheck':checks,'proximity':proximity,
            'actual_shaft_width_px':width,'actual_shaft_footprint_area_px2':shaft.area,'actual_head_area_px2':head.area,
            'actual_head_vertices':head_points,'actual_shafts_are_cubics':True})
        previous.extend((('edge:'+edge.edge_id+':shaft',shaft),('edge:'+edge.edge_id+':head',head)))
    return {'edges':results,'aggregate_score':fsum(r['score'] for r in results),
            'method':'Actual saved XML; independent power-basis derivatives and 2048/4096-panel Simpson. Finite numerical measurements, not certified all-domain errors.'}


def composition_oracle(path,source,compiled,payload):
    from shapely.geometry import LineString,Polygon,box
    with ZipFile(path) as archive:slide=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    named={s.find('p:nvSpPr/p:cNvPr',N).get('name'):s for s in slide.findall('.//p:sp',N)}
    body=polygon_from_path(native_path(named['external-body'])[0])
    shaft,width=_curves(named['external-links/edge:external-transfer/shaft'])
    points=[_power_row(curve,i/4096)[0] for curve in shaft for i in range(4097)]
    shaft_ink=LineString(points).buffer(width/2,cap_style='round',join_style='round',quad_segs=64)
    head=polygon_from_path(native_path(named['external-links/edge:external-transfer/head'])[0])
    frames=[box(*metadata(s)['diagnostics']['layout_frame']) for name,s in named.items() if name.startswith('external-links/labels/label:')]
    required=3*source['objects'][1]['transform']['scale']
    gaps=[{'kind':'external_entity','shaft':shaft_ink.distance(body),'head':head.distance(body)}]
    gaps.extend({'kind':'text','shaft':shaft_ink.distance(frame),'head':head.distance(frame)} for frame in frames)
    if any(min(row['shaft'],row['head'])+.012<required for row in gaps):raise AssertionError('external composition footprint mismatch')
    scale=source['objects'][1]['transform']['scale'];translation=source['objects'][1]['transform']['translate']
    delta=compiled.layout.translations['external-assembly']
    expected=tuple(translation[k]+delta[k]+scale*(40,140)[k] for k in (0,1))
    if hypot(*(a-b for a,b in zip(shaft[0][0],expected)))>.002:raise AssertionError('surface-map port differs from anchored entity coordinate frame')
    if len([name for name in named if 'obstacle:' in name]):raise AssertionError('external body was duplicated by curve adapter')
    return {'all_clear':True,'actual_external_footprint_and_label_gaps':gaps,'required_clearance_page_px':required,
            'surface_port_in_ordinary_anchored_group_verified':True,'duplicate_adapter_body_paths':0}


def build(out_dir):
    out=Path(out_dir).resolve();out.mkdir(parents=True,exist_ok=False)
    compiler=SceneCompiler(registry=register_curve_arrow_scene(default_registry(),PreparedGeometry,font_faces={'sans':resolve_font('Arial')}))
    artifacts=[];comparisons=[];targets=[]
    for family,common in ab_sources():
        pair=[]
        common_hash=hashlib.sha256(json.dumps(common,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        for letter,policy in (('A','first_feasible'),('B','naturalness')):
            source=deepcopy(common);source['objects'][1]['geometry']['selection_policy']=policy
            prepared=compiler.prepare(source)[3][1];payload=prepared.geometry.payload;compiled=compiler.compile(source)
            name=family+'-'+letter;path=out/(name+'.pptx');compiled.canvas.save(path)
            geometry_evidence=oracle(path,source,payload,compiled);quality=final_quality(path,source,payload)
            report=audit(path,require_native=True)
            if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
            reopened=Presentation(path);copy=out/(name+'-python-reopened.pptx');reopened.save(copy)
            if oracle(copy,source,payload,compiled)!=geometry_evidence:raise AssertionError('A/B saved geometry changed')
            write(out/(name+'.scene.json'),compiled.record());write(out/(name+'-plan.json'),record(payload))
            attempts=[{'edge':e.edge_id,'selected':e.selected_strategy,'policy':e.selection_policy,
                'attempts':[{'index':a.strategy_index,'status':a.status,'reason':a.reason,'quality':record(a.quality)} for a in e.attempts]} for e in payload.routing.edges]
            artifact={'family':family,'case':letter,'file':path.name,'sha256':sha(path),'bytes':path.stat().st_size,
                'selection_policy':policy,'geometry_oracle':geometry_evidence,'quality_oracle':quality,
                'native_audit':{'errors':0,'warnings':0,'media':0},'candidate_evidence':attempts,
                'cost':{'adapter_shapes':payload.shape_count,'path_commands':payload.path_commands,'gradient_stops':0,
                        'editable_arrows':sum(e.arrow is not None for e in payload.routing.edges),
                        'editable_label_texts':len(payload.labels.texts),'editable_arrow_leaves':2*sum(e.arrow is not None for e in payload.routing.edges)},
                'reservations':dict(payload.routing.reservations),
                'leader_reservations':dict(payload.routing.leader_reservations),
                'combined_reservations':dict(payload.routing.combined_reservations),'PowerPoint_render':'not run'}
            write(out/(name+'-evidence.json'),artifact);artifacts.append(artifact);pair.append(artifact)
            edge_id=payload.routing.edges[0].edge_id
            targets.append({'file':str(path),'root':prepared.identity,'shaft':prepared.identity+'/edge:'+edge_id+'/shaft',
                'head':prepared.identity+'/edge:'+edge_id+'/head','parameter_text':prepared.identity+'/labels/label:parameters',
                'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run'})
        a,b=pair
        if any(a[key]!=b[key] for key in ('reservations','leader_reservations','combined_reservations')):
            raise AssertionError('A/B candidate/leader/combined reservations differ')
        comparisons.append({'family':family,'same_scene_except_selection_policy':True,
            'same_source_without_selection_policy_sha256':common_hash,
            'A_rule':'lowest feasible strategy index; all candidates evaluated for equal-budget evidence',
            'B_rule':'minimum explicit dimensionless naturalness score; strategy index breaks ties',
            'same_font_metrics_parameters_and_ports':True,'same_candidate_reservations':True,
            'A_score':a['quality_oracle']['aggregate_score'],'B_score':b['quality_oracle']['aggregate_score'],
            'score_gain':a['quality_oracle']['aggregate_score']-b['quality_oracle']['aggregate_score'],
            'A_selected':[r['selected_strategy'] for r in a['quality_oracle']['edges']],
            'B_selected':[r['selected_strategy'] for r in b['quality_oracle']['edges']]})
    if not any(c['A_selected']!=c['B_selected'] and c['score_gain']>1 for c in comparisons):
        raise AssertionError('A/B requires an independently demonstrated useful selection change')
    example=composition_example();prepared=compiler.prepare(example);compiled=compiler.compile(example)
    path=out/'external-entity-composition.pptx';compiled.canvas.save(path);report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    write(out/'external-entity-composition.scene.json',compiled.record())
    # No duplicate obstacle drawing: only the caller's external-body carries its
    # one native shape. The arrow adapter emits labels/arrows, no body contour.
    node=prepared[3][1].children[1];assert not node.geometry.payload.drawn_obstacles
    external_oracle=composition_oracle(path,example,compiled,node.geometry.payload)
    write(out/'external-entity-composition-plan.json',record(node.geometry.payload))
    sources=['scripts/scene_curve_arrows.py','scripts/curve_route_planner.py','scripts/scene_label.py','examples/build_curve_scene_benchmark.py',
             'examples/build_curve_scene_ab_benchmark.py','tests/test_scene_curve_arrows.py','references/curve-arrow-scene.md']
    result={'schema':1,'artifacts':artifacts,'comparisons':comparisons,'source_sha256':{name:sha(ROOT/name) for name in sources},
        'composition_example':{'file':path.name,'sha256':sha(path),'drawn_adapter_obstacles':0,'native_audit':{'errors':0,'warnings':0,'media':0},
            'final_native_oracle':external_oracle,
            'API':'external_curve_geometry(canvas=..., obstacle_regions=((id,source_id,PolygonRegion),...), labels=..., routes=...)',
            'surface_port':'SurfaceMap explicit evaluate(u,v).projected in the same local frame; parent Scene group and root anchor transform both together'},
        'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run'}
    write(out/'ab-manifest.json',result);write(out/'powerpoint-calibration.json',targets)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    args=parser.parse_args();r=build(args.out_dir);print(json.dumps({'pairs':len(r['comparisons']),'comparisons':r['comparisons']}))
