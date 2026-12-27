# SPDX-License-Identifier: MIT
"""Translate a saved native subassembly in page axes, not reflected/rotated local axes."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest
from lxml import etree as E
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Mm
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import N,patch_pptx,set_semantic_metadata
from scientific_ppt import plan_request,run_request
from test_named_group_move import assert_only_translation

Q='把第1页的组“Relay”向右移动8毫米。'

def make(path,orientation,variant=None):
    prs=Presentation();page=prs.slides.add_slide(prs.slide_layouts[6]);s=page.shapes
    outer=s.add_group_shape();outer.name='Frame';middle=outer.shapes.add_group_shape();middle.name='Tray'
    target=middle.shapes.add_group_shape();target.name='Relay'
    rect=lambda shapes,x:shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(x),Mm(22),Mm(8),Mm(9))
    first=rect(target.shapes,34);first.name='Cell';last=rect(target.shapes,58);last.name='Probe'
    edge=target.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(42),Mm(26.5),Mm(58),Mm(26.5))
    edge.begin_connect(first,3);edge.end_connect(last,1);edge.name='Internal link'
    fixed=rect(outer.shapes,81);fixed.name='Bench'
    if variant=='crossing':edge.end_connect(fixed,1)
    xo=outer._element.grpSpPr.xfrm; xm=middle._element.grpSpPr.xfrm
    if orientation in ('turn','combined'):outer.rotation=90;outer.width*=2;outer.height*=2
    if orientation=='flip':xo.set('flipH','true');outer.width*=3
    if orientation=='combined':xm.set('flipV','true');middle.width*=2;middle.height*=2
    if orientation=='half':outer.rotation=180
    if variant=='skewed':outer.width+=Mm(1)
    if variant=='not_right_angle':outer.rotation=39
    if variant=='malformed_flip':xo.set('flipH','maybe')
    if variant=='missing_frame_origin':xo.remove(xo.chOff)
    if variant=='ambiguous_frame':xo.append(deepcopy(xo.ext))
    if variant=='singular':xo.chExt.set('cx','0')
    if variant=='three_d':outer._element.grpSpPr.append(E.Element('{'+N['a']+'}scene3d'))
    if variant=='pinned':set_semantic_metadata(target,{'kind':'computed-material','id':'relay'})
    if variant=='alternate':
        fixed._element.addnext(E.Element('{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent'))
    if variant=='slide_frame':
        slide_xf=deepcopy(xo);page.shapes._spTree.grpSpPr.append(slide_xf)
    prs.save(path);return path

@pytest.mark.parametrize('frame,delta',[
    ('turn',(0,-144000)),('flip',(-96000,0)),('combined',(0,72000)),('half',(-288000,0)),
    ('plain',(288000,0))])
def test_exact_existing_parent_frame_with_internal_scientific_bindings(tmp_path,frame,delta):
    src=make(tmp_path/'drawing.pptx',frame);raw=src.read_bytes();out=tmp_path/'edited.pptx';undo=tmp_path/'restored.pptx'
    proof=plan_request(Q,sources=[src])['source_binding']
    assert proof['state']=='bound_not_executed' and proof['parameters']['move_mm']==[8,0]
    assert run_request(Q,sources=[src],destination=out)['status']=='succeeded'
    assert_only_translation(src,out,'Relay',delta)
    assert run_request(Q.replace('右','左'),sources=[out],destination=undo)['status']=='succeeded'
    assert_only_translation(out,undo,'Relay',tuple(-v for v in delta))
    assert src.read_bytes()==raw

@pytest.mark.parametrize('case',('crossing','skewed','not_right_angle','malformed_flip','missing_frame_origin',
    'ambiguous_frame','singular','three_d','pinned','slide_frame','alternate','fractional'))
def test_cannot_resolve_exact_scope_or_frame_without_reconstruction(tmp_path,case):
    src=make(tmp_path/'source.pptx','turn',case);raw=src.read_bytes();out=tmp_path/'output.pptx'
    q=Q if case!='fractional' else Q.replace('8毫米','0.00001毫米')
    assert not plan_request(q,sources=[src])['source_binding'].get('targets')
    assert run_request(q,sources=[src],destination=out)['status']!='succeeded'
    assert not out.exists() and src.read_bytes()==raw

def test_single_leaf_does_not_inherit_whole_group_qualification(tmp_path):
    src=make(tmp_path/'source.pptx','turn');dest=tmp_path/'forbidden.pptx'
    with pytest.raises(ValueError,match='unrotated'):patch_pptx(src,dest,[{'slide':1,'name':'Bench','move_mm':[2,0]}])
    assert not dest.exists()
