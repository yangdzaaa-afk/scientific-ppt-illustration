# SPDX-License-Identifier: MIT
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import load_workbook
from pptx import Presentation
import pytest

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from scientific_ppt import main, plan_request, run_request

Q = ("帮我核查 main.docx 和 SI.docx 的图表、公式、Scheme 引用有没有错绑或缺失，"
     "再把核查结果和 xanes.csv 三条谱的半高边位整理成一页组会用的可编辑 PowerPoint，"
     "第一列能量是 eV，多个交点要说清楚。请另存完整交点记录。不要修改原文件，"
     "不要启动 Word 或 Origin，只允许用自己的私有 PowerPoint 验证，已有窗口别动。所有结果放到这个目录。")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def node(tag, **attrs):
    n=OxmlElement("w:"+tag)
    for key,value in attrs.items(): n.set(qn("w:"+key),value)
    return n


def field(p, instruction):
    f=node("fldSimple",instr=instruction); run=node("r"); txt=node("t"); txt.text="1"
    run.append(txt); f.append(run); p._p.append(f)


def fixture(folder):
    main,si,data = [folder/p for p in ("main.docx","SI.docx","xanes.csv")]
    d=Document()
    for i,typ in enumerate(("Table","Equation","Scheme"),1):
        p=d.add_paragraph(typ+" ");p._p.append(node("bookmarkStart",id=str(i),name=typ))
        field(p,"SEQ "+typ);p._p.append(node("bookmarkEnd",id=str(i)))
        field(d.add_paragraph("Figure " if i in (1,3) else "Equation "), "REF "+typ)
    d.save(main)
    d=Document();field(d.add_paragraph("Scheme "), "REF Table");d.save(si)
    data.write_text("PhotonEnergy (eV),Sample A,Ox. scan 1,Sample C\n"
                    "9004,.9,.9,.9\n9003,.8,.4,.8\n9002,.5,.7,.4\n9001,.2,.3,.3\n9000,.1,.1,.1\n", encoding="utf-8")
    return [main,si,data]


def test_natural_cli_audits_sources_and_publishes_one_native_briefing(tmp_path,capsys,monkeypatch):
    f=fixture(tmp_path);src={p.name:digest(p) for p in f}
    dest=tmp_path/"report"
    monkeypatch.setattr("powerpoint_visual_review.review", lambda *a,**kw:pytest.fail("host was not requested"))
    # Input order is not evidence of document roles.
    main(["--brief","--execute","--request",str(tmp_path)+" 里是我的论文样稿和三条归一化 XANES 谱。"+Q,
          *[i for p in reversed(f) for i in ("--source",str(p))],"--output",str(dest)])
    brief=json.loads(capsys.readouterr().out)
    assert (brief["status"],brief["route"])==("succeeded","word_xanes_briefing")
    assert brief["result"]["metadata"]["host_started"] is False
    assert {p.name for p in dest.iterdir()}=={"briefing.pptx","references.json","crossings.json","receipt.json"}
    assert src=={p.name:digest(p) for p in f}
    audit=json.loads((dest/"references.json").read_text())
    assert audit["native_word_references"]["counts"] == {"caption_kind_mismatch":2,"saved_text_matches":1}
    assert audit["companion"]["native_word_references"]["counts"] == {"not_found_in_main_story":1}
    assert audit["source_sha256"]==src["main.docx"] and audit["companion"]["source_sha256"]==src["SI.docx"]
    spectrum=json.loads((dest/"crossings.json").read_text());r=spectrum["crossings"][1]
    assert spectrum["source_sha256"]==src["xanes.csv"] and "normalized" in spectrum["assumption"]
    assert r["ambiguous"] and [e["direction"] for e in r["events"]]==["up","down","up"]
    assert [e["energy_eV"] for e in r["events"]] == pytest.approx([9001.5,9002+2/3,9003.2])
    receipt=json.loads((dest/"receipt.json").read_text());deck=dest/"briefing.pptx"
    assert receipt["deck_sha256"]==digest(deck) and receipt["powerpoint_validation"]=="not_run"
    assert {(v["file"],v["sha256"]) for v in receipt["sources"].values()}==set(src.items())
    pres=Presentation(deck); assert len(pres.slides)==1
    shapes=pres.slides[0].shapes
    tables={s.name:s.table for s in shapes if s.has_table}
    assert tables["Reference counts"].cell(1,1).text=="2" and tables["Reference counts"].cell(2,2).text=="1"
    assert tables["Crossings"].cell(2,2).text=="2" and tables["Crossings"].cell(2,3).text=="1"
    chart=[s.chart for s in shapes if s.has_chart][0]
    assert [s.name for s in chart.series] == ["Sample A","Ox. scan 1","Sample C"]
    assert list(chart.series[1].values) == [.9,.4,.7,.3,.1]
    with ZipFile(deck) as z:
        assert not any(n.startswith("ppt/media/") for n in z.namelist())
        payload=[n for n in z.namelist() if n.startswith("ppt/embeddings/") and n.endswith(".xlsx")]
        with BytesIO(z.read(payload[0])) as buf:
            book=load_workbook(buf,read_only=True)
            assert any(9004 in row for row in book.active.values)
            book.close()


@pytest.mark.parametrize("change",[
    lambda q:q+"只在 SI 核查书签，不看正文。",
    lambda q:q+"同时刷新 Word 域，然后覆盖原稿。",
    lambda q:q.replace("不要启动 Word 或 Origin", "启动 Word 和 Origin"),
    lambda q:q+"再拟合白线并导出 PDF。",
    lambda q:q.replace("再把核查结果","不要把核查结果"),
    lambda q:q.replace("第一列能量是 eV","第一列能量是 keV，第一列能量是 eV"),
    lambda q:q.replace("main.docx","unmatched.docx"),
    lambda q:q.replace("再把核查结果和 xanes.csv 三条谱的半高边位整理成一页","仅分析 XANES，不要制作一页"),
])
def test_unbound_or_contradictory_clause_refuses_all(tmp_path,change):
    f=fixture(tmp_path); out=tmp_path/"out"; before=[digest(p) for p in f]
    r=run_request(change(Q),sources=f,destination=out)
    assert r["status"]!="succeeded" and not out.exists() and before==[digest(p) for p in f]


@pytest.mark.parametrize("variation", ["axis","units","wrong_count","occupied","ambiguous_roles","extra","no_si","bad_word","same_docs","mandatory_host"])
def test_bad_sources_or_unavailable_required_stage_do_not_publish(tmp_path,variation):
    f=fixture(tmp_path); out=tmp_path/"out"; q=Q
    if variation=="axis": f[2].write_text(f[2].read_text().replace("PhotonEnergy","Binding Energy"))
    if variation=="units": q=q.replace("能量是 eV","能量是 keV")
    if variation=="wrong_count": q=q.replace("三条谱","两条谱")
    if variation=="occupied":out.mkdir();(out/"keep").write_text("keep")
    if variation=="ambiguous_roles": f[0]=f[0].rename(tmp_path/"unknown.docx")
    if variation=="same_docs": f[1]=f[0]
    if variation=="extra": f.append(tmp_path/"meta.json");f[-1].write_text("{}")
    if variation=="no_si":f.pop(1)
    if variation=="bad_word": f[1].write_text("not a document")
    if variation=="mandatory_host":q=q.replace("只允许用自己的私有 PowerPoint", "使用私有 PowerPoint")
    before=[digest(p) for p in f]
    r=run_request(q,sources=f,destination=out)
    assert r["status"]!="succeeded" and [digest(p) for p in f]==before
    if variation=="occupied": assert [p.name for p in out.iterdir()]==["keep"]
    else: assert not out.exists()


def test_distinct_phrasing_explicit_roles_and_kev(tmp_path):
    f=fixture(tmp_path);f[0]=f[0].rename(tmp_path/"body-draft.docx");f[1]=f[1].rename(tmp_path/"appendix.docx")
    f[2].write_text(f[2].read_text().replace("PhotonEnergy (eV)","PhotonEnergy (keV)").replace("900","9.00"))
    q=("只读审查 正文=body-draft.docx 和 SI=appendix.docx 的交叉引用；"
       "分析三条 XANES 谱的半高边位，首列能量单位为 keV；"
       "将上述结果汇总成单页原生 PPT。另存所有交点明细。")
    out=tmp_path/"out";r=run_request(q,sources=list(reversed(f)),destination=out)
    assert r["status"]=="succeeded",r["nodes"]
    assert json.loads((out/"crossings.json").read_text())["crossings"][0]["first_up_eV"] == pytest.approx(9002)


def test_failed_explicit_host_review_leaves_no_bundle(tmp_path,monkeypatch):
    f=fixture(tmp_path);out=tmp_path/"out"
    monkeypatch.setattr("powerpoint_visual_review.review",lambda *a,**k:{"error":"PowerPoint unavailable"})
    assert run_request(Q,sources=f,destination=out,allow_host=True)["status"]=="failed"
    assert not out.exists()


def test_explicit_report_bindings(tmp_path):
    from word_xanes_report import bind
    files = fixture(tmp_path)
    suffix = "正文=main.docx，SI=SI.docx。全部半高交点取归一化强度0.5，按相邻点线性插值。"
    assert bind(Q + suffix, files) == bind(Q, files)
    for bad in ("正文=SI.docx", "正文=other.docx", "主文", "全部半高交点取归一化强度0.6",
                "按相邻点样条插值", "修改正文"):
        with pytest.raises(ValueError):
            bind(Q + bad, files)
