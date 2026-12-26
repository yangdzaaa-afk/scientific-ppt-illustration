# SPDX-License-Identifier: MIT
"""No mock host result. A declared project can be found without launching Origin."""
from pathlib import Path
import sys
from hashlib import sha256
import pytest
K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from scientific_ppt import plan_request,run_request
from saved_origin_inventory import requested
Q='只读检查这份 Origin 工程的图层、数据列和图例，不要改'
FILE=K.parent/'docs/gallery/output/xas/projects/panel_edge.opju'
@pytest.mark.parametrize('q',[Q,'检查已有 Origin 图的图层与数据来源','帮我清点这个 OPJU 的所有图层和工作表，先别改'])
def test_missing_permission_not_a_claim_to_have_inspected(q,monkeypatch):
    from origin_figures import inventory
    import origin_figures
    monkeypatch.setattr(origin_figures,'inventory',lambda *a,**k:pytest.fail('No permission to activate Origin'))
    h=sha256(FILE.read_bytes()).hexdigest();p=plan_request(q,sources=[FILE]);b=p['source_binding']
    assert p['route']['route']=='figure_source_inspection' and b['source_sha256']==h
    assert b['executor']=='origin_figures.inventory' and 'allow_host'in b['missing_inputs'] and b['state']=='needs_input'
    r=run_request(q,sources=[FILE]);assert r['status']=='needs_input' and not r['artifacts'].get('result_1')
    assert h==sha256(FILE.read_bytes()).hexdigest()
@pytest.mark.parametrize('q,sources',[(Q,[]),(Q,[K.parent/'docs/gallery/output/xas/figure.pptx']),(Q,[FILE,FILE.parent/'panel_xanes.opju']),(Q+'，只读第2图层',[FILE]),('查看这个OPJU的图层，只改图例字体',[FILE])])
def test_do_not_substitute_images_or_drop_scope(q,sources):
    r=run_request(q,sources=sources,allow_host=True)
    assert r['status']=='needs_input' and not r['artifacts'].get('result_1')
def test_isolated_read_intent():
    for t in ('把 Origin 工程的图例改为红色','清点这份 PPTX 里的可编辑图及 Origin 嵌入对象，先不要改'):
        assert requested(t) is None
