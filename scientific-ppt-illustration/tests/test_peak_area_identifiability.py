# SPDX-License-Identifier: MIT
"""Independent fixed-profile area truth. Never decide how many chemical species the data contain."""
import csv,json,sys
from hashlib import sha256
from pathlib import Path
import numpy as np
import pytest

K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from scientific_ppt import run_request
from origin_analysis import deconvolve
from origin_curves import curve_table
Q='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'
X=np.linspace(536.5,526.5,101)
H=lambda p:sha256(p.read_bytes()).hexdigest()
read=lambda p:json.loads(p.read_bytes())


def gauss(x,c,w):
    # Independently written FWHM/area form (the fitting module uses sigma).
    return np.sqrt(4*np.log(2)/np.pi)*np.exp(-4*np.log(2)*((x-c)/w)**2)/w
def lorentz(x,c,w):return 2/(np.pi*w*(1+4*((x-c)/w)**2))
def pk(name,area,c=531.5,w=1.4,**more):
    return dict(name=name,area=area,center=c,fwhm=w,**more)


def scenario(name):
    g=gauss(X,531.5,1.4);g2=gauss(X,531.5,.8);l=lorentz(X,531.5,1.4)
    a=pk('A',[0,8,100]);b=pk('B',[0,24,100])
    if name in ('guess1','guess2'):
        if name=='guess2':a['area']=[0,48,100];b['area']=[0,6,100]
        return [a,b],80*g,None
    if name=='mixed-dependence':
        return [a,dict(b,model='lorentzian'),pk('M',[0,6,100],model='pseudo_voigt',eta=.75)],47*g+33*l,None
    if name=='different-width':
        return [a,dict(b,fwhm=.8)],30*g+50*g2,{'A':30*g,'B':50*g2}
    if name=='ratio':
        return [a,dict(b,area={'tie':'A','scale':.6})],80*g,{'A':50*g,'B':30*g}
    if name=='fixed':
        return [dict(a,area=25),b],80*g,{'A':25*g,'B':55*g}
    if name=='chain':
        c=pk('Sat',{'tie':'A','scale':.5,'offset':1},c=533.7)
        d=pk('Sat2',{'tie':'Sat','scale':.25,'offset':2},c=528.9)
        parts={'A':20*g,'B':35*g,'Sat':11*gauss(X,533.7,1.4),'Sat2':4.75*gauss(X,528.9,1.4)}
        return [a,b,c,d],sum(parts.values()),parts
    if name=='free-shapes':
        # Equal initial centres, but neither fixed nor tied. Do not test rank at guesses.
        a.update(center=[529.2,531.1,531.3]);b.update(center=[531.1,531.1,533.4])
        parts={'A':28*gauss(X,530.1,1.4),'B':37*gauss(X,532.4,1.4)}
        return [a,b],sum(parts.values()),parts
    raise KeyError(name)


def files(folder,name):
    peaks,total,parts=scenario(name)
    bg=2+0.07*(X-531.5)
    src=folder/'spectrum.csv'
    with src.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['eV','signal','bg','sigma']);w.writerows(zip(X,bg+total,bg,np.ones(len(X))*.2))
    job=dict(mode='peaks',id='Fit',source=src.name,model='gaussian',x='eV',y='signal',
        axes=['Binding energy (eV)','Intensity'],residual_axis='Intensity residual',reverse_x=True,
        peaks=peaks,baseline='column',baseline_column='bg',sigma_column='sigma')
    cfg=folder/'jobs.json';cfg.write_text(json.dumps({'jobs':[job]}),encoding='utf-8')
    return cfg,src,bg,total,parts


@pytest.mark.parametrize('name',['guess1','guess2','mixed-dependence','different-width','ratio','fixed','chain','free-shapes'])
def test_real_origin_handoff(name,tmp_path):
    cfg,src,bg,total,parts=files(tmp_path,name);before=[H(cfg),H(src)]
    out=tmp_path/'derived';r=run_request(Q,sources=[cfg],destination=out)
    assert [H(cfg),H(src)]==before
    if parts is None:
        assert r['status']=='failed' and not out.exists()
        assert ('sampled area rank 2/3' if name=='mixed-dependence' else 'sampled area rank 1/2') in str(r['nodes'])
        return
    assert r['status']=='succeeded',r['nodes']
    info=read(out/'analysis.json')['fit']['results'];proof=info['area_identifiability']
    assert proof['sampled_area_rank']==proof['free_area_directions']==(1 if name in ('ratio','fixed') else 2)
    if name=='chain':assert proof['free_area_roots']==['A','B']
    h=read(out/'handoff.json');assert not h['host_started'] and not h['figure_created']
    assert all(H(out/n)==v for n,v in h['derived_sha256'].items())
    assert h['source_sha256']==dict(zip([cfg.name,src.name],before))
    req=read(out/'request.json')['figures'][0]['panels']
    for panel in req:
        assert panel['reverse_x'] and panel['axes'][0]=='Binding energy (eV)'
        _,nums=curve_table(out/panel['source'],panel)
        for curve,bind in zip(panel['curves'],panel['column_map'],strict=True):
            y=curve['y']
            expect=({'Observed':bg+total,'Fit':bg+total,'Baseline':bg,'Observed - fit':np.zeros(len(X)),'Zero':np.zeros(len(X))}|
                    {'Peak '+k:bg+v for k,v in parts.items()})[y]
            np.testing.assert_allclose(nums[:,bind['x']],X,atol=1e-12)
            np.testing.assert_allclose(nums[:,bind['y']],expect,atol=1e-7,rtol=1e-8)


@pytest.mark.parametrize('kind,extra',[('gaussian',{}),('lorentzian',{}),('pseudo_voigt',dict(eta=.3)),
             ('voigt',dict(lorentz_fwhm=.7)),('split_gaussian',dict(right_fwhm=1.7))])
def test_all_declared_line_shapes_and_robust_sigma_reject_before_optimizer(monkeypatch,kind,extra):
    def never(*a,**kw):raise AssertionError('structural degeneracy needs no optimizer')
    monkeypatch.setattr('scipy.optimize.least_squares',never)
    peaks=[pk(n,[0,i,80],**extra) for n,i in [('A',5),('B',17)]]
    with pytest.raises(ValueError,match='sampled area rank 1/2'):
        deconvolve(X,np.ones(len(X)),dict(model=kind,peaks=peaks,baseline='zero',loss='huber',loss_scale=.3),sigma=np.linspace(.1,1,len(X)))


def test_background_subspace_and_variable_but_shared_shape():
    with pytest.raises(ValueError,match='sampled area rank 0/1'):
        deconvolve(X,np.ones(len(X)),dict(model='gaussian',baseline='joint_polynomial',degree=0,
                           peaks=[pk('TooBroad',[0,2,10],w=1e15)]))
    with pytest.raises(ValueError,match='sampled area rank 1/2'):
        deconvolve(X,80*gauss(X,531.5,1.4),dict(model='gaussian',baseline='zero',peaks=[
            pk('A',[0,8,100],w=[.7,1.2,2]),pk('B',[0,24,100],w={'tie':'A'})]))


def test_unresolved_later_job_does_not_publish_earlier(tmp_path):
    cfg,src,*_=files(tmp_path,'guess1');bad=read(cfg)['jobs'][0]
    good=bad|{'id':'Prior','peaks':[pk('Envelope',[0,40,100])]}
    cfg.write_text(json.dumps({'jobs':[good,bad]}));out=tmp_path/'not-partial'
    r=run_request(Q,sources=[cfg],destination=out)
    assert r['status']=='failed' and not out.exists()


def test_rank_is_not_a_resolution_threshold_or_a_reassignment_of_fixed_areas():
    # Deliberately ill-conditioned but not identical. Never invent a resolving-power cutoff.
    g1,g2=gauss(X,531.5,1.4),gauss(X,531.5,1.40001)
    _,_,_,out=deconvolve(X,30*g1+50*g2,dict(model='gaussian',baseline='zero',peaks=[
        pk('A',[0,30,100]),pk('B',[0,50,100],w=1.40001)]))
    detail=out['area_identifiability']
    assert detail['sampled_area_rank']==2 and 0<detail['scaled_design_smin_over_smax']<1e-4
    # The investigator, not the fit, has fixed both coincident areas: only fit the background.
    _,_,y,fix=deconvolve(X,3+80*g1,dict(model='gaussian',baseline='joint_polynomial',degree=0,
                                          peaks=[pk('A',25),pk('B',55)]))
    assert fix['area_identifiability']['free_area_directions']==fix['area_identifiability']['sampled_area_rank']==0
    np.testing.assert_allclose(y,3+80*g1,atol=1e-10)
