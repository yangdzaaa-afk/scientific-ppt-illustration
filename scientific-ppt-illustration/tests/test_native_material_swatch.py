# SPDX-License-Identifier: MIT
"""Standalone natural-language swatches must become editable material geometry, not a flat proxy."""
from pathlib import Path
import json
import sys
from zipfile import ZipFile

import pytest
from lxml import etree
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from native_material_swatch import requested
from scientific_ppt import plan_request, run_request, _brief_result

METAL='画一个原生可编辑的金属球材质样块，基色 #B87333，左上光照，输出 PPT。'
PANEL='用 PPT 画一个陶瓷平板材质样块，基色 #CAD5DF。'
MATTE='请生成一个圆柱侧面的哑光聚合物材质样块，基色 #61979A，纹理强度 0.14，保留原生可编辑形状。'

def root_of(file):
    with ZipFile(file) as z:
        return etree.fromstring(z.read('ppt/slides/slide1.xml'))

@pytest.mark.parametrize('q,recipe,frame,rgb,texture',[(METAL,'metal','sphere','B87333',0.0),
                                                        (PANEL,'ceramic','plane','CAD5DF',0.0),
                                                        (MATTE,'matte-polymer','cylinder_side','61979A',.14)])
def test_swatch_is_bound_and_writes_native_material(tmp_path,q,recipe,frame,rgb,texture):
    p=plan_request(q);binding=p['source_binding']
    assert p['route']['route']=='scene_compile' and binding['state']=='bound_not_executed'
    assert p['route']['documents']==['references/material-compiler.md']
    assert binding['executor']=='material_compiler.emit_material' and binding['parameters']['base_rgb']==rgb
    assert not list(tmp_path.iterdir())
    f=tmp_path/'example.pptx';v=run_request(q,destination=f)
    assert v['status']=='succeeded' and not v['deliverable_ready']
    sw=_brief_result(v)['result']['metadata']['report']['material_swatch']
    assert sw['emitted_scene_types']=={'material':1}
    assert (sw['material'],sw['shape'],sw['base_rgb'],sw['texture_strength'])==(recipe,frame,rgb,texture)
    assert sw['light_source']==('declared' if '光照' in q else 'display default')
    sl=root_of(f);group=sl.xpath('//*[local-name()="grpSp"]')
    assert len(group)==1 and len(group[0].xpath('.//*[local-name()="sp"]'))>=2
    assert sl.xpath('//*[local-name()="custGeom"]') and not sl.xpath('//*[local-name()="pic" or local-name()="oleObj"]')
    md=[json.loads(x.text) for x in group[0].xpath('.//*[local-name()="metadata"]')]
    assert any(m.get('scene_type')=='material' and m.get('scene_id')=='material-swatch' for m in md)


def test_real_group_reedit_after_generation(tmp_path):
    a,b=tmp_path/'a.pptx',tmp_path/'b.pptx'
    assert run_request(METAL,destination=a)['status']=='succeeded'
    original=a.read_bytes()
    edited=run_request('将第1页的组“material-swatch”整体向右移动 2 mm',sources=[a],destination=b)
    assert edited['status']=='succeeded' and a.read_bytes()==original
    old,new=root_of(a),root_of(b)
    find='//*[local-name()="grpSp"]/*[local-name()="grpSpPr"]/*[local-name()="xfrm"]/*[local-name()="off"]'
    o,n=old.xpath(find)[0],new.xpath(find)[0]
    assert int(n.get('x'))-int(o.get('x'))==72000 and n.get('y')==o.get('y')
    n.set('x',o.get('x'))
    assert etree.tostring(old,method='c14n')==etree.tostring(new,method='c14n')


@pytest.mark.parametrize('q',[
    '画一个金属球材质样块。',METAL[:-1]+'，再画一个外部电子转移箭头。',
    '做一个陶瓷平板材质样块，基色#778899，基色#FF0099。',
    '做一个陶瓷平板材质样块，基色为#778899，纹理强度0.31。',
    '做一个陶瓷平板材质样块，基色#778899，右下光照，左上光照。',
    '画一个完整圆柱的金属材质样块，基色#336688。'])
def test_never_drops_unbound_details(tmp_path,q):
    out=tmp_path/'bad.pptx'
    s=run_request(q,destination=out)
    assert s['status']=='needs_input' and not out.exists()


def test_no_scope_leak(tmp_path):
    f=tmp_path/'never.pptx'
    for opts in [{'sources':[ROOT/'examples/scenes/laminate-sensor.json']},{'operations':[{'slide':1,'shape_id':1}]}]:
        assert run_request(METAL,destination=f,**opts)['status']=='needs_input' and not f.exists()
    for q in ['复刻这张催化剂参考图','只读检查金属球材质样块','不要绘制陶瓷平板材质样块']:
        assert requested(q) is None
