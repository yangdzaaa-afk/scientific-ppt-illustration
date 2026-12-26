# SPDX-License-Identifier: MIT
"""Default volts are an actual change of coordinate units, not a change of electrodes, sign, or current."""
import csv
import hashlib
import json
from copy import deepcopy
from pathlib import Path
import sys
from unittest.mock import Mock
import numpy as np
import pytest
from openpyxl import Workbook
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from polarization_sources import inspect
from polarization_voltage import requested
from origin_native import table
from scientific_ppt import plan_request,run_request
Q='用 Origin 将这份原始数据绘制成 CV 极化曲线，输出原生 OPJU。'
H=lambda a:hashlib.sha256(np.asarray(a,dtype='<f8').tobytes()).hexdigest()
X=[-450.,-125.,30.,-125.,-450.];Y=[-.2,-.1,.15,.3,.5]
def setup(tmp,x='E (mV vs Ag/AgCl)',y='I (mA)',item=None):
    p=tmp/'scan.csv'
    with p.open('w',newline='') as f:w=csv.writer(f);w.writerow([x,y]);w.writerows(zip(X,Y))
    spec={'id':'A','technique':'LSV','source':p.name,**(item or {})};cfg=tmp/'request.json';cfg.write_text(json.dumps({'figures':[{'panels':[spec]}]},ensure_ascii=False))
    return p,cfg,spec
@pytest.mark.parametrize('unit,choice,factor',[('mV',None,.001),('V',None,1.),('µV',None,1.e-6),('V','mV',1000.),('mV','µV',1000.),('µV','mV',.001),('mV','mV',1.)])
@pytest.mark.parametrize('raw',[False,True])
def test_coordinate_scaling_and_actual_workbook_column(tmp_path,unit,choice,factor,raw):
    p,cfg,spec=setup(tmp_path,x=f'E ({unit} vs Ag/AgCl)');req=Q+(f'横轴用 {choice}。' if choice else '')
    old=[f.read_bytes() for f in (p,cfg)];b=inspect(p if raw else cfg,request=req);q=b['panels'][0];c=q['curves'][0];target=choice or 'V'
    assert c['axis_reference']==c['source_reference']=='Ag/AgCl' and c['voltage_unit']==target and c['source_voltage_unit']==unit
    assert c['voltage_multiplier']==pytest.approx(factor) and c['source_x_sha256']==H(X)
    head,arr=table(p,spec|{'axes':q['axes']});assert head[0]==f'E ({target} vs Ag/AgCl)' and q['axes']==[head[0],'I (mA)']
    np.testing.assert_allclose(arr[:,0],[x*factor for x in X],rtol=3e-15);np.testing.assert_array_equal(arr[:,1],Y)
    assert c['plot_x_sha256']==H(arr[:,0]) and q['numbers_sha256']==H(arr)
    assert old==[f.read_bytes() for f in (p,cfg)]

@pytest.mark.parametrize('req,unit',[('电压一般是伏V，不用毫伏','V'),('横轴使用毫伏','mV'),('电位单位为 µV','µV'),('将横轴从 mV 换算为 V','V'),('横轴用 E (µV vs SCE)','µV'),('不要使用毫伏','V')])
def test_requested_units(req,unit):assert requested(req)==unit

@pytest.mark.parametrize('text',['横轴用 mV，电位单位为 V','横轴用毫伏，不用毫伏','横轴用 kV'])
def test_conflicting_or_unsupported_display_units(text):
    with pytest.raises(ValueError):requested(text)

@pytest.mark.parametrize('hdr,opts,extra',[
    ('E channel',{},''),('E (mV vs SCE)',{'x_unit':'rhe','y_unit':'geometricArea'},''),
    ('E (mV vs Ag/AgCl)',{},'参比用 RHE。'),('E (mV vs Ag/AgCl)',{},'将 mV 换算为 V vs RHE。'),
    ('E (mV vs Ag/AgCl)',{},'同时保留横轴误差棒。'),('E (mV vs Ag/AgCl)',{'xerr':'SD E'},''),
    ('E (mV vs Ag/AgCl)',{'curves':[{'x':0,'y':1,'xerr':2}]},''),
    ('E (mV vs SCE)',{'axis_options':{'x':{'range':[-500,200]}}},''),
    ('E (V vs SCE)',{'axes':['E (V vs SCE)','I (mA)'],'axis_options':{'x':{'range':[.1,.25]}}},'横轴用 mV。'),
    ('E (V vs SCE)',{'axes':['E (V vs Ag/AgCl)','I (mA)']},''),
])
def test_no_native_call_on_unbound_scientific_requests(tmp_path,monkeypatch,hdr,opts,extra):
    p,cfg,s=setup(tmp_path,hdr,item=opts);w=Mock(side_effect=AssertionError('no host'));monkeypatch.setattr('workflow_actions._origin_build',w)
    dest=tmp_path/'candidate.opju';r=run_request(Q+extra,sources=[cfg],destination=dest,allow_host=True)
    assert r['status']=='needs_input' and not w.called and not dest.exists()

def test_mixed_units_one_electrode_keep_each_series_and_y_error(tmp_path):
    p=tmp_path/'file.xlsx';w=Workbook();sh=w.active;sh.title='Used';w.create_sheet('Ignored')
    sh.append(['E (mV vs Ag/AgCl)','I (mA)','SD (mA)','E (V vs Ag/AgCl)','Other current (mA)'])
    err=[.01,.02,.03,.04,.05]
    for x,y,e in zip(X,Y,err):sh.append([x,y,e,x/1000,-y])
    w.save(p);w.close();item={'id':'A','technique':'CV','sheet':'Used','curves':[{'x':0,'y':1,'yerr':2,'name':'A'},{'x':3,'y':4,'name':'B'}]}
    h,v=table(p,item);np.testing.assert_allclose(v[:,0],np.array(X)/1000);np.testing.assert_array_equal(v[:,1],Y);np.testing.assert_array_equal(v[:,2],err);np.testing.assert_array_equal(v[:,4],-np.array(Y));np.testing.assert_allclose(v[:,3],v[:,0])
    assert [m['yerr'] for m in item['column_map']]==[2,-1] and all('mV' not in h[i] for i in (0,3))
    assert [e['voltage_multiplier'] for e in item['polarization_basis']]==[.001,1.]

def test_explicit_source_declaration_and_configured_scale_not_guesswork(tmp_path):
    p,cfg,spec=setup(tmp_path,'Instrument E',item={'potential_unit':'mV','potential_reference':'SCE'})
    a=inspect(cfg);v=a['panels'][0]['curves'][0];assert v['source_voltage_unit']=='mV' and v['axis_reference']=='SCE' and v['plot_x']=='Instrument E (V) vs SCE'
    with pytest.raises(ValueError):inspect(p,request=Q)
    p,cfg,spec=setup(tmp_path,'E (mV vs SCE)',item={'axes':['Potential (mV vs SCE)','I (mA)']})
    assert inspect(cfg)['panels'][0]['curves'][0]['voltage_multiplier']==1.
    assert inspect(cfg,request=Q+'电压一般是伏V，不用毫伏。')['panels'][0]['curves'][0]['voltage_multiplier']==.001

def test_bare_plan_and_true_authorized_host_branch_have_same_role(tmp_path,monkeypatch):
    p,cfg,s=setup(tmp_path);b=plan_request(Q,sources=[p])['source_binding'];assert b['mode']=='origin_polarization' and b['parameters']['panels'][0]['first_curve']['voltage_multiplier']==.001
    receipt=[]
    def record(src,out,*,polarization_binding):
        assert src==p;receipt.append(polarization_binding);out.write_bytes(b'ephemeral sentinel; not OPJU');return out
    monkeypatch.setattr('workflow_actions._origin_build',record);dest=tmp_path/'adapter.opju';r=run_request(Q,sources=[p],destination=dest,allow_host=True)
    assert r['status']=='succeeded' and receipt[0]['raw_technique']=='CV' and receipt[0]['panels'][0]['axes'][0]=='E (V vs Ag/AgCl)'
