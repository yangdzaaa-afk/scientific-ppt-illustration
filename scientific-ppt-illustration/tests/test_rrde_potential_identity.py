# SPDX-License-Identifier: MIT
"""A voltage scale can convert; an electrode reference cannot be changed by a title."""
import csv
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import sys

from openpyxl import Workbook
import numpy as np
import pytest
K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from rrde_potential import conditions
from scientific_ppt import run_request
from origin_curves import curve_table

Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
H=lambda path:sha256(path.read_bytes()).hexdigest()
DATA=[('180','-1','0'),('127.5','-1.25','125'),('90','-1.5','187.5'),('127.5','-2','125'),('220','-2.5','250')]


def execute(tmp,raw='Potential (mV vs Ag/AgCl)',dst='Potential (V vs Ag/AgCl)',*,
            rows=DATA,opts=None,book=False,config=None):
    headers=[raw,'Disk (mA)','Ring (µA)'];file=tmp/('orr.xlsx' if book else 'orr.csv')
    cols=dict(zip(['E','D','R'],headers));kw={}
    if book:
        wb=Workbook();sheet=wb.active;sheet.title='Experiment';sheet.append(['Synthetic instrument fixture']);sheet.append(headers)
        for r in rows:sheet.append([float(x) for x in r])
        wb.save(file);cols={'E':1,'D':2,'R':3};kw.update(sheet='Experiment',header_row=2,rows=[3,2+len(rows)])
    else:
        with file.open('w',newline='',encoding='utf-8') as f:
            w=csv.writer(f);w.writerow(headers);w.writerows(rows)
    job=dict(id='Cell',source=file.name,mode='rrde',x='E',disk='D',ring='R',collection=.25,
             columns=cols,axes=[dst,'n'],**kw) | (opts or {})
    cfg=tmp/'jobs.json';cfg.write_text(json.dumps({'jobs':[job],**(config or {})},ensure_ascii=False),encoding='utf-8')
    before=[H(cfg),H(file)]
    out=tmp/'derived';result=run_request(Q,sources=[cfg],destination=out)
    assert [H(cfg),H(file)]==before
    if result['status']=='succeeded':
        hand=json.loads((out/'handoff.json').read_text());assert not hand['host_started'] and not hand['figure_created']
        assert hand['source_sha256']==dict(zip([cfg.name,file.name],before))
        assert all(H(out/k)==v for k,v in hand['derived_sha256'].items())
    else:assert not out.exists()
    return result,out


@pytest.mark.parametrize('raw,axis,opts,scale,book',[
    ('Potential (mV vs Ag/AgCl)','Potential (V vs. Ag/AgCl)',{},'0.001',False),
    ('E vs Ag/AgCl (3 M KCl) [mV]','E (V vs Ag/AgCl (3 M KCl))',{},'0.001',True),
    ('E (V vs RHE)','E vs RHE [mV]',{},'1000',False),
    ('E [µV vs SHE]','Potential [mV vs SHE]',{},'0.001',False),
    ('Measured','Potential (V vs Ag/AgCl)',dict(potential_unit='mV',potential_reference='Ag/AgCl'),'0.001',False),
    ('E','Potential (V vs RHE)',{},'1',False),
    ('Rotation speed (rpm)','Rotation speed (rpm)',{},'1',False)])
def test_actual_both_xy_bindings(tmp_path,raw,axis,opts,scale,book):
    result,out=execute(tmp_path,raw,axis,opts=opts,book=book);assert result['status']=='succeeded',result
    info=json.loads((out/'analysis.json').read_text())['cell']['results'];proof=info['potential_contract']
    assert proof['source_header']==raw and proof['axis_title']==axis and proof['multiplier']==float(scale)
    if raw in ('E','Rotation speed (rpm)'):assert proof['basis']==['legacy_verbatim_coordinate_no_independent_source_evidence']
    request=json.loads((out/'request.json').read_text());panels=request['figures'][0]['panels']
    assert [p['axes'][0] for p in panels]==[axis,axis]
    # Independent charge/collection arithmetic; use exact fractions and original, nonsorted row order.
    ary=[list(map(F,row)) for row in DATA]
    disk=[abs(d)*F('0.001') for _,d,_ in ary]; ring=[v*F('0.000001')/F('.25') for _,_,v in ary]
    x=[float(v[0]*F(scale)) for v in ary];n=[float(4*d/(d+r)) for d,r in zip(disk,ring)]
    peroxide=[float(200*r/(d+r)) for d,r in zip(disk,ring)]
    np.testing.assert_allclose(info['n'],n);np.testing.assert_allclose(info['peroxide_pct'],peroxide)
    for panel,y in zip(panels,[n,peroxide],strict=True):
        _,vals=curve_table(out/panel['source'],panel);m,=panel['column_map']
        np.testing.assert_allclose(vals[:,m['x']],x,rtol=1e-14);np.testing.assert_allclose(vals[:,m['y']],y)
    assert not list(out.glob('*.opju')) and not list(out.glob('*.pptx'))


@pytest.mark.parametrize('raw,axis,opts,book',[
    ('Potential (mV vs Ag/AgCl)','Potential (V vs RHE)',{},False),
    ('E (V vs SHE)','E (V vs NHE)',{},False),
    ('E (V vs Ag/AgCl (3 M KCl))','E (V vs Ag/AgCl (sat. KCl))',{},True),
    ('E (V vs Ag/AgCl (3 M KCl))','E (V vs Ag/AgCl)',{},False),
    ('E (V vs Ag/AgCl (3 M KCl))','E (V vs Ag/AgCl (3 m KCl))',{},False),
    ('E (mV)','Potential (V vs RHE)',{},False),
    ('E vs RHE','E (V vs RHE)',{},False),
    ('E (mV vs RHE)','E (V vs RHE)',{'potential_unit':'V'},True),
    ('E (mV vs SCE)','E (V vs RHE)',{'potential_reference':'RHE'},False),
    ('E (V vs Ag/AgCl)','E (V vs RHE)',{'reference_offset_v':.2},False),
    ('E (V vs RHE)','E (V vs RHE or SHE)',{},False),
    ('E (mV vs unknown)','E (V vs RHE)',{},False),
    ('Scan rate (mV/s)','Potential (V vs RHE)',{},False),
    ('E (10⁻³ V vs RHE)','Potential (V vs RHE)',{},False),
    ('Time (s)','Potential (V vs RHE)',{},True),
    ('E (mV vs RHE)','Energy (eV)',{},False),
    ('E (mV vs RHE)','E (V vs RHE)',{'ring_unit':'mA'},True)])
def test_scientific_or_label_conflicts_no_handoff(tmp_path,raw,axis,opts,book):
    result,_=execute(tmp_path,raw,axis,opts=opts,book=book)
    assert result['status']=='needs_input'


def test_whole_config_cannot_silently_supply_calibration(tmp_path):
    r,_=execute(tmp_path,config={'potential_reference':'SHE'});assert r['status']=='needs_input'


def test_positional_alias_not_original_header():
    j=dict(x='E (V vs RHE)',columns={'E (V vs RHE)':1},axes=['Potential (V vs RHE)','n'])
    proof=conditions(j)
    assert proof['source_header'] is None and proof['source_reference'] is None and proof['multiplier']==1
    assert proof['basis']==['legacy_verbatim_coordinate_no_independent_source_evidence']


@pytest.mark.parametrize("target",["Ag/AgNO3 in MeCN","Ag/AgNO₃ in MeCN","Ag/AgNO3 in ethanol",
    "Ag/AgNO3","Ag/AgCl in MeCN","Ag/Ag+ in MeCN","Ag wire","RHE"])
def test_nonaqueous_silver_nitrate_is_literal_not_an_offset(target):
    job={"x":"Potential (V vs Ag/AgNO₃ in MeCN)","axes":["Potential (V vs "+target+")","Current (A)"]}
    if target not in ("Ag/AgNO3 in MeCN","Ag/AgNO₃ in MeCN"):
        with pytest.raises(ValueError):conditions(job)
        return
    bound=conditions(job)
    assert bound["source_reference"]==bound["axis_reference"]=="Ag/AgNO3 [inMeCN]"
    assert bound["multiplier"]==1. and bound["reference_conversion"].startswith("none")
