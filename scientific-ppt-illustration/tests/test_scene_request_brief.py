# SPDX-License-Identifier: MIT
"""Actual plain Scene IR intent binding, not compilation or fresh approval."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

import pytest
from pptx import Presentation

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from scientific_ppt import main, plan_request, run_request
from scene_workflow import read_request_source
from build_baseline_benchmark import fixture, mutate, _seed, _approve
from edit_native import N
from scene_baseline import _envelope

PREVIEW='把 cell 的填充改成浅蓝，只预览'
ACCEPT='把 cell 的填充改成浅蓝，然后保存基线'
LABEL='把 label 的文字改成“Sample B”，只预览'


def put(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False));return path


def scan(folder):
    return {p.relative_to(folder).as_posix():sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob('*') if p.is_file()}


def brief(capsys,q,*src):
    main(['--brief','--request',q,*[a for p in src for a in ('--source',str(p))]])
    return json.loads(capsys.readouterr().out)


@pytest.fixture(scope='module')
def reviewed(tmp_path_factory):
    d=tmp_path_factory.mktemp('authored');b=_seed(fixture(0),d/'apparatus');manual=d/'manual.pptx'
    def edit(root,ids,members):
        off=ids['cell'].find('p:spPr/a:xfrm/a:off',N)
        off.set('x',str(int(off.get('x'))+7*10160))
    mutate(b.pptx,manual,edit)
    return _approve(b,manual,d/'reviewed',allowed_objects={'cell'},reason='Explicit review of 7px manual cell offset').path


@pytest.mark.parametrize('query,closing',[(PREVIEW,'preview_without_acceptance'),(ACCEPT,'request_acceptance')])
def test_cli_real_plain_source_and_closing_match_execution(tmp_path,capsys,query,closing):
    src=put(tmp_path/'base.scene-ir.json',fixture(1));orig=src.read_bytes()
    result=brief(capsys,query,src);bind=result['source_binding'];args=bind['parameters']
    assert 'missing_inputs' not in result and bind['state']=='bound_not_executed'
    assert bind['native_base']=='compile_from_source_only' and bind['run_output']=='--output <new directory>'
    assert args==result['parameters'] and args['finalization']==closing
    assert args['operations']==[{'op':'fill','id':'cell','rgb':'A8D5E8'}]
    assert args['targets']==[{'id':'cell','type':'ellipse'}]
    assert bind['source_sha256']==sha256(orig).hexdigest() and set(tmp_path.iterdir())=={src}
    dest=tmp_path/'new'
    main(['--brief','--execute','--request',query,'--source',str(src),'--output',str(dest)])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded'
    slide=Presentation(dest/'updated.pptx').slides[0]
    assert str(next(s for s in slide.shapes if s.name=='cell').fill.fore_color.rgb)=='A8D5E8'
    assert (dest/'accepted-1').exists()==(closing=='request_acceptance') and src.read_bytes()==orig


def test_saved_bundle_inspection_writes_nothing_and_replay_stays_in_executor(tmp_path,reviewed,monkeypatch,capsys):
    import scene_baseline,scene_compiler,scene_workflow
    src=reviewed/'scene.json';snap=scan(reviewed.parent)
    with monkeypatch.context() as m:
        def unexpected(*a,**kw):pytest.fail('discovering a request must not construct, verify through recompilation, or accept')
        m.setattr(scene_compiler.SceneCompiler,'compile',unexpected);m.setattr(scene_baseline,'load_bundle',unexpected)
        m.setattr(scene_baseline,'accept_bundle',unexpected);m.setattr(scene_workflow,'run',unexpected)
        v=brief(capsys,LABEL,src);b=v['source_binding']
    assert scan(reviewed.parent)==snap and not v.get('missing_inputs')
    assert b['state']=='intent_bound_native_review_pending' and b['native_base']=='declared_retained_deck'
    saved=b['guarded_inputs']['retained_source'];assert saved['check']=='member_hashes_and_runtime_only'
    assert saved['bundle_sha256']==json.loads((reviewed/'manifest.json').read_text())['bundle_sha256']
    assert saved['retained_pptx_sha256']==sha256((reviewed/'baseline.pptx').read_bytes()).hexdigest()
    assert saved['stored_override_ids']==['cell'] and saved['declared_revision']==1
    before=Presentation(reviewed/'baseline.pptx').slides[0]
    out=tmp_path/'candidate'
    assert run_request(LABEL,sources=[src],destination=out)['status']=='succeeded'
    after=Presentation(out/'updated.pptx').slides[0]
    assert next(s for s in before.shapes if s.name=='cell').left==next(s for s in after.shapes if s.name=='cell').left==(75+7)*10160
    assert next(s for s in after.shapes if s.name=='label').text=='Sample B' and not (out/'accepted-1').exists()
    assert scan(reviewed.parent)==snap


def test_fresh_acceptance_of_manual_edits_still_requires_real_selection(tmp_path,reviewed,capsys):
    base=reviewed.parent/'apparatus';manual=reviewed.parent/'manual.pptx'
    q='把 label 的文字改成“Sample B”，然后保存基线'
    for i,paths in enumerate([[reviewed/'scene.json'],[base/'original.scene-ir.json',base/'original.pptx',manual]]):
        res=brief(capsys,q,*paths);b=res['source_binding']
        assert b['parameters']['finalization']=='request_acceptance' and b['state']=='intent_bound_native_review_pending'
        assert 'acceptance_boundary' in b['guarded_inputs'] if i==0 else b['guarded_inputs']['manual_pair']['edited_sha256']==sha256(manual.read_bytes()).hexdigest()
        out=tmp_path/f'failed{i}';r=run_request(q,sources=paths,destination=out)
        assert r['status']!='succeeded' and not (out/'accepted-1').exists() and (out/'acceptance.preview.json').exists()


@pytest.mark.parametrize('damage',['baseline bytes','missing manifest','extra file','missing baseline','parent path','symlink','stale version','invalid envelope'])
def test_invalid_bundle_not_a_fresh_plain_scene(tmp_path,reviewed,capsys,damage):
    p=tmp_path/'bundle';shutil.copytree(reviewed,p);m=p/'manifest.json';v=json.loads(m.read_text());pay=v['payload']
    if damage=='baseline bytes':
        with (p/'baseline.pptx').open('ab') as f:f.write(b'saved change')
    elif damage=='missing manifest':m.unlink()
    elif damage=='extra file':(p/'unexpected.txt').write_text('other')
    elif damage=='missing baseline':(p/'baseline.pptx').unlink()
    elif damage=='parent path':pay['files']['../unbound']='0'*64;put(m,_envelope(pay))
    elif damage=='symlink':
        other=tmp_path/'external.json';target=p/'lineage.json';shutil.copyfile(target,other);target.unlink();target.symlink_to(other)
    elif damage=='stale version':pay['versions']['dependencies']['python']='other';put(m,_envelope(pay))
    else:v['bundle_sha256']='0'*64;put(m,v)
    before=scan(tmp_path);r=brief(capsys,LABEL,p/'scene.json');b=r['source_binding']
    assert b['state']=='invalid_supplied_input' and b['input_issue'] and r['missing_inputs']
    assert 'guarded_inputs' not in b and scan(tmp_path)==before


def test_missing_invalid_ambiguous_and_nonplain_remain_unbound(tmp_path,capsys):
    assert 'source_binding' not in brief(capsys,PREVIEW)
    raw=tmp_path/'bad.json';raw.write_text('{')
    assert brief(capsys,PREVIEW,raw)['source_binding']['state']=='invalid_supplied_input'
    source=put(tmp_path/'base.json',fixture(1))
    for text in ['把 absent 的填充改成浅蓝，只预览','把 cell 的文字改成“abc”，只预览','把 cell 的填充改成浅蓝，只预览，然后接受基线']:
        p=plan_request(text,sources=[source]);b=p.get('source_binding')
        assert not b or b['state']=='invalid_supplied_input'
    unknown=put(tmp_path/'other.json',{'not_a_scene':1})
    assert brief(capsys,PREVIEW,unknown)['source_binding']['state']=='invalid_supplied_input'
    spec=put(tmp_path/'spec.json',{'scene':'base.json','ops':[]})
    assert 'source_binding' not in brief(capsys,'场景工作流',spec)
    for extra in ['导出 PDF','对 Word 主文进行期刊格式审校']:
        p=plan_request(ACCEPT+'，然后'+extra,sources=[source])
        assert p.get('unsupported_chain') and 'source_binding' not in p
        brief_result=brief(capsys,ACCEPT+'，然后'+extra,source)
        assert brief_result['parameters']['unbound_stages']==p['unsupported_chain']
        assert 'inter-step bindings' in brief_result['missing_inputs'][0] and 'scene workflow JSON' not in brief_result['missing_inputs']
    bad=fixture(1);bad['objects'].append(deepcopy(bad['objects'][1]));put(source,bad)
    assert 'ambiguous' in brief(capsys,PREVIEW,source)['source_binding']['input_issue']


def test_source_hash_must_match_and_standalone_nearby_deck_is_not_adopted(tmp_path,capsys):
    source=put(tmp_path/'scene.json',fixture(1))
    with pytest.raises(ValueError,match='frozen'):read_request_source(source,PREVIEW,'0'*64)
    Presentation().save(tmp_path/'baseline.pptx')
    b=brief(capsys,PREVIEW,source)['source_binding']
    assert b['native_base']=='compile_from_source_only' and 'nearby_deck' in b['guarded_inputs']
