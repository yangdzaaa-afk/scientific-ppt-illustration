# SPDX-License-Identifier: MIT
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys,json
from zipfile import ZipFile

from lxml import etree as E
from PIL import Image
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scene_compiler import SceneCompiler
from scene_diff import diff_scenes
from scientific_ppt import run_request,plan_request
ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


def node(marker='stealth'):
    return {'id':'Flow','type':'path','geometry':{'commands':[['M',20,40],['C',30,20,75,18,110,40]],'end_marker':marker},
            'style':{'fill':None,'stroke':'336699','line_width':2,'line_cap':'round','line_join':'round'}}


def scene(n):
    return {'schema_version':1,'page':{'width':200,'height':120},'objects':[
        {'id':'Paper','type':'rect','geometry':{'x':0,'y':0,'width':200,'height':120},'style':{'fill':'FFFFFF'}},
        {'id':'FlowGroup','type':'group','children':[n]},
        {'id':'Caption','type':'text','geometry':{'x':12,'y':80,'width':60,'height':20,'text':'A'}}]}


def root(p):
    with ZipFile(p)as z:
        assert not any(n.startswith('ppt/media/') for n in z.namelist())
        return E.fromstring(z.read('ppt/slides/slide1.xml'))


def get(q,name):
    return q.xpath('//p:sp[p:nvSpPr/p:cNvPr[@name=$name]]',namespaces=ns,name=name)[0]


@pytest.mark.parametrize('marker',['arrow','triangle','stealth'])
def test_reference_bound_grouped_open_path_is_one_reeditable_arrow(tmp_path,marker):
    img=tmp_path/'input.png';im=Image.new('RGB',(200,120),'white');im.paste('black',(20,40,110,42));im.save(img)
    req='按这张参考图原样重建为可编辑原生PPT';packet=plan_request(req,sources=[img])['reference_inspection']
    assert any('simple_native_direction'in x for x in packet['capability_handoffs'])
    plan=packet['advanced_plan_template'];assert plan['scene_ir']['objects']==[]
    plan['scene_ir']=scene(node(marker));cfg=tmp_path/'checked.json';cfg.write_text(json.dumps(plan));raw=cfg.read_bytes()
    out=tmp_path/'bundle';assert run_request(req,sources=[img,cfg],destination=out)['status']=='succeeded'
    first=out/'figure.pptx';a=root(first);old=get(a,'Flow');old_ln=old.find('p:spPr/a:ln',ns)
    assert old.getparent().tag=='{'+ns['p']+'}grpSp'
    assert old_ln.find('a:tailEnd',ns).get('type')==marker and old_ln.get('cap')=='rnd'
    assert old_ln.find('a:round',ns) is not None
    color=tmp_path/'color.pptx';assert run_request('把第1页箭头“Flow”的线色改为 #883355',sources=[first],destination=color)['status']=='succeeded'
    width=tmp_path/'width.pptx';assert run_request('把第1页箭头“Flow”的线宽改为 3 pt',sources=[color],destination=width)['status']=='succeeded'
    b=root(width);ln=get(b,'Flow').find('p:spPr/a:ln',ns)
    assert ln.get('w')=='38100' and ln.find('a:solidFill/a:srgbClr',ns).get('val')=='883355'
    assert E.tostring(old_ln.find('a:tailEnd',ns),method='c14n')==E.tostring(ln.find('a:tailEnd',ns),method='c14n')
    assert E.tostring(get(a,'Caption'),method='c14n')==E.tostring(get(b,'Caption'),method='c14n')
    assert cfg.read_bytes()==raw and json.loads((out/'reconstruction.json').read_text())['source_sha256']==sha256(img.read_bytes()).hexdigest()


def test_diff_tracks_marker_as_literal_not_parameter():
    a=scene(node('stealth'));a['parameters']={'stealth':10}
    b=deepcopy(a);b['objects'][1]['children'][0]['geometry']['end_marker']='triangle'
    d=diff_scenes(a,b);change=next(x for x in d['changes'] if x['scene_id']=='Flow')
    assert 'style' in change['effective_changes'] and not change['parameters_before']
    c=deepcopy(a);c['parameters']['stealth']=12;assert 'Flow' not in diff_scenes(a,c)['affected_ids']


def test_explicit_standard_width_length_and_preserved_group(tmp_path):
    s=scene(node({'type':'triangle','width':'lg','length':'sm'}))
    s['objects'][1]['transform']={'translate':[3,5],'scale':.75}
    cfg=tmp_path/'group.json';cfg.write_text(json.dumps(s));src=tmp_path/'drawing.pptx'
    assert run_request('用场景 JSON 编译出可编辑 PPTX',sources=[cfg],destination=src)['status']=='succeeded'
    dest=tmp_path/'saved.pptx';assert run_request('把第1页箭头“Flow”的线宽改为 4.5 pt',sources=[src],destination=dest)['status']=='succeeded'
    for f in (src,dest):
        sp=get(root(f),'Flow');ln=sp.find('p:spPr/a:ln',ns)
        assert sp.getparent().find('p:nvGrpSpPr/p:cNvPr',ns).get('name')=='FlowGroup'
        assert ln.find('a:tailEnd',ns).attrib=={'type':'triangle','w':'lg','len':'sm'}
    b=deepcopy(s);b['objects'][1]['children'][0]['geometry']['end_marker']['width']='sm'
    assert 'Flow' in diff_scenes(s,b)['affected_ids']


@pytest.mark.parametrize('bad',['dash','null','filled','missing','transparent','theme','closed','second_move',
                                'collapsed','no_direction','ribbon','smooth','native3d','unknown_marker_key',
                                'numeric_width','bad_length','invisible_width'])
def test_marker_refuses_unknown_or_non_directional_render(bad):
    n=node();g=n['geometry'];s=n['style']
    if bad=='dash':g['end_marker']='dash'
    elif bad=='null':g['end_marker']=None
    elif bad=='filled':s['fill']='AABBCC'
    elif bad=='missing':s['stroke']=None
    elif bad=='transparent':s['stroke']=['123456',0]
    elif bad=='theme':s['stroke']='accent1'
    elif bad=='closed':g['commands'].append(['Z'])
    elif bad=='second_move':g['commands']+=[['M',100,10],['L',120,20]]
    elif bad=='collapsed':g['commands']=[['M',10,10],['L',50,20],['L',50.00001,20]]
    elif bad=='no_direction':g['commands']=[['M',10,10],['Q',60,30,60,30]]
    elif bad=='ribbon':g['commands']=[['M',10,10],['L',50,20]];g['ribbon']={'width':4}
    elif bad=='smooth':g['commands']=[['M',10,10],['L',50,20]];g['smooth']={}
    elif bad=='native3d':n['native3d']={'depth':3}
    elif bad=='unknown_marker_key':g['end_marker']={'type':'triangle','offset':8}
    elif bad=='numeric_width':g['end_marker']={'type':'triangle','width':3}
    elif bad=='bad_length':g['end_marker']={'type':'triangle','length':'huge'}
    elif bad=='invisible_width':s['line_width']=1e-10
    with pytest.raises(ValueError):SceneCompiler().prepare(scene(n))
