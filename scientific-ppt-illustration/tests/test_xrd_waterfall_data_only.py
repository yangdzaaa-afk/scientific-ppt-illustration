# SPDX-License-Identifier: MIT
"""The existing xrd_waterfall solver, selected via the ordinary user CLI with CSV-only scope."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from analysis_handoff import inputs,intent,prepare

Q='按配置把 XRD 各条曲线按给定顺序做错位叠谱，只给偏移数据，不建 Origin 工程'
PARA='请根据这份任务配置将 XRD 谱线按指定顺序进行纵向错位叠谱；不画图，仅导出偏移后的数据表。'
GEN='按这份任务配置只做数值分析，输出派生表和报告，不画图'
def pin(f):return sha256(f.read_bytes()).hexdigest()
def call(q,*flags):
    r=subprocess.run([sys.executable,str(ROOT/'scripts/scientific_ppt.py'),'--brief','--request',q,*map(str,flags)],capture_output=True)
    return json.loads(r.stdout)
def setup(folder):
    src=folder/'spec.csv';src.write_text('x_deg,A,B,C\n10,-1,7,3\n11.75,4,1,8\n14.25,3.25,2,-2\n')
    job={'id':'Stack','mode':'xrd_waterfall','source':src.name,'x':'x_deg','series':['C','A','B'],'offset':2.375}
    cfg=folder/'jobs.json';cfg.write_text(json.dumps({'jobs':[job]}))
    return cfg,src,job

def test_cli_csv_only_reopen_vs_generic_handoff(tmp_path):
    cfg,src,_=setup(tmp_path);pins={f.name:pin(f) for f in [cfg,src]}
    for q in [Q,PARA]:
        plan=call(q,'--source',cfg)
        assert plan['route']=='analysis_jobs_prepare' and plan['source_binding']['state']=='bound_not_executed'
        assert plan['source_binding']['executor']=='origin_analysis.analyze' and not plan.get('missing_inputs')
        assert plan['parameters']['jobs'][0]['waterfall']=={'delivery':'offset_csv_only','series':['C','A','B'],'x_field':'x_deg','step':2.375}
        assert 'No figure request' in plan['boundary']
    out=tmp_path/'offsets'
    res=call(PARA,'--source',cfg,'--source',src,'--output',out,'--execute')
    m=res['result']['metadata'];r=m['report'];f=out/'Stack.csv'
    assert res['status']=='succeeded' and m['completion_claim']=='offset_table_only' and not m['host_started']
    assert res['result']['sha256']==r['table_sha256']==pin(f) and not r['figure_created']
    assert r['ordered_offsets']==[['C',0],['A',2.375],['B',4.75]]
    assert set(out.iterdir())=={f} and r['source_sha256']==pins
    with f.open(newline='') as h:
        rows=list(csv.reader(h))
    assert rows[0]==['X','C','A','B']
    assert [list(map(float,row)) for row in rows[1:]]==[[10,3,1.375,11.75],[11.75,8,6.375,5.75],[14.25,-2,5.625,6.75]]
    control=tmp_path/'generic';a=call(GEN,'--source',cfg,'--execute','--output',control)
    assert a['result']['metadata']['completion_claim']=='numerical_results_and_plot_inputs_only'
    assert {x.name for x in control.iterdir()}=={'Stack.csv','request.json','analysis.json','handoff.json'}
    assert (control/'Stack.csv').read_bytes()==f.read_bytes() and all(pin(i)==pins[i.name] for i in [cfg,src])

def test_only_declared_job_and_reader_can_run(tmp_path):
    cfg,src,job=setup(tmp_path);out=tmp_path/'nope'
    bad=[{'jobs':[job,dict(job,id='Other',mode='peaks')]},{'jobs':[dict(job,mode='peaks')]},
         {'jobs':[job],'figure':'plot'},{'jobs':[dict(job,background='auto')]},
         {'jobs':[dict(job,offset=True)]},{'jobs':[dict(job,offset=0)]},{'jobs':[dict(job,offset=10**308)]},
         {'jobs':[dict(job,series=['A','A'])]},{'jobs':[dict(job,series=['x_deg','B'])]},
         {'jobs':[dict(job,source='wrong.xlsx')]},{'jobs':[dict(job,sheet='foreign')]},
         {'jobs':[dict(job,rows=[2,4])]},{'jobs':[dict(job,missing='drop')]}]
    for config in bad:
        cfg.write_text(json.dumps(config))
        with pytest.raises(ValueError): inputs(cfg,request=Q)
    cfg.write_text(json.dumps(bad[0]))
    assert call(Q,'--source',cfg,'--output',out,'--execute')['status']=='needs_input'
    cfg.write_text(json.dumps({'jobs':[job]}))
    for flags in [[],['--source',src],['--source',cfg,'--source',cfg],['--source',cfg,'--allow-host'],['--source',cfg,'--assemble']]:
        j=call(Q,*flags,'--output',out,'--execute')
        assert j['status']=='needs_input' and j['result'] is None and not out.exists()
    assert call(Q)['source_binding']['state']=='needs_input'
    assert call(Q.replace('不建 Origin 工程','不建 Origin 工程，同时鉴定 Ni 物相'),'--source',cfg,'--execute','--output',out)['status']=='needs_input'
    for text in ('按配置生成 XRD 瀑布图并保存 Origin 工程',Q.replace('只给偏移数据','叠加原峰位标签')):
        assert intent(text) is None and call(text,'--source',cfg)['route']!='analysis_jobs_prepare'

def test_frozen_sources_damaged_coordinates_wrong_columns_existing_output(tmp_path):
    cfg,src,job=setup(tmp_path);frozen={p:pin(p) for p in [cfg,src]};out=tmp_path/'nope'
    src.write_text(src.read_text().replace('11.75','10'))
    with pytest.raises(ValueError,match='changed'):prepare(cfg,out,frozen,request=Q)
    duplicate=call(Q,'--source',cfg,'--execute','--output',out)
    assert duplicate['status']=='failed' and 'increasing' in str(duplicate['errors']) and not out.exists()
    cfg,src,job=setup(tmp_path)
    cfg.write_text(json.dumps({'jobs':[dict(job,series=['C','missing'])]}))
    assert call(Q,'--source',cfg,'--execute','--output',out)['status']=='failed' and not out.exists()
    cfg.write_text(json.dumps({'jobs':[job]}));out.mkdir();sentinel=out/'existing';sentinel.write_text('old')
    assert call(Q,'--source',cfg,'--execute','--output',out)['status']=='failed' and list(out.iterdir())==[sentinel]

def test_explicit_sheet_not_first_and_large_brief_preserves_total(tmp_path):
    from openpyxl import Workbook
    cfg,_,job=setup(tmp_path);s=tmp_path/'scans.xlsx'
    names=['measurement_'+str(i)+'_with_long_name_as_stored' for i in range(36)]
    w=Workbook();w.active.append(['wrong']);ws=w.create_sheet('scan 2')
    for row in [['x_deg',*names],[1,*range(36)],[2,*range(36,72)]]:ws.append(row)
    w.save(s);cfg.write_text(json.dumps({'jobs':[dict(job,source=s.name,sheet='scan 2',series=names[::-1])]}))
    d=tmp_path/'results'
    j=call(Q,'--source',cfg,'--execute','--output',d);assert j['status']=='succeeded'
    r=j['result']['metadata']['report'];assert r['series_count']==36 and r['omitted_offsets']==28 and r['source_selection']=={'sheet':'scan 2'}
    with (d/'Stack.csv').open(newline='') as h:
        rows=list(csv.reader(h))
    assert rows[0][1:]==names[::-1] and list(map(float,rows[1][1:]))==[35-i+i*2.375 for i in range(36)]
