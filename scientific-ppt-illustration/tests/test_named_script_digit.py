# SPDX-License-Identifier: MIT
"""Bind one whole existing scripted numeral; neither a global nor a whole-label edit."""
from pathlib import Path
from zipfile import ZipFile
import sys
import pytest
from lxml import etree as E
from pptx import Presentation
from pptx.util import Mm,Pt
from pptx.dml.color import RGBColor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import N,set_semantic_metadata
from named_script_digit import requested
from scientific_ppt import plan_request,run_request

Q='把第1页标签“Mark”中的上标12改为15，保留原格式。'
EN='On slide 1, change superscript 15 in label "Mark" back to 12, preserving formatting.'
A='{'+N['a']+'}';P='{'+N['p']+'}'
def fixture(p,mode):
    d=Presentation();slide=d.slides.add_slide(d.slide_layouts[6]);t=slide.shapes.add_textbox(Mm(20),Mm(25),Mm(70),Mm(12));t.name='Mark'
    v=[('M ',None),('12','34000'),(' P ',None),('12','-27000'),(' 12',None)]
    if mode=='plain':v[1]=('12','0')
    if mode=='unicode':v[1]=('¹²',None)
    if mode=='duplicate':v[3]=('12','28000')
    if mode=='inherited':v[3]=('12',None)
    if mode=='prefix':v[0]=('1','25000')
    if mode=='suffix':v[2]=('3 ',None)
    if mode=='invalid':v[1]=('12','high')
    if mode=='interior':v[1]=('112','34000')
    if mode=='single':v=[('12','35000')]
    for j,(text,b) in enumerate(v):
        r=t.text_frame.paragraphs[0].add_run();r.text=text;r.font.size=Pt(12+j);r.font.bold=bool(j%2);r.font.color.rgb=RGBColor(25+j*36,102,93);rp=r._r.get_or_add_rPr()
        if b is not None:rp.set('baseline',b)
        if mode=='link' and j==1:r.hyperlink.address='https://example.org/'
    if mode=='owner':set_semantic_metadata(t,{'id':'model_label','source_sha256':'pinned'})
    if mode=='hidden':t._element.nvSpPr.cNvPr.set('hidden','1')
    if mode=='locked':E.SubElement(t._element.nvSpPr.cNvSpPr,A+'spLocks',noTextEdit='true')
    if mode=='animated':slide._element.append(E.Element(P+'timing'))
    if mode=='field':t._element.txBody.find('a:p',N).append(E.Element(A+'fld'))
    if mode=='same_name':slide.shapes.add_textbox(Mm(5),Mm(6),Mm(16),Mm(8)).name='Mark'
    d.save(p);return p
def docs(f):
    with ZipFile(f) as z:return {n:z.read(n) for n in z.namelist()}
def test_named_saved_label_only_one_run_text_then_inverse(tmp_path):
    src=fixture(tmp_path/'source.pptx','ok');before=src.read_bytes();dst=tmp_path/'edit.pptx';back=tmp_path/'back.pptx'
    b=plan_request(Q,sources=[src])['source_binding'];assert b['mode']=='native_label_edit' and b['targets'][0]['run']==2 and b['targets'][0]['baseline']==34000
    assert run_request(Q,sources=[src],destination=dst)['status']=='succeeded'
    assert run_request(EN,sources=[dst],destination=back)['status']=='succeeded';a,n,r=map(docs,(src,dst,back));part='ppt/slides/slide1.xml'
    assert a.keys()==n.keys()==r.keys() and {k for k in a if a[k]!=n[k] or n[k]!=r[k]}<={part,'docProps/core.xml'}
    orig,after,restored=[E.fromstring(v[part]) for v in (a,n,r)];canonical=lambda x:E.tostring(x,method='c14n')
    assert canonical(orig)==canonical(restored)
    ts=after.findall('.//a:r/a:t',N);assert [n.text for n in ts]==['M ','15',' P ','12',' 12']
    ts[1].text='12';assert canonical(orig)==canonical(after) and src.read_bytes()==before
@pytest.mark.parametrize('mode',('plain','unicode','duplicate','inherited','prefix','suffix','invalid','interior','single','link','owner','hidden','locked','animated','field','same_name','missing','stale','same','multi','repeat','manual','assemble','host','inspect','extra_action','protected','missing_source','wrong_page'))
def test_never_rewrites_ambiguous_or_unqualified_number(tmp_path,mode):
    p=fixture(tmp_path/'source.pptx',mode);args={};paths=[p];q=Q;raw=p.read_bytes()
    if mode=='missing':q=q.replace('Mark','Unknown')
    if mode=='stale':q=q.replace('上标12','上标13')
    if mode=='same':q=q.replace('15','12')
    if mode=='multi':paths.append(fixture(tmp_path/'other.pptx','ok'))
    if mode=='repeat':paths.append(p)
    if mode=='manual':args['operations']=[{'slide':1,'name':'Mark','run':4,'text':'99'}]
    if mode=='assemble':args['assemble']=True
    if mode=='host':args['allow_host']=True
    if mode=='inspect':q='只检查这个请求，不改稿：'+q
    if mode=='extra_action':q=q.rstrip('。')+'，然后导出成PDF。'
    if mode=='protected':q=q.replace('保留原格式','保留上标12')
    if mode=='missing_source':paths=[]
    if mode=='wrong_page':q=q.replace('第1页','第3页')
    d=tmp_path/'out.pptx';assert run_request(q,sources=paths,destination=d,**args)['status']!='succeeded'
    assert not d.exists() and p.read_bytes()==raw
@pytest.mark.parametrize('q',['把第1页的标签“Mark”的文字改为“上标12改为15”','把第1页中原文为“上标12”的文本框改为“15”','把第1页的组“Item”向右移动 2 mm','计算 A 的下标和上标。'])
def test_not_a_named_script_digit_instruction(q):assert requested(q) is None

@pytest.mark.parametrize('literal', ['superscript 1 in "Q"', '标签"Q"中的上标12', 'subscript 7 in “Mark”'])
def test_run_syntax_in_literal_textbox_payload_stays_opaque(tmp_path,literal):
    from named_label_edit import requested_edit
    q1,q2=('“','”') if '“' not in literal else ('"','"')
    p=fixture(tmp_path/'rich.pptx','ok');d=Presentation(p)
    t=d.slides[0].shapes.add_textbox(Mm(20),Mm(45),Mm(70),Mm(8));t.name='Plain';t.text='Notice';d.save(p)
    for a,b,src,dst in [('Notice',literal,p,tmp_path/'changed.pptx'),(literal,'Notice',tmp_path/'changed.pptx',tmp_path/'restored.pptx')]:
        q=f'只把第1页文字为{q1}{a}{q2}的文本框改成{q1}{b}{q2}，保留原格式。'
        assert requested(q) is None
        assert requested_edit(q)=={'slide':1,'text_equals':a,'text':b}
        binding=plan_request(q,sources=[src])['source_binding']
        assert binding['targets'][0]['name']=='Plain' and 'script_digit' not in binding['parameters']
        assert run_request(q,sources=[src],destination=dst)['status']=='succeeded'
        reread=Presentation(dst).slides[0];assert reread.shapes[1].text==b
        assert reread.shapes[0].text==d.slides[0].shapes[0].text
