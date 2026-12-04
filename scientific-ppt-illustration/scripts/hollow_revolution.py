# SPDX-License-Identifier: MIT
"""Finite opaque hollow PL solids, true inner wall and shared native roles.

World Y is the revolution axis. Optional Shapely is loaded only at prepare.
The public closed Mesh is usable by same-source projection/shadow callers.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import acos, ceil, cos, hypot, isfinite, pi, sin, sqrt
import re

from spatial_geometry import Camera, Mesh, MeshLayer


class HollowError(ValueError):
    pass


class HollowBudgetError(HollowError):
    pass


def _number(value,label,low=-1e4,high=1e4):
    if type(value) not in (int,float) or not isfinite(value) or not low<=value<=high:
        raise HollowError(label+' requires bounded finite numeric values, not bool')
    return float(value)


def _id(value,label):
    if type(value) is not str or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/ -]{0,119}',value):
        raise HollowError(label+' requires a stable bounded ID')


def _vector(value,label):
    if type(value) not in (tuple,list) or len(value)!=3:raise HollowError(label+' requires 3 values')
    return tuple(_number(x,label) for x in value)


@dataclass(frozen=True)
class HollowProfile:
    stations: tuple
    floor_index: int = 0
    center: tuple = (0.,0.,0.)
    source_id: str = 'concept:hollow'
    unit: str = 'model-unit'

    def __post_init__(self):
        if type(self.stations) not in (tuple,list) or not 2<=len(self.stations)<=6:
            raise HollowError('stations must be a finite 2..6 sequence of (y,outer,inner)')
        rows=tuple(_vector(row,'station') for row in self.stations)
        if type(self.floor_index) is not int or not 0<=self.floor_index<len(rows)-1:
            raise HollowError('floor_index must precede the open upper station')
        if any(b[0]-a[0]<1e-4 for a,b in zip(rows,rows[1:])):
            raise HollowError('station heights must strictly increase with >=1e-4 separation')
        for i,(y,outer,inner) in enumerate(rows):
            if outer<1e-4 or inner<0 or (i<self.floor_index and inner!=0):
                raise HollowError('positive outer radius and zero inner below floor required')
            if i>=self.floor_index and (inner<1e-4 or outer-inner<1e-4):
                raise HollowError('cavity needs positive inner radius and >=1e-4 radial wall separation')
        _id(self.source_id,'source_id');_id(self.unit,'unit')
        object.__setattr__(self,'stations',rows)
        object.__setattr__(self,'center',_vector(self.center,'center'))

    @property
    def radial_thickness(self):return min(o-i for _,o,i in self.stations[self.floor_index:])

    @property
    def bottom_thickness(self):return self.stations[self.floor_index][0]-self.stations[0][0]


@dataclass(frozen=True)
class HollowMaterial:
    outer: str = '7E9EAC'
    inner: str = 'A1BBC5'
    rim: str = 'BCCDD3'
    floor: str = '8DA7B2'
    bottom: str = '607B88'
    light: tuple = (-.4,.8,1.)
    ambient: float = .36

    def __post_init__(self):
        for role in ('outer','inner','rim','floor','bottom'):
            if type(getattr(self,role)) is not str or not re.fullmatch('[0-9A-F]{6}',getattr(self,role)):
                raise HollowError('material role colors must be uppercase six-digit RGB')
        light=_vector(self.light,'world light');length=hypot(*light)
        if length<1e-9:raise HollowError('world light must be nonzero')
        object.__setattr__(self,'light',light if abs(length-1)<1e-14 else tuple(v/length for v in light))
        object.__setattr__(self,'ambient',_number(self.ambient,'ambient',.05,1))


@dataclass(frozen=True)
class HollowOptions:
    sagitta_px: float = .45
    min_feature_px: float = .01
    quantization_px: float = .002
    merge_simplify_px: float = .002

    def __post_init__(self):
        _number(self.sagitta_px,'sagitta_px',.02,1)
        _number(self.min_feature_px,'min_feature_px',.001,1)
        _number(self.quantization_px,'quantization_px',.00001,.002)
        _number(self.merge_simplify_px,'merge_simplify_px',.00001,.005)


@dataclass(frozen=True)
class HollowBudget:
    max_segments: int = 96
    max_faces: int = 1024
    max_vertices: int = 1500
    max_shapes: int = 160
    max_path_commands: int = 12000
    max_pair_tests: int = 500000
    max_collision_tests: int = 1000000
    max_work_vertices: int = 500000

    def __post_init__(self):
        for key in self.__dataclass_fields__:
            value=getattr(self,key)
            if type(value) is not int or not 1<=value<=getattr(type(self),key):
                raise HollowBudgetError(key+' must be positive and no larger than hard cap')


@dataclass(frozen=True)
class HollowMesh:
    source: HollowProfile
    mesh: Mesh
    face_roles: tuple
    face_normals: tuple
    segments: int


def _normal(vertices,face):
    a,b,c=(vertices[i] for i in face[:3]);u=tuple(y-x for x,y in zip(a,b));v=tuple(y-x for x,y in zip(a,c))
    n=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]);d=hypot(*n)
    if d<1e-14:raise HollowError('source face has unresolved zero area')
    return tuple(x/d for x in n)


def build_hollow_mesh(source,segments,*,budget=HollowBudget()):
    """Closed oriented world-Y boundary: outer/inner walls + rings/disks.

    Radial coordinates are shared across stations. Frustum quads and each rim
    sector are planar, eliminating triangulation diagonals. Bottom and cavity
    floor are single convex polygons. No revolve_profile/caps shortcut is used.
    """
    if type(source) is not HollowProfile or type(budget) is not HollowBudget:raise HollowError('exact source/budget required')
    source=HollowProfile(**asdict(source));budget=HollowBudget(**asdict(budget))
    if type(segments) is not int or not 12<=segments<=budget.max_segments or segments%4:
        raise HollowBudgetError('segments must be a multiple of4 in [12,max_segments]')
    n=len(source.stations);floor=source.floor_index
    faces_count=segments*((n-1)+(n-floor-1)+1+(1 if floor==0 else 0))+(2 if floor else 0)
    vertex_count=segments*(n+n-floor)
    if faces_count>budget.max_faces or vertex_count>budget.max_vertices:
        raise HollowBudgetError('source mesh face/vertex budget exceeded before construction')
    vertices=[];outer=[];inner={};cx,cy,cz=source.center
    def ring(y,r):
        start=len(vertices)
        vertices.extend((cx+r*cos(2*pi*j/segments),cy+y,cz+r*sin(2*pi*j/segments)) for j in range(segments))
        return tuple(range(start,start+segments))
    for y,o,i in source.stations:outer.append(ring(y,o))
    for k in range(floor,n):
        y,o,i=source.stations[k];inner[k]=ring(y,i)
    faces=[];roles=[]
    def add(face,role):faces.append(tuple(face));roles.append(role)
    for k in range(n-1):
        for j in range(segments):
            q=(j+1)%segments;add((outer[k][j],outer[k+1][j],outer[k+1][q],outer[k][q]),'outer')
    for k in range(floor,n-1):
        for j in range(segments):
            q=(j+1)%segments;add((inner[k][q],inner[k+1][q],inner[k+1][j],inner[k][j]),'inner')
    for k,up in ((n-1,True),*((((0,False),) if floor==0 else ()))):
        for j in range(segments):
            q=(j+1)%segments;face=(outer[k][q],inner[k][q],inner[k][j],outer[k][j])
            add(tuple(reversed(face)) if up else face,'top_rim' if up else 'bottom_rim')
    if floor:
        add(inner[floor][::-1],'floor')
        add(outer[0],'bottom')
    mesh=Mesh(tuple(vertices),tuple(faces))
    return HollowMesh(source,mesh,tuple(roles),tuple(_normal(mesh.vertices,f) for f in mesh.faces),segments)


@dataclass(frozen=True)
class HollowPiece:
    role: str
    fill: str
    commands: tuple
    polygons: tuple
    native_polygons: tuple
    source_faces: tuple
    native_displacement_px: float


@dataclass(frozen=True)
class PreparedHollow:
    source: HollowProfile
    camera: Camera
    material: HollowMaterial
    options: HollowOptions
    budget: HollowBudget
    geometry: HollowMesh
    pieces: tuple
    outline_polygons: tuple
    bounds: tuple
    anchors: tuple
    costs: tuple
    evidence: tuple
    source_sha256: str

    def record(self):
        return {'protocol':'opaque_hollow_PL_v1','source':asdict(self.source),'camera':asdict(self.camera),
            'material':asdict(self.material),'options':asdict(self.options),'budget':asdict(self.budget),
            'source_sha256':self.source_sha256,'segments':self.geometry.segments,'pieces':[asdict(p) for p in self.pieces],
            'anchors':dict(self.anchors),'bounds':self.bounds,'costs':dict(self.costs),'evidence':dict(self.evidence),
            'outline_polygons':self.outline_polygons,'powerpoint':'not run'}


def _raw_visibility(layers,camera,material,budget):
    """Narrow bridge to existing bounded visibility *before* face quantization.

    The mature public emitter preflights each individual face; near-coincident
    wall/rim contacts can fail that grid before same-role merge. Reuse its
    actual projector/collision/index/depth-occluder kernels, then perform only
    their existing polygon subtraction. No local depth or intersection solver
    is implemented here. Final merged output still gets native preflight.
    This adapter is coupled to the recorded mesh_visibility source hash.
    """
    from mesh_visibility import (_project,_occluders,_Execution,_Counter,_AABBIndex,
        VisibilityIndexBudget,VisibilityTolerance)
    from shapely import union_all,difference
    from shapely.geometry import GeometryCollection
    from shapely.affinity import translate
    tolerance=VisibilityTolerance(depth=1e-6,area_px2=1e-7,min_feature_px=.001,overlay_grid_px=1e-9)
    execution=_Execution('indexed',VisibilityIndexBudget());counter=_Counter(budget,execution)
    projected,_,_,diagnostics=_project(layers,camera,material.light,material.ambient,None,tolerance,counter)
    faces=tuple((face,polygon) for face,polygon in projected if face.front_facing)
    index=_AABBIndex(tuple(p.bounds for _,p in faces),execution)
    try:occluders,evidence=_occluders(faces,tolerance,counter,index)
    finally:index.close()
    result=[]
    for (face,polygon),blocks in zip(faces,occluders):
        merged=union_all(blocks,grid_size=tolerance.overlay_grid_px) if blocks else GeometryCollection()
        region=difference(polygon,merged,grid_size=tolerance.overlay_grid_px)
        # Charge generated regions under the same kernel work budget, before
        # collecting/merging them. No sliver deletion or per-face native path.
        from mesh_visibility import _charge
        _charge(merged,counter);_charge(region,counter)
        if region.is_empty:continue
        if region.geom_type not in ('Polygon','MultiPolygon') or not region.is_valid:
            raise HollowError('raw visible source region is nonpolygonal/invalid')
        result.append((face,translate(region,xoff=camera.origin[0],yoff=camera.origin[1])))
    if not result:raise HollowError('no visible hollow source faces')
    return tuple(result),(('counters',tuple(sorted(counter.counts.items()))),
        ('execution',execution.record()),('depth_pairs',len(evidence)),('diagnostic_faces',len(diagnostics)))


def prepare_hollow(source,camera,*,material=HollowMaterial(),options=HollowOptions(),budget=HollowBudget()):
    if type(source) is not HollowProfile or type(camera) is not Camera or camera.projection!='orthographic':
        raise HollowError('exact HollowProfile and orthographic Camera required')
    if type(material) is not HollowMaterial or type(options) is not HollowOptions or type(budget) is not HollowBudget:
        raise HollowError('exact material/options/budget records required')
    source=HollowProfile(**asdict(source));camera=Camera(**asdict(camera))
    material=HollowMaterial(**asdict(material));options=HollowOptions(**asdict(options));budget=HollowBudget(**asdict(budget))
    for value in (camera.azimuth,camera.elevation,camera.scale,*camera.origin):_number(value,'camera',-1e6,1e6)
    if abs(camera.view_direction[1])<.08:raise HollowError('end apertures are edge-on; abs(view.y)>=.08 required')
    radius=max(row[1] for row in source.stations)
    if camera.scale*radius<.5:raise HollowError('projected radial extent is below .5px')
    required=ceil(pi/acos(max(-1.,1-options.sagitta_px/(camera.scale*radius))))
    segments=max(12,4*ceil(required/4))
    geometry=build_hollow_mesh(source,segments,budget=budget)
    try:
        from shapely import union_all
        from shapely.geometry import Polygon
    except ImportError as error:raise HollowError('hollow preparation requires optional Shapely geometry runtime') from error
    from mesh_visibility import VisibilityBudget
    from planar_geometry import PolygonRegion
    from path_regions import prepare_native,RegionBudget
    # Keep one connected manifold layer so existing visibility retains shared
    # vertex adjacency across rims/inner/outer roles. Material is assigned from
    # the same world normals after visibility; no duplicate coincident meshes.
    layers=(MeshLayer('hollow',geometry.mesh,material.outer),)
    vb=VisibilityBudget(max_layers=1,max_faces=budget.max_faces,max_vertices=budget.max_vertices,
        max_indices=budget.max_faces*8,max_face_vertices=budget.max_segments,
        max_pair_tests=budget.max_pair_tests,max_collision_tests=budget.max_collision_tests,
        max_work_vertices=budget.max_work_vertices,max_output_vertices=12000,
        max_shapes=budget.max_faces+1,max_path_commands=budget.max_path_commands)
    visible,statistics=_raw_visibility(layers,camera,material,vb)
    buckets={}
    for face,region in visible:
        role=geometry.face_roles[face.source[1]]
        base=getattr(material,'rim' if role.endswith('_rim') else role)
        brightness=material.ambient+(1-material.ambient)*max(0,sum(a*b for a,b in zip(face.normal,material.light)))
        fill=''.join(f'{round(int(base[i:i+2],16)*brightness):02X}' for i in (0,2,4))
        key=(role,fill);buckets.setdefault(key,[]).append((face,region))
    pieces=[];commands=points=0;merge_error=0.
    for (role,fill),regions in sorted(buckets.items()):
        merged=union_all([region for _,region in regions],grid_size=1e-9)
        reduced=merged.simplify(options.merge_simplify_px,preserve_topology=True)
        delta=merged.boundary.hausdorff_distance(reduced.boundary)
        if delta>options.merge_simplify_px+1e-9:raise HollowError('merged boundary simplification exceeds allowance')
        def topology(g):return (len(g.geoms),sum(len(p.interiors) for p in g.geoms)) if hasattr(g,'geoms') else (1,len(g.interiors))
        if topology(merged)!=topology(reduced):raise HollowError('merged simplification changes island/hole topology')
        merge_error=max(merge_error,delta);merged=reduced
        # A same-color union can contain islands which touch only at one source
        # vertex. Keep one native shape per positive-area connected polygon,
        # rather than encoding a non-simple compound boundary or altering it.
        components=tuple(merged.geoms) if hasattr(merged,'geoms') else (merged,)
        for component in components:
            page=PolygonRegion.from_geometry(component,max_vertices=12000)
            native=prepare_native(page,min_feature=options.min_feature_px,max_path_commands=budget.max_path_commands,
                budget=RegionBudget(max_vertices=12000))
            if native.max_vertex_displacement>options.quantization_px:raise HollowError('native displacement exceeds explicit quantization target')
            commands+=len(native.commands);points+=native.vertex_count
            if commands>budget.max_path_commands or points>12000:raise HollowBudgetError('merged output command/vertex budget exceeded')
            pieces.append(HollowPiece(role,fill,native.commands,page.polygons,native.quantized_polygons,
                tuple(face.source[1] for face,region in regions if region.intersection(component).area>1e-8),native.max_vertex_displacement))
    if len(pieces)+1>budget.max_shapes:raise HollowBudgetError('merged native shape budget exceeded')
    anchors=[]
    for name,y in (('lower_axis',source.stations[0][0]),('upper_axis',source.stations[-1][0]),
                   ('cavity_floor_axis',source.stations[source.floor_index][0])):
        world=(source.center[0],source.center[1]+y,source.center[2]);anchors.append((name,(world,camera.project(world)[:2])))
    k=source.floor_index;y0=source.stations[k][0];y1=source.stations[-1][0]
    world=(source.center[0],source.center[1]+(y0+y1)/2,source.center[2]);anchors.append(('cavity_axis',(world,camera.project(world)[:2])))
    upper_y,outer_r,inner_r=source.stations[-1]
    for name,r in (('inner_upper_rim',inner_r),('outer_upper_rim',outer_r)):
        world=(source.center[0]+r,source.center[1]+upper_y,source.center[2]);anchors.append((name,(world,camera.project(world)[:2])))
    sagitta=camera.scale*radius*(1-cos(pi/segments))
    raw_union=union_all([region for _,region in visible],grid_size=1e-9)
    native_union=union_all([Polygon(s,h) for p in pieces for s,h in p.native_polygons])
    evidence=(('circumference_sagitta_bound_px',sagitta),('radial_thickness_model',source.radial_thickness),
        ('bottom_thickness_model',source.bottom_thickness),('thickness_scope','radial separation, not general normal thickness'),
        ('world_axis','Y; source center translation; no implicit rotation'),('unit',source.unit),
        ('cavity_mode','through' if source.floor_index==0 else 'bottomed'),
        ('visibility','existing opaque local affine-depth engine; numeric predicates, no transparency'),
        ('native_displacement_px',max(p.native_displacement_px for p in pieces)),
        ('merge_simplify_measured_px',merge_error),
        ('raw_visible_area_px2',raw_union.area),('native_visible_area_px2',native_union.area),
        ('native_symmetric_difference_area_px2',raw_union.symmetric_difference(native_union).area),
        ('native_pair_overlap_area_px2',sum(Polygon(s,h).area for p in pieces for s,h in p.native_polygons)-native_union.area),
        ('unmerged_visible_faces',len(visible)),('visibility_statistics',statistics))
    costs=tuple(sorted({'source_vertices':len(geometry.mesh.vertices),'source_faces':len(geometry.mesh.faces),
        'shapes':1+len(pieces),'path_commands':commands,'native_vertices':points,'gradient_stops':0}.items()))
    digest=sha256(json.dumps((asdict(source),asdict(camera),asdict(material),asdict(options)),sort_keys=True,allow_nan=False).encode()).hexdigest()
    outline=PolygonRegion.from_geometry(native_union,max_vertices=12000).polygons
    bounds=native_union.bounds
    return PreparedHollow(source,camera,material,options,budget,geometry,tuple(pieces),outline,
        bounds,tuple(anchors),costs,evidence,digest)


def emit_hollow(canvas,name,prepared):
    """Replay frozen plan, preserve all original XML node handles on failure."""
    _id(name,'name')
    if type(prepared) is not PreparedHollow:raise HollowError('exact prepared hollow required')
    expected=prepare_hollow(prepared.source,prepared.camera,material=prepared.material,options=prepared.options,budget=prepared.budget)
    if prepared!=expected:raise HollowError('hollow plan differs from deterministic source replay')
    from lxml import etree
    from edit_native import set_semantic_metadata
    tree=canvas.slide.shapes._spTree;order=tuple(tree);raw=etree._Element.text
    snapshot=tuple((n,n.tag,tuple(n.attrib.items()),raw.__get__(n),n.tail,tuple(n)) for n in canvas.slide._element.iter())
    try:
        shapes=[]
        for i,piece in enumerate(prepared.pieces):
            shape=canvas.path(f'{name} / {piece.role}:{i}',piece.commands,piece.fill,None,0)
            set_semantic_metadata(shape,{'role':piece.role,'source_id':prepared.source.source_id,
                'source_sha256':prepared.source_sha256,'face_sources':piece.source_faces,'edit_cost_shapes':1})
            shapes.append(shape)
        group=canvas.group(name,shapes)
        set_semantic_metadata(group,{'role':'hollow-revolution','source_id':prepared.source.source_id,
            'source_sha256':prepared.source_sha256,'cavity_mode':'through' if prepared.source.floor_index==0 else 'bottomed'})
        for n,tag,attrs,text,tail,children in snapshot:
            want=order+(group._element,) if n is tree else children
            if n.tag!=tag or tuple(n.attrib.items())!=attrs or raw.__get__(n)!=text or n.tail!=tail or tuple(n)!=want:
                raise HollowError('hollow emission changed existing slide XML/topology')
        return group
    except Exception:
        for n,tag,attrs,text,tail,children in snapshot:
            for child in tuple(n):n.remove(child)
            if n.tag!=tag:n.tag=tag
            n.attrib.clear();n.attrib.update(attrs);raw.__set__(n,text);n.tail=tail
        for n,tag,attrs,text,tail,children in snapshot:
            for child in children:n.append(child)
        raise
