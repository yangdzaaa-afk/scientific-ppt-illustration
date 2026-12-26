# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree
from PIL import Image
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request


def test_reference_handoff_links_reviewed_planar_cut_without_inventing_one(tmp_path):
    pytest.importorskip('shapely')
    source=tmp_path/'paper.png';im=Image.new('RGB',(210,150),'white')
    im.paste('#888888',(30,25,175,118));im.paste('white',(60,44,88,85));im.save(source)
    req='按这张参考图原样重建为可编辑原生PPT'
    packet=plan_request(req,sources=[source])['reference_inspection']
    guide=next(x for x in packet['capability_handoffs'] if 'region' in x.get('parameters',[]))
    assert guide['doc']=='references/scene-regions.md'
    spec=packet['advanced_plan_template']
    assert spec['scene_ir']['objects']==[] and spec['style_policy']=={'mode':'preserve'}
    poly=lambda pts:{'op':'polygon','outer':pts}
    spec['scene_ir']['objects']=[
        {'id':'Backing','type':'rect','geometry':{'x':0,'y':0,'width':210,'height':150},'style':{'fill':'FFFFFF'}},
        {'id':'MachinedPlate','type':'region','geometry':{'op':'difference',
            'a':poly([[30,25],[175,25],[175,118],[30,118]]),'b':poly([[60,44],[88,44],[88,85],[60,85]])},
         'style':{'fill':'888888'}}]
    plan=tmp_path/'reviewed.json';plan.write_text(json.dumps(spec));out=tmp_path/'bundle'
    assert run_request(req,sources=[source,plan],destination=out)['status']=='succeeded'
    with ZipFile(out/'figure.pptx') as z:
        slide=etree.fromstring(z.read('ppt/slides/slide1.xml'))
        ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main'}
        pat=slide.xpath('//p:sp[p:nvSpPr/p:cNvPr[@name="MachinedPlate"]]//a:custGeom/a:pathLst/a:path',namespaces=ns)
        assert len(pat)==1 and len(pat[0].findall('a:moveTo',ns))==2
        assert not slide.xpath('//p:pic|//a:gradFill',namespaces=ns)
