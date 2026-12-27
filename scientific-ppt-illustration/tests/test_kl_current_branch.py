# SPDX-License-Identifier: MIT
import csv
import json
from pathlib import Path
import sys

import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from origin_analysis import derive
from scientific_ppt import run_request

Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
JOB={'id':'Disk','mode':'kl','source':'measurements.csv','rpm':'N','current':'I','axes':['Inverse square root angular speed','1/|I| (mA⁻¹)']}


@pytest.mark.parametrize('sign',[-1,1])
def test_one_polarity_keeps_signless_kl_regression_and_measured_order(sign):
    rpm=np.array([900.,400.,2500.,1600.]);x=(rpm*2*np.pi/60)**-.5
    signed=sign/(.25+.8*x);data=np.column_stack([rpm,signed]);before=data.copy()
    graphs,report=derive(JOB,['N','I'],data)
    assert report['kinetic_current_magnitude']==pytest.approx(4)
    assert report['slope']==pytest.approx(.8) and report['intercept']==pytest.approx(.25)
    assert graphs[0][1]==['X','Observed','OLS','Reference']
    np.testing.assert_allclose(graphs[0][2],np.column_stack([x,1/abs(signed),.25+.8*np.sort(x),np.sort(x)]))
    np.testing.assert_array_equal(data,before)


@pytest.mark.parametrize('reverse',[-1,1])
def test_reversal_blocks_entire_fit_but_user_selected_one_polarity_interval_works(tmp_path,reverse):
    rpm=np.array([100.,400.,900.,1600.,2500.]);x=(rpm*2*np.pi/60)**-.5
    current=reverse*(1.15-1/(.25+3*x));assert current.min()<0<current.max()
    raw=tmp_path/'measurements.csv';job={**JOB,'columns':{'N':'Rotor (rpm)','I':'Net (mA)'}}
    with raw.open('w',newline='') as fh:
        wr=csv.writer(fh);wr.writerow(['Rotor (rpm)','Net (mA)']);wr.writerows(zip(rpm,current,strict=True))
    cfg=tmp_path/'full.json';cfg.write_text(json.dumps({'jobs':[job]}));before=(raw.read_bytes(),cfg.read_bytes())
    out=tmp_path/'invalid';res=run_request(Q,sources=[cfg],destination=out)
    assert res['status']!='succeeded' and not out.exists() and before==(raw.read_bytes(),cfg.read_bytes())
    with pytest.raises(ValueError,match='single current polarity'):
        derive(JOB,['N','I'],np.column_stack([rpm,current]))
    sub=tmp_path/'subset.json';sub.write_text(json.dumps({'jobs':[{**job,'rows':[3,6]}]}))
    good=tmp_path/'good';assert run_request(Q,sources=[sub],destination=good)['status']=='succeeded'
    report=json.loads((good/'analysis.json').read_bytes())['disk']
    assert report['results']['n']==4 and report['input_projection']['first_record']==3
    assert raw.read_bytes()==before[0]


@pytest.mark.parametrize('readings',[[0.,1.,2.],[-1.,-2.,-0.],[0.,0.,0.]])
def test_zero_current_is_never_rectified_into_a_fit(readings):
    with pytest.raises(ValueError,match='Positive finite'):
        derive(JOB,['N','I'],np.column_stack([[100,400,900],readings]))
