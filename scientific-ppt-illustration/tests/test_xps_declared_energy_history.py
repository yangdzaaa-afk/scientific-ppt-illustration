# SPDX-License-Identifier: MIT
"""Distinguish the source energy frame, actual intensity columns, references and native output."""
import json,sys
from pathlib import Path
from unittest.mock import MagicMock
import numpy as np
import pytest
from openpyxl import Workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request,main
from origin_native import create
from origin_analysis import analyze

Q="请只执行这份 XPS 实测峰位对比配置，输出报告和派生表，不启动 Origin。"
CORRECTED=Q.replace("输出报告","保留已校正的结合能，不重复校正，输出报告")
E=np.array([286.2,286,285.8,285.6,285.4,285.2,285,284.8,284.6,284.4,284.2,284.])
A=[0,1,2,3,5,8,14,24,13,5,2,1];B=[1,3,9,30,14,5,2,1,1,0,0,0];SD=[.3,.5,.7,.8,1.,1.3,2.4,1.6,1.,.8,.5,.3]
def fixture(tmp,header="Charge-corrected binding energy (eV)",ha="Foil A (counts)",hb="Foil B (counts)",opt=None,extra=None,select=4,order=False):
    w=Workbook();w.active.title="Preview";s=w.create_sheet("Acquisition");s.append(["Synthetic records: no chemical states asserted"])
    s.append(["Raw binding energy (eV)",header,ha,hb,"Foil B SD (counts)","QC"])
    data=list(zip(E,A,B,SD,strict=True))
    for e,a,b,sd in data[::-1] if order else data:s.append([round(e+.4,2),e,a,b,sd,True])
    f=tmp/"scans.xlsx";w.save(f);w.close()
    opts={"compare_to":"A","include_spectra":True,"intensity_axis":"Detector (counts)",**(opt or {})}
    j={"id":"Survey","mode":"peak_track","technique":"XPS","source":f.name,"sheet":"Acquisition","header_row":2,"rows":[3,14],
       "columns":{"Energy":2,"A":3,"B":select},"x":"Energy","series":["A","B"],"conditions":[0,10],"window":[284.2,286.0],
       "axes":["Time (min)","Binding energy (eV)"],"xps_energy":opts,"spectra_group_curves":"require",**(extra or {})}
    cfg=tmp/"jobs.json";cfg.write_text(json.dumps({"jobs":[j]},ensure_ascii=False));return f,cfg,j

@pytest.mark.parametrize("order",[False,True])
@pytest.mark.parametrize("header,basis",[
 ("Charge-corrected binding energy (eV); ref C 1s = 284.8 eV","source_header"),
 ("已荷电校正的结合能 (eV)；参比 C 1s = 284.8 eV","source_header"),
 ("Reported binding energy (eV)","job.xps_energy.source_state")])
def test_corrected_frame_is_read_once_and_the_exact_same_columns_are_handed_off(tmp_path,capsys,order,header,basis):
    opt={"source_reference_label":"C 1s","source_reference_eV":284.8,"expected_series_headers":{"A":"Foil A (counts)","B":"Foil B (counts)"}}
    if basis.startswith("job"):opt["source_state"]="already_corrected"
    src,cfg,j=fixture(tmp_path,header,opt=opt,order=order);pins=[v.read_bytes() for v in (src,cfg)];out=tmp_path/"prepared"
    main(["--request",CORRECTED,"--source",str(cfg),"--execute","--brief","--output",str(out)])
    assert json.loads(capsys.readouterr().out)["status"]=="succeeded"
    r=json.loads((out/"analysis.json").read_text())["survey"]["results"];c=r["xps_comparison"]
    assert c["source_state_evidence"][basis]=="already_corrected" and c["offsets_eV"]=={"A":0,"B":0}
    assert c["source_reference_label"]=="C 1s" and c["source_reference_eV"]==284.8
    for k,idx,expected,letter in [("A",7,284.8,"C"),("B",3,285.6,"D")]:
        pk=c["peaks"][k];n=len(E)-1-idx if order else idx
        assert r[k]==pk["source_energy_eV"]==pk["reported_energy_eV"]==expected
        assert "raw_energy_eV" not in pk and pk["input_data_row"]==n+1
        assert pk["source_cells"]=={"sheet":"Acquisition","energy":"B"+str(3+n),"intensity":letter+str(3+n)}
    assert c["peaks"]["B"]["delta_vs_reference_series_eV"]==pytest.approx(.8)
    trend,spectra=json.loads((out/"request.json").read_text())["figures"][0]["panels"]
    assert spectra["group_curves"]=="require" and spectra["reverse_x"]
    op=MagicMock();op.new_graph.side_effect=RuntimeError("test boundary after actual worksheet writes")
    with pytest.raises(RuntimeError,match="test boundary"):create(op,out/spectra["source"],spectra,{}, {})
    writes=op.new_sheet.return_value.from_list.call_args_list
    assert [(w.kwargs['axis'],w.kwargs['lname']) for w in writes]==[('X','BE'),('Y','A'),('X','BE'),('Y','B')]
    for w,col in zip(writes,[E,A,E,B]):
        np.testing.assert_array_equal(w.args[1],col[::-1] if order else col)
    np.testing.assert_array_equal(np.loadtxt(out/trend['source'],delimiter=',',skiprows=1),[[0,284.8],[10,285.6]])
    hand=json.loads((out/"handoff.json").read_text());assert not hand["figure_created"] and not hand["host_started"] and hand["jobs"][0]["xps_comparison"]["source_state"]=="already_corrected"
    assert pins==[v.read_bytes() for v in (src,cfg)]

@pytest.mark.parametrize("head,opts,extra",[
 ("Charge-corrected binding energy (eV)",{"offset_eV":.2,"window_basis":"source"},{}),
 ("Charge-corrected binding energy (eV)",{"offsets_eV":{"A":0,"B":-.4},"window_basis":"reported"},{}),
 ("Reported binding energy (eV)",{"offset_eV":-.4,"window_basis":"source"},{"already_charge_corrected":True}),
 ("Raw binding energy (eV)",{"source_state":"already_corrected"},{}),
 ("已校正结合能 (eV)",{"source_state":"raw"},{}),
 ("Binding energy (eV)",{},{"already_charge_corrected":"true"}),
 ("Binding energy (eV)",{"source_state":"maybe corrected"},{}),
 ("Calibrated binding energy (eV); ref C 1s = 284.8 eV",{"source_reference_label":"Au 4f"},{}),
 ("Calibrated binding energy (eV); ref C 1s = 284.8 eV",{"source_reference_eV":285.},{}),
 ("Corrected kinetic energy (eV)",{"source_state":"already_corrected"},{}),
 ("Corrected binding energy (keV)",{},{}),
 ("Reported binding energy (eV)",{},{"source_reference_labels":{"A":"Au","B":"Ag"}})])
def test_no_doubled_shifts_reset_frame_or_different_references(tmp_path,head,opts,extra):
    src,cfg,_=fixture(tmp_path,head,opt=opts,extra=extra);before=src.read_bytes();out=tmp_path/"none"
    assert run_request(Q,sources=[cfg],destination=out)["status"]=="needs_input" and not out.exists()
    with pytest.raises(ValueError):analyze(cfg,out)
    assert not out.exists() and src.read_bytes()==before

@pytest.mark.parametrize("hb",["Foil B SD (counts)","Series_B_SEM (counts)","B (counts) standard deviation","Foil B error (counts)","Foil B σ (counts)","B 标准误 (counts)","Detector residual (counts)","Corrected binding energy (eV)"])
def test_error_or_alternate_coordinate_not_a_measurement_even_without_overlay(tmp_path,hb):
    src,cfg,j=fixture(tmp_path,hb=hb);j["xps_energy"]={"compare_to":"A"};j.pop("spectra_group_curves");cfg.write_text(json.dumps({"jobs":[j]}))
    out=tmp_path/"none";assert run_request(Q,sources=[cfg],destination=out)["status"]=="needs_input" and not out.exists()

@pytest.mark.parametrize("case",["different_labels","different_values","missing","conflicting_expected_header","missing_expected_series"])
def test_bind_each_actual_header_and_do_not_guess_normalization_across_samples(tmp_path,case):
    ha="A (counts); ref C 1s = 284.8 eV";hb={"different_labels":"B (counts); ref Au 4f = 284.8 eV","different_values":"B (counts); ref C 1s = 285.0 eV"}.get(case,"B (counts)")
    opt={}
    if "expected" in case:ha,hb="A (counts)","B (counts)";opt["expected_series_headers"]={"A":hb,"B":ha} if case=="conflicting_expected_header" else {"A":ha}
    _,cfg,_=fixture(tmp_path,ha=ha,hb=hb,opt=opt);out=tmp_path/"none"
    assert run_request(Q,sources=[cfg],destination=out)["status"]=="needs_input" and not out.exists()

def test_matching_series_reference_and_selenium_not_standard_error(tmp_path):
    ha="Se 3d standard foil (counts); ref C 1s = 284.8 eV";hb="Annealed Se (counts); ref C 1s = 284.8 eV"
    _,cfg,_=fixture(tmp_path,ha=ha,hb=hb);out=tmp_path/"ok";assert run_request(Q,sources=[cfg],destination=out)["status"]=="succeeded"
    c=json.loads((out/"analysis.json").read_text())['survey']['results']['xps_comparison']
    assert c['source_reference_label']=='C 1s' and c['source_reference_eV']==284.8 and len(c['series_reference_evidence'])==2

def test_authorised_raw_offset_once_global_correction_refused(tmp_path):
    f,cfg,j=fixture(tmp_path,extra={"columns":{"Energy":1,"A":3,"B":4},"window":[284.6,286.4]},opt={"offset_eV":-.4,"window_basis":"source","source_state":"raw","source_reference_eV":284.8})
    out=tmp_path/'ok';assert run_request(Q,sources=[cfg],destination=out)['status']=='succeeded'
    c=json.loads((out/'analysis.json').read_text())['survey']['results']['xps_comparison']
    assert c['source_state']=='raw' and c['peaks']['A']['source_energy_eV']==285.2 and c['peaks']['A']['reported_energy_eV']==pytest.approx(284.8)
    assert c['peaks']['B']['source_cells']['energy'].startswith('A')
    for i,req in enumerate([Q.replace("输出报告","不重复校正，输出报告"),CORRECTED]):
        bad=tmp_path/f'n{i}';assert run_request(req,sources=[cfg],destination=bad)['status']=='needs_input' and not bad.exists()
    cfg.write_text(json.dumps({'jobs':[j],'already_charge_corrected':True}));bad=tmp_path/'global'
    assert run_request(Q,sources=[cfg],destination=bad)['status']=='needs_input' and not bad.exists()
