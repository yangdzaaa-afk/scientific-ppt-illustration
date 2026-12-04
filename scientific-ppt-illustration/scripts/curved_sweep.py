# SPDX-License-Identifier: MIT
"""Finite planar circular sweeps with native cubic silhouettes and end disks.

The spine is genuinely cubic, not a sampled mesh. Visibility and color checks
are measured guards in a deliberately narrow domain; they are not ray tracing
or a global approximation theorem. Coordinates are conceptual model units.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import islice
import json
from math import cos, sin, sqrt, hypot, pi, tan, isfinite

from spatial_geometry import Camera
from native_color_field import ColorRamp, compile_field, lattice_frame

MODEL = 'planar-cubic-circular-sweep-v1'
LIMITS = ('Open planar C1 cubic chain; constant circular radius; opaque solid ends.',
          'Orthographic view with abs(view dot plane normal)>=0.80; no general self-occlusion solver.',
          'Contour fitting, projected visibility and encoded RGB errors are finite measurements, not global bounds or PowerPoint pixel calibration.',
          'Shared geometry lattice prevents distinct quantization of common points; it does not prove antialiased pixel seams invisible.')


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _num(value, label, low=-10000, high=10000):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(label+' must be finite bounded numeric, not bool')
    return float(value)


def _seq(value, cap, label):
    try:
        rows = tuple(islice(iter(value), cap+1))
    except TypeError as error:
        raise ValueError(label+' must be a finite sequence') from error
    if len(rows)>cap:
        raise ValueError(label+' exceeds finite input cap')
    return rows


def _vec(value, count, label):
    rows = _seq(value, count, label)
    if len(rows)!=count:
        raise ValueError(label+' has wrong dimension')
    return tuple(_num(v,label) for v in rows)


def _add(a,b): return tuple(x+y for x,y in zip(a,b))
def _sub(a,b): return tuple(x-y for x,y in zip(a,b))
def _mul(a,s): return tuple(x*s for x in a)
def _dot(a,b): return sum(x*y for x,y in zip(a,b))
def _cross(a,b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def _length(v): return sqrt(_dot(v,v))
def _unit(v):
    length=_length(v)
    if length<1e-10: raise ValueError('degenerate tangent or direction')
    return _mul(v,1/length)


@dataclass(frozen=True)
class CurvedSweep:
    cubics: tuple
    radius: float
    plane_origin: tuple = (0,0,0)
    plane_u: tuple = (1,0,0)
    plane_v: tuple = (0,1,0)

    def __post_init__(self):
        cubics=tuple(tuple(_vec(p,2,'cubic control') for p in _seq(c,4,'cubic'))
                     for c in _seq(self.cubics,8,'cubic chain'))
        if not cubics or any(len(c)!=4 for c in cubics): raise ValueError('one to eight cubic segments required')
        object.__setattr__(self,'cubics',cubics)
        object.__setattr__(self,'radius',_num(self.radius,'radius',.001,1000))
        for key in ('plane_origin','plane_u','plane_v'):
            object.__setattr__(self,key,_vec(getattr(self,key),3,key))
        if (abs(_length(self.plane_u)-1)>1e-10 or abs(_length(self.plane_v)-1)>1e-10
                or abs(_dot(self.plane_u,self.plane_v))>1e-10):
            raise ValueError('plane axes must be explicit orthonormal directions')
        for a,b in zip(cubics,cubics[1:]):
            # The common cubic factor 3 cancels. An absolute handle delta can
            # hide a large angle/speed mismatch when both derivatives are tiny.
            da,db=_sub(a[3],a[2]),_sub(b[1],b[0])
            la,lb=_length(da),_length(db)
            if (min(la,lb)==0 or _length(_sub(a[3],b[0]))>1e-9
                    or _length(_sub(da,db))>1e-10*max(la,lb)
                    or _length(_sub(_mul(da,1/la),_mul(db,1/lb)))>1e-10):
                raise ValueError('cubic chain must be position-continuous and C1, not merely tangent aligned')

    @classmethod
    def from_record(cls, value):
        if not isinstance(value,dict) or set(value)-set(cls.__dataclass_fields__): raise ValueError('unknown curved sweep fields')
        if not {'cubics','radius'}<=set(value):raise ValueError('missing cubic sweep source')
        return cls(**value)


@dataclass(frozen=True)
class SweepAppearance:
    base_rgb: str = '86A2B8'
    light: tuple = (-.4,.7,1)
    ambient: float = .35

    def __post_init__(self):
        if (type(self.base_rgb) is not str or len(self.base_rgb)!=6
                or any(c not in '0123456789abcdefABCDEF' for c in self.base_rgb)):
            raise ValueError('explicit six-digit RGB required')
        object.__setattr__(self,'base_rgb',self.base_rgb.upper())
        object.__setattr__(self,'light',_vec(self.light,3,'light'))
        _unit(self.light)
        object.__setattr__(self,'ambient',_num(self.ambient,'ambient',.1,1))


@dataclass(frozen=True)
class SweepTolerance:
    contour_px: float = .08
    color_rgb: float = 14
    seam_rgb: float = 10

    def __post_init__(self):
        for key,low,high in (('contour_px',.005,1),('color_rgb',1,30),('seam_rgb',1,30)):
            object.__setattr__(self,key,_num(getattr(self,key),key,low,high))


@dataclass(frozen=True)
class SweepBudget:
    max_patches: int = 64
    max_shapes: int = 70
    max_commands: int = 4000
    max_stops: int = 2200
    max_work: int = 200000

    def __post_init__(self):
        for key,value in asdict(self).items():
            if type(value) is not int or not 0<=value<=500000: raise ValueError('invalid finite '+key)
        if self.max_patches>128: raise ValueError('patch cap cannot exceed 128')


@dataclass(frozen=True)
class SweepLayer:
    role: str
    commands: tuple
    fill: object  # NativeFieldFill or explicit solid RGB
    interval: tuple = ()


@dataclass(frozen=True)
class SweepCost:
    shapes: int
    commands: int
    stops: int
    patches: int
    work: int


@dataclass(frozen=True)
class SweepPlan:
    sweep: CurvedSweep
    camera: Camera
    appearance: SweepAppearance
    tolerance: SweepTolerance
    budget: SweepBudget
    layers: tuple
    contour: tuple
    anchors: tuple
    bounds: tuple
    cost: SweepCost
    canonical_evidence: str

    @property
    def evidence(self): return json.loads(self.canonical_evidence)

    def record(self):
        value=asdict(self); value.pop('canonical_evidence')
        return json.loads(_json({'model':MODEL,'schema_version':1,**value,'evidence':self.evidence,'limits':LIMITS}))

    @property
    def sha256(self): return sha256(_json(self.record()).encode()).hexdigest()


def _eval(c,t):
    s=1-t
    p=tuple(s**3*c[0][i]+3*s*s*t*c[1][i]+3*s*t*t*c[2][i]+t**3*c[3][i] for i in (0,1))
    d=tuple(3*(s*s*(c[1][i]-c[0][i])+2*s*t*(c[2][i]-c[1][i])+t*t*(c[3][i]-c[2][i])) for i in (0,1))
    a=tuple(6*(s*(c[2][i]-2*c[1][i]+c[0][i])+t*(c[3][i]-2*c[2][i]+c[1][i])) for i in (0,1))
    return p,d,a


def _world(sweep,p,vector=False):
    return tuple((0 if vector else o)+u*p[0]+v*p[1]
                 for o,u,v in zip(sweep.plane_origin,sweep.plane_u,sweep.plane_v))


def _frame(sweep,camera,segment,t):
    p,d,a=_eval(sweep.cubics[segment],t)
    p,d,a=_world(sweep,p),_world(sweep,d,True),_world(sweep,a,True)
    tangent=_unit(d); derivative=_mul(_sub(a,_mul(tangent,_dot(tangent,a))),1/_length(d))
    cross=_cross(tangent,camera.view_direction); e=_unit(cross)
    cross_d=_cross(derivative,camera.view_direction)
    e_d=_mul(_sub(cross_d,_mul(e,_dot(e,cross_d))),1/_length(cross))
    f=_unit(_sub(camera.view_direction,_mul(tangent,_dot(tangent,camera.view_direction))))
    return p,d,tangent,e,e_d,f


def surface_point(sweep,camera,segment,t,phi):
    """Query the visible half ring (phi +/- pi/2 are analytic silhouettes)."""
    if type(sweep) is not CurvedSweep or type(camera) is not Camera: raise ValueError('exact sweep/camera required')
    if camera.projection!='orthographic':raise ValueError('surface query requires orthographic camera')
    if type(segment) is not int or not 0<=segment<len(sweep.cubics): raise ValueError('segment outside chain')
    t=_num(t,'t',0,1); phi=_num(phi,'phi',-pi/2,pi/2)
    p,_,_,e,_,f=_frame(sweep,camera,segment,t)
    normal=_add(_mul(e,sin(phi)),_mul(f,cos(phi)))
    world=_add(p,_mul(normal,sweep.radius))
    return world,normal,camera.project(world)[:2]


def _split(c):
    a,b,d=tuple(_mul(_add(x,y),.5) for x,y in zip(c,c[1:])); e,f=_mul(_add(a,b),.5),_mul(_add(b,d),.5)
    m=_mul(_add(e,f),.5)
    return (c[0],a,e,m),(m,f,d,c[3])


def _regularity(sweep,charge):
    direction=_unit(_sub(sweep.cubics[-1][-1],sweep.cubics[0][0]))
    worst=0
    def visit(c,depth):
        nonlocal worst
        charge()
        d=[_mul(_sub(b,a),3) for a,b in zip(c,c[1:])]
        advance=min(_dot(v,direction) for v in d)
        if advance<=1e-8: raise ValueError('spine must advance along its global chord; closed/reversing/degenerate spine rejected')
        lower=[]
        for axis in (0,1):
            lo,hi=min(v[axis] for v in d),max(v[axis] for v in d)
            lower.append(0 if lo<=0<=hi else min(abs(lo),abs(hi)))
        speed=max(_length(lower),advance)
        acc=[_mul(_sub(b,a),2) for a,b in zip(d,d[1:])]
        numerator=max(abs(v[0]*a[1]-v[1]*a[0]) for v in d for a in acc)
        ratio=sweep.radius*numerator/speed**3
        if ratio>.35:
            if depth>=12: raise ValueError('curvature radius guard cannot certify radius*kappa<=0.35')
            for child in _split(c):visit(child,depth+1)
        else: worst=max(worst,ratio)
    for c in sweep.cubics:visit(c,0)
    return worst


def _side_curve(sweep,camera,index,a,b,sign):
    controls=[]
    for t in (a,b):
        p,d,_,e,e_d,_=_frame(sweep,camera,index,t)
        point=camera.project(_add(p,_mul(e,sign*sweep.radius)))[:2]
        derivative=camera.coordinates(_add(d,_mul(e_d,sign*sweep.radius)))[:2]
        controls.append((point,_mul(derivative,camera.scale)))
    p,d=controls[0];q,dd=controls[1];h=(b-a)/3
    return p,_add(p,_mul(d,h)),_sub(q,_mul(dd,h)),q


def _reverse(c):return c[::-1]
def _command(c):return ('C',*c[1],*c[2],*c[3])


def _ring(sweep,camera,index,t,start,end):
    p,_,_,e,_,f=_frame(sweep,camera,index,t)
    count=max(1,round(abs(end-start)/(pi/8)))
    def point(angle):return camera.project(_add(p,_mul(_add(_mul(e,sin(angle)),_mul(f,cos(angle))),sweep.radius)))[:2]
    def derivative(angle):
        value=camera.coordinates(_mul(_sub(_mul(e,cos(angle)),_mul(f,sin(angle))),sweep.radius))
        return tuple(v*camera.scale for v in value[:2])
    rows=[('M',*point(start))]
    for i in range(count):
        a,b=start+(end-start)*i/count,start+(end-start)*(i+1)/count;k=4/3*tan((b-a)/4)
        rows.append(('C',*_add(point(a),_mul(derivative(a),k)),*_sub(point(b),_mul(derivative(b),k)),*point(b)))
    return tuple(rows)


def _region(sweep,camera,intervals):
    i,a,_=intervals[0]; j,_,b=intervals[-1]
    negative=[_side_curve(sweep,camera,k,x,y,-1) for k,x,y in intervals]
    positive=[_side_curve(sweep,camera,k,x,y,1) for k,x,y in intervals]
    return (('M',*negative[0][0]),*(_command(c) for c in negative),
            *_ring(sweep,camera,j,b,-pi/2,pi/2)[1:],
            *(_command(_reverse(c)) for c in reversed(positive)),
            *_ring(sweep,camera,i,a,pi/2,-pi/2)[1:],('Z',))


def _color(appearance,normal):
    brightness=appearance.ambient+(1-appearance.ambient)*max(0,_dot(normal,_unit(appearance.light)))
    return tuple(int(appearance.base_rgb[i:i+2],16)*brightness for i in (0,2,4))


def _hex(values):return ''.join(f'{max(0,min(255,round(x))):02X}' for x in values)


def _fill(sweep,camera,appearance,index,a,b,commands):
    p,_,_,e,_,f=_frame(sweep,camera,index,(a+b)/2)
    direction=camera.coordinates(e)[:2]; center=camera.project(p)[:2]; radius=sweep.radius*camera.scale
    field=(direction[0]/radius,direction[1]/radius,-_dot(direction,center)/radius)
    # Same normal/light expression for every section, rather than a white stripe.
    knots=[]
    for u in (-1,-.995,-.98,-.94,-.85,-.7,-.5,-.25,0,.25,.5,.7,.85,.94,.98,.995,1):
        n=_add(_mul(e,u),_mul(f,sqrt(max(0,1-u*u))))
        knots.append((u,_hex(_color(appearance,n))))
    return compile_field(field,ColorRamp(tuple(knots)),lattice_frame(commands))


def _crosses(poly):
    # Strict intersection; close/coincident non-neighbor boundaries also reject.
    def orient(a,b,c): return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    segments=list(zip(poly,poly[1:]+poly[:1]))
    for i,(a,b) in enumerate(segments):
        for j,(c,d) in enumerate(segments[i+2:],i+2):
            if i==0 and j==len(segments)-1:continue
            if max(min(a[0],b[0]),min(c[0],d[0]))>min(max(a[0],b[0]),max(c[0],d[0])):continue
            if max(min(a[1],b[1]),min(c[1],d[1]))>min(max(a[1],b[1]),max(c[1],d[1])):continue
            if orient(a,b,c)*orient(a,b,d)<-1e-12 and orient(c,d,a)*orient(c,d,b)<-1e-12:return True
    return False


def prepare_curved_sweep(sweep,camera,*,appearance=SweepAppearance(),tolerance=SweepTolerance(),budget=SweepBudget()):
    if any(type(v) is not cls for v,cls in ((sweep,CurvedSweep),(camera,Camera),(appearance,SweepAppearance),(tolerance,SweepTolerance),(budget,SweepBudget))):
        raise ValueError('exact frozen sweep, Camera, appearance, tolerance and budget required')
    sweep=CurvedSweep(**asdict(sweep));camera=Camera(**asdict(camera));appearance=SweepAppearance(**asdict(appearance))
    tolerance=SweepTolerance(**asdict(tolerance));budget=SweepBudget(**asdict(budget))
    for key in ('azimuth','elevation','scale','focal_distance','near'):
        _num(getattr(camera,key),'camera '+key,0 if key in ('scale','focal_distance','near') else -10000,10000)
    for value in camera.origin:_num(value,'camera origin',-100000,100000)
    if camera.projection!='orthographic':raise ValueError('perspective sweep rejected')
    view=camera.view_direction; plane_normal=_cross(sweep.plane_u,sweep.plane_v)
    if abs(_dot(plane_normal,view))<.80:raise ValueError('view too oblique to the spine plane; self-occlusion domain rejected')
    if not 2<=sweep.radius*camera.scale<=2000:raise ValueError('projected radius outside [2,2000]px')
    work=0
    def charge(count=1):
        nonlocal work
        work+=count
        if work>budget.max_work:raise ValueError('sweep work budget exceeded')
    ratio=_regularity(sweep,charge)
    for index,t in ((0,0),(len(sweep.cubics)-1,1)):
        axial=abs(_dot(_frame(sweep,camera,index,t)[2],view))
        if 1e-10<axial<.025:raise ValueError('end disk projection is near edge-on; explicit degeneracy rejected')
    intervals=[];geometry_error=0.;color_error=0.
    def fit(index,a,b,depth):
        nonlocal geometry_error,color_error
        charge()
        paths=(_side_curve(sweep,camera,index,a,b,-1),_side_curve(sweep,camera,index,a,b,1))
        ge=0.
        for sign,c in zip((-1,1),paths):
            for q in range(1,8):
                s=q/8; actual=surface_point(sweep,camera,index,a+(b-a)*s,sign*pi/2)[2]
                fitted=_eval(c,s)[0];ge=max(ge,hypot(*_sub(actual,fitted)));charge()
        commands=_region(sweep,camera,((index,a,b),));fill=_fill(sweep,camera,appearance,index,a,b,commands)
        ce=0.
        for s in (0,.25,.5,.75,1):
            for k in range(65):
                _,normal,point=surface_point(sweep,camera,index,a+(b-a)*s,-pi/2+pi*k/64)
                ce=max(ce,max(abs(x-y) for x,y in zip(fill.color(point),_color(appearance,normal))));charge()
        if ge>tolerance.contour_px or ce>tolerance.color_rgb:
            if depth>=12:raise ValueError('measured contour/color target cannot be met')
            fit(index,a,(a+b)/2,depth+1);fit(index,(a+b)/2,b,depth+1)
        else:
            if len(intervals)>=budget.max_patches:raise ValueError('sweep patch budget exceeded')
            intervals.append((index,a,b));geometry_error=max(geometry_error,ge);color_error=max(color_error,ce)
    for index in range(len(sweep.cubics)):fit(index,0,1,0)
    def make_layers():
        return [SweepLayer('side-gradient',_region(sweep,camera,(interval,)),
                           _fill(sweep,camera,appearance,*interval,_region(sweep,camera,(interval,))),interval) for interval in intervals]
    patches=make_layers(); seam=0.
    # Refine both sides of a failed interface; no unreported overpaint/outline.
    for refinement in range(12):
        bad=set();seam=0.
        for j,(a,b) in enumerate(zip(patches,patches[1:])):
            index,_,t=a.interval
            for k in range(65):
                point=surface_point(sweep,camera,index,t,-pi/2+pi*k/64)[2]
                difference=max(abs(x-y) for x,y in zip(a.fill.color(point),b.fill.color(point)));charge()
                seam=max(seam,difference)
                if difference>tolerance.seam_rgb:bad.update((j,j+1))
        if not bad:break
        if len(intervals)+len(bad)>budget.max_patches:raise ValueError('seam target exceeds patch budget')
        intervals=[child for j,(i,a,b) in enumerate(intervals) for child in
                   (((i,a,(a+b)/2),(i,(a+b)/2,b)) if j in bad else ((i,a,b),))]
        patches=make_layers()
    else:raise ValueError('measured seam target cannot be met')
    # Report the final partition, including sections introduced by seam checks.
    geometry_error=color_error=0.
    centers=[];arc=[0.]
    for layer in patches:
        index,a,b=layer.interval
        for fraction in (0,.25,.5,.75,1):
            t=a+(b-a)*fraction
            for k in range(65):
                _,n,p=surface_point(sweep,camera,index,t,-pi/2+pi*k/64)
                color_error=max(color_error,max(abs(x-y) for x,y in zip(layer.fill.color(p),_color(appearance,n))));charge()
        for sign in (-1,1):
            cubic=_side_curve(sweep,camera,index,a,b,sign)
            for k in range(1,8):
                fraction=k/8;p=surface_point(sweep,camera,index,a+(b-a)*fraction,sign*pi/2)[2]
                geometry_error=max(geometry_error,_length(_sub(p,_eval(cubic,fraction)[0])));charge()
        for t in (a,(a+b)/2):
            point=camera.project(_frame(sweep,camera,index,t)[0])[:2]
            if centers:arc.append(arc[-1]+_length(_sub(point,centers[-1])))
            centers.append(point)
    if color_error>tolerance.color_rgb or geometry_error>tolerance.contour_px:
        raise ValueError('final partition fails measured approximation targets')
    radius_px=sweep.radius*camera.scale
    charge(len(centers)**2//2)
    for i,p in enumerate(centers):
        for j in range(i+1,len(centers)):
            if arc[j]-arc[i]>4*radius_px and _length(_sub(p,centers[j]))<2*radius_px+2*tolerance.contour_px:
                raise ValueError('nonlocal sampled tube overlap; self-occlusion unresolved')
    contour=_region(sweep,camera,intervals)
    # Dense sample of exact-source boundary for conservative finite visibility review.
    samples=[]
    for sign,rows in ((-1,intervals),(1,list(reversed(intervals)))):
        for i,a,b in rows:
            ts=[a+(b-a)*k/4 for k in range(4)] if sign==-1 else [b-(b-a)*k/4 for k in range(4)]
            samples.extend(surface_point(sweep,camera,i,t,sign*pi/2)[2] for t in ts)
        i,t=(len(sweep.cubics)-1,1) if sign==-1 else (0,0)
        samples.extend(surface_point(sweep,camera,i,t,(-pi/2+pi*k/16) if sign==-1 else (pi/2-pi*k/16))[2] for k in range(17))
    charge(len(samples)**2//2)
    if _crosses(samples):raise ValueError('sampled projected side contour self-intersects; occlusion unresolved')
    layers=[SweepLayer('continuous-side',contour,appearance.base_rgb),*patches]
    for index,t,outward,label in ((0,0,-1,'start-disk'),(len(sweep.cubics)-1,1,1,'end-disk')):
        tangent=_frame(sweep,camera,index,t)[2]
        if outward*_dot(tangent,view)>1e-10:
            commands=(*_ring(sweep,camera,index,t,0,2*pi),('Z',))
            layers.append(SweepLayer(label,commands,_hex(_color(appearance,_mul(tangent,outward)))))
    points=[(row[j],row[j+1]) for layer in layers for row in layer.commands for j in range(1,len(row),2)]
    if any(max(abs(x),abs(y))>100000 for x,y in points):raise ValueError('native page range exceeded')
    bounds=(min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points))
    if any(min(lattice_frame(layer.commands).grid_extent)<=0 for layer in layers):raise ValueError('native path frame collapsed')
    anchors=(('start',camera.project(_world(sweep,sweep.cubics[0][0]))[:2]),
             ('end',camera.project(_world(sweep,sweep.cubics[-1][-1]))[:2]))
    cost=SweepCost(len(layers)+1,sum(len(l.commands) for l in layers),sum(len(l.fill.stops) if not isinstance(l.fill,str) else 0 for l in layers),len(patches),work)
    for key,value in asdict(cost).items():
        if value>getattr(budget,'max_'+key):raise ValueError('sweep '+key+' budget exceeded')
    evidence={'curvature_ratio_conservative_bound':ratio,'measured_fit_contour_px':geometry_error,
              'measured_fit_color_rgb':color_error,'measured_interface_rgb':seam,
              'visibility_guard':'sampled simple front boundary; no general self-occlusion proof',
              'native_lattice':'global page 10EMU; no geometric gap between repeated source points',
              'native_max_control_displacement_px':max(lattice_frame(l.commands).max_control_displacement_px for l in layers),
              'work_semantics':'regularity visits + fit samples + interface samples + contour pair capacity; not FLOP count',
              'PowerPoint':'not run'}
    return SweepPlan(sweep,camera,appearance,tolerance,budget,tuple(layers),contour,anchors,bounds,cost,_json(evidence))


def _encode_lattice(shape,commands):
    frame=lattice_frame(commands);x,y,w,h=frame.viewport
    transform=shape._element.xpath('./p:spPr/a:xfrm')[0]
    for key,value in zip(('x','y'),(x,y)):transform.find('{http://schemas.openxmlformats.org/drawingml/2006/main}off').set(key,str(round(value*10160)))
    for key,value in zip(('cx','cy'),(w,h)):transform.find('{http://schemas.openxmlformats.org/drawingml/2006/main}ext').set(key,str(round(value*10160)))
    path=shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')[0]
    path.set('w',str(frame.grid_extent[0]));path.set('h',str(frame.grid_extent[1]))
    for native,source in zip(path,commands):
        for point,j in zip(native,range(1,len(source),2)):
            point.set('x',str(round(source[j]*1016)-round(x*1016)))
            point.set('y',str(round(source[j+1]*1016)-round(y*1016)))


def emit_curved_sweep(canvas,name,plan):
    """Exact-source replay, then identity-preserving local Canvas transaction."""
    if type(plan) is not SweepPlan or prepare_curved_sweep(plan.sweep,plan.camera,appearance=plan.appearance,tolerance=plan.tolerance,budget=plan.budget)!=plan:
        raise ValueError('curved sweep plan differs from deterministic source replay')
    return _emit_verified_curved_sweep(canvas,name,plan)


def _emit_verified_curved_sweep(canvas,name,plan):
    """Shared local transaction, called only after the public emitter's replay."""
    from lxml import etree
    from pptx_primitives import Canvas, gradient
    if not isinstance(canvas,Canvas) or not isinstance(name,str) or not name.strip() or len(name)>100:
        raise ValueError('Canvas and bounded nonempty name required')
    if any(s.name==name for s in canvas.slide.shapes):raise ValueError('component identity already exists')
    tree=canvas.slide.shapes._spTree;old=tuple(tree)
    def snapshot(node):
        return (node,node.tag,dict(node.attrib),etree._Element.text.__get__(node),etree._Element.tail.__get__(node),tuple(snapshot(c) for c in node))
    states=tuple(snapshot(n) for n in old);blobs=tuple(etree.tostring(n) for n in old)
    def restore(state):
        node,tag,attrs,text,tail,children=state;node.tag=tag;node.attrib.clear();node.attrib.update(attrs)
        etree._Element.text.__set__(node,text);etree._Element.tail.__set__(node,tail)
        for child in tuple(node):node.remove(child)
        for child in children:restore(child);node.append(child[0])
    def same(state):
        node,tag,attrs,text,tail,children=state
        return tuple(node)==tuple(c[0] for c in children) and all(same(c) for c in children)
    try:
        parts=[]
        for index,layer in enumerate(plan.layers):
            fill=layer.fill if isinstance(layer.fill,str) else gradient(layer.fill.drawing_stops(),layer.fill.angle)
            shape=canvas.path(f'{name} / {layer.role}-{index:02d}',layer.commands,fill)
            _encode_lattice(shape,layer.commands)
            shape._element.xpath('./p:nvSpPr/p:cNvPr')[0].set('descr',_json({'kind':'curved_sweep_layer','role':layer.role,'interval':layer.interval,'plan_sha256':plan.sha256}))
            parts.append(shape)
        group=canvas.group(name,parts)
        group._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].set('descr',_json({'kind':'curved_sweep','model':MODEL,'plan_sha256':plan.sha256,'cost':asdict(plan.cost),'anchors':plan.anchors,'source':{'sweep':asdict(plan.sweep),'camera':asdict(plan.camera),'appearance':asdict(plan.appearance)},'evidence':plan.evidence,'limits':LIMITS}))
        if tuple(tree)!=(*old,group._element) or any(etree.tostring(n)!=blob for n,blob in zip(old,blobs)) or not all(same(s) for s in states):
            raise ValueError('emission modified existing Canvas content')
        return group
    except BaseException:
        for node in tuple(tree):tree.remove(node)
        for state in states:restore(state);tree.append(state[0])
        raise
