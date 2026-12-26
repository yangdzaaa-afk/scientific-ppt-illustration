# SPDX-License-Identifier: MIT
"""Measured visible cutouts, not painted-over holes or a guessed hidden rear surface."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json,sys
import pytest
from PIL import Image,ImageDraw
np=pytest.importorskip('numpy');pytest.importorskip('scipy');pytest.importorskip('skimage');pytest.importorskip('shapely')
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from reference_visible_polygons import extract,propose,selected_plan
from reference_reconstruction import build,reconstruction_handoff
from lxml import etree as E

def src(d,mode='normal'):
    im=Image.new('RGB',(400,240),'#EFEBDD');w=ImageDraw.Draw(im);w.rectangle((23,29,350,187),fill='#789487')
    if mode=='normal':
        w.rectangle((63,68,133,128),fill='#EFEBDD');w.polygon([(184,77),(225,56),(263,92),(214,130)],fill='#EFEBDD');w.rectangle((83,82,111,107),fill='#8D7C95')
    elif mode=='near-wall':w.rectangle((26,68,133,128),fill='#EFEBDD')
    elif mode=='small':w.rectangle((87,94,89,96),fill='#EFEBDD')
    elif mode=='mixed':w.rectangle((60,60,123,119),fill='#EFEBDD');w.ellipse((185,70,263,148),fill='#EFEBDD')
    elif mode.startswith('ellipse'):
        rx,ry=map(int,mode.split('-')[1:]);w.ellipse((174-rx,102-ry,174+rx,102+ry),fill='#EFEBDD')
    elif mode=='diagonal':
        w.rectangle((27,33,114,92),fill='#EFEBDD')
        for i in range(4):w.point((23+i,29+i),fill='#EFEBDD')
    elif mode=='nine':
        for i in range(3):
            for j in range(3):w.rectangle((54+i*82,52+j*40,92+i*82,78+j*40),fill='#EFEBDD')
    elif mode=='edge':
        w.rectangle((0,88,40,92),fill='#789487');w.rectangle((80,80,151,141),fill='#EFEBDD')
    elif mode=='rounded4':w.rounded_rectangle((96,74,202,136),radius=4,fill='#EFEBDD')
    elif mode=='plain':pass
    p=d/'diagram.png';im.save(p);return p
def area(r):return sum(a*y-b*x for (a,b),(x,y) in zip(r,r[1:]+r[:1]))/2

def test_visible_exclusions_are_one_reviewed_native_shape(tmp_path):
    p=src(tmp_path);d=tmp_path/'review';a=propose(p,d);raw=d/'candidates.json';r=json.loads(raw.read_text());main=next(v for v in r['candidates'] if v['rgb']=='789487')
    assert r['method']=='visible-flat-enclosed-rings-v2' and a['enclosed_visible_exclusions']==2 and a['compound_candidates']==1 and not a['pptx_written'] and not list(d.glob('*.pptx'))
    assert main['native_clearance_px']>=4.5 and main['mask_self_iou']>=.97 and area(main['polygon_px'])>0 and all(area(v)<0 for v in main['excluded_polygons_px'])
    plan=tmp_path/'reviewed.json';selected_plan(p,raw,a['candidate_sha256'],{main['id']:'Visible mask'},plan);j=json.loads(plan.read_text())['scene_ir'];assert 'enclosed_boundary' in j['metadata']
    bundle=tmp_path/'native';build(plan,bundle)
    with ZipFile(bundle/'figure.pptx') as z:
        s=E.fromstring(z.read('ppt/slides/slide1.xml'));n=s.nsmap;sh=s.xpath('//p:sp[p:nvSpPr/p:cNvPr[@name="Visible mask"]]',namespaces=n);assert len(sh)==1
        paths=sh[0].xpath('./p:spPr/a:custGeom/a:pathLst/a:path',namespaces=n);assert len(paths)==1 and len(paths[0].xpath('a:moveTo',namespaces=n))==len(paths[0].xpath('a:close',namespaces=n))==3
        assert not any(k.startswith('ppt/media/') for k in z.namelist()) and s.xpath('//p:sp/p:nvSpPr/p:cNvPr/@name',namespaces=n)==['ReferencePaper','Visible mask']
    assert 'review_visible_cutouts' in reconstruction_handoff(p,'复刻多孔切面') and 'review_visible_cutouts' not in reconstruction_handoff(p,'普通平面图')
@pytest.mark.parametrize('mode',['ellipse-10-10','ellipse-16-16','ellipse-20-20','ellipse-29-29','ellipse-43-43','ellipse-55-26','ellipse-31-19','small','near-wall','diagonal','mixed','nine','edge','rounded4'])
def test_never_partially_fills_unresolved_holes(tmp_path,mode):
    r=extract(src(tmp_path,mode));assert all(v['rgb']!='789487' for v in r['candidates'])
def test_plain_byte_semantics_and_old_receipt_binding(tmp_path):
    p=src(tmp_path,'plain');assert extract(p)==extract(p,include_enclosed=False)
    p=src(tmp_path);before=extract(p,include_enclosed=False);now=extract(p)
    old=next(v for v in before['candidates'] if v['rgb']=='8D7C95');new=next(v for v in now['candidates'] if v['rgb']=='8D7C95');assert old['id']!=new['id']
    raw=tmp_path/'old.json';raw.write_text(json.dumps(before,indent=2));o=tmp_path/'old-plan.json';selected_plan(p,raw,sha256(raw.read_bytes()).hexdigest(),{old['id']:'Insert'},o)
    shapes=json.loads(o.read_text())['scene_ir']['objects'][1]['children'];assert len(shapes)==1 and shapes[0]['style']['fill']=='8D7C95'
def test_hash_of_tampered_rings_cannot_reattach(tmp_path):
    p=src(tmp_path);r=extract(p);a=next(v for v in r['candidates'] if v.get('excluded_polygons_px'));a['excluded_polygons_px'].pop();raw=tmp_path/'changed.json';raw.write_text(json.dumps(r));out=tmp_path/'out.json'
    with pytest.raises(ValueError):selected_plan(p,raw,sha256(raw.read_bytes()).hexdigest(),{a['id']:'Wrong'},out)
    assert not out.exists()
def test_no_optional_geometry_never_fills_in_missing_holes(tmp_path,monkeypatch):
    import planar_geometry
    def absent():raise ImportError('controlled optional dependency unavailable')
    monkeypatch.setattr(planar_geometry,'_backend',absent)
    r=extract(src(tmp_path));assert [x['rgb'] for x in r['candidates']]==['8D7C95'] and r['rejections'].get('enclosed_topology_backend_unavailable')==1
