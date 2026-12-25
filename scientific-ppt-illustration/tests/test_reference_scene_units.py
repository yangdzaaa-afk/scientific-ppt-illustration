# SPDX-License-Identifier: MIT
"""The basic reconstruction and advanced native scene must not share a stroke unit."""
import json
from pathlib import Path
import sys

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Pt
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import main,run_request

ASK='按参考图原样绘制可编辑原生PPT，保留线条和配色'


@pytest.mark.parametrize('w,h,px,pt,color',[
    (320,180,3,9.25,'283645'),(5760,144,8,13.5,'537A65')])
def test_measured_width_contract_previews_and_builds_both_native_routes(tmp_path,capsys,w,h,px,pt,color):
    ref=tmp_path/'diagram.png';im=Image.new('RGB',(w,h),'white')
    ImageDraw.Draw(im).line([(10,20),(w-10,20)],fill='#'+color,width=px);im.save(ref)
    main(['--brief','--request',ASK,'--source',str(ref)])
    packet=json.loads(capsys.readouterr().out)['reference_inspection']
    units,=[one['unit_contract'] for one in packet['capability_handoffs'] if 'unit_contract' in one]
    assert units['basic_objects']=={'width_pt':'final_slide_pt','size_pt':'final_slide_pt'}
    assert units['advanced_scene_ir']=={'style.line_width':'logical_scene_px','style.font_size':'pt'}
    assert units['emu_per_logical_scene_px']==10160 and units['emu_per_pt']==12700
    tpl=packet['advanced_plan_template']; scene=tpl['scene_ir']; pg=scene['page']; scale=units['template_scene_px_per_reference_px']
    assert scale==min(1,5040/max(w,h)) and pg['width']==pytest.approx(w*scale) and pg['height']==pytest.approx(h*scale)
    assert set(tmp_path.iterdir())=={ref}
    basic=packet['plan_template']
    # Same source stroke but a separately chosen basic final physical width.
    rw=min(w,720)  # A separate crop/physical page for the wide basic example.
    basic['region_px']=[0,0,rw,h]
    dst_pt=px*basic['width_mm']*36000/(rw*12700)
    basic['objects']=[
        {'kind':'path','id':'trace','path_px':[['M',10,20],['L',rw-10,20]],'stroke':color,'width_pt':dst_pt},
        {'kind':'label','id':'reading','box_px':[10,40,75,30],'text':'Reading','size_pt':pt}]
    scene['objects']=[
        {'type':'path','id':'trace','geometry':{'commands':[['M',10*scale,20*scale],['L',(w-10)*scale,20*scale]]},'style':{'fill':None,'stroke':color,'line_width':px*scale}},
        {'type':'text','id':'reading','geometry':{'x':10*scale,'y':40*scale,'width':75,'height':30,'text':'Reading'},
         'style':{'font_name':'Liberation Sans','font_size':pt}}]
    for name,spec,expected_emu in [('scene',tpl,round(px*scale*10160)),('objects',basic,round(Pt(dst_pt)))]:
        plan=tmp_path/(name+'.json');plan.write_text(json.dumps(spec));out=tmp_path/(name+'-out')
        state=run_request(ASK,sources=[ref,plan],destination=out)
        assert state['status']=='succeeded',state
        items={sp.name:sp for sp in Presentation(out/'figure.pptx').slides[0].shapes}
        line=items['trace']; text=items['reading']
        assert int(line.line.width)==expected_emu
        assert text.text_frame.paragraphs[0].runs[0].font.size==Pt(pt)
