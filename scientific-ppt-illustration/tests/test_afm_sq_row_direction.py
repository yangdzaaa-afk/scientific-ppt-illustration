# SPDX-License-Identifier: MIT
"""Portable AFM Sq uses source image rows. Other numeric fields retain Cartesian Y."""
import json
from pathlib import Path
import sys
from zipfile import ZipFile
import numpy as np
from pptx import Presentation
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scalar_fields import ScalarGrid2D,draw_heatmap,draw_axes
from pptx_primitives import Canvas,U
from panel_delivery import build

@pytest.mark.parametrize('down',[False,True])
@pytest.mark.parametrize('mode',['node','cell_mean'])
def test_irregular_rows_tiles_and_y_ticks_share_direction_without_flipping_x(down,mode):
    g=ScalarGrid2D([0,1,4],[-3,-1,7],[[2,4,1],[9,0,7],[6,7,11]])
    c=Canvas();region={'origin':(100,300),'size':(180,200),'y_down':down}
    m=draw_heatmap(c,'field',g,mode=mode,**region);axes=draw_axes(c,'coordinates',g,ticks=(3,3),**region)
    shapes={s.name:s for s in (*m.shapes,*axes.shapes)};n=2 if mode=='node' else 1
    a,b=(shapes[f'field / {mode} 0,{i}'] for i in (0,n));assert (a.top<b.top)==down
    tick0,tick2=(shapes[f'coordinates / y value {j}'] for j in (0,2))
    assert [tick0.text,tick2.text]==['-3','7'] and (tick0.top<tick2.top)==down
    assert round(shapes['coordinates / x tick 0'].top/U)==300
    assert shapes['field / colorbar 0'].top>shapes['field / colorbar 31'].top
    ordered=sorted([shapes[f'field / {mode} 0,{j}'] for j in range(n+1)],key=lambda s:s.top)
    assert abs(ordered[0].top/U-100)<.0002 and abs((ordered[-1].top+ordered[-1].height)/U-300)<.0002
    for top,bottom in zip(ordered,ordered[1:]):assert abs((top.top+top.height-bottom.top)/U)<.0002

@pytest.mark.parametrize('func',[draw_heatmap,draw_axes])
def test_row_frame_requires_boolean_no_partial_draw(func):
    g=ScalarGrid2D([0,1],[0,1],[[1,2],[3,4]]);c=Canvas();before=tuple(c.slide.shapes)
    with pytest.raises(ValueError):func(c,'bad',g,y_down='false')
    assert tuple(c.slide.shapes)==before

def test_true_native_afm_sq_uses_raw_array_rows_and_keeps_declared_profile(tmp_path):
    z=np.array([[0,2,0,4,0,6],[2,0,4,0,6,0],[0,8,0,10,0,12],[8,0,10,0,12,0]])
    np.savetxt(tmp_path/'height.csv',z,delimiter=',')
    cfg={'mode':'afm','source':'height.csv','tile':2,'step':.25,'unit':'nm','height_unit':'pm','profile':[[0,0],[5,0]]}
    src=tmp_path/'job.json';src.write_text(json.dumps(cfg));out=tmp_path/'out';build('microscopy',src,out)
    actual=np.loadtxt(out/'panels/Sq.csv',delimiter=',');assert np.array_equal(actual,[[1,2,3],[4,5,6]])
    deck=Presentation(out/'figures.pptx');nodes=deck.slides[1].shapes[1].shapes;ns={s.name:s for s in nodes}
    assert ns['Sq / node 0,0'].top<ns['Sq / node 0,1'].top and ns['Sq / node 2,0'].left>ns['Sq / node 0,0'].left
    chart=next(s.chart for s in deck.slides[2].shapes if s.has_chart);assert list(chart.series[0].values)==list(z[0])
    with ZipFile(out/'figures.pptx') as f:assert f.testzip() is None and any(n.endswith('.xlsx') for n in f.namelist())

def test_same_panel_id_in_a_cartesian_descriptor_is_not_image_orientation(tmp_path):
    p=tmp_path/'samples.csv';p.write_text('x,y,z\n0,0,1\n1,0,8\n0,1,2\n1,1,7\n')
    j={'id':'Sq','mode':'descriptor','source':p.name,'axes':['X','Y'],'x':'x','y':'y','z':'z','quantity':'Cartesian response'}
    src=tmp_path/'recipe.json';src.write_text(json.dumps({'jobs':[j]}));out=tmp_path/'out';build('field_panels',src,out)
    g=Presentation(out/'figures.pptx').slides[0].shapes[1];s={i.name:i for i in g.shapes}
    assert s['Sq / node 0,0'].top>s['Sq / node 0,1'].top
