# SPDX-License-Identifier: MIT
"""OLS x-intercept in the declared coordinates, not a semiconductor property estimator."""
from decimal import Decimal as D
from pathlib import Path
from hashlib import sha256
import csv,json,sys
import numpy as np
from openpyxl import Workbook
import pytest
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from mott_coordinates import cap,settings,values
from scientific_ppt import run_request
from origin_native import table
Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
X=[.4,0.,.6,.2];C=[1/np.sqrt(1+2*x) for x in X]
def job(x='E (mV vs Ag/AgCl)',c='Capacitance (µF)',axes=None,**kw):return dict(id='MS',mode='mott',source='source.csv',x=x,capacitance=c,axes=axes or ['E (V vs Ag/AgCl)','1/C² (F⁻²)'],**kw)
def execute(folder,j,data,*,book=False,extra=None,percent=False):
    cols=list(data);p=folder/('raw.xlsx' if book else 'raw.tsv');cfg=folder/'jobs.json';out=folder/'fit';j={**j,'source':p.name};rows=list(zip(*data.values(),strict=True))
    if book:
        w=Workbook();s=w.active;s.title='Measurement';w.create_sheet('Other');s.append(['Instrument metadata']);s.append(['ignored',*cols[::-1]])
        for row in rows:s.append([True,*row[::-1]])
        if percent:s['B4'].number_format='0.00%'
        w.save(p);w.close();names={k:'slot'+str(i) for i,k in enumerate(cols)};j.update(columns={names[k]:len(cols)+1-i for i,k in enumerate(cols)},sheet='Measurement',header_row=2,rows=[3,len(rows)+2])
        for k in ('x','capacitance','inverse_capacitance_squared','frequency'):
            if k in j:j[k]=names[j[k]]
    else:
        with p.open('w',newline='') as f:z=csv.writer(f,delimiter='\t');z.writerow(cols);z.writerows(rows)
    cfg.write_text(json.dumps({'jobs':[j,*([j|extra] if extra else [])]},ensure_ascii=False));pin=lambda:[sha256(f.read_bytes()).hexdigest() for f in (cfg,p)];before=pin();r=run_request(Q,sources=[cfg],destination=out)
    assert pin()==before
    if r['status']=='succeeded':
        h=json.loads((out/'handoff.json').read_text());assert h['source_sha256']==dict(zip([cfg.name,p.name],before)) and not h['host_started'] and not h['figure_created']
    else:assert not out.exists()
    return r,out
@pytest.mark.parametrize('book',[False,True])
@pytest.mark.parametrize('mode', ['raw','mV-out','µF-out','areal','m2','inverse','inverse-area','negative'])
def test_exact_slope_intercept_native_observed_and_ols(tmp_path,book,mode):
    j=job();x=j['x'];y=j['capacitance'];factor=1.;yf=1.;xs=[1000*v for v in X];ys=[1e6*v for v in C]
    if mode=='mV-out':j['axes'][0]='E (mV vs Ag/AgCl)';factor=1000
    if mode=='µF-out':j['axes'][1]='1/C² (µF⁻²)';yf=1e-12
    if mode in ('areal','m2','inverse-area'):
        y='Geometric C (mF/m²)' if mode=='m2' else 'Geometric C (µF/cm²)';j['capacitance']=y;j['axes'][1]='1/C² (cm⁴/F²)'
        if mode=='m2':ys=[1e7*v for v in C]
    if mode in ('inverse','inverse-area'):
        y='1/C² (cm⁴/µF²)' if mode=='inverse-area' else '1/C² (µF⁻²)';j.pop('capacitance');j['inverse_capacitance_squared']=y;ys=[(1+2*v)*1e-12 for v in X]
    if mode=='negative':ys=[1e6/np.sqrt(2-2*v) for v in X]
    status,out=execute(tmp_path,j,{x:xs,y:ys,'Frequency (Hz)':[1000]*4},book=book)
    assert status['status']=='succeeded',status.get('errors')
    a=json.loads((out/'analysis.json').read_text())['ms']['results'];expect=(-2 if mode=='negative' else 2)*yf/factor;zero=(1 if mode=='negative' else -.5)*factor
    assert a['slope']==pytest.approx(expect) and a['x_intercept']==pytest.approx(zero)
    m=a['mott_coordinates'];assert m['reference']=='Ag/AgCl' and m['source_capacitance']==y and m['potential_unit']=='mV' and m['frequency']['Hz']==1000
    assert a['x_intercept_extrapolated'] and a['x_intercept_unit']==('mV' if mode=='mV-out' else 'V')
    assert not any(k in a for k in ('flat_band_potential','donor_density','carrier_density','permittivity'))
    p=json.loads((out/'request.json').read_text())['figures'][0]['panels'][0];h,v=table(out/p['source'],p);assert p['axes']==j['axes']
    xx=np.array(X)*factor;yy=(2-2*np.array(X) if mode=='negative' else 1+2*np.array(X))*yf
    np.testing.assert_allclose(v[:,0],xx);np.testing.assert_allclose(v[:,1],yy,rtol=1e-13,atol=0);np.testing.assert_allclose(v[:,2],sorted(xx));np.testing.assert_allclose(v[:,3],yy[np.argsort(xx)],rtol=1e-13,atol=0)
@pytest.mark.parametrize('y,ordinate,form',[
 ('1/C² (cm⁴/µF²)','1/C² (cm⁴/F²)','inverse'),('capacitance (nF/mm²)','1/C² ((F/mm²)⁻²)','capacitance'),
 ('C_sc [pF]','1/C² (1/F²)','capacitance'),('Csc / µF','1/C² (µF⁻²)','capacitance'),
 ('1/C² (F⁻² cm⁴)','1/C² (cm⁴/F²)','inverse'),('C/A (µF cm⁻²)','1/C² (cm⁴/F²)','capacitance')])
def test_supported_physical_notation(y,ordinate,form):
    j=job(c=y,axes=['E (V vs Ag/AgCl)',ordinate])
    if form=='inverse':j['inverse_capacitance_squared']=j.pop('capacitance')
    a=settings(j);assert a['input_form']==form and a['source_basis_unit']
@pytest.mark.parametrize('x,c,axis,oy,opt',[
 ('E (mV vs Ag/AgCl)','C (µF)','E (V vs RHE)','1/C² (F⁻²)',{}),
 ('E (mV vs Ag/AgCl (3 M KCl))','C (µF)','E (V vs Ag/AgCl (sat. KCl))','1/C² (F⁻²)',{}),
 ('Bias','C (µF)','E (V vs RHE)','1/C² (F⁻²)',{}),('E (V)','C','E (V)','1/C² (F⁻²)',{}),
 ('E (V)','C (µF/cm²)','E (V)','1/C² (F⁻²)',{}),('E (V)','C (µF)','E (V)','1/C² (cm⁴/F²)',{}),
 ('E (V)','Geometric C (µF/cm²)','E (V)','ECSA-normalized 1/C² (cm⁴/F²)',{}),
 ('E (V)','C (F/g)','E (V)','1/C² (F⁻²)',{}),('E (V)','CPE Q (µF)','E (V)','1/C² (F⁻²)',{}),
 ('E (V)','1/C² (µF⁻²)','E (V)','1/C² (F⁻²)',{}),('E (V)','C (mF) (F)','E (V)','1/C² (F⁻²)',{}),
 ('E (V)','C (µF)','E (V)','Capacitance (F)',{}),('E (V)','C (µF)','E (V)','1/C² (10^6 F⁻²)',{}),
 ('Delta EIS amplitude (mV)','C (µF)','E (V)','1/C² (F⁻²)',{}),
 ('E (mV)','C (µF)','E (V)','1/C² (F⁻²)',{'potential_offset_v':.197}),
 ('E (mV)','C (µF)','E (V)','1/C² (F⁻²)',{'fit_range':[0,.2]}),
])
def test_refuse_unknown_or_contradictory_scientific_identity(tmp_path,x,c,axis,oy,opt):
    q=job(x,c,[axis,oy],**opt);r,out=execute(tmp_path,q,{x:X,c:C});assert r['status']!='succeeded' and not out.exists()
@pytest.mark.parametrize('book',[True,False])
def test_frequency_pooling_refused_even_for_mapped_alias(tmp_path,book):
    j=job();r,out=execute(tmp_path,j,{j['x']:X,j['capacitance']:C,'Frequency (Hz)':[100,100,500,500]},book=book);assert not out.exists() and r['status']!='succeeded'
def test_source_percent_not_a_measurement(tmp_path):
    j=job();r,out=execute(tmp_path,j,{j['x']:X,j['capacitance']:C},book=True,percent=True);assert r['status']!='succeeded' and not out.exists()
def test_multi_job_failure_is_atomic(tmp_path):
    j=job();r,out=execute(tmp_path,j,{j['x']:X,j['capacitance']:C},extra={'id':'Other','axes':['E (V vs RHE)','1/C² (F⁻²)']});assert r['status']!='succeeded' and not out.exists()

@pytest.mark.parametrize("raw",["1/C (F⁻²)","1/C³ (F⁻²)","1/C²⁰ (F⁻²)","C⁻¹ (F⁻²)","Capacitance (F⁻²)"])
def test_inverse_label_or_unit_cannot_hide_another_transformation(raw):
    j=job();j['inverse_capacitance_squared']=raw;j.pop('capacitance')
    with pytest.raises(ValueError):settings(j)
def test_known_frequency_cannot_override_a_conflicting_column(tmp_path):
    j=job(frequency_hz=2e3);r,out=execute(tmp_path,j,{j['x']:X,j['capacitance']:C,'Frequency (Hz)':[1000]*4});assert not out.exists() and r['status']!='succeeded'

def test_cannot_attach_electrode_to_device_bias(tmp_path):
    j=job('Device bias (V)','C (F)',['Potential (V vs RHE)','1/C² (F⁻²)'],potential_reference='RHE')
    r,out=execute(tmp_path,j,{j['x']:X,j['capacitance']:C});assert r['status']!='succeeded' and not out.exists()
def test_omitted_frequency_cannot_hide_pooling(tmp_path):
    from mott_coordinates import source_headers
    p=tmp_path/'file.csv';p.write_text('E (V),C (F),Frequency (Hz),QC\n0,1,500,ok\n.2,.8,1000,ok\n')
    j=job();j['columns']={'E':'E (V)','C':'C (F)'}
    with pytest.raises(ValueError,match='frequency outside'):source_headers(j,p)

def test_unsupported_frequency_not_silently_ignored(tmp_path):
    j=job();r,out=execute(tmp_path,j,{j['x']:X,j['capacitance']:C,'Frequency (MHz)':[1,1,2,2]});assert r['status']!='succeeded' and not out.exists()
def test_explicit_two_terminal_bias_is_not_referenced():
    j=job('Terminal voltage (mV)','C (F)',['Terminal voltage (V)','1/C² (F⁻²)']);v=settings(j)
    assert v['x_factor']==.001 and v['plot_reference'] is None
def test_refill_and_absent_pH_not_inferred():
    j=job('E (mV vs Ag/AgCl (3 M KCl))','C (F)',['E (V vs Ag/AgCl (3 M KCl))','1/C² (F⁻²)'])
    assert settings(j)['reference']=='Ag/AgCl [3MKCl]'
