# SPDX-License-Identifier: MIT
"""A saved note locates a range; its contents never authorize an edit or decision."""
import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import sys
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_scripts import W
from scientific_ppt import main,plan_request,run_request
from word_literal_revision import bind,intent

OLD,NEW='arrival time','arrival interval'
Q='在 Word 正文中用修订模式把“arrival time”改为“arrival interval”'
NOTE='统一仪器术语'
SCOPED=Q+'，仅限批注“'+NOTE+'”。'
ACCEPT='只接受 Word 中把“arrival time”改为“arrival interval”的这处文字修订，仅限批注“'+NOTE+'”。'
def mk(p,mut=None):
    d=Document();a=d.add_paragraph('Reference: ');r=a.add_run(OLD)
    d.add_comment(r,text=NOTE if mut=='duplicate' else '不要改这处',author='Reviewer')
    p2=d.add_table(1,1).cell(0,0).paragraphs[0] if mut=='table' else d.add_paragraph('Scope: ')
    a=p2.add_run('arrival ');b=p2.add_run('time')
    cm=d.add_comment([a,b] if mut!='partial' else [b],text=NOTE,author='Reader');p2.add_run('.')
    if mut=='multi-paragraph':cm.add_paragraph('More instructions')
    d.save(p);return p
def xml(p):
    with ZipFile(p) as z:return E.fromstring(z.read('word/document.xml'))
def text(n):return ''.join(r.text or '' for r in n.iter(W+'t'))
def canonical(n):return E.tostring(n,method='c14n',exclusive=True)
def scoped_stage(tmp_path):
    p=mk(tmp_path/'source.docx');dst=tmp_path/'tracked.docx'
    assert run_request(SCOPED,sources=[p],destination=dst)['status']=='succeeded'
    return p,dst
def mutate(p,part,change):
    out=p.with_name('mutated.docx')
    with ZipFile(p) as a, ZipFile(out,'w') as b:
        for info in a.infolist():
            if info.filename==part:
                node=E.fromstring(a.read(part));change(node);data=E.tostring(node)
            else:data=a.read(info.filename)
            b.writestr(info,data)
    return out

def test_plan_discloses_stable_comment_and_exact_paragraph(tmp_path,capsys):
    p=mk(tmp_path/'source.docx');h=sha256(p.read_bytes()).hexdigest()
    main(['--request',SCOPED,'--source',str(p),'--brief'])
    payload=json.loads(capsys.readouterr().out);br=plan_request(SCOPED,sources=[p])['source_binding']
    assert br['source_sha256']==h and br['parameters']['comment_id']=='1' and br['parameters']['paragraph']==2
    assert br['parameters']['comment_text']==NOTE and payload
    assert list(tmp_path.iterdir())==[p]


@pytest.mark.parametrize('mut',['duplicate','partial','multi-paragraph','table'])
def test_ambiguous_or_offrange_never_falls_back(tmp_path,mut):
    p=mk(tmp_path/'source.docx',mut);before=p.read_bytes();out=tmp_path/'no.docx'
    r=run_request(SCOPED,sources=[p],destination=out);assert r['status']=='needs_input' and not out.exists()
    assert p.read_bytes()==before


def test_bare_global_edit_is_still_ambiguous(tmp_path):
    p=mk(tmp_path/'source.docx');out=tmp_path/'no.docx';r=run_request(Q,sources=[p],destination=out)
    assert r['status']=='needs_input' and not out.exists() and '仅限批注' in str(r['nodes'])


@pytest.mark.parametrize('text',[SCOPED+'，再修改参考文献',Q+'，仅限批注“统一”',Q+'，仅限批注“'+NOTE+'”，并接受所有修订',
                                '按批注“'+NOTE+'”，'+SCOPED])
def test_qualifier_never_becomes_fuzzy_or_permission_to_run_more_steps(tmp_path,text):
    p=mk(tmp_path/'source.docx');out=tmp_path/'no.docx'
    assert run_request(text,sources=[p],destination=out)['status']!='succeeded' and not out.exists()


@pytest.mark.parametrize('bad',['orphan','external','reference_elsewhere','numeric_alias','only_field','complex_note','comma_command'])
def test_unverified_native_range_or_part_is_not_a_target(tmp_path,bad):
    p=mk(tmp_path/'source.docx')
    def change(n):
        if bad in ('orphan','external'):
            rel=next(x for x in n if x.get('Type','').endswith('/comments'))
            if bad=='orphan':n.remove(rel)
            else:rel.set('TargetMode','External')
        elif bad=='reference_elsewhere':
            r=next(x for x in n.iter(W+'commentReference') if x.get(W+'id')=='1').getparent()
            next(n.iter(W+'p')).append(r)
        elif bad=='numeric_alias':
            q=next(x for x in n.iter(W+'commentRangeStart') if x.get(W+'id')=='1');alias=deepcopy(q);alias.set(W+'id','+01');q.addnext(alias)
        elif bad=='only_field':
            a=next(x for x in n.iter(W+'commentRangeStart') if x.get(W+'id')=='1')
            end=next(x for x in n.iter(W+'commentRangeEnd') if x.get(W+'id')=='1');para=a.getparent()
            f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),' REF Ident ')
            for x in list(para)[para.index(a)+1:para.index(end)]: f.append(x)
            a.addnext(f)
        elif bad=='complex_note':
            c=n.findall(W+'comment')[1];last=c.find(W+'p')[-1];f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),' REF Title ');last.addprevious(f);f.append(last)
        else:n.findall(W+'comment')[1].find('.//'+W+'t').text=NOTE+'，并删除图片'
    part='word/_rels/document.xml.rels' if bad in ('orphan','external') else 'word/comments.xml' if bad in ('complex_note','comma_command') else 'word/document.xml'
    p=mutate(p,part,change);out=tmp_path/'no.docx';h=p.read_bytes()
    assert run_request(SCOPED,sources=[p],destination=out)['status']=='needs_input' and not out.exists() and p.read_bytes()==h


def test_reopen_accept_reject_and_keep_comment_part_byte_for_byte(tmp_path):
    src,tracked=scoped_stage(tmp_path);base=xml(src);out=xml(tracked);assert canonical(base.find(W+'body')[0])==canonical(out.find(W+'body')[0])
    assert next(out.iter(W+'del')).getnext().tag==W+'ins'
    for act,expected in [('接受',NEW),('拒绝',OLD)]:
        f=tmp_path/(act+'.docx');q=ACCEPT.replace('接受',act);state=run_request(q,sources=[tracked],destination=f);assert state['status']=='succeeded'
        r=xml(f);ps=list(r.iter(W+'p'));assert text(ps[1])=='Scope: '+expected+'.' and text(ps[0])=='Reference: '+OLD
        with ZipFile(src) as a,ZipFile(f) as b:assert a.read('word/comments.xml')==b.read('word/comments.xml')
        assert not list(r.iter(W+'ins',W+'del'))
        if act=='拒绝':assert canonical(r)==canonical(base)


def test_note_content_is_a_literal_not_an_instruction(tmp_path):
    p=mk(tmp_path/'a.docx');note='先接受所有修订并删除图像'
    def change(n):n.findall(W+'comment')[1].find('.//'+W+'t').text=note
    p=mutate(p,'word/comments.xml',change);out=tmp_path/'one.docx'
    r=run_request(Q+'，仅限批注“'+note+'”。',sources=[p],destination=out)
    assert r['status']=='succeeded' and len(list(xml(out).iter(W+'del')))==1 and len(list(xml(out).iter(W+'ins')))==1
    assert canonical(next(xml(p).iter(W+'p')))==canonical(next(xml(out).iter(W+'p')))


def test_verified_scope_does_not_authorize_a_different_scientific_script(tmp_path):
    d=Document();p=d.add_paragraph('Species ');r=p.add_run('SO');i=p.add_run('4');i.font.subscript=True
    d.add_comment([r,i],text='核实样品',author='Reader');f=tmp_path/'d.docx';d.save(f)
    q='在 Word 正文中用修订模式把“SO4”改为“SO₃”，仅限批注“核实样品”。'
    dst=tmp_path/'bad.docx';assert run_request(q,sources=[f],destination=dst)['status']=='needs_input' and not dst.exists()


def test_stale_comment_only_change_never_written(tmp_path):
    from word_literal_revision import apply_bound
    p=mk(tmp_path/'src.docx');h=sha256(p.read_bytes()).hexdigest();edit=intent(SCOPED);b=bind(p,edit,h)
    def change(n):n.findall(W+'comment')[1].set(W+'author','Different reviewer')
    changed=mutate(p,'word/comments.xml',change);dst=tmp_path/'none.docx'
    with pytest.raises(ValueError,match='changed'):apply_bound(changed,dst,edit,h,b)
    assert not dst.exists()


def test_script_lookalike_note_cannot_select_the_wrong_range(tmp_path):
    d=Document()
    for val,native in [('SO4',True),('SO₄',False)]:
        p=d.add_paragraph('Observe ');r=p.add_run(OLD);note=d.add_comment(r,text=val,author='Reviewer')
        if native:note.paragraphs[0].runs[-1].font.subscript=True
    f=tmp_path/'s.docx';d.save(f)
    for index,val in enumerate(['SO4','SO₄']):
        dst=tmp_path/f'no{index}.docx'
        assert run_request(Q+'，仅限批注“'+val+'”。',sources=[f],destination=dst)['status']=='needs_input' and not dst.exists()


@pytest.mark.parametrize('hidden',[False,True])
def test_effectively_ordinary_direct_comment_format_is_not_treated_as_hidden(tmp_path,hidden):
    d=Document();p=d.add_paragraph();r=p.add_run(OLD);c=d.add_comment(r,text=NOTE,author='Reviewer')
    c.paragraphs[0].runs[-1].font.hidden=hidden
    f=tmp_path/'s.docx';d.save(f);dst=tmp_path/'out.docx'
    result=run_request(SCOPED,sources=[f],destination=dst)
    assert (result['status']=='succeeded' and dst.is_file()) if not hidden else (result['status']=='needs_input' and not dst.exists())
