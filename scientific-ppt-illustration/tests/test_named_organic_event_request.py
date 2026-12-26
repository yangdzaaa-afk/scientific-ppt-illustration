# SPDX-License-Identifier: MIT
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
import json,sys
import pytest
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P/'scripts'))
from organic_event_request import requested,bind
from scientific_ppt import plan_request,run_request,_brief_result
from check_chemdraw import inspect_presentation

Q='按这份事件 JSON 画 PCET 机理图，不推断未提供的结构'
def original():return json.loads((P/'examples/organic-events.json').read_text())
def single(n):
    s=original();page=s['pages'][1];page['steps']=[page['steps'][n]];s['pages']=[page];return s
def save(p,rows):p.write_text(json.dumps(rows,ensure_ascii=False));return p
def digest(p):return sha256(p.read_bytes()).hexdigest()

@pytest.mark.parametrize('q,result', [('按配置画 PCET 机理图',['pcet']),('按作者计划绘制 HAT 和 PCET 反应机理图',['hat','pcet']),
('把该 HAT 和 SET 机制画成可编辑PPT',['hat','set']),('请生成单电子转移机理图',['set']),('画质子偶联电子转移机理图',['pcet']),
('画质子耦合电子转移机理图',['pcet']),('绘制质子偶合电子转移机理图',['pcet']),('生成通用反应机理图',None),
('修改机理示意图中的字体 set-size',None),('请生成 dataset 机理图',None),('移动图中的电子箭头',None)])
def test_bound_named_build_requests(q,result):
    r=requested(q);assert (r['required']if r else None)==result

@pytest.mark.parametrize('bad',['missing','title-only','wrong-event','incomplete','wrong-page','only-mixed','wrong-type','no-source','extra'])
def test_named_event_is_not_inferred_from_other_objects(tmp_path,bad):
    s=single(1);q=Q;st=s['pages'][0]['steps'][0]
    if bad in ('missing','title-only'):st.pop('events')
    if bad=='title-only':st['label']='PCET';s['pages'][0]['title']='PCET'
    if bad=='wrong-event':s=single(0)
    if bad=='incomplete':st.pop('products')
    if bad=='wrong-page':s['pages'][0]['kind']='route'
    if bad=='only-mixed':s=original();q='按作者配置只画 PCET 机理图'
    f=save(tmp_path/'plan.json',s);src=[f]
    if bad=='wrong-type':f2=tmp_path/'source.txt';f2.write_text(f.read_text());src=[f2]
    if bad=='no-source':src=[]
    if bad=='extra':src.append(save(tmp_path/'extra.json',{}))
    out=tmp_path/'no.pptx';r=run_request(q,sources=src,destination=out)
    assert r['status']=='needs_input' and not out.exists()
    if len(src)==1:assert plan_request(q,sources=src)['source_binding']['input_issue']

def test_complete_author_event_keeps_real_proton_and_fishhook(tmp_path):
    from pptx import Presentation
    s=single(1);f=save(tmp_path/'x.json',s);out=tmp_path/'result.pptx'
    r=run_request(Q,sources=[f],destination=out);assert r['status']=='succeeded',r['nodes']
    ev=r['artifacts']['result_1']['metadata']['report']['event_declarations'];assert ev['required_events']==['pcet'] and ev['source_sha256']==digest(f)
    assert ev['declared_events']==[{'page':1,'step':1,'type':'pcet'}] and _brief_result(r)['result']['metadata']['report']['event_declarations']['required_events']==['pcet']
    shapes=list(Presentation(out).slides[0].shapes)
    assert len([x for x in shapes if x.name.startswith('Electron flow ')])==1
    assert len([x for x in shapes if x.name.startswith('Proton transfer ') and x._element.xpath('.//a:prstDash[@val="dash"]')])==1
    assert len(inspect_presentation(out,edited=True))==4

def test_label_match_does_not_bypass_chemistry_or_source_pin(tmp_path):
    s=single(1);del s['pages'][0]['steps'][0]['events'][0]['proton'];f=save(tmp_path/'bad.json',s);out=tmp_path/'no.pptx'
    with pytest.raises(ValueError,match='changed'):bind(f,'0'*64,requested(Q))
    st=run_request(Q,sources=[f],destination=out);assert st['status']=='failed' and not out.exists()
    assert 'proton' in str(st['nodes'])

def test_only_rejects_extra_undeclared_step_and_never_filters(tmp_path):
    s=single(1);s['pages'][0]['steps'].append(deepcopy(original()['pages'][0]['steps'][1]));f=save(tmp_path/'other.json',s)
    with pytest.raises(ValueError,match='other content'):bind(f,digest(f),requested('仅绘制 PCET 机理图'))
    r=bind(f,digest(f),requested(Q));assert r['other_steps_or_pages']==1

def test_authored_route_and_smiles_remain_independent(tmp_path):
    out=tmp_path/'alkyne.pptx';s=run_request('用 SMILES CC(=O)N 画分子结构',destination=out)
    assert s['status']=='succeeded' and 'event_declarations' not in s['artifacts']['result_1']['metadata']['report']

@pytest.mark.parametrize('q',['画 PCET 示意图','绘制已声明的 PCET','按配置输出 PCET 反应事件'])
def test_immediate_named_target_without_the_magic_mechanism_word(tmp_path,q):
    f=save(tmp_path/'wrong.json',single(0));o=tmp_path/'no.pptx'
    assert requested(q)['required']==['pcet']
    s=run_request(q,sources=[f],destination=o);assert s['status']!='succeeded' and not o.exists()

@pytest.mark.parametrize('q',['不绘制 PCET 机理图','请画 SET 机理图，但不要画 PCET','只读检查原步骤，不生成 PCET 机理图'])
def test_negated_event_not_used_as_positive_authority(q):
    assert requested(q).get('issue')

@pytest.mark.parametrize("q,need", [
    ("Draw a PCET mechanism from this JSON","pcet"),
    ("按这个 JSON 绘制单电子转移反应机理图","set"),
    ("根据反应物和产物绘制夺氢机理","hat"),
    ("Render an explicit proton-coupled electron transfer mechanism","pcet"),
    ("Compile a hydrogen atom abstraction reaction scheme","hat"),
    ("Draw an authored single-electron transfer mechanism","set"),
])
def test_unmistakable_target_is_not_sent_to_generic_or_contract(tmp_path,q,need):
    f=save(tmp_path/'unaligned.json',{"pages":[{"kind":"mechanism","title":need.upper(),"steps":[]}]})
    p=plan_request(q,sources=[f]);assert p["route"]["route"]=="organic_mechanism" and p["source_binding"]["input_issue"]
    assert requested(q)["required"]==[need]
    assert run_request(q,sources=[f],destination=tmp_path/'no.pptx')['status']=='needs_input'


def test_lower_case_style_set_is_never_a_requested_scientific_event(tmp_path):
    from task_router import route
    assert requested("画 HAT 机理图，箭头颜色 set black")["required"]==["hat"]
    assert requested("Draw a set of figures from the dataset") is None
    assert route('使用这个 JSON 生成任务契约，目标是画 HAT 机理图')['route']=='figure_contract'
    f=save(tmp_path/'set.json',single(0));s=run_request('按作者声明只绘制 SET 机理图',sources=[f],destination=tmp_path/'set.pptx')
    assert s['status']=='succeeded' and s['metadata']['route']=='organic_mechanism'
