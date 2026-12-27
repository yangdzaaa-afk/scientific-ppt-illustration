# SPDX-License-Identifier: MIT
"""Match native paint to visible interiors of explicitly reviewed projected faces.

This is not segmentation, depth recovery or texture synthesis. Only literal
opaque convex polygons, rectangles and ellipses in declared back-to-front order are supported. The
samples and model fits are diagnostics, not a claim about scientific identity.
"""
from copy import deepcopy
from math import cos, isfinite, radians, sin
import re

from PIL import Image, ImageDraw

MODE = "visible_opaque_faces"
MAX_FACES = 700
MAX_SIDE = 1400
RGB = re.compile(r"^#?[0-9a-f]{6}$", re.I)


def _number(x):
    return type(x) in (float,int) and isfinite(x)


def _rgb(s):
    if not isinstance(s,str) or not RGB.fullmatch(s):
        raise ValueError("Face paint requires literal RGB, not theme, texture or transparency")
    s=s.lstrip('#')
    return [int(s[k:k+2],16) for k in (0,2,4)]


def _faces(scene, policy):
    """Limit the geometry whose occlusion and shape-local color fields we model."""
    w,h=(scene['page'][x] for x in ('width','height'))
    if not all(_number(x) and 90<=x<=5040 for x in (w,h)) or scene.get('connections') or scene.get('parameters'):
        raise ValueError('Face paint needs a literal finite page and static reviewed polygons; no connectors/parameters')
    found=[]; node_count=0
    def visit(nodes, inherited, flat, inherited_look, depth):
        nonlocal node_count
        if depth>16:raise ValueError('Face paint nesting budget exceeded')
        for node in nodes:
            node_count+=1
            if node_count>2000:raise ValueError('Face paint node budget exceeded')
            if any(node.get(k) for k in ('transform','native3d','layout')):
                raise ValueError('Face paint needs page-space geometry; transformed/layout/3D objects need explicit paint')
            st={**inherited,**node.get('style',{})}
            look=node.get('metadata',{}).get('reference_look',inherited_look)
            is_flat=flat or look in ('flat','line_art')
            if node['type']=='group':
                visit(node['children'],st,is_flat,look,depth+1);continue
            geom=node.get('geometry',{});cmd=geom.get('commands')
            bounded=node['type'] in ('rect','ellipse')
            if bounded:
                if set(geom)!={'x','y','width','height'} or not all(_number(v) for v in geom.values()):
                    raise ValueError('Measured rect/ellipse faces need a literal x/y/width/height frame')
                x,y,bw,bh=(geom[k] for k in ('x','y','width','height'))
                if bw<=0 or bh<=0:raise ValueError('Measured rect/ellipse frame must have positive extent')
                cmd=[['M',x,y],['L',x+bw,y],['L',x+bw,y+bh],['L',x,y+bh],['Z']]
            if ((not bounded and (node['type']!='path' or set(geom)!={'commands'})) or not isinstance(cmd,list)
                    or not 4<=len(cmd)<=34 or cmd[-1]!=['Z'] or st.get('stroke') is not None):
                raise ValueError('Face paint only supports opaque unoutlined convex paths, rectangles or ellipses in groups; keep other scenes explicit')
            pts=[]
            for i,row in enumerate(cmd[:-1]):
                if not (isinstance(row,list) and len(row)==3 and row[0]==('L' if i else 'M')
                        and all(_number(x) for x in row[1:]) and 0<=row[1]<=w and 0<=row[2]<=h):
                    raise ValueError('Face paint needs literal M/L/Z polygon coordinates inside its page')
                pts.append(tuple(row[1:]))
            # Every edge of a strictly ordered convex perimeter bounds the
            # remaining vertices on the same side. This also excludes stars.
            side=0
            if len(set(pts))!=len(pts):raise ValueError('Duplicate vertices in face paint contour')
            for i,(x,y) in enumerate(pts):
                u,v=pts[(i+1)%len(pts)]
                for a,b in pts:
                    z=(u-x)*(b-y)-(v-y)*(a-x)
                    if abs(z)<1e-8:continue
                    sign=1 if z>0 else -1
                    if side and side!=sign:raise ValueError('Face paint needs a convex perimeter with no crossings')
                    side=sign
            if not side:raise ValueError('Face paint needs a nondegenerate polygon')
            fill=st.get('fill','A8BBC6')
            if isinstance(fill,dict):
                stops=fill.get('stops')
                centered=(node['type']=='ellipse' and set(fill)=={'stops','focus','path'} and fill['path']=='circle' and fill['focus']==[.5,.5])
                if ((not centered and set(fill)-{'angle','stops'}) or not _number(fill.get('angle',0)) or not isinstance(stops,list)
                        or not 2<=len(stops)<=32):
                    raise ValueError('Face paint requires solid/linear paint, or a centered native circle field on an ellipse')
                previous=-1
                for stop in stops:
                    if (not isinstance(stop,list) or len(stop)!=3 or not _number(stop[0])
                            or not previous<stop[0]<=100 or stop[0]<0 or stop[2]!=100):
                        raise ValueError('Face paint needs strictly ordered opaque gradient stops')
                    _rgb(stop[1]);previous=stop[0]
            else:_rgb(fill)
            found.append((node,pts,fill,is_flat or look not in ('light_shading','shaded')))
            if len(found)>MAX_FACES:raise ValueError('Face paint polygon budget exceeded')
    visit(scene['objects'],scene.get('style',{}),policy['plain_native_guard'],policy.get('source_look','unreviewed'),0)
    if not found:raise ValueError('No reviewed polygon faces')
    return found


def declaration(spec, policy):
    if (spec.get('face_paint')!=MODE or spec['delivery_mode']!='Native' or policy['mode']!='preserve'
            or spec.get('portable_spheres')):
        raise ValueError('face_paint must be visible_opaque_faces on a Native preservation plan')
    return {'mode':MODE,'declared_faces':len(_faces(spec['scene_ir'],policy)),
            'boundary':'Sample registered visible opaque faces only; shape, depth and physical material are not recovered.'}


def resolve(source, scene, region, policy):
    try:
        import numpy as np
    except ImportError as error:
        raise ValueError('Source-sampled face paint requires NumPy; ordinary explicit plans do not') from error
    resolved=deepcopy(scene)
    faces=_faces(resolved,policy)
    rw,rh=region[2:];factor=min(1.,MAX_SIDE/max(rw,rh))
    size=(max(1,round(rw*factor)),max(1,round(rh*factor)))
    with Image.open(source)as raw:
        if raw.width*raw.height>16_777_216:raise ValueError('Source face paint exceeds the 16M source-pixel budget')
        l,t=region[:2]
        # Straight alpha assets are measured on the same white paper as the
        # reference review. Never read outside the bound source crop.
        rgba=raw.convert('RGBA');alpha=None
        has_alpha='A' in raw.getbands() or 'transparency' in raw.info
        # Additional free-angle fitting only on an opaque crop at its original
        # resolution: downsampling/compositing can conceal small material marks.
        oblique_source=factor==1 and (not has_alpha or rgba.getchannel('A').crop((l,t,l+rw,t+rh)).getextrema()==(255,255))
        if any(f[0]['type'] in ('rect','ellipse') for f in faces) and has_alpha:
            source_alpha=rgba.getchannel('A')
            if source_alpha.getextrema()[0]<255:
                # Separate binary evidence, before white compositing or downsampling: even an
                # almost-opaque interior pixel is not a statement that the source shape is opaque.
                opaque=source_alpha.point([0]*255+[255]);alpha=np.asarray(opaque.resize(size,Image.Resampling.BOX,box=(l,t,l+rw,t+rh)))
        img=rgba.resize(size,Image.Resampling.BOX,box=(l,t,l+rw,t+rh))
        image=np.asarray(Image.alpha_composite(Image.new('RGBA',size,'white'),img).convert('RGB'))
    if min(size)<4:raise ValueError('Face paint region is too small for interior samples')
    sw,sh=scene['page']['width'],scene['page']['height'];sx,sy=size[0]/sw,size[1]/sh
    labels=Image.new('I',size,0);draw=ImageDraw.Draw(labels)
    for i,(shape,pts,_,_) in enumerate(faces,1):
        if shape['type']=='ellipse':draw.ellipse((pts[0][0]*sx,pts[0][1]*sy,pts[2][0]*sx,pts[2][1]*sy),fill=i)
        else:draw.polygon([(x*sx,y*sy) for x,y in pts],fill=i)
    labels=np.asarray(labels)
    c=labels[1:-1,1:-1];inside=c!=0
    for y in range(3):
        for x in range(3):
            if (x,y)!=(1,1):inside &= c==labels[y:y+size[1]-2,x:x+size[0]-2]
    ys,xs=np.nonzero(inside);xs+=1;ys+=1
    owners=labels[ys,xs];order=np.argsort(owners,kind='stable')
    ends=np.cumsum(np.bincount(owners,minlength=len(faces)+1))
    # An otherwise dark face largely covering well-established paper is a
    # registration problem, not proof that its material is white.
    border=np.concatenate([image[0],image[-1],image[:,0],image[:,-1]]).astype(float)
    paper=np.median(border,axis=0)
    uniform_border=np.mean(np.max(np.abs(border-paper),axis=1)<=5)>.9
    report=[]
    for i,(node,pts,old,flat) in enumerate(faces,1):
        idx=order[ends[i-1]:ends[i]]
        row={'id':node['id'],'interior_pixels':len(idx),'decision':'kept'};report.append(row)
        if len(idx)<18:
            row['reason']='hidden_or_insufficient_interior';continue
        if alpha is not None and np.any(alpha[ys[idx],xs[idx]]!=255):
            raise ValueError('Nonopaque source pixels inside a registered visible face: review transparency explicitly instead of fitting opaque paint on white')
        all_idx=idx
        if len(idx)>2400:idx=idx[np.linspace(0,len(idx)-1,2400,dtype=int)]
        x,y=xs[idx],ys[idx];px=np.c_[(x+.5)/sx,(y+.5)/sy]
        colors=image[y,x].astype(float)
        val=((x+2*y)%5)==0;tr=~val
        if val.sum()<5 or tr.sum()<12:
            row['reason']='insufficient_validation_samples';continue
        p=np.asarray(pts);lo,hi=p.min(0),p.max(0)
        corner=np.array([[a,b] for a in (lo[0],hi[0]) for b in (lo[1],hi[1])])
        def position(angle):
            d=np.asarray([cos(radians(angle)),sin(radians(angle))])
            v=corner@d
            return (px@d-v.min())/(v.max()-v.min())
        def interpolate(ts,colors,t):
            return np.stack([np.interp(t,ts,colors[:,j]) for j in range(3)],axis=1)
        def err(v):return float(np.abs(v[val]-colors[val]).mean())
        def hexcolor(v):return ''.join('%02X'%int(x) for x in np.clip(np.rint(v),0,255))
        if isinstance(old,dict) and old.get('path')=='circle':
            from reference_radial_tone import predict
            old_values=predict(old,px,(*lo,*hi))
        elif isinstance(old,dict):
            old_values=interpolate([s[0]/100 for s in old['stops']],np.array([_rgb(s[1])for s in old['stops']]),position(old.get('angle',0)))
        else:old_values=np.broadcast_to(_rgb(old),colors.shape)
        if (uniform_border and np.median(np.max(np.abs(old_values-paper),axis=1))>32
                and np.mean(np.max(np.abs(colors-paper),axis=1)<=5)>.18):
            row['reason']='possible_paper_or_geometry_mismatch';continue
        initial=err(old_values);median=np.median(colors[tr],axis=0)
        best=err(np.broadcast_to(median,colors.shape));fill=hexcolor(median);kind='solid'
        if not flat and len(idx)>=72:
            for angle in (0,45,90,135):
                t=position(angle)
                bins=np.array_split(np.flatnonzero(tr)[np.argsort(t[tr],kind='stable')],7)
                ts=np.array([np.median(t[b]) for b in bins]);cs=np.array([np.median(colors[b],axis=0)for b in bins])
                keep=np.r_[True,np.diff(ts)>.01];ts=ts[keep];cs=cs[keep]
                if len(ts)<4 or ts[-1]-ts[0]<.55:continue
                e=err(interpolate(ts,cs,t))
                if e<best-max(2.5,.17*best):
                    middle=[[round(float(a*100),4),hexcolor(v),100]for a,v in zip(ts,cs)if 1e-5<a<1-1e-5]
                    best,kind=e,'linear'
                    fill={'angle':angle,'stops':[[0,hexcolor(cs[0]),100],*middle,[100,hexcolor(cs[-1]),100]]}
        radial_record=None
        if not flat and node['type']=='ellipse':
            from reference_radial_tone import fit,predict
            radial=fit(px[tr],colors[tr],(*lo,*hi),(old,fill))  # keep the original outer validation pixels untouched
            if radial is not None:
                candidate,evidence=radial;err_radial=err(predict(candidate,px,(*lo,*hi)))
                if err_radial+1<best:best,kind,fill,radial_record=err_radial,'centered_radial',candidate,evidence
        oblique_record=None
        if not flat and oblique_source and min(best,initial)>2.5:
            from reference_oblique_tone import fit,verify_visible_interior
            from reference_radial_tone import predict
            measured=fit(px[tr],colors[tr],(*lo,*hi))
            if measured is not None:
                candidate,evidence=measured
                measured_rgb=predict(candidate,px[val],(*lo,*hi));e=float(np.abs(measured_rgb-colors[val]).mean())
                if (e<=3 and e+2.5<min(best,initial) and e<.70*min(best,initial)
                        and verify_visible_interior(candidate,all_idx,xs,ys,sx,sy,image,(*lo,*hi))):
                    best,kind,fill,oblique_record=e,'linear',candidate,evidence
                    radial_record=None
        row.update(samples=len(idx),before_sample_mae=round(initial,3),candidate_sample_mae=round(best,3))
        if node['type']=='ellipse':
            from reference_radial_tone import predict,unresolved_detail
            # The polygon route predates this option; for newly admitted ellipses, never silently substitute
            # a low-quality linear/flat fallback for a ring, a missing center, texture or a localized mark.
            if best+1>=initial and initial<=6 and not unresolved_detail(px,colors,old_values,(*lo,*hi)):
                row['reason']='registered_ellipse_paint_already_supported';continue
            guess=predict(fill,px,(*lo,*hi));resid=np.abs(guess[val]-colors[val])
            if (float(resid.mean())>6 or np.quantile(resid.max(axis=1),.9)>12 or unresolved_detail(px,colors,guess,(*lo,*hi))):
                row['reason']='unresolved_ellipse_tone_or_detail';continue
        if best+1>=initial or best>19:
            row['reason']='no_supported_reduction_or_unmodelled_detail';continue
        node.setdefault('style',{})['fill']=fill
        row['decision']=kind
        if radial_record is not None:row['radial_tone']=radial_record
        if oblique_record is not None:row['oblique_tone']=oblique_record
    return resolved,{'mode':MODE,'working_raster_px':list(size),'faces':report,
                     'scope':'Measurements of visible interiors, not render similarity or intrinsic material. No geometry or overlap order changed.'}
