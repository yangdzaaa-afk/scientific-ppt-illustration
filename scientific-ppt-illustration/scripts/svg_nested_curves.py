# SPDX-License-Identifier: MIT
"""One-sided topology certificate for nested even-odd Bézier contours.

No curve intersection/repair or sampling-based fill decision. One midpoint
split is used only to tighten control hulls, not to emit approximating edges.
"""
from math import hypot

from svg_clip import transform_commands

_MARGIN = .01  # logical page px; deliberately larger than the local native grid


def _rings(rows):
    rings=[]; chain=None
    for op,*xy in rows:
        if op=='M' and chain is None:
            chain=[]; pos=tuple(xy)
        elif op in ('L','Q','C') and chain is not None:
            points=(pos,*zip(xy[::2],xy[1::2]))
            chain.append(points); pos=points[-1]
        elif op=='Z' and chain:
            rings.append(chain); chain=None
        else:
            raise ValueError('SVG curved aperture requires explicitly closed, nonempty contours')
    if chain is not None or not 2<=len(rings)<=16:
        raise ValueError('SVG curved aperture requires 2..16 explicitly closed contours')
    return rings


def _split(points):
    if len(points)==2:return (points,)
    levels=[points]
    while len(levels[-1])>1:
        p=levels[-1]
        levels.append(tuple(((a[0]+b[0])/2,(a[1]+b[1])/2) for a,b in zip(p,p[1:])))
    return (tuple(row[0] for row in levels),tuple(row[-1] for row in reversed(levels)))


def _certificate(rings):
    from shapely.geometry import MultiPoint, Point, Polygon
    envelopes=[]; signs=[]
    for ring in rings:
        pieces=[part for segment in ring for part in _split(segment)]
        if ring[-1][-1]!=ring[0][0]:pieces.append((ring[-1][-1],ring[0][0]))
        ends=[part[0] for part in pieces]
        if len(set(ends))<3:
            raise ValueError('SVG curved aperture collapses at contour/native precision')
        polygon=Polygon(ends)
        cx,cy=(sum(p[k] for p in ends)/len(ends) for k in (0,1))
        if not polygon.is_valid or not polygon.contains(Point(cx,cy)):
            raise ValueError('SVG curved aperture needs a simple star-shaped chord contour')
        sign=1 if polygon.exterior.is_ccw else -1
        for part in pieces:
            # Each arc stays in one open radial half-plane (positive dot)
            # and rotates strictly in the polygon direction. For a Bézier B,
            # cross(B-c,B') is a nonnegative Bernstein-weighted combination
            # of cross(control-c, successive control difference). Thus each
            # ray meets this arc once at most, not merely at the samples.
            x=(part[0][0]+part[-1][0])/2-cx
            y=(part[0][1]+part[-1][1])/2-cy
            n=hypot(x,y)
            edges=[(b[0]-a[0],b[1]-a[1]) for a,b in zip(part,part[1:]) if a!=b]
            if not n or not edges:raise ValueError('SVG curved aperture has a degenerate segment')
            for px,py in part:
                u,v=px-cx,py-cy; r=hypot(u,v)
                if ((u*x+v*y)<=_MARGIN*n or
                        any(sign*(u*dy-v*dx)<=_MARGIN*r for dx,dy in edges)):
                    raise ValueError('SVG curved aperture radial monotonicity not certified')
        hulls=[MultiPoint(part).convex_hull for part in pieces]
        envelopes.append((MultiPoint([p for part in pieces for p in part]).convex_hull,polygon,hulls))
        signs.append(sign)

    # Certify the complete smaller contour inside the larger chord polygon,
    # away from every swept hull between that polygon and the source curves.
    # The chord-to-curve deformation cannot cross it. An overlapping hull is
    # *not* evidence of a crossing or nesting; inconclusive pairs refuse.
    parents=[set() for ring in rings]
    def contains(a,b):
        _,poly,sweep=envelopes[a]; inner=envelopes[b][0]
        return poly.contains(inner) and all(seg.distance(inner)>_MARGIN for seg in sweep)
    for i,envelope in enumerate(envelopes):
        outer=envelope[0]
        for j in range(i):
            if outer.distance(envelopes[j][0])>_MARGIN:continue
            if contains(i,j):parents[j].add(i)
            elif contains(j,i):parents[i].add(j)
            else:raise ValueError('SVG curved aperture contour separation or nesting not certified')
    if not any(parents):raise ValueError('SVG curved aperture requires a certified nested opening')
    return parents,signs


def resolve_nested_curves(commands,matrix,max_output):
    if len(commands)>min(128,max_output):raise ValueError('SVG curved aperture command budget exceeded')
    a,b,c,d,e,f=matrix
    if any(max(abs(a*x)+abs(c*y)+abs(e),abs(b*x)+abs(d*y)+abs(f))>1e8
           for row in commands for x,y in zip(row[1::2],row[2::2])):
        raise ValueError('SVG curved aperture affine arithmetic exceeds certificate bounds')
    rows=transform_commands(commands,matrix)
    pts=[xy for row in rows for xy in zip(row[1::2],row[2::2])]
    x0,y0=(min(p[k] for p in pts) for k in (0,1))
    if any(max(p[k] for p in pts)-v<.1 for k,v in enumerate((x0,y0))):
        raise ValueError('SVG curved aperture smaller than native path viewport')
    rings=_rings(rows)
    parents,signs=_certificate(rings)
    # Canvas.path rounds all controls relative to the minima over this exact
    # multi-ring shape. Its subsequent EMU viewport map is positive affine.
    native=[[tuple((round((x-x0)*1000)/1000,round((y-y0)*1000)/1000)
                   for x,y in segment) for segment in ring] for ring in rings]
    if _certificate(native)!=(parents,signs):
        raise ValueError('SVG curved aperture nesting/winding changes at native precision')
    depths=[len(p) for p in parents]
    out=[]
    for ring,depth,sign in zip(rings,depths,signs):
        if sign!=(-1)**depth:
            ring=[segment[::-1] for segment in reversed(ring)]
        out.append(['M',*ring[0][0]])
        for segment in ring:
            out.append([{2:'L',3:'Q',4:'C'}[len(segment)],*(v for p in segment[1:] for v in p)])
        out.append(['Z'])
    return out,{'fill_rule':'evenodd','source_rings':len(rings),'implicit_fill_closures':0,
        'holes':sum(n%2 for n in depths),'islands':sum(n%2==0 for n in depths),
        'contour_depths':depths,'representation':'native_curves_nested_evenodd',
        'native_grid_topology_verified':True}
