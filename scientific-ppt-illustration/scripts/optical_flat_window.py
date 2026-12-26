# SPDX-License-Identifier: MIT
"""Fixed-view authored plain glass/liquid layers. No reverse material physics or invented highlights."""
from dataclasses import dataclass
import math
import re


@dataclass(frozen=True)
class FlatWindow:
    backing:str
    frame:str|None
    pane_rgb:str|None=None
    pane_opacity:float=0
    front_liquid_opacity:float=0
    aperture:tuple=()
    waterline:tuple=()

    def __post_init__(self):
        from optical_layers import rgb,number
        rgb(self.backing)
        if self.frame is not None:rgb(self.frame)
        if self.pane_rgb is not None:rgb(self.pane_rgb)
        number(self.pane_opacity,'flat pane opacity',0,.75);number(self.front_liquid_opacity,'flat front opacity',0,.75)
        if (self.pane_rgb is None)!=(self.pane_opacity==0) or self.aperture and self.frame is not None:
            raise ValueError('Inconsistent declared flat pane or external frame')
        for k,cmd in [('aperture',self.aperture),('waterline',self.waterline)]:
            if type(cmd) is not tuple or len(cmd)>96:raise ValueError('Flat window contours must be immutable and bounded')
            if not cmd:continue
            arity={'M':2,'L':2,'Q':4,'C':6,'Z':0}
            if any(type(row) is not tuple or not row or type(row[0]) is not str or arity.get(row[0])!=len(row)-1 or
                   any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>100000 for v in row[1:]) for row in cmd):
                raise ValueError('Invalid immutable flat contour')
            ops=[r[0] for r in cmd]
            if len(ops)<2 or ops.count('M')!=1 or ops[0]!='M' or (k=='aperture' and (ops.count('Z')!=1 or ops[-1]!='Z')) or (k=='waterline' and 'Z' in ops):
                raise ValueError('Invalid flat aperture or waterline topology')


def declaration(raw,liquid,section,ctx):
    from optical_layers import rgb,number
    if (not isinstance(raw,dict) or set(raw)-FlatWindow.__dataclass_fields__.keys() or set(('backing','frame'))-raw.keys()
            or section.kind!='window' or type(liquid) is not dict or set(liquid)!={'level','color','opacity'}):
        raise ValueError('Flat display window needs explicit backing, frame (null if separate), liquid level, display ink and opacity; no cylinder or depth recipe')
    d=dict(raw)
    for k in ('backing','frame','pane_rgb'):
        if k in d and not(k!='backing' and d[k] is None):d[k]=rgb(d[k])
    for k in ('pane_opacity','front_liquid_opacity'):
        if k in d:
            if type(d[k]) is bool:raise ValueError('Boolean is not a display opacity')
            d[k]=number(ctx.numeric(d[k]),k,0,.75)
    if (d.get('pane_rgb') is None)!=(d.get('pane_opacity',0)==0):raise ValueError('Specify the flat pane RGB and positive opacity together')
    if ctx.numeric(liquid['level'])>0 and ctx.numeric(liquid['opacity'])==0 and d.get('front_liquid_opacity',0)==0:
        raise ValueError('No visible liquid at positive level')
    for k in ('aperture','waterline'):
        if k not in d:continue
        cmd=d[k];arity={'M':2,'L':2,'Q':4,'C':6,'Z':0}
        if type(cmd) is not list or not 2<=len(cmd)<=96:raise ValueError('Aperture/waterline requires one bounded visible contour')
        vals=[]
        for row in cmd:
            if (type(row) is not list or not row or type(row[0]) is not str or arity.get(row[0])!=len(row)-1
                    or any(type(v) is bool for v in row[1:])):raise ValueError('Invalid reviewed aperture/waterline command')
            v=tuple(ctx.numeric(x) for x in row[1:])
            if any(not math.isfinite(x) or abs(x)>100000 for x in v):raise ValueError('Unbounded reviewed aperture')
            vals.append((row[0],*v))
        d[k]=tuple(vals)
    if d.get('aperture') and d['frame'] is not None:
        raise ValueError('For a measured aperture keep its actual exterior bezel as a separate native part (frame:null)')
    return FlatWindow(**d)


def contours(flat,section,liquid,level_y):
    """Validate a visible aperture; trim bulk to it. No arbitrary vessel/volume assumption."""
    from optical_layers import rectangle
    from path_geometry import path_bounds
    il,it,ir,ib=section.inner;ap=flat.aperture or rectangle(section.inner)
    if any(abs(x-y)>1.0 for x,y in zip(path_bounds(ap),section.inner)):
        raise ValueError('Reviewed aperture extents disagree with inner bounds')
    if not(flat.aperture or flat.waterline):return ap,None,None
    from path_regions import fill_path,region_boolean,prepare_native
    area=fill_path(ap,tolerance=.075)
    if len(area.polygons)!=1 or area.polygons[0][1]:raise ValueError('Use one simple visible aperture')
    def clip(commands):
        clipped=region_boolean('intersection',area,fill_path(commands,tolerance=.075))
        if clipped.is_empty:raise ValueError('No visible fill in the reviewed aperture')
        return prepare_native(clipped,max_path_commands=1800).commands
    surface=flat.waterline or (('M',il,level_y),('L',ir,level_y))
    coords=[(row[j],row[j+1]) for row in surface for j in range(1,len(row),2)]
    if (abs(coords[0][0]-il)>1e-5 or abs(coords[-1][0]-ir)>1e-5 or
            any(b[0]<a[0] for a,b in zip(coords,coords[1:])) or
            any(y<it or y>ib or abs(y-level_y)>max(3,.12*(ib-it)) for _,y in coords)):
        raise ValueError('Waterline must run across the reviewed aperture near the declared axis height')
    if flat.waterline and liquid.level in (0,1):raise ValueError('Do not attach a curved waterline to an empty or completely full patch')
    wet=None if not liquid.level else ap if liquid.level==1 else clip((*surface,('L',ir,ib),('L',il,ib),('Z',)))
    return ap,wet,clip


def _solid(row):
    fill=row['fill'];color=fill.get('rgb');t=fill.get('transforms')
    if (fill.get('type')!='solidFill' or not fill.get('locally_editable_rgb') or not re.fullmatch('[0-9a-fA-F]{6}',color or '') or
            type(t) is not list or len(t)>1 or t and (t[0].get('type')!='alpha' or set(t[0].get('attributes',{}))!={'val'}
            or not re.fullmatch(r'[0-9]{1,6}',t[0]['attributes']['val']) or int(t[0]['attributes']['val'])>100000)):
        raise ValueError('Flat optical component is not one native RGB and literal alpha')
    return color.upper(),int(t[0]['attributes']['val'])/100000 if t else 1.


def change(layers,meta,ev,edit,page):
    """Preserve actual saved alpha/depth; an observed unobstructed composite is NOT raw ink."""
    if ev.get('projection')!='front orthographic flat window' or (meta.get('cost') or {}).get('layers')!=len(layers):
        raise ValueError('Incomplete flat optical window')
    front=ev.get('flat_front_liquid_alpha');pane=ev.get('flat_pane_alpha');bulk=ev.get('liquid_top_alpha')
    if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=.75 for v in (pane,front,bulk)) or type(ev.get('external_frame')) is not bool:
        raise ValueError('Missing flat optical source evidence')
    roles=['liquid_bulk']+(['liquid_front'] if front else [])
    fixed={k for k in layers if not k.startswith('insert_')}
    if fixed!=({'rear_wall',*roles}|({'front_wall'} if pane else set())|(set() if ev['external_frame'] else {'window_frame'})):
        raise ValueError('Unregistered, empty or incomplete flat window; no liquid changed')
    ranks={'rear_wall':0,'liquid_bulk':2,'liquid_front':4,'front_wall':5,'window_frame':6}
    order=[next((v for p,v in [('insert_behind_liquid_',1),('insert_interior_',3),('insert_in_front_',7)] if k.startswith(p)),ranks.get(k,-1)) for k in layers]
    if min(order)<0 or order!=sorted(order):raise ValueError('Saved optical role order changed')
    paints=[_solid(layers[k]) for k in roles]
    if len(set(c for c,a in paints))!=1 or any(a==1 for c,a in paints):
        raise ValueError('Conflicting liquid RGB or missing alpha; preserve local changes')
    new=edit['rgb']
    if 'visible_from_rgb' in edit:
        rgb=lambda h:list(bytes.fromhex(h))
        base,ba=_solid(layers['rear_wall']);pc,pa=_solid(layers['front_wall']) if pane else ('000000',0.)
        if ba!=1 or (pane and pa==1):raise ValueError('Cannot establish a visible colour on this backing/pane')
        a=(1-math.prod(1-opacity for _,opacity in paints))*(1-pa)
        if a<.005:raise ValueError('Insufficient effective liquid opacity to bind a visible colour')
        b=[(1-pa-a)*x+pa*y for x,y in zip(rgb(base),rgb(pc))]
        old=[round(a*x+y) for x,y in zip(rgb(paints[0][0]),b)]
        if max(abs(v-u) for v,u in zip(old,rgb(edit['visible_from_rgb'])))>2:
            raise ValueError('Declared old visible colour does not match the saved unobstructed stack')
        values=[round((v-u)/a) for v,u in zip(rgb(new),b)]
        if min(values)<0 or max(values)>255:raise ValueError('Requested visible colour is outside the gamut at the preserved alpha; no deck changed')
        new=bytes(values).hex().upper()
    return [{'slide':page,'shape_id':layers[k]['shape_id'],'fill_rgb':new} for k in roles],roles
