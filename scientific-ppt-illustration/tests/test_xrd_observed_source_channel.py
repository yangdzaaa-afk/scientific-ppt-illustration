# SPDX-License-Identifier: MIT
"""A calculated Rietveld trace is not experimental evidence simply because its unit is counts."""
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
from openpyxl import load_workbook
from pptx import Presentation
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import main, plan_request
from spectral_inputs import check_xrd_observation
from xrd_library import reference_peaks

Q = "从 XRD 数据自动寻峰，标注晶面，做成可编辑 PPT，候选物相为 Cu，使用 Cu Kα1。"
ORIGIN = "从 XRD 原始数据自动寻峰，按内置参考卡片标注候选晶面，候选物相为 Cu，使用 Cu Kα1，生成 Origin 工程"


@pytest.mark.parametrize("name",["Ycalc (counts)","I_cal [cps]","Yobs − Ycal (counts)","Yfit (counts)",
                                 "_pd_calc_intensity_total","Fitted diffraction profile (counts)","Intensity (calculated)",
                                 "Simulated relative intensity","Residual intensity (counts)","Difference curve (cps)",
                                 "Calculated (counts)","Cu 计算衍射强度","模拟图谱 (counts)","残差强度 (计数)"])
def test_known_nonobservational_channel(name):
    with pytest.raises(ValueError, match="model/fit/residual"):
        check_xrd_observation(name)


@pytest.mark.parametrize("name",["Counts","I","Yobs (counts)","I_meas (cps)","Observed intensity (counts)",
                                 "Background-subtracted intensity (a.u.)","Unfitted intensity",
                                 "Raw intensity, not a fitted profile","Reference specimen | measured counts",
                                 "Model A | Observed intensity","实测强度 (计数)"])
def test_measured_and_ordinary_headers_remain_available(name):
    check_xrd_observation(name, require_named=True)


def write(path,column):
    # Independent Bragg construction for five fcc reflections; not a library-generated reference.
    x=np.arange(30.,102.,.04);y=9+.025*x
    for h,amp in [(3,1000),(4,470),(8,320),(11,270),(12,110)]:
        center=2*np.degrees(np.arcsin(1.54056*np.sqrt(h)/(2*3.615)))
        y+=amp*np.exp(-.5*((x-center)/.085)**2)
    if column.startswith("Observed"):y+=np.random.default_rng(42).normal(0,.15,len(x))
    with path.open("w",newline="")as f:
        w=csv.writer(f);w.writerow(["2theta_deg",column]);w.writerows((round(xx,5),round(yy,7))for xx,yy in zip(x,y))
    return path


def test_model_only_input_cannot_publish_an_annotated_measured_deck(tmp_path,capsys):
    p=write(tmp_path/"run.csv","Ycalc (counts)");h=sha256(p.read_bytes()).hexdigest();out=tmp_path/"no"
    with pytest.raises(SystemExit) as error:
        main(["--request",Q,"--source",str(p),"--output",str(out),"--brief","--execute"])
    r=json.loads(capsys.readouterr().out)
    assert error.value.code==2 and r["status"]!="succeeded" and "Ycalc (counts)" in str(r["errors"])
    assert not out.exists() and sha256(p.read_bytes()).hexdigest()==h
    plan=plan_request(ORIGIN,sources=[p])["source_binding"]
    assert not plan.get("parameters",{}).get("candidate_only") and "allow_host" not in plan["missing_inputs"]
    assert "Ycalc" in str(plan["missing_inputs"])


def test_true_measurements_keep_the_graph_data_labels_and_independent_cards(tmp_path,capsys):
    p=write(tmp_path/"measured.csv","Observed intensity (counts)");h=sha256(p.read_bytes()).hexdigest();out=tmp_path/"deck"
    main(["--request",Q,"--source",str(p),"--output",str(out),"--execute","--brief"])
    assert json.loads(capsys.readouterr().out)["status"]=="succeeded"
    report=json.loads((out/"xrd-report.json").read_bytes())
    assert report["source_sha256"]==h and report["host_started"] is False and report["screening"]["assessment"]["confirmation"]=="none"
    assert report["screening"]["assessment"]["supported"] and len(report["labels"])==5
    chart=next(s.chart for s in Presentation(out/"figure.pptx").slides[0].shapes if s.has_chart)
    with p.open()as f:
        reader=csv.reader(f);next(reader);rows=[tuple(map(float,r))for r in reader]
    workbook=load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob),read_only=True,data_only=True)
    actual=list(workbook.active.values);workbook.close();assert actual[1:]==rows
    saved={int(node.xpath("./c:idx")[0].get("val")):"".join(t.text or ""for t in node.xpath(".//a:t"))
           for node in chart.series[0]._element.xpath("./c:dLbls/c:dLbl")}
    assert saved=={n["data_index"]:n["text"] for n in report["labels"]}
    assert all(rows[n["data_index"]]==(n["source_angle_deg"],n["source_intensity"])for n in report["labels"])
    with ZipFile(out/"figure.pptx")as z:assert h.encode() in z.read("ppt/slides/slide1.xml")
    b=plan_request(ORIGIN,sources=[p])["source_binding"];assert b["missing_inputs"]==["allow_host"]
    assert b["parameters"]["candidate_cards"] and b["source_sha256"]==h and sha256(p.read_bytes()).hexdigest()==h
    # A reference-generation workflow stays available as explicitly calculated library information.
    ref=reference_peaks({"phases":["Cu"],"range":[30,102],"radiation":"CuKa1"})
    assert len(ref["references"])>=5

def test_native_pipeline_and_explicit_identification_bind_the_selected_y_only(tmp_path):
    from origin_spectra import read_xy, identify_table
    from xrd_pipeline import _read_scan
    p=tmp_path/"refinement.csv"
    p.write_text("2theta_deg,Ycalc (counts),Observed intensity (counts)\n40,12,9\n41,20,23\n42,11,13\n43,7,8\n44,6,7\n")
    for load in (_read_scan,lambda s:read_xy(s,axis_kind="2theta"),identify_table):
        with pytest.raises(ValueError,match="Ycalc"):load(p)
    assert _read_scan(p,columns=(0,2))[1]==[9,23,13,8,7]
    assert read_xy(p,columns=(0,2),axis_kind="2theta")[1].tolist()==[9,23,13,8,7]
    # The general table reader stays neutral: computed curves may be read for other legitimate jobs.
    assert read_xy(p)[1].tolist()==[12,20,11,7,6]
    # Unlabelled numeric rows remain supported only where that was already the contract.
    unlabelled=tmp_path/"raw.csv";unlabelled.write_text("40,9\n41,23\n42,13\n")
    assert read_xy(unlabelled,axis_kind="2theta")[1].tolist()==[9,23,13]
