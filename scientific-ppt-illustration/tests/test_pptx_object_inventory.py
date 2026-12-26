# SPDX-License-Identifier: MIT
"""Read-only inspection actually inventories the supplied deck, not a microscopy workflow."""
from hashlib import sha256
import json,sys
from pathlib import Path
from zipfile import ZipFile
import pytest
from lxml import etree as ET

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from pptx_object_inventory import inspect,requested
from scientific_ppt import run_request,plan_request,_brief_result
from task_router import route
from pptx_primitives import Canvas
from edit_native import N
Q='请先清点这份 PPTX 里的可编辑图及 Origin 嵌入对象，先不要改。'


@pytest.mark.parametrize('words',[Q,'列出这份 PPT 的原生组、矢量路径和图片','只读清点 PPTX 里的嵌入 Origin 图表',
  '请帮我先统计当前幻灯片里的可编辑图形及 Origin OLE 对象，不修改原文件。',
  '请问这份演示文稿里面有哪些原生可编辑图形，哪些是嵌入的 Origin 对象？',
  'List all editable charts and embedded Origin OLE objects in this PPTX without editing it.'])
def test_narrow_complete_object_list_intent(words):
    assert requested(words)
    planned = route(words)
    assert planned['matched_triggers']==['pptx_object_inventory']
    assert planned['primary']=='scripts/pptx_object_inventory.py'


@pytest.mark.parametrize('words',['不要清点 PPT 里的原生形状','将标签改为“清点这份 PPTX 里的可编辑图及 Origin 嵌入对象”',
  '先清点这份 PPTX 里的可编辑图，再修改所有图例','请先清点这份 PPTX 里的可编辑图及 Origin 嵌入对象，只改曲线颜色',
  '盘点 PPT 里的显微图比例尺','检查 PPT 里所有 Origin 嵌入对象的字体是否一致',
  '改 PPT 里 Origin 嵌入对象的统一样式','清点 Word 的可编辑图','导出这份 PPTX 的可编辑图为 PDF',
  '清点 PPT 里的可编辑图中哪些线条已经真正成组','list the editable figures in this PPTX and reformat them'])
def test_not_an_edit_followup_microscopy_or_host_proof(words):
    assert not requested(words)
    assert 'pptx_object_inventory' not in route(words).get('matched_triggers',[])


def test_bound_plan_empty_or_wrong_file_never_opens_origin(tmp_path):
    missing=plan_request(Q)
    assert missing['route']['support']['missing_inputs']==['original PPTX']
    wrong=tmp_path/'other.opju';wrong.write_bytes(b'not-an-origin-project')
    for sources in ([],[wrong],[wrong,wrong.with_suffix('.json')]):
        if len(sources)>1:sources[1].write_text('{}')
        s=run_request(Q,sources=sources,allow_host=True)
        assert s['status']=='needs_input' and not s['deliverable_ready'] and not s['artifacts'].get('result_1')
    assert wrong.read_bytes()==b'not-an-origin-project'


def test_plain_native_and_source_integrity(tmp_path):
    deck=tmp_path/'plan.pptx';c=Canvas();c.ellipse('native-ring',18,18,30,30,'5580A0');c.save(deck)
    raw=deck.read_bytes();before=set(tmp_path.iterdir())
    plan=plan_request(Q,sources=[deck]);assert plan['route']['support']['missing_inputs']==[]
    s=_brief_result(run_request(Q,sources=[deck]));r=s['result']['metadata']
    assert s['status']=='succeeded' and s['result']['path'] is None and not s['deliverable_ready']
    assert r['host_started'] is False and r['completion_claim']=='source_inventory_only'
    assert r['report']['source_sha256']==sha256(raw).hexdigest()
    slide=r['report']['slides'][0]
    assert slide['objects']==slide['native_shapes']==1 and slide['groups']==slide['custom_paths']==0
    assert slide['declared_ole_frames']==slide['packaged_compound_objects']==[]
    with pytest.raises(ValueError,match='freezing'):inspect(deck,'0'*64)
    assert set(tmp_path.iterdir())==before and deck.read_bytes()==raw


@pytest.mark.parametrize('mode',['normal','linked','wrong signature'])
def test_real_origin_frame_identity_does_not_turn_a_link_or_preview_into_an_embed(tmp_path,mode):
    source=ROOT.parent/'docs/gallery/output/xas/figure.pptx'
    with ZipFile(source) as z:parts={k:z.read(k) for k in z.namelist()}
    part='ppt/slides/slide1.xml';rels='ppt/slides/_rels/slide1.xml.rels';slide=ET.fromstring(parts[part])
    frame=next(x for x in slide.findall('.//p:graphicFrame',N)
               if x.find('p:nvGraphicFramePr/p:cNvPr',N).get('name')=='xanes')
    objects=frame.findall('.//p:oleObj',N);rid=objects[0].get('{'+N['r']+'}id')
    rs=ET.fromstring(parts[rels]);rel=next(x for x in rs if x.get('Id')==rid)
    if mode=='linked':
        rel.set('TargetMode','External');rel.set('Target','urn:unopened:test-graph')
        for ole in objects:
            embed=ole.find('p:embed',N)
            if embed is not None:embed.tag='{'+N['p']+'}link'
        parts[part]=ET.tostring(slide);parts[rels]=ET.tostring(rs)
    elif mode=='wrong signature':
        from posixpath import normpath,join,dirname
        member=normpath(join(dirname(part),rel.get('Target'))).lstrip('/')
        parts[member]=b'not CFB!'+parts[member][8:]
    deck=tmp_path/'test.pptx'
    with ZipFile(deck,'w')as z:
        for k,v in parts.items():z.writestr(k,v)
    orig=deck.read_bytes();page=_brief_result(run_request(Q,sources=deck))['result']['metadata']['report']['slides'][0]
    assert len(page['declared_ole_frames'])==4 and page['objects']==8
    good={r['name'] for r in page['packaged_compound_objects']}
    assert good==({'xanes','edge','exafs','wavelet'} if mode=='normal' else {'edge','exafs','wavelet'})
    assert set(page['origin'])==good
    assert page['native_text_shapes']==4
    assert all(r['host_edit_verified'] is False and isinstance(r['shape_id'],int) for r in page['packaged_compound_objects'])
    assert deck.read_bytes()==orig
