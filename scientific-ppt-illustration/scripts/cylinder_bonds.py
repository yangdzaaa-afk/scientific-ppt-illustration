# SPDX-License-Identifier: MIT
"""Finite circular cylinders, opaque endpoint spheres and analytic ray depth.

Scientific source coordinates are never altered. Radii, parallel offsets and
cross-section lighting are explicit display controls, in canonical world units.
Only separated solids outside their declared endpoint spheres are supported.
"""
import json
import re
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from math import cos, hypot, isfinite, pi, sin, sqrt

from ball_stick_scene import AtomDisplay, BallStickCamera
from bond_layout import bond_offsets
from native_color_field import ColorRamp, compile_field, native_frame, rgb
from sphere_material import SphereFrame, SphereMaterial, emit_sphere, prepare_sphere


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _number(value, label, low=-1e5, high=1e5):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(label+' must be a finite bounded number')
    return float(value)


def _v(value, size=3):
    if not isinstance(value, (tuple, list)) or len(value) != size: raise ValueError('vector dimension')
    return tuple(_number(x, 'vector') for x in value)


def _dot(a, b): return sum(x*y for x, y in zip(a, b))
def _add(a, b): return tuple(x+y for x, y in zip(a, b))
def _sub(a, b): return tuple(x-y for x, y in zip(a, b))
def _mul(a, t): return tuple(x*t for x in a)
def _unit(a):
    n=sqrt(_dot(a,a))
    if n < 1e-12: raise ValueError('nonzero vector required')
    return _mul(a,1/n)


@dataclass(frozen=True)
class CylinderBondOptions:
    radius: float = .0275
    multiple_spacing: float = 1.5  # centre spacing in diameters
    color: str = '718698'
    light: tuple = (-.65, -.55, 1.)
    roughness: float = .28
    chord_tolerance_px: float = .025

    def __post_init__(self):
        for key,lo,hi in (('radius',.0001,100),('multiple_spacing',1.05,4),
                          ('roughness',0,1),('chord_tolerance_px',.005,.2)):
            object.__setattr__(self,key,_number(getattr(self,key),key,lo,hi))
        object.__setattr__(self,'light',_v(self.light));_unit(self.light)
        if type(self.color) is not str or not re.fullmatch('[0-9A-F]{6}',self.color):raise ValueError('explicit uppercase RGB required')


@dataclass(frozen=True)
class CylinderBondBudget:
    max_atoms: int = 128
    max_bonds: int = 256
    max_strands: int = 512
    max_pairs: int = 50000
    max_curve_segments: int = 4096
    max_shapes: int = 2000
    max_commands: int = 100000
    max_stops: int = 20000
    max_work: int = 200000

    def __post_init__(self):
        for key,cap in self.__class__.__dataclass_fields__.items():
            value=getattr(self,key)
            if type(value) is not int or not 0 <= value <= cap.default:
                raise ValueError(key+' must be a nonnegative integer, only lowerable')


@dataclass(frozen=True)
class CylinderSolid:
    """Closed finite circular solid. Endpoints/radius use canonical world units."""
    start: tuple
    end: tuple
    radius: float

    def __post_init__(self):
        object.__setattr__(self,'start',_v(self.start));object.__setattr__(self,'end',_v(self.end))
        object.__setattr__(self,'radius',_number(self.radius,'radius',.0001,100))
        if sqrt(_dot(_sub(self.end,self.start),_sub(self.end,self.start))) < .001:
            raise ValueError('finite cylinder axis collapses')


@dataclass(frozen=True)
class CylinderSurface:
    solid: CylinderSolid
    camera: BallStickCamera
    axis: tuple
    length: float
    projected_start: tuple
    e: tuple
    n: tuple
    h: float
    k: float
    radius_px: float
    side_commands: tuple
    cap_commands: tuple
    cap_endpoint: int
    fill: object
    cap_color: str
    contour: tuple
    work: int


@dataclass(frozen=True)
class CylinderAtom:
    identity: int
    world: tuple
    projected: tuple
    radius_world: float
    sphere: object
    visible_contour: tuple = ()


@dataclass(frozen=True)
class CylinderStrand:
    bond_identity: int
    strand: int
    endpoints: tuple
    offset_world: tuple
    surface: CylinderSurface
    commands: tuple
    fill: object
    contour: tuple
    raw_area: float
    visible_area: float
    endpoint_caps: str = 'both inside declared endpoint spheres; omitted'


@dataclass(frozen=True)
class CylinderBondPlan:
    structure: object
    camera: BallStickCamera
    displays: tuple
    options: CylinderBondOptions
    budget: CylinderBondBudget
    atoms: tuple
    cylinders: tuple
    bounds: tuple
    cost: tuple  # actual shapes, commands, stops, pair checks, charged curve work
    evidence: str
    chemistry: str = 'none'
    chemistry_report: object = None

    @property
    def sha256(self): return sha256(canonical(self._payload()).encode()).hexdigest()
    def _payload(self):
        # Existing default camera records and signed legacy plan hashes stay byte-compatible.
        r=asdict(self);r['camera']=self.camera.record()
        if self.camera.azimuth_frame=='native_y_polar':
            for c in r['cylinders']:c['surface']['camera'].pop('azimuth_frame',None)
        return r
    def record(self): return json.loads(canonical(self._payload()))


class _Work:
    def __init__(self,budget): self.budget=budget;self.count=0;self.segments=0
    def use(self,n=1):
        self.count+=n
        if self.count>self.budget.max_work:raise ValueError('cylinder work budget exceeded')
    def segment(self):
        self.segments+=1
        if self.segments>self.budget.max_curve_segments:raise ValueError('curve-segment budget exceeded')


def _curves(function,a,b,tolerance,work,depth=0):
    """Interpolating cubics; finite sampled residual, not an interval certificate."""
    work.use(11)
    p0=function(a);p3=function(b);p=function(a+(b-a)/3);q=function(a+2*(b-a)/3)
    u=tuple(27*x-8*y-z for x,y,z in zip(p,p0,p3))
    v=tuple(27*x-y-8*z for x,y,z in zip(q,p0,p3))
    p1=tuple((2*x-y)/18 for x,y in zip(u,v));p2=tuple((2*y-x)/18 for x,y in zip(u,v))
    error=0.
    for f in (.125,.25,.5,.75,.875):
        actual=function(a+(b-a)*f)
        encoded=tuple((1-f)**3*x+3*(1-f)**2*f*y+3*(1-f)*f*f*z+f**3*w for x,y,z,w in zip(p0,p1,p2,p3))
        error=max(error,hypot(*_sub(actual,encoded)))
    if error>tolerance*.2 or abs(b-a)>pi/8:
        if depth>=14:raise ValueError('analytic boundary subdivision depth exceeded')
        mid=(a+b)/2
        return _curves(function,a,mid,tolerance,work,depth+1)+_curves(function,mid,b,tolerance,work,depth+1)
    work.segment()
    return (('C',*p1,*p2,*p3),)


def _parts(geometry):
    if geometry.is_empty:return ()
    from shapely.geometry.polygon import orient
    parts=(geometry,) if geometry.geom_type=='Polygon' else tuple(geometry.geoms)
    result=[]
    for p in sorted(parts,key=lambda p:(p.bounds,p.area)):
        if p.geom_type!='Polygon':raise ValueError('non-area visibility result')
        p=orient(p,sign=1.)
        result.append((tuple(tuple(p) for p in list(p.exterior.coords)[:-1]),
                       tuple(tuple(tuple(p) for p in list(r.coords)[:-1]) for r in p.interiors)))
    return tuple(result)


def _shape(parts):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    return unary_union([Polygon(shell,holes) for shell,holes in parts])


def _geometry(commands,tolerance):
    from path_regions import fill_path
    return _shape(fill_path(commands,tolerance=tolerance).polygons)


def _native(geometry,budget):
    from path_regions import PathRegion, prepare_native
    from shapely import set_precision
    if geometry.is_empty:return (),()
    snapped=set_precision(geometry,.001)
    # Narrow, nearly collinear teeth on a SINGLE already-connected rod tip
    # can be split into point-touching islands by snapping first. Apply half a
    # grid of topology-preserving simplification BEFORE the same fixed grid,
    # but only if the original components/holes survive independently. Never
    # discard a tiny island, join two distinct rods, or repair invalid input.
    parts=lambda g:list(g.geoms) if g.geom_type=='MultiPolygon' else [g]
    if (geometry.is_valid and geometry.boundary.is_simple and snapped.geom_type=='MultiPolygon' and
            not snapped.boundary.is_simple and len(parts(snapped))>len(parts(geometry))):
        from shapely.geometry import Polygon
        candidate=set_precision(geometry.simplify(.0005,preserve_topology=True),.001)
        old=parts(geometry);new=parts(candidate)
        def matches(a,bs):
            # Two-way representative containment so a lost island/hole cannot
            # be substituted by another coincidentally similar-sized one.
            return [b for b in bs if b.covers(a.representative_point()) and a.covers(b.representative_point())]
        def corresponding(a,b):
            ah=[Polygon(h) for h in a.interiors];bh=[Polygon(h) for h in b.interiors]
            return (len(ah)==len(bh) and all(len(matches(h,bh))==1 for h in ah)
                    and all(len(matches(h,ah))==1 for h in bh))
        if (candidate.geom_type in ('Polygon','MultiPolygon') and not candidate.is_empty and candidate.is_valid
                and candidate.boundary.is_simple and len(old)==len(new)
                and all(len(matches(a,new))==1 and corresponding(a,matches(a,new)[0]) for a in old)
                and all(len(matches(b,old))==1 for b in new)
                and geometry.boundary.hausdorff_distance(candidate.boundary)<=.0015):
            snapped=candidate
    if snapped.is_empty or geometry.symmetric_difference(snapped).area>geometry.length*.002:
        raise ValueError('native precision changes visible area')
    for p in (geometry,) if geometry.geom_type=='Polygon' else geometry.geoms:
        if p.area>1e-7 and not snapped.intersects(p.representative_point()):raise ValueError('native precision loses an island')
    simple=snapped.simplify(.002,preserve_topology=True)
    if not simple.is_valid or len(_parts(simple))!=len(_parts(snapped)):raise ValueError('native visibility topology changes')
    native=prepare_native(PathRegion(_parts(simple),(),budget.max_commands),min_feature=.0001,max_path_commands=max(1,budget.max_commands))
    if len(native.commands)>1200:raise ValueError('one cylinder native fill-frame command cap exceeded')
    return native.commands,native.quantized_polygons


def _point(surface,s,q):
    a=surface.projected_start;e=surface.e;n=surface.n
    return (a[0]+e[0]*s+n[0]*q,a[1]+e[1]*s+n[1]*q)


def _shade(normal,light,color,roughness):
    light=_unit(light);normal=_unit(normal)
    lambert=max(0.,_dot(normal,light));half=_add(light,(0.,0.,1.))
    spec=0. if _dot(half,half)<1e-14 else max(0.,_dot(normal,_unit(half)))**(6+74*(1-roughness)**2)
    factor=.26+.72*lambert
    base=tuple(int(color[i:i+2],16) for i in (0,2,4))
    return ''.join(f'{round(min(255,max(0,c*factor+255*.42*(1-.55*roughness)*spec))):02X}' for c in base)


def _fill(surface,commands,options):
    # All station normals derive from the same world cylinder and shared light.
    light=tuple(_dot(options.light,axis) for axis in surface.camera.basis)
    e=surface.e;n=surface.n;h=surface.h;k=surface.k
    radial=(-h*e[0],-h*e[1],k);transverse=(n[0],n[1],0.)
    def station(theta):
        q=sin(theta)
        normal=_add(_mul(transverse,q),_mul(radial,max(0.,cos(theta))))
        return q,_shade(normal,light,options.color,options.roughness)
    knots=[station(-pi/2+pi*i/24) for i in range(25)]
    # Preserve the established sampling unless a sharp lighting feature is
    # under-resolved. Midpoints are tested in their actual transverse field,
    # not in the gradient bounding box. Final native stop budgets still apply.
    initial=ColorRamp(tuple(knots))
    for i in range(24):
        q,color=station(-pi/2+pi*(i+.5)/24)
        if max(abs(x-y) for x,y in zip(initial.color(q),rgb(color)))>7:
            knots.append((q,color))
    knots.sort()
    a=surface.projected_start;r=surface.radius_px
    field=(n[0]/r,n[1]/r,-(n[0]*a[0]+n[1]*a[1])/r)
    return compile_field(field,ColorRamp(tuple(knots)),native_frame(commands))


def _surface(solid,camera,options,work,endpoint_radii=None,offset=0.,*,collapsed_single=False):
    a=camera.project(solid.start);b=camera.project(solid.end);delta=_sub(b,a);length=sqrt(_dot(delta,delta))
    axis=_mul(delta,1/length);h=axis[2];k=hypot(*axis[:2])
    r=solid.radius*camera.scale
    if r<.1:raise ValueError('cylinder radius below native display floor')
    # The frame of an exactly end-on cylinder has no unique transverse
    # direction. Its orientation will not be used to draw any geometry.
    e=(axis[0]/k,axis[1]/k) if k else (1.,0.);n=(-e[1],e[0])
    surface=CylinderSurface(solid,camera,axis,length,a,e,n,h,k,r,(),(),1 if h>0 else 0,None,'000000',(),0)
    if collapsed_single:
        # Every point in the entire finite solid lies at most D+r from the
        # front endpoint's projected centre, and at most r*k in front of that
        # endpoint's centre depth (the radial component is normal to the
        # axis). If the corner of this bounding cylinder
        # lies strictly in the front hemisphere, no ray can show the rod.
        front=endpoint_radii[surface.cap_endpoint]*camera.scale
        D=hypot(*delta[:2])
        if D>=.25 or offset or hypot(D+r,r*k)+1e-6>=front:
            raise ValueError('bond projection collapses without proven endpoint occlusion')
        return surface
    if k<.12:raise ValueError('near-axial cylinder unsupported; projected axis too short')
    offset*=camera.scale
    def ends(theta):
        q=r*sin(theta);u=r*max(0.,cos(theta))
        if endpoint_radii is None:return -h*u,k*length-h*u,q
        values=[]
        for radius,direction in zip(endpoint_radii,(h,-h)):
            radius*=camera.scale
            t=sqrt(max(0.,radius*radius-r*r-offset*offset-2*offset*q))
            disk=sqrt(max(0.,radius*radius-(offset+q)**2))
            values.append(k*t-direction*u if direction*t+k*u>=0 else disk)
        return values[0],k*length-values[1],q
    if endpoint_radii is not None:
        # A sufficient continuous-domain gate: the two clipped side boundaries
        # must remain strictly ordered. Each branch has the stated derivative
        # bound; their continuous switch is Lipschitz. Reject narrow/hidden or
        # pinched domains rather than filling the wrong side of a crossed path.
        lipschitz=0.
        for radius in endpoint_radii:
            radius*=camera.scale
            tmin=sqrt(radius*radius-(abs(offset)+r)**2)
            dmin=sqrt(radius*radius-(abs(offset)+r)**2)
            lipschitz+=max(k*abs(offset)*r/tmin+abs(h)*r,(abs(offset)+r)*r/dmin)
        work.use(257)
        gaps=[ends(-pi/2+pi*i/256)[1]-ends(-pi/2+pi*i/256)[0] for i in range(257)]
        if min(gaps)-lipschitz*pi/512 <= .002:
            raise ValueError('endpoint visibility boundaries meet or lack simple-side separation margin')
    start=lambda theta:_point(surface,ends(theta)[0],ends(theta)[2])
    end=lambda theta:_point(surface,ends(theta)[1],ends(theta)[2])
    side=(('M',*start(-pi/2)),('L',*end(-pi/2)),*_curves(end,-pi/2,pi/2,options.chord_tolerance_px,work),
          ('L',*start(pi/2)),*_curves(start,pi/2,-pi/2,options.chord_tolerance_px,work),('Z',))
    cap=()
    if endpoint_radii is None and abs(h)>1e-8:
        t=length if h>0 else 0.
        ellipse=lambda theta:_point(surface,k*t-h*r*cos(theta),r*sin(theta))
        cap=(('M',*ellipse(0)),*_curves(ellipse,0,2*pi,options.chord_tolerance_px,work),('Z',))
    light=tuple(_dot(options.light,axis) for axis in camera.basis)
    normal=_mul(axis,1 if h>0 else -1)
    surface=replace(surface,side_commands=side,cap_commands=cap,cap_color=_shade(normal,light,options.color,options.roughness))
    geometry=_geometry(side,options.chord_tolerance_px*.1)
    if cap:geometry=geometry.union(_geometry(cap,options.chord_tolerance_px*.1))
    return replace(surface,fill=_fill(surface,side,options),contour=_parts(geometry),work=work.count)


def prepare_finite_cylinder(solid,camera,*,options=CylinderBondOptions(),budget=CylinderBondBudget()):
    """Standalone finite solid, including its one visible end disc when oblique."""
    if type(solid) is not CylinderSolid or type(camera) is not BallStickCamera or type(options) is not CylinderBondOptions or type(budget) is not CylinderBondBudget:
        raise ValueError('exact finite cylinder/camera/options/budget required')
    solid=CylinderSolid(**asdict(solid));camera=BallStickCamera(**asdict(camera));options=CylinderBondOptions(**asdict(options));budget=CylinderBondBudget(**asdict(budget))
    work=_Work(budget);surface=_surface(solid,camera,options,work)
    cost=(1+1+bool(surface.cap_commands),len(surface.side_commands)+len(surface.cap_commands),len(surface.fill.stops))
    if cost[0]>budget.max_shapes or cost[1]>budget.max_commands or cost[2]>budget.max_stops:raise ValueError('finite cylinder native budget exceeded')
    return surface


def ray_cylinder(surface,page_point):
    """Exact front ray/closed-cylinder hit in page-depth units; None off solid.

    Returns (depth, role, outward normal in camera coordinates). No planar
    ribbon depth or centreline hidden-interval approximation participates.
    """
    if type(surface) is not CylinderSurface:raise ValueError('CylinderSurface required')
    x,y=_v(page_point,2);a=surface.projected_start;d=surface.axis
    w=(x-a[0],y-a[1],-a[2]);wd=_dot(w,d);aa=surface.k**2
    bb=2*(w[2]-wd*d[2]);cc=_dot(w,w)-wd*wd-surface.radius_px**2;disc=bb*bb-4*aa*cc
    hits=[]
    if 0 < surface.k < .12:
        # For an almost axial solid the page-depth quadratic loses digits in
        # w²-(w·d)². In the transverse basis its side equation is directly
        # (h*s-k*z_rel)²+q²=r². End-on rays require only the finite caps.
        s0=sum(i*j for i,j in zip(w[:2],surface.e))
        q=sum(i*j for i,j in zip(w[:2],surface.n))
        rem=surface.radius_px**2-q*q
        if rem>=0:
            for radial in (-sqrt(rem),sqrt(rem)):
                zr=(surface.h*s0-radial)/surface.k;t=surface.k*s0+surface.h*zr
                if 0 <= t <= surface.length:
                    normal=(radial*surface.h*surface.e[0]+q*surface.n[0],
                            radial*surface.h*surface.e[1]+q*surface.n[1],-radial*surface.k)
                    hits.append((a[2]+zr,'side',_unit(normal)))
    elif aa and disc>=-1e-8:
        for z in ((-bb-sqrt(max(0.,disc)))/(2*aa),(-bb+sqrt(max(0.,disc)))/(2*aa)):
            point=_add(w,(0.,0.,z));t=_dot(point,d)
            if -1e-7<=t<=surface.length+1e-7:
                hits.append((z,'side',_unit(_sub(point,_mul(d,t)))))
    if abs(d[2])>1e-12:
        for t,sign in ((0.,-1.),(surface.length,1.)):
            z=(t-wd)/d[2];p=_sub(_add(w,(0.,0.,z)),_mul(d,t))
            if _dot(p,p)<=surface.radius_px**2+1e-7:hits.append((z,'cap',_mul(d,sign)))
    return max(hits,key=lambda hit:hit[0]) if hits else None


def _segment_distance(a,b,c,d):
    # Closest two finite axis segments (including endpoint minima).
    u=_sub(b,a);v=_sub(d,c);w=_sub(a,c);uu=_dot(u,u);vv=_dot(v,v);uv=_dot(u,v)
    uw=_dot(u,w);vw=_dot(v,w);den=uu*vv-uv*uv
    candidates=[]
    for s in (0.,1.):
        t=max(0.,min(1.,(vw+s*uv)/vv));candidates.append((s,t))
    for t in (0.,1.):
        s=max(0.,min(1.,(t*uv-uw)/uu));candidates.append((s,t))
    if den>1e-16:
        s=(uv*vw-vv*uw)/den;t=(uu*vw-uv*uw)/den
        if 0<=s<=1 and 0<=t<=1:candidates.append((s,t))
    return min(sqrt(_dot(p,p)) for s,t in candidates for p in (_sub(_add(a,_mul(u,s)),_add(c,_mul(v,t))),))


def _sphere_distance(solid,center):
    d=_sub(solid.end,solid.start);length=sqrt(_dot(d,d));d=_mul(d,1/length)
    w=_sub(center,solid.start);t=_dot(w,d);rho=sqrt(max(0.,_dot(w,w)-t*t))
    return hypot(max(0.,rho-solid.radius),max(0.,-t,t-length))


def _disk(center,radius,tolerance,work):
    function=lambda t:(center[0]+radius*cos(t),center[1]+radius*sin(t))
    commands=(('M',*function(0)),*_curves(function,0,2*pi,tolerance,work),('Z',))
    return _geometry(commands,tolerance*.1)


def _components(geometry):
    if geometry.is_empty:return ()
    return (geometry,) if geometry.geom_type=='Polygon' else tuple(geometry.geoms)


def _subtract_visible_part(visible, occluder, overlap, part):
    """Clip once against the original front footprint when the overlap is one polygon.

    The visible region is a subset of the back footprint; subtracting the
    full front mask or its intersection with the back is equivalent.
    Subtracting a newly intersected polygon re-nodes its shared edges, which
    can leave line remnants or artificial islands in a filled polygon. With a
    disconnected overlap the depth ordering is *local*; never apply the full
    mask to a component where the other solid may be in front.
    """
    return visible.difference(occluder if overlap.geom_type == 'Polygon' else part)


def prepare_cylinder_bonds(structure,camera,displays,*,options=CylinderBondOptions(),budget=CylinderBondBudget(),chemistry='none'):
    from structure_data import StructureData
    if type(structure) is not StructureData or type(camera) is not BallStickCamera or type(options) is not CylinderBondOptions or type(budget) is not CylinderBondBudget:
        raise ValueError('exact source/camera/options/budget required')
    camera=BallStickCamera(**asdict(camera));options=CylinderBondOptions(**asdict(options));budget=CylinderBondBudget(**asdict(budget))
    if chemistry not in ('none','organic','coordination','periodic'):
        raise ValueError("chemistry must be 'none', 'organic', 'coordination', or 'periodic'")
    chemistry_report=None
    if chemistry!='none':
        from structure_chemistry import assert_valid_structure
        chemistry_report=assert_valid_structure(structure,mode=chemistry)
    if not isinstance(displays,(list,tuple)) or len(displays)!=len(structure.atoms) or any(type(d) is not AtomDisplay for d in displays):raise ValueError('one exact display per source atom required')
    if len(structure.atoms)>budget.max_atoms or len(structure.bonds)>budget.max_bonds:raise ValueError('atom/bond budget exceeded')
    structure.validate(max_atoms=max(1,budget.max_atoms),max_bonds=budget.max_bonds)
    displays=tuple(AtomDisplay(**asdict(d)) for d in displays);by_display={d.identity:d for d in displays}
    if len(by_display)!=len(displays) or set(by_display)!={a.index for a in structure.atoms}:raise ValueError('source/display identities differ')
    count=sum(b.order for b in structure.bonds)
    pairs=len(displays)*(len(displays)-1)//2+count*len(displays)+count*(count-1)//2
    if count>budget.max_strands or pairs>budget.max_pairs:raise ValueError('strand/pair budget exceeded')
    if 1+3*len(displays)+count>budget.max_shapes:raise ValueError('minimum native shape budget exceeded')
    work=_Work(budget);atoms=[]
    for source in structure.atoms:
        d=by_display[source.index];p=camera.project(source.position)
        sphere=prepare_sphere(SphereFrame(p[:2],d.radius*camera.scale,camera.basis[2],camera.basis[0]),
            SphereMaterial(d.material,d.color,light_direction=options.light,specular_alpha_support_scale=.70))
        atoms.append(CylinderAtom(source.index,source.position,p,d.radius,sphere))
    for i,a in enumerate(atoms):
        for b in atoms[i+1:]:
            delta=_sub(a.world,b.world)
            if sqrt(_dot(delta,delta))<=a.radius_world+b.radius_world+1e-9:raise ValueError('intersecting or tangent display spheres unsupported')
    by_atom={a.identity:a for a in atoms};rows=[]
    for bond in structure.bonds:
        a,b=by_atom[bond.a],by_atom[bond.b];delta=_sub(b.projected,a.projected);length=hypot(*delta[:2])
        collapsed=length<.25
        if collapsed and bond.order!=1:raise ValueError('bond projection collapses')
        n=(-delta[1]/length,delta[0]/length) if length else (1.,0.);world_n=tuple(n[0]*camera.basis[0][j]+n[1]*camera.basis[1][j] for j in range(3))
        offsets, _ = bond_offsets(structure, bond, options.radius, options.multiple_spacing, world_n,
                                  endpoint_radius=min(a.radius_world,b.radius_world))
        for strand, offset in enumerate(offsets):
            if abs(offset)+options.radius>=min(a.radius_world,b.radius_world)-1e-8:raise ValueError('entire endpoint cylinder disc must lie strictly inside both display spheres')
            shift=_mul(world_n,offset);solid=CylinderSolid(_add(a.world,shift),_add(b.world,shift),options.radius)
            surface=_surface(solid,camera,options,work,(a.radius_world,b.radius_world),offset,collapsed_single=collapsed)
            for other in atoms:
                if other.identity not in (bond.a,bond.b) and _sphere_distance(solid,other.world)<=other.radius_world+1e-8:
                    raise ValueError('nonincident sphere/cylinder penetration or tangency unsupported')
            direction=_unit(_sub(solid.end,solid.start))
            ta=sqrt(a.radius_world**2-(abs(offset)+options.radius)**2)
            tb=sqrt(b.radius_world**2-(abs(offset)+options.radius)**2)
            trimmed=(_add(solid.start,_mul(direction,ta)),_sub(solid.end,_mul(direction,tb)))
            rows.append((bond,strand,shift,surface,trimmed,_shape(surface.contour)))
    # Capsule separation of the conservative exterior axis intervals guarantees
    # that actual cylinder surfaces cannot cross outside endpoint spheres.
    for i,row in enumerate(rows):
        for other in rows[i+1:]:
            if _segment_distance(*row[4],*other[4])<=row[3].solid.radius+other[3].solid.radius+1e-8:
                raise ValueError('exterior cylinders not conservatively separated')
    disks={a.identity:_disk(a.projected[:2],a.radius_world*camera.scale,options.chord_tolerance_px,work) for a in atoms}
    visible=[row[5] for row in rows]
    for i,row in enumerate(rows):
        surface=row[3]
        for atom in atoms:
            if atom.identity in (row[0].a,row[0].b):continue  # exact transverse endpoint trim above
            overlap=row[5].intersection(disks[atom.identity])
            for part in _components(overlap):
                if part.area<1e-10:continue
                p=part.representative_point();hit=ray_cylinder(surface,(p.x,p.y))
                if hit is None:raise ValueError('polygon/ray disagreement in sphere overlap')
                x,y,z=atom.projected;depth=z+sqrt(max(0.,(atom.radius_world*camera.scale)**2-(p.x-x)**2-(p.y-y)**2))
                if abs(depth-hit[0])<1e-7:raise ValueError('ambiguous sphere/cylinder order')
                if depth>hit[0]:visible[i]=_subtract_visible_part(visible[i],disks[atom.identity],overlap,part)
    for i,row in enumerate(rows):
        for j,other in enumerate(rows[i+1:],i+1):
            overlap=row[5].intersection(other[5])
            for part in _components(overlap):
                if part.area<1e-10:continue
                p=part.representative_point();a=ray_cylinder(row[3],(p.x,p.y));b=ray_cylinder(other[3],(p.x,p.y))
                if a is None or b is None:raise ValueError('polygon/ray disagreement in cylinder overlap')
                if abs(a[0]-b[0])<1e-7:raise ValueError('ambiguous cylinder order')
                loser=j if a[0]>b[0] else i
                front = row[5] if loser==j else other[5]
                visible[loser]=_subtract_visible_part(visible[loser],front,overlap,part)
    cylinders=[]
    for row,region in zip(rows,visible):
        bond,strand,shift,surface,trimmed,raw=row
        if raw.equals(region):commands=surface.side_commands;contour=surface.contour
        else:commands,contour=_native(region,budget)
        fill=_fill(surface,commands,options) if commands else None
        cylinders.append(CylinderStrand(bond.index,strand,(bond.a,bond.b),shift,surface,commands,fill,contour,raw.area,region.area))
    updated=[]
    ordered=sorted(atoms,key=lambda a:(a.projected[2],a.identity))
    for i,atom in enumerate(ordered):
        contour=disks[atom.identity]
        for other in ordered[i+1:]:contour=contour.difference(disks[other.identity])
        for region in visible:contour=contour.difference(region)
        updated.append(replace(atom,visible_contour=_parts(contour)))
    shapes=1+sum(a.sphere.cost.shapes for a in atoms)+sum(bool(c.commands) for c in cylinders)
    commands=sum(a.sphere.cost.commands for a in atoms)+sum(len(c.commands) for c in cylinders)
    stops=sum(a.sphere.cost.stops for a in atoms)+sum(len(c.fill.stops) for c in cylinders if c.fill)
    if shapes>budget.max_shapes or commands>budget.max_commands or stops>budget.max_stops:raise ValueError('native shape/path/stop budget exceeded')
    boxes=[a.sphere.bounds for a in atoms];bounds=(min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))
    evidence=canonical({'model':'finite circular cylinder with closed end discs; endpoint discs contained in incident spheres',
        'side_parameterization':'X=A+t*d+q*n+sqrt(r*r-q*q)*m; m=(V-h*d)/k',
        'side_depth':'z=Az+h*s/k+sqrt(r*r-q*q)/k; finite t=(s+h*sqrt(r*r-q*q))/k',
        'endpoint_trim':'entire transverse q range; sphere/cylinder intersection or sphere silhouette for back exit',
        'separation':'nonincident exact sphere-to-closed-cylinder distance; conservative exterior capsule pairs',
        'ordering':'actual analytic front ray per connected projected intersection; disjoint surfaces cannot exchange order',
        **({'endpoint_occluded_single_bonds':[c.bond_identity for c in cylinders if not c.surface.side_commands]}
           if any(not c.surface.side_commands for c in cylinders) else {}),
        'curve_error':'sampled cubic residual, explicit flattening/chord and native allowances; not global interval/Hausdorff certificate',
        'chord_tolerance_px':options.chord_tolerance_px,'source_sha256':structure.source_sha256,'basis':camera.basis,
        'chemistry':chemistry,'chemistry_validation':None if chemistry_report is None else chemistry_report.record(),
        'caps':'true finite disc projected ellipse; bond endpoint discs fully internal and omitted',
        'shading':'one continuous transverse normal-derived native field, constant along an ideal cylinder; native pixel interpolation uncalibrated'})
    return CylinderBondPlan(structure,camera,displays,options,budget,tuple(updated),tuple(cylinders),bounds,
        (shapes,commands,stops,pairs,work.count),evidence,chemistry,chemistry_report)


def _snapshot(node):
    from lxml import etree
    return node,node.tag,dict(node.attrib),etree._Element.text.__get__(node),etree._Element.tail.__get__(node),tuple(_snapshot(c) for c in node)


def _restore(state):
    from lxml import etree
    n,tag,attrs,text,tail,children=state;n.tag=tag;n.attrib.clear();n.attrib.update(attrs)
    etree._Element.text.__set__(n,text);etree._Element.tail.__set__(n,tail)
    for child in tuple(n):n.remove(child)
    for child in children:_restore(child);n.append(child[0])


def _same(state):
    from lxml import etree
    n,tag,attrs,text,tail,children=state
    return n.tag==tag and dict(n.attrib)==attrs and etree._Element.text.__get__(n)==text and etree._Element.tail.__get__(n)==tail and tuple(n)==tuple(c[0] for c in children) and all(_same(c) for c in children)


def emit_cylinder_bonds(canvas,name,plan):
    from edit_native import set_semantic_metadata
    from pptx_primitives import Canvas
    if not isinstance(canvas,Canvas) or type(name) is not str or not name.strip() or len(name)>70:raise ValueError('Canvas and bounded name required')
    if type(plan) is not CylinderBondPlan or prepare_cylinder_bonds(plan.structure,plan.camera,plan.displays,
            options=plan.options,budget=plan.budget,chemistry=plan.chemistry)!=plan:
        raise ValueError('cylinder plan differs from deterministic source replay')
    if any(s.name==name for s in canvas.slide.shapes):raise ValueError('cylinder root name exists')
    plan_sha256=plan.sha256
    state=_snapshot(canvas.slide._element)
    try:
        shapes=[]
        for atom in plan.atoms:
            shape=emit_sphere(canvas,f'{name} / atom {atom.identity}',atom.sphere)
            if plan.camera.screen_y_sign==-1:
                shape._element.find('p:grpSpPr',shape._element.nsmap).find('a:xfrm',shape._element.nsmap).set('flipV','1')
            set_semantic_metadata(shape,{'kind':'cylinder_bond_atom','identity':atom.identity,'world':atom.world,'projected':atom.projected,
                'display_radius_world':atom.radius_world,'source_sha256':plan.structure.source_sha256,'plan_sha256':plan_sha256})
            shapes.append(shape)
        for cylinder in plan.cylinders:
            if not cylinder.commands:continue
            shape=canvas.path(f'{name} / bond {cylinder.bond_identity} / cylinder {cylinder.strand}',cylinder.commands,
                {'stops':cylinder.fill.drawing_stops(),'angle':cylinder.fill.angle})
            set_semantic_metadata(shape,{'kind':'cylinder_bond_side','bond_identity':cylinder.bond_identity,'strand':cylinder.strand,'endpoints':cylinder.endpoints,
                'solid':asdict(cylinder.surface.solid),'offset_world':cylinder.offset_world,'model':'finite circular cylinder; analytic surface depth',
                'source_sha256':plan.structure.source_sha256,'plan_sha256':plan_sha256})
            shapes.append(shape)
        group=canvas.group(name,shapes)
        set_semantic_metadata(group,{'kind':'cylinder_bond_scene','source_sha256':plan.structure.source_sha256,'plan_sha256':plan_sha256,
            'camera':plan.camera.record(),'basis_right_down_view':plan.camera.basis,'world_light':plan.options.light,'cost':plan.cost})
        parent=group._element.getparent();index=parent.index(group._element);parent.remove(group._element);unchanged=_same(state);parent.insert(index,group._element)
        if not unchanged:raise ValueError('prior Canvas content or node identity mutated')
        return group
    except BaseException:
        _restore(state)
        raise


def annotation_geometry(plan):
    if type(plan) is not CylinderBondPlan:raise ValueError('CylinderBondPlan required')
    return {'source_sha256':plan.structure.source_sha256,
        'atoms':tuple({'identity':a.identity,'world':a.world,'anchor':a.projected[:2],'contour':a.visible_contour} for a in plan.atoms),
        'bonds':tuple({'identity':c.bond_identity,'strand':c.strand,'endpoints':c.endpoints,'solid':asdict(c.surface.solid),
                      'offset_world':c.offset_world,'anchor':tuple((x+y)/2 for x,y in zip(c.surface.projected_start[:2],plan.camera.project(c.surface.solid.end)[:2])),
                      'contour':c.contour} for c in plan.cylinders)}
