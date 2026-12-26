# SPDX-License-Identifier: MIT
"""Guard the measured axis, without transforming fit parameters or envelope numbers."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import numpy as np
import pytest

SCRIPTS=Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from origin_analysis import derive
from origin_native import table
from route_support import grouped_raw_request
from scientific_ppt import run_request
from xps_source_identity import fit_candidate, fit_binding


def job(x="Binding Energy (eV)",title="Binding energy (eV)"):
    return dict(mode="peaks",technique="XPS",x=x,y="Intensity",axes=[title,"Signal"],residual_axis="Residual",baseline="zero",model="gaussian",
                peaks=[dict(name="One",area=[0,1,5],fwhm=.5,center=285)])


@pytest.mark.parametrize("x,title,qty,unit,basis",[
    ("Binding Energy (eV)","B.E. (eV)","binding_energy","eV","source_and_axis"),
    ("K.E. (eV)","Kinetic Energy (eV)","kinetic_energy","eV","source_and_axis"),
    ("动能 (keV)","KE [keV]","kinetic_energy","keV","source_and_axis"),
    ("eV","Binding Energy (eV)","binding_energy","eV","explicit_axis_declaration_on_unqualified_source"),
    ("Energy (eV)","Energy (eV)",None,"eV","energy_quantity_unspecified"),
    ("结合能 (eV)","Energy (eV)","binding_energy","eV","source_header"),
])
def test_axis_declarations_preserve_the_numerical_basis(x,title,qty,unit,basis):
    j=job(x,title)|{"source_reference_eV":284.8};c=fit_binding(j)
    assert (c["quantity"],c["unit"],c["quantity_basis"])==(qty,unit,basis)
    assert c["coordinate_transform"]=="none" and c["source_reference_eV"]==284.8


@pytest.mark.parametrize("x,title,options",[
    ("KE (eV)","Binding energy (eV)",{}),("BE (eV)","Kinetic energy (eV)",{}),
    ("Photon energy (eV)","Binding energy (eV)",{}),("Binding energy (keV)","Binding energy (eV)",{}),
    ("KE (eV)","KE (eV)",{"charge_correction_eV":1}),("eV","BE (eV)",{"energy_unit":"keV"}),
    ("eV","BE (eV)",{"reverse_x":"false"}),("BE (eV)","BE (eV)",{"y":"BE (eV)"}),
])
def test_mismatch_stops_before_solver_even_when_values_fit(x,title,options):
    j=job(x,title)|options
    with patch("origin_analysis.deconvolve",side_effect=AssertionError("solver must not run")):
        with pytest.raises(ValueError): derive(j,[x,"Intensity"],np.column_stack([np.arange(283,287),[0,1,2,0]]))
    assert not fit_candidate(job("Be K-edge (eV)","Be K-edge (eV)")|{"technique":"XAS"})


def q(m,f,rate=False):
    return (f"核查 XPS C 1s，第一列为结合能（eV），“{m}” 为实测计数"+("率" if rate else "")+
            f"，“{f}” 为来源拟合包络，来源基准 285.0 eV，报告实测峰顶，用Origin原生分组叠绘，不重新分峰。")


@pytest.mark.parametrize("m,f,rate,good",[
    ("MS","SC",False,True),("MS (counts)","Fit (counts)",False,True),
    ("MS (counts/s)","Fit envelope (cps)",True,True),("MS (count s⁻¹)","Envelope [cts/s]",True,True),
    ("MS[cps]","Fit[counts]",True,False),("MS[cps]","Fit[counts]",False,False),
    ("MS[counts]","SC[cps]",False,False),("MS[counts/s]","SC[cps]",False,False),
    ("MS[counts⁻¹]","SC[cps]",True,False),("MS[counts s₋₁]","SC[cps]",True,False),
    ("Normalized MS","SC",False,False),("MS₁","SC₁",False,True),
])
def test_overlay_count_vs_rate_before_native_writer(tmp_path,m,f,rate,good):
    path=tmp_path/"pairs.csv"
    with path.open("w",newline="") as fp:
        wr=csv.writer(fp);wr.writerow(["Binding Energy (eV)",m,f]);wr.writerows([[287,2,12],[286,7,26],[285,7,-.25],[284,1,2]])
    pin=hashlib.sha256(path.read_bytes()).hexdigest()
    bound=grouped_raw_request(q(m,f,rate),path)
    if good:
        u="counts/s" if rate else "counts"
        assert bound["panel"]=={"kind":"line","group_curves":"require","axes":["Binding Energy (eV)",f"Intensity ({u})"],"reverse_x":True}
        z=bound["xps"];assert z["maxima_eV"]==[286.,285.] and not z["edge_maximum"] and z["intensity"]["unit"]==u
        assert z["max_count_rate_cps" if rate else "max_counts"]==7 and ("max_counts" in z)==(not rate)
    else:
        assert bound.get("missing")
        with patch("workflow_actions._origin_build") as native:
            state=run_request(q(m,f,rate),sources=[path],destination=tmp_path/"none.opju",allow_host=True)
            assert state["status"]=="needs_input" and not (tmp_path/"none.opju").exists()
            native.assert_not_called()
    assert hashlib.sha256(path.read_bytes()).hexdigest()==pin


def test_true_cli_projected_workbook_same_model_and_hidden_conflict(tmp_path):
    from openpyxl import Workbook
    book=Workbook();ws=book.active;ws.title="C";book.create_sheet("Other")
    x=np.linspace(284,286,81);sigma=.5/(2*np.sqrt(2*np.log(2)))
    y=2*np.exp(-.5*((x-285)/sigma)**2)/(sigma*np.sqrt(2*np.pi))
    ws.append(["ignored"]);ws.append(["QC","Counts","Kinetic Energy (eV)"])
    for a,b in zip(y,x):ws.append([True,a,b])
    src=tmp_path/"actual.xlsx";book.save(src);book.close();pin=hashlib.sha256(src.read_bytes()).hexdigest()
    j=job("Energy","Kinetic energy (eV)")|dict(id="Fit",source=src.name,columns={"Energy":3,"Intensity":2},sheet="C",header_row=2,rows=[3,83])
    def run(jobs,d):
        f=tmp_path/"jobs.json";f.write_text(json.dumps({"jobs":jobs},ensure_ascii=False))
        sp=subprocess.run([sys.executable,str(SCRIPTS/"scientific_ppt.py"),"--request","按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin",
                           "--source",str(f),"--execute","--output",str(d),"--brief"],capture_output=True,text=True)
        return json.loads(sp.stdout)
    out=tmp_path/"fit";assert run([j],out)["status"]=="succeeded"
    r=json.loads((out/"analysis.json").read_text())["fit"];assert r["source_sha256"]==pin and r["input"]==j
    assert r["results"]["xps_fit_axis"]["quantity"]=="kinetic_energy" and r["results"]["parameters"]["One"]["area"]==pytest.approx(2,rel=1e-8)
    ps=json.loads((out/"request.json").read_text())["figures"][0]["panels"]
    for p in ps:
        _,vc=table(out/p["source"],p)
        for c in p["column_map"]:np.testing.assert_array_equal(vc[:,c["x"]],x)
    dest=tmp_path/"denied";assert run([j,j|{"id":"Wrong","axes":["Binding Energy (eV)","Counts"]}],dest)["status"]!="succeeded"
    assert not dest.exists() and hashlib.sha256(src.read_bytes()).hexdigest()==pin
