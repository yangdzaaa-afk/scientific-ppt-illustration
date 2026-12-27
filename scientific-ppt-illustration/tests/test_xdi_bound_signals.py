# SPDX-License-Identifier: MIT
"""XDI original signal selection is explicit and independent of physical column order."""
from pathlib import Path
from hashlib import sha256
import sys
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request
from route_support import xanes_report_parameters
from origin_spectra import raw_xanes_report_with_table

def fixture(p,unit="keV",intervene=None):
    e=np.arange(8950.,9020.,.25);u=.03+1/(1+np.exp(-(e-8980)/2));f=.02+.7/(1+np.exp(-(e-8986)/2))
    tracks={"energy": e/(1000 if unit=="keV" else 1), "ifluor":125+f, "itrans":1e4/np.exp(u),
            "mufluor":f,"i0":np.full(len(e),1e4),"mutrans":u*.8}
    header=["# XDI/1.0 test/1","# Element.symbol: Cu","# Element.edge: K","# Mono.d_spacing: 3.1355"]
    for i,name in enumerate(tracks,1):
        units=unit if name=="energy" else "counts" if name in ("ifluor","itrans","i0") else ""
        header.append(f"# Column.{i}: {name} {units}".rstrip())
    header+=["# ///","# Column.6: not_metadata","#----","# "+" ".join(tracks)]
    text="\n".join(header+[" ".join(repr(float(x)) for x in row) for row in zip(*tracks.values(),strict=True)])+"\n"
    p.write_text(intervene(text) if intervene else text);return tracks

def run(p,clause="使用透射 ln(i0/itrans)"):
    req="只核对这份 XDI 的 XANES 吸收边，"+clause+"，给我分析报告。"
    a=run_request(req,sources=[p])
    return a,a.get("artifacts",{}).get("result_1",{}).get("metadata",{}).get("report")

@pytest.mark.parametrize("unit",["keV","eV"])
@pytest.mark.parametrize("clause,mode,indices,center",[("使用透射 ln(i0/itrans)","ln(i0/itrans)",[5,3],8980),
    ("直接读取 mutrans 列","mutrans",[6],8980),("读取 mufluor 列","mufluor",[4],8986)])
def test_source_projection(tmp_path,unit,clause,mode,indices,center):
    p=tmp_path/"s.xdi";tracks=fixture(p,unit)
    digest=sha256(p.read_bytes()).hexdigest()
    result,r=run(p,clause);assert result["status"]=="succeeded" and r["edge_eV"]==pytest.approx(center,abs=.1)
    b=r["xdi_binding"];assert b["selected_columns"]==indices and b["source_energy_unit"]==unit and b["source_sha256"]==digest
    assert b["transform"]==(mode if len(indices)==2 else "as_recorded:"+mode)
    _,t=raw_xanes_report_with_table(p,expected_sha256=digest,xdi_mode=mode);np.testing.assert_array_equal(t["columns"][0],tracks["energy"])
    np.testing.assert_allclose(t["columns"][1],np.log(tracks["i0"]/tracks["itrans"]) if len(indices)==2 else tracks[mode])
    assert sha256(p.read_bytes()).hexdigest()==digest

@pytest.mark.parametrize("change,detail",[(lambda s:s.replace("energy keV","energy"),"explicit eV or keV"),
    (lambda s:s.replace("itrans counts","itrans mA").replace("i0 counts","i0 MA"),"units differ"),
    (lambda s:s.replace("counts","seconds"),"unrecognized"),
    (lambda s:s.replace("itrans counts","itrans nA"),"units differ"),
    (lambda s:s.replace("# Column.3: itrans counts","# Column.3: i0 counts"),"unique"),
    (lambda s:s.replace("# energy ifluor","# energy mutrans"),"labels disagree"),
    (lambda s:s.replace("10000.0","0.0"),"Nonpositive"),
    (lambda s:s+"# embedded second scan\n","columns"),
    (lambda s:s.replace("energy keV","angle deg"),"Column.1"),
    (lambda s:s.replace("#----","# Column.5: i0 nA\n#----").replace("# ///","# ///"),None)])
def test_contradictions_never_guess(tmp_path,change,detail):
    p=tmp_path/"s.xdi";fixture(p,intervene=change)
    r,report=run(p)
    if detail is None: # a user comment before the separator is not acquisition metadata
        assert r["status"]=="succeeded" and report;return
    assert r["status"]=="failed" and report is None
    assert detail.casefold() in str(r["nodes"]).casefold()

def test_missing_ambiguous_or_contradictory_choice(tmp_path):
    p=tmp_path/"s.xdi";fixture(p)
    for clause in ["","不使用透射 ln(i0/itrans)","读取 mufluor 列，读取 mutrans 列","使用透射 ln(i0/itrans)，横轴单位为eV","使用透射 ln(i0/itrans)，第二列为吸收信号"]:
        r,data=run(p,clause);assert r["status"]!="succeeded" and data is None
    with pytest.raises(ValueError,match="changed"):raw_xanes_report_with_table(p,expected_sha256="0"*64,xdi_mode="mutrans")
    p2=tmp_path/"s.csv";p2.write_text("Energy (eV),Absorption\n1,1\n2,2\n3,3\n4,4\n5,5")
    assert run(p2,"")[1] is None  # an explicit XDI request never silently binds a CSV

def test_undeclared_monitors_remain_archived_array_ratio_not_absolute_absorption(tmp_path):
    p=tmp_path/"s.xdi";fixture(p,intervene=lambda s:s.replace(" counts",""))
    _,r=run(p);b=r["xdi_binding"];assert b["monitor_unit_status"]=="both_unreported"
    assert "units were not reported" in b["quantity_scope"] and "No detector-gain" in b["quantity_scope"]
    assert run(p,"")[1] is None

@pytest.mark.parametrize("field,original,conflict",[("Element.symbol","Cu","Fe"),("Element.edge","K","L3")])
def test_conflicting_scientific_identity_never_assumes_last_declared_value(tmp_path,field,original,conflict):
    p=tmp_path/"s.xdi";head=f"# {field}: {original}"
    fixture(p,intervene=lambda s:s.replace(head,head+"\n"+f"# {field}: {conflict}"))
    state,report=run(p);assert state["status"]=="failed" and report is None
    assert f"Conflicting XDI {field.lower()}" in str(state["nodes"])
    fixture(p,intervene=lambda s:s.replace(head,head+"\n"+head).replace("# ///","# ///\n"+f"# {field}: {conflict}"))
    assert run(p)[1]["xdi_binding"]["metadata"][field.lower()]==original

def test_explicit_named_signal_binds_attached_xdi_without_repeating_suffix(tmp_path):
    p=tmp_path/"s.xdi";fixture(p,intervene=lambda s:s.replace("XDI/1.0 ","XDI/1.0.0 "))
    state=run_request("只核对这份 XANES 的吸收边，使用透射 ln(i0/itrans)，给我分析报告。",sources=[p])
    assert state["status"]=="succeeded"
    r=state["artifacts"]["result_1"]["metadata"]["report"]
    assert r["xdi_binding"]["format"]=="XDI/1.0.0" and r["xdi_binding"]["selected_columns"]==[5,3]
