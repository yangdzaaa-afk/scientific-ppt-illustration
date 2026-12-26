# SPDX-License-Identifier: MIT
from pathlib import Path
from hashlib import sha256
import json,math,sys
from zipfile import ZipFile
from lxml import etree as E
import pytest
from shapely.geometry import Polygon,MultiPolygon,box
from shapely import set_precision
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from structure_data import read_single_sdf_v2000
from molecular_file_request import bind,parse
from scientific_ppt import run_request
from ball_stick_scene import BallStickCamera
from cylinder_bonds import _native,CylinderBondBudget
from sphere_portable import request_edit
from edit_native import N

Q='把这份 3D SDF 按给定原子坐标、键表和键级画成一页原生可编辑的 Jmol 哑光球棍图，采用方位角 36°、仰角 24°（中心指向观察者，方位从 +X 向 +Y、仰角从 XY 面向 +Z），不补键、不优化结构。'
EDIT='请在已保存的 PPTX 副本中，只把第 1 页“Molecule”组内源原子 2（Cl）的基色改为 RGB(162, 103, 191)，其他原子及所有键保持不变。'
def source(tmp):
    # Two distinct Cl sites, noncoplanar ligand, and a first CTAB charge followed by inert SD values.
    pts=[('Pt',.1,.3,-.1),('Cl',1.81,.27,.61),('Cl',-1.62,.22,-.61),('N',-.18,1.65,1.1),('F',.53,-1.5,-.7)]
    c='Test\n'+' '*20+'3D\nCoordinates in angstrom; explicit bonds.\n  5  4  0  0  0  0            999 V2000\n'
    c+=''.join(f'{x:10.4f}{y:10.4f}{z:10.4f} {e:<3} 0  0\n' for e,x,y,z in pts)
    c+=''.join(f'{1:3d}{j:3d}{1:3d}  0\n' for j in range(2,6))+'M  CHG  1   1   1\nM  END\n'
    text=c+'>  <DISPLAY_ID> (1)\nmetals-001\n\n>  <ANNOTATION>\nexample only; do not treat this field as topology\n\n$$$$\n'
    p=tmp/'metal.sdf';p.write_bytes(text.encode());return p,c,text
def read(p):return read_single_sdf_v2000(p,length_unit=None)
@pytest.mark.parametrize('crlf',[False,True])
def test_single_sdfile_exact_container_and_ctab_bytes(tmp_path,crlf):
    p,c,t=source(tmp_path)
    if crlf:c=c.replace('\n','\r\n');t=t.replace('\n','\r\n');p.write_bytes(t.encode())
    d,sd=read(p);assert d.source_sha256==sha256(t.encode()).hexdigest() and sd['ctab_sha256']==sha256(c.encode()).hexdigest()
    assert sd['data_fields']==['DISPLAY_ID','ANNOTATION'] and d.atoms[0].charge==1 and d.source_format=='single-sdf-v2000-3d'
    assert d.source_records[-1]=='$$$$' and sum(b.order for b in d.bonds)==4
    assert read_single_sdf_v2000(p,length_unit='Å')[0].atoms==d.atoms


@pytest.mark.parametrize('fault',['multi','after','no-end','double-header','unknown-property','2d','v3000','bad_charge','duplicate','unit','false-unit','mismatched_sha'])
def test_ambiguous_or_unsupported_sdf_never_publishes(tmp_path,fault):
    p,c,t=source(tmp_path);q=Q
    if fault=='multi':t+=t
    if fault=='after':t+='unexpected'
    if fault=='no-end':t=t.replace('$$$$','')
    if fault=='double-header':t=t.replace('metals-001\n\n','metals-001\n')
    if fault=='unknown-property':t=t.replace('M  END','M  RAD  1   1   2\nM  END')
    if fault=='2d':t=t.replace('3D','2D')
    if fault=='v3000':t=t.replace('V2000','V3000')
    if fault=='bad_charge':t=t.replace('   1   1\nM  END',' 999   1\nM  END')
    if fault=='duplicate':t=t.replace('<ANNOTATION>','<DISPLAY_ID>')
    if fault=='unit':q=q.rstrip('。')+'，坐标单位为 nm。'
    if fault=='false-unit':t=t.replace('Coordinates in angstrom; explicit bonds.','Unknown units. Do not assume coordinates in angstrom.')
    p.write_bytes(t.encode())
    if fault=='mismatched_sha':
        with pytest.raises(ValueError,match='frozen'):bind([p],q,{p.resolve():'0'*64})
        return
    dest=tmp_path/'bad.pptx';r=run_request(q,sources=[p],destination=dest)
    assert r['status']!='succeeded' and not dest.exists()


def test_source_ordinal_plus_element_edit_and_unchanged_native_neighbors(tmp_path):
    p,c,t=source(tmp_path);q=Q.rstrip('。')+'，保留按源编号单独改原子基色。';dest=tmp_path/'issued.pptx'
    assert run_request(q,sources=[p],destination=dest)['status']=='succeeded'
    before=dest.read_bytes();changed=tmp_path/'new.pptx'
    assert run_request(EDIT,sources=[dest],destination=changed)['status']=='succeeded'
    assert dest.read_bytes()==before and p.read_text()==t
    with ZipFile(dest) as a,ZipFile(changed) as b:
        slide='ppt/slides/slide1.xml';assert [k for k in a.namelist() if a.read(k)!=b.read(k)]==[slide]
        def root(z):return E.fromstring(z.read(slide))
        x,y=root(a),root(b)
        name='Molecule / atom 2';pick=lambda r:r.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@name=$n]]',namespaces=N,n=name)[0]
        old,new=pick(x),pick(y);new.getparent().replace(new,old.__copy__());assert E.tostring(x,method='c14n')==E.tostring(y,method='c14n')
    bad=tmp_path/'wrong.pptx';assert run_request(EDIT.replace('（Cl）','（F）'),sources=[dest],destination=bad)['status']!='succeeded' and not bad.exists()
    assert request_edit(EDIT.replace('103, 191','999, 191')) is None


def test_camera_is_a_named_world_frame_without_mutating_xyz_and_legacy_records_unchanged():
    old=BallStickCamera(0,0,scale=1);assert old.basis[2]==(0.,0.,1.) and 'azimuth_frame' not in old.record()
    new=BallStickCamera(90,0,scale=1,screen_y_sign=-1,azimuth_frame='xy_from_x_toward_y')
    assert new.basis[2]==pytest.approx((0,1,0)) and new.basis[1]==pytest.approx((0,0,-1))
    pt=[.3,1.4,-2.1];proj=new.project(pt);assert new.world(*proj)==pytest.approx(pt)
    with pytest.raises(ValueError):BallStickCamera(azimuth_frame='guessed')
    for q in (Q.replace('+X 向 +Y','+Y 向 +X'),Q.replace('36°','36弧度'),Q.replace('不补键','猜键'),Q.replace('不优化结构','反转手性')):
        with pytest.raises(ValueError):parse(q)


def test_point_touching_artifact_is_not_a_real_extra_rod_component():
    # A measured minimal six-vertex connected tip. The coordinate shift changes no shape.
    v=[(19.48423325,1.1076626),(19.47654214,1.12900664),(19.43730019,1.24316552),(19.41931142,1.29858638),(19.52117321,1.00243031),(.76335473,.2342337)]
    original=Polygon(v);first=set_precision(original,.001)
    assert original.is_valid and original.boundary.is_simple and first.geom_type=='MultiPolygon' and not first.boundary.is_simple
    cmd,poly=_native(original,CylinderBondBudget());assert len(poly)==1 and cmd
    delivered=Polygon(*poly[0]);assert original.boundary.hausdorff_distance(delivered.boundary)<.0035
    higher=Polygon([(x+32,y+4) for x,y in v]);_,parts=_native(MultiPolygon([original,higher]),CylinderBondBudget());assert len(parts)==2
    # A genuine island below output precision cannot be discarded to make a deck.
    with pytest.raises(ValueError):_native(MultiPolygon([box(0,0,20,20),box(25,0,25.0004,1)]),CylinderBondBudget())
