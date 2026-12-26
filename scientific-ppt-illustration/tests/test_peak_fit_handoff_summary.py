# SPDX-License-Identifier: MIT
"""Portable peak plots must not discard existing fit diagnostics or imply separation."""
import csv
from hashlib import sha256
import json
from math import exp, isclose, log, pi, sqrt
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import _brief_result, run_request

Q="按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
def g(x,c):
    return sqrt(4*log(2)/pi)*exp(-4*log(2)*((x-c)/1.4)**2)/1.4

def case(folder, modes):
    f=folder/"s.csv"
    rows=[]
    with f.open("w",newline="") as s:
        w=csv.writer(s);w.writerow(["E","signal","B","hi","lo"])
        for i in range(101):
            x=(5365-i)/10; base=2+.07*(x-531.5)
            rows.append([x,base+40*g(x,531.5)+40*g(x,531.501),base,.2,.002])
        w.writerows(rows)
    jobs=[]
    for i,m in enumerate(modes):
        peaks=[dict(name=n,area=[0,40,100],center=c,fwhm=1.4)
               for n,c in [("A",531.5),("B",531.5 if m=="same" else 531.501)]]
        if m=="warning":
            peaks.append(dict(name="Null",area=0,center=[528,529,530],fwhm=1.4))
        jobs.append(dict(id=f"Fit{i}",mode="peaks",source=f.name,x="E",y="signal",
                     axes=["Binding energy (eV)","Intensity"],residual_axis="Residual",reverse_x=True,
                     model="gaussian",baseline="column",baseline_column="B",sigma_column="lo" if m=="low" else "hi",peaks=peaks))
    cfg=folder/"jobs.json";cfg.write_text(json.dumps({"jobs":jobs}))
    return cfg,f,rows

def read(p): return json.loads(p.read_bytes())
def h(p):return sha256(p.read_bytes()).hexdigest()


def test_two_noise_assumptions_same_rank_not_the_same_evidence(tmp_path):
    cfg,f,rows=case(tmp_path,["high","low","warning"]);pins=list(map(h,(cfg,f)));dst=tmp_path/"out"
    state=run_request(Q,sources=[cfg],destination=dst);assert state["status"]=="succeeded"
    a,r,req=[read(dst/n) for n in ("analysis.json","handoff.json","request.json")]
    summary=r["peak_fit_summary"]; jobs=summary["jobs"]
    assert summary["job_count"]==3 and summary["warning_count"]==1 and summary["practical_separation"]=="not_assessed"
    assert jobs==_brief_result(state)["result"]["metadata"]["report"]["peak_fit_summary"]["jobs"]
    for i,row in enumerate(jobs):
        assert row["job"]==f"Fit{i}"
        d=a[row["job"].lower()]["results"]
        assert row["sampled_area_rank"]==row["free_area_directions"]==2
        assert row["optimizer_free"]==d["free"] and row["optimizer_rank"]==d["rank"]
        assert row.get("warning")==d.get("warning")
        assert "scaled_design_smin_over_smax" not in row
        assert 5.9e-4<d["area_identifiability"]["scaled_design_smin_over_smax"]<6.0e-4
    assert jobs[2]["optimizer_rank"]==2 and jobs[2]["optimizer_free"]==3 and "Rank-deficient" in jobs[2]["warning"]
    assert not any("warning" in j for j in jobs[:2])
    # Actual input columns and an *explicit hypothetical* area contrast,
    # not a fit confidence interval, chemical assignment, or an ingest threshold.
    costs=[sum((32*(g(row[0],531.5)-g(row[0],531.501))/row[k])**2
               for row in rows) for k in (3,4)]
    assert .17<costs[0]<.18 and 1718<costs[1]<1719
    for fig in req["figures"]:
        for p in fig["panels"]:
            assert p["reverse_x"] and p["axes"][0]=="Binding energy (eV)"
            with (dst/p["source"]).open(newline="") as s: derived=list(csv.DictReader(s))
            assert len(derived)==len(rows)
            for raw,source in zip(derived,rows,strict=True):
                x,y,b,*_=source
                assert float(raw["X"])==x
                expected={"Observed":y,"Fit":y,"Baseline":b,"Peak A":b+40*g(x,531.5),"Peak B":b+40*g(x,531.501),
                          "Peak Null":b,"Observed - fit":0.,"Zero":0.}
                for curve in p["curves"]:assert isclose(float(raw[curve["y"]]),expected[curve["y"]],abs_tol=1e-8)
    assert [h(cfg),h(f)]==pins and r["host_started"] is False and r["figure_created"] is False


def test_batch_warning_last_survives_real_brief_without_exporting_every_fit(tmp_path):
    cfg,f,_=case(tmp_path,["high"]*6+["warning"]*6);dst=tmp_path/"bundle"
    state=run_request(Q,sources=[cfg],destination=dst);assert state['status']=='succeeded'
    full=read(dst/'handoff.json')['peak_fit_summary']
    brief=_brief_result(state)['result']['metadata']['report']['peak_fit_summary']
    assert len(full['jobs'])==12 and len(brief['jobs'])==4 and all(j.get('warning') for j in brief['jobs'])
    assert brief['additional_jobs']==8 and brief['warning_count']==6 and brief['additional_warnings']==2
    assert [j['job'] for j in brief['jobs']]==['Fit6','Fit7','Fit8','Fit9']
    assert full==state['artifacts']['result_1']['metadata']['report']['peak_fit_summary']
    assert len(json.dumps(brief,ensure_ascii=False))<1500


def test_identical_final_job_still_denies_entire_package(tmp_path):
    cfg,f,_=case(tmp_path,["low","same"]);dst=tmp_path/"nothing"
    st=run_request(Q,sources=[cfg],destination=dst)
    assert st['status']=='failed' and 'sampled area rank 1/2' in str(st['nodes']) and not dst.exists()
