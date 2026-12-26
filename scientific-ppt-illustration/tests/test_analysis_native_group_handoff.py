# SPDX-License-Identifier: MIT
"""A source-bound native group request survives numerical analysis; no host runs."""
import csv
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_curves import curve_table
from origin_series import line_group_spec, resolve_plots
from scientific_ppt import run_request

Q="按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
RGB=["#0072B2","#d55e00","#009E73"]
Y={"Reference":[2,3,8,4,1],"Heated":[4,5,10,6,3],"Cooled":[1,2,7,3,0]}
X=[1020,1010,1000,990,980]
def read(path):return json.loads(path.read_bytes())
def prepare(root, options, mode="operando", extra=None):
    tab=root/"r.csv"
    with tab.open("w",newline="")as f:
        w=csv.writer(f);w.writerow(["Shift",*Y]);w.writerows(zip(X,*Y.values()))
    base=dict(mode=mode,id="Spectrum",source=tab.name,x="Shift",axes=["Raman shift (cm-1)","Signal (a.u.)"])
    if mode=="operando":
        base.update(series=list(Y),conditions=[0,30,60],condition_axis="Time (s)",heatmap=True,reverse_x=True,
                    colors=RGB,bands=[{"name":"Test","range":[980,1020]}],baseline="zero")
    else:base.update(replicates=list(Y),confidence=.95)
    cfg=root/"jobs.json";cfg.write_text(json.dumps({"jobs":[base|options],**(extra or {})}))
    paths=[tab,cfg];pins=[p.read_bytes() for p in paths];dst=root/"derived"
    st=run_request(Q,sources=[cfg],destination=dst)
    assert [p.read_bytes() for p in paths]==pins
    return st,dst
@pytest.mark.parametrize("mode,expected", [("require",True),("auto",True),("off",False),(None,False)])
def test_bind_to_actual_editable_y_datasets_not_heatmap_or_other_panels(tmp_path,mode,expected):
    state,out=prepare(tmp_path,{"group_curves":mode} if mode else {})
    assert state["status"]=="succeeded"
    p,*rest=read(out/"request.json")["figures"][0]["panels"]
    assert p["id"]=="Spectrum" and p.get("group_curves")==mode and [v["id"] for v in rest]==["Spectrum_map","Spectrum_area","Spectrum_position"]
    assert all("group_curves" not in v for v in rest)
    assert p["reverse_x"] and p["colors"]==RGB and [c["y"] for c in p["curves"]]==list(Y)
    headers,values=curve_table(out/p["source"],p);bind=p["column_map"]
    resolve_plots(p,bind)
    assert [v["index"] for v in p["xy_plots"]]==[0,1,2]
    assert headers==["Shift","Reference","Shift","Heated","Shift","Cooled"]
    for y,b in zip(Y,bind,strict=True):
        assert values[:,b["x"]].tolist()==X and values[:,b["y"]].tolist()==Y[y] and b["yerr"]<0
    assert line_group_spec(p,bind,p["colors"])==({"datasets":["PanelData_B","PanelData_D","PanelData_F"],"colors":[c.upper() for c in RGB]} if expected else None)
    hand=read(out/"handoff.json")
    if mode:
        assert hand["jobs"][0]["group_requests"]==[dict(panel="Spectrum",mode=mode,status="requested_not_created" if expected else "disabled")]
    else: assert "group_requests" not in hand["jobs"][0]
    assert hand["figure_created"] is False and hand["host_started"] is False
    assert all(hashlib.sha256((out/k).read_bytes()).hexdigest()==v for k,v in hand["derived_sha256"].items())

@pytest.mark.parametrize("opts,mode,extra", [
    ({"group_curves":"require"},"replicate_ci",{}),
    ({"map_group_curves":"require"},"operando",{}), ({"position_group_curves":"require"},"operando",{}),
    ({"typo_group_curves":"require"},"operando",{}), ({"group_curves":"yes"},"operando",{}),
    ({"group_curves":"require","template":"private"},"operando",{}),
    ({"group_curves":"require","curve_styles":[{"line_style":3}]},"operando",{}),
    ({"group_curves":"require","colors":["red","green","blue"]},"operando",{}),
    ({},"operando",{"group_curves":"require"}),
    ({"group_curves":"require"},"operando",{"series_styles":{"Reference":{"line_style":3}}}),
])
def test_unfulfillable_or_unbound_scope_never_publishes(tmp_path,opts,mode,extra):
    st,out=prepare(tmp_path,opts,mode,extra)
    assert st["status"]=="failed" and not out.exists()

def test_optional_group_preserves_native_y_error_and_records_non_group(tmp_path):
    st,out=prepare(tmp_path,{"group_curves":"auto"},"replicate_ci")
    assert st["status"]=="succeeded"
    panel=read(out/"request.json")["figures"][0]["panels"][0]
    assert panel["curves"][0]["yerr"]=="HalfCI" and panel["group_curves"]=="auto"
    _,_=curve_table(out/panel["source"],panel)
    assert line_group_spec(panel,panel["column_map"],None) is None
    assert read(out/"handoff.json")["jobs"][0]["group_requests"][0]["status"]=="ineligible_independent"
