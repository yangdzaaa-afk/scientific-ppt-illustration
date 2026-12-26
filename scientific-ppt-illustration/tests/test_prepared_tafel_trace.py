# SPDX-License-Identifier: MIT
"""A displayed volt is a coordinate change, not a Tafel fit/kinetic inference."""
import csv
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import numpy as np
import pytest
from openpyxl import Workbook

S=Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(S))
from origin_native import table
from polarization_sources import inspect
from scientific_ppt import plan_request,run_request

Q="请使用这份数据在 Origin 绘制 Tafel 散点图，输出原生 OPJU；只画给定的点，不做回归。"
X="log10(|j|/(mA cm⁻²))"
VALUES=[[-1.25,-.11],[.5,-.045],[-.25,0],[1.,.19]]

def prepare(tmp, x=X, y="Overpotential (V)", rows=None, extra=None):
    src=tmp/"prepared.csv"
    with src.open("w",newline="") as f:
        w=csv.writer(f);w.writerow([x,y]);w.writerows(VALUES if rows is None else rows)
    spec={"id":"A","source":src.name,"technique":"Tafel","x_unit":"log10CurrentDensity",**(extra or {})}
    cfg=tmp/"figures.json";cfg.write_text(json.dumps({"figures":[{"panels":[spec]}]},ensure_ascii=False))
    return src,cfg,spec

def H(data):return hashlib.sha256(np.asarray(data,dtype='<f8').tobytes()).hexdigest()

@pytest.mark.parametrize("source_unit,directive,output,factor",[
    ("V","","V",1),("mV","","V",.001),("µV","","V",1e-6),
    ("V","纵轴用毫伏。","mV",1000),("mV","过电位保留原始单位。","mV",1),
    ("V","y-axis in mV.","mV",1000),("mV","纵轴保留原始 mV。","mV",1)])
@pytest.mark.parametrize("bare",[True,False])
def test_plot_numbers_match_declared_coordinates_and_source_hash(tmp_path,bare,source_unit,directive,output,factor):
    src,cfg,item=prepare(tmp_path,y=f"Overpotential ({source_unit})")
    old=[p.read_bytes() for p in (src,cfg)]
    request=Q+directive;source=src if bare else cfg
    rec=inspect(source,request=request);panel=rec["panels"][0];proof=panel["curves"][0]
    assert rec["raw_technique"]==("Tafel" if bare else None)
    assert panel["axes"]==[X,f"Overpotential ({output})"] and proof["column_multipliers"]["y"]==pytest.approx(factor)
    assert plan_request(request,sources=[source])["source_binding"]["mode"]=="origin_tafel_trace"
    head,nums=table(src,{**item,"axes":panel["axes"]});assert head==panel["axes"]
    raw_x,raw_y=np.transpose(VALUES);np.testing.assert_array_equal(nums[:,0],raw_x)
    np.testing.assert_allclose(nums[:,1],raw_y*factor,rtol=1e-15,atol=0)
    assert proof["source_x_sha256"]==proof["plot_x_sha256"]==H(raw_x)
    assert proof["source_y_sha256"]==H(raw_y) and proof["plot_y_sha256"]==H(nums[:,1])
    assert rec["table_sha256"][src.name]==hashlib.sha256(old[0]).hexdigest() and panel["numbers_sha256"]==H(nums)
    assert old==[p.read_bytes() for p in (src,cfg)]

def test_actual_selected_xlsx_mixed_units_with_ragged_error_channels(tmp_path):
    src=tmp_path/"experiment.xlsx";w=Workbook();a=w.active;a.title="A";b=w.create_sheet("B");unused=w.create_sheet("Unused");unused.append(["No selector references this sheet"])
    for sheet,u,values in [(a,"mV",[(-1,-80,2),(0,-15,1),(1,55,2)]),(b,"V",[(-1,-.14,3),(.25,.035,9)])]:
        sheet.append([X,f"η ({u})","SD (mV)"])
        for row in values:sheet.append(row)
    w.save(src);w.close();original=src.read_bytes()
    item={"id":"A","technique":"Tafel","source":src.name,"curves":[{"sheet":s,"x":0,"y":1,"yerr":2,"name":s} for s in ("A","B")]}
    cfg=tmp_path/"request.json";cfg.write_text(json.dumps({"figures":[{"panels":[item]}]}))
    rec=inspect(cfg,request=Q+"保留误差棒。");panel=rec["panels"][0]
    h,v=table(src,item);expected=np.array([[-1,-.080,.002,-1,-.14,.003],[0,-.015,.001,.25,.035,.009],[1,.055,.002,np.nan,np.nan,np.nan]])
    np.testing.assert_allclose(v,expected,rtol=1e-15,atol=0,equal_nan=True)
    assert h==[X,"A","SD (V)",X,"B","SD (V)"] and [c["yerr"] for c in item["column_map"]]==[2,5]
    assert panel["numbers_sha256"]==H(v) and src.read_bytes()==original
    with pytest.raises(ValueError,match="Mixed measured"):inspect(cfg,request=Q+"纵轴保留原始单位。")

@pytest.mark.parametrize("x,y,opts,extra",[
    ("j (mA cm⁻²)","η (V)",{},""),("ln|j| (mA cm⁻²)","η (V)",{},""),(X,"E (V vs RHE)",{},""),(X,"η",{},""),
    (X,"Tafel slope (mV/dec)",{},""),(X,"SD of overpotential (V)",{},""),(X,"|η| (mV)",{},""),
    (X,"η (V)",{"axes":[X.replace("mA","A"),"η (V)"]},""),(X,"η (V)",{"x_scale":"log10"},""),
    (X,"η (mV)",{"axis_options":{"y":{"range":[-150,150]}}},""),(X,"η (V)",{"equilibrium_potential":.3},""),
    (X,"η (V)",{},"不要回归，但要计算交换电流。"),(X,"η (V)",{},"横轴用毫伏。"),(X,"η (V)",{},"纵轴用 V vs RHE。"),
    (X,"η (mV decade⁻¹)",{},""),("log10(|j|/(mA/g))","η (V)",{},""),("log10 j","η (mV)",{},""),(X,"Δη (V)",{},""),
    (X,"η (V)",{},"另外加上误差棒。")])
def test_unsafe_roles_and_unfulfilled_tasks_stop_before_host(tmp_path,monkeypatch,x,y,opts,extra):
    _,cfg,_=prepare(tmp_path,x,y,extra=opts)
    host=Mock(side_effect=AssertionError("must not start host"));monkeypatch.setattr("workflow_actions._origin_build",host)
    dest=tmp_path/"result.opju";state=run_request(Q+extra,sources=[cfg],destination=dest,allow_host=True)
    assert state["status"]=="needs_input" and not host.called and not dest.exists()

def test_handoff_checks_real_headers_and_does_not_claim_host_delivery(tmp_path):
    p,_,_=prepare(tmp_path)
    dest=tmp_path/"not-created.opju";r=run_request(Q,sources=[p],destination=dest,allow_host=False)
    assert r["status"]=="needs_input" and not r["deliverable_ready"] and not dest.exists()

def test_actual_native_writer_receives_scaled_worksheet_columns(tmp_path):
    # Observe the production worksheet and scatter adapter. Stop before graph/UI rendering;
    # these are calls and values, not a claim that a Windows application ran.
    from origin_native import create,origin_text
    from unittest.mock import MagicMock
    src,_,item=prepare(tmp_path)
    request=inspect(src,request=Q+"纵轴用 mV。")
    item["axes"]=request["panels"][0]["axes"]
    recording=MagicMock()
    class GraphBoundaryReached(Exception):pass
    layer=recording.new_graph.return_value.__getitem__.return_value
    layer.add_plot.side_effect=GraphBoundaryReached()
    with pytest.raises(GraphBoundaryReached):create(recording,src,item,{}, {})
    cols=recording.new_sheet.return_value.from_list.call_args_list
    assert len(cols)==2
    assert cols[0].args==(0,[p[0] for p in VALUES]) and cols[0].kwargs=={"lname":origin_text(X),"axis":"X"}
    assert cols[1].args[0]==1 and cols[1].kwargs=={"lname":"Overpotential (mV)","axis":"Y"}
    np.testing.assert_allclose(cols[1].args[1],np.array(VALUES)[:,1]*1000,rtol=1e-15,atol=0)
    layer.add_plot.assert_called_once_with(recording.new_sheet.return_value,1,0,type="s",colyerr=-1)
