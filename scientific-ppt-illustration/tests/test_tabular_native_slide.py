# SPDX-License-Identifier: MIT
"""A table of observations or edges is not a source image; authoring needs explicit bindings."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import plan_request, run_request
from tabular_slide import APPROVE

Q = "Make an editable PowerPoint chart. Keep the nonuniform spacing quantitative and the quoted Results."
E = "For our methods, make an editable PowerPoint feedback diagram; Reference is the set point."
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def sources(folder):
    csv = folder / "table.csv"
    csv.write_bytes(b"Energy,Front,Rear\r\n9,11,31\r\n3,12,32\r\n3,13,33\r\n1.5,14,34\r\n")
    plan = folder / "author.json"
    spec = dict(source_sha256=hashlib.sha256(csv.read_bytes()).hexdigest(), x="Energy",
                series=["Front", "Rear"], axes=["Energy (eV)", "Signal (mV)"],
                title="Excitation response", text="Two observations at 3 eV.")
    plan.write_text(json.dumps({"native_xy_slide": spec}))
    return csv,plan,spec


@pytest.mark.parametrize("req,header,body,mode",[(Q,"t,A,B","0,1,2\n0.5,3,4","xy"),
    ("使用原始CSV数据生成一页原生可编辑的XY散点图","elapsed,A,B","0,1,3\n0.1,2,4","xy"),
    (E,"from,to,meaning","Reference,Mixer,set point\nMixer,Meter,output\nMeter,Mixer,feedback","edges")])
def test_freeform_reads_source_schema_not_an_image_bundle(tmp_path,req,header,body,mode):
    src=tmp_path/"raw.csv";src.write_text(header+"\n"+body+"\n")
    p=plan_request(req,sources=[src]);b=p["source_binding"]
    assert b["mode"]=="tabular_"+mode and b["state"]=="needs_input"
    assert b["parameters"]["headers"]==header.split(",") and b["parameters"]["rows"]==len(body.splitlines())
    assert ("Scene IR" if mode=="edges" else "native_xy_slide") in b["input_issue"]
    out=tmp_path/"out.pptx"
    assert run_request(req,sources=[src],destination=out)["status"]=="needs_input" and not out.exists()


def test_authorized_xy_uses_original_header_order_one_x_and_all_observations(tmp_path):
    csv,plan,_=sources(tmp_path);output=tmp_path/"figure.pptx"
    assert run_request(APPROVE,sources=[plan,csv],destination=output)["status"]=="succeeded"
    with ZipFile(output) as z:
        root=ET.fromstring(z.read("ppt/charts/chart1.xml"))
        series=root.findall(".//"+C+"scatterChart/"+C+"ser")
        assert len(series)==2 and len(root.findall(".//"+C+"valAx"))==2
        for i,s in enumerate(series):
            for part,col,expected in [("xVal","A",[9,3,3,1.5]),("yVal","BC"[i],[v+20*i for v in [11,12,13,14]])]:
                ref=s.find(C+part+"/"+C+"numRef")
                assert ref.findtext(C+"f")==f"Sheet1!${col}$2:${col}$5"
                assert [float(v.text) for v in ref.findall(".//"+C+"pt/"+C+"v")]==expected
    assert len(list(tmp_path.glob("*.pptx")))==1


@pytest.mark.parametrize("issue",["hash","order","duplicate-key","read-only","extra","duplicate-attachment","nonfinite","additional-ops","missing-csv","no-input","extra-csv"])
def test_no_delivery_for_unbound_or_extra_scope(tmp_path,issue):
    csv,plan,spec=sources(tmp_path);q=APPROVE;paths=[csv,plan];kw={}
    if issue=="hash":spec["source_sha256"]="0"*64
    if issue=="order":spec["series"].reverse()
    if issue in ("hash","order"):plan.write_text(json.dumps({"native_xy_slide":spec}))
    if issue=="duplicate-key":plan.write_text(plan.read_text().replace('"x":','"x":"Other","x":'))
    if issue=="extra":q+=" Also add a regression curve."
    if issue=="read-only":q="Do not create an editable PowerPoint XY scatter chart."
    if issue=="duplicate-attachment":paths+=[csv]
    if issue=="missing-csv":paths=[plan]
    if issue=="no-input":paths=[]
    if issue=="extra-csv":
        second=tmp_path/"another.csv";second.write_bytes(csv.read_bytes());paths+=[second]
    if issue=="nonfinite":csv.write_text("t,A,B\n0,1,2\n1,NaN,4\n")
    if issue=="additional-ops":kw["operations"]=[{"slide":1,"shape_id":1}]
    out=tmp_path/"no.pptx"
    assert run_request(q,sources=paths,destination=out,**kw)["status"]=="needs_input"
    assert not out.exists()


@pytest.mark.parametrize("statement",["We have no reference image.","No reference image was attached.","未提供参考图。",""])
def test_absence_statement_does_not_turn_directed_edges_into_a_redraw(tmp_path,statement):
    src=tmp_path/"relations.csv"; src.write_text("from,to,meaning\nSampling,Review,inspection\nReview,Archive,filing\n")
    q="Make an editable PowerPoint diagram. Use the directed relations in the CSV with their exact labels. "+statement
    p=plan_request(q,sources=[src]);b=p["source_binding"]
    assert b["mode"]=="tabular_edges" and b["parameters"]["rows"]==2 and "Scene IR" in b["input_issue"]
    out=tmp_path/"no.pptx"
    assert run_request(q,sources=[src],destination=out)["status"]=="needs_input" and not out.exists()


@pytest.mark.parametrize("raw",["set,A,B\n1,2,3\n4,5,6\n","lot,lab,score\nred,N,12\nblue,M,21\n"])
def test_chart_request_does_not_assign_axes_by_numeric_appearance(tmp_path,raw):
    src=tmp_path/"unknown.csv";src.write_text(raw)
    q="Make an editable PowerPoint chart from this table. Some labels were changed and units are unknown."
    p=plan_request(q,sources=[src]);b=p["source_binding"]
    assert b["mode"]=="tabular_chart" and b["executor"] is None and b["state"]=="needs_input"
    assert b["parameters"]["headers"]==raw.splitlines()[0].split(",") and b["parameters"]["rows"]==2
    assert all(x in b["input_issue"] for x in ["dimensionless","sample identifier","share an axis","comparison"])
    out=tmp_path/"no.pptx"
    assert run_request(q,sources=[src],destination=out)["status"]=="needs_input" and not out.exists()


def test_absence_cannot_erase_separate_real_visual_or_host_request(tmp_path):
    from tabular_slide import intent
    src=tmp_path/"edges.csv";src.write_text("from,to,meaning\nA,B,feeds\n")
    q="Use the directed edges for an editable PowerPoint diagram. We have no reference image. "
    for t in ["But reconstruct a reference figure.", "Redraw the screenshot.", "Do this in Origin."]:
        assert intent(q+t,[src]) is None
    assert intent(q,[src,tmp_path/"actual.png"]) is None
    for q in ["Only check this table; do not make an editable PowerPoint chart.",
              "只读检查这张表，不要生成一页可编辑 PPT 图表。"]:
        b=plan_request(q,sources=[src])["source_binding"]
        assert "no slide will be written" in b["input_issue"]
