# SPDX-License-Identifier: MIT
"""Update an explicitly bound *literal* panel suffix, not its native Word REF."""
import json,sys
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from manuscript_objects import apply
from native_scripts import W
from panel_mentions import update
from paper_series import register
from scientific_ppt import run_request
from test_paper_series import calls,linked_sources,save


def make_doc(directory,number='1'):
    src=directory/('original-'+number+'.docx');doc=Document();doc.add_paragraph('@cap',style='Caption')
    doc.add_paragraph('As shown in @fielda, the electrode is dispersed.')
    doc.add_paragraph('As shown in @secondb, the spectrum shifts.')
    doc.save(src);out=directory/('field-'+number+'.docx')
    apply(src,{'objects':[{'anchor':'@cap','kind':'Figure','id':'Cap','prefix':number[:-1],
                            'caption':'(a) Cold. (b) Warm.'}],
               'references':[{'anchor':'@field','target':'Cap'},{'anchor':'@second','target':'Cap'}]},out)
    return out


def rules(num='1'):
    return {'mentions':{'cold':'Figure '+num+'{mark}, the electrode is dispersed.',
                        'warm':'Figure '+num+'{mark}, the spectrum shifts.'}}


OLD={'cold':'a','warm':'b'};NEW={'cold':'b','warm':'a'};ORDER=['warm','cold']

def read(path):
    with ZipFile(path) as z:return E.fromstring(z.read('word/document.xml'))

def protected(root):
    return [E.tostring(x,method='c14n',exclusive=True) for x in root.iter()
            if x.tag in (W+'fldSimple',W+'bookmarkStart',W+'bookmarkEnd',W+'ins',W+'del')]

@pytest.mark.parametrize('num',['1','S1'])
def test_simple_ref_cache_is_context_only_across_two_edits(tmp_path,num):
    p=make_doc(tmp_path,num);original=p.read_bytes();r=rules(num);out=tmp_path/'out.docx';back=tmp_path/'back.docx'
    assert update(p,None,r,OLD,OLD,['cold','warm'])['review']==[]
    st=update(p,out,r,OLD,NEW,ORDER);assert not st['review'] and {x['panel'] for x in st['updated']}==set(OLD)
    a=read(p);b=read(out);assert protected(a)==protected(b)
    for field,letter in zip([x for x in b.iter(W+'fldSimple') if ' REF ' in x.get(W+'instr','')],['b','a'],strict=True):
        assert field.getnext().findtext(W+'t').startswith(letter+',')
    assert update(out,back,r,NEW,OLD,['cold','warm'])['review']==[]
    assert E.tostring(a,method='c14n')==E.tostring(read(back),method='c14n') and p.read_bytes()==original


@pytest.mark.parametrize('kind',['stale-cache','wrong-target','dirty','Zotero','PAGEREF','wrong-switch',
    'duplicate-bookmark','duplicate-end','hidden-result','hidden-caption','duplicate-plain','stale-and-plain',
    'wrong-sequence','field-contains-letter','nested-prefix','tracked-suffix','prefix-continuation','complex-ref',
    'superscript-suffix','displaced-suffix'])
def test_unverifiable_or_ambiguous_field_suffix_returns_review_not_an_edit(tmp_path,kind):
    base=make_doc(tmp_path);doc=Document(base);p=doc.paragraphs[1]._p;f=p.find(W+'fldSimple');cap=doc.paragraphs[0]._p
    if kind in ('stale-cache','stale-and-plain'):cap.find(W+'fldSimple').find(W+'r/'+W+'t').text='2'
    if kind=='wrong-target':f.set(W+'instr',' REF Missing \\h ')
    if kind=='dirty':f.set(W+'dirty','true')
    if kind=='Zotero':f.set(W+'instr',' ADDIN ZOTERO_ITEM CSL_CITATION ')
    if kind=='PAGEREF':f.set(W+'instr',' PAGEREF Cap \\h ')
    if kind=='wrong-switch':f.set(W+'instr',' REF Cap \\p ')
    if kind=='wrong-sequence':cap.find(W+'fldSimple').set(W+'instr',' SEQ Table \\* ARABIC ')
    if kind=='field-contains-letter':f.find(W+'r/'+W+'t').text+='a';f.getnext().find(W+'t').text=', the electrode is dispersed.'
    if kind=='duplicate-bookmark':cap.append(deepcopy(cap.find(W+'bookmarkStart')))
    if kind=='duplicate-end':cap.append(deepcopy(cap.find(W+'bookmarkEnd')))
    if kind=='hidden-result':f.find(W+'r').get_or_add_rPr().append(OxmlElement('w:vanish'))
    if kind=='hidden-caption':cap.find(W+'r').get_or_add_rPr().append(OxmlElement('w:vanish'))
    if kind in ('duplicate-plain','stale-and-plain'):doc.add_paragraph('Figure 1a, the electrode is dispersed.')
    if kind=='nested-prefix':box=OxmlElement('w:sdt');p.replace(f,box);box.append(f)
    if kind=='tracked-suffix':suffix=f.getnext();box=OxmlElement('w:ins');box.set(W+'id','400');p.replace(suffix,box);box.append(suffix)
    if kind in ('superscript-suffix','displaced-suffix'):
        prop=OxmlElement('w:vertAlign' if kind=='superscript-suffix' else 'w:position')
        prop.set(W+'val','superscript' if kind=='superscript-suffix' else '4');f.getnext().get_or_add_rPr().append(prop)
    if kind=='prefix-continuation':f.getprevious().find(W+'t').text='not'
    if kind=='complex-ref':
        at=p.index(f);p.remove(f)
        for tag,value in [('fldChar','begin'),('instrText',' REF Cap \\h '),('fldChar','separate'),('t','Figure 1'),('fldChar','end')]:
            r=OxmlElement('w:r');v=OxmlElement('w:'+tag);r.append(v)
            if tag=='fldChar':v.set(W+'fldCharType',value)
            else:v.text=value
            p.insert(at,r);at+=1
    src=tmp_path/'source.docx';doc.save(src);out=tmp_path/'candidate.docx';before=src.read_bytes()
    result=update(src,out,{'mentions':{'cold':rules()['mentions']['cold']}},OLD,NEW,ORDER)
    assert result['review'] and result['updated']==[] and out.read_bytes()==before and src.read_bytes()==before


def test_known_linked_workflow_reorders_native_ppt_and_both_field_backed_docs(tmp_path,calls):
    _,changes=linked_sources(tmp_path);cfg=json.loads((tmp_path/'linked-config.json').read_text());del cfg['documents']['talk.pptx']
    for n,k in [('article.docx','1'),('SI.docx','S1')]:
        p=make_doc(tmp_path,k);cfg['documents'][n]={'source':p.name,'role':'main' if k=='1' else 'si','links':[
            {'bookmark':'Cap','reorder':True,'mentions':{'Cold':'({mark}) Cold.','Warm':'({mark}) Warm.'}},
            {'mentions':{key.title():v for key,v in rules(k)['mentions'].items()}}]}
    baseline=tmp_path/'baseline.json';register(save(tmp_path/'field-config.json',cfg),baseline);out=tmp_path/'new'
    st=run_request('修改 Figure 1 后同步正文和 SI',sources=[baseline,changes],destination=out,allow_host=True)
    assert st['status']=='succeeded' and len(calls)==1
    rep=json.loads((out/'changes.json').read_text());assert rep['review']==[]
    for n,k in [('article.docx','1'),('SI.docx','S1')]:
        xml=read(out/n);assert protected(xml)==protected(read(tmp_path/('field-'+k+'.docx')))
        # Read native XML text, including the preserved Word field cache.
        ps=[''.join(p.xpath('.//w:t/text()',namespaces={'w':W[1:-1]})) for p in xml.iter(W+'p')]
        assert f'As shown in Figure {k}b, the electrode is dispersed.' in ps
        assert f'As shown in Figure {k}a, the spectrum shifts.' in ps
        assert any('(a) Warm. (b) Cold.' in p for p in ps)
