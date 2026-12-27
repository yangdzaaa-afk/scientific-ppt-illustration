# SPDX-License-Identifier: MIT
"""Test exact source selection and output scope via the user's actual CLI."""
import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import subprocess
import sys

import pytest
from openpyxl import Workbook, load_workbook

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from condition_mean import run
from origin_analysis import analyze,read_source

Q = '只取“Condition”列等于“wet”的行，计算“potential (V)”列的算术平均值；只给一个 CSV 汇总表，不画图。'
NUM = Q.replace('只给一个 CSV 汇总表','只报告数值')
GEN = '按这份任务配置只做数值分析，输出派生表和报告，不画图'
HEADER = ['Condition','potential (V)','run']
ROWS = [('dry',.51,7),('wet',-.146,1),('WET',.43,3),('wet',-.128,2),('wet ',9,8),
        ('wet-cycle',2.13,5),('wet',-.101,4),('dry',.45,6)]

def pin(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def cli(q,*flags,strict=True):
    r=subprocess.run([sys.executable,str(SCRIPTS/'scientific_ppt.py'),'--brief','--request',q,*map(str,flags)],capture_output=True)
    if not strict:return r
    assert r.stdout,r.stderr.decode()
    return json.loads(r.stdout)

def table(folder,excel=False):
    path=folder/('readings.xlsx' if excel else 'readings.csv')
    if excel:
        w=Workbook(); w.active.title='calibration'; w.active.append(HEADER);w.active.append(['wet',8.99,0])
        sheet=w.create_sheet('测试二')
        for row in (HEADER,*ROWS):sheet.append(row)
        w.save(path)
    else:
        with path.open('w',newline='',encoding='utf-8') as f:csv.writer(f).writerows((HEADER,*ROWS))
    return path

@pytest.mark.parametrize('excel',[False,True])
def test_plan_stdout_and_one_editable_csv(tmp_path,excel):
    path=table(tmp_path,excel); old=pin(path)
    q=Q.replace('只取','请筛选工作表“测试二”中').replace('等于','为').replace('计算','求') if excel else Q
    plan=cli(q,'--source',path)
    assert plan['route']=='analysis_jobs_prepare' and plan['source_binding']['state']=='bound_not_executed'
    assert plan['source_binding']['executor']=='condition_mean.run' and 'CSV' in plan['required_inputs'][0]
    assert 'arithmetic_mean' not in str(plan) and set(tmp_path.iterdir())=={path}
    expected=sum(Decimal(str(value)) for condition,value,_ in ROWS if condition=='wet')/3
    qr=q.replace('只给一个 CSV 汇总表','只报告数值')
    number=cli(qr,'--source',path,'--execute')
    assert number['status']=='succeeded' and number['result']['kind']=='value' and number['result']['path'] is None
    assert set(tmp_path.iterdir())=={path}
    out=tmp_path/'湿度汇总.csv'
    result=cli(q,'--source',path,'--execute','--output',out)
    assert result['status']=='succeeded' and set(tmp_path.iterdir())=={path,out}
    assert result['result']['sha256']==pin(out)
    for res in [number,result]:
        m=res['result']['metadata'];r=m['report']
        assert m['completion_claim']=='selected_arithmetic_mean_only' and not m['host_started'] and not r['figure_created']
        assert r['source_sha256']==old==pin(path) and r['first_matching_rows']==[3,5,8] and r['n']==3
        assert Decimal(str(r['arithmetic_mean']))==expected==Decimal('-0.125')
        assert r['measurement_column']=='potential (V)' and r['sheet']==('测试二' if excel else None)
    with out.open(encoding='utf-8-sig',newline='') as f:
        records=list(csv.DictReader(f))
    assert records==[dict(condition_column='Condition',condition_value='wet',measurement_column='potential (V)',n='3',arithmetic_mean='-0.125')]

def test_scope_and_file_controls(tmp_path):
    p=table(tmp_path);q=Q;out=tmp_path/'never.csv'
    for req,flags in [(q,[]),(q,['--source',p,'--source',p]),(q,['--source',p,'--allow-host']),
                      (q,['--source',p,'--assemble']),(NUM,['--source',p]),(q+'同时生成柱状图',['--source',p])]:
        r=cli(req,*flags,'--execute','--output',out)
        assert r['status']=='needs_input' and r['result'] is None and not out.exists()
    assert cli(q,'--source',p,'--execute')['status']=='needs_input'
    assert cli(q,'--source',p,'--execute','--output',tmp_path/'wrong.xlsx')['status']=='needs_input'
    assert cli(Q)['source_binding']['state']=='needs_input'
    assert cli(NUM,'--source',p,'--execute','--audit-json',tmp_path/'ghost.json',strict=False).returncode!=0
    assert cli('画一张 XRD 瀑布图','--source',p)['route']!='analysis_jobs_prepare'
    out.write_bytes(b'existing')
    assert cli(q,'--source',p,'--execute','--output',out)['status']!='succeeded' and out.read_bytes()==b'existing'
    assert set(tmp_path.iterdir())=={out,p}

def test_header_selection_and_scientific_failures(tmp_path):
    p=table(tmp_path);out=tmp_path/'never.csv';source=p.read_bytes();old=pin(p)
    for req in (Q.replace('Condition','condition'),Q.replace('“wet”','“absent”')):
        r=cli(req,'--source',p,'--execute','--output',out)
        assert r['status']!='succeeded' and not out.exists()
    for old_label,new_label in [('run','Condition'),('wet,-0.128','wet,nan'),('wet,-0.146','wet,'),('wet,-0.146','wet,1e-900')]:
        p.write_text(source.decode().replace(old_label,new_label))
        r=cli(Q,'--source',p,'--execute','--output',out)
        assert r['status']!='succeeded' and not out.exists()
    with pytest.raises(ValueError,match='changed'):run(p,old,Q,out)
    p.write_bytes(source.replace(b'dry,0.51',b'dry,unmeasured'))
    assert cli(NUM,'--source',p,'--execute')['result']['metadata']['report']['n']==3
    book=table(tmp_path,True)
    for q in [NUM,NUM.replace('只取','只取工作表“测试一”中')]:
        r=cli(q,'--source',book,'--execute');assert r['status']=='needs_input'
    complete=NUM.replace('只取','只取工作表“测试二”中')
    raw=book.read_bytes()
    for key,val,style in [('A3','=A2','General'),('B3','=SUM(1,1)','General'),('B3',True,'General'),
                          ('B3',.25,'0.0%'),('B3',1,'0,')]:
        book.write_bytes(raw);w=load_workbook(book);c=w['测试二'][key];c.value=val;c.number_format=style;w.save(book)
        r=cli(complete,'--source',book,'--execute')
        assert r['status']=='failed' and r['result'] is None and not out.exists()

def test_generic_unsupported_filter_and_row_interval(tmp_path):
    p=tmp_path/'records.xlsx';w=Workbook();s=w.active;s.title='series'
    for row in [['voltage (V)','signal (mA)'],[.4,11],[.6,2],[.6,3],[.6,4],[.8,24]]:s.append(row)
    w.save(p);cfg=tmp_path/'jobs.json'
    job=dict(id='Range',mode='box',source=p.name,sheet='series',rows=[3,5],series=['signal (mA)'],
             axes=['Condition (V)','Signal (mA)'],columns={'signal (mA)':2})
    for condition in [dict(jobs=[dict(job,where={'column':'voltage (V)','equals':.6})]),
                      dict(where={},jobs=[job]),dict(jobs=[{k:v for k,v in job.items() if k!='columns'}])]:
        cfg.write_text(json.dumps(condition));out=tmp_path/'unbound'
        r=cli(GEN,'--source',cfg,'--execute','--output',out)
        assert r['status']=='needs_input' and not out.exists()
        with pytest.raises(ValueError,match='where|row interval'):analyze(cfg,out)
        assert not out.exists()
    with pytest.raises(ValueError,match='row interval'):read_source(p,{k:v for k,v in job.items() if k!='columns'})
    cfg.write_text(json.dumps({'jobs':[job]}));ok=tmp_path/'four-files'
    assert cli(GEN,'--source',cfg,'--execute','--output',ok)['status']=='succeeded'
    stats=json.loads((ok/'analysis.json').read_text())['range']['results']['signal (mA)']
    assert stats['n']==3 and stats['mean']==3 and len(list(ok.iterdir()))==4
