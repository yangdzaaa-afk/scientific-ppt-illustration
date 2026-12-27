# SPDX-License-Identifier: MIT
import json
from hashlib import sha256
from pathlib import Path
import sys

import pytest
from PIL import Image, ImageDraw
np=pytest.importorskip('numpy');pytest.importorskip('scipy');measure=pytest.importorskip('skimage.measure')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_visible_polygons import EDGE_METHOD,extract,selected_plan


def tapered(tmp,face,*,ring=False):
    # Two unrelated inclinations and widths. Vertices here are source artwork,
    # not hints given to the extractor; the control below is a separate patch.
    pts=[
        [(291.61,111.85),(75.25,30.36),(75.25,49.99),(291.61,141.44)],
        [(42.08,112.95),(191.63,33.37),(191.63,52.54),(42.08,145.66)],
    ][face]
    im=Image.new('RGB',(1360,1008),'white');d=ImageDraw.Draw(im)
    d.polygon([(round(x*4),round(y*4)) for x,y in pts],fill='#566A86')
    im=im.resize((340,252),Image.Resampling.LANCZOS);d=ImageDraw.Draw(im)
    d.rectangle((35,170,126,231),fill='#BE9774')
    if ring:d.rectangle((65,190,95,210),fill='white')
    src=tmp/'taper.png';im.save(src);return src


@pytest.mark.parametrize('orientation',[0,1])
def test_tight_bbox_does_not_tilt_a_long_real_edge(tmp_path,orientation):
    src=tapered(tmp_path,orientation);old=extract(src,include_edge_context=False);new=extract(src)
    assert len(old['candidates'])==1 and old['rejections']['interior_disagrees']==1
    assert new['method']==EDGE_METHOD and len(new['candidates'])==2
    ink=next(r for r in new['candidates'] if r['rgb']=='566A86')
    assert 0<ink['supported_tip_outside_component_bbox_px']<=2.25 and ink['mask_self_iou']>.97
    left,top,right,bottom=ink['bbox_px'];v=np.array(ink['polygon_px'])
    assert len(v)==4 and ((v<[left,top])|(v>[right,bottom])).any()
    assert np.all(v>=[left-2.251,top-2.251]) and np.all(v<=[right+2.251,bottom+2.251])


@pytest.mark.parametrize('ring',[False,True])
def test_previously_reviewed_number_never_changes_its_leaf(tmp_path,ring):
    src=tapered(tmp_path,0,ring=ring);old=extract(src,include_edge_context=False);new=extract(src)
    assert old['method']!=EDGE_METHOD and new['method']==EDGE_METHOD
    for version,r in [('legacy',old),('current',new)]:
        report=tmp_path/(version+'-report.json');report.write_text(json.dumps(r))
        approved=next(x for x in r['candidates'] if x['rgb']=='BE9774')
        assert approved['id']==('F001' if version=='legacy' else 'F002')
        plan=tmp_path/(version+'.json')
        selected_plan(src,report,sha256(report.read_bytes()).hexdigest(),{approved['id']:'Control'},plan)
        node=json.loads(plan.read_text())['scene_ir']['objects'][0]['children'][0]
        assert node['style']['fill']=='BE9774' and node['id']=='Control'
        assert sum(cmd[0]=='M' for cmd in node['geometry']['commands'])==(2 if ring else 1)


def corner_mask():
    # A quantized corner has an indentation and adjacent protrusion of two
    # pixels. The rest of both edges is measured independently of those pixels.
    x=np.arange(280);top=np.rint(.12*(279-x)).astype(int)
    bottom=np.rint(top[0]+30-.14*x).astype(int);y=np.arange(100)[:,None]
    m=(y>=top)&(y<=bottom);last=bottom[1]
    m[last-1:last+1,1]=False;m[last:last+3,2]=True
    return m


def test_reserved_corner_is_verified_on_the_complete_outline(tmp_path):
    m=corner_mask();a=np.full((142,324,3),255,np.uint8)
    a[18:118,20:300][m]=[92,128,162];src=tmp_path/'observed.png';Image.fromarray(a).save(src)
    old=extract(src,include_edge_context=False);new=extract(src)
    assert not old['candidates'] and old['rejections']=={'curved_or_unstable_edge':1}
    assert new['method']==EDGE_METHOD and len(new['candidates'])==1
    row=new['candidates'][0]
    assert row['verified_reserved_corner_perimeter'] and row['mask_self_iou']>.99


def test_no_recovery_through_a_missing_patch_or_true_curvature(tmp_path):
    m=corner_mask();a=np.full((142,324,3),255,np.uint8);a[18:118,20:300][m]=[92,128,162]
    # Knock a 12x15 visible corner/notch out of the face. A refusal or a
    # separately measured notch is valid; a guessed quadrilateral is not.
    a[40:92,14:34]=255;src=tmp_path/'notched.png';Image.fromarray(a).save(src)
    for row in extract(src)['candidates']:
        assert not measure.points_in_poly(np.array([[27.5,55.5],[30.5,60.5]]),np.array(row['polygon_px'])).any()
    circle=Image.new('RGB',(280,170),'white');ImageDraw.Draw(circle).ellipse((22,25,196,140),fill='#5C80A2')
    circle.save(src);assert not extract(src)['candidates']


def test_small_area_real_spike_is_not_discarded_as_a_corner_seed(tmp_path):
    m=corner_mask();last=np.flatnonzero(m[:,2])[-1]
    # This is negligible in global area but is no longer a subpixel tip.
    m[last:last+8,2:4]=True
    a=np.full((142,324,3),255,np.uint8);a[18:118,20:300][m]=[92,128,162]
    src=tmp_path/'spike.png';Image.fromarray(a).save(src)
    assert not extract(src)['candidates']
