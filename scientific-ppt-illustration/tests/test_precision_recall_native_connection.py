# SPDX-License-Identifier: MIT
"""PR area is an ordered threshold sum, not the area of an interpolated polyline."""
import csv
from fractions import Fraction as F
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import numpy as np
import pytest
PKG=Path(__file__).resolve().parents[1];sys.path.insert(0,str(PKG/'scripts'))
from origin_curves import curve_table
from origin_pr_curve import native
from origin_series import line_group_spec
from scientific_ppt import run_request
Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'


def bundle(d,y,score,options=None,*,expect=True):
    src=d/'measurements.csv';cfg=d/'plan.json';dest=d/'out'
    with src.open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['qualified','model']);w.writerows(zip(y,score))
    j=dict(id='Candidates',mode='pr',source=src.name,actual='qualified',score='model',group_curves='require')
    cfg.write_text(json.dumps({'jobs':[j|(options or {})]}))
    before=src.read_bytes(),cfg.read_bytes()
    state=run_request(Q,sources=[cfg],destination=dest)
    assert (src.read_bytes(),cfg.read_bytes())==before
    if not expect:
        assert state['status']=='failed' and not dest.exists()
        return
    assert state['status']=='succeeded',state['nodes']
    report=json.loads((dest/'analysis.json').read_text())['candidates']['results']
    p=json.loads((dest/'request.json').read_text())['figures'][0]['panels'][0]
    return dest,report,p


def ranked(y,s):
    levels=sorted(set(s));truth=[]
    for t in levels:
        picked=[cls for cls,v in zip(y,s) if v>=t];tp=sum(picked)
        truth.append((F(tp,sum(y)),F(tp,len(picked))))
    truth.append((F(0),F(1)))
    return truth


@pytest.mark.parametrize('y,s,ap,linear',[
    ([1,0,0,0],[4,4,4,4],F(1,4),F(5,8)),
    ([0,1,0,1],[9,8,7,6],F(1,2),F(1,3)),
    ([0,0,0,1],[9,8,7,1],F(1,4),F(1,8)),
    ([0,0,1,0,1],[8,8,7,3,3],F(11,30),F(4,15)),
    ([1,1,0,0],[3,2,1,0],F(1),F(1)),
])
@pytest.mark.parametrize('connection',['step_horizontal','straight'])
def test_true_cli_threshold_rows_and_native_curve_area(tmp_path,y,s,ap,linear,connection):
    dest,report,p=bundle(tmp_path,y,s,{} if connection=='step_horizontal' else {'pr_connection':connection})
    points=ranked(y,s);prevalence=F(sum(y),len(y));d=report['precision_recall_display']
    assert len(points)==len(set(s))+1 and len(points)-1==d['threshold_count']
    assert d['connection']==connection and d['positive_class']==1 and d['prevalence']==float(prevalence)
    assert d['average_precision']==report['average_precision']==pytest.approx(float(ap))
    assert d['curve_area']==pytest.approx(float(ap if connection=='step_horizontal' else linear))
    assert p['pr_curve']==d and p['group_curves']=='require'
    _,data=curve_table(dest/p['source'],p)
    np.testing.assert_allclose(data,[[float(x),float(py),float(x),float(prevalence)] for x,py in points],rtol=1e-14,atol=0.)
    assert line_group_spec(p,p['column_map'],['#001122','#334455'])['datasets']==['PanelData_B','PanelData_D']
    h=json.loads((dest/'handoff.json').read_text())
    mini=h['jobs'][0]['precision_recall']
    assert mini=={k:d[k] for k in ('connection','average_precision','curve_area','threshold_count')}
    assert not h['host_started'] and not h['figure_created']


def test_no_interpolating_unsupported_jobs_or_classes(tmp_path):
    for i,(y,opts) in enumerate([([1,0,0,1],{'pr_connection':'smooth'}),([0,0,0,0],{}),
                                 ([0,2,0,1],{}),([1,0,1,0],{'mode':'roc','pr_connection':'straight'})]):
        d=tmp_path/str(i);d.mkdir();bundle(d,y,[1,2,3,4],opts,expect=False)


# A simulated private Origin API, not a native OPJU or a rendered figure.
# Stored worksheet values, Y bindings, plot connection, sort and range can
# change independently across the simulated reopen.
class Plot:
    def __init__(self,idx):self.name=['PanelData_B','PanelData_D'][idx];self.code=1;self.sorted=0;self.group=idx+1
    def set_cmd(self,cmd):self.code=int(re.fullmatch(r'-l (1|11)',cmd)[1])

class Layer:
    def __init__(self):self.plots=[Plot(0),Plot(1)]
    def activate(self):pass
    def plot_list(self):return self.plots
    def get_int(self,key):return 200 if key in ('plot1.pid','plot2.pid') else -2

class Graph(list):
    def activate(self):pass

class Host:
    def __init__(self,values):
        self.data=values.copy();self.layer=Layer();self.g=Graph([self.layer])
        self.strings={};self.vars={};self.y=['PanelData_B','PanelData_D'];self.x=['PanelData_A','PanelData_C']
        self.rows=['0:-1:0:-1']*2;self.no_get=False;self.no_sort=False
    def graph_list(self,key):assert key=='p';return [self.g]
    def find_sheet(self,t,name):
        assert (t,name)==('w','[PanelData]1')
        return SimpleNamespace(to_list=lambda j:self.data[:,j].tolist())
    def get_lt_str(self,k):return self.strings.get(k,'')
    def set_lt_str(self,k,v):self.strings[k]=v
    def lt_exec(self,c):
        if m:=re.fullmatch(r'(spiPR[a-f0-9]+)=-1;',c):self.vars[m[1]]=-1
        elif m:=re.fullmatch(r'get (PanelData_[BD]) -l (spiPR[a-f0-9]+);',c):
            if not self.no_get:self.vars[m[2]]=next(p.code for p in self.layer.plots if p.name==m[1])
        elif m:=re.fullmatch(r'layer.plot([12]).line.sortx=([01]);',c):
            if not self.no_sort:self.layer.plots[int(m[1])-1].sorted=int(m[2])
        elif m:=re.fullmatch(r'del -v (spiPR[a-f0-9]+);',c):self.vars.pop(m[1],None)
        else:raise ValueError('unexpected adapter command '+c)
    def lt_float(self,c):
        if c.startswith('run.LoadOC('):return 0
        if m:=re.fullmatch(r'spi_saved_lens_plot\(([01]),0,0,0\)',c):
            i=int(m[1]);self.strings.update(spiLensPlotX=self.x[i],spiLensPlotY=self.y[i],spiLensPlotRows=self.rows[i]);return 1
        if m:=re.fullmatch(r'layer.plot([12]).line.sortx',c):return self.layer.plots[int(m[1])-1].sorted
        return self.vars.get(c,-3)


@pytest.mark.parametrize('variant',['ok','lost-step','wrong-vertical','resorted','wrong-X','other-Y','lost-group','cropped-rows','altered-precision','altered-prevalence','get-failed','unsupported-sort'])
def test_stored_connection_and_real_bindings_are_checked_not_just_AP(tmp_path,variant):
    d,_,p=bundle(tmp_path,[1,0,0,0],[4]*4)
    _,vals=curve_table(d/p['source'],p);op=Host(vals)
    if variant=='unsupported-sort':
        op.no_sort=True
        with pytest.raises(ValueError):native(op,op.g,p)
        return
    native(op,op.g,p)
    assert [(v.code,v.sorted) for v in op.layer.plots]==[(11,0),(11,0)]
    assert not op.vars and np.array_equal(vals,op.data)
    if variant=='lost-step':op.layer.plots[0].code=1
    elif variant=='wrong-vertical':op.layer.plots[0].code=12
    elif variant=='resorted':op.layer.plots[0].sorted=1
    elif variant=='wrong-X':op.x[0]='Other_A'
    elif variant=='other-Y':op.y[0]='PanelData_D'
    elif variant=='lost-group':op.layer.plots[-1].group=0
    elif variant=='cropped-rows':op.rows[0]='1:-1:1:-1'
    elif variant=='altered-precision':op.data[0,1]=.50
    elif variant=='altered-prevalence':op.data[-1,3]=.50
    elif variant=='get-failed':op.no_get=True
    if variant=='ok':native(op,op.g,p,verify=True)
    else:
        with pytest.raises(ValueError):native(op,op.g,p,verify=True)
    assert not op.vars


def test_real_create_dispatches_generated_step_after_native_group_and_reopen_reads_it(tmp_path):
    from unittest.mock import Mock,patch
    from origin_native import create,verify_axes
    dest,report,p=bundle(tmp_path,[0,1,0,1],[4,3,2,1]);f=dest/p['source']
    g=Graph([Mock()]);op=Mock();op.new_graph.return_value=g;calls=[]
    def add(sheet,y,x,*,type,colyerr):calls.append((x,y,type,colyerr));return SimpleNamespace()
    g[0].add_plot.side_effect=add
    sequence=[]
    with (patch('origin_native.style_graph'),patch('origin_layers.fresh_axes'),
          patch('origin_series.native_line_group',side_effect=lambda *args,**kw:sequence.append('group')),
          patch('origin_pr_curve.native',side_effect=lambda *args,**kw:sequence.append(('connection',kw.get('verify',False))))):
        result=create(op,f,p,{'colors':['#123344','#556677']},{})
    assert result is g and calls==[(0,1,'l',-1),(2,3,'l',-1)]
    assert sequence==['group',('connection',False)] and p['native_line_group']['datasets']==['PanelData_B','PanelData_D']
    with patch('origin_pr_curve.native',side_effect=ValueError('stop at actual PR readback boundary')) as read:
        with pytest.raises(ValueError,match='actual PR'):verify_axes(g,p,op=op)
        assert read.call_args.args==(op,g,p) and read.call_args.kwargs=={'verify':True}


def test_explicit_straight_can_remain_two_independent_editable_lines(tmp_path):
    dest,report,p=bundle(tmp_path,[1,0,0,0],[4]*4,dict(pr_connection='straight',group_curves='off'))
    _,vals=curve_table(dest/p['source'],p);op=Host(vals)
    for plot in op.layer.plots:plot.group=0;plot.code=11
    native(op,op.g,p);native(op,op.g,p,verify=True)
    assert [v.code for v in op.layer.plots]==[1,1] and report['precision_recall_display']['curve_area']==.625
    op.layer.plots[0].group=1
    with pytest.raises(ValueError,match='group'):native(op,op.g,p,verify=True)


@pytest.mark.parametrize('choice',['step_horizontal','straight'])
@pytest.mark.skipif(sys.platform!='win32' or os.environ.get('SPI_TEST_PRIVATE_ORIGIN')!='1',
                    reason='requires explicitly authorized private Windows OriginPro')
def test_private_origin_reopens_real_pr_connections_and_original_group_cells(tmp_path,choice):
    from origin_native import prepare,reopen,verify_table
    from origin_session import origin_session
    d,report,p=bundle(tmp_path,[1,0,0,0],[4]*4,{'pr_connection':choice})
    src=d/p['source'];project=tmp_path/'pr.opju'
    with origin_session() as op:
        g,_=prepare(op,p,src,project,{'colors':['#0072B2','#D55E00']},{},native_only=True)
        g=reopen(op,project,g.name)
        native(op,g,p,verify=True)
        assert [x.group for x in g[0].plot_list()]==[1,2]
        np.testing.assert_allclose(verify_table(op,src,p,return_values=True),[[1,.25,1,.25],[0,1,0,.25]])
    assert project.is_file()
