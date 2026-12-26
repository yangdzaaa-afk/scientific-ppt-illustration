# SPDX-License-Identifier: MIT
from hashlib import sha256
import json,sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from PIL import Image,ImageDraw
from lxml import etree as E
from shapely.geometry import Polygon,Point
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_disks import propose
from reference_visible_disks import requested,visible_order
from scientific_ppt import run_request
from edit_native import patch_pptx,N

REQ='请按参考图复刻可编辑的 PowerPoint，让每个可辨认的颗粒都能单独移动，移开前景也不能露出原图没显示的部分；边界或遮挡不确定时请说明，不要补猜。'

def source(tmp,pale=False):
    src=tmp/'sample.png';size=(320,225)
    disks=[(91,121,46),(152,101,48),(116,73,29),(202,132,34),(235,171,27)]
    pal=['7894A5','B29598','AC865F','718881','C0AF78'] if pale else ['256C9D','D68139','8B4975','3D9B72','879B35']
    yy,xx=np.ogrid[:size[1],:size[0]];a=np.full((size[1],size[0],3),255,np.uint8)
    for (x,y,r),c in zip(disks,pal):a[((xx+.5-x)**2+(yy+.5-y)**2<=r*r)]=list(bytes.fromhex(c))
    Image.fromarray(a).save(src)
    return src,disks,pal


@pytest.mark.parametrize('pale',[False,True])
def test_reviewed_source_only_clipping_never_contains_rear_lens(tmp_path,pale):
    src,disks,pal=source(tmp_path,pale);plan=tmp_path/'reviewed.json';before=sha256(src.read_bytes()).hexdigest()
    s=propose(src,plan,visible_only=True); assert s['disks']==5 and s['visible_only_clipped_disks']>=2
    spec=json.loads(plan.read_text());scene=spec['scene_ir'];rows=scene['metadata']['visible_only']['overlap_pigment_checks']
    assert rows and all(r['exclusive_pair_pixels']>=4 for r in rows)
    obs={o['style']['fill']:o for o in scene['objects']};assert set(obs)==set(pal)
    for i,((x,y,r),c) in enumerate(zip(disks,pal)):
        o=obs[c]
        if o['type']=='ellipse':continue
        cmd=o['geometry']['commands'];pol=Polygon([v[1:] for v in cmd if v[0] in ('M','L')])
        for xx in range(x-r+2,x+r-1,4):
            for yy in range(y-r+2,y+r-1,4):
                if np.hypot(xx-x,yy-y)>=r-2:continue
                if any(np.hypot(xx-a,yy-b)<rr-2 for a,b,rr in disks[i+1:]):assert not pol.covers(Point(xx,yy))
    bare=run_request(REQ,sources=[src],destination=tmp_path/'bare')
    assert bare['status']=='needs_input' and 'visible_disk_edit_boundary' in bare['reference_inspection'] and not(tmp_path/'bare').exists()
    result=run_request(REQ,sources=[src,plan],destination=tmp_path/'bundle');assert result['status']=='succeeded'
    p=tmp_path/'bundle'/'figure.pptx';tmp=tmp_path/'changed.pptx';name=next(o['id'] for o in obs.values() if o['type']=='path')
    patch_pptx(p,tmp,[{'slide':1,'name':name,'fill_rgb':'AA327C'}])
    with ZipFile(p) as z,ZipFile(tmp) as zz:
        xml=E.fromstring(z.read('ppt/slides/slide1.xml'))
        assert len(xml.xpath('.//p:sp',namespaces=N))==5 and not xml.xpath('.//p:pic|.//a:blip',namespaces=N)
        assert not any(k.startswith('ppt/media/') for k in z.namelist())
        assert [k for k in z.namelist() if z.read(k)!=zz.read(k)]==['ppt/slides/slide1.xml']
    assert sha256(src.read_bytes()).hexdigest()==before


def test_explicit_no_hidden_rejects_known_legacy_ellipse_plan_only(tmp_path):
    src,disks,pal=source(tmp_path);plan=tmp_path/'legacy.json';r=propose(src,plan);assert r['overlaps']>0
    assert run_request(REQ,sources=[src,plan],destination=tmp_path/'wrong')['status']!='succeeded' and not(tmp_path/'wrong').exists()
    old=run_request('按这张参考图原样重建可编辑的 PPT，允许画完整圆片。',sources=[src,plan],destination=tmp_path/'permitted')
    assert old['status']=='succeeded'


@pytest.mark.parametrize('fault',['same','third','gradient','white','tiny','cyclic'])
def test_no_arbitrary_paint_or_layer_order(fault):
    # Known circle guides test the pigment-order algorithm WITHOUT Hough failure masking its behavior.
    ds=[(61,75,37),(107,75,34),(85,110,33)] if fault=='cyclic' else [(60,74,36),(110,74,34)]
    if fault=='tiny':ds[1]=(128,74,33)
    a=np.full((174,190,3),255,dtype=np.uint8);y,x=np.ogrid[:174,:190];col=[[56,112,156],[166,104,68],[90,129,109]]
    if fault=='same':col[1]=col[0]
    masks=[(x+.5-i)**2+(y+.5-j)**2<=r*r for i,j,r in ds]
    for mask,color in zip(masks,col):a[mask]=color
    if fault=='cyclic':a[masks[0]&masks[2]&~masks[1]]=col[0]
    if fault=='white':a[masks[0]&~masks[1]]=[255,255,255]
    if fault=='gradient':a[40:76,40:68]=[85,109,125]
    if fault=='third':a[64:80,83:91]=[153,55,145]
    with pytest.raises(ValueError):visible_order(Image.fromarray(a),ds)


@pytest.mark.parametrize('text,expected',[(REQ,True),('复刻圆片，只保留原图可见轮廓',True),
    ('editable particles: do not infer hidden areas',True),('particles: infer the full disk orientation',False),
    ('颗粒图可改色',False),('复刻这段文字：“颗粒不能露出未见部分”',False)])
def test_policy_request_is_narrow(text,expected):
    assert requested(text) is expected
