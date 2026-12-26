# SPDX-License-Identifier: MIT
"""A matching REF cache need not identify the same numbered object series."""
from pathlib import Path
import sys
from docx import Document
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from test_joint_word_native_refs import elt,inline,call
from word_ref_audit import inspect_local_refs

def caption(d,kind,key,number,supp,inside,complex_,lead=None):
    p=d.add_paragraph(style='Caption');p.add_run(lead if lead is not None else kind+' ')
    if supp and not inside:p.add_run('S')
    p._p.append(elt('bookmarkStart',name=key,id=number))
    if supp and inside:p.add_run('S')
    inline(p,f'SEQ {kind} \\r {number}',str(number),complex_)
    p._p.append(elt('bookmarkEnd',id=number));p.add_run('. Declared caption.')

def probe(supp,inside,shown,field='REF target',kind='Table',lead=None,guard=None):
    d=Document();caption(d,kind,'target',4,supp,inside,True,lead)
    p=d.add_paragraph("Compare ");p.add_run(kind+" ");s=p.add_run("S" if shown else "")
    if guard=='raised_s':s.font.superscript=True
    if guard=='raised_target':next(r for r in d.paragraphs[0].runs if r.text=='S').font.superscript=True
    if guard=='break':s.add_break()
    if guard=='word_alias':p.clear();p.add_run("Compare Supplementary ");p.add_run(kind+" ")
    if guard=='plural':p.clear();p.add_run(kind+"s")
    cache="S4" if inside and supp else "4";inline(p,field,cache)
    if guard=='raised_cache':
        t=next(n for n in p._p.iter(elt('t').tag) if n.text==cache)
        pr=elt('rPr');pr.append(elt('vertAlign',val='superscript'));t.getparent().insert(0,pr)
    if guard=='removed_ref':
        last=p._p[-1];h=elt('del',id=7,author="Reviewer");p._p.append(h);h.append(last)
    return inspect_local_refs(d._element)

@pytest.mark.parametrize('complex_',[True,False])
def test_main_si_can_mask_reciprocal_wrong_series(tmp_path,complex_):
    main,si=Document(),Document()
    caption(main,'Figure','shared',1,False,False,complex_)
    caption(si,'Figure','shared',1,True,True,not complex_)
    caption(main,'Table','t',2,False,False,not complex_)
    caption(si,'Table','t',2,True,False,complex_)
    inline(main.add_paragraph('See Figure S'),r'REF shared \h','1',not complex_)
    inline(si.add_paragraph('See Table '),'REF t','2',not complex_)
    r=call(tmp_path,main,si)
    for doc,role,other,kind,shown,target in [(r,'main','si','Figure','S1','1'),(r['companion'],'si','main','Table','2','S2')]:
        text=doc['citation_bindings'][0];assert text['status']=='exact_caption' and text['targets'][0]['document_role']==other
        row=doc['native_word_references']['fields'][0]
        assert (row['status'],row['cache_text_matches'],row['literal_kind'],row['literal_label'],row['target_label'])==('caption_series_mismatch',True,kind,shown,target)
        f=next(f for f in doc['findings'] if f['code']=='word_ref_caption_series_mismatch')
        assert f['severity']=='warning' and f['document_role']==role

@pytest.mark.parametrize('supp,inside,shown,expected',[(False,False,False,None),(False,False,True,('S4','4')),(True,False,False,('4','S4')),(True,False,True,None),(True,True,False,None),(True,True,True,('SS4','S4'))])
@pytest.mark.parametrize('kind',['Figure','Scheme','Equation'])
def test_compare_complete_visible_label_not_only_bookmark(supp,inside,shown,expected,kind):
    row=probe(supp,inside,shown,kind=kind)['fields'][0]
    if expected is None:assert row['status']=='saved_text_matches'
    else:assert (row['literal_label'],row['target_label'])==expected and row['status']=='caption_series_mismatch'

@pytest.mark.parametrize('guard',['raised_s','raised_target','raised_cache','break','word_alias','plural','removed_ref'])
def test_no_inference_from_scripts_aliases_or_revisions(guard):
    supp=guard in ('word_alias','raised_target')
    rows=probe(supp,False,not supp,guard=guard)['fields']
    assert not rows if guard=='removed_ref' else rows[0]['status']!='caption_series_mismatch'

@pytest.mark.parametrize('field',[r'REF target \p','PAGEREF target',r'REF target \* MERGEFORMAT'])
def test_unsupported_switch_not_compared(field):
    assert probe(True,False,False,field=field)['fields'][0]['status']=='local_target_cache_unverified'

@pytest.mark.parametrize('lead',['As an example, Table ','Supporting Information Table '])
def test_target_starts_with_declared_label(lead):
    assert probe(True,False,False,lead=lead)['fields'][0]['status']=='saved_text_matches'

def test_briefing_counts_series_mismatch_once(tmp_path):
    from test_word_xanes_report import fixture,Q
    from scientific_ppt import run_request
    from pptx import Presentation
    docs=fixture(tmp_path);d=Document();caption(d,'Equation','t',3,False,False,True)
    inline(d.add_paragraph('See Equation S'),'REF t','3');d.save(docs[0]);out=tmp_path/'report'
    assert run_request(Q,sources=docs,destination=out)['status']=='succeeded'
    t=next(s.table for s in Presentation(out/'briefing.pptx').slides[0].shapes if s.name=='Reference counts')
    assert [t.cell(1,i).text for i in (1,2,3)]==['1','0','0']
