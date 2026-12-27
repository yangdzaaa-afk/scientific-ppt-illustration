# SPDX-License-Identifier: MIT
import csv
import json
from pathlib import Path
import sys

import pytest
from openpyxl import Workbook

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from origin_native import table

REQ='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'


@pytest.mark.parametrize('spreadsheet,codes',[(False,[1203341,1203342,1203344]),
                                               (True,[-24010508,-24010502,-24010501]),
                                               (False,[0,1,2]),(False,[1,2,2**53-1])])
def test_exact_class_codes_follow_both_matrix_axes(tmp_path,spreadsheet,codes):
    a,b,c=codes
    pairs=[(a,b),(a,b),(b,c),(c,c),(c,a)]  # asymmetric; confirms actual/predicted orientation
    job={'id':'Classes','mode':'confusion','actual':'Verified','predicted':'Predicted'}
    if spreadsheet:
        path=tmp_path/'eval.xlsx';wb=Workbook();wb.active.title='Notes';sheet=wb.create_sheet('Evaluation')
        sheet.append(['ID','Model','Actual']);[sheet.append([i,y,x]) for i,(x,y) in enumerate(pairs)]
        wb.save(path);wb.close();job.update(sheet='Evaluation',columns={'Verified':3,'Predicted':2},rows=[2,6])
    else:
        path=tmp_path/'eval.csv'
        with path.open('w',newline='') as f:
            wr=csv.writer(f);wr.writerow(['Predicted','Verified']);wr.writerows((y,x) for x,y in pairs)
    job['source']=path.name;cfg=tmp_path/'jobs.json';cfg.write_text(json.dumps({'jobs':[job]}))
    before=[f.read_bytes() for f in (cfg,path)];out=tmp_path/'result'
    state=run_request(REQ,sources=[cfg],destination=out);assert state['status']=='succeeded'
    p=json.loads((out/'request.json').read_bytes())['figures'][0]['panels'][0];r=json.loads((out/'analysis.json').read_bytes())['classes']['results']
    assert p['cells']['columns']==p['cells']['rows']==[str(v) for v in codes]
    assert r['labels']==codes and r['counts']==[[0,2,0],[0,0,1],[1,0,1]]
    assert table(out/p['source'],p)[1].tolist()==r['counts']
    assert [f.read_bytes() for f in (cfg,path)]==before


@pytest.mark.parametrize('code',[2**53,2**53+1,-(2**53+1),1.25])
def test_ambiguous_or_continuous_class_does_not_make_a_matrix(tmp_path,code):
    path=tmp_path/'raw.csv';path.write_text(f'True,Model\n1,2\n2,2\n{code},1\n')
    cfg=tmp_path/'jobs.json';cfg.write_text(json.dumps({'jobs':[{'id':'C','mode':'confusion','actual':'True','predicted':'Model','source':path.name}]}))
    out=tmp_path/'result';state=run_request(REQ,sources=[cfg],destination=out)
    assert state['status']!='succeeded' and not out.exists()
