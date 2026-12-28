# SPDX-License-Identifier: MIT
"""Bounded SVG paint servers and coordinate-aware native gradient mapping.

No rasterization or shape subdivision. Linear fields are transformed as
covectors, not endpoint angles. Strict mode refuses all gradient output:
actual PowerPoint interpolation differs from SVG sRGB interpolation. Explicit
native-approximation mode encodes the intended field and stops without a
certified rendered error bound. Output uses the existing Scene fill IR.
"""
from math import atan2,degrees,floor,hypot,isfinite,sqrt
import re

from svg_transforms import IDENTITY,multiply,parse_transform

XLINK_HREF='{http://www.w3.org/1999/xlink}href'
GRADIENT_TAGS=frozenset(('linearGradient','radialGradient'))
COMMON=frozenset(('id','href',XLINK_HREF,'gradientUnits','gradientTransform','spreadMethod',
                  'color','stop-color','stop-opacity','color-interpolation','style'))
COORDS={'linearGradient':('x1','y1','x2','y2'),
        'radialGradient':('cx','cy','r','fx','fy','fr')}
STOP_ATTRS=frozenset(('id','offset','stop-color','stop-opacity','color','style'))
GRADIENT_MODES=frozenset(('strict','native-approximation'))
COLORS={'black':'000000','silver':'C0C0C0','gray':'808080','white':'FFFFFF',
    'maroon':'800000','red':'FF0000','purple':'800080','fuchsia':'FF00FF',
    'green':'008000','lime':'00FF00','olive':'808000','yellow':'FFFF00',
    'navy':'000080','blue':'0000FF','teal':'008080','aqua':'00FFFF','orange':'FFA500'}
_NUMBER=re.compile(r'[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?')
_URL=re.compile(r'url\(\s*#([^\s()\x00-\x1f]+)\s*\)')


def validate_gradient_mode(mode):
    if not isinstance(mode,str) or mode not in GRADIENT_MODES:
        raise ValueError('SVG gradient_mode must be strict or native-approximation')
    return mode


def number(text,label='paint number'):
    if not isinstance(text,str) or not _NUMBER.fullmatch(text.strip()):
        raise ValueError('SVG '+label+' requires finite numeric syntax')
    value=float(text)
    if not isfinite(value) or abs(value)>1e9:raise ValueError('SVG '+label+' exceeds finite range')
    if value==0 and any(c in '123456789' for c in re.split('[eE]',text)[0]):
        raise ValueError('SVG '+label+' underflows numeric range')
    return value


def opacity(text,label='opacity'):
    raw=text.strip()
    value=number(raw[:-1],label)/100 if raw.endswith('%') else number(raw,label)
    if not 0<=value<=1:raise ValueError('SVG '+label+' must be in [0,1]')
    return value


def parse_color(text,current='black'):
    """Return (six-digit RGB, alpha 0..1); no CSS fallback or clamping.

    rgb() uses three comma-separated numbers or three percentages; rgba()
    adds a numeric/percentage alpha. CSS4 spaces/slashes and mixed RGB units
    are intentionally outside this grammar. Channels round to nearest 8-bit.
    """
    if not isinstance(text,str):raise ValueError('SVG color must be text')
    value=text.strip().lower()
    if value=='currentcolor':return parse_color(current)
    if value=='transparent':return '000000',0.0
    if value in COLORS:return COLORS[value],1.0
    if re.fullmatch(r'#[0-9a-f]{3}',value):
        return ''.join(c*2 for c in value[1:]).upper(),1.0
    if re.fullmatch(r'#[0-9a-f]{6}',value):return value[1:].upper(),1.0
    match=re.fullmatch(r'(rgb|rgba)\(([^()]*)\)',value)
    if match is None:raise ValueError('SVG unsupported color token or function: '+text)
    parts=[part.strip() for part in match[2].split(',')]
    if len(parts)!=(4 if match[1]=='rgba' else 3):raise ValueError('SVG rgb/rgba requires comma-separated channels')
    percent=[p.endswith('%') for p in parts[:3]]
    if any(percent) and not all(percent):raise ValueError('SVG RGB channels cannot mix percentages and numbers')
    channels=[]
    for part in parts[:3]:
        component=number(part[:-1] if all(percent) else part,'RGB channel')
        limit=100 if all(percent) else 255
        if not 0<=component<=limit:raise ValueError('SVG RGB channel is outside range')
        channels.append(floor((component*255/100 if all(percent) else component)+.5))
    return ''.join(f'{component:02X}' for component in channels),opacity(parts[3],'RGBA alpha') if len(parts)==4 else 1.0


def paint_reference(text):
    """Return a local paint ID, None for a color, or reject malformed URL paint."""
    match=_URL.fullmatch(text.strip())
    if match:return match[1]
    if 'url' in text.lower() or '#' in text and not text.strip().startswith('#'):
        raise ValueError('SVG paint supports only a single local url(#id) without fallback')
    return None


def solid_paint(text,current='black',alpha=1):
    if text.strip().lower()=='none':return None
    rgb,embedded=parse_color(text,current)
    combined=embedded*alpha
    return rgb if combined==1 else [rgb,combined*100]


def _declarations(node,inherited):
    result=dict(inherited)
    supplied={key:value for key,value in node.attrib.items()
              if key in ('color','stop-color','stop-opacity','color-interpolation')}
    inline=node.get('style','')
    if len(inline)>16000:raise ValueError('SVG gradient style exceeds budget')
    for declaration in inline.split(';'):
        if not declaration.strip():continue
        if declaration.count(':')!=1:raise ValueError('SVG invalid gradient style declaration')
        key,value=(part.strip() for part in declaration.split(':'))
        if key not in ('color','stop-color','stop-opacity','color-interpolation') or not value:
            raise ValueError('SVG unsupported gradient style property: '+key)
        supplied[key]=value
    for key,value in supplied.items():
        if value.strip()!='inherit':result[key]=value.strip()
    if result['color'].lower()=='currentcolor':result['color']=inherited['color']
    parse_color(result['color']);parse_color(result['stop-color'],result['color'])
    opacity(result['stop-opacity'],'stop-opacity')
    if result['color-interpolation']!='sRGB':raise ValueError('SVG only sRGB color interpolation is supported')
    return result,supplied


def _length(raw):
    text=raw.strip();unit='%' if text.endswith('%') else 'px' if text.endswith('px') else ''
    return number(text[:-len(unit)] if unit else text,'gradient coordinate'),unit


class GradientRegistry:
    """Independent paint IR: definitions indexed first, then href inheritance.

    XML/ID/source-element budgets belong to svg_import. This registry bounds
    inheritance to 16 edges and definitions to 2000, stops to 30 per server.
    """
    def __init__(self):self.raw={};self.resolved={}

    def add(self,node,tag,inherited_color='black'):
        identity=node.get('id')
        if not identity:raise ValueError('SVG gradient definition requires id')
        if identity in self.raw:raise ValueError('SVG duplicate gradient id: '+identity)
        if len(self.raw)>=2000:raise ValueError('SVG gradient definition budget exceeded')
        style,_=_declarations(node,{'color':inherited_color,'stop-color':'black',
                                  'stop-opacity':'1','color-interpolation':'sRGB'})
        refs=[node.get(name) for name in ('href',XLINK_HREF) if node.get(name) is not None]
        if len(refs)>1:raise ValueError('SVG gradient requires at most one href')
        parent=None
        if refs:
            if not refs[0].startswith('#') or len(refs[0])==1:
                raise ValueError('SVG gradient href must be local')
            parent=refs[0][1:]
        attrs={key:value for key,value in node.attrib.items()
               if key in (*COORDS[tag],'gradientUnits','gradientTransform','spreadMethod')}
        for key in COORDS[tag]:
            if key in attrs:_length(attrs[key])
        if 'gradientTransform' in attrs:parse_transform(attrs['gradientTransform'])
        if attrs.get('gradientUnits','objectBoundingBox') not in ('objectBoundingBox','userSpaceOnUse'):
            raise ValueError('SVG unsupported gradientUnits')
        if attrs.get('spreadMethod','pad')!='pad':raise ValueError('SVG only pad gradient spread is supported')
        # A cross-kind template may donate literal stops only. With both
        # color and opacity locally specified, neither depends on styles of
        # the referencer, donor or their ancestors in SVG's shadow tree.
        literal_table=set(node.attrib)=={'id'}
        stops=[]
        for child in node:
            if not isinstance(child.tag,str):
                if getattr(child,'tail',None) and child.tail.strip():
                    raise ValueError('SVG nonwhitespace gradient text is unsupported')
                continue
            stopstyle,declared=_declarations(child,style)
            literal_table &= (set(declared)=={'stop-color','stop-opacity'} and
                declared['stop-color'].strip().lower() not in ('inherit','currentcolor') and
                declared['stop-opacity'].strip()!='inherit')
            offset=opacity(child.get('offset','0'),'stop offset')
            if stops and offset<stops[-1][0]:raise ValueError('SVG stop offsets must be nondecreasing')
            rgb,alpha=parse_color(stopstyle['stop-color'],stopstyle['color'])
            stops.append([offset,rgb,alpha*opacity(stopstyle['stop-opacity'],'stop-opacity')])
            if len(stops)>30:raise ValueError('SVG gradient stop budget exceeded (30 source stops)')
        self.raw[identity]={'tag':tag,'href':parent,'attrs':attrs,'stops':stops,'literal_table':literal_table}

    def resolve(self,identity,chain=()):
        if identity in chain:raise ValueError('SVG circular gradient href')
        if len(chain)>16:raise ValueError('SVG gradient inheritance depth budget exceeded')
        if identity in self.resolved:return self.resolved[identity]
        if identity not in self.raw:raise ValueError('SVG missing gradient: #'+identity)
        raw=self.raw[identity]
        base=self.resolve(raw['href'],chain+(identity,)) if raw['href'] else None
        if base and base['tag']!=raw['tag'] and (raw['stops'] or not self.raw[raw['href']]['literal_table']):
            raise ValueError('SVG cross-type gradient href requires a local literal stop table without geometry or inheritance')
        attrs={**(base['attrs'] if base else {}),**raw['attrs']}
        stops=raw['stops'] or (base['stops'] if base else [])
        if len(stops)<2:raise ValueError('SVG gradient requires at least two stops or inherited stops')
        result={'tag':raw['tag'],'attrs':attrs,'stops':[list(s) for s in stops]}
        self.resolved[identity]=result
        return result

    def validate(self):
        for identity in self.raw:self.resolve(identity)


def _point(matrix,x,y):
    a,b,c,d,e,f=matrix
    return a*x+c*y+e,b*x+d*y+f


def _inverse(matrix):
    a,b,c,d,e,f=matrix;det=a*d-b*c
    if not isfinite(det) or det==0:raise ValueError('SVG gradient matrix must be invertible')
    values=(d/det,-b/det,-c/det,a/det,(c*f-d*e)/det,(b*e-a*f)/det)
    if not all(isfinite(value) and abs(value)<1e15 for value in values):
        raise ValueError('SVG gradient inverse exceeds numeric range')
    return values


def _rgba(rgb,alpha):return [int(rgb[i:i+2],16) for i in (0,2,4)]+[alpha]


def sample_stops(stops,t):
    """Reference sRGB interpolation, channels 0..255 and alpha 0..1."""
    if t<stops[0][0]:return _rgba(*stops[0][1:])
    for index in range(len(stops)-1):
        lo,hi=stops[index:index+2]
        if t<hi[0]:
            ratio=(t-lo[0])/(hi[0]-lo[0])
            return [(1-ratio)*a+ratio*b for a,b in zip(_rgba(*lo[1:]),_rgba(*hi[1:]))]
    return _rgba(*stops[-1][1:])


def _remap(stops,lo,hi,alpha,reverse=False):
    """Pad and clip stops to a finite native domain, then encode 8-bit sRGB."""
    if not isfinite(lo+hi) or hi-lo<=1e-12:raise ValueError('SVG gradient range is numerically degenerate')
    points=[(0,sample_stops(stops,lo))]
    for t,rgb,a in stops:
        if lo<t<hi:
            position=(t-lo)/(hi-lo)
            if 1e-12<position<1-1e-12:points.append((position,_rgba(rgb,a)))
    points.append((1,sample_stops(stops,hi)))
    if reverse:points=[(1-t,color) for t,color in reversed(points)]
    result=[];previous=None
    for t,rgba in points:
        position=round(t*100000)
        color=''.join(f'{round(channel):02X}' for channel in rgba[:3])
        opacity=rgba[3]*alpha*100
        if previous is not None and position==previous[0] and t!=previous[1]:
            # A source endpoint and its pad can differ only below the native
            # position lattice (e.g. 0.9999996 and 1). Coalesce ONLY when both
            # produce the same RGB and DrawingML alpha; different encoded
            # paints still cannot safely share a quantized position.
            if result[-1][1]==color and round(result[-1][2]*1000)==round(opacity*1000):
                previous=(position,t)
                continue
            raise ValueError(f'SVG gradient stops collapse at native position precision: {previous[1]} and {t}')
        previous=(position,t)
        result.append([position/1000,color,opacity])
    if len(result)>32:raise ValueError('SVG native gradient stop budget exceeded')
    return result


def compile_gradient(registry,identity,commands,matrix,viewport,alpha=1,*,gradient_mode='strict'):
    """Return opt-in approximate (Scene fill, parameter evidence), without I/O.

    Object bounding boxes use curve extrema. Native fill boxes use the same
    transformed control hull as Canvas.path; conflating them distorts curves.
    DrawingML path=circle uses a circle circumscribing that native fill box.
    These encoded coordinates/stops do not establish rendered SVG equivalence.
    """
    validate_gradient_mode(gradient_mode)
    if gradient_mode=='strict':
        raise ValueError('SVG gradients are rejected in strict mode: PowerPoint rendered interpolation '
                         'is not SVG-equivalent; explicitly select gradient_mode="native-approximation" '
                         'to accept uncalibrated native gradient output')
    from path_geometry import path_bounds
    ir=registry.resolve(identity);attrs=ir['attrs'];tag=ir['tag']
    local_box=path_bounds(commands)
    if local_box is None:raise ValueError('SVG gradient requires nonempty path geometry')
    x0,y0,x1,y1=local_box;w,h=x1-x0,y1-y0
    if min(w,h)<=0:raise ValueError('SVG gradient requires a nonzero area geometry bounding box')
    unit=attrs.get('gradientUnits','objectBoundingBox')
    boxmatrix=(w,0,0,h,x0,y0) if unit=='objectBoundingBox' else IDENTITY
    effective=multiply(matrix,multiply(boxmatrix,parse_transform(attrs.get('gradientTransform',''))))
    inverse=_inverse(effective)
    points=[_point(matrix,row[i],row[i+1]) for row in commands for i in range(1,len(row),2)]
    nx,ny=min(p[0] for p in points),min(p[1] for p in points)
    nw,nh=max(max(p[0] for p in points)-nx,.1),max(max(p[1] for p in points)-ny,.1)
    def coord(name,default):
        value,suffix=_length(attrs.get(name,default))
        if unit=='objectBoundingBox':
            if suffix=='px':raise ValueError('SVG objectBoundingBox gradient does not accept px lengths')
            return value/100 if suffix=='%' else value
        if suffix!='%':return value
        extent=viewport[2] if name in ('x1','x2','cx','fx') else viewport[3]
        if name in ('r','fr'):extent=hypot(viewport[2],viewport[3])/sqrt(2)
        origin=viewport[0] if name in ('x1','x2','cx','fx') else viewport[1]
        if name in ('r','fr'):origin=0
        return origin+value*extent/100
    evidence={'source_id':identity,'gradient_type':tag,'gradient_units':unit,
        'gradient_to_page':list(effective),'object_bbox':list(local_box),
        'native_fill_box':[nx,ny,nw,nh],'mode':'native-approximation',
        'source_interpolation':'sRGB non-premultiplied',
        'native_interpolation':'PowerPoint-controlled; not calibrated to SVG',
        'rendered_svg_equivalence':'not established',
        'rendered_error_bound':None,'geometry_subdivision':False}
    if tag=='linearGradient':
        start=(coord('x1','0%'),coord('y1','0%'))
        end=(coord('x2','100%'),coord('y2','0%'))
        vx,vy=end[0]-start[0],end[1]-start[1];den=vx*vx+vy*vy
        if den<=1e-24:raise ValueError('SVG zero-length linear gradient is unsupported')
        a,b,c,d,e,f=inverse
        kx,ky=(vx*a+vy*b)/den,(vx*c+vy*d)/den
        offset=(vx*(e-start[0])+vy*(f-start[1]))/den
        values=[kx*x+ky*y+offset for x,y in ((nx,ny),(nx+nw,ny),(nx,ny+nh),(nx+nw,ny+nh))]
        lo,hi=min(values),max(values)
        fill={'stops':_remap(ir['stops'],lo,hi,alpha),'angle':degrees(atan2(ky,kx))%360}
        evidence.update(field=[kx,ky,offset],native_parameter_range=[lo,hi])
    else:
        cx,cy,r=coord('cx','50%'),coord('cy','50%'),coord('r','50%')
        fx,fy=coord('fx',attrs.get('cx','50%')),coord('fy',attrs.get('cy','50%'))
        if r<=0 or coord('fr','0')!=0 or abs(fx-cx)>1e-12 or abs(fy-cy)>1e-12:
            raise ValueError('SVG radial gradient requires positive r, fr=0, and a concentric focus')
        center=_point(effective,cx,cy)
        a,b,c,d,_,_=inverse
        a,b,c,d=a/r,b/r,c/r,d/r
        qxx,qxy,qyy=a*a+b*b,a*c+b*d,c*c+d*d
        if (not all(isfinite(value) for value in (qxx,qxy,qyy)) or min(qxx,qyy)<=0):
            raise ValueError('SVG radial metric must be finite and positive definite')
        metric_scale=max(qxx,qyy)
        if (qxx/metric_scale)*(qyy/metric_scale)-(qxy/metric_scale)**2<=0:
            raise ValueError('SVG radial metric must be finite and positive definite')
        if abs(qxx-qyy)>1e-10*metric_scale or abs(qxy)>1e-10*metric_scale:
            raise ValueError('SVG radial field must be circular in page coordinates')
        if (abs(center[0]-(nx+nw/2))>1e-8*max(nw,1) or
            abs(center[1]-(ny+nh/2))>1e-8*max(nh,1)):
            raise ValueError('SVG radial field must be concentric with native fill box')
        svg_radius=1/sqrt(qxx)
        native_radius=hypot(nw,nh)/2
        if abs(svg_radius-native_radius)>1e-9*max(svg_radius,native_radius):
            raise ValueError('SVG radial radius must match the circle circumscribing the native fill box')
        fill={'stops':_remap(ir['stops'],0,1,alpha),
              'path':'circle','focus':[.5,.5]}
        evidence.update(center=list(center),radial_metric=[qxx,qxy,qyy],
                        native_circle_radius=native_radius,native_parameter_range=[0,1])
    return fill,evidence
