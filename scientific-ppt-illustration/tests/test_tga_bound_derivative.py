# SPDX-License-Identifier: MIT
"""DTG may plot against temperature while differentiating against measured time."""
import csv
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


def base():
    return dict(id="Thermal",mode="tga",x="T (°C)",mass="Mass (mg)",series=["Mass (mg)","Aux"],
                axes=["Temperature (°C)","Mass (mg)"],titles={"Mass (mg)":"Mass (mg)","Aux":"Other"},
                dtg_axis="Mass-loss rate −dm/dt (µg/min)",dtg={"coordinate":"Time (s)"})


def vals():
    secs=np.array([0.,30.,75.,180.,240.,360.]);minutes=secs/60
    mass=80+.25*minutes**2-minutes
    return ["T (°C)","Time (s)","Mass (mg)","Aux"],np.column_stack([[25.,38.,55.,55.,55.,72.],secs,mass,np.arange(6.)])


def test_isothermal_rows_both_signs_and_units_and_native_plot():
    j=base();names,raw=vals();orig=raw.copy()
    plots,r=derive(j,names,raw)
    assert [p[0] for p in plots]==["_p1","_p2","_dtg"]
    for p in plots:
        np.testing.assert_array_equal(p[2][:,0],raw[:,0])
    np.testing.assert_array_equal(plots[0][2][:,1],raw[:,2])
    np.testing.assert_array_equal(plots[1][2][:,1],raw[:,3])
    # Interior central derivative of a quadratic is exact even at irregular samples.
    t=raw[:,1]/60;target=1000*(1-.5*t)
    target[0]=1000*(1-.25*(t[0]+t[1]));target[-1]=1000*(1-.25*(t[-2]+t[-1]))
    np.testing.assert_allclose(plots[-1][2][:,1],target,rtol=2e-13,atol=3e-11)
    c=r["dtg_conditions"];assert [c["quantity"],c["coordinate_field"],c["display_x_field"]]==["mass_loss","Time (s)","T (°C)"]
    assert c["signed_scale"]==-60000 and c["output_mass_unit"]=="µg" and c["output_coordinate_unit"]=="min"
    np.testing.assert_array_equal(raw,orig)
    rev,rr=derive(j,names,raw[::-1].copy());np.testing.assert_allclose(rev[-1][2][:,1],target[::-1],atol=3e-11)
    assert rr["dtg_conditions"]["coordinate_order"]=="decreasing"


@pytest.mark.parametrize("axis",["dm/dt (mg/s)","DTG (mg/s)","质量变化速率 (mg s⁻¹)"])
def test_mass_change_is_not_positive_mass_loss(axis):
    j=base()|{"dtg_axis":axis};names,raw=vals()
    plots,c=derive(j,names,raw)
    assert c["dtg_conditions"]["quantity"]=="mass_change"
    assert plots[-1][2][1,1]<0 and plots[-1][2][-1,1]>0


@pytest.mark.parametrize("axis,opts",[
    ("−dm/dt (mg/min)",{}),("−dm/dT (mg/min)",{"coordinate":"Time (s)"}),
    ("Mass-loss rate dm/dt (mg/min)",{"coordinate":"Time (s)"}),
    ("−dm/dt (mg/min)",{"quantity":"mass_change","coordinate":"Time (s)"}),
    ("−dm/dt (%/min)",{"coordinate":"Time (s)"}),("DTG (mg/K)",{"coordinate":"Time (s)"}),
    ("d²m/dt² (mg/s²)",{"coordinate":"Time (s)"}),("DTG",{"quantity":"absolute"}),
    ("DTG",{"coordinate":"Time (s)","coordinate_unit":"min"}),("DTG",{"smooth":3}),
    ("DTG",{"coordinate":"Mass (mg)"}),("DTG",{"mass_unit":"g"}),
])
def test_conflict_fails(axis,opts):
    names,raw=vals()
    with pytest.raises(ValueError):derive(base()|{"dtg_axis":axis,"dtg":opts},names,raw)


def test_using_cooling_temperature_as_denominator_not_time():
    names,raw=vals();raw[:,0]=[120,105,93,70,51,45];T=raw[:,0]
    raw[:,2]=60+.001*(T-70)**2
    js=base()|{"dtg_axis":"dm/dT (mg/K)","dtg":{}}
    p,r=derive(js,names,raw)
    np.testing.assert_allclose(p[-1][2][1:-1,1],.002*(T[1:-1]-70),atol=1e-14)
    assert r["dtg_conditions"]["coordinate_order"]=="decreasing"
    raw[2,0]=raw[1,0]
    with pytest.raises(ValueError,match="monotone"):derive(js,names,raw)


def test_real_entry_original_and_xlsx_percent_cache(tmp_path):
    from openpyxl import Workbook
    names=["Temp (°C)","Measured time (min)","Mass (%)"]
    src=tmp_path/"TGA.xlsx";book=Workbook();ws=book.active;ws.title="Measured"
    ws.append(["not a reading"]);ws.append(["QC",names[2],names[1],names[0]])
    tm=np.arange(6.);T=25+10*tm;mass=100-.5*tm**2
    for i,(tt,xx,mm) in enumerate(zip(tm,T,mass),3):
        ws.append([True,mm/100,tt,xx]);ws.cell(i,2).number_format="0.0%"
    book.create_sheet("Not selected");book.save(src);book.close()
    frozen=hashlib.sha256(src.read_bytes()).hexdigest()
    j=dict(id="Thermal",mode="tga",x="Display",mass="Measured",series=["Measured"],
           sheet="Measured",rows=[3,8],header_row=2,columns={"Display":4,"Clock":3,"Measured":2},source=src.name,
           axes=[names[0],names[2]],titles={"Measured":names[2]},dtg_axis="Mass-loss rate −dm/dt (%/min)")
    def go(jobs,dest):
        cfg=tmp_path/"jobs.json";cfg.write_text(json.dumps({"jobs":jobs}))
        cmd=[sys.executable,str(SCRIPTS/"scientific_ppt.py"),"--request","按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin",
             "--source",str(cfg),"--output",str(dest),"--execute","--brief"]
        return json.loads(subprocess.run(cmd,capture_output=True,text=True).stdout)
    refused=tmp_path/"refused";assert go([j],refused)["status"]=="failed" and not refused.exists()
    raw={k:v for k,v in j.items() if k not in ("mass","dtg_axis")}|{"id":"Raw","mode":"stability"}
    dest=tmp_path/"ok";assert go([j|{"dtg":{"coordinate":"Clock"}},raw],dest)["status"]=="succeeded"
    panels=json.loads((dest/"request.json").read_text())["figures"][0]["panels"]
    true=np.array([.5,1,2,3,4,4.5])
    for p,yy in zip(panels,[mass,true,mass/100],strict=True):
        hdr,data=table(dest/p["source"],p)
        assert p["column_map"][0]["source_columns"]==[0,1]
        np.testing.assert_allclose(data,np.column_stack((T,yy)),rtol=2e-14,atol=2e-13)
    hand=json.loads((dest/"handoff.json").read_text());mini=hand["jobs"][0]["dtg"]
    assert [mini["coordinate_field"],mini["display_x_field"],mini["output_coordinate_unit"]]==["Clock","Display","min"]
    assert not hand["host_started"] and not hand["figure_created"]
    assert hand["source_sha256"][src.name]==hashlib.sha256(src.read_bytes()).hexdigest()==frozen
