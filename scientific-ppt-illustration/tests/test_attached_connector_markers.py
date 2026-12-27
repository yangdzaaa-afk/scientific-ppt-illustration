# SPDX-License-Identifier: MIT
"""Independently declared native marker types never imply another edge or swap its sites."""
from copy import deepcopy
from pathlib import Path
import sys
from zipfile import ZipFile
import pytest
from lxml import etree as E
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import Canvas
from native_connections import connect_shapes
from scene_compiler import SceneCompiler
from scene_diff import diff_scenes
from edit_native import N

def scene(head=None,tail='triangle',scoped=False):
    def node(n,x):return {'id':n,'type':'rect','geometry':{'x':x,'y':33,'width':36,'height':25},'style':{'fill':'ABBCCD'}}
    objects=[node('Source',176),node('Target',41),node('Window',95)]
    e={'id':'Link','source':'Source','source_site':1,'target':'Target','target_site':3,'tail':tail,'paint_before':'Window'}
    if head is not None:e['head']=head
    if scoped:objects=[{'id':'Assembly','type':'group','children':objects}];e['within_group']='Assembly'
    return {'schema_version':1,'page':{'width':230,'height':110},'objects':objects,'connections':[e]}

@pytest.mark.parametrize('head,tail,scoped',[(None,'triangle',False),('none','none',True),('arrow','none',False),
    ('diamond','triangle',True),('triangle','triangle',False),('oval','stealth',False),('stealth','oval',True)])
def test_single_native_link_retains_both_bindings_source_direction_and_markers(tmp_path,head,tail,scoped):
    s=scene(head,tail,scoped);d=SceneCompiler().compile(s);p=tmp_path/'markers.pptx';d.canvas.save(p)
    if head is None:assert 'head' not in d.connections[0]
    with ZipFile(p) as z:root=E.fromstring(z.read('ppt/slides/slide1.xml'))
    ln,=root.xpath('.//p:cxnSp',namespaces=N)
    names=ln.getparent().xpath('./*/p:nvSpPr/p:cNvPr/@name|./*/p:nvCxnSpPr/p:cNvPr/@name',namespaces=N)
    assert names==['Source','Target','Link','Window']
    for tag,desired in [('headEnd',head or 'none'),('tailEnd',tail)]:
        mark,=ln.xpath('p:spPr/a:ln/a:'+tag,namespaces=N)
        assert mark.attrib=={'type':desired,'w':'med','len':'med'}
    for tag,name,site in [('stCxn','Source','1'),('endCxn','Target','3')]:
        ref,=ln.xpath('.//a:'+tag,namespaces=N);oid,=root.xpath('.//p:cNvPr[@name=$name]/@id',namespaces=N,name=name)
        assert ref.get('id')==oid and ref.get('idx')==site

@pytest.mark.parametrize('bad',[{},True,None,'cone','Triangle',['triangle']])
def test_invalid_marker_rejected_before_even_adding_the_low_level_connector(bad):
    s=scene();s['connections'][0]['head']=bad
    with pytest.raises(ValueError):SceneCompiler().compile(s)
    c=Canvas();a=c.rect('A',20,20,50,30,'738BA9');b=c.rect('B',150,35,40,30,'91A696')
    with pytest.raises(ValueError):connect_shapes(c,'Link',a,b,head=bad)
    assert len(c.slide.shapes)==2

def test_diff_marks_source_marker_as_style_not_geometry_or_reversal():
    s=scene();n=deepcopy(s);n['connections'][0]['head']='none'
    d=diff_scenes(s,n);assert all(not r['effective_changes'] for r in d['changes'])
    n['connections'][0]['head']='triangle';d=diff_scenes(s,n)
    changed={r['scene_id']:r['effective_changes'] for r in d['changes'] if r['effective_changes']}
    assert set(changed)=={'Link'} and set(changed['Link'])=={'style'}

def test_public_reviewed_reference_and_saved_recolor_preserve_the_same_edge(tmp_path):
    import hashlib,json
    from PIL import Image
    from scientific_ppt import plan_request,run_request
    ref=tmp_path/'plain.png';Image.new('RGB',(230,110),'white').save(ref)
    req='按参考图原样重建为可编辑原生 PPT，源端与靶端可见的标记按原图分别保留。'
    details=plan_request(req,sources=ref)['reference_inspection']
    assert any('head' in row.get('attached_native_markers','') for row in details['capability_handoffs'])
    cfg=tmp_path/'author.json';cfg.write_text(json.dumps({'delivery_mode':'Native','require_split':True,'source':ref.name,
        'sha256':hashlib.sha256(ref.read_bytes()).hexdigest(),'style_policy':{'mode':'preserve','source_look':'flat'},
        'visual_review':False,'scene_ir':scene('diamond','stealth')}))
    out=tmp_path/'bundle';assert run_request(req,sources=[ref,cfg],destination=out)['status']=='succeeded'
    src=out/'figure.pptx';before=src.read_bytes();dst=tmp_path/'only-ink.pptx'
    assert run_request('把第1页箭头“Link”的线色改为#885588。',sources=src,destination=dst)['status']=='succeeded'
    def slide(p):
        with ZipFile(p) as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))
    a,b=slide(src),slide(dst);c,=b.xpath('.//p:cxnSp/p:spPr/a:ln/a:solidFill/a:srgbClr',namespaces=N)
    assert c.get('val')=='885588';c.set('val','526976')
    assert E.tostring(a,method='c14n')==E.tostring(b,method='c14n') and src.read_bytes()==before
