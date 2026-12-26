# SPDX-License-Identifier: MIT
"""Measured rows only. The two available standards do not establish chemical states."""
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request
from origin_analysis import analyze, derive

REQ="按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
JOB={"id":"LCF","mode":"xanes_lcf","source":"data.csv","x":"E","y":"sample","series":["A","B"],
     "axes":["Energy (eV)","Absorption"],"columns":{"E":"Photon energy (eV)","sample":"Observed scan","A":"Ref 1","B":"Ref 2"}}


def case(root,*,reverse=False,params=None,cfg=None):
    x=np.array([0,.4,1.2,1.6,2,2.5,3.2,4,5,6.4]);a=np.exp(-x/3);b=np.exp(-((x-3)/2)**2)
    w=np.where((1<=x)&(x<=4),.27,.85);y=w*a+(1-w)*b
    rows=np.column_stack([x,y,a,b]);rows=rows[::-1] if reverse else rows
    src=root/'data.csv';config=root/'jobs.json'
    with src.open('w',newline='',encoding='utf8') as f:
        writer=csv.writer(f);writer.writerow(JOB['columns'].values());writer.writerows(rows)
    job=JOB|(params or {});config.write_text(json.dumps({"jobs":[job],**(cfg or {})}),encoding='utf8')
    return rows,config,src


@pytest.mark.parametrize('reverse',[False,True])
def test_fitted_data_and_residual_share_the_requested_observed_window(tmp_path,reverse):
    rows,cfg,src=case(tmp_path,reverse=reverse,params={'window':[1,4.1],'colors':['#111111']*4})
    orig=src.read_bytes();out=tmp_path/'derived';r=run_request(REQ,sources=[cfg],destination=out)
    assert r['status']=='succeeded' and src.read_bytes()==orig
    report=json.loads((out/'analysis.json').read_text())['lcf'];v=report['results'];scope=v['fit_scope']
    assert report['source_sha256']==hashlib.sha256(orig).hexdigest()
    assert not json.loads((out/'handoff.json').read_text())['host_started']
    assert v['fractions']==pytest.approx({'A':.27,'B':.73},abs=1e-8)
    assert scope['energy_unit']=='eV' and scope['source_energy_column']=='Photon energy (eV)'
    assert scope['unit_evidence']==['source_header']
    assert scope['input_points']==10 and scope['fitted_points']==6 and scope['input_range']==[0,6.4]
    assert scope['requested_window']==[1,4.1] and scope['fitted_range']==[1.2,4]
    fit=np.loadtxt(out/'LCF.csv',delimiter=',',skiprows=1);res=np.loadtxt(out/'LCF_residual.csv',delimiter=',',skiprows=1)
    keep=rows[(rows[:,0]>=1)&(rows[:,0]<=4.1)]
    np.testing.assert_array_equal(fit[:,:2],keep[:,:2]);np.testing.assert_array_equal(res[:,0],keep[:,0])
    np.testing.assert_allclose(fit[:,3:],keep[:,2:]*[.27,.73],atol=1e-8);np.testing.assert_allclose(res[:,1],fit[:,1]-fit[:,2])
    assert np.sqrt((res[:,1]**2).mean())==pytest.approx(v['rmse'])


@pytest.mark.parametrize('params,msg',[
    ({'window':[3,2]},'increasing'),({'window':[0,False]},'increasing'),({'window':'1,5'},'increasing'),
    ({'window':[-.1,2]},'outside'),({'window':[.01,.39]},'two distinct'),({'window':[.35,.43]},'two distinct'),
    ({'energy_shift_eV':.5},'does not align'),({'alignment':'automatic'},'does not perform'),
    ({'normalization':'edge_step'},'does not perform'),({'fit_window':[1,2]},'use window'),
    ({'energy_unit':'keV'},'conflict'),({'axes':['Energy (keV)','mu']},'conflict'),
    ({'energy_unit':'meV'},'energy_unit'),({'axes':['Density (1/eV)','mu']},'energy'),
    ({'columns':dict(JOB['columns'],E='Time (s)'),'energy_unit':'eV'},'energy coordinate'),
    ({'series':['E','B']},'distinct'),({'y':'E'},'distinct'),({'series':['sample','B']},'independent'),
])
def test_no_silent_fit_for_impossible_scope_or_different_operation(tmp_path,params,msg):
    _,cfg,_=case(tmp_path,params=params);out=tmp_path/'derived'
    r=run_request(REQ,sources=[cfg],destination=out)
    assert r['status'] in ('needs_input','failed') and msg in json.dumps(r) and not out.exists()


@pytest.mark.parametrize('root_field',[{'window':[1,4]},{'normalization':'automatic'},{'energy_shift_eV':.5}])
def test_configured_window_or_transform_must_not_disappear_at_project_root(tmp_path,root_field):
    _,cfg,_=case(tmp_path,cfg=root_field);out=tmp_path/'out'
    assert run_request(REQ,sources=[cfg],destination=out)['status']=='needs_input' and not out.exists()
    with pytest.raises(ValueError,match='individual job'):analyze(cfg,out)
    assert not out.exists()


def test_rank_and_rmse_are_local_not_global():
    names=['E','sample','A','B'];x=np.arange(10.);a=x**2;b=np.where(x<6,a,np.cos(x))
    job={k:v for k,v in JOB.items() if k!='columns'};data=np.column_stack([x,.4*a+.6*b,a,b])
    _,r=derive(job,names,data)
    assert r['fractions']==pytest.approx({'A':.4,'B':.6}) and r['fit_scope']['energy_unit'] is None
    assert r['fit_scope']['display_axis_unit']=='eV'  # plot title is not calibration/provenance
    with pytest.raises(ValueError,match='Unidentifiable'):derive(job|{'window':[1,5]},names,data)


def test_half_step_registration_can_imitate_a_mixture_even_with_good_fit():
    x=np.linspace(-12,28,161);signal=lambda d:1/(1+np.exp(-(x-d)/3));a,b=signal(0),signal(1)
    job={k:v for k,v in JOB.items() if k!='columns'}
    def calc(y):
        return derive(job|{'alignment':'as_supplied','normalization':'none'},['E','sample','A','B'],np.column_stack([x,y,a,b]))[1]
    shifted=calc(signal(.5));true_mix=calc((a+b)/2)
    assert shifted['fractions']['A']==pytest.approx(.5,abs=.001) and 0<shifted['rmse']<.001
    assert true_mix['rmse']<1e-15
    assert 'not establish energy alignment' in shifted['fit_scope']['interpretation']
    assert 'no energy registration' in shifted['fit_scope']['preprocessing']


def test_as_supplied_kev_no_numeric_conversion():
    x=np.array([8.980,8.981,8.982,8.983,8.984]);a=np.arange(5.);b=a[::-1]
    job=JOB|{'columns':{'E':'Energy [keV]'},'axes':['Photon energy (keV)','mu'],'window':[8.981,8.983]}
    graphs,r=derive(job,['E','sample','A','B'],np.column_stack((x,.1*a+.9*b,a,b)))
    assert r['fit_scope']['energy_unit']=='keV' and r['fractions']['A']==pytest.approx(.1)
    np.testing.assert_array_equal(graphs[0][2][:,0],x[1:4])
