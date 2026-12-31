# SPDX-License-Identifier: MIT
"""Explicit Scene IR composition: one label/obstacle source, bounded C1 routes."""
from dataclasses import dataclass, fields, is_dataclass,replace
from hashlib import sha256
import json
from math import hypot

from curve_arrows import emit_curve_arrow
from curve_route_planner import ArrowOptions, RouteStrategy, RouteComposition, compose_routes
from planar_geometry import PolygonRegion
from scene_label import (make_label_scene_preparer, _emit as emit_labels,
    _keys, _list, _identity, _number, _bounded_int, _native_polyline)

_BASE_KEYS={'canvas','obstacles','forbidden','labels','routes','budgets','leader_width'}
_CURVE_KEYS={'directed','source_direction','target_direction','head_length','head_width','smoothing','lead_length',
             'curve_tolerance','endpoint_angle_tolerance','ink','strategies','max_attempts',
             'max_curve_evaluations','max_curve_samples','max_curve_segments','max_curve_commands','max_quality_evaluations'}
_LIMITS={'max_arrows':32,'max_attempts':128,'max_curve_evaluations':2000000,
         'max_curve_samples':32768,'max_curve_segments':8192,'max_curve_commands':32768,
         'max_quality_evaluations':2000000}
_LEADER_LIMITS={'max_leader_route_calls':128,'max_leader_route_nodes':23040,
                'max_leader_visibility_edges':1536000,'max_leader_search_states':6400000}


@dataclass(frozen=True)
class PreparedCurveScene:
    source_json: str
    parameters_json: str
    translation: tuple
    scale: float
    style_json: str
    max_shapes: int
    max_commands: int
    labels: object
    routing: object
    drawn_obstacles: tuple
    bounds: tuple
    shape_count: int
    path_commands: int

    @property
    def unplaced(self):
        return tuple(edge.edge_id for edge in self.routing.edges if edge.status!='placed')


def _same(actual,expected):
    if type(actual) is not type(expected):return False
    if type(expected) is PolygonRegion:
        return _same(actual.polygons,expected.polygons) and _same(actual.max_vertices,expected.max_vertices)
    if is_dataclass(expected):return all(_same(getattr(actual,f.name),getattr(expected,f.name)) for f in fields(expected))
    if type(expected) is tuple:return len(actual)==len(expected) and all(_same(a,b) for a,b in zip(actual,expected))
    return actual==expected


def _json(value):
    encoded=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
    if len(encoded.encode())>2000000:raise ValueError('curve scene input exceeds 2 MB')
    return encoded


def _region_commands(region):
    commands=[]
    for outer,holes in region.polygons:
        for ring in (outer,*holes):commands.extend((('M',*ring[0]),*(('L',*p) for p in ring[1:]),('Z',)))
    return tuple(commands)


def _directions(context,value,label):
    values=tuple(_number(context,x,label) for x in _list(value,label,2,2))
    if hypot(*values)<=1e-12:raise ValueError(label+' must be nonzero')
    return values


def external_curve_geometry(*, canvas, obstacle_regions, labels, routes, forbidden=()):
    """Small Python composition entry: reuse caller-owned ink contours once.

    ``obstacle_regions`` rows are (local_id, source_id, PolygonRegion) in the
    same local coordinate system as ports/labels/canvas. They must describe the
    complete external ink footprint, including any caller-rendered stroke.
    The result is ordinary finite Scene IR JSON; it draws no duplicate bodies.
    Existing label parsing, font validation, limits and transforms still run at
    prepare. Parameter text belongs in ``labels`` so its actual measured frame
    participates in both routing and fitting.
    """
    if type(obstacle_regions) not in (tuple,list) or len(obstacle_regions)>128:
        raise ValueError('external obstacle regions must be a bounded sequence')
    obstacles=[]
    for row in obstacle_regions:
        if type(row) not in (tuple,list) or len(row)!=3 or type(row[2]) is not PolygonRegion:
            raise ValueError('external obstacle row requires (id, source_id, PolygonRegion)')
        identity,source,region=row
        obstacles.append({'id':identity,'source_id':source,'parts':[
            {'outer':[list(p) for p in outer],'holes':[[list(p) for p in hole] for hole in holes]}
            for outer,holes in region.polygons]})
    result={'canvas':canvas,'obstacles':obstacles,'labels':labels,'routes':routes,
            'forbidden':list(forbidden),'draw_obstacles':False}
    return json.loads(_json(result))


def _validate_label_leader_ink(payload):
    """Final all-label check after the existing sequential label layout.

    Legacy pinned-label placement did not check an earlier leader against later
    pinned labels. This composition refuses that geometry explicitly, leaving
    the old adapter's behavior unchanged. Only a leader's own boundary endpoint
    may touch its conservative frame; actual inner text is always protected.
    """
    from shapely.geometry import LineString,Point,box
    labels={}
    for text in payload.texts:
        x0,y0,x1,y1=text.text_frame
        x,y=round(x0*10160)/10160,round(y0*10160)/10160
        w,h=round((x1-x0)*10160)/10160,round((y1-y0)*10160)/10160
        labels[text.local_id]=(box(*text.frame),box(x,y,x+w,y+h))
    inks=[]
    for path in payload.paths:
        if path.role!='leader':continue
        points,error=_native_polyline(path.points)
        width=round(path.width*10160)/10160
        if width<=0:raise ValueError('native label leader width collapses')
        line=LineString(points);ink=line.buffer(width/2,cap_style='round',join_style='round',quad_segs=64)
        for identity,(frame,text) in labels.items():
            if ink.intersects(text):raise ValueError('label leader ink intersects actual text frame: '+path.local_id+' -> '+identity)
            if identity!=path.local_id:
                if ink.intersects(frame):raise ValueError('label leader ink intersects another label protection frame: '+path.local_id+' -> '+identity)
            else:
                # Centerline may touch its own outer protection frame only at
                # the final endpoint. Include the native endpoint displacement.
                endpoint=Point(points[-1]);intersection=line.intersection(frame)
                if not intersection.is_empty and not endpoint.buffer(error+.0001).covers(intersection):
                    raise ValueError('label leader enters its own protection frame before the terminal touch')
                if endpoint.distance(frame.boundary)>error+.0001:
                    raise ValueError('label leader terminal does not meet its own frame boundary')
        for identity,other in inks:
            if ink.intersects(other):raise ValueError('label leader ink overlaps another leader: '+path.local_id+' -> '+identity)
        inks.append((path.local_id,ink))


def _parse(geometry,context):
    _keys(geometry,_BASE_KEYS|{'curve_budgets','leader_budgets','failure_policy','draw_obstacles','selection_policy'},
          {'canvas','obstacles','labels','routes'},'curve_arrow_scene geometry')
    _keys(geometry.get('curve_budgets',{}),set(_LIMITS),set(),'curve_budgets')
    budgets={key:_bounded_int(geometry.get('curve_budgets',{}).get(key,cap),key,1,cap) for key,cap in _LIMITS.items()}
    _keys(geometry.get('leader_budgets',{}),set(_LEADER_LIMITS),set(),'leader_budgets')
    leader_budgets={key:_bounded_int(geometry.get('leader_budgets',{}).get(key,cap),key,0,cap) for key,cap in _LEADER_LIMITS.items()}
    if geometry.get('failure_policy','reject') not in ('reject','report'):raise ValueError('failure_policy must be reject or report')
    if type(geometry.get('draw_obstacles',True)) is not bool:raise ValueError('draw_obstacles must be bool')
    if geometry.get('selection_policy','naturalness') not in ('naturalness','first_feasible'):
        raise ValueError('selection_policy must be naturalness or first_feasible')
    rows=_list(geometry['routes'],'curved routes',1,budgets['max_arrows'])
    options=[];stripped=[]
    for row in rows:
        if not isinstance(row,dict):raise ValueError('curved route must be an object')
        required={'source_direction','target_direction','strategies'}
        if required-set(row):raise ValueError('curved route requires endpoint directions and explicit strategies')
        for port in _list(row.get('source_ports'),'source_ports',1,16):
            if isinstance(port,dict) and {'arrow_tip','obstacle_id'}&set(port):
                raise ValueError('source port arrow_tip/obstacle_id declarations are unsupported, including null')
        identity=_identity(row.get('id'),'curve edge id')
        source_direction=_directions(context,row['source_direction'],'source_direction')
        target_direction=_directions(context,row['target_direction'],'target_direction')
        distances={}
        for key,default in (('head_length',9),('head_width',7),('smoothing',3),('lead_length',14),('curve_tolerance',.025)):
            value=_number(context,row.get(key,default),key)
            if not 0<value<=5040 or value*context.scale>5040:raise ValueError(key+' outside curve distance domain')
            distances[key]=value
        angle=_number(context,row.get('endpoint_angle_tolerance',8),'endpoint angle tolerance')
        if not 0<=angle<=30:raise ValueError('endpoint angle tolerance outside [0,30]')
        directed=row.get('directed',True)
        if type(directed) is not bool:raise ValueError('directed must be a boolean')
        ink=row.get('ink','365B70')
        if not isinstance(ink,str) or len(ink)!=6 or any(c not in '0123456789abcdefABCDEF' for c in ink):
            raise ValueError('curve ink must be six-digit RGB')
        strategies=[]
        for strategy in _list(row['strategies'],'route strategies',1,4):
            _keys(strategy,{'routing_margin','source_port_index','target_port_index'},{'routing_margin'},'route strategy')
            margin=_number(context,strategy['routing_margin'],'routing_margin')
            if not 0<=margin<=5040 or margin*context.scale>5040:raise ValueError('routing_margin outside [0,5040]')
            source_index=_bounded_int(strategy.get('source_port_index',0),'source port index',0,15)
            target_index=_bounded_int(strategy.get('target_port_index',0),'target port index',0,15)
            if (not isinstance(row.get('source_ports'),list) or source_index>=len(row['source_ports']) or
                not isinstance(row.get('target_ports'),list) or target_index>=len(row['target_ports'])):
                raise ValueError('strategy port index is unresolved')
            strategies.append(RouteStrategy(margin,source_index,target_index))
        attempts=_bounded_int(row.get('max_attempts',len(strategies)),'max_attempts',1,len(strategies))
        evals=_bounded_int(row.get('max_curve_evaluations',20000),'max_curve_evaluations',32,200000)
        samples=_bounded_int(row.get('max_curve_samples',256),'max_curve_samples',2,256)
        segments=_bounded_int(row.get('max_curve_segments',64),'max_curve_segments',1,512)
        commands=_bounded_int(row.get('max_curve_commands',512),'max_curve_commands',7,10000)
        quality_evaluations=_bounded_int(row.get('max_quality_evaluations',20000),'max_quality_evaluations',256,200000)
        options.append(ArrowOptions(identity,source_direction,target_direction,distances['head_length'],distances['head_width'],
            distances['smoothing'],distances['lead_length'],distances['curve_tolerance'],angle,ink.upper(),tuple(strategies),
            attempts,evals,samples,segments,commands,quality_evaluations,directed))
        stripped.append({k:v for k,v in row.items() if k not in _CURVE_KEYS})
    base={k:v for k,v in geometry.items() if k in _BASE_KEYS};base['routes']=stripped
    return base,tuple(options),budgets,leader_budgets


def register_curve_arrow_scene(registry,prepared_geometry,*,font_faces):
    """Opt in to ``curve_arrow_scene``; default registry and label_scene stay unchanged."""
    label_preparer=make_label_scene_preparer(prepared_geometry,font_faces=font_faces)

    def prepare(geometry,context):
        source_json=_json(geometry)
        geometry=json.loads(source_json)
        base,options,curve_budgets,leader_budgets=_parse(geometry,context)
        leader_reservations=()
        def reserve_leader_work(candidates):
            nonlocal leader_reservations
            calls=sum(count for _,count in candidates)
            reserved={'max_leader_route_calls':calls,'max_leader_route_nodes':180*calls,
                      'max_leader_visibility_edges':12000*calls,'max_leader_search_states':50000*calls}
            if any(value>leader_budgets[key] for key,value in reserved.items()):
                raise ValueError('independent leader search reservation exceeds leader_budgets before layout')
            leader_reservations=tuple(sorted(reserved.items()))+(('label_candidate_route_calls',candidates),)
        def finish(label_geometry,shared,context):
            _validate_label_leader_ink(label_geometry.payload)
            routing=compose_routes(shared,options,context,curve_budgets,draw_obstacles=geometry.get('draw_obstacles',True),
                selection_policy=geometry.get('selection_policy','naturalness'))
            arrow=dict(routing.reservations);leader=dict(leader_reservations)
            combined=(('route_nodes',arrow['route_nodes']+leader['max_leader_route_nodes']),
                ('visibility_edges',arrow['visibility_edges']+leader['max_leader_visibility_edges']),
                ('search_states',arrow['search_states']+leader['max_leader_search_states']),
                ('curve_evaluations',arrow['curve_evaluations']),('quality_evaluations',arrow['quality_evaluations']))
            routing=replace(routing,leader_reservations=leader_reservations,combined_reservations=combined)
            unplaced=tuple(edge.edge_id for edge in routing.edges if edge.status!='placed')
            if unplaced and geometry.get('failure_policy','reject')=='reject':
                reasons='; '.join(edge.edge_id+': '+', '.join(a.reason or a.status for a in edge.attempts)
                                  for edge in routing.edges if edge.status!='placed')
                raise ValueError('required curved routes unplaced: '+reasons)
            drawn=tuple(item for item in routing.obstacles if item.source_id.startswith('obstacle:')) if geometry.get('draw_obstacles',True) else ()
            # One outer group, one existing label group, one path per declared
            # visible obstacle, one shaft per link and one head per directed link.
            placed=tuple(edge.arrow for edge in routing.edges if edge.arrow is not None)
            shapes=1+label_geometry.shape_count+len(drawn)+sum(dict(p.costs)['native_shapes'] for p in placed)
            commands=label_geometry.path_commands+sum(len(_region_commands(item.region)) for item in drawn)+sum(dict(p.costs)['path_commands'] for p in placed)
            budgets=dict(shared.budgets)
            if shapes>min(budgets['max_shapes'],context.max_shapes):raise ValueError('aggregate curve scene native shape budget exceeded')
            if commands>min(budgets['max_path_commands'],context.max_path_commands):raise ValueError('aggregate curve scene path budget exceeded')
            # A canvas-based conservative frame is independent of route tie
            # choices and native-grid phase, so root anchor re-preparation is
            # translation covariant. Include the bounded control/head reach.
            reach=max(max(o.smoothing,o.head_length+o.head_width/2,o.lead_length)+row[7]/2
                      for row,o in zip(shared.routes,options))*context.scale
            left,top=context.point(0,0);right,bottom=context.point(*shared.canvas)
            boxes=[(left-reach,top-reach,right+reach,bottom+reach),label_geometry.bounds]
            for item in drawn:
                points=tuple(p for outer,holes in item.region.polygons for ring in (outer,*holes) for p in ring)
                pad=context.style['line_width']/2 if context.style['stroke'] else 0
                boxes.append((min(p[0] for p in points)-pad,min(p[1] for p in points)-pad,max(p[0] for p in points)+pad,max(p[1] for p in points)+pad))
            for arrow in placed:
                points=tuple(p for segment in arrow.shaft for p in (segment.p0,segment.p1,segment.p2,segment.p3))+arrow.head_polygon
                pad=arrow.width/2
                boxes.append((min(p[0] for p in points)-pad,min(p[1] for p in points)-pad,max(p[0] for p in points)+pad,max(p[1] for p in points)+pad))
            bounds=(min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))
            payload=PreparedCurveScene(source_json,_json(context.parameters.definitions),tuple(context.translation),context.scale,
                _json(dict(context.style)),context.max_shapes,context.max_path_commands,label_geometry.payload,routing,drawn,bounds,shapes,commands)
            return prepared_geometry(payload,bounds,commands,shapes)
        return label_preparer(base,context,preparation_hook=finish,layout_budget_hook=reserve_leader_work)

    def emit(canvas,name,payload,style):
        from scene_compiler import Parameters,PreparationContext
        from pptx_primitives import Canvas
        from edit_native import set_semantic_metadata
        if type(payload) is not PreparedCurveScene or not isinstance(canvas,Canvas):raise ValueError('invalid prepared curve scene/canvas')
        if type(payload.routing) is not RouteComposition or type(payload.routing.edges) is not tuple or len(payload.routing.edges)>32:
            raise ValueError('invalid bounded edge payload')
        for value in (payload.source_json,payload.parameters_json,payload.style_json):
            if type(value) is not str or len(value.encode())>2000000:raise ValueError('invalid bounded scene source/context')
        context=PreparationContext(Parameters(json.loads(payload.parameters_json)),payload.translation,payload.scale,
            json.loads(payload.style_json),payload.max_shapes,payload.max_commands)
        expected=prepare(json.loads(payload.source_json),context).payload
        if not _same(payload,expected):raise ValueError('curve scene differs from complete deterministic preparation replay')
        if _json(dict(style))!=payload.style_json:raise ValueError('curve scene emission style differs from preparation')
        if any(shape.name==name for shape in canvas.slide.shapes):raise ValueError('curve scene root name already exists')
        tree=canvas.slide.shapes._spTree;before=tuple(tree)
        try:
            children=[]
            sources={('obstacle:'+identity):source for identity,source,role in payload.routing.obstacle_sources if role=='obstacle'}
            for item in payload.drawn_obstacles:
                shape=canvas.path(name+'/'+item.source_id,_region_commands(item.region),style['fill'],style['stroke'],style['line_width'])
                set_semantic_metadata(shape,{'id':name+'/'+item.source_id,'scene_type':'curve_scene_obstacle',
                    'source_id':sources[item.source_id],'local_id':item.source_id,'role':'obstacle'})
                children.append(shape)
            label_group=emit_labels(canvas,name+'/labels',payload.labels,style,{})
            set_semantic_metadata(label_group,{'id':name+'/labels','scene_type':'curve_scene_labels','role':'labels',
                'unplaced':payload.unplaced,'selected_strategies':{e.edge_id:e.selected_strategy for e in payload.routing.edges},
                'selection_policy':json.loads(payload.source_json).get('selection_policy','naturalness'),
                'selected_scores':{e.edge_id:e.selected_quality.score if e.selected_quality else None for e in payload.routing.edges},
                'leader_reservations':{k:v for k,v in payload.routing.leader_reservations if k!='label_candidate_route_calls'},
                'combined_reservations':dict(payload.routing.combined_reservations),
                'reservations':dict(payload.routing.reservations)})
            children.append(label_group)
            for index,edge in enumerate(payload.routing.edges):
                if edge.arrow is None:continue
                pair=emit_curve_arrow(canvas,edge.arrow,name='edge'+str(index))
                for role,shape in zip(('shaft','head'),pair):
                    identity=name+'/edge:'+edge.edge_id+'/'+role;shape.name=identity
                    set_semantic_metadata(shape,{'id':identity,'scene_type':'curve_scene_'+role,'role':role,
                        'edge_id':edge.edge_id,'source_id':edge.source_id,'target_id':edge.target_id,
                        'selected_strategy':edge.selected_strategy})
                    children.append(shape)
            group=canvas.group(name,children)
            set_semantic_metadata(group,{'scene_type':'curve_arrow_scene','role':'curve_scene',
                'unplaced':payload.unplaced,'source_sha256':sha256(payload.source_json.encode()).hexdigest(),
                'reservations':dict(payload.routing.reservations),'shape_count':payload.shape_count,'path_commands':payload.path_commands})
            count=1+len(group._element.xpath('.//p:sp | .//p:grpSp | .//p:cxnSp | .//p:pic'))
            commands=len(group._element.xpath('.//a:moveTo | .//a:lnTo | .//a:cubicBezTo | .//a:quadBezTo | .//a:close'))
            if count!=payload.shape_count or commands!=payload.path_commands:raise ValueError('curve scene emitted costs differ from declarations')
            return group
        except Exception:
            for element in tuple(tree):
                if element not in before:tree.remove(element)
            for index,element in enumerate(before):
                if element.getparent() is not tree or tree.index(element)!=index:tree.insert(index,element)
            raise
    return registry.register('curve_arrow_scene',prepare,emit)
