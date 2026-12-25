# SPDX-License-Identifier: MIT
"""Flat reference figures retain finite raw data, native chart workbooks and edit scope."""
from pathlib import Path
import csv, hashlib, json, sys
from zipfile import ZipFile

import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.chart.data import XyChartData
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from reference_chart_figure import _read_table, verify_chart_tables
from reference_reconstruction import build, plan
from scientific_ppt import run_request
from edit_native import patch_pptx, read_inventory


def fixture(tmp_path):
    ref=tmp_path/"reference.png"
    im=Image.new("RGB",(600,330),"white");im.paste("#2A7095",(20,50,250,120));im.save(ref)
    panels=[]
    for idx,kind in enumerate(("line","column")):
        raw="Time,Blue,Amber\r\n0,0,1\r\n2,3,4\r\n1,4,3\r\n"
        panels.append({"id":f"p{idx}","mark":"ab"[idx],"kind":kind,
                       "box":[.01+.50*idx,.14,.48,.83],"axes":["Time (s)","Rate (µmol h⁻¹)"],
                       "colors":["#2A7095","#B36229"],"table":{"csv":raw,
                       "sha256":hashlib.sha256(raw.encode()).hexdigest(),"provenance":"synthetic"}})
    spec={"source":ref.name,"sha256":hashlib.sha256(ref.read_bytes()).hexdigest(),"delivery_mode":"Native",
          "visual_review":False,"chart_figure":{"panels":panels,"shared_legend":[.28,.01,.44,.1]}}
    config=tmp_path/"reviewed.json";config.write_text(json.dumps(spec))
    return ref,config,spec


def test_source_bound_multi_panel_chart_to_actual_workbook_edit(tmp_path):
    ref,cfg,spec=fixture(tmp_path);original=(ref.read_bytes(),cfg.read_bytes())
    out=tmp_path/"drawing";state=run_request("按参考图重建可编辑PPT",sources=[ref,cfg],destination=out)
    assert state["status"]=="succeeded"
    report=json.loads((out/"reconstruction.json").read_text())
    assert report["backend"]=="native_chart_figure" and not report["reference_image_used"]
    assert all(r["cache_and_workbook_rows_match"] for r in report["native_workbook_readback"].values())
    assert (ref.read_bytes(),cfg.read_bytes())==original
    deck=out/"figure.pptx"; prs=Presentation(deck)
    charts=[s for s in prs.slides[0].shapes if s.has_chart]
    assert len(prs.slides)==1 and len(charts)==2 and [s.name for s in charts]==["p0","p1"]
    with ZipFile(deck) as z:
        assert not [k for k in z.namelist() if k.startswith("ppt/media/")]
        assert len([k for k in z.namelist() if k.startswith("ppt/embeddings/")])==2
    entries=[(p,*_read_table(p["table"])) for p in spec["chart_figure"]["panels"]]
    rows=entries[0][2]; rows[1][1]=7.5
    ds=XyChartData()
    for i,name in enumerate(entries[0][1][1:],1):
        series=ds.add_series(name)
        for row in rows:series.add_data_point(row[0],row[i])
    charts[0].chart.replace_data(ds)
    edited=tmp_path/"after.pptx";prs.save(edited)
    verify_chart_tables(edited,entries)
    with ZipFile(deck) as a, ZipFile(edited) as b:
        changed=[k for k in a.namelist() if a.read(k)!=b.read(k)]
        assert set(changed)-{"docProps/core.xml"} == {"ppt/charts/chart1.xml","ppt/embeddings/Microsoft_Excel_Sheet1.xlsx"}
    moved=tmp_path/"moved.pptx"
    patch_pptx(deck,moved,[{"slide":1,"semantic_id":"p0","move_mm":[1.0,0]}])
    def pos(f):return next(s for s in read_inventory(f)["slides"][0]["shapes"] if s.get("semantic_id")=="p0")["bounds_emu"]
    assert pos(moved)[0]-pos(deck)[0]==36_000 and pos(moved)[1:]==pos(deck)[1:]


@pytest.mark.parametrize("defect",["image_only","hash","source","overlap","nonfinite","duplicate","ragged","mixed_legend","embed","bad_kind"])
def test_do_not_silently_flatten_or_guess_scientific_data(tmp_path,defect):
    ref,cfg,s=fixture(tmp_path);p=s["chart_figure"]["panels"][0]
    if defect=="image_only": del p["table"]["csv"]
    if defect=="hash":p["table"]["sha256"]="0"*64
    if defect=="source":s["sha256"]="0"*64
    if defect=="overlap":s["chart_figure"]["panels"][1]["box"]=p["box"]
    if defect=="nonfinite" or defect=="ragged":
        raw=p["table"]["csv"].replace("0,0,1","0,nan,1" if defect=="nonfinite" else "0,1")
        p["table"].update(csv=raw,sha256=hashlib.sha256(raw.encode()).hexdigest())
    if defect=="duplicate":s["chart_figure"]["panels"][1]["id"]=p["id"]
    if defect=="mixed_legend":p["colors"]=p["colors"][::-1]
    if defect=="embed":s["embed_reference"]=True
    if defect=="bad_kind":p["kind"]="estimated_from_pixels"
    cfg.write_text(json.dumps(s));target=tmp_path/"forbidden"
    with pytest.raises(ValueError):build(cfg,target)
    assert not target.exists()


@pytest.mark.parametrize("corrupt",["cache","workbook","series_header"])
def test_independent_reopen_detects_one_sided_edits(tmp_path,corrupt):
    from io import BytesIO
    from openpyxl import load_workbook
    from lxml import etree
    ref,cfg,s=fixture(tmp_path);out=tmp_path/"out"
    build(cfg,out);deck=out/"figure.pptx";tampered=tmp_path/"desynced.pptx"
    xlsx="ppt/embeddings/Microsoft_Excel_Sheet1.xlsx";chart="ppt/charts/chart1.xml"
    with ZipFile(deck) as a, ZipFile(tampered,"w") as b:
        for i in a.infolist():
            data=a.read(i.filename)
            if corrupt=="cache" and i.filename==chart:
                node=etree.fromstring(data)
                ns={"c":"http://schemas.openxmlformats.org/drawingml/2006/chart"}
                node.xpath(".//c:ser[1]/c:yVal//c:pt[@idx='1']/c:v",namespaces=ns)[0].text="99"
                data=etree.tostring(node)
            if corrupt!="cache" and i.filename==xlsx:
                book=load_workbook(BytesIO(data))
                if corrupt=="series_header":book.active["B1"]="Wrong series"
                else:book.active["B3"]=99
                buf=BytesIO();book.save(buf);data=buf.getvalue();book.close()
            b.writestr(i,data)
    entries=[(p,*_read_table(p["table"])) for p in s["chart_figure"]["panels"]]
    with pytest.raises(ValueError,match="workbook"):verify_chart_tables(tampered,entries)


def test_chart_plan_keeps_style_policy_explicit_and_does_not_ignore_enhancement(tmp_path):
    ref,cfg,s=fixture(tmp_path)
    s["style_policy"]={"mode":"preserve"}
    cfg.write_text(json.dumps(s))
    assert plan(cfg)["backend"]=="native_chart_figure"
    target=tmp_path/"plain"
    assert build(cfg,target)["backend"]=="native_chart_figure"
    s["style_policy"]={"mode":"enhance","requested_change":"添加逼真金属高光"}
    cfg.write_text(json.dumps(s))
    forbidden=tmp_path/"unbound-enhance"
    with pytest.raises(ValueError,match="not an unbound enhancement effect"):
        build(cfg,forbidden)
    assert not forbidden.exists()
