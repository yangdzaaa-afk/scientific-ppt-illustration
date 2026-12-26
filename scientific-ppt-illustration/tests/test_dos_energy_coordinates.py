# SPDX-License-Identifier: MIT
"""Energy zero, differential density units, retained samples and localized DOS/PDOS conversion."""
from copy import deepcopy
from decimal import Decimal as D
import csv
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pytest
from openpyxl import Workbook
K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from dos_coordinates import quantity,settings,values
from origin_analysis import derive
from origin_native import table
from scientific_ppt import run_request

F=D('13.605693122990')
Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
CV=dict(energy_from='Ry',energy_to='eV',density_from='states/Ry',density_to='states/eV')
def job(x='Unshifted Energy (Ry)',y=('d PDOS (states/Ry)','s PDOS (states/Ry)'),**kw):
    return dict(id='Spin',mode='pdos',source='dos.csv',energy=x,series=list(y),axes=['E−E_F (eV)','PDOS (states/eV)'],
                fermi=.125,dos_conversion=CV,**kw)
def write(tmp,j,xx=None,yy=None,book=False,other=None):
    xx=xx if xx is not None else [.25,.125,-.125,-.375];yy=yy if yy is not None else [[2.5,1.8,1.,.5],[-.2,-.1,-.4,-.6]]
    orig=[j['energy'],*j['series']];vals=list(zip(xx,*yy));path=tmp/('source.xlsx' if book else 'source.tsv')
    if book:
        wb=Workbook();ws=wb.active;ws.title='Original';wb.create_sheet('Other');ws.append(['metadata']);ws.append(['unused',*orig[::-1]])
        for r in vals:ws.append([True,*r[::-1]])
        wb.save(path);wb.close();m=dict(zip(['E','d','s'],range(len(orig)+1,1,-1)))
        j=dict(j,energy='E',series=list(m)[1:],columns=m,sheet='Original',header_row=2,rows=[3,len(vals)+2])
    else:
        with path.open('w',newline='') as f:w=csv.writer(f,delimiter='\t');w.writerow(orig);w.writerows(vals)
    j=dict(j,source=path.name);cfg=tmp/'jobs.json';cfg.write_text(json.dumps(dict(jobs=[j,*([j|other] if other else [])]),ensure_ascii=False))
    pin=lambda:[hashlib.sha256(p.read_bytes()).hexdigest() for p in (cfg,path)];old=pin()
    out=tmp/'analysis';r=run_request(Q,sources=[cfg],destination=out);assert pin()==old
    if out.exists():
        h=json.loads((out/'handoff.json').read_text());assert h['host_started'] is False and h['figure_created'] is False
        assert h['source_sha256']==dict(zip([cfg.name,path.name],old));assert not list(out.glob('*.opju'))
    return r,out
@pytest.mark.parametrize('book',[False,True])
@pytest.mark.parametrize('op',['Ry-to-eV','eV-to-Ry','different-Fermi-unit'])
def test_reciprocal_density_and_offset_invariant(tmp_path,book,op):
    j=job();factor=F
    if op=='eV-to-Ry':
        j.update(energy='E (eV)',series=['d DOS (states/eV)','s DOS (states/eV)'],axes=['E−E_F (Ry)','PDOS (states/Ry)'],
                 dos_conversion=dict(energy_from='eV',energy_to='Ry',density_from='states/eV',density_to='states/Ry'));factor=1/F
    if op=='different-Fermi-unit':j['dos_conversion']=CV|{'fermi_unit':'eV'};j['fermi']=float(F*D('.125'))
    j['group_curves']='require';r,out=write(tmp_path,j,book=book);assert r['status']=='succeeded',r.get('action_registry')
    p=json.loads((out/'request.json').read_text())['figures'][0]['panels'][0];assert p['group_curves']=='require' and p['axes']==j['axes'];h,v=table(out/p['source'],p)
    xx=[D('.25'),D('.125'),D('-.125'),D('-.375')];ys=[[D(i) for i in ('2.5','1.8','1','.5')],[D(i) for i in ('-.2','-.1','-.4','-.6')]]
    # Native worksheet encodes each independent X,Y pair; source order, aliases and spin signs remain bound.
    if not book:assert p['curves'][0]['y']==j['series'][0].replace('Ry','eV') if op!='eV-to-Ry' else p['curves'][0]['y']==j['series'][0].replace('eV','Ry')
    for ix,(spec,yy) in enumerate(zip(p['column_map'],ys)):
        assert spec['source_columns']==[0,ix+1];x=v[:,spec['x']];y=v[:,spec['y']]
        np.testing.assert_allclose(x,[float((i-D('.125'))*factor) for i in xx],rtol=2e-14,atol=2e-15)
        np.testing.assert_allclose(y,[float(i/factor) for i in yy],rtol=2e-14)
        rint=sum((float(b)-float(a))*(float(c)+float(d))/2 for a,b,c,d in zip(xx,xx[1:],yy,yy[1:]))
        assert sum((b-a)*(c+d)/2 for a,b,c,d in zip(x,x[1:],y,y[1:]))==pytest.approx(rint)
    result=json.loads((out/'analysis.json').read_text())['spin']['results']['dos_coordinates']
    assert result['energy_factor']==pytest.approx(float(factor)) and result['energy_header']==j['energy'] and len(result['density'])==2
    assert json.loads((out/'handoff.json').read_text())['jobs'][0]['dos_coordinates']['explicit_conversion']
@pytest.mark.parametrize('text', ['E−E_F (eV)','E – Efermi (Ry)','Energy relative to Fermi level (eV)','Fermi-referenced Energy (eV)','E−E_{F} (eV)'])
def test_already_referenced_source_cannot_be_shifted_again(text):
    j=job();j.update(energy=text,series=['s (states/eV)'],axes=['E−E_F ('+('Ry' if 'Ry' in text else 'eV')+')','DOS (states/eV)'])
    j.pop('dos_conversion');j['fermi']=2.
    with pytest.raises(ValueError,match='(second|source|DOS)'):settings(j)
    j.pop('fermi');b=settings(j);assert b['plot_reference']=='fermi_relative' and b['fermi_in_source_units']==0
@pytest.mark.parametrize('x,y,ax,ay,extras',[
    ('Energy (Ry)','DOS (states/Ry)','Energy (eV)','DOS (states/eV)',{}),
    ('Energy (Ry)','DOS (states/Ry)','Energy (Ry)','DOS (states/eV)',{}),
    ('Energy (eV)','Spin up DOS (states/eV)','E−E_F (eV)','DOS (states/eV)',{}),
    ('k distance','DOS (states/eV)','Energy (eV)','DOS (states/eV)',{}),
    ('E_F−E (eV)','DOS (states/eV)','E−E_F (eV)','DOS (states/eV)',{}),
    ('E−E_F + 0.3 eV','DOS (states/eV)','E−E_F (eV)','DOS (states/eV)',{}),
    ('E (Ha)','DOS (states/Ry)','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV}),
    ('Energy (Ry)','IDOS (states)','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV}),
    ('Energy (mJ)','d (states/Ry)','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV}),
    ('Energy (Ry per atom)','d (states/Ry)','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV}),
    ('Energy (Ry)','Intensity (a.u.)','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV}),
    ('Energy (eV)','DOS (states/eV)','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV}),
    ('Energy (Ry)','DOS (g/Ry)','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV}),
    ('Energy (Ry)','DOS (states/Ry/cell)','Energy (eV)','DOS (states/eV/atom)',{'dos_conversion':CV}),
    ('Energy (Ry)','DOS (states/(Ry·Å³))','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV}),
    ('Energy (Ry)','DOS (states/Ry)','Energy (eV)','DOS (states/Ry)',{'dos_conversion':CV|{'density_to':'states/Ry'}}),
    ('Energy (eV)','s (states/eV)','Absolute Energy (eV)','DOS (states/eV)',{'fermi':5}),
    ('E−E_F (eV)','s (states/eV)','E−E_F (eV)','DOS (states/eV)',{'dos_reference':'unshifted'}),
    ('E−VBM (eV)','s (states/eV)','E−E_F (eV)','DOS (states/eV)',{'fermi':3}),
    ('Energy (Ry)','DOS (states/Ry)','Energy (eV)','DOS (states/eV)',{'dos_conversion':CV|{'fermi_unit':'eV'}}),
])
def test_mislabel_or_untracked_reference_never_publishes(tmp_path,x,y,ax,ay,extras):
    j={'id':'Spin','mode':'dos','source':'dos.csv','energy':x,'series':[y],'axes':[ax,ay],**extras}
    r,out=write(tmp_path,j,yy=[[2.5,1.8,1.,.5]]);assert r['status']!='succeeded' and not out.exists()
@pytest.mark.parametrize('src,dst',[('states/Ry/atom','states/eV/atom'),('states/(Ry·Å³)','states eV⁻¹ Å⁻³'),('states/Ry/cell','states/(eV cell)'),('states/(spin Ry)','states/eV/spin')])
def test_declared_matching_additional_normalization(src,dst):
    j=job();j.update(series=['PDOS ('+src+')'],axes=['E−E_F (eV)','PDOS ('+dst+')']);assert settings(j)['density'][j['series'][0]]['factor']==pytest.approx(float(1/F))
def test_preserve_named_alt_zero_without_an_offset():
    j=dict(energy='E−VBM (eV)',series=['s'],axes=['E−VBM (eV)','PDOS']);assert settings(j)['plot_reference']=='VBM'
def test_multi_job_all_or_nothing(tmp_path):
    r,out=write(tmp_path,job(),other={'id':'Mislabel','axes':['Absolute Energy (eV)','PDOS (states/eV)']});assert r['status']!='succeeded' and not out.exists()
def test_numeric_overflow_refused():
    j=job();v={'Unshifted Energy (Ry)':np.array([1e307,1e308]),j['series'][0]:np.array([2.,1.]),j['series'][1]:np.array([3.,4.])}
    with pytest.raises(ValueError,match='finite'):values(j,v.__getitem__)
def test_unannotated_legacy_and_no_source_mutation():
    j={'mode':'dos','energy':'X','series':['Y'],'axes':['X','Y'],'fermi':2};a=np.array([[1.,3.],[2.,4.],[3.,5.]]);copy=a.copy()
    plots,b=derive(j,['X','Y'],a);np.testing.assert_array_equal(plots[0][2][:,0],[-1.,0.,1.]);np.testing.assert_array_equal(a,copy)
    assert b['dos_coordinates']['unverified_source_units']==['X','Y'] and b['dos_coordinates']['source_reference'] is None

@pytest.mark.parametrize("series,headers",[
    (["d (states/Ry)","d (states/Rydberg)"],None),
    (["weight (states/Ry/cell)"],{"weight (states/Ry/cell)":"weight (states/Ry)"}),
])
def test_derived_column_collision_and_conflicting_projected_labels(series,headers):
    j=job();j["series"]=series
    with pytest.raises(ValueError):settings(j,headers)
