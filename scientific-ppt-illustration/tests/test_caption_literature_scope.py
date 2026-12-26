# SPDX-License-Identifier: MIT
"""A bibliography target or citation manager cache cannot prove a local figure identity."""
import json
from pathlib import Path
import sys
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from manuscript_lint import lint
from manuscript_semantics import build_index
from scientific_ppt import main


def el(tag,**attrs):
    n=OxmlElement('w:'+tag)
    for k,v in attrs.items():n.set(qn('w:'+k),v)
    return n


def run(s,what='t'):
    r=el('r');t=el(what);t.text=s;r.append(t);return r


def simple(p,code,text):
    f=el('fldSimple',instr=code);f.append(run(text));p._p.append(f);return f


def mark(p,typ):
    r=el('r');r.append(el('fldChar',fldCharType=typ));p._p.append(r)


def review(d,path):
    d.save(path);before=path.read_bytes();result=lint(path);assert before==path.read_bytes();return result


@pytest.mark.parametrize('code', ['ADDIN ZOTERO_ITEM CSL_CITATION {}','ADDIN EN.CITE','ADDIN EN.CITE.DATA',
                                  'ADDIN CSL_CITATION {}','ADDIN CSL_BIBLIOGRAPHY','ADDIN EN.REFLIST',
                                  ' BIBLIOGRAPHY \\l 1033','CITATION Grey2022'])
def test_never_splice_or_credit_cache_do_preserve_both_authored_sides(tmp_path,code):
    d=Document();p=d.add_paragraph('See Figure 1, compare ');simple(p,code,'Figure S9; Table 8')
    p.add_run('; check Table 2.');p=d.add_paragraph('Figure ');simple(p,code,'3');p.add_run('.')
    p=d.add_paragraph('Figure 1');simple(p,code,'0');p.add_run('.')
    p=d.add_paragraph('Fi');simple(p,code,'');p.add_run('gure 4.')
    d.add_paragraph('Figure 1. Result.');d.add_paragraph('Table 2. Data.')
    r=review(d,tmp_path/'m.docx')
    assert [(v['kind'],v['label'],v['status']) for v in r['citation_bindings']]==[
        ('Figure','1','exact_caption'),('Table','2','exact_caption')]
    assert len(r['citation_bindings'])==2 and r['excluded_literature_evidence']['paragraphs_with_managed_result_boundaries']==4
    assert not any(f['code'] in {'missing_caption','unreferenced_caption'} for f in r['findings'])


def test_managed_title_cannot_provide_an_enumerated_panel_or_hide_following_caption_citation(tmp_path):
    d=Document();d.add_paragraph('See Fig. 5a and Fig. 5d.')
    p=d.add_paragraph('Figure 5. (a) Real. ');simple(p,'ADDIN ZOTERO_ITEM CSL_CITATION {}','; (d) Internal field title.')
    p.add_run(' See Figure S9.')
    r=review(d,tmp_path/'d.docx')
    assert [(i['label'],i['status']) for i in r['citation_bindings']]==[('5a','explicit_panel'),('5d','parent_only_unverified'),('S9','missing')]
    assert r['citation_bindings'][-1]['context']=='caption' and any(f['code']=='panel_not_declared' for f in r['findings'])


def test_nested_split_complex_bibliography_spans_paragraphs_real_text_survives(tmp_path):
    d=Document();p=d.add_paragraph('Compare Figure 1. ');mark(p,'begin')
    for text in ['A','DDIN ZO','TERO_BIBL CSL_BIBLIOGRAPHY {} ']:
        p._p.append(run(text,'instrText'))
    mark(p,'separate');p.add_run('Foreign Fig. S77.');p=d.add_paragraph('Table S5. Foreign title.')
    simple(p,'REF Grey','2');p=d.add_paragraph('Foreign Fig. S8.');mark(p,'end');p.add_run(' Now see Table S5.')
    d.add_paragraph('Figure 1. Actual.')
    r=review(d,tmp_path/'long.docx')
    assert [(v['kind'],v['label'],v['status']) for v in r['citation_bindings']]==[('Figure','1','exact_caption'),('Table','S5','missing')]
    assert r['summary']['captions']==1 and r['excluded_literature_evidence']['paragraphs_with_managed_result_boundaries']==3


def test_unclosed_managed_field_marks_unknown_instead_of_certifying_absence(tmp_path):
    d=Document();d.add_paragraph('Check Figure 7 and Figure 1.');d.add_paragraph('Figure 1. Actual.')
    p=d.add_paragraph();mark(p,'begin');p._p.append(run(' ADDIN ZOTERO_BIBL ','instrText'));mark(p,'separate');p.add_run('See Fig. 1.')
    d.add_paragraph('Figure 7. Could be saved bibliography text.')
    r=review(d,tmp_path/'broken.docx');codes={v['code'] for v in r['findings']}
    assert [v['status'] for v in r['citation_bindings']]==['unverified_caption_scope','unverified_caption_scope']
    assert len(r['citation_bindings'][1]['targets'])==1  # known target retained, no claim it is unique
    assert {'caption_target_scope_unverified','citation_field_scope_unverified'}<=codes
    assert not {'missing_caption','unreferenced_caption'} & codes


@pytest.mark.parametrize('code',['ADDIN MyCaptionHelper','ADDIN ZOTERO_ITEM.BACKUP','REF number','SEQ Figure'])
def test_local_fields_unknown_plugins_and_literal_prose_are_not_silenced(tmp_path,code):
    d=Document();p=d.add_paragraph('See ');simple(p,code,'Figure 9');p.add_run('.')
    p=d.add_paragraph('An author mentioned the string ADDIN ZOTERO_ITEM near Figure 8.')
    r=review(d,tmp_path/'normal.docx');assert [v['label'] for v in r['citation_bindings']]==['9','8']
    assert 'excluded_literature_evidence' not in r


def test_explicit_bibliography_style_does_not_trigger_caption_typography_or_hide_following_section(tmp_path):
    d=Document();d.styles.add_style('Bibliography',WD_STYLE_TYPE.PARAGRAPH)
    d.add_paragraph('References',style='Heading 1')
    d.add_paragraph('Figure S5. An earlier paper.',style='Bibliography')
    d.add_paragraph('[1] Doe. Figure S6 in another work. 2020.')
    d.add_paragraph('Additional Results',style='Heading 1')
    d.add_paragraph('See Figure S7.');path=tmp_path/'m.docx';r=review(d,path);idx=build_index(path)
    assert idx['paragraphs'][1]['role']=='reference_item' and idx['paragraphs'][1]['text'].startswith('Figure S5.')
    assert [b['label'] for b in r['citation_bindings']]==['S7'] and r['summary']['captions']==0


def test_actual_journal_cli_does_not_certify_missing_si_target_from_foreign_title(tmp_path,capsys):
    d=Document();d.add_paragraph('Check Table S9 and Figure S1.');d.save(tmp_path/'main.docx')
    s=Document();p=s.add_paragraph();simple(p,'ADDIN EN.REFLIST','Table S9. A foreign study.');s.add_paragraph('Figure S1. A real result.');s.save(tmp_path/'si.docx')
    before={p:p.read_bytes() for p in tmp_path.iterdir()};out=tmp_path/'audit.json'
    main(['--request','按 JACS 的投稿要求检查正文和 SI','--source',str(tmp_path/'main.docx'),'--source',str(tmp_path/'si.docx'),'--execute','--brief','--audit-json',str(out)])
    brief=json.loads(capsys.readouterr().out);assert brief['status']=='succeeded'
    report=json.loads(out.read_bytes());assert [(i['label'],i['status']) for i in report['citation_bindings']]==[('S9','missing'),('S1','exact_caption')]
    assert report['companion']['summary']['captions']==1 and all(p.read_bytes()==x for p,x in before.items())


def test_front_field_only_does_not_open_caption_provenance_index(tmp_path,monkeypatch):
    import caption_source_scope
    d=Document();d.add_heading('Named title',0);p=d.add_paragraph();simple(p,'ADDIN ZOTERO_ITEM CSL_CITATION {}','Figure 9')
    src=tmp_path/'a.docx';d.save(src)
    def fail(*args,**kwargs):raise AssertionError('unrequested figure-reference check')
    monkeypatch.setattr(caption_source_scope,'managed_nodes',fail)
    result=build_index(src,front_fields=('title',))
    assert result['front_matter']['title']==['Named title']


def test_separate_story_and_deleted_field_do_not_mask_authored_body(tmp_path):
    d=Document();p=d.add_paragraph('See Figure 1. ');removed=el('del',id='8',author='Reviewer')
    start=el('r');start.append(el('fldChar',fldCharType='begin'));removed.append(start);removed.append(run(' ADDIN EN.REFLIST ','instrText'))
    sep=el('r');sep.append(el('fldChar',fldCharType='separate'));removed.append(sep);p._p.append(removed)
    d.add_paragraph('Figure 1. Real.');r=review(d,tmp_path/'del.docx')
    assert [(x['label'],x['status']) for x in r['citation_bindings']]==[('1','exact_caption')]
    assert not any(x['code']=='citation_field_scope_unverified' for x in r['findings'])
