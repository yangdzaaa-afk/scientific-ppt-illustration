# SPDX-License-Identifier: MIT
"""Independent named-node/actual-connector acceptance for bounded research flows."""
from itertools import combinations
from pathlib import Path
import json
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from method_flow import parse
from native_connections import refresh_connections
from scientific_ppt import run_request

HEAD="请把以下关系画成一页原生可编辑的科研流程图："
LINEAR='请把以下步骤画成一页原生可编辑的研究流程图：“取样”→“过滤”→“留样”。'
BRANCH=HEAD+'输入“样品谱”→步骤“扣除背景”；输入“空白谱”→“扣除背景”；“扣除背景”→判断“残差达标”；“残差达标”[达标]→输出“保存结果”；“残差达标”[未达标]→输出“标记复核”。'
SMALL=[("取样","过滤",None),("过滤","留样",None)]
LARGE=[("样品谱","扣除背景",None),("空白谱","扣除背景",None),("扣除背景","残差达标",None),
       ("残差达标","保存结果","达标"),("残差达标","标记复核","未达标")]
A="{http://schemas.openxmlformats.org/drawingml/2006/main}"


def inspect(path,truth):
    deck=Presentation(path); page=deck.slides[0]
    assert len(deck.slides)==1
    with ZipFile(path) as z:
        assert not any(x.startswith('ppt/media/') for x in z.namelist())
    shapes={s.name:s for s in page.shapes}; byid={s.shape_id:s for s in page.shapes}
    nodes={s.text:s for s in page.shapes if s.name.startswith('n')}; found=[]
    assert set(nodes)==set(k for src,dst,_ in truth for k in (src,dst))
    assert len(shapes)==len(nodes)+len(truth)+sum(v is not None for _,_,v in truth)
    for i,(src,dst,condition) in enumerate(truth,1):
        k=f"edge{i}"; e=shapes[k]
        assert e._element.tag.endswith('}cxnSp')
        a,b=[byid[int(e._element.xpath(".//a:"+tag)[0].get("id"))] for tag in ('stCxn','endCxn')]
        assert a.text==src and b.text==dst
        assert e._element.xpath('.//a:tailEnd')[0].get('type')=='triangle'
        assert not e._element.xpath('.//a:headEnd[@type!="none"]')
        assert e.begin_x==a.left+a.width and e.end_x==b.left and e.begin_x<e.end_x
        assert abs(e.begin_y-a.top-a.height/2)<=1 and abs(e.end_y-b.top-b.height/2)<=1
        assert not condition or shapes[k+' condition'].text==condition
        if condition:
            # Source/target attachment is checked above. The label should sit
            # on the target side of the fork's horizontal axis, not the other branch.
            label=shapes[k+' condition']
            assert e.begin_x<label.left and label.left+label.width<e.end_x
            assert (label.top+label.height/2-e.begin_y)*(e.end_y-e.begin_y)>0
        found.append((e.begin_x,e.begin_y,e.end_x,e.end_y))
    for a,b in combinations(found,2):
        if a[0]==b[0] and a[2]==b[2]:
            assert (a[1]-b[1])*(a[3]-b[3])>=0
    assert not page._element.xpath('.//p:pic|.//a:gradFill|.//a:outerShdw')
    return deck,shapes


def cli(prompt,path):
    r=subprocess.run([sys.executable,str(ROOT/'scripts/scientific_ppt.py'),'--execute','--brief','--request',prompt,'--output',str(path)],capture_output=True,check=True)
    j=json.loads(r.stdout); assert j["status"]=="succeeded" and j["route"]=="scene_compile" and not j["deliverable_ready"]
    return j["result"]["metadata"]["report"]


@pytest.mark.parametrize("q,truth",[(LINEAR,SMALL),(BRANCH,LARGE)])
def test_unified_inline_and_reopen(tmp_path,q,truth):
    out=tmp_path/'method.pptx'; r=cli(q,out)
    assert r["edge_count"]==len(truth) and r["native_reopened"] and r["visual_validation"]=="not_run"
    assert r["font"]
    deck,shapes=inspect(out,truth)
    # A small Python-side move uses the existing public native-refresh path;
    # both true connector endpoints survive another PPTX save/reopen.
    sh=next(s for s in shapes.values() if s.name.startswith('n'))
    sh.top+=25400
    refresh_connections(SimpleNamespace(slide=deck.slides[0]))
    other=tmp_path/'moved.pptx';deck.save(other)
    inspect(other,truth)


def test_plain_compact_linear_chain_no_quoted_labels(tmp_path):
    q='画一张可编辑的研究流程图：取样→过滤→留样。'
    assert parse(q)==parse(LINEAR)
    out=tmp_path/'plain.pptx'; cli(q,out); inspect(out,SMALL)


def test_semantic_oracle_rejects_wrong_condition_and_endpoint(tmp_path):
    path=tmp_path/'good.pptx';cli(BRANCH,path)
    for mode in ('wrong-label','wrong-end','deleted-edge'):
        deck,shapes=inspect(path,LARGE)
        if mode=='wrong-label':shapes['edge4 condition'].text_frame.text='未达标'
        elif mode=='wrong-end':
            shapes['edge4']._element.xpath('.//a:endCxn')[0].set('id',str(shapes['n6'].shape_id))
        else:
            n=shapes['edge4']._element;n.getparent().remove(n)
        bad=tmp_path/(mode+'.pptx');deck.save(bad)
        with pytest.raises((AssertionError,KeyError)):inspect(bad,LARGE)


@pytest.mark.parametrize("body",[
 '“取样”', '“取样”→“归档”；', '“取样”→“归档”，再导出 PDF', 'A→B 并且导出PDF',
 '输入“A”→“B”→“A”', '“A”→“B”；“C”→“D”', '“A”→“B”；“A”→“B”',
 '“A”→“B”→“C”；“A”→“C”', '“A”→“A”', '输入“A”→输入“B”',
 '判断“合格”→输出“保留”；“合格”→输出“复核”', '判断“A”[是]→“B”；“A”[是]→“C”',
 '输出“A”→“B”', '“A”[否]→“B”', '输入“A”→“B”；步骤“A”→“C”',
 '“A”→“B”→“C”→“D”→“E”→“F”', '“A”→“D”；“B”→“D”；“C”→“D”',
 '“A”→“C”；“B”→“C”；“A”→“D”；“B”→“D”', '“A”→“B”\n请修改 Word 文档',
])
def test_reject_before_output(tmp_path,body):
    dst=tmp_path/'must-not-exist.pptx'
    state=run_request(HEAD+body,destination=dst)
    assert state['status']=='needs_input' and not dst.exists()


def test_extra_inputs_and_existing_output_preserved(tmp_path):
    path=tmp_path/'existing.pptx';path.write_bytes(b'unchanged')
    assert run_request(LINEAR,destination=path)['status']!='succeeded' and path.read_bytes()==b'unchanged'
    nextpath=tmp_path/'new.pptx'
    for extras in (dict(sources=[path]),dict(operations=[]),dict(assemble=True),dict(allow_host=True),dict(renderer='direct')):
        assert run_request(LINEAR,destination=nextpath,**extras)['status']=='needs_input' and not nextpath.exists()
    assert run_request(LINEAR,destination=tmp_path/'wrong.pdf')['status']=='needs_input'


def test_native_scientific_label_not_plain_digit(tmp_path):
    path=tmp_path/'chem.pptx'; q=HEAD+'输入“CO₂”→步骤“积分”→输出“面积”。'
    cli(q,path); shape=Presentation(path).slides[0].shapes[0]
    assert [(r.text,r._r.get_or_add_rPr().get("baseline")) for r in shape.text_frame.paragraphs[0].runs] == [('CO',None),('2','-25000')]


def test_no_source_brief_guides_the_actual_inline_cli(tmp_path):
    q = '画一张可编辑的研究流程图：登记批号→称重→复核数据'
    command = [sys.executable, str(ROOT/'scripts/scientific_ppt.py'), '--brief', '--request']
    def discover(text):
        return json.loads(subprocess.run(command + [text], cwd=tmp_path, check=True,
                                         capture_output=True).stdout)

    brief = discover(q)
    bound = brief['source_binding']
    assert brief['entry'] == 'scripts/scientific_ppt.py' and 'candidates' not in brief
    assert bound['state'] == 'bound_not_executed' and bound['executor'] == 'method_flow.build'
    assert [n['label'] for n in bound['graph']['nodes']] == ['登记批号', '称重', '复核数据']
    assert brief['missing_inputs'] == ['new .pptx']
    incomplete = discover(q.split('→')[0])
    assert incomplete['source_binding']['state'] == 'needs_input'
    assert incomplete['source_binding']['graph'] is None and incomplete['missing_inputs']
    scene = discover('编译场景 IR JSON')
    assert scene['route'] == 'scene_compile' and 'Scene IR JSON' in scene['missing_inputs']
    assert not list(tmp_path.iterdir())

    out = tmp_path/'weights.pptx'
    result = cli(q, out)
    assert result['graph'] == bound['graph'] and result['visual_validation'] == 'not_run'
    inspect(out, [('登记批号', '称重', None), ('称重', '复核数据', None)])

def test_model_graph_brief_requests_topology_without_inventing_steps(tmp_path):
    q = "请画一张可编辑的模型架构图，区分冻结层和训练层"
    result = subprocess.run([sys.executable, str(ROOT/"scripts/scientific_ppt.py"),
                             "--brief", "--request", q], cwd=tmp_path, check=True, capture_output=True)
    brief = json.loads(result.stdout)
    assert brief["route"] == "scene_compile" and brief["scene_type"] == "process_graph"
    assert "Scene IR JSON" in brief["missing_inputs"] and "candidates" not in brief
    assert "references/scientific-process-graph.md" in brief["documents"]
    assert run_request(q, destination=tmp_path/"unbound.pptx")["status"] == "needs_input"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("text", [
    "按参考图原样复刻模型架构图", "请画一张与原图一致的科研流程图",
    "请检查已有流程图的分支", "画流程图时不要修改已有的模型架构图",
    "把附件里的流程图去 AI 味", "请绘制网络架构图并导出 PDF",
    "画一张科研流程图并在 Word 中替换图片", "请画一张球棍模型，参考流程图",
    "请画一张流程图，但不要绘制流程图，仅给建议", "请绘制模型框架图，但不要画了",
    "请画可编辑模型架构图（请勿绘制模型架构图）",
])
def test_process_planning_does_not_claim_edits_or_review(text):
    from task_router import route
    assert "scientific_process_graph" not in route(text).get("matched_triggers", ())

@pytest.mark.parametrize(("request_text", "expected"), [
    ("请绘制电化学阻抗谱的 Nyquist 图，不是流程图", "scientific_data_plot"),
    ("请绘制一张 SEM 图片的比例尺，不是流程图", "microscopy"),
    ("绘制SEM比例尺而非模型架构图", "microscopy"),
    ("请绘制 EIS Nyquist 图（请勿绘制流程图）", "origin_curve_analysis"),
    ("Draw a Nyquist plot, not a flowchart", "scientific_data_plot"),
    ("请画一张模型架构图，不是 Nyquist 图", "scene_compile"),
    ("请绘制仅包含输入、卷积层和输出的模型架构图", "scene_compile"),
    ("请画一张可编辑的模型架构图，仅区分冻结层和训练层", "scene_compile"),
    ("请画一张可编辑的模型架构图，区分冻结层和训练层，不要画装饰边框", "scene_compile"),
])
def test_only_the_requested_deliverable_selects_process_planning(request_text, expected):
    from task_router import route
    answer = route(request_text)
    assert answer["route"] == expected
    assert ("scientific_process_graph" in answer.get("matched_triggers", ())) == (expected == "scene_compile")
