# SPDX-License-Identifier: MIT
"""Keep nominated calculated card IDs, not constituent elements, in native+PPT flows."""
import hashlib
from pathlib import Path
import sys
from unittest.mock import patch
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from route_support import _xrd_request_spec, raw_spectra_plan, xrd_peak_figure_parameters
from scientific_ppt import plan_request, run_request
from xrd_library import select
from xrd_pipeline import run

Q = ("从 XRD 原始数据自动寻峰，按内置参考卡片标注候选晶面，"
     "候选物相为 CuO，使用 Cu Kα 双线，生成 Origin 工程")
PPT = Q.replace("生成 Origin 工程","做成可编辑 PPT")
def fixture(tmp_path):
    p=tmp_path/"unknown.csv"
    p.write_text("2theta (deg),Counts\n20,1\n21,1\n22,5\n23,1\n24,1\n25,1\n",encoding="utf8")
    return p

def ids(names):
    rows,missing=select({"phases":names})
    assert not missing
    return [r["id"] for r in rows]

@pytest.mark.parametrize("material", ["CuO", "SnO2", "FeS2", "COD-1000055", "六硼化镧", "TiO2"])
def test_exact_id_formula_alias_and_same_formula_polymorphs_not_element_search(material,tmp_path):
    p=fixture(tmp_path);q=Q.replace("CuO",material);expected=ids([material])
    assert _xrd_request_spec(q)["phases"]==expected
    for text in (q,PPT.replace("CuO",material)):
        assert xrd_peak_figure_parameters(text,native="Origin" in text)["phases"] == expected
    args=raw_spectra_plan(q,[p],"origin_spectra")
    assert args["phases"]==expected and not args.get("composition") and not args.get("sample_elements")
    b=plan_request(q,sources=[p])["source_binding"]
    assert b["source_sha256"]==hashlib.sha256(p.read_bytes()).hexdigest()
    assert b["missing_inputs"]==["allow_host"] and b["parameters"]["candidate_only"]
    assert b["parameters"]["radiation_components_angstrom"]==[(1.54056,1.0),(1.54439,0.5)]
    assert [r["id"] for r in b["parameters"]["candidate_cards"]] == expected
    assert all(r["kind"]=="simulation" and len(r["cif_sha256"])==64 and r["source"] for r in b["parameters"]["candidate_cards"])
    if material=="CuO":
        assert not set(expected)&set(ids(["Cu","Cu2O"]))


@pytest.mark.parametrize("request_text,why", [
    (Q.replace("CuO","LaB7"),"未知"), (Q.replace("CuO","COD-9999999"),"未知"),
    (Q.replace("CuO","CuO、LaB7"),"未知"),
    (Q.replace("内置参考卡片","ICDD PDF#04-0783"),"商业"),
    (Q.replace("内置参考卡片","JCPDS 卡号 04-0783"),"商业"),
    (Q.replace("生成 Origin 工程","嵌入新建 PPT，返回 Origin 编辑"),"OPJU"),
    (Q.replace("按内置参考卡片标注候选晶面","拟合并定量全部物相"),"未绑定"),
    (Q.replace("CuO，使用","CuO，样品是 Cu2O，使用"),"一处"),
    (Q.replace("，使用 Cu Kα 双线",""),"辐射"),
])
def test_invalid_partial_or_extra_request_does_not_reach_origin(request_text,why,tmp_path):
    src=fixture(tmp_path);out=tmp_path/"new.opju"
    with patch("xrd_pipeline.run") as native:
        state=run_request(request_text,sources=[src],destination=out,allow_host=True)
        assert state["status"]=="needs_input" and not out.exists()
        assert why in str(state["action_registry"]["missing_parameters"])
        native.assert_not_called()


@pytest.mark.parametrize("query", [Q.replace("候选物相为 CuO","使用内置参考卡 COD-1000055"),
                                  Q.replace("候选物相为 CuO","COD-1000055")])
def test_cod_id_is_not_the_elements_c_and_o(query,tmp_path):
    assert raw_spectra_plan(query,[fixture(tmp_path)],"origin_spectra")["phases"]==["COD-1000055"]


def test_provisional_does_not_authorize_marking_coincidences(tmp_path):
    src=fixture(tmp_path);out=tmp_path/"weak.opju"; phases=ids(["CuO"])
    with (patch("origin_spectra.identify_scan",return_value={"candidates":[{"id":phases[0],"name":"CuO","status":"tentative","score":0.1}]}),
          patch("origin_figures.build") as builder, patch("origin_spectra.edit") as native_edit):
        with pytest.raises(ValueError,match="No supported XRD candidate"):
            run(src,out,phases=phases,candidate_only=True,radiation="CuKa-doublet")
        builder.assert_not_called();native_edit.assert_not_called();assert not out.exists()


def test_recording_adapter_nothing_besides_supported_nominated_cards_reaches_origin(tmp_path):
    # No Origin or PPT is run. Independently force mixed strong/weak/out-of-scope candidates.
    src=fixture(tmp_path);out=tmp_path/"candidate.opju"; cuo=ids(["CuO"])[0]; sio=ids(["Si"])[0];cu=ids(["Cu"])[0]
    injected={"assessment":{"confirmation":"none"},"candidates":[{"id":cuo,"name":"CuO","status":"supported"},
             {"id":sio,"name":"Si","status":"tentative"},{"id":cu,"name":"Cu","status":"supported"}]}
    got=[]
    def edit(base, spec, path):
        assert spec["phases"] == [cuo] and spec["sticks"]["phases"] == [cuo]
        got.append(spec["radiation"])
        return {"labels":[]}
    with (patch("origin_spectra.identify_scan",return_value=injected) as screener,
          patch("origin_figures.build"),patch("xrd_pipeline._single_graph_name",return_value="Graph1"),
          patch("xrd_pipeline._first_dataset",return_value="PanelData_B"),patch("origin_spectra.edit",edit)):
        r=run(src,out,phases=[cuo,sio],candidate_only=True,radiation="CuKa-doublet")
    assert screener.call_args.args[2]["phases"]==[cuo,sio]
    assert got==["CuKa-doublet"] and r["selected_phases"]==[cuo]
    assert r["declared_candidate_ids"]==[cuo,sio] and r["phase_confirmation"]=="none" and r["review_required"]


def test_portable_still_uses_one_bounded_calculated_reference(tmp_path):
    for q in [PPT,PPT.replace("按内置参考卡片","依据预存参考卡"),PPT.replace("按内置参考卡片","")]:
        assert xrd_peak_figure_parameters(q)=={"phases":ids(["CuO"]),"radiation":"CuKa-doublet"}
    for q in [PPT.replace("CuO","LaB7"),PPT.replace("内置参考卡片","ICDD PDF 卡"),PPT+"，再给出物相含量"]:
        assert xrd_peak_figure_parameters(q).get("missing")

def test_doublet_annotation_preserves_evidence_and_does_not_merge_ambiguous_peaks():
    from origin_spectra import _radiation_labels
    refs = [dict(phase="a", phase_name="A", hkl="111", angle=x, wavelength=w, d=2)
            for x, w in [(45, 1.54), (45.2, 1.55)]]
    peaks = [dict(phase="A", hkl="111", angle=x, label="111", height=y, x=x)
             for x, y in [(45, 10), (45.2, 23)]]
    kept, siblings = _radiation_labels(peaks, refs)
    assert kept == peaks[1:] and siblings == [dict(peaks[0], wavelength=1.54, representative_x=45.2)]
    for change in [dict(d=3), dict(phase="b"), dict(wavelength=1.54), dict(wavelength=None)]:
        assert _radiation_labels(peaks, [refs[0], dict(refs[1], **change)]) == (peaks, [])
    for change in [dict(shared=True), dict(composite=True), dict(substrate=True), dict(label="other")]:
        assert not _radiation_labels([peaks[0], dict(peaks[1], **change)], refs)[1]
    assert _radiation_labels(peaks, refs + refs[:1]) == (peaks, [])
