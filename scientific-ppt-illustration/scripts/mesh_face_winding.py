# SPDX-License-Identifier: MIT
"""Model-space boundary orientation of a simple planar authored face, never a triangulation."""
from math import fsum,hypot,isfinite


def _turn(a,b,c):
    x=(b[0]-a[0])*(c[1]-a[1]);y=(b[1]-a[1])*(c[0]-a[0]);v=x-y
    if isfinite(v) and abs(v)>1e-14*(abs(x)+abs(y)):return 1 if v>0 else -1
    if a[0]==b[0]==c[0] or a[1]==b[1]==c[1]:return 0
    # A sign test, not a geometric tolerance: unreliable cancellation is
    # resolved exactly on the input coordinates, including boundary contact.
    from fractions import Fraction as F
    ax,ay,bx,by,cx,cy=(F(*z.as_integer_ratio()) if hasattr(z,'as_integer_ratio') else F(z) for z in (*a,*b,*c))
    v=(bx-ax)*(cy-ay)-(by-ay)*(cx-ax)
    return (v>0)-(v<0)


def oriented(vertices,normal,pair_budget=None):
    """Keep the old convex/triangle normal; for concavity qualify the ring.

    The spatial Mesh already requires planarity and a noncollinear first
    triple. A plane direction from that triple is not its boundary winding.
    """
    n=len(vertices)
    if n==3:return normal
    k=max(range(3),key=lambda j:abs(normal[j]))
    p=[(a[(k+1)%3],a[(k+2)%3]) for a in vertices]
    s=1 if normal[k]>0 else -1
    # A simple convex boundary turns consistently and traverses its horizontal
    # extent once out and once back. A multiply wound star is not that fast path.
    dx=[1 if b[0]>a[0] else -1 for a,b in zip(p,p[1:]+p[:1]) if b[0]!=a[0]]
    def convex_turn(a,b,c):
        v=_turn(a,b,c)*s
        return v>0 or (v==0 and a!=b and b!=c and all(min(a[j],c[j])<=b[j]<=max(a[j],c[j]) for j in (0,1)))
    if (sum(i!=j for i,j in zip(dx,dx[1:]+dx[:1]))==2
            and all(convex_turn(p[j-1],p[j],p[(j+1)%n]) for j in range(n))):
        return normal
    if n>256:raise ValueError('Complex mesh face exceeds the winding check budget; triangulate in the authoring source')
    if pair_budget is not None:
        pair_budget[0]-=n*(n-3)//2
        if pair_budget[0]<0:raise ValueError('Complex mesh face winding comparison budget exceeded; triangulate in the source')
    if len(set(p))!=n:raise ValueError('Mesh face requires a simple projected boundary without coincident corners')
    edges=list(zip(p,p[1:]+p[:1]))
    for i,(a,b) in enumerate(edges):
        c=p[(i+2)%n]
        if _turn(a,b,c)==0 and not all(min(a[j],c[j])<=b[j]<=max(a[j],c[j]) for j in range(2)):
            raise ValueError('Backtracking mesh boundary cannot define an oriented face')
        for j in range(i+2,n-(i==0)):
            c,d=edges[j]
            if any(max(a[k],b[k])<min(c[k],d[k]) or max(c[k],d[k])<min(a[k],b[k]) for k in range(2)):continue
            if _turn(a,b,c)*_turn(a,b,d)<=0 and _turn(c,d,a)*_turn(c,d,b)<=0:
                raise ValueError('Self-contacting mesh boundary; do not infer a face winding')
    # A translated, uniformly scaled cyclic area vector (sum of cross
    # products). Canonical origin makes cyclic re-indexing numerically stable.
    i=min(range(n),key=lambda j:tuple(vertices[j]))
    ordered=[*vertices[i:],*vertices[:i]];base=ordered[0]
    rel=[tuple(x-y for x,y in zip(v,base)) for v in ordered]
    scale=max(abs(x) for v in rel for x in v)
    rel=[tuple(x/scale for x in v) for v in rel]
    area=[]
    for j in range(3):
        u,v=(j+1)%3,(j+2)%3
        area.append(fsum(a[u]*b[v]-a[v]*b[u] for a,b in zip(rel,rel[1:])))
    length=hypot(*area)
    # At a lexicographically extremal vertex of a *simple* projected
    # ring the turn has its true winding. Certify the sign of the summed
    # area vector rather than trusting severe floating-point cancellation.
    j=min(range(n),key=lambda j:p[j])
    sign=_turn(p[j-1],p[j],p[(j+1)%n])
    if not length or not isfinite(length) or sign*area[k]<=0:raise ValueError('Degenerate or uncertain mesh boundary area')
    return tuple(x/length for x in area)
