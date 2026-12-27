# SPDX-License-Identifier: MIT
"""Real Excel condition headers and native-group planning only; no mock Origin process."""
import csv
from pathlib import Path
import sys
from zipfile import ZipFile
import pytest
from openpyxl import Workbook
from openpyxl.formatting.rule import Rule
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.numbers import NumberFormat
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_native import table
from origin_series import line_group_spec
from scientific_ppt import plan_request, run_request
from route_support import grouped_raw_request

Q='用 Origin 在同一图层绘制原生分组折线，{}第一列为 X，其余列为 Y，纵轴为“Mass (mg)”，组内批量换色'
P='，按源列顺序使用 #146780、#AD6E21'
def save(file,fmt,headers=(.25,.75),mode=None):
    b=Workbook();ws=b.active;ws.title="Dry";ws.append(["Time (s)",*headers])
    for c in ('B1','C1'):ws[c].number_format=fmt
    if mode=='inherited':
        ws['B1'].number_format='General';ws.column_dimensions['B'].number_format=fmt
    if mode in ('conditional','unrelated'):
        style=DifferentialStyle(numFmt=NumberFormat(numFmtId=174,formatCode='000" kPa"'))
        ws.conditional_formatting.add('B1' if mode=='conditional' else 'D4',Rule(type='expression',formula=['TRUE'],dxf=style))
    for row in [(0,18.2,54.3),(7,18.0,49.7),(7,18.1,49.9)]:ws.append(row)
    s=b.create_sheet('Wet');s.append(['Time (min)',headers[1],headers[0]])
    for c in ('B1','C1'):s[c].number_format=fmt
    for row in [(0,41.8,14.7),(.2,40.6,14.2),(.2,40.8,14.1)]:s.append(row)
    b.active=1;b.save(file);b.close()

@pytest.mark.parametrize("fmt,vals,titles",[
    ('0%" RH"',(.25,.75),['25% RH','75% RH']),('0.0%',(.125,-.123),['12.5%','-12.3%']),
    ('0.00" %"',(.25,.75),['0.25 %','0.75 %']),('000" kPa"',(25,75),['025 kPa','075 kPa']),
    ('General',(0,25),['0','25']),('0.00',(0,.25),['0.00','0.25'])])
def test_frozen_sheet_numbers_axes_palette_and_source_order(tmp_path,fmt,vals,titles):
    f=tmp_path/'data.xlsx';save(f,fmt,vals);old=f.read_bytes()
    for sheet,expected in (('Dry',titles),('Wet',titles[::-1])):
        q=Q.format('只用工作表“'+sheet+'”，')+P
        b=plan_request(q,sources=[f])['source_binding'];p=b['parameters']['panel']
        assert b['parameters']['series_in_source_order']==expected
        assert p['axes']==['Time (s)' if sheet=='Dry' else 'Time (min)','Mass (mg)']
        h,a=table(f,{'group_curves':'require','sheet':sheet})
        assert h[1:]==expected and a[:,0].tolist()==([0,7,7] if sheet=='Dry' else [0,.2,.2])
        bind=[{'x':0,'y':i,'yerr':-1} for i in (1,2)]
        assert line_group_spec(p,bind,p['colors'])=={'datasets':['PanelData_B','PanelData_C'],'colors':['#146780','#AD6E21']}
    assert f.read_bytes()==old and not list(tmp_path.glob('*.opju'))

@pytest.mark.parametrize('fmt,heads,mode',[
    ('0%" RH"',(.254,.75),None),('0%" RH"',(.25,.75),'conditional'),('000" kPa"',(25,75),'inherited'),
    ('[>=0.5]0%;0%',(.25,.75),None),('0.0E+00',(.25,.75),None),('0.0,',(.25,.75),None),
    ('0%" RH"',(.25,'25% RH'),None),('General',(True,1),None)])
def test_uncertain_or_duplicate_condition_never_becomes_a_native_group(tmp_path,fmt,heads,mode):
    f=tmp_path/'data.xlsx';save(f,fmt,heads,mode);old=f.read_bytes();q=Q.format('只用工作表“Dry”，')+P
    b=grouped_raw_request(q,f);assert 'panel' not in b and 'missing' in b
    with pytest.raises(ValueError):table(f,{'group_curves':'require','sheet':'Dry'})
    dst=tmp_path/'refused.opju'
    assert run_request(q,sources=f,destination=dst)['status']=='needs_input'
    assert not dst.exists() and f.read_bytes()==old

def test_cf_outside_the_condition_does_not_deny_an_ordinary_table(tmp_path):
    f=tmp_path/'m.xlsx';save(f,'0%" RH"',mode='unrelated')
    assert grouped_raw_request(Q.format('只用工作表“Dry”，')+P,f)['table']['columns'][1:]==['25% RH','75% RH']

@pytest.mark.parametrize('tail',[P.replace('、#AD6E21',''),P.replace('#146780','#x67890'),P+'，按源列顺序使用 #141414、#909090',P+'，再拟合',P.replace('按源列顺序','按反向顺序'),P.replace('使用','不要用')])
def test_order_and_complete_authority_required(tmp_path,tail):
    f=tmp_path/'x.csv';f.write_text('Time (s),A,B\n0,1,3\n1,4,2\n')
    assert 'missing' in grouped_raw_request(Q.format('')+tail,f)

def test_separate_new_groups_not_saved_project_edit_or_widened_permission(tmp_path):
    f=tmp_path/'m.xlsx';save(f,'0%" RH"')
    src='把两张工作表分别做成可批量调色的 Origin 原生曲线组，保留原始工作簿。'
    b=plan_request(src,sources=[f])['source_binding']
    assert b['mode']=='origin_grouped_raw' and '逐表' in str(b['missing_inputs'])
    b=plan_request('不要把两张工作表分别做成 Origin 原生曲线组。',sources=[f])
    assert not b.get('source_binding',{}).get('table')

def test_no_origin_clause_is_not_an_authorized_raw_batch_fallback(tmp_path):
    f=tmp_path/'table.xlsx';save(f,'0%" RH"')
    dst=tmp_path/'never.opju';q=Q.format('只用工作表“Dry”，').replace('用 Origin','不要用 Origin')+P
    state=run_request(q,sources=[f],destination=dst,allow_host=True)
    assert state['status']=='needs_input' and '明确不使用 Origin' in str(state) and not dst.exists()
