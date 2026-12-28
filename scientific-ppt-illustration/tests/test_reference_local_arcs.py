# SPDX-License-Identifier: MIT
"""Reviewed source boxes only; a visible rim is not authorisation for a scientific object."""
import hashlib,json,sys
from pathlib import Path
from PIL import Image,ImageDraw
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_local_arcs import propose
from scientific_ppt import run_request

def write_request(tmp,src,items,sha=None):
    f=tmp/'boxes.json';f.write_text(json.dumps({'source_sha256':sha or hashlib.sha256(src.read_bytes()).hexdigest(),'items':items}))
    return f
def new_item(key,box):return dict(id=key,box_px=box)
def test_overlay_is_not_a_scene_and_blank_stays_blank(tmp_path):
    src=tmp_path/'source.png';im=Image.new('RGB',(250,150),'white');d=ImageDraw.Draw(im)
    d.ellipse((20,29,108,117),fill='#377180');im.save(src);initial=src.read_bytes()
    decl=write_request(tmp_path,src,[new_item('rim',[21,30,85,85]),new_item('paper',[154,17,50,50]),new_item('tiny',[160,103,6,6])])
    out=tmp_path/'review';r=propose(src,decl,out);v=json.loads((out/'review.json').read_text())
    assert r['status']=='review_only' and r['provisional_rims']==1 and set(f.name for f in out.iterdir())=={'review.png','review.json'}
    a,b,c=v['items']
    assert a['status']=='provisional_visible_arc' and a['cx_cy_r_px']==pytest.approx([64.5,73.5,44.5],abs=1)
    assert a['tested_rays']==72 and len(a['accepted_ray_indices'])==a['supported_rays'] and a['rim_scope'] and all(len(s['display_rgb'])==3 for s in a['observed_interior_pixels'])
    assert not any('cx_cy_r_px' in q for q in (b,c)) and src.read_bytes()==initial
    # An attempted direct feed must not produce a native shape, still less count or identify atoms.
    invalid=tmp_path/'never';state=run_request('按这张参考图原样重建可编辑 PPT。',sources=[src,out/'review.json'],destination=invalid)
    assert state['status']!='succeeded' and not invalid.exists()
    with pytest.raises(ValueError,match='new'):propose(src,decl,out)

def test_competing_eccentric_straight_and_insufficient_evidence(tmp_path):
    src=tmp_path/'cases.png';im=Image.new('RGB',(500,180),'white');d=ImageDraw.Draw(im)
    for name,xc,kind in [('double',65,'double'),('oval',190,'oval'),('square',315,'square'),('arc',440,'arc')]:
        box=(xc-44,36,xc+44,124)
        if kind=='double':
            d.ellipse(box,fill='black');d.ellipse((xc-38,42,xc+38,118),fill='white')
        if kind=='oval':d.ellipse((xc-44,41,xc+44,119),fill='black')
        if kind=='square':d.rectangle(box,fill='black')
        if kind=='arc':d.arc(box,15,58,fill='black',width=4)
    im.save(src);decl=write_request(tmp_path,src,[new_item(k,[x-43,35,87,90]) for k,x in [('ring',65),('oval',190),('square',315),('arc',440)]])
    out=tmp_path/'review';propose(src,decl,out);rows=json.loads((out/'review.json').read_text())['items']
    assert all(r['status'].startswith('review_') and 'cx_cy_r_px' not in r for r in rows)
    assert 'concentric' in json.loads((out/'review.json').read_text())['boundary']

def test_mismatch_and_bad_box_create_no_deliverable(tmp_path):
    src=tmp_path/'src.png';Image.new('RGB',(95,90),'white').save(src);out=tmp_path/'never'
    for b,sha,reason in [([20,20,24,24],'0'*64,'hash'),([-1,2,25,26],None,'exceeds')]:
        with pytest.raises(ValueError,match=reason):propose(src,write_request(tmp_path,src,[new_item('m',b)],sha),out)
        assert not out.exists()
