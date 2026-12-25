# SPDX-License-Identifier: MIT
"""Stable scene identities survive native name edits and cross the edit boundary."""
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import patch_pptx, read_inventory, set_semantic_metadata
from scene_compiler import SceneCompiler
from semantic_registry import build_index, main as index_main, query_index, write_index


def _fixture(tmp_path):
    def bead(name,x,role):
        return {'id':name,'type':'ellipse','geometry':{'x':x,'y':60,'width':32,'height':32},
                'style':{'fill':'AABBCC'},'metadata':{'role':role}}
    scene={'schema_version':1,'page':{'width':400,'height':200},'objects':[
        {'id':'assembly-a','type':'group','metadata':{'role':'assembly'},'children':[
            bead('site-a',50,'active_site'),bead('site-b',110,'active_site')]},
        {'id':'assembly-b','type':'group','metadata':{'role':'assembly'},'children':[
            bead('site-c',250,'active_site')]},
        {'id':'legend','type':'text','geometry':{'x':200,'y':140,'width':100,'height':30,'text':'labels'}}]}
    src=tmp_path/'source.pptx';SceneCompiler().compile(scene).canvas.save(src)
    return src


def _rows(p):return read_inventory(p)['slides'][0]['shapes']


def _root_xml(p):
    ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}
    with ZipFile(p) as z:
        root=etree.fromstring(z.read('ppt/slides/slide1.xml'))
    return {x.xpath('./p:nvGrpSpPr/p:cNvPr/@name | ./p:nvSpPr/p:cNvPr/@name',namespaces=ns)[0]:etree.tostring(x,method='c14n')
            for x in root.find('.//p:spTree',ns)
            if x.xpath('./p:nvGrpSpPr/p:cNvPr/@name | ./p:nvSpPr/p:cNvPr/@name',namespaces=ns)}


def test_semantic_scene_id_and_group_scope_remain_after_native_rename(tmp_path):
    src=_fixture(tmp_path);renamed=tmp_path/'renamed.pptx';edited=tmp_path/'edited.pptx'
    patch_pptx(src,renamed,[{'slide':1,'name':'assembly-a','rename':'manual group name'},
                           {'slide':1,'name':'site-a','rename':'manual bead name'}])
    rows=_rows(renamed);by_id={r.get('semantic_id'):r for r in rows}
    assert by_id['site-a']['name']=='manual bead name'
    assert by_id['site-a']['semantic_role']=='active_site'
    assert by_id['site-a']['parent_path'][0]['semantic_ids']==['assembly-a']
    before=renamed.read_bytes()
    result=patch_pptx(renamed,edited,[{'slide':1,'semantic_id':'site-a','within_semantic_id':'assembly-a','fill_rgb':'00AA66'},
        {'slide':1,'batch_edit':{'select':{'role':'active_site','within_semantic_id':'assembly-a'},'expected':2,'set':{'opacity':70}}}])
    after={r.get('semantic_id'):r for r in _rows(edited)}
    assert after['site-a']['fill']['rgb']=='00AA66'
    assert after['site-b']['fill']['rgb']=='AABBCC' and after['site-c']['fill']['rgb']=='AABBCC'
    assert [after[key]['fill']['transforms'] for key in ('site-a','site-b')]==[[{'type':'alpha','attributes':{'val':'70000'}}]]*2
    assert after['site-c']['fill']['transforms']==[]
    a,b=_root_xml(renamed),_root_xml(edited)
    assert set(k for k in a if a[k]!=b[k])=={'manual group name'}
    assert renamed.read_bytes()==before and len(result['changes'])==2
    assert result['changes'][1]['count']==2 and result['changes'][1]['selected_count']==2


def test_ambiguous_semantic_alias_does_not_silently_pick_a_shape(tmp_path):
    src=_fixture(tmp_path);p=Presentation(src);owned=list(p.slides[0].shapes[1].shapes)[0]
    # Explicitly authored collision with an existing scene identity.
    set_semantic_metadata(owned,{'id':'site-a','role':'other'})
    collision=tmp_path/'collision.pptx';p.save(collision);out=tmp_path/'must-not-write.pptx'
    with pytest.raises(ValueError,match='found 2'):
        patch_pptx(collision,out,[{'slide':1,'semantic_id':'site-a','fill_rgb':'00AA66'}])
    assert not out.exists()
    # Stable enclosing group resolves the ambiguity without relying on name.
    patch_pptx(collision,out,[{'slide':1,'semantic_id':'site-a','within_semantic_id':'assembly-a','fill_rgb':'00AA66'}])
    assert out.is_file()


def test_semantic_index_queries_explicit_scene_role_and_stable_id(tmp_path,capsys):
    src=_fixture(tmp_path);idx=build_index(src)
    assert len(query_index(idx,role='active_site'))==3
    assert [r['name'] for r in query_index(idx,semantic_id='site-b')]==['site-b']
    index_path=tmp_path/'index.json';write_index(src,index_path)
    index_main([str(src),'--index',str(index_path),'--query-id','site-b'])
    assert json.loads(capsys.readouterr().out)['objects'][0]['semantic_id']=='site-b'
    index_main([str(src),'--query-role','assembly'])
    assert len(json.loads(capsys.readouterr().out)['objects'])==2
