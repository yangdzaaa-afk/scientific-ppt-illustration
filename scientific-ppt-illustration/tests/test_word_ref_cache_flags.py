# SPDX-License-Identifier: MIT
"""A matching cached string is not a current value when its owning native field says otherwise."""
from hashlib import sha256
from pathlib import Path
import json,sys

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from word_ref_audit import inspect_local_refs
from scientific_ppt import main

Q='只读核查正文和 SI 的图表交叉引用，检查 REF 域和书签，不修改任何文档。'
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def node(k,**a):
    v=OxmlElement('w:'+k)
    for name,value in a.items():v.set(qn('w:'+name),str(value))
    return v


def field(p,instr,value,flags=None,complex_=False):
    attrs=flags or {}
    if not complex_:
        f=node('fldSimple',instr=instr,**attrs);r=node('r');t=node('t');t.text=value;r.append(t);f.append(r);p._p.append(f)
        return f
    start=node('fldChar',fldCharType='begin',**attrs);p.add_run()._r.append(start)
    t=node('instrText');t.text=' '+instr+' ';p.add_run()._r.append(t)
    p.add_run()._r.append(node('fldChar',fldCharType='separate'));p.add_run(value)
    p.add_run()._r.append(node('fldChar',fldCharType='end'));return start


def doc(rf=None,sf=None,*,complex_=False,cache='2',ref='REF target',literal='Table ',reps=1,seq_kind='Table'):
    d=Document();p=d.add_paragraph(seq_kind+' ',style='Caption')
    p._p.append(node('bookmarkStart',id=8,name='target'));field(p,'SEQ '+seq_kind,'2',sf,complex_)
    p._p.append(node('bookmarkEnd',id=8));p.add_run('. Synthetic control.')
    for i in range(reps):
        p=d.add_paragraph('See '+literal);field(p,ref,cache,rf if i==reps-1 else None,complex_);p.add_run('.')
    return d


@pytest.mark.parametrize('complex_',[False,True])
@pytest.mark.parametrize('s,expected',[('true','cache_marked_dirty'),('on','cache_marked_dirty'),
    ('1','cache_marked_dirty'),('false','saved_text_matches'),('0','saved_text_matches'),('off','saved_text_matches'),
    ('unknown','unrecognized_field_flag'),('TRUE','unrecognized_field_flag')])
def test_owner_flag_values_and_do_not_misreport_saved_text(complex_,s,expected):
    d=doc({'dirty':s},complex_=complex_);before=d._element.xml
    row,=inspect_local_refs(d._element)['fields'];assert row['status']==expected
    assert d._element.xml==before
    if expected!='saved_text_matches':
        assert row['cache_text_matches'] and row['saved_value']==row['bookmark_text']=='2'
        assert row['cache_review']['dirty_at']==(['reference'] if expected=='cache_marked_dirty' else [])
    else:assert 'cache_review' not in row


@pytest.mark.parametrize('complex_',[False,True])
def test_target_invalidation_and_reference_lock_are_separate(complex_):
    row,=inspect_local_refs(doc({'fldLock':'on'},{'dirty':'true'},complex_=complex_)._element)['fields']
    assert row['cache_review']=={'dirty_at':['bookmarked_sequence'],'unrecognized_at':[],'locked_at':['reference']}
    assert row['target_sequences']==[{'kind':'Table','saved_value':'2','field_flags':{'dirty':True}}]
    clean=inspect_local_refs(doc({'fldLock':'true'},{'dirty':'false','fldLock':'1'},complex_=complex_)._element)['fields'][0]
    assert clean['status']=='saved_text_matches' and 'cache_review' not in clean


@pytest.mark.parametrize('instr',['PAGEREF target',r'REF target \p',r'REF target \* MERGEFORMAT'])
def test_other_field_semantics_do_not_depend_on_target_number(instr):
    row,=inspect_local_refs(doc(sf={'dirty':'true'},ref=instr)._element)['fields']
    assert row['status']=='local_target_cache_unverified' and 'cache_review' not in row
    row,=inspect_local_refs(doc({'dirty':'1'},{'dirty':'true'},ref=instr)._element)['fields']
    assert row['status']=='local_target_cache_unverified' and row['cache_review']['dirty_at']==['reference']


def test_partial_or_nested_bookmarked_sequence_does_not_confirm_dependency():
    d=doc(sf={'dirty':'true'});p=d.paragraphs[0]._p
    f=p.find(W+'fldSimple');end=p.find(W+'bookmarkEnd');f.append(end)
    assert 'cache_review' not in inspect_local_refs(d._element)['fields'][0]
    d=doc(sf={'dirty':'true'});p=d.paragraphs[0]._p;f=p.find(W+'fldSimple')
    wrapper=node('fldSimple',instr='SOMETHING');p.insert(p.index(f),wrapper);wrapper.append(f)
    assert 'cache_review' not in inspect_local_refs(d._element)['fields'][0]


def test_separate_end_and_unrelated_or_superseded_fields_not_attributed():
    d=doc(complex_=True);p=d.paragraphs[0];fld=list(p._p.iter(W+'fldChar'))
    fld[1].set(qn('w:dirty'),'true');fld[2].set(qn('w:fldLock'),'true')
    field(p,'SEQ Table','3',{'dirty':'1'},True)  # after bookmark
    other=d.add_paragraph('Discarded text: ');f=field(other,'REF target','2',{'dirty':'1'})
    deleted=node('del',id='43',author='previous');other._p.append(deleted);deleted.append(f)
    d.settings.element.append(node('updateFields',val='true'))  # global setting is not a particular invalidated REF
    row,=inspect_local_refs(d._element)['fields'];assert row['status']=='saved_text_matches' and 'cache_review' not in row


@pytest.mark.parametrize('conflict,existing',[('stale','stale_cache'),('other_kind','caption_kind_mismatch'),('missing','not_found_in_main_story')])
def test_joint_real_cli_preserves_separate_warning_and_local_source_identity(tmp_path,capsys,conflict,existing):
    # Each case has a dirty REF plus a *separate* cached-text or identity discrepancy.
    a,b=tmp_path/'paper.docx',tmp_path/'SI.docx'
    doc({'dirty':'on'},cache='3' if conflict=='stale' else '2',literal='Figure ' if conflict=='other_kind' else 'Table ',
        ref='REF absent' if conflict=='missing' else 'REF target').save(a)
    doc({'dirty':'false','fldLock':'true'},complex_=True).save(b)
    hashes=[sha256(p.read_bytes()).hexdigest() for p in (a,b)]
    full=tmp_path/'checked.json';main(['--request',Q,'--source',str(a),'--source',str(b),'--execute','--brief','--audit-json',str(full)])
    r=json.loads(capsys.readouterr().out);assert r['status']=='succeeded' and not r['result']['metadata']['host_started']
    m=json.loads(full.read_bytes());row,=m['native_word_references']['fields']
    assert row['status']==existing and row['cache_review']['dirty_at']==['reference']
    assert {f['code'] for f in m['findings']}>={'word_ref_'+existing,'word_ref_cache_marked_dirty'}
    comp=m['companion'];assert comp['native_word_references']['counts']=={'saved_text_matches':1}
    assert not [f for f in comp['findings'] if f['code'].startswith('word_ref_')]
    assert hashes==[sha256(p.read_bytes()).hexdigest() for p in (a,b)]


def test_flagged_final_row_not_hidden_in_a_long_matching_brief(tmp_path,capsys):
    source=tmp_path/'author.docx';doc({'dirty':'on'},reps=15).save(source)
    full=tmp_path/'audit.json'
    main(['--request','只读核查这份 Word 主文的图表交叉引用和 REF 域，不修改文件。',
          '--source',str(source),'--execute','--brief','--audit-json',str(full)])
    r=json.loads(capsys.readouterr().out)['result']['metadata']['report']
    v=r['native_word_references']['fields_brief'];assert v['total']==15 and v['omitted_matching_rows']==11
    flag,=v['all_other_rows'];assert flag['status']=='cache_marked_dirty' and flag['cache_text_matches']
    assert [f['code'] for f in r['findings'] if f['code'].startswith('word_ref_')]==['word_ref_cache_marked_dirty']
    assert len(json.loads(full.read_bytes())['native_word_references']['fields'])==15

def test_journal_brief_keeps_bounded_role_specific_cache_review(tmp_path,capsys):
    from zipfile import ZipFile
    from lxml import etree
    main_doc=tmp_path/'main.docx';si_doc=tmp_path/'si.docx'
    doc({'dirty':'true'}).save(main_doc);d=doc(sf={'dirty':'1','fldLock':'on'},complex_=True,seq_kind='Figure',literal='Figure ')
    d.save(si_doc);before=[p.read_bytes() for p in (main_doc,si_doc)]
    dest=tmp_path/'review';main(['--request','按 JACS 投稿要求排版正文，然后核查正文和 SI 的图注、原生 Word REF 域和书签',
        '--source',str(main_doc),'--source',str(si_doc),'--execute','--brief','--output',str(dest)])
    r=json.loads(capsys.readouterr().out);meta=r['result']['metadata'];short=meta['report']['journal_checks']
    assert not meta['host_started'] and not r['deliverable_ready'] and meta['report']['review_required']
    assert short['main']['summary']['field_flag_review']['dirty_reference']==1
    assert short['si']['summary']['field_flag_review']=={'reference_rows':1,'dirty_reference':0,
        'dirty_bookmarked_sequence':1,'rows_with_lock':1,'rows_with_unknown_flags':0}
    assert before==[p.read_bytes() for p in (main_doc,si_doc)] and (dest/'SI.docx').read_bytes()==before[1]
    with ZipFile(dest/'main.docx') as z:
        root=etree.fromstring(z.read('word/document.xml'));ref,=[f for f in root.iter(W+'fldSimple') if 'REF' in f.get(W+'instr','')]
        assert ref.get(W+'dirty')=='true'
