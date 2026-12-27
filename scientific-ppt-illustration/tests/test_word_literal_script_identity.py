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

def scoped_source(folder, source_level, *, duplicate=False, only_field=False):
    """One synthetic caption. Identical terms elsewhere are not edit targets."""
    main,si=folder/'main.docx',folder/'SI.docx'
    for path,num in [(main,'2'),(si,'S2')]:
        d=Document()
        def literal(p):
            p.add_run('CO');r=p.add_run('2');r.italic=True
            from docx.shared import RGBColor
            r.font.color.rgb=RGBColor.from_string('876213')
            if source_level=='sup':r.font.superscript=True
            if source_level=='sub':r.font.subscript=True
            p.add_run(' at 650 mV')
        p=d.add_paragraph('Original record: ');literal(p)
        q=d.add_paragraph('Protected cached example: ')
        f=node('w:fldSimple',instr=' REF savedDatum ');f.append(run('CO² at 650 mV'));q._p.append(f)
        eq=OxmlElement('m:oMath');ss=OxmlElement('m:sSup');eq.append(ss)
        for tag,text in [('m:e','CO'),('m:sup','2')]:
            block=OxmlElement(tag);mr=OxmlElement('m:r');mt=OxmlElement('m:t');mt.text=text;mr.append(mt);block.append(mr);ss.append(block)
        q._p.append(eq)
        t=d.add_table(1,1);literal(t.cell(0,0).paragraphs[0])
        cp=d.add_paragraph('Figure '+num+'. ',style='Caption')
        if only_field:
            f=node('w:fldSimple',instr=' REF savedDatum ');f.append(run('CO² at 650 mV'));cp._p.append(f)
        else:literal(cp)
        if duplicate:cp.add_run(' and ');literal(cp)
        cp.add_run('; independent reference at 0.650 V.')
        d.save(path)
    return main,si


@pytest.mark.parametrize('source_level,old,new,expected',[('sup','CO²','CO₂','subscript'),
    ('sub','CO₂','CO2','baseline'),('plain','CO2','CO^{2}','superscript')])
def test_same_glyphs_different_native_scientific_baseline_is_one_reversible_caption_change(tmp_path,source_level,old,new,expected):
    m,s=scoped_source(tmp_path,source_level);src={p:p.read_bytes() for p in (m,s)}
    old+=' at 650 mV';new+=' at 650 mV'
    q=f'在 Word 主文 Figure 2 图注中，用修订模式把“{old}”改为“{new}”，其余不动。'
    revised=tmp_path/'review.docx';st=run_request(q,sources=[s,m],destination=revised)
    assert st['status']=='succeeded' and all(p.read_bytes()==v for p,v in src.items())
    base=root(m);candidate=root(revised);field=next(candidate.iter(W+'fldSimple'))
    assert c14(field)==c14(next(base.iter(W+'fldSimple')))
    cap=next(x for x in candidate.iter(W+'p') if ''.join(x.itertext(W+'t')).startswith('Figure 2.'))
    ins,=cap.findall(W+'ins');deletion,=cap.findall(W+'del');assert deletion.getnext() is ins
    visible=lambda n,tag: ''.join(x.text or '' for x in n.iter(W+tag))
    assert visible(deletion,'delText')==visible(ins,'t')=='CO2 at 650 mV'
    digit,=[r for r in ins.findall(W+'r') if r.findtext(W+'t')=='2']
    pr=digit.find(W+'rPr')
    assert pr.find(W+'vertAlign').get(W+'val')==expected and pr.find(W+'i') is not None and pr.find(W+'color').get(W+'val')=='876213'
    assert all('₂' not in (t.text or '') and '²' not in (t.text or '') for t in ins.iter(W+'t'))
    assert len(list(candidate.iter(W+'ins')))==len(list(candidate.iter(W+'del')))==1
    for act in ['接受','拒绝']:
        out=tmp_path/('decision-'+act+'.docx')
        decision=f'只{act} Word Figure 2 图注中把“{old}”改为“{new}”的这处文字修订。'
        assert run_request(decision,sources=[revised],destination=out)['status']=='succeeded'
        observed=root(out);wanted=deepcopy(base)
        if act=='接受':
            original=next(p for p in wanted.iter(W+'p') if ''.join(p.itertext(W+'t')).startswith('Figure 2.'))
            r,=[n for n in original.findall(W+'r') if n.findtext(W+'t')=='2']
            val=r.find(W+'rPr/'+W+'vertAlign')
            if val is None:val=E.SubElement(r.find(W+'rPr'),W+'vertAlign')
            val.set(W+'val',expected)
        assert c14(observed)==c14(wanted)
        with ZipFile(m) as aa,ZipFile(out) as bb:
            assert aa.namelist()==bb.namelist() and {p for p in aa.namelist() if aa.read(p)!=bb.read(p)}<= {'word/document.xml','docProps/core.xml'}


@pytest.mark.parametrize('case',['equivalent','wrong_old','duplicate','field','mixed_sources'])
def test_same_glyph_authority_never_uses_semantic_alias_or_unbound_copy(tmp_path,case):
    m,s=scoped_source(tmp_path,'sup',duplicate=case=='duplicate',only_field=case=='field')
    sel='Word 主文 Figure 2' if case!='mixed_sources' else 'Word Figure 2'
    old='CO₂' if case=='wrong_old' else 'CO²';new='CO^{2}' if case=='equivalent' else 'CO₂'
    out=tmp_path/'no.docx';before={f:f.read_bytes() for f in (m,s)}
    st=run_request(f'在 {sel} 图注中，用修订模式把“{old} at 650 mV”改为“{new} at 650 mV”，其余不动。',sources=[m,s],destination=out)
    assert st['status']!='succeeded' and not out.exists() and all(p.read_bytes()==v for p,v in before.items())


@pytest.mark.parametrize('origin,replacement',[('CO₂','CO₂'),('CO²','CO^{2}'),('CO²','CN₂')])
def test_lowlevel_baseline_only_origin_is_checked_against_the_native_run(tmp_path,origin,replacement):
    from manuscript_objects import apply
    from docx import Document
    d=Document();p=d.add_paragraph('CO');p.add_run('2').font.superscript=True;src=tmp_path/'test.docx';d.save(src)
    out=tmp_path/'never.docx';old=src.read_bytes()
    with pytest.raises(ValueError):apply(src,{'tracked_edits':[{'anchor':'CO2','replace':replacement,'script_origin':origin}]},out)
    assert not out.exists() and src.read_bytes()==old

def test_same_glyph_repeated_digits_keep_their_own_styles_and_original_voltage(tmp_path):
    from docx.shared import RGBColor
    d=Document();p=d.add_paragraph('Site A')
    for idx,(color,prop) in enumerate([('712A35','superscript'),('17677C','subscript')]):
        r=p.add_run('2');r.font.color.rgb=RGBColor.from_string(color);setattr(r.font,prop,True)
        if idx:r.bold=True
    p.add_run(' at 0.650 V');src=tmp_path/'source.docx';d.save(src);out=tmp_path/'new.docx'
    q='在 Word 正文中，用修订模式把“A²₂ at 0.650 V”改为“A₂² at 0.650 V”。'
    assert run_request(q,sources=[src],destination=out)['status']=='succeeded'
    one,=list(root(out).iter(W+'ins'));rows=[r for r in one.findall(W+'r') if r.findtext(W+'t')=='2']
    assert [(r.find(W+'rPr/'+W+'color').get(W+'val'),r.find(W+'rPr/'+W+'vertAlign').get(W+'val'),r.find(W+'rPr/'+W+'b') is not None)
            for r in rows]==[('712A35','subscript',False),('17677C','superscript',True)]
    assert ''.join(one.itertext(W+'t'))=='A22 at 0.650 V'
