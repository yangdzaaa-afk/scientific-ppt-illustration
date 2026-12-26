# SPDX-License-Identifier: MIT
"""Raw authored molecule files must preserve coordinate units, declared topology and native edit safety."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from molecular_file_request import bind,candidate,parse,scene,saved_counts
from scientific_ppt import plan_request,run_request
from edit_native import N
Q='把附件中的分子结构画成原生可编辑的球棍图，使用 CPK 样式，坐标单位为 nm，方位角 30°，仰角 20°。'

def xy(tmp):
    x=tmp/'provided.xyz';x.write_bytes(b'3\nauthor\nO -0.116 0 0\nC 0 0 0\nO .116 0 0\n')
    j=tmp/'explicit.json';j.write_text(json.dumps({'schema':'structure-bonds-v1','index_base':1,
        'source_sha256':hashlib.sha256(x.read_bytes()).hexdigest(),'bonds':[{'a':1,'b':2,'order':2},{'a':2,'b':3,'order':2}]}))
    return x,j
def frozen(paths):return {p:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
def atom_groups(path):
    with ZipFile(path) as z:
        assert not any(n.startswith(('ppt/media/','ppt/embeddings/')) for n in z.namelist())
        root=E.fromstring(z.read('ppt/slides/slide1.xml'))
    groups=root.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[contains(@name," / atom ")]]',namespaces=N)
    return root,groups
def md(el):
    return json.loads(el.xpath('./*/p:cNvPr//*[local-name()="metadata"]/text()',namespaces=N)[0])
def test_raw_xyz_uses_validated_units_true_native_rods_and_only_complete_group_move(tmp_path):
    x,j=xy(tmp_path);orig=frozen((x,j));dest=tmp_path/'native.pptx'
    plan=plan_request(Q,sources=[j,x]);assert not dest.exists() and plan['source_binding']['state']=='bound_not_executed'
    r=plan['source_binding']['parameters'];assert (r['atoms'],r['bonds'],r['bond_strands'],r['source_sha256'],r['sidecar_sha256'])==(3,2,4,orig[x],orig[j])
    result=run_request(Q,sources=[j,x],destination=dest);assert result['status']=='succeeded';root,groups=atom_groups(dest)
    # Camera basis explicitly from the fixed angles in Q. The written circle centre, not just embedded metadata.
    from math import cos,sin,radians
    sx,sy=cos(radians(30)),-sin(radians(20))*sin(radians(30))
    for g,X in zip(sorted(groups,key=lambda v:md(v)['identity']),[-1.16,0.,1.16],strict=True):
        base=g.xpath('./p:sp[1]/p:spPr/a:xfrm',namespaces=N)[0];x0,y0,cx,cy=[int(base[i].get(t)) for i,t in ((0,'x'),(0,'y'),(1,'cx'),(1,'cy'))]
        assert abs((x0+cx/2)/10160-(450+150*sx*X))<.00015 and abs((y0+cy/2)/10160-(300+150*sy*X))<.00015
    rods=root.xpath('.//p:sp[p:nvSpPr/p:cNvPr[contains(@name," / cylinder ")]]',namespaces=N)
    assert sorted((md(n)['bond_identity'],md(n)['strand']) for n in rods)==[(1,0),(1,1),(2,0),(2,1)]
    assert run_request('将第1页的组“Molecule”整体向右移动 3 mm',sources=dest,destination=tmp_path/'whole.pptx')['status']=='succeeded'
    bad=tmp_path/'atom.pptx';assert run_request('将第1页的组“Molecule / atom 2”整体向右移动 3 mm',sources=dest,destination=bad)['status']!='succeeded' and not bad.exists()
    assert frozen((x,j))==orig

def test_charges_and_3d_header_binding(tmp_path):
    f=tmp_path/'ion.mol';f.write_text('CO\n'+' '*20+'3D\nsource\n  2  1  0  0  0  0            999 V2000\n'+
      ''.join(f'{x:10.4f}{0.:10.4f}{0.:10.4f} {el:<3} 0  0\n' for el,x in [('C',-.55),('O',.58)])+'  1  2  3  0\nM  CHG  2   1  -1   2   1\nM  END\n')
    q='把这份 V2000 MOL 画成原生可编辑的球棍图，坐标单位为 Å';src,data,r=bind([f],q,frozen([f]));assert r['charged_atoms']==2 and r['net_formal_charge']==0 and r['bond_strands']==3 and r['style_source'].startswith('display default')
    s=scene(data,r);assert s['objects'][0]['metadata']['authored_finite_molecule']['source_charges']==[-1,1]
    f.write_text(f.read_text().replace('3D','2D'))
    with pytest.raises(ValueError,match='3D'):bind([f],q,frozen([f]))

@pytest.mark.parametrize('mode',['absent','stale','extra','no-bonds','duplicate-json','base-float','bad-unit','camera-incomplete','guess','extra-source'])
def test_incomplete_or_conflicting_declarations_cannot_publish(tmp_path,mode):
    x,j=xy(tmp_path);v=json.loads(j.read_bytes());q=Q;paths=[x,j]
    if mode=='absent':v.pop('source_sha256')
    if mode=='stale':v['source_sha256']='e'*64
    if mode=='no-bonds':paths=[x]
    if mode=='extra':v['guessed']=True
    if mode=='base-float':v['index_base']=1.0
    if mode=='bad-unit':q=q.replace('单位为 nm','单位为 eV')
    if mode=='camera-incomplete':q=q.replace('，方位角 30°','')
    if mode=='guess':q=q.replace('。','，再估算缺失键序。')
    if mode=='extra-source':more=tmp_path/'extra.xyz';more.write_bytes(x.read_bytes());paths.append(more)
    j.write_text(json.dumps(v).replace('"index_base": 1,','"index_base":1,"index_base":1,') if mode=='duplicate-json' else json.dumps(v))
    out=tmp_path/'blocked.pptx';assert run_request(q,sources=paths,destination=out)['status']!='succeeded' and not out.exists()

def test_existing_picture_request_does_not_claim_molecular_topology():
    assert not candidate('把附件中的分子结构参考图画成原生可编辑的球棍图')
    assert not candidate('请把附件中的分子贴图转成 PNG')
    assert parse('Convert the attached XYZ and bond table to an editable native ball-and-stick diagram, units nm')['format']=='xyz'

@pytest.mark.parametrize('which',['base','group'])
def test_saved_package_verifier_catches_native_base_tamper(tmp_path,which):
    x,j=xy(tmp_path);_,data,r=bind([x,j],Q,frozen([x,j]));s=scene(data,r);dest=tmp_path/'good.pptx'
    from scene_compiler import SceneCompiler
    SceneCompiler().compile(s).canvas.save(dest)
    assert saved_counts(dest,s)['visible_native_rod_paths']==4
    bad=tmp_path/'edited.pptx'
    with ZipFile(dest) as z,ZipFile(bad,'w') as out:
        for it in z.infolist():
            b=z.read(it)
            if it.filename=='ppt/slides/slide1.xml':
                root=E.fromstring(b);path=('.//p:sp[p:nvSpPr/p:cNvPr[contains(@name,"base-00")]]/p:spPr/a:xfrm/a:off' if which=='base' else './/p:grpSp/p:grpSpPr/a:xfrm/a:off');off=root.xpath(path,namespaces=N)[0]
                off.set('x',str(int(off.get('x'))+36000));b=E.tostring(root)
            out.writestr(it,b)
    with pytest.raises(ValueError,match='projection'):saved_counts(bad,s)


def test_catalog_discovery_names_real_files_and_no_bitmap_or_legacy_json():
    from query_capabilities import _scoped_native_pointer
    requested='把这份 V2000 MOL 画成原生可编辑的球棍图，坐标单位为 Å'
    pointer=_scoped_native_pointer(requested)
    assert pointer[:3]==('C019','finite_molecule_file','references/ball-stick-scene.md')
    assert _scoped_native_pointer(requested+'，然后猜化学键') is None
    p=plan_request(requested)
    assert p['source_binding']['state']=='missing_input' and 'V2000' in p['source_binding']['missing_inputs'][0]
