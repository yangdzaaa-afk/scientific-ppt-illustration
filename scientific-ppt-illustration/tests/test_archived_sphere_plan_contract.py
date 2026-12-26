# SPDX-License-Identifier: MIT
"""Immutable foreign plan is a refusal witness, NEVER missing authority for the archived slide."""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N, patch_pptx, read_inventory
from scientific_ppt import run_request
from sphere_portable import NS

ARCHIVE=ROOT/'docs/gallery/3d-structures/benzaldehyde-native.pptx'
ARCHIVE_SHA='93b606f6ba2c8e3a866fec9bde89e1d8d595e8285408e87fc6db6a0638835539'
ISSUED5='b4b1c104a1823cfffa4b7d9326f0d92890216e6e0fc078707f952ce4006a7047'
FOREIGN5='e054dd099cddf5b097d595232a85e1bc720aeb7e5890fc4ab3a5e0587ee5e1be'
OP5={'slide':1,'within':'benzaldehyde-native','metadata':{'kind':'ball_stick_atom','identity':5},'atom_rgb':'007A84'}
ISSUE='将场景JSON编译为支持跨环境球体改色的原生PPTX'
def H(data):return sha256(data).hexdigest()
def canonical(n):return E.tostring(n,method='c14n',exclusive=True)
def legacy5():
    assert H(ARCHIVE.read_bytes())==ARCHIVE_SHA
    with ZipFile(ARCHIVE) as z:
        root=E.fromstring(z.read("ppt/slides/slide1.xml"));pres=E.fromstring(z.read("ppt/presentation.xml"))
    assert not pres.xpath('./p:extLst/p:ext[@uri=$uri]',namespaces=N,uri=NS)
    g,=root.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@id="56"]]',namespaces=N)
    record=json.loads(g.find('p:nvGrpSpPr/p:cNvPr',N).get('descr'))
    assert record['plan_sha256']==ISSUED5 and 'layers' not in record and 'budget' not in record
    assert [json.loads(x.get('descr'))['role'] for x in g.findall('p:sp/p:nvSpPr/p:cNvPr',N)]==['base','diffuse','specular','rim']
    return record

def test_unissued_original_atom5_cannot_be_adopted_for_portable_edits(tmp_path):
    legacy5()
    q='把第1页“benzaldehyde-native”内编号5原子的基色改为 #007A84';dest=tmp_path/'forbidden.pptx'
    v=run_request(q,sources=[ARCHIVE],destination=dest);assert v['status']=='needs_input'
    issue=str(v['action_registry']['missing_parameters'])
    assert 'issu' in issue.lower() or '未签发' in issue
    assert not dest.exists() and H(ARCHIVE.read_bytes())==ARCHIVE_SHA
    # Low-level explicit portable operation must also refuse even on the original Windows generator.
    with pytest.raises(ValueError,match="issu|marker|portable|receipt"):
        patch_pptx(ARCHIVE,dest,[{k:v for k,v in OP5.items() if k!='atom_rgb'}|{'portable_sphere_rgb':'007A84'}])
    assert not dest.exists()

def test_real_recorded_foreign_numerical_plan_is_not_the_archived_plan(tmp_path,monkeypatch):
    import sphere_material
    original=legacy5()
    # Exact full result recorded on the unchanged 6c7e51c Linux/CPython
    # generator from this atom's own inputs, after its documented CRLF source
    # normalization. Not the original archived plan; use it as an independent
    # immutable TEST VECTOR so this refusal is deterministic on either host.
    raw=(ROOT/'tests/fixtures/benzaldehyde-atom5-foreign-replay.json').read_bytes().rstrip(b'\n')
    assert H(raw)==FOREIGN5!=ISSUED5; foreign=json.loads(raw)
    assert all(foreign[k]==original[k] for k in ('source','frame','material','limits','cost','model'))
    assert len(foreign['layers'])==4 and foreign['budget'] and foreign['bounds']
    class CapturedPlan:
        @property
        def source(self): return deepcopy(foreign['source'])
        @property
        def sha256(self): return H(raw)
    calls=[]
    def read_captured(frame,material):
        assert not calls, 'do not create a replacement after rejecting a foreign plan'
        assert json.loads(json.dumps(asdict(frame)))==original['frame']
        assert json.loads(json.dumps(asdict(material)))==original['material']
        calls.append(True);return CapturedPlan()
    monkeypatch.setattr(sphere_material,'prepare_sphere',read_captured)
    dest=tmp_path/'forbidden.pptx'
    with pytest.raises(ValueError,match="runtime cannot reproduce the recorded sphere plan exactly"):
        patch_pptx(ARCHIVE,dest,[OP5])
    assert calls==[True] and not dest.exists() and H(ARCHIVE.read_bytes())==ARCHIVE_SHA


def authored(kind):
    if kind=='benzaldehyde':
        data=json.loads((ROOT/'tests/fixtures/benzaldehyde-structure.json').read_bytes())
        owner='Benzaldehyde-roundtrip';atom=5;camera={'origin':[440,200],'scale':78,'automatic_view':True};expected_atoms=14
    else:
        from structure_data import parse_xyz
        # Explicit synthetic tetrahedral display fixture, not a measured specimen.
        xyz='5\nSynthetic tetrahedron, geometry only\nC 0 0 0\nH 0.63 0.63 0.63\nH -0.63 -0.63 0.63\nH -0.63 0.63 -0.63\nH 0.63 -0.63 -0.63\n'
        side={'schema':'structure-bonds-v1','index_base':1,'bonds':[{'a':1,'b':i,'order':1} for i in range(2,6)]}
        data=parse_xyz(xyz,bonds=side,length_unit='angstrom').record()
        # Explicit oblique camera avoids a tangent projected island in the
        # symmetric automatic view. That unsupported view is NOT relaxed.
        owner='Tetrahedral-control';atom=2;camera={'origin':[452,260],'scale':114,'azimuth':25,'elevation':16};expected_atoms=5
    assert len(data['atoms'])==expected_atoms
    return ({'schema_version':1,'page':{'width':900,'height':540},'objects':[
        {'id':'paper','type':'rect','geometry':{'x':0,'y':0,'width':900,'height':540},'style':{'fill':'F4F5F6','stroke':None}},
        {'id':owner,'type':'ball_stick','geometry':{'structure':data,'camera':camera,'style':'vesta','chemistry':'organic'}}
    ]},owner,atom)


def projection(svg,identifier):
    s=deepcopy(svg);g,=s.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@id=$id]]',namespaces=N,id=str(identifier))
    roles=[];palette=[]
    for c in [g.find('p:nvGrpSpPr/p:cNvPr',N),*g.findall('p:sp/p:nvSpPr/p:cNvPr',N)]:
        desc=json.loads(c.attrib.pop('descr'))
        if 'role' in desc:roles.append(desc['role'])
    paths=g.findall('.//a:custGeom/a:pathLst/a:path',N)
    for c in g.findall('p:sp/p:spPr/a:gradFill/a:gsLst/a:gs/a:srgbClr',N):
        palette.append(c.attrib.pop('val'))
    # Masks only pigment + its derived provenance. EMU positions, path
    # commands, alpha, group transforms, drawing/depth order, other atoms,
    # bonds and page artwork remain in the exact XML comparison.
    return canonical(s),palette,roles,len(paths)

def saved(p):
    with ZipFile(p) as z:
        return E.fromstring(z.read('ppt/slides/slide1.xml')),{n:H(z.read(n)) for n in z.namelist() if n!='ppt/slides/slide1.xml'}


@pytest.mark.parametrize('case',['benzaldehyde','tetrahedron'])
def test_new_author_issuance_makes_requested_atom_exactly_reeditable(case,tmp_path):
    scene,owner,atom=authored(case);src=tmp_path/'author-scene.json';src.write_text(json.dumps(scene))
    inp=H(src.read_bytes());dest=tmp_path/'new-author-issued.pptx'
    assert run_request(ISSUE,sources=[src],destination=dest)['status']=='succeeded'
    rows=read_inventory(dest)['slides'][0]['shapes'];selected=[r for r in rows if r['metadata'].get('kind')=='cylinder_bond_atom' and r['metadata'].get('identity')==atom]
    assert len(selected)==1 and any(r['metadata'].get('kind')=='cylinder_bond_side' for r in rows)
    target=selected[0]['shape_id'];start,other=saved(dest)
    with ZipFile(dest) as z:page=E.fromstring(z.read('ppt/presentation.xml')).find('p:sldSz',N)
    assembly,=start.xpath('./p:cSld/p:spTree/p:grpSp[p:nvGrpSpPr/p:cNvPr[@name=$owner]]',owner=owner,namespaces=N)
    transform=assembly.find('p:grpSpPr/a:xfrm',N);offset=transform.find('a:off',N);ext=transform.find('a:ext',N)
    assert all(0<=int(offset.get(k)) and int(offset.get(k))+int(ext.get('c'+k))<=int(page.get('c'+k)) for k in ('x','y'))
    mask0,original,roles,count=projection(start,target)
    assert set(roles)=={'base','diffuse','specular','rim'} and count>3 and not start.findall('.//p:pic',N)
    g,=start.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@id=$id]]',namespaces=N,id=str(target))
    base=json.loads(g.find('p:nvGrpSpPr/p:cNvPr',N).get('descr'))['material']['base_rgb']
    request=lambda c:f'把第1页“{owner}”内编号{atom}原子的基色改为 #{c}'
    prior=dest;last=original;start_hash=H(dest.read_bytes())
    for k,c in enumerate(('0D8182','E78822',base)):
        path=tmp_path/f'round{k+1}.pptx';prior_hash=H(prior.read_bytes());state=run_request(request(c),sources=[prior],destination=path)
        assert state['status']=='succeeded' and H(prior.read_bytes())==prior_hash
        current,members=saved(path);mask,pa,rs,n=projection(current,target)
        assert members==other and mask==mask0 and rs==roles and n==count and pa!=last
        node,=current.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@id=$id]]',namespaces=N,id=str(target))
        assert json.loads(node.find('p:nvGrpSpPr/p:cNvPr',N).get('descr'))['material']['base_rgb']==c
        prior=path;last=pa
    assert canonical(current)==canonical(start) and last==original and H(src.read_bytes())==inp and H(dest.read_bytes())==start_hash
