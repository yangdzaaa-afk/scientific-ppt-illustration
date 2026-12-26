# SPDX-License-Identifier: MIT
"""Real repository plate and separate scalar controls (no Word/PowerPoint/VESTA host)."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

from docx import Document
from docx.shared import Inches
from PIL import Image
import pymupdf
import pytest

SKILL=Path(__file__).resolve().parents[1];sys.path.insert(0,str(SKILL/"scripts"))
from scientific_ppt import main,plan_request
from word_placed_pdf_type import inspect, parameters
from paper_pdf_review import review

G=SKILL.parent/"docs/gallery/publication-study"
Q='只读检查单页 Figure PDF，按 Word 中图片“Figure S1”的实际放置尺寸，列出低于 9 pt 的可提取文字，不修改文件。'
H=lambda f:sha256(f.read_bytes()).hexdigest()


def test_real_plate_in_si_is_not_the_source_size_audit(capsys,monkeypatch):
    pdf=G/'plate.pdf';word=G/'SI-with-equations.docx';pins=[H(pdf),H(word)]
    import paper_pdf_review
    with monkeypatch.context() as c:
        c.setattr(paper_pdf_review,'_runs',lambda *a,**k:pytest.fail('discovery must not extract projected results'))
        plan=plan_request(Q,sources=[word,pdf])['source_binding']
    assert plan['parameters']['drawing']=='Figure S1' and plan['parameters']['inputs']['word']['sha256']==pins[1]
    main(['--execute','--brief','--request',Q,'--source',str(word),'--source',str(pdf)])
    result=json.loads(capsys.readouterr().out);assert result['status']=='succeeded' and result['result']['metadata']['host_started']is False
    r=result['result']['metadata']['report'];assert [r['pdf']['sha256'],r['word']['sha256']]==pins==[H(pdf),H(word)]
    assert r['exact_whole_page_rgb'] and r['word']['rgb_sha256']==r['pdf']['render_rgb_sha256'] and r['word']['pixels']==[1800,1060]
    assert r['word']['frame_mm'][0]==pytest.approx(152.4) and r['pdf']['page_mm'][0]==pytest.approx(180,abs=.0001)
    assert r['extractable_spans']==6 and [v['text'].replace('\xa0',' ') for v in r['below']]==['CO* / A','CO* / B','CO* / C']
    for v in r['below']:
        assert v['source_pt']==10 and v['placed_pt_range']==pytest.approx([8.46667,8.46667],abs=.0001)
    assert r['final_manuscript_pdf_measured'] is False and r['boundary_count']==0
    assert not any(v['issue']=='small_type' for v in review(pdf,min_pt=9)['review'])


def sample(tmp_path,mode):
    p=tmp_path/'plot.pdf';w=tmp_path/'paper.docx'
    with pymupdf.open()as doc:
        page=doc.new_page(width=144,height=72)
        if mode!='no_text':
            for x,t,size in [(4,'A',11.92),(45,'B',12),(90,'C',12.08)]:
                page.insert_text((x,24),t,fontsize=size)
        if mode=='invisible':page.insert_text((10,60),'OCR',fontsize=2,render_mode=3)
        pix=page.get_pixmap(matrix=pymupdf.Matrix(3,3),alpha=False).tobytes('png');doc.save(p)
    if mode=='wrong_pixel':
        im=Image.open(BytesIO(pix)).convert('RGB');im.putpixel((0,0),(254,254,254));b=BytesIO();im.save(b,'PNG');pix=b.getvalue()
    document=Document();copies=2 if mode=='duplicate' else 1
    for _ in range(copies):
        pic=document.add_picture(BytesIO(pix),width=Inches(1),height=Inches(.75 if mode=='stretch' else .49997 if mode=='edge' else .5))
        pic._inline.docPr.set('name','Figure S1')
    document.save(w)
    return p,w


@pytest.mark.parametrize('mode,below,edge,reason', [
 ('half',1,0,None), ('edge',1,1,None), ('stretch',None,None,'picture_or_page_aspect_not_uniform'),
 ('duplicate',None,None,'no_unique_ordinary_named_word_picture'),('wrong_pixel',None,None,'source_page_render_differs_from_word_picture'),
 ('invisible',None,None,'nonpainting_source_text_cannot_establish_placed_label_sizes'),('no_text',None,None,'no_extractable_source_spans')])
def test_projection_requires_exact_artwork_and_reports_axis_boundary(tmp_path,mode,below,edge,reason):
    pdf,word=sample(tmp_path,mode);r=inspect(pdf,word,parameters(Q.replace('9 pt','6 pt')),{f:H(f) for f in (pdf,word)})
    assert r.get('reason')==reason and r.get('below_count')==below and r.get('boundary_count')==edge
    if reason:assert r['status']=='projection_unverified' and r['review_required']
    else:assert [x['text']for x in r['below']]==['A']


@pytest.mark.parametrize('q',[Q.replace('9 pt','0 pt'),Q.replace('9 pt','9 px'),Q.replace('低于','不超过'),
 Q.replace('9 pt','9 pt 或 10 pt'),Q.replace('不修改文件','并改为 8 pt'),Q.replace('可提取文字','所有栅格文字'),
 Q.replace('Word 中','Word 正文和 SI 中')])
def test_no_implicit_size_unit_additional_operation_or_second_manuscript(q):
    assert parameters(q).get('issue')


def test_no_source_font_measurement_for_unmatched_copy(tmp_path,monkeypatch):
    import paper_pdf_review
    p,w=sample(tmp_path,'wrong_pixel')
    monkeypatch.setattr(paper_pdf_review,'_runs',lambda *a,**k:pytest.fail('must not project from an unmatched source'))
    assert inspect(p,w,parameters(Q),{f:H(f)for f in (p,w)})['status']=='projection_unverified'
