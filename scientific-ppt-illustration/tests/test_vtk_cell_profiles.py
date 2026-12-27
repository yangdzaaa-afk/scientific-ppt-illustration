# SPDX-License-Identifier: MIT
"""The saved mesh's storage dtype must not round continuous cell averages before a profile."""
import csv
from io import BytesIO
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from openpyxl import load_workbook
from pptx import Presentation
import pyvista as pv
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import main
from visual_fields import vtk_source


@pytest.mark.parametrize("vector",[False,True])
@pytest.mark.parametrize("store",[np.int16,np.float64])
def test_field_job_to_editable_ppt_preserves_fractional_nodal_profiles(tmp_path,capsys,vector,store):
    if vector:
        mesh=pv.ImageData(dimensions=(2,5,2),spacing=(1,.125,1)).cast_to_structured_grid()
        data=[[9,-3,4],[7,0,-5],[8,1,2],[3,2,-4]]
        field="E (V/m)";axes=["Distance (m)","Tangential field (V/m)"];file=tmp_path/"strip.vts"
        line=[[.5,.5,.5],[.5,0,.5]];length=.5
        expected=[-2,-1.5,-.5,1.5,3]  # negative y-direction; not the vector magnitude
    else:
        mesh=pv.ImageData(dimensions=(5,2,2),spacing=(.25,1,1))
        data=[0,1,0,3];field="Potential (V)";axes=["Distance (mm)",field];file=tmp_path/"slab.vti"
        line=[[0,.5,.5],[1,.5,.5]];length=1
        expected=[0,.5,.5,1.5,3]
    mesh.point_data[field]=np.tile([51.,42.,73.],(mesh.n_points,1)) if vector else np.full(mesh.n_points,72.)
    mesh.cell_data[field]=np.asarray(data,dtype=store)
    mesh.cell_data["material id"]=np.arange(mesh.n_cells)+102
    mesh.save(file,binary=False);cfg=tmp_path/"case.json"
    cfg.write_text(json.dumps({"jobs":[dict(id="Profile",mode="profile",format="vtk",source=file.name,
                   field=field,cell_to_point=True,line=line,segments=4,axes=axes)]}))
    pin=lambda p:sha256(p.read_bytes()).hexdigest()
    inputs=(pin(file),pin(cfg));dest=tmp_path/"bundle"
    main(["--brief","--execute","--assemble","--request","按多物理场配置沿指定路径取剖面，输出 PPT 曲线。",
          "--source",str(cfg),"--output",str(dest)])
    status=json.loads(capsys.readouterr().out)
    assert (status["route"],status["status"])==("field_panels","succeeded")
    assert not json.loads((dest/"assembly.json").read_bytes())["host_started"]
    prepared=dest/"panels";report=json.loads((prepared/"fields.json").read_bytes())["profile"]["results"]
    x=np.linspace(0,length,5)
    assert report["integral"]==pytest.approx(np.trapezoid(expected,x),abs=1e-12)
    with (prepared/"Profile.csv").open(newline="") as f:
        r=csv.reader(f);assert next(r)==["Coordinate",axes[1]];rows=np.array(list(r),float)
    np.testing.assert_allclose(rows,np.column_stack([x,expected]),atol=1e-12)
    chart=next(s.chart for s in Presentation(dest/"figures.pptx").slides[0].shapes if s.has_chart)
    assert [s.name for s in chart.series]==[axes[1]] and list(chart.series[0].values)==pytest.approx(expected)
    assert [a.axis_title.text_frame.text for a in (chart.category_axis,chart.value_axis)]==axes
    wb=load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob),read_only=True)
    try:assert np.asarray(list(wb.active.values)[1:],float)==pytest.approx(rows)
    finally:wb.close()
    assert inputs==(pin(file),pin(cfg))


@pytest.mark.parametrize("dtype,value,ok",[
    (np.uint16,65535,True),(np.int64,2**54,True),(np.int64,-(2**54),True),
    (np.int64,2**53+1,False),(np.uint64,2**64-1,False),(np.int64,2**63-1,False),
])
def test_only_selected_cell_profile_promotes_exact_integers(tmp_path,dtype,value,ok):
    grid=pv.ImageData(dimensions=(3,2,2))
    grid.cell_data["field"]=np.array([value,value],dtype)
    grid.cell_data["untouched IDs"]=np.array([2**63-1,2**63-2],np.int64)
    grid.point_data["field"]=np.full(grid.n_points,37,np.int16)
    path=tmp_path/"source.vti";grid.save(path);original=path.read_bytes()
    job=dict(mode="profile",field="field",source=path.name,cell_to_point=True)
    if ok:
        mesh,key=vtk_source(tmp_path,job);assert mesh.point_data[key][0]==float(value)
    else:
        with pytest.raises(ValueError,match="exactly representable"):vtk_source(tmp_path,job)
    mesh,key=vtk_source(tmp_path,{**job,"cell_to_point":False})
    assert list(mesh.point_data[key])==[37]*grid.n_points
    assert mesh.cell_data["untouched IDs"].dtype==np.int64 and path.read_bytes()==original
