# SPDX-License-Identifier: MIT
"""Numbered methods and references after a research table must retain their actual owner."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.shared import Pt
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_semantics import W,build_index
from scientific_ppt import run_request

REQUEST = ("用本地样式 style.json 排版正文，按 JACS Communication 投稿要求核查正文和 SI 的"
           "图注、原生 Word REF 域和书签，不修改 SI。")


def number(p,text):
    r=p.add_run(text);r.font.size=Pt(10)
    props=E.SubElement(p._p.get_or_add_pPr(),W+"numPr")
    for k,v in (("ilvl","0"),("numId","7")):E.SubElement(props,W+k,{W+"val":v})


def fp(path):return sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("section,cell,ordinary", [(False,"References",True),(False,"Element",True),
                                                    (True,"Results",False),(True,"Element",False)])
def test_joint_candidate_edits_only_actual_body_and_checks_its_figure(tmp_path,section,cell,ordinary):
    main,si,sty=(tmp_path/f for f in ("main.docx","SI.docx","style.json"))
    d=Document();d.add_heading("Measured material",0);d.add_paragraph("Abstract: Account of testing.")
    d.add_heading("Results",1);d.add_paragraph("An independent body paragraph.")
    if section:d.add_heading("References",1)
    cellp=d.add_table(1,1).cell(0,0).paragraphs[0];cellp.add_run(cell)
    text="Other study. Parameters of Figure S85." if section else "Compare Figure S2 before measuring the next plateau."
    number(d.add_paragraph(),text);d.save(main)
    d=Document();d.add_paragraph("Figure S2. Measured plateau.",style="Caption");d.save(si)
    sty.write_text(json.dumps({"roles":{"body":{"size_pt":14}}}))
    old={p:fp(p) for p in (main,si,sty)};out=tmp_path/"candidate"
    state=run_request(REQUEST,sources=[main,si,sty],destination=out)
    assert state["status"]=="succeeded" and fp(out/"SI.docx")==old[si]
    assert all(fp(p)==h for p,h in old.items())
    with ZipFile(main) as za, ZipFile(out/"main.docx") as zb:
        def row(z):
            x=E.fromstring(z.read("word/document.xml"));return next(p for p in x.iter(W+"p") if ''.join(p.itertext()).strip()==text)
        a,b=row(za),row(zb)
        canon=lambda e:E.tostring(e,method="c14n",exclusive=True)
        if ordinary:
            assert list(b.iter(W+"pPrChange")) and canon(a)!=canon(b)
            assert canon(a.find(W+"pPr/"+W+"numPr"))==canon(b.find(W+"pPr/"+W+"numPr"))
        else:assert canon(a)==canon(b)
    audit=json.loads((out/"journal-review.json").read_bytes())["lint"]
    assert [(r["label"],r["status"]) for r in audit["citation_bindings"]]==([("S2","exact_caption")] if ordinary else [])


def test_cell_local_section_inherits_without_leaking_to_its_neighbor_or_parent(tmp_path):
    doc=Document()
    # Same row in a research table; only the first cell has its own bibliography.
    tb=doc.add_table(1,2);a,b=tb.rows[0].cells
    a.paragraphs[0].text="References";number(a.add_paragraph(),"First cell entry mentions Figure 11.")
    number(b.paragraphs[0],"Second cell procedure uses Figure 12.")
    number(doc.add_paragraph(),"Main procedure uses Figure 13.")
    doc.add_heading("References",1)
    tb=doc.add_table(1,2);a,b=tb.rows[0].cells
    a.paragraphs[0].text="Results";number(a.add_paragraph(),"Local procedure cites Figure 14.")
    number(b.paragraphs[0],"Inherited reference mentions Figure 15.")
    number(doc.add_paragraph(),"Main numbered reference mentions Figure 16.")
    doc.add_heading("Methods",1);number(doc.add_paragraph(),"Resumed procedure uses Figure 17.")
    path=tmp_path/"article.docx";doc.save(path)
    rows=[r for r in build_index(path)["paragraphs"] if r["numbering"]]
    assert [r.get("bibliography_entry",False) for r in rows]==[True,False,False,False,True,True,False]
