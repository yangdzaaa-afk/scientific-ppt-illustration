# SPDX-License-Identifier: MIT
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile
import json,sys
import pytest
from lxml import etree as E
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from scene_workflow import _apply_ops,SceneWorkflowError
from scientific_ppt import plan_request,run_request
from scene_delivery import compile_scene_ir
from sphere_portable import N,ident
from pptx_primitives import U

def scene():
    return {'schema_version':1,'page':{'width':360,'height':220},'objects':[
        {'type':'ellipse','id':'site','geometry':{'x':120,'y':75,'width':55,'height':45},'style':{'fill':'678382'}},
        {'type':'text','id':'note','geometry':{'x':8,'y':19,'width':106,'height':27,'text':'N_{1}'},
         'layout':{'target':'site','self_anchor':'left','target_anchor':'right','offset':[9,2]}}]}
MOVE=[{'op':'move','id':'note','dx':72000/U,'dy':0}]
def location(p):
    with ZipFile(p) as z:r=E.fromstring(z.read('ppt/slides/slide1.xml'))
    n=next(s for s in r.findall('.//p:sp',N) if ident(s).get('name')=='note')
    off=n.find('p:spPr/a:xfrm/a:off',N);return r,off

def test_layout_move_resolves_real_native_delta_and_only_offset(tmp_path):
    s=scene();p=tmp_path/'scene.json';p.write_text(json.dumps(s));before,_=compile_scene_ir(s,tmp_path/'baseline.pptx')
    q='把 note 向右移动2毫米';b=plan_request(q,sources=[p])['source_binding']['parameters']['authored_label_layout']
    assert b['before']==s['objects'][1]['layout'] and b['after']=={**b['before'],'offset':[9+72000/U,2]}
    out=tmp_path/'candidate';status=run_request(q,sources=[p],destination=out);assert status['status']=='succeeded'
    old,x=location(before);new,y=location(out/'updated.pptx');assert int(y.get('x'))-int(x.get('x'))==72000 and y.get('y')==x.get('y')
    y.set('x',x.get('x'));assert E.tostring(new,method='c14n')==E.tostring(old,method='c14n')
    revised=json.loads((out/'input/revised.scene-ir.json').read_text());expected=deepcopy(s);expected['objects'][1]['layout']['offset'][0]+=72000/U
    assert revised==expected and json.loads(p.read_text())==s
    plan=json.loads((out/'update.plan.json').read_text())['payload'];assert len(plan['operations'])==1 and plan['operations'][0]['scene_id']=='note'
@pytest.mark.parametrize('k',['offset-expression','absent-offset','other-dependent','connected','not-text','compound','semantic-overrides','implicit-source-reference','too-small','cyclic'])
def test_unknown_relations_and_nonliteral_offsets_are_not_rewritten(k):
    s=scene();o=s['objects'][1];ops=deepcopy(MOVE)
    if k=='offset-expression':o['layout']['offset']=['dx',2]
    if k=='absent-offset':del o['layout']['offset']
    if k=='other-dependent':s['objects'].append({'id':'second','type':'text','layout':{'target':'note'},'geometry':{'text':'x'}})
    if k=='connected':s['connections']=[{'id':'leader','source':'note','target':'site'}]
    if k=='not-text':o['type']='rect'
    if k=='compound':ops.append({'op':'move','id':'site','dx':10})
    if k=='semantic-overrides':o['metadata']={'anchor_id':'site'}
    if k=='implicit-source-reference':s['metadata']={'diagnostics':{'note':'callout'}}
    if k=='too-small':ops[0]['dx']=1e-8
    if k=='cyclic':o['layout']['target']='note'
    old=deepcopy(s)
    with pytest.raises(SceneWorkflowError):_apply_ops(s,ops)
    assert old==s

def test_single_saved_ppt_cannot_prove_a_scene_label_is_unbound(tmp_path):
    s=scene();orig=s['objects'][1];free=deepcopy(orig);free['id']='loose';del free['layout'];s['objects'].append(free);deck,_=compile_scene_ir(s,tmp_path/'s.pptx')
    for n in ('note','loose'):
        q=f'把第1页标签“{n}”向右移动2毫米';b=plan_request(q,sources=[deck])['source_binding']
        assert b['state']=='invalid_supplied_input' and 'saved PPTX alone' in b['input_issue'] and 'scene-baseline.md' in b['input_issue']
        out=tmp_path/(n+'.pptx');assert run_request(q,sources=[deck],destination=out)['status']!='succeeded' and not out.exists()
