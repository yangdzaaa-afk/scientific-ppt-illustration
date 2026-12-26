# SPDX-License-Identifier: MIT
"""An existing source, not the words "Scene IR", determines a safe as-is export."""
import json
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from authored_scene_input import requested, read
from scientific_ppt import plan_request, run_request, _brief_result
from task_router import route

Q='按这份场景方案原样生成可编辑的 PPT，保留前后遮挡关系。'
P1=ROOT/'examples/scenes/mesh-opaque-visibility.json'
P2=ROOT/'examples/scenes/laminate-sensor.json'

@pytest.mark.parametrize('source,q,kind',[(P1,Q,'mesh_scene'),(P2,'把这份科研绘图方案做成原生可编辑PPT，保留现有材质、分组和文字。','group'),
                                         (P2,'Render this scene as an editable PowerPoint, preserving its geometry and labels.','text')])
def test_compiles_existing_objects_without_technical_vocabulary(tmp_path,source,q,kind):
    src=tmp_path/'research.json';src.write_bytes(source.read_bytes());digest=sha256(src.read_bytes()).hexdigest()
    plan=plan_request(q,sources=[src]);receipt=plan['source_binding']
    assert plan['route']['route']=='scene_compile' and receipt['executor']=='scene_delivery.compile_scene_ir'
    assert receipt['state']=='bound_not_executed' and receipt['parameters']['source_sha256']==digest
    assert list(tmp_path.iterdir())==[src]
    out=tmp_path/'native.pptx';state=run_request(q,sources=[src],destination=out)
    assert state['status']=='succeeded' and not state['artifacts']['result_1']['metadata']['host_started']
    report=_brief_result(state)['result']['metadata']['report'];counts=report['authored_native_export']['emitted_scene_types']
    assert kind in counts and 'generator_kinds' not in report and report['object_count']==sum(counts.values())
    assert report['authored_native_export']['input_sha256']==digest==sha256(src.read_bytes()).hexdigest()
    with ZipFile(out) as z:
        s=etree.fromstring(z.read('ppt/slides/slide1.xml'))
        assert not s.xpath('//*[local-name()="pic"]') and s.xpath('//*[local-name()="sp"]')
        semantic=[json.loads(x.text) for x in s.xpath('//*[local-name()="metadata"]') if x.text and x.text.startswith('{')]
        assert sum(r.get('scene_type')==kind for r in semantic)==counts[kind]


@pytest.mark.parametrize('tail',['，然后额外加上红色标注','并新增三个晶面','，只画第二层','，顺便输出 Word','，其实不要生成 PPT'])
def test_no_partial_candidate_for_unbound_scope(tmp_path,tail):
    out=tmp_path/'none.pptx'
    s=run_request('把这份场景方案画成可编辑PPT'+tail,sources=[P2],destination=out)
    assert s['status']!='succeeded' and not out.exists()


@pytest.mark.parametrize('type_,data',[('non-scene',{'jobs':[]}),('empty',{'schema_version':1,'page':{'width':200,'height':200},'objects':[]}),
                                       ('rendered',{'schema_version':1,'page':{'width':200,'height':200},'objects':[{'id':'outer','type':'group','children':[{'id':'r','type':'rendered_structure'}]}]})])
def test_unbound_or_hybrid_sources_not_claimed_native(tmp_path,type_,data):
    src=tmp_path/'wrong.json';src.write_text(json.dumps(data));out=tmp_path/'never.pptx'
    plan=plan_request(Q,sources=[src])
    assert plan['source_binding']['state']=='invalid_supplied_input' and plan['source_binding']['input_issue']
    result=run_request(Q,sources=[src],destination=out)
    assert result['status']=='needs_input' and not out.exists()


def test_frozen_file_and_no_extra_source_or_operations(tmp_path):
    with pytest.raises(ValueError,match='changed'):read(P1,'0'*64)
    out=tmp_path/'no.pptx'
    for paths,ops in [([],None),([P1,P2],None),([P1],[{'slide':1,'shape_id':1}])]:
        r=run_request(Q,sources=paths,destination=out,operations=ops)
        assert r['status']=='needs_input' and not out.exists()
    for q in ['只读检查场景管线','把参考图复刻成 PPT','把第1页组“Mask”向左移动2毫米','不要生成可编辑 PPT']:
        assert requested(q) is None and 'authored_native_scene' not in route(q).get('matched_triggers',[])


def test_no_silent_duplicate_key_or_unknown_generator(tmp_path):
    src=tmp_path/'drawing.json';out=tmp_path/'no.pptx'
    src.write_text('{"schema_version":1,"page":{},"page":{},"objects":[]}')
    assert run_request(Q,sources=[src],destination=out)['status']=='needs_input'
    src.write_text(json.dumps({'schema_version':1,'page':{'width':200,'height':200},
                               'objects':[{'id':'a','type':'unknown_generator'}]}))
    result=run_request(Q,sources=[src],destination=out)
    assert result['status']=='failed' and not out.exists()
