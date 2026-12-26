# SPDX-License-Identifier: MIT
"""Excel logical TRUE/FALSE and recorded numeric readings 1/0 have different identities."""
import csv
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree import ElementTree as ET
import sys

from openpyxl import Workbook
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_analysis import read_source
from origin_native import table
from scientific_ppt import plan_request,run_request

Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
GROUP='用 Origin 在同一图层绘制原生分组折线，第一列为 X，其余列为 Y，纵轴为“电位（mV）”，组内批量换色，并作为可编辑 Origin 对象嵌入新建 PPT，保留原始数据和图例'
S='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
def workbook(path,value,*,qc=False,top=False):
    b=Workbook();s=b.active;s.title="Readings"
    if top:s.append(["instrument metadata",True])  # not in the selected data records
    s.append(["X","A","B","C"]+(["QC"] if qc else []))
    for n in range(4):s.append([n,12,value if n==1 else 14,16]+([True] if qc else []))
    b.save(path);return path
def spec(path,project):
    j=dict(mode='replicate_ci',id='Trials',source=path.name,sheet="Readings",x="X",
           replicates=['A','B','C'],confidence=.95,axes=['Time (s)','Voltage (mV)'])
    if project:j.update(columns={'small':2,'X':1,'large':4,'unknown':3},rows=[2,5],replicates=['small','unknown','large'])
    return j
def source_config(d,path,project):
    f=d/'jobs.json';f.write_text(json.dumps({'jobs':[spec(path,project)]}));return f
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.mark.parametrize("v",[False,True])
@pytest.mark.parametrize("project",[True,False])
def test_native_logical_is_not_a_measured_replicate(tmp_path,v,project):
    p=workbook(tmp_path/'test.xlsx',v);cfg=source_config(tmp_path,p,project);before=[h(p),h(cfg)]
    out=tmp_path/'rejected'
    state=run_request(Q,sources=[cfg],destination=out)
    assert state['status']=='failed' and f'Readings!C3: Excel logical {str(v).upper()}' in str(state['nodes'])
    assert not out.exists() and before==[h(p),h(cfg)]


@pytest.mark.parametrize("v",[0,1])
@pytest.mark.parametrize("project",[False,True])
def test_native_numeric_zero_one_and_true_error_bar_survive(tmp_path,v,project):
    p=workbook(tmp_path/'test.xlsx',v,qc=project);cfg=source_config(tmp_path,p,project)
    out=tmp_path/'accepted';source=h(p)
    state=run_request(Q,sources=[cfg],destination=out)
    assert state['status']=='succeeded' and source==h(p)
    bind=json.loads((out/'request.json').read_bytes())['figures'][0]['panels'][0]
    assert bind['curves'][0]['yerr']=='HalfCI' and bind['curves'][0]['y']=='Mean'
    with (out/bind['source']).open(newline='') as f:r=list(csv.DictReader(f))[1]
    expected=(12+v+16)/3
    t=math.sqrt(2*.95**2/(1-.95**2))  # df=2 two-sided 95% pointwise
    half=t*math.sqrt(sum((x-expected)**2 for x in (12,v,16))/2)/math.sqrt(3)
    assert float(r['X'])==1 and float(r['Mean'])==pytest.approx(expected) and float(r['HalfCI'])==pytest.approx(half)


def test_cached_boolean_formula_is_also_logical_not_recalculated(tmp_path):
    original=workbook(tmp_path/'raw.xlsx',True);p=tmp_path/'formula.xlsx'
    with ZipFile(original)as src,ZipFile(p,'w',ZIP_DEFLATED)as out:
        for name in src.namelist():
            data=src.read(name)
            if name=='xl/worksheets/sheet1.xml':
                root=ET.fromstring(data);cell=next(c for c in root.iter(S+'c') if c.get('r')=='C3')
                assert cell.get('t')=='b';f=ET.Element(S+'f');f.text='D3>B3';cell.insert(0,f);data=ET.tostring(root)
            out.writestr(name,data)
    for projected in (True,False):
        with pytest.raises(ValueError,match='Readings!C3: Excel logical TRUE'):
            read_source(p,spec(p,projected))


def test_worksheet_addresses_for_shifted_header_and_matrix_grid(tmp_path):
    src=workbook(tmp_path/'data.xlsx',False,top=True)
    with pytest.raises(ValueError,match='Readings!C4: Excel logical FALSE'):
        table(src,{'sheet':'Readings','header_row':2})
    with pytest.raises(ValueError,match='Readings!C4: Excel logical FALSE'):
        read_source(src,spec(src,True)|{'rows':[3,6]})
    b=Workbook();s=b.active;s.title='Map';s.append([0,1]);s.append([True,2]);p=tmp_path/'matrix.xlsx';b.save(p)
    with pytest.raises(ValueError,match='Map!A2: Excel logical TRUE'):
        table(p,{'kind':'contour','xymap':[0,1,0,1]})


def test_real_group_plan_cannot_freeze_boolean_as_numeric_identity(tmp_path):
    logical=workbook(tmp_path/'flag.xlsx',True); numeric=workbook(tmp_path/'one.xlsx',1)
    neg=plan_request(GROUP,sources=[logical])['source_binding']
    assert 'table' not in neg and 'Readings!C3: Excel logical TRUE' in str(neg['missing_inputs'])
    pos=plan_request(GROUP,sources=[numeric])['source_binding']
    assert pos['table']['columns']==['X','A','B','C'] and pos['table']['rows']==4
    assert pos['missing_inputs']==['allow_host']  # no claim of a host-created group.
