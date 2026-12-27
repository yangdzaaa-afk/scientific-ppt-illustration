# SPDX-License-Identifier: MIT
"""A stored group coordinate frame is not a crop around its children."""
from copy import deepcopy
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree as E
from pptx import Presentation
from pptx.util import Mm
from pptx.enum.shapes import MSO_SHAPE
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import N
from panel_child_frames import protrusions,slide_coordinate_frame
from scientific_ppt import run_request,plan_request
from test_saved_panel_order import fixture,q

def group(x,y,w,h,ox,oy,cw,ch,*,attrs=''):
    return E.fromstring(f'<p:grpSp xmlns:p="{N["p"]}" xmlns:a="{N["a"]}"><p:nvGrpSpPr><p:cNvPr id="1" name="group"/></p:nvGrpSpPr><p:grpSpPr><a:xfrm {attrs}><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/><a:chOff x="{ox}" y="{oy}"/><a:chExt cx="{cw}" cy="{ch}"/></a:xfrm></p:grpSpPr></p:grpSp>')
def leaf(x,y,w,h,*,attrs=''):
    return E.fromstring(f'<p:sp xmlns:p="{N["p"]}" xmlns:a="{N["a"]}"><p:nvSpPr><p:cNvPr id="2" name="tab"/></p:nvSpPr><p:spPr><a:xfrm {attrs}><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm></p:spPr></p:sp>')

@pytest.mark.parametrize('attr,expected',[
    ('',[88,24,24,12]),('flipH="1"',[8,24,24,12]),('flipV="true"',[88,104,24,12]),
    ('rot="5400000"',[94,18,12,24]),('rot="-5400000"',[94,18,12,24])])
def test_reflections_and_rotated_child_frames(attr,expected):
    root=group(10,20,100,100,0,0,100,100,attrs=attr if 'flip' in attr else '')
    root.append(leaf(78,4,24,12,attrs=attr if 'rot' in attr else ''))
    result=protrusions(root,[10,20,100,100]);assert result==[('tab',expected)]

def test_nested_nonzero_child_origins_nonuniform_scales_and_fractional_outward_rounding():
    root=group(20,40,30,50,6,7,60,100)
    child=group(46,11,24,30,3,5,16,30)
    child.append(leaf(17,8,7,3));root.append(child)
    # nested: x 67..77.5, y 14..17; page x 50.5..55.75 y 43.5..45.
    assert protrusions(root,[20,40,30,50])==[('tab',[50,43,6,2])]

def test_nested_quarter_rotation_about_group_center_not_leaf_center():
    root=group(0,0,40,40,0,0,40,40)
    child=group(12,12,20,20,0,0,20,20,attrs='rot="5400000"')
    child.append(leaf(5,-14,6,5));root.append(child)
    assert protrusions(root,[0,0,40,40])==[('tab',[41,17,5,6])]

def test_arbitrary_rotation_conservative_and_anisotropic_rotation_refuses():
    g=group(0,0,100,100,0,0,100,100)
    g.append(leaf(88,42,18,6,attrs='rot="2370000"'))
    assert protrusions(g,[0,0,100,100])==[('tab',[87,35,20,20])]
    g.find('p:grpSpPr/a:xfrm/a:ext',N).set('cx','150')
    with pytest.raises(ValueError,match='anisotropic'):protrusions(g,[0,0,150,100])

def test_anisotropic_rotated_subgroup_never_guessed_but_halfturn_commutes():
    g=group(0,0,100,100,0,0,100,100)
    nested=group(10,10,30,20,0,0,10,10,attrs='rot="2700000"')
    nested.append(leaf(0,0,20,10));g.append(nested)
    with pytest.raises(ValueError,match='anisotropic'):protrusions(g,[0,0,100,100])
    nested.find('p:grpSpPr/a:xfrm',N).set('rot','10800000')
    assert protrusions(g,[0,0,100,100])==[('tab',[-20,10,60,20])]

def test_protruding_members_stay_separate_not_a_giant_occupied_rectangle():
    g=group(10,10,100,100,0,0,100,100)
    g.append(leaf(90,4,20,4));g.append(leaf(6,96,4,20))
    assert protrusions(g,[10,10,100,100])==[('tab',[100,14,20,4]),('tab',[16,106,4,20])]

@pytest.mark.parametrize('variant,reason',[('missing','transform'),('zero','Degenerate'),('huge','range'),('foreign','Unknown native'),('budget','Too many'),('depth','nesting')])
def test_malformed_or_unqualified_group_not_guessed(variant,reason):
    g=group(0,0,100,100,0,0,100,100);el=leaf(98,0,8,8);g.append(el)
    if variant=='missing':el.find('p:spPr',N).clear()
    if variant=='zero':g.find('p:grpSpPr/a:xfrm/a:chExt',N).set('cx','0')
    if variant=='huge':el.find('p:spPr/a:xfrm/a:ext',N).set('cy',str(10**16))
    if variant=='foreign':g.append(E.Element('{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent'))
    if variant=='budget':
        for _ in range(128):g.append(deepcopy(el))
    if variant=='depth':
        n=g
        for _ in range(24):
            a=group(0,0,100,100,0,0,100,100);n.append(a);n=a
    with pytest.raises(ValueError,match=reason):protrusions(g,[0,0,100,100])

def test_slide_coordinate_map_must_not_rescale_the_declared_page():
    p='{'+N['p']+'}';rt=E.Element(p+'sld');tree=E.SubElement(E.SubElement(rt,p+'cSld'),p+'spTree')
    props=group(10,20,30,60,10,20,30,60).find('p:grpSpPr',N);tree.append(props);slide_coordinate_frame(rt)
    props.find('a:xfrm/a:chOff',N).set('x','9')
    with pytest.raises(ValueError,match='slide coordinate frame'):slide_coordinate_frame(rt)

@pytest.mark.parametrize('variant',['clip-after','safe-overhang','fixed-descendant'])
def test_public_reorder_checks_both_moving_and_fixed_descendants(tmp_path,variant):
    pr=Presentation(fixture(tmp_path));s=pr.slides[0].shapes;g=s[2]
    if variant=='fixed-descendant':
        g=s.add_group_shape();g.name='Stationary';g.shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(125),Mm(53),Mm(11),Mm(8))
    original=deepcopy(g._element.grpSpPr.xfrm)
    x={'clip-after':60,'safe-overhang':70,'fixed-descendant':20}[variant]
    tab=g.shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(x),Mm(28),Mm(8),Mm(7));tab.name='RegistrationTab'
    g._element.grpSpPr.replace(g._element.grpSpPr.xfrm,original)
    src=tmp_path/'new.pptx';pr.save(src);raw=src.read_bytes();dst=tmp_path/'edited.pptx'
    rec=plan_request(q(),sources=[src])['source_binding'];r=run_request(q(),sources=[src],destination=dst)
    assert src.read_bytes()==raw
    if variant!='safe-overhang':
        assert rec['state']=='invalid_supplied_input' and 'RegistrationTab' in rec['input_issue']
        assert r['status']!='succeeded' and not dst.exists();return
    assert rec['state']=='bound_not_executed' and r['status']=='succeeded'
    plate,=[item for item in rec['targets'] if item['body']=='Plate']
    assert plate['protruding_member_frames']==1 and plate['frame_examples'][0]['name']=='RegistrationTab'
    assert plate['frame_examples'][0]['after_emu']==[Mm(5),Mm(28),Mm(8),Mm(7)]
    with ZipFile(src) as a,ZipFile(dst) as b:
        assert a.namelist()==b.namelist()
        assert all(a.read(k)==b.read(k) for k in a.namelist() if k not in ('ppt/slides/slide1.xml','docProps/core.xml'))
