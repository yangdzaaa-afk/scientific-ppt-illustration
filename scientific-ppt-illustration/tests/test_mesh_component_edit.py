# SPDX-License-Identifier: MIT
"""Native mesh triangles belong to the reviewed scene component, not loose slide shapes."""
import json
from copy import deepcopy
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_pptx import audit
from edit_native import N,patch_pptx
from scene_baseline import seed_bundle
from scene_diff import compare_pptx
from scene_registry import compiler_for_scene
from scene_update import create_update_plan
from scientific_ppt import run_request


def scene():
    return {'schema_version':1,'page':{'width':400,'height':250},'objects':[
        {'id':'surface','type':'mesh_scene','geometry':{'camera':{'origin':[140,120],'scale':55},'layers':[
            {'name':'explicit tetrahedron','vertices':[[1,1,1],[-1,-1,1],[-1,1,-1],[1,-1,-1]],
             'faces':[[0,2,1],[0,1,3],[0,3,2],[1,2,3]],'fill':'AFC7D5'}]}},
        {'id':'caption','type':'text','geometry':{'x':240,'y':100,'width':130,'height':30,'text':'simulation'}}]}


def group_xml(deck):
    with ZipFile(deck) as z:
        root=E.fromstring(z.read('ppt/slides/slide1.xml'))
    group=root.find('p:cSld/p:spTree/p:grpSp',N)
    assert len(group.findall('p:sp',N))>=2
    return E.tostring(group,method='c14n'),group


def test_guarded_caption_edit_preserves_all_native_mesh_faces(tmp_path):
    s=scene();source=tmp_path/'model.json';source.write_text(json.dumps(s));original=tmp_path/'base.pptx'
    compiler_for_scene(s).compile(s).canvas.save(original)
    ids=compare_pptx(original,original)
    assert not ids['unidentified_source_shapes'] and not ids['unidentified_edited_shapes']
    bundle=seed_bundle(s,original,tmp_path/'seed',actor='test',reason='exact mesh seed')
    assert set(bundle.manifest['identity_map'])=={'surface','caption'}
    target=tmp_path/'out'
    result=run_request('把 caption 的文字改成“surface model”',sources=[source],destination=target)
    assert result['status']=='succeeded' and not audit(target/'updated.pptx')['errors']
    assert group_xml(original)[0]==group_xml(target/'updated.pptx')[0]
    assert compare_pptx(original,target/'updated.pptx')['manual_change_ids']==['caption']


def test_changed_mesh_face_is_a_real_review_blocker(tmp_path):
    s=scene();original=tmp_path/'base.pptx';compiler_for_scene(s).compile(s).canvas.save(original)
    _,group=group_xml(original)
    face=int(group.find('p:sp/p:nvSpPr/p:cNvPr',N).get('id'))
    edited=tmp_path/'manual.pptx';patch_pptx(original,edited,[{'slide':1,'shape_id':face,'fill_rgb':'DF813A'}])
    report=compare_pptx(original,edited)
    assert report['manual_change_ids']==['surface']
    assert 'native_component_contents' in next(o for o in report['objects'] if o['scene_id']=='surface')['fields']
    revised=deepcopy(s);revised['objects'][1]['geometry']['text']='revised'
    plan=create_update_plan(s,revised,original,edited)
    assert plan.payload['status']=='blocked'
    assert any(r['scene_id']=='surface' and r['reason']=='generated_component_contents_changed_requires_review'
               for r in plan.payload['refusals'])
