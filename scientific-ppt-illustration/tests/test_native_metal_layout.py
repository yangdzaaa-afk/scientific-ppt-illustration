# SPDX-License-Identifier: MIT
"""The selection frame, not a 3D effects envelope or a safety bound, owns layout anchors."""
import json
from pathlib import Path
import sys
from pptx import Presentation
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import run_request
from pptx_primitives import U


def sphere(key,x,y,r,shadow):
    return {'id':key,'type':'sphere_material','geometry':{'frame':{'center':[x,y],'radius':r},
        'material':{'material':'metal','base_rgb':'5C7999'},
        'appearance':{'kind':'native_metal',**({} if shadow is None else {'shadow':shadow}),
                      # Even a transparent but editable shadow participates in the group frame.
                      'shadow_opacity':0}}}


def rect(key,layout):
    return {'id':key,'type':'rect','geometry':{'x':0,'y':0,'width':2,'height':2},'layout':layout}


def compile_(tmp,objects):
    src=tmp/'scene.json';out=tmp/'scene.pptx'
    src.write_text(json.dumps({'schema_version':1,'page':{'width':600,'height':400},'objects':objects}))
    result=run_request('按这份场景方案原样生成可编辑的 PPT',sources=[src],destination=out)
    assert result['status']=='succeeded',result
    return {s.name:s for s in Presentation(out).slides[0].shapes}


def box(s):
    return tuple(n/U for n in (s.left,s.top,s.left+s.width,s.top+s.height))


def positions(box):
    l,t,r,b=box;cx,cy=(l+r)/2,(t+b)/2
    return dict(center=(cx,cy),left=(l,cy),right=(r,cy),top=(cx,t),bottom=(cx,b),
                top_left=(l,t),top_right=(r,t),bottom_left=(l,b),bottom_right=(r,b))


@pytest.mark.parametrize('shadow',[True,False,None])
def test_all_layout_anchors_match_saved_native_frame(tmp_path,shadow):
    cx,cy,r=201.37,142.9,41.125;bead=sphere('bead',cx,cy,r,shadow)
    group_box=(cx-r,cy-r,cx+r,cy+r*(1 if shadow is False else 1.06))
    anchors=positions(group_box)
    marks=[rect(key,{'self_anchor':'center','target':'bead','target_anchor':key}) for key in anchors]
    native=compile_(tmp_path,[bead,*marks])
    b=native['bead']; assert box(b)==pytest.approx(group_box,abs=2/U)
    assert len(b.shapes)==(1 if shadow is False else 2)
    assert box(b.shapes[-1])==pytest.approx((cx-r,cy-r,cx+r,cy+r),abs=2/U)
    assert b.shapes[-1]._element.xpath('./p:spPr/a:scene3d/a:lightRig')
    for k,p in anchors.items():
        assert positions(box(native[k]))['center']==pytest.approx(p,abs=2/U)
        assert positions(box(native[k]))['center']==pytest.approx(positions(box(b))[k],abs=2/U)


def test_nested_frames_and_chained_component_alignment(tmp_path):
    pair={'id':'pair','type':'group','children':[sphere('a',0,7,18.5,False),sphere('b',40,8,30.25,True)],
          'transform':{'translate':[95.125,115.75],'scale':1.24}}
    after=sphere('after',0,0,22.125,False)
    after['layout']={'self_anchor':'left','target':'pair','target_anchor':'right','offset':[9,0]}
    mark=rect('mark',{'target':'after','target_anchor':'bottom','self_anchor':'top','offset':[0,4]})
    native=compile_(tmp_path,[pair,after,mark])
    p=positions(box(native['pair']))['right'];a=positions(box(native['after']))
    assert a['left']==pytest.approx((p[0]+9,p[1]),abs=2/U)
    b=positions(box(native['mark']))['top']
    assert b==pytest.approx((a['bottom'][0],a['bottom'][1]+4),abs=2/U)
    assert [s.name for s in native['pair'].shapes]==['a','b']
