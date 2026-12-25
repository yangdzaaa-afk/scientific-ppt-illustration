# SPDX-License-Identifier: MIT
"""Geometry-only positive/negative controls; no external artwork or inferred species."""
from pathlib import Path
import sys

from PIL import Image, ImageDraw
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_scene import decompose


def read(tmp_path, draw):
    image=Image.new('RGB',(600,360),'white')
    draw(ImageDraw.Draw(image))
    path=tmp_path/'authored.png';image.save(path)
    return decompose(path)


def plot(d,x,y,w,h):
    d.rectangle((x,y,x+w,y+h),outline='#334252',width=2)
    d.line([(x+6,y+h-8),(x+w*.3,y+h*.45),(x+w*.6,y+h*.65),(x+w-5,y+9)],fill='#496CB3',width=3)


def test_crossing_assembly_is_not_split_by_a_thin_load_bearing_member(tmp_path):
    def scene(d):
        d.line((293,12,293,348), fill='#343D4B',width=5)
        for y in [55,110,175,248,306]:
            d.ellipse((219,y-17,370,y+18),fill='#85909C')
            d.line((291,y,480,y-21),fill='#324351',width=10)
        d.line((122,25,122,330),fill='#51687B',width=12)
        d.line((122,110,293,180),fill='#9B3523',width=13)
    r=read(tmp_path,scene)
    assert len(r['review_regions'])==1 and not r['cuts']
    assert any(x['axis']=='x' and x['reason']=='foreground_crosses_or_adjoins_rule' and
               x['crossing_fraction']>.15 for x in r['cut_hypotheses'])


def test_two_by_two_separate_plot_frames_and_shared_legend(tmp_path):
    def scene(d):
        for y in [14,160]:
            for x in [24,330]:plot(d,x,y,238,108)
        d.line((5,302,595,302),fill='black',width=2)
        for x in [110,280,452]:
            d.ellipse((x,321,x+14,335),fill='red');d.line((x+21,328,x+60,328),fill='#43525A',width=4)
    r=read(tmp_path,scene)
    assert len([k for k in r['review_regions'] if k.startswith('panel-')])==4
    assert 'shared-band-candidate' in r['review_regions']
    assert {x['axis'] for x in r['cuts']}=={'x','y'}
    assert all(x['reason']=='independent_plot_or_tile_geometry' for x in r['cut_hypotheses'] if x['status']=='used')


def test_true_two_plots_with_shared_thin_axis_near_foot(tmp_path):
    def scene(d):
        for x in [25,340]:plot(d,x,45,232,240)
        # The common axis is not a central connecting arrow.
        d.line((15,329,583,329),fill='#333333',width=2)
    r=read(tmp_path,scene)
    assert len(r['cuts'])==1 and r['cuts'][0]['axis']=='x'
    assert 253<r['cuts'][0]['at_px']<345
    assert 'shared-band-candidate' not in r['review_regions']


def test_a_white_seam_in_a_sparse_illustration_is_not_panel_proof(tmp_path):
    def scene(d):
        d.ellipse((35,100,235,260),fill='#9B6362')
        d.ellipse((359,92,561,266),fill='#768587')
    r=read(tmp_path,scene)
    assert len(r['review_regions'])==1 and not r['cuts']
    assert any(x['evidence']=='gutter' and x['status']=='review_only' and
               x['reason']=='blank_gap_alone_is_ambiguous' for x in r['cut_hypotheses'])


def test_separate_rectangular_tiles_are_retained(tmp_path):
    def scene(d):
        for x,color in [(15,'#7295A1'),(336,'#9A6F5C')]:
            d.rectangle((x,27,x+250,311),fill=color)
            d.ellipse((x+74,98,x+170,201),fill='#C9C9C9')
    r=read(tmp_path,scene)
    assert len(r['review_regions'])==2 and r['cuts'][0]['evidence']=='gutter'


def test_attached_neutral_circle_is_only_a_geometry_hint(tmp_path):
    def scene(d):
        d.line((40,124,321,162),fill='#617085',width=16)
        d.ellipse((62,80,158,176),fill='#767676')
        d.ellipse((244,109,340,205),fill='#9C9C9C')
        # Shadows and a partial covering foreground guide.
        d.ellipse((73,86,104,107),fill='#9F9F9F')
        d.line((258,108,258,207),fill='#394D60',width=4)
        d.rectangle((390,80,465,155),fill='#A2A2A2')
    r=read(tmp_path,scene)
    candidates=r['circular_arc_hints']['candidates']
    for cx,cy in [(110,128),(292,157)]:
        assert any(abs(x+w/2-cx)<13 and abs(y+h/2-cy)<13 and 73<w<115
                   for x,y,w,h in (row['box_px'] for row in candidates))
    assert not any(abs(x+w/2-427)<16 and abs(y+h/2-118)<16
                   for x,y,w,h in (row['box_px'] for row in candidates))
    assert all('element' not in row and 'swatch_index' not in row and row['supported_octants']>=6
               for row in candidates)
    assert not r['mark_detection']['counts_are_an_object_inventory']
    assert not r['circular_arc_hints']['exhaustive']


def test_noisy_texture_and_empty_input_have_bounded_nonclaims(tmp_path):
    # Seeded, independent adjacent pixel intensity at detector resolution.
    from random import Random
    rng=Random(411)
    im=Image.frombytes('L',(208,151),bytes(rng.randrange(256) for _ in range(208*151))).convert('RGB')
    p=tmp_path/'noise.png';im.save(p)
    r=decompose(p)['circular_arc_hints']
    assert r['status']=='busy_texture_review_manually' and r['candidates']==[]
    p=tmp_path/'tiny.png';Image.new('RGB',(20,20),'white').save(p)
    assert decompose(p)['circular_arc_hints']['status']=='image_too_small'


def test_axes_and_tick_labels_of_one_plot_are_not_a_panel_or_shared_legend(tmp_path):
    def scene(d):
        d.line((126,20,126,307),fill='black',width=2)
        d.line((126,306,598,306),fill='black',width=2)
        for y in range(35,301,29):
            d.rectangle((54,y,105,y+8),fill='#65727B')
            d.line((121,y,131,y),fill='black',width=2)
        for x in range(142,594,48):
            d.line((x,302,x,312),fill='black',width=2)
            d.rectangle((x-7,322,x+8,329),fill='#65727B')
        d.line([(128,281),(198,248),(332,171),(470,189),(580,56)],fill='#384A89',width=5)
    r=read(tmp_path,scene)
    assert len(r['review_regions'])==1 and not r['cuts']
    assert 'shared-band-candidate' not in r['review_regions']
    assert any(x['reason']=='possible_plot_axis' for x in r['shared_band_hypotheses'])
