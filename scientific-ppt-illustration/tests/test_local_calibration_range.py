# SPDX-License-Identifier: MIT
"""Per-window calibration, invariant to X and detector offsets and ordinary unit changes."""
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0, str(SCRIPTS))
from origin_analysis import derive
from origin_native import table


def run(x, y, responses=None):
    job = {"mode":"calibration","x":"Time","y":"Signal","axes":["Measured time","Detector signal"]}
    if responses is not None:
        job["responses"] = responses
    return derive(job, ["Time","Signal"], np.column_stack([x,y]))


@pytest.mark.parametrize("origin,step", [(0.,.125),(1.e14,.125),(1700000000.,2.**-20),(0.,2.**-60)])
@pytest.mark.parametrize("y0,m", [(3.,2.),(942.,-7.),(2.**45,.25)])
def test_exact_standards_large_offsets_and_negative_slopes(origin,step,y0,m):
    ticks = np.array([8.,0.,4.,12.,2.,4.])
    x = origin+ticks*step
    y = y0+m*ticks
    plots, fit = run(x,y,{k:y0+t*m for k,t in {"begin":0,"end":12,"middle":4,"before":-.25,"past":13}.items()})
    assert fit["slope"] == pytest.approx(m/step,rel=3e-15)
    assert fit["slope_se"] == pytest.approx(0,abs=abs(m/step)*1e-15)
    assert fit["r_squared"] == pytest.approx(1,abs=2e-15)
    assert fit["residual_sd"] == pytest.approx(0,abs=abs(m)*1e-14)
    assert fit["inverse"]["before"] == fit["inverse"]["past"] == {"x":None,"outside_calibration":True}
    for k,t in {"begin":0,"end":12,"middle":4}.items():
        assert fit["inverse"][k]["x"] == origin+t*step
    _,hs,rows,p = plots[0]
    np.testing.assert_array_equal(rows[:,hs.index("X")],x)
    np.testing.assert_array_equal(rows[:,hs.index("Observed")],y)
    np.testing.assert_array_equal(rows[:,hs.index("Reference")],np.sort(x))
    assert np.abs(rows[:,hs.index("OLS")] - y[np.argsort(x,kind="stable")]).max() <= abs(m)*1e-14
    assert p["curves"] == [{"x":"X","y":"Observed","kind":"scatter"},{"x":"Reference","y":"OLS","kind":"line"}]


@pytest.mark.parametrize("v", [True,False,"1",None,np.nan,np.inf])
def test_not_a_numeric_detector_response(v):
    with pytest.raises(ValueError):
        run([1.,2.,3.],[5.,3.,1.],{"in":v})


def test_valid_zero_slope_forward_only_and_outside_weak_slope_not_extrapolated():
    x=[0,1,2,3,4]
    _,fit=run(x,[2,4,1,4,2])
    assert fit["slope"]==0 and fit["r_squared"]==pytest.approx(0)
    with pytest.raises(ValueError,match="nonzero slope"):
        run(x,[2,4,1,4,2],{"in":3})
    _,fit=run(x,[2,4,1,4,2.2],{"central":2.64,"outside":6})
    assert fit["slope_ci_includes_zero"]
    assert not fit["inverse"]["central"]["outside_calibration"]
    assert fit["inverse"]["outside"]=={"x":None,"outside_calibration":True}


def test_true_entry_at_absolute_clock_and_raw_native_columns(tmp_path):
    # Every source tick is exactly representable as a binary64 value.
    x0=1700000000.; step=2.**-20;ticks=[0,8,3,15,4,3,12]
    f=tmp_path/"ticks.tsv"
    with f.open("w",newline="") as fp:
        w=csv.writer(fp,delimiter="\t");w.writerow(["UTC sec","Readout"])
        w.writerows((format(x0+t*step,".25f"),5+t/2) for t in ticks)
    pin=hashlib.sha256(f.read_bytes()).hexdigest()
    j=dict(mode="calibration",id="Ref",x="UTC sec",y="Readout",source=f.name,
           axes=["Acquisition time (s)","Readout (mV)"],responses={"mid":8,"before":4.5,"after":13})
    def execute(jobs,out):
        cfg=tmp_path/"jobs.json";cfg.write_text(json.dumps({"jobs":jobs}))
        cmd=[sys.executable,str(SCRIPTS/"scientific_ppt.py"),"--request","按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin",
             "--source",str(cfg),"--output",str(out),"--execute","--brief"]
        return json.loads(subprocess.run(cmd,capture_output=True,text=True).stdout)
    dest=tmp_path/"ready";assert execute([j],dest)["status"]=="succeeded"
    req=json.loads((dest/"request.json").read_text());p=req["figures"][0]["panels"][0]
    hs,rows=table(dest/p["source"],p);assert hs==["X","Observed","Reference","OLS"]
    assert [(v["source_columns"],v["rows"]) for v in p["column_map"]]==[([0,1],7),([3,2],7)]
    np.testing.assert_array_equal(rows[:,0],[x0+t*step for t in ticks])
    np.testing.assert_array_equal(rows[:,2],[x0+t*step for t in sorted(ticks)])
    np.testing.assert_allclose(rows[:,3],[5+t/2 for t in sorted(ticks)],atol=5e-15,rtol=0)
    hand=json.loads((dest/"handoff.json").read_text());mini=hand["jobs"][0]["calibration"]
    assert mini["outside_calibration"]==2 and mini["sample_responses"]==3
    assert not hand["host_started"] and not hand["figure_created"] and hand["source_sha256"][f.name]==pin
    blocked=tmp_path/"blocked"
    assert execute([j,j|{"id":"Other","responses":{"not_numeric":True}}],blocked)["status"]=="failed"
    assert not blocked.exists() and hashlib.sha256(f.read_bytes()).hexdigest()==pin
