# SPDX-License-Identifier: MIT
"""User-facing native group per measured CV/LSV panel; no simulated OPJU is published."""
import csv
import os
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock,Mock,patch

import numpy as np
import pytest
from openpyxl import Workbook

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_native import create,origin_text
from polarization_sources import inspect,require_effective
from scientific_ppt import plan_request,run_request

Q="用 Origin 在同一图框绘制三条 CV 曲线，建成一个原生曲线组，保留实测列并输出 OPJU。"
ALL="用 Origin 把三条 CV 曲线画在一张图上，曲线要成组，方便后面一起改颜色。"
GENERIC="用 Origin 绘制 CV 曲线，输出 OPJU。"
MAP="第一列为 X，其余列为 Y。"
H=["E (mV vs Ag/AgCl)","Sample A (mA)","Sample B (mA)","Sample C (mA)"]
R=[[-400,.45,.32,.21],[-100,.25,.12,.01],[50,-.1,-.18,-.27],[-100,-.15,-.2,-.3],[-400,0,.04,.1]]
C=["#0E79AD","#B46633","#542173"]

def save(p,data):p.write_text(json.dumps(data,ensure_ascii=False));return p
def sources(tmp,headers=H,rows=R,panel=None,extra=()):
    p=tmp/"cv.csv"
    with p.open("w",newline="") as f:w=csv.writer(f);w.writerow(headers);w.writerows(rows)
    it={"id":"CV","technique":"CV","source":p.name,"colors":C,**(panel or {})}
    cfg=save(tmp/"figures.json",{"figures":[{"panels":[it,*extra]}]})
    return p,cfg,it

def worksheet_handoff(q,src,dst,mp):
    """Actual run_request→build→configure→create. Record at the licensed GroupPlot boundary."""
    events=[]; op=MagicMock()
    mp.setattr("origin_session.origin_session",lambda:nullcontext(op))
    class Boundary(RuntimeError):pass
    def inspect_prepare(o,item,p,out,opts,preset,*,native_only):
        assert o is op and native_only
        def record(host,graph,spec):
            calls=op.new_sheet.return_value.from_list.call_args_list
            plots=op.new_graph.return_value.__getitem__.return_value.add_plot.call_args_list
            events.append({"group":spec,"axes":item["axes"],"scope":item["group_curves"],
              "columns":[[c.args[0],c.kwargs["lname"],c.kwargs["axis"],c.args[1]] for c in calls],
              "plots":[[c.args[1],c.args[2],c.kwargs["type"],c.kwargs["colyerr"]] for c in plots]})
            raise Boundary("deliberate test stop; native desktop not run")
        with patch("origin_series.native_line_group",record),patch("origin_native.style_graph"),patch("origin_layers.fresh_axes"):
            create(op,p,item,opts,preset)
        raise AssertionError("The requested group never reached the native grouping operation")
    mp.setattr("origin_native.prepare",inspect_prepare)
    state=run_request(q,sources=[src],destination=dst,allow_host=True)
    assert state["status"]=="failed" and not dst.exists() and not state["deliverable_ready"] and len(events)==1
    return events[0]

@pytest.mark.parametrize("raw,req",[(False,Q),(False,ALL),(True,Q+MAP)])
def test_real_route_and_registered_build_bind_actual_columns(tmp_path,monkeypatch,raw,req):
    p,cfg,_=sources(tmp_path)
    src=p if raw else cfg;old=[s.read_bytes() for s in [p,cfg]]
    b=plan_request(req,sources=[src])["source_binding"];g=b["parameters"]["panels"][0]["group"]
    assert b["mode"]=="origin_polarization_group" and g["status"]=="bound_not_created" and g["member_count"]==3
    assert [m["legend"] for m in g["first_members"]]==H[1:]
    res=worksheet_handoff(req,src,tmp_path/"candidate.opju",monkeypatch)
    assert res["scope"]=="require" and res["axes"]==["E (V vs Ag/AgCl)","Current (mA)"]
    assert res["group"]["datasets"]==["PanelData_B","PanelData_C","PanelData_D"]
    if not raw:assert res["group"]["colors"]==C
    assert res["plots"]==[[j,0,"l",-1] for j in (1,2,3)]
    assert [v[1:3] for v in res["columns"]]==[[origin_text("E (V vs Ag/AgCl)"),"X"],*[[origin_text(y),"Y"] for y in H[1:]]]
    data=np.array(R,dtype=float);data[:,0]*=.001
    np.testing.assert_allclose(np.array([v[3] for v in res["columns"]]).T,data,rtol=2e-15)
    assert old==[s.read_bytes() for s in [p,cfg]]

def test_selected_independent_sheet_order_and_aliases_not_excel_column_numbers(tmp_path,monkeypatch):
    f=tmp_path/"scan.xlsx";w=Workbook();w.active.title="NotSelected";xx=[];ys=[]
    for name,unit,unit_x,current in [("B","V",[-.75,-.25,.1],[-.6,.7,.9]),("A","mV",[-525,-25,225,-25],[-.7,-.1,.2,.02])]:
        sheet=w.create_sheet(name);sheet.append(["Metadata","I (mA)",f"E ({unit} vs SCE)","SD (mA)"])
        for i,(x,y) in enumerate(zip(unit_x,current,strict=True)):sheet.append([i,y,x,1+i])
        xx.append([x*(.001 if unit=="mV" else 1) for x in unit_x]);ys.append(current)
    w.save(f);w.close();before=f.read_bytes();cfg=save(tmp_path/"spec.json",{"figures":[{"panels":[{
        "id":"panel","technique":"LSV","source":f.name,"colors":C[:2],"curves":[{"sheet":s,"x":2,"y":1,"name":s} for s in ("B","A")]}]}]})
    q="用 Origin 绘制两条 LSV 曲线，建成一个原生曲线组。"
    proof=inspect(cfg,request=q)["panels"][0];m=proof["native_line_group"]["members"]
    assert [(c["legend"],c["source_y"],c["dataset"],c["rows"]) for c in m]==[("B","I (mA)","PanelData_B",3),("A","I (mA)","PanelData_D",4)]
    out=worksheet_handoff(q,cfg,tmp_path/"lsv.opju",monkeypatch)
    assert out["group"]=={"datasets":["PanelData_B","PanelData_D"],"colors":C[:2]} and out["plots"]==[[1,0,"l",-1],[3,2,"l",-1]]
    for j,v in enumerate([xx[0],ys[0],xx[1],ys[1]]):np.testing.assert_allclose(out["columns"][j][3],v,rtol=2e-15)
    assert before==f.read_bytes()

@pytest.mark.parametrize("opts,extra,req,cols,target",[
    ({"series":["B","A","C"]},[],Q,H,"result.opju"),({"colors":["blue","red"]},[],Q,H,"result.opju"),
    ({"group_curves":"off"},[],Q,H,"result.opju"),({"kind":"scatter"},[],Q,H,"result.opju"),
    ({"drawing":{"x":1}},[],Q,H,"result.opju"),({"curve_styles":[{},{"line_style":2},{}]},[],Q,H,"result.opju"),
    ({"curves":[{"x":0,"y":1},{"x":0,"y":2,"yerr":3}]},[],Q,H,"result.opju"),
    ({},[],Q,[H[0],H[1],"SD (mA)",H[3]],"result.opju"),({},[],Q,[H[0],H[1],H[1],H[3]],"result.opju"),
    ({},[{"id":"other","source":"cv.csv","technique":"LSV"}],Q,H,"result.opju"),
    ({},[],Q.replace("三条","两条"),H,"result.opju"),({},[],Q.replace("建成一个","只把 A 和 B 建成一个"),H,"result.opju"),
    ({},[],Q.replace("建成一个","把 A 和 B 建成一个"),H,"result.opju"),({},[],Q+"不要分组。",H,"result.opju"),
    ({},[],Q+"并嵌入 PPT。",H,"result.opju"),({},[],Q,H,"result-dir"),({},[],Q+"把配色改为 #FF0000。",H,"result.opju"),
    ({"group_curves":"require"},[],GENERIC+"不要分组。",H,"result.opju"),
])
def test_unbound_requests_never_call_host(tmp_path,monkeypatch,opts,extra,req,cols,target):
    p,cfg,_=sources(tmp_path,cols,panel=opts,extra=extra);old=[p.read_bytes(),cfg.read_bytes()]
    host=Mock(side_effect=AssertionError("host forbidden"));monkeypatch.setattr("workflow_actions._origin_build",host)
    dst=tmp_path/target;st=run_request(req,sources=[cfg],destination=dst,allow_host=True)
    assert st["status"]=="needs_input" and not st["deliverable_ready"] and not host.called and not dst.exists()
    assert old==[p.read_bytes(),cfg.read_bytes()]

def test_do_not_guess_first_x_or_retrofit_group_on_generic_or_negated_request(tmp_path):
    p,cfg,it=sources(tmp_path)
    with pytest.raises(ValueError,match="第一列"):inspect(p,request=Q)
    for req in [GENERIC,GENERIC+"不要分组。"]:
        assert "native_line_group" not in inspect(cfg,request=req)["panels"][0]
    state=run_request(Q,sources=[cfg],destination=tmp_path/"blocked.opju",allow_host=False)
    assert state["status"]=="needs_input" and not (tmp_path/"blocked.opju").exists()

def test_changed_members_and_order_fail_recheck(tmp_path):
    p,cfg,it=sources(tmp_path,panel={"curves":[{"x":0,"y":j,"name":H[j]} for j in (1,2,3)]})
    checked=inspect(cfg,request=Q);axes=checked["panels"][0]["axes"]
    with pytest.raises(ValueError,match="dropped"):require_effective(cfg,checked,[{**it,"axes":axes}])
    swapped={**it,"axes":axes,"group_curves":"require","curves":list(reversed(it["curves"]))}
    with pytest.raises(ValueError,match="order"):require_effective(cfg,checked,[swapped])


def test_changed_effective_palette_fails_source_recheck(tmp_path):
    _,cfg,it=sources(tmp_path);checked=inspect(cfg,request=Q)
    assert checked["panels"][0]["native_line_group"]["requested_colors"]==C
    panel={**it,"axes":checked["panels"][0]["axes"],"group_curves":"require","colors":C[::-1]}
    with pytest.raises(ValueError,match="changed"):require_effective(cfg,checked,[panel])

def test_reopened_worksheet_names_and_linked_legend_rechecked(tmp_path):
    from polarization_group import verify_saved
    p,cfg,it=sources(tmp_path);group=inspect(cfg,request=Q)["panels"][0]["native_line_group"]
    op=MagicMock();g=MagicMock();sheet=op.find_sheet.return_value;sheet.get_labels.return_value=H
    op.lt_float.return_value=1;label=g[0].label.return_value;linked=[rf"\l({i}) %({i})" for i in range(1,4)]
    label.text="\n".join(linked)
    panel={**it,"xy_plots":[{"index":i} for i in range(3)],
           "native_line_group":{"colors":C,"datasets":[m["dataset"] for m in group["members"]]}}
    verify_saved(op,g,panel,group)
    label.text="\n".join(reversed(linked))
    with pytest.raises(ValueError,match="legend"):verify_saved(op,g,panel,group)
    label.text="\n".join(linked);sheet.get_labels.return_value=[H[0],H[2],H[1],H[3]]
    with pytest.raises(ValueError,match="worksheet"):verify_saved(op,g,panel,group)

@pytest.mark.skipif(sys.platform!="win32" or os.environ.get("SPI_TEST_PRIVATE_ORIGIN")!="1",
                    reason="opt-in private Windows OriginPro CV group reopen")
def test_real_origin_reopen_measured_cv_group(tmp_path):
    from origin_native import reopen,verify_table
    from origin_series import native_line_group
    from origin_session import origin_session
    src,cfg,item=sources(tmp_path);original=src.read_bytes();dst=tmp_path/"cv-group.opju"
    state=run_request(Q,sources=[cfg],destination=dst,allow_host=True)
    assert state["status"]=="succeeded" and dst.is_file()
    with origin_session() as op:
        graph=reopen(op,dst,None)
        native_line_group(op,graph,{"datasets":["PanelData_B","PanelData_C","PanelData_D"],"colors":C},verify=True)
        recorded=verify_table(op,src,item,return_values=True)
        want=np.asarray(R,dtype=float);want[:,0]*=.001
        np.testing.assert_allclose(recorded,want,rtol=2e-15)
        assert op.find_sheet("w","[PanelData]1").get_labels("L")[1:]==H[1:]
    assert src.read_bytes()==original
