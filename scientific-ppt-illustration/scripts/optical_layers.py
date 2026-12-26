# SPDX-License-Identifier: MIT
"""Frozen static glass/liquid layer plans for finite front-view sections.

This is an editable illustration recipe, not refraction, ray tracing or a PPT
shader. Native gradient interpolation is deliberately not a pixel oracle.
Coordinates are Canvas logical pixels; alpha inputs are opacity fractions.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import atan2, degrees, exp, hypot, isfinite
import re

from path_geometry import _commands, path_bounds
from scientific_components import ellipse_path


def number(value,label,low,high):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value) or not low<=value<=high:
        raise ValueError('optical '+label+' must be finite in ['+str(low)+', '+str(high)+']')
    return float(value)


def rgb(value):
    if not isinstance(value,str) or re.fullmatch(r'[0-9A-Fa-f]{6}',value) is None:
        raise ValueError('optical color must be six hexadecimal RGB digits')
    return value.upper()


def vector(value,size,label):
    if not isinstance(value,tuple) or len(value)!=size:raise ValueError('optical '+label+' must be an immutable tuple')
    return tuple(number(v,label,-100000,100000) for v in value)


@dataclass(frozen=True)
class Section:
    """Local front section boxes (left, top, right, bottom), explicit cavity.

    cylinder: aligned open top, concentric width, elliptical cap depth/radius.
    window: closed rectangular frame/aperture, depth_ratio must be zero.
    """
    kind: str
    outer: tuple
    inner: tuple
    depth_ratio: float = .22

    def __post_init__(self):
        if self.kind not in ('cylinder','window'):raise ValueError('optical section supports cylinder or window')
        outer=vector(self.outer,4,'outer');inner=vector(self.inner,4,'inner')
        for box in (outer,inner):
            if not 12<=box[2]-box[0]<=2000 or not 20<=box[3]-box[1]<=2500:
                raise ValueError('optical section dimensions out of range')
        if not (outer[0]<inner[0]<inner[2]<outer[2] and outer[1]<=inner[1]<inner[3]<outer[3]):
            raise ValueError('optical cavity must lie within outer wall')
        gaps=(inner[0]-outer[0],outer[2]-inner[2],outer[3]-inner[3])
        if min(gaps)<.5:raise ValueError('optical side/bottom thickness must be at least .5 px')
        depth=number(self.depth_ratio,'depth_ratio',0,.35)
        if self.kind=='cylinder':
            if outer[1]!=inner[1] or abs(outer[0]+outer[2]-inner[0]-inner[2])>1e-9 or depth<.04:
                raise ValueError('optical cylinder requires concentric open top and depth_ratio .04..0.35')
            if (outer[2]-outer[0])*depth>(outer[3]-outer[1])*.65:
                raise ValueError('optical cap projection too deep for body height')
        elif depth!=0 or inner[1]-outer[1]<.5:
            raise ValueError('optical window requires zero cap depth and a closed top frame')


@dataclass(frozen=True)
class Glass:
    tint: str = 'A1CFDA'
    edge: str = '527F90'
    index_proxy: float = 1.47
    rear_alpha: float = .055
    front_alpha: float = .035
    edge_alpha: float = .46
    highlight_alpha: float = .62

    def __post_init__(self):
        rgb(self.tint);rgb(self.edge)
        number(self.index_proxy,'index_proxy',1,2.5)
        for key in ('rear_alpha','front_alpha'):number(getattr(self,key),key,0,.25)
        number(self.edge_alpha,'edge_alpha',0,.85)
        number(self.highlight_alpha,'highlight_alpha',0,.8)


@dataclass(frozen=True)
class Liquid:
    level: float = .55  # Inner-axis height fraction, not volume fraction.
    color: str = '55B7C1'
    opacity: float = .30
    optical_depth: float = .65  # Dimensionless visual proxy, no physical units.
    meniscus: float = .025  # Fraction of cavity width; bounded visual sag.

    def __post_init__(self):
        number(self.level,'level',0,1);rgb(self.color)
        number(self.opacity,'liquid opacity',0,.75)
        number(self.optical_depth,'optical_depth',0,3)
        number(self.meniscus,'meniscus',0,.05)


@dataclass(frozen=True)
class View:
    origin: tuple = (0,0)
    scale: float = 1

    def __post_init__(self):
        vector(self.origin,2,'origin');number(self.scale,'scale',.1,5)


@dataclass(frozen=True)
class Light:
    direction: tuple = (-.6,-.8)  # Projected direction toward light.

    def __post_init__(self):
        values=vector(self.direction,2,'light direction')
        if not .01<=hypot(*values)<=2:raise ValueError('optical light requires a finite nonzero direction')


@dataclass(frozen=True)
class Budget:
    max_layers: int = 64
    max_commands: int = 2000
    max_inserts: int = 32

    def __post_init__(self):
        for key,limit in (('max_layers',256),('max_commands',20000),('max_inserts',128)):
            value=getattr(self,key)
            if isinstance(value,bool) or not isinstance(value,int) or not 1<=value<=limit:
                raise ValueError('optical '+key+' outside finite integer budget')


@dataclass(frozen=True)
class Insert:
    name: str
    commands: tuple
    fill: str | None
    stroke: str | None = None
    width: float = 1
    slot: str = 'interior'
    above_mouth: bool = False

    def __post_init__(self):
        if not isinstance(self.name,str) or re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}',self.name) is None:
            raise ValueError('optical insert name must be a bounded identifier')
        if self.slot not in ('behind_liquid','interior','in_front'):raise ValueError('optical invalid insertion slot')
        if not isinstance(self.above_mouth,bool):raise ValueError('optical above_mouth must be boolean')
        if self.fill is not None:rgb(self.fill)
        if self.stroke is not None:rgb(self.stroke)
        if self.fill is None and self.stroke is None:raise ValueError('optical insert must paint')
        number(self.width,'insert line width',0,10)
        if not isinstance(self.commands,tuple) or any(not isinstance(row,tuple) for row in self.commands):
            raise ValueError('optical commands must be deeply immutable tuples')
        rows=_commands(self.commands,2000)
        if self.fill is not None:
            if (sum(row[0]=='M' for row in rows)!=1 or sum(row[0]=='Z' for row in rows)!=1 or
                rows[0][0]!='M' or rows[-1][0]!='Z' or
                any(row[0] not in ('M','L','Z') for row in rows)):
                raise ValueError('optical opaque fill inserts require one closed convex polygon')
            points=[row[1:] for row in rows if row[0]!='Z']
            if len(points)<3 or len(set(points))!=len(points):raise ValueError('optical invalid insert polygon')
            turns=[(b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])
                   for a,b,c in zip(points,points[1:]+points[:1],points[2:]+points[:2])]
            if not (all(t>0 for t in turns) or all(t<0 for t in turns)):
                raise ValueError('optical opaque fill insert must be strictly convex')
            sign=1 if turns[0]>0 else -1
            for a,b in zip(points,points[1:]+points[:1]):
                if any(sign*((b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]))<=0
                       for p in points if p not in (a,b)):
                    raise ValueError('optical opaque fill insert must be simple and convex')


@dataclass(frozen=True)
class Paint:
    stops: tuple  # (position [0,1], hex RGB, alpha [0,1]); one stop is solid.
    angle: float = 0

    def native(self):
        if len(self.stops)==1:return (self.stops[0][1],self.stops[0][2]*100)
        return {'stops':[(p*100,c,a*100) for p,c,a in self.stops],'angle':self.angle}


@dataclass(frozen=True)
class Layer:
    role: str
    commands: tuple
    paint: Paint | None
    stroke: tuple | None = None
    width: float = 0


@dataclass(frozen=True)
class Plan:
    layers: tuple
    anchors: tuple
    section: Section
    glass: Glass
    liquid: Liquid
    view: View
    light: Light
    cost: tuple
    evidence: tuple
    source_sha256: str
    plan_sha256: str


def polygon(points):
    return (('M',*points[0]),*(('L',*p) for p in points[1:]),('Z',))


def rectangle(box,reverse=False):
    l,t,r,b=box
    points=((l,t),(r,t),(r,b),(l,b))
    return polygon(tuple(reversed(points)) if reverse else points)


def cap(cx,y,rx,ry,front=True):
    """Shared half-ellipse, left→right, without independent endpoint fitting."""
    k=.5522847498307936;sign=1 if front else -1
    return (('M',cx-rx,y),('C',cx-rx,y+sign*k*ry,cx-k*rx,y+sign*ry,cx,y+sign*ry),
            ('C',cx+k*rx,y+sign*ry,cx+rx,y+sign*k*ry,cx+rx,y))


def body(box,ratio):
    l,t,r,b=box
    if not ratio:return rectangle(box)
    cx=(l+r)/2;rx=(r-l)/2;ry=rx*ratio
    # Rear cap bounds the top silhouette; front half bounds the bottom.
    rear=cap(cx,t,rx,ry,False)
    front=cap(cx,b,rx,ry,True)
    return (*rear,('L',r,b),*reverse_open(front)[1:],('Z',))


def reverse_open(commands):
    starts=[];point=None
    for row in commands:
        if row[0]=='M':point=row[1:];continue
        starts.append((point,row));point=row[-2:]
    result=[('M',*point)]
    for before,row in reversed(starts):
        if row[0]=='C':result.append(('C',*row[3:5],*row[1:3],*before))
        else:result.append(('L',*before))
    return tuple(result)


def mix(first,second,fraction):
    return ''.join(f'{round(int(first[i:i+2],16)*(1-fraction)+int(second[i:i+2],16)*fraction):02X}' for i in (0,2,4))


def liquid_palette(base,level,edge):
    """Encoded display colours of a declared liquid, independent of its opacity."""
    return {'base':base,'depth':mix(base,'173B4A',.22*level),
            'light':mix(base,'FFFFFF',.50),'meniscus':mix(base,edge,.35)}


def opacity_stack(alphas):
    """Reference source-over opacity only; not a native rendered-color oracle."""
    transmission=1
    for value in alphas:transmission*=1-number(value,'alpha',0,1)
    return 1-transmission


def _digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def prepare_optical(section,*,glass=Glass(),liquid=Liquid(),view=View(),light=Light(),inserts=(),budget=Budget(),flat_window=None):
    """Pure bounded plan preparation; no Canvas, filesystem or optional backend."""
    for value,kind in ((section,Section),(glass,Glass),(liquid,Liquid),(view,View),(light,Light),(budget,Budget)):
        if not isinstance(value,kind):raise ValueError('optical requires frozen '+kind.__name__)
    if not isinstance(inserts,tuple) or len(inserts)>budget.max_inserts or any(not isinstance(i,Insert) for i in inserts):
        raise ValueError('optical insert budget/type exceeded')
    if len({i.name for i in inserts})!=len(inserts):raise ValueError('optical duplicate insert name')
    ol,ot,orr,ob=section.outer;il,it,ir,ib=section.inner
    cx=(ol+orr)/2;w=orr-ol;h=ob-ot;rw=(ir-il)/2
    ratio=section.depth_ratio;ry=rw*ratio
    level_y=ib-liquid.level*(ib-it)
    if flat_window is not None:
        from optical_flat_window import FlatWindow,contours
        if not isinstance(flat_window,FlatWindow) or section.kind!='window':raise ValueError('Expected a reviewed flat window')
        if (glass!=Glass() or light!=Light() or liquid.optical_depth!=Liquid().optical_depth or liquid.meniscus!=Liquid().meniscus or
                liquid.level>0 and liquid.opacity==0 and flat_window.front_liquid_opacity==0):
            raise ValueError('Cannot combine flat display with optical lighting/depth or a wholly invisible liquid')
        flat_ap,flat_wet,flat_clip=contours(flat_window,section,liquid,level_y)
    # Projected constant-radius liquid volume remains inside the explicit
    # inner silhouette at every level; side cap points are shared exactly.
    liquid_box=(il,level_y,ir,ib)
    light_x,light_y=light.direction;length=hypot(light_x,light_y);light_x/=length;light_y/=length
    angle=degrees(atan2(-light_y,-light_x))%360
    f0=((glass.index_proxy-1)/(glass.index_proxy+1))**2
    edge_factor=f0+(1-f0)*(.68**5)  # Fixed grazing proxy, not a normal field.
    edge_alpha=min(.85,glass.edge_alpha*(.65+2*edge_factor))
    highlight_alpha=glass.highlight_alpha*(.55+.45*abs(light_x))
    source={'section':asdict(section),'glass':asdict(glass),'liquid':asdict(liquid),'view':asdict(view),
            'light':asdict(light),'inserts':[asdict(i) for i in inserts]}
    if flat_window is not None:source['flat_window']=asdict(flat_window)
    layers=[]
    def solid(color,alpha):return Paint(((0,rgb(color),alpha),))
    def grad(stops,angle=0):return Paint(tuple(stops),angle)
    def add(role,commands,paint=None,stroke=None,width=0):
        if flat_window is not None:
            if role=='rear_wall':commands=flat_ap;paint=solid(flat_window.backing,1)
            elif role=='liquid_bulk':commands=flat_wet or commands;paint=solid(liquid.color,liquid.opacity)
            elif role=='liquid_front' and flat_window.front_liquid_opacity:
                commands=flat_wet or commands;paint=solid(liquid.color,flat_window.front_liquid_opacity)
            elif role=='front_wall' and flat_window.pane_rgb:commands=flat_ap;paint=solid(flat_window.pane_rgb,flat_window.pane_opacity)
            elif role=='window_frame' and flat_window.frame:paint=solid(flat_window.frame,1)
            elif role.startswith('insert_'):
                if flat_clip is not None and not role.startswith('insert_in_front_'):
                    if not paint or stroke:raise ValueError('Measured aperture inserts must be reviewed opaque filled contours, not an untrimmed stroke')
                    commands=flat_clip(commands)
            else:return
        if len(layers)>=budget.max_layers:raise ValueError('optical layer budget exceeded')
        transformed=[]
        for row in commands:
            values=[]
            for i in range(1,len(row),2):values.extend((view.origin[0]+row[i]*view.scale,view.origin[1]+row[i+1]*view.scale))
            transformed.append((row[0],*values))
        commands=tuple(transformed)
        if any(abs(value)>100000 or not isfinite(value) for row in commands for value in row[1:]):
            raise ValueError('optical transformed controls exceed finite coordinate range')
        if sum(len(layer.commands) for layer in layers)+len(commands)>budget.max_commands:
            raise ValueError('optical command budget exceeded')
        box=path_bounds(commands)
        if box is None or max(abs(v) for v in box)>100000 or max(box[2]-box[0],box[3]-box[1])<.1:
            raise ValueError('optical layer collapses or exceeds coordinate range')
        # Canvas uses at least a .1px path viewport. Refuse tiny filled bounds
        # instead of silently enlarging an intended area through that minimum.
        if paint is not None and min(box[2]-box[0],box[3]-box[1])<.1:
            raise ValueError('optical filled layer smaller than native viewport')
        layers.append(Layer(role,commands,paint,stroke,width*view.scale))
    def slot(name):
        for item in inserts:
            if item.slot!=name:continue
            box=path_bounds(item.commands)
            if box is None:raise ValueError('optical insert requires drawable commands')
            padding=item.width/2 if item.stroke else 0
            if name!='in_front' and (box[0]-padding<il or box[2]+padding>ir or box[3]+padding>ib or
                box[1]-padding<(it-h if item.above_mouth else it)):
                raise ValueError('optical insert outside explicit cavity/above-mouth allowance')
            add('insert_'+name+'_'+item.name,item.commands,
                solid(item.fill,1) if item.fill else None,(rgb(item.stroke),100) if item.stroke else None,item.width)
    base_y=ob+w/2*ratio
    shadow_box=(ol+w*.06,base_y-h*.015,orr-w*.02,base_y+h*.045)
    add('contact_shadow',tuple(ellipse_path((shadow_box[0]+shadow_box[2])/2,(shadow_box[1]+shadow_box[3])/2,
        (shadow_box[2]-shadow_box[0])/2,(shadow_box[3]-shadow_box[1])/2)),
        grad(((0,glass.edge,0),(0.5,glass.edge,.12),(1,glass.edge,0)),90))
    outer=body(section.outer,ratio);inner=body(section.inner,ratio)
    add('rear_wall',outer,grad(((0,glass.tint,glass.rear_alpha*1.5),(.5,glass.tint,glass.rear_alpha),
                             (1,glass.tint,glass.rear_alpha*1.3)),angle))
    if ratio:
        add('rear_rim',cap(cx,ot,w/2,w/2*ratio,False),None,(glass.edge,edge_alpha*100),1.1)
    slot('behind_liquid')
    top_alpha=liquid.opacity
    bottom_alpha=1-(1-top_alpha)*exp(-liquid.optical_depth*liquid.level)
    palette=liquid_palette(liquid.color,liquid.level,glass.edge)
    depth_color=palette['depth']
    if liquid.level>0:
        volume=body(liquid_box,ratio)
        add('liquid_bulk',volume,grad(((0,liquid.color,top_alpha),(.55,liquid.color,(top_alpha+bottom_alpha)/2),
                                     (1,depth_color,bottom_alpha)),90))
        if ratio:
            add('liquid_surface',tuple(ellipse_path(cx,level_y,rw,ry)),
                grad(((0,palette['light'],.40),(.55,liquid.color,.24),(1,depth_color,.42)),90))
    slot('interior')
    if liquid.level>0:
        add('liquid_front',body(liquid_box,ratio),grad(((0,liquid.color,top_alpha*.18),
            (1,depth_color,min(.25,bottom_alpha*.28))),90))
    add('front_wall',inner,grad(((0,glass.tint,glass.front_alpha*2),(.24,glass.tint,glass.front_alpha*.35),
        (.80,glass.tint,glass.front_alpha*.3),(1,glass.tint,glass.front_alpha*1.5)),0))
    if ratio:
        # Three explicit thickness bands; the top remains an open ring.
        add('left_thickness',rectangle((ol,ot,il,ib)),solid(glass.edge,edge_alpha*.38))
        add('right_thickness',rectangle((ir,ot,orr,ib)),solid(glass.edge,edge_alpha*.30))
        lower=cap(cx,ob,w/2,w/2*ratio,True)
        upper=cap(cx,ib,rw,ry,True)
        add('bottom_thickness',(*lower,('L',ir,ib),*reverse_open(upper)[1:],('Z',)),
            grad(((0,glass.tint,.20),(1,glass.edge,edge_alpha*.75)),90))
        rim=tuple(ellipse_path(cx,ot,w/2,w/2*ratio))+tuple(ellipse_path(cx,it,rw,ry,clockwise=False))
        add('mouth_ring',rim,solid(glass.tint,.20))
        add('front_rim',cap(cx,ot,w/2,w/2*ratio,True),None,(glass.edge,edge_alpha*100),1.2)
    else:
        add('window_frame',(*rectangle(section.outer),*rectangle(section.inner,True)),
            grad(((0,glass.edge,edge_alpha*.85),(.4,glass.tint,.24),(1,glass.edge,edge_alpha*.65)),angle))
    # Consistent lit edge for every geometry; narrow bands do not cover cavity.
    lit_left=light_x<=0
    lit_edge=il if lit_left else ir
    band=min(w*.025,(ir-il)*.04)
    x0=lit_edge+band*.6 if lit_left else lit_edge-band*1.6
    y0=it+(ib-it)*.10;y1=ib-(ib-it)*.10
    add('light_highlight',rectangle((x0,y0,x0+band,y1)),
        grad(((0,'FFFFFF',0),(.20,'FFFFFF',highlight_alpha),(.80,'FFFFFF',highlight_alpha*.55),(1,'FFFFFF',0)),90))
    edge_x=ir-band*.3 if lit_left else il+band*.3
    add('edge_reflection',(('M',edge_x,it+(ib-it)*.08),('L',edge_x,ib-(ib-it)*.06)),
        None,('FFFFFF',highlight_alpha*.45*100),max(.5,w*.006))
    if liquid.level>0:
        sag=min(liquid.meniscus*(ir-il),liquid.level*(ib-it)*.12)
        if ratio:
            meniscus=cap(cx,level_y,rw,ry,True)
        else:
            meniscus=(('M',il,level_y),('C',il+rw*.45,level_y+sag,ir-rw*.45,level_y+sag,ir,level_y))
        add('meniscus',meniscus,None,(palette['meniscus'],68),1.05)
        if ratio:add('surface_glint',cap(cx,level_y,rw*.78,ry*.75,False),None,('FFFFFF',45),.8)
    slot('in_front')
    inner_center=(il+ir)/2
    anchors=(('mouth',(inner_center,it)),('bottom',(inner_center,ib)),('left_port',(il,(it+ib)/2)),
        ('right_port',(ir,(it+ib)/2)),('liquid_left',(il,level_y)),('liquid_right',(ir,level_y)),
        ('surface',(inner_center,level_y)),('interior_center',(inner_center,(it+ib)/2)))
    anchors=tuple((key,(view.origin[0]+p[0]*view.scale,view.origin[1]+p[1]*view.scale)) for key,p in anchors)
    cost=(('layers',len(layers)),('shapes_including_group',len(layers)+1),
          ('commands',sum(len(l.commands) for l in layers)),
          ('gradient_stops',sum(len(l.paint.stops) for l in layers if l.paint and len(l.paint.stops)>1)))
    evidence=(('approximation','static visual glass/liquid layering; no refraction/ray tracing/shader'),
        ('projection','front orthographic cylinder with elliptical caps' if ratio else 'front orthographic flat window'),
        ('fresnel_proxy_f0',f0),('grazing_proxy',edge_factor),('liquid_top_alpha',top_alpha),
        ('liquid_bottom_alpha',bottom_alpha),('liquid_axis_y',level_y),('liquid_axis_height',liquid.level*(ib-it)),
        ('light_unit',(light_x,light_y)),('native_gradient_interpolation','uncalibrated; encoded stops are not rendered-pixel evidence'),
        ('ordering','rear wall → behind_liquid → bulk/surface → interior → liquid_front → front wall → thickness/reflections → in_front'),
        ('ellipse_policy','shared cubic half-ellipses; fixed Bezier circle approximation, not analytic ellipses or a screen-space error certificate'),
        ('source_topology','explicit rectangle/cylinder section only; no arbitrary transparent mesh or exact multibody transparency'))
    if flat_window is not None:
        evidence=(('appearance','source_flat_window'),('projection','front orthographic flat window'),
                  ('approximation','source-declared solid display pigments and uniform alpha; no optical inverse'),
                  ('external_frame',flat_window.frame is None),('flat_front_liquid_alpha',flat_window.front_liquid_opacity),
                  ('flat_pane_alpha',flat_window.pane_opacity),('liquid_top_alpha',liquid.opacity),
                  ('liquid_axis_y',level_y),('liquid_axis_height',liquid.level*(ib-it)),
                  ('ordering','backing → behind_liquid → bulk → interior → optional flat front liquid/pane → optional frame → in_front'))
    digest=_digest(source)
    model={'section':asdict(section),'glass':asdict(glass),'liquid':asdict(liquid),'view':asdict(view),'light':asdict(light)}
    plan_data={'layers':[asdict(l) for l in layers],'anchors':anchors,'cost':cost,'evidence':evidence,'source':digest,'model':model}
    return Plan(tuple(layers),anchors,section,glass,liquid,view,light,cost,evidence,digest,_digest(plan_data))


def verify_plan(plan):
    if not isinstance(plan,Plan):raise ValueError('optical emission requires a prepared Plan')
    data={'layers':[asdict(l) for l in plan.layers],'anchors':plan.anchors,'cost':plan.cost,
          'evidence':plan.evidence,'source':plan.source_sha256,'model':{
              'section':asdict(plan.section),'glass':asdict(plan.glass),'liquid':asdict(plan.liquid),
              'view':asdict(plan.view),'light':asdict(plan.light)}}
    if _digest(data)!=plan.plan_sha256:raise ValueError('optical plan integrity mismatch')


def vessel_metadata(plan):
    """The same authoring evidence for expanded Scene paths and direct emission."""
    anchors=dict(plan.anchors)
    result={'optical_source_sha256':plan.source_sha256,'optical_plan_sha256':plan.plan_sha256,
            'anchors':anchors,'cost':dict(plan.cost),'evidence':dict(plan.evidence)}
    top,base,surface=(anchors[k][1] for k in ('mouth','bottom','surface'))
    if round((base-surface)/(base-top),12)!=plan.liquid.level:
        # A 12-digit legacy back-calculation can cross an encoded RGB rounding
        # threshold. Keep the actual authoring input, not an inferred color.
        result['source_liquid_level']=plan.liquid.level
    return result


def layer_metadata(plan,role):
    return {'optical_role':role,'optical_source_sha256':plan.source_sha256,
            'optical_plan_sha256':plan.plan_sha256,'display_model':('flat display pigment and uniform alpha' if dict(plan.evidence).get('appearance')=='source_flat_window' else 'static visual approximation; native gradients uncalibrated')}


@dataclass(frozen=True)
class Emitted:
    shape: object
    anchors: tuple
    roles: tuple


def emit_optical(canvas,name,plan):
    """Emit only after preparation; on failure remove only task-created shapes."""
    verify_plan(plan)
    if not isinstance(name,str) or not name.strip() or len(name)>128:raise ValueError('optical name invalid')
    tree=canvas.slide.shapes._spTree;before=tuple(tree);created=[]
    try:
        from edit_native import set_semantic_metadata
        for layer in plan.layers:
            part=canvas.path(name+' / '+layer.role,list(layer.commands),
                layer.paint.native() if layer.paint else None,layer.stroke,layer.width)
            set_semantic_metadata(part,{'role':layer.role,'metadata':layer_metadata(plan,layer.role)})
            created.append(part)
        shape=canvas.group(name,created)
        set_semantic_metadata(shape,{'id':name,'metadata':vessel_metadata(plan)})
        return Emitted(shape,plan.anchors,tuple((layer.role,part) for layer,part in zip(plan.layers,created)))
    except Exception:
        for element in tuple(tree):
            if element not in before:tree.remove(element)
        raise
