# SPDX-License-Identifier: MIT
from pathlib import Path
from copy import deepcopy
import json,sys
from zipfile import ZipFile
from lxml import etree as E
import pytest
S=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(S))
from scene_compiler import SceneCompiler,default_registry
from scene_registry import extended_registry
from scene_oblique_tube import request_guide
from reference_style import check_reviewed_scene_look

def node(flat=False):
    return {'id':'Electrode','type':'oblique_tube','geometry':{'tube':{'length':91,'radius_start':20,'radius_end':16},
        'camera':{'azimuth':-31,'elevation':24,'origin':[116,85],'scale':1.6,'projection':'orthographic'},
        'appearance':{'mode':'flat','base':'7C979A','near_cap_rgb':'526B73'} if flat else
          {'mode':'shaded','base':'7C979A','ambient':.44,'light':[.49,.64,1]}}}
def scene(n):return {'schema_version':1,'page':{'width':260,'height':185},'objects':[n]}
def compiler(**kwargs):return SceneCompiler(extended_registry(fonts={},include_font_adapters=False),**kwargs)
@pytest.mark.parametrize('flat',[False,True])
def test_reviewed_native_cap_named_flat_is_two_solid_leaves(tmp_path,flat):
    assert 'oblique_tube' not in default_registry().kinds
    c=compiler().compile(scene(node(flat)));p=tmp_path/'t.pptx';c.canvas.save(p);record=c.sidecar_payload()[0]['record'];assert record['near_end']==0
    with ZipFile(p) as z:
        r=E.fromstring(z.read('ppt/slides/slide1.xml'));ns=r.nsmap;ss=r.xpath('//p:grpSp/p:sp',namespaces=ns);assert len(ss)+1==record['shape_count_including_group']
        assert ss[-1].xpath('./p:nvSpPr/p:cNvPr/@name',namespaces=ns)==['Electrode / near-end-face']
        assert ss[-1].xpath('count(./p:spPr/a:solidFill)',namespaces=ns)==1 and not any(s.startswith('ppt/media/') for s in z.namelist())
        if flat:assert len(ss)==2 and not r.xpath('//a:gradFill',namespaces=ns) and ss[-1].xpath('./p:spPr/a:solidFill/a:srgbClr/@val',namespaces=ns)==['526B73']
        else:assert len(ss)>3 and r.xpath('//a:gradFill',namespaces=ns)
def test_real_group_transforms_only_camera_mapping():
    n=node();s=scene({'id':'Mount','type':'group','transform':{'translate':[3,8],'scale':1.12},'children':[n]})
    r=compiler().compile(s).sidecar_payload()[0]['record'];assert r['world_endpoint_radii']==[20,16] and r['world_length']==91
    assert r['camera_origin_px']==pytest.approx([3+116*1.12,8+85*1.12]) and r['camera_scale_px_per_unit']==pytest.approx(1.6*1.12)
@pytest.mark.parametrize('change',['hollow','transparent','missing-position','unknown-camera','perspective','fixed-bad-view','axial','zero-radius','field','no-light','flat-gloss','override','native3d','inherited-override','scene-budget'])
def test_not_an_arbitrary_tube_template(change):
    n=node(change=='flat-gloss');g=n['geometry'];c=compiler();s=scene(n)
    if change=='hollow':g['tube']['inner_radius']=9
    if change=='transparent':g['appearance']['opacity']=.6
    if change=='missing-position':del g['camera']['origin']
    if change=='unknown-camera':g['camera']['yaw_degrees']=30
    if change=='perspective':g['camera']['projection']='perspective'
    if change=='fixed-bad-view':g['camera']['azimuth']=0
    if change=='axial':g['camera'].update(azimuth=90,elevation=0)
    if change=='zero-radius':g['tube']['radius_end']=0
    if change=='field':g['color_field']='automatic'
    if change=='no-light':del g['appearance']['light']
    if change=='flat-gloss':g['appearance']['specular']=.1
    if change=='override':n['style']={'fill':'C2B4A1'}
    if change=='inherited-override':s['style']={'fill':'C2B4A1'}
    if change=='native3d':n['native3d']={'depth':4}
    if change=='scene-budget':c=compiler(max_shapes=5)
    with pytest.raises(ValueError):c.compile(s)
def test_only_explicitly_fitting_references_offer_closed_body():
    assert request_guide('按已审定半径复原封闭实心圆台')['parameter_model_requested']
    assert request_guide('use a closed cylinder for this camera view')
    assert all(request_guide(q) is None for q in ('中空管腔，不是实心圆台','transparent closed cylinder','nonlinear sweep','复刻普通示意图'))
    with pytest.raises(ValueError,match='flat frustum'):check_reviewed_scene_look(node(),{'mode':'preserve','source_look':'flat','plain_native_guard':True})

def test_explicit_bounded_field_and_raw_reference_verb_not_local_patch(tmp_path):
    from PIL import Image,ImageDraw
    from scientific_ppt import plan_request
    n=node();n['geometry']['tube']['radius_end']=n['geometry']['tube']['radius_start'];n['geometry']['color_field']='shared-grid-cover'
    assert compiler().compile(scene(n)).sidecar_payload()[0]['record']['color_field']=='shared-grid-cover'
    png=tmp_path/'reference.png';im=Image.new('RGB',(260,185),'white');d=ImageDraw.Draw(im);d.ellipse((33,42,103,120),fill='gray');d.rectangle((110,52,155,72),fill='blue');im.save(png)
    cfg=tmp_path/'reviewed.json';from hashlib import sha256
    cfg.write_text(json.dumps({'source':png.name,'sha256':sha256(png.read_bytes()).hexdigest(),'delivery_mode':'Native',
        'scene_ir':scene(n),'style_policy':{'mode':'preserve','source_look':'shaded'}}))
    q='请按这张科研PNG与审定的相机、尺寸和颜色，原样重建封闭实心圆台和部件，全部原生可编辑。'
    plan=plan_request(q,sources=[png,cfg]);assert plan['route']['route']=='reference_figure_reconstruction'
