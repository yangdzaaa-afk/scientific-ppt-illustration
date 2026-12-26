# SPDX-License-Identifier: MIT
"""Recorded numeric percent style is not the same as a literal '%' or a small percentage."""
import csv
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as E
from openpyxl import Workbook
from openpyxl.formatting.rule import Rule
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.numbers import NumberFormat
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import run_request
from origin_curves import curve_table
from origin_series import line_group_spec

Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
HEAD=['Potential','Total','CO','H2']
TRUTH=[[-.4,-20,42.,60.],[-.5,-10,.42,15.],[-.6,-5,0,80.]]


def inputs(d,kind):
    projected=kind in ('cached','uncached')
    suffix='.csv' if kind=='csv' else '.tsv' if kind=='tsv' else '.xlsx'
    p=d/('instrument'+suffix)
    if suffix!='.xlsx':
        with p.open('w',newline='') as f:
            w=csv.writer(f,delimiter='\t' if kind=='tsv' else ',');w.writerow(HEAD);w.writerows(TRUTH)
    else:
        b=Workbook();s=b.active;s.title='Electrode'
        if projected:
            b.create_sheet('Other');s.append(['not data']);s.append(['ignored, including logical QC'])
            s.append(['QC','H2','Total','Potential','CO'])
        else:s.append(HEAD)
        for i,(x,j,co,h2) in enumerate(TRUTH):
            masks=['0%','0.00%']
            if kind=='literal':masks=['0.00"%"','0.0\\%']
            if kind=='mixed':masks=[('General','0%','0.00"%"')[i],('0.00%','0.00"%"','General')[i]]
            if kind=='plain-small':co/=100;masks[0]='General'
            if kind=='conditional' and i==0:masks[0]='[>=1]0%;0'
            if kind=='inherited' and i==0:masks[0]='General'
            if kind=='above' and i==0:co=142
            vals=[v/100 if mask in ('0%','0.00%') or '[' in mask else v for v,mask in zip([co,h2],masks)]
            s.append([False,vals[1],j,x,vals[0]] if projected else [x,j,*vals])
            for col,fmt in zip([5,2] if projected else [3,4],masks):s.cell(i+(4 if projected else 2),col).number_format=fmt
        if kind in ('dxf','unrelated-dxf'):
            r=Rule(type='expression',dxf=DifferentialStyle(numFmt=NumberFormat(numFmtId=168,formatCode='0.000')),formula=['TRUE'])
            s.conditional_formatting.add('C2:C3' if kind=='dxf' else 'A2:A3',r)
        if kind=='inherited':s.column_dimensions['C'].number_format='0.00%'
        if projected:s['E4']='=21/50'
        b.save(p);b.close()
        if kind=='cached':
            src=p.with_name('before-cache.xlsx');p.rename(src)
            with ZipFile(src) as z,ZipFile(p,'w',ZIP_DEFLATED) as out:
                for info in z.infolist():
                    value=z.read(info)
                    if info.filename=='xl/worksheets/sheet1.xml':
                        xml=E.fromstring(value);n='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
                        xml.find(".//"+n+"c[@r='E4']/"+n+"v").text='0.42';value=E.tostring(xml)
                    out.writestr(info,value)
    job=dict(id='Current',source=p.name,mode='partial_current',x='Potential',current='Total',series=['CO','H2'],
             axes=['Potential (V vs RHE)','Partial current (mA)'],group_curves='require')
    if projected:job.update(sheet='Electrode',rows=[4,6],columns={'Potential':4,'Total':3,'CO':5,'H2':2})
    return p,job


def execute(d,source,jobs):
    cfg=d/'jobs.json';cfg.write_text(json.dumps(dict(jobs=jobs)))
    dest=d/'result';pins=[p.read_bytes() for p in (source,cfg)]
    st=run_request(Q,sources=[cfg],destination=dest)
    assert [p.read_bytes() for p in (source,cfg)]==pins
    return st,dest


@pytest.mark.parametrize('kind',['csv','tsv','native','mixed','literal','plain-small','cached','unrelated-dxf'])
def test_grouped_partial_currents_and_total_efficiency_match_actual_cell_scales(tmp_path,kind):
    p,job=inputs(tmp_path,kind);st,d=execute(tmp_path,p,[job])
    assert st['status']=='succeeded',st['nodes']
    report=json.loads((d/'analysis.json').read_text())['current']
    h=json.loads((d/'handoff.json').read_text())
    assert not h['host_started'] and not h['figure_created'] and report['source_sha256']==hashlib.sha256(p.read_bytes()).hexdigest()
    panel=json.loads((d/'request.json').read_text())['figures'][0]['panels'][0]
    cols,vals=curve_table(d/panel['source'],panel)
    assert panel['group_curves']=='require' and cols==['X','CO','X','H2']
    assert line_group_spec(panel,panel['column_map'],['#0072B2','#D55E00'])['datasets']==['PanelData_B','PanelData_D']
    expected_total=[]
    for i,(x,j,co,h2) in enumerate(TRUTH):
        a,b=F(str(co))/(100 if kind=='plain-small' else 1),F(str(h2))
        assert vals[i,0]==vals[i,2]==x
        assert vals[i,1]==pytest.approx(float(F(j)*a/100),rel=1e-14)
        assert vals[i,3]==pytest.approx(float(F(j)*b/100),rel=1e-14)
        expected_total.append(float(a+b))
    assert report['results']['sum_FE_pct']==pytest.approx(expected_total)
    assert report['results']['over_100_rows']==([] if kind=='plain-small' else [0])
    if kind not in ('csv','tsv'):
        basis=report['results']['faradaic_efficiency_input']
        assert basis['rows']==([4,6] if kind=='cached' else [2,4]) and basis['sheet']=='Electrode'
        bco=basis['series']['CO'];assert bco['source_column']==('E' if kind=='cached' else 'C') and sum(bco['basis_counts'].values())==3
        if kind in ('native','cached'):assert bco['basis_counts']=={'stored_fraction_as_percent':3}
    else:assert 'faradaic_efficiency_input' not in report['results']


@pytest.mark.parametrize('kind,issue',[('conditional','Electrode!C2'),('inherited','Electrode!C2'),
                                       ('dxf','Electrode!C2'),('uncached','Missing'),('above','FE in percent')])
def test_unverified_or_outside_existing_percent_range_refuses_without_partial_bundle(tmp_path,kind,issue):
    p,job=inputs(tmp_path,kind)
    st,d=execute(tmp_path,p,[job]);assert st['status']=='failed' and not d.exists() and issue in str(st['nodes'])


@pytest.mark.parametrize('first_raw',[True,False])
def test_adjacent_job_still_reads_unchanged_numeric_source_even_with_table_cache(tmp_path,first_raw):
    p,job=inputs(tmp_path,'native')
    raw=dict(id='Unscaled',mode='stability',x=job['x'],series=['CO','H2'],titles={'CO':'Stored CO','H2':'Stored H2'},
             source=p.name,axes=['Potential','Stored number'])
    st,d=execute(tmp_path,p,[raw,job] if first_raw else [job,raw])
    assert st['status']=='succeeded'
    for suffix,v in [('p1',.42),('p2',.60)]:
        with (d/('Unscaled_'+suffix+'.csv')).open(newline='') as f: assert float(list(csv.reader(f))[1][1])==v
    with (d/'Current.csv').open(newline='') as f:assert list(map(float,list(csv.reader(f))[1]))==pytest.approx([-.4,-8.4,-12.])


def test_current_vs_current_abscissa_is_legal_but_same_fe_current_roles_are_not(tmp_path):
    p,job=inputs(tmp_path,'native');job['x']='Total'
    st,d=execute(tmp_path,p,[job]);assert st['status']=='succeeded'
    with (d/'Current.csv').open(newline='') as f:assert list(map(float,list(csv.reader(f))[1]))==pytest.approx([-20,-8.4,-12.])
    for case in ('csv','native'):
        q=tmp_path/case;q.mkdir();p,job=inputs(q,case);job['current']='CO'
        st,d=execute(q,p,[job]);assert st['status']=='failed' and not d.exists()


@pytest.mark.parametrize('kind,ok',[('literal',True),('native',False)])
def test_x_reused_as_fe_does_not_silently_change_the_x_unit(tmp_path,kind,ok):
    p,job=inputs(tmp_path,kind);job['x']='CO';job['axes'][0]='CO FE (%)'
    st,d=execute(tmp_path,p,[job]);assert (st['status']=='succeeded') is ok
    if ok:
        with (d/'Current.csv').open(newline='') as f:assert list(map(float,list(csv.reader(f))[1]))==pytest.approx([42,-8.4,-12.])
    else:assert 'also supplies X' in str(st['nodes']) and not d.exists()
