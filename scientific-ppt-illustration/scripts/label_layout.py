# SPDX-License-Identifier: MIT
"""Deterministic labels placed against actual polygon boundaries and holes."""
from dataclasses import dataclass
from math import hypot, isfinite

import planar_geometry as planar
from font_metrics import TextMetrics

DEFAULT_DIRECTIONS=('NE','NW','SE','SW','N','S','E','W')
_VECTORS={'N':(0,-1),'NE':(.7071067811865476,-.7071067811865476),'E':(1,0),
          'SE':(.7071067811865476,.7071067811865476),'S':(0,1),
          'SW':(-.7071067811865476,.7071067811865476),'W':(-1,0),
          'NW':(-.7071067811865476,-.7071067811865476)}


@dataclass(frozen=True)
class LabelSpec:
    label_id: str
    source_id: str
    metrics: TextMetrics
    anchor: tuple
    preferred: tuple=DEFAULT_DIRECTIONS
    fixed_top_left: tuple|None=None
    leader_anchor: tuple|None=None
    min_gap: float=2
    max_candidates: int=8


@dataclass(frozen=True)
class ForbiddenZone:
    zone_id: str
    region: object
    source_id: str


@dataclass(frozen=True)
class Placement:
    label_id: str
    source_id: str
    direction: str
    top_left: tuple
    frame: tuple
    leader_start: tuple|None
    leader_end: tuple|None
    leader_points: tuple
    score: float
    pinned: bool
    violations: tuple=()


@dataclass(frozen=True)
class LayoutResult:
    placements: tuple
    unplaced: tuple
    crossing_pairs: tuple
    report: tuple
    candidates_examined: int
    candidate_budget: int
    stopped_by_budget: bool


def _finite(value,name,*,nonnegative=False):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value):
        raise ValueError(name+' must be finite')
    if nonnegative and value<0:raise ValueError(name+' must be nonnegative')
    return float(value)


def _polygon(region):
    try:
        if isinstance(region,planar.PolygonRegion):geometry=region.to_geometry()
        elif hasattr(region,'as_polygon_region'):geometry=region.as_polygon_region().to_geometry()
        else:raise ValueError('obstacles require PolygonRegion or PathRegion; bounding boxes are not accepted')
    except ImportError as error:
        raise ImportError('label geometry requires optional Shapely; use the geometry runtime') from error
    if geometry.is_empty or not geometry.is_valid:raise ValueError('obstacle polygon must be nonempty and valid')
    return geometry


def _frame(anchor, direction, size, gap, offset=0):
    ax,ay=anchor;w,h=size;dx,dy=_VECTORS[direction]
    if dx<0:x=ax-gap-w+dx*offset
    elif dx>0:x=ax+gap+dx*offset
    else:x=ax-w/2
    if dy<0:y=ay-gap-h+dy*offset
    elif dy>0:y=ay+gap+dy*offset
    else:y=ay-h/2
    return (x,y,x+w,y+h)


def _geometry_frame(frame):
    try:from shapely.geometry import box
    except ImportError as error:raise ImportError('label geometry requires optional Shapely; use the geometry runtime') from error
    return box(*frame)


def _point_inside_geometry(point,geometry):
    from shapely.geometry import Point
    return geometry.covers(Point(point))


def _candidate_clearance(frame,geometry):
    return _geometry_frame(frame).distance(geometry)


def _leader(start,end):
    if start is None:return None
    return (start,end)


def _crossings(line,existing):
    hits=[]
    if line is None:return hits
    from shapely.geometry import LineString
    current=LineString(line)
    for label_id,points in existing:
        previous=LineString(points)
        if current.crosses(previous) or current.overlaps(previous):hits.append(label_id)
    return hits


def layout_labels(labels, *, obstacles, forbidden=(), canvas, label_clearance=1,
                  overlap_penalty=1000, leader_cross_penalty=50, leader_length_weight=.15,
                  edge_margin=2, max_candidates=4000, max_shapes=500,
                  preserve_manual=True):
    """Place measured labels against exact polygonal areas including true holes.

    A per-label text frame is a conservative rectangle around FreeType ink and
    layout margin. Only obstacles are geometric Polygon/MultiPolygon objects;
    a label inside an open polygon hole is allowed if its frame clears the wall.
    Candidates are tested against source objects, forbidden zones, other labels,
    the page, and existing straight leader segments. Ranking is deterministic:
    fixed/pinned first, then fewest viable candidates, then stable ID. Search
    stops at max_candidates, retaining completed placements and explicit unplaced
    reasons. No automatic PowerPoint re-layout is implied after edits.
    """
    try:width,height=tuple(canvas)
    except (TypeError,ValueError) as error:raise ValueError('canvas must contain width and height') from error
    width=_finite(width,'canvas width');height=_finite(height,'canvas height')
    if min(width,height)<=0:raise ValueError('canvas dimensions must be positive')
    label_clearance=_finite(label_clearance,'label_clearance',nonnegative=True)
    edge_margin=_finite(edge_margin,'edge_margin',nonnegative=True)
    overlap_penalty=_finite(overlap_penalty,'overlap_penalty',nonnegative=True)
    leader_cross_penalty=_finite(leader_cross_penalty,'leader_cross_penalty',nonnegative=True)
    leader_length_weight=_finite(leader_length_weight,'leader_length_weight',nonnegative=True)
    for name,value,minimum,maximum in (('max_candidates',max_candidates,1,50000),('max_shapes',max_shapes,1,2000)):
        if isinstance(value,bool) or not isinstance(value,int) or not minimum<=value<=maximum:raise ValueError(f'{name} outside budget')
    labels=tuple(labels);forbidden=tuple(forbidden)
    obstacles=tuple((getattr(region,'source_id'),region.region) if hasattr(region,'source_id') and hasattr(region,'region')
                    else tuple(region) for region in obstacles)
    if len(labels)>max_shapes or len(obstacles)+len(forbidden)>max_shapes:
        raise ValueError('layout shape/object budget exceeded')
    if any(not isinstance(label,LabelSpec) or not label.label_id or not label.source_id for label in labels):
        raise ValueError('labels require stable nonempty IDs, source IDs, and measured metrics')
    ids=[label.label_id for label in labels]
    if len(ids)!=len(set(ids)):raise ValueError('label IDs must be unique')
    if any(not isinstance(zone,ForbiddenZone) or not zone.zone_id or not zone.source_id for zone in forbidden):
        raise ValueError('forbidden zones require IDs, source IDs, and regions')
    obstacle_geometries=[]
    for source_id,region in obstacles:
        if not isinstance(source_id,str) or not source_id:raise ValueError('obstacle source_id must be nonempty text')
        geometry=_polygon(region)
        if not geometry.is_valid:raise ValueError('invalid obstacle polygon')
        obstacle_geometries.append((source_id,geometry))
    forbidden_geometries=tuple((zone.zone_id,zone.source_id,_polygon(zone.region)) for zone in forbidden)
    prepared=[]
    examined=0;stopped=False
    for label in labels:
        if not isinstance(label.metrics,TextMetrics):raise ValueError('labels require TextMetrics from font_metrics')
        if not isinstance(label.anchor,(tuple,list)) or len(label.anchor)!=2:raise ValueError('label anchor must be a 2D point')
        anchor=tuple(_finite(v,'anchor') for v in label.anchor)
        if label.leader_anchor is not None:
            if not isinstance(label.leader_anchor,(tuple,list)) or len(label.leader_anchor)!=2:
                raise ValueError('leader_anchor must be a 2D point')
            tuple(_finite(v,'leader_anchor') for v in label.leader_anchor)
        gap=_finite(label.min_gap,'min_gap',nonnegative=True)
        if not isinstance(label.preferred,(tuple,list)) or not label.preferred or any(d not in _VECTORS for d in label.preferred):
            raise ValueError('preferred directions must be nonempty compass directions')
        if len(set(label.preferred))!=len(label.preferred):raise ValueError('preferred directions must be unique')
        if isinstance(label.max_candidates,bool) or not isinstance(label.max_candidates,int) or not 1<=label.max_candidates<=len(_VECTORS)*8:
            raise ValueError('per-label candidate limit invalid')
        w,h=label.metrics.box_size
        if min(w,h)<=0:raise ValueError('measured label text box is empty')
        pinned=label.fixed_top_left is not None and preserve_manual
        if pinned:
            if len(label.fixed_top_left)!=2:raise ValueError('fixed_top_left must be a 2D point')
            x,y=tuple(_finite(v,'fixed position') for v in label.fixed_top_left)
            frames=[(x,y,x+w,y+h)];directions=('FIXED',)
        else:
            directions=tuple(d for _ in range(8) for d in label.preferred)[:label.max_candidates]
            step=max(8,min(48,min(w,h)*.8))
            offsets=tuple(step*(i//len(label.preferred)) for i in range(len(directions)))
            frames=[_frame(anchor,d,(w,h),gap,offset) for d,offset in zip(directions,offsets)]
        candidates=[]
        for order,(direction,frame) in enumerate(zip(directions,frames)):
            if not pinned and examined>=max_candidates:
                stopped=True;break
            if not pinned:examined+=1
            x0,y0,x1,y1=frame
            if pinned:
                candidates.append((order,direction,frame))
                continue
            if x0<edge_margin or y0<edge_margin or x1>width-edge_margin or y1>height-edge_margin:continue
            geometry=_geometry_frame(frame)
            blockers=[]
            for source_id,obstacle in obstacle_geometries:
                if geometry.distance(obstacle)<label_clearance or geometry.intersects(obstacle):blockers.append(source_id)
            for zone_id,source_id,zone in forbidden_geometries:
                if geometry.intersects(zone) or geometry.distance(zone)<label_clearance:blockers.append(zone_id+':'+source_id)
            if not blockers or pinned:candidates.append((order,direction,frame))
        prepared.append((label,anchor,gap,pinned,candidates,tuple(directions)))
    rank=sorted(prepared,key=lambda item:(not item[3],len(item[4]),item[0].label_id))
    placed=[];unplaced=[];leaders=[];reports=[]
    for label,anchor,gap,pinned,candidates,directions in rank:
        candidate_scores=[]
        for order,direction,frame in candidates:
            geometry=_geometry_frame(frame);overlap=0.0
            for previous in placed:
                prior=_geometry_frame(previous.frame)
                if geometry.intersects(prior):overlap+=max(1,geometry.intersection(prior).area)
                elif geometry.distance(prior)<label_clearance:overlap+=1
            if not pinned:
                from shapely.geometry import LineString
                if any(geometry.intersects(LineString(points)) for _,points in leaders):continue
            lead_start=label.leader_anchor
            if lead_start is not None and _point_inside_geometry(lead_start,geometry):
                if not pinned:continue
                lead_start=None
            end=None if lead_start is None else (
                max(frame[0],min(lead_start[0],frame[2])),max(frame[1],min(lead_start[1],frame[3])))
            route_points=()
            if lead_start is not None and end!=lead_start:
                from route_paths import NamedObstacle,route_connector
                leader_obstacles=[NamedObstacle(source_id,region) for source_id,region in obstacles]
                leader_obstacles.extend(NamedObstacle(zone.zone_id,zone.region) for zone in forbidden)
                leader_obstacles.extend(NamedObstacle('placed-label:'+previous.label_id,
                    planar.PolygonRegion(((previous.frame[0],previous.frame[1]),(previous.frame[2],previous.frame[1]),
                                          (previous.frame[2],previous.frame[3]),(previous.frame[0],previous.frame[3]))))
                    for previous in placed)
                leader_obstacles.append(NamedObstacle('candidate-label:'+label.label_id,
                    planar.PolygonRegion(((frame[0],frame[1]),(frame[2],frame[1]),
                                          (frame[2],frame[3]),(frame[0],frame[3])))))
                leader_route=route_connector((lead_start,),(end,),obstacles=tuple(leader_obstacles),
                    clearance=0,corner_tolerance=.15,max_nodes=180,max_visibility_edges=12000,
                    existing_routes=leaders,reject_crossings=False)
                if leader_route[0].status!='placed':
                    if not pinned:continue
                else:route_points=leader_route[0].points
            hits=_crossings(route_points if len(route_points)>=2 else None,leaders)
            length=sum(hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(route_points,route_points[1:]))
            distance=hypot(((frame[0]+frame[2])/2)-anchor[0],((frame[1]+frame[3])/2)-anchor[1])
            score=distance+leader_length_weight*length+overlap_penalty*overlap+leader_cross_penalty*len(hits)+order*1e-6
            candidate_scores.append((score,order,direction,frame,end,length,overlap,tuple(hits),route_points))
        if candidate_scores:
            score,_,direction,frame,end,length,overlap,hits,route_points=min(candidate_scores,key=lambda row:(row[0],row[1],row[2]))
            if pinned or not overlap:
                geometry=_geometry_frame(frame)
                violations=[]
                if frame[0]<edge_margin or frame[1]<edge_margin or frame[2]>width-edge_margin or frame[3]>height-edge_margin:
                    violations.append('outside_canvas_margin')
                for source_id,obstacle in obstacle_geometries:
                    if geometry.intersects(obstacle):violations.append('obstacle:'+source_id)
                for zone_id,source_id,zone in forbidden_geometries:
                    if geometry.intersects(zone):violations.append('forbidden:'+zone_id+':'+source_id)
                for previous in placed:
                    if geometry.intersects(_geometry_frame(previous.frame)):
                        violations.append('label_overlap:'+previous.label_id)
                if hits:violations.append('leader_crossing:'+','.join(hits))
                if label.leader_anchor is not None and not route_points:
                    violations.append('leader_unroutable_preserved_manual_label')
                item=Placement(label.label_id,label.source_id,direction,(frame[0],frame[1]),frame,
                               label.leader_anchor,end,route_points,score,pinned,tuple(violations))
                placed.append(item)
                if len(item.leader_points)>=2:leaders.append((label.label_id,item.leader_points))
                reports.append((label.label_id,'placed',score,length,overlap,hits,directions,item.violations))
                continue
        reason=('candidate_budget_exhausted' if stopped else
                'all_positions_blocked' if not candidates else 'label_overlap_or_route_conflict')
        unplaced.append((label.label_id,label.source_id,reason))
        reports.append((label.label_id,reason,None,None,None,(),directions))
    # Report actual leader crossings, even when penalties allowed a route through.
    crossing_pairs=[]
    for i,(aid,a) in enumerate(leaders):
        for bid,b in leaders[i+1:]:
            if _crossings(a,((bid,b),)):crossing_pairs.append(tuple(sorted((aid,bid))))
    return LayoutResult(tuple(placed),tuple(unplaced),tuple(sorted(set(crossing_pairs))),
                        tuple(reports),examined,max_candidates,stopped)
