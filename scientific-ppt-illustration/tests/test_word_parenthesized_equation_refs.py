# SPDX-License-Identifier: MIT
"""Common equation callouts are neither bare number lookups nor figure/table labels."""
import json
import sys
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_lint import _citation_labels, lint
from scientific_ppt import run_request
from test_joint_word_native_refs import cap, inline

Q="用本地样式 role.json 只排版正文的图注，按 JACS Communication 投稿要求核查正文和 SI 的图号、表号与公式编号，另核查正文的原生 Word REF 域和书签，不修改 SI。"


def test_equation_callout_does_not_find_same_number_figure_table_or_unrelated_parenthesis(tmp_path):
    d,s=Document(),Document()
    d.add_paragraph("See Eq. (S1), Equation (S2), Figure S2 and Table S2. Weighing IDs (8) and (9).")
    for k,label in (("Equation",1),("Figure",2),("Table",2)):
        cap(s,k,k,30+label+(2 if k=="Table" else 0),label,True,True)
    p=d.add_paragraph("A citation cache has ");inline(p," ADDIN ZOTERO_ITEM CSL_CITATION {} ","Eq. (S3)")
    p.add_run("; authors also use Eq. (S1).")
    p=d.add_paragraph("Formatted numerals are not baseline identifiers: Eq. (")
    p.add_run("3").font.superscript=True;p.add_run("). Plain Eq. (S2).")
    p=d.add_paragraph("A native mathematical operand: Eq. (")
    math=OxmlElement("m:oMath");r=OxmlElement("m:r");t=OxmlElement("m:t");t.text="4";r.append(t);math.append(r);p._p.append(math)
    p.add_run("), then ordinary Eq. (S1).")
    m,si=tmp_path/"main.docx",tmp_path/"SI.docx";d.save(m);s.save(si);r=lint(m,companion=si)
    assert [(x["kind"],x["label"],x["status"]) for x in r["citation_bindings"]]==[
        ("Equation","S1","exact_caption"),("Equation","S2","missing"),("Figure","S2","exact_caption"),
        ("Table","S2","exact_caption"),("Equation","S1","exact_caption"),("Equation","S2","missing"),("Equation","S1","exact_caption")]


@pytest.mark.parametrize("s,expected",[
    ("Eqs. (S1)–(S3) and (S6).",["S1","S2","S3","S6"]),
    ("Equation (1) and (2) specimens.",["1"]),
    ("Eq.(1) and Eq. (S2), then (3).",["1","S2"]),
    ("Only units (m), n (4), Eq. (x + 1), Equation (2+3), Table (3).",[]),
    ("From Eqs. (1)–(S4) or Eqs. (8)–(5).",["1","?","S4","8","?","5"]),
    ("Figure S2(a)–Eq. (1).",["S2a","1"]),
])
def test_only_delimited_owned_equation_numbers(s,expected):
    assert ["?" if k=="pending_range" else v for k,v in _citation_labels(s)]==expected


@pytest.mark.parametrize("complex_field",[False,True])
def test_word_ref_needs_ordinary_explicit_prefix_number_and_closing_parenthesis(tmp_path,complex_field):
    d=Document();cap(d,"Table","tbl",3,2,not complex_field);cap(d,"Equation","eq",4,2,complex_field)
    records=[("Eq. (","tbl",")","caption_kind_mismatch"),("Equation (","eq",")","saved_text_matches"),
             ("Specimen (","tbl",")","saved_text_matches"),("Eq. (","tbl"," + 1)","saved_text_matches"),("Eq. (","tbl",")x","saved_text_matches")]
    for prefix,key,end,_ in records:
        p=d.add_paragraph("Check "+prefix);inline(p,"REF "+key,"2",complex_field);p.add_run(end+".")
    # A raised closing delimiter does not establish an ordinary equation token.
    p=d.add_paragraph("Check Eq. (");inline(p,"REF tbl","2",complex_field);p.add_run(")").font.superscript=True
    m=tmp_path/"x.docx";d.save(m);r=lint(m,native_refs=True)["native_word_references"]["fields"]
    assert [x["status"] for x in r]==[i[-1] for i in records]+["saved_text_matches"]
    assert r[0]["literal_kind"]=="Equation" and r[0]["target_sequence_kind"]=="Table" and r[0]["cache_text_matches"]


@pytest.mark.parametrize("scope,roles,ok",[("图注",{"Figure":{"size_pt":11}},True),
    ("表注",{"Table":{"size_pt":11}},True),("图注",{"Figure":{"size_pt":11},"body":{"size_pt":11}},False),
    ("图注",{"Table":{"size_pt":11}},False)])
def test_compound_closed_role_style_and_native_review_are_independent(tmp_path,scope,roles,ok):
    d,s=Document(),Document();cap(d,"Table","tbl",3,2,True);cap(d,"Figure","fig",4,2,True)
    p=d.add_paragraph("See Eq. (");inline(p,"REF tbl","2");p.add_run(").")
    s.add_paragraph("Figure S2. Independent SI.")
    files=[tmp_path/n for n in ("main.docx","SI.docx","role.json")]
    d.save(files[0]);s.save(files[1]);files[2].write_text(json.dumps({"roles":roles}))
    before=[p.read_bytes() for p in files];dst=tmp_path/"issue"
    state=run_request(Q.replace("正文的图注","正文的"+scope),sources=files,destination=dst)
    assert (state["status"]=="succeeded")==ok and dst.exists()==ok and before==[p.read_bytes() for p in files]
    if ok:
        rep=json.loads((dst/"journal-review.json").read_text());rr=rep["lint"]
        assert (dst/"SI.docx").read_bytes()==before[1] and set(x["role"] for x in rep["format"]["applied"])==set(roles)
        assert rr["native_word_references"]["counts"]=={"caption_kind_mismatch":1}
        assert "native_word_references" not in rr["companion"]
