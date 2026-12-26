# SPDX-License-Identifier: MIT
"""Illustrative pair/radius rules, source fidelity, native output and image ownership."""
import hashlib
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from pptx import Presentation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from crystal_scene import load_structure
from periodic_display_contacts import request_policy, finite_contacts
from scientific_ppt import run_request

def poscar(tmp_path, lattice, sites, symbol='Cu',name='POSCAR'):
    s=tmp_path/name
    s.write_text('Synthetic test lattice, not experimental data\n1\n'+'\n'.join(' '.join(map(str,row)) for row in lattice)
                 +'\n'+symbol+'\n'+str(len(sites))+'\nDirect\n'+'\n'.join(' '.join(map(str,p)) for p in sites)+'\n')
    return s

def verify_ase(src,model,receipt):
    # Independent optional oracle; core tests/adapter do not import ASE.
    np=pytest.importorskip('numpy');ase=pytest.importorskip('ase')
    from ase.neighborlist import neighbor_list
    st=load_structure(src); ids={s.identity:i for i,s in enumerate(st.sites)}
    atoms=ase.Atoms([r.element for r in st.sites],scaled_positions=[tuple(v%1 for v in r.fractional) for r in st.sites],cell=st.lattice,pbc=True)
    rules={(a,b):(lo,hi) for a,b,lo,hi in receipt['distance_rules_angstrom']}
    i,j,S,d=neighbor_list('ijSd',atoms,{k:hi+1e-10 for k,(lo,hi) in rules.items()},self_interaction=False)
    def end(a,img):return (int(a),tuple(map(int,img)))
    expected={}
    for ii,jj,s,dd in zip(i,j,S,d):
        pair=tuple(sorted([atoms[int(ii)].symbol,atoms[int(jj)].symbol]))
        if not rules[pair][0]<=dd<=rules[pair][1]:continue
        key=tuple(sorted([end(ii,[0]*3),end(jj,s)]))
        expected[key]=dd
    refs={i:end(ids[id],image) for i,id,image in receipt['cell_image_map']}
    actual={tuple(sorted([refs[a],refs[b]])):d for a,b,d in receipt['contacts_angstrom']}
    assert set(expected)==set(actual)
    for key in actual: assert expected[key]==pytest.approx(actual[key],abs=1e-11)

def test_radius_diamond_and_guarded_native_edit(tmp_path):
    s=poscar(tmp_path,((0,1.7835,1.7835),(1.7835,0,1.7835),(1.7835,1.7835,0)),[(0,0,0),(.25,.25,.25)],'C','CONTCAR')
    data=s.read_bytes(); q='把 CONTCAR 画成 VESTA 风格的原生球棍图，按共价半径之和的 1.1 倍画示意连接，包含跨晶胞近邻'
    r=run_request(q,sources=[s],destination=tmp_path/'figure')
    assert r['status']=='succeeded',r
    m=r['artifacts']['result_1']['metadata']['report']['display_contacts']
    assert m['counts']['display_atoms']==8 and m['counts']['display_rods']==7
    assert m['source_sha256']==hashlib.sha256(data).hexdigest() and s.read_bytes()==data
    assert m['covalent_radii_angstrom']=={'C':.76} and set(round(d,4) for a,b,d in m['contacts_angstrom'])=={1.5446}
    path=tmp_path/'figure/scenes.pptx';out=tmp_path/'edit.pptx'
    assert not Presentation(path).slides[0].shapes._spTree.xpath('.//p:pic')
    op={'slide':1,'within_semantic_id':'distance-contacts','name':'distance-contacts / atom 1','atom_rgb':'67AD8E'}
    result=run_request('只修改已有 PPT 的填充颜色',sources=[path],operations=[op],destination=out)
    assert result['status']=='succeeded',result
    with ZipFile(path) as z1, ZipFile(out) as z2:
        assert set(z1.namelist())==set(z2.namelist())
        assert [n for n in z1.namelist() if z1.read(n)!=z2.read(n)]==['ppt/slides/slide1.xml']
    g=Presentation(path).slides[0].shapes[0];g2=Presentation(out).slides[0].shapes[0]
    assert [a.name for a,b in zip(g.shapes,g2.shapes) if a._element.xml!=b._element.xml]==['distance-contacts / atom 1']

@pytest.mark.parametrize('lattice,band,expected_images',[
  (((2.6,0,0),(0,2.6,0),(0,0,2.6)),'2.5–2.7',{(-1,0,0),(1,0,0),(0,-1,0),(0,1,0),(0,0,-1),(0,0,1)}),
  (((3.,0,0),(5.9,.5,0),(0,0,7.)),'0.48–0.55',{(-2,1,0),(2,-1,0)})])
def test_exact_image_bounds_even_outside_27_adjacent_cells(tmp_path,lattice,band,expected_images):
    s=poscar(tmp_path,lattice,[(0,0,0)]); model,m=finite_contacts(load_structure(s),request_policy(f'Cu–Cu {band} Å 包含跨晶胞近邻'))
    assert set(tuple(k) for _,_,k in m['cell_image_map'])==expected_images|{(0,0,0)}
    assert len(m['contacts_angstrom'])==len(expected_images)
    verify_ase(s,model,m)

def test_no_periodic_self_zero_no_implicit_outer_atoms_or_bond_order(tmp_path):
    s=poscar(tmp_path,((2.6,0,0),(0,2.6,0),(0,0,2.6)),[(0,0,0)]);st=load_structure(s)
    assert request_policy('画可编辑球棍图') is None
    with pytest.raises(ValueError,match='cross the cell'):finite_contacts(st,request_policy('Cu–Cu 2.5–2.7 Å'))
    for q in ('Cu–O 1.0–2.2 Å','Cu–Cu 4.4–4.41 Å'):
        with pytest.raises(ValueError):finite_contacts(st,request_policy(q+' 包含跨晶胞近邻'))
    with pytest.raises(ValueError):request_policy('禁止按Cu–Cu 2.5–3.0 Å')
    with pytest.raises(ValueError):request_policy('Cu–Cu 1–1 Å')
    with pytest.raises(ValueError):request_policy('按共价半径之和，同时 Cu–Cu 1–3 Å')
    with pytest.raises(ValueError):request_policy('Cu–Cu 1–3 Å 包含跨晶胞近邻 仅晶胞内')

def test_fail_on_coincident_missing_radius_or_candidate_exhaustion(tmp_path):
    for i,(symbol,cell,coords,q) in enumerate([
       ('Cu',2.6,[(0,0,0),(0,0,0)],'Cu–Cu 1–3 Å'),('Bk',4.,[(0,0,0)],'按共价半径之和'),
       ('Cu',.001,[(0,0,0)],'Cu–Cu 0–20 Å')]):
        p=poscar(tmp_path,((cell,0,0),(0,cell,0),(0,0,cell)),coords,symbol)
        with pytest.raises(ValueError):finite_contacts(load_structure(p),request_policy(q+' 包含跨晶胞近邻'))

def test_rock_salt_element_pair_does_not_create_like_element_rods(tmp_path):
    src=tmp_path/'POSCAR'
    src.write_text('Idealized NaCl, not a measurement\n1\n0 2.82 2.82\n2.82 0 2.82\n2.82 2.82 0\nNa Cl\n1 1\nDirect\n0 0 0\n.5 .5 .5\n')
    model,m=finite_contacts(load_structure(src),request_policy('Na–Cl 0.26–0.29 nm 包含跨晶胞近邻'))
    assert m['counts']['display_atoms']==14 and m['counts']['display_rods']==12
    for bond in model.bonds:
        assert {model.atoms[bond.a-1].element,model.atoms[bond.b-1].element}=={'Na','Cl'}
    assert all(d==pytest.approx(2.82) for _,_,d in m['contacts_angstrom'])
    verify_ase(src,model,m)


@pytest.mark.parametrize('shift', ['0.0', '0.3'])
@pytest.mark.parametrize('band', ['2.80–2.82', '2.82–2.84'])
def test_inclusive_shell_invariant_under_fractional_origin_shift(tmp_path, shift, band):
    # Primitive rocksalt: the six face-nearest neighbours have Cartesian
    # displacements (±a,0,0), (0,±a,0), (0,0,±a); a = 2.82 Å.
    src = tmp_path/'POSCAR'
    second = '0.5' if shift == '0.0' else '0.8'
    src.write_text('Synthetic shifted rocksalt\n1\n0 2.82 2.82\n2.82 0 2.82\n2.82 2.82 0\nNa Cl\n1 1\nDirect\n'
                   + ' '.join([shift]*3) + '\n' + ' '.join([second]*3) + '\n')
    original = src.read_bytes()
    _, metadata = finite_contacts(load_structure(src), request_policy(f'Na–Cl {band} Å 包含跨晶胞近邻'))
    refs = {i: (site, tuple(img)) for i, site, img in metadata['cell_image_map']}
    pairs = {frozenset((refs[i], refs[j])) for i, j, _ in metadata['contacts_angstrom']}
    towards_cl = {(-1,0,0),(0,-1,0),(0,0,-1),(-1,-1,0),(-1,0,-1),(0,-1,-1)}
    expected = {frozenset((('Na1',(0,0,0)),('Cl2',offset))) for offset in towards_cl}
    expected |= {frozenset((('Cl2',(0,0,0)),('Na1',tuple(-x for x in offset)))) for offset in towards_cl}
    assert pairs == expected and len(metadata['contacts_angstrom']) == 12
    assert all(abs(d - 2.82) < 3e-15 for _, _, d in metadata['contacts_angstrom'])
    assert src.read_bytes() == original
    # A truly excluded shell must not be brought back by the round-off rule.
    for wrong in ('2.80–2.81999999999', '2.82000000001–2.84'):
        with pytest.raises(ValueError, match='No distances match'):
            finite_contacts(load_structure(src), request_policy(f'Na–Cl {wrong} Å 包含跨晶胞近邻'))


def test_public_native_shell_at_declared_cutoff(tmp_path):
    src = tmp_path/'POSCAR'
    src.write_text('Synthetic rocksalt\n1\n0 2.82 2.82\n2.82 0 2.82\n2.82 2.82 0\nNa Cl\n1 1\nDirect\n'
                   '.30 .30 .30\n.80 .80 .80\n')
    original = src.read_bytes()
    q = '把 POSCAR 画成原生球棍图，Na–Cl 2.80–2.82 Å，包含跨晶胞近邻，方位角20，仰角15'
    result = run_request(q, sources=[src], destination=tmp_path/'native')
    assert result['status'] == 'succeeded'
    meta = result['artifacts']['result_1']['metadata']['report']['display_contacts']
    assert meta['counts']['display_rods'] == 12 and meta['counts']['display_atoms'] == 14
    deck = Presentation(tmp_path/'native/scenes.pptx')
    names = [s.name for s in deck.slides[0].shapes[0].shapes]
    assert sum('/ cylinder ' in name for name in names) == 12
    assert not deck.slides[0]._element.xpath('.//p:pic|.//p:oleObj')
    assert src.read_bytes() == original
