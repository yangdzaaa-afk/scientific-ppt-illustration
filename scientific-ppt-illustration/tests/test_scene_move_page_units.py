# SPDX-License-Identifier: MIT
"""Physical slide distances are not raw x/y in a transformed source object."""
from hashlib import sha256
import json,sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from lxml import etree as E

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N
from scientific_ppt import run_request,plan_request
from pptx_primitives import U
from scene_workflow import plan_from_request,_apply_ops


def src(scale=1.6):
    return {'schema_version':1,'page':{'width':420,'height':260},
            'objects':[{'type':'rect','id':'Base','geometry':{'x':15,'y':35,'width':320,'height':155},'style':{'fill':'CCE1DF'}},
                       {'type':'ellipse','id':'Mark','geometry':{'x':61,'y':41,'width':20,'height':17},
                        'transform':{'scale':scale,'translate':[20,16]},'style':{'fill':'EEAA39'}},
                       {'type':'text','id':'Note','geometry':{'x':4,'y':5,'width':84,'height':24,'text':'sample'},
                        'layout':{'target':'Mark','target_anchor':'right','self_anchor':'left','offset':[9,4]}}]}


def slide(path):
    with ZipFile(path)as z:
        assert not any(k.startswith('ppt/media/') for k in z.namelist())
        return E.fromstring(z.read('ppt/slides/slide1.xml'))


def off(r,k):
    return r.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name=$k]]/p:spPr/a:xfrm/a:off',namespaces=N,k=k)[0]


@pytest.mark.parametrize('scale,query,axis,expected',[
    (1.62,'把 Mark 向右移动4毫米','x',144000),
    (.64,'把 Mark 向上移动6 mm','y',-216000),
    ('=zoom/2','把 Mark 向左移动6 px','x',-6*U),
    (1,'把 Mark 向下移动3毫米','y',108000)])
def test_reopen_physical_move_and_authored_label_preserve_a_real_manual_edit(tmp_path,scale,query,axis,expected):
    s=src(scale)
    if isinstance(scale,str):s['parameters']={'zoom':2.6}
    f=tmp_path/'source.json';f.write_text(json.dumps(s))
    deck=tmp_path/'original.pptx';paint=tmp_path/'paint.pptx'
    assert run_request('按这份场景方案原样生成可编辑的 PPT',sources=f,destination=deck)['status']=='succeeded'
    assert run_request('只把第1页形状“Base”的填充色改为 #6B839C',sources=deck,destination=paint)['status']=='succeeded'
    before=slide(paint);pins=[sha256(p.read_bytes()).digest() for p in (f,deck,paint)]
    params=plan_request(query,sources=[f,deck,paint])['source_binding']['parameters']
    if scale==1:assert 'page_space_moves' not in params
    else:
        frame,=params['page_space_moves']
        assert frame['id']=='Mark' and frame['axis']==axis and frame['page_delta_emu']==expected
        assert frame['source_scale']==pytest.approx(1.3 if isinstance(scale,str) else scale)
    dest=tmp_path/'result';r=run_request(query,sources=[f,deck,paint],destination=dest)
    assert r['status']=='succeeded'
    after=slide(dest/'updated.pptx')
    for k in ('Mark','Note'):
        a,b=off(before,k),off(after,k)
        assert abs(int(b.get(axis))-int(a.get(axis))-expected)<=1
        assert a.get('x' if axis=='y' else 'y')==b.get('x' if axis=='y' else 'y')
        b.set(axis,a.get(axis))
    assert E.tostring(before,method='c14n')==E.tostring(after,method='c14n')
    assert pins==[sha256(p.read_bytes()).digest() for p in (f,deck,paint)]
    revised=json.loads((dest/'input/revised.scene-ir.json').read_text())
    assert revised['objects'][2]['layout']==s['objects'][2]['layout']
    revised['objects'][1]['geometry'][axis]=s['objects'][1]['geometry'][axis]
    assert revised==s


def test_layout_offset_source_ops_and_unqualified_local_units_keep_their_existing_frame():
    s=src(.51);s['objects'][-1]['transform']={'scale':1.7}
    assert plan_from_request('把 Note 向右移动2毫米',s)['ops'][0]['dx']==2*(36000/U)
    assert plan_from_request('把 Mark 向右移动2',s)['ops'][0]['dx']==2
    moved=_apply_ops(s,[{'op':'move','id':'Mark','dx':2,'dy':3}])
    assert moved['objects'][1]['geometry']['x']==63 and moved['objects'][1]['geometry']['y']==44
    q='把 Mark 向右移动2毫米、上移3px'
    o=plan_from_request(q,s)['ops'][0]
    assert o['dx']==pytest.approx(2*(36000/U)/.51) and o['dy']==pytest.approx(-3/.51)


@pytest.mark.parametrize('bad',[0,-1,'unknown',False,{'zoom':1}])
def test_invalid_scale_does_not_bind_physical_operand(bad):
    with pytest.raises(ValueError):plan_from_request('把 Mark 向右移动4毫米',src(bad))


def test_nested_transform_unsupported_and_subemu_move_not_promised():
    s=src(.8);s['objects'][1]={'type':'group','id':'holder','children':[s['objects'][1]]}
    with pytest.raises(ValueError,match='nested'):plan_from_request('把 Mark 向右移动4毫米',s)
    s=src(.8)
    with pytest.raises(ValueError,match='nonzero'):plan_from_request('把 Mark 向右移动0.000001毫米',s)


def test_cancellation_cannot_turn_a_wrong_distance_into_success():
    s=src(1.6);mark=s['objects'][1]
    mark['geometry']['x']=10**16
    mark['transform']['translate'][0]=-1.6*10**16+80
    with pytest.raises(ValueError,match='source coordinate precision'):
        plan_from_request('把 Mark 向右移动4毫米',s)


def test_existing_manual_position_conflict_not_overwritten(tmp_path):
    from pptx import Presentation
    from pptx.util import Mm
    f=tmp_path/'s.json';f.write_text(json.dumps(src(1.6)))
    base=tmp_path/'original.pptx'
    assert run_request('按这份场景方案原样生成可编辑的 PPT',sources=f,destination=base)['status']=='succeeded'
    pres=Presentation(base)
    marker=next(shape for shape in pres.slides[0].shapes if shape.name=='Mark')
    marker.left+=Mm(2)
    latest=tmp_path/'real-manual.pptx';pres.save(latest)
    imm=sha256(latest.read_bytes()).digest()
    dest=tmp_path/'blocked';r=run_request('把 Mark 向右移动4毫米',sources=[f,base,latest],destination=dest)
    assert r['status']!='succeeded' and not (dest/'updated.pptx').exists()
    assert sha256(latest.read_bytes()).digest()==imm
