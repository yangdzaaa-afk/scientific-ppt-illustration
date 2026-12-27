# SPDX-License-Identifier: MIT
"""Do not split a requested common source cell, or merge independent chart workbooks."""
import copy,csv,hashlib,json,sys
from io import BytesIO
from pathlib import Path
import pytest
from openpyxl import load_workbook
from pptx import Presentation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from chart_source_columns import bind
from reference_chart_figure import verify_chart_tables
from scientific_ppt import run_request
from test_chart_native_live_legend import fixture

BASE='按参考图重建可编辑PPT。'
EACH='每个图表的内嵌工作表中，各条曲线共用原表的一列 X，保留原始列名和列顺序。'
SINGLE='内嵌工作表中各系列共用原表的 X 列。'

def write(p,s):p.write_text(json.dumps(s,ensure_ascii=False))

def raw(p,h,rows):
    v='\n'.join(','.join(map(str,r)) for r in (h,*rows))+'\n'
    p['table'].update(csv=v,sha256=hashlib.sha256(v.encode()).hexdigest())

def double(tmp):
    ref,cfg,s=fixture(tmp);p=s['chart_figure']['panels'][0]
    other=copy.deepcopy(p);other.update(id='other',kind='scatter',box=[.5,.1,.48,.88],mark='c')
    del other['line_styles'];p['box']=[.02,.1,.46,.88];s['chart_figure']['panels'].append(other)
    raw(p,['Stage (mm)','A','B'],[(4,5,5),(1,8,8),(1,9,9)])
    raw(other,['Sensor (s)','S1','S2'],[(0,-1,0),(.125,0,-1),(.5,1,0),(2,1,1)])
    write(cfg,s);return ref,cfg,s

def formula(ser,tag):return ser._element.xpath(f'c:{tag}/*/c:f')[0]

@pytest.mark.parametrize('mode',['source_columns','ordinary','structured_subset'])
def test_native_chart_and_source_coordinates(tmp_path,mode):
    ref,cfg,s=double(tmp_path);ps=s['chart_figure']['panels']
    if mode=='structured_subset':
        ps[0]['workbook_layout']='source_columns';write(cfg,s)
    frozen=[p.read_bytes() for p in (ref,cfg)]
    dst=tmp_path/'out';q=BASE+(EACH if mode=='source_columns' else '')
    assert run_request(q,sources=[ref,cfg],destination=dst)['status']=='succeeded'
    report=json.loads((dst/'reconstruction.json').read_text())['native_workbook_readback']
    charts=[sh.chart for sh in Presentation(dst/'figure.pptx').slides[0].shapes if sh.has_chart]
    assert len({c.part.chart_workbook.xlsx_part.partname for c in charts})==2
    for i,(c,p) in enumerate(zip(charts,ps,strict=True)):
        b=load_workbook(BytesIO(c.part.chart_workbook.xlsx_part.blob));sh=b.active
        x=[formula(se,'xVal').text for se in c.series]
        if mode=='ordinary' or mode=='structured_subset' and i:
            assert sh['A1'].value is None and len(set(x))==2 and 'workbook_layout' not in report[p['id']]
            b.close();continue
        h,*rows=csv.reader(p['table']['csv'].splitlines());nums=[tuple(map(float,r)) for r in rows]
        assert list(sh.values)==[tuple(h),*nums];n=len(rows)+1
        assert x==[f'Sheet1!$A$2:$A${n}']*2
        assert report[p['id']]['x_header']==h[0] and report[p['id']]['x_range']==x[0]
        assert [formula(se,'yVal').text for se in c.series]==[f'Sheet1!${col}$2:${col}${n}' for col in 'BC']
        for j,se in enumerate(c.series):
            assert [float(pt.text) for pt in se._element.xpath('c:xVal/*/c:numCache/c:pt/c:v')]==[row[0] for row in nums]
            assert list(se.values)==[row[j+1] for row in nums]
        b.close()
    assert [p.read_bytes() for p in (ref,cfg)]==frozen

@pytest.mark.parametrize('case',['negated','two-scopes','cross-chart','extra','column','conflict','single','partial','quoted'])
def test_ambiguous_workbook_requests_or_wrong_source_are_not_silently_unified(tmp_path,case):
    _,_,s=double(tmp_path);ps=s['chart_figure']['panels'];q=BASE+EACH
    if case=='negated':q=BASE+'不要让'+EACH
    if case=='two-scopes':q+=SINGLE
    if case=='cross-chart':q=BASE+'跨图表的内嵌工作簿共用同一列 X。'
    if case=='extra':q+='然后按 X 重新排序。'
    if case=='column':ps[0]['kind']='column'
    if case=='conflict':ps[0]['workbook_layout']='series_blocks'
    if case=='single':ps[0]['colors']=ps[0]['colors'][:1]
    if case=='partial':q=BASE+SINGLE
    if case=='quoted':
        assert bind(s,BASE+'题注保留“'+EACH+'”。') is s
        return
    with pytest.raises(ValueError):bind(s,q)

def test_identical_y_values_do_not_excuse_binding_one_series_to_another(tmp_path):
    ref,cfg,s=double(tmp_path);dst=tmp_path/'out';assert run_request(BASE+EACH,sources=[ref,cfg],destination=dst)['status']=='succeeded'
    deck=Presentation(dst/'figure.pptx');chart=next(sh.chart for sh in deck.slides[0].shapes if sh.has_chart)
    formula(chart.series[1],'yVal').text=formula(chart.series[0],'yVal').text
    bad=tmp_path/'aliased.pptx';deck.save(bad)
    entries=[]
    for p in bind(s,BASE+EACH)['chart_figure']['panels']:
        h,*rows=csv.reader(p['table']['csv'].splitlines());entries.append((p,h,[list(map(float,r)) for r in rows]))
    with pytest.raises(ValueError,match='separate Y column'):verify_chart_tables(bad,entries)
