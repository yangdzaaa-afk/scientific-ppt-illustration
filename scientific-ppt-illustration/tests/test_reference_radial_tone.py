# SPDX-License-Identifier: MIT
from pathlib import Path
import sys,json
from hashlib import sha256
from zipfile import ZipFile
import pytest
from PIL import Image
np=pytest.importorskip('numpy')
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from reference_radial_tone import fit,predict,native_position
from reference_reconstruction import build
from lxml import etree as E

def sample(mode='bright',hw=(102,84)):
    w,h=hw;Y,X=np.ogrid[:h,:w];X=X+.5;Y=Y+.5;u=(X-w/2)/(w/2);v=(Y-h/2)/(h/2);ell=u*u+v*v;keep=ell<.94**2
    rad=np.hypot(X-w/2,Y-h/2)/(max(hw)/2);f=1-np.minimum(1,rad)**2
    if mode=='dark':f=-f
    if mode=='flat':f=np.zeros_like(rad)
    if mode=='ring':f=(rad<.59).astype(float)
    if mode=='stripes':f=np.cos(u*18)+0*v
    if mode=='directional':f=.8*u-.3*v
    if mode=='offcentre':f=1-np.hypot(X-w*.18,Y-h*.57)**2/(w/2)**2
    if mode=='texture':f=f+np.random.default_rng(317).normal(0,.48,f.shape)
    if mode=='missing-center':keep&=rad>.35
    if mode=='occluded':keep&=~((X>65)&(Y<51))
    y,x=np.nonzero(keep);cs=np.clip(np.rint([93,118,135]+f[...,None]*[68,72,61]),0,255)
    return np.c_[x+.5,y+.5],cs[keep],(0,0,w,h)
@pytest.mark.parametrize('mode',['bright','dark','occluded'])
def test_true_center_withheld_and_native_half_diagonal(mode):
    xy,col,b=sample(mode);fill,r=fit(xy,col,b,['76858C']);assert fill['path']=='circle' and fill['focus']==[.5,.5] and r['heldout_sectors']>=3 and r['heldout_rgb_mae']<2
    assert np.abs(predict(fill,xy,b)-col).mean()<2 and native_position(np.array([[102,42]]),b)[0]==pytest.approx(102/np.hypot(102,84))
    assert all(s[2]==100 for s in fill['stops']) and all(a[0]<z[0] for a,z in zip(fill['stops'],fill['stops'][1:]))
@pytest.mark.parametrize('mode',['flat','ring','stripes','directional','offcentre','texture','missing-center'])
def test_does_not_turn_other_observations_into_radial_highlights(mode):
    xy,col,b=sample(mode);assert fit(xy,col,b,['76858C']) is None
def test_existing_matching_authored_radial_not_replaced():
    xy,col,b=sample();fill,r=fit(xy,col,b,['76858C']);assert fit(xy,col,b,[fill]) is None
def test_extreme_aspect_and_tiny_sample_refused():
    xy,col,b=sample(hw=(104,30));assert fit(xy,col,b,['76858C']) is None
    xy,col,b=sample();assert fit(xy[:100],col[:100],b,['76858C']) is None
def mixed(tmp):
    w,h=180,145;Y,X=np.ogrid[:h,:w];X=X+.5;Y=Y+.5
    img=np.full((h,w,3),245,np.uint8);r=np.hypot(X-90,Y-72)/47;mask=((X-90)/47)**2+((Y-72)/41)**2<=1
    pix=np.rint([90,107,131]+(1-np.minimum(r,1)**2)[...,None]*[67,71,57]);img[mask]=pix[mask]
    gray=(X>113)&(X<125)&(Y>23)&(Y<101);img[gray]=[145,135,121]
    f=tmp/'source.png';Image.fromarray(img).save(f);ob=[{'id':'Cap','type':'ellipse','geometry':{'x':43,'y':31,'width':94,'height':82},'style':{'fill':'778893','stroke':None}},{'id':'Tab','type':'rect','geometry':{'x':113,'y':23,'width':12,'height':78},'style':{'fill':'918779','stroke':None}}]
    j={'source':'source.png','sha256':sha256(f.read_bytes()).hexdigest(),'delivery_mode':'Native','visual_review':False,'style_policy':{'mode':'preserve','source_look':'light_shading'},'face_paint':'visible_opaque_faces','scene_ir':{'schema_version':1,'page':{'width':w,'height':h},'objects':ob}};return f,j
def test_reviewed_mixed_native_real_frame_and_explicit_flat_override(tmp_path):
    f,j=mixed(tmp_path);path=tmp_path/'plan.json';path.write_text(json.dumps(j));d=tmp_path/'out';report=build(path,d);assert report['face_paint']['centered_radial_count']==1
    spec=json.loads((d/'scene.source.json').read_text());assert all(a['geometry']==b['geometry'] for a,b in zip(j['scene_ir']['objects'],spec['objects']))
    with ZipFile(d/'figure.pptx') as z:
        root=E.fromstring(z.read('ppt/slides/slide1.xml'));ns=root.nsmap;assert root.xpath('count(//p:sp/p:spPr/a:gradFill/a:path[@path="circle"])',namespaces=ns)==1
        assert root.xpath('//p:sp/p:nvSpPr/p:cNvPr/@name',namespaces=ns)==['Cap','Tab'] and not any(k.startswith('ppt/media/') for k in z.namelist())
    j['scene_ir']['objects'][0]['metadata']={'reference_look':'flat'};path.write_text(json.dumps(j));report=build(path,tmp_path/'flat');assert 'centered_radial_count' not in report['face_paint']
@pytest.mark.parametrize('field,val',[('width',0),('height',-1),('x',-70),('rotation',30)])
def test_unregistered_ellipse_does_not_supply_paint(tmp_path,field,val):
    _,j=mixed(tmp_path);j['scene_ir']['objects'][0]['geometry'][field]=val;f=tmp_path/'plan.json';f.write_text(json.dumps(j))
    with pytest.raises(ValueError):build(f,tmp_path/'notwritten')
    assert not (tmp_path/'notwritten').exists()

@pytest.mark.parametrize('degrees',range(0,360,30))
def test_off_axis_unregistered_feature_is_not_smoothed_over(degrees):
    xy,cols,b=sample();x,y,w,h=b
    center=np.array([w/2,h/2])+np.array([np.cos(np.deg2rad(degrees)),np.sin(np.deg2rad(degrees))])*17
    cols=cols.copy();cols[np.linalg.norm(xy-center,axis=1)<5.5]-=55
    assert fit(xy,cols,b,['76858C']) is None

@pytest.mark.parametrize('mode',['opaque-rgba','paper-only','curve-interior','small-mark','front-rect'])
def test_native_visible_interiors_need_opaque_source_pixels(tmp_path,mode):
    f,j=mixed(tmp_path);im=Image.open(f).convert('RGBA');a=np.asarray(im).copy();h,w=a.shape[:2];Y,X=np.ogrid[:h,:w]
    if mode=='paper-only':a[0:12,:,3]=0
    if mode=='curve-interior':a[53:67,82:96,3]=149
    if mode=='small-mark':a[71,91,3]=254
    if mode=='front-rect':a[54:58,117:120,3]=235
    Image.fromarray(a).save(f);j['sha256']=sha256(f.read_bytes()).hexdigest();plan=tmp_path/'plan.json';plan.write_text(json.dumps(j))
    if mode in ('opaque-rgba','paper-only'):
        report=build(plan,tmp_path/'out');assert report['face_paint']['centered_radial_count']==1
    else:
        with pytest.raises(ValueError,match='Nonopaque source'):build(plan,tmp_path/'out')
        assert not (tmp_path/'out').exists()

@pytest.mark.parametrize('location',['inside','paper'])
def test_disk_candidate_does_not_flatten_visible_alpha(tmp_path,location):
    pytest.importorskip('skimage')
    from reference_disks import propose
    h,w=132,182;yy,xx=np.indices((h,w));im=np.full((h,w,4),255,dtype=np.uint8)
    for x,y,r,rgb in [(58,60,33,[75,125,143]),(128,78,24,[151,103,84])]:
        im[(xx-x)**2+(yy-y)**2<=r*r,:3]=rgb
    if location=='inside':im[57:62,57:62,3]=244
    else:im[:6,:,3]=0
    f=tmp_path/'ref.png';plan=tmp_path/'candidate.json';Image.fromarray(im).save(f)
    if location=='inside':
        with pytest.raises(ValueError,match='Nonopaque source'):propose(f,plan)
        assert not plan.exists()
    else:assert propose(f,plan)['disks']==2
