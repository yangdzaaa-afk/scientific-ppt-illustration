# SPDX-License-Identifier: MIT
"""Physical GITT samples: X is a clock, Y is a voltage, not a fresh diffusion estimate."""
import csv,hashlib,json,sys
from pathlib import Path
from unittest.mock import Mock
import numpy as np
import pytest
from openpyxl import Workbook
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from origin_native import table
from polarization_sources import inspect
from scientific_ppt import run_request,plan_request
Q='用 Origin 按这份配置绘制 GITT 电位–时间曲线，输出原生 OPJU。'
T=[0.,600.,600.,900.,1800.];V=[3650.,3500.,3510.,3550.,3570.]
H=lambda a:hashlib.sha256(np.asarray(a,dtype='<f8').tobytes()).hexdigest()
def setup(tmp,x='Total time (s)',y='Cell voltage (mV)',opts=None):
    raw=tmp/'sample.csv';cfg=tmp/'figures.json'
    with raw.open('w',newline='') as f:w=csv.writer(f);w.writerow([x,y]);w.writerows(zip(T,V))
    p={'id':'Pulse','technique':'GITT','source':raw.name,**(opts or {})};cfg.write_text(json.dumps({'figures':[{'panels':[p]}]},ensure_ascii=False))
    return raw,cfg,p
@pytest.mark.parametrize('x,y,opts,query,fx,fy',[
    ('Total time (s)','Cell voltage (mV)',{'x_unit':'hours','y_unit':'voltage'},Q,1/3600,.001),
    ('Time (min)','Ewe (mV vs Ag/AgCl (3 M KCl))',{'x_unit':'seconds','y_unit':'voltage'},Q,60,.001),
    ('Time (ms)','Voltage (µV)',{},Q+'横轴用秒。',.001,1e-6),
    ('Step time (s)','Voltage (V)',{},Q,1,1),
    ('Time (min)','Ewe (V vs Li/Li+)',{},Q+'纵轴用 mV，横轴用小时。',1/60,1e3),
    ('Time (h)','Cell voltage (mV)',{},Q+'横轴换算为秒。',3600,.001),
    ('Time (min)','Ewe (mV vs SCE)',{'axes':['Time (s)','E (mV vs SCE)']},Q,60,1),
    ('Original time','Original channel',{'time_unit':'s','potential_unit':'mV','potential_reference':'SCE'},Q,1,.001),
])
def test_native_data_and_clock_roles(tmp_path,x,y,opts,query,fx,fy):
    raw,cfg,p=setup(tmp_path,x,y,opts);original=raw.read_bytes();b=inspect(cfg,request=query)['panels'][0];c=b['curves'][0]
    h,n=table(raw,p|{'axes':b['axes']});np.testing.assert_allclose(n[:,0],np.array(T)*fx,rtol=3e-15);np.testing.assert_allclose(n[:,1],np.array(V)*fy,rtol=3e-15)
    assert list(n[:,0]).count(n[1,0])==2 and c['source_x_sha256']==H(T) and c['source_y_sha256']==H(V)
    assert c['plot_x_sha256']==H(n[:,0]) and c['plot_y_sha256']==H(n[:,1]) and h==[c['plot_x'],c['plot_y']]
    assert c['time_multiplier']==pytest.approx(fx) and c['voltage_multiplier']==pytest.approx(fy) and c['source_reference']==c['axis_reference']
    assert raw.read_bytes()==original
@pytest.mark.parametrize('x,y,opts,query',[
    ('Capacity (mAh)','Voltage (mV)',{},Q),('Date','Voltage (mV)',{'time_unit':'s'},Q),
    ('Time (s)','Current (mA)',{'potential_unit':'mV'},Q),('Time (s)','I (mA)',{'potential_unit':'mV'},Q),
    ('Time (s)','ΔE (mV)',{},Q),('Time (s)','Overpotential (mV)',{},Q),
    ('Time (s)','Tafel slope (mV/dec)',{},Q),('Time (s)','Voltage drop (mV)',{},Q),
    ('Step time (s)','Voltage (mV)',{'axes':['Total time (h)','Voltage (V)']},Q),
    ('Total time (s)','Voltage (mV)',{},Q+'横轴用 Step time (s)。'),
    ('Time (s)','Cell voltage (mV)',{'axes':['Time (h)','Potential (V vs RHE)']},Q),
    ('Time (s)','Ewe (mV vs SCE)',{'axes':['Time (h)','Potential (V vs Ag/AgCl)']},Q),
    ('Time (s)','Ewe (mV vs Ag/AgCl (3 M KCl))',{'axes':['Time (s)','Potential (V vs Ag/AgCl (sat. KCl))']},Q),
    ('Time (s)','Ewe (mV vs SCE)',{},Q+'纵轴用 E (V vs RHE)。'),
    ('Time (s)','Ewe (mV vs SCE)',{},Q+'并计算扩散系数。'),
    ('Time (s)','Voltage (V)',{},Q+'横轴用 V。'),('Time (s)','Voltage (V)',{'reference_offset_v':.2},Q),('Time (s)','Voltage (V)',{'potential_shift_v':.21},Q),
    ('Time (s)','Voltage (V)',{},Q+'请保留电压误差棒。'),
    ('Time (s)','Voltage (V)',{'curves':[{'x':0,'y':1,'xerr':2}]},Q),
])
def test_no_write_or_host_for_wrong_roles(tmp_path,monkeypatch,x,y,opts,query):
    raw,cfg,p=setup(tmp_path,x,y,opts);before=raw.read_bytes();w=Mock(side_effect=AssertionError('No native session'));monkeypatch.setattr('workflow_actions._origin_build',w);dest=tmp_path/'out.opju'
    r=run_request(query,sources=[cfg],destination=dest,allow_host=True);assert r['status']=='needs_input' and not dest.exists() and not w.called and raw.read_bytes()==before
@pytest.mark.parametrize('err,nums,factor',[('SD (mV)',[10.,12.,15.],.001),('SD (V)',[.01,.012,.015],1.)])
def test_excel_voltage_errors_are_not_time_errors(tmp_path,err,nums,factor):
    raw=tmp_path/'source.xlsx';w=Workbook();s=w.active;s.title='Selected';w.create_sheet('Other');s.append(['instrument']);s.append(['Ignore','Working electrode potential (mV vs SCE)',err,'Time (min)'])
    for x,y,e in zip([0,1.,1.],[100,400,360],nums):s.append([True,y,e,x])
    w.save(raw);w.close();p={'id':'G','technique':'GITT','source':raw.name,'x_unit':'seconds','curves':[dict(sheet='Selected',header_row=2,x=3,y=1,yerr=2,name='Sample A')]}
    head,v=table(raw,p);np.testing.assert_allclose(v,[[0,.1,.01],[60,.4,.012],[60,.36,.015]])
    c=p['polarization_basis'][0];assert c['yerr_multiplier']==factor and head==['Time (s)','Sample A','SD (V)'] and p['column_map'][0]['source_columns']==[3,1,2] and p['column_map'][0]['yerr']==2
def test_unknown_xlsx_uncertainty_and_extra_bare_columns(tmp_path):
    p,cfg,s=setup(tmp_path);p.write_text('Time (s),Voltage (mV),RSD (%)\n0,3000,1\n2,3100,2\n')
    with pytest.raises(ValueError):inspect(p,request='用 Origin 绘制 GITT 电压曲线')
    with pytest.raises(ValueError):table(p,s|{'curves':[dict(x=0,y=1,yerr=2)]})
def test_two_eligible_charts_and_presets_are_not_erased(tmp_path):
    p,cfg,s=setup(tmp_path,y='Voltage (V)');d=json.loads(cfg.read_text());d['preset']='look.json';d['figures'][0]['panels']+=[s|{'id':'Other','axes':['Total time (s)','Voltage (mV)']}]
    (tmp_path/'look.json').write_text(json.dumps({'axisLabels':{'gitt':{'x':{'seconds':'Total time (s)'},'y':{'voltage':'Voltage (V)'}}}}));cfg.write_text(json.dumps(d))
    b=inspect(cfg,request=Q);assert [p['axes'][1] for p in b['panels']]==['Voltage (V)','Voltage (mV)']
def test_origin_brief_never_calls_plotting_an_analysis(tmp_path):
    raw,cfg,s=setup(tmp_path);p=plan_request(Q,sources=[cfg]);b=p['source_binding'];assert b['mode']=='origin_gitt_trace' and '扩散系数' in b['delivery_boundary']
    assert b['parameters']['panels'][0]['first_curve']['voltage_multiplier']==.001

def test_negative_fit_intent_is_not_a_diffusion_fit(tmp_path):
    raw,cfg,p=setup(tmp_path)
    assert inspect(cfg,request=Q+'不要计算扩散系数。')['panels'][0]['table_rows']==5
