# SPDX-License-Identifier: MIT
"""Bounded face-soup directional shadows on a real polygonal receiver.

Directions point TOWARD the light. Each direction unions every occluder before
clipping. Equal-weight visibility samples become disjoint coverage-count areas,
not source-over layers. Import is independent of optional Shapely.
"""
from dataclasses import asdict, dataclass, fields
from hashlib import sha256
import json
from math import fsum, hypot, isfinite

from lxml import etree
from planar_geometry import PolygonRegion
from path_regions import RegionBudget, prepare_native
from spatial_geometry import Camera, Mesh

NATIVE_ERROR_LIMITS = (('vertex_displacement_px', .002),
                       ('pair_overlap_area_px2', .02),
                       ('receiver_leakage_area_px2', .1))


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(label + ' requires finite numbers')
    return float(value)


def _vector(value, label, size=3):
    if not isinstance(value, (tuple, list)) or len(value) != size:
        raise ValueError(label + ' requires ' + str(size) + ' coordinates')
    return tuple(_number(x, label) for x in value)


def _dot(a, b):
    return fsum(x*y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _unit(value, label):
    value = _vector(value, label)
    length = hypot(*value)
    if not isfinite(length) or length < 1e-12:
        raise ValueError(label + ' must be nonzero')
    return tuple(x/length for x in value)


def _identity(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError(label + ' must be a nonempty string up to 256 characters')
    if any(not (0x20 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF) for c in value):
        raise ValueError(label + ' contains invalid XML characters')
    return value


@dataclass(frozen=True)
class ReceiverPlane:
    origin: tuple = (0, 0, 0)
    u: tuple = (1, 0, 0)
    v: tuple = (0, 0, -1)

    def __post_init__(self):
        for key in ('origin', 'u', 'v'):
            object.__setattr__(self, key, _vector(getattr(self, key), key))
        if any(abs(_dot(x, x)-1) > 1e-10 for x in (self.u, self.v)) or abs(_dot(self.u, self.v)) > 1e-10:
            raise ValueError('receiver u/v must be orthonormal unit vectors')

    @property
    def normal(self):
        return _cross(self.u, self.v)

    def world(self, uv):
        return tuple(o+x*uv[0]+y*uv[1] for o, x, y in zip(self.origin, self.u, self.v))


@dataclass(frozen=True)
class ShadowOccluder:
    identity: str
    mesh: Mesh
    source: str

    def __post_init__(self):
        _identity(self.identity, 'occluder identity'); _identity(self.source, 'occluder source')
        if type(self.mesh) is not Mesh:
            raise ValueError('occluder mesh must be an explicit Mesh')
        # Copy and revalidate; frozen dataclasses alone do not certify payloads.
        vertices = tuple(_vector(p, 'mesh vertex') for p in self.mesh.vertices)
        object.__setattr__(self, 'mesh', Mesh(vertices, self.mesh.faces))


@dataclass(frozen=True)
class ShadowLight:
    directions: tuple = ((-1, 2, 1),)

    def __post_init__(self):
        if not isinstance(self.directions, (tuple, list)) or not 1 <= len(self.directions) <= 9:
            raise ValueError('light requires 1..9 equal-weight directions')
        object.__setattr__(self, 'directions', tuple(_unit(d, 'light direction') for d in self.directions))


@dataclass(frozen=True)
class ShadowStyle:
    rgb: str = '223344'
    opacity: float = .32

    def __post_init__(self):
        rgb = self.rgb
        if not isinstance(rgb, str) or len(rgb) != 6 or any(c not in '0123456789abcdefABCDEF' for c in rgb):
            raise ValueError('shadow rgb requires six hex digits')
        object.__setattr__(self, 'rgb', rgb.upper())
        value = _number(self.opacity, 'opacity')
        if not 0 < value <= 1:
            raise ValueError('opacity must be in (0,1]')
        object.__setattr__(self, 'opacity', value)


@dataclass(frozen=True)
class ShadowBudget:
    max_occluders: int = 64
    max_vertices: int = 8192
    max_faces: int = 1024
    max_samples: int = 9
    max_projected_vertices: int = 65536
    max_booleans: int = 12000
    max_intermediate_vertices: int = 500000
    max_region_vertices: int = 12000
    max_shapes: int = 128
    max_commands: int = 12000

    def __post_init__(self):
        caps = (64, 8192, 1024, 9, 65536, 12000, 500000, 12000, 128, 12000)
        for field, cap in zip(fields(self), caps):
            value = getattr(self, field.name)
            if type(value) is not int or not 1 <= value <= cap:
                raise ValueError(field.name + ' must be a positive integer, only reducible from ' + str(cap))


@dataclass(frozen=True)
class ShadowCost:
    input_vertices: int
    input_faces: int
    samples: int
    projected_vertices: int
    reserved_booleans: int
    booleans: int
    intermediate_vertices: int
    shapes: int
    commands: int
    zero_area_face_projections: int
    boundary_only_results: int


@dataclass(frozen=True)
class CoverageLayer:
    count: int
    alpha: float
    native_alpha: int
    commands: tuple
    polygons: tuple
    quantized_polygons: tuple
    area: float
    native_area: float
    max_vertex_displacement: float


@dataclass(frozen=True)
class PreparedPlanarShadows:
    receiver: ReceiverPlane
    domain: tuple
    occluders: tuple
    camera: Camera
    light: ShadowLight
    style: ShadowStyle
    budget: ShadowBudget
    min_feature: float
    min_light_cosine: float
    min_view_cosine: float
    frame: tuple
    layers: tuple
    bounds: tuple
    cost: ShadowCost
    source_sha256: str
    native_overlap_area: float
    native_receiver_leakage_area: float
    native_area_error_envelope: float
    native_error_limits: tuple
    max_alpha_quantization_error: float

    def record(self):
        return asdict(self)


def _count(region):
    return sum(len(shell)+sum(map(len, holes)) for shell, holes in region.polygons)


class _Work:
    def __init__(self, budget):
        self.budget = budget; self.vertices = 0; self.booleans = 0; self.boundary = 0

    def charge(self, count):
        self.vertices+=count
        if self.vertices>self.budget.max_intermediate_vertices:
            raise ValueError('shadow intermediate vertex budget exceeded')

    def check(self, geometry):
        if not geometry.is_valid or not isfinite(geometry.area):
            raise ValueError('invalid or nonfinite GEOS shadow result')
        if geometry.is_empty or geometry.area == 0:
            if not geometry.is_empty: self.boundary += 1
            return PolygonRegion.empty(max_vertices=self.budget.max_region_vertices)
        if geometry.geom_type == 'GeometryCollection':
            # Coverage is an AREA measure. Coincident partition boundaries can
            # return polygons plus lines/points: retain every polygon and count
            # each zero-area component explicitly (never repair area geometry).
            from shapely.geometry import MultiPolygon
            polygons=[]; pending=list(geometry.geoms)
            while pending:
                item=pending.pop()
                if item.geom_type in ('GeometryCollection','MultiPolygon'):
                    pending.extend(item.geoms)
                elif item.geom_type=='Polygon': polygons.append(item)
                elif item.area==0: self.boundary+=1
                else: raise ValueError('unexpected positive-area shadow component')
                if len(pending)+len(polygons)>self.budget.max_region_vertices:
                    raise ValueError('shadow collection budget exceeded')
            geometry=MultiPolygon(polygons)
        result = PolygonRegion.from_geometry(geometry, max_vertices=self.budget.max_region_vertices)
        self.charge(_count(result))
        return result

    def op(self, kind, a, b):
        self.booleans += 1
        self.vertices += _count(a)+_count(b)
        if self.booleans > self.budget.max_booleans or self.vertices > self.budget.max_intermediate_vertices:
            raise ValueError('shadow Boolean/work budget exceeded')
        return self.check(getattr(a.to_geometry(), kind)(b.to_geometry()))


def _canonical_region(region, budget):
    if not isinstance(region, PolygonRegion):
        raise ValueError('receiver domain must be PolygonRegion in receiver u/v coordinates')
    result = PolygonRegion.from_polygons(region.polygons, max_vertices=budget.max_region_vertices)
    if result.is_empty:
        raise ValueError('receiver domain must have positive area')
    return result


def _validate_face(mesh, face, budget):
    points = tuple(mesh.vertices[i] for i in face)
    normal = _unit(_cross(_sub(points[1], points[0]), _sub(points[2], points[0])), 'face normal')
    axis = _unit(_sub(points[1], points[0]), 'face edge')
    other = _cross(normal, axis)
    local = tuple((_dot(_sub(p, points[0]), axis), _dot(_sub(p, points[0]), other)) for p in points)
    scale = max(1., *(hypot(*_sub(p, points[0])) for p in points))
    if any(abs(_dot(_sub(p, points[0]), normal)) > 1e-10*scale for p in points):
        raise ValueError('shadow faces must be planar')
    poly = PolygonRegion(local, max_vertices=budget.max_region_vertices)
    turns = [((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])) for a,b,c in zip(local,local[1:]+local[:1],local[2:]+local[:2])]
    if any(t <= 1e-12*scale*scale for t in turns):
        raise ValueError('shadow faces must be strictly convex simple polygons or triangles')
    return poly


def _screen_region(region, receiver, camera, budget):
    def ring(points):
        return tuple(camera.project(receiver.world(p))[:2] for p in points)
    return PolygonRegion.from_polygons(tuple((ring(s), tuple(ring(h) for h in holes)) for s,holes in region.polygons), max_vertices=budget.max_region_vertices)


def _shared_native(region, frame, budget, min_feature):
    """One shared Canvas/DrawingML frame makes shared boundaries quantize alike."""
    # Existing preflight certifies the ordinary path too; shared mapping below
    # is separately validated and is the mapping actually emitted.
    for part in region.polygons:
        prepare_native(PolygonRegion.from_polygons((part,)), min_feature=min_feature,
                       max_path_commands=budget.max_commands,
                       budget=RegionBudget(max_vertices=budget.max_region_vertices))
    left, top, width, height = frame
    gw, gh = round(width*1000), round(height*1000)
    ox, oy, ex, ey = (round(v*10160)/10160 for v in frame)
    commands=[]; parts=[]; displacement=0.
    for shell, holes in region.polygons:
        native=[]
        for ring_index,ring in enumerate((shell,*holes)):
            grid=tuple((round((x-left)*1000),round((y-top)*1000)) for x,y in ring)
            if len(set(grid)) != len(grid):
                raise ValueError('shared native vertices collapse')
            area2=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(grid,grid[1:]+grid[:1]))
            if area2==0 or (area2>0)!=(ring_index==0):
                raise ValueError('shared native winding changes or collapses')
            mapped=tuple((ox+x*ex/gw,oy+y*ey/gh) for x,y in grid)
            displacement=max(displacement,*(hypot(x-a,y-b) for (x,y),(a,b) in zip(ring,mapped)))
            native.append(mapped)
            commands.extend((('M',*ring[0]),*(('L',*p) for p in ring[1:]),('Z',)))
        parts.append((native[0],tuple(native[1:])))
    quantized=PolygonRegion.from_polygons(tuple(parts),max_vertices=budget.max_region_vertices)
    if quantized.to_geometry().minimum_clearance < min_feature:
        raise ValueError('shared native minimum feature below min_feature')
    if len(commands)>budget.max_commands:
        raise ValueError('shadow command budget exceeded')
    return tuple(commands),quantized,displacement


def prepare_planar_shadows(receiver, domain, occluders, camera, *, light=ShadowLight(),
                           style=ShadowStyle(), budget=ShadowBudget(), min_feature=.001,
                           min_light_cosine=1e-5, min_view_cosine=1e-5):
    """Pure finite preparation. World units and receiver u/v units are shared.

    A mesh is interpreted as the union of opaque convex faces (sheets allowed),
    never implicitly as a watertight, non-self-intersecting solid.
    """
    if type(receiver) is not ReceiverPlane or type(camera) is not Camera or type(light) is not ShadowLight or type(style) is not ShadowStyle or type(budget) is not ShadowBudget:
        raise ValueError('expected typed receiver/camera/light/style/budget')
    receiver=ReceiverPlane(receiver.origin,receiver.u,receiver.v)
    for key in ('azimuth','elevation','scale','focal_distance','near'):
        _number(getattr(camera,key),'camera '+key)
    _vector(camera.origin,'camera origin',2)
    camera=Camera(**asdict(camera)); budget=ShadowBudget(**asdict(budget))
    # Light is already normalized; do not renormalize its rounded unit values
    # on replay, since normalization is not bitwise idempotent.
    for d in light.directions:
        _vector(d,'light');
        if abs(_dot(d,d)-1)>1e-12: raise ValueError('invalid normalized light')
    if type(light.directions) is not tuple or any(type(d) is not tuple for d in light.directions):
        raise ValueError('light directions must be immutable')
    ShadowStyle(**asdict(style))
    for value,label in ((min_feature,'min_feature'),(min_light_cosine,'min_light_cosine'),(min_view_cosine,'min_view_cosine')):
        _number(value,label)
        if not 0 < value <= 1: raise ValueError(label+' must be in (0,1]')
    if camera.projection != 'orthographic': raise ValueError('planar shadows require orthographic camera')
    if _dot(receiver.normal,camera.view_direction) < min_view_cosine:
        raise ValueError('receiver is back-facing, edge-on or near edge-on to camera')
    if not isinstance(occluders,(tuple,list)) or not 1<=len(occluders)<=budget.max_occluders:
        raise ValueError('occluder budget exceeded or no occluders')
    if any(type(o) is not ShadowOccluder for o in occluders): raise ValueError('expected ShadowOccluder')
    if any(type(o.mesh) is not Mesh for o in occluders): raise ValueError('expected source Mesh')
    if len({o.identity for o in occluders}) != len(occluders): raise ValueError('duplicate occluder identity')
    nv=sum(len(o.mesh.vertices) for o in occluders); nf=sum(len(o.mesh.faces) for o in occluders); ns=len(light.directions)
    pv=sum(sum(map(len,o.mesh.faces)) for o in occluders)*ns
    reserved=ns*(nf+1)+3*ns*(ns+1)//2
    if nv>budget.max_vertices or nf>budget.max_faces or ns>budget.max_samples or pv>budget.max_projected_vertices or reserved>budget.max_booleans:
        raise ValueError('shadow preflight input/projection/Boolean budget exceeded')
    occluders=tuple(ShadowOccluder(o.identity,o.mesh,o.source) for o in occluders)
    domain=_canonical_region(domain,budget); work=_Work(budget)
    work.check(domain.to_geometry())
    for o in occluders:
        for p in o.mesh.vertices:
            if _dot(_sub(p,receiver.origin),receiver.normal)<0:
                raise ValueError('occluder vertex crosses or lies below receiver plane')
        for face in o.mesh.faces: work.check(_validate_face(o.mesh,face,budget).to_geometry())
    for direction in light.directions:
        if _dot(receiver.normal,direction)<=min_light_cosine:
            raise ValueError('light must be strictly above receiver with bounded incidence')
    levels={0:domain}; zero=0
    for direction in light.directions:
        shadow=PolygonRegion.empty(max_vertices=budget.max_region_vertices)
        denominator=_dot(receiver.normal,direction)
        for o in occluders:
            for face in o.mesh.faces:
                face_points=tuple(o.mesh.vertices[i] for i in face)
                incidence=_dot(_unit(_cross(_sub(face_points[1],face_points[0]),_sub(face_points[2],face_points[0])),'face normal'),direction)
                if incidence==0:
                    zero+=1; continue
                if abs(incidence)<1e-12:
                    raise ValueError('face projection is numerically near edge-on')
                ring=[]
                for i in face:
                    p=o.mesh.vertices[i]; distance=_dot(_sub(p,receiver.origin),receiver.normal)/denominator
                    hit=tuple(x-distance*d for x,d in zip(p,direction)); delta=_sub(hit,receiver.origin)
                    ring.append((_dot(delta,receiver.u),_dot(delta,receiver.v)))
                area=fsum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:]+ring[:1]))/2
                if abs(area)<=1e-12:
                    raise ValueError('face shadow projection is numerically degenerate')
                piece=work.check(PolygonRegion(ring,max_vertices=budget.max_region_vertices).to_geometry())
                shadow=work.op('union',shadow,piece)
        shadow=work.op('intersection',shadow,domain)
        new={}
        def add(k,value):
            if value.is_empty: return
            new[k]=work.op('union',new[k],value) if k in new else value
        for k,old in sorted(levels.items()):
            add(k,work.op('difference',old,shadow))
            add(k+1,work.op('intersection',old,shadow))
        levels=new
    screen_domain=_screen_region(domain,receiver,camera,budget)
    work.charge(_count(screen_domain))
    left,top,right,bottom=screen_domain.to_geometry().bounds
    frame=(left,top,right-left,bottom-top)
    if min(frame[2:])<.1: raise ValueError('receiver frame below native precision')
    layers=[]; count_commands=0; quantized=[]
    _,native_domain,domain_displacement=_shared_native(screen_domain,frame,budget,min_feature)
    work.charge(_count(native_domain))
    for k,region in sorted(levels.items()):
        if k==0 or region.is_empty: continue
        screen=_screen_region(region,receiver,camera,budget)
        work.charge(_count(screen))
        alpha=style.opacity*(k/ns); native_alpha=round(alpha*100000)
        if native_alpha==0: raise ValueError('shadow opacity collapses at native precision')
        # Distinct point-touching islands use distinct editable paths. Their
        # positive-area disjointness is checked after common-grid quantization.
        for part in screen.polygons:
            island=PolygonRegion.from_polygons((part,),max_vertices=budget.max_region_vertices)
            commands,q,displacement=_shared_native(island,frame,budget,min_feature)
            work.charge(_count(q))
            layers.append(CoverageLayer(k,alpha,native_alpha,commands,island.polygons,q.polygons,island.area,q.area,displacement))
            quantized.append(q.to_geometry()); count_commands+=len(commands)
    if not layers: raise ValueError('all shadows miss receiver or have zero area')
    if len(layers)+1>budget.max_shapes or count_commands>budget.max_commands:
        raise ValueError('shadow output budget exceeded')
    # Second-stage foreseeable diagnostic work, now the island count is known.
    reserved+=len(layers)*(len(layers)-1)//2+len(layers)
    if reserved>budget.max_booleans:
        raise ValueError('shadow native diagnostic Boolean reservation exceeded')
    native_regions=[PolygonRegion.from_geometry(g,max_vertices=budget.max_region_vertices) for g in quantized]
    overlap=fsum(work.op('intersection',a,b).area for i,a in enumerate(native_regions) for b in native_regions[i+1:])
    leakage=fsum(work.op('difference',g,native_domain).area for g in native_regions)
    # Rounding an edge's split point can move it off the rounded unsplit edge.
    # Keep that measured leakage/overlap distinct from exact area partitions.
    # A segment-sweep envelope using measured maximum vertex displacement is
    # conservative for each simple polygon's symmetric difference; GEOS itself
    # remains double precision, not an interval-certified computation.
    from math import pi
    envelope=2*domain_displacement*screen_domain.to_geometry().length+pi*domain_displacement**2
    envelope+=fsum(2*x.max_vertex_displacement*PolygonRegion.from_polygons(x.polygons).to_geometry().length+pi*x.max_vertex_displacement**2 for x in layers)
    if overlap>envelope+1e-10 or leakage>envelope+1e-10:
        raise ValueError('native coverage overlaps or leaves receiver after quantization')
    if max(domain_displacement,*(l.max_vertex_displacement for l in layers))>NATIVE_ERROR_LIMITS[0][1] or overlap>NATIVE_ERROR_LIMITS[1][1] or leakage>NATIVE_ERROR_LIMITS[2][1]:
        raise ValueError('native shadow displacement/overlap/receiver leakage exceeds explicit measured limit')
    source={'receiver':asdict(receiver),'domain':domain.polygons,'occluders':[asdict(o) for o in occluders],
            'camera':asdict(camera),'light':asdict(light),'style':asdict(style),'budget':asdict(budget),
            'min_feature':min_feature,'min_light_cosine':min_light_cosine,'min_view_cosine':min_view_cosine}
    digest=sha256(json.dumps(source,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    cost=ShadowCost(nv,nf,ns,pv,reserved,work.booleans,work.vertices,len(layers)+1,count_commands,zero,work.boundary)
    bounds=tuple((min if i<2 else max)(layer.polygons[j][0][p][i%2] for layer in layers for j in range(len(layer.polygons)) for p in range(len(layer.polygons[j][0]))) for i in range(4))
    return PreparedPlanarShadows(receiver,domain.polygons,occluders,camera,light,style,budget,min_feature,min_light_cosine,min_view_cosine,frame,tuple(layers),bounds,cost,digest,overlap,leakage,envelope,NATIVE_ERROR_LIMITS,max(abs(x.alpha-x.native_alpha/100000) for x in layers))


def _snapshot(node):
    raw=etree._Element.text.__get__(node); tail=etree._Element.tail.__get__(node)
    return (node,node.tag,dict(node.attrib),raw,tail,tuple(_snapshot(c) for c in node))


def _restore(state):
    node,tag,attrib,raw,tail,children=state
    if node.tag!=tag: node.tag=tag
    node.attrib.clear(); node.attrib.update(attrib)
    etree._Element.text.__set__(node,raw); etree._Element.tail.__set__(node,tail)
    for child in tuple(node): node.remove(child)
    for child in children: _restore(child); node.append(child[0])


def _unchanged(state, *, appended=None):
    node,tag,attrib,raw,tail,children=state
    expected=tuple(c[0] for c in children)+(tuple(appended) if appended is not None else ())
    return (node.tag==tag and dict(node.attrib)==attrib and etree._Element.text.__get__(node)==raw
            and etree._Element.tail.__get__(node)==tail and tuple(node)==expected
            and all(_unchanged(c) for c in children))


def emit_planar_shadows(canvas, name, prepared):
    """Append one semantic group; caller draws receiver BEFORE and blockers AFTER.

    Replays all preparation before Canvas calls. No automatic global scene
    reordering, scene transparency, receiver lighting or live rerouting.
    """
    _identity(name,'shadow group name')
    if type(prepared) is not PreparedPlanarShadows or type(prepared.layers) is not tuple or any(type(x) is not CoverageLayer for x in prepared.layers):
        raise ValueError('expected immutable PreparedPlanarShadows')
    expected=prepare_planar_shadows(prepared.receiver,PolygonRegion.from_polygons(prepared.domain),prepared.occluders,prepared.camera,
        light=prepared.light,style=prepared.style,budget=prepared.budget,min_feature=prepared.min_feature,
        min_light_cosine=prepared.min_light_cosine,min_view_cosine=prepared.min_view_cosine)
    if expected!=prepared: raise ValueError('shadow plan integrity replay failed')
    root=canvas.slide._element; state=_snapshot(root); tree=canvas.slide.shapes._spTree
    old=tuple(tree); shapes=[]
    A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
    try:
        left,top,width,height=prepared.frame
        for index,layer in enumerate(prepared.layers):
            shape=canvas.path(name+' / coverage '+str(layer.count)+' of '+str(prepared.cost.samples)+' / island '+str(index+1),layer.commands,(prepared.style.rgb,layer.alpha*100),None)
            pr=shape._element.spPr; xfrm=pr.find(A+'xfrm')
            color=pr.find(A+'solidFill/'+A+'srgbClr')
            alpha=color.find(A+'alpha')
            if alpha is None: alpha=etree.SubElement(color,A+'alpha')
            alpha.set('val',str(layer.native_alpha))
            for key,values in (('off',(left,top)),('ext',(width,height))):
                child=xfrm.find(A+key)
                for attr,value in zip(('x','y') if key=='off' else ('cx','cy'),values): child.set(attr,str(round(value*10160)))
            path=pr.find(A+'custGeom/'+A+'pathLst/'+A+'path')
            path.set('w',str(round(width*1000))); path.set('h',str(round(height*1000)))
            for command,element in zip(layer.commands,path):
                if command[0]!='Z':
                    point=element.find(A+'pt'); point.set('x',str(round((command[1]-left)*1000))); point.set('y',str(round((command[2]-top)*1000)))
            shapes.append(shape)
        group=canvas.group(name,shapes)
        # Verify full slide topology/identities, permitting exactly one root
        # appended to spTree. Raw XML properties retain original node handles.
        def allowed(s):
            if s[0] is tree: return _unchanged(s,appended=(group._element,))
            return (s[0].tag==s[1] and dict(s[0].attrib)==s[2] and etree._Element.text.__get__(s[0])==s[3]
                    and etree._Element.tail.__get__(s[0])==s[4] and tuple(s[0])==tuple(c[0] for c in s[5]) and all(allowed(c) for c in s[5]))
        if tuple(tree)!=old+(group._element,) or not allowed(state):
            raise ValueError('shadow emission mutated existing slide content')
        return group
    except BaseException:
        _restore(state)
        raise
