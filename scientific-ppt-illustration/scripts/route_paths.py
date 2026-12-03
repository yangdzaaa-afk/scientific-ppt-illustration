# SPDX-License-Identifier: MIT
"""Bounded deterministic visibility-graph routes around actual region rings."""
from dataclasses import dataclass
from heapq import heappop,heappush
from math import cos,fsum,hypot,isfinite,pi

import planar_geometry as planar


@dataclass(frozen=True)
class RouteRequest:
    route_id: str
    source_id: str
    target_id: str
    source_ports: tuple
    target_ports: tuple
    shared_start: str|None=None


@dataclass(frozen=True)
class NamedObstacle:
    source_id: str
    region: object


@dataclass(frozen=True)
class RoutePort:
    """Free-space shaft port and optional explicit terminal arrow segment.

    point is the route graph endpoint outside obstacle clearance. arrow_tip may
    lie on/inside its own named obstacle; only that final segment is exempt from
    collision with that obstacle. The main route still stops at point.
    """
    point: tuple
    arrow_tip: tuple|None=None
    obstacle_id: str|None=None


@dataclass(frozen=True)
class RouteResult:
    route_id: str
    source_id: str
    target_id: str
    points: tuple
    length: float
    bends: int
    net_clearance: float|None
    visibility_nodes: int
    source_port_index: int
    target_port_index: int
    round_error_bound: float
    crossings: tuple
    terminal_segment: tuple|None
    terminal_exempt_obstacle: str|None
    status: str
    reason: str|None=None
    cost: float=0


@dataclass(frozen=True)
class RouteBatch:
    routes: tuple
    unplaced: tuple
    nodes_examined: int
    visibility_edges_examined: int
    max_visibility_edges: int
    stopped_by_budget: bool


def _finite(x,name,minimum=0):
    if isinstance(x,bool) or not isinstance(x,(int,float)) or not isfinite(x) or x<minimum:
        raise ValueError(f'{name} must be finite and >= {minimum}')
    return float(x)


def _point(point,name):
    if not isinstance(point,(tuple,list)) or len(point)!=2:raise ValueError(name+' must be a 2D point')
    return tuple(_coordinate(v,name) for v in point)


def _coordinate(x,name):
    if isinstance(x,bool) or not isinstance(x,(int,float)) or not isfinite(x):raise ValueError(name+' must be finite')
    return float(x)


def _region(region):
    try:
        if isinstance(region,planar.PolygonRegion):geometry=region.to_geometry()
        elif hasattr(region,'as_polygon_region'):geometry=region.as_polygon_region().to_geometry()
        else:raise ValueError('route obstacles require PolygonRegion/PathRegion, not bounding boxes')
    except ImportError as error:
        raise ImportError('path routing requires optional Shapely; use the geometry runtime') from error
    if geometry.is_empty or not geometry.is_valid:raise ValueError('route obstacle geometry must be nonempty and valid')
    return geometry


def _named_obstacles(obstacles):
    obstacles=tuple(obstacles)
    if len(obstacles)>500:raise ValueError('route obstacle count exceeds 500')
    result=[]
    for index,value in enumerate(obstacles):
        if isinstance(value,NamedObstacle):source,region=value.source_id,value.region
        elif isinstance(value,(tuple,list)) and len(value)==2:source,region=value
        else:source,region=f'obstacle:{index}',value
        if not isinstance(source,str) or not source:raise ValueError('obstacles require stable source IDs')
        geometry=_region(region)
        if geometry.is_empty or not geometry.is_valid:raise ValueError('route obstacle geometry must be nonempty and valid')
        result.append((source,geometry))
    if len({source for source,_ in result})!=len(result):raise ValueError('route obstacle source IDs must be unique')
    if len({source for source,_ in result})!=len(result):raise ValueError('route obstacle source IDs must be unique')
    return tuple(result)


def _port(value,name):
    if isinstance(value,RoutePort):
        point=_point(value.point,name)
        tip=None if value.arrow_tip is None else _point(value.arrow_tip,'arrow tip')
        if tip is not None and hypot(tip[0]-point[0],tip[1]-point[1])<1e-8:
            raise ValueError('terminal arrow segment must have positive length')
        if tip is not None and not value.obstacle_id:
            raise ValueError('an arrow tip requires the target obstacle ID it is allowed to enter')
        return point,tip,value.obstacle_id
    return _point(value,name),None,None


def _interior_hit(line,polygon):
    # Touching inflated obstacle boundaries is allowed; entering polygon interior is not.
    return line.relate(polygon)[0]!='F'


def _simplify(points):
    result=[]
    for p in points:
        if result and hypot(p[0]-result[-1][0],p[1]-result[-1][1])<1e-10:continue
        while len(result)>=2:
            a,b=result[-2:]
            cross=(b[0]-a[0])*(p[1]-b[1])-(b[1]-a[1])*(p[0]-b[0])
            dot=(b[0]-a[0])*(p[0]-b[0])+(b[1]-a[1])*(p[1]-b[1])
            if abs(cross)<=1e-9*max(1,hypot(b[0]-a[0],b[1]-a[1])) and dot>=0:result.pop()
            else:break
        result.append(p)
    return tuple(result)


def route_connector(source_ports,target_ports, *, obstacles, clearance=3,
                    corner_tolerance=.15,max_nodes=300,max_visibility_edges=30000,
            bend_penalty=4, existing_routes=(), reject_crossings=True,max_search_states=50000):
    """Try each declared exterior port pair, shortest feasible route wins.

    Ports must already lie outside every clearance-expanded obstacle; this lets
    a caller select a real object edge/connector point. Polygon holes remain
    free space and become visibility boundaries. Obstacles are buffered by the
    requested clearance using finite circular polygons; their sagitta error is
    returned, not hidden. Paths are straight native segments; no smoothing is
    performed, so post-smoothing collision cannot occur. Boundary tangencies
    are allowed. Failure and node/edge budget exhaustion are explicit.
    """
    clearance=_finite(clearance,'clearance',0);corner_tolerance=_finite(corner_tolerance,'corner_tolerance',1e-9)
    bend_penalty=_finite(bend_penalty,'bend_penalty',0)
    for name,value,minimum,maximum in (('max_nodes',max_nodes,2,2000),('max_visibility_edges',max_visibility_edges,1,1000000),
                                       ('max_search_states',max_search_states,1,1000000)):
        if isinstance(value,bool) or not isinstance(value,int) or not minimum<=value<=maximum:raise ValueError(f'{name} outside bound')
    starts=tuple(_port(p,'source port') for p in source_ports);ends=tuple(_port(p,'target port') for p in target_ports)
    if any(tip is not None for _,tip,_ in starts):raise ValueError('source port arrow segments are unsupported')
    if not starts or not ends or len(starts)+len(ends)>256:raise ValueError('route requires bounded source and target ports')
    if any(hypot(a[0][0]-b[0][0],a[0][1]-b[0][1])<1e-8 for a in starts for b in ends):
        raise ValueError('source and target route ports must differ')
    try:from shapely.geometry import LineString,Point
    except ImportError as error:raise ImportError('path routing requires optional Shapely; use the geometry runtime') from error
    from shapely.ops import unary_union
    named_regions=_named_obstacles(obstacles)
    obstacle_ids=tuple(source for source,_ in named_regions)
    regions=tuple(geometry for _,geometry in named_regions)
    for _,tip,exempt_id in (*starts,*ends):
        if tip is not None:
            if exempt_id not in obstacle_ids:raise ValueError('arrow terminal exempt obstacle ID does not exist')
            target=regions[obstacle_ids.index(exempt_id)]
            if not target.covers(Point(tip)):raise ValueError('arrow tip must lie on or inside its named target')
    radius=clearance
    # Approximate outward buffer error from maximum requested angular step.
    segments=4
    if radius>0:
        for candidate in range(1,257):
            if radius*(1/cos(pi/(4*candidate))-1)<=corner_tolerance:
                segments=candidate;break
        else:raise ValueError('clearance round approximation budget cannot meet tolerance')
    inflation_radius=radius/cos(pi/(4*segments)) if radius else 0.0
    error=inflation_radius-radius
    inflated=tuple(g.buffer(inflation_radius,quad_segs=segments,join_style='round') if radius else g for g in regions)
    forbidden=unary_union(inflated) if inflated else None
    route_lines=tuple((route_id,LineString(points)) for route_id,points in existing_routes if len(points)>=2)
    best=None;nodes_examined=0;edges_examined=0;stopped=False;search_states=0
    for si,(start,_,_) in enumerate(starts):
        for ti,(end,arrow_tip,exempt_id) in enumerate(ends):
            if forbidden is not None and (any(g.contains(Point(start)) for g in inflated) or any(g.contains(Point(end)) for g in inflated)):
                continue
            nodes=[start,end];
            for geometry in inflated:
                polygons=(geometry,) if geometry.geom_type=='Polygon' else tuple(g for g in getattr(geometry,'geoms',()) if g.geom_type=='Polygon')
                for polygon in polygons:
                    for ring in (polygon.exterior,*polygon.interiors):
                        coords=list(ring.coords[:-1])
                        nodes.extend(tuple(p) for p in coords)
                        if len(nodes)>max_nodes:stopped=True;break
                    if stopped:break
                if stopped:break
            if stopped:break
            # Deduplicate and keep deterministic first occurrence.
            seen=set();nodes=tuple(p for p in nodes if not (p in seen or seen.add(p)))
            nodes_examined+=len(nodes)
            if nodes_examined>max_nodes*max(1,len(starts)*len(ends)):
                stopped=True;break
            adjacency=[[] for _ in nodes]
            for i,a in enumerate(nodes):
                for j in range(i+1,len(nodes)):
                    if edges_examined>=max_visibility_edges:stopped=True;break
                    edges_examined+=1
                    b=nodes[j];segment=LineString((a,b))
                    if forbidden is not None and _interior_hit(segment,forbidden):continue
                    if reject_crossings and any(segment.crosses(line) or segment.overlaps(line) for _,line in route_lines):continue
                    d=hypot(b[0]-a[0],b[1]-a[1])
                    adjacency[i].append((j,d));adjacency[j].append((i,d))
                if stopped:break
            if stopped:break
            # A* with bend-aware path state. The complete node sequence breaks ties lexicographically.
            heuristic0=hypot(start[0]-end[0],start[1]-end[1])
            queue=[(heuristic0,0.0,(0,),0)];best_state={};winner=None
            while queue:
                search_states+=1
                if search_states>max_search_states:stopped=True;break
                estimate,cost,path,node=heappop(queue)
                prev=path[-2] if len(path)>1 else None
                state=(node,prev)
                if state in best_state and (cost,path)>=best_state[state]:continue
                best_state[state]=(cost,path)
                if node==1:winner=(cost,path);break
                for nxt,distance in adjacency[node]:
                    if nxt in path:continue
                    turn=0.0
                    if prev is not None:
                        before=(nodes[node][0]-nodes[prev][0],nodes[node][1]-nodes[prev][1])
                        after=(nodes[nxt][0]-nodes[node][0],nodes[nxt][1]-nodes[node][1])
                        if abs(before[0]*after[1]-before[1]*after[0])>1e-9*max(1,distance) or before[0]*after[0]+before[1]*after[1]<0:
                            turn=bend_penalty
                    new_cost=cost+distance+turn
                    new_path=(*path,nxt)
                    heuristic=hypot(nodes[nxt][0]-end[0],nodes[nxt][1]-end[1])
                    heappush(queue,(new_cost+heuristic,new_cost,new_path,nxt))
                    if len(queue)>max_search_states:stopped=True;break
                if stopped:break
            if stopped:break
            if winner is None:continue
            original=tuple(nodes[index] for index in winner[1])
            route_points=_simplify(original)
            line=LineString(route_points)
            if forbidden is not None and _interior_hit(line,forbidden):
                route_points=original;line=LineString(original)
                if _interior_hit(line,forbidden):continue
            crossings=tuple(route_id for route_id,existing in route_lines if line.crosses(existing) or line.overlaps(existing))
            if reject_crossings and crossings:continue
            score=winner[0]
            terminal=(end,arrow_tip) if arrow_tip is not None else None
            if terminal is not None:
                segment=LineString(terminal)
                if reject_crossings and any(segment.crosses(line) or segment.overlaps(line) for _,line in route_lines):continue
                for (obstacle_id,_),geometry in zip(named_regions,inflated):
                    if obstacle_id==exempt_id:continue
                    if _interior_hit(segment,geometry):break
                else:
                    candidate=(score,route_points,si,ti,crossings,terminal,exempt_id)
                    if best is None or candidate[:5]<(best[:5]):best=candidate
                    continue
                continue
            candidate=(score,route_points,si,ti,crossings,None,None)
            if best is None or candidate[:5]<(best[:5]):best=candidate
        if stopped:break
    if best is None:return RouteResult('', '', '', (),0,0,0,nodes_examined,0,0,error,(),None,None,'unplaced',
                                       'visibility_budget_exhausted' if stopped else 'no_feasible_port_pair'),nodes_examined,edges_examined,max_visibility_edges,stopped
    score,points,si,ti,crossings,terminal,exempt_id=best
    length=fsum(hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(points,points[1:]))
    # Report net clearance against the unexpanded source geometry.
    net=min((LineString(points).distance(g) for g in regions),default=None)
    result=RouteResult('', '', '', points,length,max(0,len(points)-2),net,nodes_examined,si,ti,error,crossings,
                       terminal,exempt_id,'placed',cost=score)
    return result,nodes_examined,edges_examined,max_visibility_edges,stopped


def route_requests(requests, *, obstacles, clearance=3, corner_tolerance=.15,
                   max_nodes=300,max_visibility_edges=30000,bend_penalty=4,
                   shared_start=None,allow_shared_trunk=False,max_search_states=50000,existing_routes=()):
    """Route a bounded batch. Shared-start requests reuse one explicit source hub;
    no automatic split junction or curved smoothing is invented.
    """
    requests=tuple(requests)
    if len(requests)>128 or any(not isinstance(r,RouteRequest) or not r.route_id for r in requests):
        raise ValueError('requests must be a bounded sequence with stable route IDs')
    if len({r.route_id for r in requests})!=len(requests):raise ValueError('route IDs must be unique')
    if any(not r.source_id or not r.target_id for r in requests):raise ValueError('route requests require stable source and target IDs')
    results=[];unplaced=[];used=list(existing_routes);nodes=edges=0;stopped=False
    if len(used)>500:raise ValueError('existing route budget exceeded')
    normalised=[]
    for route_id,points in used:
        if not isinstance(route_id,str) or not route_id or not isinstance(points,(tuple,list)) or len(points)<2:
            raise ValueError('existing routes require stable IDs and at least two points')
        normalised.append((route_id,tuple(_point(point,'existing route point') for point in points)))
    if len({route_id for route_id,_ in normalised})!=len(normalised):raise ValueError('existing route IDs must be unique')
    if {route_id for route_id,_ in normalised}&{request.route_id for request in requests}:
        raise ValueError('existing route IDs conflict with requested route IDs')
    used=normalised
    groups={}
    for request in requests:
        if request.shared_start:groups.setdefault(request.shared_start,[]).append(request)
    refused_groups={key:group for key,group in groups.items() if len(group)>1 and
                    (not allow_shared_trunk or shared_start is None)}
    refused_ids={request.route_id for group in refused_groups.values() for request in group}
    unplaced.extend((r.route_id,r.source_id,r.target_id,'shared_trunk_branching_not_enabled_or_no_hub')
                    for group in refused_groups.values() for r in group)
    for request in requests:
        if request.route_id in refused_ids:continue
        if edges>=max_visibility_edges:
            stopped=True
            finished={row.route_id for row in results}|{row[0] for row in unplaced}
            unplaced.extend((r.route_id,r.source_id,r.target_id,'visibility_budget_exhausted')
                            for r in requests if r.route_id not in finished)
            break
        if request.shared_start and shared_start is None:
            unplaced.append((request.route_id,request.source_id,request.target_id,'shared_hub_missing'))
            continue
        starts=(shared_start,) if request.shared_start else request.source_ports
        result,n,e,_,halted=route_connector(starts,request.target_ports,obstacles=obstacles,
            clearance=clearance,corner_tolerance=corner_tolerance,max_nodes=max_nodes,
            max_visibility_edges=max(1,max_visibility_edges-edges),bend_penalty=bend_penalty,
            existing_routes=used,reject_crossings=True,max_search_states=max_search_states)
        nodes+=n;edges+=e;stopped=stopped or halted
        if result.status=='placed':
            from dataclasses import replace
            result=replace(result,route_id=request.route_id,source_id=request.source_id,target_id=request.target_id)
            results.append(result)
            used.append((request.route_id,(*result.points,result.terminal_segment[1]) if result.terminal_segment else result.points))
        else:unplaced.append((request.route_id,request.source_id,request.target_id,result.reason))
        if stopped:break
    if stopped:
        finished={row.route_id for row in results}|{row[0] for row in unplaced}
        unplaced.extend((r.route_id,r.source_id,r.target_id,'visibility_budget_exhausted') for r in requests if r.route_id not in finished)
    return RouteBatch(tuple(results),tuple(unplaced),nodes,edges,max_visibility_edges,stopped)
