# SPDX-License-Identifier: MIT
"""Synthetic projections with known depth, including non-training arrangements."""
from pathlib import Path
import sys,json
import numpy as np
import pytest
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from reference_disks import propose
from reference_reconstruction import build
from zipfile import ZipFile


def field(path, disks, flat=False, size=(480,330)):
    w,h=size
    yy,xx=np.indices((h,w))
    a=np.full((h,w,3),255,dtype=np.uint8)
    colors=[[53,109,164],[182,79,55],[44,152,104],[133,90,155],[202,156,38],[45,60,96],[199,125,170],[33,139,155]]
    for i,(x,y,r) in enumerate(disks):
        u,v=(xx-x)/r,(yy-y)/r
        d=u*u+v*v
        z=np.sqrt(np.clip(1-d,0,1))
        intensity=.52+.58*np.maximum(0,-.52*u-.5*v+.69*z)
        values=np.array(colors[i%len(colors)])*(1 if flat else intensity[d<=1,None])
        a[d<=1]=np.clip(values,0,255)
    Image.fromarray(a).save(path)


CASES=[
    [(107,130,60),(194,118,53),(278,142,59),(359,116,54),(162,204,47),(253,219,44)],
    [(74,100,37),(144,125,50),(234,129,54),(313,125,44),(366,174,49),(278,201,42),(188,205,49)],
    [(110,87,40),(181,94,49),(256,107,44),(330,118,50),(125,169,50),(208,178,56),(300,197,58),(378,177,47)]
]


@pytest.mark.parametrize("case",range(len(CASES)))
@pytest.mark.parametrize("flat",[False,True])
def test_source_only_projections(tmp_path,case,flat):
    src=tmp_path/'reference.png';plan=tmp_path/'plan.json'
    disks=CASES[case]
    field(src,disks,flat)
    receipt=propose(src,plan)
    assert receipt['disks']==len(disks) and receipt['overlaps']>=4
    assert not list(tmp_path.glob("*.pptx"))
    ir=json.loads(plan.read_bytes())['scene_ir']
    order=[]
    for obj in ir['objects']:
        g=obj['geometry']
        x,y,r=g['x']+g['width']/2,g['y']+g['height']/2,g['width']/2
        errors=[max(abs(x-i-.5),abs(y-j-.5),abs(r-k)) for i,j,k in disks]
        assert min(errors)<2
        order.append(int(np.argmin(errors)))
    for j,(x,y,r) in enumerate(disks):
        for i,(a,b,c) in enumerate(disks[:j]):
            if np.hypot(x-a,y-b)<r+c-2:
                assert order.index(i)<order.index(j)
    build(plan,tmp_path/'out')
    with ZipFile(tmp_path/'out/figure.pptx') as z:
        assert not any(i.startswith('ppt/media/') for i in z.namelist())
        assert (b'gradFill' in z.read('ppt/slides/slide1.xml'))!=flat


@pytest.mark.parametrize("kind",["empty","line","extra","ring","same"])
def test_ambiguous_inputs_do_not_write(tmp_path,kind):
    src=tmp_path/'test.png';target=tmp_path/'plan.json'
    im=Image.new('RGB',(300,200),'white');d=ImageDraw.Draw(im)
    if kind=='line': d.line((10,20,200,140),fill='red',width=5)
    if kind=='ring': d.ellipse((30,30,140,140),outline='red',width=6)
    if kind in ('extra','same'):
        d.ellipse((30,30,140,140),fill='red')
        if kind=='extra':d.rectangle((180,30,280,140),fill='blue')
        else:d.ellipse((100,30,210,140),fill='red')
    im.save(src)
    with pytest.raises(ValueError):propose(src,target)
    assert not target.exists()


def test_dense_junctions_do_not_create_spurious_particles(tmp_path):
    src, plan = tmp_path/"dense.png", tmp_path/"plan.json"
    disks = [(160,124,56),(257,125,65),(363,135,67),(447,189,51),
             (337,236,60),(232,222,59),(148,214,50)]
    field(src, disks, size=(600,370))
    report = propose(src, plan)
    assert report["disks"] == 7 and report["overlaps"] == 8
    assert report["silhouette_iou"] > .99
    assert json.loads(plan.read_bytes())["scene_ir"]["metadata"]["review_required"]
