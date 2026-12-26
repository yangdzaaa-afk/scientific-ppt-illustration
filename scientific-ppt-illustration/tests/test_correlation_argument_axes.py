# SPDX-License-Identifier: MIT
"""Verify the physical (X, Y) argument pair; a symmetric heatmap or skew-only test misses the sign flip."""
import csv
from fractions import Fraction as F
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys

import pytest

PKG=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PKG/"scripts"))
from origin_native import table
from scientific_ppt import run_request
Q="按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"


def first_x(n=3):
    return ([(500,[0,1,1]),(550,[0,0,1]),(600,[4,4,4])] if n==3 else
            [(950,[10,12,13,17,15]),(1000,[4,4,6,8,11]),(1050,[1,4,8,2,7]),(1100,[5,5,5,5,5])])


def equations(p,q):
    """Independent scalar double sum; no numpy matrix multiply, source helper or transpose."""
    n=len(p)
    u=[F(t)-sum(map(F,p))/n for t in p]
    v=[F(t)-sum(map(F,q))/n for t in q]
    cov=sum(a*b for a,b in zip(u,v))/(n-1)
    scaled=sum(a*b/F(k-j) for j,a in enumerate(u) for k,b in enumerate(v) if j!=k)/(n-1)
    return float(cov),float(scaled)/math.pi


def fixture(d,rows,axes,extra=None):
    raw=d/'spectra.csv';n=len(rows[0][1]);names=[f'run{k+1}' for k in range(n)]
    with raw.open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['Raman shift',*names]);w.writerows([[x,*a] for x,a in rows])
    job=dict(id='Map',mode='correlation_2d',source=raw.name,series=names,x='Raman shift',
             axes=axes,asynchronous=True,perturbation=[10*i for i in range(n)])
    job.update(extra or {})
    return raw,job


def call(d,raw,jobs,extra=None):
    conf=d/'jobs.json';conf.write_text(json.dumps({'jobs':jobs}|(extra or {}),ensure_ascii=False))
    pins=[p.read_bytes() for p in (raw,conf)]
    out=d/'out';state=run_request(Q,sources=[conf],destination=out)
    assert [p.read_bytes() for p in (raw,conf)]==pins
    return state,out


@pytest.mark.parametrize('profile,axes,order,first_axis,desc,reverse_response',[
    (3,['ν₁ (cm⁻¹)','ν₂ (cm⁻¹)'],None,'nu1',False,False),
    (3,['ν₁ (cm⁻¹)','ν₂ (cm⁻¹)'],None,'nu1',True,False),
    (3,['ν₁ (cm⁻¹)','ν₂ (cm⁻¹)'],None,'nu1',False,True),
    (5,['FTIR nu1','FTIR nu2'],None,'nu1',False,False),
    (5,['FTIR nu2','FTIR nu1'],None,'nu2',False,False),
    (3,[r'$\nu_{1}$ (cm⁻¹)',r'$\nu_{2}$ (cm⁻¹)'],None,'nu1',False,False),
    (3,['普通横坐标','ν₂ (cm⁻¹)'],None,'nu1',False,False),
    (3,['ν₁ (cm⁻¹)','ν₂ (cm⁻¹)'],['nu1','nu2'],'nu1',False,False),
    (3,['普通横坐标','普通纵坐标'],['nu1','nu2'],'nu1',False,False),
    (3,['普通横坐标','普通纵坐标'],['nu2','nu1'],'nu2',False,False),
    (3,['普通横坐标','普通纵坐标'],None,'nu2',False,False),
    (3,['Menu1 ν² (cm⁻²)','Menu2 ν¹ (cm⁻¹)'],None,'nu2',False,False),
])
def test_actual_unified_entry_matrix_lookup_is_signed_for_named_spectral_arguments(tmp_path,profile,axes,order,first_axis,desc,reverse_response):
    rows=first_x(profile)
    if reverse_response:rows=[(x,y[::-1]) for x,y in rows]
    raw,job=fixture(tmp_path,rows[::-1] if desc else rows,axes,{'correlation_axis_order':order} if order else {})
    st,out=call(tmp_path,raw,[job]);assert st['status']=='succeeded',st['nodes']
    req=json.loads((out/'request.json').read_text());p,async_p=req['figures'][0]['panels']
    assert p['axes']==async_p['axes']==axes
    info=json.loads((out/'analysis.json').read_text())['map']['results']['asynchronous_axes']
    other='nu2' if first_axis=='nu1' else 'nu1'
    assert (info['x_argument'],info['y_argument'])==(first_axis,other)
    hand=json.loads((out/'handoff.json').read_text())
    assert not hand['host_started'] and not hand['figure_created']
    assert hand['jobs'][0]['asynchronous_matrix']==dict(panel='Map_async',x_column_argument=first_axis,y_row_argument=other)
    for panel,synchronous in [(p,True),(async_p,False)]:
        file=out/panel['source'];_,values=table(file,panel)
        assert sha256(file.read_bytes()).hexdigest()==hand['derived_sha256'][file.name]
        for iy,(y,fy) in enumerate(rows):
            for ix,(x,fx) in enumerate(rows):
                left,right=(fx,fy) if first_axis=='nu1' else (fy,fx)
                phi,psi=equations(left,right)
                assert values[iy,ix]==pytest.approx(phi if synchronous else psi,rel=1e-13,abs=1e-14)
    if first_axis=='nu1' and not reverse_response:
        strength=F(1,4) if profile==3 else F(133,24)
        assert values[1,0]==pytest.approx(float(strength)/math.pi)


@pytest.mark.parametrize('options,root',[
    ({'axes':['ν₁','ν₁']},{}),({'axes':['nu1 / nu2','nu2']},{}),({'axes':['ν₃','ν₂']},{}),
    ({'correlation_axis_order':['nu2','nu1']},{}),({'correlation_axis_order':['nu1','nu1']},{}),
    ({'correlation_axis_order':None},{}),({'correlation_axis_order':'nu1,nu2'},{}),
    ({'correlation_axis_order':['nu1','nu2'],'asynchronous':False},{}),
    ({},{'correlation_axis_order':['nu1','nu2']}),({'asynchronous':'false'},{}),
    ({'perturbation':[0,1,4]},{}),({'perturbation':[1,2]},{}),
])
def test_conflicting_axis_and_perturbation_declarations_publish_no_partial_bundle(tmp_path,options,root):
    raw,job=fixture(tmp_path,first_x(),['ν₁','ν₂'],options)
    sync=job|{'id':'Safe','asynchronous':False};sync.pop('correlation_axis_order',None)
    st,out=call(tmp_path,raw,[sync,job],root);assert st['status']=='failed' and not out.exists()


def test_no_async_request_produces_only_synchronous_covariance(tmp_path):
    rows=first_x();raw,job=fixture(tmp_path,rows,['Band','Band'],{'asynchronous':False})
    state,out=call(tmp_path,raw,[job]);assert state['status']=='succeeded'
    assert json.loads((out/'analysis.json').read_text())['map']['results']=={'reference':'mean'}
    assert not (out/'Map_async.csv').exists()


def test_explicit_acquisition_column_order_survives_permuted_physical_csv_columns(tmp_path):
    rows=first_x();raw,job=fixture(tmp_path,rows,['ν₁','ν₂'])
    with raw.open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['run3','Raman shift','run1','run2'])
        for x,(a,b,c) in rows:w.writerow([c,x,a,b])
    state,out=call(tmp_path,raw,[job]);assert state['status']=='succeeded'
    with (out/'Map_async.csv').open() as f:z=list(csv.reader(f))
    assert float(z[1][0])==pytest.approx(1/(4*math.pi))


@pytest.mark.parametrize('reverse',[False,True])
@pytest.mark.skipif(sys.platform!='win32' or os.environ.get('SPI_TEST_PRIVATE_ORIGIN')!='1',
                    reason='requires explicitly authorized private Windows OriginPro')
def test_private_origin_reopens_signed_cell_at_its_intended_physical_xy(tmp_path,reverse):
    from origin_native import prepare,reopen
    from origin_session import origin_session
    axes=['ν₁ (cm⁻¹)','ν₂ (cm⁻¹)']
    raw,job=fixture(tmp_path,first_x(),axes[::-1] if reverse else axes)
    state,out=call(tmp_path,raw,[job]);assert state['status']=='succeeded'
    _,panel=json.loads((out/'request.json').read_text())['figures'][0]['panels']
    dst=tmp_path/'signed.opju';csv_path=out/panel['source']
    with origin_session() as op:
        graph,_=prepare(op,panel,csv_path,dst,{}, {},native_only=True)
        reopen(op,dst,graph.name)
        original=op.find_sheet('m','[PanelData]1');assert original is not None
        assert list(original.xymap)==pytest.approx([500,600,500,600])
        assert original.to_np2d()[1,0]==pytest.approx((-1 if reverse else 1)/(4*math.pi))
