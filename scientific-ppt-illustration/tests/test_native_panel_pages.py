# SPDX-License-Identifier: MIT
"""Presentation order and stable page identity, not filenames or an implicit first page."""
import sys
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import pytest
from lxml import etree as E
from pptx import Presentation
from pptx.util import Mm

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_panel_pages import selected_parts,selection
from native_panel_grid import request_grid,build_grid

Q='把同一份 PPT 的第4、2页按所列顺序拼成一页 1×2 论文 Figure，保留原生图表和可编辑对象。'
P='{http://schemas.openxmlformats.org/presentationml/2006/main}'
def source(d,mode=''):
    p=Presentation()
    for i in range(5):
        s=p.slides.add_slide(p.slide_layouts[6]);s.shapes.add_textbox(Mm(10),Mm(10),Mm(36),Mm(10)).text='site '+str(i+1)
        if i==4:s._element.set('show','0')
    a=d/'original.pptx';b=d/'ordered.pptx';p.save(a)
    with ZipFile(a) as z, ZipFile(b,'w') as out:
        for it in z.infolist():
            data=z.read(it)
            if it.filename=='ppt/presentation.xml':
                r=E.fromstring(data);l=r.find(P+'sldIdLst');ids=list(l)
                if mode=='identities':ids[0].set('id',ids[1].get('id'))
                for index in (2,0,3,1,4):l.append(ids[index])
                data=E.tostring(r)
            if mode=='same-part' and it.filename=='ppt/_rels/presentation.xml.rels':
                r=E.fromstring(data);next(e for e in r if e.get('Target')=='slides/slide2.xml').set('Target','slides/slide1.xml');data=E.tostring(r)
            out.writestr(it,data)
    return b

@pytest.mark.parametrize(('clause','pages'),[('第4、2页',[4,2]),('第四页和第二页',[4,2]),('第十一至十三页',[11,12,13]),('slides 12, 2 and 10',[12,2,10]),('pages 4 through 6',[4,5,6])])
def test_ordered_selector(clause,pages):
    q='把同一份 PPT 的'+clause+'排成一页 1×'+str(len(pages))+' 科研组图。'
    assert selection(q,len(pages))==pages

@pytest.mark.parametrize('replacement',['第4、4页','第2、0页','第4至2页','第2至5页','第4页或第2页','第2—4页','第4、2、3页','第4、2页再改数据','第4、2页倒序','第4、2页加图表','第4、2页加 a–c 面板标签','第4、2页不加标签但大写','第4、2页大写小写'])
def test_unknown_or_changed_request_refuses(replacement):
    assert 'missing' in request_grid(Q.replace('第4、2页',replacement),['A.pptx'])
def test_directions_and_filename_are_not_extra_commands():
    assert 'missing' in request_grid(Q.replace('按所列顺序','从上到下'),['A.pptx'])
    assert request_grid(Q.replace('按所列顺序','从左到右'),['A.pptx'])['source_pages']==[4,2]
    assert request_grid(Q.replace('同一份 PPT','“第10页.pptx”'),['第10页.pptx'])['source_pages']==[4,2]
    assert 'missing' in request_grid(Q.replace('同一份 PPT','“other.pptx”'),['A.pptx'])
    for n in ('10','十一','20','100'):
        assert 'missing' in request_grid('把两份PPT各取第'+n+'页拼成一页1×2科研组图。',['x.pptx','y.pptx'])
    assert 'missing' not in request_grid('把两份PPT各取第1页拼成一页1×2科研组图。',['x.pptx','y.pptx'])

@pytest.mark.parametrize('clause',['第1页到10页','第1页、10页','第2张幻灯片','slide2','slide 1 and 10','slide 1 through 10','pages 1, 10'])
def test_multifile_shorthand_never_rebinds_page(clause):
    assert 'missing' in request_grid('把两份PPT各取'+clause+'合成一页1×2文章 Figure。',['x.pptx','y.pptx'])

def test_filename_layout_is_data():
    filename='大写 2×2 图宽为100mm 第10页.pptx';q=Q.replace('同一份 PPT','“'+filename+'”')
    g=request_grid(q,[filename]);assert g['source_pages']==[4,2] and not g['uppercase'] and 'width_mm' not in g

def test_true_source_and_native_reopen(tmp_path):
    p=source(tmp_path);g=request_grid(Q,[p]);records=selected_parts(p,g['source_pages'])
    assert [(r['page'],r['slide_id'],r['part']) for r in records]==[(4,257,'ppt/slides/slide2.xml'),(2,256,'ppt/slides/slide1.xml')]
    with ZipFile(p) as z:assert all(sha256(z.read(r['part'])).hexdigest()==r['slide_xml_sha256'] for r in records)
    g['bound_pages']=records;target=tmp_path/'out.pptx';h=sha256(p.read_bytes()).hexdigest()
    report=build_grid([p],target,g,{p:h})
    assert report['selected_source_pages']['pages']==[4,2] and report['selected_source_pages']['slide_ids']==[257,256]
    with ZipFile(target) as z:
        root=E.fromstring(z.read('ppt/slides/slide1.xml'));ns=root.nsmap
        assert root.xpath('/p:sld/p:cSld/p:spTree/p:grpSp//a:t/text()',namespaces=ns)==['site 2','site 1']
    assert sha256(p.read_bytes()).hexdigest()==h
    for i in (0,1):
        bad=dict(g,bound_pages=list(reversed(records))) if i==0 else g
        with pytest.raises(ValueError):build_grid([p],tmp_path/'not.pptx',bad,{p:h if i==0 else '0'*64})
        assert not (tmp_path/'not.pptx').exists()
@pytest.mark.parametrize('mode',['identities','same-part'])
def test_ambiguous_index(tmp_path,mode):
    with pytest.raises(ValueError):selected_parts(source(tmp_path,mode),[4,2])
@pytest.mark.parametrize('pages',[[4,5],[4,8],[1,1],[0,2],[2],[True,2]])
def test_hidden_invalid_or_unbound_page(tmp_path,pages):
    with pytest.raises(ValueError):selected_parts(source(tmp_path),pages)
