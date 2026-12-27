# SPDX-License-Identifier: MIT
"""A reversed numeric axis is a property of the display, not a transformation of measurements."""
import hashlib,json,sys
from io import BytesIO
from pathlib import Path
from PIL import Image,ImageDraw
from pptx import Presentation
from openpyxl import load_workbook
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_chart_figure import bind_chart_instructions,_check_spectral_labels,verify_chart_tables
from scientific_ppt import run_request
BASE="按参考图重建可编辑 PPT。"

def fixture(d,xs=(5,10,20),rev=None,kind="line",axes=("Time (s)","Signal (V)")):
    ref=d/"reference.png";im=Image.new("RGB",(460,280),"white");draw=ImageDraw.Draw(im);draw.line([(30,30),(30,220),(425,220)],fill="black",width=2);im.save(ref)
    raw='Time (s),Signal (V)\n'+''.join(f'{x},{x*.25}\n' for x in xs)
    panel={"id":"main","mark":"a","kind":kind,"axes":list(axes),"box":[.03,.03,.94,.94],"colors":["#165266"],"ranges":{"x":[5,20,5]},"table":{"csv":raw,"sha256":hashlib.sha256(raw.encode()).hexdigest(),"provenance":"synthetic"}}
    if rev is not None:panel['reverse_x']=rev
    return ref,panel,{"source":ref.name,"sha256":hashlib.sha256(ref.read_bytes()).hexdigest(),"delivery_mode":"Native","visual_review":False,"chart_figure":{"panels":[panel]}}

@pytest.mark.parametrize("xs,typed,instruction,expected",[((5,10,20),None,"",False),((20,10,5),None,"",False),((5,10,20),None,"横轴从大到小显示。",True),((20,10,5),None,"横坐标从20到5，从左向右递减。",True),((5,10,20),None,"横坐标20→5。",True),((20,10,5),None,"横坐标从20到5。",True),((5,10,20),True,"",True),((5,10,20),None,"横轴从小到大显示。",False)])
def test_axis_and_both_data_stores(tmp_path,xs,typed,instruction,expected):
    r,p,s=fixture(tmp_path,xs,typed);c=tmp_path/'config.json';c.write_text(json.dumps(s));out=tmp_path/'out'
    a=run_request(BASE+instruction,sources=[r,c],destination=out);assert a['status']=='succeeded',a['nodes']
    deck=Presentation(out/'figure.pptx');chart=next(sh.chart for sh in deck.slides[0].shapes if sh.has_chart);plot=chart.plots[0]._element
    ids=plot.xpath('c:axId/@val');axes=[[ax for ax in plot.getparent().xpath('c:valAx') if ax.xpath('c:axId/@val')==[aid]][0] for aid in ids]
    assert axes[0].xpath('c:scaling/c:orientation/@val')==['maxMin' if expected else 'minMax']
    if expected:assert axes[1].xpath('c:crosses/@val')==['max'] and axes[1].xpath('c:tickLblPos/@val')==['nextTo']
    ser=chart.series[0];assert tuple(map(float,ser._element.xpath('c:xVal/c:numRef/c:numCache/c:pt/c:v/text()')))==xs
    assert tuple(ser.values)==tuple(x*.25 for x in xs)
    w=load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob),read_only=True);values=list(w.active.values);w.close()
    assert tuple(row[0] for row in values[1:])==xs and tuple(row[1] for row in values[1:])==tuple(x*.25 for x in xs)

@pytest.mark.parametrize("req,typed", [("横轴从大到小显示。",False),("横轴从20到6，从左向右递减。",None),("横轴从大到小显示，横轴从小到大显示。",None),
    ("不要把横轴从大到小显示。",None),("横轴从大到小显示；分两段采集，中间缺测不要连线。",None)])
def test_contradictory_or_extra_scope_stops_without_output(tmp_path,req,typed):
    r,p,s=fixture(tmp_path,rev=typed);c=tmp_path/'config.json';c.write_text(json.dumps(s));out=tmp_path/'out';a=run_request(BASE+req,sources=[r,c],destination=out)
    assert a['status']!='succeeded' and not out.exists()

def test_scope_numeric_panels_only(tmp_path):
    r,p,s=fixture(tmp_path);s['chart_figure']['panels']=[p,dict(p,id='other')]
    with pytest.raises(ValueError):bind_chart_instructions(s,BASE+'横轴从大到小显示。')
    assert all(q['reverse_x'] is True for q in bind_chart_instructions(s,BASE+'两个面板的横轴从大到小显示。')['chart_figure']['panels'])
    s['chart_figure']['panels'][1]['kind']='column'
    with pytest.raises(ValueError):bind_chart_instructions(s,BASE+'两个面板的横轴从大到小显示。')

@pytest.mark.parametrize("header,axes",[(['Wavelength (nm)','A (%T)'],['Wavenumber (cm⁻¹)','Transmittance (%)']),(['Wavenumber (nm)','A (%T)'],['Wavenumber (cm⁻¹)','Transmittance (%)']),(['Wavenumber (m⁻¹)','A (%T)'],['Wavenumber (cm⁻¹)','Transmittance (%)']),
    (['Wavelength (µm)','A (%T)'],['Wavelength (nm)','Transmittance (%)']),(['Wavenumber (cm⁻¹)','A (%T)'],['Wavenumber (cm⁻¹)','Absorbance']),
    (['Wavenumber (cm⁻¹)','A','B (fraction transmittance)'],['Wavenumber (cm⁻¹)','Transmittance (%)'])])
def test_explicit_source_quantity_conflict_is_not_a_unit_conversion(header,axes):
    with pytest.raises(ValueError):_check_spectral_labels({'kind':'line','axes':axes},header)
