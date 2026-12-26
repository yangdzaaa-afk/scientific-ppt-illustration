# SPDX-License-Identifier: MIT
"""A supplied calibration model/level cannot be replaced by a different line or interval."""
import csv,json,math,sys
from hashlib import sha256
from pathlib import Path
from unittest.mock import MagicMock
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from origin_analysis import analyze
from origin_native import create
from scientific_ppt import main,plan_request,run_request
Q='只执行这份色谱外标校准配置，不加权，自由截距，报告99%斜率置信区间，输出报告和派生表，不启动 Origin。'
GENERAL='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
X=[4.,1.,2.,8.,6.,3.];Y=[9.2,3.06,4.8,22.,15.8,5.9];SD=[.14,.08,.1,2.6,1.4,.11]
def setup(root,extra=None,*,global_options=None,x=X,y=Y):
    p=root/'standards.csv';cfg=root/'jobs.json'
    with p.open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['Standard (mg/L)','Area (mAU min)','SD (mAU min)']);w.writerows(zip(x,y,SD,strict=True))
    j={'mode':'calibration','id':'Std','source':p.name,'x':'Standard (mg/L)','y':'Area (mAU min)','axes':['Concentration (mg/L)','Peak area (mAU min)'],'responses':{'Assay':7,'Over':100},**(extra or {})}
    cfg.write_text(json.dumps({'jobs':[j],**(global_options or {})}));return p,cfg,j

def ref(x,y):
    x=np.asarray(x);y=np.asarray(y);du=x-x.mean();dv=y-y.mean()
    slope=du@dv/(du@du);offset=y.mean()-slope*x.mean();rss=((y-offset-slope*x)**2).sum()
    return offset,slope,math.sqrt(rss/((len(x)-2)*(du@du)))

def central_df4(t_value):
    # Integrate (3/8)*(1+t²/4)^(-5/2) over [-t,t]; no shared t-quantile implementation.
    s=t_value/math.sqrt(4+t_value*t_value)
    return (3*s-s**3)/2

@pytest.mark.parametrize('confidence',[None,.90,.95,.99,.999])
def test_real_fit_matches_independent_interval_and_native_series(tmp_path,confidence,capsys):
    options={'weighting':'unweighted','fit_intercept':True,'through_origin':False,'model':'ols','extrapolate':False}
    if confidence is not None:options['confidence']=confidence
    p,cfg,j=setup(tmp_path,options);orig=[f.read_bytes() for f in (p,cfg)]
    level=confidence if confidence is not None else .95;req=Q.replace('99%',format(100*level,'.7g')+'%')
    assert plan_request(req,sources=[cfg])['source_binding']['missing_inputs']==[]
    out=tmp_path/'computed';main(['--request',req,'--source',str(cfg),'--output',str(out),'--execute','--brief'])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded'
    row=json.loads((out/'analysis.json').read_text())['std'];r=row['results']
    h=json.loads((out/'handoff.json').read_text());model=h['jobs'][0]['calibration'];ic=r['slope_interval']
    assert row['input']==j and row['source_sha256']==sha256(orig[0]).hexdigest()
    a,b,se=ref(X,Y);low,high=ic['bounds']
    assert r['slope']==pytest.approx(b) and r['slope_se']==pytest.approx(se) and r['intercept']==pytest.approx(a)
    assert (high+low)/2==pytest.approx(b) and ic['df']==4
    assert central_df4((high-low)/(2*se))==pytest.approx(level,abs=3e-12,rel=0)
    assert ic['kind']=='two_sided_student_t_slope' and ic['confidence']==level and model['slope_interval']==ic
    assert r['calibration_model']['intercept']=='fitted' and model['weighting']=='equal_per_input_row'
    assert ('slope_ci95' in r)==(level==.95)
    if level==.95:assert r['slope_ci95']==ic['bounds']
    assert r['inverse']['Assay']=={'x':pytest.approx((7-a)/b),'outside_calibration':False}
    assert r['inverse']['Over']=={'x':None,'outside_calibration':True}
    assert not h['figure_created'] and not h['host_started'] and model['outside_calibration']==1
    assert all(sha256((out/k).read_bytes()).hexdigest()==v for k,v in h['derived_sha256'].items())
    panel=json.loads((out/'request.json').read_text())['figures'][0]['panels'][0]
    assert panel['axes']==j['axes'] and [c['kind'] for c in panel['curves']]==['scatter','line']
    op=MagicMock();op.new_graph.side_effect=RuntimeError('intentional stop after production worksheet writes')
    with pytest.raises(RuntimeError,match='intentional stop'):create(op,out/panel['source'],panel,{}, {})
    calls=op.new_sheet.return_value.from_list.call_args_list
    assert [(v.args[0],v.kwargs['axis'],v.kwargs['lname']) for v in calls]==[(0,'X','X'),(1,'Y','Observed'),(2,'X','Reference'),(3,'Y','OLS')]
    np.testing.assert_array_equal(calls[0].args[1],X);np.testing.assert_array_equal(calls[1].args[1],Y)
    np.testing.assert_array_equal(calls[2].args[1],sorted(X));np.testing.assert_allclose(calls[3].args[1],a+b*np.sort(X),atol=2e-14)
    assert orig==[f.read_bytes() for f in (p,cfg)]

@pytest.mark.parametrize('opts',[{'weighting':'inverse_variance','sigma_column':'SD (mAU min)'},{'weighting':'1/x²'},{'weights':[1]*6},{'sigma_column':'SD (mAU min)'},{'fit_intercept':False},{'through_origin':True},{'model':'quadratic'},{'fixed_intercept':0},{'reject_outliers':True},{'extrapolate':True},{'inverse_prediction_interval':True},{'confidence':True},{'confidence':99},{'confidence':0},{'confidence':1},{'confidence':'99%'},{'missing':'interpolate'},{'rows':[2,4]}])
def test_unsupported_operations_not_published(tmp_path,opts):
    p,cfg,_=setup(tmp_path,opts);out=tmp_path/'no';before=p.read_bytes()
    assert run_request(GENERAL,sources=[cfg],destination=out,allow_host=True)['status']=='needs_input' and not out.exists()
    with pytest.raises(ValueError):analyze(cfg,out)
    assert p.read_bytes()==before and not out.exists()

@pytest.mark.parametrize('global_opt',[{'weights':'SD'},{'confidence':.99},{'through_origin':True},{'calibration_settings':{'fit_intercept':False}}])
def test_global_options_do_not_disappear(tmp_path,global_opt):
    _,cfg,_=setup(tmp_path,global_options=global_opt);out=tmp_path/'no'
    assert run_request(GENERAL,sources=[cfg],destination=out)['status']=='needs_input'
    with pytest.raises(ValueError,match='project scope'):analyze(cfg,out)
    assert not out.exists()

@pytest.mark.parametrize('case',['different_level','weights','prediction','mixed','not_confidence','unbound_origin'])
def test_literal_contract_is_not_a_partial_success(tmp_path,case):
    _,cfg,j=setup(tmp_path,{'confidence':.99});req=Q
    if case=='different_level':req=req.replace('99%','95%')
    if case=='weights':req=req.replace('不加权','按 SD 加权')
    if case=='prediction':req=req.replace('斜率置信区间','样品浓度预测区间')
    if case=='not_confidence':req=req.replace('99%','100%')
    if case=='unbound_origin':req=req.replace('自由截距','通过零点')
    if case=='mixed':cfg.write_text(json.dumps({'jobs':[j,{'id':'Other','mode':'parity','source':j['source'],'actual':j['x'],'predicted':j['y'],'axes':['actual','predicted']}]}))
    out=tmp_path/'none';assert run_request(req,sources=[cfg],destination=out)['status']=='needs_input' and not out.exists()

def test_level_changes_zero_flag_not_inverse_limits(tmp_path):
    x=np.arange(1.,7.);y=x+.75*np.array([-1,2,-1,-1,2,-1]);proofs=[]
    for level,includes_zero in [(.95,False),(.99,True)]:
        root=tmp_path/str(level);root.mkdir();_,cfg,_=setup(root,{'confidence':level},x=x,y=y);out=root/'out'
        assert run_request(GENERAL,sources=[cfg],destination=out)['status']=='succeeded'
        r=json.loads((out/'analysis.json').read_text())['std']['results'];s=json.loads((out/'handoff.json').read_text())['jobs'][0]['calibration']
        assert r['slope_ci_includes_zero'] is includes_zero and r['slope_interval']['includes_zero'] is includes_zero and s['slope_ci_includes_zero'] is includes_zero
        proofs.append((r['inverse'],(out/'Std.csv').read_bytes()))
    assert proofs[0]==proofs[1]
