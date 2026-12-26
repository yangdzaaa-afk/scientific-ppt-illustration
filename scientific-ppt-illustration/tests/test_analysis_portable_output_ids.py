# SPDX-License-Identifier: MIT
"""All *emitted* panel IDs and CSV names must survive a case-insensitive Origin handoff."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_batch import _panel_paths
from scientific_ppt import run_request

Q="按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
def prepare(tmp, jobs):
    source=tmp/'source.csv'
    with source.open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['x','one','two','three']);w.writerows([[0,2,4,1],[1,3,5,2],[2,8,10,7],[3,4,6,3]])
    config=tmp/'jobs.json';config.write_text(json.dumps({'jobs':jobs}))
    p=[source,config];pins=[q.read_bytes() for q in p];dst=tmp/'package'
    s=run_request(Q,sources=[config],destination=dst)
    assert [q.read_bytes() for q in p]==pins
    return s,dst
def spec(name,mode,**kwargs):
    row=dict(id=name,mode=mode,source='source.csv',axes=['Measured X','Signal'])
    if mode=='operando':row.update(x='x',series=['one','two','three'],conditions=[0,1,2],condition_axis='Time (s)',heatmap=True)
    if mode=='replicate_ci':row.update(x='x',replicates=['one','two','three'],confidence=.95)
    if mode=='parity':row.update(actual='one',predicted='two',residual_axis='Error')
    if mode=='stability':row.update(x='x',series=['one','two'],titles={'one':'Observed','two':'Predicted'})
    return row|kwargs

@pytest.mark.parametrize("first,second,expected",[
    (spec("Scan","operando"),spec("Scan_Map","replicate_ci"),("Scan_map.csv","Scan_Map.csv")),
    (spec("MODEL","parity"),spec("model_Residual","operando",heatmap=False),("MODEL_residual.csv","model_Residual.csv")),
    (spec("Time","stability"),spec("Time_P2","replicate_ci"),("Time_p2.csv","Time_P2.csv")),
    (spec("Scan","operando"),spec("Scan_map","replicate_ci"),("Scan_map.csv","Scan_map.csv")),
])
@pytest.mark.parametrize("reverse",[False,True])
def test_both_job_owners_reported_in_either_order_no_partial_package(tmp_path,first,second,expected,reverse):
    selected=[second,first] if reverse else [first,second]
    state,folder=prepare(tmp_path,[spec("Earlier","parity"),*selected])
    assert state['status']=='failed' and not folder.exists()
    assert set(p.name for p in tmp_path.iterdir())=={'source.csv','jobs.json'}
    error=str(state['nodes'])
    assert 'Portable panel/CSV name collision' in error and all(n in error for n in (*expected,first['id'],second['id']))

@pytest.mark.parametrize("jobs,names",[
    ([spec("Scan","operando",heatmap=False),spec("Scan_Map","replicate_ci")],["Scan","Scan_Map"]),
    ([spec("Scan","operando",conditions=[0,1,3]),spec("Scan_Map","replicate_ci")],["Scan","Scan_Map"]),
    ([spec("Scan","operando"),spec("Scan_Maps","replicate_ci")],["Scan","Scan_map","Scan_Maps"]),
    ([spec("UPPER","parity"),spec("MixCase","operando")],["UPPER","UPPER_residual","MixCase","MixCase_map"]),
])
def test_real_next_planner_accepts_preserved_names_paths_and_hashes(tmp_path,jobs,names):
    state,p=prepare(tmp_path,jobs); assert state['status']=='succeeded'
    h=json.loads((p/'handoff.json').read_bytes());req=json.loads((p/'request.json').read_bytes())
    assert h['panels']==names and not h['host_started'] and not h['figure_created']
    rows,files=_panel_paths(req,p,{},None)
    assert [row[0]['id'] for row in rows]==names and [row[1].name for row in rows]==[n+'.csv' for n in names]
    assert all(files[row[1]]==h['derived_sha256'][row[1].name]==sha256(row[1].read_bytes()).hexdigest() for row in rows)
