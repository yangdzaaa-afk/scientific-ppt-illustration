# SPDX-License-Identifier: MIT
"""Actual portable Origin requests and independent SI impedance/relaxation controls."""
import csv
from hashlib import sha256
import json
from math import pi
from pathlib import Path
import sys

import numpy as np
import pytest
from openpyxl import Workbook

K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from eis_units import conditions, si_columns
from scientific_ppt import run_request

Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
H=lambda p:sha256(p.read_bytes()).hexdigest()
read=lambda p:json.loads(p.read_text(encoding='utf-8'))


def make(folder,*,fq='kHz',zu=('Ω','Ω'),fscale=1000.,scale=(1.,1.),mode='eis_fit',
         sign='-Im',book=False,extra=None,global_opts=None,cpe=False):
    f=10**np.linspace(4.1,-1.18,49)
    if cpe:
        u=(2*pi*f)**.81 * 72 * .00032
        a=1+u*np.cos(.81*pi/2);b=u*np.sin(.81*pi/2);real=6+72*a/(a*a+b*b);neg=72*b/(a*a+b*b)
    else:
        u=2*pi*f*72*.00022;real=6+72/(1+u*u);neg=72*u/(1+u*u)
    headers=[f'Frequency ({fq})',f'Real ({zu[0]})',f'Imaginary channel ({zu[1]})']
    cols=dict(zip(('f','r','q'),headers))
    inp=folder/('instrument.xlsx' if book else 'instrument.csv')
    rows=list(zip(f/fscale,real/scale[0],neg/scale[1]*(1 if sign=='-Im' else -1)))
    if book:
        doc=Workbook();ws=doc.active;ws.title='Probe';ws.append(['Synthetic fixture']);ws.append(headers)
        for row in rows:ws.append(row)
        doc.save(inp)
    else:
        with inp.open('w',newline='',encoding='utf-8') as fd:
            w=csv.writer(fd);w.writerow(headers);w.writerows(rows)
    j={'mode':mode,'id':'Cell','source':inp.name,'frequency':'f','real':'r','imag':'q','imaginary':sign,
       'columns':dict(f=1,r=2,q=3) if book else cols}
    if book:j.update(sheet='Probe',header_row=2,rows=[3,51])
    if mode=='drt':j.update(points=91,alpha=1e-6)
    elif cpe:j.update(circuit='Rs+(Rct||CPE)',initial=dict(Rs=5,Rct=63,Q=.0002,alpha=.9))
    else:j.update(circuit='Rs+(Rct||C)',initial=dict(Rs=5,Rct=63,C=.0002))
    if extra:j.update(extra)
    jobs=folder/'jobs.json';jobs.write_text(json.dumps({'jobs':[j],**(global_opts or {})},ensure_ascii=False),encoding='utf-8')
    return jobs,inp,f,real,neg


def prepare(folder,**opts):
    cfg,source,f,re,neg=make(folder,**opts)
    out=folder/'derived'; before=[H(cfg),H(source)]
    result=run_request(Q,sources=[cfg],destination=out)
    assert [H(cfg),H(source)]==before
    if result['status']=='succeeded':
        bound=read(out/'handoff.json')
        assert not bound['host_started'] and bound['source_sha256']==dict(zip([cfg.name,source.name],before))
        assert all(H(out/n)==v for n,v in bound['derived_sha256'].items())
        assert not list(out.glob('*.opju')) and not list(out.glob('*.pptx'))
    return result,out,f,re,neg


@pytest.mark.parametrize('mode,book,fq,fscale,zu,scale,sign',[
    ('eis_fit',False,'kHz',1e3,('Ω','Ω'),(1.,1.),'-Im'),
    ('eis_fit',False,'mHz',1e-3,('kΩ','mOhm'),(1e3,1e-3),'Im'),
    ('eis_fit',True,'MHz',1e6,('MΩ','µΩ'),(1e6,1e-6),'-Im'),
    ('drt',False,'kHz',1e3,('mΩ','kΩ'),(1e-3,1e3),'Im'),
    ('drt',True,'mHz',1e-3,('Ω','Ω'),(1.,1.),'-Im')])
def test_portable_values_and_plot_bindings(tmp_path,mode,book,fq,fscale,zu,scale,sign):
    result,out,f,re,neg=prepare(tmp_path,mode=mode,book=book,fq=fq,fscale=fscale,zu=zu,scale=scale,sign=sign)
    assert result['status']=='succeeded',result['nodes']
    info=read(out/'analysis.json')['cell']['results'];contract=info['source_units']
    assert [v['scale'] for v in contract.values()]==[fscale,*scale]
    assert all(v['basis']==['source_header'] for v in contract.values())
    request=read(out/'request.json')['figures'][0]['panels']
    ny,err=request[-2:];assert ny['axes']==['Z′ (Ω)','−Z″ (Ω)'] and err['axes']==['Frequency (Hz)','Residual (Ω)']
    def values(panel):
        import origin_native
        head,data=origin_native.table(out/panel['source'],panel)
        return {k:data[:,n] for n,k in enumerate(head)}
    nydata,rd=values(ny),values(err)
    obs,fit=ny['curves'];assert (obs['kind'],fit['kind'])==('scatter','line') and obs['x']!=fit['x']
    np.testing.assert_allclose(nydata[obs['x']],re,rtol=1e-13)
    np.testing.assert_allclose(nydata[obs['y']],neg,rtol=1e-13)
    np.testing.assert_allclose(rd['X'],f,rtol=1e-13)
    np.testing.assert_allclose(nydata[fit['x']]+rd['Real'],re,atol=1e-12)
    np.testing.assert_allclose(nydata[fit['y']]-rd['Imaginary'],neg,atol=1e-12)
    from origin_curves import curve_table
    for panel in (ny,err):
        # Exercise the actual portable assembly of columns destined for Origin;
        # do not just compare the filenames or serialize chart-shaped metadata.
        raw=values(panel); _,bound=curve_table(out/panel['source'],panel)
        for curve,binding in zip(panel['curves'],panel['column_map'],strict=True):
            for axis in ('x','y'):
                np.testing.assert_allclose(bound[:,binding[axis]],raw[curve[axis]],atol=1e-14)
    if mode=='drt':
        params=values(request[0]);peak=params['X'][np.argmax(params['DRT'])]
        assert info['max_density_tau_s']==peak and peak==pytest.approx(72*.00022,rel=.08)
        np.testing.assert_allclose(info['tau_seconds'],[1/(2*pi*max(f)),1/(2*pi*min(f))])
    else:assert info['parameters']==pytest.approx(dict(Rs=6,Rct=72,C=.00022),rel=1e-8)


def test_cpe_prefix_conversion(tmp_path):
    r,out,*_=prepare(tmp_path,zu=('kΩ','mΩ'),scale=(1e3,1e-3),cpe=True)
    assert r['status']=='succeeded'
    assert read(out/'analysis.json')['cell']['results']['parameters']==pytest.approx(dict(Rs=6,Rct=72,Q=.00032,alpha=.81),rel=1e-6)


@pytest.mark.parametrize('options',[
    dict(extra={'frequency_unit':'Hz'}),dict(extra={'imag_unit':'kΩ'}),dict(global_opts={'impedance_unit':'Ω'}),
    dict(fq='rad/s'),dict(fq='Hz/kHz'),dict(fq='GHz'),dict(fq='V'),dict(zu=('Ω·cm²','Ω')),
    dict(zu=('Ω/cm²','Ω')),dict(zu=('F','Ω')),dict(extra={'axes':['Z′ (kΩ)','−Z″ (Ω)']}),
    dict(mode='drt',extra={'axes':['τ (ms)','γ (Ω)']}),dict(book=True,extra={'header_row':3}),
    dict(book=True,extra={'frequency_unit':'Hz'}),dict(extra={'frequency_unit':False})])
def test_uncertain_or_conflicting_units_refuse_without_handoff(tmp_path,options):
    r,out,*_=prepare(tmp_path,**options)
    assert r['status'] in ('needs_input','failed') and not out.exists()


def test_positional_source_or_legacy_names_are_not_instrument_unit_proof():
    j=dict(mode='eis_fit',frequency='f',real='r',imag='q',imaginary='Im')
    assert conditions(j)['real']['basis']==['documented_SI_for_unannotated_named_input']
    positional=j|dict(columns={'f':1,'r':2,'q':3})
    with pytest.raises(ValueError,match='positional'):conditions(positional)
    out=conditions(positional|dict(frequency_unit='kilohertz',impedance_unit='milliohms'))
    assert out['real']['source_header'] is None and out['real']['scale']==.001 and out['frequency']['scale']==1000
    data={'f':np.array([1e308]),'r':np.array([1.]),'q':np.array([-1.])}
    with pytest.raises(ValueError,match='overflow'):si_columns(j|dict(frequency_unit='kHz'),data.__getitem__)


def test_noisy_fit_curve_uses_its_own_real_coordinate_in_ohms(tmp_path):
    import origin_curves
    cfg,src,*_=make(tmp_path,zu=('kΩ','mΩ'),scale=(1e3,1e-3))
    with src.open(encoding='utf-8',newline='') as fd:rows=list(csv.reader(fd))
    # Deliberate non-model point at one measured frequency; not manufacturing a perfect fit.
    rows[20][1]=str(float(rows[20][1])+.0017)
    with src.open('w',encoding='utf-8',newline='') as fd:csv.writer(fd).writerows(rows)
    h=H(src);out=tmp_path/'derived'
    result=run_request(Q,sources=[cfg],destination=out)
    assert result['status']=='succeeded' and H(src)==h
    ny,err=read(out/'request.json')['figures'][0]['panels']
    _,nydata=origin_curves.curve_table(out/ny['source'],ny);_,resid=origin_curves.curve_table(out/err['source'],err)
    obs,fit=ny['column_map'];real,imag=err['column_map']
    assert not np.allclose(nydata[:,obs['x']],nydata[:,fit['x']],rtol=1e-9,atol=1e-9)
    np.testing.assert_allclose(nydata[:,obs['x']]-nydata[:,fit['x']],resid[:,real['y']],atol=1e-12)
    np.testing.assert_allclose(nydata[:,fit['y']]-nydata[:,obs['y']],resid[:,imag['y']],atol=1e-12)
    np.testing.assert_allclose(resid[:,real['x']],np.array([float(r[0]) for r in rows[1:]])*1000)
