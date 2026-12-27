# SPDX-License-Identifier: MIT
"""A graph title or logical alias must not erase the selected peak signal's saved correction state."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

from openpyxl import Workbook
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_analysis import analyze
from origin_native import table
from peak_window_integrals import _corrected_heading
from scientific_ppt import main


@pytest.mark.parametrize("name", [
    "Baseline-corrected intensity (a.u.)", "Blank‑subtracted height (mAU)", "Signal: BASELINE SUBTRACTED (V)",
    "强度 [基线已校正] (a.u.)","已扣除空白强度 (mAU)", "基线校正后强度 (a.u.)",
])
def test_completed_state(name):
    assert _corrected_heading(name)


@pytest.mark.parametrize("name", [
    None, "Raw height (mAU)", "Intensity not baseline-corrected (a.u.)", "Signal [not yet blank-subtracted]",
    "non-baseline-corrected signal", "Phase-corrected intensity (a.u.)", "Uncorrected detector signal",
    "未经基线校正的强度", "基线扣除前强度", "Reference baseline (a.u.)",
])
def test_no_prior_correction_inferred_from_negations_or_unrelated_processing(name):
    assert not _corrected_heading(name)


def config(path, fmt, selected, how, *, mode="nmr", alias="trace"):
    h=["Shift (ppm)","Raw intensity (a.u.)","Baseline-corrected intensity (a.u.)","Measured blank (a.u.)"]
    rows=[]
    for x,net,bg in reversed([(0,0,.5),(1,6,.5),(2,0,.5),(3,0,1),(4,0,2),(5,12,2),(6,0,2)]):
        rows.append([x,net+bg,net,bg])
    source=path/("signal."+fmt)
    names=["x",alias,"bg"]
    if fmt=="xlsx":
        wb=Workbook();ws=wb.active;ws.title="Run";ws.append(["metadata"]);ws.append(h)
        for row in rows:ws.append(row)
        wb.save(source);fields=dict(sheet="Run",header_row=2,rows=[3,9],columns=dict(zip(names,[1,selected,4])))
    else:
        with source.open("w",newline="")as f:
            wr=csv.writer(f);wr.writerow(h);wr.writerows(rows)
        fields=dict(columns=dict(zip(names,[h[0],h[selected-1],h[3]])))
    job=dict(id="Q",source=source.name,mode=mode,x="x",y=alias,axes=["Shift (ppm)","Intensity (a.u.)"],
             regions={"Ref":[0,2],"Target":[4,6]},**fields)
    if mode=="nmr":job.update(standard="Ref",nuclei={"Ref":1,"Target":2},standard_mmol=.1)
    if how:job["baseline"]=how
    if how=="column":job["baseline_column"]="bg"
    cfg=path/"jobs.json";cfg.write_text(json.dumps({"jobs":[job]}))
    return cfg,source,rows


@pytest.mark.parametrize("fmt",["csv","xlsx"])
@pytest.mark.parametrize("how",["column","endpoints"])
@pytest.mark.parametrize("mode",["nmr","chromatogram"])
def test_refuse_source_marked_as_corrected_despite_neutral_display_title(tmp_path,fmt,how,mode):
    cfg,src,_=config(tmp_path,fmt,3,how,mode=mode)
    before=[sha256(f.read_bytes()).digest()for f in (cfg,src)]
    with pytest.raises(ValueError,match="Selected source signal.*Baseline-corrected.*prior"):
        analyze(cfg,tmp_path/"out")
    assert not (tmp_path/"out").exists() and [sha256(f.read_bytes()).digest()for f in (cfg,src)]==before


@pytest.mark.parametrize("selected,how,alias",[(2,"column","trace"),(2,"endpoints","trace"),(3,None,"trace"),
                                              (3,"zero","trace"),(2,"column","Baseline-corrected alias")])
def test_valid_declared_source_and_unchanged_raw_derived_table(tmp_path,selected,how,alias,capsys):
    cfg,src,rows=config(tmp_path,"xlsx",selected,how,alias=alias)
    out=tmp_path/"out";before=[sha256(p.read_bytes()).hexdigest()for p in (cfg,src)]
    main(["--request","按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin",
          "--source",str(cfg),"--execute","--output",str(out),"--brief"])
    assert json.loads(capsys.readouterr().out)["status"]=="succeeded"
    r=json.loads((out/"analysis.json").read_bytes())["q"]
    assert [sha256(p.read_bytes()).hexdigest()for p in (cfg,src)]==before and r["source_sha256"]==before[1]
    assert r["results"]["integrals"]=={"Ref":6,"Target":12} and r["results"]["amount_mmol"]=={"Ref":.1,"Target":.1}
    assert r["results"]["integration"]["signal_header"]==("Raw intensity (a.u.)" if selected==2 else "Baseline-corrected intensity (a.u.)")
    trace,bars=json.loads((out/"request.json").read_bytes())["figures"][0]["panels"]
    assert (trace["source"],bars["drawing"]["categories"],bars["curves"][0]["kind"])==("Q.csv",["Ref","Target"],"column")
    names,values=table(out/trace["source"],trace);assert names==["X",alias] and values.tolist()==[[row[0],row[selected-1]] for row in rows]
    _,v=table(out/bars["source"],bars);assert v.tolist()==[[1,.1],[2,.1]]
