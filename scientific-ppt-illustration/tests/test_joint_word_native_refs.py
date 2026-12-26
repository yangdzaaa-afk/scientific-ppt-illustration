# SPDX-License-Identifier: MIT
"""A cached caption-looking value is not evidence of a valid native Word link."""
import hashlib
from pathlib import Path
import sys

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import plan_request, run_request
from caption_bindings import native_refs_requested

Q = "只读核查正文和 SI 的图表交叉引用，检查 REF 域和书签，不修改任何文档。"

def elt(tag, **attrs):
    node = OxmlElement("w:"+tag)
    for key,val in attrs.items():
        node.set(qn("w:"+key),str(val))
    return node

def inline(p, code, text, complex_field=False):
    if complex_field:
        def mark(kind):
            p.add_run()._r.append(elt("fldChar",fldCharType=kind))
        mark("begin")
        for value in (code[:2],code[2:]):
            instr=elt("instrText");instr.text=value;p.add_run()._r.append(instr)
        mark("separate");p.add_run(text);mark("end")
    else:
        f=elt("fldSimple",instr=code);run=elt("r");t=elt("t");t.text=text
        run.append(t);f.append(run);p._p.append(f)
    return p

def cap(d,kind,key,i,number,complex_field,s=False):
    p=d.add_paragraph(kind+" ",style="Caption");p._p.append(elt("bookmarkStart",name=key,id=i))
    if s:p.add_run("S")
    inline(p,"SEQ "+kind+r" \r "+str(number),str(number),complex_field)
    p._p.append(elt("bookmarkEnd",id=i));p.add_run(". Synthetic control.")

def call(tmp,m,s,request=Q):
    a,b=tmp/"1.docx",tmp/"2.docx";m.save(a);s.save(b)
    before=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (a,b)]
    state=run_request(request,sources=[a,b])
    assert state["status"]=="succeeded" and not state["artifacts"]["result_1"]["metadata"]["host_started"]
    out=state["artifacts"]["result_1"]["metadata"]["report"]
    assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in (a,b)]==before
    assert [out["source_sha256"],out["companion"]["source_sha256"]]==before
    assert set(tmp.iterdir())=={a,b}
    return out

@pytest.mark.parametrize("complex_field",[True,False])
def test_local_ref_is_not_rescued_by_companion_even_when_cached_caption_exists(tmp_path,complex_field):
    m,s=Document(),Document()
    cap(m,"Figure","_RefHere",1,4,complex_field)
    cap(s,"Figure","_RefOnlyInSI",1,3,not complex_field,True)
    inline(m.add_paragraph("See Figure ")," REF _RefOnlyInSI ", "4",complex_field)
    inline(s.add_paragraph("See Figure "),'REF "_RefOnlyInSI" \\h',"S3",not complex_field)
    r=call(tmp_path,m,s)
    assert r["citation_bindings"][0]["status"]=="exact_caption"
    assert r["findings"][0]["code"]=="word_ref_not_found_in_main_story"
    row=r["native_word_references"]["fields"][0]
    assert (row["status"],row["paragraph"],row["bookmark"])==("not_found_in_main_story",2,"_RefOnlyInSI")
    other=r["companion"]["native_word_references"]["fields"][0]
    assert (other["status"],other["target_paragraphs"],other["target_sequences"])==(
        "saved_text_matches",[1,1],[{"kind":"Figure","saved_value":"3"}])
    assert r["status"]=="review" and r["companion"]["status"]=="found"

@pytest.mark.parametrize("complex_field",[True,False])
def test_same_name_in_both_files_does_not_shadow_different_local_table(tmp_path,complex_field):
    m,s=Document(),Document()
    cap(m,"Table","same",7,5,complex_field)
    cap(s,"Table","same",7,2,not complex_field,True)
    cap(s,"Table","S5",8,5,complex_field,True)
    inline(m.add_paragraph("See Table "),"REF same","5",complex_field)
    inline(s.add_paragraph("See Table "),"REF same","S5",not complex_field)
    m.add_paragraph("See Table S2.")
    r=call(tmp_path,m,s);other=r["companion"]
    assert not r["findings"] and r["status"]=="review" and other["status"]=="review"
    assert other["citation_bindings"][0]["status"]=="exact_caption"
    row=other["native_word_references"]["fields"][0]
    assert (row["status"],row["saved_value"],row["bookmark_text"])==("stale_cache","S5","S2")
    assert row["target_sequences"]==[{"kind":"Table","saved_value":"2"}]

@pytest.mark.parametrize("code",["PAGEREF here",r"REF here \p",r"REF here \n",r"REF here \* MERGEFORMAT"])
def test_host_dependent_or_unsupported_switch_never_compares_numbers(tmp_path,code):
    m=Document();s=Document();cap(s,"Figure","here",3,3,True)
    inline(s.add_paragraph("See Figure "),code,"3",True)
    r=call(tmp_path,m,s)["companion"]
    assert r["native_word_references"]["fields"][0]["status"]=="local_target_cache_unverified"
    assert r["status"]=="review"

@pytest.mark.parametrize("form",["spans_paragraphs","tab_target","tab_result","empty_result","duplicate","no_id","broken_end","bad_field","unclosed"])
def test_nonordinary_target_or_field_is_not_certified(tmp_path,form):
    m=Document();s=Document();p=s.add_paragraph("Table ")
    b=elt("bookmarkStart",name="key",id="2");p._p.append(b)
    if form=="no_id": del b.attrib[qn("w:id")]
    p.add_run("8")
    if form=="tab_target":p.add_run().add_tab()
    if form=="spans_paragraphs":p=s.add_paragraph()
    end=elt("bookmarkEnd",id="2")
    if form=="no_id":del end.attrib[qn("w:id")]
    if form!="broken_end":p._p.append(end)
    if form=="duplicate":cap(s,"Table","KEY",3,8,False)
    f=inline(s.add_paragraph("See Table "),"REF" if form=="bad_field" else "REF key","" if form=="empty_result" else "8",form=="unclosed")
    if form=="tab_result":f._p[-1][0].append(elt("tab"))
    if form=="unclosed":f._p.remove(f._p[-1])
    r=call(tmp_path,m,s)["companion"];report=r["native_word_references"];assert r["status"]=="review"
    if form=="unclosed":assert report["unbalanced_fields"]
    else:
        expected=("ambiguous_or_malformed_local_bookmark" if form in ("duplicate","no_id","broken_end") else
                  "unparsed_reference_instruction" if form=="bad_field" else "local_target_cache_unverified")
        assert report["fields"][0]["status"]==expected

def test_deleted_refs_are_not_current_and_plain_cites_are_not_native_refs(tmp_path):
    m,s=Document(),Document();m.add_paragraph("See Figure S3.");cap(s,"Figure","fig",9,3,False,True)
    p=inline(m.add_paragraph(),"REF ghost","3");f=p._p[-1];d=elt("del");p._p.append(d);d.append(f)
    r=call(tmp_path,m,s)
    assert r["native_word_references"]["fields"]==[] and r["status"]=="found"

@pytest.mark.parametrize("q",["按 JACS 的投稿要求检查正文和 SI","只读检查正文和 SI 的图注编号，不检查 Word 书签。"])
def test_old_joint_journal_or_text_scope_does_not_enable_native_check(tmp_path,q):
    m,s=Document(),Document();cap(m,"Table","here",1,2,True)
    inline(m.add_paragraph("See Table "),"REF nonexistent","2")
    r=call(tmp_path,m,s,q)
    assert "native_word_references" not in r and "native_word_references" not in r["companion"]
    if "JACS" in q:assert r["spec"]=="jacs_article"

def test_brief_and_execution_agree_without_starting_host(tmp_path):
    docs=[tmp_path/n for n in ("man.docx","si.docx")]
    for f in docs:Document().save(f)
    assert "never resolve across files" in plan_request(Q,sources=docs)["source_binding"]["delivery_boundary"]
    assert run_request(Q,sources=docs[:1])["status"]=="needs_input"
    assert native_refs_requested("核对Word交叉引用，不要刷新 REF 域")
    assert not native_refs_requested("找一种 reference style")

@pytest.mark.parametrize("query",[
    "按 JACS 的投稿要求只读检查正文和 SI 的原生 Word REF 交叉引用及书签，不修改文档，不刷新域。",
    "按 JACS 的投稿要求检查正文和 SI 的图表交叉引用和书签，不修改任何文档",
])
def test_explicit_negative_word_edit_is_not_positive_journal_format(tmp_path,query):
    m,s=Document(),Document()
    cap(m,"Table","main",1,2,True)
    inline(m.add_paragraph("See Table "), "REF nonexistent", "2")
    r=call(tmp_path,m,s,query)
    assert r["spec"]=="jacs_article"
    assert r["native_word_references"]["fields"][0]["status"]=="not_found_in_main_story"
    assert r["status"]=="review"
    docs=[tmp_path/"1.docx",tmp_path/"2.docx"]
    assert plan_request("按 JACS 投稿要求排版正文，并检查 SI，不修改原稿",sources=docs)["route"]["route"]=="manuscript_format"

@pytest.mark.parametrize("story", ["header", "footer", None])
def test_absence_from_main_story_does_not_claim_absence_from_file(tmp_path, story):
    m, s = Document(), Document()
    inline(m.add_paragraph("Observed label: "), "REF zone", "Old cache", complex_field=(story == "footer"))
    if story:
        p = getattr(m.sections[0], story).paragraphs[0]
        p._p.append(elt("bookmarkStart", name="zone", id=3))
        p.add_run("Zone A")
        p._p.append(elt("bookmarkEnd", id=3))
    report = call(tmp_path, m, s)
    refs = report["native_word_references"]
    assert [f["status"] for f in refs["fields"]] == ["not_found_in_main_story"]
    assert "another story in this same DOCX" in refs["scope"]
    assert "bookmark_text" not in refs["fields"][0]
    assert report["status"] == "review"
