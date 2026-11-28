# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Reusable native paths, anchor assembly and deterministic repeated structures.

Coordinates are logical pixels, not physical equipment dimensions. These
constructors contain original geometry; they do not load reference artwork.
"""
from dataclasses import dataclass
from math import cos, hypot, sin

from pptx.enum.shapes import MSO_CONNECTOR
from pptx_primitives import (Canvas, U, el, finite_numbers, paint, project,
                             transform_path)


def polygon(points):
    points=tuple(tuple(p) for p in points)
    if len(points)<3 or any(len(p)!=2 for p in points):
        raise ValueError('polygon requires at least three 2D points')
    finite_numbers([v for p in points for v in p], 'polygon')
    return [('M',*points[0])]+[('L',*p) for p in points[1:]]+[('Z',)]


def ellipse_path(cx,cy,rx,ry,*,clockwise=True):
    finite_numbers((cx,cy,rx,ry), 'ellipse')
    if min(rx,ry)<=0: raise ValueError('ellipse radii must be positive')
    k=.5522847498307936
    sign=1 if clockwise else -1
    return [('M',cx+rx,cy),
            ('C',cx+rx,cy+sign*k*ry,cx+k*rx,cy+sign*ry,cx,cy+sign*ry),
            ('C',cx-k*rx,cy+sign*ry,cx-rx,cy+sign*k*ry,cx-rx,cy),
            ('C',cx-rx,cy-sign*k*ry,cx-k*rx,cy-sign*ry,cx,cy-sign*ry),
            ('C',cx+k*rx,cy-sign*ry,cx+rx,cy-sign*k*ry,cx+rx,cy),('Z',)]


def plate_profile(width,height,*,round_holes=(),window=None):
    """One compound path: clockwise outside, counterclockwise true apertures."""
    finite_numbers((width,height), 'plate dimensions')
    if min(width,height)<=0: raise ValueError('plate dimensions must be positive')
    path=polygon(((0,0),(width,0),(width,height),(0,height)))
    circles=tuple(round_holes)
    for cx,cy,r in circles:
        finite_numbers((cx,cy,r), 'hole')
        if r<=0 or cx-r<=0 or cy-r<=0 or cx+r>=width or cy+r>=height:
            raise ValueError('holes must remain inside the plate')
    for i,(x,y,r) in enumerate(circles):
        if any(hypot(x-u,y-v)<=r+s for u,v,s in circles[:i]):
            raise ValueError('round holes must not overlap')
    if window is not None:
        x,y,w,h=window
        finite_numbers(window,'window')
        if min(w,h)<=0 or x<=0 or y<=0 or x+w>=width or y+h>=height:
            raise ValueError('window must remain inside plate')
        for cx,cy,r in circles:
            if hypot(cx-max(x,min(cx,x+w)),cy-max(y,min(cy,y+h)))<=r:
                raise ValueError('window and round hole must not overlap')
        path+=polygon(((x,y),(x,y+h),(x+w,y+h),(x+w,y)))
    for cx,cy,r in circles:
        path+=ellipse_path(cx,cy,r,r,clockwise=False)
    return path


@dataclass(frozen=True)
class Component:
    shape: object
    anchors: dict

    def point(self,name):
        """Named anchor in parent coordinates; no group-transform guessing."""
        return self.anchors[name]


def align_component(component,anchor,target):
    """Translate a top-level component to a target; return updated anchors."""
    finite_numbers(target,'target anchor')
    if len(target)!=2: raise ValueError('target requires two coordinates')
    start=component.point(anchor)
    dx,dy=target[0]-start[0],target[1]-start[1]
    component.shape.left+=round(dx*U); component.shape.top+=round(dy*U)
    return Component(component.shape,{k:(p[0]+dx,p[1]+dy) for k,p in component.anchors.items()})


def axis_positions(origin,axis,count,pitch):
    """Common assembly axis or lattice basis. Keeps spacing in logical units."""
    finite_numbers((*origin,*axis,pitch),'array')
    if len(origin)!=len(axis) or len(origin) not in (2,3): raise ValueError('axis dimension mismatch')
    if isinstance(count,bool) or not isinstance(count,int) or count<1: raise ValueError('count must be positive integer')
    length=sum(v*v for v in axis)**.5
    if length==0 or pitch<0: raise ValueError('axis must be nonzero and pitch non-negative')
    return [tuple(o+i*pitch*v/length for o,v in zip(origin,axis)) for i in range(count)]


def repeat_unit(canvas,name,unit_path,positions,fill,stroke=None,*,scale=1):
    """One native shape per independently meaningful unit, grouped as an array."""
    positions=tuple(positions)
    if not positions: raise ValueError('array requires a unit')
    commands=[transform_path(unit_path,origin=p,scale=scale) for p in positions]
    shapes=[canvas.path(f'{name} / unit {i+1}',p,fill,stroke) for i,p in enumerate(commands)]
    return canvas.group(name,shapes)


def irregular_profile(radii,*,radius=1):
    """Closed smooth schematic outline from an explicit radial sequence.

    This is not a measured particle or atom surface. Cardinal cubic tangents
    give C1 continuity; keep adjacent radii close to avoid excessive overshoot.
    """
    radii=tuple(radii)
    finite_numbers((*radii,radius),'particle radii')
    if len(radii)<5 or min(radii)<=0 or radius<=0: raise ValueError('at least five positive radii required')
    if max(radii)>min(radii)*2: raise ValueError('schematic radii variation is too abrupt')
    points=[(r*radius*cos(2*3.141592653589793*i/len(radii)),
             r*radius*sin(2*3.141592653589793*i/len(radii))) for i,r in enumerate(radii)]
    result=[('M',*points[0])]
    for i,p1 in enumerate(points):
        p0=points[i-1];p2=points[(i+1)%len(points)];p3=points[(i+2)%len(points)]
        result.append(('C',p1[0]+(p2[0]-p0[0])/6,p1[1]+(p2[1]-p0[1])/6,
                       p2[0]-(p3[0]-p1[0])/6,p2[1]-(p3[1]-p1[1])/6,*p2))
    return result+[('Z',)]


def polyline(canvas,name,points,stroke='526976',width=1.2,*,arrow=False):
    """Native path, optionally with a DrawingML terminal arrow."""
    points=tuple(points)
    if len(points)<2: raise ValueError('line requires two points')
    shape=canvas.path(name,[('M',*points[0])]+[('L',*p) for p in points[1:]],None,stroke,width)
    if arrow:
        shape._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}ln').append(el('tailEnd',type='triangle'))
    return shape


def attached_connector(canvas,name,source,target,*,source_site=3,target_site=1,stroke='526976'):
    """Native connector bound to valid preset-rectangle connection sites.

    Site semantics and movement must also be checked in PowerPoint. Custom
    paths require explicit connection sites; do not apply rectangle indices.
    """
    for shape in (source,target):
        pr=shape._element.find('{http://schemas.openxmlformats.org/presentationml/2006/main}spPr')
        geom=pr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom') if pr is not None else None
        if geom is None or geom.get('prst')!='rect':
            raise ValueError('this connector helper supports preset rectangles only')
    if any(isinstance(i,bool) or not isinstance(i,int) or i not in range(4) for i in (source_site,target_site)):
        raise ValueError('rectangle connection sites are 0..3')
    if any(shape._element.getparent() is not canvas.slide.shapes._spTree for shape in (source,target)):
        raise ValueError('connector targets must be top-level shapes on this slide')
    shape=canvas.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,0,0,U,U)
    shape.name=name
    shape.begin_connect(source,source_site);shape.end_connect(target,target_site)
    paint(shape,None,stroke,1.1)
    return shape


def transparent_vessel(canvas,name,x,y,width,height,*,level=.55,electrodes=(),liquid='8BC7D5'):
    """Rear wall -> liquid -> electrodes -> front wall -> rim; open top.

    electrodes: (semantic name, horizontal fraction, width, above-mouth height,
    immersion depth measured below the mouth, fill). No electrochemistry is
    inferred from color. Liquid level is a height fraction, not volume.
    """
    finite_numbers((x,y,width,height,level),'vessel')
    if width<=20 or height<=10 or not 0<=level<=1: raise ValueError('vessel requires width>20, height>10 and level 0..1')
    rows=tuple(electrodes)
    for label,fraction,rod_width,above,depth,fill in rows:
        finite_numbers((fraction,rod_width,above,depth),'electrode')
        if not 0<fraction<1 or rod_width<=0 or above<0 or not 0<depth<height:
            raise ValueError('electrodes must remain within the vessel')
        if fraction*width-rod_width/2<=5 or fraction*width+rod_width/2>=width-5:
            raise ValueError('electrode crosses vessel wall')
    shapes=[]; ry=width*.12
    # Fractions refer to the usable interior height, preserving a bottom gap
    # at arbitrarily low positive levels rather than subtracting a fixed height.
    liquid_height=(height-4)*level; liquid_y=y+height-2-liquid_height
    shapes+=canvas.cylinder(name+' / rear wall',x,y,width,height,2*ry,('C5E3E9',16),None,('7A9EAD',65))
    shapes.append(canvas.path(name+' / rear rim',[('M',x,y),('C',x,y-ry*1.333,x+width,y-ry*1.333,x+width,y)],None,'8BA9B5',1))
    if level:
        # A horizontal liquid surface keeps the vessel's projection ratio.
        # Low fill changes slab height, not the ellipse's viewing angle.
        liquid_ry=ry*(width-10)/width
        shapes+=canvas.cylinder(name+' / liquid',x+5,liquid_y,width-10,liquid_height,
                                2*liquid_ry,(liquid,58),(liquid,66),None)
    anchors={'mouth':(x+width/2,y),'center':(x+width/2,y+height/2)}
    for label,fraction,rod_width,above,depth,fill in rows:
        rod_x=x+fraction*width-rod_width/2
        shapes.append(canvas.rect(name+' / '+label,rod_x,y-above,rod_width,above+depth,fill,'657A85'))
        anchors[label]=(rod_x+rod_width/2,y-above)
    shapes+=canvas.cylinder(name+' / front wall',x,y,width,height,2*ry,('E5F4F7',12),None,('7A9EAD',65))
    shapes.append(canvas.path(name+' / front rim',[('M',x,y),('C',x,y+ry*1.333,x+width,y+ry*1.333,x+width,y)],None,'648895',1.2))
    shapes.append(canvas.path(name+' / glass highlight',[('M',x+10,y+20),('L',x+10,y+height-12)],None,('FFFFFF',85),2.3))
    return Component(canvas.group(name,shapes),anchors)


def interdigitated(canvas,name,x,y,*,teeth=6,pitch=24,tooth_width=8,length=110,gap=4,fill_a='C49B57',fill_b='647E91'):
    """Two independently grouped electrodes; explicit insulating gaps."""
    finite_numbers((x,y,pitch,tooth_width,length,gap),'comb geometry')
    if isinstance(teeth,bool) or not isinstance(teeth,int) or teeth<1: raise ValueError('positive tooth count required')
    if gap<=0 or length<=gap or tooth_width<=0 or pitch/2-tooth_width<gap:
        raise ValueError('comb teeth would overlap or violate gap')
    span=teeth*pitch;bar=10;parts=[]
    for label,offset,fill in [('A',0,fill_a),('B',pitch/2,fill_b)]:
        items=[];bottom=label=='B'
        items.append(canvas.rect(f'{name} / {label} bus',x,y+length+gap if bottom else y-bar,span,bar,fill))
        for i in range(teeth):
            items.append(canvas.rect(f'{name} / {label} tooth {i+1}',x+i*pitch+offset,
                         y+gap if bottom else y,tooth_width,length,fill))
        parts.append(canvas.group(f'{name} / electrode {label}',items))
    group=canvas.group(name,parts)
    return Component(group,{'A':(x+span/2,y-bar/2),'B':(x+span/2,y+length+gap+bar/2)})
