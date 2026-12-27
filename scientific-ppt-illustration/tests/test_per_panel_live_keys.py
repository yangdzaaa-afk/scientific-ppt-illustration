# SPDX-License-Identifier: MIT
"""Multiple native chart keys are not a shared cross-chart legend."""
from copy import deepcopy
from pathlib import Path
import sys
import json
from zipfile import ZipFile

from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_chart_figure import bind_live_legend
from scientific_ppt import run_request, plan_request
from test_chart_native_live_legend import fixture,N


def config(tmp):
    ref,cfg,s=fixture(tmp);a=s['chart_figure']['panels'][0]
    a['box']=[.01,.04,.48,.92]
    b=deepcopy(a);b.update(id='q',mark='c',box=[.51,.04,.48,.92])
    s['chart_figure']['panels'].append(b);cfg.write_text(json.dumps(s))
    return ref,cfg,s

def query(pos='下方'):return f'按参考图重建可编辑PPT。每个面板各自的联动图例都放在各自图表{pos}。'

@pytest.mark.parametrize('phrase,word,tag',[
    ('上方','top','t'),('下方','bottom','b'),('左侧','left','l'),('右侧','right','r')])
def test_each_legend_in_chart_preserves_the_default_fonts_and_workbook(tmp_path,phrase,word,tag):
    ref,cfg,s=config(tmp_path);out=tmp_path/'out';plain=tmp_path/'default'
    q=query(phrase);b=plan_request(q,sources=[ref,cfg])['source_binding']
    assert b['state']=='bound_not_executed' and b['parameters']=={'native_legend':{'each':word}}
    assert run_request('按参考图重建可编辑PPT',sources=[ref,cfg],destination=plain)['status']=='succeeded'
    assert run_request(q,sources=[ref,cfg],destination=out)['status']=='succeeded'
    rec=json.loads((out/'reconstruction.json').read_text())
    assert rec['native_legend']['panels']==['p','q'] and rec['native_legend']['scope']=='one per chart'
    assert not rec['shared_legend']
    with ZipFile(plain/'figure.pptx') as a,ZipFile(out/'figure.pptx') as b:
        assert a.read('ppt/slides/slide1.xml')==b.read('ppt/slides/slide1.xml')
        for k in (1,2):
            old,new=[E.fromstring(z.read(f'ppt/charts/chart{k}.xml')) for z in (a,b)]
            f='./c:chart/c:legend/c:legendPos';op,np=old.find(f,N),new.find(f,N)
            assert np.get('val')==tag
            np.set('val',op.get('val'));assert E.tostring(old,method='c14n')==E.tostring(new,method='c14n')
        assert all(rec['native_workbook_readback'][p]['cache_and_workbook_rows_match'] for p in ['p','q'])

@pytest.mark.parametrize('issue',['shared','single','too few series','opposite','cross-chart','duplicate','conflicting followup','wrong-shape'])
def test_refuse_nondistributed_or_conflicting_scope(tmp_path,issue):
    ref,cfg,s=config(tmp_path);c=s['chart_figure'];q=query()
    if issue=='shared':c['shared_legend']=[.02,.01,.90,.02]
    if issue=='single':c['panels'].pop()
    if issue=='too few series':c['panels'][1]['colors'].pop()
    if issue=='opposite':c['native_legend']={'each':'top'}
    if issue=='cross-chart':q='按参考图重建可编辑PPT。联动图例在图表下方。'
    if issue=='duplicate':q+=query('左侧')
    if issue=='conflicting followup':q=q[:-1]+'，改放图表右侧。'
    if issue=='wrong-shape':c['native_legend']={'each':'bottom','other':True}
    with pytest.raises(ValueError):bind_live_legend(s,q)

def test_no_global_enable_from_quoted_text_or_single_chart_setting(tmp_path):
    _,_,s=config(tmp_path)
    assert bind_live_legend(s,'图注中有“每个面板各自的联动图例都放在各自图表下方”。') is s
    assert bind_live_legend(s,'不要使用联动图例。') is s
    s['chart_figure']['native_legend']='top'
    with pytest.raises(ValueError):bind_live_legend(s,query())
