# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from edit_native import patch_pptx, read_inventory
from scientific_ppt import run_request
from svg_clip import ClipOptions
from svg_import import import_svg


def svg(body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="260" height="130">{body}</svg>'


def symbol(body, attrs='', box='viewBox="0 0 20 10"'):
    return f'<symbol id="cell" {box} {attrs}>{body}</symbol>'


def use(attrs='', size='width="40" height="40"', href='#cell'):
    return f'<use href="{href}" {size} {attrs}/>'


def test_default_hidden_clips_to_instance_not_viewbox_and_native_edit(tmp_path):
    pytest.importorskip('shapely')
    source=tmp_path/'ref.svg';deck=tmp_path/'ref.pptx';edited=tmp_path/'edited.pptx'
    body='<rect id="liquid" x="-5" y="0" width="30" height="4"/>'
    source.write_text(svg('<defs>'+symbol(body)+'</defs>'+
        use('id="sample" x="20" y="25" fill="#208899"')+
        use('id="blank" x="95" y="35" fill="#dd9422"',size='width="80" height="20"')+
        '<text x="20" y="95">Sample</text>'))
    original=source.read_bytes()
    state=run_request('按这张参考图原样重建为可编辑原生PPT',sources=[source],destination=deck)
    assert state['status']=='succeeded',state
    def liquids(path):
        return [r for r in read_inventory(path)['slides'][0]['shapes'] if 'svg:liquid' in r['semantic_ids']]
    old=liquids(deck)
    assert [r['fill']['rgb'] for r in old]==['208899','DD9422']
    assert [[v/10160 for v in r['bounds_emu']] for r in old]==[[20,35,40,8],[105,35,60,8]]
    assert len({r['shape_id'] for r in old})==2
    with pytest.raises(ValueError):
        patch_pptx(deck,edited,[{'slide':1,'semantic_id':'svg:liquid','fill_rgb':'3377CC'}])
    assert not edited.exists()
    patch_pptx(deck,edited,[{'slide':1,'within_semantic_id':'svg:sample','semantic_id':'svg:liquid','fill_rgb':'3377CC'}])
    assert [r['fill']['rgb'] for r in liquids(edited)]==['3377CC','DD9422']
    assert [r['bounds_emu'] for r in liquids(edited)]==[r['bounds_emu'] for r in old]
    with ZipFile(deck) as z, ZipFile(edited) as w:
        assert not any(f.startswith('ppt/media/') for f in z.namelist())
        assert [f for f in z.namelist() if z.read(f)!=w.read(f)]==['ppt/slides/slide1.xml']
    assert source.read_bytes()==original


def test_visible_overflow_none_scaling_and_local_use_in_symbol():
    source=svg('<defs><rect id="leaf" x="3" y="2" width="2" height="1"/>'+
        symbol('<g><use href="#leaf" x="2"/></g>',attrs='overflow="visible" preserveAspectRatio="none"')+
        '</defs>'+use('x="5" y="6" transform="translate(2 1)"',size='width="40" height="30"'))
    scene=import_svg(source)
    node=scene['objects'][0]
    while node['type']=='group':node=node['children'][0]
    assert node['geometry']['matrix']==[2.,0.,0.,3.,11.,7.]
    assert len(node['metadata']['instance_path'])==2
    assert 'clipping' not in scene['metadata']


def test_symbol_viewport_intersects_explicit_ancestor_clip(tmp_path):
    pytest.importorskip('shapely')
    raw=svg('<defs><clipPath id="window"><rect x="5" y="0" width="20" height="80"/></clipPath>'+
        symbol('<rect id="band" x="-20" y="0" width="80" height="10"/>')+
        '</defs><g clip-path="url(#window)">'+use('x="10" y="0"')+'</g>')
    source=tmp_path/'mask.svg';source.write_text(raw);deck=tmp_path/'mask.pptx'
    assert run_request('按参考图重建可编辑PPT',sources=[source],destination=deck)['status']=='succeeded'
    leaf=next(r for r in read_inventory(deck)['slides'][0]['shapes'] if 'svg:band' in r['semantic_ids'])
    # Instance viewport clips x to [10,50], the ancestor then intersects [5,25].
    assert [v/10160 for v in leaf['bounds_emu']]==[10.,10.,15.,20.]


def test_nested_visible_symbol_inherits_instance_paint_and_alignment():
    inner='<symbol id="small" viewBox="5 5 10 10" overflow="visible"><circle id="dot" cx="10" cy="10" r="2"/></symbol>'
    outer=symbol(use('x="5" y="0"',size='width="10" height="10"',href='#small'),
                 attrs='overflow="visible" preserveAspectRatio="xMinYMax meet"')
    scene=import_svg(svg('<defs>'+inner+outer+'</defs>'+use('x="20" y="5" fill="#664422"',size='width="60" height="40"')))
    n=scene['objects'][0]
    while n['type']=='group':n=n['children'][0]
    assert n['geometry']['matrix']==[3.,0.,0.,3.,20.,0.]
    assert n['style']['fill']=='664422' and len(n['metadata']['instance_path'])==2


def test_nested_declarations_and_budget_do_not_recurse_silently():
    nested=symbol('<g>'+use()+'</g>',attrs='overflow="visible"')
    with pytest.raises(ValueError,match='circular'):import_svg(svg('<defs>'+nested+'</defs><rect width="5" height="4"/>'))
    source=svg('<defs>'+symbol('<rect id="r" width="5" height="5"/>',attrs='overflow="visible"')+'</defs>'+use()*4)
    with pytest.raises(ValueError,match='expanded node budget'):import_svg(source,max_elements=9)
    source=source.replace('overflow="visible"','overflow="hidden"')
    pytest.importorskip('shapely')
    with pytest.raises(ValueError,match='budget'):import_svg(source,clip_options=ClipOptions(max_instances=1))


@pytest.mark.parametrize('definition,inst',[
    (symbol('<circle r="3"/>',box=''),use()),
    (symbol('<circle r="3"/>'),use(size='width="50%" height="20"')),
    (symbol('<circle r="3"/>'),use(size='width="0" height="20"')),
    (symbol('<circle r="3"/>'),use(size='width="20"')),
    (symbol('<circle r="3"/>',box='viewBox="0 0 -1 20"'),use()),
    (symbol('<circle r="3"/>',attrs='preserveAspectRatio="xMidYMid slice"'),use()),
    (symbol('<circle r="3"/>',attrs='overflow="auto"'),use()),
    (symbol('<circle r="3"/>',attrs='refX="10"'),use()),
    (symbol('<text x="1" y="5">label</text>'),use()),
    (symbol('<image href="data:image/png,not-a-raster"/>'),use()),
    (symbol('<circle r="3"/>'),use(href='external.svg#cell')),
    ('<rect id="cell" width="5" height="5"/>',use()),
    ('<linearGradient id="a"><stop offset="0"/><stop offset="1"/></linearGradient>'+
     symbol('<rect width="4" height="3" fill="url(#a)"/>',attrs='overflow="visible"'),use()),
])
def test_unknown_geometry_paint_and_implicit_viewports_refused(definition,inst):
    with pytest.raises(ValueError):import_svg(svg('<defs>'+definition+'</defs>'+inst))
