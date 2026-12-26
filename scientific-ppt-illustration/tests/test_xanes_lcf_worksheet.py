# SPDX-License-Identifier: MIT
"""LCF energy/spectral role evidence must come from selected, not active/unselected worksheet columns."""
import json,sys
from pathlib import Path
from hashlib import sha256
from unittest.mock import MagicMock
from openpyxl import Workbook
import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_native import create
from origin_analysis import analyze
from scientific_ppt import main,run_request

Q="只执行这份 XANES 线性组合拟合配置，保留原始 keV，不对齐，不归一化，输出拟合表、残差表和报告，不启动 Origin。"
GENERAL="按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
def files(tmp,head="Incident photon energy (keV)",unit="keV",axis="Photon energy (keV)",options=None,reverse=False,percent=False):
    w=Workbook();ignore=w.active;ignore.title='Preview';ignore.append(['Energy (eV)','RefA','RefB','Observed'])
    ignore.append([8999,999,888,777]);sh=w.create_sheet('Edge');sh.append(['synthetic educational fixture; no fit'])
    sh.append(['Run','Second standard',head,'Recorded scan','First standard','QC'])
    x=np.array([8.971,8.975,8.978,8.980,8.981,8.983,8.987]);a=np.array([-.1,0,.12,.38,.79,1.,.96]);b=np.array([0,.01,.09,.18,.62,.76,1.03])
    inside=(x>=8.975)&(x<=8.983);weight=np.where(inside,.625,.25);y=a*weight+b*(1-weight)
    order=slice(None,None,-1 if reverse else 1)
    for i,(e,f,g,obs) in enumerate(zip(x[order],a[order],b[order],y[order])):
        sh.append([f"sample row {i}",g,e,obs,f,True]);sh.cell(i+3,6).number_format="0%"
    if percent:sh['C3'].number_format='0%'
    f=tmp/'measured.xlsx';w.save(f);w.close()
    j={'id':'Mix','mode':'xanes_lcf','source':f.name,'sheet':'Edge','header_row':2,'rows':[3,9],
       'columns':{'E':3,'Sample':4,'StdB':2,'StdA':5},'x':'E','y':'Sample','series':['StdA','StdB'],
       'axes':[axis,'Measured absorption'],'window':[8.975,8.983],'alignment':'as_supplied','normalization':'as_supplied',**(options or {})}
    if unit:j['energy_unit']=unit
    cfg=tmp/'jobs.json';cfg.write_text(json.dumps({'jobs':[j]}));return f,cfg,j,[v[order][inside[order]] for v in (x,a,b,y)]

@pytest.mark.parametrize('reverse',[True,False])
def test_real_cli_report_selected_source_and_native_worksheet_agree(tmp_path,capsys,reverse):
    f,cfg,j,(x,a,b,y)=files(tmp_path,reverse=reverse);pins=[p.read_bytes() for p in (f,cfg)];out=tmp_path/'derived'
    main(['--request',Q,'--source',str(cfg),'--execute','--brief','--output',str(out)])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded'
    rep=json.loads((out/'analysis.json').read_text())['mix'];r=rep['results'];s=r['fit_scope'];assert rep['input']==j
    assert s['unit_evidence']==['source_header','job.energy_unit'] and s['source_energy_column']=='Incident photon energy (keV)'
    assert s['energy_unit']==s['display_axis_unit']=='keV' and s['fitted_points']==5 and s['input_points']==7
    roles=s['worksheet_bindings'];assert (roles['sheet'],roles['header_row'],roles['data_rows'])==('Edge',2,[3,9])
    assert roles['observed']=={'field':'Sample','one_based_column':4,'source_header':'Recorded scan'}
    assert [(p['field'],p['one_based_column'],p['source_header']) for p in roles['references']]==[('StdA',5,'First standard'),('StdB',2,'Second standard')]
    assert r['fractions']==pytest.approx({'StdA':.625,'StdB':.375},abs=1e-8)
    tab=np.loadtxt(out/'Mix.csv',delimiter=',',skiprows=1);res=np.loadtxt(out/'Mix_residual.csv',delimiter=',',skiprows=1)
    expected=.625*a+.375*b
    np.testing.assert_allclose(tab,np.column_stack([x,y,expected,.625*a,.375*b]),atol=1e-8,rtol=1e-8)
    np.testing.assert_allclose(res,np.column_stack([x,y-expected]),atol=1e-8);assert r['rmse']==pytest.approx(np.sqrt(np.mean(res[:,1]**2)),abs=1e-13)
    panels=json.loads((out/'request.json').read_text())['figures'][0]['panels'];assert len(panels)==2
    for panel,data,ys in [(panels[0],tab,['Observed','Fit','StdA','StdB']),(panels[1],res,['Observed - fit'])]:
        assert panel['axes']==j['axes'] and [v['y'] for v in panel['curves']]==ys
        op=MagicMock();op.new_graph.side_effect=RuntimeError('test boundary after actual sheet writes')
        with pytest.raises(RuntimeError,match='test boundary'):create(op,out/panel['source'],panel,{}, {})
        calls=op.new_sheet.return_value.from_list.call_args_list;assert len(calls)==2*len(ys)
        for i,key in enumerate(ys):
            for c,kind,vals,label in [(calls[2*i],'X',x,'X'),(calls[2*i+1],'Y',data[:,1+i],key)]:
                assert c.kwargs=={'axis':kind,'lname':label};np.testing.assert_array_equal(c.args[1],vals)
    hand=json.loads((out/'handoff.json').read_text());assert not hand['host_started'] and not hand['figure_created']
    assert all(sha256((out/k).read_bytes()).hexdigest()==v for k,v in hand['derived_sha256'].items())
    assert pins==[p.read_bytes() for p in (f,cfg)]

@pytest.mark.parametrize('header,unit,axis,why',[
    ('Photon energy (keV)','eV','Photon energy (eV)','conflict'),('Photon energy (keV)',None,'Energy (eV)','conflict'),
    ('Electron binding energy (keV)','keV','Photon energy (keV)','photon'),('Kinetic energy (keV)','keV','Energy (keV)','photon'),
    ('E−E₀ (keV)','keV','Photon energy (keV)','relative'),('Photon energy (keV)','keV','E−E₀ (keV)','relative'),
    ('Energy (10³ eV)','eV','Energy (eV)','multiples'),('Energy',None,'Energy (keV)','display label'),
    ('Time (s)','keV','Photon energy (keV)','energy coordinate')])
def test_invalid_physical_source_stops_before_any_fit_or_artifact(tmp_path,header,unit,axis,why):
    f,cfg,_,_=files(tmp_path,header,unit,axis);out=tmp_path/'no';before=f.read_bytes()
    state=run_request(GENERAL,sources=[cfg],destination=out,allow_host=True)
    assert state['status']=='needs_input' and why in str(state['action_registry']['missing_parameters']).lower() and not out.exists()
    with pytest.raises(ValueError,match=why):analyze(cfg,out)
    assert not out.exists() and f.read_bytes()==before

@pytest.mark.parametrize('case', ['missing_header','missing_ref','mixed_methods','extra_calibration','different_unit','wrong_selected_sheet','pct'])
def test_no_silent_selection_or_changed_method(tmp_path,case):
    f,cfg,j,_=files(tmp_path,percent=case=='pct');jobs=[j];req=Q
    if case=='missing_header':j.pop('header_row')
    if case=='missing_ref':j['columns']['StdA']=8
    if case=='mixed_methods':jobs.append({**j,'id':'Extra','mode':'parity'})
    if case=='extra_calibration':req=Q.replace('不对齐','自动对齐')
    if case=='different_unit':req=Q.replace('keV','eV')
    if case=='wrong_selected_sheet':j['sheet']='Preview'
    cfg.write_text(json.dumps({'jobs':jobs}));out=tmp_path/'none';h=f.read_bytes()
    assert run_request(req,sources=[cfg],destination=out)['status']!='succeeded'
    assert not out.exists() and f.read_bytes()==h

def test_verified_source_unit_does_not_require_manual_restatement(tmp_path):
    _,cfg,_,_=files(tmp_path,unit=None);out=tmp_path/'out'
    assert run_request(Q,sources=[cfg],destination=out)['status']=='succeeded'
    scope=json.loads((out/'analysis.json').read_text())['mix']['results']['fit_scope']
    assert scope['energy_unit']=='keV' and scope['unit_evidence']==['source_header']

def test_relative_source_retains_declared_origin_without_automatic_alignment(tmp_path):
    _,cfg,_,_=files(tmp_path,'E−E₀ (keV)','keV','E−E₀ (keV)');out=tmp_path/'out'
    assert run_request(GENERAL,sources=[cfg],destination=out)['status']=='succeeded'
    scope=json.loads((out/'analysis.json').read_text())['mix']['results']['fit_scope'];assert scope['source_energy_quantity']==scope['display_energy_quantity']=='relative_to_E0'
