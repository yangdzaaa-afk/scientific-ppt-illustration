# SPDX-License-Identifier: MIT
"""A numeric REF with a typed panel letter can point to another separately captioned panel."""
import json
from hashlib import sha256
from pathlib import Path
import sys

import pytest
from docx import Document
from docx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import main
from word_ref_audit import inspect_local_refs
from test_joint_word_native_refs import elt, inline

READ = '按 JACS Communication 投稿要求只读核查正文和 SI 的图表交叉引用，检查 REF 域和书签，不修改任何文档。'

def sources(si=False,correct=False,kind='Figure',target='b. Surface B.',citation='a.',style='Caption',
            field=r'REF faceB \h',cache=None,mark=None):
    n,pfx=('2','S') if si else ('3','')
    d=Document();d.add_heading('Supporting Information' if si else 'Surface maps',0)
    for i,(key,suf) in enumerate((('faceA','a. Surface A.'),('faceB',target)),1):
        p=d.add_paragraph(kind+' '+pfx,style=style)
        p._p.append(elt('bookmarkStart',id=i,name=key))
        inline(p,'SEQ '+kind+(r' \r '+n if i==1 else r' \c'),n,(i==2)!=si)
        p._p.append(elt('bookmarkEnd',id=i))
        if i==2 and mark=='target-break':p.add_run().add_break()
        run=p.add_run(suf[:1])
        if i==2 and mark=='target-raised':run.font.superscript=True
        p.add_run(suf[1:])
        if i==2 and mark=='dirty':
            node=next(x for x in p._p.iter() if x.tag==qn('w:fldSimple') or
                      x.tag==qn('w:fldChar') and x.get(qn('w:fldCharType'))=='begin')
            node.set(qn('w:dirty'),'true')
    p=d.add_paragraph() if si else d.add_table(rows=1,cols=1).cell(0,0).paragraphs[0]
    p.add_run('See '+('Table' if mark=='kind' else kind)+' '+('S' if mark=='series' else pfx))
    inline(p,'REF faceA' if correct else field,n if cache is None else cache,not si)
    if mark=='citation-tab':p.add_run().add_tab()
    if mark=='inline-boundary':
        # A new native field immediately follows a lone "a"; no proven token boundary.
        p.add_run('a');inline(p,'AUTHOR','b.');return d
    run=p.add_run(citation[:1])
    if mark=='citation-raised':run.font.subscript=True
    p.add_run(citation[1:])
    return d

@pytest.mark.parametrize('si',[False,True])
@pytest.mark.parametrize('kind',['Figure','Scheme'])
def test_stored_panel_versus_local_caption(si,kind):
    row,=inspect_local_refs(sources(si,kind=kind)._element)['fields']
    n='S2' if si else '3'
    assert (row['status'],row['literal_label'],row['target_label'],row['cache_text_matches'])==(
        'caption_panel_mismatch',n+'a',n+'b',True)
    good,=inspect_local_refs(sources(si,correct=True,kind=kind)._element)['fields']
    assert good['status']=='saved_text_matches'

@pytest.mark.parametrize('settings',[
    {'target':'. (a) First; (b) second.'}, {'target':'b through d.'}, {'target':'b,c. Joint caption.'},
    {'target':'bcd. Not one letter.'}, {'citation':'a,b.'}, {'citation':'a–c.'},
    {'citation':'(a).'}, {'citation':'alpha.'}, {'style':'Normal'}, {'mark':'target-break'},
    {'mark':'citation-tab'}, {'mark':'citation-raised'}, {'mark':'target-raised'}, {'mark':'inline-boundary'},
    {'kind':'Table'}, {'citation':'B.'}])
def test_no_panel_error_for_unproved_boundaries_or_matched_label(settings):
    row,=inspect_local_refs(sources(**settings)._element)['fields']
    assert row['status']=='saved_text_matches' and 'target_label' not in row

@pytest.mark.parametrize('settings,status',[
    ({'cache':'9'},'stale_cache'),({'field':'PAGEREF faceB'},'local_target_cache_unverified'),
    ({'field':r'REF faceB \p'},'local_target_cache_unverified'),
    ({'mark':'kind'},'caption_kind_mismatch'),({'mark':'series'},'caption_series_mismatch')])
def test_existing_field_semantics_take_precedence(settings,status):
    row,=inspect_local_refs(sources(**settings)._element)['fields']
    assert row['status']==status

def test_changed_binding_retains_independent_dirty_target_warning():
    row,=inspect_local_refs(sources(mark='dirty')._element)['fields']
    assert row['status']=='caption_panel_mismatch'
    assert row['cache_review']['dirty_at']==['bookmarked_sequence']

@pytest.mark.parametrize('q,roles',[(READ,{'main','si'}),
    ('按 JACS Communication 投稿要求检查正文和 SI 的图注，另核查 SI 的原生 Word REF 域，不修改原稿。',{'si'})])
def test_public_joint_cli_on_tables_and_si_keeps_targets_local(tmp_path,capsys,q,roles):
    ps=[tmp_path/'paper.docx',tmp_path/'support.docx']
    for i,p in enumerate(ps):sources(bool(i)).save(p)
    before=[p.read_bytes() for p in ps]; full=tmp_path/'audit.json'
    main(['--request',q,'--source',str(ps[0]),'--source',str(ps[1]),'--execute','--brief','--audit-json',str(full)])
    short=json.loads(capsys.readouterr().out);assert short['status']=='succeeded'
    r=json.loads(full.read_text())
    for role,part,want,other,raw in [('main',r,'3a','3b',before[0]),('si',r['companion'],'S2a','S2b',before[1])]:
        assert part['source_sha256']==sha256(raw).hexdigest()
        bind,=part['citation_bindings'];assert bind['label']==want and bind['status']=='exact_caption'
        if role in roles:
            row,=part['native_word_references']['fields']
            assert row['literal_label']==want and row['target_label']==other
            f,=[v for v in part['findings'] if v['code']=='word_ref_caption_panel_mismatch']
            assert f['document_role']==role and f['paragraph']==row['paragraph'] and f['severity']=='warning'
        else:assert 'native_word_references' not in part
    assert [p.read_bytes() for p in ps]==before

def test_native_briefing_reference_mismatch_bucket_includes_local_panel(tmp_path):
    from test_word_xanes_report import Q, fixture
    from scientific_ppt import run_request
    from pptx import Presentation
    files=fixture(tmp_path)
    sources().save(files[0]);sources(True,correct=True).save(files[1])
    old=[sha256(p.read_bytes()).hexdigest() for p in files]
    out=tmp_path/'brief';assert run_request(Q,sources=files,destination=out)['status']=='succeeded'
    t=next(s.table for s in Presentation(out/'briefing.pptx').slides[0].shapes if s.name=='Reference counts')
    assert [t.cell(i,1).text for i in (1,2)]==['1','0']
    assert [sha256(p.read_bytes()).hexdigest() for p in files]==old
