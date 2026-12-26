# SPDX-License-Identifier: MIT
"""Explicit painter placement of real attached leaders without changing native attachments."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json,sys
from lxml import etree as E
from PIL import Image
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scene_compiler import SceneCompiler
from scene_diff import diff_scenes,_scene_snapshot
from scientific_ppt import run_request,plan_request
A='http://schemas.openxmlformats.org/drawingml/2006/main';P='http://schemas.openxmlformats.org/presentationml/2006/main'
NS={'p':P,'a':A}

def rect(i,x,y,w=22,h=22):
    return {'id':i,'type':'rect','geometry':{'x':x,'y':y,'width':w,'height':h},'style':{'fill':'AAAABB'}}

def scene():
    return {'schema_version':1,'page':{'width':260,'height':140},'objects':[
        rect('back',0,0,250,140),rect('source',20,56),rect('target',210,56),
        {'id':'guard','type':'group','children':[rect('left',80,46,21,42),rect('right',145,46,22,42)]},rect('note',40,110)],
        'connections':[{'id':'wire','source':'source','target':'target','source_site':3,'target_site':1,'tail':'none','color':'CC7766'}]}

def inspect(path):
    with ZipFile(path) as z:
        assert not any(x.startswith('ppt/media/') for x in z.namelist())
        r=E.fromstring(z.read('ppt/slides/slide1.xml'))
    tree=r.find('p:cSld/p:spTree',NS)
    return {shape.xpath("string(./*/p:cNvPr/@name)",namespaces=NS):shape for shape in tree if shape.tag.rsplit('}',1)[-1] in ('sp','cxnSp','grpSp')}

@pytest.mark.parametrize('anchor,expected',[
    (None,['back','source','target','guard','note','wire']),
    ('guard',['back','source','target','wire','guard','note']),
    ('note',['back','source','target','guard','wire','note']),
    ('source',['back','wire','source','target','guard','note'])])
def test_only_declared_layer_position_varies(tmp_path,anchor,expected):
    sc=scene()
    if anchor is not None:sc['connections'][0]['paint_before']=anchor
    deck=tmp_path/'figure.pptx';SceneCompiler().compile(sc).canvas.save(deck)
    rows=inspect(deck);assert list(rows)==expected
    line=rows['wire']
    for end,ident,site in [('stCxn','source',3),('endCxn','target',1)]:
        ref,=line.xpath('.//a:'+end,namespaces=NS)
        assert (ref.get('id'),int(ref.get('idx')))==(rows[ident].xpath('string(./*/p:cNvPr/@id)',namespaces=NS),site)
    assert not line.xpath('.//a:tailEnd[not(@type="none")]|.//a:headEnd[not(@type="none")]',namespaces=NS)
    snap=_scene_snapshot(sc)
    assert [snap['nodes'][i]['hierarchy']['index'] for i in expected]==list(range(len(expected)))

def test_two_leaders_on_same_layer_keep_input_order_and_diff_is_not_a_noop(tmp_path):
    sc=scene();ed=deepcopy(sc);ed['connections'][0]['paint_before']='guard'
    d=diff_scenes(sc,ed);changes={r['scene_id']:r for r in d['changes']}
    assert 'hierarchy' in changes['wire']['effective_changes'] and 'geometry' not in changes['wire']['effective_changes']
    ed['connections'].append(dict(ed['connections'][0],id='other',source='target',target='source'))
    ed['connections'].append(dict(sc['connections'][0],id='overlay'))
    deck=tmp_path/'double.pptx';SceneCompiler().compile(ed).canvas.save(deck)
    assert list(inspect(deck))==['back','source','target','wire','other','guard','note','overlay']

@pytest.mark.parametrize('bad',['left','wire','absent','',False,None,{},[]])
def test_undefined_nested_or_nonobject_anchor_never_becomes_an_overlay(bad):
    s=scene();s['connections'][0]['paint_before']=bad
    with pytest.raises(ValueError,match='paint_before'):SceneCompiler().compile(s)

def test_source_only_is_guidance_never_silent_scientific_inference(tmp_path):
    img=tmp_path/'image.png';im=Image.new('RGB',(260,140),'white');im.paste('black',(14,61,240,65));im.save(img)
    q='按参考图重建原生可编辑PPT，保留引线的附着点和前后遮挡。'
    packet=plan_request(q,sources=[img])['reference_inspection']
    assert 'paint_before' in packet['attached_leader_layers']['plan']
    assert 'attached_leader_layers' not in plan_request('按参考图重建可编辑PPT',sources=[img])['reference_inspection']
    out=tmp_path/'out';h=sha256(img.read_bytes()).hexdigest()
    s=run_request(q,sources=[img],destination=out);assert s['status']=='needs_input' and not out.exists()
    spec=packet['advanced_plan_template'];spec['scene_ir']=scene();spec['scene_ir']['connections'][0]['paint_before']='guard'
    cfg=tmp_path/'review.json';cfg.write_text(json.dumps(spec));assert run_request(q,sources=[img,cfg],destination=out)['status']=='succeeded'
    assert list(inspect(out/'figure.pptx')).index('wire')<list(inspect(out/'figure.pptx')).index('guard')
    assert sha256(img.read_bytes()).hexdigest()==h
