# SPDX-License-Identifier: MIT
"""A source page background is not a disposable decoration: semitransparent data depend on it."""
from copy import deepcopy
from hashlib import sha256
import json,sys
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
from pptx import Presentation
from pptx.util import Mm
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from native_panel_grid import panel_operations,requested_edit
from edit_native import N
A='{'+N['a']+'}';PP='{'+N['p']+'}'
Q='将附件中的两张独立 PPT 科研图合成一页 1×2 文章 Figure，按附件顺序加 a–b 面板标签，保留原生图形和可编辑对象'

def donor(path,bgs=(),grad=False):
    p=Presentation();p.slide_width=Mm(90);p.slide_height=Mm(60);s=p.slides.add_slide(p.slide_layouts[6])
    for which,color in bgs:
        level={'slide':s,'layout':s.slide_layout,'master':s.slide_layout.slide_master}[which];c=level._element.find(PP+'cSld');old=c.find(PP+'bg')
        if old is not None:c.remove(old)
        bg=E.Element(PP+'bg');c.insert(0,bg);pr=E.SubElement(bg,PP+'bgPr')
        if grad:
            f=E.SubElement(pr,A+'gradFill');lst=E.SubElement(f,A+'gsLst')
            for pos,col in ((0,color),(35000,'457C6E'),(100000,'F1E8CF')):
                E.SubElement(E.SubElement(lst,A+'gs',pos=str(pos)),A+'srgbClr',val=col)
            E.SubElement(f,A+'lin',ang='3600000',scaled='1')
        else:E.SubElement(E.SubElement(pr,A+'solidFill'),A+'srgbClr',val=color)
        E.SubElement(pr,A+'effectLst')
    n=s.shapes.add_shape(MSO_SHAPE.OVAL,Mm(14),Mm(15),Mm(22),Mm(22));n.name='measurement';n.fill.solid();n.fill.fore_color.rgb=RGBColor.from_string('60A896');n.line.fill.background()
    E.SubElement(n._element.find('p:spPr/a:solidFill/a:srgbClr',N),A+'alpha',val='53000');p.save(path);return path

def xml(file):
    with ZipFile(file) as z:
        assert not any(n.startswith('ppt/media/') for n in z.namelist())
        return E.fromstring(z.read('ppt/slides/slide1.xml'))
def md(n):return json.loads(n.xpath('./*/p:cNvPr//*[local-name()="metadata"]/text()',namespaces=N)[0])
def canon(n):return E.tostring(n,method='c14n')
@pytest.mark.parametrize('owner,setups,expect',[
 ('master',[('master','264150')],'264150'),
 ('layout',[('master','111222'),('layout','D4C7A9')],'D4C7A9'),
 ('slide',[('master','111222'),('layout','D4C7A9'),('slide','C4D7CC')],'C4D7CC')])
def test_parent_priority_native_frame_and_isolated_saved_color_edit(tmp_path,owner,setups,expect):
    a=donor(tmp_path/'field.pptx',setups);b=donor(tmp_path/'control.pptx');source=[a.read_bytes(),b.read_bytes()]
    out=tmp_path/'grid.pptx';assert run_request(Q,sources=[a,b],destination=out)['status']=='succeeded' and source==[a.read_bytes(),b.read_bytes()]
    root=xml(out);p,q=root.findall('p:cSld/p:spTree/p:grpSp',N);v=p.findall(PP+'sp');assert len(v)==2 and len(q.findall(PP+'sp'))==1
    plate,data=v;assert md(plate)['source_level']==owner and md(plate)['id']=='figure-panel:a:background'
    assert plate.find('p:spPr/a:solidFill/a:srgbClr',N).get('val')==expect and data.find('p:spPr/a:solidFill/a:srgbClr/a:alpha',N).get('val')=='53000'
    xf=plate.find('p:spPr/a:xfrm',N);gx=p.find('p:grpSpPr/a:xfrm',N);assert xf[0].attrib==gx.find(A+'chOff').attrib and xf[1].attrib==gx.find(A+'chExt').attrib
    assert plate.find('p:spPr/a:ln/a:noFill',N) is not None and plate.find('p:spPr/a:prstGeom',N).get('prst')=='rect'
    n=tmp_path/'color.pptx';assert run_request('只把面板 a 的背景颜色改为 #789A8C',sources=out,destination=n)['status']=='succeeded'
    new=xml(n);color=new.find('p:cSld/p:spTree/p:grpSp/p:sp/p:spPr/a:solidFill/a:srgbClr',N);assert color.get('val')=='789A8C'
    color.set('val',expect);assert canon(new)==canon(root)
    refused=tmp_path/'bad.pptx';assert run_request('把面板 b 的背景改为 #F12345',sources=out,destination=refused)['status']!='succeeded' and not refused.exists()

def test_native_gradient_not_silently_flattened(tmp_path):
    a=donor(tmp_path/'g.pptx',[('layout','21394A')],True);b=donor(tmp_path/'b.pptx');out=tmp_path/'grid.pptx'
    assert run_request(Q,sources=[a,b],destination=out)['status']=='succeeded';r=xml(out);bg=r.find('p:cSld/p:spTree/p:grpSp/p:sp',N)
    assert md(bg)['fill_kind']=='linear_gradient' and [e.get('pos') for e in bg.findall('p:spPr/a:gradFill/a:gsLst/a:gs',N)]==['0','35000','100000']
    assert bg.find('p:spPr/a:gradFill/a:lin',N).get('ang')=='3600000'
    assert panel_operations(out,requested_edit('把面板 a 的背景改为 #779988')) is None

@pytest.mark.parametrize('case',['alpha','radial','shadow','style-index','non-placeholder','bitmap'])
def test_nonrepresentable_source_never_writes_partial_grid(tmp_path,case):
    a=donor(tmp_path/'x.pptx',[('master','123456')]);b=donor(tmp_path/'b.pptx');p=Presentation(a);m=p.slides[0].slide_layout.slide_master._element
    c=m.find(PP+'cSld');bg=c.find(PP+'bg');pr=bg[0]
    if case=='alpha':E.SubElement(pr[0][0],A+'alpha',val='70000')
    if case=='shadow':E.SubElement(pr[1],A+'softEdge',rad='18000')
    if case=='bitmap':pr[0].tag=A+'blipFill'
    if case=='radial':pr[0].tag=A+'gradFill';pr[0][0].tag=A+'path'
    if case=='style-index':bg.remove(pr);E.SubElement(E.SubElement(bg,PP+'bgRef',idx='777'),A+'schemeClr',val='accent2')
    if case=='non-placeholder':
        obj=deepcopy(p.slides[0].shapes[0]._element);obj.find('p:nvSpPr/p:cNvPr',N).set('id','992');c.find(PP+'spTree').append(obj)
    p.save(a);out=tmp_path/'no.pptx';old=sha256(a.read_bytes()).digest()
    assert run_request(Q,sources=[a,b],destination=out)['status']!='succeeded' and not out.exists() and sha256(a.read_bytes()).digest()==old

def test_unscoped_or_combined_edit_not_bound_to_a_like_named_object(tmp_path):
    for t in ('把所有面板的背景改为 #AABBCC','不要把面板 a 的背景改为 #AABBCC','把面板 a 的背景改为 #AABBCC，再移动曲线'):
        assert requested_edit(t) is None
    a=donor(tmp_path/'plain.pptx');p=Presentation(a);p.slides[0].shapes[0].name='panel-a.background';p.save(a)
    assert panel_operations(a,requested_edit('把面板 a 的背景改为 #AABBCC')) is None


@pytest.mark.parametrize('owner,slideflag,layoutflag,ok',[
    ('layout','0','1',True),('layout','1','0',False),('layout','1','1',False),
    ('master','0','1',True),('master','1','0',True),('master','1','1',False)])
def test_hidden_inherited_decorations_do_not_block_a_real_background(tmp_path,owner,slideflag,layoutflag,ok):
    a=donor(tmp_path/'a.pptx',[('master','264150')]);b=donor(tmp_path/'b.pptx');p=Presentation(a);s=p.slides[0];l=s.slide_layout
    s._element.set('showMasterSp',slideflag);l._element.set('showMasterSp',layoutflag)
    art=deepcopy(s.shapes[0]._element);art.find('p:nvSpPr/p:cNvPr',N).set('id','980')
    target=l if owner=='layout' else l.slide_master
    target._element.find('p:cSld/p:spTree',N).append(art);p.save(a)
    dest=tmp_path/'grid.pptx';r=run_request(Q,sources=[a,b],destination=dest);assert (r['status']=='succeeded')==ok==dest.exists()
    if ok:
        g=xml(dest).find('p:cSld/p:spTree/p:grpSp',N);assert len(g.findall(PP+'sp'))==2
        assert g.find('p:sp/p:spPr/a:solidFill/a:srgbClr',N).get('val')=='264150'
