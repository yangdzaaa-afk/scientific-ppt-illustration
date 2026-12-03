# SPDX-License-Identifier: MIT
"""Bounded mesh diagnostics and explicit conservative surface processing.

This module edits indexed surfaces, not solids or scientific data. Open
manifold surfaces are valid. Intersection-free geometry and outward winding
are not inferred by a topology report. Every result keeps source mappings.
"""
from collections import Counter,defaultdict
from dataclasses import asdict,dataclass
from itertools import islice
from math import cos,hypot,isfinite,radians

from spatial_geometry import Mesh


class MeshBudgetError(ValueError):
    """A declared input or work budget was exhausted."""


def _integer(value,label,minimum=1):
    if type(value) is not int or value<minimum:raise ValueError(label+' must be an integer >= '+str(minimum))
    return value


def _number(value,label,minimum=0,maximum=1e9):
    if isinstance(value,bool) or not isinstance(value,(int,float)):
        raise ValueError(label+' must be a finite number')
    try:value=float(value)
    except OverflowError as error:raise ValueError(label+' must be finite') from error
    if not isfinite(value) or not minimum<=value<=maximum:raise ValueError(label+' is outside its finite range')
    return value


@dataclass(frozen=True)
class ProcessingLimits:
    max_vertices: int = 100000
    max_faces: int = 100000
    max_indices: int = 400000
    max_face_vertices: int = 256
    max_work: int = 10000000

    def __post_init__(self):
        for name in self.__dataclass_fields__:_integer(getattr(self,name),name)
        if self.max_face_vertices<3:raise ValueError('max_face_vertices must be >= 3')


class _Work:
    def __init__(self,limit):self.limit=limit;self.used=0
    def spend(self,amount=1):
        self.used+=amount
        if self.used>self.limit:raise MeshBudgetError('mesh processing work budget exhausted')


def _bounded(values,limit,label):
    try:result=tuple(islice(iter(values),limit+1))
    except TypeError as error:raise ValueError(label+' must be a bounded sequence') from error
    if len(result)>limit:raise MeshBudgetError(label+' exceeds input budget')
    return result


@dataclass(frozen=True)
class MeshData:
    """Immutable structural input; unlike Mesh, permits diagnosable defects."""
    vertices: tuple
    faces: tuple
    face_materials: tuple = ()

    def __post_init__(self):
        limits=ProcessingLimits()
        vertices=_bounded(self.vertices,limits.max_vertices,'vertices')
        faces=_bounded(self.faces,limits.max_faces,'faces')
        if not vertices or not faces:raise ValueError('mesh data requires vertices and faces')
        points=[]
        for raw in vertices:
            point=_bounded(raw,3,'vertex')
            if len(point)!=3:raise ValueError('vertex must have three coordinates')
            points.append(tuple(_number(v,'vertex coordinate',-1e9,1e9) for v in point))
        polygons=[];indices=0
        for raw in faces:
            face=_bounded(raw,limits.max_face_vertices,'face')
            indices+=len(face)
            if indices>limits.max_indices:raise MeshBudgetError('indices exceed input budget')
            if len(face)<3 or any(type(i) is not int or not 0<=i<len(points) for i in face):
                raise ValueError('faces require at least three in-range integer indices')
            polygons.append(face)
        materials=_bounded(self.face_materials,len(polygons),'face_materials')
        if not materials:materials=('',)*len(polygons)
        if len(materials)!=len(polygons) or any(not isinstance(m,str) or len(m)>128 for m in materials):
            raise ValueError('face_materials must contain one bounded string per face')
        object.__setattr__(self,'vertices',tuple(points));object.__setattr__(self,'faces',tuple(polygons))
        object.__setattr__(self,'face_materials',materials)

    def to_mesh(self):return Mesh(self.vertices,self.faces)


def _data(value,limits):
    if not isinstance(limits,ProcessingLimits):raise ValueError('limits must be ProcessingLimits')
    if isinstance(value,Mesh):value=MeshData(value.vertices,value.faces)
    if not isinstance(value,MeshData):raise ValueError('input must be Mesh or MeshData')
    if (len(value.vertices)>limits.max_vertices or len(value.faces)>limits.max_faces or
            sum(map(len,value.faces))>limits.max_indices or any(len(f)>limits.max_face_vertices for f in value.faces)):
        raise MeshBudgetError('mesh exceeds declared input/output limits')
    return value


def _sub(a,b):return tuple(x-y for x,y in zip(a,b))
def _dot(a,b):return sum(x*y for x,y in zip(a,b))
def _cross(a,b):return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
def _distance(a,b):return hypot(*_sub(a,b))
def _edges(face):return zip(face,face[1:]+face[:1])


def _normal(vertices,face):
    base=vertices[face[0]]
    vectors=[_cross(_sub(vertices[a],base),_sub(vertices[b],base)) for a,b in zip(face[1:],face[2:])]
    normal=tuple(sum(v[axis] for v in vectors) for axis in range(3))
    length=hypot(*normal)
    return (tuple(v/length for v in normal) if length else (0.,0.,0.)),length/2


def _cycle(face):
    # Booth's minimum cyclic rotation, including defective repeated indices.
    doubled=face+face;n=len(face);i,j,k=0,1,0
    while i<n and j<n and k<n:
        a,b=doubled[i+k],doubled[j+k]
        if a==b:k+=1;continue
        if a>b:
            i=i+k+1
            if i<=j:i=j+1
        else:
            j=j+k+1
            if j<=i:j=i+1
        k=0
    start=min(i,j);return doubled[start:start+n]


def _adjacency(faces,work):
    edges=defaultdict(list)
    for fi,face in enumerate(faces):
        work.spend(len(face))
        for a,b in _edges(face):edges[min(a,b),max(a,b)].append((fi,1 if a<b else -1))
    return edges


def _components(nodes,neighbors,work):
    pending=set(nodes);result=[];seeds=iter(sorted(pending))
    while pending:
        start=next(seed for seed in seeds if seed in pending)
        pending.remove(start);queue=[start];group=[]
        while queue:
            node=queue.pop();group.append(node);work.spend()
            for other in neighbors.get(node,()):
                work.spend()
                if other in pending:pending.remove(other);queue.append(other)
        result.append(tuple(sorted(group)))
    return tuple(result)


@dataclass(frozen=True)
class MeshQualityReport:
    vertex_count: int
    face_count: int
    edge_adjacency: tuple  # (edge, ((face, direction), ...))
    boundary_edges: tuple
    boundary_loops: tuple  # Unoriented indexed loops, no repeated last point.
    unresolved_boundary_edges: tuple
    duplicate_vertex_groups: tuple
    duplicate_face_groups: tuple  # Ignores cyclic start and reversal; material independent.
    coincident_face_groups: tuple  # Same test after exact-coordinate vertex normalization.
    zero_area_faces: tuple
    repeated_index_faces: tuple
    nonplanar_faces: tuple
    nonmanifold_edges: tuple
    nonmanifold_vertices: tuple
    inconsistent_winding_edges: tuple
    connected_components: tuple  # Face components joined through edges.
    unused_vertices: tuple
    euler_characteristic: int
    surface_area: float
    classification: str
    orientation: str
    defects: tuple
    unknown: tuple
    work_used: int

    def record(self):return asdict(self)


def inspect_mesh(mesh,*,limits=ProcessingLimits(),area_epsilon=0):
    """Report indexed topology; never label every open surface an error."""
    data=_data(mesh,limits);epsilon=_number(area_epsilon,'area_epsilon')
    work=_Work(limits.max_work);work.spend(len(data.vertices))
    duplicates=defaultdict(list)
    for i,point in enumerate(data.vertices):duplicates[point].append(i)
    coordinate_rep={index:group[0] for group in duplicates.values() for index in group}
    face_keys=defaultdict(list);coincident_keys=defaultdict(list);normals=[];zero=[];repeated=[];nonplanar=[];area=0
    incidence=defaultdict(set)
    for fi,face in enumerate(data.faces):
        work.spend(len(face)*4)
        face_keys[min(_cycle(face),_cycle(tuple(reversed(face))))].append(fi)
        normalized=tuple(coordinate_rep[i] for i in face)
        coincident_keys[min(_cycle(normalized),_cycle(tuple(reversed(normalized))))].append(fi)
        normal,size=_normal(data.vertices,face);normals.append(normal);area+=size
        if size<=epsilon:zero.append(fi)
        if len(set(face))!=len(face):repeated.append(fi)
        extent=max(1,*(_distance(data.vertices[i],data.vertices[face[0]]) for i in face))
        if any(abs(_dot(normal,_sub(data.vertices[i],data.vertices[face[0]])))>extent*1e-8 for i in face):
            nonplanar.append(fi)
        for vi in face:incidence[vi].add(fi)
    adjacency=_adjacency(data.faces,work);neighbors=defaultdict(set)
    vertex_neighbors=defaultdict(lambda:defaultdict(set));boundary_graph=defaultdict(set)
    boundary=[];nonmanifold=[];inconsistent=[]
    for edge,uses in adjacency.items():
        work.spend(len(uses))
        if len(uses)==1:
            boundary.append(edge);a,b=edge;boundary_graph[a].add(b);boundary_graph[b].add(a)
        elif len(uses)>2:nonmanifold.append(edge)
        elif uses[0][1]==uses[1][1]:inconsistent.append(edge)
        first=uses[0][0]
        for fi,_ in uses[1:]:
            neighbors[first].add(fi);neighbors[fi].add(first)
            for vi in edge:
                vertex_neighbors[vi][first].add(fi);vertex_neighbors[vi][fi].add(first)
    components=_components(range(len(data.faces)),neighbors,work)
    bad_vertices=[]
    for vi,faces in incidence.items():
        fan=_components(faces,vertex_neighbors[vi],work)
        if len(fan)!=1 or len(boundary_graph.get(vi,())) not in (0,2):bad_vertices.append(vi)
    loops=[];unresolved=[]
    for component in _components(boundary_graph,boundary_graph,work):
        if any(v in boundary_graph[v] or len(boundary_graph[v])!=2 for v in component):
            for vertex in component:
                work.spend(len(boundary_graph[vertex]))
                unresolved.extend((vertex,other) for other in boundary_graph[vertex] if vertex<=other)
            continue
        start=min(component);previous=start;current=min(boundary_graph[start]);loop=[start]
        while current!=start:
            work.spend();loop.append(current)
            following=next(v for v in boundary_graph[current] if v!=previous)
            previous,current=current,following
        loops.append(tuple(loop))
    duplicate_vertices=tuple(tuple(v) for v in duplicates.values() if len(v)>1)
    duplicate_faces=tuple(tuple(f) for f in face_keys.values() if len(f)>1)
    coincident_faces=tuple(tuple(f) for f in coincident_keys.values() if len(f)>1)
    defects=tuple(name for name,present in (
        ('duplicate_faces',duplicate_faces),('coincident_faces',coincident_faces),('zero_area_faces',zero),('repeated_indices',repeated),
        ('nonplanar_faces',nonplanar),('nonmanifold_edges',nonmanifold),('nonmanifold_vertices',bad_vertices),
        ('inconsistent_winding',inconsistent)) if present)
    classification='defective' if defects else ('open_manifold' if boundary else 'closed_manifold')
    orientation='unknown_nonmanifold' if nonmanifold or bad_vertices else ('inconsistent' if inconsistent else 'consistent')
    used=set(incidence)
    return MeshQualityReport(len(data.vertices),len(data.faces),tuple((e,tuple(u)) for e,u in sorted(adjacency.items())),
        tuple(sorted(boundary)),tuple(sorted(loops)),tuple(sorted(unresolved)),duplicate_vertices,duplicate_faces,coincident_faces,
        tuple(zero),tuple(repeated),tuple(nonplanar),tuple(sorted(nonmanifold)),tuple(sorted(bad_vertices)),
        tuple(sorted(inconsistent)),components,tuple(i for i in range(len(data.vertices)) if i not in used),
        len(used)-len(adjacency)+len(data.faces),area,classification,orientation,defects,
        ('self_intersection_not_checked','outward_orientation_not_inferred','physical_validity_not_inferred'),work.used)


@dataclass(frozen=True)
class MeshProcessingResult:
    data: MeshData
    vertex_map: tuple  # Original vertex -> result vertex or None.
    face_map: tuple  # Original face -> result face or None.
    removed_vertices: tuple  # (original index, reason)
    removed_faces: tuple
    before: MeshQualityReport
    after: MeshQualityReport
    operation: str
    details: tuple  # Immutable key/value pairs; values are immutable.

    def record(self):
        return {'operation':self.operation,'vertex_map':self.vertex_map,'face_map':self.face_map,
            'removed_vertices':self.removed_vertices,'removed_faces':self.removed_faces,
            'before':self.before.record(),'after':self.after.record(),'details':dict(self.details)}


def _compact(data,faces,materials,representatives,face_sources,removed_v,removed_f,before,operation,details,limits,compact=True):
    used={i for face in faces for i in face}
    kept=sorted(used) if compact else sorted(set(representatives))
    encode={old:new for new,old in enumerate(kept)}
    result=MeshData(tuple(data.vertices[i] for i in kept),tuple(tuple(encode[i] for i in f) for f in faces),tuple(materials))
    _data(result,limits)
    vertex_map=tuple(encode.get(i) for i in representatives)
    face_map=[None]*len(data.faces)
    for new,sources in enumerate(face_sources):
        for old in sources:face_map[old]=new
    removed_v=dict(removed_v)
    for old,new in enumerate(vertex_map):
        if new is None:removed_v.setdefault(old,'unused_vertex')
    return MeshProcessingResult(result,vertex_map,tuple(face_map),tuple(sorted(removed_v.items())),
        tuple(sorted(dict(removed_f).items())),before,inspect_mesh(result,limits=limits),operation,tuple(details))


def clean_mesh(mesh,*,weld_exact=False,remove_duplicate_faces=False,compact_unused=False,
               repair_winding=False,limits=ProcessingLimits()):
    """Exact coordinate weld, same-winding/same-material dedup and compaction.

    Welding is rejected if it degenerates a face or introduces nonmanifold
    topology. Oppositely wound duplicate faces are deliberately not deleted.
    Winding repair is consistency-only, retaining each component's seed face.
    """
    for flag in (weld_exact,remove_duplicate_faces,compact_unused,repair_winding):
        if type(flag) is not bool:raise ValueError('cleanup switches must be bool')
    data=_data(mesh,limits);before=inspect_mesh(data,limits=limits);work=_Work(limits.max_work)
    reps=list(range(len(data.vertices)));removed_v=[];removed_f=[]
    if weld_exact:
        seen={}
        for i,point in enumerate(data.vertices):
            work.spend();reps[i]=seen.setdefault(point,i)
            if reps[i]!=i:removed_v.append((i,'exact_duplicate_vertex'))
    faces=[];materials=[];sources=[];seen={}
    for fi,(face,material) in enumerate(zip(data.faces,data.face_materials)):
        work.spend(len(face));mapped=tuple(reps[i] for i in face)
        if weld_exact and (len(set(mapped))!=len(mapped) or _normal(data.vertices,mapped)[1]==0):
            raise ValueError('exact welding would degenerate a face; cleanup refused')
        key=(_cycle(mapped),material)
        if remove_duplicate_faces and key in seen:
            sources[seen[key]].append(fi);removed_f.append((fi,'same_winding_same_material_duplicate'));continue
        seen[key]=len(faces);faces.append(mapped);materials.append(material);sources.append([fi])
    reversed_faces=[]
    if repair_winding:
        edges=_adjacency(faces,work)
        if any(len(uses)>2 for uses in edges.values()):raise ValueError('winding repair requires manifold edge adjacency')
        graph=defaultdict(list)
        for uses in edges.values():
            if len(uses)==2:
                (a,da),(b,db)=uses;graph[a].append((b,da==db));graph[b].append((a,da==db))
        flips={}
        for seed in range(len(faces)):
            if seed in flips:continue
            flips[seed]=False;queue=[seed]
            while queue:
                a=queue.pop();work.spend()
                for b,toggle in graph[a]:
                    expected=flips[a]^toggle
                    if b in flips and flips[b]!=expected:raise ValueError('surface has incompatible orientation constraints')
                    if b not in flips:flips[b]=expected;queue.append(b)
        for fi,flip in flips.items():
            if flip:faces[fi]=tuple(reversed(faces[fi]));reversed_faces.extend(sources[fi])
    result=_compact(data,faces,materials,reps,sources,removed_v,removed_f,before,'clean',
        (('weld_exact',weld_exact),('reversed_faces',tuple(sorted(reversed_faces))),('work_used',work.used)),limits,compact_unused)
    for field in ('zero_area_faces','repeated_index_faces','nonplanar_faces'):
        allowed={result.face_map[i] for i in getattr(before,field)}
        if not set(getattr(result.after,field))<=allowed:
            raise ValueError('cleanup would introduce '+field+'; result refused')
    allowed={result.vertex_map[i] for i in before.nonmanifold_vertices}
    if not set(result.after.nonmanifold_vertices)<=allowed:
        raise ValueError('cleanup would introduce nonmanifold vertices; result refused')
    for field in ('nonmanifold_edges','inconsistent_winding_edges'):
        allowed={tuple(sorted((result.vertex_map[a],result.vertex_map[b]))) for a,b in getattr(before,field)
                 if result.vertex_map[a] is not None and result.vertex_map[b] is not None}
        if not set(getattr(result.after,field))<=allowed:raise ValueError('cleanup would introduce '+field+'; result refused')
    return result


def _closest_segment(point,a,b):
    edge=_sub(b,a);denominator=_dot(edge,edge)
    t=max(0,min(1,_dot(_sub(point,a),edge)/denominator)) if denominator else 0
    return tuple(x+t*d for x,d in zip(a,edge))


def _inside_triangle(point,triangle,normal,epsilon):
    return all(_dot(_cross(_sub(b,a),_sub(point,a)),normal)>=-epsilon*max(epsilon,_distance(a,b))
               for a,b in zip(triangle,triangle[1:]+triangle[:1]))


def _triangle_collision(a,b,shared=()):
    """Numeric intersection beyond the shared topological vertex/edge.

    Includes coplanar overlap and contacts; no exact-predicate claim. Tiny
    contacts inside the explicitly recorded numeric tolerance are identified
    with the shared simplex, rather than counted as new intersections.
    """
    extent=max(_distance(p,q) for tri in (a,b) for p,q in zip(tri,tri[1:]+tri[:1]))
    epsilon=max(1e-12,extent*1e-10,max(abs(v) for tri in (a,b) for p in tri for v in p)*2e-15)
    if any(max(p[k] for p in a)<min(p[k] for p in b)-epsilon or
           max(p[k] for p in b)<min(p[k] for p in a)-epsilon for k in range(3)):return False
    na,_=_normal(a,(0,1,2));nb,_=_normal(b,(0,1,2))
    da=[_dot(nb,_sub(p,b[0])) for p in a];db=[_dot(na,_sub(p,a[0])) for p in b]
    if (min(da)>epsilon or max(da)<-epsilon or min(db)>epsilon or max(db)<-epsilon):return False
    hits=[]
    for first,second,normal,distances in ((a,b,nb,da),(b,a,na,db)):
        for point,d in zip(first,distances):
            if abs(d)<=epsilon and _inside_triangle(point,second,normal,epsilon):hits.append(point)
        for i in range(3):
            j=(i+1)%3;di,dj=distances[i],distances[j]
            if (di>epsilon and dj<-epsilon) or (di<-epsilon and dj>epsilon):
                t=di/(di-dj);point=tuple(x+t*(y-x) for x,y in zip(first[i],first[j]))
                if _inside_triangle(point,second,normal,epsilon):hits.append(point)
    if max(abs(d) for d in da+db)<=epsilon:
        axis=max(range(3),key=lambda k:abs(na[k]));axes=[k for k in range(3) if k!=axis]
        def cross2(u,v):return u[0]*v[1]-u[1]*v[0]
        for p,q in zip(a,a[1:]+a[:1]):
            u=tuple(q[k]-p[k] for k in axes)
            for r,s in zip(b,b[1:]+b[:1]):
                v=tuple(s[k]-r[k] for k in axes);w=tuple(r[k]-p[k] for k in axes)
                denominator=cross2(u,v)
                if abs(denominator)<=epsilon*max(epsilon,hypot(*u),hypot(*v)):continue
                t=cross2(w,v)/denominator;other=cross2(w,u)/denominator
                if -1e-10<=t<=1+1e-10 and -1e-10<=other<=1+1e-10:
                    hits.append(tuple(x+t*(y-x) for x,y in zip(p,q)))
    for point in hits:
        if not shared:return True
        distance=(_distance(point,shared[0]) if len(shared)==1 else
                  _distance(point,_closest_segment(point,shared[0],shared[1])))
        if distance>epsilon*4:return True
    return False


def _protected(data,edges,sharp_angle):
    normals=[_normal(data.vertices,face)[0] for face in data.faces]
    boundary=set();sharp=set();material=set();threshold=cos(radians(sharp_angle))
    for edge,uses in edges.items():
        if len(uses)==1:boundary.update(edge)
        elif len(uses)==2:
            a,b=(row[0] for row in uses)
            if _dot(normals[a],normals[b])<=threshold:sharp.update(edge)
            if data.face_materials[a]!=data.face_materials[b]:material.update(edge)
    return boundary,sharp,material


def simplify_mesh(mesh,*,target_faces,max_error,sharp_angle_degrees=35,
                  max_normal_change_degrees=35,min_area_ratio=.01,
                  protected_vertices=(),max_attempts=10000,limits=ProcessingLimits()):
    """Endpoint edge collapse with locked features, link and collision checks.

    The error constraint enumerates displacement of every original vertex to
    its retained representative, including accumulated collapses. This is a
    vertex-correspondence bound, not a global surface Hausdorff bound. All
    original boundary/sharp/material vertices remain fixed. Only interior
    manifold triangle edges between unlocked vertices are candidates.
    """
    data=_data(mesh,limits);before=inspect_mesh(data,limits=limits);_require_processable(data,before,True)
    target=_integer(target_faces,'target_faces');error=_number(max_error,'max_error')
    sharp=_number(sharp_angle_degrees,'sharp_angle_degrees',0,180)
    angle=_number(max_normal_change_degrees,'max_normal_change_degrees',0,89)
    ratio=_number(min_area_ratio,'min_area_ratio',1e-8,1);_integer(max_attempts,'max_attempts')
    work=_Work(limits.max_work);edges=_adjacency(data.faces,work)
    protected=_bounded(protected_vertices,len(data.vertices),'protected_vertices')
    if any(type(i) is not int or not 0<=i<len(data.vertices) for i in protected):
        raise ValueError('protected_vertices must be in-range integer indices')
    if set(protected)&set(before.unused_vertices):
        raise ValueError('protected_vertices must reference vertices used by faces')
    boundary,creases,materials=_protected(data,edges,sharp);locked=boundary|creases|materials|set(protected)
    original_normals=[_normal(data.vertices,f) for f in data.faces];threshold=cos(radians(angle))
    faces=list(data.faces);tags=list(data.face_materials);sources=list(range(len(faces)))
    groups={i:{i} for i in range(len(data.vertices))};representatives=list(range(len(data.vertices)))
    removed=[];collapses=[];rejections=Counter();attempts=0;reason='target_reached'
    try:
        while len(faces)>target:
            edges=_adjacency(faces,work);neighbors=defaultdict(set)
            for a,b in edges:neighbors[a].add(b);neighbors[b].add(a)
            candidates=sorted((_distance(data.vertices[a],data.vertices[b]),a,b) for (a,b),uses in edges.items()
                              if len(uses)==2 and a not in locked and b not in locked)
            work.spend(len(edges));accepted=False
            for _,a,b in candidates:
                opposite={v for fi,_ in edges[a,b] for v in faces[fi] if v not in (a,b)}
                if neighbors[a]&neighbors[b]!=opposite:
                    rejections['link_condition']+=1;continue
                for keep,drop in ((a,b),(b,a)):
                    if attempts>=max_attempts:reason='attempt_budget';break
                    attempts+=1;work.spend(len(groups[keep])+len(groups[drop]))
                    if any(_distance(data.vertices[old],data.vertices[keep])>error for old in groups[keep]|groups[drop]):
                        rejections['vertex_error']+=1;continue
                    trial=[];trial_tags=[];trial_sources=[];changed=[];deleted=[];keys=set();bad=None
                    for fi,face in enumerate(faces):
                        work.spend()
                        if keep in face and drop in face:deleted.append(sources[fi]);continue
                        new=tuple(keep if v==drop else v for v in face)
                        key=tuple(sorted(new))
                        if key in keys:bad='duplicate_face';break
                        keys.add(key)
                        if new!=face:
                            normal,area=_normal(data.vertices,new);old_normal,old_area=original_normals[sources[fi]]
                            if area<old_area*ratio or area==0:bad='small_or_degenerate_face';break
                            if _dot(normal,old_normal)<threshold:bad='normal_change_or_flip';break
                            changed.append(len(trial))
                        trial.append(new);trial_tags.append(tags[fi]);trial_sources.append(sources[fi])
                    if bad:rejections[bad]+=1;continue
                    changed_set=set(changed)
                    boxes=[tuple((min(data.vertices[v][axis] for v in face),max(data.vertices[v][axis] for v in face))
                                 for axis in range(3)) for face in trial]
                    for i in changed:
                        first=tuple(data.vertices[v] for v in trial[i])
                        for j,face in enumerate(trial):
                            if j==i or j in changed_set and j<i:continue
                            work.spend()
                            if any(boxes[i][axis][1]<boxes[j][axis][0] or boxes[j][axis][1]<boxes[i][axis][0]
                                   for axis in range(3)):continue
                            shared=tuple(data.vertices[v] for v in sorted(set(trial[i])&set(face)))
                            if _triangle_collision(first,tuple(data.vertices[v] for v in face),shared):
                                bad='new_intersection_or_contact';break
                        if bad:break
                    if bad:rejections[bad]+=1;continue
                    faces,tags,sources=trial,trial_tags,trial_sources
                    for old in groups[drop]:representatives[old]=keep
                    groups[keep].update(groups.pop(drop));removed.extend((fi,'edge_collapse') for fi in deleted)
                    collapses.append((keep,drop));accepted=True;break
                if accepted or reason=='attempt_budget':break
            if not accepted:
                if reason!='attempt_budget':reason='no_safe_candidate'
                break
    except MeshBudgetError:reason='work_budget'
    reached=len(faces)<=target
    if reached:reason='target_reached'
    displacement=max((_distance(data.vertices[old],data.vertices[rep]) for old,rep in enumerate(representatives)),default=0)
    result=_compact(data,faces,tags,representatives,[(i,) for i in sources],
        [(drop,'edge_collapse_to_retained_vertex') for _,drop in collapses],removed,before,'simplify',
        (('target_faces',target),('target_reached',reached),('stop_reason',reason),('attempts',attempts),
         ('collapses',tuple(collapses)),('rejections',tuple(sorted(rejections.items()))),
         ('max_vertex_displacement',displacement),('max_error',error),
         ('error_definition','all_original_vertex_correspondences_not_surface_Hausdorff'),
         ('locked_boundary_vertices',tuple(sorted(boundary))),('locked_sharp_vertices',tuple(sorted(creases))),
         ('locked_material_vertices',tuple(sorted(materials))),('locked_explicit_vertices',tuple(sorted(set(protected)))),
         ('work_used',min(work.used,work.limit)),
         ('collision_checks','affected_triangle_pairs_each_accepted_step_numeric_predicates')),
        limits)
    if (result.after.defects or result.after.euler_characteristic!=before.euler_characteristic or
            len(result.after.boundary_loops)!=len(before.boundary_loops) or
            len(result.after.connected_components)!=len(before.connected_components)):
        raise ValueError('simplification violated topology invariants; result refused')
    return result


def _triangles(data,work):
    result=[]
    for face in data.faces:
        work.spend(len(face)*len(face))
        normal,_=_normal(data.vertices,face)
        extent=max(_distance(data.vertices[v],data.vertices[face[0]]) for v in face)
        # Fan triangulation is only valid for convex planar polygons.
        if any(_dot(_cross(_sub(data.vertices[b],data.vertices[a]),_sub(data.vertices[v],data.vertices[a])),normal)
               <-1e-12*extent*_distance(data.vertices[a],data.vertices[b])
               for a,b in _edges(face) for v in face):
            raise ValueError('error measurement requires triangles or convex planar polygons')
        for a,b in zip(face[1:],face[2:]):
            triangle=tuple(data.vertices[i] for i in (face[0],a,b))
            n,area=_normal(triangle,(0,1,2))
            if area:result.append((triangle,n))
    return result


def _closest_triangle(point,triangle,normal):
    signed=_dot(normal,_sub(point,triangle[0]))
    projected=tuple(x-signed*n for x,n in zip(point,normal))
    if _inside_triangle(projected,triangle,normal,0):return projected
    candidates=[_closest_segment(point,a,b) for a,b in zip(triangle,triangle[1:]+triangle[:1])]
    return min(candidates,key=lambda p:_distance(point,p))


def _sample(values,limit):
    if len(values)<=limit:return values
    if limit==1:return [values[len(values)//2]]
    return [values[round(i*(len(values)-1)/(limit-1))] for i in range(limit)]


def _outline(data,camera):
    work=_Work(ProcessingLimits().max_work);edges=_adjacency(data.faces,work);facing=[]
    for face in data.faces:
        normal,_=_normal(data.vertices,face);direction=camera.view_direction
        if camera.projection=='perspective':
            center=tuple(sum(data.vertices[v][axis]/len(face) for v in face) for axis in range(3))
            direction=_sub(tuple(v*camera.focal_distance for v in direction),center)
        facing.append(_dot(normal,direction)>0)
    segments=[];omitted=0
    for (a,b),uses in edges.items():
        if len(uses)==1 or len(uses)==2 and facing[uses[0][0]]!=facing[uses[1][0]]:
            pa,pb=camera.project(data.vertices[a]),camera.project(data.vertices[b])
            if pa is None or pb is None:omitted+=1;continue
            segments.append((pa[:2],pb[:2]))
    return segments,omitted


@dataclass(frozen=True)
class MeshErrorMeasurement:
    method: str
    source_samples: int
    result_samples: int
    max_distance_3d_measured: float
    max_outline_px_measured: object
    outline_samples: int
    omitted_clipped_outline_edges: int
    distance_tests: int
    preparation_work_used: int
    limitations: tuple

    def record(self):return asdict(self)


def measure_mesh_error(before,after,*,camera=None,max_samples=300,max_tests=1000000,
                       limits=ProcessingLimits()):
    """Deterministic bidirectional sampled distance; not a Hausdorff bound.

    Surface samples are used vertices and face centroids. Optional projected
    outline samples are edge endpoints/midpoints of boundary/silhouette edges.
    Clipped outline edges are reported and the outline metric withheld.
    """
    a,b=_data(before,limits),_data(after,limits)
    for data in (a,b):_require_processable(data,inspect_mesh(data,limits=limits))
    _integer(max_samples,'max_samples');_integer(max_tests,'max_tests')
    if camera is not None:
        from spatial_geometry import Camera
        if not isinstance(camera,Camera):raise ValueError('camera must be Camera')
    preparation=_Work(limits.max_work)
    triangles_a,triangles_b=_triangles(a,preparation),_triangles(b,preparation)
    per_direction=min(max_samples,max_tests//(len(triangles_a)+len(triangles_b)))
    if per_direction<1:raise MeshBudgetError('distance test budget cannot measure both directions')
    samples=[];maximum=0;tests=0
    for source,targets in ((a,triangles_b),(b,triangles_a)):
        used=sorted({i for face in source.faces for i in face})
        points=[source.vertices[i] for i in used]
        points.extend(tuple(sum(source.vertices[i][axis]/len(face) for i in face) for axis in range(3)) for face in source.faces)
        points=_sample(points,per_direction);samples.append(len(points))
        for point in points:
            distance=min(_distance(point,_closest_triangle(point,tri,normal)) for tri,normal in targets)
            tests+=len(targets);maximum=max(maximum,distance)
    outline=None;outline_samples=omitted=0
    if camera is not None:
        first,omitted_a=_outline(a,camera);second,omitted_b=_outline(b,camera);omitted=omitted_a+omitted_b
        remaining=max_tests-tests
        count=min(max_samples,remaining//max(1,len(first)+len(second)))
        if first and second and not omitted and count>=1:
            outline=0
            for source,targets in ((first,second),(second,first)):
                points=[point for p,q in source for point in (p,q,tuple((x+y)/2 for x,y in zip(p,q)))]
                points=_sample(points,count);outline_samples+=len(points)
                for point in points:
                    outline=max(outline,min(_distance(point,_closest_segment(point,p,q)) for p,q in targets))
                    tests+=len(targets)
    return MeshErrorMeasurement('measured_bidirectional_vertices_and_face_centroids',samples[0],samples[1],maximum,
        outline,outline_samples,omitted,tests,preparation.used,
        ('not_a_global_Hausdorff_bound','sampling_can_miss_unsampled_features',
         'outline_is_a_projected_edge_sample_metric_not_a_pixel_render_comparison',
         'outline_candidates_are_not_filtered_for_occlusion',
         'self_intersection_and_scientific_validity_not_certified'))


@dataclass(frozen=True)
class MeshPipelineResult:
    data: MeshData
    stages: tuple
    before: MeshQualityReport
    after: MeshQualityReport
    vertex_map: tuple
    face_map: tuple

    def record(self):
        return {'before':self.before.record(),'after':self.after.record(),
            'vertex_map':self.vertex_map,'face_map':self.face_map,
            'stages':[stage.record() for stage in self.stages]}


def process_mesh(mesh,*,clean=None,simplify=None,merge_coplanar=None,limits=ProcessingLimits()):
    """Fixed explicit stages: clean -> simplify -> merge; no automatic repair.

    A work budget applies to each stage and each before/after inspection.
    There are at most three stages; all indices/material labels stay bounded.
    """
    data=_data(mesh,limits);before=inspect_mesh(data,limits=limits)
    vertices=tuple(range(len(data.vertices)));faces=tuple(range(len(data.faces)));stages=[]
    for options,operation in ((clean,clean_mesh),(simplify,simplify_mesh),(merge_coplanar,merge_coplanar_faces)):
        if options is None:continue
        if not isinstance(options,dict):raise ValueError('processing options must be dictionaries')
        if operation is simplify_mesh and 'protected_vertices' in options:
            protected=_bounded(options['protected_vertices'],len(vertices),'protected_vertices')
            if any(type(i) is not int or not 0<=i<len(vertices) for i in protected):
                raise ValueError('protected_vertices must be in-range source integer indices')
            mapped=tuple(vertices[i] for i in protected)
            if any(i is None for i in mapped):raise ValueError('protected vertex was removed by cleanup')
            options={**options,'protected_vertices':tuple(sorted(set(mapped)))}
        try:result=operation(data,limits=limits,**options)
        except TypeError as error:raise ValueError('unknown or missing mesh processing option') from error
        vertices=tuple(None if i is None else result.vertex_map[i] for i in vertices)
        faces=tuple(None if i is None else result.face_map[i] for i in faces)
        data=result.data;stages.append(result)
    return MeshPipelineResult(data,tuple(stages),before,inspect_mesh(data,limits=limits),vertices,faces)


def _require_processable(data,report,triangles=False):
    if report.defects or report.duplicate_vertex_groups:
        raise ValueError('processing requires a clean consistently wound manifold surface; inspect/clean first')
    if triangles and any(len(face)!=3 for face in data.faces):
        raise ValueError('edge-collapse simplification requires explicit triangles')


def _convex_boundary(vertices,first,second,normal,work):
    uses=Counter(_edges(first));uses.update(_edges(second))
    shared=[edge for edge in uses if (edge[1],edge[0]) in uses]
    if len(shared)!=2:return None
    outgoing={};incoming={}
    for (a,b),count in uses.items():
        if (b,a) in uses:continue
        if count!=1 or a in outgoing or b in incoming:return None
        outgoing[a]=b;incoming[b]=a
    if not outgoing or set(outgoing)!=set(incoming):return None
    start=min(outgoing);loop=[];current=start
    for _ in range(len(outgoing)):
        loop.append(current);current=outgoing[current]
    if current!=start or len(set(loop))!=len(outgoing):return None
    extent=max(_distance(vertices[vi],vertices[loop[0]]) for vi in loop)
    for a,b in _edges(tuple(loop)):
        edge=_sub(vertices[b],vertices[a])
        for vi in loop:
            work.spend()
            if _dot(_cross(edge,_sub(vertices[vi],vertices[a])),normal)<-1e-12*extent*hypot(*edge):
                return None
    # Canvas Mesh uses its first three vertices to establish the face plane.
    for start in range(len(loop)):
        rotated=tuple(loop[start:]+loop[:start])
        if _normal(vertices,rotated[:3])[1]>5e-13:return rotated
    return None


def merge_coplanar_faces(mesh,*,plane_tolerance=1e-10,normal_tolerance_degrees=1e-6,
                         max_merges=100000,limits=ProcessingLimits()):
    """Merge only one-edge adjacent, same-material convex coplanar patches.

    Boundary vertices remain, including collinear points. Concave patches,
    holes, material seams and ambiguous unions are left as separate faces.
    """
    data=_data(mesh,limits);before=inspect_mesh(data,limits=limits)
    _require_processable(data,before)
    tolerance=_number(plane_tolerance,'plane_tolerance',0,1e-4)
    angle=_number(normal_tolerance_degrees,'normal_tolerance_degrees',0,.01)
    _integer(max_merges,'max_merges');threshold=cos(radians(angle));work=_Work(limits.max_work)
    faces=list(data.faces);materials=list(data.face_materials);sources=[(i,) for i in range(len(faces))]
    merged=[];rejected=Counter();reason='no_safe_coplanar_pair'
    try:
        while len(merged)<max_merges:
            edges=_adjacency(faces,work);did_merge=False
            normals=[_normal(data.vertices,face)[0] for face in faces];work.spend(sum(map(len,faces)))
            for edge,uses in sorted(edges.items()):
                if len(uses)!=2:continue
                work.spend();a,b=(use[0] for use in uses)
                if materials[a]!=materials[b]:rejected['material_boundary']+=1;continue
                if _dot(normals[a],normals[b])<threshold:rejected['normal_difference']+=1;continue
                base=data.vertices[faces[a][0]]
                if any(abs(_dot(normals[a],_sub(data.vertices[v],base)))>tolerance for v in faces[a]+faces[b]):
                    rejected['plane_distance']+=1;continue
                polygon=_convex_boundary(data.vertices,faces[a],faces[b],normals[a],work)
                if polygon is None:rejected['nonconvex_or_ambiguous_union']+=1;continue
                if len(polygon)>limits.max_face_vertices:rejected['face_vertex_budget']+=1;continue
                merged.append((sources[a],sources[b]));faces[a]=polygon;sources[a]=tuple(sorted(sources[a]+sources[b]))
                del faces[b];del sources[b];del materials[b];did_merge=True;break
            if not did_merge:break
        else:reason='merge_budget'
    except MeshBudgetError:reason='work_budget'
    removed=[(old,'coplanar_merge') for group in sources for old in group[1:]]
    result=_compact(data,faces,materials,range(len(data.vertices)),sources,(),removed,before,'merge_coplanar',
        (('merges',tuple(merged)),('stop_reason',reason),('rejections',tuple(sorted(rejected.items()))),
         ('plane_tolerance',tolerance),('work_used',min(work.used,work.limit))),limits)
    if (result.after.defects or result.after.euler_characteristic!=before.euler_characteristic or
            len(result.after.boundary_loops)!=len(before.boundary_loops) or
            len(result.after.connected_components)!=len(before.connected_components)):
        raise ValueError('coplanar merge violated topology invariants; result refused')
    return result
