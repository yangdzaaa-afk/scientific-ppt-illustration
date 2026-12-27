# SPDX-License-Identifier: MIT
"""One-sided separation certificate for isolated solid SVG paints.

Control points bound the ENTIRE closed Bezier fill in every projection, not
just its boundary samples. Failure to find a positive gap proves nothing.
"""
from math import hypot, isfinite

def paint_envelope(part, context, ledger):
    from svg_clip import bounds
    cmd=context['commands']; a,b,c,d,e,f=context['matrix']
    if part['type']!='svg_path' or len(cmd)>128 or sum(r[0]=='M' for r in cmd)!=1:
        return None
    local=[r[i:i+2] for r in cmd for i in range(1,len(r),2)]
    tag=part['metadata']['source_tag']; arc='A' in part['geometry']['d'].upper()
    # Do not certify an original SVG A segment by looking only at its native
    # cubic approximation. For basic ellipse/circle and rounded rectangle the
    # local bounding rectangle is known from the canonical primitive. Include
    # its exact ellipse support (or rectangle enclosure) in EVERY projection.
    if arc and tag not in ('ellipse','circle','rect'):
        return None
    primitive=None
    if arc:
        x,y,X,Y=bounds(cmd)
        primitive=(tag,(X-x)/2,(Y-y)/2,(x+X)/2,(y+Y)/2)
        checked=local+[(x,y),(X,Y),(x,Y),(X,y)]
    else:checked=local
    # Keep all affine arithmetic comfortably below the .01 native-grid guard,
    # including inputs with large opposite terms that would cancel on page.
    if any(max(abs(a*x)+abs(c*y)+abs(e),abs(b*x)+abs(d*y)+abs(f))>1e8 for x,y in checked):
        return None
    ledger.charge('work_vertices',len(checked),ledger.options.max_work_vertices)
    points=[(a*x+c*y+e,b*x+d*y+f) for x,y in local]
    return points,context['matrix'],primitive


def disjoint(left,right,center_direction,ledger):
    if not left or not right:return False
    # These are proposed witnesses, NOT a polygonized curve. The same strict
    # check on every control and original primitive follows for any direction.
    # Local x/y normals cover transformed parallel strips; center separation
    # and diagonals help oblique neighboring apertures in distinct frames.
    axes=[center_direction,(1,1),(1,-1)]
    for _,(a,b,c,d,e,f),_ in (left,right):
        axes.extend(((-b,a),(-d,c)))
    def interval(envelope,u,v):
        pts,(a,b,c,d,e,f),primitive=envelope
        vals=[u*x+v*y for x,y in pts]
        if primitive:
            tag,rx,ry,cx,cy=primitive
            A,B=u*a+v*b,u*c+v*d
            center=u*(a*cx+c*cy+e)+v*(b*cx+d*cy+f)
            radius=(abs(rx*A)+abs(ry*B)) if tag=='rect' else hypot(rx*A,ry*B)
            vals.extend((center-radius,center+radius))
        return min(vals),max(vals)
    guard=max(.01,2*ledger.options.min_feature)
    for u,v in axes:
        n=hypot(u,v)
        if n==0 or not isfinite(n):continue
        ledger.charge('work_vertices',len(left[0])+len(right[0]),ledger.options.max_work_vertices)
        u,v=u/n,v/n
        lo,hi=interval(left,u,v);low,high=interval(right,u,v)
        if max(low-hi,lo-high)>guard:return True
    return False
