# SPDX-License-Identifier: MIT
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request


@pytest.fixture
def raster(tmp_path):
    f=tmp_path/'source.png'
    img=Image.new('RGB',(180,120))
    img.putdata([((4*x+y)%200, (y+30)%210, (x+y)%250) for y in range(120) for x in range(180)])
    img.save(f)
    return f


@pytest.mark.parametrize('request_text',[
    '请把这张荧光跃迁参考图原样还原成可编辑原生 PPT，保留箭头、标签和原来简单的画风。',
    '请将这幅芯片互连参考图忠实还原为原生可编辑 PPT，保留导线标签。',
    '将这幅电催化机理参考图整体还原为原生可编辑的PPT，保留线条与标签。',
    '用PPT帮我复刻这张扫描电镜的装置图，图里的光路和标签都要能改，别美化。',
    '把图里的电化学实验装置复原成原生可编辑PPT，照着参考画，不要套预设。',
    '请用PPT重绘这幅电化学实验装置图，保留标签。',
    '用PPT帮我复原这张流动装置的剖面图，图里的标注都要能改。',
    '将这张电解池装置示意图还原成原生可编辑 PPT，照原图画，不要额外美化。',
])
def test_raster_preserves_reference_handoff_without_claim_of_finished_deck(raster,tmp_path,request_text):
    out=tmp_path/'bundle'
    result=run_request(request_text,sources=[raster],destination=out)
    assert result['status']=='needs_input' and not out.exists()
    handoff=result['reference_inspection']
    assert handoff['advanced_plan_template']['sha256']==sha256(raster.read_bytes()).hexdigest()
    assert handoff['style_policy']['mode']=='preserve' and not handoff['advanced_plan_template']['scene_ir']['objects']
    assert any('hollow_revolution' in x.get('parameters',[]) for x in handoff['capability_handoffs'])


@pytest.mark.parametrize('wording',[
    '用PPT帮我复刻这张扫描电镜的装置图，图里的光路和标签都要能改，别美化。',
    '请把这张荧光跃迁参考图原样还原成可编辑原生 PPT，保留箭头、标签和原来简单的画风。',
    '将这张电解池装置示意图还原成原生可编辑 PPT，照原图画，不要额外美化。'])
def test_same_words_complete_native_draft_only_with_matching_reviewed_plan(raster,tmp_path,wording):
    request=wording
    spec=plan_request(request,sources=[raster])['reference_inspection']['advanced_plan_template']
    spec['scene_ir']['objects']=[
        {'id':'Outer','type':'rect','geometry':{'x':10,'y':10,'width':90,'height':60},'style':{'fill':'AAAAAA'}},
        {'id':'Cut','type':'rect','geometry':{'x':35,'y':20,'width':25,'height':45},'style':{'fill':'775544'}}]
    plan=tmp_path/'reviewed.json';plan.write_text(json.dumps(spec))
    good=tmp_path/'good'
    result=run_request(request,sources=[raster,plan],destination=good)
    assert result['status']=='succeeded'
    report=json.loads((good/'reconstruction.json').read_text())
    assert report['source_sha256']==spec['sha256'] and report['delivery_status']=='draft_pending_visual_review'
    with ZipFile(good/'figure.pptx') as z:assert not any(n.startswith('ppt/media/') for n in z.namelist())
    spec['sha256']='0'*64;plan.write_text(json.dumps(spec));bad=tmp_path/'bad'
    assert run_request(request,sources=[raster,plan],destination=bad)['status']!='succeeded' and not bad.exists()


@pytest.mark.parametrize('request_text',[
    '只复刻这张扫描电镜装置图里的一个标签',
    '不要复刻这张扫描电镜装置图，只看原图',
    '核对这句话：“复刻这张扫描电镜装置图”，不要生成PPT',
    '用PPT复刻这张结构图并推断完整原子坐标',
    '把图里的实验装置复原成原生可编辑PPT，按内置模板重画。',
    '按内置模板生成三电极池实验装置，附件只作配色参考',
])
def test_local_only_no_output_and_independent_preset_do_not_use_whole_raster(raster,tmp_path,request_text):
    out=tmp_path/'unused'
    plan=plan_request(request_text,sources=[raster])
    assert not plan.get('reference_inspection') and plan.get('source_role_issue')
    assert run_request(request_text,sources=[raster],destination=out)['status']!='succeeded'
    assert not out.exists()


def test_plain_placement_and_named_preset_are_not_reconstruction(raster):
    assert plan_request('把这张实验装置图插入PPT，不要重绘。',sources=[raster])['route']['route']=='image_placement'
    assert plan_request('为三电极池画概念装置图')['route']['route']=='experimental_device_scene'

@pytest.mark.parametrize("request_text", [
    "把这张参考图中的一个箭头还原成原生PPT，只改这个箭头。",
    "不要把这张荧光参考图原样还原成可编辑原生PPT，只检查标签。",
    "核对这句话：“把这张荧光参考图原样还原成可编辑原生PPT”，不要生成PPT。",
])
def test_restore_word_must_not_turn_scoped_or_negated_requests_into_full_rebuild(raster,request_text):
    assert not plan_request(request_text,sources=[raster]).get("reference_inspection")

# A source-basis topic and a whole-page command may be separated by a comma.
# Preserve the difference between a new editable reconstruction and a request
# to touch one element in a pre-existing deck.
_WHOLE_TOPIC = ('请按附件中的装置参考图，复刻一页可以分别编辑部件的原生 PowerPoint 科研示意图。'
                '尽可能保留原图的构图、颜色、立体关系、可见细节、留白和朴素材质；'
                '不要自作主张美化、增加文字、猜测看不到的结构。不能把原图整张嵌进去。请给我 PPTX。')

@pytest.mark.parametrize('text',[
    _WHOLE_TOPIC,
    "根据附件中的设备参考图，复刻一页原生PPT示意图，保留颜色及材质。",
    '参照附件中的装置参考图，重绘一页可编辑 PowerPoint；逐个部件可改，保持颜色和材质。',
    '请按照所附的芯片参考图：忠实复刻一张可编辑原生 PPT，保留原图颜色和材质，不要美化。',
])
def test_explicit_topic_then_whole_native_page_inspects_original(raster,tmp_path,text):
    original=raster.read_bytes();out=tmp_path/'draft'
    first=run_request(text,sources=[raster],destination=out)
    assert first['status']=='needs_input' and not out.exists()
    h=first['reference_inspection'];spec=h['advanced_plan_template']
    assert spec['sha256']==sha256(original).hexdigest() and not spec['scene_ir']['objects']
    assert h['user_request']==text and h['style_policy']['mode']=='preserve'
    spec['scene_ir']['objects']=[
        {'id':'Housing','type':'rect','geometry':{'x':10,'y':10,'width':90,'height':55},'style':{'fill':'829FA5'}},
        {'id':'Front','type':'ellipse','geometry':{'x':23,'y':20,'width':25,'height':12},'style':{'fill':'405A62'}}]
    plan=tmp_path/'plan.json';plan.write_text(json.dumps(spec))
    result=run_request(text,sources=[raster,plan],destination=out)
    assert result['status']=='succeeded' and raster.read_bytes()==original
    with ZipFile(out/'figure.pptx') as z: assert not any(n.startswith('ppt/media/') for n in z.namelist())
    assert json.loads((out/'reconstruction.json').read_text())['delivery_status']=='draft_pending_visual_review'

@pytest.mark.parametrize('text',[
    '按附件中的参考图，复刻一张局部标签为可编辑 PowerPoint 元素。',
    '请按照附件里的参考图，重绘一页已经存在的原生 PowerPoint，只作局部修正。',
    '按附件中的装置参考图，只改一个部件的颜色，其他不改。',
    '仅核对这句：“请按附件中的装置参考图，复刻一页可编辑 PowerPoint”，不要生成PPT。',
    '请按附件中的装置参考图，不要复刻一页可编辑 PowerPoint；只检查现在的颜色和样式。',
    '请按附件中的装置参考图，复刻一页可以分别编辑部件的原生 PowerPoint；只改一个标签，其他不改。',
    '请按附件中的装置参考图，复刻一页可以分别编辑部件的原生 PowerPoint；只检查，不要生成新的PPT。',
    '按附件中的参考图，复刻一页原生 PPT，给出精确原子坐标。',
    '附件只作配色参考，修改已有 PPT 中的左侧装置，其他不改。',
])
def test_topic_clause_does_not_discard_actual_scope_or_consent(raster,text):
    plan=plan_request(text,sources=[raster])
    assert not plan.get('reference_inspection')

def test_whole_native_page_cannot_silently_replace_supplied_existing_deck(raster,tmp_path):
    p=tmp_path/'existing.pptx';p.write_bytes(b'not an editable source fixture')
    for paths in ([p,raster],[raster,p]):
        result=plan_request(_WHOLE_TOPIC,sources=paths)
        assert not result.get('reference_inspection') and 'existing editable deck' in result.get('source_role_issue','')
