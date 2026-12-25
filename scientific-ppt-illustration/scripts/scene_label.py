# SPDX-License-Identifier: MIT
"""Opt-in Scene IR adapter for contour-aware native scientific labels/routes.

All JSON positions/distances are local logical px; labels.text_size and text
runs use PowerPoint points. Preparation solves in local coordinates, then maps
each output point once through PreparationContext.point and scales all lengths
uniformly by context.scale. FreeType/RAQM values are evidence, not PowerPoint
glyph bounds. Importing/registering this adapter does not import Shapely.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
from math import hypot,isfinite
from pathlib import Path
import re

from font_metrics import FontFace,TextRun,font_face,measure_text
from native_scripts import apply_measured_run, normalize_runs, scientific_segments
from label_layout import ForbiddenZone,LabelSpec,layout_labels
from planar_geometry import PolygonRegion
from route_paths import NamedObstacle,RoutePort,route_connector

_ID=re.compile(r'[A-Za-z][A-Za-z0-9_.:-]{0,63}\Z')
_DIRECTIONS=frozenset(('N','NE','E','SE','S','SW','W','NW'))
_LIMITS={'max_obstacles':128,'max_forbidden':128,'max_labels':128,'max_routes':128,
         'max_ring_vertices':5000,'max_total_ring_vertices':20000,'max_characters':10000,
         'max_candidates':50000,'max_route_nodes':2000,'max_visibility_edges':1000000,
         'max_search_states':1000000,'max_path_commands':20000,'max_shapes':2000}
_BUDGET_KEYS=frozenset(_LIMITS)


@dataclass(frozen=True)
class FontEvidence:
    alias: str
    path: str
    index: int
    family: str
    style: str
    requested_family: str
    fallback: bool
    registered_requested_family: str
    registered_fallback: bool
    sha256: str


@dataclass(frozen=True)
class PreparedFont:
    face: FontFace
    alias: str
    digest: str


@dataclass(frozen=True)
class PreparedText:
    local_id: str
    source_id: str
    text: str
    frame: tuple
    text_frame: tuple
    metrics: object
    fonts: tuple
    direction: str|None
    diagnostics: tuple


@dataclass(frozen=True)
class PreparedPath:
    local_id: str
    source_id: str
    role: str
    points: tuple
    width: float
    arrow: bool
    metadata: tuple


@dataclass(frozen=True)
class PreparedLabelScene:
    texts: tuple
    paths: tuple
    diagnostics: tuple
    costs: tuple
    budgets: tuple
    scale: float


@dataclass(frozen=True)
class LabelRoutingPreparation:
    """Optional composition hook; local routes/real contours after label layout.

    The normal label_scene adapter never requests this hook and keeps its
    existing payload, diagnostics and native output. Hook consumers own routing
    and aggregate accounting; all source/font/layout validation already ran.
    """
    routes: tuple
    obstacles: tuple
    leaders: tuple
    item_sources: tuple
    budgets: tuple
    canvas: tuple


def _keys(value,allowed,required,label):
    if not isinstance(value,dict) or set(value)-allowed or required-set(value):
        raise ValueError(f'{label} has unknown or missing fields')


def _list(value,label,minimum=0,maximum=10000):
    if not isinstance(value,list) or not minimum<=len(value)<=maximum:
        raise ValueError(f'{label} must be an array with {minimum}..{maximum} entries')
    return value


def _string(value,label,limit=256):
    if not isinstance(value,str) or not value or not value.strip() or len(value)>limit:
        raise ValueError(f'{label} must be nonempty bounded text')
    if any(ord(c)<0x20 and c not in '\t\n\r' for c in value):
        raise ValueError(f'{label} contains a control character')
    return value


def _identity(value,label):
    value=_string(value,label,64)
    if not _ID.fullmatch(value):raise ValueError(f'{label} has invalid local identity syntax')
    return value


def _number(context,value,label):
    # Scene expressions are intentionally evaluated only by the host compiler.
    result=context.numeric(value)
    if isinstance(result,bool) or not isinstance(result,(int,float)) or not isfinite(result):
        raise ValueError(f'{label} must resolve to a finite number')
    if abs(float(result))>27273042316900/10160:
        raise ValueError(f'{label} exceeds the DrawingML coordinate range')
    return float(result)


def _bounded_int(value,label,low,high):
    if isinstance(value,bool) or not isinstance(value,int) or not low<=value<=high:
        raise ValueError(f'{label} must be an integer in [{low},{high}]')
    return value


def _budget(geometry,key,default):
    value=geometry.get('budgets',{}).get(key,default)
    low=0 if key in ('max_obstacles','max_forbidden','max_routes') else 1
    return _bounded_int(value,key,low,_LIMITS[key])


def _ring(context,value,label,max_vertices):
    rows=_list(value,label,3,max_vertices)
    points=[]
    for index,point in enumerate(rows):
        point=_list(point,f'{label}[{index}]',2,2)
        points.append(tuple(_number(context,v,f'{label}[{index}] coordinate') for v in point))
    if points[0]==points[-1] or len(set(points))!=len(points):
        raise ValueError(f'{label} must be an open ring with unique vertices')
    return tuple(points)


def _region_input(context,raw,label,max_vertices):
    _keys(raw,{'id','source_id','outer','holes','parts'},{'id','source_id'},label)
    if ('outer' in raw)==('parts' in raw):
        raise ValueError(f'{label} must provide exactly one of outer or parts')
    identity=_identity(raw['id'],label+' id');source=_identity(raw['source_id'],label+' source_id')
    if 'outer' in raw:
        source_parts=((raw['outer'],raw.get('holes',[])),)
    else:
        if 'holes' in raw:raise ValueError(f'{label} uses holes inside each parts entry')
        source_parts=tuple((_part['outer'],_part.get('holes',[])) for _part in
            _validated_parts(context,raw['parts'],label,max_vertices))
    parts=[];count=hole_count=0
    for part_index,(outer_raw,hole_rows) in enumerate(source_parts):
        outer=_ring(context,outer_raw,f'{label} part {part_index} outer',max_vertices)
        holes=tuple(_ring(context,hole,f'{label} part {part_index} hole {i}',max_vertices)
                    for i,hole in enumerate(_list(hole_rows,f'{label} part {part_index} holes',0,128)))
        count+=len(outer)+sum(map(len,holes));hole_count+=len(holes)
        parts.append((outer,holes))
    if count>max_vertices:raise ValueError(f'{label} ring vertex budget exceeded')
    if hole_count>128:raise ValueError(f'{label} total hole count exceeds 128')
    return identity,source,tuple(parts),count,hole_count


def _validated_parts(context,value,label,max_vertices):
    rows=_list(value,label+' parts',1,32)
    parsed=[]
    for i,row in enumerate(rows):
        _keys(row,{'outer','holes'},{'outer'},f'{label} part[{i}]')
        parsed.append(row)
    return tuple(parsed)


def _freeze_pairs(value):return tuple(sorted(value.items()))


def _metadata_size(metadata):
    try:encoded=json.dumps(metadata,ensure_ascii=False,allow_nan=False,sort_keys=True)
    except (TypeError,ValueError,RecursionError) as error:
        raise ValueError('label_scene leaf metadata is not finite JSON data') from error
    if len(encoded.encode('utf-8'))>16000:raise ValueError('label_scene leaf metadata exceeds 16 KiB')
    return len(encoded.encode('utf-8'))


def _face_digest(face):
    path=Path(face.path)
    if not path.is_file() or path.stat().st_size>64*1024*1024:
        raise ValueError('registered font file is missing or exceeds 64 MiB')
    try:digest=sha256(path.read_bytes()).hexdigest()
    except OSError as error:raise ValueError('registered font file cannot be read') from error
    return digest


def _path_cost(path):return len(path.points)


def _path_bounds(path):
    points=path.points
    if not points:return None
    pad=max(.01,path.width*5 if path.arrow else path.width/2)
    return (min(p[0] for p in points)-pad,min(p[1] for p in points)-pad,
            max(p[0] for p in points)+pad,max(p[1] for p in points)+pad)


def _native_polyline(points):
    """Mirror Canvas.path's integer-local and EMU-rounded shape coordinates."""
    if len(points)<2:raise ValueError('native path requires at least two points')
    left=min(point[0] for point in points);top=min(point[1] for point in points)
    width=max(max(point[0] for point in points)-left,.1)
    height=max(max(point[1] for point in points)-top,.1)
    local_width=round(width*1000);local_height=round(height*1000)
    emu_width=round(width*10160);emu_height=round(height*10160)
    emu_left=round(left*10160);emu_top=round(top*10160)
    limit=27273042316900
    if (min(local_width,local_height)<1 or min(emu_width,emu_height)<1 or
            max(abs(emu_left),abs(emu_top),emu_width,emu_height)>limit):
        raise ValueError('native route cannot be represented on the Canvas path/EMU grid')
    mapped=[];error=0.0
    for x,y in points:
        lx=round((x-left)*1000);ly=round((y-top)*1000)
        point=(emu_left/10160+lx/ local_width*(emu_width/10160),
               emu_top/10160+ly/ local_height*(emu_height/10160))
        if not all(isfinite(value) for value in point):raise ValueError('native route quantization is nonfinite')
        mapped.append(point);error=max(error,hypot(point[0]-x,point[1]-y))
    if any(a==b for a,b in zip(mapped,mapped[1:])):
        raise ValueError('native route segment collapses on the Canvas path grid')
    return tuple(mapped),error


def _transform_point(context,point):
    return tuple(context.point(*point))


def _font_alias(alias,table):
    if not isinstance(alias,str) or not _ID.fullmatch(alias) or alias not in table:
        raise ValueError(f'unknown registered font alias: {alias!r}')
    return table[alias]


def _resolve_geometry(geometry,context,registered_fonts,prepared_geometry,*,preparation_hook=None,layout_budget_hook=None):
    _keys(geometry,{'canvas','obstacles','forbidden','labels','routes','budgets','leader_width'},
          {'canvas','obstacles','labels'},'label_scene geometry')
    _keys(geometry.get('budgets',{}),_BUDGET_KEYS,frozenset(),'label_scene budgets')
    budgets={key:_budget(geometry,key,cap) for key,cap in _LIMITS.items()}
    for key,host_limit in (('max_shapes',min(2000,context.max_shapes)),
                           ('max_path_commands',min(20000,context.max_path_commands))):
        if key not in geometry.get('budgets',{}):
            budgets[key]=min(budgets[key],host_limit)
        elif budgets[key]>host_limit:
            raise ValueError(f'{key} exceeds compiler ceiling')
    canvas=_list(geometry['canvas'],'label_scene canvas',2,2)
    width,height=(_number(context,value,'canvas dimension') for value in canvas)
    if not 1<=width<=5040 or not 1<=height<=5040:raise ValueError('label_scene canvas dimensions must be in [1,5040]')
    leader_width=_number(context,geometry.get('leader_width',1), 'leader_width')
    if not 0<leader_width<=100 or leader_width*context.scale>100:
        raise ValueError('leader_width must remain in (0,100] logical px after transform')

    # Validate the complete nested schema and IDs before constructing geometry,
    # opening fonts for measurement, or invoking the optional Shapely backend.
    obstacle_rows=_list(geometry['obstacles'],'obstacles',0,budgets['max_obstacles'])
    forbidden_rows=_list(geometry.get('forbidden',[]),'forbidden',0,budgets['max_forbidden'])
    label_rows=_list(geometry['labels'],'labels',1,budgets['max_labels'])
    route_rows=_list(geometry.get('routes',[]),'routes',0,budgets['max_routes'])
    if 1+len(label_rows)+len(route_rows)>budgets['max_shapes']:
        raise ValueError('label_scene minimum output shape cost exceeds budget')
    if 2*len(route_rows)>budgets['max_path_commands']:
        raise ValueError('label_scene minimum path command cost exceeds budget')
    identities=set();raw_obstacles=[];raw_forbidden=[];ring_vertices=0
    for i,row in enumerate(obstacle_rows):
        parsed=_region_input(context,row,f'obstacle[{i}]',budgets['max_ring_vertices'])
        identity,source,parts,count,_=parsed
        if identity in identities:raise ValueError('local obstacle IDs must be unique')
        identities.add(identity);ring_vertices+=count;raw_obstacles.append(parsed)
    for i,row in enumerate(forbidden_rows):
        parsed=_region_input(context,row,f'forbidden[{i}]',budgets['max_ring_vertices'])
        identity,source,parts,count,_=parsed
        if identity in identities:raise ValueError('local IDs must be unique across geometry and labels')
        identities.add(identity);ring_vertices+=count;raw_forbidden.append(parsed)
    raw_labels=[];character_count=0
    for i,row in enumerate(label_rows):
        _keys(row,{'id','source_id','text','anchor','preferred','fixed_top_left','leader_anchor',
                   'min_gap','max_candidates','font','size','direction','language'},
              {'id','source_id','text','anchor','font','size'},f'label[{i}]')
        identity=_identity(row['id'],f'label[{i}] id');source=_identity(row['source_id'],f'label[{i}] source_id')
        if identity in identities:raise ValueError('local IDs must be unique across all label_scene items')
        identities.add(identity)
        label_text=_string(row['text'],f'label[{i}] text',4096)
        character_count+=len(label_text)
        anchor=_list(row['anchor'],f'label[{i}] anchor',2,2)
        anchor=tuple(_number(context,v,f'label[{i}] anchor') for v in anchor)
        preferred=_list(row.get('preferred',['NE','NW','SE','SW','N','S','E','W']),
                        f'label[{i}] preferred',1,8)
        if any(not isinstance(value,str) or value not in _DIRECTIONS for value in preferred) or len(set(preferred))!=len(preferred):
            raise ValueError(f'label[{i}] preferred directions are invalid or duplicated')
        fixed=None if 'fixed_top_left' not in row else tuple(_number(context,v,f'label[{i}] fixed top-left')
            for v in _list(row['fixed_top_left'],f'label[{i}] fixed_top_left',2,2))
        leader=None if 'leader_anchor' not in row else tuple(_number(context,v,f'label[{i}] leader anchor')
            for v in _list(row['leader_anchor'],f'label[{i}] leader_anchor',2,2))
        gap=_number(context,row.get('min_gap',2),f'label[{i}] min_gap')
        if gap<0:raise ValueError('label min_gap must be nonnegative')
        candidates=_bounded_int(row.get('max_candidates',min(64,8*len(preferred))),
                                f'label[{i}] max_candidates',1,64)
        _keys(row['font'],{'family','fallbacks'},{'family'},f'label[{i}] font')
        family=_string(row['font']['family'],f'label[{i}] font family',64)
        fallback_names=_list(row['font'].get('fallbacks',[]),f'label[{i}] font fallbacks',0,8)
        if any(not isinstance(alias,str) for alias in fallback_names) or len(set(fallback_names))!=len(fallback_names):
            raise ValueError(f'label[{i}] fallback font aliases must be unique strings')
        primary=_font_alias(family,registered_fonts)
        fallbacks=tuple(_font_alias(alias,registered_fonts) for alias in fallback_names)
        if len({item.face.path for item in (primary,*fallbacks)})!=1+len(fallbacks):
            raise ValueError(f'label[{i}] font aliases must resolve to distinct font files')
        size=_number(context,row['size'],f'label[{i}] point size')
        if not .5<=size<=400:raise ValueError('label point size must be in [.5,400]')
        direction=row.get('direction');language=row.get('language')
        if direction is not None and direction not in ('ltr','rtl'):
            raise ValueError(f'label[{i}] direction must be ltr or rtl')
        if language is not None and (not isinstance(language,str) or len(language)>35 or
                not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*',language)):
            raise ValueError(f'label[{i}] language must be a bounded BCP-47 string')
        if (direction is None)!=(language is None):raise ValueError('direction and language must be supplied together')
        raw_labels.append((identity,source,label_text,anchor,tuple(preferred),fixed,leader,gap,
                           candidates,primary,fallbacks,size,direction,language))
    raw_routes=[]
    for i,row in enumerate(route_rows):
        _keys(row,{'id','source_id','target_id','source_ports','target_ports','clearance','tolerance',
                   'width','bend_penalty','max_nodes','max_visibility_edges','max_search_states'},
              {'id','source_id','target_id','source_ports','target_ports'},f'route[{i}]')
        identity=_identity(row['id'],f'route[{i}] id');source=_identity(row['source_id'],f'route[{i}] source_id')
        target=_identity(row['target_id'],f'route[{i}] target_id')
        if identity in identities:raise ValueError('local IDs must be unique across all label_scene items')
        identities.add(identity)
        port_sets=[]
        for field in ('source_ports','target_ports'):
            ports=[]
            for j,raw_port in enumerate(_list(row[field],f'route[{i}] {field}',1,16)):
                _keys(raw_port,{'point','arrow_tip','obstacle_id'},{'point'},f'route[{i}] {field}[{j}]')
                point=tuple(_number(context,v,f'route[{i}] port') for v in _list(raw_port['point'],'port point',2,2))
                tip=None if 'arrow_tip' not in raw_port else tuple(_number(context,v,'arrow tip')
                    for v in _list(raw_port['arrow_tip'],'arrow_tip',2,2))
                exemption=None if 'obstacle_id' not in raw_port else _identity(raw_port['obstacle_id'],'arrow obstacle_id')
                if (tip is None)!=(exemption is None):raise ValueError('arrow_tip and obstacle_id must be supplied together')
                if exemption is not None and exemption not in {item[0] for item in raw_obstacles}:
                    raise ValueError('arrow obstacle reference is unresolved')
                ports.append(RoutePort(point,tip,None if exemption is None else 'obstacle:'+exemption))
            port_sets.append(tuple(ports))
        clearance=_number(context,row.get('clearance',0),f'route[{i}] clearance')
        tolerance=_number(context,row.get('tolerance',.15),f'route[{i}] tolerance')
        width_value=_number(context,row.get('width',1.2),f'route[{i}] width')
        bend=_number(context,row.get('bend_penalty',4),f'route[{i}] bend_penalty')
        if (clearance<0 or tolerance<=0 or width_value<=0 or bend<0 or
                width_value*context.scale>100 or clearance*context.scale>5040 or
                tolerance*context.scale>5040):
            raise ValueError('route distance/width values are outside limits')
        max_nodes=_bounded_int(row.get('max_nodes',300),f'route[{i}] max_nodes',2,min(2000,budgets['max_route_nodes']))
        max_edges=_bounded_int(row.get('max_visibility_edges',30000),f'route[{i}] max_visibility_edges',1,budgets['max_visibility_edges'])
        max_states=_bounded_int(row.get('max_search_states',50000),f'route[{i}] max_search_states',1,budgets['max_search_states'])
        raw_routes.append((identity,source,target,port_sets[0],port_sets[1],clearance,tolerance,
                           width_value,bend,max_nodes,max_edges,max_states))
    known_sources={item[1] for item in (*raw_obstacles,*raw_forbidden)}|{item[1] for item in raw_labels}
    for row in raw_routes:
        if row[1] not in known_sources or row[2] not in known_sources:
            raise ValueError('route source_id/target_id does not resolve to an obstacle, forbidden zone, or label source')
    if ring_vertices>budgets['max_total_ring_vertices']:raise ValueError('total ring vertex budget exceeded')
    if character_count>budgets['max_characters']:raise ValueError('total label character budget exceeded')
    if budgets['max_candidates']>50000:raise ValueError('candidate budget exceeds hard ceiling')
    if budgets['max_shapes']>min(context.max_shapes,2000):raise ValueError('shape budget exceeds compiler ceiling')
    if budgets['max_path_commands']>min(context.max_path_commands,20000):
        raise ValueError('path budget exceeds compiler ceiling')

    # Integrity is checked after structural validation, before layout.
    selected={face.alias:face for row in raw_labels for face in (row[9],*row[10])}
    for record in selected.values():
        if _face_digest(record.face)!=record.digest:raise ValueError('registered font file hash changed before prepare')
    obstacles=[]
    for identity,source,parts,_,_ in raw_obstacles:
        region=PolygonRegion.from_polygons(parts,max_vertices=budgets['max_ring_vertices'])
        obstacles.append(NamedObstacle('obstacle:'+identity,region))
    forbidden=[]
    for identity,source,parts,_,_ in raw_forbidden:
        region=PolygonRegion.from_polygons(parts,max_vertices=budgets['max_ring_vertices'])
        forbidden.append(ForbiddenZone('forbidden:'+identity,region,source))
    labels=[];measurements={}
    for row in raw_labels:
        identity,source,text,anchor,preferred,fixed,leader,gap,candidates,primary,fallbacks,size,direction,language=row
        faces=(primary,*fallbacks)
        # Measure the same base glyphs/digit runs that will be written as
        # native PowerPoint sub/superscripts. Requiring Unicode U+207A/U+2082
        # in the font would reject a valid editable '+'/'2' with baseline.
        # Plain digits/identifiers stay unchanged; no chemistry is inferred.
        runs=tuple(TextRun(chars,.8 if level else 1,-(level or 0)/100000,
                           direction=direction,language=language)
                   for chars,level in scientific_segments(text))
        metrics=measure_text(runs,primary.face,fallback_faces=tuple(face.face for face in fallbacks),size=size)
        if not .5<=size*context.scale<=400:
            raise ValueError('transformed label font size must be in [.5,400] pt')
        evidence=[]
        for path,digest,family,style,requested,is_fallback in metrics.font_files:
            matched=next(record for record in faces if record.face.path==path)
            if digest!=matched.digest:raise ValueError('registered font file hash changed during measurement')
            evidence.append(FontEvidence(matched.alias,path,matched.face.index,family,style,
                                         primary.alias,matched.alias!=primary.alias or matched.face.fallback,
                                         matched.face.requested_family,matched.face.fallback,digest))
        measurements[identity]=(metrics,tuple(evidence))
        labels.append(LabelSpec(identity,source,metrics,anchor,preferred,fixed,leader,gap,candidates))
    raw_forbidden_zones=tuple(forbidden)
    if layout_budget_hook is not None:
        # Expose only validated search-count data before the legacy layout can
        # invoke its fixed-cap leader router. Default label_scene is unchanged.
        layout_budget_hook(tuple((label.label_id,0 if label.leader_anchor is None else
            1 if label.fixed_top_left is not None else label.max_candidates) for label in labels))
    layout=layout_labels(tuple(labels),obstacles=tuple(obstacles),forbidden=raw_forbidden_zones,
        canvas=(width,height),max_candidates=budgets['max_candidates'],max_shapes=budgets['max_shapes'],
        preserve_manual=True)
    if layout.stopped_by_budget:raise ValueError('label candidate budget exhausted')
    if layout.candidates_examined>budgets['max_candidates']:raise ValueError('label candidate cost exceeds budget')
    if layout.unplaced:raise ValueError('required label placement failed: '+','.join(row[0] for row in layout.unplaced))
    if layout.crossing_pairs:raise ValueError('label leaders cross: '+str(layout.crossing_pairs))
    if any(placement.violations for placement in layout.placements):
        raise ValueError('label placement reports violations')
    leader_paths=[];route_nodes=route_edges=route_state_budget_reserved=0;used_routes=[]
    route_obstacles=list(obstacles)
    route_obstacles.extend(NamedObstacle(zone.zone_id,zone.region) for zone in forbidden)
    for placement in layout.placements:
        x0,y0,x1,y1=placement.frame
        from planar_geometry import PolygonRegion as _PolygonRegion
        route_obstacles.append(NamedObstacle('label:'+placement.label_id,
            _PolygonRegion(((x0,y0),(x1,y0),(x1,y1),(x0,y1)))))
        if len(placement.leader_points)>=2:
            points=tuple(placement.leader_points)
            page_points=tuple(_transform_point(context,p) for p in points)
            path=PreparedPath(placement.label_id,placement.source_id,'leader',
                              page_points,
                              leader_width*context.scale,False,(('score',placement.score*context.scale),('net_clearance',None),
                              ('points',page_points)))
            leader_paths.append(path);used_routes.append(('leader:'+path.local_id,points))
    explicit_paths=[]
    for row in (() if preparation_hook is not None else raw_routes):
        identity,source,target,source_ports,target_ports,clearance,tolerance,width_value,bend,max_nodes,max_edges,max_states=row
        remaining=budgets['max_visibility_edges']-route_edges
        states_left=budgets['max_search_states']-route_state_budget_reserved
        if remaining<1 or states_left<1:raise ValueError('total route search budget exhausted')
        pairs=len(source_ports)*len(target_ports)
        node_budget_left=budgets['max_route_nodes']-route_nodes
        if node_budget_left<2*pairs:raise ValueError('total route node budget cannot fit declared port pairs')
        node_limit=min(max_nodes,node_budget_left//pairs)
        route_state_budget_reserved+=min(max_states,states_left)
        centerline_clearance=clearance+width_value/2
        result,nodes,edges,_,stopped=route_connector(source_ports,target_ports,obstacles=tuple(route_obstacles),
            clearance=centerline_clearance,corner_tolerance=tolerance,max_nodes=node_limit,
            max_visibility_edges=min(max_edges,remaining),bend_penalty=bend,existing_routes=tuple(used_routes),
            reject_crossings=True,max_search_states=min(max_states,states_left))
        route_nodes+=nodes;route_edges+=edges
        if route_nodes>budgets['max_route_nodes']:raise ValueError('total route node budget exhausted')
        if route_edges>budgets['max_visibility_edges']:raise ValueError('total visibility edge budget exhausted')
        if stopped:raise ValueError(f'route search budget exhausted: {identity}')
        if result.status!='placed':raise ValueError(f'explicit route failed {identity}: {result.reason}')
        main=tuple(result.points)
        points=(*main,result.terminal_segment[1]) if result.terminal_segment else main
        total_length=result.length+(hypot(result.terminal_segment[1][0]-result.terminal_segment[0][0],
                                           result.terminal_segment[1][1]-result.terminal_segment[0][1]) if result.terminal_segment else 0)
        path=PreparedPath(identity,source,'route',tuple(_transform_point(context,p) for p in points),
            width_value*context.scale,result.terminal_segment is not None,
            (('target_id',target),('length',total_length*context.scale),('cost',result.cost*context.scale),
             ('requested_clearance',clearance*context.scale),('centerline_clearance',centerline_clearance*context.scale),
             ('bends',result.bends),('net_clearance',None if result.net_clearance is None else result.net_clearance*context.scale),
             ('visibility_nodes',nodes),('visibility_edges',edges),('round_error_bound',result.round_error_bound*context.scale),
             ('source_port_index',result.source_port_index),('target_port_index',result.target_port_index),
             ('terminal_exempt_obstacle',result.terminal_exempt_obstacle),('crossings',result.crossings)))
        explicit_paths.append(path);used_routes.append((identity,points))
    texts=[]
    for placement in layout.placements:
        metrics,evidence=measurements[placement.label_id]
        x0,y0,x1,y1=placement.frame
        frame=(*context.point(x0,y0),*context.point(x1,y1))
        pad=metrics.padding;measured=metrics.text_bounds
        text_x=x0+pad[0]-measured[0];text_y=y0+pad[1]-measured[1]
        text_w=metrics.box_size[0]-pad[0]-pad[2]
        text_h=metrics.box_size[1]-pad[1]-pad[3]
        if min(text_w,text_h)<=0:raise ValueError('measured text frame collapses after padding')
        text_frame=(*context.point(text_x,text_y),*context.point(text_x+text_w,text_y+text_h))
        diagnostics=(('direction',placement.direction),('score',placement.score*context.scale),
                     ('pinned',placement.pinned),('violations',placement.violations),
                     ('leader_points',tuple(_transform_point(context,p) for p in placement.leader_points)),
                     ('layout_frame',frame))
        texts.append(PreparedText(placement.label_id,placement.source_id,
                                  next(row[2] for row in raw_labels if row[0]==placement.label_id),
                                  frame,text_frame,metrics,evidence,
                                  next(row[12] for row in raw_labels if row[0]==placement.label_id),diagnostics))
    paths=tuple((*leader_paths,*explicit_paths))
    quantized_paths=[];quantization=[]
    for path in paths:
        _,displacement=_native_polyline(path.points)
        from dataclasses import replace
        path=replace(path,metadata=(*path.metadata,('native_max_quantization_displacement',displacement)))
        quantized_paths.append(path);quantization.append((path.local_id,displacement))
    paths=tuple(quantized_paths)
    max_scene_prefix='x'*200
    for text in texts:
        _metadata_size({'id':max_scene_prefix+':label:'+text.local_id,'scene_type':'label_scene_label',
            'local_id':text.local_id,'source_id':text.source_id,
            'font_evidence':[{'alias':item.alias,'path':item.path,'index':item.index,'family':item.family,
                'style':item.style,'requested_family':item.requested_family,'fallback':item.fallback,
                'registered_requested_family':item.registered_requested_family,
                'registered_fallback':item.registered_fallback,'sha256':item.sha256} for item in text.fonts],
            'measurement':'local FreeType/RAQM; not PowerPoint glyph-bound calibration',
            'diagnostics':dict(text.diagnostics)})
    for path in paths:
        _metadata_size({'id':max_scene_prefix+':'+path.role+':'+path.local_id,
            'scene_type':'label_scene_'+path.role,'local_id':path.local_id,
            'source_id':path.source_id,'diagnostics':dict(path.metadata)})
    if layout.candidates_examined>budgets['max_candidates']:raise ValueError('candidate budget exceeded')
    path_commands=sum(_path_cost(path) for path in paths)
    shape_count=1+len(texts)+len(paths)
    if shape_count>budgets['max_shapes'] or shape_count>context.max_shapes:raise ValueError('native shape budget exceeded')
    if path_commands>budgets['max_path_commands'] or path_commands>context.max_path_commands:
        raise ValueError('native path command budget exceeded')
    # Include visible stroke/arrowhead extents in the declared page bounds.
    boxes=[text.frame for text in texts]+[box for path in paths if (box:=_path_bounds(path)) is not None]
    bounds=(min(box[0] for box in boxes),min(box[1] for box in boxes),
            max(box[2] for box in boxes),max(box[3] for box in boxes))
    diag_layout=(('placements',tuple((p.label_id,p.source_id,p.score,p.direction,p.pinned,p.violations)
                                     for p in layout.placements)),
                 ('unplaced',layout.unplaced),('leader_crossings',layout.crossing_pairs),
                 ('candidates_examined',layout.candidates_examined),('candidate_budget',budgets['max_candidates']))
    unique_files={(item.path,item.index,item.sha256) for text in texts for item in text.fonts}
    costs={
        'input_obstacles':len(raw_obstacles),'input_forbidden':len(raw_forbidden),
        'input_ring_vertices':ring_vertices,'input_holes':sum(item[4] for item in (*raw_obstacles,*raw_forbidden)),
        'input_polygon_parts':sum(len(item[2]) for item in (*raw_obstacles,*raw_forbidden)),
        'labels':len(texts),'text_characters':character_count,
        'measured_runs':sum(len(text.metrics.runs) for text in texts),
        'font_files':len(unique_files),'candidates_examined':layout.candidates_examined,
        'route_requests':len(raw_routes),'route_nodes_examined':route_nodes,
        'visibility_edges_examined':route_edges,'search_state_budget_reserved':route_state_budget_reserved,
        'output_leaders':len(leader_paths),'output_routes':len(explicit_paths),
        'native_shapes_including_group':shape_count,'path_commands':path_commands}
    all_routes=tuple(leader_paths)+tuple(explicit_paths)
    route_sources=tuple((path.local_id,path.source_id,path.role) for path in all_routes)
    item_sources=tuple((identity,source,'obstacle') for identity,source,*_ in raw_obstacles)+\
                 tuple((identity,source,'forbidden') for identity,source,*_ in raw_forbidden)+\
                 tuple((row[0],row[1],'label') for row in raw_labels)+\
                 tuple((row[0],row[1],'route') for row in raw_routes)
    diag=(('layout',diag_layout),('route_sources',route_sources),
          ('item_sources',item_sources),
          ('routes',tuple(path.metadata for path in explicit_paths)),
          ('native_quantization',tuple(quantization)),
          ('costs',_freeze_pairs(costs)),('budgets',_freeze_pairs(budgets)),
          ('fonts',tuple(sorted((font.alias,font.path,font.index,font.family,font.style,font.sha256)
                                for text in texts for font in text.fonts))))
    prepared=prepared_geometry(PreparedLabelScene(tuple(texts),paths,diag,_freeze_pairs(costs),_freeze_pairs(budgets),context.scale),
        bounds,path_commands,shape_count)
    if preparation_hook is not None:
        shared=LabelRoutingPreparation(tuple(raw_routes),tuple(route_obstacles),tuple(leader_paths),
            item_sources,_freeze_pairs(budgets),(width,height))
        return preparation_hook(prepared,shared,context)
    return prepared


def _emit(canvas,name,payload,style,registered_fonts):
    if not isinstance(payload,PreparedLabelScene):raise ValueError('label_scene prepared payload has invalid type')
    for text in payload.texts:
        for evidence in text.fonts:
            current=sha256(Path(evidence.path).read_bytes()).hexdigest()
            if current!=evidence.sha256:raise ValueError('registered font file hash changed before emit')
    from pptx.enum.text import MSO_AUTO_SIZE,MSO_ANCHOR,PP_ALIGN
    from pptx.util import Pt
    from pptx_primitives import el
    from edit_native import set_semantic_metadata
    children=[]
    leaf_prefix=name+'/'
    for text in payload.texts:
        x0,y0,x1,y1=text.text_frame
        shape=canvas.text(leaf_prefix+'label:'+text.local_id,'',x0,y0,x1-x0,y1-y0,
                          size=text.metrics.size*payload.scale,hex_color=style['text_color'])
        frame=shape.text_frame;frame.clear();frame.margin_left=frame.margin_right=0
        frame.margin_top=frame.margin_bottom=0;frame.word_wrap=False
        frame.auto_size=MSO_AUTO_SIZE.NONE;frame.vertical_anchor=MSO_ANCHOR.TOP
        by_line={}
        for run in text.metrics.runs:by_line.setdefault(run.line,[]).append(run)
        for line_index in range(len(text.metrics.line_advances)):
            paragraph=frame.paragraphs[0] if line_index==0 else frame.add_paragraph()
            paragraph.space_before=Pt(0);paragraph.space_after=Pt(0)
            paragraph.line_spacing=Pt(text.metrics.line_height*.8*payload.scale)
            paragraph.alignment=PP_ALIGN.RIGHT if text.direction=='rtl' else PP_ALIGN.LEFT
            for metric in by_line.get(line_index,()):
                run=paragraph.add_run()
                props=apply_measured_run(run,metric,payload.scale)
                run.font.color.rgb=canvas_color(style['text_color'])
                props.append(el('ea',typeface=metric.font.family));props.append(el('cs',typeface=metric.font.family))
        normalize_runs(shape._element)
        font_rows=[{'alias':item.alias,'path':item.path,'index':item.index,'family':item.family,
                    'style':item.style,'requested_family':item.requested_family,
                    'fallback':item.fallback,'registered_requested_family':item.registered_requested_family,
                    'registered_fallback':item.registered_fallback,'sha256':item.sha256} for item in text.fonts]
        set_semantic_metadata(shape,{'id':leaf_prefix+'label:'+text.local_id,'scene_type':'label_scene_label',
            'local_id':text.local_id,'source_id':text.source_id,'font_evidence':font_rows,
            'measurement':'local FreeType/RAQM; not PowerPoint glyph-bound calibration',
            'diagnostics':dict(text.diagnostics)})
        children.append(shape)
    for path in payload.paths:
        commands=[('M',*path.points[0]),*(('L',*point) for point in path.points[1:])]
        shape=canvas.path(leaf_prefix+path.role+':'+path.local_id,commands,None,
                          style['stroke'] or style['text_color'],path.width)
        if path.arrow:
            line=shape._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}ln')
            line.append(el('tailEnd',type='triangle',w='sm',len='sm'))
        set_semantic_metadata(shape,{'id':leaf_prefix+path.role+':'+path.local_id,
            'scene_type':'label_scene_'+path.role,'local_id':path.local_id,
            'source_id':path.source_id,'diagnostics':dict(path.metadata)})
        children.append(shape)
    group=canvas.group(name,children)
    actual_shapes=1+len(group._element.xpath('.//p:sp | .//p:grpSp | .//p:cxnSp | .//p:pic'))
    actual_commands=sum(len(shape._element.xpath('.//a:moveTo | .//a:lnTo | .//a:cubicBezTo | .//a:quadBezTo | .//a:close'))
                        for shape in group.shapes if shape._element.xpath('.//a:custGeom'))
    if actual_shapes!=dict(payload.costs)['native_shapes_including_group']:
        raise ValueError('label_scene emitted shape count differs from declaration')
    if actual_commands!=sum(_path_cost(path) for path in payload.paths):
        raise ValueError('label_scene emitted path command count differs from declaration')
    return group


def canvas_color(value):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(value.lstrip('#'))


def make_label_scene_preparer(prepared_geometry,*,font_faces):
    """Validate/pin fonts once; return the existing parser with an optional hook.

    ``font_faces`` maps safe JSON aliases to already-resolved FontFace values.
    Alias paths never appear in JSON. Face-file SHA-256 is pinned at registration,
    rechecked during prepare, and rechecked immediately before native emission.
    """
    if not callable(prepared_geometry):raise ValueError('prepared_geometry constructor must be callable')
    if not isinstance(font_faces,dict) or not 1<=len(font_faces)<=32:
        raise ValueError('font_faces must map 1..32 aliases to FontFace values')
    registered={}
    for alias,face in font_faces.items():
        if not isinstance(alias,str) or not _ID.fullmatch(alias) or not isinstance(face,FontFace):
            raise ValueError('font font_faces entries require stable aliases and FontFace values')
        resolved=font_face(face.path,index=face.index,requested_family=face.requested_family,
                           fallback=face.fallback)
        if resolved.family!=face.family or resolved.style!=face.style:
            raise ValueError('FontFace family/style does not match the registered font file face')
        digest=_face_digest(face)
        registered[alias]=PreparedFont(face,alias,digest)
    def prepare(geometry,context,*,preparation_hook=None,layout_budget_hook=None):
        if preparation_hook is not None and not callable(preparation_hook):
            raise ValueError('preparation_hook must be callable')
        if layout_budget_hook is not None and not callable(layout_budget_hook):
            raise ValueError('layout_budget_hook must be callable')
        return _resolve_geometry(geometry,context,registered,prepared_geometry,preparation_hook=preparation_hook,
            layout_budget_hook=layout_budget_hook)
    return prepare


def register_label_scene(registry,prepared_geometry,*,font_faces):
    """Register ``label_scene`` only; the optional composition hook stays off."""
    prepare=make_label_scene_preparer(prepared_geometry,font_faces=font_faces)
    return registry.register('label_scene',prepare,
        lambda canvas,name,payload,style:_emit(canvas,name,payload,style,{}))
