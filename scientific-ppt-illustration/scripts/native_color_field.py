# SPDX-License-Identifier: MIT
"""Finite RGB ramps mapped through a page affine scalar to native fills.

The comparison model interpolates encoded RGB channels. This is not a
calibration of PowerPoint pixels, color management or gradient interpolation.
"""
from dataclasses import asdict,dataclass
from itertools import islice
from math import atan2,cos,degrees,hypot,isfinite,radians,sin
import re


class ColorFieldError(ValueError):pass
class ColorFieldBudgetError(ColorFieldError):pass


def number(value,label,bound=1e7):
    if type(value) not in (int,float) or not isfinite(value) or abs(value)>bound:
        raise ColorFieldError(label+' must be finite bounded numeric, not bool')
    return float(value)


def sequence(values,cap,label):
    try:result=tuple(islice(iter(values),cap+1))
    except TypeError as error:raise ColorFieldError(label+' requires a finite sequence') from error
    if len(result)>cap:raise ColorFieldBudgetError(label+' exceeds finite cap')
    return result


def vector(value,count,label):
    result=sequence(value,count,label)
    if len(result)!=count:raise ColorFieldError(label+' has wrong dimension')
    return tuple(number(v,label) for v in result)


def rgb(value):
    if type(value) is not str or not re.fullmatch('[0-9A-F]{6}',value):raise ColorFieldError('expected uppercase six-digit RGB')
    return tuple(int(value[i:i+2],16) for i in (0,2,4))


def quantize(value):
    values=vector(value,3,'RGB')
    if any(v<0 or v>255 for v in values):raise ColorFieldError('RGB outside [0,255]')
    return ''.join(f'{round(v):02X}' for v in values)


@dataclass(frozen=True)
class FieldBudget:
    max_stops: int=33
    max_knots: int=257
    max_samples: int=40000

    def __post_init__(self):
        for key,low,cap in (('max_stops',2,33),('max_knots',2,257),('max_samples',1,40000)):
            value=getattr(self,key)
            if type(value) is not int or not low<=value<=cap:raise ColorFieldBudgetError(key+' outside finite cap')


@dataclass(frozen=True)
class ColorRamp:
    knots: tuple

    def __post_init__(self):
        rows=sequence(self.knots,257,'color knots');result=[]
        for row in rows:
            row=sequence(row,2,'color knot')
            if len(row)!=2:raise ColorFieldError('color knot requires parameter and RGB')
            position=number(row[0],'knot parameter');rgb(row[1]);result.append((position,row[1]))
        if len(result)<2 or any(a[0]>=b[0] for a,b in zip(result,result[1:])):
            raise ColorFieldError('color knots must be strictly ordered')
        object.__setattr__(self,'knots',tuple(result))

    def color(self,u):
        u=number(u,'sample parameter')
        if u<=self.knots[0][0]:return rgb(self.knots[0][1])
        for (a,ca),(b,cb) in zip(self.knots,self.knots[1:]):
            if u<=b:
                t=(u-a)/(b-a);return tuple(x+t*(y-x) for x,y in zip(rgb(ca),rgb(cb)))
        return rgb(self.knots[-1][1])


def fit_ramp(function,domain,*,error=1.,budget=FieldBudget(),charge=None):
    """Measured quarter/mid/three-quarter adaptive RGB fit with finite work."""
    if type(budget) is not FieldBudget:raise ColorFieldError('exact FieldBudget required')
    budget=FieldBudget(**asdict(budget))
    a,b=vector(domain,2,'ramp domain');error=number(error,'ramp error',255)
    if a>=b or error<.5:raise ColorFieldError('ordered domain and error >=.5 required')
    count=0
    def use(u):
        nonlocal count
        count+=1
        if count>budget.max_samples:raise ColorFieldBudgetError('ramp sample cap exceeded')
        if charge:charge()
        return function(u)
    values={a:quantize(use(a)),b:quantize(use(b))};pending=[(a,b)]
    while pending:
        left,right=pending.pop();ca,cb=rgb(values[left]),rgb(values[right]);worst=0.
        for f in (.25,.5,.75):
            u=left+(right-left)*f;actual=vector(use(u),3,'shader RGB')
            worst=max(worst,max(abs(v-(x+f*(y-x))) for v,x,y in zip(actual,ca,cb)))
        if worst>error:
            if len(values)>=budget.max_knots:raise ColorFieldBudgetError('ramp knot cap cannot meet measured target')
            mid=(left+right)/2
            if not left<mid<right:raise ColorFieldError('ramp parameter precision collapsed')
            values[mid]=quantize(use(mid));pending.extend(((mid,right),(left,mid)))
    return ColorRamp(tuple(sorted(values.items())))


@dataclass(frozen=True)
class FillFrame:
    """The exact Canvas path control hull and its encoded EMU viewport."""
    control_box: tuple
    viewport: tuple
    grid_extent: tuple
    max_control_displacement_px: float
    encoding: str='canvas'

    def __post_init__(self):
        control=vector(self.control_box,4,'control box');viewport=vector(self.viewport,4,'native viewport')
        grid=sequence(self.grid_extent,2,'path grid')
        if min(control[2:])<.1 or any(type(v) is not int or v<=0 for v in grid) or len(grid)!=2:
            raise ColorFieldError('invalid positive native frame dimensions')
        if self.encoding=='canvas':
            expected=tuple(round(v*10160)/10160 for v in control);expected_grid=tuple(round(v*1000) for v in control[2:])
        elif self.encoding=='shared-emu-grid':
            starts=tuple(round(v*1016) for v in control[:2]);ends=tuple(round((v+d)*1016) for v,d in zip(control[:2],control[2:]))
            expected_grid=tuple(b-a for a,b in zip(starts,ends));expected=tuple(v/1016 for v in (*starts,*expected_grid))
        else:raise ColorFieldError('unknown native frame encoding')
        if viewport!=expected or grid!=expected_grid:
            raise ColorFieldError('native frame differs from exact control-box encoding')
        d=number(self.max_control_displacement_px,'control displacement')
        if d<0:raise ColorFieldError('control displacement must be nonnegative')
        object.__setattr__(self,'control_box',control);object.__setattr__(self,'viewport',viewport)
        object.__setattr__(self,'grid_extent',grid)


def native_frame(commands):
    commands=sequence(commands,1200,'path commands');points=[]
    sizes={'M':2,'L':2,'C':6,'Q':4,'Z':0}
    for row in commands:
        row=sequence(row,7,'path command')
        if not row or row[0] not in sizes or len(row)!=sizes[row[0]]+1:raise ColorFieldError('invalid native path command')
        values=tuple(number(v,'path coordinate') for v in row[1:]);points.extend(zip(values[::2],values[1::2]))
    if not points or commands[0][0]!='M':raise ColorFieldError('native frame requires path points')
    x=min(p[0] for p in points);y=min(p[1] for p in points)
    w=max(max(p[0] for p in points)-x,.1);h=max(max(p[1] for p in points)-y,.1)
    viewport=tuple(round(v*10160)/10160 for v in (x,y,w,h));gw,gh=round(w*1000),round(h*1000)
    displacement=max(hypot(viewport[0]+round((a-x)*1000)*viewport[2]/gw-a,
                           viewport[1]+round((b-y)*1000)*viewport[3]/gh-b) for a,b in points)
    return FillFrame((x,y,w,h),viewport,(gw,gh),displacement)


def lattice_frame(commands):
    """Local viewport on one page-anchored 10-EMU integer lattice.

    Every shared source point rounds once to the same global grid index.
    Local origin/grid extents remain integer translates of that grid.
    """
    original=native_frame(commands);x,y,w,h=original.control_box
    starts=tuple(round(v*1016) for v in (x,y));ends=tuple(round(v*1016) for v in (x+w,y+h))
    extent=tuple(b-a for a,b in zip(starts,ends))
    if min(extent)<=0:raise ColorFieldError('shared EMU grid viewport collapsed')
    viewport=tuple(v/1016 for v in (*starts,*extent))
    points=[(row[i],row[i+1]) for row in commands for i in range(1,len(row),2)]
    displacement=max(hypot(round(a*1016)/1016-a,round(b*1016)/1016-b) for a,b in points)
    return FillFrame(original.control_box,viewport,extent,displacement,'shared-emu-grid')


def affine_from_vertices(points,values):
    points=sequence(points,3,'affine vertices');values=vector(values,3,'affine values')
    if len(points)!=3:raise ColorFieldError('affine field requires three vertices')
    p,q,r=(vector(p,2,'affine vertex') for p in points)
    dx,dy=q[0]-p[0],q[1]-p[1];ex,ey=r[0]-p[0],r[1]-p[1];det=dx*ey-dy*ex
    if abs(det)<=1e-10*max(1,hypot(dx,dy)*hypot(ex,ey)):raise ColorFieldError('degenerate affine field triangle')
    du,dv=values[1]-values[0],values[2]-values[0]
    a,b=(du*ey-dy*dv)/det,(dx*dv-du*ex)/det
    return a,b,values[0]-a*p[0]-b*p[1]


@dataclass(frozen=True)
class NativeFieldFill:
    field: tuple
    encoded_field: tuple
    ramp: ColorRamp
    frame: FillFrame
    angle_units: int
    stops: tuple  # integer 0..100000 positions, RGB
    parameter_range: tuple
    angle_error_degrees: float
    max_affine_parameter_error: float
    max_stop_parameter_error: float
    max_endpoint_color_quantization_error: float

    @property
    def angle(self):return self.angle_units/60000

    def drawing_stops(self):return tuple((p/1000,color,100) for p,color in self.stops)

    def color(self,point):
        x,y=vector(point,2,'fill sample');a,b,c=self.encoded_field;u=a*x+b*y+c
        lo,hi=self.parameter_range;t=max(0.,min(1.,(u-lo)/(hi-lo)))
        for (p,ca),(q,cb) in zip(self.stops,self.stops[1:]):
            if t<=q/100000:
                f=(t-p/100000)/((q-p)/100000)
                return tuple(x+f*(y-x) for x,y in zip(rgb(ca),rgb(cb)))
        return rgb(self.stops[-1][1])


def compile_field(field,ramp,frame,*,budget=FieldBudget()):
    """Encode a page affine scalar, preserving shared source knot stations.

    Angle and positions are explicitly quantized before model measurements.
    Pad stations are constant, not independently refitted clipped intervals.
    """
    a,b,c=vector(field,3,'affine field')
    if type(ramp) is not ColorRamp or type(frame) is not FillFrame or type(budget) is not FieldBudget:
        raise ColorFieldError('exact immutable ramp/frame/budget types required')
    ColorRamp(ramp.knots)
    FieldBudget(**asdict(budget));FillFrame(**asdict(frame))
    if len(ramp.knots)>budget.max_knots:raise ColorFieldBudgetError('shared knot cap exceeded')
    x,y,w,h=vector(frame.viewport,4,'fill viewport');magnitude=hypot(a,b)
    if magnitude<1e-12 or w<=0 or h<=0:raise ColorFieldError('nonzero field and positive viewport required')
    angle=degrees(atan2(b,a))%360;units=round(angle*60000)%21600000;q=radians(units/60000)
    qa,qb=magnitude*cos(q),magnitude*sin(q);cx,cy=x+w/2,y+h/2;qc=c+(a-qa)*cx+(b-qb)*cy
    corners=((x,y),(x+w,y),(x,y+h),(x+w,y+h));values=tuple(qa*u+qb*v+qc for u,v in corners)
    lo,hi=min(values),max(values)
    if hi-lo<1e-10:raise ColorFieldError('native field parameter range collapses')
    rows=[(0,quantize(ramp.color(lo)))];worst=0.
    for u,color in ramp.knots:
        if lo<u<hi:
            position=round((u-lo)/(hi-lo)*100000);worst=max(worst,abs(lo+(hi-lo)*position/100000-u))
            if position==rows[-1][0]:
                if color!=rows[-1][1]:raise ColorFieldError('different shared colors collapse at native stop precision')
            else:rows.append((position,color))
    last=quantize(ramp.color(hi))
    if rows[-1][0]==100000:
        if rows[-1][1]!=last:raise ColorFieldError('last native stop conflicts')
    else:rows.append((100000,last))
    if len(rows)>budget.max_stops:raise ColorFieldBudgetError('native stop cap exceeded')
    error=max(abs((qa-a)*u+(qb-b)*v+qc-c) for u,v in corners)
    da=(units/60000-angle+180)%360-180
    color_error=max(abs(v-q) for u,color in ((lo,rows[0][1]),(hi,rows[-1][1])) for v,q in zip(ramp.color(u),rgb(color)))
    return NativeFieldFill((a,b,c),(qa,qb,qc),ramp,frame,units,tuple(rows),(lo,hi),abs(da),error,worst,color_error)


def page_affine_path_fill(stops, *, start, end, commands=None):
    """Encode one page-anchored, opaque RGB ramp on a supported closed path.

    `start` and `end` locate its 0% and 100% stations (logical page px).
    They are not a local shape axis: clipping, translation, uniform scaling
    and already flattened SVG transforms alter the path's *frame*, not the
    declared page field. Other cases must be deliberately handled elsewhere.
    """
    return _page_path_paint(stops,start,end,commands,opacity_field=False)


def page_affine_alpha_fill(stops, *, start, end, commands=None):
    """Map a single literal pigment's opacity ramp to a closed native path.

    Opacity is a display parameter, not measured transmission or refraction.
    A common pigment avoids making a hidden choice between straight and
    premultiplied RGB interpolation at transparent endpoints.
    """
    return _page_path_paint(stops,start,end,commands,opacity_field=True)


def _page_path_paint(stops,start,end,commands,*,opacity_field):
    key='page_affine_alpha' if opacity_field else 'page_affine_rgb'
    x0,y0=vector(start,2,key+' start');x1,y1=vector(end,2,key+' end')
    dx,dy=x1-x0,y1-y0;span=hypot(dx,dy)
    if span<1e-6:raise ColorFieldError(key+' needs distinct finite page endpoints')
    rows=[];opacities=[]
    for stop in sequence(stops,32,key+' stops'):
        if not isinstance(stop,(tuple,list)) or len(stop)!=3:
            raise ColorFieldError(key+' requires (position,RGB,opacity) stops')
        u,color,alpha=stop;alpha=number(alpha,'opacity')
        if opacity_field:
            if not 0<=alpha<=100:raise ColorFieldError('page_affine_alpha opacity outside [0,100]')
            if rows and color!=rows[0][1]:raise ColorFieldError('page_affine_alpha requires one constant literal pigment')
        elif alpha!=100:
            raise ColorFieldError('page_affine_rgb is opaque only; transparent fields are not supported')
        u=number(u,'stop position',100)
        if not 0<=u<=100:raise ColorFieldError(key+' stop position outside [0,100]')
        rgb(color)
        rows.append((u/100,color));opacities.append(alpha)
    ramp=ColorRamp(tuple(rows))
    if commands is None:return None
    path=sequence(commands,1200,key+' native commands');opened=False
    for cmd in path:
        if not isinstance(cmd,(tuple,list)) or not cmd:raise ColorFieldError(key+' needs explicit closed path commands')
        if cmd[0]=='M':
            if opened:raise ColorFieldError(key+' requires every subpath closed')
            opened=True
        elif not opened:raise ColorFieldError(key+' requires explicit closed subpaths')
        elif cmd[0]=='Z':opened=False
    if opened or not path:raise ColorFieldError(key+' requires every subpath closed')
    a,b=dx/span**2,dy/span**2
    result=compile_field((a,b,-a*x0-b*y0),ramp,native_frame(path))
    if not opacity_field:return {'stops':list(result.drawing_stops()),'angle':result.angle}

    # Use exactly the same quantized native angle and encoded control-box
    # interval as RGB. Interpolate opacity (not RGB or a precomposited pixel)
    # at clipped boundary stations; preserve source stations in the interior.
    lo,hi=result.parameter_range
    def opacity_at(u):
        if u<=rows[0][0]:return opacities[0]
        for i,((left,_),(right,_)) in enumerate(zip(rows,rows[1:])):
            if u<=right:return opacities[i]+(opacities[i+1]-opacities[i])*(u-left)/(right-left)
        return opacities[-1]
    enc=[]
    def append(pos,alpha):
        alpha=round(alpha*1000)
        if enc and pos==enc[-1][0]:
            if alpha!=enc[-1][1]:raise ColorFieldError(key+' different opacities collapse at native stop precision')
        else:enc.append((pos,alpha))
    append(0,opacity_at(lo))
    for (u,_),alpha in zip(rows,opacities):
        if lo<u<hi:append(round((u-lo)/(hi-lo)*100000),alpha)
    append(100000,opacity_at(hi))
    if len(enc)>32:raise ColorFieldBudgetError(key+' requires more than 32 native stops')
    return {'stops':[(p/1000,rows[0][1],alpha/1000) for p,alpha in enc], 'angle':result.angle}


def quantized_alpha_tiles(samples, origin, step, levels, *, max_cells=40000,max_rectangles=2000):
    """Plan an explicitly observed scalar opacity field as disjoint native rectangles.

    No color/geometry inference, fitting, raster attachment or implicit
    resampling. The caller identifies a source-bound single-color field,
    supplies the grid and alpha levels (fractions), and chooses whether a
    sampled appearance is acceptable. Each returned paint bin is a single
    compound path with rectangular, interior-disjoint subpaths. Individual
    cells can be grouped without proliferating one Office shape per sample.
    """
    if type(max_cells) is not int or not 1<=max_cells<=40000:
        raise ColorFieldBudgetError('alpha grid cell budget outside finite cap')
    if type(max_rectangles) is not int or not 1<=max_rectangles<=2000:
        raise ColorFieldBudgetError('alpha rectangle budget outside finite cap')
    x,y=vector(origin,2,'alpha grid origin');dx,dy=vector(step,2,'alpha grid step')
    if min(dx,dy)<.001:raise ColorFieldError('alpha grid step must be >= .001 logical px')
    levels=tuple(number(v,'alpha level',1) for v in sequence(levels,33,'alpha levels'))
    if (len(levels)<2 or levels[0]!=0 or any(a>=b for a,b in zip(levels,levels[1:]))
            or levels[-1]>1):
        raise ColorFieldError('alpha levels must begin at zero and strictly increase within [0,1]')
    rows=sequence(samples,max_cells,'alpha rows')
    if not rows:raise ColorFieldError('alpha grid must be nonempty')
    width=None;assigned=[];worst=0.
    for row in rows:
        raw=sequence(row,max_cells,'alpha row')
        if width is None:width=len(raw)
        if not width or len(raw)!=width:raise ColorFieldError('alpha grid must be rectangular')
        if len(rows)*width>max_cells:raise ColorFieldBudgetError('alpha grid cell count exceeds budget')
        quant=[]
        for v in raw:
            a=number(v,'alpha sample',1)
            if not 0<=a<=1:raise ColorFieldError('alpha sample outside [0,1]')
            i=min(range(len(levels)),key=lambda j:(abs(levels[j]-a),j))
            quant.append(i);worst=max(worst,abs(levels[i]-a))
        assigned.append(quant)
    if max(abs(x+width*dx),abs(y+len(rows)*dy))>1e7:
        raise ColorFieldError('alpha grid extent exceeds coordinate bound')
    # Sweep deterministic constant-alpha runs; continue only identical
    # horizontal intervals on successive rows. No overlapping interiors.
    active={};rects=[]
    def finish(key,start,end):
        if len(rects)>=max_rectangles:raise ColorFieldBudgetError('alpha rectangle count exceeds budget')
        i,l,r=key;rects.append((i,l,start,r,end))
    for j,row in enumerate(assigned):
        runs=[];l=0
        while l<width:
            i=row[l];r=l+1
            while r<width and row[r]==i:r+=1
            if i:runs.append((i,l,r))
            l=r
        keys=set(runs)
        for key in list(active):
            if key not in keys:finish(key,active.pop(key),j)
        for key in runs:active.setdefault(key,j)
    for key,start in active.items():finish(key,start,len(rows))
    bins={}
    for i,l,t,r,b in rects:
        x0,x1=x+l*dx,x+r*dx;y0,y1=y+t*dy,y+b*dy
        bins.setdefault(i,[]).extend([['M',x0,y0],['L',x1,y0],['L',x1,y1],['L',x0,y1],['Z']])
    return {'rows':len(rows),'columns':width,'rectangles':len(rects),
            'max_alpha_quantization_error':worst,
            'paint_bins':[{'opacity':levels[i]*100,'commands':bins[i]} for i in sorted(bins)]}
