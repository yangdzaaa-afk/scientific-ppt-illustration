# SPDX-License-Identifier: MIT
"""Opt-in orthographic opaque surface visibility and hidden-line removal.

Convex planar faces carry affine camera depth. Pair overlaps are split by
depth equality, then subtracted per source face. This is a fixed-view surface
pipeline, not solid CSG, transparency or a general exact-predicate renderer.
Shapely is optional and is imported only when preparing visibility.
"""
from collections import defaultdict
from dataclasses import asdict,dataclass
from itertools import islice
from math import cos,hypot,isfinite,radians,nextafter,inf

from spatial_geometry import (Camera,MeshLayer,PreparedMeshScene,_scene_budget,
    _scene_name,_scene_rgb,_scene_emu,_scene_unit,_vector,_subtract,_cross,_dot)


class VisibilityError(ValueError):pass
class VisibilityAmbiguity(VisibilityError):pass
class VisibilityBudgetError(VisibilityError):pass


@dataclass(frozen=True)
class VisibilityBudget:
    max_layers: int = 32
    max_faces: int = 512
    max_vertices: int = 10000
    max_indices: int = 20000
    max_face_vertices: int = 128
    max_pair_tests: int = 200000
    max_collision_tests: int = 200000
    max_edge_face_tests: int = 500000
    max_work_vertices: int = 500000
    max_output_vertices: int = 20000
    max_shapes: int = 5000
    max_path_commands: int = 20000

    def __post_init__(self):
        for name in self.__dataclass_fields__:_scene_budget(getattr(self,name),name)
        if self.max_face_vertices<3:raise ValueError('max_face_vertices must be >=3')


@dataclass(frozen=True)
class VisibilityTolerance:
    depth: float = 1e-8  # Camera/model units, before screen scale.
    area_px2: float = 1e-9
    normal: float = 1e-10
    min_feature_px: float = .001
    overlay_grid_px: float = 1e-7

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value) or value<=0:
                raise ValueError('visibility tolerances must be finite positive numbers')
        if self.overlay_grid_px>self.min_feature_px/10:
            raise ValueError('overlay_grid_px must be <= min_feature_px / 10')


@dataclass(frozen=True)
class VisibilityIndexBudget:
    """Low-level Python execution caps; no Scene IR schema expansion.

    Work units are conservative structural visits/sort charges, not CPU
    instructions. Storage slots count coordinates/references/indices; they
    are an auditable estimate, never process RSS or exact allocated bytes.
    """
    max_entries: int = 40000
    max_build_work: int = 5000000
    max_query_work: int = 50000000
    max_candidates: int = 2000000
    max_storage_slots: int = 2000000

    def __post_init__(self):
        for key in self.__dataclass_fields__:
            value=getattr(self,key)
            if type(value) is not int or not 1<=value<=getattr(type(self),key):
                raise ValueError(key+' must be a positive integer no greater than the default cap')


class _Execution:
    def __init__(self,mode,budget):
        self.mode=mode;self.budget=budget;self.counts=defaultdict(int);self.live_slots=0
    def add(self,key,value=1):self.counts[key]+=value
    def charge(self,key,value=1):
        self.add('index_'+key,value)
        if self.counts['index_'+key]>getattr(self.budget,'max_'+key):
            raise VisibilityBudgetError('visibility index '+key+' budget exceeded')
    def storage(self,change):
        self.live_slots+=change
        self.counts['index_peak_storage_slots']=max(self.counts['index_peak_storage_slots'],self.live_slots)
        if self.live_slots>self.budget.max_storage_slots:
            raise VisibilityBudgetError('visibility index storage_slots budget exceeded')
    def record(self):
        return (('mode',self.mode),('budget',tuple(asdict(self.budget).items())),
                ('counts',tuple(sorted(self.counts.items()))))


def _box(points):
    dimension=len(points[0])
    return tuple(min(point[k] for point in points) for k in range(dimension))+tuple(
        max(point[k] for point in points) for k in range(dimension))


def _boxes_overlap(a,b):
    d=len(a)//2
    return all(a[k]<=b[k+d] and b[k]<=a[k+d] for k in range(d))


class _AABBIndex:
    """Median split AABB tree; inclusive queries return unique sorted IDs.

    No backend tree order, callback or unbounded all-pair materialization.
    Each query stores at most one candidate per input entry. Build, traversal,
    sorts, candidates and live structural slots have independent finite caps.
    """
    def __init__(self,boxes,execution):
        self.execution=execution;self.nodes=[];self.slots=0
        # Bound ingestion before materializing even a caller-supplied generator.
        incoming=[]
        for box in boxes:
            execution.charge('entries');self._store(1);incoming.append(box)
        self._store(len(incoming));self.boxes=tuple(incoming)
        execution.counts['index_peak_entries']=max(execution.counts['index_peak_entries'],len(self.boxes))
        if not self.boxes:self.root=None;return
        dimension=len(self.boxes[0])//2;self.dimension=dimension
        execution.charge('build_work',len(self.boxes)*(2*dimension+1))
        if dimension not in (2,3) or any(len(b)!=2*dimension or
            any(type(v) not in (int,float) or not isfinite(v) for v in b) or
            any(b[k]>b[k+dimension] for k in range(dimension)) for b in self.boxes):
            raise ValueError('index boxes must have finite ordered 2D/3D bounds')
        # Reserved structural envelope: box coordinates, <=2n tree nodes,
        # leaves, recursive ID slices, keyed-sort scratch, query stack/list
        # and returned tuple. Coordinates/references are units, not bytes.
        # Keep this reservation live through queries so returned IDs remain
        # accounted while callers accumulate their own ordered candidates.
        self._store(len(self.boxes)*(6*dimension+30))
        self.root=self._build(list(range(len(self.boxes))))
    def _store(self,count):self.execution.storage(count);self.slots+=count
    def _build(self,ids):
        e=self.execution;d=self.dimension;n=len(ids)
        e.charge('build_work',n*(2*d+3+n.bit_length()))
        bounds=tuple(min(self.boxes[i][k] for i in ids) for k in range(d))+tuple(
            max(self.boxes[i][k+d] for i in ids) for k in range(d))
        index=len(self.nodes);self.nodes.append(None);e.add('index_built_nodes')
        if n<=8:
            leaf=tuple(sorted(ids));self.nodes[index]=(bounds,None,None,leaf)
        else:
            axis=max(range(d),key=lambda k:(bounds[k+d]-bounds[k],-k))
            ids.sort(key=lambda i:(self.boxes[i][axis]+self.boxes[i][axis+d],i))
            middle=n//2;left=self._build(ids[:middle]);right=self._build(ids[middle:])
            self.nodes[index]=(bounds,left,right,())
        return index
    def query(self,bounds):
        if self.root is None:return ()
        if (len(bounds)!=2*self.dimension or any(type(v) not in (int,float) or not isfinite(v) for v in bounds)
                or any(bounds[k]>bounds[k+self.dimension] for k in range(self.dimension))):
            raise ValueError('query bounds must be finite and ordered')
        e=self.execution;stack=[self.root];result=[]
        while stack:
            node=stack.pop();e.charge('query_work');e.add('index_query_node_visits')
            box,left,right,leaf=self.nodes[node]
            if not _boxes_overlap(box,bounds):continue
            if leaf:
                for i in leaf:
                    e.charge('query_work')
                    e.add('index_query_entry_visits')
                    if _boxes_overlap(self.boxes[i],bounds):
                        e.charge('candidates');result.append(i)
                        e.counts['index_peak_query_candidates']=max(e.counts['index_peak_query_candidates'],len(result))
            else:stack.extend((right,left))
        e.charge('query_work',len(result)*(1+len(result).bit_length()))
        result.sort()
        return tuple(result)
    def close(self):
        self.execution.storage(-self.slots);self.slots=0


def _collision_expansion(vertices,triangles):
    """Layer-global upper bound of the unchanged pair-specific epsilon.

    Each pair's largest edge/absolute coordinate is no larger than these
    maxima. Outward nextafter prevents an inward rounded AABB boundary.
    Only the index boxes expand; narrow predicates keep their original eps.
    """
    extent=max((hypot(*_subtract(vertices[a],vertices[b])) for face in triangles for tri in face
                for a,b in zip(tri,tri[1:]+tri[:1])),default=0.)
    largest=max((abs(v) for point in vertices for v in point),default=0.)
    return max(1e-12,extent*1e-10,largest*2e-15)


def _expanded(box,epsilon):
    d=len(box)//2
    return tuple(nextafter(v-epsilon,-inf) for v in box[:d])+tuple(nextafter(v+epsilon,inf) for v in box[d:])


class _Counter:
    def __init__(self,budget,execution=None):
        self.budget=budget;self.counts=defaultdict(int)
        self.execution=execution or _Execution('brute_force',VisibilityIndexBudget())
    def use(self,key,count=1):
        if not count:return  # Preserve absent zero-count keys in old records.
        self.counts[key]+=count
        if self.counts[key]>getattr(self.budget,'max_'+key):
            raise VisibilityBudgetError('visibility '+key+' budget exceeded')


@dataclass(frozen=True)
class ProjectedFace:
    source: tuple  # (layer name, original face index)
    vertex_indices: tuple
    points: tuple  # Local screen px, camera.origin excluded.
    depth_origin: tuple  # (local screen x,y,camera depth)
    depth_gradient: tuple
    normal: tuple  # World normal, same Lambert convention as spatial_geometry.
    fill: str
    front_facing: bool
    clipped: bool

    def depth_at(self,x,y):
        ox,oy,z=self.depth_origin;a,b=self.depth_gradient
        return z+a*(x-ox)+b*(y-oy)


@dataclass(frozen=True)
class DepthEvidence:
    a: tuple
    b: tuple
    overlap_area_px2: float
    b_minus_a_range: tuple
    relation: str
    tolerance: float


@dataclass(frozen=True)
class AxisSupportingPlane:
    plane_source: tuple
    axis: str
    coordinate: float
    other_vertex_sides: tuple
    front_source: tuple


@dataclass(frozen=True)
class SourcePlaneDepthEvidence(DepthEvidence):
    """Snapped crossing disproved on the unsnapped source overlap."""
    source_b_minus_a_range: tuple
    source_overlap_area_px2: float
    supporting_planes: tuple
    contrary_vertex_distances_px: tuple


@dataclass(frozen=True)
class VisibleFaceRegion:
    source: tuple
    polygons: tuple  # Final page (shell, holes), one compound shape/source.
    native_polygons: tuple  # Exact reconstructed Canvas local-grid/EMU mapping.
    commands: tuple
    bounds: tuple
    normal: tuple
    fill: str
    area_px2: float
    native_area_px2: float
    quantization_max_displacement_px: float
    boundary_displacement_measured_px: float
    geometry_edge_length_px: float
    clipping_edge_length_px: float
    occlusion_cut_length_px: float


@dataclass(frozen=True)
class VisibleEdge:
    source: tuple  # (layer name, vertex index a, vertex index b)
    incident_faces: tuple
    categories: tuple  # geometry_edge plus boundary/crease/silhouette/flat_internal.
    start: tuple
    end: tuple
    depth_range: tuple
    visible_intervals: tuple
    hidden_intervals: tuple
    commands: tuple
    native_segments: tuple
    quantization_max_displacement_px: float
    unresolved_numeric_contact_length_px: float = 0.


@dataclass(frozen=True)
class VisibleBoundary:
    sources: tuple
    kind: str  # depth_occlusion_cut or depth_slab_clip; never geometry_edge.
    role: str  # effective_silhouette or visible_surface_partition.
    segments: tuple
    commands: tuple
    native_segments: tuple
    quantization_max_displacement_px: float


@dataclass(frozen=True)
class PreparedOpaqueScene(PreparedMeshScene):
    projected_faces: tuple = ()
    visible_regions: tuple = ()
    edges: tuple = ()
    depth_evidence: tuple = ()
    statistics: tuple = ()
    edge_color: str = '344B58'
    edge_width: float = .6
    origin: tuple = (0,0)
    tolerances: VisibilityTolerance = VisibilityTolerance()
    depth_clip: object = None
    generated_boundaries: tuple = ()
    outline_polygons: tuple = ()

    @property
    def shape_count(self):return 1+len(self.visible_regions)+sum(bool(edge.commands) for edge in self.edges)+len(self.generated_boundaries)

    @property
    def path_commands(self):return super().path_commands+sum(len(edge.commands) for edge in self.edges)+sum(len(b.commands) for b in self.generated_boundaries)

    def record(self):
        return {'protocol':'orthographic_affine_depth_v1','origin':self.origin,'depth_clip':self.depth_clip,
            'tolerances':asdict(self.tolerances),'statistics':dict(self.statistics),
            'projected_faces':[asdict(face) for face in self.projected_faces],
            'visible_regions':[asdict(region) for region in self.visible_regions],
            'edges':[asdict(edge) for edge in self.edges],
            'generated_boundaries':[asdict(boundary) for boundary in self.generated_boundaries],
            'effective_outline_polygons':self.outline_polygons,
            'depth_evidence':[asdict(item) for item in self.depth_evidence],
            'shape_count':self.shape_count,'path_commands':self.path_commands,
            'limitations':('orthographic_only','opaque_RGB_only','numeric_predicates_not_exact',
                'same_layer_intersections_rejected','coplanar_positive_area_overlap_rejected',
                'material_boundaries_between_layers_remain_source_boundaries',
                'zero_width_visibility_strokes_do_not_certify_full_stroke_envelope',
                'native_shared_boundary_microseams_require_actual_render_check')}


def _backend():
    try:
        from shapely.geometry import Polygon,LineString,MultiPolygon,GeometryCollection
        from shapely.ops import unary_union
    except ImportError as error:
        raise VisibilityError('opaque visibility requires the optional Shapely geometry environment') from error
    return Polygon,LineString,MultiPolygon,GeometryCollection,unary_union


def _bounded(values,limit,label):
    try:result=tuple(islice(iter(values),limit+1))
    except TypeError as error:raise VisibilityError(label+' must be a bounded iterable') from error
    if len(result)>limit:raise VisibilityBudgetError(label+' exceeds input budget')
    return result


def _area(points):
    base=points[0];local=[(x-base[0],y-base[1]) for x,y in points]
    return sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(local,local[1:]+local[:1]))/2


def _clip(points,values):
    """Convex polygon half-plane clip; equality boundary retained on both sides."""
    result=[]
    for a,b,da,db in zip(points,points[1:]+points[:1],values,values[1:]+values[:1]):
        if da>=0:result.append(a)
        if (da>=0)!=(db>=0):
            t=da/(da-db);result.append(tuple(x+t*(y-x) for x,y in zip(a,b)))
    # Exact duplicate vertices are representational, no tolerance repair.
    clean=[]
    for point in result:
        if not clean or point!=clean[-1]:clean.append(point)
    if len(clean)>1 and clean[0]==clean[-1]:clean.pop()
    return tuple(clean)


def _geometries(geometry,dimension):
    if geometry.is_empty:return ()
    if dimension==2 and geometry.geom_type=='Polygon':return (geometry,)
    if dimension==1 and geometry.geom_type in ('LineString','LinearRing'):return (geometry,)
    if hasattr(geometry,'geoms'):
        return tuple(item for part in geometry.geoms for item in _geometries(part,dimension))
    return ()  # Points/lines are contacts, not area occluders.


def _charge(geometry,counter):
    count=0
    for polygon in _geometries(geometry,2):
        count+=len(polygon.exterior.coords)+sum(len(hole.coords) for hole in polygon.interiors)
    for line in _geometries(geometry,1):count+=len(line.coords)
    counter.use('work_vertices',count)


def _normal(vertices,face):
    u=_subtract(vertices[face[1]],vertices[face[0]]);v=_subtract(vertices[face[2]],vertices[face[0]])
    return _scene_unit(_cross(_scene_unit(u),_scene_unit(v)))


def _convex(vertices,face,normal,tolerance):
    extent=max(hypot(*_subtract(vertices[v],vertices[face[0]])) for v in face)
    for a,b in zip(face,face[1:]+face[:1]):
        edge=_subtract(vertices[b],vertices[a])
        for index in face:
            if _dot(_cross(edge,_subtract(vertices[index],vertices[a])),normal)<-tolerance*extent*extent:
                raise VisibilityError('visibility supports only reliably convex planar faces')


def _collision_candidates(triangles,vertices,counter):
    e=counter.execution;sizes=tuple(map(len,triangles));total=sum(sizes)
    logical=(total*total-sum(n*n for n in sizes))//2
    counter.use('collision_tests',logical)
    if e.mode=='brute_force':
        for i in range(len(triangles)):
            for j in range(i):
                for ta in triangles[i]:
                    for tb in triangles[j]:
                        e.add('collision_candidate_visits');yield i,j,ta,tb
        return
    e.charge('build_work',len(vertices)+3*total)
    epsilon=_collision_expansion(vertices,triangles)
    # Flat source/fan references plus raw bounds and expansion scratch.
    scratch=24*total;e.storage(scratch)
    flat=tuple((fi,ti,tri) for fi,face in enumerate(triangles) for ti,tri in enumerate(face))
    boxes=tuple(_box(tuple(vertices[v] for v in tri)) for _,_,tri in flat)
    index=_AABBIndex(tuple(_expanded(box,epsilon) for box in boxes),e)
    try:
        offset=0
        for i,face in enumerate(triangles):
            candidates=[]
            for ai,_ in enumerate(face):
                for other in index.query(boxes[offset+ai]):
                    j,bi,_=flat[other]
                    if j<i:
                        # Triple, list reference and sort scratch reserved
                        # before allocation; no all-layer pair array.
                        e.storage(8);candidates.append((j,ai,bi))
            e.charge('query_work',len(candidates)*(1+len(candidates).bit_length()))
            e.counts['index_peak_collision_candidates']=max(e.counts['index_peak_collision_candidates'],len(candidates))
            candidates.sort()
            for j,ai,bi in candidates:
                e.add('collision_candidate_visits');yield i,j,face[ai],triangles[j][bi]
            e.storage(-8*len(candidates));offset+=len(face)
    finally:index.close();e.storage(-scratch)


def _validate_layer(layer,counter,tolerance):
    from mesh_processing import _triangle_collision
    vertices=layer.mesh.vertices;faces=layer.mesh.faces;adjacency=defaultdict(list);triangles=[]
    for fi,face in enumerate(faces):
        counter.use('work_vertices',len(face)*len(face))
        normal=_normal(vertices,face);_convex(vertices,face,normal,tolerance.normal)
        for a,b in zip(face,face[1:]+face[:1]):adjacency[min(a,b),max(a,b)].append((fi,a<b))
        fan=[]
        for a,b in zip(face[1:],face[2:]):
            cross=_cross(_subtract(vertices[a],vertices[face[0]]),_subtract(vertices[b],vertices[face[0]]))
            if hypot(*cross)>0:fan.append((face[0],a,b))
        triangles.append(tuple(fan))
    if any(len(uses)>2 or len(uses)==2 and uses[0][1]==uses[1][1] for uses in adjacency.values()):
        raise VisibilityAmbiguity('layer has nonmanifold or inconsistent edge adjacency: '+layer.name)
    incident=defaultdict(set);fans=defaultdict(lambda:defaultdict(set));boundary_degree=defaultdict(int)
    for fi,face in enumerate(faces):
        for vi in face:incident[vi].add(fi)
    for (a,b),uses in adjacency.items():
        if len(uses)==1:boundary_degree[a]+=1;boundary_degree[b]+=1
        else:
            first,second=(use[0] for use in uses)
            for vi in (a,b):fans[vi][first].add(second);fans[vi][second].add(first)
    for vi,indices in incident.items():
        remaining=set(indices);queue=[remaining.pop()]
        while queue:
            current=queue.pop();counter.use('work_vertices')
            for other in fans[vi][current]:
                if other in remaining:remaining.remove(other);queue.append(other)
        if remaining or boundary_degree[vi] not in (0,2):
            raise VisibilityAmbiguity('layer has a nonmanifold vertex fan: '+layer.name)
    # Same-layer surfaces must be embedded; across-layer intersections are
    # intentional and are resolved by local depth, never interpreted as CSG.
    for i,j,ta,tb in _collision_candidates(triangles,vertices,counter):
        shared=tuple(vertices[v] for v in sorted(set(ta)&set(tb)))
        counter.execution.add('collision_exact_calls')
        if len(shared)>=3 or _triangle_collision(tuple(vertices[v] for v in ta),tuple(vertices[v] for v in tb),shared):
            raise VisibilityAmbiguity(f'same-layer self-intersection/contact unsupported: {layer.name} faces {j},{i}')
    return adjacency


def _project(layers,camera,light,ambient,depth_clip,tolerance,counter):
    Polygon,*_=_backend();faces=[];all_normals={};all_adjacency={};diagnostics=[]
    for layer in layers:
        all_adjacency[layer.name]=_validate_layer(layer,counter,tolerance)
        for index,face in enumerate(layer.mesh.faces):
            normal=_normal(layer.mesh.vertices,face);front=_dot(normal,camera.view_direction)>tolerance.normal
            all_normals[layer.name,index]=(normal,front)
            coordinates=tuple(camera.coordinates(layer.mesh.vertices[v]) for v in face)
            if any(not isfinite(v) for point in coordinates for v in point):raise VisibilityError('camera coordinates overflow')
            clipped=coordinates
            if depth_clip is not None:
                low,high=depth_clip
                clipped=_clip(clipped,tuple(p[2]-low for p in clipped))
                if len(clipped)>=3:clipped=_clip(clipped,tuple(high-p[2] for p in clipped))
            if len(clipped)<3:
                diagnostics.append((layer.name,index,'outside_depth_slab'));continue
            points=tuple((camera.scale*p[0],camera.scale*p[1]) for p in clipped)
            if any(not isfinite(v) or abs(v)>1e6 for point in points for v in point):
                raise VisibilityError('local projected coordinates exceed +/-1e6 px domain')
            area=abs(_area(points))
            if area<=tolerance.area_px2:
                diagnostics.append((layer.name,index,'edge_on_or_below_area_tolerance',area));continue
            polygon=Polygon(points)
            if not polygon.is_valid or polygon.area<=0:raise VisibilityError('invalid convex face projection')
            from shapely import set_precision
            snapped=set_precision(polygon,tolerance.overlay_grid_px)
            if snapped.is_empty or snapped.geom_type!='Polygon' or not snapped.is_valid:
                raise VisibilityAmbiguity('face collapses on the declared overlay grid')
            if polygon.boundary.hausdorff_distance(snapped.boundary)>tolerance.overlay_grid_px:
                raise VisibilityAmbiguity('face displacement exceeds overlay grid tolerance')
            diagnostics.append((layer.name,index,'overlay_grid_boundary_displacement_px',
                                polygon.boundary.hausdorff_distance(snapped.boundary),
                                abs(polygon.area-snapped.area)))
            polygon=snapped
            _charge(polygon,counter)
            # Pick a well-conditioned projected triangle, not arbitrary first
            # three points after clipping or collinear-boundary merging.
            p0=clipped[0];best=max(((abs(_area((points[0],points[a],points[b]))),a,b)
                for a in range(1,len(points)-1) for b in range(a+1,len(points))),default=(0,1,2))
            _,a,b=best;p1,p2=clipped[a],clipped[b]
            ux,uy=(camera.scale*(p1[k]-p0[k]) for k in (0,1));vx,vy=(camera.scale*(p2[k]-p0[k]) for k in (0,1))
            det=ux*vy-uy*vx;dz1=p1[2]-p0[2];dz2=p2[2]-p0[2]
            gradient=((dz1*vy-dz2*uy)/det,(ux*dz2-vx*dz1)/det)
            if not all(isfinite(v) for v in gradient):raise VisibilityError('affine depth gradient is nonfinite')
            brightness=ambient+(1-ambient)*max(0,_dot(normal,light))
            fill=''.join(f'{round(int(layer.fill[k:k+2],16)*brightness):02X}' for k in (0,2,4))
            record=ProjectedFace((layer.name,index),face,points,(points[0][0],points[0][1],p0[2]),gradient,
                                 normal,fill,front,clipped!=coordinates)
            # Explicit residual check catches unstable near edge-on depth fits.
            if max(abs(record.depth_at(*point)-coord[2]) for point,coord in zip(points,clipped))>tolerance.depth:
                raise VisibilityAmbiguity('affine depth residual exceeds tolerance: '+str(record.source))
            faces.append((record,polygon))
    return faces,all_adjacency,all_normals,tuple(diagnostics)


def _source_plane_order(a,b,points,values,tolerance,counter,world_vertices):
    """A bounded sufficient proof, never a relaxation of native tolerances.

    A convex face wholly on one side of a front-facing supporting plane
    cannot cross it on their true positive-area orthographic overlap.
    Only *exact constant source axes* are certified, not fitted planes.
    Require independent unsnapped depth agreement and that every contrary
    snapped witness is strictly outside that overlap by at most one grid.
    """
    if world_vertices is None or a.clipped or b.clipped or a.source[0]==b.source[0]:return None
    if not any(f.front_facing and sum(v!=0 for v in f.normal)==1 for f in (a,b)):return None
    from shapely.geometry import Polygon,Point
    counter.use('work_vertices',len(a.vertex_indices)+len(b.vertex_indices))
    vertices={face.source:tuple(world_vertices[face.source[0]][i] for i in face.vertex_indices)
              for face in (a,b)}
    witnesses=[];fronts=set()
    for own,other in ((a,b),(b,a)):
        if not own.front_facing:continue
        source=vertices[own.source];other_points=vertices[other.source]
        for axis in range(3):
            value=source[0][axis]
            if not all(p[axis]==value for p in source):continue
            # Exact comparisons of source values, no model-space epsilon.
            signs={1 if p[axis]>value else -1 if p[axis]<value else 0 for p in other_points}
            if signs=={0} or {-1,1}<=signs:continue
            relative=(1 if 1 in signs else -1)*(1 if own.normal[axis]>0 else -1)
            front=own.source if relative<0 else other.source
            fronts.add(front);witnesses.append(AxisSupportingPlane(own.source,'xyz'[axis],value,
                                                                   tuple(sorted(signs)),front))
    if len(fronts)!=1:return None
    front=fronts.pop()
    counter.use('work_vertices',len(a.points)*len(b.points))
    overlap=Polygon(a.points).intersection(Polygon(b.points));_charge(overlap,counter)
    if overlap.geom_type!='Polygon' or not overlap.is_valid or overlap.area<=tolerance.area_px2:return None
    depths=[b.depth_at(x,y)-a.depth_at(x,y) for x,y in tuple(overlap.exterior.coords)[:-1]]
    lo,hi=min(depths),max(depths)
    if front==a.source:
        if not (lo < -tolerance.depth and hi <= tolerance.depth):return None
        contrary=[p for p,d in zip(points,values) if d>tolerance.depth]
    else:
        if not (hi > tolerance.depth and lo >= -tolerance.depth):return None
        contrary=[p for p,d in zip(points,values) if d < -tolerance.depth]
    counter.use('work_vertices',len(contrary)*(len(overlap.exterior.coords)-1))
    distances=tuple(overlap.distance(Point(p)) for p in contrary)
    if not distances or not all(0<d<=tolerance.overlay_grid_px for d in distances):return None
    return front,(lo,hi),overlap.area,tuple(witnesses),distances


def _occluders(faces,tolerance,counter,face_index=None,*,world_vertices=None):
    Polygon,*_=_backend();blockers=[[] for _ in faces];evidence=[]
    counter.use('pair_tests',len(faces)*(len(faces)-1)//2)
    for i,(a,pa) in enumerate(faces):
        candidates=range(i) if face_index is None else (j for j in face_index.query(pa.bounds) if j<i)
        for j in candidates:
            b,pb=faces[j];counter.execution.add('face_candidate_visits')
            counter.execution.add('face_bbox_scans')
            if any(pa.bounds[k+2]<pb.bounds[k] or pb.bounds[k+2]<pa.bounds[k] for k in (0,1)):
                counter.execution.add('face_scanned_bbox_rejects');continue
            from shapely import intersection,set_precision
            counter.execution.add('face_intersection_calls')
            overlap=intersection(pa,pb,grid_size=tolerance.overlay_grid_px);_charge(overlap,counter)
            if overlap.area<=tolerance.area_px2:continue
            if overlap.geom_type!='Polygon':raise VisibilityAmbiguity('convex overlap has unexpected topology')
            points=tuple(overlap.exterior.coords)[:-1]
            values=tuple(b.depth_at(*p)-a.depth_at(*p) for p in points);low,high=min(values),max(values)
            if max(abs(low),abs(high))<=tolerance.depth:
                raise VisibilityAmbiguity(f'coplanar/near-coincident positive-area overlap: {a.source}, {b.source}')
            if low>=-tolerance.depth:
                blockers[i].append(overlap);relation='b_front_within_depth_tolerance'
            elif high<=tolerance.depth:
                blockers[j].append(overlap);relation='a_front_within_depth_tolerance'
            else:
                if a.source[0]==b.source[0]:raise VisibilityAmbiguity('same-layer intersecting surfaces unsupported')
                certainty=_source_plane_order(a,b,points,values,tolerance,counter,world_vertices)
                if certainty is not None:
                    front,source_range,original_area,witnesses,distances=certainty
                    blockers[j if front==a.source else i].append(overlap)
                    evidence.append(SourcePlaneDepthEvidence(a.source,b.source,overlap.area,(low,high),
                        'a_front_source_plane' if front==a.source else 'b_front_source_plane',
                        tolerance.depth,source_range,original_area,witnesses,distances))
                    continue
                positive=_clip(points,values);negative=_clip(points,tuple(-v for v in values))
                for index,ring in ((i,positive),(j,negative)):
                    if len(ring)>=3:
                        part=set_precision(Polygon(ring),tolerance.overlay_grid_px)
                        if not part.is_valid:raise VisibilityAmbiguity('depth equality split is numerically invalid')
                        _charge(part,counter);blockers[index].append(part)
                relation='crossing_depth_equality_split'
            evidence.append(DepthEvidence(a.source,b.source,overlap.area,(low,high),relation,tolerance.depth))
    return blockers,tuple(evidence)


def _intervals(values):
    result=[]
    for a,b in sorted(values):
        a,b=max(0.,a),min(1.,b)
        if b<=a:continue
        if result and a<=result[-1][1]:result[-1]=(result[-1][0],max(result[-1][1],b))
        else:result.append((a,b))
    return tuple(result)


def _complement(intervals):
    result=[];start=0.
    for a,b in intervals:
        if a>start:result.append((start,a))
        start=max(start,b)
    if start<1:result.append((start,1.))
    return tuple(result)


def _segment_intervals(a,b,z0,z1,faces,incident,tolerance,counter,index=None,source_indices=None):
    _,LineString,*_=_backend();line=LineString((a,b));delta=(b[0]-a[0],b[1]-a[1]);length2=sum(v*v for v in delta)
    hidden=[]
    incident_count=sum(source in source_indices for source in incident) if source_indices is not None else sum(face.source in incident for face,_ in faces)
    counter.use('edge_face_tests',len(faces)-incident_count)
    candidates=range(len(faces)) if index is None else index.query(_box((a,b)))
    for fi in candidates:
        face,polygon=faces[fi]
        if face.source in incident:continue
        counter.execution.add('edge_candidate_visits');counter.execution.add('edge_bbox_scans')
        if any(max(a[k],b[k])<polygon.bounds[k] or min(a[k],b[k])>polygon.bounds[k+2] for k in (0,1)):
            counter.execution.add('edge_scanned_bbox_rejects');continue
        counter.execution.add('edge_intersection_calls')
        overlap=line.intersection(polygon);_charge(overlap,counter)
        for part in _geometries(overlap,1):
            coords=tuple(part.coords)
            ts=tuple(sum((p[k]-a[k])*delta[k] for k in (0,1))/length2 for p in coords)
            start,end=max(0.,min(ts)),min(1.,max(ts))
            if end<=start:continue
            def difference(t):
                p=(a[0]+t*delta[0],a[1]+t*delta[1])
                return face.depth_at(*p)-(z0+t*(z1-z0))
            da,db=difference(start),difference(end)
            if max(da,db)<=tolerance.depth:continue  # Coincident edge remains on the surface.
            if min(da,db)>=-tolerance.depth:hidden.append((start,end));continue
            root=start+(end-start)*da/(da-db)
            hidden.append((root,end) if db>da else (start,root))
    hidden=_intervals(hidden)
    return _complement(hidden),hidden


def _native_lines(segments,budget):
    if not segments:return (),(),0.
    points=tuple(p for segment in segments for p in segment)
    left=min(p[0] for p in points);top=min(p[1] for p in points)
    right=max(p[0] for p in points);bottom=max(p[1] for p in points)
    w,h=right-left,bottom-top
    if 0<w<.1 or 0<h<.1:raise VisibilityError('visible edge extent is below Canvas .1 px viewport')
    w,h=max(w,.1),max(h,.1)
    for value in (left,top,right,bottom):_scene_emu(value)
    ex,ey=_scene_emu(w,True)/10160,_scene_emu(h,True)/10160
    ox,oy=round(left*10160)/10160,round(top*10160)/10160
    commands=[];native=[];displacement=0.
    for a,b in segments:
        encoded=tuple((round((p[0]-left)*1000),round((p[1]-top)*1000)) for p in (a,b))
        if encoded[0]==encoded[1]:raise VisibilityError('visible edge interval collapses at native precision')
        mapped=tuple((ox+x*ex/round(w*1000),oy+y*ey/round(h*1000)) for x,y in encoded)
        displacement=max(displacement,*(hypot(p[0]-q[0],p[1]-q[1]) for p,q in zip((a,b),mapped)))
        native.append(mapped);commands.extend((('M',*a),('L',*b)))
        if len(commands)>budget.max_path_commands:raise VisibilityBudgetError('edge command budget exceeded')
    return tuple(commands),tuple(native),displacement


def _visible_edges(layers,camera,faces,adjacency,normals,cull,depth_clip,edge_mode,sharp_angle,tolerance,counter,index=None):
    edges=[];threshold=cos(radians(sharp_angle));origin=camera.origin
    source_indices={face.source:i for i,(face,_) in enumerate(faces)}
    coordinate_edges=defaultdict(set)
    for layer in layers:
        for a,b in adjacency[layer.name]:
            key=tuple(sorted((layer.mesh.vertices[a],layer.mesh.vertices[b])))
            coordinate_edges[key].add((layer.name,layer.fill))
    for layer in layers:
        for (va,vb),uses in sorted(adjacency[layer.name].items()):
            incident=tuple((layer.name,fi) for fi,_ in uses)
            front=[normals[key][1] for key in incident]
            if cull and not any(front):continue
            categories=['geometry_edge']
            if len(uses)==1:categories.append('boundary')
            if len(uses)==2:
                if front[0]!=front[1]:categories.append('silhouette')
                if _dot(normals[incident[0]][0],normals[incident[1]][0])<=threshold:categories.append('crease')
                if len(categories)==1:categories.append('flat_or_smooth_internal')
            key=tuple(sorted((layer.mesh.vertices[va],layer.mesh.vertices[vb])))
            if len({fill for _,fill in coordinate_edges[key]})>1:categories.append('material_boundary')
            if edge_mode=='features' and categories==['geometry_edge','flat_or_smooth_internal']:continue
            ca,cb=(camera.coordinates(layer.mesh.vertices[index]) for index in (va,vb))
            start,end=0.,1.
            if depth_clip is not None:
                low,high=depth_clip;dz=cb[2]-ca[2]
                if dz==0:
                    if not low<=ca[2]<=high:continue
                else:
                    t0,t1=sorted(((low-ca[2])/dz,(high-ca[2])/dz));start=max(start,t0);end=min(end,t1)
                    if end<=start:continue
            pa=tuple(ca[k]+start*(cb[k]-ca[k]) for k in range(3))
            pb=tuple(ca[k]+end*(cb[k]-ca[k]) for k in range(3))
            a,b=tuple(camera.scale*p for p in pa[:2]),tuple(camera.scale*p for p in pb[:2])
            length=hypot(b[0]-a[0],b[1]-a[1])
            if length==0:continue
            if length<=tolerance.min_feature_px:
                raise VisibilityError('projected source edge is below the declared min_feature_px')
            visible,hidden=_segment_intervals(a,b,pa[2],pb[2],faces,incident,tolerance,counter,index,source_indices)
            length=hypot(b[0]-a[0],b[1]-a[1]);contact=2*tolerance.overlay_grid_px
            unresolved=sum((t1-t0)*length for t0,t1 in visible if (t1-t0)*length<=contact)
            visible=tuple(interval for interval in visible if (interval[1]-interval[0])*length>contact)
            def page(t):return (origin[0]+a[0]+t*(b[0]-a[0]),origin[1]+a[1]+t*(b[1]-a[1]))
            segments=tuple((page(t0),page(t1)) for t0,t1 in visible)
            commands,native,displacement=_native_lines(segments,counter.budget)
            counter.use('output_vertices',sum(2 for _ in segments))
            edges.append(VisibleEdge((layer.name,va,vb),incident,tuple(categories),page(0),page(1),
                (pa[2],pb[2]),visible,hidden,commands,native,displacement,unresolved))
    return tuple(edges)


def _boundaries(candidates,geometry,camera,tolerance,counter):
    """Deduplicate generated cuts while keeping their source faces explicit."""
    _,_,_,_,unary_union=_backend();groups=defaultdict(list);sources=defaultdict(set);omitted=0.
    # Tolerance only classifies edge provenance. It never changes filled area.
    # GEOS retains the overlay precision on local regions. A classification
    # buffer narrower than that grid can collapse to empty and falsely turn
    # every source edge into an occlusion cut. Keep it representable while
    # remaining below min_feature_px; it never alters the filled regions.
    provenance_epsilon=max(2*tolerance.overlay_grid_px,min(1e-7,tolerance.min_feature_px/100))
    outline_band=geometry.boundary.buffer(provenance_epsilon)
    from shapely.affinity import translate
    for source,region,polygon,original_line in candidates:
        geometries=(('depth_occlusion_cut',region.boundary.difference(polygon.boundary.buffer(provenance_epsilon))),
                    ('depth_slab_clip',region.boundary.intersection(polygon.boundary).difference(original_line.buffer(provenance_epsilon))))
        for kind,line in geometries:
            page=translate(line,xoff=camera.origin[0],yoff=camera.origin[1])
            for role,part in (('effective_silhouette',page.intersection(outline_band)),
                              ('visible_surface_partition',page.difference(outline_band))):
                _charge(part,counter)
                if part.length<=provenance_epsilon:omitted+=part.length;continue
                groups[kind,role].append(part);sources[kind,role].add(source)
    result=[]
    for (kind,role),parts in sorted(groups.items()):
        joined=unary_union(parts);_charge(joined,counter)
        segments=[]
        for line in _geometries(joined,1):
            coordinates=tuple(line.coords)
            for a,b in zip(coordinates,coordinates[1:]):
                length=hypot(b[0]-a[0],b[1]-a[1])
                if length<=tolerance.min_feature_px:omitted+=length
                else:segments.append(tuple(sorted((a,b))))
        segments=tuple(sorted(set(segments)))
        if not segments:continue
        commands,native,displacement=_native_lines(segments,counter.budget)
        counter.use('output_vertices',2*len(segments))
        result.append(VisibleBoundary(tuple(sorted(sources[kind,role])),kind,role,segments,commands,native,displacement))
    return tuple(result),omitted


def _ordered_whole_faces(faces, evidence, camera, tolerance, budget):
    """Draw the original orthographic polygons back-to-front, without clipping their overlap.

    A uniform depth relation on every positive-area overlap gives a DAG iff whole
    polygons can be drawn in a consistent order. Never break ties by centroid
    on an overlap, split a crossing or quietly omit a cycle. Unrelated faces
    may use any stable tie-break. Original indices, vertices and winding remain
    in the source scene; the following are fixed-view native display paths.
    """
    from heapq import heapify, heappop, heappush
    from shapely.geometry import Polygon
    from planar_geometry import PolygonRegion
    from path_regions import prepare_native, RegionBudget

    by_key = {face.source: face for face, _ in faces}
    nearer = {key: [] for key in by_key}
    incoming = dict.fromkeys(by_key, 0)
    for pair in evidence:
        if pair.relation in ('a_front_within_depth_tolerance', 'a_front_source_plane'):
            far, near = pair.b, pair.a
        elif pair.relation in ('b_front_within_depth_tolerance', 'b_front_source_plane'):
            far, near = pair.a, pair.b
        else:
            raise VisibilityAmbiguity('Whole-face depth order requires splitting a projected overlap')
        nearer[far].append(near)
        incoming[near] += 1
    ready = [key for key in by_key if not incoming[key]]
    heapify(ready)
    ordered = []
    while ready:
        key = heappop(ready)
        ordered.append(key)
        for other in nearer[key]:
            incoming[other] -= 1
            if not incoming[other]:
                heappush(ready, other)
    if len(ordered) != len(faces):
        raise VisibilityAmbiguity('Cyclic whole-face depth order; an opaque split renderer is required')
    if len(ordered) + 1 > budget.max_shapes:
        raise VisibilityBudgetError('Whole-face output exceeds native shape budget')

    result, bounds = [], []
    native_budget = RegionBudget(max_vertices=min(200000, budget.max_output_vertices),
                                 max_work_vertices=min(1000000, budget.max_work_vertices))
    commands = vertices = 0
    for key in ordered:
        f = by_key[key]
        points = [(x + camera.origin[0], y + camera.origin[1]) for x, y in f.points]
        page = PolygonRegion.from_geometry(Polygon(points), max_vertices=budget.max_output_vertices)
        native = prepare_native(page, min_feature=tolerance.min_feature_px,
                                max_path_commands=budget.max_path_commands, budget=native_budget)
        vertices += native.vertex_count
        commands += len(native.commands)
        if vertices > budget.max_output_vertices or commands > budget.max_path_commands:
            raise VisibilityBudgetError('Whole-face output exceeds native path budget')
        mean_depth = sum(f.depth_at(*point)/len(f.points) for point in f.points)
        result.append((mean_depth, *key, native.commands, f.fill))
        bounds.append(native.bounds)
    left, top, right, bottom = zip(*bounds, strict=True)
    return PreparedMeshScene(tuple(result), (min(left), min(top), max(right), max(bottom)), 0)


def prepare_opaque_scene(layers,camera,*,light=(-1,1,2),ambient=.35,cull_backfaces=True,
                         depth_clip=None,edge_mode='features',edge_color='344B58',edge_width=.6,
                         sharp_angle_degrees=30,budget=VisibilityBudget(),tolerance=VisibilityTolerance(),
                         execution_mode='indexed',index_budget=VisibilityIndexBudget(),whole_faces=False):
    """Prepare one orthographic opaque scene without adding any shapes.

    Optional depth_clip=(far,near) is a camera-depth slab, inclusive and in
    model units; greater depth is nearer. Orthographic Camera.near and
    focal_distance are deliberately not repurposed as clipping planes.
    whole_faces=True returns a PreparedMeshScene in verified whole-face paint
    order, rather than visible clipped regions; no independent edges or slab.
    """
    if not isinstance(camera,Camera) or camera.projection!='orthographic':
        raise VisibilityError('opaque visibility supports orthographic Camera only; perspective is unsupported')
    if not isinstance(budget,VisibilityBudget) or not isinstance(tolerance,VisibilityTolerance):
        raise ValueError('visibility budget/tolerance type is invalid')
    if type(execution_mode) is not str or execution_mode not in ('indexed','brute_force'):
        raise ValueError('execution_mode must be indexed/brute_force')
    if type(index_budget) is not VisibilityIndexBudget:raise ValueError('index_budget must be VisibilityIndexBudget')
    if type(cull_backfaces) is not bool:raise ValueError('cull_backfaces must be bool')
    if edge_mode not in ('none','features','all'):raise ValueError('edge_mode must be none/features/all')
    from drawingml import finite_numbers
    finite_numbers((ambient,edge_width,sharp_angle_degrees),'opaque scene style')
    if not 0<=ambient<=1 or not 0<=edge_width<=10 or not 0<=sharp_angle_degrees<=180:
        raise ValueError('opaque scene style out of range')
    edge_color=_scene_rgb(edge_color);light=_scene_unit(_vector(_bounded(light,3,'light'),3,'light'))
    if depth_clip is not None:
        depth_clip=_bounded(depth_clip,2,'depth_clip')
        if len(depth_clip)!=2:raise ValueError('depth_clip requires far,near camera depths')
        finite_numbers(depth_clip,'depth_clip')
        if depth_clip[0]>=depth_clip[1]:raise ValueError('depth_clip far must be below near')
    layers=_bounded(layers,budget.max_layers,'layers')
    if not layers or any(not isinstance(layer,MeshLayer) for layer in layers):raise ValueError('layers require MeshLayer')
    if len({layer.name for layer in layers})!=len(layers):raise ValueError('layer names must be unique')
    if (sum(len(layer.mesh.faces) for layer in layers)>budget.max_faces or
        sum(len(layer.mesh.vertices) for layer in layers)>budget.max_vertices or
        sum(len(face) for layer in layers for face in layer.mesh.faces)>budget.max_indices or
        any(len(face)>budget.max_face_vertices for layer in layers for face in layer.mesh.faces)):
        raise VisibilityBudgetError('visibility input face/vertex/index budget exceeded')
    if any(abs(v)>1e9 for layer in layers for p in layer.mesh.vertices for v in p):
        raise VisibilityError('model coordinates exceed +/-1e9 visibility domain')
    Polygon,LineString,MultiPolygon,GeometryCollection,unary_union=_backend()
    execution=_Execution(execution_mode,index_budget);counter=_Counter(budget,execution)
    from shapely import difference,union_all
    projected,adjacency,normals,diagnostics=_project(layers,camera,light,ambient,depth_clip,tolerance,counter)
    faces=[pair for pair in projected if not cull_backfaces or pair[0].front_facing]
    if not faces:raise VisibilityError('scene has no nondegenerate projected front faces')
    face_index=_AABBIndex(tuple(polygon.bounds for _,polygon in faces),execution) if execution_mode=='indexed' else None
    blockers,evidence=_occluders(faces,tolerance,counter,face_index,
        world_vertices={layer.name:layer.mesh.vertices for layer in layers})
    if whole_faces:
        if face_index is not None: face_index.close()
        return _ordered_whole_faces(faces,evidence,camera,tolerance,budget)
    from planar_geometry import PolygonRegion
    from path_regions import prepare_native,RegionBudget
    native_budget=RegionBudget(max_vertices=min(200000,budget.max_output_vertices),
        max_work_vertices=min(1000000,budget.max_work_vertices))
    visible=[];payload=[];visible_geometry=[];native_geometry=[];boundary_candidates=[]
    for (face,polygon),occluders in zip(faces,blockers):
        merged=union_all(occluders,grid_size=tolerance.overlay_grid_px) if occluders else GeometryCollection();_charge(merged,counter)
        region=difference(polygon,merged,grid_size=tolerance.overlay_grid_px).simplify(0,preserve_topology=True);_charge(region,counter)
        if region.is_empty:continue
        if region.geom_type not in ('Polygon','MultiPolygon') or not region.is_valid:
            raise VisibilityAmbiguity('visible region topology is invalid')
        from shapely.affinity import translate
        page=translate(region,xoff=camera.origin[0],yoff=camera.origin[1])
        snapshot=PolygonRegion.from_geometry(page,max_vertices=budget.max_output_vertices)
        native=prepare_native(snapshot,min_feature=tolerance.min_feature_px,
            max_path_commands=budget.max_path_commands,budget=native_budget)
        counter.use('output_vertices',native.vertex_count)
        reconstructed=PolygonRegion.from_polygons(native.quantized_polygons,max_vertices=budget.max_output_vertices)
        native_shape=MultiPolygon([Polygon(shell,holes) for shell,holes in reconstructed.polygons])
        boundary_error=page.boundary.hausdorff_distance(native_shape.boundary)
        # Original projected edges, slab-generated clips and overlap cuts
        # remain distinct. Cutting a region does not invent a mesh edge.
        layer=next(layer for layer in layers if layer.name==face.source[0])
        original=tuple(camera.coordinates(layer.mesh.vertices[v]) for v in face.vertex_indices)
        source_line=LineString(tuple((camera.scale*p[0],camera.scale*p[1]) for p in original)+
                               ((camera.scale*original[0][0],camera.scale*original[0][1]),))
        source_length=region.boundary.intersection(source_line).length
        clipped_length=region.boundary.intersection(polygon.boundary).length-source_length
        cut_length=max(0.,region.boundary.length-region.boundary.intersection(polygon.boundary).length)
        boundary_candidates.append((face.source,region,polygon,source_line))
        visible.append(VisibleFaceRegion(face.source,snapshot.polygons,native.quantized_polygons,native.commands,
            native.bounds,face.normal,face.fill,page.area,native.area_after,native.max_vertex_displacement,
            boundary_error,source_length,max(0.,clipped_length),cut_length))
        depth=face.depth_at(polygon.centroid.x,polygon.centroid.y)
        payload.append((depth,face.source[0],face.source[1],native.commands,face.fill))
        visible_geometry.append(page);native_geometry.append(native_shape)
    if not visible:raise VisibilityError('scene has no visible positive-area regions')
    edges=() if edge_mode=='none' else _visible_edges(layers,camera,faces,adjacency,normals,cull_backfaces,
        depth_clip,edge_mode,sharp_angle_degrees,tolerance,counter,face_index)
    if face_index is not None:face_index.close()
    if execution_mode=='indexed':
        for logical,actual,label in (('collision_tests','collision_exact_calls','collision'),
                ('pair_tests','face_candidate_visits','face'),('edge_face_tests','edge_candidate_visits','edge')):
            execution.add(label+'_index_bbox_rejects',counter.counts.get(logical,0)-execution.counts.get(actual,0))
    geometry=union_all(visible_geometry,grid_size=tolerance.overlay_grid_px);encoded=unary_union(native_geometry)
    boundaries,omitted_boundaries=((),0.) if edge_mode=='none' else _boundaries(boundary_candidates,geometry,camera,tolerance,counter)
    outline=PolygonRegion.from_geometry(geometry,max_vertices=budget.max_output_vertices)
    # Quantization can create microscopic gaps/overlaps across independent
    # face viewports. Report area and outline evidence; never call this exact.
    statistics=(('input_faces',sum(len(layer.mesh.faces) for layer in layers)),
        ('projected_faces',len(faces)),('visible_source_faces',len(visible)),
        ('visible_area_px2',geometry.area),('native_union_area_px2',encoded.area),
        ('native_symmetric_difference_area_px2',geometry.symmetric_difference(encoded).area),
        ('native_union_boundary_distance_including_microseams_px',geometry.boundary.hausdorff_distance(encoded.boundary)),
        ('native_symmetric_difference_area_fraction',geometry.symmetric_difference(encoded).area/geometry.area),
        ('native_pair_overlap_area_px2',sum(shape.area for shape in native_geometry)-encoded.area),
        ('omitted_generated_boundary_length_below_min_feature_px',omitted_boundaries),
        ('unresolved_source_edge_numeric_contact_length_px',sum(edge.unresolved_numeric_contact_length_px for edge in edges)),
        ('diagnostics',diagnostics),('counters',tuple(sorted(counter.counts.items()))),
        ('execution',execution.record()),
        ('GEOS_arithmetic','float64_no_exact_predicate_or_global_error_bound'))
    result=PreparedOpaqueScene(tuple(payload),geometry.bounds,0,tuple(face for face,_ in faces),tuple(visible),
        edges,evidence,statistics,edge_color,edge_width,camera.origin,tolerance,depth_clip,boundaries,outline.polygons)
    if result.shape_count>budget.max_shapes:raise VisibilityBudgetError('visibility output shape budget exceeded')
    if result.path_commands>budget.max_path_commands:raise VisibilityBudgetError('visibility output path command budget exceeded')
    return result


def emit_opaque_scene(canvas,name,prepared):
    """Emit one native organized group, retaining face and source-edge metadata."""
    _scene_name(name,'opaque scene name')
    if not isinstance(prepared,PreparedOpaqueScene):raise ValueError('prepared must be PreparedOpaqueScene')
    from edit_native import set_semantic_metadata
    tree=canvas.slide.shapes._spTree;existing=set(tree)
    try:
        shapes=[]
        for region in prepared.visible_regions:
            layer,index=region.source
            shape=canvas.path(f'{name} / {layer} / face {index}',list(region.commands),region.fill)
            set_semantic_metadata(shape,{'opaque_visibility_source':region.source,'role':'visible_face_region',
                'normal':region.normal,'area_px2':region.area_px2,'depth_protocol':'orthographic_affine_depth_v1'})
            shapes.append(shape)
        for edge in prepared.edges:
            if not edge.commands:continue
            layer,a,b=edge.source
            shape=canvas.path(f'{name} / {layer} / edge {a}-{b}',list(edge.commands),None,
                              stroke=prepared.edge_color,width=prepared.edge_width)
            set_semantic_metadata(shape,{'opaque_visibility_source':edge.source,'role':'visible_source_edge',
                'categories':edge.categories,'incident_faces':edge.incident_faces,'visible_intervals':edge.visible_intervals})
            shapes.append(shape)
        for index,boundary in enumerate(prepared.generated_boundaries):
            shape=canvas.path(f'{name} / {boundary.kind} / {boundary.role} {index}',list(boundary.commands),None,
                              stroke=prepared.edge_color,width=prepared.edge_width)
            set_semantic_metadata(shape,{'role':boundary.role,'kind':boundary.kind,'sources':boundary.sources})
            shapes.append(shape)
        group=canvas.group(name,shapes)
        set_semantic_metadata(group,{'role':'opaque_visibility_scene','protocol':'orthographic_affine_depth_v1',
            'input_faces':dict(prepared.statistics)['input_faces'],'shape_count':prepared.shape_count})
        return group
    except Exception:
        for element in list(tree):
            if element not in existing:tree.remove(element)
        raise


def draw_opaque_scene(canvas,name,layers,camera,**options):
    """Explicit prepare+emit entry; existing centroid draw_mesh_scene is unchanged."""
    prepared = prepare_opaque_scene(layers,camera,**options)
    if type(prepared) is PreparedMeshScene:
        from spatial_geometry import emit_mesh_scene
        return emit_mesh_scene(canvas, name, prepared)
    return emit_opaque_scene(canvas,name,prepared)
