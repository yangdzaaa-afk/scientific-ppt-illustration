# SPDX-License-Identifier: MIT
"""Only explicit textual panel references in visible, authored figure/scheme prose."""
import json
from pathlib import Path
import sys
import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_lint import _citation_labels
from scientific_ppt import main

@pytest.mark.parametrize("text,labels",[
    ("Fig. S3(a)–(d)",["S3a","S3b","S3c","S3d"]),
    ("Fig. 7(a), (c), and (e)",["7a","7c","7e"]),
    ("Fig. 7(a), (c, e and g)",["7a","7c","7e","7g"]),
    ("Scheme 3(A, C, and E)",["3A","3C","3E"]),
    ("Fig. 1(A–D)",["1A","1B","1C","1D"]),
    ("Fig. 2(a)–2(d) and 3(b)",["2a","2b","2c","2d","3b"]),
    ("Scheme 3(A) through (D) and (F)",["3A","3B","3C","3D","3F"]),
    ("Fig. S1a to (c); and (e) is not bound",["S1a","S1b","S1c"]),
    ("Scheme 3(A) – Scheme 3(D) and Scheme 5(a).",["3A","3B","3C","3D","5a"]),
    ("Table 2(a)–(c), Eq. 4(b) and (d)",["2","4"]),
    ("Activity (a) and (c). Fig. 1(a) and (a.u.). (c) was excluded.",["1a"]),
    ("Fig. 1(a) and (b)eta; (c) is a separate clause.",["1a"]),
    ("Fig. 2(a) and (q < 0.1).",["2a"]),
    ("Figs. S2–4; Fig. 5(d–f)",["S2","S3","S4","5d","5e","5f"]),
])
def test_bounded_anchored_grammar(text,labels):
    assert [label for _,label in _citation_labels(text)]==labels

@pytest.mark.parametrize("text,explicit",[
    ("Fig. 2(d)–(a)",["2d","2a"]),
    ("Fig. 2(a)–3(b)",["2a","3b"]),
    ("Fig. 2(a)–Fig. 3(c)",["2a","3c"]),
    ("Fig. 2(a, b)–(e)",["2a","2b","2e"]),
    ("Fig. 2(a)–(c, e)",["2a","2c","2e"]),
    ("Fig. 2(a)–(bc)",["2a"]),
    ("Figs. S3–5(a)",["S3","S5a"]),
])
def test_ambiguous_range_keeps_only_identifiable_endpoints(text,explicit):
    rows=list(_citation_labels(text))
    assert [label for kind,label in rows if kind!="pending_range"]==explicit
    assert sum(kind=="pending_range" for kind,_ in rows)==1


def test_actual_joint_cli_keeps_caption_role_and_excludes_zotero_cache(tmp_path,capsys):
    m=Document();m.add_paragraph("See Fig. S3(a)–(d).")
    m.add_paragraph("Figure 7. (a) Start; (c) Control.",style="Caption")
    a=tmp_path/"main.docx";m.save(a)
    s=Document();s.add_paragraph("Figure S3. (a) First; (c) Third; (d) End.",style="Caption")
    p=s.add_paragraph("Figure S1. Compare Fig. 7(a), (c), and (e). See also Fig. 7(a)")
    f=OxmlElement("w:fldSimple");f.set(qn("w:instr")," ADDIN ZOTERO_ITEM CSL_CITATION {} ")
    r=OxmlElement("w:r");t=OxmlElement("w:t");t.text=" and (f), Fig. 18(a)–(g)";r.append(t);f.append(r);p._p.append(f)
    p.add_run(" and (g).")  # never bridge the intervening field
    b=tmp_path/"SI.docx";s.save(b);raw=[x.read_bytes() for x in (a,b)]
    receipt=tmp_path/"audit.json"
    main(["--request","按 JACS 的投稿要求检查正文和 SI","--source",str(a),"--source",str(b),
          "--execute","--brief","--audit-json",str(receipt)])
    brief=json.loads(capsys.readouterr().out);assert brief["status"]=="succeeded"
    report=json.loads(receipt.read_bytes());si=report["companion"]
    assert [v["label"] for v in report["citation_bindings"]]==["S3a","S3b","S3c","S3d"]
    assert [v["label"] for v in si["citation_bindings"]]==["7a","7c","7e","7a"]
    for r,label,context,owner in [(report,"S3b","body","si"),(si,"7e","caption","main")]:
        item=next(v for v in r["findings"] if v["code"]=="panel_not_declared")
        assert (item["label"],item["context"],item["status"])==(label,context,"parent_only_unverified")
        assert item["targets"][0]["document_role"]==owner
    assert raw==[x.read_bytes() for x in (a,b)]
