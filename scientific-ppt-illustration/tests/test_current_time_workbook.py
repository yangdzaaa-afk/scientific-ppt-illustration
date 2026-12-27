# SPDX-License-Identifier: MIT
import csv,json,sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as E
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request
from current_time_charge import request,source
from current_time_workbook import extract
Q='用这份计时电流表，工作表“scan log”，第2行是单位，A列为时间(s)，C列为电流(mA)，选取原表第3–5行和第7–9行作为展示窗口，计算观测区间的有符号电荷积分，并生成原生可编辑 I–t PPT。'
QT=Q.replace("原表第3–5行和第7–9行","时间窗0–3 s和7–10 s")
def make(path,defect=None):
    b=Workbook();b.active.title='unrelated';b.active.append(['never select first sheet']);s=b.create_sheet('scan log')
    for r in [('acquisition',None,None),('s','ignore','mA'),(0,10,-1),(1,11,3),(3,12,-2),(6,13,-3),(7,14,2),(7.5,15,-5),(10,16,1),(15,17,3)]:s.append(r)
    if defect=='sheet':s.sheet_state='hidden'
    if defect=='row':s.row_dimensions[4].hidden=True
    if defect=='outside_hidden':s.row_dimensions[10].hidden=True
    if defect=='col':s.column_dimensions['C'].hidden=True
    if defect=='percentage':s['C5'].number_format='0.00%'
    if defect=='cf':s.conditional_formatting.add('B8:C8',CellIsRule(operator='greaterThan',formula=['0']))
    if defect=='merge':s.merge_cells('C4:D4')
    if defect in ('formula','cache'):s['C5']='=1+1'
    if defect=='otherformula':s['B4']='=3+1'
    if defect=='outside_formula':s['C6']='=0'
    if defect=='late_reset':s['A10']=1
    if defect=='repeat':s['A8']=7
    if defect=='logical':s['C7']=True
    if defect=='blank':s['C4']=None
    if defect=='sign':s['C2']='mA cm⁻²'
    if defect=='rate':s['A2']='V/s'
    b.save(path);b.close()
    if defect=='cache':
        with ZipFile(path) as z:files={k:z.read(k) for k in z.namelist()}
        k='xl/worksheets/sheet2.xml';x=E.fromstring(files[k]);c=x.xpath('//*[local-name()="c" and @r="C5"]')[0];c.xpath('./*[local-name()="v"]')[0].text='2';files[k]=E.tostring(x)
        with ZipFile(path,'w',compression=ZIP_DEFLATED) as z:
            for k,data in files.items():z.writestr(k,data)

@pytest.mark.parametrize("q",[Q,QT])
def test_visible_observed_xlsx_selection_replay_identical_csv(tmp_path,q):
    p=tmp_path/'m.xlsx';make(p,'otherformula');before=p.read_bytes();d=tmp_path/'out';r=run_request(q,sources=[p],destination=d);assert r['status']=='succeeded',r
    assert p.read_bytes()==before
    proof=json.loads((d/'charge.json').read_text());m=proof['workbook_selection'];assert m['row_windows']==[[3,5],[7,9]] and m['time_coordinates_checked_for_range_selection']==(8 if q==QT else 0)
    assert [g['signed_C'] for g in proof['intervals']]==[.002,-.00575]
    with (d/'source-selection.csv').open() as f:rows=list(csv.DictReader(f))
    assert [(row['Worksheet'],row['Current cell']) for row in rows]==[('scan log',f'C{i}') for i in (3,4,5,7,8,9)]
    q2='用这份计时电流表，按表中选定窗口分别计算观测区间的有符号电荷积分，并生成原生可编辑 I–t PPT。'
    assert source(d/'selected-readings.csv',request(q2))[2]['signed_charge_C']==proof['signed_charge_C']

@pytest.mark.parametrize('defect', ['sheet','row','col','percentage','cf','merge','formula','cache','logical','blank','sign','rate'])
def test_unsafe_selected_measurement_never_relabelled(tmp_path,defect):
    p=tmp_path/'m.xlsx';make(p,defect);out=tmp_path/'out';r=run_request(QT,sources=[p],destination=out)
    assert r['status']!='succeeded' and not out.exists()
@pytest.mark.parametrize('q,defect',[(QT,'late_reset'),(QT,'repeat'),(QT.replace('0–3 s','0–2.5 s'),None),(QT.replace('0–3 s','0–3 ms'),None),(QT.replace('scan log','unrelated'),None),(Q.replace('3–5','3–3'),None),(Q.replace('C列','A列'),None)])
def test_do_not_guess_ranges_units_reference_or_time_order(tmp_path,q,defect):
    p=tmp_path/'m.xlsx';make(p,defect);r=run_request(q,sources=[p],destination=tmp_path/'out')
    assert r['status']!='succeeded' and not (tmp_path/'out').exists()
@pytest.mark.parametrize('q,defect',[(Q,'outside_hidden'),(Q,'late_reset'),(QT,'outside_formula')])
def test_unrelated_values_not_interpreted_as_selected_ordinates(tmp_path,q,defect):
    p=tmp_path/'m.xlsx';make(p,defect);h,rows,digest,m=extract(p,request(q)['workbook'])
    assert len(rows)==6 and m['worksheet_rows_retained']==6
