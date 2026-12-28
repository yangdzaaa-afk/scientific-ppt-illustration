# SPDX-License-Identifier: MIT
from hashlib import sha256
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_source_panels import ZH,inspect,build
from scientific_ppt import plan_request,run_request
from test_xdi_native_trace import scan
from test_omnic_primary import sample

def test_explicit_roles_order_and_native_source_checks(tmp_path):
    spa=tmp_path/'a.spa';spa.write_bytes(sample());xdi=tmp_path/'b.xdi';scan(xdi)
    qs='把这份 SPA 的主谱画成原生可编辑的 PPT';qx='把这份 XDI 的已记录的 mutrans 列画成原生可编辑的 PPT'
    q=ZH+'左图：'+qs+'；右图：'+qx;paths=[xdi,spa]
    info,issue=inspect(q,paths);assert not issue and [r['source'] for r in info['panels']]==['a.spa','b.xdi']
    freeze={p:sha256(p.read_bytes()).hexdigest() for p in paths}
    r=run_request(q,sources=paths,destination=tmp_path/'new.pptx');assert r['status']=='succeeded'
    for bad in (ZH+'左图：'+qs+'；右图：'+qs, q+' 并替换数值',ZH+'左图：'+qs+'；右图：把这份 XDI 的透射谱画成可编辑 PPT'):
        assert inspect(bad,paths)[1]
    xdi.write_bytes(xdi.read_bytes().replace(b'-.9',b'-.8'))
    import pytest
    with pytest.raises(ValueError):build(q,freeze,tmp_path/'stale.pptx',info)
    assert not (tmp_path/'stale.pptx').exists()

def test_unbound_attachments_do_not_become_host_job(tmp_path):
    a=tmp_path/'a.spa';b=tmp_path/'b.xdi';a.write_bytes(sample());scan(b)
    q='把两个原档并排做成一页原生可编辑 PPT，不拟合、不要 Origin。'
    p=plan_request(q,sources=[a,b]);assert p['source_binding']['state']=='needs_input'
    pend=p['source_binding']['parameters']['pending'];assert [v['source_sha256'] for v in pend]==[sha256(k.read_bytes()).hexdigest() for k in (a,b)]
    support=next(n for n in p['workflow']['nodes'] if n['action']=='route:native_scene')['metadata']['support']
    assert support==p['route']['support'] and all('allow_host' not in str(x) for x in support['missing_inputs'])
    en='Please put these two independent records side by side on a native PowerPoint slide, without using Origin.'
    assert plan_request(en,sources=[a,b])['source_binding']['state']=='needs_input'
    out=tmp_path/'not-written.pptx';assert run_request(q,sources=[a,b],destination=out,allow_host=True)['status']=='needs_input' and not out.exists()
