# SPDX-License-Identifier: MIT
"""Analytic controls independent of the COD pattern generator."""
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
from openpyxl import load_workbook
from pptx import Presentation
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_spectra import find_xrd_peaks
from route_support import _radiation_key
from scientific_ppt import run_request, plan_request, _brief_result
from xrd_library import reference_peaks, select

REQ = "从 XRD 数据自动寻峰，标注晶面，做成可编辑 PPT，候选物相为 Fe，使用 Cu Kα 双线。"


def trace(path, reverse=False, one=False, xname="2theta_deg", yname="Counts"):
    x = np.arange(39., 120., .035)
    y = 17 + .015*x + np.random.default_rng(7).normal(0,.15,len(x))
    angles = []
    for n,amp in [(2,100),(4,53),(6,74),(8,34),(10,28)][:1 if one else None]:
        for lam,ratio in [(1.5405,1.),(1.5443,.5)]:
            a=2*math.degrees(math.asin(lam*math.sqrt(n)/(2*2.8659)))
            y += amp*ratio*np.exp(-.5*((x-a)/.068)**2)
            if ratio==1: angles.append(a)
    data=np.column_stack([x,y])
    np.savetxt(path,data[::-1] if reverse else data,header=xname+","+yname,delimiter=",",comments="",fmt="%.10g")
    return np.loadtxt(path,delimiter=",",skiprows=1), angles


@pytest.mark.parametrize("reverse",[False,True])
def test_one_request_builds_identified_xy_with_labels_bound_to_measured_rows(tmp_path,reverse):
    source=tmp_path/"powder.csv"; rows,angles=trace(source,reverse=reverse)
    digest=hashlib.sha256(source.read_bytes()).hexdigest(); out=tmp_path/"delivery"
    result=run_request(REQ,sources=[source],destination=out)
    assert result["status"]=="succeeded" and result["metadata"]["route"]=="xrd_peak_figure"
    report=json.loads((out/"xrd-report.json").read_text())
    assert report["source_sha256"]==digest and report["origin_ole"] is False and report["host_started"] is False
    assert report["screening"]["assessment"]["confirmation"]=="none"
    assert report["radiation_components_angstrom"]==[[1.54056,1.],[1.54439,.5]]
    assert report["source_columns"]==["2theta_deg","Counts"]
    assert report["library_sources"][0]["id"]=="COD-9006588"
    labels=report["labels"]
    assert {p["hkl"] for p in labels}=={"(110)","(200)","(310)"}
    # The 211 doublet is deliberately partially resolved: source peak rows
    # and both candidate matches survive, but ambiguous peaks are not labelled.
    m211=[m for m in report["screening"]["candidates"][0]["matched"] if m["hkl"]=="(211)"]
    assert len(m211)==2 and all(m["observed_overlap"] for m in m211)
    deck=out/"figure.pptx"; chart=next(sh.chart for sh in Presentation(deck).slides[0].shapes if sh.has_chart)
    book=load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob),read_only=True,data_only=False)
    assert book.active["A1"].value == report["source_columns"][0]
    numbers=list(book.active.values)[1:];book.close()
    assert np.array_equal(numbers,rows)
    expected = {p["data_index"]:p["text"] for p in labels}
    saved = {int(e.xpath("./c:idx")[0].get("val")): "".join(v.text for v in e.xpath("./c:tx/c:rich//a:t"))
             for e in chart.series[0]._element.xpath("./c:dLbls/c:dLbl")}
    assert saved==expected
    for peak in report["screening"]["peaks"]+report["screening"]["shoulders"]:
        assert rows[peak["row"]-1,0]==peak["sample_angle"]
    for p in labels:
        assert np.array_equal(rows[p["data_index"]], [p["source_angle_deg"],p["source_intensity"]])
    with ZipFile(deck) as z:
        assert len([n for n in z.namelist() if n.startswith("ppt/embeddings/")])==1
        assert not [n for n in z.namelist() if n.startswith("ppt/media/")]
        assert digest.encode() in z.read("ppt/slides/slide1.xml")
    brief = _brief_result(result)["result"]["metadata"]["report"]
    assert brief["source_rows"] == brief["workbook_rows"] == len(numbers)
    assert brief["cache_and_workbook_rows_match"] and brief["source_order_preserved"]
    assert brief["native_labels_added"] == len(saved)
    assert brief["observed_peaks"] == len(report["screening"]["peaks"])
    assert brief["phase_confirmation"] == "none" and brief["visual_validation"] == "not_run"
    assert brief["source_sha256"] == digest and brief["report_file"] == "xrd-report.json"
    assert (deck.parent/brief["report_file"]).is_file()
    # The generic length gate must not delete evidence merely because an output path is long.
    from copy import deepcopy
    relocated = deepcopy(result)
    relocated["artifacts"]["result_1"]["path"] = str(out/("nested/"*220)/"figure.pptx")
    assert _brief_result(relocated)["result"]["metadata"]["report"] == brief
    assert "labels" not in brief and "screening" not in brief
    assert hashlib.sha256(source.read_bytes()).hexdigest()==digest


def test_one_peak_never_identifies_a_material(tmp_path):
    raw=tmp_path/"one.csv";trace(raw,one=True)
    out=tmp_path/"out"
    result = run_request(REQ,sources=[raw],destination=out)
    assert result["status"]=="succeeded"
    brief = _brief_result(result)["result"]["metadata"]["report"]
    assert brief["observed_peaks"] == 1 and brief["native_labels_added"] == 0
    assert brief["phase_confirmation"] == "none" and brief["review_required"]
    r=json.loads((out/"xrd-report.json").read_text())
    assert r["labels"]==[] and not r["screening"]["assessment"]["supported"] and r["source_rows"]>1000


@pytest.mark.parametrize("a,b",[("Q_nm^-1","Counts"),("2theta_rad","Counts"),("2theta_deg","Time_s")])
def test_refuse_unbound_units(tmp_path,a,b):
    raw=tmp_path/"raw.csv";trace(raw,xname=a,yname=b);out=tmp_path/"no"
    assert run_request(REQ,sources=[raw],destination=out)["status"]=="failed" and not out.exists()


def test_doublet_or_extra_work_never_silently_becomes_weighted_single():
    for text,r in [("Cu Kα 双线","CuKa-doublet"),("Co Kα1/Kα2","CoKa-doublet"),("Cu Kα1 和 Cu Kα2","CuKa-doublet"),
                   ("MoKa-doublet","MoKa-doublet"),("Cu Kα₁/α₂","CuKa-doublet"),
                   ("Cu Kα1","CuKa1"),("λ=0.178896 nm",1.78896)]:
        assert _radiation_key(text)==(pytest.approx(r) if isinstance(r,float) else r)
    for text in ["Cu Kα 双线，强度比为 3:1","Co Kα 双线 1:4","Cu Kα 双线，λ=1.2 Å","不使用 Cu Kα 双线","Cu Kα1 或 Kα2"]:
        with pytest.raises(ValueError):_radiation_key(text)
    assert plan_request(REQ.replace("可编辑 PPT","Origin 工程"))["route"]["route"]!="xrd_peak_figure"


@pytest.mark.parametrize("extra",["，并做Rietveld定量","，再拟合晶粒尺寸","，扣除背景后作图","，使用未知阈值"])
def test_extra_action_is_not_lost(tmp_path,extra):
    raw=tmp_path/"raw.csv";trace(raw);out=tmp_path/"none"
    result=run_request(REQ.rstrip("。")+extra,sources=[raw],destination=out)
    assert result["status"]!="succeeded" and not out.exists()


def test_lanthanum_hexaboride_identification_matches_cubic_bragg_law():
    rows,miss=select({"phases":["六硼化镧"]})
    assert not miss and [r["id"] for r in rows]==["COD-1000055"]
    r=rows[0];assert r["sha256"]=="1e0a78e655b34df5b635dc63b5141c2b3e5b496be1d98abe3407ee610ad2be11"
    assert r["kind"]=="simulation" and r["space_group"]==221
    refs=reference_peaks({"phases":["LaB6"],"radiation":"CuKa1","range":[19,45],"max_peaks":8})["references"]
    for hkl,n in [("(100)",1),("(110)",2),("(111)",3),("(200)",4)]:
        actual=next(z["angle"] for z in refs if z["hkl"]==hkl)
        assert actual==pytest.approx(2*math.degrees(math.asin(1.54056*math.sqrt(n)/(2*4.157597))),abs=0.001)


def test_automatic_origin_pipeline_refuses_unsupported_hkl_before_host(tmp_path):
    from xrd_pipeline import run, _read_scan
    f=tmp_path/"weak.csv"; trace(f,one=True)
    _, _, headers = _read_scan(f, with_header=True)
    assert headers == ["2theta_deg","Counts"]
    out=tmp_path/"weak.opju"
    with pytest.raises(ValueError,match="No supported phase"):
        run(f,out,composition="Fe",radiation="CuKa-doublet",annotate=True)
    assert not out.exists()
