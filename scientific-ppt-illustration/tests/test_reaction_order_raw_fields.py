# SPDX-License-Identifier: MIT
"""The apparent reaction order is fitted to two independent, once-logged source readings."""
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_analysis import analyze, derive
from origin_native import table

JOB = dict(id="Order", mode="reaction_order", concentration="c", rate="r")
C = np.array([5., 2., 11., 3., 7., 3.])
R = 2.3*C**1.4


@pytest.mark.parametrize("field", ["c","r"])
@pytest.mark.parametrize("head", ["ln(c / mM)", "ln [r]", "log₁₀(rate)", "log₂(c)",
                                  "log_{10}(R)", "log10 concentration", "ln_rate"])
def test_explicit_source_transform_cannot_be_hidden_by_alias(field,head):
    mapping = {"c":"Concentration (mM)", "r":"Rate (mM/s)", field:head}
    with pytest.raises(ValueError, match="already denotes a logarithm"):
        derive(dict(JOB, columns=mapping),["c","r"],np.column_stack([C,R]))


def test_no_test_for_raw_values_by_magnitude_or_log_substring():
    for raw_c in ["Catalyst loading (mM)", "Catalog A", "Logbook value (mM)", "Concentration at log-spaced settings"]:
        job = dict(JOB,columns={"c":raw_c,"r":"Rate (s⁻¹)"})
        graphs,info=derive(job,["c","r"],np.column_stack((C,R)))
        assert info["slope"]==pytest.approx(1.4) and info["n"]==6
        expected=np.column_stack((np.log(C),np.log(R),math.log(2.3)+1.4*np.sort(np.log(C)),np.sort(np.log(C))))
        np.testing.assert_allclose(graphs[0][2],expected)
    with pytest.raises(ValueError,match="separate"):
        derive(dict(JOB,rate="c"),["c","r"],np.column_stack((C,R)))


@pytest.mark.parametrize("kind", ["csv","xlsx"])
def test_read_physical_headers_not_fake_alias_and_preserve_original(tmp_path,kind):
    path=tmp_path/("signals."+kind);headers=["ln(response)","Concentration","Original rate"]
    rows=list(zip(np.log(R),C,R))
    if kind=="xlsx":
        book=Workbook();book.active.title="Log";sheet=book.create_sheet("Run")
        sheet.append(["Headers follow"]);sheet.append(headers)
        for row in rows:sheet.append(row)
        book.save(path);book.close()
        j=dict(JOB,source=path.name,sheet="Run",header_row=2,rows=[3,8],columns={"c":2,"r":3})
        wrong=dict(j,columns={"c":2,"r":1})
    else:
        with path.open("w",newline="") as out:w=csv.writer(out);w.writerow(headers);w.writerows(rows)
        j=dict(JOB,source=path.name,columns={"c":"Concentration","r":"Original rate"})
        wrong=dict(j,columns={"c":"Concentration","r":"ln(response)"})
    original=path.read_bytes();cfg=tmp_path/"jobs.json"
    cfg.write_text(json.dumps({"jobs":[j]}));out=tmp_path/"ordinary"
    analyze(cfg,out);rep=json.loads((out/"analysis.json").read_text())["order"]
    assert rep["input"]==j and rep["results"]["slope"]==pytest.approx(1.4)
    panel=json.loads((out/"request.json").read_text())["figures"][0]["panels"][0]
    h,a=table(out/panel["source"],panel)
    assert h==["X","Observed","Reference","OLS"]
    np.testing.assert_allclose(a,np.column_stack((np.log(C),np.log(R),np.sort(np.log(C)),math.log(2.3)+1.4*np.sort(np.log(C)))))
    for name,bad in [("bad",wrong),("later",dict(wrong,id="Other"))]:
        cfg.write_text(json.dumps({"jobs":[j,bad] if name=="later" else [bad]}))
        with pytest.raises(ValueError,match="ln\\(response\\)"):analyze(cfg,tmp_path/name)
        assert not (tmp_path/name).exists()
    if kind=="xlsx":
        wrong.pop("header_row")
        cfg.write_text(json.dumps({"jobs":[wrong]}))
        with pytest.raises(ValueError,match="header_row"):analyze(cfg,tmp_path/"unverified")
    assert path.read_bytes()==original
