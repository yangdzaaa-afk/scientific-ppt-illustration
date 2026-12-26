# SPDX-License-Identifier: MIT
"""A stored OMML operand is not necessarily a displayed operand."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

from docx import Document
from docx.oxml import OxmlElement
from lxml import etree as E
from openpyxl import Workbook
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_scripts import M, W
from scientific_ppt import run_request
from scientific_review import check_equation
from word_math import equation

RAD = {"root": ["3", {"frac": ["1", "64"]}]}
SUM = {"nary": ["∑", "j=1", "4", {"frac": ["1", "16"]}]}
Q = "把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值"


def main_doc(path, expr, mutate):
    d = Document()
    d.add_paragraph("Linear retention was 0.25 fraction.")
    p = d.add_paragraph()._p
    start = OxmlElement("w:bookmarkStart"); start.set(W+"id", "12"); start.set(W+"name", "author_model"); p.append(start)
    o = equation(expr); mutate(o); p.append(o)
    end = OxmlElement("w:bookmarkEnd"); end.set(W+"id", "12"); p.append(end)
    p = d.add_paragraph()._p
    ins = OxmlElement("w:ins"); ins.set(W+"id", "25"); ins.set(W+"author", "Reviewer")
    r = E.SubElement(ins, W+"r"); E.SubElement(r,W+"t").text = "Keep me."; p.append(ins)
    d.save(path)


def flag(o, op, switch, value, idx=0):
    obj = list(o.iter(M+op))[idx]
    prop = obj.find(M + op + "Pr")
    if prop is None:
        prop = E.Element(M + op + "Pr"); obj.insert(0, prop)
    el = E.SubElement(prop, M+switch)
    if value is not None: el.set(M+"val", value)
    return el


def outcome(tmp, expr, mutate):
    dst = tmp / "main.docx"; main_doc(dst, expr, mutate)
    return check_equation({"document":"main", "bookmark":"author_model", "expression":expr},
                          tmp, {"main":{"source":"main.docx"}}, {})


@pytest.mark.parametrize("expr,op,name,slot", [(RAD,"rad","degHide","deg"), (SUM,"nary","subHide","sub"), (SUM,"nary","supHide","sup")])
@pytest.mark.parametrize("value,expected", [
    (None,"different_equation"),("1","different_equation"),("on","different_equation"),("true","different_equation"),
    ("0","found"),("off","found"),("false","found"),("unknown","unverified_equation_visibility"),
])
def test_actual_math_switches_preserve_argument_evidence(tmp_path, expr, op, name, slot, value, expected):
    row = outcome(tmp_path, expr, lambda o:flag(o,op,name,value))
    assert row["status"] == expected
    if expected == "found": assert "argument_visibility" not in row
    else:
        assert row["argument_visibility"] == [{"operator":op, "operator_index":1, "argument":slot,
                    "property":name, "state":"unverified_setting" if value=="unknown" else "hidden_nonempty_argument"}]


@pytest.mark.parametrize("kind", ["duplicate", "extra-property-list", "foreign-attribute", "wrapped-switch", "missing-operand"])
def test_ambiguous_visibility_is_never_a_positive(tmp_path, kind):
    def mutate(o):
        n = flag(o, "rad", "degHide", "false"); p = n.getparent(); op = p.getparent()
        if kind == "duplicate": p.append(deepcopy(n))
        elif kind == "extra-property-list": op.insert(0, deepcopy(p))
        elif kind == "foreign-attribute": n.set("val","false")
        elif kind == "wrapped-switch": E.SubElement(p, "{urn:synthetic}alternate").append(n)
        else: op.remove(op.find(M+"deg"))
    assert outcome(tmp_path, RAD, mutate)["status"] == "unverified_equation_visibility"


def test_nested_degree_identified_without_hiding_the_outer_operand(tmp_path):
    expr={"nary":["∑","1","5",RAD]}
    r=outcome(tmp_path,expr,lambda o:flag(o,"rad","degHide","1"))
    assert r["status"]=="different_equation"
    assert r["argument_visibility"][0]["operator_index"]==2 and len(r["argument_visibility"])==1


def test_empty_omitted_limits_location_and_run_appearance_are_not_changed_values(tmp_path):
    expr={"nary":["∫",None,None,"f(x) dx"]}
    def layout(o):
        o.find(".//"+M+"limLoc").set(M+"val","undOvr")
        p=o.find(".//"+M+"e/"+M+"r")
        p.insert(0,E.Element(W+"rPr")); E.SubElement(p[0],W+"color").set(W+"val","134579")
    assert outcome(tmp_path,expr,layout)["status"]=="found"


@pytest.mark.parametrize("hide,expected", [(True,"review"),(False,"found")])
def test_read_only_cli_value_and_equation_verdicts_are_independent(tmp_path, hide, expected):
    doc,si,workbook,cfg=[tmp_path/name for name in ("main.docx","si.docx","run.xlsx","audit.json")]
    main_doc(doc,RAD,lambda o:flag(o,"rad","degHide","true" if hide else "false"))
    d=Document(); tab=d.add_table(rows=2,cols=1);tab.cell(0,0).text="Retention (fraction)";tab.cell(1,0).text="0.25";d.save(si)
    b=Workbook();b.active.append(["retention",0.25]);b.save(workbook)
    manifest={"sources":{"run":workbook.name},"objects":{"solid":{"inputs":["run"]}},
              "documents":{"main":{"source":doc.name},"SI":{"source":si.name}},
              "quantities":[{"id":"linear","reference":{"source":"run","sheet":"Sheet","cell":"B1","unit":"fraction"},
                "observations":[{"document":"main","prefix":"Linear retention was "},{"document":"SI","table":1,"row":2,"column":1,"unit_row":1}],
                "equation":{"document":"main","bookmark":"author_model","expression":RAD}}]}
    cfg.write_text(json.dumps(manifest),encoding="utf8")
    def hashes(): return {p.name:sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    original=hashes();state=run_request(Q,sources=[cfg])
    assert state["status"]=="succeeded" and hashes()==original
    rep=state["artifacts"]["result_1"]["metadata"]["report"];q=rep["checks"]["quantities"][0]
    assert q["status"]==expected and all(i["status"]=="found" for i in q["observations"])
    assert q["equation"]["status"]==("different_equation" if hide else "found")
