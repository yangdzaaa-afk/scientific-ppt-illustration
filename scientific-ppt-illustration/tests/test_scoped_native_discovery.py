# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from query_capabilities import _summary,discover,query,read_catalog
from scientific_ppt import plan_request

CASES=(('把这份科研绘图方案做成原生可编辑PPT，保留材质和光照。','authored_native_scene','C077','references/scene-compiler.md'),
       ('画一个原生可编辑的金属球材质样块，基色 #B87333，左上光照，输出 PPT。','native_material_swatch','C027','references/material-compiler.md'))

@pytest.mark.parametrize('request_,mode,id_,doc',CASES)
def test_discovered_entry_agrees_with_real_binding_and_does_not_upgrade_evidence(request_,mode,id_,doc):
    records=read_catalog();before=next(row for row in records if row['id']==id_)
    for rows in (query(records,text=request_),discover(records,request_),discover(records,request_,prioritize_query=True)):
        assert len(rows)==1 and rows[0]['id']==id_
        brief=_summary(rows[0],[]);assert (brief['entry'],brief['doc'])==('scripts/scientific_ppt.py',doc)
        assert '不代表本请求已运行' in brief['execution_boundary']
        assert ('--source' in brief['command'])==(mode=='authored_native_scene')
        assert brief['validation']==before['validation'] and brief['implementation_status']==before['implementation_status']
    kwargs={'sources':[ROOT/'examples/scenes/laminate-sensor.json']}if mode=='authored_native_scene'else{}
    binding=plan_request(request_,**kwargs)['source_binding']
    assert binding['mode']==mode and binding['state']=='bound_not_executed'
    assert 'intent_binding_mode' not in before


@pytest.mark.parametrize('request_,mode,id_,doc',CASES)
def test_filtered_strict_search_is_not_a_binding(request_,mode,id_,doc):
    r=read_catalog()
    for opts in ({'category':'material'},{'verified':True},{'exact':True},{'identity':id_},{'status':'partial'}):
        assert not any(row.get('intent_binding_mode') for row in query(r,text=request_,**opts))


@pytest.mark.parametrize('q',['根据这张参考图重建材质光照','画一个金属球材质样块，另加结构箭头。','只读检查场景数据','用 VTK 渲染晶体表面光照'])
def test_ordinary_queries_not_captured(q):
    assert not any(row.get('intent_binding_mode') for row in query(read_catalog(),text=q))
