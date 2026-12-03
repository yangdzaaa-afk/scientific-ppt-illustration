# SPDX-License-Identifier: MIT
"""Finite RGB illustration lighting and bounded native gradient plans.

This is a declared diagram shader, not a measured material/optics model.
RGB interpolation is the numerical comparison model, not a claim about
PowerPoint's device/color-management pipeline.
"""
from dataclasses import dataclass
from math import isfinite,hypot
from spatial_geometry import _scene_rgb,_scene_unit,_vector,_dot


def number(value,label,low,high):
    if type(value) not in (int,float) or not isfinite(value) or not low<=value<=high:
        raise ValueError(label+' must be a finite number in '+str((low,high)))
    return float(value)


def rgb(color):
    color=_scene_rgb(color);return tuple(int(color[i:i+2],16) for i in (0,2,4))


def hex_rgb(values):return ''.join(f'{max(0,min(255,round(v))):02X}' for v in values)


@dataclass(frozen=True)
class SurfaceStyle:
    base: str = '719CAC'
    light: tuple = (-.3,.65,1.)  # Direction toward world-space light.
    ambient: float = .32
    specular: float = .12
    shininess: float = 24.
    mode: str = 'shaded'
    edge_width: float = .65  # logical px; outer edges only.

    def __post_init__(self):
        object.__setattr__(self,'base',_scene_rgb(self.base))
        object.__setattr__(self,'light',_scene_unit(_vector(self.light,3,'light')))
        number(self.ambient,'ambient',0,1);number(self.specular,'specular',0,.5)
        number(self.shininess,'shininess',1,128);number(self.edge_width,'edge_width',0,3)
        if self.mode not in ('shaded','flat'):raise ValueError('surface mode must be shaded/flat')


def shade(normal,view,style):
    if style.mode=='flat':return rgb(style.base)
    normal=_scene_unit(normal);lambert=max(0.,_dot(normal,style.light))
    intensity=style.ambient+(1-style.ambient)*lambert
    half=tuple(a+b for a,b in zip(style.light,view));length=hypot(*half)
    highlight=(max(0.,_dot(normal,tuple(v/length for v in half)))**style.shininess if length>1e-12 else 0.)
    weight=style.specular*highlight
    return tuple(v*intensity+(255-v*intensity)*weight for v in rgb(style.base))


def interpolate(stops,position):
    position=max(0.,min(1.,position))
    for (a,ca),(b,cb) in zip(stops,stops[1:]):
        if position<=b:
            t=(position-a)/(b-a);return tuple(x+t*(y-x) for x,y in zip(rgb(ca),rgb(cb)))
    return rgb(stops[-1][1])


def gradient_stops(function,error,max_stops,charge):
    """Adapt stops against quarter/mid/three-quarter samples; measured only."""
    values={0.:hex_rgb(function(0.)),1.:hex_rgb(function(1.))};pending=[(0.,1.)]
    while pending:
        a,b=pending.pop();ca,cb=rgb(values[a]),rgb(values[b]);worst=0.
        for fraction in (.25,.5,.75):
            position=a+fraction*(b-a);charge()
            actual=function(position);expected=tuple(x+fraction*(y-x) for x,y in zip(ca,cb))
            worst=max(worst,max(abs(x-y) for x,y in zip(actual,expected)))
        if worst>error:
            if len(values)>=max_stops:raise ValueError('gradient stop budget cannot meet sampled shade target')
            middle=round((a+b)*50000)/100000
            if not a<middle<b:raise ValueError('gradient stop spacing collapses at native precision')
            values[middle]=hex_rgb(function(middle));pending.extend(((middle,b),(a,middle)))
    return tuple(sorted(values.items()))
