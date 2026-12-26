# SPDX-License-Identifier: MIT
"""Author-declared optical native multi-layer groups, exact depth slots and isolated saved-file edits."""
from copy import deepcopy
from hashlib import sha256
import json,sys
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import run_request,_brief_result
from scene_registry import extended_registry
from scene_compiler import default_registry
from pptx_primitives import Canvas
from optical_layers import Section,Liquid,prepare_optical,emit_optical

Q='按这份场景方案原样生成可编辑的 PPT'
EDIT='只把第1页“CellA”里的电解液改为 #A15E4A，保持玻璃透明度和电极顺序不变。'
def vessel(kind='window',level=.62):
    ins=[]
    for name,x,slot in [('back',30,'behind_liquid'),('mid',65,'interior'),('fore',113,'in_front')]:
        ins.append({'name':name,'slot':slot,'commands':[['M',x,35],['L',x+7,35],['L',x+7,131],['L',x,131],['Z']],'fill':'A26751'})
    return {'type':'optical_vessel','id':'CellA','geometry':{'section':{'kind':kind,'outer':[0,0,180,156],
        'inner':[11,0 if kind=='cylinder' else 12,169,146],'depth_ratio':.19 if kind=='cylinder' else 0},
        'view':{'origin':[70,61],'scale':1.05},'liquid':{'level':level,'color':'4B9FAD'},'inserts':ins}}
def write(tmp,obj):
    p=tmp/'params.json';p.write_text(json.dumps({'schema_version':1,'page':{'width':550,'height':344},'objects':[obj]}));return p
def xml(f):
    with ZipFile(f) as z:
        assert not any(k.startswith(('ppt/media/','ppt/embeddings/')) for k in z.namelist())
        return E.fromstring(z.read('ppt/slides/slide1.xml'))
def md(s):
    a=s.xpath('./p:nvSpPr/p:cNvPr//*[local-name()="metadata"]|./p:nvGrpSpPr/p:cNvPr//*[local-name()="metadata"]',namespaces=s.nsmap)
    return json.loads(a[0].text) if a else {}
def roles(f):
    n=xml(f);g,=n.xpath('.//p:grpSp',namespaces=n.nsmap);return md(g)['metadata'],[(md(s)['metadata']['optical_role'],s) for s in g.xpath('./p:sp',namespaces=n.nsmap)]


@pytest.mark.parametrize('kind,level',[('window',.62),('cylinder',.4),('window',.04370629370634371)])
def test_typed_input_measured_levels_and_three_opaque_slots_remain_independently_editable(tmp_path,kind,level):
    obj=vessel(kind,level);src=write(tmp_path,obj);old=src.read_bytes();dst=tmp_path/'native.pptx'
    result=run_request(Q,sources=[src],destination=dst);assert result['status']=='succeeded'
    report=_brief_result(result)['result']['metadata']['report']['authored_native_export']
    assert report['input_sha256']==sha256(old).hexdigest() and report['emitted_scene_types']=={'optical_vessel':1}
    group,rows=roles(dst);rs=[k for k,_ in rows]
    assert rs.index('insert_behind_liquid_back')<rs.index('liquid_bulk')<rs.index('insert_interior_mid')<rs.index('liquid_front')<rs.index('front_wall')<rs.index('insert_in_front_fore')
    assert ('liquid_surface' in rs)==(kind=='cylinder') and group['cost']['layers']==len(rows)
    it=0 if kind=='cylinder' else 12;assert group['anchors']['surface'][1]==pytest.approx(61+1.05*(146-level*(146-it)))
    out=tmp_path/'edit.pptx';edit=run_request(EDIT,sources=[dst],destination=out);assert edit['status']=='succeeded'
    _,after=roles(out);changed=[k for (k,a),(l,b) in zip(rows,after,strict=True) if E.tostring(a,method='c14n')!=E.tostring(b,method='c14n')]
    assert set(changed)=={'liquid_bulk','liquid_front','meniscus'}|({'liquid_surface'} if kind=='cylinder' else set())
    assert src.read_bytes()==old


def test_direct_emitter_supplies_same_binding_without_rebuilding_the_page(tmp_path):
    plan=prepare_optical(Section('window',(5,8,190,177),(17,20,178,168),0),liquid=Liquid(level=.41,color='478595'))
    c=Canvas(470,290);emit_optical(c,'CellA',plan);p=tmp_path/'direct.pptx';c.save(p)
    meta,_=roles(p);assert meta['optical_plan_sha256']==plan.plan_sha256
    out=tmp_path/'changed.pptx';assert run_request(EDIT,sources=[p],destination=out)['status']=='succeeded'


@pytest.mark.parametrize('bad',['no_level','auto_slot','volume','budget','spoof','bad_view','bool','bad_fill','surface_3d','crowded'])
def test_reject_bad_geometry_source_units_cost_or_claim_without_a_partial_file(tmp_path,bad):
    v=vessel();g=v['geometry']
    if bad=='no_level':del g['liquid']['level']
    if bad=='auto_slot':g['inserts'][0]['slot']='auto'
    if bad=='volume':g['liquid']['volume_fraction']=.7
    if bad=='budget':g['budget']={'max_layers':4}
    if bad=='spoof':v['metadata']={'source_liquid_level':.43}
    if bad=='bad_view':g['view']['rotation']=33
    if bad=='bool':g['section']['inner'][0]=True
    if bad=='bad_fill':v['style']={'fill':'FF00FF'}
    if bad=='surface_3d':v['native3d']={'depth':1}
    if bad=='crowded':g['inserts']=g['inserts']*12
    src=write(tmp_path,v);raw=src.read_bytes();dst=tmp_path/'bad.pptx';r=run_request(Q,sources=[src],destination=dst)
    assert r['status']!='succeeded' and not dst.exists() and src.read_bytes()==raw


def test_optics_is_extended_not_a_new_global_core_default():
    assert 'optical_vessel' in extended_registry(fonts={},include_font_adapters=False).kinds
    assert 'optical_vessel' not in default_registry().kinds
