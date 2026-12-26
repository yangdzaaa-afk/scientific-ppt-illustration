# SPDX-License-Identifier: MIT
"""LSV/CV are plots of authored measured columns, not implicit reference or area conversions."""
from copy import deepcopy
from hashlib import sha256
import csv
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest
from openpyxl import Workbook

K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from polarization_sources import binding,check_intent,inspect,require_effective
from origin_native import table
from scientific_ppt import run_request

Q='用 Origin 按这份配置绘制 CV 极化曲线，输出一个原生 OPJU。'
X='E (V vs SCE)';Y='Geometric current density (µA/cm²)'
A='E (mV vs Ag/AgCl)';I='I (mA)'
R=['E (V vs RHE)','Current density (mA/cm²)']
D=[[-.21,-4.3],[-.48,-3.2],[-.21,1.7]]
def panel(x=X,y=Y):return dict(id='Polar',technique='CV',axes=[x,y],source='run.csv')
def make(tmp,p=None,src=(X,Y),extra=None):
    p=panel() if p is None else p
    raw=tmp/p['source']
    with raw.open('w',newline='') as f:
        w=csv.writer(f);w.writerow(src);w.writerows(D)
    cfg=tmp/'req.json';cfg.write_text(json.dumps({'figures':[{'panels':[p]}],**(extra or {})},ensure_ascii=False))
    return cfg,raw

@pytest.mark.parametrize('x,y,axes,opts',[
    (A,I,R,{}),(X,Y,R,{}),('E (mV vs SCE)',Y,['E (V vs Ag/AgCl)',Y],{}),
    ('E (V vs Ag/AgCl (3 M KCl))',I,['E (V vs Ag/AgCl (sat. KCl))',I],{}),
    ('E (V vs Ag/AgCl (3 M KCl))',I,['E (V vs Ag/AgCl)',I],{}),
    (X,I,[X,Y],{}),(X,'I (A)',[X,I],{}),(X,'j_ECSA (mA/cm²)',[X,'Geometric j (mA/cm²)'],{}),
    (X,'j_BET (mA/cm²)',[X,'j (mA/cm²)'],{'y_unit':'geometricArea'}),
    (X,'j (A/m²)',[X,'j (mA/cm²)'],{}),(X,'|j| (mA/cm²)',[X,'j (mA/cm²)'],{}),
    (X,'-j (mA/cm²)',[X,'j (mA/cm²)'],{}),(X,'Current (A) (mA)',[X,I],{}),
    ('−E (V vs SCE)',I,[X,I],{}),('|E| (V vs SCE)',I,[X,I],{}),('Cell voltage (V)',I,[X,I],{}),('Overpotential (mV)',I,[X,I],{}),
    ('Ewe/V',I,[X,I],{}),(X,I,[X,I],{'potential_reference':'Ag/AgCl'}),
    (X,I,[X,I],{'output_reference':'RHE'}),(X,I,[X,I],{'ir_correction':.15}),
    (X,I,[X,I],{'x_unit':'rhe'}),(X,I,[X,I],{'y_unit':'geometricArea'}),
    (X,'Cell voltage (A)',[X,'Current (A)'],{}),(X,'log10|j| (mA/cm²)',[X,'log10|j| (mA/cm²)'],{}),
])
def test_conflicting_source_never_reaches_origin(tmp_path,monkeypatch,x,y,axes,opts):
    p=dict(panel(),axes=axes,curves=[{'x':0,'y':1,'name':'display alias'}],**opts);cfg,raw=make(tmp_path,p,(x,y));src=[f.read_bytes() for f in (cfg,raw)]
    writer=Mock(side_effect=AssertionError('No desktop build for mislabeled data'));monkeypatch.setattr('workflow_actions._origin_build',writer)
    dest=tmp_path/'result.opju';r=run_request(Q,sources=[cfg],destination=dest,allow_host=True)
    assert r['status']=='needs_input' and not dest.exists() and not writer.called
    assert src==[f.read_bytes() for f in (cfg,raw)]
    with pytest.raises(ValueError):table(raw,p)

@pytest.mark.parametrize('x,y,axes,opts',[
    (A,I,[A,I],{}),(X,Y,[X,Y],{}),('Ewe/V',I,[X,I],{'potential_reference':'SCE'}),
    ('η (mV)',I,['Overpotential (mV)',I],{}),('Cell voltage (V)',I,['Cell voltage (V)',I],{}),
    (X,'j (µA/mm²)',[X,'j (A/m²)'],{}),(X,'j_ECSA (mA/cm²)',[X,'Current density_(ECSA) (mA cm⁻²)'],{'y_unit':'ecsa'}),
    ('E (V vs Ag/AgCl (3 M KCl))',I,['E (V vs Ag/AgCl (3 M KCl))',I],{}),
    (X,'|j| (mA/cm²)',[X,'|j| (mA/cm²)'],{}),('Coordinate','Cu',R,{'x_unit':'rhe','y_unit':'geometricArea','potential_unit':'V','potential_reference':'RHE'}),
])
def test_matching_units_and_acquisition_order(tmp_path,x,y,axes,opts):
    p=dict(panel(),axes=axes,series=['Cu'],curves=[{'x':0,'y':1,'name':'duplicate potentials retained'}],**opts)
    cfg,raw=make(tmp_path,p,(x,y));got=inspect(cfg);b=got['panels'][0]
    assert b['axes']==axes and b['table_rows']==3 and got['table_sha256'][raw.name]==sha256(raw.read_bytes()).hexdigest()
    labels,measured=table(raw,p);assert labels==[b['curves'][0]['plot_x'],'duplicate potentials retained'] and measured.tolist()==D and b['curves'][0]['source_y']==y
    assert b['curves'][0]['unverified_source_fields'] if y=='Cu' else 'current_unit' not in b['curves'][0]['unverified_source_fields']

def test_shared_x_and_distinct_worksheet_curves(tmp_path):
    from openpyxl import load_workbook
    p=dict(panel(),source='two.xlsx',curves=[{'sheet':nm,'header_row':2,'x':3,'y':1,'yerr':2,'name':'run '+nm} for nm in ('left','right')])
    raw=tmp_path/'two.xlsx';book=Workbook();book.remove(book.active)
    for nm in ('left','right'):
        sh=book.create_sheet(nm);sh.append(['source']);sh.append(['ignored',Y,'SD (µA/cm²)',X])
        for x,y in D:sh.append([True,y if nm=='left' else -y,.04,x]);sh['A'+str(sh.max_row)].number_format='0%'
    book.save(raw);book.close();h,v=table(raw,p)
    assert v.tolist()==[[x,y,.04,x,-y,.04] for x,y in D]
    assert [(b['source_columns'],b['sheet']) for b in p['column_map']]==[([3,1,2],nm) for nm in ('left','right')]
    for col,val in [('C2','SD (mA)'),('C2','RSD'),('B2','I (A)')]:
        book=load_workbook(raw);book['right'][col]=val;book.save(tmp_path/'bad.xlsx');book.close()
        with pytest.raises(ValueError):table(tmp_path/'bad.xlsx',deepcopy(p))
    for coord in ('B3','C5','D4'):
        book=load_workbook(raw);book['right'][coord].number_format='0.00%';book.save(tmp_path/'bad.xlsx');book.close()
        with pytest.raises(ValueError,match='percentage'):table(tmp_path/'bad.xlsx',deepcopy(p))
    r=tmp_path/'raw.csv';r.write_text(f'{X},{Y},Total current (mA)\n.4,1,-2\n.3,2,-3\n')
    with pytest.raises(ValueError):table(r,panel())

def test_effective_preset_and_original_bytes_before_drawing(tmp_path):
    p=dict(id='P',technique='CV',source='run.csv',x_unit='rawReference',y_unit='geometricArea')
    preset={'axisLabels':{'polarization':{'x':{'rawReference':X},'y':{'geometricArea':Y}}}}
    (tmp_path/'style.json').write_text(json.dumps(preset));cfg,raw=make(tmp_path,p,extra={'preset':'style.json'})
    bound=inspect(cfg);effective=p|{'axes':[X,Y]};require_effective(cfg,bound,[effective])
    with pytest.raises(ValueError):require_effective(cfg,bound,[effective|{'axes':R}])
    raw.write_text(raw.read_text().replace('-4.3','-41.3'))
    with pytest.raises(ValueError):require_effective(cfg,bound,[effective])
    with pytest.raises(ValueError):require_effective(cfg,bound,[])

@pytest.mark.parametrize('question', ['将电位换算为 RHE 后再绘图','画图，同时做 iR 补偿','归一化不是图题，请按面积归一化', 'convert to RHE','请转成RHE'])
def test_no_silent_scientific_conversion(question):
    with pytest.raises(ValueError):check_intent(question)

def test_prepared_only_and_readability():
    check_intent('绘制已准备好的曲线，不做 iR 补偿。');check_intent(Q)
    bound=binding(panel(),X,Y);assert bound['coordinate_quantity']=='electrode' and not bound['unverified_source_fields']

def test_explicit_natural_axes_cannot_disagree_with_recipe(tmp_path):
    cfg,raw=make(tmp_path)
    inspect(cfg,request="按配置画 CV，横轴用 E (V vs SCE)，纵轴为 Geometric current density (µA/cm²)。")
    for q in ["横轴用 E (V vs RHE)","纵轴用 I (A)","纵轴为 j (mA/cm²)"]:
        with pytest.raises(ValueError):inspect(cfg,request=q)

def test_coordinate_declaration_validated_when_user_names_axis(tmp_path):
    p=panel();p['potential_reference']='SCE'
    cfg,raw=make(tmp_path,p,('Ewe/V',Y))
    proof=inspect(cfg,request='绘制 CV，横轴用 E (V vs SCE)。')
    assert 'job.potential_reference' in proof['panels'][0]['curves'][0]['potential_evidence']
