# SPDX-License-Identifier: MIT
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json,sys
import pytest
from lxml import etree
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from reference_style import reviewed_enhancement_candidate as change,bind_enhancement_request as bind
from reference_finish_intent import constraints
from scientific_ppt import run_request,plan_request

@pytest.mark.parametrize('q',[
    '不增加高光','不再加深阴影','不额外增加不透明阴影','不要增强','不改材质','保持原图质感',
    '保留已有高光与反光','不修改阴影效果','不减弱高光','不要添加高光并调整阴影',
    '不过度增强阴影','不过分添加高光','不因为材质复杂就擅自增加高光',
    '不需要把表面的阴影增强','不给阳极额外增加高光','不为了好看就把阴影加深',
    '不要把图改为金属质感','不要给已有阴影加强反光','without adding any new gloss',
    'do not add highlights and increase shadows','Don’t make it glossier','retain the existing shadows',
    'should we add highlights?'])
def test_constraint_is_not_consent(q):
    assert change(q) is None
    with pytest.raises(ValueError):bind({'mode':'enhance','requested_change':q},q)


@pytest.mark.parametrize('q,expected',[
    ('保持原图质感但增加右侧阴影','增加右侧阴影'),('不增加高光，但加深右侧阴影','加深右侧阴影'),
    ('添加阴影但不增添高光','添加阴影'),('保留原有阴影并添加左上高光','添加左上高光'),
    ('按参考图复刻并添加高光','添加高光'),('增强原有阴影','增强原有阴影'),('添加不透明阴影','添加不透明阴影'),
    ('不改材质，只把已有高光提亮一些','只把已有高光提亮一些'),
    ('不过度增强阴影，不过增加左上高光','增加左上高光'),
    ('不锈钢区域增加高光','不锈钢区域增加高光'),
    ('do not add highlights but add soft shadows','add soft shadows'),
    ('preserve the existing finish and add subtle shadows','add subtle shadows'),
    ('intensify the existing shadows','intensify the existing shadows'),
    ('make it glossier but preserve the shadows','make it glossier'),
    ('add a soft highlight; darken the shadows','add a soft highlight；darken the shadows')])
def test_change_quotes_only_the_explicit_actions(q,expected):
    assert change(q)==expected
    bind({'mode':'enhance','requested_change':expected},q)
    with pytest.raises(ValueError,match='preserve plan'):bind({'mode':'preserve'},q)


def test_no_partial_or_stale_permission():
    q='不要增加高光，但加深阴影，同时减少反光'
    assert constraints(q)==['不要增加高光']
    for stale in ('增加高光','不要增加高光','加深阴影','加深阴影，同时删除高光'):
        with pytest.raises(ValueError):bind({'mode':'enhance','requested_change':stale},q)
    bind({'mode':'enhance','requested_change':'加深阴影；减少反光'},q)


def flat(p):
    i=Image.new('RGB',(180,120),'white');d=ImageDraw.Draw(i)
    d.rectangle((20,20,59,54),fill='#3B718D');d.rectangle((106,62,151,90),fill='#925A41');i.save(p)
    return p


def slide(file):
    with ZipFile(file) as z:return etree.fromstring(z.read('ppt/slides/slide1.xml'))


def test_unassisted_exact_source_does_not_stall_or_gain_gloss(tmp_path):
    im=flat(tmp_path/'flat.png');pin=sha256(im.read_bytes()).hexdigest()
    q='按这张参考图重绘可编辑PPT';base=tmp_path/'plain';protected=tmp_path/'protected'
    for request,out in ((q,base),(q+'，不增加高光、不改材质，保持原图质感。',protected)):
        r=run_request(request,sources=[im],destination=out)
        assert r['status']=='succeeded' and sha256(im.read_bytes()).hexdigest()==pin
    a=slide(next(base.glob('*.pptx')));b=slide(next(protected.glob('*.pptx')))
    assert etree.tostring(a,method='c14n')==etree.tostring(b,method='c14n')
    assert b.xpath('//*[local-name()="sp"]') and not b.xpath('//*[local-name()="gradFill" or local-name()="pic"]')
    enhanced=tmp_path/'review';r=run_request(q+'，添加柔和的高光。',sources=[im],destination=enhanced)
    assert r['status']=='needs_input' and not enhanced.exists()
    assert r['reference_inspection']['review_enhancement_request']['requested_change']=='添加柔和的高光'


def test_source_bound_wrong_policy_is_not_permission(tmp_path):
    im=flat(tmp_path/'flat.png');spec={'source':im.name,'sha256':sha256(im.read_bytes()).hexdigest(),
        'delivery_mode':'Native','style_policy':{'mode':'preserve'},'width_mm':100,'visual_review':False,
        'objects':[{'id':'a','kind':'rect','box_px':[20,20,40,35],'fill':'3B718D'},{'id':'b','kind':'rect','box_px':[106,62,46,29],'fill':'925A41'}]}
    cfg=tmp_path/'review.json';q='按这张参考图重绘可编辑PPT，添加柔和高光。';out=tmp_path/'no'
    for policy,request in [({'mode':'preserve'},q),({'mode':'enhance','requested_change':'添加柔和高光'},q.replace('添加','不要添加'))]:
        spec['style_policy']=policy;cfg.write_text(json.dumps(spec))
        plan=plan_request(request,sources=[im,cfg])
        assert 'input_issue' in plan['source_binding']
        r=run_request(request,sources=[im,cfg],destination=out)
        assert r['status']!='succeeded' and not out.exists()
