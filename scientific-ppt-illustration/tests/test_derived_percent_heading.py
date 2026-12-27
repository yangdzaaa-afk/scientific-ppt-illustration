# SPDX-License-Identifier: MIT
"""A shared numerical percent does not make FE, yield, selectivity and conversion interchangeable."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys
from docx import Document
from openpyxl import Workbook
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import main
from manuscript_review import evaluate
from derived_percent_heading import family

Q = "把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值，不修改原件。"
HEAD = ["Faradaic efficiency", "Molar yield", "Product selectivity", "Feed conversion"]
KINDS = ["FE", "yield", "selectivity", "conversion"]


def put_doc(root, name, titles, values=(40,40,50,65)):
    doc=Document()
    tab=doc.add_table(rows=2,cols=5)
    for row, items in zip(tab.rows, [["Product",*[h+" (%)" for h in titles]], ["CO",*map(str,values)]]):
        for c,v in zip(row.cells,items):c.text=v
    doc.add_paragraph("CO FE was 40 %.")
    doc.save(root/(name+".docx"))


@pytest.fixture
def setup(tmp_path):
    w=Workbook();s=w.active;s.title="Run"
    s.append(["Product","Amount (mmol)","Charge (C)","Theory (mmol)","Total products (mmol)"])
    s.append(["CO",.2,96.485,.5,.4]);w.save(tmp_path/"balances.xlsx")
    put_doc(tmp_path,"main",HEAD)
    put_doc(tmp_path,"SI",[HEAD[3],*HEAD[:3]],(40,40,50,50))
    def cell(c):return dict(source="data",sheet="Run",cell=c+"2",unit_cell=c+"1")
    cfg=dict(sources={"data":"balances.xlsx"},documents={n:{"source":n+".docx"} for n in ["main","SI"]},objects={"test":{"inputs":["data"]}})
    cfg["quantities"]=[]
    for n,(kind,extra) in enumerate([("FE",dict(electrons=2,faraday_C_per_mol=96485,charge=cell("C"))),
                                    ("yield",dict(theoretical=cell("D"))),("selectivity",dict(total=cell("E")))],2):
        cfg["quantities"].append(dict(id=kind,reference=dict(formula=kind,product=cell("B"),**extra),
                                     observations=[dict(document=k,table=1,unit_row=1,row=2,column=n)for k in ["main","SI"]]))
    return cfg


def run(tmp,cfg,capsys):
    manifest=tmp/"manifest.json";manifest.write_text(json.dumps(cfg));out=tmp/"audit.json"
    before={p:sha256(p.read_bytes()).digest()for p in tmp.iterdir()}
    main(["--brief","--execute","--request",Q,"--source",str(manifest),"--audit-json",str(out)])
    state=json.loads(capsys.readouterr().out);r=json.loads(out.read_bytes())
    assert state["status"]=="succeeded" and state["result"]["metadata"]["report"]==r
    assert all(sha256(p.read_bytes()).digest()==v for p,v in before.items()) and set(tmp.iterdir())==set(before)|{out}
    return r["checks"]["quantities"]


def test_real_formula_denominators_not_interchanged(tmp_path,setup,capsys):
    results=run(tmp_path,setup,capsys)
    for n,(q,den,value,si_family) in enumerate(zip(results,["charge","theoretical","total"],[40,40,50],["conversion","FE","yield"]),2):
        ref=q["reference"];a,b=q["observations"]
        assert Decimal(ref["value"])==value and ref["product"]["cell"]=="B2" and ref[den]["cell"]=="CDE"[n-2]+"2"
        assert a["status"]=="found" and a["formula_heading"]["observed"]==q["id"]
        assert (q["status"],b["status"],b["column"],b["coordinate_comparison"])==("review","unverified_derived_metric_heading",n,"found")
        assert b["formula_heading"]["expected"]==q["id"] and b["formula_heading"]["observed"]==si_family
        assert Decimal(b["difference"])==0 and b["table_header"]==[HEAD[3],*HEAD[:3]][n-2]+" (%)"


@pytest.mark.parametrize("kind,title",[
    ("FE","FE"),("FE","Faradaic efficiency (FE)"),("FE","Faradic efficiency"),("FE","法拉第效率（FE）"),
    ("yield","产物收率"),("yield","摩尔产率"),("selectivity","Product selectivity"),("selectivity","摩尔选择性"),
    ("conversion","Feed conversion"),("conversion","反应物转化率")])
def test_closed_positive_formula_families(kind,title):
    assert family(title)==kind


@pytest.mark.parametrize("label",["Fe","F.E.","FE/yield","FE uncertainty","1 − FE","Energy efficiency",
                                  "CO FE","Value","Cathodic FE change","yield of H₂", "ℱℰ"])
def test_ambiguous_or_qualified_heading_is_not_a_positive_identification(tmp_path,setup,label):
    put_doc(tmp_path,"SI",[label,*HEAD[1:]])
    r=evaluate(setup,root=tmp_path)["checks"]["quantities"][0]["observations"][1]
    assert (r["status"],r["coordinate_comparison"],r["formula_heading"]["status"])==(
        "unverified_derived_metric_heading","found","unidentified_or_qualified_heading")


@pytest.mark.parametrize("wrong_value,header,outer,numeric",[
    (38,"法拉第效率","different",None),(40,"法拉第效率","found",None),
    (38,"转化率","unverified_derived_metric_heading","different")])
def test_numeric_disagreement_remains_visible(tmp_path,setup,wrong_value,header,outer,numeric):
    put_doc(tmp_path,"SI",[header,*HEAD[1:]],(wrong_value,40,50,65))
    r=evaluate(setup,root=tmp_path)["checks"]["quantities"][0]["observations"][1]
    assert r["status"]==outer and r.get("coordinate_comparison")==numeric and Decimal(r["difference"])==wrong_value-40


@pytest.mark.parametrize("mode",["hidden","superscript","merged","bare_unit"])
def test_never_claim_saved_metric_for_view_dependent_or_indeterminate_title(tmp_path,setup,mode):
    p=tmp_path/"SI.docx";d=Document(p);t=d.tables[0];c=t.cell(0,1)
    c.text="";z=c.paragraphs[0]
    if mode!="bare_unit":
        name=z.add_run("FE")
        if mode=="hidden":name.font.hidden=True
        if mode=="superscript":name.font.superscript=True
        z.add_run(" (%)")
    else:z.add_run("%")
    if mode=="merged":t.cell(0,3).merge(t.cell(0,4))  # same declared column, unverified grid
    d.save(p);o=evaluate(setup,root=tmp_path)["checks"]["quantities"][0]["observations"][1]
    if mode=="merged":
        assert o["status"]=="merged_or_offset_row" and "formula_heading" not in o
        return
    assert o["status"]=="unverified_derived_metric_heading" and o["coordinate_comparison"]=="found"
    assert o["formula_heading"]["status"]==("unidentified_or_qualified_heading" if mode=="bare_unit" else "unproved_header_cell")


def test_direct_quantity_or_declared_prose_anchor_unchanged(tmp_path,setup):
    q=setup["quantities"][0]
    q["observations"].append(dict(document="main",prefix="CO FE was "))
    other=dict(id="raw",reference={"source":"data","sheet":"Run","cell":"B2","unit":"mmol"},
               observations=[{"document":"main","table":1,"row":2,"column":2,"unit_row":1}])
    setup["quantities"].append(other)
    qs=evaluate(setup,root=tmp_path)["checks"]["quantities"]
    assert qs[0]["observations"][-1]["status"]=="found" and "formula_heading" not in qs[0]["observations"][-1]
    assert qs[-1]["observations"][0]["status"]=="unit_mismatch" and "formula_heading" not in qs[-1]["observations"][0]


def test_invalid_charge_is_not_rescued_by_a_matching_heading(tmp_path,setup):
    setup["quantities"][0]["reference"]["charge"]={"source":"data","sheet":"Run","cell":"C2","unit":"V"}
    r=evaluate(setup,root=tmp_path)["checks"]["quantities"][0]
    assert r["reference"]["status"]=="input_unit_mismatch"
    assert all(s["status"]=="reference_unavailable" and "formula_heading" not in s for s in r["observations"])
