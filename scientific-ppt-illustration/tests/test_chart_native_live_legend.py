# SPDX-License-Identifier: MIT
"""Only a chart-owned key follows its series; never replace a reviewed detached key by accident."""
import json,sys,hashlib,copy
from pathlib import Path
from zipfile import ZipFile
from PIL import Image
from lxml import etree as ET
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from reference_chart_figure import bind_live_legend
from reference_reconstruction import build, plan
from scientific_ppt import run_request

N={"c":"http://schemas.openxmlformats.org/drawingml/2006/chart","p":"http://schemas.openxmlformats.org/presentationml/2006/main","a":"http://schemas.openxmlformats.org/drawingml/2006/main"}
Q="按参考图重建可编辑 PPT。图例在图表上方，并跟随修改的系列名、颜色和线型。"
def fixture(tmp):
    ref=tmp/'author.png';Image.new('RGB',(640,360),'white').save(ref)
    csv="Time,Inlet,Outlet\n0,12,14\n1,14,14\n7,15,13\n"
    p=dict(id='p',mark='b',kind='line_symbol',box=[.03,.10,.94,.88],axes=['Time (h)','Count'],
           colors=['#235C63','#98611B'],line_styles=['solid','dash'],
           table=dict(csv=csv,sha256=hashlib.sha256(csv.encode()).hexdigest(),provenance='synthetic'))
    s=dict(source=ref.name,sha256=hashlib.sha256(ref.read_bytes()).hexdigest(),delivery_mode='Native',
           width_mm=180,visual_review=False,chart_figure=dict(panels=[p],style=dict(body_pt=10)))
    cfg=tmp/'review.json';cfg.write_text(json.dumps(s));return ref,cfg,s

def inspect(p):
    with ZipFile(p) as z:
        assert not any(k.startswith('ppt/media/') for k in z.namelist())
        n=ET.fromstring(z.read('ppt/charts/chart1.xml'));sl=ET.fromstring(z.read('ppt/slides/slide1.xml'))
        return n,sl,z.read('ppt/embeddings/Microsoft_Excel_Sheet1.xlsx')

@pytest.mark.parametrize("position,val",[("top","t"),("bottom","b"),("left","l"),("right","r")])
def test_opt_in_is_a_real_per_series_chart_legend(tmp_path,position,val):
    ref,cfg,s=fixture(tmp_path);s['chart_figure']['native_legend']=position;cfg.write_text(json.dumps(s))
    o=tmp_path/'out';r=build(cfg,o);n,sl,w=inspect(o/'figure.pptx')
    assert n.xpath("//c:legend/c:legendPos/@val",namespaces=N)==[val]
    assert n.xpath("//c:legend/c:overlay/@val",namespaces=N)==["0"]
    assert n.xpath("//c:legend//a:defRPr/@sz",namespaces=N)==["1000"]
    assert not n.xpath("//c:legendEntry",namespaces=N)
    assert n.xpath("count(//c:ser)",namespaces=N)==2
    assert not [v for v in sl.xpath("//p:cNvPr/@name",namespaces=N) if v.startswith('legend ')]
    assert r["native_legend"]["position"]==position and r["shared_legend"] is None

def test_unified_plan_uses_literal_intent_or_refuses_conflicting_shared_key(tmp_path):
    ref,cfg,s=fixture(tmp_path);before=cfg.read_bytes();out=tmp_path/'new'
    assert run_request(Q,sources=[ref,cfg],destination=out)['status']=='succeeded'
    assert inspect(out/'figure.pptx')[0].xpath("//c:legend/c:legendPos/@val",namespaces=N)==['t']
    assert cfg.read_bytes()==before
    s['chart_figure']['shared_legend']=[.1,0,.8,.09];cfg.write_text(json.dumps(s))
    out=tmp_path/'conflict'; result=run_request(Q,sources=[ref,cfg],destination=out)
    assert result['status']!='succeeded' and not out.exists()
    assert 'shared_legend' in str(result)
    # An unrequested or explicitly negated live key must not suppress a detached key.
    for q in ("按参考图重建可编辑PPT","按参考图重建可编辑PPT，不要使用联动图例",
              "Rebuild editable PPT, not a live-linked legend","Rebuild editable PPT, do not use a live-linked legend",
              "按参考图重建可编辑PPT，不要让图例随系列改色"):
        assert bind_live_legend(s,q) is s

@pytest.mark.parametrize("case",["bad_position","unhashable","single_series","two_charts","both","opposite"])
def test_invalid_or_competing_contract_fails_before_writing(tmp_path,case):
    r,cfg,s=fixture(tmp_path);c=s['chart_figure'];p=c['panels'][0];c['native_legend']='top'
    if case=='bad_position':c['native_legend']='guess'
    if case=='unhashable':c['native_legend']=[]
    if case=='single_series':
        csv="Time,Inlet\n0,12\n1,14\n7,15\n"
        p.update(colors=p['colors'][:1],line_styles=['solid'],table=dict(csv=csv,sha256=hashlib.sha256(csv.encode()).hexdigest(),provenance='synthetic'))
    if case=='two_charts':
        p2=copy.deepcopy(p);p2.update(id='p2',mark='c');p['box']=[.01,.15,.45,.75];p2['box']=[.51,.15,.45,.75];c['panels'].append(p2)
    if case=='both':c['shared_legend']=[.1,0,.8,.09]
    if case=='opposite':
        with pytest.raises(ValueError,match='conflicts'):bind_live_legend(s,'图例在图表下方，并跟随修改的系列名、颜色和线型。')
        with pytest.raises(ValueError,match='prohibition'):bind_live_legend(s,'不要使用联动图例。')
        return
    cfg.write_text(json.dumps(s));out=tmp_path/'bad'
    with pytest.raises(ValueError):build(cfg,out)
    assert not out.exists()


def test_chart_only_style_edit_retains_inherited_key_and_all_data(tmp_path):
    from pptx import Presentation
    from pptx.enum.chart import XL_MARKER_STYLE
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    from pptx.dml.color import RGBColor
    ref,cfg,s=fixture(tmp_path);s["chart_figure"]["native_legend"]="top";cfg.write_text(json.dumps(s))
    out=tmp_path/"out";build(cfg,out);original=out/"figure.pptx"
    before,slide,workbook=inspect(original);prs=Presentation(original)
    ser=next(q.chart for q in prs.slides[0].shapes if q.has_chart).series[0]
    ser.format.line.color.rgb=RGBColor.from_string("793CA7")
    ser.format.line.dash_style=MSO_LINE_DASH_STYLE.DASH_DOT
    ser.marker.style=XL_MARKER_STYLE.DIAMOND
    edit=tmp_path/"edit.pptx";prs.save(edit)
    after,other_slide,other_wb=inspect(edit)
    assert workbook==other_wb and ET.tostring(slide)==ET.tostring(other_slide)
    for path in ("//c:legend","//c:ser[2]","//c:xVal","//c:yVal"):
        assert [ET.tostring(x) for x in before.xpath(path,namespaces=N)]==[ET.tostring(x) for x in after.xpath(path,namespaces=N)]
    assert after.xpath("//c:ser[1]/c:spPr/a:ln/a:prstDash/@val",namespaces=N)==["dashDot"]
    assert after.xpath("//c:ser[1]/c:marker/c:symbol/@val",namespaces=N)==["diamond"]


def test_multiple_statements_and_unbound_edits_do_not_choose_a_silent_position(tmp_path):
    _,_,s=fixture(tmp_path)
    assert bind_live_legend(s,"This is a live-linked legend at the top.")["chart_figure"]["native_legend"]=="top"
    with pytest.raises(ValueError, match="one native"):
        bind_live_legend(s,"联动图例在图表顶部。联动图例在图表底部。")
    # A left-hand feature in another clause does not set the legend position.
    assert bind_live_legend(s,"曲线在左侧。图例随系列变化。") is s


def test_multi_panel_live_request_cannot_silently_return_two_right_keys(tmp_path):
    ref,cfg,s=fixture(tmp_path);p=s['chart_figure']['panels'][0]
    second=copy.deepcopy(p);second.update(id='p2',mark='c',box=[.51,.12,.48,.86])
    p['box']=[.01,.12,.48,.86];s['chart_figure']['panels'].append(second)
    cfg.write_text(json.dumps(s));output=tmp_path/'explicit'
    result=run_request(Q,sources=[ref,cfg],destination=output)
    assert result['status']!='succeeded' and not output.exists()
    assert 'one reviewed chart' in str(result)
    # The old implicit one-native-key-per-chart capability is unchanged.
    ordinary=tmp_path/'default'
    assert run_request("按参考图重建可编辑PPT",sources=[ref,cfg],destination=ordinary)['status']=='succeeded'
    with ZipFile(ordinary/'figure.pptx') as z:
        for chart in ('ppt/charts/chart1.xml','ppt/charts/chart2.xml'):
            assert ET.fromstring(z.read(chart)).xpath('//c:legend/c:legendPos/@val',namespaces=N)==['r']
