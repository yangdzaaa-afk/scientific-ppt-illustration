# SPDX-License-Identifier: MIT
"""Declared chromatographic/NMR windows and baselines; scattered samples are not inferred peaks."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

SCRIPTS=Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from origin_analysis import derive
from origin_native import table


def profile():
    x=np.array([0,.25,.5,.75,1,1.5,2,2.35,2.5,2.9,3.4,6,6.5])
    peak=np.maximum(0.,6*(1-np.abs(x-1.5)))
    return x,peak


def window_fit(x,signal,blank,**opts):
    names=["Time (min)","Signal (mAU)","Blank (mAU)"]
    j=dict(mode="chromatogram",x=names[0],y=names[1],axes=names[:2],regions={"Peak":[.5,2.5]})|opts
    data=np.column_stack((x,signal,blank))
    plots,r=derive(j,names,data.copy())
    np.testing.assert_array_equal(plots[0][2],data[:,:2])
    return plots,r


@pytest.mark.parametrize("direction",[1,-1])
@pytest.mark.parametrize("polarity",[-1,1])
def test_declared_linear_and_independent_curved_blanks(direction,polarity):
    x,z=profile();x=x[::direction];z=polarity*z[::direction]
    for baseline,blank in (("endpoints",4+2*x),("column",4+x*x)):
        extra={"baseline_column":"Blank (mAU)"} if baseline=="column" else {}
        _,r=window_fit(x,blank+z,blank,baseline=baseline,**extra)
        assert r["integrals"]["Peak"]==pytest.approx(6*polarity)
        e=r["integration"]["regions"]["Peak"]
        assert e["observations"]==7 and e["interior_observations"]==5 and e["status"]=="sampled"
        np.testing.assert_allclose(e["baseline_at_bounds"],[4+(.5**2 if extra else 1),4+(2.5**2 if extra else 5)])
        assert e["raw_area"]-e["baseline_area"]==pytest.approx(6*polarity)
    _,legacy=window_fit(x,4+2*x+z,z)
    assert legacy["integrals"]["Peak"]==pytest.approx(14+6*polarity)
    assert legacy["integration"]["baseline"]=="provided_corrected"


def test_known_large_offset_and_cut_edges():
    x,z=profile();shift=float(2**37)
    _,r=window_fit(x,shift+2*x+z,0*x,baseline="endpoints",regions={"A":[.625,2.375]})
    # Endpoints are symmetric on the linear limbs, both .75 above the true
    # full-window baseline. Local chord, not automatic whole-trace deblending.
    assert r["integrals"]["A"]==pytest.approx(.5*1.75*(6-.75),abs=2e-5)
    assert r["integration"]["regions"]["A"]["boundary_rows"]==[[3,4],[8,9]]


def test_empty_gap_has_interpolated_value_only_and_nmr_no_quant_bars():
    x=np.array([0,1,2,3,7,8,9,10.]);y=np.array([0,1,3,2,6,0,0,0.])
    j=dict(mode="nmr",x="ppm",y="signal",regions={"Std":[1,2],"Unknown":[4,5]},
           standard="Std",nuclei={"Std":1,"Unknown":1},standard_mmol=1)
    plots,r=derive(j,["ppm","signal"],np.column_stack([x[::-1],y[::-1]]))
    assert r["integrals"]=={"Std":2.0,"Unknown":None}
    e=r["integration"]["regions"]["Unknown"]
    assert e["status"]=="interpolation_only" and e["piecewise_linear_area"]==3.5
    assert e["measured_row_span"]==[] and e["boundary_rows"]==[[5,4],[5,4]]
    assert r["quantitation_status"]=="withheld_insufficient_measurements"
    assert "amount_mmol" not in r and len(plots)==1 and plots[0][3]["reverse_x"]
    assert e["largest_source_step"]==4


@pytest.mark.parametrize("change",[
    {"baseline":"fit"},{"baseline":"column"},{"baseline_column":"Blank (mAU)"},
    {"baseline":"column","baseline_column":"Time (min)"},{"baseline":"column","baseline_column":"Signal (mAU)"},
    {"baseline":"endpoints","smoothing":"auto"},{"baseline":"endpoints","axes":["Time (s)","Signal (mAU)"]},
    {"baseline":"endpoints","axes":["Time (min)","Baseline-corrected signal (mAU)"]},
])
def test_reject_unbound_operations(change):
    x,y=profile()
    with pytest.raises(ValueError):window_fit(x,y,y,**change)


def test_actual_entry_selects_physical_blank_and_preserves_raw_worksheet(tmp_path):
    from openpyxl import Workbook
    src=tmp_path/"run.xlsx";w=Workbook();s=w.active;s.title="UV";w.create_sheet("other")
    s.append(["not a reading"]);s.append(["QC","Blank (mAU)","Time (min)","Signal (mAU)"])
    x,z=profile();blank=4+x*x
    for t,b,v in zip(x,blank,z):s.append([True,b,t,b+v])
    w.save(src);w.close();before=hashlib.sha256(src.read_bytes()).hexdigest()
    j=dict(id="LC",mode="chromatogram",source=src.name,sheet="UV",rows=[3,len(x)+2],header_row=2,
           columns={"T":3,"Z":4,"BG":2},x="T",y="Z",axes=["Retention (min)","Signal (mAU)"],
           regions={"Target":[.5,2.5],"Gap":[4,5]},baseline="column",baseline_column="BG")
    def run(jobs,d):
        cfg=tmp_path/"jobs.json";cfg.write_text(json.dumps({"jobs":jobs}))
        cp=subprocess.run([sys.executable,str(SCRIPTS/"scientific_ppt.py"),"--request","按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin",
                           "--source",str(cfg),"--execute","--output",str(d),"--brief"],capture_output=True,text=True)
        return json.loads(cp.stdout)
    d=tmp_path/"out";assert run([j],d)["status"]=="succeeded"
    result=json.loads((d/"analysis.json").read_text())["lc"];r=result["results"]
    assert result["source_sha256"]==before and result["input"]==j and r["integrals"]["Target"]==pytest.approx(6) and r["integrals"]["Gap"] is None
    assert r["integration"]["baseline_header"]=="Blank (mAU)"
    hand=json.loads((d/"handoff.json").read_text())
    assert not hand["host_started"] and not hand["figure_created"] and hand["jobs"][0]["peak_windows"]["insufficiently_sampled"]==1
    p=json.loads((d/"request.json").read_text())["figures"][0]["panels"][0]
    _,arr=table(d/p["source"],p);np.testing.assert_allclose(arr,np.column_stack((x,blank+z)));assert p["column_map"][0]["source_columns"]==[0,1]
    bad=tmp_path/"bad";assert run([j,j|{"id":"Other","baseline_column":"Z"}],bad)["status"]=="failed" and not bad.exists()
    assert hashlib.sha256(src.read_bytes()).hexdigest()==before


@pytest.mark.parametrize("where,blocked",[("B",True),("D",True),("A",False)])
def test_projected_workbook_percent_scale_never_hidden_by_alias(tmp_path,where,blocked):
    from openpyxl import Workbook
    from origin_analysis import analyze
    f=tmp_path/"chosen.xlsx";wb=Workbook();w=wb.active;w.title="UV"
    w.append(["QC","Blank (mV)","Time (s)","Detector (mV)"])
    for i,b,s in [(0,1,0),(1,2,4),(2,3,0)]:w.append([True,b,i,b+s])
    w[where+"3"].number_format="0.00%";wb.save(f);wb.close()
    j=dict(id="LC",mode="chromatogram",source=f.name,sheet="UV",header_row=1,rows=[2,4],columns={"b":2,"x":3,"z":4},
           x="x",y="z",axes=["Time (s)","Detector (mV)"],baseline="column",baseline_column="b",regions={"A":[0,2]})
    cfg=tmp_path/"jobs.json";cfg.write_text(json.dumps({"jobs":[j]}));out=tmp_path/"out"
    if blocked:
        with pytest.raises(ValueError,match="percent"):analyze(cfg,out)
        assert not out.exists()
    else:
        analyze(cfg,out)
        assert json.loads((out/"analysis.json").read_text())["lc"]["results"]["integrals"]=={"A":4}
