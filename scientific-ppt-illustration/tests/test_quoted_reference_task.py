# SPDX-License-Identifier: MIT
"""A supplied source-bound plan is not permission to execute speech under discussion."""
import sys
from pathlib import Path
from zipfile import ZipFile
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request,_quoted_figure_instruction
from test_reference_inference_scope import reviewed

@pytest.mark.parametrize('q',[
    '请翻译：“按参考图原样重建为可编辑原生 PPT。”',
    '请解释「重绘这张图，编号写作『样品』」。',
    '转述这条要求：根据这幅图重新绘制一页 PPT。',
    '请把“根据原图重绘 PPT”翻译为英文。',
    'Please explain the instruction "the author said "redraw the reference figure"".',
    'Please evaluate the instruction “Reconstruct the reference image as a slide.”',
    'Please paraphrase: “Redraw this image as a slide.” Do not make a file.',
    'Translate into English: 按这张参考图重绘为 PPT。',
    'Please explain this instruction: redraw the reference figure with the label “S”.',
    '请解释 `按这张参考图原样重建可编辑 PPT`。',
    'Restate the instruction to reconstruct the reference image as an editable PPT.',
    '请将“根据这幅原图忠实重绘为原生可编辑的PPT”译成英文。',
    '作者问“这张图怎么重建成 PPT”；这句话是什么意思？',
    '来稿标着“重绘这张图成 PPT”。重绘这张图不是我的要求，我只想弄清这几个字的意思。',
    '备忘里写着“重绘这张图成 PPT”。重绘这张图只是备选方案，我还没有决定。',
    '“重绘这张图成 PPT”。重绘这张图。以上只是举例。',
    '请按计划执行：“重绘参考图”。不，刚才那是例句；实际只需比较“重绘原图”。',
    '例子是“照着这张图做成PPT”。', '“照着这张图做成PPT”。',
    '“按图重绘为原生PPT”。', '“Rebuild the figure”; do not execute the plan.'])
def test_reported_instruction_does_not_bind_a_reviewed_plan(q,reviewed,tmp_path):
    src,plan=reviewed
    r=plan_request(q,sources=[src,plan]);assert 'Quoted instructions are text' in r['source_role_issue']
    assert not r.get('reference_inspection') and not r.get('source_binding')
    path=tmp_path/'none';s=run_request(q,sources=[src,plan],destination=path)
    assert s['status']=='needs_input' and not path.exists()

@pytest.mark.parametrize('q',['请翻译标签“signal”然后按参考图重绘成原生 PPT。',
    'Translate “yield” then redraw the figure.', '按这张参考图重绘为原生 PPT，标签保留“绘图区”。',
    '按参考图原样重建为可编辑原生 PPT',
    '“重绘这幅图”，请按已核对的计划执行。',
    'Rebuild the reference figure. The caption is “rebuild the image”.'])
def test_label_quotes_are_not_quoted_drawing_instructions(q):
    assert not _quoted_figure_instruction(q)

def test_explicit_rebuild_still_runs(reviewed,tmp_path):
    source,plan=reviewed;out=tmp_path/'figure'
    assert run_request('按参考图原样重建为可编辑原生 PPT',sources=[source,plan],destination=out)['status']=='succeeded'
    with ZipFile(out/'figure.pptx') as z:assert not any(n.startswith('ppt/media/') for n in z.namelist())
