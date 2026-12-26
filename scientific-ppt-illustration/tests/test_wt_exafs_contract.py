# SPDX-License-Identifier: MIT
from pathlib import Path
import sys,json
from hashlib import sha256
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from origin_special import wavelet
from origin_analysis import analyze,derive
from scientific_ppt import plan_request,run_request
from wt_exafs_contract import settings
Q='只执行这份 WT-EXAFS 小波分析配置，保留派生矩阵和报告，不启动 Origin'
def job(**kwargs):
    return dict(dict(id='W', mode='wt_exafs', source='ordered.csv', k='k',chi='chi', kweight=2,kernel='morlet',width=4,r_grid=[.75,3.5,9]),**kwargs)
def fixture(tmp,args):
    k=np.arange(173)*.05;v=np.sin(2*k*2.15)+.07*np.cos(2*k)
    raw=np.c_[k,v*k**2,v,10*k];spec=tmp/'jobs.json';src=tmp/'ordered.csv'
    np.savetxt(src,raw,delimiter=',',header='k,k^2*chi(k),chi,k (nm^-1)',comments='',fmt='%.15g')
    spec.write_text(json.dumps({'jobs':[args]}));return spec,src
def truth(k,y,grid,width):
    return np.array([np.sqrt(r)*(k[1]-k[0])/(width*np.sqrt(2*np.pi))*np.abs(np.exp(2j*r*(k[:,None]-k)-.5*(r*(k[:,None]-k)/width)**2)@y) for r in grid])
@pytest.mark.parametrize('kernel',['morlet','cauchy'])
def test_input_window_before_transform_not_crop(tmp_path,kernel):
    j=job(k_range=[2.02,6.03],delta_k=.05,k_unit='Å⁻¹',output_columns=24,kernel=kernel)
    if kernel=='cauchy':del j['width'];j['order']=30
    config,src=fixture(tmp_path,j);orig=sha256(src.read_bytes()).hexdigest()
    b=plan_request(Q,sources=[config]);decl=b['source_binding']['parameters']['jobs'][0]['wt_declaration'];assert decl['requested_k_range']==j['k_range']
    out=tmp_path/'ok';state=run_request(Q,sources=[config],destination=out);assert state['status']=='succeeded',state['nodes']
    analysis=json.loads((out/'analysis.json').read_text())['w'];actual=analysis['results']
    assert analysis['source_sha256']==orig==sha256(src.read_bytes()).hexdigest()
    data=np.loadtxt(src,delimiter=',',skiprows=1);selected=(data[:,0]>=2.02)&(data[:,0]<=6.03);k=data[selected,0];chi=data[selected,2]*k**2
    assert actual['used_k_range']==[k[0],k[-1]] and actual['input_samples']==len(k) and actual['source_samples']==len(data)
    assert actual['applied_weight']==2 and actual['target_weight']==2 and actual['resampled'] is actual['phase_corrected'] is False
    compare=json.loads((out/'handoff.json').read_text())['jobs'][0]['wt_grid'];assert compare['used_k_range']==actual['used_k_range'] and compare['output_columns']==24
    m=np.loadtxt(out/'W.csv',delimiter=',');r=np.linspace(*j['r_grid'])
    if kernel=='morlet':m0=truth(k,chi,r,4)[:,:24]
    else:
        # Independent direct positive-bin sums (no FFT or calls into WT).
        n=1<<(2*len(k)-1).bit_length();p=np.arange(1,n//2);ang=2*np.pi*p/n
        spectrum=np.exp(-1j*ang[:,None]*np.arange(len(k)))@chi
        f=np.pi*p/(n*.05*r[:,None]);w=np.exp(30*(np.log(f)-f+1))
        m0=np.abs((w*spectrum)@np.exp(1j*ang[:,None]*np.arange(24))/n)
    np.testing.assert_allclose(m,m0,atol=1e-10)
    pnl=json.loads((out/'request.json').read_text())['figures'][0]['panels'][0];assert pnl['xymap']==[k[0],k[23],r[0],r[-1]]
@pytest.mark.parametrize('updates,match',[({'k_range':[2,1]},'k_range'),({'k_range':[False,4]},'k_range'),({'k_range':[-1,4]},'k_range'),({'k_range':[2,2.03]},'16'),({'k_range':[2,100]},'beyond'),({'delta_k':.1},'spacing'),({'delta_k':True},'spacing'),({'k':'k (nm^-1)'},'unit conversion'),({'k_unit':'1/nm'},'k_unit'),({'axes':['k (Å)','R (Å)']},'units'),({'axes':['k','R (nm)']},'conversion'),({'axes':['k','R (Å⁻²)']},'axes'),({'axes':['k','phase-corrected R (Å)']},'phase'),({'chi':'k^2*chi(k)'},'input_weight'),({'chi':'k'},'distinct'),({'phase_corrected':True},'phase'),({'dk':1},'Unsupported'),({'interpolate':True},'Unsupported')])
def test_refuse_unavailable_or_wrong_scientific_boundary(tmp_path,updates,match):
    cfg,_=fixture(tmp_path,job(**updates));out=tmp_path/'none'
    with pytest.raises(ValueError,match=match):analyze(cfg,out)
    assert not out.exists()
@pytest.mark.parametrize('cols',[['k','chi'],{'k':'k','chi':'chi'}])
def test_legacy_and_projected_columns(tmp_path,cols):
    j=job(columns=cols,axes=['k (1/Å)','未作相位校正 R (Å)'])
    cfg,src=fixture(tmp_path,j);out=tmp_path/'valid';analyze(cfg,out)
    a=json.loads((out/'analysis.json').read_text())['w']['results']
    assert a['requested_k_range'] is None and a['used_k_range']==a['source_k_range'] and a['source_chi_column']=='chi'
    j['columns']={'k':'k (nm^-1)','chi':'chi'};cfg.write_text(json.dumps({'jobs':[j]}))
    with pytest.raises(ValueError,match='unit conversion'):analyze(cfg,tmp_path/'none')
def test_window_placement_and_named_request_do_not_silently_run_other_tasks(tmp_path):
    j=job();cfg,_=fixture(tmp_path,j);cfg.write_text(json.dumps({'jobs':[j],'k_range':[3,7]}))
    out=tmp_path/'none';assert run_request(Q,sources=[cfg],destination=out)['status']=='needs_input'
    cfg.write_text(json.dumps({'jobs':[j,{'id':'PCA','mode':'pca','source':j['source'],'features':['k','chi']}]}))
    assert run_request(Q,sources=[cfg],destination=out)['status']=='needs_input'
    cfg.write_text(json.dumps({'jobs':[j]}))
    assert run_request(Q+'，再插值到0.01',sources=[cfg],destination=out)['status']=='needs_input' and not out.exists()

@pytest.mark.parametrize('name', ['channel A (repeat 2)','frame M (repeat 2)'])
def test_channel_identifier_is_not_a_unit(name):
    d=settings(job(k='K',chi='Y',columns={'K':name,'Y':'amplitude'},k_unit='1/Å'))
    assert d['source_k_column']==name and d['k_unit_basis']=='explicit job.k_unit'
@pytest.mark.parametrize('unit',['Å^-10','A^-10','m^-1','m','1/Å^2','1/Å^-1','Å^-1.5','Å^-1e2'])
def test_explicit_nonreciprocal_angstrom_or_unconverted_metre(unit):
    with pytest.raises(ValueError):
        settings(job(k=f'k ({unit})'))


def test_missing_source_stays_a_reviewable_input_error(tmp_path):
    j=job();del j["source"];cfg=tmp_path/"missing-source.json"
    cfg.write_text(json.dumps({"jobs":[j]}));out=tmp_path/"none"
    state=run_request(Q,sources=[cfg],destination=out)
    assert state["status"]=="needs_input" and not out.exists()
