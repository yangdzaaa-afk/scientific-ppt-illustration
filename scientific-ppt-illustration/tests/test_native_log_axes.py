# SPDX-License-Identifier: MIT
"""Native scale and original positive data remain independently editable."""
import json,sys
from pathlib import Path
import pytest
from pptx import Presentation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_chart_figure import _log_axes,_verify_log_axes
from scientific_ppt import run_request
from tabular_slide import APPROVE
from test_tabular_native_slide import sources

def test_no_reference_numeric_xy_slide_keeps_native_axes_and_unlogged_values(tmp_path):
    csv,plan,spec=sources(tmp_path)
    spec['log_axes']={'x':[1,10],'y':[10,100]}
    plan.write_text(json.dumps({'native_xy_slide':spec}));out=tmp_path/'chart.pptx'
    assert run_request(APPROVE,sources=[csv,plan],destination=out)['status']=='succeeded'
    prs=Presentation(out);chart=next(s.chart for s in prs.slides[0].shapes if s.has_chart)
    _verify_log_axes(chart,spec)
    assert [list(map(float,s._element.xpath("./c:xVal/c:numRef/c:numCache/c:pt/c:v/text()"))) for s in chart.series]==[[9,3,3,1.5]]*2
    assert chart.series[0].values==(11,12,13,14)
    scale=chart.category_axis._element.xpath('./c:scaling')[0]
    assert scale[0].tag.endswith('}logBase')
    scale[0].set('val','2')
    with pytest.raises(ValueError,match='log axis'):_verify_log_axes(chart,spec)
    scale[0].set('val','10')
    ids=chart.plots[0]._element.xpath('./c:axId')
    a,b=[n.get('val') for n in ids]
    ids[0].set('val',b);ids[1].set('val',a)
    with pytest.raises(ValueError,match='log axis'):_verify_log_axes(chart,spec)

@pytest.mark.parametrize('new',[
    {'log_axes':{'x':[0,10]}}, {'log_axes':{'y':[-1,20]}}, {'log_axes':{'x':[9,1]}},
    {'log_axes':{'z':[1,20]}}, {'log_axes':{'y':[1,10]}}, {'log_axes':{'x':[True,8]}},
    {'log_axes':{'x':[1,'20']}}, {'log_axes':{'x':[1,float('inf')]}}, {'log_axes':{}},
    {'log_axes':{'x':[1,100]},'ranges':{'x':[1,100,1]}},
    {'log_axes':{'x':[1,100]},'kind':'category_line'}
])
def test_refuse_bad_or_clipped_native_scale(new):
    with pytest.raises(ValueError):_log_axes({'kind':'scatter',**new},[[1,1],[9,20]])

def test_independent_point_sets_include_every_source_and_axis():
    p={'kind':'scatter','xy_tables':[{},{}],'log_axes':{'y':[1,100]}}
    assert _log_axes(p,[[[-5,2],[0,8]], [[-1,1],[2,100]]])==p['log_axes']
    with pytest.raises(ValueError,match='positive'):_log_axes(p,[[[1,2]],[[5,0]]])
    with pytest.raises(ValueError,match='positive'):_log_axes({'kind':'scatter','log_axes':{'y':[1,100]}},[[2,20,1],[4,2,0]])
