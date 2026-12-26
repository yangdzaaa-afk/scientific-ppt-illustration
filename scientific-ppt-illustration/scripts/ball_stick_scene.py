# SPDX-License-Identifier: MIT
"""Opaque spheres and finite planar bond ribbons in an explicit orthographic view.

Ribbons are diagram surfaces, not circular cylinders. Scientific coordinates
and topology are supplied by structure_data; display radii have no physical
measurement meaning. Shapely is an optional, lazy preparation dependency.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from itertools import islice
from math import acos, ceil, cos, hypot, pi, radians, sin, sqrt
from numbers import Real
import re

from sphere_material import SphereFrame, SphereMaterial, prepare_sphere, emit_sphere


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def number(value, label, low=-1e5, high=1e5):
    if isinstance(value, bool) or not isinstance(value, Real) or not low <= value <= high:
        raise ValueError(label+' must be a finite bounded number')
    return float(value)


def vector(value, length, label):
    if isinstance(value, (dict, set, frozenset, str, bytes, bytearray)):
        raise ValueError(label+' must be an ordered numeric sequence')
    try:
        coordinates = tuple(islice(iter(value), length+1))
    except TypeError as error:
        raise ValueError(label+' must be an ordered numeric sequence') from error
    if len(coordinates) != length:
        raise ValueError(label+' has wrong dimension')
    return tuple(number(v, label) for v in coordinates)


def dot(a, b): return sum(x*y for x, y in zip(a, b))
def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


@dataclass(frozen=True)
class BallStickCamera:
    """Right/down/view form a right-handed basis; view points toward observer.

    screen down = view cross right, matching SphereFrame. This differs in y
    convention from legacy spatial.Camera; explicit conversion is documented.
    """
    azimuth: float = 30
    elevation: float = 20
    origin: tuple = (0, 0)
    scale: float = 80
    screen_y_sign: int = 1
    azimuth_frame: str = "native_y_polar"

    def __post_init__(self):
        object.__setattr__(self, 'azimuth', number(self.azimuth, 'azimuth', -360, 360))
        object.__setattr__(self, 'elevation', number(self.elevation, 'elevation', -90, 90))
        object.__setattr__(self, 'origin', vector(self.origin, 2, 'origin'))
        object.__setattr__(self, 'scale', number(self.scale, 'scale', .001, 10000))
        if self.azimuth_frame not in ('native_y_polar','xy_from_x_toward_y'):
            raise ValueError('Unknown explicit ball-stick azimuth frame')
        if type(self.screen_y_sign) is not int or self.screen_y_sign not in (-1,1):raise ValueError('screen_y_sign must be explicit +1 or -1')

    def record(self):
        r=asdict(self)
        if self.azimuth_frame=='native_y_polar':r.pop('azimuth_frame')
        return r

    @classmethod
    def from_spatial_camera(cls,camera):
        from spatial_geometry import Camera
        if type(camera) is not Camera or camera.projection!='orthographic':raise ValueError('orthographic spatial Camera required')
        return cls(camera.azimuth,camera.elevation,camera.origin,camera.scale,-1)

    @property
    def basis(self):
        a, e = radians(self.azimuth), radians(self.elevation)
        if self.azimuth_frame=='xy_from_x_toward_y':
            right=(-sin(a),cos(a),0.);view=(cos(a)*cos(e),sin(a)*cos(e),sin(e))
            return right,tuple(self.screen_y_sign*v for v in cross(view,right)),view
        right = (cos(a), 0., -sin(a))
        view = (sin(a)*cos(e), sin(e), cos(a)*cos(e))
        return right, tuple(self.screen_y_sign*v for v in cross(view, right)), view

    def project(self, point):
        point = vector(point, 3, 'world position')
        u, v, z = (dot(point, axis)*self.scale for axis in self.basis)
        return self.origin[0]+u, self.origin[1]+v, z

    def world(self, page_x, page_y, depth_px):
        values = ((page_x-self.origin[0])/self.scale, (page_y-self.origin[1])/self.scale, depth_px/self.scale)
        return tuple(sum(t*axis[k] for t, axis in zip(values, self.basis)) for k in range(3))


@dataclass(frozen=True)
class AtomDisplay:
    identity: int
    radius: float = .15  # world length in canonical angstrom units, illustrative
    color: str = '6D747C'
    material: str = 'matte-polymer'

    def __post_init__(self):
        if type(self.identity) is not int or self.identity < 1: raise ValueError('atom identity must be a positive integer')
        object.__setattr__(self, 'radius', number(self.radius, 'display radius', .0001, 1000))
        if type(self.color) is not str or not re.fullmatch('[0-9A-F]{6}', self.color): raise ValueError('six-digit uppercase display RGB required')
        if self.material not in ('metal', 'matte-polymer', 'ceramic'): raise ValueError('unsupported sphere material')


@dataclass(frozen=True)
class BallStickOptions:
    bond_width: float = .06  # world display width, not physical cylinder diameter
    multiple_spacing: float = 1.5  # center spacing in widths
    bond_color: str = '626C74'
    light: tuple = (-.65, -.55, 1.)
    chord_tolerance_px: float = .04

    def __post_init__(self):
        object.__setattr__(self, 'bond_width', number(self.bond_width, 'bond display width', .0001, 100))
        object.__setattr__(self, 'multiple_spacing', number(self.multiple_spacing, 'multiple spacing', 1.05, 4))
        object.__setattr__(self, 'chord_tolerance_px', number(self.chord_tolerance_px, 'chord tolerance', .002, .5))
        object.__setattr__(self, 'light', vector(self.light, 3, 'world light'))
        if dot(self.light, self.light) < 1e-16: raise ValueError('world light must be nonzero')
        if type(self.bond_color) is not str or not re.fullmatch('[0-9A-F]{6}', self.bond_color): raise ValueError('bond RGB invalid')


@dataclass(frozen=True)
class BallStickBudget:
    max_atoms: int = 128
    max_bonds: int = 256
    max_strands: int = 512
    max_pairs: int = 50000
    max_curve_segments: int = 4096
    max_shapes: int = 2000
    max_commands: int = 100000
    max_stops: int = 10000

    def __post_init__(self):
        for key, value in asdict(self).items():
            if type(value) is not int or not 0 <= value <= 200000: raise ValueError(key+' must be integer budget <=200000')


@dataclass(frozen=True)
class AtomPlan:
    identity: int
    world: tuple
    projected: tuple
    radius_world: float
    sphere: object
    visible_contour: tuple


@dataclass(frozen=True)
class RibbonPlan:
    bond_identity: int
    strand: int
    endpoints: tuple
    world_corners: tuple
    projected_corners: tuple
    depth_affine: tuple
    commands: tuple
    contour: tuple
    raw_area: float
    visible_area: float


@dataclass(frozen=True)
class BallStickPlan:
    structure: object
    camera: BallStickCamera
    displays: tuple
    options: BallStickOptions
    budget: BallStickBudget
    atoms: tuple
    ribbons: tuple
    bounds: tuple
    cost: tuple  # shapes, commands, stops, pair work
    evidence: str
    chemistry: str = 'none'

    @property
    def sha256(self): return sha256(canonical(self._payload()).encode()).hexdigest()

    def _payload(self):
        r=asdict(self);r['camera']=self.camera.record()
        return r
    def record(self): return json.loads(canonical(self._payload()))


def _polygon_parts(geometry):
    if geometry.is_empty: return ()
    parts = (geometry,) if geometry.geom_type == 'Polygon' else tuple(geometry.geoms)
    if any(p.geom_type != 'Polygon' for p in parts): raise ValueError('unexpected lower-dimensional visibility result')
    result = []
    from shapely.geometry.polygon import orient
    for p in sorted(parts, key=lambda p: (p.bounds, p.area)):
        p = orient(p, sign=1.)
        shell = tuple(tuple(v) for v in list(p.exterior.coords)[:-1])
        holes = tuple(sorted(tuple(tuple(v) for v in list(r.coords)[:-1]) for r in p.interiors))
        result.append((shell, holes))
    return tuple(result)


def _shape(parts):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    return unary_union([Polygon(shell, holes) for shell, holes in parts])


def _half(geometry, affine, positive=True):
    """Clip against a linear depth halfplane without arbitrary huge coordinates."""
    if geometry.is_empty: return geometry
    from shapely.geometry import Polygon
    x0, y0, x1, y1 = geometry.bounds
    margin = max(1., x1-x0, y1-y0)*.01
    points = [(x0-margin,y0-margin),(x1+margin,y0-margin),(x1+margin,y1+margin),(x0-margin,y1+margin)]
    a,b,c = affine
    if not positive: a,b,c = -a,-b,-c
    out = []
    for p,q in zip(points,points[1:]+points[:1]):
        vp,vq = a*p[0]+b*p[1]+c, a*q[0]+b*q[1]+c
        if vp >= 0: out.append(p)
        if (vp >= 0) != (vq >= 0):
            t = vp/(vp-vq); out.append((p[0]+t*(q[0]-p[0]),p[1]+t*(q[1]-p[1])))
    return geometry.intersection(Polygon(out)) if len(out)>=3 else Polygon()


def _ellipse(center, axes, major, minor, tolerance, budget):
    from shapely.geometry import Polygon
    radius = max(major,minor)
    if radius <= 1e-10: return Polygon()
    segments = max(16,ceil(pi/acos(max(-1.,1-min(tolerance/radius,1.)))))
    if segments > budget.max_curve_segments: raise ValueError('curve-segment budget exceeded')
    u,v = axes
    return Polygon([(center[0]+major*cos(2*pi*i/segments)*u[0]+minor*sin(2*pi*i/segments)*v[0],
                     center[1]+major*cos(2*pi*i/segments)*u[1]+minor*sin(2*pi*i/segments)*v[1]) for i in range(segments)])


def _hidden_by_sphere(atom, affine, tolerance, budget):
    """Analytic sphere front versus ribbon plane, polygonized at bounded sagitta.

    For d=g·(p-center)+k, front>d iff d<0 OR p²+d²<R².
    The latter quadratic is an ellipse; this includes full finite-width ink.
    """
    cx,cy,cz = atom.projected; radius = atom.sphere.frame.radius
    gx,gy,c = affine; k = gx*cx+gy*cy+c-cz; g2 = gx*gx+gy*gy
    disk = _ellipse((cx,cy),((1.,0.),(0.,1.)),radius,radius,tolerance,budget)
    negative = _half(disk,(gx,gy,c-cz),False)
    q = radius*radius-k*k/(1+g2)
    if q <= 0: return negative
    length = sqrt(g2)
    u = (gx/length,gy/length) if length>1e-15 else (1.,0.)
    v = (-u[1],u[0]); center = (cx-k*gx/(1+g2),cy-k*gy/(1+g2))
    ellipse = _ellipse(center,(u,v),sqrt(q/(1+g2)),sqrt(q),tolerance,budget)
    return negative.union(_half(ellipse,(gx,gy,c-cz),True))


def _native(geometry, budget):
    from path_regions import PathRegion, prepare_native
    from shapely import set_precision
    if geometry.is_empty: return (),()
    # GEOS intersections may create arbitrarily short collinear edges. Remove
    # them at an explicit 0.002 px topology-preserving tolerance before native
    # 0.001 px path quantization; reject any invalid / lost component result.
    snapped=set_precision(geometry,.001)
    if snapped.is_empty or geometry.symmetric_difference(snapped).area>geometry.length*.002:
        raise ValueError('native precision changes visible area beyond declared allowance')
    # Valid-output precision removes only collapsed numerical debris. An actual
    # island may not disappear: reject loss above 1e-7 px², far below one native
    # grid square, rather than dropping scientific features to satisfy a cost.
    for part in (geometry,) if geometry.geom_type=='Polygon' else geometry.geoms:
        if part.area>1e-7 and not snapped.intersects(part.representative_point()):
            raise ValueError('native precision loses a visible island')
    simplified=snapped.simplify(.002,preserve_topology=True)
    if not simplified.is_valid or simplified.is_empty:raise ValueError('native visibility simplification collapses')
    if len(_polygon_parts(simplified))!=len(_polygon_parts(snapped)):
        raise ValueError('native visibility island count changes')
    parts = _polygon_parts(simplified)
    native = prepare_native(PathRegion(parts,(),budget.max_commands), min_feature=.0001,
                            max_path_commands=max(1,budget.max_commands))
    return native.commands, native.quantized_polygons


def prepare_ball_stick(structure, camera, displays, *, options=BallStickOptions(), budget=BallStickBudget(), chemistry='none'):
    """Deterministic immutable plan; no Canvas mutation, no source inference."""
    from structure_data import StructureData
    from shapely.geometry import Polygon
    if type(structure) is not StructureData: raise ValueError('exact StructureData required')
    if chemistry not in ('none', 'organic', 'coordination', 'periodic'):
        raise ValueError("chemistry must be 'none', 'organic', 'coordination', or 'periodic'")
    if type(camera) is not BallStickCamera or type(options) is not BallStickOptions or type(budget) is not BallStickBudget:
        raise ValueError('exact camera/options/budget required')
    camera,options,budget = BallStickCamera(**asdict(camera)),BallStickOptions(**asdict(options)),BallStickBudget(**asdict(budget))
    if not isinstance(displays,(tuple,list)) or len(displays)!=len(structure.atoms): raise ValueError('one explicit display per atom required')
    if len(structure.atoms)>budget.max_atoms or len(structure.bonds)>budget.max_bonds: raise ValueError('atom/bond budget exceeded')
    structure.validate(max_atoms=max(1,budget.max_atoms),max_bonds=budget.max_bonds)
    chemistry_report = None
    if chemistry != 'none':
        from structure_chemistry import assert_valid_structure
        chemistry_report = assert_valid_structure(structure, mode=chemistry)
    if any(type(d) is not AtomDisplay for d in displays): raise ValueError('exact AtomDisplay required')
    displays=tuple(AtomDisplay(**asdict(d)) for d in displays)
    by_display={d.identity:d for d in displays}
    if len(by_display)!=len(displays) or set(by_display)!={a.index for a in structure.atoms}: raise ValueError('display identities differ from scientific atoms')
    strand_count=sum(b.order for b in structure.bonds)
    pairs=len(structure.atoms)*(len(structure.atoms)-1)//2+strand_count*len(structure.atoms)+strand_count*(strand_count-1)//2
    if strand_count>budget.max_strands or pairs>budget.max_pairs: raise ValueError('strand/pair-work budget exceeded')
    minimum_shapes=1+len(structure.atoms)*3  # base+diffuse+group, before material preparation
    if minimum_shapes>budget.max_shapes or len(structure.atoms)*30>budget.max_commands:
        raise ValueError('native minimum shape/path budget exceeded')
    atoms=[]
    for atom in structure.atoms:
        display=by_display[atom.index];p=camera.project(atom.position)
        sphere=prepare_sphere(SphereFrame(p[:2],display.radius*camera.scale,camera.basis[2],camera.basis[0]),
            SphereMaterial(display.material,display.color,light_direction=options.light,specular_alpha_support_scale=.70))
        atoms.append(AtomPlan(atom.index,atom.position,p,display.radius,sphere,()))
    for i,a in enumerate(atoms):
        for b in atoms[i+1:]:
            distance=sqrt(sum((x-y)**2 for x,y in zip(a.world,b.world)))
            if distance<=a.radius_world+b.radius_world+1e-9:
                raise ValueError('intersecting or tangent display spheres unsupported')
    by_atom={a.identity:a for a in atoms};raw=[]
    for bond in structure.bonds:
        a,b=by_atom[bond.a],by_atom[bond.b];ax,ay,az=a.projected;bx,by,bz=b.projected
        dx,dy,dz=bx-ax,by-ay,bz-az;length=hypot(dx,dy)
        if length<.25: raise ValueError('bond projection collapses; choose another view')
        nx,ny=-dy/length,dx/length;half=options.bond_width*camera.scale/2
        if half<.02: raise ValueError('bond width below native display floor')
        gx,gy=dz*dx/(length*length),dz*dy/(length*length);affine=(gx,gy,az-gx*ax-gy*ay)
        for strand in range(bond.order):
            offset=(strand-(bond.order-1)/2)*2*half*options.multiple_spacing
            corners=tuple((x+nx*v,y+ny*v) for x,y,v in ((ax,ay,offset-half),(bx,by,offset-half),(bx,by,offset+half),(ax,ay,offset+half)))
            area=Polygon(corners);visible=area
            for atom in atoms:
                # Closest point on finite 3-D ribbon rectangle, independent of
                # whether its projected centreline intersects the sphere.
                cx,cy,cz=atom.projected
                t=max(0.,min(1.,((cx-ax)*dx+(cy-ay)*dy+(cz-az)*dz)/(length*length+dz*dz)))
                v=max(offset-half,min(offset+half,(cx-ax)*nx+(cy-ay)*ny))
                distance=sqrt((cx-ax-t*dx-v*nx)**2+(cy-ay-t*dy-v*ny)**2+(cz-az-t*dz)**2)
                if atom.identity not in (bond.a,bond.b) and distance<=atom.sphere.frame.radius+1e-7:
                    raise ValueError('nonincident sphere/ribbon penetration unsupported')
                visible=visible.difference(_hidden_by_sphere(atom,affine,options.chord_tolerance_px,budget))
            raw.append((bond,strand,corners,affine,area,visible))
    visible=[row[5] for row in raw]
    for i,row in enumerate(raw):
        for j,other in enumerate(raw[i+1:],i+1):
            overlap=row[5].intersection(other[5])
            if overlap.is_empty or overlap.area<1e-10: continue
            affine=tuple(a-b for a,b in zip(row[3],other[3]))
            vals=[affine[0]*x+affine[1]*y+affine[2] for shell,holes in _polygon_parts(overlap) for ring in (shell,*holes) for x,y in ring]
            lo,hi=min(vals),max(vals)
            if lo<=1e-7 and hi>=-1e-7: raise ValueError('intersecting or ambiguous coplanar visible ribbons unsupported')
            if lo>0:visible[j]=visible[j].difference(row[5])
            else:visible[i]=visible[i].difference(other[5])
    ribbons=[]
    for row,region in zip(raw,visible):
        bond,strand,corners,affine,area,_=row;commands,contour=_native(region,budget)
        worlds=tuple(camera.world(x,y,affine[0]*x+affine[1]*y+affine[2]) for x,y in corners)
        ribbons.append(RibbonPlan(bond.index,strand,(bond.a,bond.b),worlds,corners,affine,commands,contour,area.area,region.area))
    # Nonintersecting spheres have no depth switch in a connected projection
    # overlap: a switch would be a shared 3-D surface point. Centre depth picks
    # its sign only after the world nonintersection proof above.
    sorted_atoms=sorted(atoms,key=lambda a:(a.projected[2],a.identity));updated=[]
    for i,atom in enumerate(sorted_atoms):
        cx,cy,_=atom.projected;r=atom.sphere.frame.radius
        contour=_ellipse((cx,cy),((1.,0.),(0.,1.)),r,r,options.chord_tolerance_px,budget)
        for front in sorted_atoms[i+1:]:
            x,y,_=front.projected;s=front.sphere.frame.radius
            contour=contour.difference(_ellipse((x,y),((1.,0.),(0.,1.)),s,s,options.chord_tolerance_px,budget))
        for region in visible:contour=contour.difference(region)
        updated.append(AtomPlan(atom.identity,atom.world,atom.projected,atom.radius_world,atom.sphere,_polygon_parts(contour)))
    shapes=1+sum(a.sphere.cost.shapes for a in atoms)+sum(bool(r.commands) for r in ribbons)
    commands=sum(a.sphere.cost.commands for a in atoms)+sum(len(r.commands) for r in ribbons)
    stops=sum(a.sphere.cost.stops for a in atoms)
    if shapes>budget.max_shapes or commands>budget.max_commands or stops>budget.max_stops: raise ValueError('native shape/path/stop budget exceeded')
    boxes=[a.sphere.bounds for a in atoms]
    for r in ribbons:
        points=[p for shell,holes in r.contour for ring in (shell,*holes) for p in ring]
        if points:boxes.append((min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)))
    bounds=(min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))
    evidence=canonical({'sphere_order':'nonintersecting world spheres; front-depth sign constant in each disc overlap',
        'ribbon_model':'finite-width opaque camera-facing planar ribbon, affine depth; NOT cylinder',
        'sphere_ribbon':'front_sphere = cz + sqrt(R²-X²-Y²); hidden iff front_sphere > affine_depth',
        'chord_tolerance_px':options.chord_tolerance_px,'native_simplification_tolerance_px':.002,'native_quantization_allowance_px':.002,
        'boundary_scope':'individual disc/ellipse chord bound, not global topology/Hausdorff certification',
        'world_basis':camera.basis,'source_sha256':structure.source_sha256,
        'chemistry_validation': None if chemistry_report is None else chemistry_report.record()})
    return BallStickPlan(structure,camera,displays,options,budget,tuple(updated),tuple(ribbons),bounds,(shapes,commands,stops,pairs),evidence,chemistry)


def _snapshot(node):
    from lxml import etree
    return node,node.tag,dict(node.attrib),etree._Element.text.__get__(node),etree._Element.tail.__get__(node),tuple(_snapshot(c) for c in node)


def _restore(state):
    from lxml import etree
    node,tag,attrs,text,tail,children=state;node.tag=tag;node.attrib.clear();node.attrib.update(attrs)
    etree._Element.text.__set__(node,text);etree._Element.tail.__set__(node,tail)
    for child in tuple(node):node.remove(child)
    for child in children:_restore(child);node.append(child[0])


def _same(state):
    from lxml import etree
    n,tag,attrs,text,tail,children=state
    return n.tag==tag and dict(n.attrib)==attrs and etree._Element.text.__get__(n)==text and etree._Element.tail.__get__(n)==tail and tuple(n)==tuple(c[0] for c in children) and all(_same(c) for c in children)


def emit_ball_stick(canvas,name,plan):
    """Reprepare entire plan/cost before mutation; rollback retains node identity."""
    from pptx_primitives import Canvas
    from edit_native import set_semantic_metadata
    if not isinstance(canvas,Canvas) or type(name) is not str or not name.strip() or len(name)>70: raise ValueError('bounded name and Canvas required')
    if type(plan) is not BallStickPlan or prepare_ball_stick(plan.structure,plan.camera,plan.displays,options=plan.options,budget=plan.budget,chemistry=plan.chemistry)!=plan:
        raise ValueError('ball-stick frozen plan differs from source reprepare')
    if any(s.name==name for s in canvas.slide.shapes):raise ValueError('ball-stick group name exists')
    slide=canvas.slide._element
    state=_snapshot(slide)
    try:
        shapes=[]
        for atom in plan.atoms:
            shape=emit_sphere(canvas,f'{name} / atom {atom.identity}',atom.sphere)
            if plan.camera.screen_y_sign==-1:
                # SphereFrame's right/view convention fixes its intrinsic down.
                # Native group reflection changes page projection only, leaving
                # world coordinates and world light unchanged and queryable.
                shape._element.find('p:grpSpPr',shape._element.nsmap).find('a:xfrm',shape._element.nsmap).set('flipV','1')
            set_semantic_metadata(shape,{'kind':'ball_stick_atom','identity':atom.identity,'world':atom.world,'projected':atom.projected,
                'display_radius_world':atom.radius_world,'plan_sha256':plan.sha256,'source_sha256':plan.structure.source_sha256})
            shapes.append(shape)
        for ribbon in plan.ribbons:
            if not ribbon.commands:continue
            shape=canvas.path(f'{name} / bond {ribbon.bond_identity} / strand {ribbon.strand}',ribbon.commands,plan.options.bond_color)
            set_semantic_metadata(shape,{'kind':'ball_stick_ribbon','bond_identity':ribbon.bond_identity,'strand':ribbon.strand,
                'endpoints':ribbon.endpoints,'world_corners':ribbon.world_corners,'depth_affine':ribbon.depth_affine,
                'model':'finite planar ribbon NOT cylinder','source_sha256':plan.structure.source_sha256,'plan_sha256':plan.sha256})
            shapes.append(shape)
        group=canvas.group(name,shapes)
        set_semantic_metadata(group,{'kind':'ball_stick_scene','plan_sha256':plan.sha256,'source_sha256':plan.structure.source_sha256,
            'camera':plan.camera.record(),'basis_right_down_view':plan.camera.basis,'world_light':plan.options.light,'cost':plan.cost})
        # Check the whole original slide, including p:sld/spTree attributes.
        # Temporarily remove exactly this new group for the unchanged-tree
        # comparison; preserving only old shapes misses mutations to ancestors.
        parent=group._element.getparent();index=parent.index(group._element);parent.remove(group._element)
        unchanged=_same(state)
        parent.insert(index,group._element)
        if not unchanged:raise ValueError('prior Canvas content mutated')
        return group
    except BaseException:
        _restore(state)
        raise


def annotation_geometry(plan):
    """Caller-owned label geometry: source/world positions never moved by layout."""
    if type(plan) is not BallStickPlan:
        # Scene IR ball_stick now prepares circular cylinders.  Keep this
        # public helper compatible for callers holding either native plan.
        from cylinder_bonds import CylinderBondPlan, annotation_geometry as cylinder_annotations
        if type(plan) is CylinderBondPlan:
            return cylinder_annotations(plan)
        raise ValueError('BallStickPlan or CylinderBondPlan required')
    return {'atoms':tuple({'identity':a.identity,'world':a.world,'anchor':a.projected[:2],'contour':a.visible_contour} for a in plan.atoms),
            'bonds':tuple({'identity':r.bond_identity,'strand':r.strand,'world_corners':r.world_corners,'contour':r.contour} for r in plan.ribbons)}
