# SPDX-License-Identifier: MIT
"""Read-only candidate measurement around agent-reviewed boxes. Does not infer objects or emit drawing plans."""
import hashlib,io,json,os,re
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from tempfile import TemporaryDirectory

RIM_SCOPE='one visible-edge hypothesis; not a unique object radius, hidden extent or semantic identity'

N=72;ANG=np.arange(N)*2*np.pi/N;D=np.stack((np.cos(ANG),np.sin(ANG)),axis=-1);T=D[:,::-1]*[-1,1]
def circ(p):
    o=p.mean(0);a=p-o;q=np.c_[a*2,np.ones(len(p))]
    z,_,rank,_=np.linalg.lstsq(q,(a*a).sum(1),rcond=None)
    if rank<3 or z[2]+z[0]**2+z[1]**2<=0:return None
    return np.r_[z[:2]+o,np.sqrt(z[2]+z[0]**2+z[1]**2)]
def at(arr,xy):
    x,y=xy[...,0],xy[...,1];h,w=arr.shape[:2];ix=np.clip(np.floor(x).astype(int),0,w-2);iy=np.clip(np.floor(y).astype(int),0,h-2)
    fx=np.clip(x-ix,0,1)[...,None];fy=np.clip(y-iy,0,1)[...,None]
    return ((1-fx)*(1-fy)*arr[iy,ix]+fx*(1-fy)*arr[iy,ix+1]+(1-fx)*fy*arr[iy+1,ix]+fx*fy*arr[iy+1,ix+1])
def sweep(rgb,c,r,band,dirs,phase=0):
    tangent=dirs[:,::-1]*[-1,1]; q=np.linspace(-band,band,min(81,1+2*int(np.ceil(band))))
    step=float(q[1]-q[0]);q=q+step*phase
    xy=c[None,None,:]+dirs[:,None,:]*(r+q)[None,:,None];delta=max(1,min(2.0,r/50))
    nr=np.linalg.norm(at(rgb,xy+dirs[:,None]*delta)-at(rgb,xy-dirs[:,None]*delta),axis=-1)
    nt=np.linalg.norm(at(rgb,xy+tangent[:,None]*delta)-at(rgb,xy-tangent[:,None]*delta),axis=-1)
    valid=(nr>28)&(nr>2.0*nt)&(xy[...,0]>delta)&(xy[...,0]<rgb.shape[1]-1-delta)&(xy[...,1]>delta)&(xy[...,1]<rgb.shape[0]-1-delta)
    return q,np.where(valid,nr,0)
def edges(rgb,c,r,band,dirs=D,phase=0):
    q,nr=sweep(rgb,c,r,band,dirs,phase);merit=nr*(.84+.16*np.exp(-.5*(q/(.5+band*.35))**2))
    i=np.arange(N);j=merit.argmax(1);jm=np.maximum(0,j-1);jp=np.minimum(len(q)-1,j+1);a,b,d=nr[i,jm],nr[i,j],nr[i,jp]
    den=a-2*b+d;ok=(j>0)&(j<len(q)-1)&(den<-.5)&(a>0)&(d>0);off=np.divide(.5*(a-d),den,out=np.zeros_like(b),where=ok)
    radius=r+q[j]+np.clip(off,-.5,.5)*(q[1]-q[0])
    return c[None,:]+dirs*radius[:,None],b>0
def alternate_rims(rgb,m,dirs):
    """Competing concentric maxima or a coherent noncircular outline: leave the decision to review."""
    r=m[2];q,nr=sweep(rgb,m[:2],r,max(6,min(90,.20*r)),dirs,.31)
    strength=(nr>28).sum(0);peaks=np.flatnonzero((strength[1:-1]>=strength[:-2])&(strength[1:-1]>=strength[2:])&(strength[1:-1]>=N*.52))+1
    for i in peaks:
        for j in peaks[peaks>i]:
            if q[j]-q[i]>max(3.1,.075*r) and strength[i:j+1].min()<.40*min(strength[i],strength[j]):
                return 'review_competing_rims'
    j=nr.argmax(1);ok=nr[np.arange(N),j]>0
    if ok.sum()>=56:
        a=np.arctan2(dirs[ok,1],dirs[ok,0]);xx=np.c_[np.ones(len(a)),np.cos(a),np.sin(a),np.cos(2*a),np.sin(2*a)]
        y=q[j[ok]];z=np.linalg.lstsq(xx,y,rcond=None)[0]
        if np.hypot(*z[-2:])>max(1.2,.034*r) and np.quantile(abs(y-xx@z),.72)<max(1.4,.025*r):
            return 'review_non_circular_boundary'
    return None
def supported(p,m):
    return abs(np.linalg.norm(p-m[:2],axis=1)-m[2])
def consensus(p,ok,seed,tol):
    ids=np.flatnonzero(ok);rs=np.random.default_rng(47);b=None
    if len(ids)<14:return None
    for _ in range(160):
        tr=rs.choice(ids,3,False);m=circ(p[tr])
        if m is None or np.linalg.norm(m[:2]-seed[:2])>.23*seed[2]+1 or abs(m[2]-seed[2])>.21*seed[2]+1:continue
        d=supported(p,m);good=ok&(d<=tol);count=int(good.sum())
        if count<14:continue
        v=(count,-float(np.median(d[good])))
        if b is None or v>b[0]:b=v,good
    if b is None:return None
    m=circ(p[b[1]])
    for _ in range(2):
        if m is None:return None
        good=ok&(supported(p,m)<=tol)
        if good.sum()<12:return None
        m=circ(p[good])
    return m
def measure(rgb,seed):
    m=seed.copy();tol=max(1.05,min(3.0,seed[2]*.008))
    for width in (.20,.095,.055):
        p,ok=edges(rgb,m[:2],m[2],max(2.5,seed[2]*width+1))
        fit=consensus(p,ok,seed,tol)
        if fit is None:return {'status':'review_no_stable_arc'}
        m=fit
    if m[2]<7.5:return {'status':'review_resolution_limited'}
    ang=ANG+np.pi/N;hold=np.c_[np.cos(ang),np.sin(ang)]
    alt=alternate_rims(rgb,m,hold)
    if alt:return {'status':alt}
    p,ok=edges(rgb,m[:2],m[2],max(2.2,seed[2]*.032),hold,.31);d=supported(p,m);good=ok&(d<=tol)
    bins=[int(good[i:i+9].sum()) for i in range(0,N,9)]
    # At least 1/3 of all directions, four sectors and one extended curved run.
    # A missing ray is not evidence for a hidden atom, its depth or its paint.
    z=np.r_[good,good];best=0;length=0
    for v in z:
        length=(length+1 if v else 0);best=max(best,length)
    if good.sum()<26 or sum(n>=4 for n in bins)<4 or min(N,best)<11:return {'status':'review_insufficient_arc','supported_rays':int(good.sum()),'sectors':bins}
    idx=np.flatnonzero(good);f1=circ(p[idx[::2]]);f2=circ(p[idx[1::2]])
    if f1 is None or f2 is None or np.linalg.norm(f1[:2]-f2[:2])+abs(f1[2]-f2[2])>max(1.8,seed[2]*.025):return {'status':'review_unstable_subsets'}
    rr=m[2];return {'status':'provisional_visible_arc','cx_cy_r_px':np.round(m,2).tolist(),
      'supported_rays':int(good.sum()),'tested_rays':N,'sectors':bins,'accepted_ray_indices':idx.tolist(),'first_ray_degrees':2.5,'ray_increment_degrees':5.0,'reported_precision':'Raster sampling is approximate, not subpixel certification.',
      'radial_p90_px':round(float(np.quantile(d[good],.90)),3),'split_fit_difference_px':round(float(np.linalg.norm(f1[:2]-f2[:2])+abs(f1[2]-f2[2])),3)}
def _measure_source(src,decl):
    if not isinstance(decl,dict) or set(decl)!={'source_sha256','items'}:raise ValueError('supply only source_sha256 and reviewed items')
    src=Path(src)
    if src.stat().st_size>24_000_000:raise ValueError('source byte budget exceeded')
    with src.open('rb') as stream:data=stream.read(24_000_001)
    if len(data)>24_000_000:raise ValueError('source byte budget exceeded')
    sha=hashlib.sha256(data).hexdigest()
    if decl.get('source_sha256')!=sha:raise ValueError('source hash mismatch')
    with Image.open(io.BytesIO(data)) as im:
        W,H=im.size
        if im.format not in ('PNG','JPEG') or getattr(im,'n_frames',1)!=1 or W*H>16_000_000 or min(W,H)<8:raise ValueError('source format/size outside diagnostic limits')
        if im.getexif().get(274,1)!=1:raise ValueError('Use a normalized, upright raster; do not guess display orientation')
        rgba=im.convert('RGBA');rgba.load()
    items=decl.get('items')
    if not isinstance(items,list) or not 1<=len(items)<=48:raise ValueError('1–48 reviewer-supplied boxes required')
    keys=set();out=[];total_area=0
    for item in items:
        if not isinstance(item,dict) or set(item)!={'id','box_px'} or not isinstance(item['id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',item['id']) or item['id'] in keys:raise ValueError('unique review IDs required')
        keys.add(item['id']);b=item['box_px']
        if not isinstance(b,list) or len(b)!=4 or not all(type(i) is int for i in b):raise ValueError('use integer source X,Y,width,height')
        x,y,w,h=b
        if min(w,h)<=0 or min(x,y)<0 or x+w>W or y+h>H:raise ValueError('box exceeds its original source')
        if min(w,h)<12 or not .78<=w/h<=1.28:
            out.append(dict(id=item['id'],declared_box_px=b,status='review_resolution_limited' if min(w,h)<12 else 'review_non_circular_box'))
            continue
        # Crop only the local search band. White composite + alpha captures a white shape on transparency without using hidden RGB.
        r=(w+h)/4;cx=x+w/2-.5;cy=y+h/2-.5;pad=int(np.ceil(max(w,h)*.38))+5
        rx,ry,X,Y=max(0,x-pad),max(0,y-pad),min(W,x+w+pad),min(H,y+h+pad)
        area=(X-rx)*(Y-ry)
        if area>4_000_000 or total_area+area>20_000_000:
            out.append(dict(id=item['id'],declared_box_px=b,status='review_local_pixel_budget'))
            continue
        total_area+=area
        a=np.asarray(rgba.crop((rx,ry,X,Y)),dtype=np.float32);alpha=a[...,3:4]/255
        a[...,:3]=a[...,:3]*alpha+255*(1-alpha)
        m=measure(a,np.array([cx-rx,cy-ry,r]));g=m.get('cx_cy_r_px')
        if g and min(g[0]+rx-g[2],g[1]+ry-g[2],W-(g[0]+rx+g[2]),H-(g[1]+ry+g[2]))<.5:
            m={'status':'review_source_edge_clip'};g=None
        if g:
            g[0]=round(g[0]+rx+.5,2);g[1]=round(g[1]+ry+.5,2)
            samples=[]
            for j in m['accepted_ray_indices'][::max(1,len(m['accepted_ray_indices'])//4)][:4]:
                sx,sy=np.rint(np.array(g[:2])-.5 + .62*g[2]*np.array([np.cos(ANG[j]+np.pi/N),np.sin(ANG[j]+np.pi/N)])).astype(int)
                samples.append({'xy_pixel_index':[int(sx),int(sy)],'display_rgb':np.rint(a[sy-ry,sx-rx,:3]).astype(int).tolist(),'alpha':int(a[sy-ry,sx-rx,3])})
            m['observed_interior_pixels']=samples
            m['rim_scope']=RIM_SCOPE
        out.append(dict(id=item['id'],declared_box_px=b,**m))
    return rgba,{'schema':'local-arc-review-v1','source_sha256':sha,'source_size':[W,H],'status':'review_only','items':out,'boundary':'Visible 2D boundary support at reviewed boxes. Center and radius are hypotheses in source pixel-edge coordinates. Sampled colours may be occluders; never a material ID/base colour. A fitted rim can be one edge of a thick stroke or concentric rings even at high support. Unsupported directions do not certify occlusion or a complete disk. No depth, symbol meaning, unique object radius, scene or PPT is established.'}


def propose(source, declaration, output):
    """Write source-bound evidence and a visual index, never objects or a reviewed scene."""
    declaration,output=Path(declaration),Path(output)
    if output.exists() or output.is_symlink():raise ValueError('Choose a new local arc review directory')
    with declaration.open('rb') as f:raw=f.read(32_001)
    if len(raw)>32_000:raise ValueError('review box declaration exceeds the byte budget')
    rgba,result=_measure_source(source,json.loads(raw.decode('utf-8-sig')))
    result['declaration_sha256']=hashlib.sha256(raw).hexdigest()
    # Draw observed directions only, NOT a closed hypothetical circle hidden under intervening marks.
    rgba.thumbnail((1200,1200),Image.Resampling.LANCZOS)
    image=Image.alpha_composite(Image.new('RGBA',rgba.size,'white'),rgba).convert('RGB')
    draw=ImageDraw.Draw(image);W,H=result['source_size'];sx,sy=image.width/W,image.height/H
    for i,row in enumerate(result['items'],1):
        x,y,w,h=row['declared_box_px'];box=(x*sx,y*sy,(x+w)*sx,(y+h)*sy)
        tone='#00685E' if 'cx_cy_r_px' in row else '#B64D19'
        draw.rectangle(box,outline=tone,width=1)
        caption=f'{i}: '+row['id']
        draw.text((max(0,min(box[0],image.width-7*len(caption))),max(0,box[1]-12)),caption,fill=tone,stroke_width=1,stroke_fill='white')
        if 'cx_cy_r_px' not in row:continue
        x,y,r=row['cx_cy_r_px']
        for j in row['accepted_ray_indices']:
            th=np.radians(row['first_ray_degrees']+j*row['ray_increment_degrees']);u=(x+r*np.cos(th))*sx;v=(y+r*np.sin(th))*sy
            draw.ellipse((u-1,v-1,u+1,v+1),fill=tone)
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage=Path(tmp)/'review';stage.mkdir()
        (stage/'review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        image.save(stage/'review.png')
        # Reserve an empty, new destination (rename alone may replace an empty directory).
        output.mkdir()
        published=[]
        try:
            for f in stage.iterdir():
                target=output/f.name
                os.link(f,target);published.append(target)
        except BaseException:
            for f in published:f.unlink(missing_ok=True)
            try:output.rmdir()
            except OSError:pass
            raise
    return {'status':'review_only','boxes':len(result['items']),
            'provisional_rims':sum('cx_cy_r_px' in q for q in result['items']),
            'report':str(output/'review.json'),'overlay':str(output/'review.png'),'source_sha256':result['source_sha256'],
            'boundary':result['boundary']}
