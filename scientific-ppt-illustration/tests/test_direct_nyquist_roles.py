# SPDX-License-Identifier: MIT
"""Raw Nyquist plots transport measured coordinates; they neither fit nor infer signs from a quadrant."""
import csv,hashlib,json,sys
from pathlib import Path
from unittest.mock import Mock
import numpy as np
import pytest
from openpyxl import Workbook
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from origin_native import table
from polarization_sources import inspect
from nyquist_trace import units
from scientific_ppt import plan_request,run_request
Q='用 Origin 按配置绘制 Nyquist 阻抗图，交付原生 OPJU。'
RE=[2.,4.,7.,6.,5.];IM=[-1.,-5.,-3.,0.,.2]
H=lambda v:hashlib.sha256(np.asarray(v,dtype='<f8').tobytes()).hexdigest()
def setup(tmp,x='Zreal (Ω)',y='Zimag (Ω)',p=None,values=None):
    p={'id':'N','technique':'EIS','source':'spectrum.csv',**(p or {})};raw=tmp/p['source'];cfg=tmp/'config.json'
    with raw.open('w',newline='') as f:w=csv.writer(f);w.writerow([x,y]);w.writerows(zip(RE,values if values is not None else IM))
    cfg.write_text(json.dumps({'figures':[{'panels':[p]}]},ensure_ascii=False));return raw,cfg,p
@pytest.mark.parametrize('rawsign',[-1,1])
@pytest.mark.parametrize('showsign',[-1,1])
@pytest.mark.parametrize('selection',['shared','curves','bare'])
def test_actual_signed_coordinates_and_labels(tmp_path,rawsign,showsign,selection):
    x='Zreal (Ω)';y='−Zimag (Ω)' if rawsign==-1 else 'Zimag (Ω)';actual=np.array(IM)*rawsign
    spec={'curves':[{'x':0,'y':1,'name':'Catalyst A'}]} if selection=='curves' else {}
    p,cfg,item=setup(tmp_path,x,y,spec,actual);before=[p.read_bytes(),cfg.read_bytes()];q=Q+('纵轴用 Im(Z)。' if showsign==1 else '纵轴用 −Im(Z)。')
    proof=inspect(p if selection=='bare' else cfg,request=q)['panels'][0];c=proof['curves'][0]
    h,v=table(p,item|{'axes':proof['axes']});np.testing.assert_array_equal(v[:,0],RE);np.testing.assert_array_equal(v[:,1],np.array(IM)*showsign)
    assert c['column_multipliers']['y']==rawsign*showsign and c['source_y_sha256']==H(actual) and c['plot_y_sha256']==H(v[:,1])
    assert c['nyquist_ordinate']==('-Im' if showsign==-1 else 'Im') and c['independent_source_roles']==['real','imag']
    assert [p.read_bytes(),cfg.read_bytes()]==before
    if selection=='curves':assert h[1]=='Catalyst A'
    else:assert h[1]==c['plot_y']
@pytest.mark.parametrize('x,y,p,q',[
    ('Zreal (Ω)','Zimag (Ω)',{'imaginary':'negative_imaginary'},Q),
    ('|Z| (Ω)','Zimag (Ω)',{},Q),('Im(Z) (Ω)','Zreal (Ω)',{},Q),
    ('Zreal (Ω)','|Zimag| (Ω)',{},Q),('Zreal (Ω)','Zphz (degrees)',{},Q),
    ('−Re(Z) (Ω)','Zimag (Ω)',{},Q),('Zreal (Ω)','Im(1/Z) (Ω)',{},Q),
    ('Zreal (Ω)','Fitted Im(Z) (Ω)',{},Q),
    ('Zreal','Zimag',{},Q),('Zreal (Ω/cm²)','Zimag (Ω/cm²)',{},Q),
    ('Zreal (Ω)','Zimag (Ω·cm²)',{},Q),('Geometric Zreal (Ω·cm²)','ECSA-normalized Zimag (Ω·cm²)',{},Q),
    ('Zreal (Ω)','Zimag (Ω)',{'x_unit':'areaNormalized','y_unit':'areaNormalized'},Q),
    ('Zreal (Ω)','Zimag (Ω)',{'axes':['Re(Z) (Ω)','|Z| (Ω)']},Q),
    ('Zreal (Ω)','Zimag (Ω)',{'curves':[{'x':0,'y':1,'name':'Zmod (Ω)'}]},Q),
    ('Zreal (Ω)','Zimag (Ω)',{},Q+'纵轴用幅值。'),('Zreal (Ω)','Zimag (Ω)',{},Q+'并拟合等效电路。'),
    ('Zreal (Ω)','Zimag (Ω)',{},Q+'请保留误差棒。'),('Zreal (Ω)','Zimag (Ω)',{'xerr':'sd'},Q),
    ('Zreal (Ω)','Zimag (Ω)',{'axes':['Re(Z) (Ω)','Im(Z) (Ω)'],'axis_options':{'y':{'range':[-5,5]}}},Q+'纵轴用 −Im(Z)。')
])
def test_unproved_bindings_prevent_host(tmp_path,monkeypatch,x,y,p,q):
    raw,cfg,_=setup(tmp_path,x,y,p);w=Mock(side_effect=AssertionError('wrong Nyquist source must never start host'));monkeypatch.setattr('workflow_actions._origin_build',w);dest=tmp_path/'figure.opju'
    result=run_request(q,sources=[cfg],destination=dest,allow_host=True);assert result['status']=='needs_input' and not w.called and not dest.exists()
@pytest.mark.parametrize('u,norm,xf,yf',[('Zimag (Ω·cm²)','Ω·cm²',1.,-1.),('Zimag (kΩ·mm²)','Ω·cm²',1.,-10.),('Area-normalized Zimag (kΩ·mm²)','Ω·cm²',1.,-10.)])
def test_known_area_product_is_not_area_inference(tmp_path,u,norm,xf,yf):
    raw,cfg,item=setup(tmp_path,'Zreal (Ω·cm²)',u,{'axes':['Re(Z) ('+norm+')','−Im(Z) ('+norm+')']})
    h,v=table(raw,item);np.testing.assert_allclose(v[:,0],RE);np.testing.assert_allclose(v[:,1],np.array(IM)*yf)
def test_xlsx_error_bar_sign_stays_positive(tmp_path):
    raw=tmp_path/'raw.xlsx';w=Workbook();s=w.active;s.title='Measured';w.create_sheet('Unused');s.append(['metadata']);s.append(['Ignore','Uncertainty (mΩ)','Zimag (Ω)','Zreal (kΩ)'])
    for i,(x,y) in enumerate(zip(RE,IM)):s.append([True,10+i,y,x/1000])
    w.save(raw);w.close();p={'id':'K','source':raw.name,'technique':'EIS','curves':[dict(x=3,y=2,yerr=1,name='Re catalyst',sheet='Measured',header_row=2)]}
    h,v=table(raw,p);np.testing.assert_allclose(v[:,0],RE);np.testing.assert_allclose(v[:,1],-np.array(IM));np.testing.assert_allclose(v[:,2],np.arange(10,15)/1000)
    assert h==['Zreal (Ω)','Re catalyst','Uncertainty (Ω)'] and p['column_map'][0]['yerr']==2 and p['column_map'][0]['source_columns']==[3,2,1]
def test_explicit_unnamed_channels_and_no_empirical_guess(tmp_path):
    raw,cfg,p=setup(tmp_path,'Coord','Sample Y',{'curves':[dict(x=0,y=1)],'impedance_unit':'Ω','imaginary':'Im'})
    b=inspect(cfg,request=Q)['panels'][0]['curves'][0];assert b['independent_source_roles']==[None,None] and b['source_imaginary']=='Im'
    with pytest.raises(ValueError):inspect(raw,request=Q)
def test_temporary_sentinel_requires_bound_real_source(tmp_path,monkeypatch):
    raw,cfg,p=setup(tmp_path);brief=plan_request(Q,sources=[raw])['source_binding'];assert brief['mode']=='origin_nyquist_trace' and brief['missing_inputs']==['allow_host']
    reached=[]
    def rec(src,dst,*,polarization_binding):
        assert src==raw;reached.append(polarization_binding);dst.write_bytes(b'private sentinel, not OPJU');return dst
    monkeypatch.setattr('workflow_actions._origin_build',rec);r=run_request(Q,sources=[raw],destination=tmp_path/'test.opju',allow_host=True)
    assert r['status']=='succeeded' and reached[0]['raw_technique']=='EIS'

def test_direct_builder_refuses_conflicting_source_or_alias_before_opening_desktop(tmp_path,monkeypatch):
    from origin_figures import build
    raw,cfg,item=setup(tmp_path,p={'curves':[{'x':0,'y':1,'name':'Zmod (Ω)'}]})
    guard=Mock(side_effect=AssertionError("invalid file must not reach the licensed host"));monkeypatch.setattr('origin_session.origin_session',guard)
    dest=tmp_path/'out.opju'
    with pytest.raises(ValueError):build(cfg,dest)
    assert not guard.called and not dest.exists()
def test_plain_alias_does_not_claim_its_source_proved_sign(tmp_path):
    raw,cfg,item=setup(tmp_path,'Real channel (Ω)','Imaginary channel (Ω)',{'curves':[dict(x=0,y=1,name='A')],'imaginary':'-Im'})
    q=inspect(cfg)['panels'][0]['curves'][0];assert q['source_imaginary']=='-Im' and q['independent_source_sign'] is None
def test_display_label_collision_rejects_different_source_curves(tmp_path):
    raw,cfg,p=setup(tmp_path)
    raw.write_text('Re(Z) (Ω),Im(Z) (Ω),Im(Z) (kΩ)\n1,-1,-.001\n2,-2,-.002\n')
    with pytest.raises(ValueError,match='collide'):table(raw,p)

def test_existing_group_colors_still_address_real_native_y_columns(tmp_path):
    from origin_series import line_group_spec
    raw,cfg,item=setup(tmp_path)
    raw.write_text('Re(Z) (Ω),Zimag (Ω),Zreal (kΩ),−Im(Z) (Ω)\n1,-2,.003,5\n2,.5,.004,-.25\n')
    item.update(kind='line',group_curves='require',curves=[dict(x=0,y=1,name='A'),dict(x=2,y=3,name='B')])
    headers,v=table(raw,item);m=item['column_map']
    assert headers[1::2]==['A','B'] and [(p['x'],p['y']) for p in m]==[(0,1),(2,3)]
    np.testing.assert_allclose(v,[[1,2,3,5],[2,-.5,4,-.25]])
    assert line_group_spec(item,m,['#112233','#AABBCC'])=={'datasets':['PanelData_B','PanelData_D'],'colors':['#112233','#AABBCC']}
