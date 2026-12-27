# SPDX-License-Identifier: MIT
"""A single measured oblique RGB ramp on a reviewed projected face, not relighting."""
import numpy as np
from reference_radial_tone import predict, unresolved_detail


def fit(xy, rgb, box):
    """Require independent 2D patches to support the same single smooth axis.

    Caller withholds the ordinary outer validation set. Estimate direction in
    page coordinates (DrawingML lin scaled=0); don't infer surface normals.
    """
    if len(xy)<240:
        return None
    x0,y0,x1,y1=box
    size=np.array([x1-x0,y1-y0]);origin=np.array([x0,y0])
    if min(size)<18:
        return None
    points=(xy-origin)/max(size)
    # Reserve spatial patches, not just neighboring/dithered pixels.
    bins=np.clip(np.floor((xy-origin)/size*5).astype(int),0,4)
    check=(bins[:,0]+2*bins[:,1])%3==0
    def infer(train):
        p,c=points[train],rgb[train]
        if len(p)<64:
            return None
        # Different channels may change slope at different stops. Local planes
        # within well-supported patches measure the direction, not a single
        # global plane across occluders and a multistop color field.
        patches=bins[train];slopes=[]
        for key in np.unique(patches[:,0]+5*patches[:,1]):
            keep=patches[:,0]+5*patches[:,1]==key
            if keep.sum()<12:
                continue
            pp,cc=p[keep],c[keep];centered=pp-pp.mean(axis=0)
            dims=np.linalg.svd(centered,compute_uv=False)
            if dims[0]<1e-6 or dims[1]<.15*dims[0]:
                continue
            slopes.append(np.linalg.lstsq(centered,cc-cc.mean(axis=0),rcond=None)[0])
        if len(slopes)<4:
            return None
        u,s,_=np.linalg.svd(np.concatenate(slopes,axis=1),full_matrices=False)
        if s[0]<20*np.sqrt(len(slopes)) or s[1]>.10*s[0]:
            return None
        return float(np.degrees(np.arctan2(u[1,0],u[0,0]))%180)
    angle,other=infer(~check),infer(check)
    if angle is None or other is None or abs((angle-other+90)%180-90)>3:
        return None
    # Ordinary horizontal/vertical/diagonal ramps keep their existing output.
    if abs((angle+22.5)%45-22.5)<4:
        return None
    direction=np.array([np.cos(np.radians(angle)),np.sin(np.radians(angle))])
    corners=np.array([[x,y] for x in (x0,x1) for y in (y0,y1)])@direction
    t=(xy@direction-corners.min())/np.ptp(corners)
    def profile(tr):
        lo,hi=np.quantile(t[tr],[.005,.995])
        if hi-lo<.44:
            return None
        # Never extend a guessed bright/dark endpoint into an occluded corner.
        # Outside the observed interval, hold the nearest measured tone.
        ts=np.linspace(lo,hi,10)
        # Fit only 10 smooth, piecewise-linear native color stops, held constant
        # outside the measured interval. No overshoot or extrapolated highlights.
        eye=np.eye(len(ts))
        basis=np.stack([np.interp(t[tr],ts,r) for r in eye],axis=1)
        ink,_,rank,_=np.linalg.lstsq(basis,rgb[tr],rcond=None)
        if rank!=len(ts):
            return None
        ink=np.clip(ink,rgb[tr].min(axis=0),rgb[tr].max(axis=0))
        delta=ink[-1]-ink[0];change=np.diff(ink,axis=0)
        if np.abs(delta).mean()<23 or (change*np.sign(delta)<-2).any():
            return None
        # A hard boundary, stripe or discrete material class is not a smooth ramp.
        step=np.abs(change).mean(axis=1)
        if (step>1).sum()<5 or step.max()>max(9,.38*np.abs(delta).mean()):
            return None
        hexes=[''.join(f'{int(v):02X}' for v in np.rint(c)) for c in ink]
        mid=[[round(float(z)*100,4),c,100] for z,c in zip(ts,hexes)]
        if not 0<mid[0][0]<mid[-1][0]<100:
            return None
        return {'angle':round(angle,4),'stops':[[0,hexes[0],100],*mid,[100,hexes[-1],100]]},(lo,hi)
    selection=profile(~check)
    if selection is None:
        return None
    fill,_=selection
    prediction=predict(fill,xy,box);e=np.abs(prediction[check]-rgb[check])
    if e.mean()>3 or np.quantile(e.max(axis=1),.9)>7 or unresolved_detail(xy,rgb,prediction,box):
        return None
    # The field and axis have passed spatial validation. Fit the same profile
    # on all *inner* samples so a held-out corner isn't treated as unseen.
    # Caller still tests the independent outer holdout and every visible pixel.
    selected=profile(np.ones(len(t),dtype=bool))
    if selected is None:
        return None
    fill,(lo,hi)=selected
    return fill,{'model':'single_oblique_rgb_ramp','angle_deg_page':fill['angle'],'patch_angle_difference_deg':round(abs((angle-other+90)%180-90),3),
                 'spatial_holdout_mae':round(float(e.mean()),3),'observed_interval':[round(float(lo),4),round(float(hi),4)]}


def verify_visible_interior(fill,idx,xs,ys,sx,sy,image,box):
    """Even one substantial residual inside a registered face blocks a *new*
    oblique fit. Include all visible interior pixels, not just fitting samples.
    """
    for start in range(0,len(idx),8192):
        keep=idx[start:start+8192]
        x,y=xs[keep],ys[keep]
        px=np.column_stack(((x+.5)/sx,(y+.5)/sy))
        if np.max(np.abs(predict(fill,px,box)-image[y,x].astype(float)))>18:
            return False
    return True
