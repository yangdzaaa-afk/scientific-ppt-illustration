# SPDX-License-Identifier: MIT
"""Source baseline vs native frame, rotated ordinary text negative controls."""
from math import sin, cos, radians
from pathlib import Path
import sys

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from scene_compiler import SceneCompiler
from svg_import import import_svg
from svg_text_baseline import font_binding
from pptx_primitives import Canvas


def svg(mark):
    return '<svg width="640" height="400">'+mark+'</svg>'


def leaf(mark):
    return import_svg(svg(mark))['objects'][0]['children'][0]


@pytest.mark.parametrize('anchor,frac',[('start',0),('middle',.5),('end',1)])
@pytest.mark.parametrize('angle,scale,size',[(-90,.75,11),(36,1.65,24),(0,1,15)])
def test_rotate_local_box_about_the_two_dimensional_source_baseline(anchor,frac,angle,scale,size):
    g=leaf(f'<text transform="translate(210 160) rotate({angle}) scale({scale})" '
           f'x="12" y="16" font-size="9" text-anchor="{anchor}">g<tspan font-size="{size}">py</tspan></text>')['geometry']
    w,h=g['width'],g['height'];cx,cy=g['x']+w/2,g['y']+h/2
    c,s=cos(radians(angle)),sin(radians(angle))
    dx,dy=(frac-.5)*w,size*scale-h/2
    recovered=(cx+c*dx-s*dy,cy+s*dx+c*dy)
    assert recovered==pytest.approx((210+scale*(c*12-s*16),160+scale*(s*12+c*16)))
    assert g['alphabetic_top'] is True and [r['text'] for r in g['runs']]==['g','py']


def test_unmapped_single_face_preserved_but_ordered_stack_records_concrete_fallback(monkeypatch):
    from types import SimpleNamespace
    from font_metrics import FontFamilyUnavailable
    def fake(name):
        if name not in ('Face B','Face C'):raise FontFamilyUnavailable(name)
        return SimpleNamespace(family=name)
    monkeypatch.setattr('font_metrics.resolve_font',fake)
    single,meta=font_binding('"Private desk font"')
    assert single=='Private desk font' and meta['status']=='declared_name_not_probed'
    a,meta=font_binding("'Face A', Face B, Face C")
    assert a==meta['written']=='Face B' and meta['requested']==['Face A','Face B','Face C']
    assert meta['status']=='selected_fallback'
    assert font_binding('Face C, Face B')[0]=='Face C'
    assert font_binding('"serif"')[0]=='serif'  # quoted name, not a generic
    with pytest.raises(ValueError,match='None of the declared'):
        font_binding('Missing, Another Missing')
    def broken(name):raise ValueError('inventory failure')
    monkeypatch.setattr('font_metrics.resolve_font',broken)
    with pytest.raises(ValueError,match='inventory failure'):font_binding('Missing, Face B')


@pytest.mark.parametrize('css',["'abc, Face", 'Face A,', 'a,b,c,d,e,f,g,h,i','var(--font)', 'a'*513,'system-ui'])
def test_malformed_or_unbounded_stacks_not_guessed(css):
    with pytest.raises(ValueError):font_binding(css)


@pytest.mark.parametrize('trans',['scale(1.2 1)','skewX(15)','scale(-1 1)'])
def test_refuse_unrepresentable_native_text_transform(trans):
    with pytest.raises(ValueError):leaf(f'<text transform="{trans}" x="20" y="30">gQ</text>')


@pytest.mark.parametrize('y', [0,18,-5])
@pytest.mark.parametrize('angle',[0,-37])
def test_ordinary_and_explicitly_disabled_rotated_labels_keep_the_old_bottom_anchor(y,angle):
    mark=svg(f'<text x="30" y="{y}" font-family="Private font">gQ</text>')
    scene=import_svg(mark);node=scene['objects'][0]['children'][0]
    g=node['geometry'];g['y']=y;node['style']['text_rotation']=angle
    for mode in (None,False):
        if mode is None:g.pop('alphabetic_top',None)
        else:g['alphabetic_top']=mode
        c=SceneCompiler();prepared=c.prepare(scene)[3][0].children[0]
        assert len(prepared.geometry.payload)==7
        obj=c.compile(scene).objects[node['id']]
        assert obj.text_frame._txBody.bodyPr.get('anchor')=='b'
    g['alphabetic_top']=True
    c=SceneCompiler()
    assert c.prepare(scene)[3][0].children[0].geometry.payload[7] is True
    assert c.compile(scene).objects[node['id']].text_frame._txBody.bodyPr.get('anchor')=='t'


def test_scene_cannot_enable_baseline_on_a_default_box_or_a_multiline_frame():
    scene=import_svg(svg('<text x="42" y="66">g</text>'));node=scene['objects'][0]['children'][0]
    g=node['geometry']
    g['literal_text']=False
    with pytest.raises(ValueError,match='Alphabetic'):SceneCompiler().prepare(scene)
    g['literal_text']=True;g['text']=g['runs'][0]['text']='x\ny'
    with pytest.raises(ValueError,match='Alphabetic'):SceneCompiler().prepare(scene)
    with pytest.raises(ValueError,match='alphabetic_top'):
        Canvas().text('g','x',0,0,100,10,alphabetic_top=True)
