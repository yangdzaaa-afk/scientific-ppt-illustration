# SPDX-License-Identifier: MIT
"""A percent at the same grid coordinate is not proof of the same sample/metric."""
import json,sys
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED
from docx import Document
from openpyxl import Workbook
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_review import evaluate
from scientific_ppt import main
from native_scripts import W
from quantity_table_identity import S

Q="根据稿件清单跨文件核查正文、图注和表格的百分比归属，核对样品 Cat-A 的产率和 FE，不修改稿件。"


def write_case(p,mode="normal"):
    d=Document();d.add_paragraph("Cat-A yield: 82%.")
    c=d.add_paragraph("Figure ",style="Caption")
    f=E.SubElement(c._p,W+"fldSimple",{W+"instr":"SEQ Figure"})
    E.SubElement(E.SubElement(f,W+"r"),W+"t").text="1"
    c.add_run(". Cat-A FE: 46%.")
    tb=d.add_table(rows=0,cols=3)
    h=["Sample","Yield (%)","FE (%)"]; vs=[["Cat-A","82","46"],["Cat-B","61","35"]]
    if mode in {"headings","col_permutation"}:h[1:]=h[1:][::-1]
    if mode in {"numbers","col_permutation"}:
        for v in vs:v[1:]=v[1:][::-1]
    if mode=="objects":vs[0][0],vs[1][0]=vs[1][0],vs[0][0]
    if mode=="row_permutation":vs.reverse()
    if mode=="duplicate":vs[1][0]="Cat-A"
    if mode=="near_duplicate":vs[1][0]="Cat-A "
    if mode=="two_metrics":h[1]=h[2]
    if mode=="alias":h[2]="Faradaic efficiency (%)"
    for row in [h,*vs]:
        cells=tb.add_row().cells
        for cell,text in zip(cells,row):cell.text=text
    if mode=="hidden":tb.cell(1,0).paragraphs[0].runs[0].font.hidden=True
    if mode=="superscript":tb.cell(0,1).paragraphs[0].runs[0].font.superscript=True
    if mode=="merged":tb.cell(1,0).merge(tb.cell(2,0))
    if mode=="managed":
        p_=tb.cell(1,0).paragraphs[0]._p;r=p_.find(W+"r");p_.remove(r)
        E.SubElement(p_,W+"fldSimple",{W+"instr":"REF Sample"}).append(r)
    if mode=="revision":E.SubElement(tb.rows[1]._tr.get_or_add_trPr(),W+"ins",{W+"id":"7",W+"author":"Tester"})
    if mode=="bad_value":tb.cell(1,1).paragraphs[0].runs[0].font.hidden=True
    doc=p/"manuscript.docx";d.save(doc)
    book=Workbook();sh=book.active;sh.title="Data";sh.append(["Sample","Yield (%)","FE (%)"])
    sh.append(["Cat-A",.82,.46]);sh.append(["Cat-B",.61,.35])
    for row in (2,3):
        for col in (2,3):sh.cell(row,col).number_format="0%"
    if mode=="xls_object":sh["A2"]="Cat-B"
    if mode=="xls_header":sh["B1"]="FE (%)"
    if mode=="xls_merged":sh.merge_cells("A2:A3")
    if mode=="xls_font":
        from openpyxl.styles import Font
        sh["A2"].font=Font(vertAlign="superscript")
    xls=p/"observations.xlsx";book.save(xls)
    if mode in {"xls_formula","xls_rich"}:
        with ZipFile(xls) as z:members={n:z.read(n) for n in z.namelist()}
        rt=E.fromstring(members["xl/worksheets/sheet1.xml"]);item=rt.find(".//"+S+"c[@r='A2']")
        if mode=="xls_formula":
            item.remove(item[0]);item.set("t","str")
            E.SubElement(item,S+"f").text='"Cat-A"';E.SubElement(item,S+"v").text="Cat-A"
        else:
            inline=item.find(S+"is");inline.remove(inline[0]);r=E.SubElement(inline,S+"r")
            E.SubElement(E.SubElement(r,S+"rPr"),S+"vertAlign",val="subscript");E.SubElement(r,S+"t").text="Cat-A"
        members["xl/worksheets/sheet1.xml"]=E.tostring(rt)
        with ZipFile(xls,"w",ZIP_DEFLATED) as z:
            for n,v in members.items():z.writestr(n,v)
    rows=[]
    for key,col in [("Yield","B"),("FE","C")]:
        label=key if key=="FE" else "yield"
        rows.append({"id":"Cat-A "+label,"reference":{"source":"data","sheet":"Data","cell":col+"2","unit_cell":col+"1",
            "identity":{"object":"Cat-A","object_cell":"A2","object_header":"Sample","metric_header":key+" (%)"}},
            "observations":[{"document":"main","prefix":"Cat-A "+label+": "},{"document":"main","table":1,"unit_row":1,"match":"source_labels"}]})
    return {"sources":{"data":xls.name},"objects":{"run":{"inputs":["data"]}},"documents":{"main":{"source":doc.name}},"quantities":rows}


@pytest.mark.parametrize("mode,expected,where",[("normal","found",(2,2)),("headings","different",(2,3)),
    ("numbers","different",(2,2)),("objects","different",(3,2)),
    ("col_permutation","found",(2,3)),("row_permutation","found",(3,2))])
def test_actual_cli_resolves_labels_instead_of_following_numbers(tmp_path,capsys,mode,expected,where):
    cfg=write_case(tmp_path,mode);m=tmp_path/"manifest.json";m.write_text(json.dumps(cfg))
    def pins():return {p.name:sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    before=pins()
    main(["--request",Q,"--source",str(m),"--brief","--execute"])
    v=json.loads(capsys.readouterr().out);meta=v["result"]["metadata"]
    assert v["route"]=="manuscript_review" and not meta["host_started"] and pins()==before
    rows=meta["report"]["checks"]["quantities"];t=rows[0]["observations"][1]
    assert all(q["observations"][1]["status"]==expected for q in rows) and (t["row"],t["column"])==where
    assert all(q["observations"][0]["status"]=="found" for q in rows)
    assert rows[0]["reference"]["source_identity"]["cells"]=={"value":"B2","metric_header":"B1","object_header":"A1","object":"A2"}
    assert t["identity"]["metric_header"]=="Yield (%)" and t["identity"]["object"]=="Cat-A" and t["object_column"]==1


@pytest.mark.parametrize("mode",["duplicate","near_duplicate","two_metrics","alias","hidden","superscript","merged","managed","revision","xls_object","xls_header","xls_merged","xls_formula","xls_font","xls_rich","bad_value"])
def test_ambiguous_or_managed_labels_and_non_plain_values_are_not_verified(tmp_path,mode):
    cfg=write_case(tmp_path,mode);qs=evaluate(cfg,root=tmp_path)["checks"]["quantities"]
    if mode.startswith("xls"):
        q=qs[0]
        assert q["reference"]["status"]=="unverified_source_identity" and q["observations"][1]["status"]=="unverified_source_identity"
    elif mode=="bad_value":
        assert qs[0]["observations"][1]["status"]=="unverified_word_quantity_visibility"
    else:
        affected=qs[1] if mode=="alias" else qs[0]
        assert affected["observations"][1]["status"]=="unverified_word_table_identity"
    assert any(q["status"]=="review" for q in qs)


def test_old_coordinates_report_which_evidence_they_can_and_cannot_prove(tmp_path):
    cfg=write_case(tmp_path,"headings")
    for n,q in enumerate(cfg["quantities"],2):
        del q["reference"]["identity"];q["observations"]=[{"document":"main","table":1,"unit_row":1,"row":2,"column":n}]
    qs=evaluate(cfg,root=tmp_path)["checks"]["quantities"]
    assert all(q["observations"][0]["status"]=="unverified_table_metric_heading" and
               q["observations"][0]["coordinate_comparison"]=="found" for q in qs)
    for q in cfg["quantities"]:del q["reference"]["unit_cell"];q["reference"]["unit"]="%"
    qs=evaluate(cfg,root=tmp_path)["checks"]["quantities"]
    assert all(q["observations"][0]["status"]=="found" and
               q["observations"][0]["evidence_scope"]=="declared_coordinates_only" for q in qs)


def test_contradictory_sources_or_point_and_named_selectors_do_not_run(tmp_path):
    cfg=write_case(tmp_path);ref=cfg["quantities"][0]["reference"];ref["identity"]["object_cell"]="A3"
    with pytest.raises(ValueError,match="value row"):evaluate(cfg,root=tmp_path)
    ref["identity"]["object_cell"]="A2";cfg["quantities"][0]["observations"][1]["column"]=2
    with pytest.raises(ValueError,match="Select a document"):evaluate(cfg,root=tmp_path)


def test_multiple_metrics_reuse_one_saved_table_and_sheet_snapshot(tmp_path,monkeypatch):
    import manuscript_quantities as mq
    import quantity_table_identity as qi
    from collections import Counter
    seen=Counter()
    def watch(mod,name):
        orig=getattr(mod,name)
        def traced(*a,**kw):seen[name]+=1;return orig(*a,**kw)
        monkeypatch.setattr(mod,name,traced)
    for mod,k in [(mq,"_word"),(qi,"_sheet_index"),(qi,"_grid")]:watch(mod,k)
    result=evaluate(write_case(tmp_path),root=tmp_path)
    assert all(r["status"]=="found" for r in result["checks"]["quantities"])
    assert seen=={"_word":1,"_sheet_index":1,"_grid":1}


@pytest.mark.parametrize("only_unit",["%","(%)","82 (%)","mV (%)"])
def test_a_unit_or_number_does_not_name_a_metric(tmp_path,only_unit):
    from openpyxl import load_workbook
    cfg=write_case(tmp_path);cfg["quantities"]=cfg["quantities"][:1]
    cfg["quantities"][0]["reference"]["identity"]["metric_header"]=only_unit
    p=tmp_path/"observations.xlsx";book=load_workbook(p);book.active["B1"]=only_unit;book.save(p)
    p=tmp_path/"manuscript.docx";d=Document(p);d.tables[0].cell(0,1).text=only_unit;d.save(p)
    q,=evaluate(cfg,root=tmp_path)["checks"]["quantities"]
    assert q["reference"]["source_identity"]["reason"]=="a_unit_alone_does_not_name_a_metric"
    assert q["observations"][-1]["status"]=="unverified_source_identity" and q["status"]=="review"


def test_duplicate_native_package_parts_never_prove_bound_labels(tmp_path):
    import warnings
    cfg=write_case(tmp_path)
    for path,name in [(tmp_path/"observations.xlsx","xl/worksheets/sheet1.xml"),(tmp_path/"manuscript.docx","word/document.xml")]:
        with warnings.catch_warnings(),ZipFile(path,"a") as z:
            warnings.simplefilter("ignore",UserWarning);z.writestr(name,z.read(name))
        if path.suffix==".xlsx":
            qs=evaluate(cfg,root=tmp_path)["checks"]["quantities"]
            assert all(q["reference"]["source_identity"]["reason"]=="ambiguous_source_workbook_or_sheet" for q in qs)
        else:
            with pytest.raises(ValueError,match="Duplicate Word package"):evaluate(cfg,root=tmp_path)
