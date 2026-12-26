# SPDX-License-Identifier: MIT
"""Native redlines bound to a verified whole-Figure caption; never to nearby body text or a REF."""
import json,sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_scripts import W
from scientific_ppt import main,run_request
from word_literal_revision import bind,intent,apply_bound

OLD="Mean absolute range error";NEW="Root mean square range error"
def q(loc,old=OLD,new=NEW):return f'在 {loc} 图注中，用修订模式把“{old}”改为“{new}”，其余不动。'
def decision(loc,act):return f'只{act} {loc} 图注中把“{OLD}”改为“{NEW}”的这处文字修订。'
def el(tagname,text=None,**a):
    n=OxmlElement('w:'+tagname)
    if text is not None:n.text=text
    for k,v in a.items():n.set(qn('w:'+k),v)
    return n
def field(p,code,cache,complex=False,dirty=False):
    if complex:
        for k,t in [('fldChar','begin'),('instrText',code),('fldChar','separate'),('t',cache),('fldChar','end')]:
            r=el('r');n=el(k,fldCharType=t) if k=='fldChar' else el(k,t)
            if dirty and t=='begin':n.set(W+'dirty','true')
            r.append(n);p._p.append(r)
    else:
        f=el('fldSimple',instr=code);r=el('r');r.append(el('t',cache));f.append(r)
        if dirty:f.set(W+'dirty','true')
        p._p.append(f)
def cap(d,n,tag='Figure',mode='plain',style='Caption',extras=True):
    p=d.add_paragraph(style=style)
    if mode=='whole-bookmark':p._p.append(el('bookmarkStart',id='42',name='WholeCaption'))
    if mode in ('simple','complex','dirty','REF'):
        p.add_run(tag+' '+('S' if n.startswith('S') else ''));p._p.append(el('bookmarkStart',id='12',name='FigNumber'))
        field(p,' REF NumberElsewhere ' if mode=='REF' else ' SEQ Figure \\* ARABIC ',n.lstrip('S'),complex=mode=='complex',dirty=mode=='dirty')
        p._p.append(el('bookmarkEnd',id='12'));p.add_run('. ')
    else:p.add_run(tag+' '+n+'. ').bold=True
    if mode=='field-text':field(p,' ADDIN ZOTERO_ITEM CSL_CITATION {} ',OLD,True)
    else:
        p.add_run(OLD).italic=True
        if mode=='twice':p.add_run(' and '+OLD)
    if extras:
        p.add_run(' for K and M. ');field(p,' ADDIN ZOTERO_ITEM CSL_CITATION {} ','[1]',True)
    if mode=='whole-bookmark':p._p.append(el('bookmarkEnd',id='42'))
    return p
def build(f,number='2',mode='plain',other=None,tag='Figure',style='Caption'):
    d=Document();d.add_paragraph('Figure '+number+'. '+OLD+' is discussed in the main text.')
    p=d.add_paragraph('See ');field(p,' REF TableB ','Figure '+number,True);p.add_run('. '+OLD)
    cap(d,'7',extras=False);cp=cap(d,number,tag,mode,style)
    if other=='duplicate':cap(d,number,mode='plain')
    if other=='refcaption':cap(d,number,mode='REF')
    if other=='hidden':
        cp.runs[0].font.hidden=True
    d.add_table(1,1).cell(0,0).text=OLD
    d.save(f);return f
def parts(p):
    with ZipFile(p) as z:return {n:z.read(n) for n in z.namelist()}
def c(n):return E.tostring(n,method='c14n',exclusive=True)
def current(p):return ''.join(t.text or '' for t in p.iter(W+'t'))
def target(root):return root.find(W+'body')[3]

@pytest.mark.parametrize('label,number,kind,tag,style,other',[
    ('Word Figure 2','2','plain','Figure','Caption',None),
    ('Word 图2','2','plain','图','Caption','refcaption'),
    ('Word Fig. 2','2','simple','Figure','Normal',None),
    ('Word Figure 2','2','complex','Figure','Normal',None),
    ('Word Figure S2','S2','plain','Figure','Caption',None),
    ('SI 图 S2','S2','simple','图','Caption',None)])
def test_only_one_caption_despite_other_occurrences_roundtrip(tmp_path,label,number,kind,tag,style,other):
    src=build(tmp_path/('SI.docx' if number.startswith('S') else 'main.docx'),number,kind,other,tag,style)
    original=parts(src);base=E.fromstring(original['word/document.xml']);out=tmp_path/'reviewed.docx'
    state=run_request(q(label),sources=[src],destination=out);assert state['status']=='succeeded',state['nodes']
    tr=parts(out);rt=E.fromstring(tr['word/document.xml']);ins=list(rt.iter(W+'ins'));dels=list(rt.iter(W+'del'))
    assert len(ins)==len(dels)==1 and dels[0].getnext() is ins[0] and ins[0].getparent() is target(rt)
    assert current(ins[0])==NEW and ''.join(x.text for x in dels[0].iter(W+'delText'))==OLD
    for act in ['接受','拒绝']:
        dest=tmp_path/(act+'.docx');status=run_request(decision(label,act),sources=[out],destination=dest);assert status['status']=='succeeded'
        saved=parts(dest);r=E.fromstring(saved['word/document.xml']);bc=base.find(W+'body');cc=r.find(W+'body')
        assert all(c(x)==c(y) for i,(x,y) in enumerate(zip(bc,cc,strict=True)) if i!=3)
        assert {k for k in original if original[k]!=saved[k]}<={'docProps/core.xml','word/document.xml'} and original.keys()==saved.keys()
        assert [c(x) for x in target(r).iter(W+'fldSimple',W+'instrText',W+'fldChar',W+'bookmarkStart',W+'bookmarkEnd')]==[c(x) for x in target(base).iter(W+'fldSimple',W+'instrText',W+'fldChar',W+'bookmarkStart',W+'bookmarkEnd')]
        assert all(not list(r.iter(W+k)) for k in ('del','ins'))
        assert parts(src)==original and parts(out)==tr
        if act=='拒绝':assert c(r)==c(base)
        else:assert NEW in current(target(r)) and OLD not in current(target(r))

@pytest.mark.parametrize('loc,mode,other,old',[
 ('Word Figure 3','plain',None,OLD),('Word Figure 2a','plain',None,OLD),('Word Figures 2','plain',None,OLD),
 ('Word Figure 2','twice',None,OLD),('Word Figure 2','plain','duplicate',OLD),
 ('Word Figure 2','plain','hidden',OLD),('Word Figure 2','dirty',None,OLD),
 ('Word Figure 2','REF',None,OLD),('Word Figure 2','field-text',None,OLD),
 ('Word Figure 2','whole-bookmark',None,OLD),('Word Figure 2','plain',None,'Figure 2'),
 ('SI 图2','plain',None,OLD),('Word Figure S2','plain',None,OLD)])
def test_bad_or_unproven_scope_is_never_a_global_replace(tmp_path,loc,mode,other,old):
    src=build(tmp_path/'main.docx',mode=mode,other=other);data=src.read_bytes();out=tmp_path/'blocked.docx'
    res=run_request(q(loc,old),sources=[src],destination=out);assert res['status']!='succeeded' and not out.exists() and src.read_bytes()==data

def test_only_marked_main_si_role_with_two_actual_files_and_no_decoy(tmp_path):
    mainf=build(tmp_path/'main.docx');si=build(tmp_path/'SI.docx','S2')
    pins=[f.read_bytes() for f in (mainf,si)]
    for label,targetfile,frozen in [('Word 主文图 2',mainf,si),('SI Figure S2',si,mainf)]:
        dst=tmp_path/('candidate-'+targetfile.name)
        st=run_request(q(label),sources=[si,mainf],destination=dst)
        assert st['status']=='succeeded',st['nodes']
        meta=st['artifacts']['result_1']['metadata']['report']
        assert meta['source_sha256']==sha256(targetfile.read_bytes()).hexdigest() and meta['unchanged_companion']=={'file':frozen.name,'sha256':sha256(frozen.read_bytes()).hexdigest()}
    unknown=tmp_path/'no.docx'
    assert run_request(q('Word Figure 2'),sources=[mainf,si],destination=unknown)['status']=='needs_input' and not unknown.exists()
    assert [f.read_bytes() for f in (mainf,si)]==pins

def test_decision_with_identical_tracked_pair_in_another_caption(tmp_path):
    src=build(tmp_path/'initial.docx')
    other=tmp_path/'other.docx';first=run_request(q('Word Figure 7'),sources=[src],destination=other);assert first['status']=='succeeded'
    both=tmp_path/'both.docx';assert run_request(q('Word Figure 2'),sources=[other],destination=both)['status']=='succeeded'
    before=E.fromstring(parts(both)['word/document.xml']);kept=c(before.find(W+'body')[2])
    dst=tmp_path/'restored.docx';assert run_request(decision('Word Figure 2','拒绝'),sources=[both],destination=dst)['status']=='succeeded'
    after=E.fromstring(parts(dst)['word/document.xml']);assert c(after.find(W+'body')[2])==kept and len(list(after.iter(W+'ins')))==1

def test_frozen_caption_changed_between_plan_and_write(tmp_path):
    src=build(tmp_path/'input.docx');ed=intent(q('Word Figure 2'));h=sha256(src.read_bytes()).hexdigest();rec=bind(src,ed,h)
    changed=build(tmp_path/'altered.docx',number='3');dst=tmp_path/'no.docx'
    with pytest.raises(ValueError):apply_bound(changed,dst,ed,h,rec)
    assert not dst.exists()

def test_field_result_in_different_paragraph_cannot_authenticate_caption(tmp_path):
    d=Document();p=d.add_paragraph()
    for name,value in [('fldChar','begin'),('instrText',' REF SavedFigure '),('fldChar','separate')]:
        r=el('r');r.append(el(name,fldCharType=value) if name=='fldChar' else el(name,value));p._p.append(r)
    cp=d.add_paragraph(style='Caption');cp.add_run('Figure 2. ');r=el('r');r.append(el('fldChar',fldCharType='end'));cp._p.append(r);cp.add_run(OLD)
    src=tmp_path/'misleading.docx';d.save(src);dst=tmp_path/'blocked.docx'
    assert run_request(q('Word Figure 2'),sources=[src],destination=dst)['status']=='needs_input' and not dst.exists()
    cap(d,'2');other=tmp_path/'legit.docx';d.save(other)
    assert run_request(q('Word Figure 2'),sources=[other],destination=dst)['status']=='succeeded'
    r=E.fromstring(parts(dst)['word/document.xml']);assert next(r.iter(W+'ins')).getparent() is r.find(W+'body')[2]

def test_quoted_scientific_index_is_not_inferred_from_plain_caption_digits(tmp_path):
    d=Document();p=d.add_paragraph('Figure 2. ',style='Caption');p.add_run('CO');p.add_run('2').font.subscript=True
    f=tmp_path/'chem.docx';d.save(f);dst=tmp_path/'new.docx'
    assert run_request(q('Word Figure 2','CO2','sample'),sources=[f],destination=dst)['status']=='needs_input' and not dst.exists()
    assert run_request(q('Word Figure 2','CO₂','sample'),sources=[f],destination=dst)['status']=='succeeded'
