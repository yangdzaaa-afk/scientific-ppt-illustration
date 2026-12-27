# SPDX-License-Identifier: MIT
"""Reviewable, source-bound 2-D polygon candidates from contiguous constant-paint islands.

This explicit optional tool measures visible outlines, never physical edges, hidden
completions, depth order, semantic identity, OCR, 3-D coordinates or experimental data.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

METHOD='visible-flat-islands-v1'
EDGE_METHOD='visible-flat-islands-supported-tips-v2'
BOUNDARY='Visible displayed ink only. Touching equal colors may be one region; disconnected pieces are not joined. No hidden geometry, depth order, OCR or physical identity.'
LIMITS=(2_100_000,32,96)
def _deps():
    try:
        import numpy as np
        from scipy import ndimage
        from skimage import measure
    except ImportError as exc:
        raise ValueError('Visible polygon candidates need requirements-micro.txt (NumPy/SciPy/scikit-image)') from exc
    return np,ndimage,measure


def _capture(source, *, include_source_alpha=False):
    np,_,_=_deps();source=Path(source)
    if source.stat().st_size>16_000_000:raise ValueError('PNG exceeds flat-candidate file budget')
    from io import BytesIO
    raw=source.read_bytes();digest=sha256(raw).hexdigest()
    with Image.open(BytesIO(raw)) as im:
        w,h=im.size
        if im.format!='PNG' or getattr(im,'n_frames',1)!=1 or not 90<=min(w,h) or max(w,h)>5040 or w*h>LIMITS[0]:
            raise ValueError('Candidates need a single PNG, minimum 90 px, within page and pixel limits')
        rgba=im.convert('RGBA')
        alpha=rgba.getchannel('A') if include_source_alpha and ('A' in im.getbands() or 'transparency' in im.info) else None
        if alpha is not None and alpha.getextrema()[0]==255:alpha=None
        rgb=Image.alpha_composite(Image.new('RGBA',im.size,'white'),rgba).convert('RGB')
    t=np.asarray(rgb,dtype=np.uint32)
    capture=(rgb,(t[:,:,0]<<16)|(t[:,:,1]<<8)|t[:,:,2],digest)
    return (*capture,alpha) if include_source_alpha else capture


def _curve(mask,np,measure,*,reserve_seed_corners=False):
    """Falsify a small polygon against ordered, independent pixel-contour samples."""
    contours=measure.find_contours(np.pad(mask,1),.5,fully_connected='low')
    if len(contours)!=1:return None,'non_simple_or_holes'
    c=contours[0][:-1,::-1]-.5
    if len(c)<20 or len(c)>25_000:return None,'contour_budget'
    # Start at an extremal corner so RDP does not split a long side at a grid tie.
    first=np.lexsort((c[:,1],c[:,0]+.33*c[:,1]))[0];c=np.roll(c,-first,axis=0)
    coarse=measure.approximate_polygon(np.concatenate([c,c[:1]]),tolerance=2.5)[:-1]
    # A raster tie can split one long real edge into two near-collinear sides;
    # merge their seed vertices only. All revised sides must still pass the
    # independent straightness and interior tests below.
    while len(coarse)>3:
        prev=coarse-np.roll(coarse,1,axis=0);nxt=np.roll(coarse,-1,axis=0)-coarse
        cosine=np.sum(prev*nxt,axis=1)/(np.linalg.norm(prev,axis=1)*np.linalg.norm(nxt,axis=1))
        k=int(np.argmax(cosine))
        if cosine[k]<.989:
            lengths=np.linalg.norm(nxt,axis=1);short=int(np.argmin(lengths))
            if lengths[short]>=7:break
            # Aliased corners may become two close seed vertices. Discard
            # only the shallower of the two, and only within a 3px seed band.
            choices=(short,(short+1)%len(coarse));ds=[]
            for v in choices:
                u=coarse[(v-1)%len(coarse)];edge=coarse[(v+1)%len(coarse)]-u
                point=coarse[v]-u
                ds.append(abs(edge[0]*point[1]-edge[1]*point[0])/max(.01,np.linalg.norm(edge)))
            if min(ds)>5.75:break
            k=choices[int(np.argmin(ds))]
        coarse=np.delete(coarse,k,axis=0)
    # Re-anchor the ordered contour if its previous starting seed was removed.
    anchor=int(np.flatnonzero(np.all(c==coarse[0],axis=1))[0]);c=np.roll(c,-anchor,axis=0)
    if len(coarse)>12:
        # Only strongly re-entrant corners justify a partition. A convex
        # circle must not pass by fitting two polygonal semicircles.
        cross=prev[:,0]*nxt[:,1]-prev[:,1]*nxt[:,0]
        if min(np.sum(cross>0),np.sum(cross<0))>=2:
            return None,'complex_concave_face'
    if not 3<=len(coarse)<=12:return None,'too_many_or_few_corners'
    indices=[int(np.flatnonzero(np.all(c==p,axis=1))[0]) for p in coarse]+[len(c)]
    lines=[]
    for start,end in zip(indices,indices[1:]):
        pts=c[start:end];v=coarse[(len(lines)+1)%len(coarse)]-coarse[len(lines)]
        if len(pts)<7 or np.linalg.norm(v)<7:return None,'short_or_unresolved_edge'
        # Fit support lines away from corner aliasing, rather than using RDP
        # vertices as a lossy outer hull (especially bad at oblique tips).
        trim=max(1,round(.025*len(pts)));pts=pts[trim:-trim]
        if reserve_seed_corners:
            # A corner seed on an antialiased tip can fall on the *adjacent*
            # side. Keep its 3px neighborhood out of line estimation; recheck
            # all excluded samples against the final closed perimeter below.
            ends=coarse[[len(lines),(len(lines)+1)%len(coarse)]]
            pts=pts[np.all(np.linalg.norm(pts[:,None]-ends,axis=2)>3,axis=1)]
            if len(pts)<max(7,(end-start)//2):return None,'insufficient_straight_edge_support'
        mid=pts.mean(axis=0);_,_,vh=np.linalg.svd(pts-mid,full_matrices=False)
        direct=vh[0];normal=np.array([-direct[1],direct[0]])
        if np.quantile(abs((pts-mid)@normal),.9)>1.01 or np.quantile(abs((pts-mid)@normal),.98)>1.55:return None,'curved_or_unstable_edge'
        lines.append((normal,normal@mid))
    verts=[]
    for i,point in enumerate(coarse):
        pair=[lines[i-1],lines[i]];mat=np.array([a for a,_ in pair])
        if abs(np.linalg.det(mat))<.16:return None,'unresolved_corner'
        corner=np.linalg.solve(mat,[b for _,b in pair])
        if np.linalg.norm(corner-point)>7.5:return None,'uncertain_intersection'
        verts.append(corner)
    pts=np.array(verts);h,w=mask.shape
    if np.min(pts)<-3 or np.any(pts.max(axis=0)>[w+3,h+3]):return None,'unsupported_extent'
    pts=np.clip(pts,[0,0],[w,h])
    if reserve_seed_corners:
        # Test *all* observed contour points, including withheld tips, and
        # sample the complete proposed edges in the opposite direction.
        from scipy.spatial import cKDTree
        near=np.full(len(c),np.inf);sampled=[]
        for left,right in zip(pts,np.roll(pts,-1,axis=0)):
            v=right-left;vv=float(v@v)
            if vv<49:return None,'short_or_unresolved_edge'
            t=np.clip(((c-left)@v)/vv,0,1)
            near=np.minimum(near,np.linalg.norm(c-left-t[:,None]*v,axis=1))
            sampled.append(left+np.linspace(0,1,int(np.ceil(vv**.5))+1)[:,None]*v)
        back=cKDTree(c).query(np.concatenate(sampled))[0]
        if max(near.max(),back.max())>2.25 or max(np.quantile(near,.98),np.quantile(back,.98))>1.55:
            return None,'unexplained_visible_perimeter'
    # Compare proposed native interior to actual membership at pixel centers.
    # Explicit ray crossings keep concave notch topology (never take convex hull).
    ys,xs=np.ogrid[:h,:w];ys=ys+.5;xs=xs+.5;inside=np.zeros(mask.shape,dtype=bool)
    for (ax,ay),(bx,by) in zip(pts,np.roll(pts,-1,axis=0)):
        if abs(by-ay)>1e-9:inside^=((ay>ys)!=(by>ys))&(xs<(bx-ax)*(ys-ay)/(by-ay)+ax)
    iou=np.count_nonzero(mask&inside)/np.count_nonzero(mask|inside)
    from scipy.ndimage import distance_transform_edt
    if np.any(distance_transform_edt(~mask)[inside]>2.25):return None,'unsupported_foreground_overlap'
    if iou<.97:return None,'interior_disagrees'
    return (pts,round(float(iou),6)),None


def extract(source,*,include_enclosed=True,include_edge_context=True):
    return _analyze(*_capture(source),include_enclosed=include_enclosed,include_edge_context=include_edge_context)


def _analyze(rgb,codes,digest,*,include_enclosed=True,include_edge_context=True):
    np,ndi,measure=_deps();h,w=codes.shape
    edge=np.concatenate([codes[0],codes[-1],codes[1:-1,0],codes[1:-1,-1]])
    bg,count=Counter(map(int,edge)).most_common(1)[0]
    report={'method':METHOD,'sha256':digest,'size_px':[w,h],'background_rgb':f'{bg:06X}',
            'status':'no_candidates','boundary':BOUNDARY,'candidates':[],'rejections':{}}
    def refuse(reason):
        report['reason']=reason
        return report
    if count<len(edge)*.97:return refuse('no_consistent_paper_border')
    fg=codes!=bg;n=int(fg.sum());report['nonpaper_pixels']=n
    if n<160:return refuse('insufficient_nonpaper')
    colors,counts=np.unique(codes[fg],return_counts=True)
    winners=sorted([(int(k),int(v)) for k,v in zip(colors,counts) if v>=max(36,.0015*n)],key=lambda it:(-it[1],it[0]))
    winners=winners[:LIMITS[1]];coverage=sum(v for _,v in winners)/n;report['exact_palette_fraction']=round(coverage,6)
    if coverage<.80:return refuse('predominantly_nonflat_or_antialiased_ink')
    # Use only colors that form an actual flat interior as owner anchors.
    # Antialias pixels can join an island only if *two local* anchors bound
    # their displayed RGB. A rare different-colored mark remains unowned.
    anchors=[k for k,_ in winners if ndi.minimum_filter((codes==k).astype('uint8'),size=5).any()]
    if not anchors:return refuse('no_stable_flat_pigments')
    anchors=[bg,*anchors];assigned=np.full((h,w),-1,np.int16)
    for i,k in enumerate(anchors):assigned[codes==k]=i
    ys,xs=np.nonzero(assigned<0);col=np.asarray(rgb)[ys,xs].astype('float32')
    palette=np.array([[(k>>16)&255,(k>>8)&255,k&255]for k in anchors],dtype='float32')
    nearest=np.full((len(ys),2),-1,np.int16);distance=np.full((len(ys),2),float('inf'),dtype='float32')
    if len(ys):
        for i,k in enumerate(anchors):
            near=ndi.maximum_filter((codes==k).astype('uint8'),size=9)[ys,xs].astype(bool)
            dist=np.einsum('ij,ij->i',col-palette[i],col-palette[i])
            top=near&(dist<distance[:,0]);second=near&~top&(dist<distance[:,1])
            nearest[top,1]=nearest[top,0];distance[top,1]=distance[top,0]
            nearest[top,0]=i;distance[top,0]=dist[top];nearest[second,1]=i;distance[second,1]=dist[second]
        pair=nearest[:,1]>=0;u=palette[nearest[:,0]];v=palette[nearest[:,1]]-u
        alpha=np.einsum('ij,ij->i',col-u,v)/np.maximum(1,np.einsum('ij,ij->i',v,v))
        good=pair&(alpha>=-.16)&(alpha<=.56)&(np.max(np.abs(col-u-alpha[:,None]*v),axis=1)<=7)
        good|=(nearest[:,0]>=0)&(np.max(abs(col-u),axis=1)<=3)
        assigned[ys[good],xs[good]]=nearest[good,0]
    rows=[];rejected=Counter();min_area=max(110,int(.00035*w*h));total=0
    for i,color in enumerate(anchors[1:],1):
        lab,count=ndi.label(assigned==i)
        if count>2500:return refuse('component_budget')
        stats=np.bincount(lab.ravel());slices=ndi.find_objects(lab)
        for idx,sl in enumerate(slices,1):
            area=int(stats[idx])
            if area<min_area or min(s.stop-s.start for s in sl)<7:
                rejected['small_or_thin']+=1;continue
            total+=1
            if total>160:return refuse('component_budget')
            mask=lab[sl]==idx
            # Small visible type and long thin strokes must not become glyph polygons.
            clearance=ndi.distance_transform_edt(np.pad(mask,1))
            if clearance.max()<4.5:
                rejected['small_or_thin']+=1;continue
            fit,why=_curve(mask,np,measure)
            overhang=None;reserved=False
            # A sharp oblique tip can lie outside the component's tight pixel
            # bbox. Clamping its x/y there tilts the entire measured support
            # line. Line seeds near corners can also contaminate a short side.
            # Refit only the applicable old refusal on real surrounding pixels;
            # all straightness, interior-IoU and unsupported-paint tests still
            # apply, now including the surrounding ring. Never bridge an island.
            if (include_edge_context and why in ('interior_disagrees','curved_or_unstable_edge')
                    and min(sl[0].start,sl[1].start,h-sl[0].stop,w-sl[1].stop)>=3):
                context=tuple(slice(z.start-3,z.stop+3) for z in sl)
                corner=why=='curved_or_unstable_edge'
                retry,_=_curve(lab[context]==idx,np,measure,reserve_seed_corners=corner)
                if retry is not None:
                    points,iou=retry;points=points-3
                    excess=float(max(-points.min(),(points.max(axis=0)-[mask.shape[1],mask.shape[0]]).max()))
                    if (corner or excess>0) and excess<=2.25:
                        fit,why,overhang,reserved=(points,iou),None,round(max(0,excess),4),corner
            enclosed=None
            if include_enclosed and why=='non_simple_or_holes':
                from reference_flat_cutouts import fit_visible,METHOD as RING_METHOD,BOUNDARY as RING_BOUNDARY
                report['method']=RING_METHOD;report['enclosed_boundary']=RING_BOUNDARY
                if sl[0].start==0 or sl[1].start==0 or sl[0].stop==h or sl[1].stop==w:why='enclosed_component_touches_page_edge'
                else:enclosed,why=fit_visible(mask,[sl[1].start,sl[0].start],min_area,_curve,np,ndi,measure)
                if enclosed:fit=(enclosed['shell'],enclosed['iou'])
            parts=[(mask,sl,fit)]
            if why=="complex_concave_face" and max(mask.shape)>=64:
                # One bounded cut for a concave visible face with several notches.
                # Never fill a hole, bridge disconnected parts or emit a partial fit.
                axis=int(np.argmax(mask.shape))
                cut=mask.shape[axis]//2
                halves=np.split(mask,[cut],axis=axis)
                parts=[]
                for index,half in enumerate(halves):
                    bounds=ndi.find_objects(half.astype(np.uint8))
                    if not bounds or half.sum()<min_area:
                        break
                    local=bounds[0]
                    cropped=half[local]
                    if min(cropped.shape)<7 or ndi.distance_transform_edt(np.pad(cropped,1)).max()<4.5:
                        break
                    half_fit,_=_curve(cropped,np,measure)
                    if half_fit is None:
                        break
                    offset=[sl[0].start,sl[1].start]
                    offset[axis]+=index*cut
                    box=tuple(slice(v+t.start,v+t.stop) for v,t in zip(offset,local))
                    parts.append((cropped,box,half_fit))
                if len(parts)!=2:
                    rejected[why]+=1
                    continue
            elif fit is None:
                rejected[why]+=1
                continue
            for part,box,fit in parts:
                pts,iou=fit;top,left=(s.start for s in box);pts=pts+[left,top]
                dist=clearance if part is mask else ndi.distance_transform_edt(np.pad(part,1))
                sy,sx=np.unravel_index(np.argmax(dist),dist.shape)
                rows.append({'rgb':f'{color:06X}','visible_pixels':int(part.sum()),'mask_self_iou':iou,'label_xy':[int(left+sx-1),int(top+sy-1)],
                             'polygon_px':np.round(pts,3).tolist(),'bbox_px':[left,top,box[1].stop,box[0].stop]})
                if overhang is not None:rows[-1]['supported_tip_outside_component_bbox_px']=overhang
                if reserved:rows[-1]['verified_reserved_corner_perimeter']=True
                if enclosed:
                    rows[-1].update(excluded_polygons_px=enclosed['excluded_polygons_px'],native_clearance_px=enclosed['native_clearance_px'])
                if len(parts)>1:rows[-1]['partition']='visible_fragment'
                if len(rows)>LIMITS[2]:return refuse('polygon_budget')
    rows.sort(key=lambda r:(r['bbox_px'][1],r['bbox_px'][0],r['rgb']))
    for i,row in enumerate(rows,1):row['id']=f'F{i:03d}'
    if any('supported_tip_outside_component_bbox_px' in row for row in rows):report['method']=EDGE_METHOD
    report.update(candidates=rows,rejections=dict(sorted(rejected.items())),
                  covered_nonpaper_fraction=round(min(1,sum(r['visible_pixels'] for r in rows)/n),6))
    if not rows:return refuse('no_unambiguous_simple_polygons')
    report['status']='review_required'
    return report


def propose(source, output):
    source=Path(source);output=Path(output)
    if output.exists():raise ValueError('Choose a new polygon review directory')
    image,codes,digest=_capture(source);r=_analyze(image,codes,digest);raw=(json.dumps(r,ensure_ascii=False,indent=2)+'\n').encode()
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as d:
        stage=Path(d)/'review';stage.mkdir();(stage/'candidates.json').write_bytes(raw)
        # This labelled PNG is inspection evidence only, never fed into the native build.
        draw=ImageDraw.Draw(image)
        for row in r['candidates']:
            for ring in [row['polygon_px'],*row.get('excluded_polygons_px',[])]:
                pts=list(map(tuple,ring));draw.line([*pts,pts[0]],fill='#146b6c',width=2)
            x,y=row['label_xy'];draw.text((x,y),row['id'],fill='white',stroke_width=2,stroke_fill='black',anchor='mm')
        image.save(stage/'review.png');stage.rename(output)
    extras=[len(row['excluded_polygons_px']) for row in r['candidates'] if row.get('excluded_polygons_px')]
    return {'status':r['status'],'reason':r.get('reason'),'candidate_count':len(r['candidates']),
            **({'compound_candidates':len(extras),'enclosed_visible_exclusions':sum(extras)} if extras else {}),
            'measured_nonpaper_fraction':r.get('covered_nonpaper_fraction',0),'candidate_file':str(output/'candidates.json'),
            'candidate_sha256':sha256(raw).hexdigest(),'review_png':str(output/'review.png'),'pptx_written':False}


def selected_plan(source, proposal, expected_sha, names, output):
    """Pins the JSON seen during review; acceptance is an explicit ID -> native name map."""
    source=Path(source);proposal=Path(proposal);output=Path(output)
    if output.exists() or output.suffix.lower()!='.json':raise ValueError('Choose a new reviewed-plan JSON file')
    if proposal.stat().st_size>2_000_000:raise ValueError('Candidate file exceeds budget')
    raw=proposal.read_bytes()
    if sha256(raw).hexdigest()!=expected_sha:raise ValueError('Candidate report changed since review')
    from reference_flat_cutouts import METHOD as RING_METHOD
    r=json.loads(raw)
    if not isinstance(r,dict) or r.get('method') not in (METHOD,RING_METHOD,EDGE_METHOD):raise ValueError('Unknown visible region proposal method')
    # A previously reviewed simple-island report keeps its former IDs and byte-level evidence.
    actual=extract(source,include_enclosed=(r['method']==RING_METHOD or 'enclosed_boundary' in r),
                   include_edge_context=r['method']==EDGE_METHOD)
    if r!=actual or not r['candidates']:raise ValueError('Candidate report does not match this exact reference or has no supported polygons')
    by_id={row['id']:row for row in r['candidates']}
    if (not isinstance(names,dict) or not names or not set(names)<=by_id.keys() or not all(
            isinstance(v,str) and v.strip() and len(v)<=96 and all(ord(c)>=32 for c in v) for v in names.values())
            or len(set(names.values())|{'ReferencePaper','ReviewedVisibleRegions'})!=len(names)+2):
        raise ValueError('Choose unique explicit native names for reviewed candidate IDs')
    w,h=r['size_px'];objects=[]
    def polygon(name,points,color,excluded=()):
        commands=[]
        for ring in (points,*excluded):commands.extend([['M',*ring[0]],*(['L',*p] for p in ring[1:]),['Z']])
        return {'id':name,'type':'path','geometry':{'commands':commands},'style':{'fill':color,'stroke':None}}
    if r['background_rgb']!='FFFFFF':
        objects.append(polygon('ReferencePaper',[(0,0),(w,0),(w,h),(0,h)],r['background_rgb']))
    objects.append({'id':'ReviewedVisibleRegions','type':'group','children':[
        polygon(names[row['id']],row['polygon_px'],row['rgb'],row.get('excluded_polygons_px',())) for row in r['candidates'] if row['id'] in names]})
    data={'source':str(source.resolve()),'sha256':r['sha256'],'delivery_mode':'Native','visual_review':False,
          'style_policy':{'mode':'preserve','source_look':'flat'},'scene_ir':{'schema_version':1,'page':{'width':w,'height':h},'objects':objects,
            'metadata':{'candidate_method':r['method'],'selection_sha256':expected_sha,'reviewed_names':names,'boundary':BOUNDARY,
                        **({'enclosed_boundary':r['enclosed_boundary']} if any(row.get('excluded_polygons_px') and row['id'] in names for row in r['candidates']) else {})}}}
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('x',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')
    return {'status':'selected_plan_written','plan':str(output),'selected_regions':len(names),'manual_vertices':0,'pptx_written':False}
