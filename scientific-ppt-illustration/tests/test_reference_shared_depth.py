# SPDX-License-Identifier: MIT
"""Solve the common opaque world before grouping; two locally correct part renders cannot be stacked globally."""
import json,sys
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
from zipfile import ZipFile
from PIL import Image
from lxml import etree as E
import pytest
pytest.importorskip('shapely')
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from reference_shared_depth import resolve,declaration
from reference_reconstruction import build
from edit_native import N

def fixture(d):
    png=d/'ref.png';Image.new('RGB',(280,180),'white').save(png)
    parts=[]
    for nm,col,k in [('Grain','668A98',1),('Cross section','B08468',-1)]:
        pts=[[-2,1,-k], [2,1,k], [2,-1,k], [-2,-1,-k]]
        g={'layers':[{'name':'Face','vertices':pts,'faces':[[0,1,2,3]],'fill':col}],
           'camera':{'projection':'orthographic','azimuth':0,'elevation':0,'scale':32,'origin':[140,90]},'ambient':1,'cull_backfaces':False,
           'opaque_visibility':{'mode':'local_depth','edge_mode':'none'}}
        parts.append({'id':nm,'type':'mesh_scene','geometry':g})
    v={'source':'ref.png','sha256':sha256(png.read_bytes()).hexdigest(),'scene_ir':{'schema_version':1,'page':{'width':280,'height':180},'objects':[
        {'id':'Holder','type':'group','children':parts}]},'visual_review':False,'delivery_mode':'Native',
        'style_policy':{'mode':'preserve','source_look':'flat'},'shared_opaque_depth':{'group':'Holder','output':'editable_visible_faces'}}
    return v
def test_preserves_source_and_splits_crossing_before_regroup(tmp_path):
    q=fixture(tmp_path);orig=deepcopy(q);scene,rec=resolve(q);assert q==orig and rec['depth_relations']=={'crossing_depth_equality_split':1}
    assert rec['visible_members']==['Grain','Cross section'] and [r['face'] for r in rec['visible_faces']]==[0,0]
    children=scene['objects'][0]['children'];assert [c['id'] for c in children]==rec['visible_members']
    for name,c,lo,hi in [('Grain',children[0],140,204),('Cross section',children[1],76,140)]:
        path=c['children'][0];xs=[v[1] for v in path['geometry']['commands'] if v[0]!='Z']
        assert min(xs)==pytest.approx(lo,abs=.001) and max(xs)==pytest.approx(hi,abs=.001) and path['id']==name+' / Face / face 0'
    q['scene_ir']['objects'][0]['children'].reverse();out,r=resolve(q)
    assert {c['id']:c['children'][0]['geometry'] for c in children}=={c['id']:c['children'][0]['geometry'] for c in out['objects'][0]['children']}
def test_actual_artifact_and_frozen_model(tmp_path):
    q=fixture(tmp_path);p=tmp_path/'plan.json';p.write_text(json.dumps(q));pin=sha256(p.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='changed'):build(p,tmp_path/'wrong',expected_plan_sha256='0'*64)
    assert not (tmp_path/'wrong').exists()
    changed=deepcopy(q);changed['scene_ir']['objects'][0]['children'][0]['geometry']['layers'][0]['fill']='00AB00'
    with pytest.raises(ValueError,match='exact reviewed'):build(p,tmp_path/'overridden',spec_override=changed,expected_plan_sha256=pin)
    o=tmp_path/'good';rep=build(p,o,expected_plan_sha256=pin)['shared_opaque_depth'];assert rep['reviewed_plan_sha256']==pin and (o/rep['reviewed_plan']).read_bytes()==p.read_bytes()
    assert sha256((o/rep['audit']).read_bytes()).hexdigest()==rep['audit_sha256'] and rep['visible_faces']==2
    with ZipFile(o/'figure.pptx') as z:
        s=E.fromstring(z.read('ppt/slides/slide1.xml'));assert len(s.xpath('//p:grpSp/p:grpSp',namespaces=N))==2 and len(s.xpath('//p:sp/p:spPr/a:custGeom',namespaces=N))==2 and not s.xpath('//p:pic',namespaces=N)
@pytest.mark.parametrize('case',['missing','wrong-policy','different-camera','perspective','transformed','light','alpha','edges','seam','processing','ancestor-layout','group-style','singleton','hybrid','dynamic','named-collision','separate-budgets','shared-stroke-style'])
def test_unshared_frames_and_ambiguous_input_fail(tmp_path,case):
    q=fixture(tmp_path);s=q['scene_ir'];g=s['objects'][0];m=g['children'][0];v=m['geometry'];second=g['children'][1]['geometry']
    if case=='missing':q['shared_opaque_depth']['group']='X'
    if case=='wrong-policy':q['shared_opaque_depth']['output']='keep_all_hidden_in_ppt'
    if case=='different-camera':v['camera']['origin']=[142,90]
    if case=='perspective':v['camera']['projection']=second['camera']['projection']='perspective'
    if case=='transformed':m['transform']={'translate':[4,0]}
    if case=='light':v['light']=[0,0,-1]
    if case=='alpha':v['layers'][0]['fill']=['668A98',60]
    if case=='edges':v['opaque_visibility']['edge_mode']='all'
    if case=='seam':v['seam_width']=.3
    if case=='processing':v['layers'][0]['processing']={}
    if case=='ancestor-layout':g['layout']={'x':1}
    if case=='group-style':g['style']={'stroke':'FF9900'}
    if case=='singleton':g['children'].pop()
    if case=='hybrid':q['delivery_mode']='Hybrid'
    if case=='dynamic':s['connections']=[{'id':'A'}]
    if case=='named-collision':g['children'][1]['id']=m['id']
    if case=='separate-budgets':v['max_faces']=3
    if case=='shared-stroke-style':s['style']={'line_cap':'round'}
    with pytest.raises(ValueError):declaration(q)
def test_budget_ties_and_hidden_parts(tmp_path):
    q=fixture(tmp_path);a,b=q['scene_ir']['objects'][0]['children']
    for p in (a,b):p['geometry']['opaque_visibility']['budget']={'max_pair_tests':1}
    b['geometry']['layers'][0]['vertices']=deepcopy(a['geometry']['layers'][0]['vertices'])
    with pytest.raises(ValueError):resolve(q)
    for v in b['geometry']['layers'][0]['vertices']:v[2]+=2
    out,r=resolve(q);assert r['fully_hidden_members']==['Grain'] and r['visible_members']==['Cross section'] and len(out['objects'][0]['children'])==1

@pytest.mark.parametrize("where",["member","group","scene"])
def test_retains_original_literal_inheritance_and_face_color(tmp_path,where):
    q=fixture(tmp_path);sc=q['scene_ir'];g=sc['objects'][0];a,b=g['children']
    for node in ((a,b) if where=='member' else ((g,) if where=='group' else (sc,))):
        n=a if node is g or node is sc else node
        node['style']={'fill':'#'+n['geometry']['layers'][0].pop('fill'),'stroke':None}
    _,r=resolve(q)
    assert [v['native_rgb'] for v in r['visible_faces']]==['668A98','B08468']
    assert [v['pigment_source'] for v in r['source_layers']]==([where,where] if where=='member' else [where,'layer'])
def test_unresolved_or_translucent_inherited_data_refuse(tmp_path):
    q=fixture(tmp_path);m=q['scene_ir']['objects'][0]['children'][0];m['geometry']['layers'][0].pop('fill')
    for value in (None,['668A98',50],'accent2',{'stops':[]}):
        m['style']={'fill':value}
        with pytest.raises(ValueError):resolve(q)
