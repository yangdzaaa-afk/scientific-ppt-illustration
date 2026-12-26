# SPDX-License-Identifier: MIT
import hashlib
import sys
from pathlib import Path
from copy import deepcopy

from docx import Document
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from word_ref_audit import inspect_local_refs
from scientific_ppt import run_request
from test_joint_word_native_refs import cap,inline,elt

Q="只读核查正文和 SI 的图表交叉引用，检查 REF 域和书签，不修改任何文档。"


def doc(kind="Figure",wrong=True,complex_field=False,prefix=None,code=None,value="1"):
    d=Document()
    cap(d,"Figure","fig",1,1,True)
    cap(d,"Table","tab",2,1,False)
    p=d.add_paragraph("Compared with ");p.add_run((prefix or kind+" ")[:2]);p.add_run((prefix or kind+" ")[2:])
    inline(p,code or ("REF tab" if wrong else "REF fig"),value,complex_field)
    return d


@pytest.mark.parametrize('complex_field',[False,True])
@pytest.mark.parametrize('single',[False,True])
def test_matched_number_is_not_matched_object_kind(tmp_path,complex_field,single):
    a,b=tmp_path/'paper.docx',tmp_path/'si.docx';doc(complex_field=complex_field).save(a);doc(wrong=False).save(b)
    paths=[a] if single else [a,b];before=[hashlib.sha256(f.read_bytes()).digest() for f in (a,b)]
    result=run_request("只读核查这份 Word 主文的图表交叉引用和 REF 域，不修改文件。" if single else Q,sources=paths)
    rep=result['artifacts']['result_1']['metadata']['report']
    assert rep['status']=='review'
    row=rep['native_word_references']['fields'][0]
    assert (row['status'],row['literal_kind'],row['target_sequence_kind'],row['bookmark_text'],
            row['saved_value'],row['cache_text_matches'])==('caption_kind_mismatch','Figure','Table','1','1',True)
    assert any(f['code']=='word_ref_caption_kind_mismatch' for f in rep['findings'])
    if not single:assert rep['companion']['native_word_references']['counts']=={'saved_text_matches':1}
    assert before==[hashlib.sha256(f.read_bytes()).digest() for f in (a,b)] and set(tmp_path.iterdir())=={a,b}


@pytest.mark.parametrize('prefix,code,value,expected',[
    ('Fig. ','REF tab','1','caption_kind_mismatch'),('表 ','REF fig','1','caption_kind_mismatch'),
    ('Figure ','REF fig','1','saved_text_matches'),('See Appendix ','REF tab','1','saved_text_matches'),
    ('tabletop ','REF fig','1','saved_text_matches'),('SeeFigure ','REF tab','1','saved_text_matches'),
    ('Figure ','REF tab \\p','1','local_target_cache_unverified'),('Figure ','PAGEREF tab','1','local_target_cache_unverified'),
    ('Figure ','REF tab','2','stale_cache'),('Figure ','REF miss','1','not_found_in_main_story'),
])
def test_only_simple_literal_and_numeric_local_field_are_compared(prefix,code,value,expected):
    d=doc(prefix=prefix,code=code,value=value);r=inspect_local_refs(d._element)['fields'][0]
    assert r['status']==expected


def test_multiple_sequences_no_kind_guess_and_no_inference_from_bookmark_spelling():
    d=Document();p=d.add_paragraph("Table ")
    p._p.append(elt("bookmarkStart",name="FigPretend",id=1));inline(p,"SEQ Table","1");inline(p,"SEQ Figure","2")
    p._p.append(elt("bookmarkEnd",id=1))
    inline(d.add_paragraph("Figure "),"REF FigPretend","12")
    assert inspect_local_refs(d._element)['fields'][0]['status']=='saved_text_matches'


def test_field_inside_addin_is_not_reinterpreted_as_an_authored_literal():
    d=doc();p=d.paragraphs[-1]._p
    begin=elt('r');begin.append(elt('fldChar',fldCharType='begin'));p.insert(0,begin)
    code=elt('r');i=elt('instrText');i.text=' ADDIN ZOTERO_ITEM CSL_CITATION ';code.append(i);p.insert(1,code)
    separate=elt('r');separate.append(elt('fldChar',fldCharType='separate'));p.insert(2,separate)
    end=elt('r');end.append(elt('fldChar',fldCharType='end'));p.append(end)
    before=deepcopy(d._element)
    assert inspect_local_refs(d._element)['fields'][0]['status']!='caption_kind_mismatch'
    assert d._element.xml==before.xml


@pytest.mark.parametrize('q',[
    '请检查并更新正文和 SI 的图表交叉引用，刷新 SEQ 和 REF 域。',
    '请更新正文和 SI 的交叉引用域，保留 Word 公式和 Zotero 引文。',
    '请将正文和 SI 的 REF 域更新一下。'
])
@pytest.mark.parametrize('host',[False,True])
def test_joint_writable_request_never_counts_inspection_or_uses_docx_as_json(tmp_path,q,host):
    a,b=tmp_path/'paper.docx',tmp_path/'si.docx';doc().save(a);doc(wrong=False).save(b)
    out=tmp_path/'new';originals=[f.read_bytes() for f in (a,b)]
    for dest in (None,out):
        r=run_request(q,sources=[a,b],destination=dest,allow_host=host)
        assert r['status']=='needs_input' and 'result_1' not in r['artifacts'] and 'Windows Word' in str(r['action_registry'])
    assert not out.exists() and originals==[f.read_bytes() for f in (a,b)]


@pytest.mark.parametrize('q',[
    '只检查正文和 SI 的交叉引用，不要更新或刷新 Word 域。',
    '只读核查正文和 SI 更新后的 REF 域缓存，不修改文件。',
])
def test_refresh_mentioned_but_not_requested_remains_an_audit(tmp_path,q):
    a,b=tmp_path/'paper.docx',tmp_path/'si.docx';doc().save(a);doc(wrong=False).save(b)
    r=run_request(q,sources=[a,b]);assert r['status']=='succeeded'
    assert r['artifacts']['result_1']['metadata']['report']['native_word_references']['counts']=={'caption_kind_mismatch':1}

def test_supplement_numeric_prefix_is_not_a_different_file_namespace():
    d=Document();cap(d,"Table","figures_are_not_identities",9,2,True,True)
    inline(d.add_paragraph("See Figure "),'REF figures_are_not_identities',"S2")
    r=inspect_local_refs(d._element)['fields'][0]
    assert (r['literal_kind'],r['target_sequence_kind'],r['status'])==('Figure','Table','caption_kind_mismatch')


def test_do_not_compare_across_tab_or_hidden_run():
    for mode in ['tab','hidden','hyperlink']:
        d=Document();cap(d,'Table','tab',1,1,False);p=d.add_paragraph('See ')
        r=p.add_run('Figure ')
        if mode=='tab':r.add_tab()
        elif mode=='hidden':r.font.hidden=True
        else:
            h=elt('hyperlink',anchor='tab');p._p.append(h);h.append(r._r)
        inline(p,'REF tab','1',True)
        assert inspect_local_refs(d._element)['fields'][0]['status']=='saved_text_matches'


def test_missing_update_delivery_is_not_disguised_by_a_single_docx_or_allow_host(tmp_path):
    f=tmp_path/'main.docx';doc(wrong=False).save(f);copy=tmp_path/'new.docx';original=f.read_bytes()
    s=run_request('请刷新这份 Word 稿中的REF域，另存一个新的 DOCX。',sources=[f],destination=copy,allow_host=True)
    assert s['status']=='needs_input' and 'Windows Word' in str(s['action_registry'])
    assert f.read_bytes()==original and not copy.exists()

@pytest.mark.parametrize('literal,target', [('Equation','Scheme'),('Scheme','Table'),('Table','Equation')])
def test_generic_sequence_kind_not_only_figures_and_tables(literal,target):
    d=Document();cap(d,target,'target',1,7,True)
    inline(d.add_paragraph('See '+literal+' '),'REF target','7',False)
    row=inspect_local_refs(d._element)['fields'][0]
    assert (row['status'],row['literal_kind'],row['target_sequence_kind'])==('caption_kind_mismatch',literal,target)


@pytest.mark.parametrize("hidden",[False,True])
def test_format_history_does_not_mask_wrong_ref_or_certify_hidden_text(hidden):
    d = doc()
    for r in d.element.xpath("//w:r"):
        props = r.get_or_add_rPr()
        history = elt("rPrChange", id="4", author="Editor")
        old = elt("rPr")
        old.append(elt("sz", val="22"))
        history.append(old)
        props.append(history)
        if hidden:
            props.insert(0, elt("vanish"))
    row = inspect_local_refs(d.element)["fields"][0]
    assert row["status"] == ("local_target_cache_unverified" if hidden else "caption_kind_mismatch")
