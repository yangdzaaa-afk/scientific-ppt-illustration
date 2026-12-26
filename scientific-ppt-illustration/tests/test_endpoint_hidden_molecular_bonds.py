# SPDX-License-Identifier: MIT
"""Do not turn a fully eclipsed single bond into either ink or deleted chemistry."""
from hashlib import sha256
import json, math
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from lxml import etree as E

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from ball_stick_scene import AtomDisplay,BallStickCamera
from cylinder_bonds import (CylinderBondOptions,CylinderSolid,annotation_geometry,
                            prepare_cylinder_bonds,prepare_finite_cylinder,ray_cylinder)
from structure_data import parse_xyz
from scientific_ppt import run_request, plan_request
from edit_native import patch_pptx, N

Q='把附件中的分子结构画成原生可编辑的球棍图，使用 Jmol 样式，坐标单位为 Å，方位角 0°，仰角 0°。'
ATOMS=[('Mo',0,0,0),('O',0,0,1.72),('O',0,0,-1.78),('S',1.75,.8,.28),
       ('S',-1.75,-.8,-.28),('N',-.8,1.6,.38),('N',.8,-1.6,-.38),
       ('C',2.58,1.2,1.4),('C',-2.58,-1.2,-1.4)]
BONDS=[(1,i,1) for i in range(2,8)]+[(4,8,1),(5,9,1)]


def record(atoms,bonds):
    raw=str(len(atoms))+'\nsynthetic authored geometry\n'+''.join('%s %.9f %.9f %.9f\n'%a for a in atoms)
    top={'schema':'structure-bonds-v1','index_base':1,'source_sha256':sha256(raw.encode()).hexdigest(),
         'bonds':[dict(a=a,b=b,order=n) for a,b,n in bonds]}
    return raw,top


def slide(p):
    with ZipFile(p) as z:
        assert not any(n.startswith(('ppt/media/','ppt/embeddings/')) for n in z.namelist())
        return E.fromstring(z.read('ppt/slides/slide1.xml'))


def meta(n):
    return json.loads(n.xpath('./*/p:cNvPr//*[local-name()="metadata"]/text()',namespaces=N)[0])


def test_unified_molecule_retains_authored_hidden_topology_and_native_edit_identity(tmp_path):
    raw,top=record(ATOMS,BONDS)
    x=tmp_path/'model.xyz'; x.write_text(raw)
    j=tmp_path/'model.json'; j.write_text(json.dumps(top)); originals=[p.read_bytes() for p in (x,j)]
    p=tmp_path/'native.pptx'
    assert plan_request(Q,sources=[x,j])['source_binding']['state']=='bound_not_executed'
    result=run_request(Q,sources=[x,j],destination=p)
    assert result['status']=='succeeded'
    saved=result['artifacts']['result_1']['metadata']['report']['finite_molecule']['saved']
    assert saved['editable_atom_groups']==9 and saved['visible_native_rod_paths']==6
    assert saved['first_unissued_bond_strands']==[[1,0],[2,0]]
    root=slide(p); g=root.find('p:cSld/p:spTree/p:grpSp',N)
    info=meta(g)['metadata']['authored_finite_molecule']
    assert info['explicit_bonds']==[list(b) for b in BONDS] and info['source_elements']==[a[0] for a in ATOMS]
    assert info['source_sha256']==top['source_sha256']
    nodes=g.findall('p:grpSp',N); order=[meta(n)['identity'] for n in nodes]
    assert order.index(3)<order.index(1)<order.index(2)
    sides=[meta(n) for n in g.findall('p:sp',N)]
    assert [(m['bond_identity'],m['endpoints']) for m in sides]==[(i,list(b[:2])) for i,b in enumerate(BONDS,1) if i>2]
    h=tmp_path/'recolor.pptx'
    patch_pptx(p,h,[dict(slide=1,name='Molecule / atom 2',atom_rgb='9E3280')])
    changed=slide(h).find('p:cSld/p:spTree/p:grpSp',N)
    assert meta(changed)==meta(g)
    for a,b in zip(list(g),list(changed),strict=True):
        if a in nodes and meta(a)['identity']==2:
            assert meta(a)==meta(b) and E.tostring(a)!=E.tostring(b)
        else:
            assert E.tostring(a,method='c14n')==E.tostring(b,method='c14n')
    assert [p.read_bytes() for p in (x,j)]==originals


def plan(atoms,bonds,radii=None):
    raw,top=record(atoms,bonds);s=parse_xyz(raw,length_unit='angstrom',bonds=top)
    return prepare_cylinder_bonds(s,BallStickCamera(0,0,scale=100),
        tuple(AtomDisplay(a.index,r,'338899') for a,r in zip(s.atoms,radii or [.22]*len(atoms))),
        options=CylinderBondOptions(radius=.06))


@pytest.mark.parametrize('tilt',[0,.0004,-.0015])
@pytest.mark.parametrize('pair',[(1,2),(2,1)])
def test_near_and_far_endpoints_empty_but_queryable_finite_solid(tilt,pair):
    p=plan([('C',0,0,-1),('O',tilt,0,1)], [(*pair,1)])
    c,=p.cylinders;assert c.bond_identity==1 and c.endpoints==pair and not c.commands and not c.contour and c.fill is None
    assert json.loads(p.evidence)['endpoint_occluded_single_bonds']==[1]
    assert annotation_geometry(p)['bonds'][0]['endpoints']==pair
    # Independent ray along the centre of the forward planar cap.
    hit=ray_cylinder(c.surface,(tilt*100,0))
    assert hit[0]==pytest.approx(100,abs=1e-6) and hit[1]=='cap'
    assert ray_cylinder(c.surface,(30,0)) is None


@pytest.mark.parametrize('atoms,bonds,radii,message',[
    ([('C',0,0,-1),('O',0,0,1)],[(1,2,2)],None,'projection collapses'),
    ([('C',0,0,-1),('O',.0024,0,1)],[(1,2,1)],[.22,.061],'without proven'),
    ([('C',0,0,-1),('O',.08,0,1)],[(1,2,1)],None,'near-axial'),
    ([('C',0,0,-1),('O',0,0,1),('N',0,0,0)],[(1,2,1)],None,'nonincident'),
    ([('C',0,0,-1),('O',0,0,1),('N',-1,0,0),('N',1,0,0)],[(1,2,1),(3,4,1)],None,'exterior cylinders'),
])
def test_unresolved_multiple_strands_partial_exposure_and_intersections_still_refused(atoms,bonds,radii,message):
    with pytest.raises(ValueError,match=message):plan(atoms,bonds,radii)


def test_standalone_axial_solid_has_no_opaque_endpoint_proof():
    with pytest.raises(ValueError,match='near-axial'):
        prepare_finite_cylinder(CylinderSolid((0,0,-1),(0,0,1),.06),BallStickCamera(0,0))
