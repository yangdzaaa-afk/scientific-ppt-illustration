# SPDX-License-Identifier: MIT
"""Same retained matrix extent need not mean the same WT input or preprocessing."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request, _brief_result

Q="只执行这份 WT-EXAFS 小波分析配置，保留派生矩阵和报告，不启动 Origin"

def inputs(tmp):
    k=1+np.arange(41)*.2
    signal=np.cos(2.7*k)*np.exp(-k/15)+.13*np.sin(3*k)
    raw=tmp/'measurement.csv'
    np.savetxt(raw,np.c_[k,signal,k*signal],delimiter=',',header='k,chi,k*chi(k)',comments='',fmt='%.17g')
    end=21
    base=dict(id="Short",mode="wt_exafs",source=raw.name,k="k",chi="chi",kernel="morlet",width=2.8,kweight=1,
              k_range=[1,float(k[end-1])],r_grid=[.65,2.85,8],k_unit="1/Å",output_columns=16,quantity="Magnitude",unit="a.u.")
    def direct(n):
        r=np.linspace(*base['r_grid'])[:,None,None]
        u=r*(k[:16,None]-k[:n])
        return (np.sqrt(r[:,:,0])*.2/(2.8*np.sqrt(2*np.pi)))*abs(np.sum(np.exp(2j*u-.5*(u/2.8)**2)*(k[:n]*signal[:n]),axis=-1))
    ref_file=tmp/'separate-direct-sum.csv'
    np.savetxt(ref_file,direct(end),delimiter=',',fmt='%.17g')
    ref=dict(source=ref_file.name,kernel='morlet',width=2.8,kweight=1,xymap=[1,float(k[15]),.65,2.85])
    cond=dict(used_k_range=[1,float(k[end-1])],delta_k=.2,input_samples=end,input_weight=0,
              phase_corrected=False,resampled=False,window='none',normalization='none')
    return base,ref,cond,direct

def command(tmp,jobs,**opts):
    cfg=tmp/'jobs.json';cfg.write_text(json.dumps(dict(jobs=jobs,**opts)),encoding='utf-8')
    hashes={f:sha256(f.read_bytes()).hexdigest() for f in tmp.iterdir() if f.is_file()}
    out=tmp/'derived'
    state=run_request(Q,sources=[cfg],destination=out)
    assert {f:sha256(f.read_bytes()).hexdigest() for f in hashes}==hashes
    return state,out

def read(out,key):
    return json.loads((out/'analysis.json').read_text())[key.lower()]['results']

@pytest.mark.parametrize('end, declaration, extras, status', [
    (5,'full',{},'matched'), (9,'full',{},'conflict'), (5,'none',{},'unverified'),
    (5,{'used_k_range':[1,5]}, {}, 'unverified'), (9,{'used_k_range':[1,5]}, {}, 'conflict'),
    (5,'full',{'window':'hann'},'conflict'), (5,'full',{'normalization':'panel_max'},'conflict'),
    (5,'full',{'input_weight':1},'conflict'), (5,'full',{'delta_k':.21},'conflict'),
    (5,'full',{'resampled':True},'conflict'), (5,'full',{'phase_corrected':True},'conflict'),
    (5,'full',{'window':'unknown'},'unverified'),(5,'full',{'normalization':None},'unverified'),
])
def test_actual_request_keeps_cell_metrics_and_condition_status(tmp_path,end,declaration,extras,status):
    base,ref,cond,direct=inputs(tmp_path)
    if declaration!='none':ref['conditions']=dict(cond if declaration=='full' else declaration,**extras)
    state,out=command(tmp_path,[dict(base,k_range=[1,end],reference_matrix=ref)])
    assert state['status']=='succeeded'
    a=read(out,'Short');c=a['comparison'];assert c['condition_check']['status']==status
    d=direct(21) if end==5 else direct(41)
    np.testing.assert_allclose(np.loadtxt(out/'Short.csv',delimiter=','), d, atol=1e-13)
    assert c['cells']==128 and c['max_abs_error']==pytest.approx(abs(d-direct(21)).max(),abs=1e-13)
    assert c['rmse']==pytest.approx(np.sqrt(np.mean((d-direct(21))**2)),abs=1e-13)
    if end==9 and declaration=='full':assert set(c['condition_check']['differing'])=={'used_k_range','input_samples'}
    if declaration=='none':assert set(c['condition_check']['missing'])==set(cond)
    brief=_brief_result(state)['result']['metadata']['report']['wt_condition_summary']
    assert brief['checks'][0]['status']==status and brief['checks'][0]['rmse']==c['rmse']

@pytest.mark.parametrize('bad',[
    {'input_weight':False},{'delta_k':True},{'input_samples':21.0},{'used_k_range':[1,True]},
    {'resampled':0},{'phase_corrected':'false'},{'window':False},{'interpolated':False}
])
def test_malformed_reference_condition_never_passes(tmp_path,bad):
    base,ref,cond,_=inputs(tmp_path);ref['conditions']=dict(cond,**bad)
    state,out=command(tmp_path,[dict(base,reference_matrix=ref)])
    assert state['status'] in ('failed','needs_input') and not out.exists()

def test_misplaced_extra_declaration_not_evidence_and_diagnostics_survive(tmp_path):
    job,ref,cond,_=inputs(tmp_path)
    state,out=command(tmp_path,[dict(job,reference_matrix=dict(ref,conditions=cond,window='hann'))])
    assert state['status']=='succeeded'
    c=read(out,'Short')['comparison'];assert c['rmse']<1e-13 and c['condition_check']['status']=='unverified'
    assert c['condition_check']['unassessed_reference_fields']==['window']

@pytest.mark.parametrize("mode,norm,status", [
    ("shared","none","refuse"),("shared","panel_max","conflict"),("independent","none","conflict"),
    ("independent","panel_max","conflict"),
])
def test_raw_scale_guards_and_relative_patterns_preserve_original_matrices(tmp_path,mode,norm,status):
    job,_,_,direct=inputs(tmp_path);long=dict(job,id='Long',k_range=[1,9])
    state,out=command(tmp_path,[job,long],scale_groups=[dict(panels=['Short','Long'],mode=mode,normalization=norm)])
    if status=='refuse':
        assert state['status']=='failed' and 'used_k_range' in str(state['nodes']) and not out.exists()
        return
    assert state['status']=='succeeded'
    for key,n in [('Short',21),('Long',41)]:
        scale=read(out,key)['scale']
        assert scale['condition_check']['status']==status
        assert set(scale['condition_check']['different_within_group'])=={'input_samples','used_k_range'}
        assert not scale['shared_input_mapping']
        m=np.loadtxt(out/(key+'.csv'),delimiter=',');np.testing.assert_allclose(m,direct(n),atol=1e-13)
        if norm=='panel_max':
            np.testing.assert_allclose(np.loadtxt(out/scale['display_matrix'],delimiter=','),m/m.max())
            assert scale['divisor']==pytest.approx(m.max()) and scale['raw_matrix']==key+'.csv'
    brief=_brief_result(state)['result']['metadata']['report']['wt_condition_summary']
    assert brief['counts']=={'conflict':2}

def test_share_actual_window_not_spelling_display_crop_or_source_identity(tmp_path):
    j,_,_,direct=inputs(tmp_path)
    # Slightly different requested range; same retained input samples. Only a
    # display crop and the measured values differ; do not compare source hashes.
    k,v=np.loadtxt(tmp_path/j['source'],delimiter=',',skiprows=1)[:,:2].T
    np.savetxt(tmp_path/'replicate.csv',np.c_[k,2*v],delimiter=',',header='k,chi',comments='')
    other=dict(j,id='Other',source='replicate.csv',k_range=[1,5.04],output_columns=14)
    state,out=command(tmp_path,[j,other],scale_groups=[{'panels':['Short','Other']}])
    assert state['status']=='succeeded'
    a,b=(read(out,n)['scale'] for n in ('Short','Other'))
    assert a['domain']==b['domain'] and b['condition_check']['status']=='matched' and b['shared_input_mapping']
    np.testing.assert_allclose(np.loadtxt(out/'Other.csv',delimiter=','),2*direct(21)[:,:14],atol=1e-13)

def test_equal_effective_weight_with_different_input_weight_is_not_equal_provenance(tmp_path):
    j,ref,cond,_=inputs(tmp_path)
    state,out=command(tmp_path,[dict(j,chi='k*chi(k)',input_weight=1,reference_matrix=dict(ref,conditions=cond))])
    assert state['status']=='succeeded';c=read(out,'Short')['comparison']
    assert c['rmse']<1e-13 and c['condition_check']['status']=='conflict'
    assert set(c['condition_check']['differing'])=={'input_weight'}

def test_large_brief_keeps_bounded_summary_and_all_outcomes_in_report(tmp_path):
    job,ref,_,_=inputs(tmp_path)
    jobs=[dict(job,id=f'R{i}',reference_matrix=ref) for i in range(10)]
    state,out=command(tmp_path,jobs)
    s=_brief_result(state)['result']['metadata']['report']['wt_condition_summary']
    assert len(s['checks'])==8 and s['additional_checks']==2 and s['counts']=={'unverified':10}
    assert len(json.loads((out/'analysis.json').read_text()))==10

def test_old_integral_weight_number_and_empty_unused_width_order_keep_metrics(tmp_path):
    job,ref,cond,_=inputs(tmp_path)
    state,out=command(tmp_path,[dict(job,reference_matrix=dict(ref,kweight=1.0,order=None,conditions=cond))])
    assert state['status']=='succeeded' and read(out,'Short')['comparison']['condition_check']['status']=='matched'
