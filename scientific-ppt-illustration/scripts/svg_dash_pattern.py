# SPDX-License-Identifier: MIT
"""Faithful zero-phase source dashes for one editable native pen. No curve sampling."""
from math import ceil,dist,isfinite
import re
_NUM=r'(?:[+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)'
_TOKEN=_NUM+r'(?:px)?'
_LIST=re.compile(rf'{_TOKEN}(?:(?:\s*,\s*|\s+){_TOKEN}){{1,3}}',re.ASCII)
ERROR='SVG stroke-dasharray needs one or two positive dash/gap pairs with the same gap (zero phase, unitless/px)'

def lengths(raw):
    if raw=='none':return None
    if len(raw)>160 or not _LIST.fullmatch(raw):raise ValueError(ERROR)
    try:vals=tuple(float(s.removesuffix('px')) for s in re.split(r'[\s,]+',raw))
    except (OverflowError,ValueError) as ex:raise ValueError(ERROR) from ex
    if (len(vals) not in (2,4) or not all(isfinite(v) and v>0 for v in vals)
            or len(vals)==4 and vals[1]!=vals[3]):raise ValueError(ERROR)
    return vals

def native(properties,style,commands,*,clipped,affine,width,tag):
    pattern=lengths(properties['stroke-dasharray'])
    if pattern is None:return None
    if (tag not in ('path','line','polyline') or clipped or affine or style['stroke'] is None
            or style['fill'] is not None or properties['opacity']!=1 or properties['stroke-linecap']!='butt'
            or width<=0 or style['line_width']<=0 or sum(r[0]=='M' for r in commands)!=1 or
            any(r[0]=='Z' for r in commands)):
        raise ValueError('SVG stroke-dasharray requires one visible unfilled open flat-cap path; no closed, clipped, composited or outlined dashes')
    per=[]
    for v in pattern:
        p=v/width*100000
        if not isfinite(p) or not 1<=p<=10000000:
            raise ValueError('SVG stroke-dasharray ratio exceeds bounded native pen precision')
        if v*(style['line_width']/width)<0.1:
            raise ValueError('SVG stroke-dasharray contains a sub-resolution dash or gap')
        per.append(round(p))
    # Upper-bound possible paint cycles by the source control polygon length.
    # Do not feed microscopic dashes on a huge path to a slide renderer.
    coords=(tuple(row[i:i+2]) for row in commands for i in range(1,len(row),2))
    last=next(coords);total=0.
    for point in coords:total+=dist(last,point);last=point
    if total<=0 or total/sum(pattern)>4096:
        raise ValueError('SVG stroke-dasharray zero-length path or paint repeat budget exceeded')
    # Both pen width (EMU) and relative lengths (.001%) are integral in
    # DrawingML. Refuse if summed per-segment rounding could move a dash by
    # > .05 logical px across this source path. Not a host raster-error claim.
    scale=style['line_width']/width;actual_pen=round(style['line_width']*10160)/10160
    error=sum(abs(v*scale-q/100000*actual_pen) for v,q in zip(pattern,per))
    if ceil(total/sum(pattern))*error>.05:raise ValueError('SVG stroke-dasharray accumulated native quantization exceeds .05 px')
    return per
