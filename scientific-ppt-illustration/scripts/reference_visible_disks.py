# SPDX-License-Identifier: MIT
"""Keep the *visible* ink of reviewed opaque flat disk projections. Never expose a modeled rear disk."""
from math import hypot


def requested(text):
    """Narrow explicit no-completion policy, not every request mentioning a disk."""
    import re
    text=re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"','',text)
    return bool(re.search(r'颗粒|粒子|微球|圆片|圆盘|beads?|dis[ck]s?|particles?',text,re.I) and
                re.search(r'(?:不要|不能|不得|勿|不)(?:再|擅自)?(?:露出|补画|补全|填补|补出|补).{0,10}(?:遮挡|挡住|隐藏|未见|没显示|未显示|看不见)|(?:只|仅)(?:保留|画|绘制|重建|复刻).{0,7}可见(?:部分|区域|轮廓|片段)|(?:do not|don.t|never) (?:reveal|complete|infer|reconstruct) (?:the )?(?:hidden|occluded|unseen)|visible[- ]only (?:dis[ck]s?|particles?|beads?)',text,re.I))


def reject_known_full_disks(spec,text):
    # This guard recognizes our own prior full-disk plan, not arbitrary hidden
    # material in agent-authored geometry. Never mistake metadata for a general proof.
    scene=spec.get('scene_ir');meta=scene.get('metadata') if isinstance(scene,dict) else None
    if (requested(text) and isinstance(meta,dict) and meta.get('behind_front') and
            meta.get('scope')=='Inferred 2D circles and overlap only. Hidden arcs are hypotheses. No physical identity.'):
        raise ValueError('This overlapping disk-layers plan contains inferred hidden arcs; review disk-layers --visible-only or supply actual visible paths')


def visible_order(image, disks):
    """Flat overlap ownership from pigment pixels exclusive to exactly two disks, not a contrast threshold on rim normals."""
    from graphlib import TopologicalSorter,CycleError
    import numpy as np

    a=np.asarray(image).astype('int16');h,w=a.shape[:2];ys,xs=np.ogrid[:h,:w]
    cover=np.zeros((h,w),np.uint8);pad=2.25
    def local(i,j=None):
        def box(k):
            x,y,r=disks[k];rr=r+pad
            return int(max(0,x-rr)),int(max(0,y-rr)),min(w,int(x+rr)+1),min(h,int(y+rr)+1)
        l,t,r,b=box(i)
        if j is not None:
            L,T,R,B=box(j);l,t,r,b=max(l,L),max(t,T),min(r,R),min(b,B)
        return slice(t,b),slice(l,r)
    def inside(i,sl,d):
        x,y,r=disks[i];t,l=sl
        return (xs[:,l]+.5-x)**2+(ys[t]+.5-y)**2<=(r+d)**2
    for i in range(len(disks)):
        sl=local(i);cover[sl]+=inside(i,sl,pad)
    colors=[]
    for i in range(len(disks)):
        sl=local(i);sample=a[sl][inside(i,sl,-pad)&(cover[sl]==1)]
        if len(sample)<48:raise ValueError('Each disk needs its own unambiguous exposed flat color patch')
        c=np.rint(np.median(sample,axis=0)).astype('int16');err=np.max(np.abs(sample-c),axis=1)
        if np.max(255-c)<40 or np.quantile(err,.95)>2 or err.max()>12:
            raise ValueError('Exclusive disk patch is not uniformly painted; do not flatten shading or mixed ink')
        colors.append(c)
    key=lambda c:bytes(c.tolist()).hex().upper()
    order=TopologicalSorter();relations=[];checks=[]
    for i,(x,y,r) in enumerate(disks):
        order.add(i)
        for j,(u,v,s) in enumerate(disks[:i]):
            if hypot(x-u,y-v)>=r+s:continue
            sl=local(i,j);p=a[sl][inside(i,sl,-pad)&inside(j,sl,-pad)&(cover[sl]==2)]
            if len(p)<4:raise ValueError('No independent flat overlap evidence; leave contact or multi-way junction unresolved')
            wins=[k for k in (i,j) if np.max(np.abs(p-colors[k]))<=12]
            if len(wins)!=1:raise ValueError('Ambiguous overlap or unexpected paint; foreground ownership unresolved')
            front=wins[0];back=j if front==i else i
            order.add(front,back);relations.append([back,front])
            checks.append({'behind':f'Disk{back+1}','in_front':f'Disk{front+1}',
                           'exclusive_pair_pixels':len(p),'visible_color':key(colors[front])})
    try:sequence=list(order.static_order())
    except CycleError as exc:raise ValueError('Conflicting flat overlap ownership') from exc
    return sequence,relations,list(map(key,colors)),checks


def clip_visible(image, alpha, objects):
    import numpy as np
    from scipy.ndimage import distance_transform_edt
    from contour_geometry import annular_sector_path
    from path_regions import fill_path,prepare_native,region_boolean

    a=np.asarray(image).astype('int16');h,w=a.shape[:2];ys,xs=np.ogrid[:h,:w]
    # A compact ID map tests the EXACT candidate order, not just the global ink silhouette.
    owners=np.full((h,w),-1,np.int16);centers=[];colors=[]
    for i,obj in enumerate(objects):
        geom=obj['geometry'];xx,yy=geom['x'],geom['y'];r=geom['width']/2;x,y=xx+r,yy+r
        fill=obj['style']['fill']
        if not isinstance(fill,str):raise ValueError('Visible-only disk paths currently require uniform opaque paint, not a gradient')
        c=list(bytes.fromhex(fill));colors.append(c);centers.append((x,y,r))
        mask=(xs+.5-x)**2+(ys+.5-y)**2<=r*r;owners[mask]=i
    if alpha is not None and np.any((alpha!=255)&(owners>=0)):
        # Source edge AA can be transparent on an otherwise opaque disk. A literal
        # visible-paint path is conservative; never convert that material to opaque.
        raise ValueError('Visible-only disk paths require opaque source pixels')
    def within_distance(expected, actual):
        if not actual.any() or not expected.any():return False
        return not np.any(distance_transform_edt(~actual)[expected]>2.25)
    # Same-colored distant disks are allowed. Aggregate all masks of a pigment.
    # Color ownership and paper are checked bidirectionally, including hidden-side
    # residuals, but AA boundaries are uncertain within ~2 original pixels.
    if any(max(255-k for k in c)<40 for c in colors):raise ValueError('Insufficient disk/paper contrast')
    pigments=np.array([*colors,[255,255,255]],dtype=np.int16);pred=pigments[owners]
    margin=np.zeros((h,w),bool)
    for i in range(len(objects)):
        m=owners==i
        if not m.any():raise ValueError('No verified visible surface')
        margin|=m & (distance_transform_edt(m)<=2.25)
    outside=owners<0
    margin|=outside & (distance_transform_edt(outside)<=2.25)
    if np.any(np.max(abs(a-pred),axis=2)[~margin]>12):
        raise ValueError('Unexplained ink or modulation inside otherwise flat visible faces')
    for c in np.unique(pigments,axis=0):
        distance=abs(a-c).max(axis=2);claim=(pred==c).all(axis=2)
        # AA fringe can be close to (but not equal to) a third pigment. Near-color
        # supports a fitted edge; only a core-color match can demand a new region.
        if not within_distance(claim,distance<=12) or not within_distance(distance<=2,claim):
            raise ValueError('Visible pigment/outline is not explained by observed disk order')
    outlines={}
    def region(i):
        if i not in outlines:
            x,y,r=centers[i];cmd=annular_sector_path(x,y,r,0)
            # Round-off at sin(2pi) must not create a near-zero closing segment.
            cmd[-2]=(*cmd[-2][:-2],*cmd[0][1:]);outlines[i]=fill_path(cmd,tolerance=.08)
        return outlines[i]
    output=[];cuts=[]
    for i,(node,(x,y,r)) in enumerate(zip(objects,centers)):
        above=[j for j in range(i+1,len(objects)) if hypot(x-centers[j][0],y-centers[j][1])<r+centers[j][2]]
        if not above:output.append(node);continue
        mask=region(i)
        for j in above:mask=region_boolean('difference',mask,region(j))
        if mask.is_empty:raise ValueError('No representable visible remainder')
        clipped=prepare_native(mask,max_path_commands=4096)
        output.append({**node,'type':'path','geometry':{'commands':clipped.commands}})
        cuts.append({'id':node['id'],'foreground_cutters':[objects[j]['id'] for j in above],
                     'visible_path_commands':len(clipped.commands),'visible_area_px2':round(clipped.area_before,3)})
    return output,{'mode':'visible_flat_paint','clipped':cuts,'boundary':'Rear native paths end at observed foreground boundaries. Moving foreground exposes paper, not inferred covered material. No physical depth/identity; edge tolerance 2.25 source pixels.'}
