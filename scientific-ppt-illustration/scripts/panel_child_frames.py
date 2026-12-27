# SPDX-License-Identifier: MIT
"""Map explicit descendant frames through native groups; a group is not a clip.

All quarter-turns, flips and axis scales use integer/rational coordinates.
Other rotations use a conservative bounding disk, not sampled paint bounds.
Only outward-rounded protruding frames leave this preflight; never edit XML.
"""
from fractions import Fraction as F
from math import ceil,floor,isqrt
from edit_native import N,_identity,_local

_LIMIT=27273042316900
_Q=5400000

def _pair(xf,part,keys):
    nodes=xf.findall('a:'+part,N)
    if len(nodes)!=1:raise ValueError('Missing/duplicate native group-member '+part)
    try:v=tuple(int(nodes[0].get(k)) for k in keys)
    except (TypeError,ValueError):raise ValueError('Invalid native group-member '+part) from None
    if max(map(abs,v))>_LIMIT:raise ValueError('Native group-member coordinates outside range')
    return v

def _transform(node,group):
    prefix=('p:grpSpPr/a:' if group else 'p:' if _local(node)=='graphicFrame' else 'p:spPr/a:')
    rows=node.findall(prefix+'xfrm',N)
    if len(rows)!=1:raise ValueError('A panel member requires one explicit native 2D transform')
    xf=rows[0]
    if (set(xf.attrib)-{'rot','flipH','flipV'} or
            any(xf.get(k,'0') not in ('0','1','false','true') for k in ('flipH','flipV'))):
        raise ValueError('Unknown native panel-member transform')
    x,y=_pair(xf,'off',('x','y'));w,h=_pair(xf,'ext',('cx','cy'))
    if min(w,h)<0:raise ValueError('Negative native extent')
    ox=oy=0;sx=sy=1
    if group:
        ox,oy=_pair(xf,'chOff',('x','y'));cw,ch=_pair(xf,'chExt',('cx','cy'))
        if min(w,h,cw,ch)<=0:raise ValueError('Degenerate native group coordinate map')
        sx,sy=F(w,cw),F(h,ch)
    return (x,y,w,h,ox,oy,sx,sy,int(xf.get('rot',0))%(4*_Q),
            xf.get('flipH') in ('1','true'),xf.get('flipV') in ('1','true'))

def _project(box,t,*,group):
    x,y,w,h,ox,oy,sx,sy,rot,fh,fv=t
    l,top,r,b=box
    if group:
        l,r=x+(l-ox)*sx,x+(r-ox)*sx
        top,b=y+(top-oy)*sy,y+(b-oy)*sy
    if not (rot or fh or fv):return l,top,r,b
    cx,cy=x+F(w,2),y+F(h,2)
    dx=[l-cx,r-cx];dy=[top-cy,b-cy]
    if fh:dx=[-v for v in dx]
    if fv:dy=[-v for v in dy]
    if rot%_Q:
        # An upper bound for *all* rotations about the saved center. This
        # may refuse a tight fit. It never guesses a favorable orientation.
        radius2=max(v*v for v in dx)+max(v*v for v in dy)
        radius=isqrt(ceil(radius2))
        if radius**2<radius2:radius+=1
        return cx-radius,cy-radius,cx+radius,cy+radius
    for _ in range(rot//_Q):dx,dy=[-v for v in dy],dx
    return cx+min(dx),cy+min(dy),cx+max(dx),cy+max(dy)

def slide_coordinate_frame(root):
    """The existing slot offsets are in the slide frame, never a guessed map."""
    transforms=root.findall('p:cSld/p:spTree/p:grpSpPr/a:xfrm',N)
    if not transforms:return
    if len(transforms)!=1:raise ValueError('Ambiguous slide coordinate frame')
    xf=transforms[0]
    if (set(xf.attrib)-{'rot','flipH','flipV'} or int(xf.get('rot',0))%(4*_Q) or
            any(xf.get(k,'0') not in ('0','false') for k in ('flipH','flipV')) or
            _pair(xf,'off',('x','y'))!=_pair(xf,'chOff',('x','y')) or
            _pair(xf,'ext',('cx','cy'))!=_pair(xf,'chExt',('cx','cy'))):
        raise ValueError('Nonidentity slide coordinate frame; cannot bind physical panel slots')

def protrusions(group,frame):
    """Return per-leaf projected rectangles outside the top-level slot.

    Do not merge widely separated spill boxes into an invented obstacle.
    Nested group frames only map child coordinates; they are not paint.
    """
    p='{'+N['p']+'}';checked=0;out=[];x,y,w,h=frame
    def walk(node,parents):
        nonlocal checked
        if len(parents)>24:raise ValueError('Panel group nesting exceeds frame-check budget')
        for child in node:
            if child.tag in (p+'nvGrpSpPr',p+'grpSpPr',p+'extLst'):continue
            checked+=1
            if checked>10000:raise ValueError('Panel descendant frame-check budget exceeded')
            if child.tag==p+'grpSp':
                nested=_transform(child,True)
                if nested[8]%(2*_Q) and any(t[6]!=t[7] for t in (nested,*parents)):
                    raise ValueError('Rotated subgroups with an anisotropic group scale need separate host qualification')
                walk(child,(nested,*parents));continue
            if child.tag not in (p+'sp',p+'cxnSp',p+'pic',p+'graphicFrame'):
                raise ValueError('Unknown native group member; cannot verify its panel frame')
            t=_transform(child,False);l,top,cw,ch=t[:4]
            if t[8]%(2*_Q) and any(a[6]!=a[7] for a in parents):
                raise ValueError('Rotated members under an anisotropic group scale need separate host qualification')
            box=_project((l,top,l+cw,top+ch),t,group=False)
            for ancestor in parents:box=_project(box,ancestor,group=True)
            if not (x<=box[0] and y<=box[1] and box[2]<=x+w and box[3]<=y+h):
                l,top=floor(box[0]),floor(box[1]);r,b=ceil(box[2]),ceil(box[3])
                if max(map(abs,(l,top,r,b)))>_LIMIT:raise ValueError('Projected group-member frame exceeds native range')
                ident=_identity(child)
                if ident is None:raise ValueError('Unidentified protruding panel member')
                out.append((ident.get('name',''),[l,top,r-l,b-top]))
                if len(out)>128:raise ValueError('Too many protruding native panel frames to certify')
    walk(group,(_transform(group,True),))
    return out
