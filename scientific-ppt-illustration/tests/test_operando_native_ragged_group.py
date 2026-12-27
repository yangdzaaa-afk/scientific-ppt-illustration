# SPDX-License-Identifier: MIT
"""Independent operando acquisitions keep native XY bindings when requesting a line group."""
import csv, json, sys
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_native import table
from origin_series import line_group_spec
from scientific_ppt import run_request

Q = "按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
X = [[5,4,2,1,0], [5,4.5,4,3,2,1,0]]
Y = [[.1,.4,.8,.2,.1], [.3,.6,.8,1.2,.7,.5,.3]]
NAMES = ["Oxide, reference","TiO₂ film"]
COLORS = ["#8c4c32","#4c637e"]


def prepare(root, **options):
    files = []
    for i,(x,y) in enumerate(zip(X,Y)):
        path = root / f"channel{i}.csv"
        with path.open("w",newline="") as f:
            w=csv.writer(f);w.writerow(["Coordinate","Signal"]);w.writerows(zip(x,y))
        files.append(path.name)
    job={"mode":"operando","id":"Scan","sources":files,"series":NAMES,
         "x":"Coordinate","y":"Signal","axes":["Shift (cm⁻¹)","Signal (a.u.)"],
         "conditions":[.42,.68],"condition_axis":"Potential (V)","colors":COLORS,
         "bands":[{"name":"Band","range":[0,5]}],"baseline":"endpoints","sigma":.025}
    cfg=root/"jobs.json";cfg.write_text(json.dumps({"jobs":[job|options]}))
    pins={p:sha256(p.read_bytes()).hexdigest() for p in [cfg,*(root/f for f in files)]}
    out=root/"derived"
    state=run_request(Q,sources=[cfg],destination=out)
    assert all(sha256(p.read_bytes()).hexdigest()==h for p,h in pins.items())
    return state,out


@pytest.mark.parametrize("mode",["require","auto","off",None])
def test_independent_xy_keeps_its_own_acquisition_grid_and_error_panel(tmp_path,mode):
    state,out=prepare(tmp_path,**({"group_curves":mode} if mode else {}))
    assert state["status"]=="succeeded"
    def read(f):return json.loads((out/f).read_bytes())
    raw,area,pos=read("request.json")["figures"][0]["panels"]
    h,v=table(out/raw["source"],raw)
    assert h==["x0",NAMES[0],"x1",NAMES[1]] and raw["reverse_x"] and raw["legend"]=="auto"
    for i,b in enumerate(raw["column_map"]):
        assert v[:b["rows"],b["x"]].tolist()==X[i]
        assert v[:b["rows"],b["y"]].tolist()==Y[i]
        assert b["yerr"]==-1 and np.isnan(v[b["rows"]:,b["x"]]).all()
    target=mode in ("require","auto")
    assert raw.get("drawing")== (None if target else {"groups":[0,1]})
    assert line_group_spec(raw,raw["column_map"],raw["colors"])==(
        {"datasets":["PanelData_B","PanelData_D"],"colors":[c.upper() for c in COLORS]} if target else None)
    hand=read("handoff.json"); orders=hand["jobs"][0].get("group_requests",[])
    assert orders==([{"panel":"Scan","mode":mode,"status":"requested_not_created" if target else "disabled"}] if mode else [])
    assert not hand["host_started"] and not hand["figure_created"]
    assert "group_curves" not in pos and "group_curves" not in area
    _,av=table(out/area["source"],area);m,=area["column_map"]
    assert av[:,m["x"]].tolist()==[.42,.68] and area["axes"][0]=="Potential (V)"
    entries=read("analysis.json")["scan"]["results"]["bands"]["Band"]
    assert av[:,m["y"]].tolist()==[b["signed_area"] for b in entries]
    assert av[:,m["yerr"]].tolist()==[b["area_se"] for b in entries]


@pytest.mark.parametrize("extra", [{"area_group_curves":"require"},{"position_group_curves":"require"},
                                    {"drawing":{"fills":[0]}},{"template":"author_template"},
                                    {"curve_styles":[{"line_style":3},{}]}])
def test_require_still_refuses_extra_drawing_style_or_non_line_panel(tmp_path,extra):
    state,out=prepare(tmp_path,group_curves="require",**extra)
    assert state["status"]=="failed" and not out.exists()
