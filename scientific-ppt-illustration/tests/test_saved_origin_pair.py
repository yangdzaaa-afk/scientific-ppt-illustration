# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
from zipfile import ZipFile
from copy import deepcopy
from lxml import etree as E
import pytest
K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from origin_package import digest,scan,P,A,xml
from origin_figures import compare,extract_panel
from saved_origin_pair import requested,bind,apply
from scientific_ppt import run_request,plan_request
from test_origin_pair_ownership import fixture as collision
Q='用“donor.pptx”第1页的 Origin 对象“edge”替换“base.pptx”第1页的 Origin 对象“xanes”，保留原位置、大小和其他对象'
SRC=K.parent/'docs/gallery/output/xas/figure.pptx'

def setup(tmp):
    base,donor=tmp/'base.pptx',tmp/'donor.pptx'
    for p in (base,donor):p.write_bytes(SRC.read_bytes())
    return base,donor
def alter(p,fn,part='ppt/slides/slide1.xml'):
    from io import BytesIO
    b=BytesIO()
    with ZipFile(p)as a,ZipFile(b,'w')as out:
        for info in a.infolist():
            data=a.read(info)
            if info.filename==part:data=fn(data)
            out.writestr(deepcopy(info),data)
    p.write_bytes(b.getvalue())

@pytest.mark.parametrize('forward,text',[(True,Q),(False,'把原稿“base.pptx”第1页的Origin图“xanes”换成供稿“donor.pptx”第1页的Origin图“edge”，其他对象不变'),
 (False,'Replace Origin chart "xanes" on slide 1 of "base.pptx" with Origin chart "edge" on slide 1 of "donor.pptx", preserving position and size')])
def test_package_bound_to_named_roles_not_attachment_order(tmp_path,forward,text):
    src,donor=setup(tmp_path);pins=[digest(p.read_bytes())for p in (src,donor)];files=[src,donor] if forward else [donor,src]
    brief=plan_request(text,sources=files)['source_binding'];assert brief['state']=='bound_not_executed'and brief['executor']=='origin_package.replace'
    out=tmp_path/'new.pptx';r=run_request(text,sources=files,destination=out)
    assert r['status']=='succeeded' and r['artifacts']['result_1']['metadata']['host_started'] is False
    ev=r['artifacts']['result_1']['metadata']['report'];assert ev['target_key']=='1/xanes' and ev['donor_key']=='1/edge' and ev['windows_activation']=='not tested'
    old,new=scan(src),scan(out);assert new['1/xanes']['box_mm']==old['1/xanes']['box_mm']
    assert new['1/xanes']['contents_sha256']==old['1/edge']['contents_sha256']
    extracted=tmp_path/'local.opju';res=extract_panel(out,'1/xanes',new['1/xanes']['contents_sha256'],extracted)
    assert extracted.read_bytes().startswith(b'CPYUA') and res['data_verified'] is False
    assert all(v==new[k] for k,v in old.items()if k!='1/xanes')
    with ZipFile(src)as a,ZipFile(out)as b:
        assert set(a.namelist())==set(b.namelist()) and {k for k in a.namelist()if a.read(k)!=b.read(k)}<={old['1/xanes']['ole'],old['1/xanes']['emf'],'docProps/core.xml'}
    assert [digest(p.read_bytes())for p in (src,donor)]==pins

@pytest.mark.parametrize('case',['absent','one','third','anonymous','filename','wrong-slide','wrong-name','same','aspect','raster','only-layer','color','conflict-role','duplicate','picture','protected','hidden','other-operations','overwrite','alias-name'])
def test_refusal_does_not_overwrite_or_detach(tmp_path,case):
    base,donor=setup(tmp_path);files=[base,donor];q=Q;out=tmp_path/'none.pptx';ops=None
    if case=='absent':files=[]
    elif case=='one':files=[base]
    elif case=='third':f=tmp_path/'third.pptx';f.write_bytes(base.read_bytes());files.append(f)
    elif case=='anonymous':q='用供稿中的 Origin 图替换原稿中的 Origin 图'
    elif case=='filename':q=q.replace('base.pptx','extra.pptx')
    elif case=='wrong-slide':q=q.replace('第1页','第4页',1)
    elif case=='wrong-name':q=q.replace('edge','other')
    elif case=='same':q=q.replace('edge','xanes')
    elif case=='aspect':q=q.replace('edge','wavelet')
    elif case=='raster':q=q+'，改为PNG'
    elif case=='only-layer':q=q+'，只更新第2图层'
    elif case=='color':q=q+'，重新设置图例颜色'
    elif case=='conflict-role':q=q.replace('用“donor','用原稿“donor')
    elif case in ('duplicate','picture'):collision(base,case)
    elif case=='protected':
        def add(b):
            root=E.fromstring(b);E.SubElement(root,P+'modifyVerifier');return E.tostring(root)
        alter(base,add,'ppt/presentation.xml')
    elif case=='hidden':
        def hide(b):
            root=E.fromstring(b);root.set('show','0');return E.tostring(root)
        alter(donor,hide)
    elif case=='other-operations':ops=[{'slide':1,'shape_id':2,'move_mm':[1,0]}]
    elif case=='overwrite':out=base
    elif case=='alias-name':
        sub=tmp_path/'other';sub.mkdir();p=sub/'base.pptx';p.write_bytes(donor.read_bytes());files=[base,p]
    orig=[digest(f.read_bytes())for f in files];r=run_request(q,sources=files,destination=out,operations=ops)
    assert r['status'] in ('needs_input','failed') and (not out.exists() or case=='overwrite'),(case,r['nodes'])
    assert orig==[digest(f.read_bytes())for f in files]

def test_changed_donor_requires_fresh_binding(tmp_path):
    b,d=setup(tmp_path);pins={v:digest(v.read_bytes())for v in (b,d)};edit=requested(Q);_,_,record=bind([b,d],edit,pins)
    d.write_bytes(b'changed');out=tmp_path/'never.pptx'
    with pytest.raises(ValueError,match='changed'):apply([b,d],edit,pins,record,out)
    assert not out.exists()

def test_request_discovery_does_not_require_office_file_libraries():
    # An optional execution dependency is not needed to tell a user which files to attach.
    import json,subprocess
    p=subprocess.run([sys.executable,'-S','-B',str(K/'scripts/scientific_ppt.py'),'--brief','--request',Q],capture_output=True)
    assert p.returncode==0,p.stderr
    page=json.loads(p.stdout);assert page['route']=='origin_embedded_replacement'
    assert any('donor PPTX' in s for s in page['missing_inputs']) and 'no per-layer edit' in page['boundary']
