# SPDX-License-Identifier: MIT
import json, sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from analysis_handoff import inputs, intent, prepare
from scientific_ppt import run_request, plan_request
from workflow_engine import _digest

REQ='按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin'

def setup_files(root):
    source=root/'tables'/'formation.csv'
    source.parent.mkdir()
    source.write_text('Observed,Predicted\n1,1.5\n2,2\n3,2.5\n',encoding='utf-8')
    cfg=root/'jobs.json'
    job={'id':'Parity','mode':'parity','source':'tables/formation.csv',
         'actual':'Observed','predicted':'Predicted','axes':['reference (eV)','predicted (eV)'],'residual_axis':'error (eV)'}
    cfg.write_text(json.dumps({'jobs':[job]}))
    return cfg,source

def run(cfg, out, q=REQ, extras=(), host=False):
    return run_request(q, sources=[cfg,*extras],destination=out,allow_host=host)

def test_numeric_phase_and_movable_handoff(tmp_path,monkeypatch):
    cfg,src=setup_files(tmp_path);originals=[_digest(p) for p in (cfg,src)]
    from origin_figures import build as original
    def no_host(*args,**kwargs):raise AssertionError('Analysis-only must not invoke a plot builder')
    monkeypatch.setattr('origin_figures.build',no_host)
    plan=plan_request(REQ,sources=[cfg]);assert plan['sources']==list(map(str,(cfg,src)))
    receipt=plan['source_binding'];assert receipt['missing_inputs']==[] and receipt['parameters']['tables']==['tables/formation.csv']
    dest=tmp_path/'derived';r=run(cfg,dest,host=True)
    assert r['status']=='succeeded'
    meta=r['artifacts']['result_1']['metadata']
    assert meta['host_started'] is False and meta['completion_claim']=='numerical_results_and_plot_inputs_only'
    out=tmp_path/'relocated';dest.rename(out)
    h=json.loads((out/'handoff.json').read_text());report=json.loads((out/'analysis.json').read_text())
    assert report['parity']['results']['mae']==pytest.approx(1/3)
    assert h['source_sha256']=={'jobs.json':originals[0],'tables/formation.csv':originals[1]}
    assert all(_digest(out/n)==v for n,v in h['derived_sha256'].items())
    request=json.loads((out/'request.json').read_text())
    assert [p['source'] for p in request['figures'][0]['panels']]==['Parity.csv','Parity_residual.csv']
    from origin_native import table
    for panel in request['figures'][0]['panels']:
        header,values=table(out/panel['source'],panel)
        assert values.shape[0]==3
    assert not list(out.glob('*.pptx')) and not list(out.glob('*.opju'))
    assert originals==[_digest(p) for p in (cfg,src)]

@pytest.mark.parametrize('bad',['../other.csv','/tmp/table.csv','C:/table.csv','https://site.test/sample.csv','.hidden.csv','bad.xlsx.exe','missing.csv'])
def test_does_not_search_or_silently_read_unknown_input(tmp_path,bad):
    cfg,src=setup_files(tmp_path);v=json.loads(cfg.read_text());v['jobs'][0]['source']=bad;cfg.write_text(json.dumps(v))
    dest=tmp_path/'derived';r=run(cfg,dest);assert r['status']=='needs_input' and not dest.exists()

def test_not_interchangeable_with_figures_request_or_unlisted_attachment(tmp_path):
    cfg,src=setup_files(tmp_path)
    extra=tmp_path/'extra.csv';extra.write_text(src.read_text())
    assert run(cfg,tmp_path/'bad',extras=[extra])['status']=='needs_input'
    assert run(cfg,tmp_path/'ok',extras=[src])['status']=='succeeded'
    assert run(tmp_path/'ok'/'request.json',tmp_path/'bad2')['status']=='needs_input'
    assert not (tmp_path/'bad').exists() and not (tmp_path/'bad2').exists()

def test_unresolved_selection_not_executed_even_if_host_allowed(tmp_path):
    cfg,src=setup_files(tmp_path);q='根据 jobs.json 进行 XPS 分峰，只输出分析报告，不画图'
    assert intent(q) is False
    r=run(cfg,tmp_path/'bad',q,host=True)
    assert r['status']=='needs_input' and not (tmp_path/'bad').exists()
    assert intent('执行 XPS 分峰并用 Origin 绘图') is None
    assert intent('按 jobs.json 分析数据并绘图') is None
    assert plan_request('分析吸收边，不画图',sources=[src])['route']['route']!='analysis_jobs_prepare'

def test_changed_frozen_source_and_atomic_no_partial_output(tmp_path):
    cfg,src=setup_files(tmp_path);frozen={p:_digest(p) for p in (cfg,src)}
    src.write_text(src.read_text().replace('1.5','1.6'))
    with pytest.raises(ValueError,match='changed'):prepare(cfg,tmp_path/'bad',frozen)
    assert not (tmp_path/'bad').exists()
    v=json.loads(cfg.read_text());v['jobs'].append(dict(v['jobs'][0],id='Other',predicted='MISSING'));cfg.write_text(json.dumps(v))
    r=run(cfg,tmp_path/'partial');assert r['status']=='failed' and not (tmp_path/'partial').exists()

def test_signed_source_and_destination_guards(tmp_path):
    cfg,src=setup_files(tmp_path);link=src.with_name('link.csv')
    try:link.symlink_to(src)
    except OSError:pytest.skip('symlink unavailable')
    v=json.loads(cfg.read_text());v['jobs'][0]['source']='tables/link.csv';cfg.write_text(json.dumps(v))
    assert run(cfg,tmp_path/'bad')['status']=='needs_input'
    v['jobs'][0]['source']='tables/formation.csv';cfg.write_text(json.dumps(v))
    saved=tmp_path/'existing';saved.write_text('original')
    assert run(cfg,saved)['status']=='failed' and saved.read_text()=='original'
    assert run(cfg,tmp_path/'bad.pptx')['status']=='failed' and not (tmp_path/'bad.pptx').exists()

def test_independent_operando_files_shared_maps_and_bounded_jobs(tmp_path):
    cfg,src=setup_files(tmp_path);s2=src.with_name('other.csv');s2.write_text(src.read_text())
    v={'jobs':[{'id':'Spectra','mode':'operando','sources':['tables/formation.csv','tables/other.csv']},
               {'id':'WT','mode':'wt_exafs','source':'tables/formation.csv','reference_matrix':{'source':'tables/other.csv'}}]}
    cfg.write_text(json.dumps(v));assert inputs(cfg)[0]==[src,s2]
    v['jobs'][1]['id']='spectra';cfg.write_text(json.dumps(v))
    with pytest.raises(ValueError,match='unique'):inputs(cfg)
    v['jobs'][1]['id']='WT';v['preset']='other.json';cfg.write_text(json.dumps(v))
    with pytest.raises(ValueError,match='style'):inputs(cfg)

def test_only_pca_does_not_run_mixed_or_unrequested_methods(tmp_path):
    cfg,src=setup_files(tmp_path);out=tmp_path/'results'
    req='只执行提供的 PCA 分析配置，保留派生的得分、载荷和方差解释率，不建 Origin 工程。'
    assert intent(req) is True
    assert run(cfg,out,req,host=True)['status']=='needs_input' and not out.exists()
    job={'id':'PCA','mode':'pca','source':'tables/formation.csv','features':['Observed','Predicted'],'standardize':True}
    src.write_text('Observed,Predicted\n1,1.2\n2,1.4\n3,3.7\n4,3.1\n')
    cfg.write_text(json.dumps({'jobs':[job]}))
    assert run(cfg,out,req)['status']=='succeeded'
    h=json.loads((out/'handoff.json').read_text());assert 'not variable' in h['pca_convention']
    invalid= req.replace('载荷','旋转载荷')
    assert intent(invalid) is False and run(cfg,tmp_path/'wrong',invalid)['status']=='needs_input'
    assert not (tmp_path/'wrong').exists()
