# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Original native contour recipes for schematic bands, open walls and repeats.

Lengths use Canvas logical pixels. These are editable 2D contours to which
PowerPoint can apply bevel/extrusion; they are not CAD sweeps, lofts or shells.
"""
from dataclasses import dataclass
from math import ceil,cos,hypot,pi,radians,sin,tan

from drawingml import finite_numbers
from pptx_primitives import transform_path


def _points(values,label):
    result=tuple(tuple(point) for point in values)
    if len(result)<2 or any(len(point)!=2 for point in result):
        raise ValueError(label+' requires at least two 2D points')
    finite_numbers([value for point in result for value in point],label)
    if any(a==b for a,b in zip(result,result[1:])):
        raise ValueError(label+' cannot contain adjacent duplicate points')
    return result


def _cubic(a,b,c,d,t):
    u=1-t
    point=tuple(u*u*u*x+3*u*u*t*y+3*u*t*t*z+t*t*t*w for x,y,z,w in zip(a,b,c,d))
    tangent=tuple(3*u*u*(y-x)+6*u*t*(z-y)+3*t*t*(w-z) for x,y,z,w in zip(a,b,c,d))
    return point,tangent


def _smooth_commands(points):
    """Cardinal cubic interpolation with endpoint tangents, without closing."""
    result=[]
    for index,(a,b) in enumerate(zip(points,points[1:])):
        before=points[index-1] if index else tuple(2*x-y for x,y in zip(a,b))
        after=points[index+2] if index+2<len(points) else tuple(2*y-x for x,y in zip(a,b))
        c1=tuple(x+(y-z)/6 for x,y,z in zip(a,b,before))
        c2=tuple(y-(z-x)/6 for x,y,z in zip(a,b,after))
        result.append(('C',*c1,*c2,*b))
    return result


def centerline_path(centerline):
    """One open smooth curve for native wide-line plus bevel/extrusion recipes."""
    points=_points(centerline,'centerline')
    return [('M',*points[0])]+_smooth_commands(points)


def ribbon_path(centerline,width,*,samples_per_span=3):
    """One smooth closed band following a cardinal centerline, with flat ends.

    Width is scalar or one width per centerline knot. Offset curves are sampled
    and smoothly interpolated, rather than an exact constant-radius sweep.
    Tight turns or crossing centerlines need visual checks for self-overlap.
    """
    points=_points(centerline,'centerline')
    if isinstance(samples_per_span,bool) or not isinstance(samples_per_span,int) or not 1<=samples_per_span<=12:
        raise ValueError('samples_per_span must be an integer from 1 to 12')
    try:
        widths=tuple(width)
    except TypeError:
        widths=(width,)*len(points)
    if len(widths)!=len(points):raise ValueError('one width per centerline knot required')
    finite_numbers(widths,'band width')
    if min(widths)<=0:raise ValueError('band widths must be positive')
    left=[];right=[]
    segments=_smooth_commands(points)
    for index,command in enumerate(segments):
        a=points[index];b=tuple(command[1:3]);c=tuple(command[3:5]);d=tuple(command[5:7])
        steps=range(samples_per_span+1) if index==0 else range(1,samples_per_span+1)
        for step in steps:
            t=step/samples_per_span;point,tangent=_cubic(a,b,c,d,t)
            length=hypot(*tangent)
            if length<1e-9:raise ValueError('centerline has a zero tangent; remove reversing knots')
            half=((1-t)*widths[index]+t*widths[index+1])/2
            normal=(-tangent[1]/length,tangent[0]/length)
            left.append(tuple(x+half*n for x,n in zip(point,normal)))
            right.append(tuple(x-half*n for x,n in zip(point,normal)))
    reverse=list(reversed(right))
    return [('M',*left[0])]+_smooth_commands(left)+[('L',*reverse[0])]+_smooth_commands(reverse)+[('Z',)]


def _arc(cx,cy,radius,start,sweep):
    pieces=max(1,ceil(abs(sweep)/(pi/2)));step=sweep/pieces;result=[]
    for index in range(pieces):
        a=start+index*step;b=a+step;k=4/3*tan(step/4)
        result.append(('C',cx+radius*(cos(a)-k*sin(a)),cy+radius*(sin(a)+k*cos(a)),
                       cx+radius*(cos(b)+k*sin(b)),cy+radius*(sin(b)-k*cos(b)),
                       cx+radius*cos(b),cy+radius*sin(b)))
    return result


def annular_sector_path(cx,cy,outer_radius,inner_radius,*,start_deg=0,sweep_deg=360):
    """One compound annulus or one open wall sector; inner contour reverses.

    A full annulus has a real hole. A partial sector leaves a radial opening;
    extrusion makes an editable schematic wall, not a general shell boolean.
    """
    finite_numbers((cx,cy,outer_radius,inner_radius,start_deg,sweep_deg),'annular sector')
    if not 0<=inner_radius<outer_radius or not 0<abs(sweep_deg)<=360:
        raise ValueError('require 0<=inner<outer and 0<abs(sweep)<=360 degrees')
    start=radians(start_deg);sweep=radians(sweep_deg);end=start+sweep
    result=[('M',cx+outer_radius*cos(start),cy+outer_radius*sin(start))]
    result+=_arc(cx,cy,outer_radius,start,sweep)
    if abs(sweep_deg)==360:
        result.append(('Z',))
        if inner_radius:
            result.append(('M',cx+inner_radius*cos(end),cy+inner_radius*sin(end)))
            result+=_arc(cx,cy,inner_radius,end,-sweep)+[('Z',)]
    elif inner_radius:
        result.append(('L',cx+inner_radius*cos(end),cy+inner_radius*sin(end)))
        result+=_arc(cx,cy,inner_radius,end,-sweep)+[('Z',)]
    else:
        result+=[('L',cx,cy),('Z',)]
    return result


@dataclass(frozen=True)
class RadialUnit:
    index:int
    center:tuple
    rotation_deg:float
    path:list


def radial_paths(unit_path,*,center,count,radius,start_deg=0,orientation='radial',rotation_offset=0):
    """Transform one original profile per meaningful editable radial unit.

    The unit's positive x-axis is its forward direction. Orientation is radial,
    tangential or fixed. Group scene and per-unit 3D format remain caller choices.
    """
    if len(center)!=2:raise ValueError('center must have two coordinates')
    finite_numbers((*center,radius,start_deg,rotation_offset),'radial array')
    if isinstance(count,bool) or not isinstance(count,int) or count<1 or radius<0:
        raise ValueError('count must be positive integer and radius non-negative')
    if orientation not in ('radial','tangential','fixed'):raise ValueError('unsupported radial orientation')
    result=[]
    for index in range(count):
        angle=start_deg+index*360/count;rad=radians(angle)
        point=center[0]+radius*cos(rad),center[1]+radius*sin(rad)
        rotation=rotation_offset+(0 if orientation=='fixed' else angle+(90 if orientation=='tangential' else 0))
        commands=transform_path(unit_path,origin=point,rotation=rotation)
        result.append(RadialUnit(index,point,rotation,commands))
    return result


def _wave_edge(length,amplitude,waves,phase_deg,offset=0,reverse=False):
    pieces=max(1,ceil(waves*4));omega=2*pi*waves/length;phase=radians(phase_deg)
    def y(x):return amplitude*sin(omega*x+phase)+offset
    def dy(x):return amplitude*omega*cos(omega*x+phase)
    commands=[]
    xs=[length*index/pieces for index in range(pieces+1)]
    if reverse:xs.reverse()
    for a,b in zip(xs,xs[1:]):
        dx=b-a
        commands.append(('C',a+dx/3,y(a)+dy(a)*dx/3,
                         b-dx/3,y(b)-dy(b)*dx/3,b,y(b)))
    return (xs[0],y(xs[0])),commands


def wave_edge_path(length,amplitude,waves,*,phase_deg=0):
    """Open edge curve: a wide native line plus depth can form a wavy panel.

    This follows the reference's curve/line/extrusion construction mechanism;
    it does not claim that PowerPoint performed a general surface deformation.
    """
    finite_numbers((length,amplitude,waves,phase_deg),'wave edge')
    if length<=0 or amplitude<0 or waves<=0:
        raise ValueError('length and waves must be positive; amplitude non-negative')
    start,commands=_wave_edge(length,amplitude,waves,phase_deg)
    return [('M',*start)]+commands


def corrugated_profile(length,width,amplitude,waves,*,phase_deg=0):
    """One wavy sheet outline using quarter-period cubic Hermite segments.

    Both long boundaries share the same sinusoidal displacement. The interior
    is a flat native face; this encodes wavy boundaries, not a deformed 3D sheet.
    Reuse the profile with layer offsets/z and independent native bevel/depth.
    """
    finite_numbers((length,width,amplitude,waves,phase_deg),'corrugated sheet')
    if length<=0 or width<=0 or amplitude<0 or waves<=0:
        raise ValueError('length, width and waves must be positive; amplitude non-negative')
    start,forward=_wave_edge(length,amplitude,waves,phase_deg)
    back_start,backward=_wave_edge(length,amplitude,waves,phase_deg,width,True)
    return [('M',*start)]+forward+[('L',*back_start)]+backward+[('Z',)]
