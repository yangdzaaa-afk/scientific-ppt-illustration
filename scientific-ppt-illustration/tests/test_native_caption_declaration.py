# SPDX-License-Identifier: MIT
"""A native Caption + matching SEQ is stronger than punctuation, not a writable-artwork selector."""
import json,sys
from pathlib import Path
from hashlib import sha256

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.style import WD_STYLE_TYPE
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from manuscript_semantics import build_index
from manuscript_lint import lint
from scientific_ppt import main
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def node(tag,**attrs):
    e=OxmlElement('w:'+tag)
    for k,v in attrs.items():e.set(qn('w:'+k),str(v))
    return e


def cap(d,prefix='Figure ',code='SEQ Figure',cache='2',suffix=' Signal.',style='Caption',complex_=False):
    p=d.add_paragraph(style=style);first=p.add_run(prefix)
    if not complex_:
        begin=node('fldSimple',instr=code);r=node('r');t=node('t');t.text=cache;r.append(t);begin.append(r);p._p.append(begin)
    else:
        begin=node('fldChar',fldCharType='begin');p.add_run()._r.append(begin)
        for chunk in (code[:2],code[2:]):
            e=node('instrText');e.text=chunk;p.add_run()._r.append(e)
        p.add_run()._r.append(node('fldChar',fldCharType='separate'));p.add_run(cache)
        p.add_run()._r.append(node('fldChar',fldCharType='end'))
    p.add_run(suffix);return p,first,begin


@pytest.mark.parametrize('complex_',[False,True])
@pytest.mark.parametrize('kind,abbr,sep',[('Figure','Fig.',' '),('Table','Table','\t'),('Scheme','Scheme','  '),('Equation','Eq.',' ')])
def test_positive_saved_field_kind_and_existing_caption_references(tmp_path,complex_,kind,abbr,sep):
    d=Document();p,_,_=cap(d,abbr+' S','SEQ '+kind+r' \* ARABIC','2',sep+'Overview; see Figure 7.',complex_=complex_)
    d.add_paragraph('Figure 7. Original punctuation.');d.add_paragraph('See '+kind+' S2.')
    src=tmp_path/'d.docx';d.save(src);r=lint(src);target=[x for x in r['citation_bindings'] if x['label']=='S2']
    assert r['summary']['captions']==2 and len(target)==1 and target[0]['status']=='exact_caption'
    assert target[0]['targets'][0]['declaration_basis']=='saved SEQ + explicit Caption style'
    assert [(x['label'],x['context']) for x in r['citation_bindings']]==[('7','caption'),('S2','body')]
    row=build_index(src)['paragraphs'][0];assert row['role']==kind and row['native_caption']['label']=='S2'


@pytest.mark.parametrize('case',['wrong kind','body style','REF instead','text only','script number','superscript S','hidden style',
    'adjacent digit','subpanel','range','conjunction','wrong restart','unsupported switch','complex inside TOC','deleted','text box style name','no space label'])
def test_never_infer_caption_from_weaker_or_conflicting_evidence(tmp_path,case):
    d=Document()
    if case=='complex inside TOC':
        top=d.add_paragraph();top.add_run()._r.append(node('fldChar',fldCharType='begin'));c=node('instrText');c.text=' TOC ';top.add_run()._r.append(c);top.add_run()._r.append(node('fldChar',fldCharType='separate'))
    if case=='text only':d.add_paragraph('Figure 2 Signal.',style='Caption')
    else:
        sty='Caption'
        if case=='body style':sty='Normal'
        if case=='text box style name':sty=d.styles.add_style('MyCaption',WD_STYLE_TYPE.PARAGRAPH)
        p,head,b=cap(d,'Figure' if case=='no space label' else 'Figure S' if case=='superscript S' else 'Figure ',
            {'wrong kind':'SEQ Table','REF instead':'REF target','wrong restart':r'SEQ Figure \r 5','unsupported switch':r'SEQ Figure \c'}.get(case,'SEQ Figure'),
            suffix={'adjacent digit':'9 Raw','subpanel':'(b) Image','range':' – 4 profiles','conjunction':' and 3 changes'}.get(case,' Signal.'),style=sty)
        if case=='script number':
            pr=node('rPr');pr.append(node('vertAlign',val='superscript'));b[0].insert(0,pr)
        if case=='superscript S':head.font.superscript=True
        if case=='hidden style':d.styles['Caption'].font.hidden=True
        if case=='deleted':
            e=node('del',id=82,author='Other');p._p.insert(p._p.index(b),e);e.append(b)
        if case=='complex inside TOC':d.add_paragraph().add_run()._r.append(node('fldChar',fldCharType='end'))
    src=tmp_path/'d.docx';d.save(src)
    assert not any(r.get('native_caption') for r in build_index(src)['paragraphs'])


def test_native_declaration_is_not_authorization_to_replace_image(tmp_path):
    from word_figure_image import _number
    d=Document();p,_,_=cap(d);src=tmp_path/'doc.docx';d.save(src)
    assert build_index(src)['paragraphs'][0]['native_caption']['label']=='2'
    assert _number(p._p) is None


def test_joint_cli_cites_correct_document_and_excludes_self_citation(tmp_path,capsys):
    a,b=tmp_path/'main.docx',tmp_path/'SI.docx';m,s=Document(),Document()
    cap(m,'Figure ','SEQ Figure','1',' Geometry; (a) Start; (b) End. See Table S3.')
    cap(s,'Table S','SEQ Table','3','\tReplicate values.',complex_=True)
    m.add_paragraph('Compare Figure 1b and Table S3.');s.add_paragraph('See Figure 1 and Table S3.');m.save(a);s.save(b)
    dig=[sha256(p.read_bytes()).hexdigest() for p in (a,b)];full=tmp_path/'audit.json'
    main(['--request','只读核查正文和 SI 的图表交叉引用，检查 REF 域和书签，不修改任何文档。','--source',str(a),'--source',str(b),'--execute','--brief','--audit-json',str(full)])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded';r=json.loads(full.read_bytes())
    assert r['summary']['captions']==r['companion']['summary']['captions']==1
    got=[(x['label'],x['context'],x['status'],x['targets'][0]['document_role']) for x in r['citation_bindings']]
    assert got==[('S3','caption','exact_caption','si'),('1b','body','explicit_panel','main'),('S3','body','exact_caption','si')]
    assert dig==[sha256(p.read_bytes()).hexdigest() for p in (a,b)]

def test_label_only_is_a_declaration_and_duplicate_never_picks_first(tmp_path):
    d=Document();cap(d,suffix='');d.add_paragraph('Figure 2. A different declaration.')
    d.add_paragraph('Observe Figure 2.');f=tmp_path/'duplicate.docx';d.save(f);r=lint(f)
    assert r['summary']['captions']==2 and [v['status'] for v in r['citation_bindings']]==['ambiguous']
    assert len(r['citation_bindings'][0]['targets'])==2
    assert {'duplicate_caption_number','ambiguous_caption_target'}<={e['code'] for e in r['findings']}


def test_saved_label_not_a_field_refresh_or_implicit_replacement(tmp_path):
    d=Document();_,_,f=cap(d);f.set(qn('w:dirty'),'true');f.set(qn('w:fldLock'),'true')
    d.add_paragraph('See Figure 2.');p=tmp_path/'flagged.docx';d.save(p);before=p.read_bytes()
    r=lint(p);assert r['citation_bindings'][0]['targets'][0]['declaration_basis']=='saved SEQ + explicit Caption style'
    assert p.read_bytes()==before

def test_two_sequence_fields_do_not_make_one_confirmed_number(tmp_path):
    d=Document();p,_,_=cap(d)
    f=node('fldSimple',instr='SEQ Table');r=node('r');v=node('t');v.text='3';r.append(v);f.append(r);p._p.append(f)
    path=tmp_path/'combined.docx';d.save(path)
    assert 'native_caption' not in build_index(path)['paragraphs'][0]
