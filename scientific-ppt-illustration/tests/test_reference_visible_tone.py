# SPDX-License-Identifier: MIT
"""Source-registered, explicit-background visible RGB observations. No pigment inversion."""
from hashlib import sha256
from pathlib import Path
import json,sys
import pytest
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from figure_reconstruction import compare_regions
from reference_reconstruction import assess,main
from pptx import Presentation

def fixture(tmp_path):
    # Nonzero source crop, transparent/paper area, one source object lost in preview.
    src=Image.new('RGBA',(16,14),(45,55,65,0));src.paste((50,180,95,255),(6,6,8,8))
    # Paper + threshold 12 differences are excluded; threshold 13 is included.
    src.putpixel((8,6),(243,255,255,255));src.putpixel((9,6),(242,255,255,255))
    ref=tmp_path/'ref.png';src.save(ref)
    # Crop [4,4..12,12]; preview is page in exactly those source pixels.
    act=Image.new('RGB',(8,8),(255,255,255));act.paste((65,100,105),(2,2,4,4));act.putpixel((3,3),(255,255,255))
    exp=tmp_path/'preview.png';act.save(exp)
    return ref,exp,[4,4,8,8],{'mixed':[4,4,8,8],'paper':[4,4,2,2]}
def test_source_mask_and_sign_not_separate_source_and_preview_masks(tmp_path):
    r,e,roi,regions=fixture(tmp_path);opts={'mixed':'ffffff','paper':'FFFFFF'}
    baseline=compare_regions(r,e,roi,regions)
    out=compare_regions(r,e,roi,regions,tone_regions=opts)
    stripped=[{k:v for k,v in row.items() if k!='visible_tone'} for row in out]
    assert stripped==baseline # legacy metrics/order unchanged
    byname={row['region']:row['visible_tone'] for row in out};d=byname['mixed']
    assert d['sample_pixels']==5 and d['excluded_pixels']==59 and d['region_pixels']==64
    assert d['source_mean_rgb']==[88.4,195.0,127.0]
    assert d['preview_mean_rgb']==[141.0,162.0,165.0]
    assert d['preview_minus_source_mean_rgb']==[52.6,-33.0,38.0]
    assert byname['paper']['status']=='no_source_pixels_above_threshold' and 'source_mean_rgb' not in byname['paper']
def test_never_measures_an_unspecified_area(tmp_path):
    r,e,roi,regions=fixture(tmp_path)
    result=compare_regions(r,e,roi,regions,tone_regions={'paper':'ffffff'})
    assert 'visible_tone' not in next(i for i in result if i['region']=='mixed')
    for sel,reg in [({'nonexistent':'FFFFFF'},regions),({'mixed':'fff'},regions),({'mixed':(255,255,255)},regions),({},regions),({'row1-col1':'FFFFFF'},None)]:
        with pytest.raises(ValueError):compare_regions(r,e,roi,reg,tone_regions=sel)
    assert all('visible_tone' not in item for item in compare_regions(r,e,roi))
def test_actual_cli_binds_hashes_and_requires_stored_names(tmp_path,capsys):
    r,e,roi,regions=fixture(tmp_path);deck=tmp_path/'figure.pptx';p=Presentation();p.slides.add_slide(p.slide_layouts[6]);p.save(deck)
    digest=lambda f:sha256(f.read_bytes()).hexdigest()
    report={'figure_sha256':digest(deck),'sha256':digest(r),'delivery_mode':'Native','region_px':roi,'size_px':[16,14],'review_regions':regions}
    rp=tmp_path/'reconstruction.json';rp.write_text(json.dumps(report));q=['assess',str(deck),'--reference',str(r),'--preview',str(e)]
    original=[f.read_bytes() for f in (deck,r,e,rp)]
    main(q+['--tone-region','mixed=FFFFFF']);result=json.loads(capsys.readouterr().out)
    assert result['visual_fidelity']=='unverified' and 'visible_tone_boundary' in result
    assert [f.read_bytes() for f in (deck,r,e,rp)]==original
    with pytest.raises(SystemExit):main(q+['--tone-region','mixed=FFFFFF','--tone-region','mixed=123456'])
    with pytest.raises(ValueError):assess(deck,rp,tone_regions={'mixed':'FFFFFF'})
    with pytest.raises(ValueError):assess(deck,rp,reference=e,preview=e,tone_regions={'mixed':'FFFFFF'})
    rp.write_text(json.dumps({**report,'review_regions':{}}))
    with pytest.raises(ValueError):assess(deck,rp,reference=r,preview=e,tone_regions={'mixed':'FFFFFF'})
    rp.write_text(json.dumps({**report,'figure_sha256':'0'*64}))
    with pytest.raises(ValueError):assess(deck,rp,reference=r,preview=e,tone_regions={'mixed':'FFFFFF'})
def test_dark_author_background_and_opposite_sign(tmp_path):
    r=tmp_path/'dark.png';e=tmp_path/'render.png';a=Image.new('RGB',(30,20),'#102030');a.paste('#90A050',(5,5,9,9));a.save(r)
    a.paste('#7790A0',(5,5,9,9));a.save(e);row=compare_regions(r,e,[0,0,30,20],{'particle':[1,1,20,15]},tone_regions={'particle':'102030'})[0]
    assert row['visible_tone']['sample_pixels']==16 and row['visible_tone']['preview_minus_source_mean_rgb']==[-25,-16,80]

def test_work_limit_charges_overlaps_before_measuring(tmp_path):
    ref=tmp_path/'never-opened.png';reg={str(i):[0,0,2048,2048] for i in range(5)}
    with pytest.raises(ValueError,match='pixel budget'):
        compare_regions(ref,ref,[0,0,2048,2048],reg,tone_regions={key:'F1F1F1' for key in reg})

def test_preview_registered_to_crop_size_and_uniform_patch(tmp_path):
    a=Image.new('RGB',(32,28),'#F0F0F0');a.paste('#454D5A',(10,8,20,18));r=tmp_path/'ref.png';a.save(r)
    b=a.crop((8,6,24,22));b.paste('#6B5861',(2,2,12,12));p=tmp_path/'preview.png'
    b.resize((64,64),Image.Resampling.NEAREST).save(p)
    d=compare_regions(r,p,[8,6,16,16],{'center':[13,11,3,3]},tone_regions={'center':'F0F0F0'})[0]['visible_tone']
    assert d['sample_pixels']==9 and d['preview_minus_source_mean_rgb']==[38.0,11.0,7.0]
