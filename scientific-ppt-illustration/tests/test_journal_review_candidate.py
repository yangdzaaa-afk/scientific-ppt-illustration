# SPDX-License-Identifier: MIT
"""A review copy is not a clean submission; confirmed local typography is not journal policy."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree
from PIL import Image
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from scientific_ppt import run_request, plan_request
from journal_local_typography import read_style

Q = "用本地样式 style.json 排版正文，按 JACS Communication 投稿要求核查正文和 SI 的标题、摘要、原生 Word REF 域和书签，不修改 SI。"
READ = "按 JACS Communication 投稿要求只读核查正文和 SI 的标题、摘要、原生 Word REF 域和书签，不修改原稿。"
STYLE = {"roles": {"body": {"size_pt": 14, "line_spacing": 1.5}}}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def field(p):
    p.add_run("Figure ")
    f = OxmlElement("w:fldSimple")
    f.set(qn("w:instr"), " REF captionOne ")
    r = OxmlElement("w:r"); text = OxmlElement("w:t"); text.text = "1"
    r.append(text); f.append(r); p._p.append(f)


def ins(p, author, ident="7"):
    tag = OxmlElement("w:ins")
    tag.set(qn("w:id"), ident); tag.set(qn("w:author"), author)
    tag.set(qn("w:date"), "2026-12-26T01:00:00Z")
    run = p.add_run("collaborator text")
    tag.append(run._r); p._p.append(tag)


def fixtures(d, setting="off", revised=True):
    main, si, style = (d/f for f in ("main.docx", "SI.docx", "style.json"))
    m = Document()
    m.add_paragraph("Novel electrocatalytic measurements", "Title")
    m.add_paragraph("Abstract", "Heading 1"); m.add_paragraph("Test results.", "Normal")
    m.add_paragraph("Results", "Heading 1")
    m.add_paragraph("This paragraph requests a local body style, not an ACS rule.")
    p = m.add_paragraph("This separate sentence contains ")
    if revised:
        ins(p,"Test collaborator")
        ins(m.sections[0].header.paragraphs[0], "Test header collaborator", "8")
    if setting != "absent":
        toggle = OxmlElement("w:trackRevisions")
        if setting is not None:
            toggle.set(qn("w:val"), setting)
        m.settings.element.append(toggle)
    p = m.add_paragraph()
    field(p); p.add_run(" H"); p.add_run("2").font.subscript = True
    p.add_run(" x"); p.add_run("2").font.superscript = True
    eq = OxmlElement("m:oMath"); rr = OxmlElement("m:r"); tt = OxmlElement("m:t"); tt.text="x+y"
    rr.append(tt); eq.append(rr); p._p.append(eq)
    pix=BytesIO(); Image.new("RGB",(32,16), "#277e74").save(pix,format="PNG")
    m.add_picture(BytesIO(pix.getvalue()))
    cap=m.add_paragraph("Figure 1. Test figure.","Caption")
    b=OxmlElement("w:bookmarkStart"); b.set(qn("w:id"), "3"); b.set(qn("w:name"),"captionOne")
    cap._p.append(b); cap.add_run(" 1"); end=OxmlElement("w:bookmarkEnd");end.set(qn("w:id"),"3");cap._p.append(end)
    m.save(main)
    s=Document(); s.add_paragraph("Figure S1. Supporting example.","Caption"); s.save(si)
    style.write_text(json.dumps(STYLE)); return [main,si,style]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def report(state):
    assert state["status"] == "succeeded", state
    return state["artifacts"]["result_1"]["metadata"]["report"]


def cli(query, paths, dst=None, audit=None):
    cmd=[sys.executable, str(SCRIPTS/"scientific_ppt.py"), "--execute","--brief","--request",query]
    for p in paths: cmd += ["--source", str(p)]
    if dst: cmd += ["--output", str(dst)]
    if audit: cmd += ["--audit-json", str(audit)]
    run=subprocess.run(cmd,capture_output=True,text=True,check=True,encoding="utf-8")
    return json.loads(run.stdout)


def test_cli_review_candidate_preserves_existing_markup_and_pins_all_inputs(tmp_path):
    src = fixtures(tmp_path); old = list(map(sha,src)); dst = tmp_path/"bundle"
    readonly = tmp_path/"read-only.json"
    state = cli(READ,src[:2],audit=readonly)
    assert state["status"]=="succeeded" and not dst.exists()
    full = json.loads(readonly.read_text())
    assert full["submission_markup"]["track_changes_setting"]=="off"
    assert full["submission_markup"]["unresolved_revision_elements"]==2
    assert full["companion"]["submission_markup"]["submission_markup_status"]=="no_detected_markup"
    state=cli(Q,src,dst)
    assert state["status"]=="succeeded" and not state["deliverable_ready"]
    brief=state["result"]["metadata"]["report"]
    rep=json.loads((dst/"journal-review.json").read_text())
    assert not state["result"]["metadata"]["host_started"]
    srcinfo=rep["format"]["typography_source"]
    assert srcinfo == {"name":"style.json","sha256":old[2],"kind":"explicit_local_preference_not_journal_rule"}
    assert brief["typography_source"]==srcinfo and brief["journal_checks"]["main"]["status"]=="review"
    assert rep["format"]["spec"]=="style" and rep["review_required"]
    lint=rep["lint"]; assert lint["journal_scope"]["article_type"]=="Communication"
    assert lint["journal_scope"]["part"]=="main" and lint["companion"]["journal_scope"]["part"]=="si"
    assert lint["source_sha256"]==sha(dst/"main.docx") and lint["companion"]["source_sha256"]==old[1]
    audit=lint["submission_markup"]
    assert audit["track_changes_setting"]=="off" and audit["revision_elements_by_kind"]["ins"]==2
    assert audit["submission_markup_status"]=="annotated_review_copy"
    assert audit["revision_elements_by_author"]["Test collaborator"] == 1
    assert audit["revision_elements_by_author"]["Test header collaborator"] == 1
    assert audit["revision_elements_by_author"]["Scientific PPT Illustration"]==rep["format"]["revisions"]>0
    assert brief["review_copy"]["unresolved_revision_elements"]==audit["unresolved_revision_elements"]
    assert brief["review_copy"]["submission_readiness"]=="not_certified"
    assert any(x["code"]=="submission_markup_review" for x in lint["findings"])
    assert lint["native_word_references"]["fields"] and "native_word_references" in lint["companion"]
    assert all(x==sha(p) for x,p in zip(old,src)) and (dst/"SI.docx").read_bytes()==src[1].read_bytes()
    with ZipFile(src[0]) as a, ZipFile(dst/"main.docx") as b:
        assert a.namelist()==b.namelist()
        from test_word_generated_style_variants import assert_only_generated_style_definitions
        assert_only_generated_style_definitions(a, b)
        ra,rb=[etree.fromstring(z.read("word/document.xml")) for z in (a,b)]
        for tag in ("ins","fldSimple","bookmarkStart","bookmarkEnd","vertAlign","drawing","sectPr","oMath"):
            nodes=lambda r:[etree.tostring(el,method="c14n",exclusive=True) for el in r.iter() if etree.QName(el).localname==tag]
            assert nodes(ra) and nodes(ra)==nodes(rb), tag
    assert Document(dst/"main.docx").paragraphs and (dst/"SI.docx").read_bytes()==src[1].read_bytes()


@pytest.mark.parametrize("setting,expected", [("absent","absent"),("0","off"),("false","off"),("off","off"),
                                               ("true","on"),(None,"on"),("1","on"),("bogus","unknown")])
def test_tracking_and_markup_are_independent(tmp_path,setting,expected):
    src=fixtures(tmp_path,setting=setting,revised=False)
    r=report(run_request(READ,sources=src[:2]))["submission_markup"]
    assert r["track_changes_setting"]==expected and r["unresolved_revision_elements"]==0
    msg={"on":"tracking_enabled","unknown":"unknown_settings"}.get(expected,"no_detected_markup")
    assert r["submission_markup_status"]==msg and r["submission_readiness"]=="not_certified"


@pytest.mark.parametrize("query",[
    Q.replace("style.json","other.json"), Q.replace("style.json","STYLE.JSON"),
    Q.replace("排版正文","排版正文和 SI"), Q+" 另存 PDF",
    Q.replace("不修改 SI","刷新 Word REF 域"), Q.replace("不修改 SI","接受全部修订"),
    Q.replace("按 JACS","按 Nature 和 JACS"), Q.replace("用本地样式","不要用本地样式"),
    Q.replace("排版正文","只检查正文"), Q.replace("JACS Communication","JACS Communication 或 Article"),
])
def test_rejects_ambiguous_extra_actions_and_wrong_names(tmp_path,query):
    src=fixtures(tmp_path); dst=tmp_path/"bundle"; pins=list(map(sha,src))
    state=run_request(query,sources=src,destination=dst)
    assert state["status"]=="needs_input" and not dst.exists() and list(map(sha,src))==pins


def test_no_style_by_position_only_and_extra_files_or_renderers(tmp_path):
    src=fixtures(tmp_path); dst=tmp_path/"bundle"
    other=tmp_path/"other.json"; other.write_text("{}")
    for q, paths, extras in [
        ("按 JACS Communication 投稿要求排版正文，核查正文和 SI",src,{}),
        (Q,src[:-1],{}),(Q,[src[0],src[0],src[2]],{}),(Q,[*src,other],{}),
        (Q,[src[2],*src[:2]],{}),(Q,src,{"operations":[]}), (Q,src,{"renderer":"direct"}),
    ]:
        assert run_request(q,sources=paths,destination=dst,**extras)["status"]=="needs_input"
        assert not dst.exists()


def test_alternate_order_absolute_name_and_journal_like_style_name(tmp_path):
    src=fixtures(tmp_path); src[2]=src[2].rename(tmp_path/"Nature Article.json")
    q=f"按 JACS Communication 投稿要求，用本地样式“{src[2]}”仅排版主文，检查主文和 SI"
    rep=report(run_request(q,sources=src,destination=tmp_path/"new"))
    assert rep["lint"]["journal_scope"]["id"]=="jacsat"
    assert rep["format"]["typography_source"]["name"]==src[2].name


@pytest.mark.parametrize("bad",[{"extends":"private.json",**STYLE},{"layout":{"toc":3},**STYLE},
    {"provenance":{"id":"jacsat"},**STYLE},{"policies":[] ,**STYLE},{"roles":{"body":{"size_pt":-1}}},
    {"roles":{"nonsense":{"size_pt":14}}}, {"roles":{}}, {"roles":{"body":{"color":"FF0000"}}}])
def test_local_style_is_closed_and_cannot_load_side_files(tmp_path,bad):
    src=fixtures(tmp_path); src[2].write_text(json.dumps(bad)); dst=tmp_path/"bundle"
    r=run_request(Q,sources=src,destination=dst)
    assert r["status"]!="succeeded" and not dst.exists()


def test_frozen_local_style_and_existing_destination(tmp_path):
    src=fixtures(tmp_path); h=sha(src[2]); src[2].write_text('{"roles":{"body":{"size_pt":10}}}')
    with pytest.raises(ValueError,match="changed"):read_style(src[2],h)
    src[2].write_text('{"roles":{"body":{"size_pt":10,"size_pt":14}}}')
    with pytest.raises(ValueError,match="Duplicate"):read_style(src[2],sha(src[2]))
    src[2].write_text(json.dumps(STYLE))
    dest=tmp_path/"already";dest.mkdir(); (dest/"keep").write_text("preserve")
    assert run_request(Q,sources=src,destination=dest)["status"]=="failed"
    assert [x.name for x in dest.iterdir()]==["keep"] and (dest/"keep").read_text()=="preserve"


def test_comments_only_also_not_a_clean_copy(tmp_path):
    src=fixtures(tmp_path,setting="off",revised=False)
    d=Document(src[0]); d.add_comment(d.paragraphs[-1].runs[0],text="Synthetic unresolved comment.",author="Collaborator")
    d.save(src[0])
    r=report(run_request(READ,sources=src[:2]))["submission_markup"]
    assert r["unresolved_revision_elements"]==0 and r["comments"]==1
    assert r["submission_markup_status"]=="annotated_review_copy"


def test_plan_describes_three_roles_not_a_clean_submission(tmp_path):
    src=fixtures(tmp_path); plan=plan_request(Q,sources=src)
    assert plan["joint_journal"] and plan["route"]["route"]=="manuscript_format"
    assert {k:Path(v) for k,v in plan["source_binding"].items()}==dict(zip(("source","companion","local_style"),src))
    assert "no Word host or submission clearance" in plan["route"]["support"]["host_boundary"]
