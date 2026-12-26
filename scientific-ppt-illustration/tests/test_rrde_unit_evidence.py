# SPDX-License-Identifier: MIT
"""Synthetic total currents; these tests do not certify an experimental ORR model."""
import csv
import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_analysis import derive
from scientific_ppt import plan_request, run_request

JOB = dict(id="Cell", mode="rrde", source="cell.csv", x="E", disk="D", ring="R",
           axes=["Potential (V vs RHE)", "n"], collection=.25)
REQ = "按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
DATA = np.array([[.2,-1,.1],[.3,-1.237,.243],[.4,-2,0]])


def run(tmp, raw=("D","R"), units=None, *, config=None, data=DATA, alias=False):
    src, cfg, out = tmp/"cell.csv", tmp/"jobs.json", tmp/"derived"
    with src.open("w", newline="", encoding="utf-8") as f:
        writer=csv.writer(f); writer.writerow(["E",*raw]);writer.writerows(data)
    j = JOB | ({"columns":{"E":"E","D":raw[0],"R":raw[1]}} if alias else {"disk":raw[0],"ring":raw[1]})
    cfg.write_text(json.dumps({"jobs":[j | (units or {})],**(config or {})},ensure_ascii=False),encoding="utf-8")
    hashes = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (cfg,src)}
    receipt=run_request(REQ,sources=[cfg],destination=out)
    assert plan_request(REQ,sources=[cfg])["route"]["route"]=="analysis_jobs_prepare"
    assert hashes=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (cfg,src)}
    if receipt['status']!='succeeded':
        assert not out.exists()
        return receipt['status'], json.dumps(receipt,ensure_ascii=False)
    handoff=json.loads((out/"handoff.json").read_text())
    assert handoff["source_sha256"]==hashes and not handoff["host_started"] and not handoff["figure_created"]
    info=json.loads((out/"analysis.json").read_text())['cell']['results']
    for fname,field in [('Cell.csv','n'),('Cell_peroxide.csv','peroxide_pct')]:
        with (out/fname).open() as f:
            vals=list(csv.reader(f))[1:]
        np.testing.assert_allclose([[float(v[0]),float(v[1])] for v in vals],np.column_stack((data[:,0],info[field])))
    return receipt["status"],info


@pytest.mark.parametrize("raw,decl,cfg,alias",[
    (("D","R"),{"disk_unit":"mA","ring_unit":"μA"},{},False),
    (("A","B"),{"disk_unit":"mA","ring_unit":"µA"},{},False),
    (("Disk (mA)","Ring [µA]"),{},{},True),
    (("D_mA","R/uA"),{},{},False),
    (("D","R [µA]"),{"disk_unit":"mA"},{},False),
])
def test_mixed_channels_and_independent_rational_oracle(tmp_path,raw,decl,cfg,alias):
    status,r=run(tmp_path,raw,decl,config=cfg,alias=alias)
    assert status=="succeeded"
    for i,(d,h) in enumerate([(1000,Fraction(1,10)),(1237,Fraction(243,1000)),(2000,0)]):
        q=4*h
        assert r["n"][i]==pytest.approx(float(Fraction(4*d)/(d+q)))
        assert r["peroxide_pct"][i]==pytest.approx(float(Fraction(200*q)/(d+q)))
    assert r["current_contract"]["units"]=={"disk":"mA","ring":"µA"}


@pytest.mark.parametrize('decl,cfg',[
    ({"current_unit":"A"},{}),({},{"current_unit":"A"}),
    ({"same_current_unit":True},{}),({"disk_unit":"A","same_current_unit":True},{}),
    ({"disk_unit":"A","ring_unit":"A"},{"current_unit":"A"})
])
def test_known_common_scale_is_sufficient(tmp_path,decl,cfg):
    amp=DATA*np.array([1,1e-3,1e-6]);status,r=run(tmp_path,units=decl,config=cfg,data=amp)
    assert status=='succeeded' and r['n'][0]==pytest.approx(10000/2501)
    assert r['peroxide_pct'][0]==pytest.approx(200/2501)
    unit = None if decl=={"same_current_unit":True} else "A"
    assert r['current_contract']['units']=={'disk':unit,'ring':unit}


@pytest.mark.parametrize('raw,units,config,reason',[
    (('D','R'),{},{},'disk_unit, ring_unit'),
    (('D (mA)','R'),{},{},'ring_unit'),
    (('D','R'),{'ring_unit':'uA'},{},'disk_unit'),
    (('D (mA)','R [µA]'),{'current_unit':'mA'},{},'conflict'),
    (('D (mA)','R [µA]'),{'same_current_unit':True},{},'conflict'),
    (('D','R'),{'current_unit':'mA'},{'current_unit':'A'},'conflict'),
    (('D (mA cm⁻²)','R [µA]'),{'current_unit':'mA'},{},'total-current'),
    (('D (mA)','R/N [µA]'),{},{},'before collection correction'),
    (('D (V)','R [µA]'),{'disk_unit':'mA'},{},'total-current'),
    (('D (mA)','R (%)'),{'ring_unit':'µA'},{},'total-current'),
    (('D (mA)','R (ma)'),{'ring_unit':'µA'},{},'total-current'),
    (('D (mA)','R (pA)'),{},{},'total current'),
    (('D','R'),{'current_unit':'mA/cm²'},{},'total current'),
    (('D','R'),{'current_unit':'mA','collection':True},{},'fraction'),
    (('D','R'),{'current_unit':'mA','collection':1.5},{},'fraction'),
    (('D','R'),{'current_unit':'mA','current_sign':'guess'},{},'current_sign'),
    (('D','R'),{'same_current_unit':'true'},{},'boolean'),
])
def test_missing_conflict_and_invalid_declarations_return_actionable_input(tmp_path,raw,units,config,reason):
    status,r=run(tmp_path,raw,units,config=config,alias=True)
    assert status=='needs_input' and reason in r


def test_polarity_is_checked_and_not_a_fit_parameter(tmp_path):
    rev=DATA*np.array([1,-1,-1])
    status,r=run(tmp_path,units={"disk_unit":"mA","ring_unit":"µA"},data=rev)
    assert status=="failed" and "current_sign" in r and "row 0" in r
    for sign,data in (('disk_positive_ring_negative',rev),('magnitudes',np.abs(DATA))):
        j=JOB|{'current_sign':sign,'disk_unit':'mA','ring_unit':'µA'}
        _,r=derive(j,['E','D','R'],data)
        assert r['n'][0]==pytest.approx(10000/2501)
        bad=data.copy();bad[1,2]=-bad[1,2]
        with pytest.raises(ValueError,match='row 1'):derive(j,['E','D','R'],bad)


def test_xlsx_positional_alias_is_not_unit_provenance():
    j=JOB|{"source":"sheet.xlsx","columns":{"E":1,"Disk_mA":2,"Ring_uA":3},"disk":"Disk_mA","ring":"Ring_uA"}
    with pytest.raises(ValueError,match="disk_unit, ring_unit"):derive(j,["E","Disk_mA","Ring_uA"],DATA)
    _,r=derive(j|{'disk_unit':'mA','ring_unit':'µA'},["E","Disk_mA","Ring_uA"],DATA)
    assert r["current_contract"]["evidence"]=={'disk':['disk_unit'],'ring':['ring_unit']}


def test_unrelated_dimensions_do_not_supply_units_and_zero_denominator_not_imputed():
    j=JOB|{'axes':['Potential (V vs RHE)','Disk (mA) and ring (µA)']}
    with pytest.raises(ValueError,match="disk_unit, ring_unit"):derive(j,['E','D','R'],DATA)
    with pytest.raises(ValueError,match="Positive finite"):derive(j|{'current_unit':'mA'},['E','D','R'],np.array([[.1,-1,0],[.2,0,0]]))


def test_equivalent_analysis_only_request_with_postfix_boundary(tmp_path, monkeypatch):
    request = "根据该任务配置仅进行数据分析，输出报告和派生表，不启动 Origin"
    monkeypatch.setitem(globals(), "REQ", request)
    status, results = run(tmp_path, ("Disk [mA]", "Ring (μA)"), alias=True)
    assert status == "succeeded"
    assert results["current_contract"]["units"] == {"disk": "mA", "ring": "µA"}
    assert results["n"][0] == pytest.approx(10000/2501)
    from analysis_handoff import intent
    assert intent(request + "，再修改曲线颜色") is False
