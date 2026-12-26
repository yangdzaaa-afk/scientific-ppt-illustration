# SPDX-License-Identifier: MIT
"""Paired image evidence for a bound reconstruction, never a fidelity sign-off."""
from hashlib import sha256
import json,sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from compare_reference import compare
from reference_reconstruction import assess,main


def fixture(d):
    ref=d/'ref.png';src=Image.new('RGBA',(40,28),(0,20,0,0))
    # Nonzero crop; known offset within it. A semitransparent red must be composited on white.
    src.paste((255,0,0,128),(14,11,18,14));src.save(ref)
    preview=d/'export.png';r=Image.new('RGB',(40,24),'white')
    r.paste((255,127,127),(12,6,20,12));r.save(preview)  # twice the ROI's resolution
    pptx=d/'figure.pptx';prs=Presentation();prs.slides.add_slide(prs.slide_layouts[6]);prs.save(pptx)
    def h(p):return sha256(p.read_bytes()).hexdigest()
    key='A/测量';boxes={key:[12,9,8,6],'blank':[22,15,4,4]}
    record={'delivery_mode':'Native','sha256':h(ref),'figure_sha256':h(pptx),'region_px':[8,8,20,12],
            'review_regions':boxes,'size_px':[40,28],'objects':[]}
    report=d/'reconstruction.json';report.write_text(json.dumps(record),'utf-8')
    return ref,preview,pptx,report,boxes


def test_cli_selected_regions_match_aligned_measurements_and_write_nothing_else(tmp_path,capsys):
    ref,pr,deck,report,boxes=fixture(tmp_path)
    old=assess(deck,reference=ref,preview=pr)
    assert 'comparison_panels' not in old
    path=tmp_path/'new'
    main(['assess',str(deck),'--reference',str(ref),'--preview',str(pr),'--panel-dir',str(path),
          '--panel-region','blank','--panel-region','A/测量'])
    actual=json.loads(capsys.readouterr().out);rows=actual.pop('comparison_panels')
    assert actual==old and old['visual_fidelity']=='unverified'
    assert [r['region'] for r in rows]==['blank','A/测量']
    assert [r['box_px'] for r in rows]==[boxes['blank'],boxes['A/测量']]
    assert sorted(p.name for p in path.iterdir())==['comparison-1.png','comparison-2.png']
    with Image.open(rows[1]['file']) as im:
        # 8x6 crop displayed 3x. Reference: target's local x2..5,y2..4.
        assert im.getpixel((5+3*3,32+3*3))==(255,127,127)
        assert im.getpixel((5+3,32+3))==(255,255,255)
        assert im.getpixel((5+110+20+3*3,32+3*3))[0]==255
    with Image.open(rows[0]['file']) as im:assert im.getpixel((5,32))==(255,255,255)
    with pytest.raises(FileExistsError):assess(deck,reference=ref,preview=pr,panel_regions=['blank'],panel_dir=path)


@pytest.mark.parametrize('names',[[],['missing'],['blank']*2,['blank']*9,'blank',[None]])
def test_invalid_requests_leave_no_panels(tmp_path,names):
    r,p,d,_,_=fixture(tmp_path);out=tmp_path/'panels'
    with pytest.raises(ValueError):assess(d,reference=r,preview=p,panel_regions=names,panel_dir=out)
    assert not out.exists()


@pytest.mark.parametrize('bad',['no preview','source mismatch','deck mismatch','missing report','no digest',
                                'no selected name','no directory','other aspect','subpixel region'])
def test_bound_inputs_and_sampling_guards(tmp_path,bad):
    r,p,d,report,boxes=fixture(tmp_path);rec=json.loads(report.read_text());out=tmp_path/'panels'
    args=dict(reference=r,preview=p,panel_regions=['blank'],panel_dir=out)
    if bad=='no preview':args['preview']=None
    if bad=='source mismatch':rec['sha256']='0'*64
    if bad=='deck mismatch':rec['figure_sha256']='0'*64
    if bad=='missing report':report.unlink()
    if bad=='no digest':rec.pop('figure_sha256')
    if bad=='no selected name':args['panel_regions']=None
    if bad=='no directory':args['panel_dir']=None
    if bad=='other aspect':Image.new('RGB',(2,5)).save(p)
    if bad=='subpixel region':rec['review_regions']['blank']=[12,9,.1,.1]
    if bad!='missing report':report.write_text(json.dumps(rec),'utf-8')
    with pytest.raises(ValueError):assess(d,**args)
    assert not out.exists()


def test_standalone_unbound_pair_no_subject_guess_or_hidden_alpha(tmp_path):
    ref=tmp_path/'src.png';preview=tmp_path/'p.png'
    Image.new('RGBA',(20,20),(0,0,0,0)).save(ref);Image.new('RGB',(40,40),'white').save(preview)
    out=tmp_path/'existing';out.mkdir();paths=compare(ref,preview,out)
    assert paths==[str(out/'comparison-1.png')]
    with Image.open(paths[0]) as im:
        assert im.getpixel((5,32))==im.getpixel((135,32))==(255,255,255)
    with pytest.raises(FileExistsError):compare(ref,preview,out)
