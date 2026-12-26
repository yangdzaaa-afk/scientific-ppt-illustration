# SPDX-License-Identifier: MIT
"""The fitted equation alone cannot establish monolayer coverage on the source isotherm."""
import csv
import hashlib
import json
from fractions import Fraction as F
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

SCRIPTS=Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from bet_monolayer import conditions, observed_monolayer
from origin_analysis import derive
from origin_native import table


def job(**changes):
    return {"mode":"bet","relative_pressure":"p","uptake_mmol_g":"n","range":[.05,.25],"cross_section_nm2":.162,**changes}


def fit(p,n,**changes):
    return derive(job(**changes),["p","n"],np.column_stack((p,n)))


@pytest.mark.parametrize("pressure,amount,window,status,expected",[
    ([.02,.05,.10,.15,.20,.25,.36],[.4,.54,.93,1.23,1.49,1.61,1.95],[.05,.25],"above_measured_uptake",1.66188691905563),
    ([.02,.12,.16,.20,.24,.29,.36],[.4,1.11,1.17,1.23,1.30,1.49,1.95],[.12,.29],"below_measured_uptake",1.08108642426877),
])
def test_both_directions_outside_actual_window_not_fitted_curve(pressure,amount,window,status,expected):
    plots,r=fit(pressure,amount,range=window)
    assert r["pressure_in_window"] and r["rouquerol_increasing"] and r["r2"]>.98
    assert r["monolayer_mmol_g"]==pytest.approx(expected)
    assert r["area_status"]=="withheld" and "area_m2_g" not in r
    assert r["area_withheld_reasons"]==["no_unique_measured_monolayer_in_window"]
    ob=r["observed_monolayer"];assert ob["status"]==status and ob["pressure_read"] is None
    row=ob["nearest"]["input_data_row"]
    assert ob["nearest"]["uptake_mmol_g"]==amount[row-1] and ob["nearest"]["p_over_p0"]==pressure[row-1]
    _,h,v,panel=plots[0];assert v[:,0].tolist()==pressure[1:-1]
    p=np.array(pressure[1:-1]);n=np.array(amount[1:-1])
    np.testing.assert_allclose(v[:,h.index("Observed")],p/((1-p)*n))


@pytest.mark.parametrize("scale",[1.,1e-10,500.])
def test_measured_bracket_not_assumed_same_as_bet_prediction(scale):
    p=np.array([.04,.07,.1,.14,.2,.27]);n=scale*200*p/((1-p)*(1+99*p))
    _,r=fit(p,n,range=[.04,.27])
    assert r["area_m2_g"]==pytest.approx(2*scale*602.214076*.162)
    o=r["observed_monolayer"];assert o["status"]=="bracketed" and o["unique"]
    assert [z["input_data_row"] for z in o["bracket"]]==[2,3]
    expect=p[1]+(.03*(2*scale-n[1])/(n[2]-n[1]))
    assert abs(o["pressure_read"]-expect)<1e-14
    assert abs(o["pressure_read"]-r["monolayer_pressure"])>1e-5


def test_measured_point_plateau_ambiguity_no_extrapolation():
    p=np.array([.04,.1,.2,.3]);u=np.arange(1,5)
    for v,cap,status in [([1,2,2,3],2,"ambiguous_or_plateau"),([1,3,1,3],2,"ambiguous_or_plateau"),
                         ([1,1.4,2,2.3],2,"at_measured_point"),([1,2,3,4],1-1e-12,"below_measured_uptake")]:
        o=observed_monolayer(p,np.array(v,float),cap,u)
        assert o["status"]==status
        if status=="at_measured_point":assert o["pressure_read"]==.2 and len(o["bracket"])==1
        else:assert o["pressure_read"] is None


@pytest.mark.parametrize("pressure,uptake,axes",[
    ("Pressure (bar)","n",None),("p (%)","n",None),("p0","n",None),("p","Volume (cm³ STP/g)",None),
    ("p","n (mol/g)",None),("p","n (g/mmol)",None),("p","n (mmol/L)",None),
    ("p","n",["P/P₀","Loading (mmol/g)"]),("p","n",["P (kPa)","BET ordinate (g/mmol)"]),
])
def test_reject_wrong_source_or_plot_units(pressure,uptake,axes):
    j=job(relative_pressure=pressure,uptake_mmol_g=uptake)
    if axes:j["axes"]=axes
    with pytest.raises(ValueError):conditions(j)


def test_native_xlsx_physical_rows_bracket_and_no_partial_bundle(tmp_path):
    from openpyxl import Workbook
    source=tmp_path/"measured.xlsx";w=Workbook();s=w.active;s.title="Adsorption";w.create_sheet("Other")
    s.append(["instrument note"]);s.append(["QC","Uptake (mol/kg)","p/p₀"])
    p=[.02,.04,.07,.1,.14,.2,.27,.36]
    v=[200*t/((1-t)*(1+99*t)) for t in p]
    for t,n in zip(p,v):s.append([True,n,t])
    w.save(source);w.close();pin=hashlib.sha256(source.read_bytes()).hexdigest()
    j=job(id="Mono",source=source.name,sheet="Adsorption",rows=[3,10],header_row=2,columns={"p":3,"n":2},range=[.04,.27])
    def cli(jobs,d):
        cfg=tmp_path/"jobs.json";cfg.write_text(json.dumps({"jobs":jobs},ensure_ascii=False))
        cp=subprocess.run([sys.executable,str(SCRIPTS/"scientific_ppt.py"),"--request","按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin",
                           "--source",str(cfg),"--execute","--output",str(d),"--brief"],capture_output=True,text=True)
        return json.loads(cp.stdout)
    out=tmp_path/"good";assert cli([j],out)["status"]=="succeeded"
    r=json.loads((out/"analysis.json").read_text())["mono"]
    assert r["source_sha256"]==pin and r["input"]==j
    assert [z["input_data_row"] for z in r["results"]["observed_monolayer"]["bracket"]]==[3,4]
    assert r["results"]["input_basis"]["uptake_header"]=="Uptake (mol/kg)"
    hand=json.loads((out/"handoff.json").read_text())
    assert hand["jobs"][0]["bet"]["area_status"]=="reported" and not hand["host_started"] and not hand["figure_created"]
    pan=json.loads((out/"request.json").read_text())["figures"][0]["panels"][0]
    hh,xy=table(out/pan["source"],pan)
    assert hh==["X","Observed","X","BET fit"]
    assert [v["source_columns"] for v in pan["column_map"]]==[[0,1],[0,2]]
    x=np.array(p[1:-1]);expected=np.column_stack([x,.005+.495*x,x,.005+.495*x])
    np.testing.assert_allclose(xy,expected,rtol=3e-14)
    bad=tmp_path/"bad";assert cli([j,j|{"id":"Other","axes":["Pressure (kPa)","BET ordinate (g/mmol)"]}],bad)["status"]=="failed" and not bad.exists()
    assert hashlib.sha256(source.read_bytes()).hexdigest()==pin
