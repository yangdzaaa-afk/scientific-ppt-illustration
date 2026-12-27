# SPDX-License-Identifier: MIT
from pathlib import Path
import sys,json
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from exafs_fourier import requested,settings,transform
Q='只执行这份 EXAFS 傅里叶变换配置，k 为 2–8 Å⁻¹，原权重2、目标权重2，Δk=0.125 Å⁻¹，使用全区间 Hann 窗，FFT 256点，采用exp(−2ikR)和Δk/√π，输出派生表和报告，不启动 Origin。'
def case(tmp):
    par=requested(Q);k=np.arange(81)/8;sig=.4*np.sin(2*1.7*k+.35)+.19*np.cos(2*3.1*k)
    tab=tmp/'obs.csv';np.savetxt(tab,np.c_[k,k*k*sig],delimiter=',',comments='',header='k (Å⁻¹),k²χ(k)',fmt='%.17g')
    j=dict(par,id='Obs',mode='exafs_ft',source=tab.name,k='k (Å⁻¹)',chi='k²χ(k)')
    return j,k,sig
def test_signed_complex_ft_against_independent_nonzero_origin_sum(tmp_path):
    j,k,s=case(tmp_path);p=tmp_path/'jobs.json';p.write_text(json.dumps({'jobs':[j]}));r=run_request(Q,sources=[p],destination=tmp_path/'out')
    assert r['status']=='succeeded',r['nodes']
    out=tmp_path/'out';kfile=np.loadtxt(out/'Obs_k.csv',delimiter=',',skiprows=1);rad=np.loadtxt(out/'Obs_R.csv',delimiter=',',skiprows=1)
    mask=(k>=2)&(k<=8);xx=k[mask];amp=(s*k*k)[mask];w=.5-.5*np.cos(2*np.pi*np.arange(len(xx))/(len(xx)-1));R=rad[:,0]
    got=.125/np.sqrt(np.pi)*(np.exp(-2j*R[:,None]*xx)@(w*amp))
    np.testing.assert_allclose(kfile,np.c_[xx,amp,w*amp],atol=3e-14)
    np.testing.assert_allclose(rad,np.c_[np.pi*np.arange(129)/32,abs(got),got.real,got.imag],atol=1e-12)
    report=json.loads((out/'analysis.json').read_text())['obs']['results']
    assert report['additional_weight']==0 and not report['phase_corrected'] and not report['resampled']
def test_raw_chi_and_already_weighted_independent_signals_agree(tmp_path):
    j,k,s=case(tmp_path);r={}
    for n,heading in [(0,'χ(k)'),(1,'kχ(k)'),(2,'k²χ(k)')]:
        panels=[];t={j['k']:k,heading:s*k**n}
        scope=transform(dict(j,chi=heading,input_weight=n),t.get,lambda name,axes,x,ys:panels.append(ys))
        assert scope['additional_weight']==2-n
        r[n]=panels[-1]['Imaginary']
    np.testing.assert_allclose(r[0],r[1],atol=1e-14);np.testing.assert_allclose(r[0],r[2],atol=1e-14)
@pytest.mark.parametrize('op',['wrong_weight','unknown_signal','fit','energy','missing_window','nonuniform','reversed','gap','duplicate','invent_edge','bad_convention','truncate','phase','resample','prose_contradiction','global_change'])
def test_no_fabrication_no_fallback(tmp_path,op):
    j,k,s=case(tmp_path);conf={'jobs':[j]};q=Q
    if op=='wrong_weight':j['input_weight']=0
    if op=='unknown_signal':j['chi']='signal'
    if op=='fit':j['chi']='Fit χ(k)'
    if op=='energy':j['k']='Energy (eV)'
    if op=='missing_window':del j['window']
    if op=='bad_convention':j['convention']='positive'
    if op=='truncate':j['nfft']=32;q=q.replace('256','32')
    if op=='phase':j['phase_corrected']=True
    if op=='resample':j['resample']=True
    if op=='prose_contradiction':q=q.replace('256','512')
    if op=='global_change':conf['k_range']=[0,10]
    if op=='invent_edge':j['k_range']=[2.01,8];q=q.replace('2–8','2.01–8')
    if op in ('nonuniform','reversed','gap','duplicate'):
        if op=='nonuniform':k[18]+=.015
        if op=='reversed':k=k[::-1]
        if op=='gap':k=np.delete(k,20)
        if op=='duplicate':k[22]=k[21]
        np.savetxt(tmp_path/'obs.csv',np.c_[k,np.ones(len(k))],header='k (Å⁻¹),k²χ(k)',delimiter=',',comments='')
    p=tmp_path/'jobs.json';p.write_text(json.dumps(conf));o=tmp_path/'out';state=run_request(q,sources=[p],destination=o)
    assert state['status']!='succeeded' and not o.exists()
