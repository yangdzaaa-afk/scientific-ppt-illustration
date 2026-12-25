# SPDX-License-Identifier: MIT
"""Saved native liquid recolours, not a new device scene or a ForeColor call."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json
import sys

from lxml import etree as E
from pptx import Presentation
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from edit_native import N,patch_pptx,read_inventory
from optical_cases import observation_case,reaction_case
from optical_liquid_edit import requested_edit
from scene_compiler import SceneCompiler
from scientific_ppt import plan_request,run_request

def request(vessel,color='2878B4'):
    return f'把第1页“{vessel}”里的电解液改成 #{color}，保留玻璃透明度和电极不变'

def names(root):
    return {s.find('p:nvSpPr/p:cNvPr',N).get('name'):s for s in root.xpath('.//p:sp',namespaces=N)}

def open_xml(f):
    with ZipFile(f) as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))

def save_sc(tmp,sc):
    p=tmp/'in.pptx';SceneCompiler().compile(sc).canvas.save(p);return p

@pytest.mark.parametrize('factory,vessel,level,alpha',[(reaction_case,'ReactionA',.40,'30000'),(observation_case,'WindowA',.48,'24000')])
def test_two_apparatus_recolor_keeps_everything_but_liquid_station_rgb(tmp_path,factory,vessel,level,alpha):
    from optical_layers import mix
    src=save_sc(tmp_path,factory()[0]);dst=tmp_path/'saved.pptx'
    old_sha=sha256(src.read_bytes()).digest()
    result=run_request(request(vessel),sources=[src],destination=dst)
    assert result['status']=='succeeded' and result['metadata']['route']=='localized_style_edit'
    a,b=map(open_xml,(src,dst));one,two=names(a),names(b)
    assert list(one)==list(two)
    raw=lambda n:E.tostring(n,method='c14n')
    changes={n for n in one if raw(one[n])!=raw(two[n])}
    chosen=['liquid_bulk','liquid_front','meniscus']+(['liquid_surface'] if vessel=='ReactionA' else [])
    assert changes=={vessel+'_'+c for c in chosen}
    new='2878B4';dark=mix(new,'173B4A',.22*level)
    paint={'liquid_bulk':[new,new,dark],'liquid_front':[new,dark],'liquid_surface':[mix(new,'FFFFFF',.5),new,dark]}
    for role in chosen:
        name=vessel+'_'+role
        path='p:spPr/a:ln/a:solidFill/a:srgbClr' if role=='meniscus' else 'p:spPr/a:gradFill/a:gsLst/a:gs/a:srgbClr'
        old,edited=[node[name].findall(path,N) for node in (one,two)]
        if role=='liquid_bulk':
            assert old[0][0].get('val')==edited[0][0].get('val')==alpha
        assert [c.get('val') for c in edited]==([mix(new,'507786',.35)] if role=='meniscus' else paint[role])
        for q,r in zip(old,edited):r.set('val',q.get('val'))
    assert raw(a)==raw(b)
    with ZipFile(src) as x,ZipFile(dst) as y:
        assert set(x.namelist())==set(y.namelist())
        assert [k for k in x.namelist() if x.read(k)!=y.read(k)]==['ppt/slides/slide1.xml']
    assert sha256(src.read_bytes()).digest()==old_sha
    assert Presentation(dst).slides[0].shapes
    # The stored plan hash identifies the original authoring recipe. A second
    # supported recolour uses the currently saved RGB, not the first copy.
    out=tmp_path/'again.pptx'
    assert run_request(request(vessel,'BB6622'),sources=[dst],destination=out)['status']=='succeeded'
    cols=names(open_xml(out))[vessel+'_liquid_bulk'].xpath('.//a:gs/a:srgbClr',namespaces=N)
    assert cols[0].get('val')=='BB6622' and cols[0][0].get('val')==alpha

def test_custom_translucent_stop_and_other_group_manual_edit_survive(tmp_path):
    src=save_sc(tmp_path,observation_case()[0]);touched=tmp_path/'latest.pptx'
    patch_pptx(src,touched,[{'slide':1,'semantic_id':'WindowA_liquid_bulk','gradient_stops':[{'index':1,'opacity':21.125}]},
                            {'slide':1,'semantic_id':'WindowB_front_wall','rename':'手工改名的另一面玻璃'}])
    dst=tmp_path/'out.pptx'
    assert run_request(request('WindowA'),sources=[touched],destination=dst)['status']=='succeeded'
    rows=read_inventory(dst)['slides'][0]['shapes'];bulk=next(x for x in rows if x.get('semantic_id')=='WindowA_liquid_bulk')
    assert bulk['fill']['stops'][0]['opacity']==21.125
    assert any(r['name']=='手工改名的另一面玻璃' for r in rows)

@pytest.mark.parametrize('problem',['two names','missing bulk','other material','duplicate role','no group specified',
                                   'unknown group','wrong page','custom color','lost alpha','empty','missing source hash','conflicting supplied operations'])
def test_ambiguous_damaged_or_unqualified_edits_refuse_atomically(tmp_path,problem):
    sc=observation_case()[0];root=next(x for x in sc['objects'] if x['id']=='WindowA')
    if problem=='missing bulk':root['children']=[c for c in root['children'] if c['metadata']['optical_role']!='liquid_bulk']
    if problem=='other material':root['metadata']={'material':'optical'}
    if problem=='missing source hash':root['metadata'].pop('optical_source_sha256')
    if problem=='duplicate role':root['children'][1]['metadata']['optical_role']=root['children'][0]['metadata']['optical_role']
    if problem=='empty':root['children']=[x for x in root['children'] if not x['metadata']['optical_role'].startswith('liquid_')]
    src=save_sc(tmp_path,sc)
    if problem in ('two names','lost alpha','custom color'):
        prs=Presentation(src)
        if problem=='two names':next(x for x in prs.slides[0].shapes if x.name=='WindowB').name='WindowA'
        else:
            g=next(x for x in prs.slides[0].shapes if x.name=='WindowA')
            c=next(x for x in g.shapes if x.name=='WindowA_liquid_bulk')._element.xpath('.//a:gs/a:srgbClr')[0]
            if problem=='lost alpha':c.remove(c[0])
            else:c.set('val','888888')
        src=tmp_path/'manual.pptx';prs.save(src)
    q=request('unknown' if problem=='unknown group' else 'WindowA')
    if problem=='no group specified':q='把第1页电解液改成 #2878B4，保留玻璃透明度和电极不变'
    if problem=='wrong page':q=q.replace('第1页','第2页')
    ops=[{'slide':1,'name':'WindowA_front_wall','rename':'unrelated'}] if problem=='conflicting supplied operations' else None
    dst=tmp_path/'no.pptx';source=src.read_bytes();result=run_request(q,sources=[src],destination=dst,operations=ops)
    assert result['status']!='succeeded' and not dst.exists() and src.read_bytes()==source
    assert result['metadata']['route']=='localized_style_edit'

@pytest.mark.parametrize('query',['只检查第1页“WindowA”里的电解液颜色，不要改成 #2878B4',
    '把图注改为“把第1页的电解液改成 #2878B4”','摘要段落讨论将电解液颜色改成 #2878B4 的可行性',
    '把第1页“WindowA”里的电解液改成 #2878B4，同时移动电极','请重绘第1页，电解液改成 #2878B4',
    '把第1页“WindowA”里的电解液改成 #2878B4，然后把液面提高 5 mm'])
def test_nonedit_captions_and_expanded_requests_are_not_this_route(tmp_path,query):
    assert requested_edit(query) is None
    p=save_sc(tmp_path,observation_case()[0])
    assert 'optical_liquid_edit' not in plan_request(query,sources=[p])

def test_original_plain_glassware_not_matched_by_appearance(tmp_path):
    original=ROOT/'examples/glassware.pptx'
    group=next(r for slide in read_inventory(original)['slides'] for r in slide['shapes'] if r['group'])
    out=tmp_path/'no.pptx';before=sha256(original.read_bytes()).digest()
    result=run_request(request(group['name']),sources=[original],destination=out)
    assert not out.exists() and result['status']!='succeeded' and sha256(original.read_bytes()).digest()==before

def test_typed_brief_reads_actual_bound_targets_without_writing(tmp_path,capsys,monkeypatch):
    import edit_native
    from scientific_ppt import main
    src=save_sc(tmp_path,observation_case()[0]);original=src.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(edit_native,'patch_pptx',lambda *a,**k:pytest.fail('discovery edited a file'))
        main(['--brief','--request',request('WindowA'),'--source',str(src)])
        brief=json.loads(capsys.readouterr().out)
        plan=plan_request(request('WindowA'),sources=[src])
    binding=brief['source_binding'];assert binding['state']=='bound_not_executed' and 'missing_inputs' not in brief
    assert binding['parameters']==brief['parameters']=={'slide':1,'vessel':'WindowA','rgb':'2878B4'}
    assert binding['executor']=='edit_native.patch_pptx' and 'references/optical-layers.md' in brief['documents']
    assert binding['source_sha256']==sha256(original).hexdigest()
    rows=read_inventory(src)['slides'][0]['shapes'];live={r['shape_id']:r for r in rows}
    assert binding['target_count']==3 and {r['role'] for r in binding['targets']}=={'liquid_bulk','liquid_front','meniscus'}
    for target in binding['targets']:
        row=live[target['shape_id']]
        assert row['semantic_id']==target['semantic_id'] and row['name']==target['name']
        assert row['parent_path'][-1]['shape_id']==binding['group']['shape_id']
    assert plan['source_binding']['targets']==binding['targets'] and not plan['route']['support']['missing_inputs']
    assert src.read_bytes()==original and set(tmp_path.iterdir())=={src}

@pytest.mark.parametrize('problem',['unnamed','duplicate','broken','not a zip'])
def test_typed_brief_for_invalid_or_unscoped_deck_names_actual_barrier(tmp_path,capsys,problem):
    from scientific_ppt import main
    sc=observation_case()[0]
    if problem=='broken':
        group=next(r for r in sc['objects'] if r['id']=='WindowA')
        group['children']=[c for c in group['children'] if c['metadata']['optical_role']!='liquid_bulk']
    src=save_sc(tmp_path,sc)
    if problem=='duplicate':
        p=Presentation(src);next(x for x in p.slides[0].shapes if x.name=='WindowB').name='WindowA';p.save(src)
    if problem=='not a zip':src.write_bytes(b'not a PPTX')
    q=request('WindowA') if problem!='unnamed' else '把第1页的电解液改成 #2878B4'
    before=src.read_bytes();main(['--brief','--request',q,'--source',str(src)]);b=json.loads(capsys.readouterr().out)
    bind=b['source_binding'];assert 'targets' not in bind and 'target_count' not in bind
    assert len(b['missing_inputs'])==1 and b['missing_inputs'][0] not in ('operations','PPTX path')
    expected={'unnamed':'vessel','duplicate':'ambiguous','broken':'liquid_bulk','not a zip':'zip'}[problem]
    assert expected in b['missing_inputs'][0].lower()
    assert bind['state']==('needs_input' if problem=='unnamed' else 'invalid_supplied_input')
    assert src.read_bytes()==before and set(tmp_path.iterdir())=={src}
