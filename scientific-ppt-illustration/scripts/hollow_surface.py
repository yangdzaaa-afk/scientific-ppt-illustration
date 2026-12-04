# SPDX-License-Identifier: MIT
"""Continuous native color fields on a bounded same-source hollow cylinder.

Geometry is the existing closed HollowMesh and opaque local visibility. Only
the visual normal field changes from flat sector normals to analytic cylinder
normals. No extra faces, stroke, opaque hole paint or pixel seam claim is used.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import cos, hypot, isfinite, radians, sin, sqrt
from pathlib import Path

from hollow_revolution import (HollowProfile, HollowMaterial, HollowOptions,
    HollowBudget, HollowError, _raw_visibility, prepare_hollow)
from spatial_geometry import Camera, MeshLayer
from native_color_field import (FieldBudget, NativeFieldFill, fit_ramp,
    compile_field, lattice_frame)


class HollowSurfaceError(HollowError):
    pass


class HollowSurfaceBudgetError(HollowSurfaceError):
    pass


@dataclass(frozen=True)
class SurfaceOptions:
    color_error: float = 2.
    min_feature_px: float = .01
    quantization_px: float = .002

    def __post_init__(self):
        for key, lo, hi in (('color_error', .5, 3.), ('min_feature_px', .001, 1.),
                            ('quantization_px', .0007, .002)):
            value = getattr(self, key)
            if type(value) not in (int, float) or not isfinite(value) or not lo <= value <= hi:
                raise HollowSurfaceError(key + ' outside explicit finite domain')


@dataclass(frozen=True)
class SurfaceBudget:
    max_shapes: int = 24
    max_path_commands: int = 6000
    max_gradient_stops: int = 128
    max_color_samples: int = 40000

    def __post_init__(self):
        for key in self.__dataclass_fields__:
            v = getattr(self, key)
            if type(v) is not int or not 1 <= v <= getattr(type(self), key):
                raise HollowSurfaceBudgetError(key + ' outside hard resource cap')


@dataclass(frozen=True)
class SurfacePiece:
    role: str
    commands: tuple
    polygons: tuple
    native_polygons: tuple
    fill: object
    frame: object
    source_faces: tuple
    native_displacement_px: float


@dataclass(frozen=True)
class PreparedHollowSurface:
    source: HollowProfile
    camera: Camera
    material: HollowMaterial
    geometry_options: HollowOptions
    options: SurfaceOptions
    budget: SurfaceBudget
    mesh_budget: HollowBudget
    geometry: object
    pieces: tuple
    outline_polygons: tuple
    bounds: tuple
    anchors: tuple
    costs: tuple
    evidence: tuple
    source_sha256: str

    def record(self):
        return {'protocol': 'continuous_hollow_cylinder_v1',
            'source': asdict(self.source), 'camera': asdict(self.camera),
            'material': asdict(self.material), 'geometry_options': asdict(self.geometry_options),
            'options': asdict(self.options), 'budget': asdict(self.budget),
            'mesh_budget': asdict(self.mesh_budget), 'segments': self.geometry.segments,
            'source_sha256': self.source_sha256, 'pieces': [asdict(p) for p in self.pieces],
            'outline_polygons': self.outline_polygons, 'bounds': self.bounds,
            'anchors': dict(self.anchors), 'costs': dict(self.costs),
            'evidence': dict(self.evidence), 'powerpoint': 'not run'}


def _domain(source, camera):
    if type(source) is not HollowProfile or type(camera) is not Camera:
        raise HollowSurfaceError('exact HollowProfile and Camera required')
    # Revalidate records even if a caller bypassed the frozen dataclass guard.
    source = HollowProfile(**asdict(source)); camera = Camera(**asdict(camera))
    if camera.projection != 'orthographic' or not 5 <= abs(camera.elevation) <= 80:
        raise HollowSurfaceError('orthographic camera with 5<=abs(elevation)<=80 required')
    outer = source.stations[0][1]; inner = source.stations[-1][2]
    if any(row[1] != outer for row in source.stations) or any(
            row[2] != inner for row in source.stations[source.floor_index:]):
        raise HollowSurfaceError('continuous adapter supports constant outer/inner cylinder radii only')
    return source, camera


def _color(source, camera, material, role, q):
    """Encoded RGB comparison model; not PowerPoint-rendered pixels."""
    if role in ('outer', 'inner'):
        az = radians(camera.azimuth); t = sqrt(max(0., 1-min(1., max(-1., q))**2))
        transverse = q if role == 'outer' else -q
        normal = (transverse*cos(az)+t*sin(az), 0., -transverse*sin(az)+t*cos(az))
    else:
        normal = (0., -1. if role in ('bottom_rim', 'bottom') else 1., 0.)
    brightness = material.ambient+(1-material.ambient)*max(0.,sum(a*b for a,b in zip(normal,material.light)))
    base = getattr(material, 'rim' if role.endswith('_rim') else role)
    return tuple(int(base[i:i+2], 16)*brightness for i in (0, 2, 4))


def _commands(polygons):
    result = []
    for shell, holes in polygons:
        for ring in (shell, *holes):
            result.extend((('M', *ring[0]), *(('L', *p) for p in ring[1:]), ('Z',)))
    return tuple(result)


def _shared_partition(regions,options):
    """Node the complete role partition, round shared edges once, polygonize.

    This is an explicit common-boundary encoding step, not make_valid. Each
    positive area cell must overlap a declared source role; reject changed
    role topology, ambiguous assignments and features below the native target.
    """
    from shapely import union_all
    from shapely.geometry import LineString
    from shapely.ops import polygonize
    network=union_all([g.boundary for g in regions.values()],grid_size=1e-9)
    lines=tuple(network.geoms) if hasattr(network,'geoms') else (network,)
    edges=set();displacement=0.
    for line in lines:
        pts=tuple(line.coords)
        rounded=tuple((round(x*1016)/1016,round(y*1016)/1016) for x,y in pts)
        displacement=max(displacement,*(hypot(a[0]-b[0],a[1]-b[1]) for a,b in zip(pts,rounded)))
        for a,b in zip(rounded,rounded[1:]):
            if a!=b:edges.add(tuple(sorted((a,b))))
    # A shared edge has a single encoded polyline, irrespective of role. Noding
    # again can expose newly crossed edges; such non-lattice intersections are
    # rejected rather than snapped a second time.
    encoded=union_all([LineString(edge) for edge in sorted(edges)])
    for line in (tuple(encoded.geoms) if hasattr(encoded,'geoms') else (encoded,)):
        if any(abs(v*1016-round(v*1016))>1e-7 for p in line.coords for v in p):
            raise HollowSurfaceError('shared lattice creates a new nonlattice crossing')
    assigned={key:[] for key in regions}
    for cell in polygonize(encoded):
        weights=sorted(((cell.intersection(g).area,role) for role,g in regions.items()),reverse=True)
        if weights[0][0]<=0:raise HollowSurfaceError('shared lattice creates an unowned positive area cell')
        # Empty aperture cells are also polygonized. Keep them empty when their
        # overlap is boundary quantization only, never paint an actual hole.
        if weights[0][0]<cell.area/2:continue
        if len(weights)>1 and weights[1][0]>cell.area/2:
            raise HollowSurfaceError('shared lattice cell ownership is ambiguous')
        assigned[weights[0][1]].append(cell)
    def topology(g):
        parts=tuple(g.geoms) if hasattr(g,'geoms') else (g,)
        return len(parts),sum(len(p.interiors) for p in parts)
    output={}
    for role,original in regions.items():
        if not assigned[role]:raise HollowSurfaceError('shared lattice loses a visible role')
        g=union_all(assigned[role])
        if not g.is_valid or topology(g)!=topology(original):
            raise HollowSurfaceError('shared lattice changes semantic role topology')
        if original.boundary.hausdorff_distance(g.boundary)>options.quantization_px:
            raise HollowSurfaceError('shared boundary displacement exceeds target')
        output[role]=g
    if displacement>options.quantization_px:raise HollowSurfaceError('shared lattice displacement exceeds target')
    return output,displacement


def _native(component, options):
    """Global integer lattice, independently checked before XML emission.

    Shared endpoints round to the same global10EMU integer. Removal is limited
    to consecutive identical quantized vertices; winding/topology are checked.
    No repair, buffering, path widening or sliver deletion is performed.
    """
    from shapely.geometry import Polygon
    from planar_geometry import PolygonRegion
    page = PolygonRegion.from_geometry(component, max_vertices=1200)
    native = []; displacement = 0.
    for shell, holes in page.polygons:
        rings = []
        for index, ring in enumerate((shell, *holes)):
            quantized = tuple((round(x*1016)/1016, round(y*1016)/1016) for x,y in ring)
            displacement = max(displacement, *(hypot(a[0]-b[0],a[1]-b[1]) for a,b in zip(ring,quantized)))
            clean = tuple(p for i,p in enumerate(quantized) if p != quantized[i-1])
            if len(clean)<3 or len(set(clean))!=len(clean):
                raise HollowSurfaceError('global lattice collapses or repeats a ring vertex')
            area = sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(clean,clean[1:]+clean[:1]))
            if (area>0)!=(index==0):raise HollowSurfaceError('global lattice changes ring winding')
            rings.append(clean)
        polygon = Polygon(rings[0], rings[1:])
        if not polygon.is_valid or not polygon.boundary.is_simple or polygon.area<=0:
            raise HollowSurfaceError('global lattice changes polygon topology')
        if polygon.minimum_clearance < options.min_feature_px:
            raise HollowSurfaceError('global lattice minimum feature below explicit target')
        native.append((rings[0],tuple(rings[1:])))
    if displacement>options.quantization_px:raise HollowSurfaceError('global lattice exceeds displacement target')
    region=PolygonRegion.from_polygons(tuple(native)); geometry=Polygon(native[0][0],native[0][1])
    if len(native)!=1:raise HollowSurfaceError('one native path component expected')
    return page.polygons, region.polygons, _commands(region.polygons), displacement, geometry


def prepare_hollow_surface(source, camera, *, material=HollowMaterial(),
        geometry_options=HollowOptions(), options=SurfaceOptions(),
        budget=SurfaceBudget(), mesh_budget=HollowBudget()):
    """Prepare finite continuous native fields and same-source opaque regions.

    .geometry.mesh is the original closed source mesh for world shadows;
    .outline_polygons is the actual native visible region for label obstacles.
    Page transformations must be applied by changing camera origin/scale and
    repreparing. World stations/light and model units remain unchanged.
    """
    source,camera=_domain(source,camera)
    for value,cls in ((material,HollowMaterial),(geometry_options,HollowOptions),
                      (options,SurfaceOptions),(budget,SurfaceBudget),(mesh_budget,HollowBudget)):
        if type(value) is not cls:raise HollowSurfaceError('exact validated option/material/budget records required')
        cls(**asdict(value))
    # Public same-source baseline supplies mesh/anchors. Visibility is reused
    # before RGB merge/quantization through the recorded private kernel bridge.
    baseline=prepare_hollow(source,camera,material=material,options=geometry_options,budget=mesh_budget)
    from mesh_visibility import VisibilityBudget
    from shapely import union_all
    from shapely.geometry import Polygon
    from planar_geometry import PolygonRegion
    vb=VisibilityBudget(max_layers=1,max_faces=mesh_budget.max_faces,max_vertices=mesh_budget.max_vertices,
        max_indices=mesh_budget.max_faces*8,max_face_vertices=mesh_budget.max_segments,
        max_pair_tests=mesh_budget.max_pair_tests,max_collision_tests=mesh_budget.max_collision_tests,
        max_work_vertices=mesh_budget.max_work_vertices,max_output_vertices=12000,
        max_shapes=mesh_budget.max_faces+1,max_path_commands=mesh_budget.max_path_commands)
    visible,statistics=_raw_visibility((MeshLayer('hollow',baseline.geometry.mesh,material.outer),),camera,material,vb)
    buckets={}
    for face,region in visible:
        role=baseline.geometry.face_roles[face.source[1]]
        buckets.setdefault(role,[]).append((face.source[1],region))
    pieces=[]; count=stops=samples=0; dense_error=0.; raw_regions=[]
    field_budget=FieldBudget(max_samples=budget.max_color_samples)
    def charge():
        nonlocal samples
        samples+=1
        if samples>budget.max_color_samples:raise HollowSurfaceBudgetError('total color sample budget exceeded')
    az=radians(camera.azimuth)
    xc=camera.origin[0]+camera.scale*(source.center[0]*cos(az)-source.center[2]*sin(az))
    merged_roles={role:union_all([g for _,g in rows],grid_size=1e-9).simplify(0,preserve_topology=True)
                  for role,rows in buckets.items()}
    encoded_roles,shared_displacement=_shared_partition(merged_roles,options)
    for role,rows in sorted(buckets.items()):
        merged=encoded_roles[role];raw_regions.append(merged_roles[role])
        components=tuple(merged.geoms) if hasattr(merged,'geoms') else (merged,)
        ramp=None
        if role in ('outer','inner'):
            # The square-root endpoint slope is singular. Reserve fitting
            # headroom for between-station curvature and native stop encoding;
            # keep the caller's acceptance target unchanged and reject budgets.
            ramp=fit_ramp(lambda q:_color(source,camera,material,role,q),(-1.,1.),
                error=max(.5,options.color_error/2),budget=field_budget,charge=charge)
        for component in components:
            original,native,commands,displacement,g=_native(component,options)
            count+=len(commands)
            if count>budget.max_path_commands or len(pieces)+2>budget.max_shapes:
                raise HollowSurfaceBudgetError('native path/shape budget exceeded')
            frame=lattice_frame(commands)
            if ramp is None:
                fill=''.join(f'{round(v):02X}' for v in _color(source,camera,material,role,0))
            else:
                radius=source.stations[0][1] if role=='outer' else source.stations[-1][2]
                fill=compile_field((1/(camera.scale*radius),0.,-xc/(camera.scale*radius)),ramp,frame,budget=field_budget)
                stops+=len(fill.stops)
                if stops>budget.max_gradient_stops:raise HollowSurfaceBudgetError('total native gradient stop cap exceeded')
                # Dense, independent station set relative to adaptive fit. This
                # is a measured comparison, never a continuous mathematical bound.
                for j in range(1025):
                    charge();q=-1+2*j/1024
                    x=xc+q*camera.scale*radius
                    if not frame.viewport[0]<=x<=frame.viewport[0]+frame.viewport[2]:continue
                    actual=_color(source,camera,material,role,q)
                    error=max(abs(a-b) for a,b in zip(actual,fill.color((x,frame.viewport[1]))))
                    dense_error=max(dense_error,error)
                    if error>options.color_error:
                        raise HollowSurfaceError('encoded field dense color probe exceeds declared measured target')
            pieces.append(SurfacePiece(role,commands,original,native,fill,frame,
                tuple(i for i,g0 in rows if g0.intersection(component).area>1e-8),displacement))
    native_geometries=[Polygon(s,h) for p in pieces for s,h in p.native_polygons]
    total=union_all(native_geometries);raw=union_all(raw_regions,grid_size=1e-9)
    overlap=sum(g.area for g in native_geometries)-total.area
    if overlap>1e-7:raise HollowSurfaceError('native semantic regions overlap after shared lattice')
    costs=tuple(sorted({'source_vertices':len(baseline.geometry.mesh.vertices),
        'source_faces':len(baseline.geometry.mesh.faces),'shapes':1+len(pieces),
        'path_commands':count,'gradient_stops':stops,'color_samples':samples,
        'native_vertices':sum(sum(len(r) for s,h in p.native_polygons for r in (s,*h)) for p in pieces)}.items()))
    dependencies=tuple((name,sha256(Path(__file__).with_name(name+'.py').read_bytes()).hexdigest())
        for name in ('hollow_revolution','mesh_visibility','native_color_field','spatial_geometry','pptx_primitives'))
    evidence=(('domain','constant-radius opaque world-Y cylinder; orthographic 5..80deg abs elevation'),
        ('shader','analytic radial normals; encoded RGB Lambert comparison, not physical BRDF or Office pixels'),
        ('same_source_mesh',True),('baseline_source_sha256',baseline.source_sha256),
        ('source_sagitta_bound_px',dict(baseline.evidence)['circumference_sagitta_bound_px']),
        ('quantization','global10EMU lattice; no stroke/no expansion'),
        ('native_max_displacement_px',max(shared_displacement,max(p.native_displacement_px for p in pieces))),
        ('native_pair_overlap_area_px2',overlap),('raw_visible_area_px2',raw.area),
        ('native_visible_area_px2',total.area),('native_symmetric_difference_area_px2',raw.symmetric_difference(total).area),
        ('color_dense_max_error_encoded_channels',dense_error),('color_error_scope','adaptive measured plus1025 uniform q; no continuous proof'),
        ('visibility_kernel','hollow_revolution._raw_visibility; private mesh_visibility coupling; depth1e-6/area1e-7/overlay1e-9'),
        ('runtime_dependency_sha256',dependencies),('visibility_statistics',statistics))
    digest=sha256(json.dumps((asdict(source),asdict(camera),asdict(material),asdict(geometry_options),
        asdict(options),asdict(budget),asdict(mesh_budget),dependencies),sort_keys=True,allow_nan=False).encode()).hexdigest()
    return PreparedHollowSurface(source,camera,material,geometry_options,options,budget,mesh_budget,
        baseline.geometry,tuple(pieces),PolygonRegion.from_geometry(total,max_vertices=6000).polygons,
        total.bounds,baseline.anchors,costs,evidence,digest)


def _emit_lattice(shape,piece):
    """Local emission adapter; old Canvas and primitives remain untouched."""
    from pptx_primitives import el
    ns='{http://schemas.openxmlformats.org/drawingml/2006/main}'
    sp=shape._element.spPr;tr=sp.find(ns+'xfrm');frame=piece.frame
    vx,vy,vw,vh=frame.viewport
    for key,value in (('x',vx),('y',vy)):tr.find(ns+'off').set(key,str(round(value*10160)))
    for key,value in (('cx',vw),('cy',vh)):tr.find(ns+'ext').set(key,str(round(value*10160)))
    path=sp.find(ns+'custGeom/'+ns+'pathLst/'+ns+'path');path.clear()
    path.set('w',str(frame.grid_extent[0]));path.set('h',str(frame.grid_extent[1]))
    for op,*values in piece.commands:
        row=el({'M':'moveTo','L':'lnTo','Z':'close'}[op])
        if values:row.append(el('pt',x=round(values[0]*1016)-round(vx*1016),y=round(values[1]*1016)-round(vy*1016)))
        path.append(row)


def emit_hollow_surface(canvas,name,prepared):
    """Deterministic replay and original element identity/XML protection."""
    from hollow_revolution import _id
    _id(name,'name')
    if type(prepared) is not PreparedHollowSurface:raise HollowSurfaceError('exact prepared hollow surface required')
    expected=prepare_hollow_surface(prepared.source,prepared.camera,material=prepared.material,
        geometry_options=prepared.geometry_options,options=prepared.options,budget=prepared.budget,mesh_budget=prepared.mesh_budget)
    if expected!=prepared:raise HollowSurfaceError('frozen hollow surface differs from deterministic source replay')
    from lxml import etree
    from edit_native import set_semantic_metadata
    from pptx_primitives import gradient
    tree=canvas.slide.shapes._spTree;order=tuple(tree);raw=etree._Element.text
    snapshot=tuple((n,n.tag,tuple(n.attrib.items()),raw.__get__(n),n.tail,tuple(n)) for n in canvas.slide._element.iter())
    try:
        shapes=[]
        for i,p in enumerate(prepared.pieces):
            fill=gradient(p.fill.drawing_stops(),p.fill.angle) if type(p.fill) is NativeFieldFill else p.fill
            shape=canvas.path(f'{name} / {p.role}:{i}',p.commands,fill,None,0)
            _emit_lattice(shape,p)
            set_semantic_metadata(shape,{'role':p.role,'source_id':prepared.source.source_id,
                'source_sha256':prepared.source_sha256,'face_sources':p.source_faces,'edit_cost_shapes':1})
            shapes.append(shape)
        group=canvas.group(name,shapes)
        set_semantic_metadata(group,{'role':'hollow-surface','source_id':prepared.source.source_id,
            'source_sha256':prepared.source_sha256,'shader':'continuous analytic cylinder normal',
            'cavity_mode':'through' if prepared.source.floor_index==0 else 'bottomed'})
        for n,tag,attrs,text,tail,children in snapshot:
            want=order+(group._element,) if n is tree else children
            if n.tag!=tag or tuple(n.attrib.items())!=attrs or raw.__get__(n)!=text or n.tail!=tail or tuple(n)!=want:
                raise HollowSurfaceError('emission changed existing slide XML/topology')
        return group
    except Exception:
        for n,tag,attrs,text,tail,children in snapshot:
            for child in tuple(n):n.remove(child)
            if n.tag!=tag:n.tag=tag
            n.attrib.clear();n.attrib.update(attrs);raw.__set__(n,text);n.tail=tail
        for n,tag,attrs,text,tail,children in snapshot:
            for child in children:n.append(child)
        raise
