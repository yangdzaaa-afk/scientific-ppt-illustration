# SPDX-License-Identifier: MIT
"""Negative permission to infer what is absent is not negative permission to redraw the visible picture."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import pytest
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request
from edit_native import N

POS='请按参考图原样重建为可编辑原生 PPT'
LIMIT='不要推断未画出的内部结构'
@pytest.fixture
def reviewed(tmp_path):
    src=tmp_path/'apparatus.png';im=Image.new('RGB',(180,120),'white');d=ImageDraw.Draw(im)
    d.rectangle((20,28,160,90),fill='#A7BCA8');d.ellipse((55,40,127,80),fill='#B79165');im.save(src)
    scene={'schema_version':1,'page':{'width':180,'height':120},'objects':[
        {'id':'Body','type':'rect','geometry':dict(x=20,y=28,width=140,height=62),'style':{'fill':'A7BCA8','stroke':None}},
        {'id':'Face','type':'ellipse','geometry':dict(x=55,y=40,width=72,height=40),'style':{'fill':'B79165','stroke':None}}]}
    cfg=tmp_path/'reviewed.json';cfg.write_text(json.dumps({'delivery_mode':'Native','source':src.name,
        'sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'style_policy':{'mode':'preserve','source_look':'flat'},
        'visual_review':False,'require_split':True,'scene_ir':scene}));return src,cfg
@pytest.mark.parametrize('q',[POS+'，'+LIMIT,
    '按原图整体重绘原生 PPT，勿猜测图中未绘出的背面几何。',
    '完整重建当前可见的审定场景为原生 PowerPoint，不要推断没有画出的内部结构、厚度或隐藏部件。',
    POS+'，不猜测参考图中没描绘的背面结构和隐藏的部件。'])
def test_two_actions_are_distinguished_and_raster_alone_is_not_geometry(reviewed,q,tmp_path):
    src,cfg=reviewed;a=plan_request(q,sources=[src]);assert 'reference_inspection' in a
    assert plan_request(q,sources=[src,cfg])['source_binding']['state']=='bound_not_executed'
    out=tmp_path/'not-inferred';assert run_request(q,sources=src,destination=out)['status']!='succeeded' and not out.exists()
@pytest.mark.parametrize('q',[
    POS+'，'+LIMIT+'，完全不要重建。', POS+'，'+LIMIT+'，仅检查这张图。', POS+'，'+LIMIT+'；不要生成PPT。',
    POS+'，'+LIMIT+'，只放原图。', POS+'，不要补画被遮挡的结构。',POS+'，不要推断未画出的内部结构也不要重绘。',
    POS+'，'+LIMIT+'，do not reconstruct or output a PPT.',POS+'吗？'+LIMIT+'。', LIMIT+'。',
    '只检查这句话：“'+POS+'”，'+LIMIT+'。', '如果'+POS+'，'+LIMIT+'。'])
def test_never_turn_a_global_veto_question_or_partial_prohibition_into_a_rebuild(reviewed,q,tmp_path):
    src,cfg=reviewed;dst=tmp_path/'none'
    # Some explicit inspection-only instructions have an independent audit route;
    # no reconstruction plan or published native-figure bundle is permissioned.
    assert not plan_request(q,sources=[src,cfg]).get('reference_inspection')
    try:state=run_request(q,sources=[src,cfg],destination=dst)
    except ValueError:pass
    else:assert state['status']!='succeeded'
    assert not dst.exists()
def test_approved_scoped_request_emits_the_same_scene_as_the_plain_public_request(reviewed,tmp_path):
    src,cfg=reviewed;orig={p:p.read_bytes() for p in reviewed};slides=[]
    for n,q in [('plain',POS),('scoped',POS+'，'+LIMIT)]:
        d=tmp_path/n;assert run_request(q,sources=[src,cfg],destination=d)['status']=='succeeded'
        with ZipFile(d/'figure.pptx') as z:
            assert not any(p.startswith('ppt/media/') for p in z.namelist());slides.append(E.fromstring(z.read('ppt/slides/slide1.xml')))
    assert E.tostring(slides[0],method='c14n')==E.tostring(slides[1],method='c14n')
    assert slides[1].xpath('.//p:sp/p:nvSpPr/p:cNvPr/@name',namespaces=N)==['Body','Face']
    assert all(p.read_bytes()==b for p,b in orig.items())
