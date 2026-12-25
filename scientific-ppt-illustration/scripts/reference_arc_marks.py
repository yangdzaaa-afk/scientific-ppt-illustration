# SPDX-License-Identifier: MIT
"""Bounded screen-space arc hints for shaded or attached circular marks.

This is an aid for human/agent review, not an atom counter, palette classifier,
structure recognizer or source of unobserved geometry.
"""
from math import cos, sin, pi, hypot, atan2
from PIL import Image

_DIRECTIONS = tuple((cos(2*pi*i/32),sin(2*pi*i/32)) for i in range(32))


def circular_arc_hints(image, foreground, source_size, regions):
    """Vote along local contrast normals, then verify support around the arc."""
    gray=image.convert("L")
    gray.thumbnail((248,248), Image.Resampling.BILINEAR)
    w,h=gray.size
    result={"status":"ran","exhaustive":False,"candidates":[]}
    if min(w,h)<40:
        return dict(result,status="image_too_small")
    p=gray.tobytes(); occupied=foreground.resize((w,h),Image.Resampling.BOX).tobytes(); edges={}
    for y in range(1,h-1):
        for x in range(1,w-1):
            i=y*w+x;gx=p[i+1]-p[i-1];gy=p[i+w]-p[i-w]
            m=hypot(gx,gy)
            if m>=31:
                edges[i]=(gx/m,gy/m,m,round((atan2(gy,gx)%pi)*8/pi)%8)
    if sum(1 for v in edges.values() if v[2]>65)>w*h*.32:
        return dict(result,status="busy_texture_review_manually")
    if not edges:
        return result
    # Limit every stage by fixed image size, radius range and verification
    # shortlist. Use even 2px center bins so mild pixel-direction noise votes
    # together; exact displayed centers/radii still require source inspection.
    radii=range(4,min(45,round(.23*min(w,h)))+1,2)
    seeds=[]
    voters = sorted(edges.items(),key=lambda item:-item[1][2])[:4600]
    for r in radii:
        votes={}
        for pos,(ex,ey,_,_) in voters:
            y,x=divmod(pos,w)
            for s in (-r,r):
                cx,cy=round((x+s*ex)/2),round((y+s*ey)/2)
                if not (r-2<=2*cx<w-r+2 and r-2<=2*cy<h-r+2):
                    continue
                key=(cx,cy);votes[key]=votes.get(key,0)+1
        # Budgets apply before refinement; this rank is not reported as confidence.
        for (cx,cy),count in sorted(votes.items(),key=lambda kv:-kv[1])[:35]:
            if count>=max(4,.38*r):
                seeds.append((count/(r+4),2*cx,2*cy,r))
    shortlist=[]
    for _,cx,cy,r in sorted(seeds,reverse=True):
        if any(hypot(cx-x,cy-y)<max(3,.27*r) and abs(r-r0)<max(3,.25*r)
               for x,y,r0 in shortlist):
            continue
        shortlist.append((cx,cy,r))
        if len(shortlist)>=75:break
    def support(cx,cy,r):
        # Positive and negative edge polarity are kept separate; random
        # alternating fragments do not provide one supported outline.
        pos=[];neg=[];orient=[]
        inner=[]
        for ux,uy in _DIRECTIONS:
            s=0.;strongest=0.;direction=-1
            for off in (0,-1,1):
                xx,yy=round(cx+(r+off)*ux),round(cy+(r+off)*uy)
                edge=(edges.get(yy*w+xx) if 0<=xx<w and 0<=yy<h else None)
                if edge:
                    v=edge[0]*ux+edge[1]*uy
                    if abs(v)>=.89 and abs(v)*edge[2]>strongest:
                        s=v;strongest=abs(v)*edge[2];direction=edge[3]
            pos.append(s>0);neg.append(s<0);orient.append(direction)
            ix,iy=round(cx+.64*r*ux),round(cy+.64*r*uy)
            inner.append(0<=ix<w and 0<=iy<h and occupied[iy*w+ix]>=100)
        if sum(inner)<24:
            return 0,0
        scores=[(0,0)]
        for bits in (pos,neg):
            bins=[0]*8
            for hit,direction in zip(bits,orient):
                if hit: bins[direction]+=1
            # A box supplies only horizontal and vertical edge normals even
            # where a sampled circle approaches its four straight sides.
            if sum(k>=2 for k in bins)>=5:
                scores.append((sum(bits),sum(sum(bits[j:j+4])>=2 for j in range(0,32,4))))
        return max(scores)
    valid=[]
    for cx,cy,r in shortlist:
        best=(0,0,0,cx,cy,r)
        for dx,dy in ((0,0),(-1,0),(1,0),(0,-1),(0,1)):
            for dr in (0,-1,1):
                if r+dr<4:continue
                n,octants=support(cx+dx,cy+dy,r+dr)
                score=(n,octants,-abs(dx)-abs(dy)-abs(dr),cx+dx,cy+dy,r+dr)
                if score>best:best=score
        n,octants,_,xx,yy,rr=best
        if n>=18 and octants>=6:
            valid.append((n,octants,xx,yy,rr))
    picks=[]
    for n,octants,x,y,r in sorted(valid,reverse=True):
        # Do not claim distinct marks for concentric glare/rim evidence.
        if any(hypot(x-x0,y-y0)<.62*max(r,r0) for _,_,x0,y0,r0 in picks):
            continue
        picks.append((n,octants,x,y,r))
        if len(picks)>=48:break
    W,H=source_size
    for n,octants,x,y,r in picks:
        X,Y=x*W/w,y*H/h
        label=next((name for name,(a,b,c,d) in regions.items() if a<=X<a+c and b<=Y<b+d),None)
        if label is None or label=="shared-band-candidate":continue
        left,top=max(0,round((x-r)*W/w)),max(0,round((y-r)*H/h))
        right,bottom=min(W,round((x+r)*W/w)),min(H,round((y+r)*H/h))
        result["candidates"].append({"region":label,"box_px":[left,top,right-left,bottom-top],
                                    "supported_directions":n,"tested_directions":32,
                                    "supported_octants":octants,"evidence":"partial_circular_contrast_arc"})
    return result
