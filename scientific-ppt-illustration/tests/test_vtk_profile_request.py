# SPDX-License-Identifier: MIT
import json
from hashlib import sha256
from pathlib import Path
import sys

from pptx import Presentation
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import main, plan_request, run_request
from task_router import route
from vtk_profile_request import requested

Q = "按多物理场配置，沿指定线段采样并计算积分，输出可编辑的 PPT 曲线，不启动 Origin。"

def fixture(root, vector=False):
    import numpy as np
    import pyvista as pv
    src=root/"field.vti";cfg=root/"jobs.json"
    grid=pv.ImageData(dimensions=(3,2,2));x=grid.points[:,0]
    grid.point_data["field"]=np.column_stack((x+1,4*x,np.full_like(x,-7))) if vector else x*3+2
    grid.save(src)
    j=dict(mode="profile",id="Trace",format="vtk",source=src.name,field="field",line=[[2,0,0],[0,0,0]] if vector else [[0,0,0],[2,0,0]],
           axes=["Distance (m)","Tangential field (V/m)" if vector else "Potential (V)"],segments=4)
    cfg.write_text(json.dumps({"jobs":[j]}));return cfg,src

@pytest.mark.parametrize("vector,assembler",[(False,[]),(True,["--assemble"])])
def test_explicit_no_origin_uses_bound_existing_delivery(tmp_path,capsys,vector,assembler,monkeypatch):
    import origin_figures
    monkeypatch.setattr(origin_figures,"build",lambda *args,**kw:pytest.fail("no Origin route is allowed"))
    cfg,src=fixture(tmp_path,vector);saved=[sha256(f.read_bytes()).hexdigest() for f in (cfg,src)];out=tmp_path/"bundle"
    plan=plan_request(Q,sources=[cfg])
    assert plan["sources"]==list(map(str,(cfg,src))) and not plan.get("source_role_issue")
    assert plan["route"]["route"]=="field_panels" and "host_free_vtk_profile" in plan["route"]["matched_triggers"]
    main(["--brief","--execute",*assembler,"--request",Q,"--source",str(cfg),"--output",str(out)])
    r=json.loads(capsys.readouterr().out);assert r["status"]=="succeeded" and not r["result"]["metadata"]["host_started"]
    chart=Presentation(out/"figures.pptx").slides[0].shapes[0].chart
    assert list(chart.series[0].values)==pytest.approx([-3,-2.5,-2,-1.5,-1] if vector else [2,3.5,5,6.5,8])
    report=json.loads((out/"panels/fields.json").read_bytes())["trace"]["results"]
    assert report["integral"]==pytest.approx(-4 if vector else 10)
    assert saved==[sha256(f.read_bytes()).hexdigest() for f in (cfg,src)]

@pytest.mark.parametrize("ending",["；再修改坐标范围","；另导出 PDF","，不启动 Origin","；启动 Origin 修改原工程","；覆盖原始网格"])
def test_do_not_discard_an_unbound_clause(tmp_path,ending):
    cfg,_=fixture(tmp_path);out=tmp_path/"new"
    q=Q.rstrip("。")+ending;assert requested(q).get("issue")
    assert run_request(q,sources=[cfg],destination=out,assemble=True)["status"]!="succeeded" and not out.exists()

def test_nonmatching_jobs_and_host_switch_do_not_smuggle_another_action(tmp_path):
    cfg,mesh=fixture(tmp_path);out=tmp_path/"new"
    for extras in ({'allow_host':True},{'operations':{}},{'renderer':'direct'}):
        assert run_request(Q,sources=[cfg],destination=out,**extras)["status"]!="succeeded" and not out.exists()
    for paths in ([mesh],[],[cfg,cfg]):
        assert plan_request(Q,sources=paths).get("source_role_issue")
    j=json.loads(cfg.read_bytes())["jobs"][0]
    for jobs in ([j,j],[{**j,"mode":"surface"}],[{**j,"frames":["unused.vti"]}],[{**j,"source":"absent.vti"}],[{**j,"axes":"XY"}]):
        cfg.write_text(json.dumps({"jobs":jobs}))
        assert plan_request(Q,sources=[cfg]).get("source_role_issue")
        assert run_request(Q,sources=[cfg],destination=out)["status"]!="succeeded" and not out.exists()

def test_positive_origin_job_and_quoted_label_keep_their_original_scope():
    for s in ["按多物理场配置制作三维等值面，不启动 Origin。","在 Origin 中修改曲线样式","为已有 Origin 工程调整曲线颜色","按多物理场配置，沿指定线段采样并计算积分，使用 Origin 绘制 PPT 曲线。"]:
        assert requested(s) is None and "host_free_vtk_profile" not in route(s)["matched_triggers"]
    assert requested('改动 Origin 曲线，图例名为“按多物理场配置；不启动 Origin”') is None

def test_changed_grid_cannot_publish_stale_data(tmp_path,monkeypatch):
    import visual_fields
    cfg,mesh=fixture(tmp_path);out=tmp_path/"new";run=visual_fields.run
    def change_after_numeric_job(*args,**kw):
        run(*args,**kw);mesh.write_bytes(mesh.read_bytes()+b"\n")
    monkeypatch.setattr(visual_fields,"run",change_after_numeric_job)
    result=run_request(Q,sources=[cfg],destination=out)
    assert result["status"]!="succeeded" and not out.exists()
