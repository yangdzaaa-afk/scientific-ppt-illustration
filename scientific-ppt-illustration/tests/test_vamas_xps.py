# SPDX-License-Identifier: MIT
"""Wholly synthetic regular grids. No group acquisitions, sample labels, or private code."""
import csv
import json
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from pptx import Presentation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request
from vamas_xps import IDENT,parse,request

PLOT="将 VAMAS 第2个谱块的第2个通道绘制为原生可编辑 PPT"
INV="列出 VAMAS XPS 谱块和通道"

def fixture():
    h=[IDENT,"Lab","Instrument","Operator","Synthetic experiment","1","XPS; synthetic for unit test",
       "NORM","REGULAR","2","1","Position","mm","0","0","0","0","2"]
    for bi,(energy,step,observed,response) in enumerate((
            ("kinetic energy","-0.2",[40,12,19],[0.5,0.7,0.9]),
            ("Kinetic Energy","0.3",[22,17,41,36],[0.8,0.9,0.7,0.65])),1):
        h+=["Window "+str(bi),"anonymous","2026","12","28","1","0","0","0",
            "1","comment says Binding Energy but the axis DOES NOT",
            "XPS",str(bi),"X-ray","1486.7","1","1","1","0","0","FAT",
            "50","1","4","0","1","1","0","0","A","survey","-1",
            energy,"eV","51.1",step,"2","Intensity","d","Transmission","d",
            "pulse counting","0.1","1","0","0","0","0","1","Extra","mm","2",
            str(2*len(observed)),str(min(observed)),str(max(observed)),str(min(response)),str(max(response))]
        for y,z in zip(observed,response):h.extend((str(y),str(z)))
    return ("\n".join(h)+"\nend of experiment\n").encode()


def test_read_all_original_fields_unequal_blocks():
    data=fixture();inv,ys=parse(data,retain=(1,1))
    assert [b["points"] for b in inv["blocks"]]==[3,4]
    assert ys==["40","12","19"]
    assert inv["blocks"][0]["axis_step"]=="-0.2"
    for i in [1,2]:
        b=inv["blocks"][i-1]
        assert b["axis_role"]=="kinetic" and b["axis_unit"]=="eV"
        assert [(c["label"],c["unit"]) for c in b["channels"]]==[("Intensity","d"),("Transmission","d")]
        for ch in b["channels"]:
            y=parse(data,retain=(i,ch["index"]))[1]
            assert [data.splitlines()[ch["first_ordinate_line"]-1+ch["line_stride"]*j].decode() for j in range(b["points"])]==y


def test_actual_native_and_inventory(tmp_path):
    data=fixture();p=tmp_path/"spec.vms";p.write_bytes(data)
    inv=run_request(INV,sources=[p]);assert inv["status"]=="succeeded",inv
    out=tmp_path/"native";r=run_request(PLOT,sources=[p],destination=out);assert r["status"]=="succeeded",r
    report=json.loads((out/"source.json").read_text())
    assert report["selection"]["ordinate"]["label"]=="Transmission"
    rows=list(csv.reader((out/"selected.csv").read_text().splitlines()))
    assert rows[0]==["Kinetic Energy (eV)","Transmission (d)"]
    assert rows[1:]==[["51.1","0.8"],["51.4","0.9"],["51.7","0.7"],["52.0","0.65"]]
    sh=next(s for s in Presentation(out/"figure.pptx").slides[0].shapes if s.has_chart)
    assert len(sh.chart.series)==1
    assert sh.chart.series[0].values==(0.8,0.9,0.7,0.65)
    wb=load_workbook(BytesIO(sh.chart.part.chart_workbook.xlsx_part.blob),read_only=True)
    assert list(wb.active.values)==[tuple(rows[0]),(51.1,0.8),(51.4,0.9),(51.7,0.7),(52,0.65)]
    assert p.read_bytes()==data

@pytest.mark.parametrize("replace,other",[
    (b"NORM\n",b"MAP\n"),(b"REGULAR\n",b"IRREGULAR\n"),
    (b"Position\nmm\n0\n0\n0\n0\n2",b"Position\nmm\n1\n0\n0\n0\n2"),
    (b"-1\nKinetic Energy\n",b"-1\nEnergy\n"),(b"51.1\n0.3\n",b"51.1\n0\n"),
    (b"8\n17\n41\n",b"7\n17\n41\n"),(b"8\n17\n41\n",b"8\n16\n41\n"),
    (b"36\n0.65\nend",b"36\nend"),(b"end of experiment",b"end of experiment\n1")])
def test_refuse_unsupported_or_inconsistent_even_unselected(replace,other):
    raw=fixture();assert replace in raw
    with pytest.raises(ValueError):parse(raw.replace(replace,other),retain=(1,1))

@pytest.mark.parametrize("text",[PLOT.replace("第2个谱块",""),PLOT.replace("第2个通道",""),PLOT+"并拟合峰",
                                 PLOT+"并转换结合能",PLOT.replace("第2个谱块","第3个谱块"),
                                 PLOT.replace("绘制为","按原始结合能绘制为"),"不要绘制VAMAS原生可编辑PPT"])
def test_ambiguous_or_conversion_does_not_write(tmp_path,text):
    p=tmp_path/"source.vms";p.write_bytes(fixture())
    out=tmp_path/"out";r=run_request(text,sources=[p],destination=out);assert r["status"]!="succeeded" and not out.exists()


def test_single_xps_file_without_acronym(tmp_path):
    p=tmp_path/"a.vms";p.write_bytes(fixture());out=tmp_path/"d"
    assert run_request("请将XPS第2个谱块的第1个通道按原始动能绘制为原生可编辑PPT",sources=[p],destination=out)["status"]=="succeeded"

def test_true_binding_axis_not_converted_or_relabelled(tmp_path):
    from vamas_xps import bind
    p=tmp_path/"binding.vms";p.write_bytes(fixture().replace(b"-1\nKinetic Energy\n",b"-1\nBinding Energy\n"))
    d=tmp_path/"out"
    ok=run_request(PLOT.replace("绘制为","按原始结合能轴绘制为"),sources=[p],destination=d)
    assert ok["status"]=="succeeded" and (d/"selected.csv").read_text().startswith("Binding Energy (eV)")
    _,error=bind(p,{"delivery":"plot","block":2,"channel":2,"axis":"kinetic"})
    assert error and "conversion" in error
    assert not (tmp_path/"bad").exists()

def test_extra_source_destination_and_host_boundaries(tmp_path):
    p=tmp_path/"a.vms";p.write_bytes(fixture())
    for q,src,out,flags in ((PLOT,[p,p],tmp_path/"bad",{}),(PLOT,[p],tmp_path/"bad.pptx",{}),
                            (INV,[p],tmp_path/"bad",{}),(PLOT,[p],tmp_path/"bad",{"allow_host":True})):
        r=run_request(q,sources=src,destination=out,**flags)
        assert r["status"]=="needs_input" and not out.exists()
    # No source should not return a misleading bound status.
    assert run_request(INV)["status"]=="needs_input"


@pytest.mark.parametrize("q,expected",[
    ("读取 Word 里 VAMAS 图注，检查与 SI 一致","manuscript_lint"),
    ("生成VAMAS XPS综述报告，不需要PPT","research_talk"),
    ("以“VAMAS”为标题生成可编辑的研究流程图：进样→清洗→测量","reference_figure_reconstruction")])
def test_reference_to_vamas_does_not_take_over_a_different_task(q,expected):
    from task_router import route
    assert request(q) is None and route(q)["route"]==expected


def test_natural_inventory_and_qualified_plot():
    assert request("请查看这份VAMAS XPS文件有哪些谱块和通道")=={"delivery":"inventory"}
    assert request("列出这份VMS文件的谱块和通道")=={"delivery":"inventory"}
    assert request("请把这份 VMS 文件中第 2 个谱块的第 1 个通道绘制为原生可编辑 PPT")=={"delivery":"plot","block":2,"channel":1}
    assert request("从我的 VAMAS 文件绘图，保留原始坐标轴与单位，生成可编辑 PPT")=={"delivery":"plot"}
