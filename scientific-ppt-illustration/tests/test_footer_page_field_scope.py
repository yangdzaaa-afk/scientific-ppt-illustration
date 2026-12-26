# SPDX-License-Identifier: MIT
"""A conditional's PAGE operand is not an independent page-number field."""
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from word_page_fields import has_standalone_page
from scientific_ppt import run_request

def tag(t,**attrs):
    n=OxmlElement('w:'+t)
    for k,v in attrs.items():n.set(qn('w:'+k),v)
    return n
def item(p,t,v=None,**a):
    r=tag('r');n=tag(t,**a);n.text=v;r.append(n);p.append(r);return n
def mark(p,k):return item(p,'fldChar',fldCharType=k)
def code(p,c):return item(p,'instrText',c)
def simple(p,c):
    s=tag('fldSimple',instr=c);item(s,'t','1');p.append(s);return s
def complex_(p,parts,result=(),*,sep=True):
    mark(p,'begin')
    for part in parts:
        if isinstance(part,str):code(p,part)
        else:part(p)
    if sep:
        mark(p,'separate')
        for part in result:
            if isinstance(part,str):item(p,'t',part)
            else:part(p)
    mark(p,'end')
def story():
    s=tag('ftr');p=tag('p');s.append(p);return s,p

@pytest.mark.parametrize('build',[lambda p:simple(p,' PAGE '),lambda p:complex_(p,['  P','A','G','E']),
                                 lambda p:complex_(p,[' Page ','\\* Arabic'],sep=False)])
def test_known_simple_split_or_uncached_field(build):
    f,p=story();build(p);assert has_standalone_page(f)

@pytest.mark.parametrize('kind',['simple','complex','deep-result-in-operand','inner-operand-in-result'])
def test_nested_calculation_not_display(kind):
    f,p=story();page=(lambda q:simple(q,' PAGE ')) if kind=='simple' else (lambda q:complex_(q,[' PAGE ']))
    if kind=='deep-result-in-operand':
        complex_(p,[' IF ',lambda q:complex_(q,[' REF lab '],[page]),' = 2 "A" "B" '],['A'])
    elif kind=='inner-operand-in-result':
        complex_(p,[' QUOTE data '],[lambda q:complex_(q,[' = ',page],['1'])])
    else:complex_(p,[' IF ',page,' > 0 "Chapter" "Other" '],['Chapter'])
    assert not has_standalone_page(f)
    simple(p,' PAGE ');assert has_standalone_page(f)

@pytest.mark.parametrize('name',['PAGEREF PAGE \\h','NUMPAGES','SECTIONPAGES','PAGE_NUM','PAGE1','ADDIN MyTool PAGE'])
def test_other_codes_and_operands(name):
    f,p=story();simple(p,name);complex_(p,[name]);assert not has_standalone_page(f)

@pytest.mark.parametrize('kind',['ins','del','moveFrom','moveTo','result','simple-cache','textbox','fallback','placeholder'])
def test_unverified_result_or_story(kind):
    f,p=story()
    if kind=='result':complex_(p,[' IF 1 = 1 "A" "B" '],[lambda q:simple(q,'PAGE')])
    elif kind=='simple-cache':simple(simple(p,' REF myReference '),'PAGE')
    elif kind=='textbox':
        b=tag('txbxContent');q=tag('p');b.append(q);p.append(b);simple(q,'PAGE')
    elif kind=='fallback':
        mc='{http://schemas.openxmlformats.org/markup-compatibility/2006}';a=E.SubElement(p,mc+'AlternateContent')
        simple(E.SubElement(a,mc+'Fallback'),'PAGE')
    elif kind=='placeholder':
        s=tag('sdt');pr=tag('sdtPr');pr.append(tag('showingPlcHdr'));s.append(pr);c=tag('sdtContent');s.append(c);p.append(s);simple(c,'PAGE')
    else:
        r=tag(kind,id='18',author='Reviewer');p.append(r);complex_(r,[' PAGE '])
    with pytest.raises(ValueError,match='page_field_scope'):has_standalone_page(f)
    simple(p,'PAGE');assert has_standalone_page(f)

@pytest.mark.parametrize('kind',['dangling-end','open','double-separator','cross-revision','simple-cut','split-operator'])
def test_bad_boundaries_do_not_authorize_mutation(kind):
    f,p=story()
    if kind=='dangling-end':mark(p,'end')
    elif kind=='open':mark(p,'begin');code(p,'IF')
    elif kind=='double-separator':
        mark(p,'begin');code(p,'REF A');mark(p,'separate');mark(p,'separate');mark(p,'end')
    elif kind=='cross-revision':
        mark(p,'begin');r=tag('ins');p.append(r);mark(r,'end')
    elif kind=='simple-cut':
        outer=simple(p,'IF 1');mark(outer,'begin');code(outer,'PAGE');mark(p,'end')
    else:complex_(p,['PA',lambda q:simple(q,'REF name'),'GE'],['1'])
    with pytest.raises(ValueError,match='page_field_scope'):has_standalone_page(f)

def test_content_control_table_and_unrelated_revision():
    f,p=story();r=tag('ins');item(r,'t','Author note');p.append(r);assert not has_standalone_page(f)
    s=tag('sdt');c=tag('sdtContent');s.append(c);p.append(s);simple(c,'PAGE');assert has_standalone_page(f)
    f,_=story();tb=tag('tbl');tr=tag('tr');tc=tag('tc');p=tag('p');tc.append(p);tr.append(tc);tb.append(tr);f.append(tb)
    complex_(p,[' PAGE ']);assert has_standalone_page(f)

def test_unified_entry_keeps_if_and_adds_one_page(tmp_path):
    d=Document();d.add_paragraph('Observations.');p=d.sections[0].footer.paragraphs[0]._p
    complex_(p,[' IF ',lambda q:complex_(q,[' PA','GE '],['1']),' > 0 "Chapter" "Other" '],['Chapter'])
    src=tmp_path/'s.docx';d.save(src);orig=src.read_bytes();spec=tmp_path/'rule.json'
    spec.write_text(json.dumps({'name':'explicit','roles':{},'layout':{'sections':[{'index':1,'page_number':True}]}}))
    out=tmp_path/'out.docx';q='修改 Word 原生样式并设置页码'
    assert run_request(q,sources=[src,spec],destination=out)['status']=='succeeded' and src.read_bytes()==orig
    def root(path):
        with ZipFile(path) as z:return E.fromstring(z.read('word/footer1.xml'))
    a,b=root(src),root(out);ns={'w':qn('w:t')[1:-2]};assert len(b)==len(a)+1
    assert E.tostring(a[0],method='c14n',exclusive=True)==E.tostring(b[0],method='c14n',exclusive=True)
    assert b[-1].xpath('./w:r/w:instrText/text()',namespaces=ns)==[' PAGE ']
    again=tmp_path/'again.docx';assert run_request(q,sources=[out,spec],destination=again)['status']=='succeeded'
    assert again.read_bytes()==out.read_bytes()


def test_split_field_across_paragraphs_not_rebuilt_and_plain_revision_not_an_operator():
    f,p=story();r=tag('del');p.append(r);complex_(r,[' REF Reference9 '],['PAGE'])
    mark(p,'begin');code(p,'P');q=tag('p');f.append(q);code(q,'AGE');mark(q,'separate');item(q,'t','v');mark(q,'end')
    assert has_standalone_page(f)


def test_disabled_placeholder_is_an_ordinary_saved_content_control():
    f,p=story();s=tag('sdt');pr=tag('sdtPr');pr.append(tag('showingPlcHdr',val='0'));s.append(pr);c=tag('sdtContent');s.append(c);p.append(s)
    simple(c,'PAGE');assert has_standalone_page(f)


def test_non_field_digits_and_operand_in_wholly_revised_conditional_do_not_become_page():
    f,p=story();item(p,'t','PAGE 8');r=tag('ins',id='76',author='Collaborator');p.append(r)
    complex_(r,[' IF ',lambda x:simple(x,'PAGE'),' > 0 "Label" "" '],['Label'])
    assert not has_standalone_page(f)


def test_never_join_instruction_name_through_doubly_wrapped_optional_code():
    f,p=story();mark(p,'begin');code(p,'PA')
    change=tag('ins');p.append(change);t=tag('sdt');change.append(t);pr=tag('sdtPr');pr.append(tag('showingPlcHdr'));t.append(pr)
    content=tag('sdtContent');t.append(content);code(content,'SSED_');code(p,'GE');mark(p,'end')
    with pytest.raises(ValueError,match='page_field_scope'):has_standalone_page(f)
