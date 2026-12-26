# SPDX-License-Identifier: MIT
"""Bind source fractional levels to native section geometry, inclusive membership and saved shapes."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest
from pptx import Presentation
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import run_request,_brief_result
from crystal_scene import options_from_request
from crystal_geometry import BasisSite,CrystalError,CrystalStyle,Lattice,MillerSlice,Supercell,prepare_crystal
from spatial_geometry import Camera

Q='把 POSCAR 画成可编辑的原生晶胞和原子点阵，'
SL='标注 (110) 晶体切层，分数层位 0.25 到 0.3，圈出层内原子。'
F=[('0.1','0.2','.15'),('0.15','0.1','.47'),('0.3000000000000001','0','.68'),('0.12','0.79','.23')]
ELS=['Cu','Ag','Co','Ni']


def source(folder,shift=False):
    folder.mkdir();src=folder/'POSCAR';rows=[]
    for row in F:
        rows.append(' '.join(str(float(Fraction(v)+(i-1 if shift else 0))) for i,v in enumerate(row)))
    src.write_text('\n'.join(['Synthetic oblique source','1','4.6 0 0','1.1 4.5 0','.6 1.2 5.4',' '.join(ELS),'1 1 1 1','Direct',*rows])+'\n')
    return src


def md(shape):return json.loads(next(shape._element[0][0].iter('{urn:scientific-ppt-illustration:semantic}metadata')).text)


@pytest.mark.parametrize('shift',[True,False])
def test_saved_interval_includes_both_decimal_boundaries_but_not_nearby_outside(tmp_path,shift):
    src=source(tmp_path/'input',shift);out=tmp_path/'slice.pptx'
    state=run_request(Q+SL,sources=[src],destination=out);assert state['status']=='succeeded'
    rep=_brief_result(state)['result']['metadata']['report']['miller_sections']
    assert rep['source_sha256']==sha256(src.read_bytes()).hexdigest() and rep['slices']==[{'hkl':[1,1,0],'lower':.25,'upper':.3}]
    g=Presentation(out).slides[0].shapes[0];items=[md(s) for s in g.shapes]
    pts=[m for m in items if m['role']=='atom_point'];marks=[m for m in items if m['role']=='slice_atom_mark']
    assert len(pts)==4 and {m['source_site']['element'] for m in marks}=={'Cu','Ag'}
    assert {m['source_site']['element']:m['slice_membership'] for m in pts}=={'Cu':[0],'Ag':[0],'Co':[],'Ni':[]}
    sections=[m for m in items if m['role']=='miller_section'];assert [(m['boundary_role'],m['offset']) for m in sections]==[('lower',.25),('upper',.3)]
    assert all(m['hkl']==[1,1,0] for m in sections)


def test_source_multiple_intervals_and_nonprimitive_miller_plane(tmp_path):
    src=source(tmp_path/'input');r=options_from_request('标注 (002) 晶面，分数层位 1/4；'+SL)
    assert r['planes'][0]['hkl']==[0,0,2] and r['planes'][0]['offset']==.25
    out=tmp_path/'two.pptx';s=run_request(Q+SL+'标注 (001) 晶体切层，分数层位 0.1 到 0.5。',sources=[src],destination=out)
    assert s['status']=='succeeded'
    marks=[md(x) for x in Presentation(out).slides[0].shapes[0].shapes if ' / slice_atom_mark ' in x.name]
    assert [(m['source_site']['element'],m['slice_membership']) for m in marks if m['source_site']['element']=='Cu']==[('Cu',[0,1])]


@pytest.mark.parametrize('q',['标注 (110) 晶体切层。','标注晶体切层，分数层位 0.25 到 0.6。','只读检查'+SL,
    SL.replace('0.25 到 0.3','0.3 到 0.25'),SL+'仅保留层内原子。',SL.replace('0.3，','0.3 nm，'),
    SL.replace('0.3，','0.3 到 0.6，'),SL.replace('0.3，','1/3，'),
    SL.replace('(110)','(100)和(010)'),SL.replace('0.3，','0.3，单位：Å，'),
    '标注 (001) 晶面，沿法线偏移 2 nm。','标出 (001) 厚 3 Å 的薄片。','标注 (001) 晶面，z=0.25。'])
def test_ambiguous_bounds_units_or_request_do_not_fall_back_to_half_plane(q):
    with pytest.raises(ValueError):options_from_request(Q+q)


def test_cannot_override_atom_membership_with_another_source_site():
    f=(.1,.2,.15);b=BasisSite('A','Cu',f,'889999')
    with pytest.raises(CrystalError,match='exact periodic'):
        prepare_crystal(Lattice((4,0,0),(0,5,0),(0,0,6),'angstrom'),[b],Supercell((1,1,1)),Camera(),
            reciprocal_two_pi=False,slices=[MillerSlice((1,1,0),.2,.3,'slice')],source_fractions=[(.11,.2,.15)])
