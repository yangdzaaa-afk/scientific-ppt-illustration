# SPDX-License-Identifier: MIT
"""A reviewed unboxed text label owns its actual native connector sites."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json,sys
from PIL import Image
from pptx import Presentation
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scene_compiler import SceneCompiler,GeneratorRegistry,_prepare_text,_prepare_rect
from scene_diff import _scene_snapshot
from scientific_ppt import plan_request,run_request

N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
U=10160
def scene():
    return {'schema_version':1,'page':{'width':200,'height':130},'objects':[
        {'id':'tag','type':'text','geometry':{'x':10.123,'y':38.006,'width':55.999,'height':28.004,'text':'spots'},'style':{'font_size':12,'text_alignment':'left'}},
        {'id':'p1','type':'ellipse','geometry':{'x':130,'y':22,'width':22,'height':22}},
        {'id':'p2','type':'rect','geometry':{'x':130,'y':72,'width':22,'height':22}}],
        'connections':[{'id':'top','source':'tag','target':'p1','source_site':3,'target_site':2,'tail':'none'},
                       {'id':'bottom','source':'p2','target':'tag','source_site':1,'target_site':3,'tail':'none'}]}
def xml(p):
    with ZipFile(p) as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))
@pytest.mark.parametrize('site',[0,1,2,3])
def test_frame_site_is_the_actual_saved_textbox_not_a_hidden_shape(tmp_path,site):
    s=scene()
    s['connections'][0]['source_site']=site;s['connections'][1]['target_site']=site
    target=tmp_path/'out.pptx';SceneCompiler().compile(s).canvas.save(target)
    rows={v.name:v for v in Presentation(target).slides[0].shapes}
    assert set(rows)=={'tag','p1','p2','top','bottom'}
    tag=rows['tag'];el=tag._element
    assert el.xpath('p:nvSpPr/p:cNvSpPr[@txBox="1"]') and el.xpath('p:spPr/a:prstGeom[@prst="rect"]') and el.xpath('p:spPr/a:noFill')
    assert el.xpath('p:txBody/a:bodyPr[@wrap="none"]/a:noAutofit') and tag.text=='spots'
    x,y,w,h=tag.left,tag.top,tag.width,tag.height
    point=[(x+w/2,y),(x,y+h/2),(x+w/2,y+h),(x+w,y+h/2)][site]
    point=tuple(round(v) for v in point)
    for k,end,coords,index in [('top','stCxn',('begin_x','begin_y'),0),('bottom','endCxn',('end_x','end_y'),1)]:
        line=rows[k];r,=line._element.xpath('.//a:'+end)
        assert (int(r.get('id')),int(r.get('idx')))==(tag.shape_id,site)
        assert tuple(getattr(line,key) for key in coords)==point
        assert _scene_snapshot(s)['nodes'][k]['geometry']['endpoints_emu'][index]==list(point)
@pytest.mark.parametrize('bad',['default_autofit','rotated','whitespace','invisible','quantizes_to_zero','all_hidden_runs','invalid_site','nested','native3d'])
def test_unqualified_or_invisible_label_never_becomes_a_proxy(bad):
    s=scene();tag=s['objects'][0];st=tag['style'];geom=tag['geometry']
    if bad=='default_autofit':del st['text_alignment']
    elif bad=='rotated':st['text_rotation']=20
    elif bad=='whitespace':geom['text']=' \\t '.replace('\\t','\t')
    elif bad=='invisible':st['text_alpha']=0
    elif bad=='quantizes_to_zero':st['text_alpha']=.0001
    elif bad=='all_hidden_runs':geom['runs']=[{'text':geom.pop('text'),'alpha':0}]
    elif bad=='invalid_site':s['connections'][0]['source_site']=4
    elif bad=='nested':s['objects'][0]={'type':'group','id':'other','children':[tag]}
    elif bad=='native3d':tag['native3d']={'depth':1}
    with pytest.raises(ValueError):SceneCompiler().compile(s)
def test_explicit_visible_run_overrides_inherited_transparency_and_keeps_text():
    s=scene();n=s['objects'][0];n['style']['text_alpha']=0
    n['geometry']['runs']=[{'text':n['geometry'].pop('text'),'alpha':100}]
    assert SceneCompiler().compile(s).objects['tag'].text=='spots'
def test_proxy_cannot_satisfy_registered_text_adapter_contract():
    reg=GeneratorRegistry();reg.register('text',_prepare_text,lambda canvas,name,payload,style:canvas.rect(name,*payload[:4],None))
    for k in ('ellipse','rect'):reg.register(k,_prepare_rect,lambda canvas,name,payload,style:canvas.rect(name,*payload,None))
    with pytest.raises(ValueError,match='actual|Emitted'):SceneCompiler(reg).compile(scene())
def test_real_reference_then_existing_named_label_edit_and_unhinted_control(tmp_path):
    s=scene();ref=tmp_path/'ref.png';im=Image.new('RGB',(200,130),'white');im.paste('black',(8,40,70,42));im.save(ref)
    q='按参考图重建可编辑PPT，标签旁的引线保留原样，不加装饰。'
    packet=plan_request(q,sources=[ref])['reference_inspection'];assert 'text_leader_anchor' in packet
    assert 'text_leader_anchor' not in plan_request('按参考图重建可编辑PPT',sources=[ref])['reference_inspection']
    assert run_request(q,sources=[ref],destination=tmp_path/'no')['status']=='needs_input' and not (tmp_path/'no').exists()
    spec=packet['advanced_plan_template'];spec['scene_ir']=s;cfg=tmp_path/'review.json';cfg.write_text(json.dumps(spec));dst=tmp_path/'drawing'
    assert run_request(q,sources=[ref,cfg],destination=dst)['status']=='succeeded'
    original=dst/'figure.pptx';f=tmp_path/'edit.pptx';pin=sha256(original.read_bytes()).hexdigest()
    assert run_request('把第1页标签“tag”的文字改为“sites”，保留原格式。',sources=[original],destination=f)['status']=='succeeded'
    a,b=xml(original),xml(f);old=b.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="tag"]]/p:txBody/a:p/a:r/a:t',namespaces=N)
    assert len(old)==1 and old[0].text=='sites';old[0].text='spots';assert E.tostring(a,method='c14n')==E.tostring(b,method='c14n')
    assert sha256(original.read_bytes()).hexdigest()==pin
