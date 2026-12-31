# SPDX-License-Identifier: MIT
"""Bounded route -> C1 composition over one shared page-space obstacle set."""
from dataclasses import dataclass, replace
from math import acos, fsum, hypot, isfinite

from curve_arrows import ArrowPort, CurveArrowSpec, prepare_curve_arrow
from planar_geometry import PolygonRegion
from route_paths import NamedObstacle, RoutePort, route_connector


@dataclass(frozen=True)
class RouteStrategy:
    margin: float
    source_index: int
    target_index: int


@dataclass(frozen=True)
class ArrowOptions:
    edge_id: str
    source_direction: tuple
    target_direction: tuple
    head_length: float
    head_width: float
    smoothing: float
    lead_length: float
    curve_tolerance: float
    angle_tolerance: float
    ink: str
    strategies: tuple
    max_attempts: int
    evaluations: int
    samples: int
    segments: int
    commands: int
    quality_evaluations: int=20000
    directed: bool=True


@dataclass(frozen=True)
class RouteAttempt:
    strategy_index: int
    margin: float
    source_port_index: int
    target_port_index: int
    status: str
    reason: str | None
    route: object
    reserved: tuple
    nodes_examined: int
    edges_examined: int
    quality: object=None


@dataclass(frozen=True)
class Naturalness:
    policy: str
    score: float
    metrics: tuple
    components: tuple
    proximity: tuple
    evaluations: int


@dataclass(frozen=True)
class PlannedEdge:
    edge_id: str
    source_id: str
    target_id: str
    status: str
    selected_strategy: int | None
    attempts: tuple
    arrow: object
    native_checks: tuple=()
    selected_quality: object=None
    selection_policy: str='naturalness'


@dataclass(frozen=True)
class RouteComposition:
    edges: tuple
    obstacles: tuple
    protected_obstacles: tuple
    obstacle_sources: tuple
    budgets: tuple
    reservations: tuple
    measured: tuple
    leader_reservations: tuple=()
    combined_reservations: tuple=()


def _point(context, p):
    return tuple(context.point(*p))


def _unit(p):
    length=hypot(*p)
    if not length:raise ValueError('endpoint direction must be nonzero')
    return tuple(x/length for x in p)


def _shift(p, d, distance):
    return tuple(x+distance*y for x,y in zip(p,d))


def _page_region(region,context):
    return PolygonRegion.from_polygons(tuple((tuple(_point(context,p) for p in outer),
        tuple(tuple(_point(context,p) for p in hole) for hole in holes)) for outer,holes in region.polygons),
        max_vertices=region.max_vertices)


def _native_map(points):
    x=min(p[0] for p in points);y=min(p[1] for p in points)
    w=max(max(p[0] for p in points)-x,.1);h=max(max(p[1] for p in points)-y,.1)
    return tuple((round(x*10160)/10160+round((a-x)*1000)/round(w*1000)*round(w*10160)/10160,
                  round(y*10160)/10160+round((b-y)*1000)/round(h*1000)*round(h*10160)/10160) for a,b in points)


def _native_checks(arrow):
    """Bernstein convexity transfers the control displacement to the whole shaft.

    This validates the existing fitter's .002px native allowance against the
    actual Canvas grid, including rounded native stroke width; no sampling or
    extra smoothing kernel is substituted for the existing clearance checks.
    """
    points=(arrow.shaft[0].p0,*(p for s in arrow.shaft for p in (s.p1,s.p2,s.p3)))
    mapped=_native_map(points)
    displacement=max(hypot(a[0]-b[0],a[1]-b[1]) for a,b in zip(points,mapped))
    width=round(arrow.width*10160)/10160
    if width<=0:raise ValueError('native shaft width collapses on the EMU grid')
    if displacement+max(0.,width-arrow.width)/2>arrow.native_quantization_bound:
        raise ValueError('native shaft displacement exceeds fitter quantization allowance')
    for i in range(len(arrow.shaft)):
        p0,p1,p2,p3=mapped[3*i:3*i+4]
        if p0==p3 or p0==p1 or p2==p3:raise ValueError('native cubic endpoint/handle collapses on path grid')
    head_error=0.
    if arrow.head_polygon:
        head=_native_map(arrow.head_polygon)
        area=lambda p:(p[1][0]-p[0][0])*(p[2][1]-p[0][1])-(p[1][1]-p[0][1])*(p[2][0]-p[0][0])
        if area(head)*area(arrow.head_polygon)<=0:raise ValueError('native head footprint collapses or reverses on path grid')
        head_error=max(hypot(a[0]-b[0],a[1]-b[1]) for a,b in zip(head,arrow.head_polygon))
        if head_error>arrow.native_quantization_bound:raise ValueError('native head exceeds fitter quantization allowance')
    return (('control_checks',len(points)+len(arrow.head_polygon)),('shaft_max_control_displacement',displacement),
            ('head_max_vertex_displacement',head_error),('native_width',width))


def _native_region(region):
    """Predict one complete compound path, retaining valid shells/holes/islands."""
    points=tuple(p for outer,holes in region.polygons for ring in (outer,*holes) for p in ring)
    mapped=iter(_native_map(points));parts=[]
    for outer,holes in region.polygons:
        shell=tuple(next(mapped) for _ in outer)
        interiors=tuple(tuple(next(mapped) for _ in hole) for hole in holes)
        parts.append((shell,interiors))
    # No make_valid/snap/repair: a collapsed hole or touching ring refuses.
    return PolygonRegion.from_polygons(tuple(parts),max_vertices=region.max_vertices)


def _native_curves(arrow):
    mapped=_native_map((arrow.shaft[0].p0,*(p for s in arrow.shaft for p in (s.p1,s.p2,s.p3))))
    return tuple(mapped[3*i:3*i+4] for i in range(len(arrow.shaft)))


def _differential(controls,t):
    a,b,c,d=controls;s=1-t
    point=tuple(s*s*s*a[k]+3*s*s*t*b[k]+3*s*t*t*c[k]+t*t*t*d[k] for k in (0,1))
    first=tuple(3*(s*s*(b[k]-a[k])+2*s*t*(c[k]-b[k])+t*t*(d[k]-c[k])) for k in (0,1))
    second=tuple(6*(s*(c[k]-2*b[k]+a[k])+t*(d[k]-2*c[k]+b[k])) for k in (0,1))
    speed=hypot(*first)
    if speed<=1e-10:raise ValueError('native curve has an unresolved zero-speed point in naturalness sampling')
    cross=abs(first[0]*second[1]-first[1]*second[0])
    return point,first,speed,cross/(speed*speed),cross*cross/(speed**5),cross/(speed**3)


def evaluate_naturalness(arrow, *, scale, proximity_obstacles, competing, max_evaluations=20000):
    """Numerical native-cubic quality; never a control-polygon curvature proxy.

    Bounded adaptive Simpson on actual derivatives integrates ds, |k|ds and
    k^2 ds. Estimated errors are diagnostics, not certified quadrature bounds.
    A denser independent saved-XML oracle checks the selected output. Length
    and curvature use local px so weights commute with uniform scaling.
    """
    from shapely.geometry import LineString,Polygon
    curves=_native_curves(arrow);fine_points=[];totals=[0.,0.,0.];estimated_errors=[0.,0.,0.]
    evaluations=0;max_curvature=0.;minimum_speed=float('inf');max_depth=0
    def simpson(a,b,fa,fm,fb):return tuple((b-a)*(fa[k]+4*fm[k]+fb[k])/6 for k in range(3))
    for controls in curves:
        cache={}
        def at(t):
            nonlocal evaluations,max_curvature,minimum_speed
            if t not in cache:
                if evaluations>=max_evaluations:raise ValueError('naturalness evaluation budget exhausted')
                row=_differential(controls,t);evaluations+=1;cache[t]=row
                max_curvature=max(max_curvature,row[5]*scale);minimum_speed=min(minimum_speed,row[2])
            row=cache[t]
            return row[2]/scale,row[3],row[4]*scale
        # A fixed initial subdivision avoids relying on one global Simpson
        # stencil to detect narrow turning peaks. Each refinement stays bounded.
        for i in range(16):
            a,b=i/16,(i+1)/16;m=(a+b)/2
            fa,fm,fb=at(a),at(m),at(b)
            stack=[(a,b,fa,fm,fb,simpson(a,b,fa,fm,fb),0,1e-5/(16*len(curves)))]
            while stack:
                a,b,fa,fm,fb,whole,depth,tolerance=stack.pop();m=(a+b)/2
                fl,fr=at((a+m)/2),at((m+b)/2)
                left=simpson(a,m,fa,fl,fm);right=simpson(m,b,fm,fr,fb)
                refined=tuple(x+y for x,y in zip(left,right))
                errors=tuple(abs(x-y)/15 for x,y in zip(refined,whole));max_depth=max(max_depth,depth)
                if all(e<=tolerance+1e-6*abs(v) for e,v in zip(errors,refined)):
                    for k in range(3):totals[k]+=refined[k]+(refined[k]-whole[k])/15;estimated_errors[k]+=errors[k]
                else:
                    if depth>=16:raise ValueError('naturalness integration depth exhausted')
                    stack.extend(((m,b,fm,fr,fb,right,depth+1,tolerance/2),(a,m,fa,fl,fm,left,depth+1,tolerance/2)))
        # Proximity footprint sampling is independent of curvature integration;
        # it is a measured soft penalty, never the hard clearance certificate.
        for i in range(129):
            at(i/128)
            if not fine_points or i:fine_points.append(cache[i/128][0])
    for a,b in zip(curves,curves[1:]):
        before=tuple(x-y for x,y in zip(a[3],a[2]));after=tuple(x-y for x,y in zip(b[1],b[0]))
        totals[1]+=acos(max(-1.,min(1.,fsum(x*y for x,y in zip(before,after))/hypot(*before)/hypot(*after))))
    head_axis=0.
    tip=curves[-1][-1]
    if arrow.head_polygon:
        head=_native_map(arrow.head_polygon)
        head_base=tuple((head[1][k]+head[2][k])/2 for k in (0,1))
        head_axis=hypot(*(a-b for a,b in zip(head[0],head_base)))
        tip=head[0]
    shaft_length=totals[0];path_length=shaft_length+head_axis/scale
    chord=hypot(*(a-b for a,b in zip(curves[0][0],tip)))/scale
    if chord<=1e-10:raise ValueError('naturalness requires separated endpoints')
    width=round(arrow.width*10160)/10160
    ink=LineString(fine_points).buffer(width/2,cap_style='round',join_style='round',quad_segs=32)
    if arrow.head_polygon:ink=ink.union(Polygon(head))
    preferred_gap=20. # local px; proximity is soft and never replaces hard clearance.
    proximity=[]
    for name,region in proximity_obstacles:
        gap=ink.distance(region)/scale
        penalty=max(0.,1-gap/preferred_gap)**2
        proximity.append((name,gap,penalty))
    for name,points,other_width in competing:
        region=LineString(points).buffer(other_width/2,cap_style='round',join_style='round',quad_segs=32)
        gap=ink.distance(region)/scale;proximity.append((name,gap,max(0.,1-gap/preferred_gap)**2))
    proximity_penalty=fsum(row[2] for row in proximity)
    # Dimensionless explicit weighted terms. 100 local px is the length scale;
    # radians are dimensionless; integral k^2 ds has units 1/local-px.
    components=(('length',path_length/100),('turning',2*totals[1]),
                ('bending',.15*100*totals[2]),('detour',4*max(0.,path_length/chord-1)),
                ('near_text_or_ink',3*proximity_penalty))
    score=fsum(value for _,value in components)
    metrics=(('shaft_length_local_px',shaft_length),('head_axis_length_local_px',head_axis/scale),
             ('path_length_local_px',path_length),('endpoint_chord_local_px',chord),('detour_ratio',path_length/chord),
             ('total_turn_radians',totals[1]),('bending_energy_inverse_local_px',totals[2]),
             ('maximum_sampled_curvature_inverse_local_px',max_curvature),('minimum_sampled_speed_page_px',minimum_speed),
             ('estimated_length_error_local_px',estimated_errors[0]),
             ('estimated_turn_error_radians',estimated_errors[1]),
             ('estimated_bending_error_inverse_local_px',estimated_errors[2]),('adaptive_max_depth',max_depth),
             ('proximity_preferred_gap_local_px',preferred_gap),('proximity_penalty',proximity_penalty),
             ('proximity_panels_per_cubic',128),('metrics_are_measured_not_certified',True))
    if not all(isfinite(value) for _,value in metrics) or not isfinite(score):raise ValueError('nonfinite curve quality metric')
    return Naturalness('native-cubic-adaptive-simpson-v1',score,metrics,components,tuple(proximity),evaluations)


def compose_routes(shared, options, context, extra_budgets, *, draw_obstacles=True, selection_policy='naturalness'):
    """Reserve disjoint per-attempt caps, including failed fitter work.

    The existing kernels do not expose work counters on every failure. Reserved
    upper bounds are therefore separate from measured successful statistics.
    No clearance is reduced and no polyline fallback is emitted.
    """
    if len(options)!=len(shared.routes):raise ValueError('one curve option set is required per parsed route')
    if selection_policy not in ('naturalness','first_feasible'):raise ValueError('unknown candidate selection policy')
    budgets=dict(shared.budgets)
    budgets.update(extra_budgets)
    reservations={k:0 for k in ('route_nodes','visibility_edges','search_states','curve_evaluations',
                               'curve_samples','curve_segments','curve_commands','quality_evaluations','attempts')}
    caps={'route_nodes':budgets['max_route_nodes'],'visibility_edges':budgets['max_visibility_edges'],
          'search_states':budgets['max_search_states'],'curve_evaluations':budgets['max_curve_evaluations'],
          'curve_samples':budgets['max_curve_samples'],'curve_segments':budgets['max_curve_segments'],
          'curve_commands':budgets['max_curve_commands'],'quality_evaluations':budgets['max_quality_evaluations'],
          'attempts':budgets['max_attempts']}
    obstacles=tuple(NamedObstacle(item.source_id,_page_region(item.region,context)) for item in shared.obstacles)
    left,top=context.point(0,0);right,bottom=context.point(*shared.canvas)
    pad=max(right-left,bottom-top)+100
    outside=PolygonRegion(((left-pad,top-pad),(right+pad,top-pad),(right+pad,bottom+pad),(left-pad,bottom+pad)),
        (((left,top),(right,top),(right,bottom),(left,bottom)),))
    obstacles=(*obstacles,NamedObstacle('canvas:outside',outside))
    obstacle_sources=tuple((identity,source,role) for identity,source,role in shared.item_sources if role!='route')
    competing=[('leader:'+p.local_id,p.points,p.width+2*dict(p.metadata).get('native_max_quantization_displacement',.002))
               for p in shared.leaders]
    current_obstacles=[NamedObstacle(item.source_id,_native_region(item.region))
        if draw_obstacles and item.source_id.startswith('obstacle:') else item for item in obstacles]
    protected_obstacles=tuple(current_obstacles)
    edges=[];nodes_measured=edges_measured=evaluations_measured=samples_measured=quality_measured=0
    for row, option in zip(shared.routes, options):
        identity,source,target,source_ports,target_ports,clearance,tolerance,width,bend,node_cap,edge_cap,state_cap=row
        source_direction,target_direction=_unit(option.source_direction),_unit(option.target_direction)
        attempts=[];feasible=[];selected=None;selected_index=None;native_checks=();selected_quality=None
        for index,strategy in enumerate(option.strategies[:option.max_attempts]):
            reserve={'route_nodes':node_cap,'visibility_edges':edge_cap,'search_states':state_cap,
                     'curve_evaluations':option.evaluations,'curve_samples':option.samples,
                     'curve_segments':option.segments,'curve_commands':option.commands,
                     'quality_evaluations':option.quality_evaluations,'attempts':1}
            if any(reservations[key]+amount>caps[key] for key,amount in reserve.items()):
                attempts.append(RouteAttempt(index,strategy.margin,strategy.source_index,strategy.target_index,
                    'budget_refused','aggregate attempt reservation exhausted',None,(),0,0))
                break
            for key,amount in reserve.items():reservations[key]+=amount
            sp,tp=source_ports[strategy.source_index],target_ports[strategy.target_index]
            start,end=_point(context,sp.point),_point(context,tp.point)
            lead=option.lead_length*context.scale
            source_stub=_shift(start,source_direction,lead)
            target_stub=_shift(end,target_direction,-lead)
            tip=None if tp.arrow_tip is None else _point(context,tp.arrow_tip)
            checked=(start,end,source_stub,target_stub) if tip is None else (start,end,source_stub,target_stub,tip)
            if any(not left<=p[0]<=right or not top<=p[1]<=bottom for p in checked):
                attempts.append(RouteAttempt(index,strategy.margin,strategy.source_index,strategy.target_index,
                    'route_refused','port or tangent stub is outside the declared canvas',None,tuple(sorted(reserve.items())),0,0))
                continue
            # Only the eventual arrowhead receives a target exemption. The
            # graph, stubs and complete fitted shaft remain outside all regions.
            graph_source=RoutePort(source_stub)
            graph_target=RoutePort(target_stub)
            visual_pad=round(context.style['line_width']*10160)/10160/2 if draw_obstacles and context.style['stroke'] else 0.
            required_clearance=clearance*context.scale+visual_pad
            try:
                result,nodes,vis_edges,_,stopped=route_connector((graph_source,),(graph_target,),
                    obstacles=tuple(current_obstacles),clearance=required_clearance+(width/2+strategy.margin)*context.scale,
                    corner_tolerance=tolerance*context.scale,max_nodes=node_cap,max_visibility_edges=edge_cap,
                    bend_penalty=bend*context.scale,existing_routes=tuple((name,points) for name,points,_ in competing),
                    reject_crossings=True,max_search_states=state_cap)
            except ValueError as error:
                attempts.append(RouteAttempt(index,strategy.margin,strategy.source_index,strategy.target_index,
                    'route_refused',str(error),None,tuple(sorted(reserve.items())),0,0))
                continue
            nodes_measured+=nodes;edges_measured+=vis_edges
            if stopped or result.status!='placed':
                attempts.append(RouteAttempt(index,strategy.margin,strategy.source_index,strategy.target_index,
                    'route_refused',result.reason or 'route budget exhausted',result,tuple(sorted(reserve.items())),nodes,vis_edges))
                continue
            points=(start,*result.points,end)
            points=tuple(p for i,p in enumerate(points) if not i or hypot(p[0]-points[i-1][0],p[1]-points[i-1][1])>1e-8)
            terminal=None if tp.arrow_tip is None else (end,_point(context,tp.arrow_tip))
            length=fsum(hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(points,points[1:]))
            result=replace(result,route_id=identity,source_id=source,target_id=target,points=points,length=length,
                bends=max(0,len(points)-2),source_port_index=strategy.source_index,target_port_index=strategy.target_index,
                terminal_segment=terminal,terminal_exempt_obstacle=tp.obstacle_id)
            tip=terminal[1] if terminal else end
            spec=CurveArrowSpec(result,ArrowPort(start,source_direction),ArrowPort(tip,target_direction,tp.obstacle_id),
                obstacles=tuple(current_obstacles),width=width*context.scale,head_length=option.head_length*context.scale,
                head_width=option.head_width*context.scale,clearance=required_clearance,smoothing=option.smoothing*context.scale,
                curve_tolerance=option.curve_tolerance*context.scale,ink=option.ink,
                endpoint_angle_tolerance_degrees=option.angle_tolerance,max_curve_segments=option.segments,
                max_samples=option.samples,max_evaluations=option.evaluations,max_commands=option.commands,
                max_depth=18,forbidden_routes=tuple(competing),directed=option.directed)
            try:
                candidate=prepare_curve_arrow(spec)
                candidate_native=_native_checks(candidate)
            except ValueError as error:
                attempts.append(RouteAttempt(index,strategy.margin,strategy.source_index,strategy.target_index,
                    'curve_refused',str(error),result,tuple(sorted(reserve.items())),nodes,vis_edges))
                continue
            nearby=tuple((item.source_id,item.region.to_geometry()) for item in current_obstacles
                         if item.source_id.startswith(('label:','forbidden:','edge:')))
            try:
                quality=evaluate_naturalness(candidate,scale=context.scale,proximity_obstacles=nearby,competing=tuple(competing),
                    max_evaluations=option.quality_evaluations)
            except ValueError as error:
                attempts.append(RouteAttempt(index,strategy.margin,strategy.source_index,strategy.target_index,
                    'quality_refused',str(error),result,tuple(sorted(reserve.items())),nodes,vis_edges))
                continue
            cost=dict(candidate.costs)
            evaluations_measured+=cost['evaluations'];samples_measured+=cost['dense_samples']
            quality_measured+=quality.evaluations
            attempts.append(RouteAttempt(index,strategy.margin,strategy.source_index,strategy.target_index,
                'feasible',None,result,tuple(sorted(reserve.items())),nodes,vis_edges,quality))
            feasible.append((quality.score,index,candidate,candidate_native,quality))
        # Partial search cannot establish the best declared candidate. Keep all
        # evidence, but refuse this edge if its aggregate cap prevented a try.
        if feasible and not any(a.status in ('budget_refused','quality_refused') for a in attempts):
            winner=min(feasible,key=(lambda item:(item[0],item[1])) if selection_policy=='naturalness' else (lambda item:item[1]))
            _,selected_index,selected,native_checks,selected_quality=winner
            attempts=[replace(a,status='placed') if a.strategy_index==selected_index and a.quality is not None else a for a in attempts]
            competing.append(('edge:'+identity,selected.centerline_samples,
                selected.width+2*(selected.curve_error_bound+selected.native_quantization_bound)))
            # Include the previous head's own serialization displacement as
            # well as the current arrow's independent native allowance.
            if selected.head_polygon:
                from shapely.geometry import Polygon
                head=Polygon(selected.head_polygon).buffer(selected.native_quantization_bound*1.01,quad_segs=8)
                current_obstacles.append(NamedObstacle('edge:'+identity+':head',PolygonRegion.from_geometry(head)))
        edges.append(PlannedEdge(identity,source,target,'placed' if selected else 'unplaced',selected_index,tuple(attempts),selected,native_checks,selected_quality,selection_policy))
    return RouteComposition(tuple(edges),obstacles,protected_obstacles,obstacle_sources,tuple(sorted(budgets.items())),
        tuple(sorted(reservations.items())),(('route_nodes',nodes_measured),('visibility_edges',edges_measured),
            ('successful_curve_evaluations',evaluations_measured),('successful_curve_samples',samples_measured),
            ('successful_quality_evaluations',quality_measured)))
