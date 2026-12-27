# SPDX-License-Identifier: MIT
"""Measure visible straight strip widths and positions on a reviewer-declared flat patch.

Not a texture generator: no period, missing row, physical grid or hidden continuation is fitted.
"""
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from PIL import ImageDraw

METHOD = 'reviewed-affine-ruled-patch-v1'
BOUNDARY = ('Screen-space visible flat ink only. No regular spacing assumption, physical identity, '
            'gradient, perspective, inferred depth or hidden continuation. Moving a band can expose unknown paper.')


class Unsupported(ValueError):
    """Valid input, insufficient or contradictory visible evidence."""


AUTO = 'single-visible-paper-island'


def _isolated_outline(image, colors, np):
    from scipy import ndimage as ndi
    from skimage import measure
    from reference_visible_polygons import _curve
    rgb=np.asarray(image)
    if any((side.min()<252) for side in (rgb[0],rgb[-1],rgb[:,0],rgb[:,-1])) or min(
            np.max(255-c) for c in colors)<32:
        raise Unsupported('need_white_margin_and_contrasting_display_colors')
    px=rgb.astype(np.float32)-255;best=np.full(px.shape[:2],np.inf);alpha=np.zeros(best.shape)
    for c in colors:
        delta=c-255;t=np.clip((px@delta)/(delta@delta),0,1)
        res=np.sum((px-t[:,:,None]*delta)**2,axis=2);win=res<best
        best[win]=res[win];alpha[win]=t[win]
    mask=alpha>.5
    if ndi.label(mask)[1]!=1:raise Unsupported('not_one_isolated_paint_island')
    # Interior blended pigments sometimes fit a white mixture; fill only to
    # measure the OUTSIDE boundary. Truly paper-white enclosed pixels veto it.
    # No pixels inside this envelope grant permission to draw a native fill.
    envelope=ndi.binary_fill_holes(mask)
    if np.any(envelope & (rgb.min(axis=2)>251)):raise Unsupported('visible_white_void_or_mark')
    fit,why=_curve(envelope,np,measure)
    if fit is None or len(fit[0])!=4:raise Unsupported('not_four_supported_outer_sides')
    q,iou=fit;center=q.mean(axis=0)
    q=q[np.argsort(np.arctan2(q[:,1]-center[1],q[:,0]-center[0]))]
    q=np.roll(q,-np.lexsort((q[:,0],q[:,0]+q[:,1]))[0],axis=0)
    residual=q[0]+q[2]-q[1]-q[3]
    if np.linalg.norm(residual)>.8:raise Unsupported('outer_edges_not_affine_within_raster_precision')
    q=q-np.array([1,-1,1,-1])[:,None]*residual/4
    return q.tolist(),{'measured_corners_px':np.round(q,4).tolist(),'outline_mask_self_iou':iou,
                       'pre_affine_closure_error_px':round(float(np.linalg.norm(residual)),4)}


def _declaration(d, digest, image, np):
    width,height=image.size
    keys = {'source_sha256', 'id', 'corners_px', 'ground', 'u_ink'}
    if (not isinstance(d, dict) or set(d) not in (keys, keys | {'v_ink'}, keys | {'v_ink','crossings'})
            or d['source_sha256'] != digest):
        raise ValueError('Expected an exact source SHA and reviewed plane id, corners and displayed colors')
    if 'crossings' in d and d['crossings'] != 'measure-visible':
        raise ValueError('For two reviewed inks use crossings: measure-visible, not a prescribed weave order')
    if not isinstance(d['id'], str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,45}', d['id']):
        raise ValueError('Use a short unique native plane ID')
    names=[d[k] for k in ('ground','u_ink','v_ink') if k in d]
    if not all(isinstance(x,str) and re.fullmatch(r'[a-fA-F0-9]{6}',x) for x in names):
        raise ValueError('Use six-digit displayed RGB colors')
    colors=np.array([[int(n[i:i+2],16) for i in (0,2,4)] for n in names])
    if any(np.linalg.norm(c-other)<70 for i,c in enumerate(colors) for other in colors[:i]):
        raise Unsupported('ambiguous_or_low_contrast_pigments')
    q=d['corners_px'];fit={}
    if q==AUTO:q,fit=_isolated_outline(image,colors,np)
    if (not isinstance(q, list) or len(q) != 4 or any(not isinstance(p,list) or len(p)!=2
            or any(type(x) not in (int,float) or not -5040<=x<=5040 for x in p) for p in q)):
        raise ValueError('Provide four finite pixel boundary coordinates in perimeter order')
    q=np.array(q,dtype=float)
    if np.any(q.min(axis=0)<0) or np.any(q.max(axis=0)>[width,height]):
        raise ValueError('Reviewed plane outside the source')
    if np.linalg.norm(q[0]+q[2]-q[1]-q[3])>.05:
        raise Unsupported('not_an_affine_parallelogram')
    axes=np.stack((q[1]-q[0],q[3]-q[0]),axis=1)
    if min(np.linalg.svd(axes,compute_uv=False))<32:
        raise Unsupported('degenerate_or_underresolved_plane')
    return q,axes,names,colors,fit


def _bands(profile, npx, np):
    """Interpolate half-coverage transitions, independently for every observed interval."""
    x=(np.arange(len(profile))+.5)/len(profile)
    mask=profile>=.5
    if mask[0] or mask[-1]:raise Unsupported('band_touches_reviewed_side_or_insufficient_margin')
    edges=np.flatnonzero(mask[:-1]!=mask[1:])
    if not 4<=len(edges)<=40:raise Unsupported('need_2_to_20_visible_separated_bands_per_declared_axis')
    cuts=x[edges]+(.5-profile[edges])*(x[1]-x[0])/(profile[edges+1]-profile[edges])
    if (np.diff(np.r_[0,cuts,1])*npx).min()<2.4:
        raise Unsupported('bands_or_gaps_too_narrow_to_verify')
    return [(float(l),float(r)) for l,r in zip(cuts[::2],cuts[1::2])]


def _complement(bands):
    return [(l,r) for l,r in zip([0,*[b for a,b in bands]],[*[a for a,b in bands],1])]


def _measure(image,digest,decl):
    import numpy as np
    from scipy.ndimage import map_coordinates
    from planar_geometry import PolygonRegion
    w,h=image.size
    q,A,names,colors,fit=_declaration(decl,digest,image,np)
    inv=np.linalg.inv(A); scale=1/np.linalg.norm(inv,axis=1)
    # A bounded rectified sampling grid. Core-pixel consistency is tested separately on
    # every original source pixel, not just these cross sections.
    nx,ny=np.minimum(960,np.ceil(scale*2).astype(int))
    u=(np.arange(nx)+.5)/nx;v=(np.arange(ny)+.5)/ny
    X=q[0,0]+u[None,:]*A[0,0]+v[:,None]*A[0,1]
    Y=q[0,1]+u[None,:]*A[1,0]+v[:,None]*A[1,1]
    a=np.asarray(image)
    sampled=np.stack([map_coordinates(a[:,:,c].astype(np.float32),[Y-.5,X-.5],order=1,mode='nearest',prefilter=False)
                      for c in range(3)],axis=-1)
    # Per-section projection onto its ground -> ink color axis, clipped for small AA ringing.
    families=[]
    for i,col in enumerate(colors[1:]):
        delta=col-colors[0]
        alpha=np.clip(((sampled-colors[0])@delta)/(delta@delta),0,1)
        # Crossings from the other ink cannot define this family's profile.
        # Use its chromatic residual to omit other-pigment sections, not to add a band.
        residual=np.max(abs(sampled-(colors[0]+alpha[:,:,None]*delta)),axis=2)
        keep=residual<18
        if i:alpha=alpha.T;keep=keep.T
        alpha=alpha[3:-3];keep=keep[3:-3]
        trim=max(1,round(1.75*alpha.shape[1]/scale[i]))
        alpha=alpha[:,trim:-trim];keep=keep[:,trim:-trim]
        if np.any(keep.mean(axis=0)<.55):raise Unsupported('insufficient_independent_sections')
        profile=np.nanmedian(np.where(keep,alpha,np.nan),axis=0)
        families.append(_bands(np.pad(profile,trim,mode="edge"),scale[i],np))
    U=families[0];V=families[1] if len(families)==2 else []
    if (len(U)+1)*(len(V)+1)>160:raise Unsupported('too_many_visible_cells')
    yy,xx=np.ogrid[:h,:w]
    xx=xx+.5-q[0,0];yy=yy+.5-q[0,1]
    su=inv[0,0]*xx+inv[0,1]*yy;sv=inv[1,0]*xx+inv[1,1]*yy
    edge=np.minimum(np.minimum(su,1-su)*scale[0],np.minimum(sv,1-sv)*scale[1])
    def axis_data(t,bands,perp):
        present=np.zeros(t.shape,bool);dist=np.full(t.shape,np.inf)
        for start,stop in bands:
            present|=(start<t)&(t<stop)
            dist=np.minimum(dist,np.minimum(abs(t-start),abs(t-stop))*perp)
        return present,dist
    cu,du=axis_data(su,U,scale[0]);cv,dv=axis_data(sv,V,scale[1])
    core=(edge>1.5)&(du>1.25)&(dv>1.25)
    pigment=np.zeros((h,w),np.int8);pigment[cu]=1
    upper=None; owners=None
    if V:
        junction=core&cu&cv
        ui=np.searchsorted([r for l,r in U],su[junction])
        vi=np.searchsorted([r for l,r in V],sv[junction])
        key=ui*len(V)+vi; count=len(U)*len(V)
        local=decl.get('crossings')=='measure-visible'
        if np.any(np.bincount(key,minlength=count)<(4 if local else 1)):
            raise Unsupported('not_every_junction_has_a_readable_core')
        center=a[junction].astype(int)
        # Require every interior pixel at each crossing to match ONE actual
        # displayed pigment. No alternation rule, period or hidden rows.
        errors=np.zeros((count,2),dtype=int)
        for k in range(2):
            np.maximum.at(errors[:,k],key,np.abs(center-colors[k+1]).max(axis=1))
        matches=errors<=18
        if np.any(matches.sum(axis=1)!=1):raise Unsupported('unresolved_or_inconsistent_crossings')
        owners=(1+matches.argmax(axis=1)).reshape(len(U),len(V))
        if np.all(owners==owners[0,0]):upper=int(owners[0,0])
        elif not local:raise Unsupported('unresolved_or_inconsistent_crossings')
        pigment[cv]=2
        cross=cu&cv
        pigment[cross]=owners[np.searchsorted([r for _,r in U],su[cross]),
                              np.searchsorted([r for _,r in V],sv[cross])]
    diff=np.max(np.abs(a-colors[pigment]),axis=2)
    if np.any(diff[core]>18):raise Unsupported('visible_gap_occlusion_or_unexplained_core_ink')
    # Narrow marks can have too few eroded core pixels to check a break. Across
    # the full patch, each modeled pigment must stay within one pixel diagonal
    # of actual matching ink and every actual solid mark must have that owner nearby.
    from scipy.ndimage import distance_transform_edt
    for i,c in enumerate(colors):
        visible=(edge>=0)&(pigment==i)
        actual=np.max(abs(a-c),axis=2)<=20
        if not visible.any() or not actual.any():
            raise Unsupported('unsubstantiated_visible_pigment')
        if (np.any(distance_transform_edt(~actual)[visible&(edge>1.5)]>1.42) or
                np.any(distance_transform_edt(~visible)[actual&(edge>1.5)]>1.42)):
            raise Unsupported('unsupported_band_or_unexplained_flat_mark')
    # Do not hide an occluder inside the AA margin of a strip or at one crossing:
    # all interior pixels must lie on an observed pigment segment (plus AA ringing).
    lo=abs(a.astype(int)-colors[0]).max(axis=2).astype(float)
    for i,c in enumerate(colors):
        pix=a.astype(np.float32)-c
        for other in colors[:i]:
            delta=other-c;t=np.clip((pix@delta)/(delta@delta),-.12,1.12)
            lo=np.minimum(lo,abs(pix-t[:,:,None]*delta).max(axis=2))
    if V:
        # At the four corners of a junction a raster filter may legitimately mix
        # all three paints. Restrict that exception to those measured corners.
        join=(du<1.75)&(dv<1.75)&(edge>2)&(lo>26)
        if join.any():
            basis=(colors[1:]-colors[0]).astype(float)
            px=a[join].astype(float)-colors[0]
            weights=px@np.linalg.pinv(basis)
            valid=(weights.min(axis=1)>-.14)&(weights.sum(axis=1)<1.15)&(abs(weights@basis-px).max(axis=1)<18)
            lo[join]=np.where(valid,0,lo[join])
    if np.any(lo[edge>2]>26):raise Unsupported('unexplained_color_in_reviewed_plane')
    def path(label, rectangles, rgb):
        cmd=[]
        for x0,y0,x1,y1 in rectangles:
            corners=np.array([[x0,y0],[x1,y0],[x1,y1],[x0,y1]])@A.T+q[0]
            cmd.extend(PolygonRegion(np.round(corners,4).tolist()).to_commands())
        return {'id':decl['id']+'-'+label,'type':'path','geometry':{'commands':cmd},'style':{'fill':rgb,'stroke':None}}
    gu,gv=_complement(U),_complement(V)
    # The stored class describes visible geometry, not material or scientific identity.
    rectangular=abs(float(A[:,0]@A[:,1]))<=.005*np.linalg.norm(A[:,0])*np.linalg.norm(A[:,1])
    pattern='interlaced' if V and upper is None else 'rectangular-single' if not V and rectangular else 'ruled'
    children=[path('visible-ground',[(l,t,r,b) for l,r in gu for t,b in gv],names[0])]
    for i,bands in enumerate(families,1):
        letter='u' if i==1 else 'v';kids=[]
        for j,(l,r) in enumerate(bands):
            # One editable strip, with actual unpainted intervals at *its*
            # lower junctions. Recoloring it cannot fill a hidden segment.
            if owners is None:parts=[(0,1)]
            else:
                order=owners[j,:] if i==1 else owners[:,j]
                blocking=[interval for interval,owner in zip(V if i==1 else U,order) if owner!=i]
                parts=_complement(blocking)
            kids.append(path(f'{letter}-{j+1:02d}',[(l,t,r,b) if i==1 else (t,l,b,r) for t,b in parts],names[i]))
        children.append({'id':decl['id']+'-'+letter,'type':'group','children':kids,
                         'metadata':{'reviewed_ruled_family_v1':{'source_sha256':digest,'axis':letter,'count':len(kids),'pattern':pattern}}})
    scene={'id':decl['id'],'type':'group','children':children}
    outside=np.any(np.min(a,axis=2)[edge < -3]<252)
    if fit and outside:raise Unsupported('not_an_isolated_white_page_drawing')
    return scene,{**fit,'method':METHOD,'source_sha256':digest,'reviewed_plane':decl,'bands_u':U,'bands_v':V,
                  'crossing_visible_ink':('u' if upper==1 else 'v') if upper else ('per_junction' if V else None),
                  **({'visible_ink_by_u_then_v':[['u' if k==1 else 'v' for k in row] for row in owners]}
                     if decl.get('crossings')=='measure-visible' else {}),
                  'checked_core_pixels':int(core.sum()),
                  'core_max_channel_error':int(diff[core].max()),'other_nonwhite_outside_plane':bool(outside),'scope':BOUNDARY}


def propose(source, declaration, output, *, whole_page=False):
    from reference_visible_polygons import _capture
    source=Path(source);declaration=Path(declaration);output=Path(output)
    if declaration.stat().st_size>4096:raise ValueError('Reviewed plane description exceeds budget')
    d=json.loads(declaration.read_text(encoding='utf-8-sig'))
    if output.exists() or output.is_symlink():raise FileExistsError(output)
    image,_,digest=_capture(source)
    group=None
    try:group,report=_measure(image,digest,d)
    except Unsupported as err:report={'method':METHOD,'source_sha256':digest,'reason':str(err),'scope':BOUNDARY}
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as td:
        stage=Path(td)/'result';stage.mkdir()
        def write(name,data): (stage/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        full=group is not None and whole_page and not report['other_nonwhite_outside_plane']
        report.update(status='review_required' if group else 'no_candidate',pptx_written=False,
                      reviewed_page_candidate=bool(full))
        if group:
            write('group.json',group)
            draw=ImageDraw.Draw(image)
            for g in group['children'][1:]:
                for row in g['children']:
                    pts=[(x[1],x[2]) for x in row['geometry']['commands'][:4]]
                    anchor=tuple(sum(p[i] for p in pts)/4 for i in (0,1))
                    draw.text(anchor,row['id'][len(d['id'])+1:],fill='white',stroke_width=2,stroke_fill='black',anchor='mm')
            image.save(stage/'review.png')
        if full:
            import os
            try:rel=os.path.relpath(source.resolve(),output.resolve())
            except ValueError:rel=str(source.resolve()) # Windows cross-drive input.
            write('candidate-plan.json',{'source':rel,'sha256':digest,'delivery_mode':'Native','visual_review':False,
                'style_policy':{'mode':'preserve','source_look':'flat'},'scene_ir':{'schema_version':1,
                'page':{'width':image.width,'height':image.height},'objects':[group],
                'metadata':{'visible_plane_method':METHOD,'reviewed_plane':d,'boundary':BOUNDARY}}})
        write('measurement.json',report);stage.rename(output)
    return {k:report[k] for k in ('status','source_sha256','reviewed_page_candidate','pptx_written')} | {
        'measurement':str(output/'measurement.json'),'reason':report.get('reason'),
        'band_counts':[len(report.get('bands_u',[])),len(report.get('bands_v',[]))]}
