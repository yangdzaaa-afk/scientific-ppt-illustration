# SPDX-License-Identifier: MIT
"""Screen-space, centered tonal field measured on visible opaque interior pixels, not physical lighting."""
from math import hypot
import numpy as np

def native_position(xy,box):
    """Centered DrawingML circle gradient scales with the half-diagonal, not an ellipse's x/y radii."""
    x0,y0,x1,y1=box;c=np.array([(x0+x1)/2,(y0+y1)/2]);return np.linalg.norm(xy-c,axis=1)/(.5*hypot(x1-x0,y1-y0))

def predict(fill,xy,box):
    if isinstance(fill,str):return np.broadcast_to(bytes_rgb(fill),(len(xy),3))
    if fill.get('path')=='circle':t=native_position(xy,box)
    else:
        a=np.radians(fill.get('angle',0));d=np.array([np.cos(a),np.sin(a)]);x0,y0,x1,y1=box
        corners=np.array([[x,y] for x in (x0,x1) for y in (y0,y1)])@d;t=(xy@d-corners.min())/(corners.max()-corners.min())
    st=fill['stops'];ts=[v[0]/100 for v in st];rgb=np.array([bytes_rgb(v[1]) for v in st])
    return np.column_stack([np.interp(t,ts,rgb[:,j]) for j in range(3)])

def bytes_rgb(s):return np.array(tuple(bytes.fromhex(s.lstrip('#'))),dtype=float)

def unresolved_detail(xy,colors,predicted,box):
    """A smooth average does not explain a spatially coherent unregistered mark."""
    if not len(xy):return True
    err=np.max(np.abs(np.asarray(colors,dtype=float)-predicted),axis=1)
    if float(np.quantile(err,.985))>18:return True
    x0,y0,x1,y1=box;coords=(np.asarray(xy)-[x0,y0])*12/[x1-x0,y1-y0]
    for offset in (0.,.5):
        cells=np.clip(np.floor(coords+offset).astype(int),0,12);key=cells[:,0]+13*cells[:,1]
        counts=np.bincount(key,minlength=169);bad=np.bincount(key[err>22],minlength=169)
        if np.any((bad>=4)&(bad>=.40*counts)):return True
    return False

def fit(xy,colors,box,alternatives):
    """Reserve whole angular wedges; only a strong repeatable smooth radial profile may replace the old paint."""
    if len(xy)<240:return None
    if len(xy)>12000:
        keep=np.linspace(0,len(xy)-1,12000,dtype=int);xy=xy[keep];colors=colors[keep]
    xy=np.asarray(xy,dtype=float);colors=np.asarray(colors,dtype=float)
    x0,y0,x1,y1=box;w=x1-x0;h=y1-y0
    if min(w,h)<22 or max(w,h)>1.85*min(w,h):return None
    cx,cy=(x0+x1)/2,(y0+y1)/2;local=xy-[cx,cy]
    radius=max(w,h)/2;u=np.linalg.norm(local,axis=1)/radius
    sec=(np.floor((np.arctan2(local[:,1],local[:,0])+np.pi)*8/np.pi).astype(int)%16)
    val=sec%4==1;tr=~val
    if val.sum()<65 or tr.sum()<160 or len(np.unique(sec[tr]))<7 or len(np.unique(sec[val]))<3:return None
    parents=[]
    # Smaller first bin near the center would be dominated by a handful of pixels.
    bounds=np.array([0,.16,.27,.38,.49,.60,.70,.79,.87,.94,1.03])
    for lo,hi in zip(bounds,bounds[1:]):
        band=tr&(u>=lo)&(u<hi)
        if band.sum()<6 or len(np.unique(sec[band]))<2:continue
        parents.append((float(np.median(u[band])),np.median(colors[band],axis=0)))
    if len(parents)<8:return None
    ts=np.array([x for x,_ in parents]);ink=np.array([y for _,y in parents])
    if ts[0]>.14 or ts[-1]<.86 or np.max(np.diff(ts))>.18:return None
    # Screen-space tone, not a ring chart, annular label or post-hoc highlight.
    end=ink[-1]-ink[0];span=np.abs(end).mean();changes=np.diff(ink,axis=0)
    if span<13 or (changes*np.sign(end)<-3).any():return None
    steps=np.abs(changes).mean(axis=1)
    if (steps>1).sum()<5 or steps.max()>max(9,.43*span):return None
    # Retain the observed endpoint tones in the unsampled center/rim; do not extrapolate a white glint or dark edge.
    fraction=radius/(.5*hypot(w,h));hexv=lambda c:''.join(f'{int(v):02X}' for v in np.clip(np.rint(c),0,255))
    stops=[[0,hexv(ink[0]),100],*[[round(float(t*fraction*100),5),hexv(c),100] for t,c in parents],[100,hexv(ink[-1]),100]]
    fill={'path':'circle','focus':[.5,.5],'stops':stops}
    pred=predict(fill,xy,box);err=np.abs(pred[val]-colors[val]);mae=float(err.mean())
    # Compare to the *actual* candidate paint, constants and an unrestricted affine RGB plane; directional fields must not become spheres.
    alt=[float(np.abs(predict(p,xy[val],box)-colors[val]).mean()) for p in alternatives]
    A=np.column_stack((local/radius,np.ones(len(local))));coeff=np.linalg.lstsq(A[tr],colors[tr],rcond=None)[0]
    competitors=min(*alt,float(np.abs(colors[val]-np.median(colors[tr],axis=0)).mean()),float(np.abs(A[val]@coeff-colors[val]).mean()))
    if mae>6 or np.quantile(err.max(axis=1),.90)>12 or mae+2.5>competitors or mae>.66*competitors:return None
    if unresolved_detail(xy,colors,pred,box):return None
    for sector in np.unique(sec[val]):
        d=sec==sector
        if d.sum()<12 or np.abs(colors[d]-pred[d]).mean()>8:return None
    return fill,{'kind':'centered_screen_radial','training_pixels':int(tr.sum()),'heldout_pixels':int(val.sum()),
        'heldout_sectors':len(np.unique(sec[val])),'radial_stations':len(parents),'observed_radius_interval':[round(ts[0],4),round(ts[-1],4)],
        'heldout_rgb_mae':round(mae,3),'best_competing_mae':round(competitors,3),
        'heldout_p90_max_channel':round(float(np.quantile(err.max(axis=1),.90)),3),
        'scope':'Visible opaque screen-space tone only. No physical light, depth, hidden texture or automatic gloss inferred; endpoints clamp to measured tones.'}
