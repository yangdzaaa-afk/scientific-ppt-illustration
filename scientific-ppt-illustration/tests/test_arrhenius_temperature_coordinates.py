# SPDX-License-Identifier: MIT
"""The plotted OLS may have a different numerical slope; its physical energy may not."""
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0,str(SCRIPTS))
from origin_analysis import derive
from origin_native import table

QUERY = "按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
R = 0.008314462618


@pytest.mark.parametrize("factor,base", [(1,"ln"),(1000,"ln"),(1,"log10"),(1000,"log10")])
@pytest.mark.parametrize("celsius", [False,True])
def test_display_slope_statistics_and_physical_ci(factor,base,celsius):
    kelvin = np.array([250.,300.,270.,300.,290.,330.])
    # Negative apparent Ea is legitimate: do not drop a replicate or clamp the slope.
    raw = np.exp(-4+1700/kelvin+[.03,-.02,.01,-.03,.04,-.025])
    ts = kelvin-273.15 if celsius else kelvin
    cols = ["Temperature (°C)" if celsius else "T (K)","k (s⁻¹)"]
    axis = [f"{factor}/T (K⁻¹)",f"{base}[k/(s⁻¹)]"]
    job = dict(mode="arrhenius",rate=cols[1],axes=axis,
               **{"temperature_C" if celsius else "temperature_K":cols[0]})
    graphs,r = derive(job,cols,np.column_stack((ts,raw)))
    x = factor/kelvin
    y = np.log(raw) if base=="ln" else np.log10(raw)
    dev=x-x.mean()
    b = float(dev@(y-y.mean())/(dev@dev)); a = y.mean()-b*x.mean()
    resid = y-(a+b*x)
    se = math.sqrt((resid@resid)/((len(x)-2)*(dev@dev)))
    conv = -R*factor*(1 if base=="ln" else math.log(10))
    assert r["slope"]==pytest.approx(b) and r["intercept"]==pytest.approx(a)
    assert r["Ea_kJ_mol"]==pytest.approx(conv*b)
    assert r["Ea_ci95_kJ_mol"]==pytest.approx([conv*(b+2.7764451052*se),conv*(b-2.7764451052*se)])
    _,h,rows,p = graphs[0]
    assert r["n"]==len(x) and p["axes"]==axis
    assert [c["x"] for c in p["curves"]]==["X","Reference"]
    np.testing.assert_allclose(rows[:,h.index("X")],x)
    np.testing.assert_allclose(rows[:,h.index("Observed")],y)
    np.testing.assert_allclose(rows[:,h.index("OLS")],a+b*np.sort(x))


@pytest.mark.parametrize("t,raw,axes,opts", [
    ("Temperature (°C)","k",None,{}), ("T (°F)","k",None,{}), ("T (mK)","k",None,{}),
    ("1/T (K⁻¹)","k",None,{}), ("ΔT (K)","k",None,{}), ("ln T","k",None,{}),
    ("T","ln k",None,{}), ("T","log10(k)",None,{}), ("T","k/T",None,{}),
    ("T","k",["1/T (K⁻¹)","ln(k/T)"],{}), ("T","k",["1/T (K⁻¹)","log(k)"],{}),
    ("T","k",["1/T (K₋₁)","ln(k)"],{}), ("T","k",["T (K)","ln(k)"],{}),
    ("T","k",["1000/T (°C⁻¹)","ln(k)"],{}),
    ("T","k",["1/T (K⁻¹)","ln[k/(T)]"],{}),
    ("T","k (min⁻¹)",["1/T (K⁻¹)","ln[k/(s⁻¹)]"],{}),
    ("T","k (S⁻¹)",["1/T (K⁻¹)","ln[k/(s⁻¹)]"],{}),
    ("T","k (s⁻¹)",["1/T (K⁻¹)","ln[k/(S⁻¹)]"],{}),
    ("T","k",None,{"temperature_C":"T"}), ("T","k",None,{"temperature_unit":"°F"}),
])
def test_bad_binding_refuses(t,raw,axes,opts):
    job = dict(mode="arrhenius",temperature_K=t,rate=raw,**opts)
    if axes is not None:job["axes"]=axes
    with pytest.raises(ValueError):
        derive(job,[t,raw],np.array([[1.,2.],[2.,4.],[3.,5.]]))


def test_physical_xlsx_headers_fit_data_native_bindings_and_batch_atomicity(tmp_path):
    from openpyxl import Workbook
    source=tmp_path/"thermal.xlsx";book=Workbook();sheet=book.active;sheet.title="Rates"
    sheet.append(["not measurements"]);sheet.append(["flag","k (s⁻¹)","T (°C)"])
    ts=[25.,0.,-15.,55.,10.];rates=[math.exp(11-5000/(v+273.15)) for v in ts]
    for t,k in zip(ts,rates):sheet.append([True,k,t])
    book.create_sheet("unselected");book.save(source);book.close()
    before=hashlib.sha256(source.read_bytes()).hexdigest()
    j=dict(id="Kinetics",source=source.name,sheet="Rates",rows=[3,7],header_row=2,
           columns={"T_alias":3,"Rate_alias":2},temperature_C="T_alias",rate="Rate_alias",
           mode="arrhenius",axes=["1000/T (K⁻¹)","log₁₀(k)"])
    def go(jobs,folder):
        cfg=tmp_path/"jobs.json";cfg.write_text(json.dumps({"jobs":jobs},ensure_ascii=False))
        cmd=[sys.executable,str(SCRIPTS/"scientific_ppt.py"),"--request",QUERY,"--source",str(cfg),
             "--execute","--output",str(folder),"--brief"]
        sp=subprocess.run(cmd,capture_output=True,text=True)
        return json.loads(sp.stdout)
    out=tmp_path/"correct"
    assert go([j],out)["status"]=="succeeded"
    report=json.loads((out/"analysis.json").read_text())["kinetics"]
    assert report["source_sha256"]==before and report["input"]==j
    c=report["results"]["arrhenius_conditions"]
    assert [c["temperature_header"],c["rate_header"]]==["T (°C)","k (s⁻¹)"]
    assert report["results"]["Ea_kJ_mol"]==pytest.approx(R*5000)
    h=json.loads((out/"handoff.json").read_text())
    assert h["jobs"][0]["arrhenius"]["rate_logarithm"]=="log10" and not h["host_started"] and not h["figure_created"]
    p=json.loads((out/"request.json").read_text())["figures"][0]["panels"][0]
    headers,data=table(out/p["source"],p)
    assert headers==["X","Observed","Reference","OLS"]
    assert [(c["source_columns"],c["rows"]) for c in p["column_map"]]==[([0,1],5),([3,2],5)]
    x=1000/(np.array(ts)+273.15)
    np.testing.assert_allclose(data,np.column_stack((x,np.log10(rates),np.sort(x),(11-5*np.sort(x))/math.log(10))))
    bad=dict(j,id="Wrong",temperature_K="T_alias");bad.pop("temperature_C")
    assert go([j,bad],tmp_path/"blocked")["status"]=="failed" and not (tmp_path/"blocked").exists()
    assert hashlib.sha256(source.read_bytes()).hexdigest()==before


def test_global_conflict_and_raw_unannotated_source(tmp_path):
    from origin_analysis import analyze
    src=tmp_path/"rates.csv"
    src.write_text("T,k\n295,1\n300,2\n309,4\n")
    job=dict(id="Kinetics",mode="arrhenius",temperature_K="T",rate="k",source=src.name)
    cfg=tmp_path/"jobs.json"
    cfg.write_text(json.dumps({"jobs":[job],"temperature_unit":"°F"}))
    with pytest.raises(ValueError,match="individual Arrhenius job"):
        analyze(cfg,tmp_path/"refused")
    assert not (tmp_path/"refused").exists()
    cfg.write_text(json.dumps({"jobs":[job]}))
    analyze(cfg,tmp_path/"ready")
    result=json.loads((tmp_path/"ready"/"analysis.json").read_text())["kinetics"]["results"]
    assert result["arrhenius_conditions"]["temperature_header"]=="T"
    assert result["arrhenius_conditions"]["input_temperature_unit"]=="K"
