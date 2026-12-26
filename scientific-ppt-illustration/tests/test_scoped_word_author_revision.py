# SPDX-License-Identifier: MIT
"""Saved journal manuscript -> native text decision, no Word desktop or field refresh."""
import hashlib
from pathlib import Path
import sys
from zipfile import ZipFile
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from native_scripts import W
from scientific_ppt import run_request,plan_request
from manuscript_objects import apply
from word_literal_revision import intent,bind,apply_bound

JOURNAL="把这篇论文按照 JACS 的投稿要求整理好，正文和 SI 一起检查。"
EDIT='在 Word 正文中，用修订模式把“arrival time”改为“arrival interval”，其余不动。'
ACCEPT='只接受 Word 中把“arrival time”改为“arrival interval”的这处文字修订。'
REJECT=ACCEPT.replace("接受","拒绝")
H=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def elem(tag, props=None, text=None):
    n=OxmlElement("w:"+tag)
    for a,v in (props or {}).items():n.set(qn("w:"+a),v)
    if text is not None:n.text=text
    return n

def source(p,duplicate=False,protected=False):
    # A duplicated main is not an SI; exercise the revision path on two genuinely distinct manuscripts.
    doc=Document();doc.add_heading("Supplementary acquisition notes" if p.stem.casefold()=="si" else "Acquisition notes",0)
    para=doc.add_paragraph("Record the ")
    if protected:
        f=elem("fldSimple",{"instr":" ADDIN ZOTERO_ITEM CSL_CITATION test "})
        r=elem("r");r.append(elem("t",text="arrival time"));f.append(r);para._p.append(f)
    else:
        para.add_run("arrival ").italic=True;para.add_run("time")
    para.add_run(" in ");f=elem("fldSimple",{"instr":" REF figOpt "});r=elem("r");r.append(elem("t",text="Figure 1"));f.append(r);para._p.append(f);para.add_run(".")
    if duplicate:doc.add_paragraph("Repeat arrival time.")
    p2=doc.add_paragraph("Separate note: ");i=elem("ins",{"id":"73","author":"Other reviewer","date":"2023-01-01T00:00:00Z"})
    r=elem("r");r.append(elem("t",text="unchanged"));i.append(r);p2._p.append(i)
    doc.add_table(rows=1,cols=1).cell(0,0).text="20 ms"
    doc.save(p);return p

def bulk(root, spec):
    return [etree.tostring(n,method="c14n",exclusive=True) for n in root.iter(W+spec)]
def xml(p):
    with ZipFile(p) as z:return etree.fromstring(z.read('word/document.xml'))
def canonical(p):return etree.tostring(xml(p),method='c14n',exclusive=True)
def parts(p):
    with ZipFile(p) as z:return {n:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()
              if n not in ('word/document.xml','docProps/core.xml')}
def visible(r):return "".join(n.text or "" for n in r.iter(W+"t"))
def exec_(q,s,d):
    return run_request(q,sources=[s],destination=d)
def changed_target(root):
    return next(p for p in root.iter(W+"p") if visible(p).startswith("Record the "))


def test_journal_field_paragraph_followup_and_precise_reversible_pair(tmp_path):
    main=source(tmp_path/'main.docx');si=source(tmp_path/'SI.docx');orig=(H(main),H(si))
    folder=tmp_path/'review';state=run_request(JOURNAL,sources=[main,si],destination=folder)
    assert state['status']=='succeeded' and H(folder/'SI.docx')==orig[1]
    ready=folder/'main.docx';base=xml(ready)
    assert bulk(changed_target(base),'rPrChange') and bulk(base,'fldSimple')
    br=plan_request(EDIT,sources=[ready])['source_binding']
    assert br['mode']=='scoped_word_text_revision' and br['source_sha256']==H(ready)
    tracked=tmp_path/'tracked.docx';assert exec_(EDIT,ready,tracked)['status']=='succeeded'
    p=changed_target(xml(tracked));rem=p.find(W+'del');ins=p.find(W+'ins')
    assert rem.getnext() is ins and rem.get(W+'id')!=ins.get(W+'id')
    assert "".join(n.text or "" for n in rem.iter(W+"delText"))=="arrival time"
    assert visible(ins)=="arrival interval" and bulk(ins,'rPrChange')
    # Letters adjoining the revised noun inherit its regular face, not the
    # distant italic modifier at the start of the selection.
    style_trace = [bool(run.find(W+"rPr/"+W+"i") is not None)
                   for run in ins for _ in (run.findtext(W+"t") or "")]
    assert style_trace == [True]*len("arrival ")+[False]*len("interval")
    before=H(tracked);ac=tmp_path/'approved.docx';undo=tmp_path/'undo.docx'
    for q,d in ((ACCEPT,ac),(REJECT,undo)):
        br=plan_request(q,sources=[tracked])['source_binding']
        assert {x['id'] for x in br['parameters']['pair']}=={rem.get(W+'id'),ins.get(W+'id')}
        assert exec_(q,tracked,d)['status']=='succeeded' and H(tracked)==before
        rebuilt=xml(d)
        assert parts(d)==parts(ready) and bulk(rebuilt,'fldSimple')==bulk(base,'fldSimple') and bulk(rebuilt,'tbl')==bulk(base,'tbl')
        assert bulk(rebuilt,'ins')==bulk(base,'ins') and not list(rebuilt.iter(W+'del'))
        ids=[n.get(W+'id') for n in rebuilt.iter(W+'rPrChange')]
        assert len(ids)==len(set(ids))
    assert canonical(undo)==canonical(ready)
    assert "arrival interval" in visible(changed_target(xml(ac)))
    next_edit=EDIT.replace('“arrival time”改为“arrival interval”','“arrival interval”改为“arrival window”')
    d=tmp_path/'next.docx';assert exec_(next_edit,ac,d)['status']=='succeeded' and "arrival window" in visible(changed_target(xml(d)))
    assert (H(main),H(si))==orig


@pytest.mark.parametrize('why',('duplicate','only-in-field','two-documents','extra-operation','reject-all','no-op','table-only'))
def test_unbound_scope_does_not_write(why,tmp_path):
    s=source(tmp_path/"draft.docx",duplicate=why=='duplicate',protected=why=='only-in-field')
    q=EDIT;paths=[s]
    if why=='two-documents':paths.append(source(tmp_path/'SI.docx'))
    if why=='extra-operation':q+='，同时刷新全部引用。'
    if why=='reject-all':q=REJECT.replace('这处文字修订','全部修订')
    if why=='no-op':q=q.replace('arrival interval','arrival time')
    if why=='table-only':q=q.replace('arrival time','20 ms')
    h=H(s);out=tmp_path/'never.docx';r=run_request(q,sources=paths,destination=out)
    assert r['status']=='needs_input' and not out.exists() and H(s)==h


@pytest.mark.parametrize("edge",["different-author","different-date","not-adjacent","missing-half","different-history",
                                  "nested-change","nontext","same-id","field-boundary"])
def test_mixed_format_exception_not_blanket_permission(edge,tmp_path):
    s=source(tmp_path/"draft.docx");d=Document(s);p=d.paragraphs[1]._p
    for idx,(tag,t) in enumerate((('del','arrival time'),('ins','arrival interval')),101):
        if edge=='missing-half' and tag=='ins':continue
        if edge=='field-boundary' and tag=='del':
            r=elem('r');r.append(elem('fldChar',{'fldCharType':'begin'}));p.append(r)
        if edge=='not-adjacent' and tag=='ins':p.append(elem('bookmarkStart',{'id':'666','name':'breakHere'}))
        n=elem(tag,{'id':'101' if edge=='same-id' else str(idx),'author':'someone else' if edge=='different-author' and tag=='ins' else 'editor',
                    'date':'2024-01-01T01:00:00Z' if edge=='different-date' and tag=='ins' else '2022-01-01T01:00:00Z'})
        r=elem('r');pr=elem('rPr');c=elem('rPrChange',{'id':str(idx+20),'author':'Original style author','date':'2021-01-01T01:00:00Z'});old=elem('rPr')
        old.append(elem('b' if tag=='del' or edge!='different-history' else 'i'))
        if edge=='nested-change':old.append(elem('rPrChange'))
        c.append(old);pr.append(c);r.append(pr);r.append(elem('delText' if tag=='del' else 't',text=t));n.append(r);p.append(n)
        if edge=='nontext':r.append(elem('drawing'))
    if edge=='field-boundary':
        r=elem('r');r.append(elem('fldChar',{'fldCharType':'end'}));p.append(r)
    f=tmp_path/'unsafe.docx';d.save(f);h=H(f);out=tmp_path/'no.docx'
    assert exec_(ACCEPT,f,out)['status']=='needs_input' and not out.exists() and H(f)==h


def test_no_stale_source_or_output_overwrite_and_no_partial_format_decision(tmp_path):
    s=source(tmp_path/'main.docx');si=source(tmp_path/'SI.docx');folder=tmp_path/'journal'
    assert run_request(JOURNAL,sources=[s,si],destination=folder)['status']=='succeeded'
    journal=folder/'main.docx';t=tmp_path/'t.docx'
    assert exec_(EDIT,journal,t)['status']=='succeeded'
    rows=bind(t,intent(REJECT),H(t))['operations']['revisions']
    with pytest.raises(ValueError,match='non-text'):
        apply(t,{'revisions':rows[:1]},tmp_path/'partial.docx')
    bound=bind(journal,intent(EDIT),H(journal))
    with pytest.raises(ValueError,match='changed'):
        apply_bound(s,tmp_path/'stale.docx',intent(EDIT),H(journal),bound)
    old=H(t);r=exec_(EDIT,journal,t);assert r['status']=='failed' and H(t)==old and not (tmp_path/'partial.docx').exists()


def test_reject_inside_single_formatted_run_restores_each_character_not_physical_run_ids(tmp_path):
    # Whole-run fixtures can round-trip exact document XML; a substring need not.
    # Protect semantic formatting, author/date and unaffected fields, not a run count.
    from copy import deepcopy
    main=source(tmp_path/'main.docx');si=source(tmp_path/'SI.docx')
    folder=tmp_path/'journal'
    assert run_request(JOURNAL,sources=[main,si],destination=folder)['status']=='succeeded'
    original=folder/'main.docx';input_hash=H(original);r=xml(original);p=changed_target(r)
    assert any("Record the " in (run.findtext(W+"t") or "") and bulk(run,"rPrChange") for run in p)
    q=EDIT.replace("arrival time","cord").replace("arrival interval","gister")
    t=tmp_path/'substring.docx';end=tmp_path/'rejected.docx';assert exec_(q,original,t)['status']=='succeeded'
    back=REJECT.replace("arrival time","cord").replace("arrival interval","gister")
    assert exec_(back,t,end)['status']=='succeeded' and H(original)==input_hash
    def signature(paragraph):
        trace=[]
        for run in paragraph.findall(W+'r'):
            props=run.find(W+'rPr');prop=deepcopy(props) if props is not None else None
            if prop is not None:
                for change in prop.iter(W+'rPrChange'):
                    assert change.attrib.pop(W+'id').isdecimal()
            style=etree.tostring(prop,method='c14n',exclusive=True) if prop is not None else None
            trace.extend((v,style) for v in (run.findtext(W+'t') or ''))
        return trace
    restored=xml(end)
    assert visible(p)==visible(changed_target(restored)) and signature(p)==signature(changed_target(restored))
    ids=[n.get(W+'id') for name in ('pPrChange','rPrChange','ins','del') for n in restored.iter(W+name)]
    assert len(ids)==len(set(ids)) and bulk(restored,'fldSimple')==bulk(r,'fldSimple')
    assert bulk(restored,'ins')==bulk(r,'ins') and parts(end)==parts(original)
