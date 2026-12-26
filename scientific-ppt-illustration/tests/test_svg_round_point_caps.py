# SPDX-License-Identifier: MIT
"""A rendered point measurement may be an explicit zero-length line with a round cap."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import patch_pptx, read_inventory
from pptx_primitives import U
from scientific_ppt import run_request
from svg_import import import_svg


def doc(body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="360" height="220">{body}</svg>'


def by(rows,id):
    return next(s for s in rows if 'svg:'+id in s['semantic_ids'])


def test_occluded_port_is_editable_native_not_live_pen(tmp_path):
    source=tmp_path/'cell.svg'
    source.write_text(doc('<rect id="base" width="230" height="130" fill="#abc"/>'
        '<g id="ports" fill="none" color="#996633" stroke="currentColor" stroke-opacity=".6"'
        ' stroke-width="6" stroke-linecap="round" transform="translate(120 30) scale(-2 2)">'
        '<path id="p" d="M20 18 h0"/></g>'
        '<path id="clamp" d="M81 50h15v40H81Z" fill="#678"/>'))
    original=source.read_bytes()
    target=tmp_path/'cell.pptx'
    r=run_request('按参考图重建可编辑PPT',sources=[source],destination=target)
    assert r['status']=='succeeded'
    report=r['artifacts']['result_1']['metadata']['report']
    assert report['svg_point_caps']['count']==1 and report['source_svg_sha256']==sha256(original).hexdigest()
    with ZipFile(target) as z:assert not any(n.startswith('ppt/media/') for n in z.namelist())
    rows=read_inventory(target)['slides'][0]['shapes']
    port=by(rows,'p')
    assert port['geometry']=='ellipse' and port['fill']['rgb']=='996633'
    assert port['bounds_emu']==[74*U,60*U,12*U,12*U]
    assert port['fill']['transforms']==[{'type':'alpha','attributes':{'val':'60000'}}]
    assert port['line']['rgb'] is None and by(rows,'clamp') in rows[rows.index(port)+1:]
    edited=tmp_path/'edited.pptx';patch_pptx(target,edited,[{'slide':1,'semantic_id':'svg:p','fill_rgb':'116688'}])
    after=read_inventory(edited)['slides'][0]['shapes']
    assert by(after,'p')['fill']['rgb']=='116688' and by(after,'p')['bounds_emu']==port['bounds_emu']
    assert by(rows,'clamp')==by(after,'clamp') and by(rows,'base')==by(after,'base')
    assert source.read_bytes()==original


@pytest.mark.parametrize('form',[
    '<line x1="15" y1="25" x2="15" y2="25"/>',
    '<polyline points="15,25 15,25"/>',
    '<path d="M15 25v0"/>',
])
def test_explicit_open_point_forms_use_actual_source_width(form):
    s=import_svg(doc('<g stroke="#523" stroke-linecap="round" stroke-width="4">'+form+'</g>'))
    leaf=s['objects'][0]['children'][0]['children'][0]
    assert leaf['type']=='ellipse' and leaf['geometry']==dict(x=13,y=23,width=4,height=4)


@pytest.mark.parametrize('part',[
    '<path d="M15 25" stroke-linecap="round"/>',
    '<path d="M15 25h0" stroke-linecap="butt"/>',
    '<path d="M15 25h0" stroke-linecap="square"/>',
    '<path d="M15 25h0" stroke="none" stroke-linecap="round"/>',
    '<path d="M15 25h0z" stroke-linecap="round"/>',
    '<path d="M15 25h0" stroke-linecap="round" stroke-width="0"/>',
    '<path d="M15 25h0" stroke-linecap="round" stroke-width="0.05"/>',
    '<path d="M15 25h0" stroke-linecap="round" transform="scale(2 1)"/>',
    '<path d="M15 25h0.01" stroke-linecap="round"/>',
    '<path d="M15 25h0M17 26h0" stroke-linecap="round"/>',
    '<defs><clipPath id="c"><rect width="30" height="30"/></clipPath></defs>'
    '<path d="M15 25h0" stroke-linecap="round" clip-path="url(#c)"/>',
])
def test_unsupported_degeneracy_is_not_guessed_as_a_disc(part):
    # These shapes have no drawable centerline, deliberately unsupported cap
    # semantics, an existing subpixel/clip guard, or a non-similarity mapping.
    with pytest.raises(ValueError):
        import_svg(doc(part).replace('<svg xmlns=', '<svg fill="none" stroke="#423" xmlns=', 1))


def test_nonzero_stroke_and_plain_circle_are_unchanged():
    s=import_svg(doc('<path id="a" d="M2 2h.25" stroke-linecap="round" stroke="#fff"/>'
                     '<circle id="b" cx="30" cy="45" r="6" fill="#829"/>'))
    assert 'svg_point_caps' not in s['metadata']
    assert all(n['type']=='svg_path' for n in s['objects'][0]['children'])
