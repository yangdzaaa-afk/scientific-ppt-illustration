# SPDX-License-Identifier: MIT
"""Data-driven 2-D scalar grids as native heatmaps and contour paths.

No physical field solver is included. Axes retain their supplied spacing;
values are never rescaled, smoothed or replaced. Color interpolation is an
explicit display mapping. Marching squares uses bilinear saddle decisions.
"""
from dataclasses import dataclass
from fractions import Fraction
from itertools import islice
from math import fsum, isfinite

from drawingml import finite_numbers
from pptx_primitives import U
from scientific_scales import Scale, plan_scales


def _name(name):
    if not isinstance(name,str) or not name.strip():raise ValueError('name must be nonempty')
    if any(not (character in '\t\n\r' or 0x20<=ord(character)<=0xD7FF or
                0xE000<=ord(character)<=0xFFFD or 0x10000<=ord(character)<=0x10FFFF) for character in name):
        raise ValueError('name contains characters that cannot be encoded in XML')


def _emu(value,positive=False):
    """Preflight the same logical-pixel conversion used by Canvas."""
    finite_numbers((value,),'display coordinate')
    encoded=value*U
    if not isfinite(encoded):raise ValueError('display coordinate exceeds EMU range')
    encoded=round(encoded)
    low=1 if positive else -27273042329600
    if not low<=encoded<=27273042316900:
        raise ValueError('display coordinate exceeds EMU range or collapses')
    return encoded


def _rectangle_bounds(x,y,width,height):
    _emu(x);_emu(y);_emu(width,True);_emu(height,True)
    _emu(x+width);_emu(y+height)
    return x,y,x+width,y+height


def _group_bounds(bounds):
    left=min(item[0] for item in bounds);top=min(item[1] for item in bounds)
    right=max(item[2] for item in bounds);bottom=max(item[3] for item in bounds)
    _rectangle_bounds(left,top,right-left,bottom-top)


def _path_bounds(points):
    left=min(p[0] for p in points);top=min(p[1] for p in points)
    width=max(p[0] for p in points)-left;height=max(p[1] for p in points)-top
    bounds=_rectangle_bounds(left,top,max(width,.1),max(height,.1))
    # Canvas uses 1000 local path units per logical pixel.
    if len({(round((x-left)*1000),round((y-top)*1000)) for x,y in points})<2:
        raise ValueError('path collapses at the requested display precision')
    return bounds


def _budget(value, name, minimum=1):
    if isinstance(value,bool) or not isinstance(value,int) or value < minimum:
        raise ValueError(name+f' must be an integer >= {minimum}')
    return value


def _bounded(value, limit, name):
    try:
        result=tuple(islice(iter(value),limit+1))
    except TypeError as error:
        raise ValueError(name+' must be an iterable') from error
    if len(result)>limit:
        raise ValueError(name+' exceeds input budget')
    return result


def _pair(value,name):
    result=_bounded(value,2,name)
    if len(result)!=2:raise ValueError(name+' must have two values')
    finite_numbers(result,name)
    return result


@dataclass(frozen=True)
class ScalarGrid2D:
    """A node-valued rectangular grid: values[row_y][column_x].

    x/y are strictly increasing physical or model coordinates. units names
    the scalar quantity's units, not inferred axis units. source records the
    experiment, calculation, file or explicit analytic/conceptual origin.
    """
    x: tuple
    y: tuple
    values: tuple
    units: str=''
    quantity: str=''
    source: str=''
    max_nodes: int=100000

    def __post_init__(self):
        maximum=_budget(self.max_nodes,'max_nodes',4)
        x=_bounded(self.x,maximum,'x axis');y=_bounded(self.y,maximum,'y axis')
        if min(len(x),len(y))<2 or len(x)*len(y)>maximum:
            raise ValueError('grid requires at least 2 x 2 nodes within max_nodes')
        for axis,name in ((x,'x'),(y,'y')):
            finite_numbers(axis,name+' coordinates')
            if any(b<=a for a,b in zip(axis,axis[1:])):
                raise ValueError(name+' coordinates must be strictly increasing')
            finite_numbers((axis[-1]-axis[0],),name+' extent')
        rows=_bounded(self.values,len(y),'grid rows')
        if len(rows)!=len(y):raise ValueError('values must have one row per y coordinate')
        values=tuple(_bounded(row,len(x),'grid row') for row in rows)
        if any(len(row)!=len(x) for row in values):
            raise ValueError('every values row must have one value per x coordinate')
        for row in values:finite_numbers(row,'scalar values')
        for name in ('units','quantity','source'):
            if not isinstance(getattr(self,name),str):raise ValueError(name+' must be text')
        object.__setattr__(self,'x',x);object.__setattr__(self,'y',y)
        object.__setattr__(self,'values',values)

    @property
    def minimum(self):return min(min(row) for row in self.values)

    @property
    def maximum(self):return max(max(row) for row in self.values)


@dataclass(frozen=True)
class ColorScale:
    """Piecewise color mapping over an explicit numeric scalar domain.

    Colors are equally spaced in value. Out-of-range values are rejected;
    they are never silently clipped. A constant range uses the middle color.

    ``interpolation_space`` is explicit so a saved figure can be reproduced.
    ``rgb`` preserves the historic, device-space behavior. ``oklab`` is useful
    for scientific ramps where perceptual lightness should change smoothly.
    """
    minimum: float
    maximum: float
    colors: tuple=('2166AC','F7F7F7','B2182B')
    mapping: Scale | None = None
    interpolation_space: str = 'rgb'

    def __post_init__(self):
        finite_numbers((self.minimum,self.maximum),'color range')
        if self.mapping is not None and (self.minimum,self.maximum)!=self.mapping.domain:
            raise ValueError('Color domain differs from the planned scale')
        if self.minimum>self.maximum:raise ValueError('color minimum must not exceed maximum')
        if self.interpolation_space not in {'rgb', 'oklab'}:
            raise ValueError('interpolation_space must be rgb or oklab')
        colors=_bounded(self.colors,16,'palette')
        if len(colors)<2:raise ValueError('palette requires at least two colors')
        normalized=[]
        for color in colors:
            if not isinstance(color,str):
                raise ValueError('palette colors must be six-digit RGB strings')
            color=(color[1:] if color.startswith('#') else color).upper()
            if len(color)!=6 or any(character not in '0123456789ABCDEF' for character in color):
                raise ValueError('palette colors must be hexadecimal RGB')
            normalized.append(color)
        object.__setattr__(self,'colors',tuple(normalized))

    def color(self,value):
        finite_numbers((value,),'mapped value')
        low,high=self.minimum,self.maximum
        center=None
        if self.mapping is not None:
            value/=self.mapping.divisor
            center=self.mapping.center
            if self.mapping.clip:
                value=min(high,max(low,value))
        if not low<=value<=high:
            raise ValueError('value is outside the explicit color range')
        if center is not None:
            if value <= center:
                fraction = .5 if high == low else .5 * (value-low)/(center-low)
            else:
                fraction = .5 if high == low else .5 + .5 * (value-center)/(high-center)
        elif high==low:
            fraction=.5
        elif isfinite(high-low):
            fraction=(value-low)/(high-low)
        else:
            scale=max(abs(low),abs(high))
            fraction=(value/scale-low/scale)/(high/scale-low/scale)
        return self._color_fraction(fraction)

    def _color_fraction(self,fraction):
        return interpolate_color_fraction(fraction, self.colors, self.interpolation_space)

    def metadata(self):
        """Return the complete deterministic display mapping for reports."""
        record = {
            'domain': [self.minimum, self.maximum],
            'stops': list(self.colors),
            'interpolation_space': self.interpolation_space,
            'clip': bool(self.mapping.clip) if self.mapping is not None else False,
        }
        if self.mapping is not None:
            record.update(self.mapping.record())
        return record


def interpolate_color_fraction(fraction, colors, space='rgb'):
    """Interpolate a normalized position through a finite color ramp.

    The function is deterministic and accepts arbitrary numeric stops. Values
    are clipped only after the caller has applied its explicit domain policy.
    """
    if not isinstance(fraction, (int, float)) or not isfinite(fraction):
        raise ValueError('color fraction must be finite')
    if space not in {'rgb', 'oklab'}:
        raise ValueError('interpolation space must be rgb or oklab')
    colors = tuple(colors)
    if len(colors) < 2:
        raise ValueError('palette requires at least two colors')
    normalized = []
    for color in colors:
        color = color[1:] if isinstance(color, str) and color.startswith('#') else color
        if not isinstance(color, str) or len(color) != 6 or any(c not in '0123456789abcdefABCDEF' for c in color):
            raise ValueError('palette colors must be hexadecimal RGB')
        normalized.append(color.upper())
    position = max(0.0, min(1.0, float(fraction))) * (len(normalized) - 1)
    index = min(int(position), len(normalized) - 2)
    weight = position - index
    first, second = normalized[index], normalized[index + 1]
    if space == 'rgb':
        return ''.join(f'{round(int(first[i:i+2],16)*(1-weight)+int(second[i:i+2],16)*weight):02X}' for i in (0,2,4))
    return _oklab_interpolate(first, second, weight)


def _srgb_to_linear(channel):
    channel /= 255.0
    return channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4


def _linear_to_srgb(channel):
    channel = max(0.0, min(1.0, channel))
    return 255 * (12.92 * channel if channel <= .0031308 else 1.055 * channel ** (1 / 2.4) - .055)


def _oklab_values(color):
    rgb = [_srgb_to_linear(int(color[i:i+2], 16)) for i in (0, 2, 4)]
    l = .4122214708*rgb[0] + .5363325363*rgb[1] + .0514459929*rgb[2]
    m = .2119034982*rgb[0] + .6806995451*rgb[1] + .1073969566*rgb[2]
    s = .0883024619*rgb[0] + .2817188376*rgb[1] + .6299787005*rgb[2]
    l, m, s = (value ** (1/3) if value >= 0 else -(-value) ** (1/3) for value in (l,m,s))
    return (.2104542553*l + .7936177850*m - .0040720468*s,
            1.9779984951*l - 2.4285922050*m + .4505937096*s,
            .0259040371*l + .7827717662*m - .8086757660*s)


def _oklab_interpolate(first, second, weight):
    l1, a1, b1 = _oklab_values(first)
    l2, a2, b2 = _oklab_values(second)
    l = l1 + (l2-l1)*weight
    a = a1 + (a2-a1)*weight
    b = b1 + (b2-b1)*weight
    ll = l + .3963377774*a + .2158037573*b
    mm = l - .1055613458*a - .0638541728*b
    ss = l - .0894841775*a - 1.2914855480*b
    ll, mm, ss = ll**3, mm**3, ss**3
    red = +4.0767416621*ll - 3.3077115913*mm + .2309699292*ss
    green = -1.2684380046*ll + 2.6097574011*mm - .3413193965*ss
    blue = -.0041960863*ll - .7034186147*mm + 1.7076147010*ss
    return ''.join(f'{round(_linear_to_srgb(value)):02X}' for value in (red, green, blue))


def interpolate_color(value, domain, colors, *, space='rgb', center=None, clip=False):
    """Map a scalar in ``domain`` to a continuous multi-stop color ramp.

    Out-of-domain values raise by default. ``clip=True`` is an explicit display
    choice and never changes the supplied data or the reported domain.
    """
    if not isinstance(domain, (tuple, list)) or len(domain) != 2:
        raise ValueError('domain must contain two values')
    low, high = domain
    if not all(isinstance(v, (int, float)) and isfinite(v) for v in (value, low, high)) or low > high:
        raise ValueError('domain and value must be finite')
    if center is not None and not low < center < high:
        raise ValueError('center must lie inside the domain')
    if not low <= value <= high:
        if not clip:
            raise ValueError('value is outside the explicit color range')
        value = min(high, max(low, value))
    if center is None:
        fraction = .5 if low == high else (value-low)/(high-low)
    elif value <= center:
        fraction = .5*(value-low)/(center-low)
    else:
        fraction = .5 + .5*(value-center)/(high-center)
    return interpolate_color_fraction(fraction, colors, space)


def heatmap_scales(grids, *, colors=None, **options):
    """Prepare matched native heatmap scales from named ScalarGrid2D instances."""
    fields={key:(g.quantity,g.units,g.minimum,g.maximum) for key,g in grids.items()}
    plans=plan_scales(fields,**options)
    if colors is None:
        from semantic_palette import _PALETTES

        colors=_PALETTES['diverging' if options.get('center') is not None else 'sequential']
    colors=_bounded(colors,16,'palette')
    return {k:ColorScale(*p.domain,colors,p) for k,p in plans.items()}


def _mapping(grid,origin,size,*,y_down=False):
    if type(y_down) is not bool:raise ValueError("y_down must be an explicit boolean")
    if not isinstance(grid,ScalarGrid2D):raise ValueError('grid must be ScalarGrid2D')
    origin=_pair(origin,'origin');size=_pair(size,'size')
    if min(size)<=0:raise ValueError('size must be positive')
    def point(x,y):
        result=(origin[0]+(x-grid.x[0])/(grid.x[-1]-grid.x[0])*size[0],
                origin[1]-((grid.y[-1]-y) if y_down else (y-grid.y[0]))/(grid.y[-1]-grid.y[0])*size[1])
        finite_numbers(result,'mapped grid coordinate')
        return result
    x_encoded=tuple(_emu(point(x,grid.y[0])[0]) for x in grid.x)
    y_encoded=tuple(_emu(point(grid.x[0],y)[1]) for y in grid.y)
    if any(b<=a for a,b in zip(x_encoded,x_encoded[1:])) or any((b<=a if y_down else b>=a) for a,b in zip(y_encoded,y_encoded[1:])):
        raise ValueError('grid coordinates collapse at the requested display precision')
    _rectangle_bounds(origin[0],origin[1]-size[1],*size)
    return origin,size,point


def _scale(grid,color_scale):
    if color_scale is None:return ColorScale(grid.minimum,grid.maximum)
    if not isinstance(color_scale,ColorScale):raise ValueError('color_scale must be ColorScale')
    if color_scale.mapping is not None:
        record=color_scale.mapping
        if (grid.quantity,grid.units,grid.minimum,grid.maximum)!=(
                record.quantity,record.unit,*record.input_range):
            raise ValueError('Grid quantity, units or range changed. Replan the scales')
        return color_scale
    if color_scale.minimum>grid.minimum or color_scale.maximum<grid.maximum:
        raise ValueError('explicit color scale must include the complete grid range')
    return color_scale


def _mean(values):
    scale=max(abs(value) for value in values)
    if not scale:return 0
    value=fsum(value/scale for value in values)/len(values)*scale
    # Bound only arithmetic roundoff in the display aggregate, never input data.
    return min(max(values),max(min(values),value))


def draw_heatmap(canvas,name,grid,*,origin=(0,0),size=(400,300),mode='cell_mean',
                 color_scale=None,show_colorbar=True,bar_steps=32,max_shapes=5000,y_down=False):
    """Return native rectangles/labels grouped as one field.

    origin is the display bottom-left; x increases right, y increases up unless
    explicitly displaying an image-row coordinate (y_down=True).
    cell_mean colors each grid cell by its four-node arithmetic mean. node
    uses midpoint-bounded tiles for each input node, clipped to axis extents.
    No data interpolation, smoothing, extrapolation or automatic clipping occurs.
    """
    origin,size,point=_mapping(grid,origin,size,y_down=y_down)
    _name(name)
    if mode not in ('cell_mean','node'):raise ValueError('mode must be cell_mean or node')
    if not isinstance(show_colorbar,bool):raise ValueError('show_colorbar must be bool')
    bar_steps=_budget(bar_steps,'bar_steps',2);maximum=_budget(max_shapes,'max_shapes')
    scale=_scale(grid,color_scale)
    plan=scale.mapping
    center=plan.center if plan else None
    count=((len(grid.x)-1)*(len(grid.y)-1) if mode=='cell_mean' else len(grid.x)*len(grid.y))
    count+=(bar_steps+2+(center is not None) if show_colorbar else 0)+bool(grid.quantity)+bool(grid.source)+1
    if count>maximum:raise ValueError('heatmap exceeds shape budget')
    rectangles=[];texts=[]
    if mode=='cell_mean':
        xb,yb=grid.x,grid.y
        samples=((i,j,_mean(tuple(grid.values[j+dj][i+di] for di,dj in ((0,0),(1,0),(1,1),(0,1)))))
                 for j in range(len(yb)-1) for i in range(len(xb)-1))
    else:
        xb=(grid.x[0],*(a/2+b/2 for a,b in zip(grid.x,grid.x[1:])),grid.x[-1])
        yb=(grid.y[0],*(a/2+b/2 for a,b in zip(grid.y,grid.y[1:])),grid.y[-1])
        samples=((i,j,grid.values[j][i]) for j in range(len(grid.y)) for i in range(len(grid.x)))
    for i,j,value in samples:
        left,top=point(xb[i],yb[j+1]);right,bottom=point(xb[i+1],yb[j])
        if y_down:top,bottom=bottom,top
        if right<=left or bottom<=top:raise ValueError('grid tiles collapse at the requested display precision')
        rectangles.append((f'{name} / {mode} {i},{j}',left,top,right-left,bottom-top,scale.color(value)))
    if show_colorbar:
        bx=origin[0]+size[0]+20;bar_width=14;bar_height=size[1]/bar_steps
        for index in range(bar_steps):
            fraction=(index+.5)/bar_steps
            rectangles.append((f'{name} / colorbar {index}',bx,origin[1]-(index+1)*bar_height,
                               bar_width,bar_height,scale._color_fraction(.5 if scale.minimum==scale.maximum else fraction)))
        unit=' '+grid.units if grid.units else ''
        low,high=str(scale.minimum),str(scale.maximum)
        if plan:
            report=plan.record()
            if report['below']:low='≤ '+low
            if report['above']:high='≥ '+high
            if plan.normalization=='panel_max':unit=''
        texts.extend(((f'{name} / colorbar minimum',low+unit,bx+20,origin[1]-12,180,24),
                      (f'{name} / colorbar maximum',high+unit,bx+20,origin[1]-size[1]-8,180,24)))
        if center is not None:
            texts.append((f'{name} / colorbar center',str(center)+unit,bx+20,origin[1]-size[1]/2-12,180,24))
    quantity=grid.quantity
    if plan and plan.normalization=='panel_max':quantity+=' / panel max'
    elif plan and plan.mode=='independent':quantity+=' (independent scale)'
    if quantity:texts.append((f'{name} / quantity',quantity,origin[0],origin[1]-size[1]-30,size[0],25))
    if grid.source:texts.append((f'{name} / source','Source: '+grid.source,origin[0],origin[1]+8,size[0]+160,30))
    bounds=[_rectangle_bounds(*rectangle[1:5]) for rectangle in rectangles]
    bounds.extend(_rectangle_bounds(*text[2:]) for text in texts)
    _group_bounds(bounds)
    shapes=[canvas.rect(*rectangle) for rectangle in rectangles]
    shapes.extend(canvas.text(*text,size=9) for text in texts)
    return canvas.group(name,shapes)


def _axis_ticks(axis,count):
    span=axis[-1]-axis[0]
    values=(axis[0],*(axis[0]+span*(index/(count-1)) for index in range(1,count-1)),axis[-1])
    if any(b<=a for a,b in zip(values,values[1:])):
        raise ValueError('axis tick values collapse at the requested numeric precision')
    for precision in range(4,18):
        labels=tuple(format(value,f'.{precision}g') for value in values)
        tolerance=(span/(count-1))*.005
        if len(set(labels))==count and all(abs(float(label)-value)<=tolerance for value,label in zip(values,labels)):
            return values,labels
    raise ValueError('axis tick labels cannot be distinguished')


def draw_axes(canvas,name,grid,*,origin=(0,0),size=(400,300),ticks=(5,5),
              labels=('x','y'),units=('',''),color='354F66',width=.8,
              font_size=9,tick_length=5,max_shapes=5000,y_down=False):
    """Draw native axes and uniform numeric ticks over the grid's true extent.

    Axis names include explicit units; scalar units are never inferred.
    y_down places the first Y coordinate at the top; the X axis stays below the field.
    Label precision increases from four significant digits until distinct.
    """
    origin,size,point=_mapping(grid,origin,size,y_down=y_down)
    _name(name)
    ticks=_bounded(ticks,2,'ticks')
    if len(ticks)!=2:raise ValueError('ticks must have two counts')
    for count in ticks:
        _budget(count,'tick count',2)
        if count>11:raise ValueError('tick count must be between 2 and 11')
    for value,label in ((labels,'labels'),(units,'units')):
        result=_bounded(value,2,label)
        if len(result)!=2 or any(not isinstance(item,str) for item in result):
            raise ValueError(label+' must contain two strings')
        if label=='labels':labels=result
        else:units=result
    if any(not label.strip() for label in labels):raise ValueError('axis labels must be nonempty')
    finite_numbers((width,font_size,tick_length),'axis style')
    if not 0<width<=20 or not 1<=font_size<=72 or not 0<tick_length<=100:
        raise ValueError('invalid axis width, font_size or tick_length')
    _emu(width,True)
    color=ColorScale(0,1,(color,color)).colors[0]
    if 2*sum(ticks)+5>_budget(max_shapes,'max_shapes'):raise ValueError('axes exceed shape budget')
    ox,oy=origin;right=ox+size[0];top=oy-size[1]
    paths=[(f'{name} / x axis',((ox,oy),(right,oy))),
           (f'{name} / y axis',((ox,oy),(ox,top)))]
    texts=[]
    for dimension,(axis,count) in enumerate(zip((grid.x,grid.y),ticks)):
        values,formatted=_axis_ticks(axis,count)
        positions=tuple(point(value,grid.y[-1] if y_down else grid.y[0]) if dimension==0 else point(grid.x[0],value) for value in values)
        if len({_emu(position[dimension]) for position in positions})!=count:
            raise ValueError('axis ticks collapse at the requested display precision')
        for index,((x,y),text) in enumerate(zip(positions,formatted)):
            endpoint=(x,y+tick_length) if dimension==0 else (x-tick_length,y)
            paths.append((f'{name} / {"xy"[dimension]} tick {index}',((x,y),endpoint)))
            tx,ty=(x-45,y+tick_length+2) if dimension==0 else (x-tick_length-96,y-12)
            texts.append((f'{name} / {"xy"[dimension]} value {index}',text,tx,ty,90,24,dimension))
    axis_names=tuple(label+(f' ({unit})' if unit else '') for label,unit in zip(labels,units))
    texts.extend(((f'{name} / x label',axis_names[0],ox+size[0]/2-90,oy+tick_length+29,180,28,0),
                  (f'{name} / y label',axis_names[1],ox-100,top-32,180,28,1)))
    bounds=[_path_bounds(points) for _,points in paths]
    bounds.extend(_rectangle_bounds(*text[2:6]) for text in texts)
    _group_bounds(bounds)
    shapes=[canvas.path(path_name,[('M',*points[0]),('L',*points[1])],None,color,width) for path_name,points in paths]
    from pptx.enum.text import PP_ALIGN
    for text_name,text,x,y,w,h,dimension in texts:
        shape=canvas.text(text_name,text,x,y,w,h,size=font_size,hex_color=color)
        shape.text_frame.paragraphs[0].alignment=PP_ALIGN.CENTER if dimension==0 else PP_ALIGN.RIGHT
        shapes.append(shape)
    return canvas.group(name,shapes)


@dataclass(frozen=True)
class ContourLine:
    level: float
    points: tuple
    closed: bool


def _relative(values,level):
    """Normalize level differences without losing large-offset small ranges."""
    differences=tuple(value-level for value in values)
    if all(isfinite(value) for value in differences):
        scale=max(abs(value) for value in differences) or 1
        return tuple(value/scale for value in differences)
    scale=max(*(abs(value) for value in values),abs(level))
    return tuple(value/scale-level/scale for value in values)


def _saddle(values,level):
    """Exact sign predicate for binary floating-point corner data.

    Rational differences avoid mistaking two underflowed products for an
    exact bilinear saddle. Only the uncommon alternating-sign cells use it.
    """
    d=tuple(Fraction(value)-Fraction(level) for value in values)
    determinant=d[0]*d[2]-d[1]*d[3]
    if determinant:return (1 if determinant>0 else -1),None
    coefficient=d[0]-d[1]+d[2]-d[3]
    return 0,(float(-(d[3]-d[0])/coefficient),float(-(d[1]-d[0])/coefficient))


def _contour_level(grid,level,max_segments):
    nodes={};edges=set()
    def crossing(kind,i,j):
        a=(i,j);b=(i+1,j) if kind=='h' else (i,j+1)
        va,vb=grid.values[a[1]][a[0]],grid.values[b[1]][b[0]]
        if va==level:key=('p',*a);coordinate=(grid.x[a[0]],grid.y[a[1]])
        elif vb==level:key=('p',*b);coordinate=(grid.x[b[0]],grid.y[b[1]])
        else:
            da,db=_relative((va,vb),level)
            fraction=da/(da-db)
            key=(kind,i,j)
            coordinate=((1-fraction)*grid.x[a[0]]+fraction*grid.x[b[0]],
                        (1-fraction)*grid.y[a[1]]+fraction*grid.y[b[1]])
        nodes[key]=coordinate
        return key
    def add(a,b):
        if a==b or nodes[a]==nodes[b]:return
        edges.add(tuple(sorted((a,b))))
        if len(edges)>max_segments:raise ValueError('contours exceed segment budget')
    for j in range(len(grid.y)-1):
        for i in range(len(grid.x)-1):
            values=(grid.values[j][i],grid.values[j][i+1],grid.values[j+1][i+1],grid.values[j+1][i])
            high=tuple(value>=level for value in values)
            if all(high) or not any(high):continue
            keys=(( 'h',i,j),('v',i+1,j),('h',i,j+1),('v',i,j))
            active={edge:crossing(*keys[edge]) for edge in range(4) if high[edge]!=high[(edge+1)%4]}
            if len(active)==2:add(*active.values())
            else:
                determinant,stationary=_saddle(values,level)
                if determinant==0:
                    sx,sy=stationary
                    saddle=('s',i,j)
                    nodes[saddle]=((1-sx)*grid.x[i]+sx*grid.x[i+1],(1-sy)*grid.y[j]+sy*grid.y[j+1])
                    for key in active.values():add(key,saddle)
                else:
                    pairs=((0,1),(2,3)) if determinant>0 else ((3,0),(1,2))
                    for a,b in pairs:add(active[a],active[b])
    adjacency={key:set() for edge in edges for key in edge}
    for a,b in edges:adjacency[a].add(b);adjacency[b].add(a)
    remaining=set(edges);result=[]
    def walk(start,next_node):
        path=[start];previous,current=start,next_node
        while True:
            remaining.remove(tuple(sorted((previous,current))));path.append(current)
            if current==start or len(adjacency[current])!=2:break
            following=next(item for item in adjacency[current] if item!=previous)
            if tuple(sorted((current,following))) not in remaining:break
            previous,current=current,following
        return ContourLine(level,tuple(nodes[key] for key in path),path[-1]==start)
    for start in sorted(adjacency):
        if len(adjacency[start])==2:continue
        for neighbor in sorted(adjacency[start]):
            if tuple(sorted((start,neighbor))) in remaining:result.append(walk(start,neighbor))
    while remaining:
        a,b=min(remaining);result.append(walk(a,b))
    return result,len(edges)


def contour_paths(grid,levels,*,max_segments=20000):
    """Return deterministic ContourLine records, stitching shared grid edges.

    Exact-level nodes belong to the high side; a constant plateau emits no
    interior contour. Ambiguous alternating-sign cells use the bilinear
    asymptotic determinant. A zero determinant emits four arms meeting at
    the exact saddle, rather than selecting an arbitrary diagonal pairing.
    """
    if not isinstance(grid,ScalarGrid2D):raise ValueError('grid must be ScalarGrid2D')
    max_segments=_budget(max_segments,'max_segments')
    levels=_bounded(levels,256,'contour levels');finite_numbers(levels,'contour levels')
    if not levels or any(b<=a for a,b in zip(levels,levels[1:])):
        raise ValueError('levels must be nonempty and strictly increasing')
    if levels[0]<grid.minimum or levels[-1]>grid.maximum:
        raise ValueError('contour levels must lie in the actual grid value range')
    result=[];used=0
    for level in levels:
        lines,count=_contour_level(grid,level,max_segments-used)
        result.extend(lines);used+=count
    return tuple(result)


def draw_contours(canvas,name,grid,levels,*,origin=(0,0),size=(400,300),
                  color='354F66',width=1,label_levels=False,max_shapes=5000,
                  max_segments=20000):
    """Return a group of native contour paths/optional labels, or None if empty.

    width uses Canvas logical pixels. Each output path is a sampled isoline;
    straight cell-edge interpolation is not a physical-field calculation.
    """
    _,_,point=_mapping(grid,origin,size)
    _name(name)
    finite_numbers((width,),'contour width')
    if not 0<width<=20 or not isinstance(label_levels,bool):raise ValueError('invalid width or label_levels')
    _emu(width,True)
    # Reuse the strict palette color validation without changing field values.
    color=ColorScale(0,1,(color,color)).colors[0]
    maximum=_budget(max_shapes,'max_shapes')
    lines=contour_paths(grid,levels,max_segments=max_segments)
    if len(lines)*(2 if label_levels else 1)+bool(lines)>maximum:raise ValueError('contours exceed shape budget')
    prepared=[];bounds=[]
    for index,line in enumerate(lines):
        points=tuple(point(*value) for value in line.points)
        commands=[('M',*points[0]),*[('L',*value) for value in points[1:]]]
        if line.closed:commands.append(('Z',))
        bounds.append(_path_bounds(points))
        label=(str(line.level),points[len(points)//2][0]+3,points[len(points)//2][1]-12,100,24)
        finite_numbers(label[1:],'contour label bounds')
        if label_levels:bounds.append(_rectangle_bounds(*label[1:]))
        prepared.append((index,line,commands,label))
    if bounds:_group_bounds(bounds)
    shapes=[]
    for index,line,commands,label in prepared:
        shapes.append(canvas.path(f'{name} / level {line.level} path {index}',commands,None,color,width))
        if label_levels:
            shapes.append(canvas.text(f'{name} / label {index}',*label,size=9))
    return canvas.group(name,shapes) if shapes else None
