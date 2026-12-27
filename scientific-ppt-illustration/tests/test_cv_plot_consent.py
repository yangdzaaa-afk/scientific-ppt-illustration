# SPDX-License-Identifier: MIT
"""A no-processing instruction does not negate an independently requested chart."""
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image
from pptx import Presentation
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request


@pytest.mark.parametrize(("clause","ok"),[
    ("不做 iR 补偿或参比换算",True),("不做参比电极转换",True),
    ("不要重建",False),("不做 PPT",False),("不做 iR 补偿，不要绘制",False),
    ("只检查，不做 iR 补偿",False),("请做 iR 补偿",False),("请进行参比换算",False),
    ("不做 iR 补偿，但换算到 RHE",False),("电位从V换算为mV",False),
    ("横轴使用mV",False),("横轴使用V",True),
])
def test_bounded_cv_plot_with_reviewed_data(tmp_path,clause,ok):
    ref=tmp_path/"ref.png";Image.new("RGB",(300,200),"white").save(ref)
    csv="Potential (V),Cycle\n0,-1\n-1,-2\n0,1\n1,2\n"
    meta={"source":ref.name,"sha256":hashlib.sha256(ref.read_bytes()).hexdigest(),
          "visual_review":False,"delivery_mode":"Native","chart_figure":{"panels":[
              {"id":"panel","mark":"a","box":[.02,.02,.96,.96],"kind":"line",
               "axes":["Potential (V)","Current (A)"],"colors":["#14677C"],
               "table":{"csv":csv,"sha256":hashlib.sha256(csv.encode()).hexdigest(),"provenance":"synthetic"}}]}}
    spec=tmp_path/"figure.json";spec.write_text(json.dumps(meta))
    out=tmp_path/"out";r=run_request("按参考图重建可编辑 PPT，画循环伏安曲线。"+clause+"。",sources=[ref,spec],destination=out)
    assert (r['status']=='succeeded')==ok, r
    if not ok:
        assert not (out/'figure.pptx').exists()
        return
    s=next(s.chart.series[0] for s in Presentation(out/'figure.pptx').slides[0].shapes if s.has_chart)
    assert list(s.values)==[-1,-2,1,2]

@pytest.mark.parametrize("axis",["Potential (mV vs Ag/AgNO₃ in MeCN)","Potential (V vs RHE)","Potential (V)","Potential (V vs Ag/AgNO₃ in water)"])
def test_native_plot_cannot_silently_relabel_source_potential(tmp_path,axis):
    from reference_chart_figure import bind_chart_instructions
    s={"chart_figure":{"panels":[{"kind":"line","axes":[axis,"Current (A)"],"table":{"csv":"Potential (V vs Ag/AgNO₃ in MeCN),Trace\n0,1\n1,2\n"}}]}}
    with pytest.raises(ValueError):bind_chart_instructions(s,"画循环伏安曲线；不做 iR 补偿或参比换算。")

@pytest.mark.parametrize("directive,allowed",[
    ("横轴使用 Potential (V vs Fc/Fc+)",False),("横轴使用“Potential (V vs RHE)”",False),
    ("横轴使用 Potential (V vs Ag/AgNO₃ in MeCN)",True),("横轴使用“mV”",False),("横轴使用“V”",True),
    ("图注引用“横轴使用 Potential (V vs RHE)”",True),("纵轴使用 Current (mA)",False),("纵轴使用 Current (A)",True)])
def test_literal_native_axis_matches_the_actual_prepared_axis(directive,allowed):
    from reference_chart_figure import bind_chart_instructions
    x="Potential (V vs Ag/AgNO₃ in MeCN)"
    plan={"chart_figure":{"panels":[{"kind":"line","axes":[x,"Current (A)"],"table":{"csv":x+",Cycle\n0,1\n1,2\n"}}]}}
    req="画循环伏安曲线。"+directive+"，不做 iR 补偿。"
    if allowed:assert bind_chart_instructions(plan,req) is plan
    else:
        with pytest.raises(ValueError):bind_chart_instructions(plan,req)
