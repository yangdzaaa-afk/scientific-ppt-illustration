# SPDX-License-Identifier: MIT
"""Same Ω does not make |Z|, Re(Z), Im(Z), and −Im(Z) interchangeable."""
import csv,json,math,sys
from pathlib import Path
from hashlib import sha256
import numpy as np
import pytest
from openpyxl import Workbook
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from eis_units import component
from origin_native import table
from scientific_ppt import run_request
Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
@pytest.mark.parametrize('label,role,sign',[
 ('Re(Z) (Ω)','real',1),("Z' (mOhm)",'real',1),('Z′ (kΩ)','real',1),('Zreal (ohm)','real',1),
 ('ReZ','real',1),('real part of impedance','real',1),('实部 (Ω)','real',1),
 ('-Re(Z) (Ω)','real',-1),('Zimag (Ω)','imag',1),('−Im(Z) (Ω)','imag',-1),
 ("-Z'' (Ω)",'imag',-1),('−Z″ (Ω)','imag',-1),('negative imaginary part','imag',-1),
 ('(-) Im(Z) (Ω)','imag',-1),('Z.imag (Ω)','imag',1),('neg_Zimag (Ω)','imag',-1),('Zimag_neg (Ω)','imag',-1),('Im(Z) (-) (Ω)','imag',-1),('High-frequency Re(Z) (Ω)','real',1),('Imaginary channel (Ω)','imag',None),('Zdoubleprime (Ω)','imag',1),
 ('|Z| (Ω)','magnitude',None),('Zmod/Ohm','magnitude',None),('abs(Im(Z)) (Ω)','magnitude',None),
 ('Zphz (degrees)','phase',None),('Channel A (Ω)',None,None),
])
def test_role_not_units_or_value_sign(label,role,sign):assert component(label)==(role,sign)
@pytest.mark.parametrize('t',["Im(Z) or −Im(Z)","Re(Z)-Im(Z)","−(−Im(Z))","Im(1/Z) (Ω)","Im(conjZ) (Ω)"])
def test_composite_not_one_measurement(t):
    with pytest.raises(ValueError):component(t)
def setup(d,axes=('Re(Z) (Ω)','−Im(Z) (Ω)'),source_sign='Im',decl=None,selected='imag',book=False,inductive=False,mode='eis_fit'):
    f=np.geomspace(1e4,.2,31);rs,R,C=5.,40.,.001;z=rs+R/(1+2j*np.pi*f*R*C)
    if inductive:z+=1j*2*np.pi*f*.0005
    names=['Freq (Hz)','Zreal (Ω)',('Zimag' if source_sign=='Im' else '−Im(Z)')+' (Ω)','Zmod (Ω)'];raw=d/('raw.xlsx' if book else 'raw.csv')
    rows=np.c_[f,z.real,z.imag if source_sign=='Im' else -z.imag,abs(z)]
    sel=[names[0],names[1],names[2]]
    if selected=='mod':sel[1]=names[3]
    elif selected=='swap':sel[1],sel[2]=sel[2],sel[1]
    if book:
        w=Workbook();s=w.active;s.title='Spectra';w.create_sheet('Other');s.append(['instrument']);s.append(['Ignore',*names[::-1]])
        for r in rows:s.append([True,*list(r[::-1])])
        w.save(raw);w.close();opts={'sheet':'Spectra','header_row':2,'rows':[3,2+len(f)],'columns':{k:len(names)+1-names.index(n) for k,n in zip(['f','r','q'],sel)}}
    else:
        with raw.open('w',newline='') as h:w=csv.writer(h);w.writerow(names);w.writerows(rows)
        opts={'columns':dict(zip(['f','r','q'],sel))}
    j={'id':'X','source':raw.name,'mode':mode,'frequency':'f','real':'r','imag':'q','imaginary':decl or source_sign,**opts}
    if mode=='drt':j.update(points=55,alpha=1e-6,series_inductance=inductive)
    else:j.update(circuit='Rs+(Rct||C)',initial={'Rs':4,'Rct':35,'C':.0008},axes=list(axes))
    cfg=d/'jobs.json';cfg.write_text(json.dumps({'jobs':[j]},ensure_ascii=False));return cfg,raw,z
def execute(d,**kw):
 cfg,raw,z=setup(d,**kw);out=d/'out';before=[p.read_bytes() for p in (cfg,raw)];r=run_request(Q,sources=[cfg],destination=out)
 assert before==[p.read_bytes() for p in (cfg,raw)]
 if r['status']=='succeeded':
    h=json.loads((out/'handoff.json').read_text());assert h['source_sha256']=={p.name:sha256(p.read_bytes()).hexdigest() for p in (cfg,raw)} and not h['host_started'] and not h['figure_created']
 else:assert not out.exists()
 return r,out,z
@pytest.mark.parametrize('book',[True,False])
@pytest.mark.parametrize('source_sign',['Im','-Im'])
@pytest.mark.parametrize('axis,sign',[('Im(Z) (Ω)',1),('Z″ (Ω)',1),('−Im(Z) (Ω)',-1)])
def test_observed_fit_and_physical_residual(book,source_sign,axis,sign,tmp_path):
 r,out,z=execute(tmp_path,book=book,source_sign=source_sign,axes=('Re(Z) (Ω)',axis),inductive=True);assert r['status']=='succeeded'
 panels=json.loads((out/'request.json').read_text())['figures'][0]['panels'];p,e=panels;_,ny=table(out/p['source'],p);_,err=table(out/e['source'],e)
 assert p['axes'][1]==axis and np.min(z.imag)<0<np.max(z.imag)
 np.testing.assert_allclose(ny[:,0],z.real);np.testing.assert_allclose(ny[:,1],sign*z.imag)
 np.testing.assert_allclose(err[:,1],z.real-ny[:,2],atol=1e-14);np.testing.assert_allclose(err[:,3],z.imag-sign*ny[:,3],atol=1e-14)
 res=json.loads((out/'analysis.json').read_text())['x']['results'];assert res['inductive_rows']==np.flatnonzero(z.imag>0).tolist()
 assert res['impedance_components']['independent_source_sign']==source_sign and res['impedance_components']['nyquist_factor']==sign
def test_default_rc_unchanged(tmp_path):
 r,out,z=execute(tmp_path);params=json.loads((out/'analysis.json').read_text())['x']['results']['parameters'];assert params==pytest.approx({'Rs':5.,'Rct':40.,'C':.001})
@pytest.mark.parametrize('book',[False,True])
@pytest.mark.parametrize('opts',[{'selected':'mod'},{'selected':'swap'},{'source_sign':'-Im','decl':'Im','inductive':True},{'axes':('Re(Z) (Ω)','Re(Z) (Ω)')},{'axes':('−Re(Z) (Ω)','Im(Z) (Ω)')},{'axes':('Re(Z) (Ω)','|Z| (Ω)')},{'mode':'drt','selected':'mod'}])
def test_wrong_source_or_axis_never_produces_bundle(tmp_path,book,opts):
 r,out,z=execute(tmp_path,book=book,**opts);assert r['status']=='needs_input' and not out.exists()

def test_neutral_identifier_does_not_override_actual_selected_header(tmp_path):
 cfg,raw,z=setup(tmp_path,source_sign='-Im');q=json.loads(cfg.read_text());j=q['jobs'][0];j['columns']['Zimag']=j['columns'].pop('q');j['imag']='Zimag';cfg.write_text(json.dumps(q,ensure_ascii=False))
 out=tmp_path/'bounded';r=run_request(Q,sources=[cfg],destination=out);assert r['status']=='succeeded'
 c=json.loads((out/'analysis.json').read_text())['x']['results']['impedance_components'];assert c['independent_source_sign']=='-Im'
