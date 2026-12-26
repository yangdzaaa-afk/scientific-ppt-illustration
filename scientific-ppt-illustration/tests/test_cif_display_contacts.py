# SPDX-License-Identifier: MIT
"""Author-declared distance contacts are the same operation on valid CIF and POSCAR coordinates."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile
import pytest
from pptx import Presentation
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import plan_request,run_request,_brief_result
from periodic_structure import PeriodicStructure
from crystal_scene import load_structure
from periodic_display_contacts import request_policy,finite_contacts,wants_contacts
QUARTZ=ROOT/'examples/data/r13-cod1011159-original.cif'
SALT=ROOT/'examples/data/r12-cod1000041-original.cif'

@pytest.mark.parametrize('f,rule,sites,atoms,rods',[
 (QUARTZ,'Si–O 1.45–1.8 Å，包含跨晶胞近邻',9,18,17),
 (QUARTZ,'Si–O 1.45–1.8 Å，仅晶胞内',9,9,7),
 (SALT,'Na–Cl 0.26–0.30 nm，仅晶胞内',8,8,12)])
def test_real_cif_expansion_and_original_bytes_survive_native_contacts(tmp_path,f,rule,sites,atoms,rods):
    src_sha=hashlib.sha256(f.read_bytes()).hexdigest();q='请把这个 CIF 绘制成原生球棍图，'+rule
    plan=plan_request(q,sources=f);assert plan['source_binding']['mode']=='crystal_structure'
    assert plan['source_binding']['source_sha256']==src_sha
    out=tmp_path/'bundle';res=run_request(q,sources=f,destination=out)
    assert res['status']=='succeeded', [n.get('error')for n in res['nodes']]
    b=_brief_result(res)['result']['metadata']['report'];assert b['display_contacts']['counts']['display_rods']==rods
    rec=json.loads((out/'scene.record.json').read_text())['source_scene']
    st=PeriodicStructure.from_record(rec['metadata']['periodic_source']);md=rec['metadata']['display_contact_plan'];assert st.sha256==md['periodic_record_sha256']
    assert len(st.sites)==sites and st.source_sha256==src_sha and st.source_text.encode()==f.read_bytes()
    assert st.source_format=='cif1-expanded' and json.loads(st.source_details)['operations']
    assert rec['objects'][0]['type']=='ball_stick' and md['counts']['display_atoms']==atoms and len(md['contacts_angstrom'])==rods
    assert md['coordinate_unit']=='angstrom' and 'NOT assigned chemical bonds' in md['meaning']
    deck=out/'scenes.pptx';assert Presentation(deck).slides[0].shapes[0].name=='distance-contacts'
    with ZipFile(deck)as z:assert not any(k.startswith('ppt/media/') for k in z.namelist())
    assert hashlib.sha256(f.read_bytes()).hexdigest()==src_sha

@pytest.mark.parametrize('tail',['','，包含跨晶胞近邻','，不要按 Si–O 1.45–1.8 Å 连接','，Si–O 1.45–1.8 Å、Si–Si 2.1–2.6 pm',
    '，Si–O 1.45–1.8 Å，仅晶胞内，包含跨晶胞近邻','，Si–O 1.45–1.8 Å，标注真实键角',
    '，Si–O 1.45–1.8 Å，生成可旋转模型','，Si–O 1.45–1.8 Å，Hybrid 混合交付',
    '，Si–O 1.45–1.8 Å，只读核对，不要生成PPT','，Si–O 1.45–1.8 Å，标出 (100) 晶面'])
def test_no_dot_only_pretend_success_or_unsatisfied_scope(tmp_path,tail):
    dst=tmp_path/'wrong';s=run_request('画这份 CIF 的原生球棍图'+tail,sources=QUARTZ,destination=dst)
    assert s['status']=='needs_input' and not dst.exists(),s['metadata']['route']

@pytest.mark.parametrize('phrase',['画晶胞点阵，不要画球棍图','只画点阵，别再画球棍模型'])
def test_zero_rod_plain_mode_is_not_changed(tmp_path,phrase):
    assert not wants_contacts(phrase)
    s=run_request('用 CIF '+phrase,sources=QUARTZ,destination=tmp_path/'plain')
    assert s['status']=='succeeded'
    rep=s['artifacts']['result_1']['metadata']['report'];assert 'display_contacts' not in rep and rep['structure']['site_count']==9

def test_chemistry_conditions_remain_strict(tmp_path):
    f=tmp_path/'supplied.cif';base='''data_explicit
_cell_length_a 4
_cell_length_b 4
_cell_length_c 4
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_IT_number 1
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
A1 Li 0 0 0 1
B1 F .5 0 0 0.5
'''
    q='将这个 CIF 绘成原生球棍图，Li–F 1.9–2.1 Å，仅晶胞内'
    for i,text in enumerate([base,base.replace('0 0 0.5','0 0 1')+'\nloop_\n_geom_bond_atom_site_label_1\n_geom_bond_atom_site_label_2\nA1 B1\n']):
        f.write_text(text);out=tmp_path/f'rejected-{i}';r=run_request(q,sources=f,destination=out)
        assert r['status']=='failed' and not out.exists()
    assert request_policy('Si–O 1.45–1.8 Å，仅晶胞内，不推断真实键级') is not None
    assert not wants_contacts('unit cell only, no ball-and-stick')

def test_native_contacts_do_not_create_a_directory_disguised_as_a_png(tmp_path):
    dst=tmp_path/'structure.png'
    r=run_request('以 CIF 绘制原生球棍图，Si–O 1.45–1.8 Å，仅晶胞内',sources=QUARTZ,destination=dst)
    assert r['status']=='failed' and not dst.exists()
    assert 'native contacts require a new .pptx' in str([n.get('error') for n in r['nodes']])
