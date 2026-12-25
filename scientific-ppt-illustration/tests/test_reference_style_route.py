# SPDX-License-Identifier: MIT
"""A whole-reference redraw can carry a negative style constraint."""
from pathlib import Path
import hashlib,json,sys
from PIL import Image,ImageDraw
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request

REQUEST='按换热器剖面参考图复原 PPT，线框图保留箭头方向、原文和引线，不要加立体特效'


def test_keep_flat_style_is_not_mistaken_for_a_local_edit(tmp_path):
    p=tmp_path/'reference.jpg';i=Image.new('RGB',(360,180),'white')
    ImageDraw.Draw(i).rounded_rectangle((16,34,341,142),radius=22,outline='#111111',width=3);i.save(p)
    plan=plan_request(REQUEST,sources=[p])
    assert plan['route']['route']=='reference_figure_reconstruction' and plan['route']['query']==REQUEST
    assert plan['reference_inspection']['user_request']==REQUEST
    cfg=tmp_path/'reviewed.json'
    cfg.write_text(json.dumps({'source':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
      'scene_ir':{'schema_version':1,'page':{'width':360,'height':180},'objects':[
       {'id':'wall','type':'rect','geometry':{'x':25,'y':50,'width':310,'height':82},'style':{'fill':None,'stroke':'121212'}},
       {'id':'tube','type':'rect','geometry':{'x':40,'y':75,'width':270,'height':10},'style':{'fill':'DDDDDD','stroke':'121212'}}]}}))
    dst=tmp_path/'built';state=run_request(REQUEST,sources=[p,cfg],destination=dst)
    assert state['status']=='succeeded' and (dst/'figure.pptx').is_file()


@pytest.mark.parametrize('q',['只改这张参考图画布上的阴影，不要加立体特效',
                            '别重绘换热器参考图，把原图插入 PPT',
                            '只检查换热器参考图，不要加入高光'])
def test_local_negative_scope_never_becomes_whole_redraw(tmp_path,q):
    p=tmp_path/'source.jpg';Image.new('RGB',(220,180),'white').save(p)
    plan=plan_request(q,sources=[p])
    assert not plan.get('reference_inspection')


@pytest.mark.parametrize('q',['按参考图复原换热器，不要做成 3D 特效',
                             '照着这张图画一张换热器装置图，不要使用高光'])
def test_negative_treatment_scope_does_not_cancel_redrawing(tmp_path,q):
    p=tmp_path/'source.jpg';Image.new('RGB',(260,180),'white').save(p)
    plan=plan_request(q,sources=[p]);assert plan['route']['route']=='reference_figure_reconstruction'
    assert plan.get('reference_inspection') and not plan.get('source_role_issue')
