# SPDX-License-Identifier: MIT
"""Quoted complete wording is a selector, never a name fallback or a substring."""
from hashlib import sha256
from pathlib import Path
import sys

from pptx import Presentation
from pptx.util import Inches, Pt
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request, run_request
from named_label_edit import requested_edit
from edit_native import N, set_semantic_metadata

Q='只把第2页文字为“Cooling run”的文本框改成“Cooling trace”，保留原格式。'

def make(path, mode='simple'):
    p=Presentation()
    for page in (1,2):
        s=p.slides.add_slide(p.slide_layouts[6])
        def box(x,text):
            sh=s.shapes.add_textbox(Inches(x),Inches(1), Inches(3), Inches(.6))
            r=sh.text_frame.paragraphs[0].add_run();r.text=text;r.font.size=Pt(15);r.font.italic=True
            return sh
        target=box(.25,'Cooling run')
        other=box(4,'Cooling run width');other.name='Cooling run'
        if page!=2:continue
        if mode=='duplicate':other.text='Cooling run'
        if mode=='rich':
            r=target.text_frame.paragraphs[0].runs[0];r.text='Cooling '
            target.text_frame.paragraphs[0].add_run().text='run'
        if mode=='hidden':target._element.nvSpPr.cNvPr.set('hidden','1')
        if mode=='source':set_semantic_metadata(target,{'role':'source quantity'})
        if mode=='scene':set_semantic_metadata(target,{'scene_id':'trace-label','scene_type':'text','source_sha256':'0'*64})
        if mode=='alt':target._element.nvSpPr.cNvPr.set('descr','Authored description')
        if mode=='locked':
            from pptx.oxml.xmlchemy import OxmlElement
            locks=OxmlElement('a:spLocks');locks.set('noTextEdit','1');target._element.nvSpPr.cNvSpPr.append(locks)
        if mode=='nohit':target.text='Cooling history'
    p.save(path);return path

def test_single_source_brief_and_edit_select_text_not_an_object_named_like_it(tmp_path):
    f=make(tmp_path/'figure.pptx');old=f.read_bytes();dst=tmp_path/'edited.pptx'
    b=plan_request(Q,sources=f)['source_binding']
    assert b['state']=='bound_not_executed' and b['source_sha256']==sha256(old).hexdigest()
    assert b['parameters']['text_equals']=='Cooling run' and b['targets'][0]['name']!='Cooling run'
    assert run_request(Q,sources=f,destination=dst)['status']=='succeeded' and f.read_bytes()==old
    p=Presentation(dst);assert p.slides[0].shapes[0].text=='Cooling run'
    t=p.slides[1].shapes[0];assert t.text=='Cooling trace' and t.text_frame.paragraphs[0].runs[0].font.italic
    assert p.slides[1].shapes[1].text=='Cooling run width'

@pytest.mark.parametrize('kind',['duplicate','rich','hidden','source','scene','alt','locked','nohit'])
def test_ambiguity_no_fallback_and_protected_content_are_not_published(tmp_path,kind):
    p=make(tmp_path/'src.pptx',kind);dest=tmp_path/'bad.pptx'
    b=plan_request(Q,sources=p)['source_binding'];assert b['state']=='invalid_supplied_input' and not b.get('targets')
    receipt=run_request(Q,sources=p,destination=dest)
    assert receipt['status']!='succeeded' and not dest.exists()
    if kind=='scene':
        assert 'scene_workflow' in str(b.get('missing_inputs')) and 'baseline PPTX' in str(b.get('missing_inputs'))
    if kind=='locked':
        assert 'Locked label' in str(b.get('missing_inputs')) and 'scene_workflow' not in str(b.get('missing_inputs'))

@pytest.mark.parametrize('other',['several','repeat','wrong','missing','page','conflict','host'])
def test_exact_one_source_page_and_operation(tmp_path,other):
    a=make(tmp_path/'first.pptx');b=make(tmp_path/'another.pptx');d=tmp_path/'bad.pptx'
    src={'several':[a,b],'repeat':[a,a],'wrong':Path(__file__),'missing':[]}.get(other,a)
    q=Q.replace('第2页','') if other=='page' else Q
    args={'operations':[{'slide':1,'shape_id':2,'text':'other'}]} if other=='conflict' else {'allow_host':True} if other=='host' else {}
    assert run_request(q,sources=src,destination=d,**args)['status']!='succeeded' and not d.exists()
    if other in {'missing','page'}:assert plan_request(q,sources=src)['source_binding']['state']=='needs_input'

@pytest.mark.parametrize('q',[Q+'还要重画线。',Q.replace('文字为','包含'),Q.replace('”的文本框','的文本框'),Q.replace('文本框','图表系列')])
def test_no_partial_or_name_only_fallback(q):
    assert requested_edit(q) is None
