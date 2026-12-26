# SPDX-License-Identifier: MIT
"""Quantity evidence must not infer the sign, digits or unit from hidden text."""
import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE as Style
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from manuscript_quantities import compare_measured_value
from scientific_ppt import main


def element(name, **attrs):
    n = OxmlElement("w:"+name)
    for key, value in attrs.items():
        n.set(qn("w:"+key), value)
    return n


def observe(tmp_path, doc, **loc):
    path = tmp_path / "observation.docx"
    doc.save(path)
    return compare_measured_value(-10, "mV", [{"document": "d", **loc}],
                                 root=tmp_path, documents={"d": {"source": path.name}})["observations"][0]


def hidden(o):
    assert o["status"] == "unverified_word_quantity_visibility"
    assert not {"value", "raw", "converted", "difference"} & o.keys()
    return o["visibility"][0]


@pytest.mark.parametrize("section", ["prefix", "sign", "unit", "suffix"])
def test_local_selected_interval_includes_authored_anchors(tmp_path, section):
    d = Document(); p = d.add_paragraph()
    for key, part in [("outside","Other −11 mV. "),("prefix","Here: "),("sign","−"),("number","10 "),
                      ("unit","mV"),("suffix","; next"),("outside"," hide −20 mV")]:
        p.add_run(part).font.hidden = key in {section, "outside"}
    o = observe(tmp_path, d, prefix="Here: ", suffix="; next")
    assert hidden(o) == {"property":"w:vanish", "state":"on", "source":"direct run"}


def test_active_properties_not_history_or_distant_hidden_text(tmp_path):
    d = Document(); p = d.add_paragraph()
    p.add_run("Old −22 mV; ").font.hidden = True
    r = p.add_run("Here: −10 mV; next"); history = element("rPrChange", id="4", author="Collaborator")
    props = element("rPr"); props.append(element("vanish")); history.append(props); r._r.get_or_add_rPr().append(history)
    p.add_run(" unrelated note").font.hidden = True
    assert observe(tmp_path, d, prefix="Here: ", suffix="; next")["status"] == "found"


@pytest.mark.parametrize("mode,expected", [("paragraph","on"),("character","on"),("doc-default","on"),
                                           ("override","found"),("double-toggle","style_toggle_cancellation_unverified"),("false-style","on"),
                                           ("web","on"),("invalid","unresolved"),("duplicate","unresolved"),
                                           ("cycle","unresolved"),("missing","unresolved")])
def test_style_chain_and_direct_override(tmp_path, mode, expected):
    d = Document(); p = d.add_paragraph("Here: "); r = p.add_run("−"); p.add_run("10 mV.")
    if mode in {"paragraph", "character", "override", "double-toggle", "false-style", "cycle"}:
        kind = Style.PARAGRAPH if mode=="paragraph" else Style.CHARACTER
        a = d.styles.add_style("RootGlyph",kind); a.font.hidden = True
        b = d.styles.add_style("LocalGlyph",kind); b.base_style = a
        if kind==Style.PARAGRAPH:p.style=b
        else:r.style=b
        if mode=="override":r.font.hidden=False
        if mode=="double-toggle":b.font.hidden=True
        if mode=="false-style":b.font.hidden=False
        if mode=="cycle":a.base_style=b
    elif mode=="doc-default":
        d.styles.element.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr")).append(element("vanish"))
    elif mode=="missing":r._r.get_or_add_rPr().append(element("rStyle",val="Unknown"))
    else:
        props=r._r.get_or_add_rPr();props.append(element("webHidden",val="true" if mode=="web" else "invalid"))
        if mode=="duplicate":props.append(element("webHidden",val="0"))
    o=observe(tmp_path,d,prefix="Here: ")
    if expected=="found": assert o["status"]=="found"
    else: assert hidden(o)["state"]==expected


def test_structural_warning_has_precedence_and_other_table_labels_do_not_poison_unit(tmp_path):
    d=Document(); tb=d.add_table(2,1); c=tb.cell(0,0).paragraphs[0]
    c.add_run("Reviewer label").font.hidden=True;c.add_run(" (mV)")
    v=tb.cell(1,0).paragraphs[0].add_run("−10")
    loc=dict(table=1,row=2,column=1,unit_row=1)
    assert observe(tmp_path,d,**loc)["status"]=="found"
    v.font.hidden=True
    o=observe(tmp_path,d,**loc)
    assert hidden(o)["source"]=="direct run" and o["cell_role"]=="value"
    c._p.append(element("fldSimple",instr="REF Electrode"))
    assert observe(tmp_path,d,**loc)["status"]=="unverified_word_quantity_boundary"


def test_conditional_table_style_not_a_proven_display_mode(tmp_path):
    d=Document();tb=d.add_table(2,1);sty=d.styles.add_style("ConditionalNotes",Style.TABLE);tb.style=sty
    region=element("tblStylePr",type="firstRow");rp=element("rPr");rp.append(element("vanish"));region.append(rp);sty.element.append(region)
    tb.cell(0,0).text="Potential (mV)";tb.cell(1,0).text="−10"
    o=observe(tmp_path,d,table=1,row=2,column=1,unit_row=1)
    assert hidden(o)["state"]=="unresolved" and "condition" in o["visibility"][0]["source"]


def test_real_joint_entry_hidden_unit_prefix_vs_visible_control(tmp_path,capsys):
    w=Workbook();w.active.append(["Potential (mV)"]);w.active.append([-10]);w.save(tmp_path/"data.xlsx")
    for k in ("main","si"):
        d=Document();p=d.add_paragraph("Potential: −10 ");r=p.add_run("m");p.add_run("V.")
        a=d.styles.add_style("ReviewBase",Style.CHARACTER);a.font.hidden=True
        b=d.styles.add_style("LocalReview",Style.CHARACTER);b.base_style=a;r.style=b
        if k=="main":r.font.hidden=False
        d.save(tmp_path/(k+".docx"))
    m={"sources":{"data":"data.xlsx"},"objects":{"control":{"inputs":["data"]}},
       "documents":{k:{"source":k+".docx"} for k in ("main","si")},
       "quantities":[{"id":"v","reference":{"source":"data","sheet":"Sheet","cell":"A2","unit_cell":"A1"},
                      "observations":[{"document":k,"prefix":"Potential: "} for k in ("main","si")]}]}
    path=tmp_path/"review.json";path.write_text(json.dumps(m));before={f:f.read_bytes() for f in tmp_path.iterdir()}
    out=tmp_path/"audit.json"
    main(["--request","把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值","--source",str(path),
          "--execute","--brief","--audit-json",str(out)])
    brief=json.loads(capsys.readouterr().out);assert brief["status"]=="succeeded"
    row=json.loads(out.read_text())["checks"]["quantities"][0]
    assert row["status"]=="review" and row["observations"][0]["status"]=="found"
    assert hidden(row["observations"][1])=={"property":"w:vanish","state":"on","source":"character style:ReviewBase"}
    assert all(f.read_bytes()==data for f,data in before.items())


def test_ambiguous_selected_style_binding_not_arbitrarily_first(tmp_path):
    d=Document();p=d.add_paragraph("Here: ");r=p.add_run("−10 mV.")
    props=r._r.get_or_add_rPr();props.append(element("rStyle",val="DefaultParagraphFont"))
    props.append(element("rStyle",val="UnresolvedSecond"))
    assert hidden(observe(tmp_path,d,prefix="Here: "))["state"]=="unresolved"


def test_hidden_value_and_unrecognized_unit_keep_both_uncertainties(tmp_path):
    d=Document();p=d.add_paragraph("Here: ");p.add_run("−").font.hidden=True;p.add_run("10 madeup.")
    o=observe(tmp_path,d,prefix="Here: ")
    assert hidden(o)["property"]=="w:vanish" and o["saved_unit_status"]=="unsupported_unit"
