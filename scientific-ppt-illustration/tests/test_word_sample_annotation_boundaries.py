# SPDX-License-Identifier: MIT
"""An annotation boundary is not a second material or a change in isotope."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from docx import Document
from lxml import etree as ET
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_scripts import W
from scientific_ppt import main
from scientific_review import check_documents


def mark(par, tag, **attributes):
    return ET.SubElement(par, W+tag, {W+k: v for k,v in attributes.items()})


def observations(path, rules):
    cfg = {"samples": [{"canonical": rule} for rule in rules]}
    return check_documents(cfg, path.parent, {"d": {"source": path.name}}, None)["samples"]


def test_unified_joint_review_annotated_names(tmp_path, capsys):
    d = Document()
    p = d.add_paragraph("Working solid: MnO")
    p.add_run("2").font.subscript = True
    mark(p._p, "bookmarkStart", name="Support", id="23")
    p.add_run("/C"); mark(p._p, "bookmarkEnd", id="23")
    p.add_run(" at 0.650 V.")
    a = tmp_path / "main.docx"; d.save(a)
    d = Document()
    p = d.add_paragraph("Tracer: ")
    p.add_run("13").font.superscript = True
    mark(p._p,"proofErr",type="spellStart")
    p.add_run("CO"); mark(p._p,"proofErr",type="spellEnd")
    p.add_run("2").font.subscript = True
    b = tmp_path / "SI.docx"; d.save(b)
    docs = {p.stem: p.name for p in (a,b)}
    rules = {"main": ["MnO_{2}/C", "MnO_{2}"], "SI": ["^{13}CO_{2}", "CO_{2}"]}
    manifest = {"sources":docs, "objects":{"study":{"inputs":list(docs)}},
                "documents":{k:{"source":v} for k,v in docs.items()},
                "samples":[{"canonical":r, "documents":[k]} for k,rs in rules.items() for r in rs]}
    source = tmp_path / "review.json"; source.write_text(json.dumps(manifest))
    before = {p:sha256(p.read_bytes()).hexdigest() for p in (a,b,source)}
    report = tmp_path / "report.json"
    main(["--request","按稿件清单联合审查正文和 SI 的样品名及化学式上下标，保留原文件。",
          "--source",str(source),"--brief","--execute","--audit-json",str(report)])
    result = json.loads(capsys.readouterr().out)
    assert (result["route"], result["status"]) == ("manuscript_review","succeeded")
    rows = json.loads(report.read_text())["checks"]["samples"]
    assert [(r["canonical"], r["status"]) for r in rows] == [
        ("MnO_{2}/C","found"), ("MnO_{2}","missing_sample"), ("^{13}CO_{2}","found"), ("CO_{2}","missing_sample")]
    for r in (rows[0],rows[2]):
        assert r["locations"] == [{"paragraph":1,"spelling":r["canonical"],"status":"found"}]
    assert all(sha256(p.read_bytes()).hexdigest()==pin for p,pin in before.items())


@pytest.mark.parametrize("boundary", ["tab","br","field","hyperlink","insertion","paragraph","ordinary_space"])
def test_substantive_boundary_does_not_join_scientific_runs(tmp_path,boundary):
    d = Document(); p = d.add_paragraph("MnO"); p.add_run("2").font.subscript = True
    if boundary in ("tab","br"):
        mark(p.add_run()._r,boundary)
    elif boundary == "paragraph":
        p = d.add_paragraph()
    elif boundary == "ordinary_space":
        p.add_run(" ")
    else:
        node = {"field": ("fldSimple",{"instr":"CITATION Synthetic"}),
                "hyperlink": ("hyperlink",{"anchor":"Location"}),
                "insertion": ("ins",{"id":"4","author":"Editor"})}[boundary]
        owner = mark(p._p,node[0],**node[1]); mark(mark(owner,"r"),"t").text = " "
    p.add_run("/C")
    path = tmp_path / "control.docx"; d.save(path)
    full, bare = observations(path, ["MnO_{2}/C","MnO_{2}"])
    assert (full["status"],bare["status"]) == ("missing_sample","found")


@pytest.mark.parametrize("script,expected", [(None,"script_mismatch"),("super","script_mismatch"),("sub","found")])
def test_annotations_do_not_relax_actual_script(tmp_path,script,expected):
    d = Document(); p = d.add_paragraph("TiO"); mark(p._p,"bookmarkStart",name="Count",id="3")
    r = p.add_run("2")
    if script=="sub":r.font.subscript=True
    if script=="super":r.font.superscript=True
    mark(p._p,"bookmarkEnd",id="3"); p.add_run(".")
    path=tmp_path/"article.docx";d.save(path)
    hit, = observations(path,["TiO_{2}"])
    assert hit["locations"][0]["status"]==expected


def test_alias_is_counted_across_proofing_marker_in_table(tmp_path):
    d=Document();p=d.add_table(1,1).cell(0,0).paragraphs[0]
    p.add_run("Ni-");mark(p._p,"proofErr",type="spellStart");p.add_run("old");mark(p._p,"proofErr",type="spellEnd")
    path=tmp_path/"article.docx";d.save(path)
    cfg={"samples":[{"canonical":"Ni-A","aliases":["Ni-old"]}]}
    row, = check_documents(cfg,tmp_path,{"d":{"source":path.name}},None)["samples"]
    assert row["status"]=="review" and row["locations"]==[{"paragraph":1,"spelling":"Ni-old","status":"alias"}]
