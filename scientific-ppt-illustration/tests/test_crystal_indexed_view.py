# SPDX-License-Identifier: MIT
"""Public crystal projection: separate direct directions from reciprocal normals."""
import json
from hashlib import sha256
from pathlib import Path
import sys
import numpy as np
from pptx import Presentation
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from crystal_scene import options_from_request, unpack_indexed_camera, load_structure
from scientific_ppt import run_request,_brief_result

A=np.array([[6,.2,1],[1.2,5.4,.8],[2.2,-.4,7.]])
F=np.array([[.15,.15,.1],[.4,.15,.35],[.27,.61,.72]])
Q='把 POSCAR 画成可编辑的原生晶胞和原子点阵，'

def source(p,a=A,f=F):
    p.write_text('\n'.join(['Synthetic asymmetric source','1',
        *[' '.join(map(str,v)) for v in a],'Cu Ag O','1 1 1','Direct',
        *[' '.join(map(str,u)) for u in f]])+'\n');return p

def basis(view):
    v=view/np.linalg.norm(view);h=np.hypot(v[0],v[2])
    right=np.array([v[2],0,-v[0]])/h if h>1e-12 else np.array([1,0,0])
    return np.array([right,-np.cross(v,right),v])

def native_md(shape):
    return json.loads(next(shape._element[0][0].iter('{urn:scientific-ppt-illustration:semantic}metadata')).text)

def centres(grp):
    out={}
    for s in grp.shapes:
        if ' / atom_point ' in s.name:
            out[native_md(s)['periodic_site']]=[(s.left+s.width/2)/10160,(s.top+s.height/2)/10160]
    return out

@pytest.mark.parametrize('text,normal,coeff,section',[
    ('从 [1 0 1] 晶向看向原点',False,[1,0,1],False),
    ('从 [−1 0 −1] 晶向看向原点',False,[-1,0,-1],False),
    ('从 (101) 晶面的正法向看向原点',True,[1,0,1],False),
    ('标出 (010) 晶面；从 (101) 晶面的正法向看向原点',True,[1,0,1],True)])
def test_true_saved_crystal_projection(tmp_path,text,normal,coeff,section):
    p=source(tmp_path/'POSCAR');h=sha256(p.read_bytes()).hexdigest();out=tmp_path/'out'
    st=run_request(Q+text+'。',sources=[p],destination=out)
    assert st['status']=='succeeded',st
    scene=json.loads((out/'scene.record.json').read_bytes())['source_scene']
    g=scene['objects'][0]['geometry'];c=g['camera'];r=scene['metadata']['indexed_view']
    assert r['kind']==('reciprocal_plane_normal' if normal else 'direct_direction')
    assert r['indices']==coeff and r['source_sha256']==h==sha256(p.read_bytes()).hexdigest()
    assert [m['hkl'] for m in g.get('planes',[])]==([[0,1,0]] if section else [])
    v=np.linalg.solve(A,coeff) if normal else np.array(coeff)@A
    B=basis(v);assert np.max(abs(B[2]-r['unit_toward_observer']))<5e-12
    b=_brief_result(st);assert b['result']['metadata']['report']['indexed_view']['indices']==coeff and not b['deliverable_ready']
    grp=Presentation(out/'scenes.pptx').slides[0].shapes[0];assert native_md(grp)['metadata']['indexed_view']==r
    pts=centres(grp);exp=F@A@B.T; names=['Cu1','Ag2','O3']
    for n,row in zip(names,exp):
        assert np.linalg.norm(pts[n]-(np.array(c['origin'])+c['scale']*row[:2]))<.0003
    assert list(pts)==[names[i] for i in np.argsort(exp[:,2])]
    if not normal:assert np.linalg.norm(np.array(pts['Cu1'])-pts['Ag2'])<.0003
    assert not grp._element.xpath('.//p:pic|.//p:oleObj')

@pytest.mark.parametrize('kind,indices,coeff',[
    ('晶向','[1 0 -1 1]',[2,1,1]),('正法向','(1 0 -1 1)',[1,0,1]),
    ('晶向','[0001]',[0,0,1])])
def test_hex_four_index_conversion(tmp_path,kind,indices,coeff):
    a=np.array([[4,0,0],[-2,2*3**.5,0],[0,0,6.]])
    st=load_structure(source(tmp_path/'POSCAR',a))
    c=options_from_request('从 '+indices+kind+'看向原点。',structure=st)['camera']
    xyz=np.array(coeff)@a if kind=='晶向' else np.linalg.solve(a,coeff)
    assert c['indexed_view']['three_axis_coefficients']==coeff
    assert c['indexed_view']['unit_toward_observer']==pytest.approx(xyz/np.linalg.norm(xyz),abs=1e-12)

@pytest.mark.parametrize('bad',[
    '从 [000] 晶向看向原点','从 [1 0 -1 1] 晶向看向原点','从 (1 0 1 1) 正法向看向原点',
    '从 [1.5 0 1] 看向原点','从 <110> 晶向看向原点','沿[001]晶带轴投影','从 (101) 晶面看向原点',
    '不要从 [1 0 1] 晶向看向原点','从 [001] 晶向看向原点，再从 [010] 晶向看向原点',
    '方位角5°，从 [001] 晶向看向原点','从 [001] 晶向看向原点，屏幕滚转30度',
    '只读核查，从 [001] 晶向看向原点','从 [001] 方向看向原点的箭头'])
def test_ambiguous_or_unrequested_view_refused_before_writing(tmp_path,bad):
    p=source(tmp_path/'POSCAR');out=tmp_path/'bad'
    st=run_request(Q+bad,sources=[p],destination=out)
    assert st['status']!='succeeded' and not out.exists(),st['status']

def test_explicit_angles_and_source_binding(tmp_path):
    p=source(tmp_path/'POSCAR');st=load_structure(p)
    assert options_from_request('生成晶胞，方位角20，仰角15',structure=st)=={'camera':{'azimuth':20.,'elevation':15.}}
    c=options_from_request('从 [001] 晶向看向原点',structure=st)['camera']
    stale=dict(c,azimuth=0);assert c['azimuth']!=0
    with pytest.raises(ValueError,match='bound source'):unpack_indexed_camera(st,stale)
    p.write_text(p.read_text().replace('6.0 0.2 1.0','6.0 0.3 1.0'))
    with pytest.raises(ValueError,match='bound source'):unpack_indexed_camera(load_structure(p),c)


def test_contact_deck_uses_same_signed_lattice_frame_and_real_sphere_geometries(tmp_path):
    pytest.importorskip('shapely',minversion='2')
    src=source(tmp_path/'POSCAR');out=tmp_path/'contact'
    q='把 POSCAR 画成原生球棍图，Cu–O 5.5–7.5 Å，仅晶胞内，从 (101) 晶面的正法向看向原点。'
    st=run_request(q,sources=[src],destination=out);assert st['status']=='succeeded'
    obj=json.loads((out/'scene.record.json').read_bytes())['source_scene']['objects'][0]
    c=obj['geometry']['camera'];B=basis(np.linalg.solve(A,[1,0,1]))
    assert c['screen_y_sign']==-1 and obj['metadata']['indexed_view']['kind']=='reciprocal_plane_normal'
    g=Presentation(out/'scenes.pptx').slides[0].shapes[0]
    assert sum(' / cylinder ' in s.name for s in g.shapes)==1
    count=0
    for gr in g.shapes:
        if ' / atom ' not in gr.name:continue
        i=native_md(gr)['identity']-1;leaf=next(s for s in gr.shapes if s.name.endswith('base-00'))
        xy=np.array([leaf.left+leaf.width/2,leaf.top+leaf.height/2])
        xf=gr._element.grpSpPr.xfrm
        assert (xf.off.x,xf.off.y,xf.ext.cx,xf.ext.cy)==(xf.chOff.x,xf.chOff.y,xf.chExt.cx,xf.chExt.cy)
        if xf.get('flipV')=='1':xy[1]=2*gr.top+gr.height-xy[1]
        assert np.linalg.norm(xy/10160 - (c['origin']+np.array(F[i]@A@B[:2].T)*c['scale']))<.01
        count+=1
    assert count==3
