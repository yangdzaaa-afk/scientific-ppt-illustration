# SPDX-License-Identifier: MIT
"""Independent text obligations in advanced reference scenes must survive the saved native artifact."""
import json,sys
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from lxml import etree as E
from PIL import Image
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_reconstruction import build,plan,assess
from edit_native import N
from scientific_ppt import run_request


def fixture(tmp):
    p=tmp/'src.png';Image.new('RGB',(200,125),'white').save(p)
    def txt(i,x,s):return {'id':i,'type':'text','geometry':{'x':x,'y':50,'width':72,'height':27,'literal_text':True,'runs':[{'text':s[:1]},{'text':s[1:]}]}}
    spec={'source':'src.png','sha256':sha256(p.read_bytes()).hexdigest(),'delivery_mode':'Native','visual_review':False,'required_labels':{'in':'IN','out':'OUT'},
          'scene_ir':{'schema_version':1,'page':{'width':200,'height':125},'objects':[{'id':'holder','type':'group','children':[
                {'id':'face','type':'rect','geometry':{'x':20,'y':20,'width':50,'height':28},'style':{'fill':'A0AAA5','stroke':None}},txt('in',20,'IN'),txt('out',111,'OUT')]}]}}
    return p,spec,tmp/'plan.json'


def test_mixed_source_grouped_native_runs_verified_then_assessed(tmp_path):
    p,s,c=fixture(tmp_path);c.write_text(json.dumps(s));out=tmp_path/'native'
    r=run_request('按参考图原样重绘成可编辑的 PPT，保留所有原标签和组件。',sources=[p,c],destination=out)
    assert r['status']=='succeeded'
    report=json.loads((out/'reconstruction.json').read_text())
    assert report['required_labels']==s['required_labels'] and report['scene_source_sha256']!=report['sha256']
    assert report['reviewed_plan_sha256']==sha256(c.read_bytes()).hexdigest()
    q=report['quality_gate']['native_labels']
    assert q['identity']=='source_bound_scene_text' and q['verified_ids']==['in','out'] and q['visibility']=='requires_visual_review'
    v=assess(out/'figure.pptx',required_labels={'out':'OUT'})
    assert v['native_labels']==q and v['additional_native_labels']['verified_ids']==['out']


@pytest.mark.parametrize('fault',['typo','swapped','unknown','not-text','empty','too-long','too-many','wrong-source','hybrid','basic-groups'])
def test_invalid_contract_never_publishes_bundle(tmp_path,fault):
    p,s,c=fixture(tmp_path);children=s['scene_ir']['objects'][0]['children']
    if fault=='typo':children[-1]['geometry']['runs'][-1]['text']='U7'
    if fault=='swapped':s['required_labels']={'in':'OUT','out':'IN'}
    if fault=='unknown':s['required_labels']={'absent':'IN'}
    if fault=='not-text':s['required_labels']={'face':'IN'}
    if fault=='empty':s['required_labels']={}
    if fault=='too-long':s['required_labels']={'in':'X'*2049}
    if fault=='too-many':s['required_labels']={str(n):'Z' for n in range(129)}
    if fault=='wrong-source':s['sha256']='b'*64
    if fault=='hybrid':s['delivery_mode']='Hybrid'
    if fault=='basic-groups':s['component_groups']=[{'name':'X','members':['in','out']}]
    c.write_text(json.dumps(s));o=tmp_path/'bad';before=p.read_bytes()
    with pytest.raises(ValueError):build(c,o)
    assert not o.exists() and p.read_bytes()==before


@pytest.mark.parametrize('fault',['text','swap','remove','copy-id','display-name','role','scene-digest','missing-figure-digest','bad-reference-digest'])
def test_assessor_reads_actual_identity_source_and_text_not_expected_table(tmp_path,fault):
    _,s,c=fixture(tmp_path);c.write_text(json.dumps(s));d=tmp_path/'ok';r=build(c,d)
    old=d/'figure.pptx';updated=tmp_path/'mutated.pptx';report=tmp_path/'review.json'
    with ZipFile(old) as a,ZipFile(updated,'w') as b:
        for item in a.infolist():
            raw=a.read(item)
            if item.filename=='ppt/slides/slide1.xml':
                t=E.fromstring(raw);rows=t.xpath('.//p:sp',namespaces=N)
                nodes={r.find('p:nvSpPr/p:cNvPr',N).get('name'):r for r in rows}
                z=nodes['out'];ident=z.find('p:nvSpPr/p:cNvPr',N)
                if fault in ('text','swap'):
                    el=z.find('.//a:t',N);el.text='I' if fault=='swap' else '0'
                if fault=='remove':z.getparent().remove(z)
                if fault=='display-name':
                    meta=ident.xpath('.//*[local-name()="metadata"]')[0];m=json.loads(meta.text);m['scene_id']='other';meta.text=json.dumps(m)
                if fault in ('copy-id','role','scene-digest'):
                    owner=nodes['in'] if fault=='copy-id' else z;meta=owner.xpath('.//*[local-name()="metadata"]')[0];m=json.loads(meta.text)
                    if fault=='copy-id':m['scene_id']='out'
                    if fault=='role':m['scene_type']='path'
                    if fault=='scene-digest':m['source_sha256']='3'*64
                    meta.text=json.dumps(m)
                raw=E.tostring(t)
            b.writestr(item,raw)
    # Use a matching deck digest so this tests the saved text/scene witness, not merely stale-file refusal.
    r['figure_sha256']=sha256(updated.read_bytes()).hexdigest()
    if fault=='missing-figure-digest':r.pop('figure_sha256')
    if fault=='bad-reference-digest':r['source_sha256']='f'*64
    report.write_text(json.dumps(r))
    with pytest.raises(ValueError):assess(updated,report)


def test_an_existing_scene_report_also_accepts_an_independent_after_build_check(tmp_path):
    _,s,c=fixture(tmp_path);del s['required_labels'];c.write_text(json.dumps(s));d=tmp_path/'old-style';r=build(c,d)
    assert 'native_labels' not in r['quality_gate']
    assert assess(d/'figure.pptx',required_labels={'out':'OUT'})['additional_native_labels']['verified_ids']==['out']
    with pytest.raises(ValueError):assess(d/'figure.pptx',required_labels={'out':'IN'})


def test_do_not_replace_the_reviewed_label_contract_in_memory(tmp_path):
    from reference_scene_bridge import build_scene_reference
    from reference_reconstruction import _normalise_request
    _,s,c=fixture(tmp_path);c.write_text(json.dumps(s))
    s['required_labels']={'in':'IN'}
    with pytest.raises(ValueError,match='exact reviewed plan'):
        build_scene_reference(c,tmp_path/'bad',_normalise_request(s))
    assert not (tmp_path/'bad').exists()


def test_source_only_label_request_finds_contract_without_ocr_or_writing(tmp_path):
    p,_,_=fixture(tmp_path);d=tmp_path/'no'
    r=run_request('请按参考图原样重建可编辑的 PPT，保留全部英文原标签。',sources=[p],destination=d)
    assert r['status']=='needs_input' and not d.exists()
    x=r['reference_inspection']['review_required_native_labels']
    assert 'required_labels' in x['declaration'] and 'Not OCR' in x['boundary']
