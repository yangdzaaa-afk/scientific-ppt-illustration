# SPDX-License-Identifier: MIT
"""Measured scan rates/branch densities are input evidence. Axis titles specify only displayed units."""
import csv
from fractions import Fraction as F
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import numpy as np
from openpyxl import Workbook
import pytest

PKG=Path(__file__).resolve().parents[1];sys.path.insert(0,str(PKG/'scripts'))
from cdl_units import conditions
from origin_curves import curve_table
from scientific_ppt import run_request
Q="按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"


def case(d,rate,ja,jc,axes=None,*,projected=False,extra=None):
    headers=[v[0] for v in (rate,ja,jc)]
    canonical=[];source_rows=[]
    for i,r in enumerate([30,10,60,20,40,30]):
        e=F(['.015','-.021','.012','-.009','.008','-.005'][i]);delta=F(1,8)+F(r,50)+e
        offset=F(2)+F(r,10000)  # Both branch currents are positive. Do not guess CV branch by sign.
        canonical.append((F(r),delta));source_rows.append([float(F(r)/rate[1]),float((offset+delta)/ja[1]),float((offset-delta)/jc[1])])
    selection={}
    if projected:
        p=d/'signals.xlsx';b=Workbook();s=b.active;s.title='CV';b.create_sheet('Do not select')
        s.append(['not a header']);s.append(['unused row']);s.append(['QC',jc[0],rate[0],ja[0]])
        for x,a,c in source_rows:s.append([True,c,x,a])
        b.save(p);b.close()
        names=['speed_alias','a_alias','c_alias']
        selection=dict(sheet='CV',rows=[4,9],header_row=3,columns=dict(zip(names,[3,4,2])))
    else:
        p=d/'signals.csv'
        with p.open('w',newline='') as f:
            w=csv.writer(f);w.writerow(headers);w.writerows(source_rows)
        names=headers
    j=dict(id='Cap',mode='cdl',source=p.name,rate_mv_s=names[0],ja_ma_cm2=names[1],jc_ma_cm2=names[2],area_cm2=.5,cs_F_cm2=.001,**selection)
    if axes is not None:j['axes']=axes
    j.update(extra or {})
    return p,j,canonical


def run(d,p,job):
    cfg=d/'job.json';cfg.write_text(json.dumps({'jobs':[job]},ensure_ascii=False));out=d/'result'
    before=[f.read_bytes() for f in (p,cfg)]
    s=run_request(Q,sources=[cfg],destination=out)
    assert [f.read_bytes() for f in (p,cfg)]==before
    return s,out


def ols(rows):
    n=len(rows);mx=sum(x for x,y in rows)/n;my=sum(y for x,y in rows)/n
    b=sum((x-mx)*(y-my) for x,y in rows)/sum((x-mx)**2 for x,y in rows)
    return b,my-b*mx


@pytest.mark.parametrize('r,a,c',[
    (('rate',F(1)),('a',F(1)),('c',F(1))),
    (('Scan rate (V/s)',F(1000)),('Anodic j (A/m²)',F(1,10)),('Cathodic j (µA cm⁻²)',F(1,1000))),
    (('Scan rate / mV min⁻¹',F(1,60)),('Anodic (A/cm²)',F(1000)),('Cathodic (A/cm²)',F(1000))),
    (('Scan rate [µV/s]',F(1,1000)),('Anodic [µA/mm²]',F(1,10)),('Cathodic [A/m²]',F(1,10))),
])
@pytest.mark.parametrize('axes,x_to_mv_s,y_to_ma_cm2',[
    (None,F(1),F(1)),(['扫速 (V/min)','半差电流密度 (µA/mm²)'],F(1000,60),F(1,10))
])
def test_real_cli_keeps_original_points_and_sorted_native_ols_references(tmp_path,r,a,c,axes,x_to_mv_s,y_to_ma_cm2):
    p,j,canonical=case(tmp_path,r,a,c,axes)
    state,out=run(tmp_path,p,j);assert state['status']=='succeeded',state['nodes']
    results=json.loads((out/'analysis.json').read_text())['cap']['results']
    b,k=ols(canonical);plotted=[(x/x_to_mv_s,y/y_to_ma_cm2) for x,y in canonical];sb,sk=ols(plotted)
    assert results['slope']==pytest.approx(float(sb))
    assert results['intercept']==pytest.approx(float(sk))
    assert results['cdl_F_cm2']==pytest.approx(float(b)) and results['cdl_mF_cm2']==pytest.approx(float(1000*b))
    assert results['ecsa_cm2']==pytest.approx(float(500*b))
    p0=json.loads((out/'request.json').read_text())['figures'][0]['panels'][0]
    assert p0['axes']==(axes or ['Scan rate (mV s⁻¹)','|Δj|/2 (mA cm⁻²)'])
    assert [(v['x'],v['y'],v['kind']) for v in p0['curves']]==[('X','Observed','scatter'),('Reference','OLS','line')]
    _,values=curve_table(out/p0['source'],p0)
    reference=sorted(x for x,y in plotted)
    np.testing.assert_allclose(values,[[float(x),float(y),float(rx),float(sb*rx+sk)] for (x,y),rx in zip(plotted,reference)],rtol=1e-12)
    hand=json.loads((out/'handoff.json').read_text())
    assert not hand['figure_created'] and not hand['host_started'] and hand['source_sha256'][p.name]==sha256(p.read_bytes()).hexdigest()
    assert hand['jobs'][0]['cdl']['slope_to_F_cm2']==pytest.approx(float(y_to_ma_cm2/x_to_mv_s))


@pytest.mark.parametrize('declaration,header,ok',[
    (None,True,True),(None,False,False),({'rate':'V/s','ja':'A/m²','jc':'µA/cm²'},False,True),
    ({'rate':'mV/s'},True,False)
])
def test_real_xlsx_projection_uses_physical_columns_or_author_declaration_not_aliases(tmp_path,declaration,header,ok):
    p,j,canonical=case(tmp_path,('Scan (V/s)',F(1000)),('Anodic (A/m²)',F(1,10)),('Cathodic (µA/cm²)',F(1,1000)),projected=True)
    if not header:j.pop('header_row')
    if declaration:j['cdl_units']=declaration
    state,out=run(tmp_path,p,j);assert (state['status']=='succeeded') is ok
    if not ok:assert not out.exists();return
    r=json.loads((out/'analysis.json').read_text())['cap']['results']
    assert r['cdl_F_cm2']==pytest.approx(float(ols(canonical)[0]))
    assert r['cdl_unit_contract']['inputs']['ja']['source_header']==('Anodic (A/m²)' if header else None)


@pytest.mark.parametrize('name',[
    'Total current (mA)','j [mA/mg]','j (mA/cm⁻²)','j (mA/cm₂)','j (mA/cm³)','log10_ja (mA/cm²)',
    'j (mA/cm²) [A/m²]','j (MA/cm²)','j [mA/mm²/s]','|jc| (mA/cm²)','mass activity (mA/cm²)',
])
def test_total_mass_other_dimensions_or_transformed_values_are_not_density_even_with_area(tmp_path,name):
    p,j,_=case(tmp_path,('r',F(1)),(name,F(1)),('jc (mA/cm²)',F(1)),extra={'cdl_units':{'ja':'mA/cm²'}})
    state,out=run(tmp_path,p,j);assert state['status']=='failed' and not out.exists()


def test_normalization_basis_and_external_constants_are_not_guessed(tmp_path):
    p,j,vals=case(tmp_path,('r',F(1)),('ja_ECSA (mA/cm²)',F(1)),('jc [mA cm_ECSA⁻²]',F(1)))
    with pytest.raises(ValueError,match='ECSA/BET'):conditions(j)
    j.pop('cs_F_cm2');state,out=run(tmp_path,p,j)
    assert state['status']=='succeeded';s=json.loads((out/'analysis.json').read_text())['cap']['results']
    assert s['cdl_unit_contract']['area_basis']=='ecsa' and 'ecsa_cm2' not in s
    for bad in [j|{'jc_ma_cm2':'geometric cathodic j (mA/cm²)'},j|{'cdl_units':{'area_basis':'geometric'}},
                j|{'axes':['Rate','Geometric j (mA/cm²)']}]:
        with pytest.raises(ValueError):conditions(bad)
    plain=dict(rate_mv_s='r',ja_ma_cm2='a',jc_ma_cm2='c',cs_F_cm2=.001)
    for bad in [plain,plain|{'area_cm2':True},plain|{'area_cm2':1,'cs_F_cm2':0},plain|{'area_cm2':1,'cs_F_cm2':float('nan')}]:
        with pytest.raises(ValueError):conditions(bad)

def test_units_do_not_consume_neutral_derivative_titles_or_potential_notes():
    j=dict(rate_mv_s='dE/dt',ja_ma_cm2='ja (at 0.2 V vs RHE) [mA/cm²]',jc_ma_cm2='jc [mA/cm²]',
           axes=['dE/dt','|Δj|/2'],cdl_units={'rate':'mV/s'})
    r=conditions(j)
    assert r['slope_to_F_cm2']==1 and r['inputs']['rate']['basis']=={'cdl_units.rate':'mV/s'}
    assert 'not verified' in r['scope']


@pytest.mark.skipif(sys.platform!='win32' or os.environ.get('SPI_TEST_PRIVATE_ORIGIN')!='1',
                    reason='requires explicitly authorized private Windows OriginPro')
def test_private_origin_reopens_measured_density_scatter_and_independent_sorted_ols(tmp_path):
    from origin_native import prepare,reopen,verify_table
    from origin_session import origin_session
    p,j,rows=case(tmp_path,('ν (V/s)',F(1000)),('ja [A/m²]',F(1,10)),('jc [µA/cm²]',F(1,1000)))
    state,out=run(tmp_path,p,j);assert state['status']=='succeeded'
    panel=json.loads((out/'request.json').read_text())['figures'][0]['panels'][0]
    source=out/panel['source'];project=tmp_path/'cdl.opju';b,k=ols(rows)
    with origin_session() as op:
        graph,_=prepare(op,panel,source,project,{}, {},native_only=True);graph=reopen(op,project,graph.name)
        assert [curve.name for curve in graph[0].plot_list()]==['PanelData_B','PanelData_D']
        v=verify_table(op,source,panel,return_values=True);expected_x=sorted(x for x,y in rows)
        np.testing.assert_allclose(v,[[float(x),float(y),float(sx),float(b*sx+k)] for (x,y),sx in zip(rows,expected_x)])
