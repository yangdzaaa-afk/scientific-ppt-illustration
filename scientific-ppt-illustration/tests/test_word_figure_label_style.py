# SPDX-License-Identifier: MIT
"""A raw digit with unresolved Word placement cannot select or disambiguate a picture."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree as E
from PIL import Image
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.shared import Cm
from docx.oxml import OxmlElement
from pptx import Presentation
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_scripts import W
from linked_figure_identity import verify
from figure_sync import bindings
from scientific_ppt import run_request,plan_request
from word_figure_label_style import _possible


def field_style(root,key):
    return next(n for n in root.iter(W+'style') if n.get(W+'styleId')==key)


def sample(tmp,case,*,kind='Figure',competitor=False):
    img=tmp/'old.png';repl=tmp/'new.png';Image.new('RGB',(60,30),'blue').save(img);Image.new('RGB',(60,30),'orange').save(repl)
    d=Document();d.add_heading('Methods',1)
    def pic(name):
        d.add_picture(str(img),width=Cm(2))._inline.docPr.set('name',name)
    sty=d.styles.add_style('IdentifierBase',WD_STYLE_TYPE.CHARACTER);child=d.styles.add_style('IdentifierChild',WD_STYLE_TYPE.CHARACTER);child.base_style=sty
    pprop=sty.element.get_or_add_rPr()
    if case=='color' or case=='history' or case=='variant':
        x=OxmlElement('w:color');x.set(W+'val','A52433');pprop.append(x)
    elif case in ('raised','title'):
        sty.font.superscript=True
    elif case=='hidden':sty.font.hidden=True
    elif case=='sub':sty.font.subscript=True
    elif case=='web':pprop.append(OxmlElement('w:webHidden'))
    elif case=='position':
        x=OxmlElement('w:position');x.set(W+'val','4');pprop.append(x)
    pic('First');p=d.add_paragraph(style='Caption')
    if case=='title':
        p.add_run(kind+'\u00a012. Signal in cm');p.add_run('2').style=child
    else:
        p.add_run(kind+'\u00a01');r=p.add_run('2');r.style=child;p.add_run('. Observations.')
        if case=='history':
            hist=OxmlElement('w:rPrChange');hist.set(W+'id','7');hist.set(W+'author','Collaborator')
            prior=OxmlElement('w:rPr');prior.append(OxmlElement('w:vanish'));hist.append(prior);r._r.get_or_add_rPr().append(hist)
    if competitor:
        d.add_paragraph('Not the first slot.');pic('Second');d.add_paragraph(kind+' 1. Second trace.',style='Caption')
    orig=tmp/'created.docx';d.save(orig);src=tmp/'test.docx'
    with ZipFile(orig) as a,ZipFile(src,'w') as b:
        variants=E.fromstring(a.read('word/stylesWithEffects.xml'))
        for key in (sty.style_id,child.style_id):variants.append(deepcopy(field_style(d.styles.element,key)))
        if case=='variant':field_style(variants,sty.style_id).find(W+'rPr').append(OxmlElement('w:vanish'))
        for item in a.infolist():b.writestr(item,E.tostring(variants) if item.filename=='word/stylesWithEffects.xml' else a.read(item.filename))
    return src,repl


@pytest.mark.parametrize('case',['raised','hidden','sub','web','position','variant','color','history','title'])
def test_real_binding_never_folds_uncertain_digit(case,tmp_path):
    src,repl=sample(tmp_path,case);dst=tmp_path/'out.docx';q='把 Word 图 12 换成这张新图，保留图注和交叉引用'
    old=src.read_bytes();plan=plan_request(q,sources=[src,repl]);r=run_request(q,sources=[src,repl],destination=dst)
    ok=case in ('color','history','title')
    assert plan['source_binding']['state']==('bound_not_executed' if ok else 'invalid_supplied_input')
    assert r['status']==('succeeded' if ok else 'needs_input') and dst.exists()==ok
    if not ok:assert 'caption_label_style' in str(plan)
    assert src.read_bytes()==old


@pytest.mark.parametrize('kind',['Scheme','Figure'])
@pytest.mark.parametrize('case',['raised','color'])
def test_shared_native_slide_binding_reads_the_actual_word_label(tmp_path,kind,case):
    src,_=sample(tmp_path,case,kind=kind)
    prs=Presentation();s=prs.slides.add_slide(prs.slide_layouts[6]);s.name=kind+' 12';s.shapes.add_picture(str(tmp_path/'old.png'),0,0)
    path=tmp_path/'figures.pptx';prs.save(path)
    if case=='raised':
        with pytest.raises(ValueError,match='caption_label_style'):bindings(src,path,[s.name])
    else:assert bindings(src,path,[s.name])[0]['drawing']=='First'


@pytest.mark.parametrize('case',['hidden','color'])
def test_registered_main_caption_never_overrides_an_uncertain_figure_number(tmp_path,case):
    src,_=sample(tmp_path,case);record={'source':src.name,'role':'main','sha256':sha256(src.read_bytes()).hexdigest(),'image':{'name':'First'}}
    if case=='hidden':
        with pytest.raises(ValueError,match='caption_label_style'):verify(tmp_path,{'main.docx':record},'12')
    else:assert verify(tmp_path,{'main.docx':record},'12')['requested']=='12'


def test_wrong_possible_competitor_is_not_selected_by_exact_looking_neighbor(tmp_path):
    src,repl=sample(tmp_path,'hidden',competitor=True);dst=tmp_path/'no.docx'
    r=run_request('把 Word 图 1 换成这张新图，保留图注',sources=[src,repl],destination=dst)
    assert r['status']=='needs_input' and not dst.exists()


@pytest.mark.parametrize('raw,maybe,wanted,match',[
    ('112',[True,False,False],'12',True),('112',[True,False,False],'11',False),
    ('120',[False,True,True],'1',True),('120',[False,True,True],'10',True),
    ('120',[False,True,True],'2',False),('120',[False,False,True],'12',True)])
def test_competing_owner_only_when_mandatory_digit_order_is_preserved(raw,maybe,wanted,match):
    assert _possible(zip(raw,maybe),wanted)==match


def test_cannot_drop_an_ordinary_leading_digit_to_invent_a_competitor(tmp_path):
    src,repl=sample(tmp_path,'hidden',competitor=True);d=Document(src)
    for p in d.paragraphs:
        if p.text.startswith('Figure\u00a012.'):p.runs[0].text='Figure 4'
        elif p.text=='Figure 1. Second trace.':p.runs[0].text='Figure 2. Second trace.'
    d.save(src)
    # The first label is raw 42; even if its styled 2 is suppressed it is
    # still 4, never 2. The real second slot remains independently editable.
    out=tmp_path/'candidate.docx';r=run_request('把 Word 图 2 换成这张新图，保留图注',sources=[src,repl],destination=out)
    assert r['status']=='succeeded' and r['artifacts']['result_1']['metadata']['report']['drawing']=='Second'


def test_uncertain_multi_digit_run_is_not_dropped_one_digit_at_a_time():
    assert not _possible([('4',False),('20',True)],'40')
    assert _possible([('4',False),('20',True)],'420')
    assert _possible([('4',False),('20',True)],'4')


@pytest.mark.parametrize('hidden',[False,True])
def test_hidden_gap_between_a_period_and_digit_is_not_a_whole_figure_label(tmp_path,hidden):
    src,repl=sample(tmp_path,'hidden');d=Document(src);p=next(p for p in d.paragraphs if p.style.name=='Caption')
    p.clear();p.add_run('Figure 1.');gap=p.add_run(' ')
    if hidden:gap.style='IdentifierChild'
    p.add_run('2. Measurements.');d.save(src);out=tmp_path/'candidate.docx'
    r=run_request('把 Word 图 1 换成这张新图，保留图注',sources=[src,repl],destination=out)
    assert r['status']==('needs_input' if hidden else 'succeeded') and out.exists()!=hidden
