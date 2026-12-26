# SPDX-License-Identifier: MIT
"""A saved literal decision unwraps one exact pair; it never rewrites its scientific typography."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
import pytest

K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from native_scripts import W
from scientific_ppt import run_request


def node(tag,text=None,**attrs):
    n=OxmlElement(tag)
    for k,v in attrs.items():n.set(qn('w:'+k),v)
    if text is not None:n.text=text
    return n


def run(text,align=None,delete=False):
    r=node('w:r')
    if align:
        pr=node('w:rPr');pr.append(node('w:vertAlign',val=align));r.append(pr)
    r.append(node('w:delText' if delete else 'w:t',text));return r


def pair(p,old,new,index=10):
    for j,chunks,tag in [(index,old,'del'),(index+1,new,'ins')]:
        n=node('w:'+tag,id=str(j),author='Chen',date='2026-01-02T00:00:00Z')
        n.extend(run(t,*args,delete=tag=='del') for t,*args in chunks);p.append(n)


def fixture(path,old,new):
    doc=Document();p=doc.add_paragraph('Sample: ')._p;pair(p,old,new)
    other=doc.add_paragraph()._p
    mark=node('w:ins',id='73',author='Other reviewer',date='2024-06-07T00:00:00Z')
    mark.append(run('Unchanged.'));other.append(mark)
    field=node('w:fldSimple',instr=' REF Fig_A ');field.append(run('Figure 2'));other.append(field)
    eq=node('m:oMath');ss=node('m:sSup')
    for tag,text in [('m:e','x'),('m:sup','2')]:
        part=node(tag);rr=node('m:r');rr.append(node('m:t',text));part.append(rr);ss.append(part)
    eq.append(ss);other.append(eq);doc.save(path)


def root(p):
    with ZipFile(p) as z:return E.fromstring(z.read('word/document.xml'))


def c14(x):return E.tostring(x,method='c14n',exclusive=True)


def query(action,old,new):return f'只{action} Word 中把“{old}”改为“{new}”的这处文字修订。'


def assert_exact(src,out,action):
    """Whole document expected XML, without using the revision or typography engine."""
    dom=root(src);d=next(x for x in dom.iter(W+'del') if x.get(W+'id')=='10');i=d.getnext()
    parent=d.getparent();pos=parent.index(d);kept=deepcopy(i if action=='接受' else d)
    for t in kept.iter(W+'delText'):t.tag=W+'t'
    parent.remove(d);parent.remove(i);parent[pos:pos]=list(kept)
    assert c14(dom)==c14(root(out))
    with ZipFile(src) as a,ZipFile(out) as b:
        assert a.namelist()==b.namelist()
        assert {k for k in a.namelist() if a.read(k)!=b.read(k)} <= {'word/document.xml','docProps/core.xml'}


def decide(tmp,action,old,new,ok):
    src=tmp/'input.docx';out=tmp/'result.docx';h=sha256(src.read_bytes()).digest()
    result=run_request(query(action,old,new),sources=[src],destination=out)
    assert sha256(src.read_bytes()).digest()==h
    if ok:
        assert result['status']=='succeeded';assert_exact(src,out,action)
    else:assert result['status']=='needs_input' and not out.exists()


PLAIN=[('carbon oxide',)];SUB=[('CO',),('2','subscript')];SUP=[('CO',),('2','superscript')]


@pytest.mark.parametrize('action',['接受','拒绝'])
@pytest.mark.parametrize('old,new,oldq,newq,ok',[
    (PLAIN,SUP,'carbon oxide','CO₂',False),(PLAIN,SUB,'carbon oxide','CO²',False),
    (PLAIN,[('CO2',)],'carbon oxide','CO₂',False),(PLAIN,SUB,'carbon oxide','CO2',False),
    (PLAIN,SUB,'carbon oxide','CO₂',True),(PLAIN,[('C',),('O₂',)],'carbon oxide','CO_{2}',True),
    (SUP,PLAIN,'CO₂','carbon oxide',False),(SUB,PLAIN,'CO_{2}','carbon oxide',True),
    ([('CO₂',)],SUP,'CO₂','CO²',True),(PLAIN,[('CO₂','superscript')],'carbon oxide','CO₂',False),
    (PLAIN,[('CO',),('₂','subscript')],'carbon oxide','CO₂',False),
    (PLAIN,[('CO_{2}',)],'carbon oxide','CO₂',False),
    (PLAIN,[('SO',),('4','subscript'),('2−','superscript')],'carbon oxide','SO₄²⁻',True),
    (PLAIN,[('SO',),('4','subscript'),('2','superscript'),('−','subscript')],'carbon oxide','SO₄²⁻',False),
    (PLAIN,[('Carbon oxide',)],'carbon oxide','Carbon oxide',True)])
def test_both_sides(tmp_path,old,new,oldq,newq,ok,action):
    fixture(tmp_path/'input.docx',old,new);decide(tmp_path,action,oldq,newq,ok)


def mutate(path,change):
    temp=path.with_suffix('.tmp')
    with ZipFile(path) as a,ZipFile(temp,'w') as b:
        for info in a.infolist():
            v=a.read(info)
            if info.filename in ('word/document.xml','word/styles.xml','word/stylesWithEffects.xml'):
                dom=E.fromstring(v);change(info.filename,dom);v=E.tostring(dom)
            b.writestr(info,v)
    temp.replace(path)


@pytest.mark.parametrize('case,ok',[('style',True),('style-wrong',False),('direct-override',True),
    ('styles-disagree',False),('unknown-style',False),('manual-position',False),('hidden',False),
    ('wrong-plus-duplicate',True),('two-equivalent',False),('tab',False),('field-inside',False)])
def test_style_and_identity_limits(tmp_path,case,ok):
    path=tmp_path/'input.docx';fixture(path,PLAIN,SUB)
    def change(part,dom):
        if part.endswith('document.xml'):
            d=next(dom.iter(W+'del'));i=d.getnext();pr=i[-1][0]
            if 'style' in case or case=='direct-override':
                pr.remove(pr.find(W+'vertAlign'));pr.insert(0,node('w:rStyle',val='LocalScript'))
                if case=='direct-override':pr.append(node('w:vertAlign',val='subscript'))
            if case=='manual-position':pr.append(node('w:position',val='3'))
            if case=='hidden':pr.append(node('w:vanish'))
            if case=='tab':i[0].append(node('w:tab'))
            if case=='field-inside':
                f=node('w:fldSimple',instr=' REF Fig_A ');f.append(run(''));i.append(f)
            if case in ('wrong-plus-duplicate','two-equivalent'):
                pair(d.getparent(),PLAIN,SUP if case=='wrong-plus-duplicate' else [('CO₂',)],54)
        elif case!='unknown-style':
            sub=case=='style' or (case=='styles-disagree' and not part.endswith('Effects.xml'))
            for name in ('LocalScriptBase','LocalScript'):
                s=node('w:style',type='character',styleId=name)
                if name.endswith('Base'):
                    p=node('w:rPr');p.append(node('w:vertAlign',val='subscript' if sub else 'superscript'));s.append(p)
                else:s.append(node('w:basedOn',val='LocalScriptBase'))
                dom.append(s)
    mutate(path,change);decide(tmp_path,'接受','carbon oxide','CO₂',ok)


def test_create_on_native_subscript_then_decide(tmp_path):
    source=tmp_path/'source.docx';d=Document();p=d.add_paragraph('Value ')._p
    p.extend(run(t,*rest) for t,*rest in SUB);d.save(source)
    for wrong in ('CO²','CO2'):
        out=tmp_path/'never.docx'
        req=f'在 Word 正文中，用修订模式把“{wrong}”改为“carbon oxide”。'
        assert run_request(req,sources=[source],destination=out)['status']=='needs_input' and not out.exists()
    out=tmp_path/'input.docx';req='在 Word 正文中，用修订模式把“CO₂”改为“carbon oxide”。'
    assert run_request(req,sources=[source],destination=out)['status']=='succeeded'
    undo=tmp_path/'undo.docx'
    assert run_request(query('拒绝','CO₂','carbon oxide'),sources=[out],destination=undo)['status']=='succeeded'
    assert c14(root(source))==c14(root(undo))
