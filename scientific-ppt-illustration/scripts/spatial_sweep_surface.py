# SPDX-License-Identifier: MIT
"""Regular spatial cubic circular sweeps with continuous native silhouettes.

Circular sections use a Bishop frame. Geometry is frame-gauge independent;
the frame API is provided for reproducible attachment/mesh coordinates.
Visibility is deliberately limited to a measured non-overlapping front sheet.
"""
from dataclasses import asdict, dataclass
from functools import lru_cache
from hashlib import sha256
from itertools import islice
import json
from math import asin, ceil, cos, hypot, isfinite, pi, sin, sqrt, tan

from spatial_geometry import Camera
from native_color_field import ColorRamp, compile_field, lattice_frame
from curved_sweep import SweepAppearance, SweepLayer, SweepCost, _encode_lattice

MODEL = 'spatial-c1-variable-radius-bishop-sweep-v1'
LIMITS = (
    'Open regular C1 spatial cubic chain and positive C1 cubic Bernstein radius; orthographic opaque solid.',
    'Strict forward world and screen derivative cones; limited slope/curvature; measured simple front sheet, no general self-occlusion solver.',
    'Contour/RMF/color/visibility samples are measured guards, not a global theorem or PowerPoint pixel calibration.',
    'Shared 10EMU geometry and internal field undercoats do not guarantee invisible antialiased seams.',
)


def _json(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def _num(v,label,lo=-10000,hi=10000):
    if type(v) not in (int,float) or not isfinite(v) or not lo<=v<=hi:raise ValueError(label+' requires finite bounded number, not bool')
    return float(v)
def _seq(v,n,label):
    try:r=tuple(islice(iter(v),n+1))
    except TypeError as e:raise ValueError(label+' requires finite sequence') from e
    if len(r)>n:raise ValueError(label+' input cap exceeded')
    return r
def _vec(v,n,label):
    r=_seq(v,n,label)
    if len(r)!=n:raise ValueError(label+' dimension mismatch')
    return tuple(_num(x,label) for x in r)
def _add(a,b):return tuple(x+y for x,y in zip(a,b))
def _sub(a,b):return tuple(x-y for x,y in zip(a,b))
def _mul(a,s):return tuple(x*s for x in a)
def _dot(a,b):return sum(x*y for x,y in zip(a,b))
def _cross(a,b):return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
def _length(a):return sqrt(_dot(a,a))
def _unit(a):
    n=_length(a)
    if n<1e-12:raise ValueError('zero/near-zero tangent or direction')
    return _mul(a,1/n)
def _hex(v):return ''.join(f'{max(0,min(255,round(x))):02X}' for x in v)


@dataclass(frozen=True)
class SpatialSweep:
    cubics: tuple
    radii: tuple
    initial_normal: tuple = (0,1,0)

    def __post_init__(self):
        cs=tuple(tuple(_vec(p,3,'spine control') for p in _seq(c,4,'cubic')) for c in _seq(self.cubics,6,'spine'))
        rs=tuple(tuple(_num(x,'radius control',.002,100) for x in _seq(c,4,'radius cubic')) for c in _seq(self.radii,6,'radii'))
        if not cs or len(cs)!=len(rs) or any(len(c)!=4 for c in (*cs,*rs)):raise ValueError('one to six matching cubic spine/radius segments required')
        for a,b,ra,rb in zip(cs,cs[1:],rs,rs[1:]):
            da,db=_sub(a[3],a[2]),_sub(b[1],b[0]);scale=max(_length(da),_length(db))
            if scale<1e-10 or _length(_sub(a[3],b[0]))>1e-9 or _length(_sub(da,db))>1e-10*scale:
                raise ValueError('spatial spine must be full parameter C1')
            if abs(ra[3]-rb[0])>1e-10 or abs((ra[3]-ra[2])-(rb[1]-rb[0]))>1e-10:
                raise ValueError('radius must be full parameter C1')
            # A C1 spine may have a curvature jump. A stationary radius keeps
            # the geometric tangent plane continuous there; otherwise require
            # continuous curvature, rather than hiding a surface-normal crease.
            if abs(ra[3]-ra[2])>1e-12:
                def curvature(c,t):
                    _,d,acc=_eval(c,t);T=_unit(d)
                    return _mul(_sub(acc,_mul(T,_dot(T,acc))),1/_dot(d,d))
                if _length(_sub(curvature(a,1),curvature(b,0)))>1e-9:raise ValueError('nonstationary radius at a curvature-discontinuous C1 join')
        n=_vec(self.initial_normal,3,'initial normal');t=_unit(_sub(cs[0][1],cs[0][0]))
        if _length(_sub(n,_mul(t,_dot(n,t))))<1e-8:raise ValueError('initial normal parallel to tangent')
        object.__setattr__(self,'cubics',cs);object.__setattr__(self,'radii',rs);object.__setattr__(self,'initial_normal',n)


@dataclass(frozen=True)
class SpatialSweepTolerance:
    contour_px: float=.06
    color_rgb: float=14
    seam_rgb: float=10
    cover_width_px: float=.55
    def __post_init__(self):
        for k,lo,hi in (('contour_px',.005,.5),('color_rgb',1,25),('seam_rgb',1,20),('cover_width_px',.1,1)):
            object.__setattr__(self,k,_num(getattr(self,k),k,lo,hi))


@dataclass(frozen=True)
class SpatialSweepBudget:
    max_patches: int=48
    max_shapes: int=100
    max_commands: int=12000
    max_stops: int=3300
    max_work: int=800000
    def __post_init__(self):
        for k,cap in (('max_patches',48),('max_shapes',100),('max_commands',12000),('max_stops',3300),('max_work',800000)):
            if type(getattr(self,k)) is not int or not 0<=getattr(self,k)<=cap:raise ValueError(k+' must only lower finite cap')


@dataclass(frozen=True)
class BishopFrame:
    center: tuple
    tangent: tuple
    normal: tuple
    binormal: tuple
    radius: float
    radius_slope: float


@dataclass(frozen=True)
class SpatialSweepPlan:
    sweep: SpatialSweep
    camera: Camera
    appearance: SweepAppearance
    tolerance: SpatialSweepTolerance
    budget: SpatialSweepBudget
    layers: tuple
    contour: tuple
    anchors: tuple
    bounds: tuple
    cost: SweepCost
    canonical_evidence: str
    @property
    def evidence(self):return json.loads(self.canonical_evidence)
    def record(self):
        v=asdict(self);v.pop('canonical_evidence')
        return json.loads(_json({'model':MODEL,**v,'evidence':self.evidence,'limits':LIMITS}))
    @property
    def sha256(self):return sha256(_json(self.record()).encode()).hexdigest()


def _eval(c,t):
    u=1-t
    p=tuple(u**3*c[0][k]+3*u*u*t*c[1][k]+3*u*t*t*c[2][k]+t**3*c[3][k] for k in range(len(c[0])))
    d=tuple(3*(u*u*(c[1][k]-c[0][k])+2*u*t*(c[2][k]-c[1][k])+t*t*(c[3][k]-c[2][k])) for k in range(len(c[0])))
    a=tuple(6*(u*(c[2][k]-2*c[1][k]+c[0][k])+t*(c[3][k]-2*c[2][k]+c[1][k])) for k in range(len(c[0])))
    return p,d,a


def _state(s,i,t):
    c,d,a=_eval(s.cubics[i],t);r,rd,_=_eval(tuple((x,) for x in s.radii[i]),t)
    speed=_length(d);T=_unit(d);K=_mul(_sub(a,_mul(T,_dot(T,a))),1/(speed*speed))
    return c,d,T,K,r[0],rd[0]/speed


def _rk4(s,i,t,n,h):
    def f(x,v):
        _,d,T,K,_,_=_state(s,i,x)
        return _mul(T,-_dot(K,v)*_length(d))
    k1=f(t,n);k2=f(t+h/2,_add(n,_mul(k1,h/2)));k3=f(t+h/2,_add(n,_mul(k2,h/2)));k4=f(t+h,_add(n,_mul(k3,h)))
    value=_add(n,_mul(_add(_add(k1,_mul(k2,2)),_add(_mul(k3,2),k4)),h/6))
    T=_state(s,i,t+h)[2]
    return _unit(_sub(value,_mul(T,_dot(value,T))))


@lru_cache(maxsize=24)
def _transport_nodes(s,steps):
    T=_state(s,0,0)[2];n=_unit(_sub(s.initial_normal,_mul(T,_dot(s.initial_normal,T))));segments=[]
    for i in range(len(s.cubics)):
        ns=[n]
        for j in range(steps):n=_rk4(s,i,j/steps,n,1/steps);ns.append(n)
        segments.append(tuple(ns))
    return tuple(segments)


def bishop_frame(sweep,segment,t,*,steps=128):
    """Deterministic RK4 integration of N' = -(T' dot N)T; finite RMF accuracy.

    No Frenet division by curvature. The circular surface does not depend on
    this gauge. steps is a bounded integration accuracy parameter, not mesh LOD.
    """
    if type(sweep) is not SpatialSweep or type(segment) is not int or not 0<=segment<len(sweep.cubics):raise ValueError('exact source and segment required')
    t=_num(t,'t',0,1)
    if type(steps) is not int or not 16<=steps<=512:raise ValueError('RMF steps outside [16,512]')
    j=min(int(t*steps),steps-1);n=_transport_nodes(sweep,steps)[segment][j]
    if t>j/steps:n=_rk4(sweep,segment,j/steps,n,t-j/steps)
    c,_,T,_,r,rs=_state(sweep,segment,t)
    return BishopFrame(c,T,n,_unit(_cross(T,n)),r,rs)


@lru_cache(maxsize=32768)
def _view_state(s,camera,i,t):
    c,d,T,K,r,rs=_state(s,i,t);V=camera.view_direction
    e=_unit(_cross(T,V));f=_unit(_sub(V,_mul(T,_dot(T,V))))
    def query(phi):
        u=_add(_mul(e,sin(phi)),_mul(f,cos(phi)))
        n=_unit(_sub(_mul(u,1-r*_dot(K,u)),_mul(T,rs)))
        return _add(c,_mul(u,r)),n
    # With the guard, the two simple roots each bracket one visible semicircle.
    def root(a,b):
        fa=_dot(query(a)[1],V)
        for _ in range(45):
            m=(a+b)/2;fm=_dot(query(m)[1],V)
            if (fa>=0)==(fm>=0):a=m;fa=fm
            else:b=m
        return (a+b)/2
    if _dot(query(0)[1],V)<=.1 or _dot(query(pi)[1],V)>=-.1:raise ValueError('radius slope/view cone has no stable front sheet')
    return c,d,T,K,r,rs,e,f,root(-pi,0),root(0,pi)


def surface_point(sweep,camera,segment,t,fraction):
    """World point, actual tapered-surface unit normal, page point.

    fraction -1/+1 selects the analytic n dot V = 0 roots, 0 their angular
    midpoint. This is not the constant-radius radial-normal approximation.
    """
    if type(sweep) is not SpatialSweep or type(camera) is not Camera or camera.projection!='orthographic':raise ValueError('exact orthographic source/camera required')
    if type(segment) is not int or not 0<=segment<len(sweep.cubics):raise ValueError('invalid segment')
    t=_num(t,'t',0,1);fraction=_num(fraction,'fraction',-1,1)
    c,_,T,K,r,rs,e,f,lo,hi=_view_state(sweep,camera,segment,t)
    phi=lo+(hi-lo)*(fraction+1)/2;u=_add(_mul(e,sin(phi)),_mul(f,cos(phi)))
    n=_unit(_sub(_mul(u,1-r*_dot(K,u)),_mul(T,rs)));world=_add(c,_mul(u,r))
    return world,n,camera.project(world)[:2]


def _side(s,c,i,a,b,sign):
    def p(t):return surface_point(s,c,i,t,sign)[2]
    def derivative(t):
        h=1e-4
        if t<2*h:ts=[t+j*h for j in range(5)];weights=(-25,48,-36,16,-3)
        elif t>1-2*h:ts=[t-j*h for j in range(5)];weights=(25,-48,36,-16,3)
        else:ts=[t+j*h for j in (-2,-1,0,1,2)];weights=(1,-8,0,8,-1)
        ps=[p(x) for x in ts]
        return tuple(sum(w*q[k] for w,q in zip(weights,ps))/(12*h) for k in range(2))
    # Hermite endpoint tangents are essential where the silhouette is tangent
    # to a section ellipse. Four-point interpolation can make tiny native loops.
    p0,p3=p(a),p(b)
    return p0,_add(p0,_mul(derivative(a),(b-a)/3)),_sub(p3,_mul(derivative(b),(b-a)/3)),p3
def _cmd(c):return ('C',*c[1],*c[2],*c[3])


def _ring(s,c,i,t,start,end):
    center,_,_,_,r,_,e,f,_,_=_view_state(s,c,i,t)
    def point(a):return c.project(_add(center,_mul(_add(_mul(e,sin(a)),_mul(f,cos(a))),r)))[:2]
    def der(a):return _mul(c.coordinates(_mul(_sub(_mul(e,cos(a)),_mul(f,sin(a))),r))[:2],c.scale)
    count=max(1,ceil(abs(end-start)/(pi/8)));rows=[('M',*point(start))]
    for j in range(count):
        a=start+(end-start)*j/count;b=start+(end-start)*(j+1)/count;k=4/3*tan((b-a)/4)
        rows.append(('C',*_add(point(a),_mul(der(a),k)),*_sub(point(b),_mul(der(b),k)),*point(b)))
    return tuple(rows)


def _region(s,c,intervals):
    i,a,_=intervals[0];j,_,b=intervals[-1]
    low=[_side(s,c,k,x,y,-1) for k,x,y in intervals];high=[_side(s,c,k,x,y,1) for k,x,y in intervals]
    lo,hi=_view_state(s,c,j,b)[-2:];begin_hi,begin_lo=_view_state(s,c,i,a)[-1],_view_state(s,c,i,a)[-2]
    return (('M',*low[0][0]),*(_cmd(q) for q in low),*_ring(s,c,j,b,lo,hi)[1:],
            *(_cmd(q[::-1]) for q in reversed(high)),*_ring(s,c,i,a,begin_hi,begin_lo)[1:],('Z',))


def _color(a,n):
    b=a.ambient+(1-a.ambient)*max(0,_dot(n,_unit(a.light)))
    return tuple(int(a.base_rgb[j:j+2],16)*b for j in (0,2,4))


def _fill(s,c,appearance,i,a,b,commands):
    center,_,T,K,r,rs,e,f,_,_=_view_state(s,c,i,(a+b)/2)
    direction=c.coordinates(e)[:2];p=c.project(center)[:2];rp=r*c.scale
    raw=(direction[0]/rp,direction[1]/rp,-_dot(direction,p)/rp)
    # Finite minimax transverse station fit: balance the two silhouette
    # branches over the whole interval, rather than privileging its midpoint.
    # This remains an approximation, checked below against actual world normals.
    limits=[]
    for sign in (-1,1):
        values=[]
        for j in range(5):
            q=surface_point(s,c,i,a+(b-a)*j/4,sign)[2]
            values.append(raw[0]*q[0]+raw[1]*q[1]+raw[2])
        limits.append((min(values)+max(values))/2)
    lo,hi=limits
    if hi-lo<.5:raise ValueError('transverse field station fit collapsed')
    scale=2/(hi-lo);field=(raw[0]*scale,raw[1]*scale,(raw[2]-lo)*scale-1);knots=[]
    for u in (-1,-.995,-.98,-.94,-.85,-.7,-.5,-.25,0,.25,.5,.7,.85,.94,.98,.995,1):
        radial=_add(_mul(e,u),_mul(f,sqrt(max(0,1-u*u))))
        normal=_unit(_sub(_mul(radial,1-r*_dot(K,radial)),_mul(T,rs)))
        knots.append((u,_hex(_color(appearance,normal))))
    return compile_field(field,ColorRamp(tuple(knots)),lattice_frame(commands))


def _split(c):
    levels=[c]
    while len(levels[-1])>1:levels.append(tuple(_mul(_add(a,b),.5) for a,b in zip(levels[-1],levels[-1][1:])))
    return tuple(v[0] for v in levels),tuple(v[-1] for v in reversed(levels))


def _regularity(s,camera,charge):
    axis=_unit(_sub(s.cubics[-1][-1],s.cubics[0][0]));screen=_unit(_sub(camera.project(s.cubics[-1][-1])[:2],camera.project(s.cubics[0][0])[:2]))
    worst=0.;slope=0.
    def visit(c,r,depth):
        nonlocal worst,slope
        charge();ds=tuple(_mul(_sub(b,a),3) for a,b in zip(c,c[1:]));acc=tuple(_mul(_sub(b,a),2) for a,b in zip(ds,ds[1:]))
        advance=min(_dot(d,axis) for d in ds)
        if advance<=1e-7:raise ValueError('world chord forward derivative cone cannot be established')
        lower=[]
        for k in range(3):
            lo,hi=min(d[k] for d in ds),max(d[k] for d in ds)
            lower.append(0 if lo<=0<=hi else min(abs(lo),abs(hi)))
        speed=max(advance,_length(lower))
        screen_advance=min(_dot(camera.coordinates(d)[:2],screen) for d in ds)
        if speed<=1e-7 or screen_advance<=.25*max(_length(d) for d in ds):raise ValueError('spine reverses, folds or approaches end-on screen cone')
        bound=max(r)*max(_length(_cross(d,a)) for d in ds for a in acc)/speed**3
        rs=max(abs(3*(b-a)) for a,b in zip(r,r[1:]))/speed
        if bound>.25 or rs>.12:
            if depth>=12:raise ValueError('curvature/radius-slope regularity bound cannot be established')
            ca,cb=_split(c);ra,rb=_split(tuple((x,) for x in r));visit(ca,tuple(x[0] for x in ra),depth+1);visit(cb,tuple(x[0] for x in rb),depth+1)
        else:worst=max(worst,bound);slope=max(slope,rs)
    for c,r in zip(s.cubics,s.radii):visit(c,r,0)
    return worst,slope


def _native_curve_guard(commands,charge):
    """Finite check of the actual page-grid curve, with no geometry repair."""
    from shapely.geometry import Polygon
    quantized=tuple((r[0],*(round(v*1016)/1016 for v in r[1:])) for r in commands)
    dense=[];last=None
    for row in quantized:
        if row[0] in ('M','L'):last=row[1:];dense.append(last)
        elif row[0]=='C':
            control=(last,row[1:3],row[3:5],row[5:7])
            dense.extend(_eval(control,j/96)[0] for j in range(1,97));last=row[5:7]
    charge(len(dense))
    if len(dense)>20000 or not Polygon(dense).is_valid:raise ValueError('dense native curve guard detects a quantization loop/crossing')
    return quantized


def prepare_spatial_sweep(sweep,camera,*,appearance=SweepAppearance(),tolerance=SpatialSweepTolerance(),budget=SpatialSweepBudget()):
    """Prepare one continuous front sheet; unsupported occlusion rejects before emit."""
    for v,cls in ((sweep,SpatialSweep),(camera,Camera),(appearance,SweepAppearance),(tolerance,SpatialSweepTolerance),(budget,SpatialSweepBudget)):
        if type(v) is not cls:raise ValueError('exact frozen source/camera/options required')
    sweep=SpatialSweep(**asdict(sweep));camera=Camera(**asdict(camera));appearance=SweepAppearance(**asdict(appearance));tolerance=SpatialSweepTolerance(**asdict(tolerance));budget=SpatialSweepBudget(**asdict(budget))
    if camera.projection!='orthographic':raise ValueError('perspective spatial sweep rejected')
    for x in (*camera.origin,camera.azimuth,camera.elevation,camera.scale):_num(x,'camera',-100000,100000)
    if not 2<=min(min(r) for r in sweep.radii)*camera.scale or max(max(r) for r in sweep.radii)*camera.scale>1000:raise ValueError('projected radius outside [2,1000]px')
    # Geometry dependency is explicit; no silent fallback to sampled mesh.
    import shapely
    from shapely.geometry import Polygon, LineString
    from path_geometry import flatten_path
    work=0
    def charge(n=1):
        nonlocal work
        work+=n
        if work>budget.max_work:raise ValueError('spatial sweep work budget exceeded')
    ratio,slope=_regularity(sweep,camera,charge)
    for i,t in ((0,0),(len(sweep.cubics)-1,1)):
        axial=abs(_dot(_state(sweep,i,t)[2],camera.view_direction))
        if 1e-10<axial<.025:raise ValueError('near edge-on end disk rejected')
    intervals=[];ge=ce=0.
    def errors(i,a,b):
        nonlocal ge,ce
        paths=(_side(sweep,camera,i,a,b,-1),_side(sweep,camera,i,a,b,1));g=0.;q=0.
        for sign,path in zip((-1,1),paths):
            for j in range(1,16):
                fraction=j/16;actual=surface_point(sweep,camera,i,a+(b-a)*fraction,sign)[2]
                g=max(g,_length(_sub(actual,_eval(path,fraction)[0])));charge()
        commands=_region(sweep,camera,((i,a,b),));fill=_fill(sweep,camera,appearance,i,a,b,commands)
        for j in range(5):
            for k in range(65):
                _,n,p=surface_point(sweep,camera,i,a+(b-a)*j/4,-1+2*k/64)
                q=max(q,max(abs(x-y) for x,y in zip(fill.color(p),_color(appearance,n))));charge()
        return g,q
    def fit(i,a,b,depth):
        nonlocal ge,ce
        charge();g,q=errors(i,a,b)
        if g>tolerance.contour_px or q>tolerance.color_rgb:
            if depth>=10:raise ValueError('contour/color target unavailable in scalar field domain')
            fit(i,a,(a+b)/2,depth+1);fit(i,(a+b)/2,b,depth+1)
        else:
            if len(intervals)>=budget.max_patches:raise ValueError('spatial sweep patch budget exceeded')
            intervals.append((i,a,b));ge=max(ge,g);ce=max(ce,q)
    for i in range(len(sweep.cubics)):fit(i,0,1,0)
    def make():
        return [SweepLayer('side-field',p,_fill(sweep,camera,appearance,*v,p),v) for v in intervals for p in (_region(sweep,camera,(v,)),)]
    patches=make();seam=0.
    for _ in range(10):
        bad=set();seam=0.
        for j,(left,right) in enumerate(zip(patches,patches[1:])):
            i,_,t=left.interval
            for k in range(65):
                p=surface_point(sweep,camera,i,t,-1+2*k/64)[2]
                error=max(abs(x-y) for x,y in zip(left.fill.color(p),right.fill.color(p)));seam=max(seam,error);charge()
                if error>tolerance.seam_rgb:bad.update((j,j+1))
        if not bad:break
        if len(intervals)+len(bad)>budget.max_patches:raise ValueError('seam field budget exceeded')
        intervals=[v for j,(i,a,b) in enumerate(intervals) for v in (((i,a,(a+b)/2),(i,(a+b)/2,b)) if j in bad else ((i,a,b),))];patches=make()
    else:raise ValueError('measured seam target not met')
    # Final partition must retain original error targets after interface refinement.
    ge=ce=0.
    for v in intervals:
        g,q=errors(*v);ge=max(ge,g);ce=max(ce,q)
    if ge>tolerance.contour_px or ce>tolerance.color_rgb:raise ValueError('final partition error target failed')
    contour=_region(sweep,camera,intervals)
    def polygon(commands):
        quantized=_native_curve_guard(commands,charge)
        flat=flatten_path(quantized,tolerance=.003,max_points=20000,max_subdivisions=20000);charge(flat.point_count+flat.subdivisions)
        if len(flat.subpaths)!=1 or not flat.subpaths[0].closed:raise ValueError('single closed front sheet required')
        p=Polygon(flat.subpaths[0].points)
        if p.is_empty or not p.is_valid or p.area<.1:raise ValueError('projected native front sheet folds or self-intersects')
        return p
    side=polygon(contour);regions=[polygon(p.commands) for p in patches]
    # Measured nonlocal separation screen guard, independent of field patch spacing.
    centers=[];arc=[0.];radii=[]
    for i in range(len(sweep.cubics)):
        for j in range(65 if i==len(sweep.cubics)-1 else 64):
            c,_,_,_,r,_=_state(sweep,i,j/64);p=camera.project(c)[:2]
            if centers:arc.append(arc[-1]+_length(_sub(p,centers[-1])))
            centers.append(p);radii.append(r*camera.scale)
    charge(len(centers)**2//2)
    for i,p in enumerate(centers):
        for j in range(i+1,len(centers)):
            R=radii[i]+radii[j]
            if arc[j]-arc[i]>2.2*R and _length(_sub(p,centers[j]))<R+.1:raise ValueError('nonlocal projected overlap; self-occlusion not supported')
    # Actual native patches may share boundaries but may not positively overdraw
    # remote portions of the front sheet. Adjacent rounding slivers are reported.
    union=regions[0]
    for p in regions[1:]:union=union.union(p)
    partition_difference=side.symmetric_difference(union).area
    if partition_difference>max(.15,side.area*2e-5):raise ValueError('native front partition differs from continuous contour')
    covers=[];records=[];guard=side.buffer(-.033,join_style='mitre')
    for j,(left,right) in enumerate(zip(patches,patches[1:])):
        i,_,t=left.interval;lo,hi=_view_state(sweep,camera,i,t)[-2:]
        ring=_ring(sweep,camera,i,t,lo,hi);flat=flatten_path(ring,tolerance=.003,max_points=2000,max_subdivisions=2000);charge(flat.point_count+flat.subdivisions)
        adjacent=regions[j].union(regions[j+1]);p=LineString(flat.subpaths[0].points).buffer(tolerance.cover_width_px/2,cap_style='flat',quad_segs=8).intersection(adjacent).intersection(guard)
        if p.is_empty or p.geom_type!='Polygon' or p.interiors or not p.is_valid:raise ValueError('internal field cover ambiguous')
        p=p.simplify(.003,preserve_topology=True);points=[]
        for xy in tuple(p.exterior.coords)[:-1]:
            xy=tuple(round(v*1016)/1016 for v in xy)
            if not points or points[-1]!=xy:points.append(xy)
        if points[-1]==points[0]:points.pop()
        if len(points)<3:raise ValueError('internal field cover collapsed')
        start=min(range(len(points)),key=lambda k:points[k]);points=points[start:]+points[:start]
        commands=(('M',*points[0]),*(('L',*p) for p in points[1:]),('Z',));native=polygon(commands)
        if not side.covers(native) or native.distance(side.boundary)<.024 or not adjacent.buffer(.006).covers(native):raise ValueError('internal field cover escaped owner/contour')
        fill=compile_field(left.fill.field,left.fill.ramp,lattice_frame(commands));covers.append(SweepLayer('field-undercoat',commands,fill,left.interval))
        records.append({'owner':j,'neighbor':j+1,'area_px2':native.area,'clearance_px':native.distance(side.boundary)})
    ambient=_hex(tuple(int(appearance.base_rgb[k:k+2],16)*appearance.ambient for k in (0,2,4)))
    layers=[SweepLayer('continuous-side',contour,ambient),*covers,*patches]
    for i,t,sign,label in ((0,0,-1,'start-cap'),(len(sweep.cubics)-1,1,1,'end-cap')):
        normal=_mul(_state(sweep,i,t)[2],sign)
        if _dot(normal,camera.view_direction)>1e-10:
            commands=(*_ring(sweep,camera,i,t,0,2*pi),('Z',));polygon(commands)
            layers.append(SweepLayer(label,commands,_hex(_color(appearance,normal))))
    points=[(r[j],r[j+1]) for layer in layers for r in layer.commands for j in range(1,len(r),2)]
    bounds=(min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points))
    charge(4*(128+256)*len(sweep.cubics)+4*12*len(sweep.cubics))
    rmf_error=max(_length(_sub(bishop_frame(sweep,i,t,steps=128).normal,bishop_frame(sweep,i,t,steps=256).normal)) for i in range(len(sweep.cubics)) for t in (0,.13,.37,.63,.87,1))
    if rmf_error>1e-6:raise ValueError('RMF integration convergence guard failed')
    cost=SweepCost(len(layers)+1,sum(len(l.commands) for l in layers),sum(len(l.fill.stops) for l in layers if not isinstance(l.fill,str)),len(patches),work)
    for k,v in asdict(cost).items():
        if v>getattr(budget,'max_'+k):raise ValueError('spatial sweep '+k+' budget exceeded')
    if max(abs(v) for v in bounds)>100000:raise ValueError('native page coordinate cap exceeded')
    evidence={'curvature_radius_conservative_bound':ratio,'radius_slope_conservative_bound':slope,
        'measured_native_contour_fit_px':ge,'measured_encoded_color_rgb':ce,'measured_field_interface_rgb':seam,
        'native_partition_area_difference_px2':partition_difference,'rmf_128_vs_256_measured':rmf_error,
        'covers':records,'shared_boundary_grid':'global 10EMU; internal owner field recompiled in each native frame',
        'runtime':{'Shapely':shapely.__version__,'GEOS':shapely.geos_version_string},
        'visibility':'forward derivative cones + sampled nonlocal separation + simple native front sheet; not a global self-occlusion proof',
        'native_topology_guard':'uniform 96 samples per emitted cubic plus .003px adaptive flatten; measured, not exact curve topology certification',
        'normal':'normalize((1-r*kappa_dot_u)*u - dr_ds*T)',
        'work_semantics':'declared fit/query/geometry-point/pair-capacity/RK4-stage units, not FLOP count; each silhouette query has fixed 90 bisection iterations',
        'PowerPoint':{'render':'not run','edit':'not run','save_reopen':'not run'}}
    anchors=(('start',camera.project(sweep.cubics[0][0])[:2]),('end',camera.project(sweep.cubics[-1][-1])[:2]))
    return SpatialSweepPlan(sweep,camera,appearance,tolerance,budget,tuple(layers),contour,anchors,bounds,cost,_json(evidence))


def emit_spatial_sweep(canvas,name,plan):
    """Source replay before Canvas; preserve all pre-existing XML node handles."""
    from lxml import etree
    from pptx_primitives import Canvas,gradient
    if type(plan) is not SpatialSweepPlan or prepare_spatial_sweep(plan.sweep,plan.camera,appearance=plan.appearance,tolerance=plan.tolerance,budget=plan.budget)!=plan:raise ValueError('spatial sweep plan differs from deterministic replay')
    if not isinstance(canvas,Canvas) or type(name) is not str or not name.strip() or len(name)>100:raise ValueError('Canvas and bounded nonempty name required')
    if any(s.name==name for s in canvas.slide.shapes):raise ValueError('duplicate component identity')
    slide=canvas.slide._element;tree=canvas.slide.shapes._spTree;old=tuple(tree)
    def snapshot(n):return n,n.tag,dict(n.attrib),etree._Element.text.__get__(n),etree._Element.tail.__get__(n),tuple(snapshot(c) for c in n)
    state=snapshot(slide);before=etree.tostring(slide)
    def restore(s):
        n,tag,attrs,text,tail,children=s;n.tag=tag;n.attrib.clear();n.attrib.update(attrs);etree._Element.text.__set__(n,text);etree._Element.tail.__set__(n,tail)
        for c in tuple(n):n.remove(c)
        for c in children:restore(c);n.append(c[0])
    def same(s,new_root):
        n,tag,attrs,text,tail,children=s;expected=tuple(c[0] for c in children)
        if n is tree:expected=(*expected,new_root)
        return (n.tag==tag and dict(n.attrib)==attrs and etree._Element.text.__get__(n)==text
                and etree._Element.tail.__get__(n)==tail and tuple(n)==expected
                and all(same(c,new_root) for c in children))
    try:
        parts=[];digest=plan.sha256
        for j,layer in enumerate(plan.layers):
            fill=layer.fill if isinstance(layer.fill,str) else gradient(layer.fill.drawing_stops(),layer.fill.angle)
            shape=canvas.path(f'{name} / {layer.role}-{j:02d}',layer.commands,fill);_encode_lattice(shape,layer.commands)
            shape._element.xpath('./p:nvSpPr/p:cNvPr')[0].set('descr',_json({'kind':'spatial_sweep_layer','role':layer.role,'interval':layer.interval,'plan_sha256':digest}));parts.append(shape)
        group=canvas.group(name,parts)
        group._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].set('descr',_json({'kind':'spatial_sweep','model':MODEL,'plan_sha256':digest,'cost':asdict(plan.cost),'source':asdict(plan.sweep),'evidence':plan.evidence}))
        if not same(state,group._element):raise ValueError('emission modified existing Canvas content')
        # Compare full serialization after excluding only the authorized append.
        # This also detects namespace/prefix changes outside the shape tree.
        from copy import deepcopy
        check=deepcopy(slide);check_tree=check.xpath('./p:cSld/p:spTree')[0];check_tree.remove(check_tree[-1])
        if etree.tostring(check)!=before:raise ValueError('emission modified existing Canvas XML')
        return group
    except BaseException:
        restore(state)
        raise
