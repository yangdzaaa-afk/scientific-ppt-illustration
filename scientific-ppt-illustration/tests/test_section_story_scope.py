# SPDX-License-Identifier: MIT
"""Changing one default header or footer must not silently alter other stored stories."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from word_layout import apply_layout
from scientific_ppt import run_request

def source(n=3):
    d=Document()
    for i in range(n):
        if i:d.add_section(WD_SECTION.NEW_PAGE)
        d.add_paragraph('Section '+str(i+1))
    return d

def raw(d):
    b=BytesIO();d.save(b);return b.getvalue()

def do(d,*rules):
    return apply_layout(raw(d),{'sections':list(rules)})[0]

def ptexts(section,kind):
    return [p.text for p in getattr(section,kind).paragraphs]


@pytest.mark.parametrize('kind',['header','footer'])
def test_unselected_inherited_story_cannot_receive_requested_content(kind):
    d=source();getattr(d.sections[0],kind).paragraphs[0].text='Original'
    with pytest.raises(ValueError,match=r'section_story_scope:.*2 节 default'):do(d,{'index':1,kind:'Owner only'})
    with pytest.raises(ValueError,match=r'section_story_scope:.*3 节 default'):do(d,{'index':2,kind:'Middle only'})


@pytest.mark.parametrize('kind',['header','footer'])
@pytest.mark.parametrize('variant',['first','even','default'])
def test_explicit_part_aliases_not_mistaken_for_independent_content(kind,variant):
    d=source(2);area=getattr(d.sections[0],kind);area.paragraphs[0].text='A'
    second=getattr(d.sections[1],kind);second.is_linked_to_previous=False;second.paragraphs[0].text='B'
    orig=d.sections[0]._sectPr.find(qn('w:'+kind+'Reference'))
    if variant=='default':
        other=d.sections[1]._sectPr.find(qn('w:'+kind+'Reference'));other.set(qn('r:id'),orig.get(qn('r:id')))
    else:
        other=deepcopy(orig);other.set(qn('w:type'),variant);d.sections[0]._sectPr.insert(0,other)
    before=raw(d)
    out,report=apply_layout(before,{'sections':[{'index':1,kind:'Default edit'}]})
    result=Document(BytesIO(out));assert ptexts(result.sections[0],kind)==['A','Default edit']
    if variant=='default':assert ptexts(result.sections[1],kind)==['A']
    else:
        attr=('first_page_' if variant=='first' else 'even_page_')+kind
        assert [p.text for p in getattr(result.sections[0],attr).paragraphs]==['A']
    assert report['section_story_scope']['changed_saved_defaults']==1


def test_page_only_permission_cannot_include_unrequested_owner_text():
    d=source(2)
    with pytest.raises(ValueError,match='section_story_scope'):do(d,{'index':1,'footer':'Do not propagate','page_number':True},
                                                                  {'index':2,'page_number':True})


def test_already_satisfied_rich_inheritance_is_a_true_package_noop():
    d=source();h=d.sections[0].header;h.paragraphs[0].text='Header';h.add_paragraph('Other label')
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),' REF StoredPlot ');h.paragraphs[-1]._p.append(field)
    orig=raw(d);out,report=apply_layout(orig,{'sections':[{'index':2,'header':'Header'}]})
    assert orig==out and report['sections']==[2]
    with pytest.raises(ValueError,match='section_story_scope'):do(d,{'index':3,'header':'Separate title'})


def test_known_distinct_sections_and_all_explicit_are_still_editable():
    d=source()
    for i,s in enumerate(d.sections):
        s.header.is_linked_to_previous=False;s.header.paragraphs[0].text='H'+str(i+1)
    resolved=Document(BytesIO(do(d,{'index':2,'header':'Results\tII'})))
    assert [ptexts(s,'header') for s in resolved.sections]==[['H1'],['H2','Results\tII'],['H3']]
    d=source();d.sections[0].header.paragraphs[0].text='Old'
    revised=Document(BytesIO(do(d,*[{'index':i,'header':'All'} for i in (1,2,3)])))
    assert [ptexts(s,'header') for s in revised.sections]==[['Old','All']]*3
    assert revised.sections[1].header.is_linked_to_previous and revised.sections[2].header.is_linked_to_previous


def test_first_page_number_for_last_section_does_not_materialize_previous_blanks():
    d=source();out=do(d,{'index':3,'page_number':True});ns={'w':qn('w:p')[1:-2]}
    with ZipFile(BytesIO(out)) as z:
        doc=E.fromstring(z.read('word/document.xml'));sects=doc.xpath('//w:sectPr',namespaces=ns)
        assert [len(s.findall(qn('w:footerReference'))) for s in sects]==[0,0,1]
        assert len([n for n in z.namelist() if n.startswith('word/footer') and n.endswith('.xml')])==1


def test_no_delayed_mixed_header_footer_partial_output(tmp_path):
    d=source();d.sections[2].header.is_linked_to_previous=False;src=tmp_path/'paper.docx';d.save(src);before=src.read_bytes()
    spec=tmp_path/'rules.json';spec.write_text(json.dumps({'name':'lab','roles':{},'layout':{'sections':[
        {'index':3,'header':'Valid isolated edit'},{'index':1,'footer':'Would leak'}]}}))
    target=tmp_path/'candidate.docx';r=run_request('按照提供的规范排版 Word 论文正文',sources=[src,spec],destination=target)
    assert r['status']=='failed' and not target.exists() and src.read_bytes()==before


def test_invalid_relationship_identity_fails_closed_but_body_only_layout_need_not_inspect():
    d=source();s=d.sections[0];s.header.paragraphs[0].text='Header';original=s._sectPr.find(qn('w:headerReference'))
    s._sectPr.insert(0,deepcopy(original))
    with pytest.raises(ValueError,match='section_story_scope'):do(d,{'index':1,'header':'Added'})
    assert apply_layout(raw(d),{'sections':[{'index':1,'start':1}]})[1]['sections']==[1]


def test_history_or_wrapped_section_break_cannot_be_guessed():
    d=source(2);d.sections[0]._sectPr.append(OxmlElement('w:sectPrChange'))
    with pytest.raises(ValueError,match='section_story_scope'):do(d,{'index':1,'header':'New'})
    d=source(2);p=d.sections[0]._sectPr.getparent().getparent();outer=OxmlElement('w:sdt');inner=OxmlElement('w:sdtContent')
    p.addprevious(outer);outer.append(inner);inner.append(p)
    with pytest.raises(ValueError,match='section_story_scope'):do(d,{'index':1,'header':'New'})


def test_shared_nonplain_story_is_neither_copied_nor_overwritten():
    d=source(1);s=d.sections[0];s.header.paragraphs[0].text='Confidential'
    f=OxmlElement('w:fldSimple'); f.set(qn('w:instr'),' REF ConfidentialNote ');s.header.paragraphs[0]._p.append(f)
    ref=deepcopy(s._sectPr.find(qn('w:headerReference')));ref.set(qn('w:type'),'first');s._sectPr.insert(0,ref)
    with pytest.raises(ValueError,match='section_story_scope'):do(d,{'index':1,'header':'New regular-only label'})


def test_different_authorized_footers_can_be_independent_of_earlier_new_page_field():
    d=source(2);out=do(d,{'index':1,'footer':'First','page_number':True},{'index':2,'footer':'Second'})
    loaded=Document(BytesIO(out));assert 'First' in ptexts(loaded.sections[0],'footer') and ptexts(loaded.sections[1],'footer')==['Second']
    assert not list(loaded.sections[1].footer._element.iter(qn('w:instrText')))


def test_new_private_story_cannot_reuse_orphan_content_or_its_relationships():
    from zipfile import ZIP_DEFLATED
    d=source(1);s=d.sections[0];s.header.paragraphs[0].text='A';ref=deepcopy(s._sectPr.find(qn('w:headerReference')))
    ref.set(qn('w:type'),'first');s._sectPr.insert(0,ref)
    for orphan in ('word/header2.xml','word/_rels/header2.xml.rels'):
        b=BytesIO(raw(d))
        with ZipFile(b,'a',ZIP_DEFLATED) as z:z.writestr(orphan,'<unrelated/>')
        with pytest.raises(ValueError,match='section_story_scope'):apply_layout(b.getvalue(),{'sections':[{'index':1,'header':'B'}]})


def test_untouched_story_keeps_exact_author_encoding():
    d=source(2);d.sections[0].header.paragraphs[0].text='H1'
    d.sections[1].header.is_linked_to_previous=False;d.sections[1].header.paragraphs[0].text='H2'
    src=BytesIO(raw(d));out=BytesIO()
    with ZipFile(src) as a,ZipFile(out,'w') as b:
        for info in a.infolist():
            payload=a.read(info.filename)
            if info.filename=='word/header1.xml':payload=E.tostring(E.fromstring(payload),encoding='UTF-16',xml_declaration=True)
            b.writestr(info,payload)
    result,_=apply_layout(out.getvalue(),{'sections':[{'index':2,'header':'Add only here'}]})
    with ZipFile(out) as a,ZipFile(BytesIO(result)) as b:
        assert a.read('word/header1.xml')==b.read('word/header1.xml') and a.read('word/header2.xml')!=b.read('word/header2.xml')


def test_many_linked_sections_do_not_repeatedly_rescan_owners(monkeypatch):
    import word_section_stories as stories
    d=source(32);d.sections[0].header.paragraphs[0].text='Old'
    calls=[];inspect=stories._direct
    def counted(*args):
        calls.append(1);return inspect(*args)
    monkeypatch.setattr(stories,'_direct',counted)
    out=do(d,*[{'index':i,'header':'All 32'} for i in range(1,33)])
    assert len(calls)==64  # one initial + one independent saved-package census
    f=Document(BytesIO(out));assert all('All 32' in ptexts(s,'header') for s in f.sections)


def test_independent_table_only_header_keeps_native_contents_and_appends_after():
    from docx.shared import Inches
    d=source(1);h=d.sections[0].header;t=h.add_table(rows=1,cols=1,width=Inches(3))
    t.cell(0,0).text='Native laboratory identifier';p=h.paragraphs[0]._p;p.getparent().remove(p)
    before=raw(d);after,r=apply_layout(before,{'sections':[{'index':1,'header':'Additional label'}]})
    with ZipFile(BytesIO(before)) as a, ZipFile(BytesIO(after)) as b:
        old=E.fromstring(a.read('word/header1.xml'));new=E.fromstring(b.read('word/header1.xml'))
        assert E.tostring(old[0],method='c14n',exclusive=True)==E.tostring(new[0],method='c14n',exclusive=True)
        assert new[0].tag==qn('w:tbl') and new[1].tag==qn('w:p') and [n.text for n in new[1].iter(qn('w:t'))]==['Additional label']
    assert r['section_story_scope']['addressed_kinds']==['header']


def test_inherited_paragraph_mark_deletion_is_not_plain_replaceable_text():
    d=source(2);p=d.sections[0].header.paragraphs[0];p.text='Original'
    mark=OxmlElement('w:rPr');mark.append(OxmlElement('w:del'));p._p.get_or_add_pPr().append(mark)
    with pytest.raises(ValueError,match='section_story_scope'):do(d,{'index':2,'header':'New local heading'})
