from pathlib import Path
from hashlib import sha256
import sys

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from svg_import import import_svg
from scientific_ppt import run_request
from edit_native import patch_pptx, read_inventory


def doc(dims, body='<rect id="sample" x="15" y="5" width="30" height="10" fill="#98632a"/>',
        box='viewBox="0 0 60 20"'):
    return f'<svg xmlns="http://www.w3.org/2000/svg" {dims} {box}>{body}</svg>'


@pytest.mark.parametrize('width,height', [('152.4mm','50.8mm'),('15.24cm','5.08cm'),
                         ('6in','2in'),('432pt','144pt'),('36pc','12pc'),('1.524e2mm','2in')])
def test_explicit_whole_document_unit_conversion(width, height):
    scene = import_svg(doc(f'width="{width}" height="{height}"'))
    assert scene['page']==pytest.approx({'width':540.,'height':180.})
    assert scene['metadata']['physical_root_dimensions']=={
        'width':width,'height':height,'applied_axes':['width','height'],'logical_pixels_per_inch':90}
    assert scene['objects']==import_svg(doc('width="540" height="180"'))['objects']


def test_mm_unified_pptx_physical_layout_and_independent_edit(tmp_path):
    source=tmp_path/'scientific.svg'
    source.write_text(doc('width="150mm" height="50mm"'))
    raw=source.read_bytes()
    target=tmp_path/'candidate.pptx'
    result=run_request('按这张参考图原样重建为可编辑原生PPT',sources=[source],destination=target)
    assert result['status']=='succeeded'
    report=result['artifacts']['result_1']['metadata']['report']
    assert report['source_svg_sha256']==sha256(raw).hexdigest()
    prs=Presentation(target)
    assert (prs.slide_width,prs.slide_height)==(5400000,1800000)
    row=next(r for r in read_inventory(target)['slides'][0]['shapes'] if 'svg:sample' in r.get('semantic_ids',[]))
    assert row['bounds_emu']==pytest.approx([1350000,450000,2700000,900000],abs=1)
    edited=tmp_path/'edited.pptx'
    patch_pptx(target,edited,[{'slide':1,'semantic_id':'svg:sample','fill_rgb':'117788'}])
    after=next(r for r in read_inventory(edited)['slides'][0]['shapes'] if 'svg:sample' in r.get('semantic_ids',[]))
    assert after['fill']['rgb']=='117788' and after['bounds_emu']==row['bounds_emu']
    assert source.read_bytes()==raw


@pytest.mark.parametrize('attrs,box,body',[
    ('width="8cm" height="4cm"','',None),('width="8cm"','',''),
    ('width="8cm" height="100px"','viewBox="0 0 80 40"',None),
    ('width="8cm"','viewBox="0 0 80 40"',None),
    ('width="100%" height="4cm"','viewBox="0 0 80 40"',None),
    ('width="0cm" height="4cm"','viewBox="0 0 80 40"',None),
    ('width="800000mm" height="4cm"','viewBox="0 0 80 40"',None),
    ('width="8mm" height="4cm"','viewBox="0 0 80 40"',None),
    ('width="80 mm" height="40mm"','viewBox="0 0 80 40"',None),
    ('width="8cm" height="4cm"','viewBox="0 0 80 40"','<rect width="1cm" height="8"/>'),
    ('width="8cm" height="4cm"','viewBox="0 0 80 40"','<symbol id="s"><rect width="1" height="8"/></symbol>'),
])
def test_no_implicit_units_or_broader_semantics(attrs,box,body):
    with pytest.raises(ValueError):
        import_svg(doc(attrs,body or '<rect width="1" height="8"/>',box))


def test_previous_overrides_and_unsized_views_remain_unchanged():
    dims=doc('width="8cm" height="4cm"')
    scene=import_svg(dims,width=200)
    assert scene['page']==pytest.approx({'width':200,'height':4/2.54*90})
    assert scene['metadata']['physical_root_dimensions']['applied_axes']==['height']
    for plain in (import_svg(dims,width=300,height=100),import_svg(doc('',box='viewBox="0 0 270 90"')),
                  import_svg(doc('',box=''))):
        assert 'physical_root_dimensions' not in plain['metadata']


def test_physical_size_at_both_native_page_limits():
    assert import_svg(doc('width="1422.4mm" height="2.54cm"'))['page']=={'width':5040.,'height':90.}
