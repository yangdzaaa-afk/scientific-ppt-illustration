# SPDX-License-Identifier: MIT
from hashlib import sha256
from pathlib import Path
import json,sys
import pytest
import pymupdf
from PIL import Image
from io import BytesIO
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from paper_pdf_review import review
from scientific_ppt import main,plan_request,run_request
from test_native_panel_grid import donor
Q='检查这份最终 Figure PDF，列出低于 6 pt 的可提取文字，不修改文件'

def make(d,image_only=False):
    doc=pymupdf.open();p=doc.new_page(width=180*72/25.4,height=180)
    if image_only:
        b=BytesIO();Image.new('RGB',(30,20),'brown').save(b,'PNG');p.insert_image((20,20,70,60),stream=b.getvalue())
    else:
        for i,(text,pt) in enumerate([('UNDER',5.96),('EXACT',6),('ABOVE',6.04)]):
            p.insert_text((20,25+i*25),text,fontname='helv',fontsize=pt)
        p=doc.new_page(width=90*72/25.4,height=100)
        p.insert_text((10,20),'SMALLER',fontname='helv',fontsize=4.5)
    s=d/'actual.pdf';doc.save(s);doc.close();return s

def test_actual_pdf_measurement_before_display_rounding_all_pages(tmp_path,monkeypatch,capsys):
    src=make(tmp_path);old=src.read_bytes()
    import paper_pdf_review
    with monkeypatch.context() as guard:
        guard.setattr(paper_pdf_review,'_runs',lambda *a,**k:pytest.fail('discovery extracted results'))
        main(['--brief','--source',str(src),'--request',Q]);b=json.loads(capsys.readouterr().out)
    receipt=b['source_binding'];assert receipt['page_count']==2 and receipt['state']=='bound_not_executed'
    assert receipt['source_sha256']==sha256(old).hexdigest() and receipt['parameters']=={'min_pt':6,'relation':'strictly_below','pages':'all'}
    main(['--brief','--execute','--source',str(src),'--request',Q]);x=json.loads(capsys.readouterr().out)
    assert x['status']=='succeeded'
    r=x['result']['metadata']['report'];assert r==json.loads(json.dumps(review(src,min_pt=6))) and r['min_pt']==6
    bad=[(v['page'],v['span']['text'],v['span']['size_pt'])for v in r['review'] if v['issue']=='small_type']
    assert len(bad)==2 and bad[0][:2]==(1,'UNDER') and abs(bad[0][2]-5.96)<.001 and bad[1]==(2,'SMALLER',4.5)
    assert [v['below_user_threshold']for v in r['pages']]==[1,1] and [v['page_mm'][0] for v in r['pages']]==[180,90]
    assert src.read_bytes()==old and set(tmp_path.iterdir())=={src}


def test_no_default_floor_or_raster_inference(tmp_path):
    src=make(tmp_path,True);orig=review(src);assert orig['min_pt'] is None and 'type_review_scope' not in orig
    assert not any(v['issue']=='small_type' for v in orig['review'])
    r=run_request(Q,sources=[src])['artifacts']['result_1']['metadata']['report']
    p=r['pages'][0];assert p['extractable_spans']==0 and p['smallest_measured_pt'] is None and p['below_user_threshold']==0
    assert any(v['issue']=='no_accessible_text' for v in r['review'])


@pytest.mark.parametrize('text',[Q.replace('6 pt','0 pt'),Q.replace('6 pt','-1 pt'),Q.replace('6 pt','8 px'),
    Q.replace('低于','不超过'),Q.replace('6 pt','6 pt 或 8 pt'),Q.replace('这份最终','第2页的最终'),
    Q+'，并修改字号',Q+'，只统计图例'])
def test_no_implicit_threshold_unit_subset_or_edit(tmp_path,text):
    src=make(tmp_path)
    r=run_request(text,sources=src)
    assert r['status']!='succeeded' and set(tmp_path.iterdir())=={src}


@pytest.mark.parametrize('kind',['extra PDF','PPTX only','broken PDF','password','missing PDF'])
def test_wrong_source_not_reported_as_measured(tmp_path,kind):
    src=make(tmp_path);paths=[src]
    if kind=='extra PDF':b=tmp_path/'b.pdf';b.write_bytes(src.read_bytes());paths.append(b)
    if kind=='PPTX only':b=tmp_path/'plot.pptx';b.write_bytes(src.read_bytes());paths=[b]
    if kind=='broken PDF':src.write_bytes(b'not PDF')
    if kind=='missing PDF':paths=[]
    if kind=='password':
        with pymupdf.open(src) as doc:
            b=tmp_path/'locked.pdf';doc.save(b,encryption=pymupdf.PDF_ENCRYPT_AES_256,user_pw='fixture',owner_pw='fixture');paths=[b]
    r=plan_request(Q,sources=paths)['source_binding'];assert r['state']!='bound_not_executed'
    assert run_request(Q,sources=paths)['status']!='succeeded'


def test_physical_grid_width_offers_optional_unmeasured_handoff_not_a_gate(tmp_path,capsys):
    paths=[donor(tmp_path/f'p{i}.pptx',i)for i in (0,1)];opt=[x for p in paths for x in ('--source',str(p))]
    base='把这两份独立PPT组装成1×2论文Figure'
    for i,text in enumerate([base,base+'，图宽为180 mm']):
        main(['--brief','--request',text,*opt]);b=json.loads(capsys.readouterr().out)['source_binding']
        assert ('print_type_review' in b)==bool(i)
        dst=tmp_path/f'{i}.pptx';main(['--brief','--execute','--request',text,*opt,'--output',str(dst)])
        z=json.loads(capsys.readouterr().out);assert z['status']=='succeeded'
        rep=z['result']['metadata']['report']
        if i:
            h=rep['print_type_review'];assert h['status']=='not_measured_no_final_pdf' and h['threshold'] is None and h['page_width_mm']==180
            assert rep['visual_validation']=='not_run'
        else:assert 'print_type_review' not in rep
