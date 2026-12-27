# SPDX-License-Identifier: MIT
"""External CIF identities are not a scientific script language or a request to rename a site."""
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile
import json,sys
from lxml import etree as E
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from edit_native import N,_identity,_metadata


def cif(path,first,second):
    lines=['data_synthetic','_space_group_IT_number 1','_cell_length_a 7','_cell_length_b 8','_cell_length_c 9',
           '_cell_angle_alpha 90','_cell_angle_beta 90','_cell_angle_gamma 90','loop_','_atom_site_label',
           '_atom_site_type_symbol','_atom_site_fract_x','_atom_site_fract_y','_atom_site_fract_z','_atom_site_occupancy',
           f"'{first}' W .32 .34 .12 1",f"'{second}' W .32 .34 .72 1","'O3' O .8 .8 .45 1"]
    path.write_text('\n'.join(lines)+'\n');return path


def get(path):
    with ZipFile(path) as z:
        assert not any(x.startswith('ppt/media/') for x in z.namelist())
        root=E.fromstring(z.read('ppt/slides/slide1.xml'))
    return root


def labels(root):
    return {m['periodic_site']:s for s in root.xpath('//p:sp',namespaces=N)
            if (m:=_metadata(_identity(s))).get('role')=='atom_label'}


def canon(n):return E.tostring(n,method='c14n')


@pytest.mark.parametrize('special,plain',[('M_{ap}','Map'),('Peak^{A}','PeakA'),('V_RHE','VRHE')])
@pytest.mark.parametrize('callouts',[False,True])
def test_public_projection_retains_ids_and_saved_display_edit_stays_local(tmp_path,special,plain,callouts):
    p=cif(tmp_path/'model.cif',special,plain);original=p.read_bytes();pp=tmp_path/'native.pptx'
    q='把 CIF 画成可编辑的原生晶胞和原子点阵，从 [001] 晶向看向原点'+('，用引线错开重叠的原子标签' if callouts else '')+'。'
    assert run_request(q,sources=p,destination=pp)['status']=='succeeded'
    root=get(pp); sites=labels(root)
    key=next(k for k in (special,special+'@1') if k in sites);other=next(k for k in (plain,plain+'@1') if k in sites)
    leaf=sites[key];run,=leaf.findall('p:txBody/a:p/a:r',N);t=run.find('a:t',N)
    assert run.find('a:rPr',N).get('baseline') is None and key in t.text
    assert other in ''.join(sites[other].xpath('.//a:t/text()',namespaces=N))
    assert len([s for s in root.xpath('//p:sp',namespaces=N) if _metadata(_identity(s)).get('role')=='periodic_site_label_leader'])==int(callouts)
    new=t.text.replace(key,'Node A')
    dest=tmp_path/'display-copy.pptx';name=_identity(leaf).get('name')
    assert run_request(f'把第1页标签“{name}”的文字改为“{new}”',sources=pp,destination=dest)['status']=='succeeded'
    after=get(dest);edited=labels(after)[key].find('p:txBody/a:p/a:r/a:t',N)
    assert edited.text==new and original==p.read_bytes()
    edited.text=t.text
    assert canon(root)==canon(after)


def test_source_style_permissions_are_not_transferred_to_unbound_or_modified_braced_text(tmp_path):
    from named_label_edit import _preflight
    p=cif(tmp_path/'model.cif','M_{ap}','Map');pp=tmp_path/'native.pptx'
    q='把 CIF 画成可编辑的原生晶胞和原子点阵，从 [001] 晶向看向原点，用引线错开重叠的原子标签。'
    assert run_request(q,sources=p,destination=pp)['status']=='succeeded'
    r=get(pp);leaf=labels(r)['M_{ap}'];op={'text':'code alias'}
    for kind in ['unbound','source-hash','owner-record','old-text','wrong-rank','missing-leader','styled-run']:
        root=deepcopy(r);node=labels(root)['M_{ap}'];txt=node.find('p:txBody/a:p/a:r/a:t',N)
        if kind=='unbound':node=deepcopy(node)
        if kind in ('source-hash','owner-record'):
            target=node if kind=='source-hash' else node.getparent()
            el=_identity(target).xpath('.//*[local-name()="metadata"]')[0];md=json.loads(el.text)
            if kind=='source-hash':md['source_sha256']='0'*64
            else:md['periodic_structure']['integrity_sha256']='0'*64
            el.text=json.dumps(md)
        if kind=='old-text':txt.text=txt.text.replace('M_{ap}','M_{copy}')
        if kind=='wrong-rank':txt.text=txt.text.replace('2/2','2/3')
        if kind=='missing-leader':
            g=next(s for s in root.xpath('//p:sp',namespaces=N) if _metadata(_identity(s)).get('role')=='periodic_site_label_leader')
            g.getparent().remove(g)
        if kind=='styled-run':node.find('p:txBody/a:p/a:r/a:rPr',N).set('baseline','30000')
        with pytest.raises(ValueError):_preflight(node,op,'text')
