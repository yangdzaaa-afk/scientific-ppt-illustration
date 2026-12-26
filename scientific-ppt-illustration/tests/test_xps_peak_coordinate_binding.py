# SPDX-License-Identifier: MIT
"""An energy reference, a graph view direction, and a numerical offset are different operations."""
import json
import hashlib
import sys
import subprocess
from pathlib import Path
import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPT))
from origin_analysis import derive
from origin_native import table
from route_support import grouped_raw_request


def sample():
    keys=["Binding Energy (eV)","A (counts)","B (counts)"]
    e=np.arange(290,282.99,-.25)
    a=np.maximum(5,100-80*np.abs(e-285))
    b=np.maximum.reduce((np.full(e.shape,3),80-60*np.abs(e-286.5),130-120*np.abs(e-288)))
    j=dict(mode="peak_track",technique="XPS",x=keys[0],series=keys[1:],window=[284,287.5],
           conditions=[10,5],axes=["Sample condition","Binding energy (eV)"])
    return j,keys,np.column_stack([e,a,b])


@pytest.mark.parametrize("direction",[1,-1])
@pytest.mark.parametrize("basis,which,reported", [("source",286.5,285.5),("reported",288.,287.)])
def test_row_frame_and_shift_never_implied_by_display(direction,basis,which,reported):
    j,keys,data=sample()
    o=dict(offsets_eV={keys[1]:0,keys[2]:-1},compare_to=keys[1],window_basis=basis,
           source_reference_eV=284.8,include_spectra=True,intensity_axis="Detector (counts)",reverse_display=direction==1)
    j["xps_energy"]=o;data=data[::direction].copy();before=data.copy()
    graphs,r=derive(j,keys,data)
    c=r["xps_comparison"];a,b=[c["peaks"][k] for k in keys[1:]]
    assert (a["raw_energy_eV"],a["reported_energy_eV"])==(285,285)
    assert (b["raw_energy_eV"],b["reported_energy_eV"])==(which,reported)
    assert b["delta_vs_reference_series_eV"]==reported-285 and data[b["input_data_row"]-1,0]==which
    assert c["source_reference_eV"]==284.8 and c["source_order"]==("descending" if direction==1 else "ascending")
    np.testing.assert_array_equal(data,before)
    trail,preview=graphs;assert "reverse_x" not in trail[3] and preview[3]["reverse_x"]==(direction==1)
    np.testing.assert_array_equal(trail[2],[[10,285],[5,reported]])
    assert [s["x"] for s in preview[3]["curves"]]==["BE1","BE2"]
    np.testing.assert_array_equal(preview[2],np.column_stack([data[:,0],data[:,1],data[:,0]-1,data[:,2]]))


@pytest.mark.parametrize("edit",[
    {"xps_energy":{"offset_eV":.25}}, {"zero_shift":.25},
    {"xps_energy":{"offset_eV":True,"window_basis":"source"}},
    {"xps_energy":{"offsets_eV":{"A (counts)":0},"window_basis":"source"}},
    {"xps_energy":{"compare_to":"fit"}},
    {"xps_energy":{"source_quantity":"kinetic_energy_eV"}},
    {"xps_energy":{"include_spectra":True,"intensity_axis":"counts/s"}},
    {"reverse_x":True},
    {"xps_energy":{"source_reference_eV":285},"source_reference_eV":284.8},
])
def test_no_implicit_or_wrongly_scoped_correction(edit):
    j,k,v=sample()
    with pytest.raises(ValueError):derive(j|edit,k,v)


@pytest.mark.parametrize("header",["Kinetic Energy (eV)","Binding energy (keV)","Energy (eV)","Photon energy (eV)"])
def test_same_numbers_different_or_unknown_physical_quantity(header):
    j,k,v=sample();k[0]=header;j["x"]=header
    with pytest.raises(ValueError):derive(j,k,v)


def test_record_only_and_legacy_single_spectrum_overlay():
    j,k,v=sample();j["source_reference_eV"]=284.8
    p,r=derive(j,k,v)
    assert len(p)==1 and r[k[1]]==285 and r[k[2]]==286.5
    assert not r["xps_comparison"]["offset_declared"]
    j["xps_energy"]={"include_spectra":True,"intensity_axis":"counts"}
    plots,r=derive(j,k,v)
    _,h,d,p=plots[1];assert h==["BE","Measured1","Measured2"] and p["reverse_x"]
    np.testing.assert_array_equal(d,v)


def test_true_chinese_request_projected_native_xlsx_and_group_bindings(tmp_path):
    from openpyxl import Workbook
    j,headers,raw=sample();book=Workbook();ws=book.active;ws.title="XPS";book.create_sheet("Other")
    ws.append(["not data"]);ws.append(["QC",headers[2],headers[0],headers[1]])
    for e,a,b in raw:ws.append([True,b,e,a])
    source=tmp_path/"scan.xlsx";book.save(source);book.close();pin=hashlib.sha256(source.read_bytes()).hexdigest()
    j.update(id="Peak",source=source.name,sheet="XPS",header_row=2,rows=[3,2+len(raw)],columns={"E":3,"aa":4,"bb":2},
             x="E",series=["aa","bb"],xps_energy={"offsets_eV":{"aa":0,"bb":-1},"window_basis":"reported","compare_to":"aa",
                 "include_spectra":True,"intensity_axis":"Detector (counts)"},spectra_group_curves="require")
    cfg=tmp_path/"jobs.json";cfg.write_text(json.dumps({"jobs":[j]}))
    q="请只执行这份 XPS 实测峰位对比配置，输出报告和派生表，不启动 Origin"
    def run(text,d):
        sp=subprocess.run([sys.executable,str(SCRIPT/"scientific_ppt.py"),"--request",text,"--source",str(cfg),"--output",str(d),"--execute","--brief"],capture_output=True,text=True)
        return json.loads(sp.stdout)
    out=tmp_path/"ok";assert run(q,out)["status"]=="succeeded"
    r=json.loads((out/"analysis.json").read_text())["peak"];assert r["input"]==j and r["source_sha256"]==pin
    c=r["results"]["xps_comparison"];assert c["source_header"]==headers[0] and c["series_headers"]=={"aa":headers[1],"bb":headers[2]}
    req=json.loads((out/"request.json").read_text());ps=req["figures"][0]["panels"]
    hh,arr=table(out/ps[1]["source"],ps[1]);assert [z["source_columns"] for z in ps[1]["column_map"]]==[[0,1],[2,3]]
    np.testing.assert_array_equal(arr,np.column_stack([raw[:,0],raw[:,1],raw[:,0]-1,raw[:,2]]))
    assert ps[1]["group_curves"]=="require" and ps[1]["reverse_x"]
    hand=json.loads((out/"handoff.json").read_text());assert not hand["host_started"] and not hand["figure_created"]
    denied=tmp_path/"no";assert run(q.replace("不启动 Origin","不平移 结合能，不启动 Origin"),denied)["status"]!="succeeded"
    assert not denied.exists() and hashlib.sha256(source.read_bytes()).hexdigest()==pin


def test_decimal_window_edge_is_the_recorded_row_not_a_tolerance():
    j,keys,_=sample();j["window"]=[.3,.7];j["xps_energy"]={"offset_eV":.2,"window_basis":"reported","compare_to":keys[1]}
    raw=np.column_stack([[.1,.2,.3,.4,.5],[1,3,5,3,2],[1,6,2,1,0]])
    _,r=derive(j,keys,raw)
    for v in r["xps_comparison"]["peaks"].values():
        assert v["included_rows"]==5 and v["included_source_row_span"]==[1,5]
    assert r[keys[1]]==pytest.approx(.5)
    j["window"]=[.299999999999,.7]
    with pytest.raises(ValueError,match="outside"):derive(j,keys,raw)
