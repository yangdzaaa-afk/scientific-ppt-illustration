# SPDX-License-Identifier: MIT
"""Explicit pointwise mean intervals use the supplied analysis job, never a guessed floor."""
import csv
from hashlib import sha256
import json
from math import sqrt
from pathlib import Path
import statistics
import sys

import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_native import table
from scientific_ppt import main, plan_request, run_request

Q = "只执行这份重复测量分析配置，计算均值和 95% 逐点置信区间，用误差棒表示半宽，不启动 Origin。"
ALT = "按这份分析任务配置，计算重复测量均值及 95% 逐点置信区间，保存报告和绘图请求，不画图。"


def sources(d, levels=(.95,)):
    data = d/"readings.csv"
    data.write_text("E (V vs RHE),A,B,C\n0.8,-.15,-.08,-.10\n0.7,-.20,-.18,-.16\n0.6,-.42,-.40,-.50\n")
    cfg = d/"jobs.json"
    jobs = [dict(id=f"Scan{i}", mode="replicate_ci", source=data.name, x="E (V vs RHE)",
                 replicates=["A","B","C"], axes=["E (V vs RHE)","Current (mA)"], confidence=c)
            for i,c in enumerate(levels)]
    cfg.write_text(json.dumps({"jobs":jobs}))
    return cfg,data


@pytest.mark.parametrize(("text","confidence"),[(Q,.95),(ALT.replace("95","90"),.9)])
def test_entry_binds_then_executes_original_mean_and_native_half_width(tmp_path, text, confidence, capsys, monkeypatch):
    cfg,data=sources(tmp_path,[confidence]);before=[sha256(p.read_bytes()).hexdigest() for p in (cfg,data)]
    with monkeypatch.context() as guard:
        guard.setattr("origin_analysis.analyze",lambda *a,**k: pytest.fail("discovery ran solver"))
        main(["--request",text,"--source",str(cfg),"--brief"])
    brief=json.loads(capsys.readouterr().out);bind=brief["source_binding"]
    assert brief["documents"]==["references/origin-advanced.md"] and bind["state"]=="bound_not_executed"
    assert bind["parameters"]=={"jobs":[{"id":"Scan0","mode":"replicate_ci","pointwise_confidence":confidence}],
                                "tables":["readings.csv"]}
    d=tmp_path/"next";main(["--request",text,"--source",str(cfg),"--brief","--execute","--output",str(d)])
    assert json.loads(capsys.readouterr().out)["status"]=="succeeded"
    info=json.loads((d/"analysis.json").read_text())["scan0"];handoff=json.loads((d/"handoff.json").read_text())
    panel=json.loads((d/"request.json").read_text())["figures"][0]["panels"][0]
    assert info["results"]=={"replicates":3,"df":2,"pointwise_confidence":confidence}
    assert handoff["host_started"] is False and handoff["figure_created"] is False
    assert handoff["source_sha256"]=={cfg.name:before[0],data.name:before[1]}
    assert panel["axes"]==info["input"]["axes"] and panel["curves"][0]["yerr"]=="HalfCI"
    head,values=table(d/panel["source"],panel)
    assert head==["X",f"Mean ({confidence:.3%} CI)","HalfCI"] and panel["column_map"][0]["yerr"]==2
    # Closed form for the symmetric Student-t interval at df=2.
    critical=sqrt(2)*confidence/sqrt(1-confidence**2)
    for saved,row in zip(values.tolist(),list(csv.reader(data.read_text().splitlines()))[1:],strict=True):
        x,*measurements=map(float,row)
        assert saved==pytest.approx([x,statistics.mean(measurements),critical*statistics.stdev(measurements)/sqrt(3)])
    assert before==[sha256(p.read_bytes()).hexdigest() for p in (cfg,data)]


@pytest.mark.parametrize("bad",[
    Q.replace("逐点置信区间","标准差"),Q.replace("逐点置信区间","预测区间"),Q.replace("逐点置信区间","同时置信带"),
    Q.replace("95%","90% 或 95%"),Q.replace("95%","0%"),Q.replace("95%","100%"),Q.replace("计算均值","不要计算均值"),
    Q.replace("不启动 Origin","只保存报告，不启动 Origin"), Q.replace("，不启动 Origin",""),Q.replace("不启动 Origin","再按电位换算为 mV，不启动 Origin"),
])
def test_other_statistics_scope_edits_or_no_analysis_only_boundary(tmp_path,bad):
    cfg,data=sources(tmp_path);out=tmp_path/"no"
    assert run_request(bad,sources=cfg,destination=out)["status"]!="succeeded"
    assert set(tmp_path.iterdir())=={cfg,data}


@pytest.mark.parametrize("kind",["mixed jobs","different levels","missing confidence","wrong level","logical level","missing table"])
def test_explicit_method_and_level_apply_to_all_jobs(tmp_path,kind):
    cfg,data=sources(tmp_path,[.95,.95]);payload=json.loads(cfg.read_text());j=payload["jobs"][1]
    if kind=="mixed jobs": j.update(mode="parity",actual="A",predicted="B",residual_axis="err")
    if kind=="different levels": j.update(confidence=.9)
    if kind=="missing confidence": j.pop("confidence")
    if kind=="wrong level":
        for job in payload["jobs"]:job["confidence"]=.99
    if kind=="logical level": j.update(confidence=True)
    if kind=="missing table":j.update(source="missing.csv")
    cfg.write_text(json.dumps(payload));out=tmp_path/"wrong"
    assert plan_request(Q,sources=cfg)["source_binding"]["state"]!="bound_not_executed"
    assert run_request(Q,sources=cfg,destination=out)["status"]!="succeeded" and not out.exists()
