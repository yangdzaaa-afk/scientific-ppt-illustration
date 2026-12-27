# SPDX-License-Identifier: MIT
"""Only source-bound even-odd openings with certified separate curved boundaries."""
from pathlib import Path
from zipfile import ZipFile
import sys

import pytest
from lxml import etree as E

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_import import import_svg
from svg_paths import parse_svg_path
from svg_nested_curves import resolve_nested_curves
from scientific_ppt import run_request
from edit_native import _metadata,_identity,N

pytest.importorskip('shapely')
RECT='M2 2H98V98H2Z'
# Deliberately same winding: the source relies on evenodd, not direction.
def ellipse(x,y,rx,ry):
    return (f'M{x} {y-ry} Q{x+rx} {y-ry} {x+rx} {y} Q{x+rx} {y+ry} {x} {y+ry} '
            f'Q{x-rx} {y+ry} {x-rx} {y} Q{x-rx} {y-ry} {x} {y-ry}Z')
HOLE=ellipse(48,50,28,30)
ISLAND=ellipse(48,50,12,9)
matrix=(1,0,0,1,0,0)

def doc(path,rule='evenodd',extra='',mark=''):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="105" height="110">'
            f'<rect id="detector" x="12" y="12" width="70" height="60" fill="#F0A42B"/>'
            f'<g fill-rule="{rule}" {extra}><path id="plate" d="{path}" fill="#3A5E7B" {mark}/></g>'
            f'<rect id="clamp" x="55" y="31" width="18" height="12" fill="#8598AA"/></svg>').encode()
def target(scene):return scene['objects'][0]['children'][1]['children'][0]

@pytest.mark.parametrize('d,depths',[
    (RECT+HOLE,[0,1]),(HOLE+ISLAND+RECT,[1,2,0]),
    (RECT+ellipse(24,40,10,12)+ellipse(73,55,11,20),[0,1,1])])
@pytest.mark.parametrize('extra',['','transform="matrix(-.95 .2 .05 1.1 100 1)"'])
def test_holes_remain_one_path_no_control_point_flattening_or_layer_reordering(d,depths,extra):
    scene=import_svg(doc(d,extra=extra,mark='fill-opacity=".64"'))
    o=target(scene); rec=o['metadata']['svg_compound_fill']
    assert rec['contour_depths']==depths and rec['native_grid_topology_verified']
    assert rec['holes']==sum(n%2 for n in depths) and rec['islands']==sum(n%2==0 for n in depths)
    assert o['type']=='path' and o['metadata']['source_id']=='plate'
    have=o['geometry']['commands'];want=parse_svg_path(d)
    for op in 'MLCQZ':
        assert sum(r[0]==op for r in have)==sum(r[0]==op for r in want)
    assert o['style']['fill']==['3A5E7B',64.0]
    assert [obj['metadata']['source_id'] for obj in scene['objects'][0]['children']]==['detector',None,'clamp']

@pytest.mark.parametrize('d,rule,attr,reason',[
    (RECT+HOLE[:-1],'evenodd','','closed'),
    (RECT+ellipse(98,30,10,10),'evenodd','','separation or nesting'),
    (RECT+ellipse(88,30,10,10),'evenodd','','separation or nesting'),
    (RECT+ellipse(87.995,30,10,10),'evenodd','','separation or nesting'),
    (RECT+ellipse(110,40,5,12),'evenodd','','nested opening'),
    (RECT+'M10 25 Q25 8 50 80L30 15L11 82Z','evenodd','','star-shaped|monotonicity'),
    (RECT+'M20 38 C100 40 -30 35 35 38 L35 64 L20 64 Z','evenodd','','star-shaped|monotonicity'),
    (RECT+HOLE,'nonzero','','simple straight'),
    (RECT+HOLE,'evenodd','stroke="black"','original stroke'),
    (RECT+'M30 45 a15 15 0 1 1 30 0 a15 15 0 1 1 -30 0Z','evenodd','','simple straight'),
    (RECT+HOLE+'M20 20 Z','evenodd','','closed'),
    (RECT+HOLE*16,'evenodd','','2..16'),
    (RECT+HOLE*26,'evenodd','','command budget')])
def test_inconclusive_contact_open_arc_legacy_and_budget_refuse(d,rule,attr,reason):
    with pytest.raises(ValueError,match=reason):import_svg(doc(d,rule=rule,mark=attr))

def test_new_certificate_validates_its_own_arithmetic_and_rounding():
    commands=parse_svg_path(RECT+HOLE)
    with pytest.raises(ValueError,match='arithmetic'):
        resolve_nested_curves(commands,(2e6,0,0,1,0,0),100)
    with pytest.raises(ValueError,match='command budget'):resolve_nested_curves(commands,matrix,3)
    # The raw separation exceeds .01 but the actual local native path grid
    # puts this axis-aligned tangency guard exactly at .01. Native recheck
    # must reject, not normalize/snap the source to a coarser grid.
    d='M0 0H1V1H0Z '+ellipse(.5,.5,.48991,.3)
    with pytest.raises(ValueError,match='separation or nesting'):
        resolve_nested_curves(parse_svg_path(d),matrix,128)

def test_reversal_keeps_asymmetric_cubic_controls_and_the_implicit_closing_edge():
    d='M20 20 L53 19 C58 21 65 26 67 37 L57 47 L20 48 Z'
    rows,_=resolve_nested_curves(parse_svg_path(RECT+d),matrix,128)
    assert rows[-7:]==[['Z'],['M',20,48],['L',57,47],['L',67,37],
                        ['C',65,26,58,21,53,19],['L',20,20],['Z']]

def test_undeclared_compound_and_straight_evenodd_stay_on_existing_routes():
    for src,kind in [(doc(RECT+HOLE,rule='inherit'),'svg_path'),
                     (doc(RECT+'M20 20H70V70H20Z'),'path')]:
        o=target(import_svg(src))
        assert o['type']==kind
        assert o['metadata'].get('svg_compound_fill',{}).get('representation') is None

def test_public_file_request_edit_and_reopen_keep_original_background_and_opposite_windings(tmp_path):
    source=tmp_path/'layer.svg';source.write_bytes(doc(RECT+HOLE+ISLAND))
    deck=tmp_path/'initial.pptx';edited=tmp_path/'after.pptx'
    assert run_request('按参考图重建可编辑PPT',sources=[source],destination=deck)['status']=='succeeded'
    assert run_request('只把第1页形状“svg:plate”的填充色改为 #B25346',sources=[deck],destination=edited)['status']=='succeeded'
    def read(path):
        with ZipFile(path) as z:
            assert not any(n.startswith('ppt/media/') for n in z.namelist())
            return E.fromstring(z.read('ppt/slides/slide1.xml'))
    before,after=read(deck),read(edited)
    leaves=after.xpath('.//p:sp',namespaces=N)
    assert [_metadata(_identity(n))['metadata']['source_id'] for n in leaves]==['detector','plate','clamp']
    shape=leaves[1]; p,=shape.findall('p:spPr/a:custGeom/a:pathLst/a:path',N)
    assert len(p.findall('a:quadBezTo',N))==8 and len(p.findall('a:close',N))==3
    rings=[]
    for op in p:
        tag=E.QName(op).localname
        if tag=='moveTo':rings.append([])
        if tag!='close':
            node=op[-1];rings[-1].append(tuple(int(node.get(k)) for k in 'xy'))
    def sign(ring):
        return sum(x*v-y*u for (x,y),(u,v) in zip(ring,ring[1:]+ring[:1]))>0
    assert [sign(r) for r in rings]==[True,False,True]
    color=shape.find('p:spPr/a:solidFill/a:srgbClr',N)
    assert color.get('val')=='B25346'
    color.set('val','3A5E7B')
    assert E.tostring(before,method='c14n')==E.tostring(after,method='c14n')
