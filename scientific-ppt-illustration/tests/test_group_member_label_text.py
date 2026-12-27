# SPDX-License-Identifier: MIT
"""A repeated chart-panel label is local to its saved parent, not to its slide-wide name."""
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from lxml import etree as E
from pptx import Presentation
from pptx.util import Mm

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from named_label_edit import bind_saved_label,requested_edit
from edit_native import N,patch_pptx

ASK='把第2页“蓝色组”组内的标签“面板字母”的文字改为“d”，保留原格式'


def fixture(path,variant=''):
    prs=Presentation()
    for i in range(2):
        slide=prs.slides.add_slide(prs.slide_layouts[6])
        for j in range(2):
            g=slide.shapes.add_group_shape()
            g.name='蓝色组' if j or variant=='group' else '红色组'
            for letter in (['b','c'] if j and variant=='member' else [('a','b')[j]]):
                t=g.shapes.add_textbox(Mm(20+90*j),Mm(15),Mm(18),Mm(11))
                t.name='面板字母'
                p=t.text_frame.paragraphs[0];r=p.add_run();r.text=letter;r.font.italic=True
                if j and i and variant=='rich':p.add_run().text=' branch'
                if j and i and variant=='hidden':g._element.find('p:nvGrpSpPr/p:cNvPr',N).set('hidden','1')
                if j and i and variant=='locked':E.SubElement(t._element.find('p:nvSpPr/p:cNvSpPr',N),'{'+N['a']+'}spLocks',noTextEdit='1')
    prs.save(path)


def test_whole_group_member_literal_roundtrip(tmp_path):
    src=tmp_path/'two.pptx';dest=tmp_path/'new.pptx';fixture(src)
    args=requested_edit(ASK);bound=bind_saved_label(src,args);target=bound['targets'][0]
    assert target['scope']['group_name']=='蓝色组' and target['previous_text']=='b'
    assert bound['operations']==[dict(slide=2,shape_id=target['shape_id'],text_equals='b',text='d')]
    patch_pptx(src,dest,bound['operations'])
    with ZipFile(src) as a,ZipFile(dest) as b:
        assert set(a.namelist())==set(b.namelist())
        assert {p for p in a.namelist() if a.read(p)!=b.read(p)} <= {'ppt/slides/slide2.xml','docProps/core.xml'}
        x,y=[E.fromstring(pkg.read('ppt/slides/slide2.xml')) for pkg in (a,b)]
        route='.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@name="蓝色组"]]//p:sp/p:txBody/a:p/a:r/a:t'
        node=y.xpath(route,namespaces=N)[0];assert node.text=='d';node.text='b'
        assert E.tostring(x,method='c14n')==E.tostring(y,method='c14n')


@pytest.mark.parametrize('variant', ['group','member','rich','hidden','locked'])
def test_group_does_not_authorize_ambiguous_or_protected_text(tmp_path,variant):
    src=tmp_path/'input.pptx';fixture(src,variant)
    with pytest.raises(ValueError):bind_saved_label(src,requested_edit(ASK))
    assert list(tmp_path.iterdir())==[src]


def test_scoped_fullmatch_and_ordinary_intent():
    assert requested_edit('请将第 2 页组合“蓝色组”里的原生标签“面板字母”的文本改为“d”')==requested_edit(ASK)
    assert 'issue' in requested_edit(ASK+'，并调大所有标题')
    assert requested_edit('把第2页标签“蓝色组”的文字改为“面板字母”')=={'slide':2,'label':'蓝色组','text':'面板字母'}
