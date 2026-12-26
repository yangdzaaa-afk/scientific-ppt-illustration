# SPDX-License-Identifier: MIT
"""Directory fields are generated locators, never evidence that the figure exists."""
from pathlib import Path
import json,sys
from docx import Document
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


def run(tag,text=None,**attrs):
    n=el('r');t=el(tag,**attrs);t.text=text;n.append(t);return n


def mark(p,k):
    p._p.append(run('fldChar',fldCharType=k))


def simple(p,code,s):
    n=el('fldSimple',instr=code);n.append(run('t',s));p._p.append(n);return n


@pytest.mark.parametrize('code',[r'TOC \c "Figure" \h',r'toc \a Table',r'TOC \o "1-3"',r'TOC\f a',' TOC '])
def test_saved_directories_never_supply_authored_labels_panels_or_units(tmp_path,code):
    d=Document();p=d.add_paragraph('Figure 2. (a) Original; ');simple(p,code,'(d) Cached title with 50nm.')
    d.add_paragraph('See Fig. 2d and Fig. 2a.');p=d.add_paragraph('Fig. ');simple(p,code,'7');p.add_run('.')
    p=d.add_paragraph();simple(p,code,'Figure S4. Earlier result.')
    path=tmp_path/'m.docx';d.save(path);data=path.read_bytes();r=lint(path);idx=build_index(path)
    assert [(v['label'],v['status']) for v in r['citation_bindings']]==[('2d','parent_only_unverified'),('2a','explicit_panel')]
    assert r['summary']['captions']==1 and r['excluded_directory_evidence']['paragraphs_with_directory_result_boundaries']==3
    assert 'excluded_literature_evidence' not in r
    assert idx['paragraphs'][-1]['text']=='Figure S4. Earlier result.' and idx['paragraphs'][-1]['role']=='directory_cache'
    assert not any(v['code']=='unit_spacing' for v in r['findings']) and path.read_bytes()==data


def test_split_cross_paragraph_field_nested_hyperlink_and_literal_text_after_end(tmp_path):
    d=Document();p=d.add_paragraph('Compare Figure 1. ');mark(p,'begin')
    for s in [' T','O','C ',r'\c Table']:p._p.append(run('instrText',s))
    mark(p,'separate');p.add_run('Table S9. Cached entry.');q=d.add_paragraph()
    h=el('hyperlink',anchor='Bookmark');h.append(run('t','Figure S1. Another cached heading.'));q._p.append(h)
    simple(q,' PAGEREF Bookmark ','5');z=d.add_paragraph();mark(z,'end');z.add_run(' See Table S9.')
    d.add_paragraph('Figure 1. Real.');x=tmp_path/'d.docx';d.save(x);r=lint(x)
    assert [(v['kind'],v['label'],v['status']) for v in r['citation_bindings']]==[('Figure','1','exact_caption'),('Table','S9','missing')]
    assert r['summary']['captions']==1


def test_independent_field_categories_can_overlap_without_splicing_or_double_scanning(tmp_path,monkeypatch):
    import manuscript_objects
    from caption_source_scope import managed_nodes,local_object_text
    d=Document();p=d.add_paragraph('Check Figure 1; ');n=simple(p,'TOC','external Table 20; ')
    x=el('fldSimple',instr='ADDIN ZOTERO_ITEM CSL_CITATION {}');x.append(run('t','Figure 14'));n.append(x)
    p.add_run('; see Fig. S2.');d.add_paragraph('Figure 1. One.');d.add_paragraph('Figure S2. Two.')
    old=manuscript_objects._structure;calls=[]
    def wrapped(*a,**kw):calls.append(1);return old(*a,**kw)
    monkeypatch.setattr(manuscript_objects,'_structure',wrapped)
    masks,_=managed_nodes(d.element);assert len(calls)==1 and len(set(masks.values()))>=2
    f=tmp_path/'d.docx';d.save(f);r=lint(f);idx=build_index(f);row=idx['paragraphs'][0]
    local=local_object_text(row);assert 'Figure 14' not in local and 'Table 20' not in local
    assert 'managed_citation_ranges' in row and 'directory_result_ranges' in row
    assert r['excluded_literature_evidence']['paragraphs_with_managed_result_boundaries']==1
    assert r['excluded_directory_evidence']['paragraphs_with_directory_result_boundaries']==1
    assert [(v['label'],v['status']) for v in r['citation_bindings']]==[('1','exact_caption'),('S2','exact_caption')]


def test_raw_mentions_unknown_fields_and_deleted_directory_do_not_hide_author_claims(tmp_path):
    d=Document();p=d.add_paragraph('The string TOC is mentioned; see ');simple(p,'TOCCOPY','Figure 8');p.add_run('.')
    q=d.add_paragraph('See Figure ');simple(q,'REF Token','2');q.add_run('.')
    p=d.add_paragraph();removed=el('del',id='12',author='Other')
    for n in (run('fldChar',fldCharType='begin'),run('instrText',r'TOC \c Figure'),run('fldChar',fldCharType='separate')):removed.append(n)
    p._p.append(removed);d.add_paragraph('Figure 2. Real.')
    x=tmp_path/'m.docx';d.save(x);r=lint(x)
    assert [(v['label'],v['status']) for v in r['citation_bindings']]==[('8','missing'),('2','exact_caption')]
    assert 'excluded_directory_evidence' not in r


@pytest.mark.parametrize('unclosed',[False,True])
def test_uncertain_boundary_or_dynamic_operator_is_not_a_certified_directory_or_caption(tmp_path,unclosed):
    d=Document();d.add_paragraph('See Figure 2 and Figure 1.');d.add_paragraph('Figure 1. Real.');d.add_paragraph('Figure 3. Also real.')
    p=d.add_paragraph();mark(p,'begin')
    p._p.append(run('instrText','TOC ' if unclosed else 'T'))
    if not unclosed:simple(p,'REF Dynamic','none');p._p.append(run('instrText','OC '))
    mark(p,'separate');p.add_run('Figure 2. Potential cached entry.')
    if not unclosed:mark(p,'end')
    f=tmp_path/'m.docx';d.save(f);r=lint(f);codes={s['code'] for s in r['findings']}
    assert {v['status'] for v in r['citation_bindings']}=={'unverified_caption_scope'}
    assert len(r['citation_bindings'][1]['targets'])==1
    assert {'directory_field_scope_unverified','caption_target_scope_unverified'}<=codes
    assert not {'missing_caption','caption_number_gap','unreferenced_caption'}&codes


def test_joint_unified_cli_reports_stale_directory_entry_without_losing_real_si_caption(tmp_path,capsys):
    d=Document();d.add_paragraph('See Figures S7 and S1.');a=tmp_path/'main.docx';d.save(a)
    s=Document();simple(s.add_paragraph(),r'TOC \c Figure','Figure S7. Former label.')
    s.add_paragraph('Figure S1. Actual sample.',style='Caption');b=tmp_path/'SI.docx';s.save(b);before=[p.read_bytes() for p in (a,b)]
    dst=tmp_path/'audit.json';main(['--request','按 JACS 的投稿要求检查正文和 SI','--source',str(a),'--source',str(b),'--execute','--brief','--audit-json',str(dst)])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded';r=json.loads(dst.read_bytes())
    assert [(v['label'],v['status']) for v in r['citation_bindings']]==[('S7','missing'),('S1','exact_caption')]
    assert r['companion']['summary']['captions']==1 and [p.read_bytes() for p in (a,b)]==before


def test_pure_directory_role_cannot_consume_separate_literature_or_literal_object_character(tmp_path):
    d=Document();p=d.add_paragraph();simple(p,'TOC','Figure S4. Archived.')
    simple(p,'ADDIN ZOTERO_ITEM CSL_CITATION {}','[Previous paper]')
    q=d.add_paragraph('\ufffc');simple(q,'TOC','Table S9. Archived.')
    x=tmp_path/'m.docx';d.save(x);idx=build_index(x)
    assert all(row['role']!='directory_cache' for row in idx['paragraphs'])
    assert lint(x)['summary']['captions']==0


def test_earlier_complete_directory_retains_its_provenance_when_followed_by_an_unclosed_field(tmp_path):
    d=Document();simple(d.add_paragraph(),'TOC','Figure S1. First stored entry.')
    p=d.add_paragraph();mark(p,'begin');p._p.append(run('instrText','TOC'));mark(p,'separate')
    d.add_paragraph('Figure S2. Could be a directory line.');path=tmp_path/'m.docx';d.save(path)
    rows=build_index(path)['paragraphs']
    assert rows[0]['role']==rows[-1]['role']=='directory_cache'
    assert rows[0]['confidence']==1.0 and rows[-1]['confidence']==0.0
