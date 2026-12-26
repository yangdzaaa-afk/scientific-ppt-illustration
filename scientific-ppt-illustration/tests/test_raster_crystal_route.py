# SPDX-License-Identifier: MIT
"""Routed crystal artwork is not a source of atomic coordinates."""
import hashlib
import json
from pathlib import Path
import sys

import pytest
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import plan_request, run_request

REQUEST='按这张参考图复原一张可编辑的金红石 TiO2 晶胞球棍示意图，保留晶胞线框、球体高光和前后遮挡'
CIF=ROOT/'examples/data/r12-cod1000041-explicit-p1.cif'


@pytest.fixture
def raster(tmp_path):
    p=tmp_path/'reference.png'
    im=Image.new('RGB',(400,240),'white');draw=ImageDraw.Draw(im)
    draw.line((49,85,198,138),fill='gray',width=16)
    for i in range(45,2,-2):
        draw.ellipse((150-i,135-i,150+i,135+i),fill=(220-i*2,40,55))
    im.save(p)
    return p


def test_raster_crystal_reference_discovers_actual_source_and_builds(tmp_path,raster):
    before=raster.read_bytes()
    plan=plan_request(REQUEST,sources=[raster]); hand=plan['reference_inspection']
    assert plan['route']['route']=='reference_figure_reconstruction'
    assert hand['sha256']==hashlib.sha256(before).hexdigest()
    out=tmp_path/'unreviewed'
    state=run_request(REQUEST,sources=[raster],destination=out)
    assert state['status']=='needs_input' and 'reference_inspection' in state and not out.exists()
    spec={'source':raster.name,'sha256':hand['sha256'],'delivery_mode':'Native','scene_ir':{
        'schema_version':1,'page':{'width':400,'height':240},'objects':[
        {'id':'observed-site','type':'sphere_material','geometry':{'frame':{'center':[150,135],'radius':32},
         'material':{'material':'metal','base_rgb':'B31824'},'appearance':{'kind':'projected_gloss'}}},
        {'id':'guide','type':'rect','geometry':{'x':40,'y':75,'width':85,'height':12}}]}}
    cfg=tmp_path/'plan.json';cfg.write_text(json.dumps(spec))
    dst=tmp_path/'draft'; state=run_request(REQUEST,sources=[raster,cfg],destination=dst)
    assert state['status']=='succeeded'
    assert json.loads((dst/'reconstruction.json').read_text())['backend']=='scene_ir'
    assert before==raster.read_bytes()


def test_original_crystal_source_still_compiles(tmp_path):
    # This file is NaCl, not the rutile in the visual reference request.
    # A genuine cell/point request remains supported; a rod request without
    # a rule cannot count this same point-only deck as its completed output.
    q='根据这份 CIF 绘制原生晶胞线框与原子点阵'
    plan=plan_request(q,sources=[CIF])
    assert plan['route']['route']=='crystal_structure' and 'reference_inspection' not in plan
    result=run_request(q,sources=[CIF],destination=tmp_path/'crystal')
    assert result['status']=='succeeded'
    info=result['artifacts']['result_1']['metadata']['report']['structure']
    assert info['elements']==['Cl','Na'] and info['site_count']==8
    assert info['source_sha256']==hashlib.sha256(CIF.read_bytes()).hexdigest()
    missing=run_request(REQUEST,sources=[CIF],destination=tmp_path/'not-a-rutile-reference')
    assert missing['status']=='needs_input' and not (tmp_path/'not-a-rutile-reference').exists()


@pytest.mark.parametrize('reverse',[False, True])
def test_mixed_scientific_and_visual_input_never_silently_discards_one(tmp_path,raster,reverse):
    sources=[CIF,raster] if reverse else [raster,CIF]
    plan=plan_request(REQUEST,sources=sources)
    assert 'dual-source' in plan['source_role_issue'] and 'reference_inspection' not in plan
    dst=tmp_path/'must-not-write'; result=run_request(REQUEST,sources=sources,destination=dst)
    assert result['status']=='needs_input' and not dst.exists()
    assert all(str(p) in plan['sources'] for p in sources)


@pytest.mark.parametrize('request_text',[
    '从 CIF 复原真实原子坐标并构建金红石晶胞',
    '不要根据参考图重绘，仅从 CIF 构建金红石晶胞',
    '只检查金红石晶胞参考图，不需要重绘',
])
def test_raster_does_not_stand_in_for_coordinates_or_authorize_redraw(tmp_path,raster,request_text):
    plan=plan_request(request_text,sources=[raster])
    assert plan['route']['route']!='reference_figure_reconstruction'
    assert 'reference_inspection' not in plan
    dst=tmp_path/'must-not-write';state=run_request(request_text,sources=[raster],destination=dst)
    assert state['status']=='needs_input' and not dst.exists()


@pytest.mark.parametrize('request_text',[
    '用参考图画金红石球棍图', '按参考图画一张金红石晶胞球棍图',
    '做一张像附件这样可编辑的金红石晶胞球棍图', '参考这张图画 TiO2 晶胞',
    '用这张参考图画金红石球棍图，不要推断真实原子坐标',
])
def test_plain_drawing_language_and_negative_coordinate_constraint(request_text,raster):
    p=plan_request(request_text,sources=[raster])
    assert p['route']['route']=='reference_figure_reconstruction'
    assert p['reference_inspection']['sha256']==hashlib.sha256(raster.read_bytes()).hexdigest()


@pytest.mark.parametrize('q',['别重画金红石晶胞，插入附件图片','把这张金红石晶胞参考图原样放进 PPT'])
def test_explicit_placement_is_not_reconstruction(raster,q):
    p=plan_request(q,sources=[raster])
    assert p['route']['route']=='image_placement' and 'reference_inspection' not in p


def test_local_only_edit_of_raster_does_not_authorize_full_rebuild(tmp_path,raster):
    dst=tmp_path/'should-not-write'
    state=run_request('只改这张图画布上的红色小球，不改其余元素',sources=[raster],destination=dst)
    assert state['status']=='needs_input' and not dst.exists()
