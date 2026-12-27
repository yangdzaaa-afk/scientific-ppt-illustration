# SPDX-License-Identifier: MIT
from zipfile import ZipFile
import pytest
from lxml import etree as E
from PIL import Image
from pptx import Presentation
from test_named_shape_fill import fixture, N
from scientific_ppt import run_request, plan_request
from named_shape_fill import requested_preserved_fill

DESCR='将最右侧带两个外侧倒角的黄褐色色块单独改为紫色（#8E68B1），其余所有图形保持原样。'
def ask(name='Sheet'):return f'将{name}单独改为紫色（#8E68B1），其余所有图形保持原样。'


@pytest.mark.parametrize('req',[ask(),ask('sheet-id'),'只改第1页“Sheet”的填充色为 #8E68B1，其余图形保持原样。',
    '请只把第1页形状“sheet-id”的填充色改成 #8e68b1；其他所有原生形状均保持不变。'])
def test_one_exact_saved_fill_not_reconstruction(tmp_path,req):
    src=fixture(tmp_path/'source.pptx');before=src.read_bytes();out=tmp_path/'only-fill.pptx'
    b=plan_request(req,sources=[src]);target=b['source_binding']['targets'][0]
    assert b['route']['route']=='localized_style_edit' and target['name']=='Sheet' and target['slide']==1
    assert run_request(req,sources=[src],destination=out)['status']=='succeeded'
    assert src.read_bytes()==before and len(Presentation(out).slides)==1
    with ZipFile(src) as z,ZipFile(out) as zz:
        changed={n for n in z.namelist() if z.read(n)!=zz.read(n)}
        assert changed<={'ppt/slides/slide1.xml','docProps/core.xml'}
        old,new=[E.fromstring(x.read('ppt/slides/slide1.xml')) for x in (z,zz)]
        c=new.xpath('.//p:sp[p:nvSpPr/p:cNvPr/@name="Sheet"]/p:spPr/a:solidFill/a:srgbClr',namespaces=N)[0]
        assert c.get('val')=='8E68B1';c.set('val','639EFF')
        assert E.tostring(old,method='c14n')==E.tostring(new,method='c14n')


@pytest.mark.parametrize('mode,query',[('solid',DESCR),('duplicate',ask()),('name-id collision',ask('sheet-id')),('gradient',ask()),('hidden',ask()),('solid',ask('Sheet和Neighbor'))])
def test_no_unknown_ambiguous_or_ineligible_target_is_rebuilt_or_edited(tmp_path,mode,query):
    p=fixture(tmp_path/'s.pptx',mode);src=p.read_bytes();o=tmp_path/'new.pptx';r=run_request(query,sources=[p],destination=o)
    b=plan_request(query,sources=[p]);assert b['route']['route']=='localized_style_edit'
    assert r['status']=='needs_input' and p.read_bytes()==src and not o.exists()
    if query==DESCR:assert 'Sheet' in b['source_binding']['input_issue'] and '猜选' in b['source_binding']['input_issue']


def test_implicit_single_page_not_current_page(tmp_path):
    p=fixture(tmp_path/'one.pptx');prs=Presentation(p);prs.slides.add_slide(prs.slide_layouts[6]);two=tmp_path/'two.pptx';prs.save(two)
    o=tmp_path/'out.pptx';r=run_request(ask(),sources=[two],destination=o);assert r['status']=='needs_input' and not o.exists()
    assert run_request(ask().replace('将','将第1页'),sources=[two],destination=o)['status']=='succeeded'


@pytest.mark.parametrize('repeat',[True,False])
def test_exactly_one_saved_input(tmp_path,repeat):
    a=fixture(tmp_path/'a.pptx');b=a if repeat else fixture(tmp_path/'b.pptx')
    o=tmp_path/'out.pptx';r=run_request(ask(),sources=[a,b],destination=o)
    assert plan_request(ask(),sources=[a,b])['route']['route']=='localized_style_edit' and r['status']=='needs_input' and not o.exists()


def test_external_operation_cannot_implement_something_else(tmp_path):
    p=fixture(tmp_path/'s.pptx');out=tmp_path/'must-not.pptx'
    r=run_request(ask(),sources=[p],destination=out,operations=[{'slide':1,'name':'Neighbor','fill_rgb':'8E68B1'}])
    assert r['status']!='succeeded' and not out.exists()


@pytest.mark.parametrize('q',[
    '请只检查这一页，'+ask(),'图注中写着：'+ask(),'不要'+ask(),
    '把这个参考图原样重绘成可编辑 PPT，'+ask(),ask()+'然后把邻面移动 2 mm。',
    '根据参考图片重绘一页原生 PPT，保留轮廓，其余图形保持原样。',
    '请把参考图和图形一起重绘改为 #8E68B1，其余图形保持原样。',
    '只把第1页的图注文字改为“#8E68B1”，其余所有图形保持原样。',
])
def test_readonly_or_rebuild_is_not_a_preserved_fill(q):
    assert requested_preserved_fill(q) is None


def test_actual_reference_input_still_requests_reviewed_scene(tmp_path):
    p=tmp_path/'ref.png';Image.new('RGB',(200,140),'white').save(p)
    o=tmp_path/'out';r=run_request('根据这张参考图原样重绘为可编辑的原生 PPT，其余所有图形保持原样。',sources=[p],destination=o)
    assert r['status']=='needs_input' and 'reference_inspection' in r and not o.exists()


def test_no_extra_host_or_alternate_shape_scope(tmp_path):
    p=fixture(tmp_path/'normal.pptx');out=tmp_path/'blocked.pptx'
    assert run_request(ask(),sources=[p],destination=out,allow_host=True)['status']!='succeeded' and not out.exists()
    alt=tmp_path/'alternate.pptx'
    with ZipFile(p) as a,ZipFile(alt,'w') as b:
        for row in a.infolist():
            data=a.read(row)
            if row.filename=='ppt/slides/slide1.xml':
                tree=E.fromstring(data)
                E.SubElement(tree.find('p:cSld/p:spTree',N),'{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')
                data=E.tostring(tree)
            b.writestr(row,data)
    assert run_request(ask(),sources=[alt],destination=out)['status']=='needs_input' and not out.exists()
