# SPDX-License-Identifier: MIT
"""Actual Cube -> editable faces. Independent analytic fields, not DFT output."""
import hashlib
import json
from math import exp
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from pptx import Presentation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request
from native_cube_surface import request_options

def supplied_cube(tmp, signed=False, negative_counts=False, multi=False):
    path=tmp/('signed.cube' if signed else 'density.cub')
    n=9; d=.55; mid=4
    lines=['Independent synthetic field, not an electronic structure calculation','OUTER LOOP: X, MIDDLE LOOP: Y, INNER LOOP: Z',
           f'{-1 if signed else 1} -2.2 -2.2 -2.2'+(' 2' if multi else '')]
    for i in range(3):
        vec=[0.,0.,0.];vec[i]=d
        if i==1: vec[0]=.06  # retain the exact skew grid in source-world geometry
        lines.append(f'{-n if negative_counts else n} '+' '.join(map(str,vec)))
    lines.append('6 0 0 0 0')
    if signed: lines.append('1 17')
    values=[]
    for i in range(n):
        for j in range(n):
            for k in range(n):
                x,y,z=((a-mid)*d for a in (i,j,k))
                values.append((x+.31*y if signed else 1.)*exp(-(.82*x*x+y*y+1.3*z*z)))
    lines.extend(' '.join(format(v,'.12g') for v in values[i:i+6]) for i in range(0,len(values),6))
    path.write_text('\n'.join(lines)+'\n');return path

def test_density_source_and_explicit_camera_single_deck(tmp_path):
    src=supplied_cube(tmp_path); orig=src.read_bytes(); dst=tmp_path/'density.pptx'
    q='把 Gaussian Cube 电子密度等值面生成原生可编辑PPT三维图，阈值 0.21，标量单位 analytic，方位角 62，仰角 11'
    plan=plan_request(q,sources=[src]); assert plan['route']['route']=='native_cube_surface'
    assert [r['id'] for r in plan['capabilities']]==['C031'] and plan['route']['forbid_full_slide_picture']
    result=run_request(q,sources=[src],destination=dst)
    assert result['status']=='succeeded'
    report=result['artifacts']['result_1']['metadata']['report']
    assert report['source_sha256']==hashlib.sha256(orig).hexdigest() and src.read_bytes()==orig
    assert report['source_units']=='bohr' and report['world_length_unit']=='angstrom' and report['scalar_unit']=='analytic'
    assert report['scalar_conversion']=='none' and report['grid_vectors_angstrom'][1][0]==pytest.approx(.06*.529177210903)
    assert report['projection']['azimuth']==62 and report['projection']['elevation']==11 and report['surfaces'][0]['level']==.21
    shapes=Presentation(dst).slides[0].shapes
    assert len(shapes)==1 and shapes[0].name=='cube-surface' and len(shapes[0].shapes)>8
    assert not shapes._spTree.xpath('.//p:pic') and all(sh._element.xpath('.//a:custGeom') for sh in shapes[0].shapes)

def test_signed_orbital_source_and_scoped_edit_without_changing_other_sign(tmp_path):
    src=supplied_cube(tmp_path,signed=True);cfg=tmp_path/'display.json'
    cfg.write_text(json.dumps({'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'magnitude':.17,
                               'colors':['AA6633','4488CC'],'max_faces':3000}))
    q='将 Gaussian cube 正负等值面画成原生可编辑 PPT'
    out=tmp_path/'signed';r=run_request(q,sources=[src,cfg],destination=out)
    assert r['status']=='succeeded',r
    rep=r['artifacts']['result_1']['metadata']['report']
    assert rep['dataset_ids']==[17] and rep['scalar_unit'] is None
    assert json.loads((out/'scene.record.json').read_text())['source_sha256']==rep['scene_sha256']
    assert [(p['name'],p['level'],p['inside']) for p in rep['surfaces']]==[('positive',.17,'high'),('negative',-.17,'low')]
    scene=json.loads((out/'scene.record.json').read_text())['source_scene']
    assert scene['objects'][0]['metadata']['source_sha256']==rep['source_sha256']
    srcppt=out/'scenes.pptx'; edited=tmp_path/'edited.pptx'
    a=Presentation(srcppt).slides[0].shapes[0]
    count=sum(' / positive / ' in sh.name for sh in a.shapes)
    op={'slide':1,'batch_edit':{'select':{'within_semantic_id':'cube-surface','name_prefix':'cube-surface / positive / '},
                                'expected':count,'set':{'fill_rgb':'63865A'}}}
    assert run_request('只修改已有 PPT 的填充颜色',sources=[srcppt],operations=[op],destination=edited)['status']=='succeeded'
    b=Presentation(edited).slides[0].shapes[0]
    assert 0<count<len(b.shapes)
    for x,y in zip(a.shapes,b.shapes):
        if ' / negative / ' in x.name: assert x._element.xml==y._element.xml
        else: assert str(y.fill.fore_color.rgb)=='63865A'
    with ZipFile(srcppt) as z1,ZipFile(edited) as z2:
        assert set(z1.namelist())==set(z2.namelist()) and [k for k in z1.namelist() if z1.read(k)!=z2.read(k)]==['ppt/slides/slide1.xml']

@pytest.mark.parametrize('query,opts,expected',[
    ('生成原生 Cube 等值面',None,'needs_input'),
    ('生成原生 Cube 等值面，阈值 0.2，面片预算 3',None,'failed'),
    ('生成原生 Cube 等值面，阈值 8',None,'failed'),
    ('生成原生 Cube 等值面，阈值 0.21、0.35',None,'needs_input'),
    ('生成原生可旋转的 Cube 等值面，阈值 0.2',None,'needs_input'),
    ('生成原生透明 Cube 等值面，阈值 0.2',None,'needs_input'),
    ('生成原生 Cube 等值面，阈值 0.21',{'magnitude':.21},'failed'),
    ('生成原生 Cube 等值面，阈值 0.21',{'level':.22},'failed'),
    ('生成原生 Cube 等值面，阈值 0.21',{'level':.21,'source_sha256':'0'*64},'failed')])
def test_missing_or_conflicting_scientific_inputs_do_not_publish(tmp_path,query,opts,expected):
    s=supplied_cube(tmp_path);sources=[s]
    if opts is not None:
        c=tmp_path/'opts.json';c.write_text(json.dumps({'source_sha256':hashlib.sha256(s.read_bytes()).hexdigest(),**opts}));sources.append(c)
    target=tmp_path/'out'; result=run_request(query,sources=sources,destination=target)
    assert result['status']==expected and not target.exists()

def test_negative_count_requires_declared_units_and_no_guess_at_multidataset(tmp_path):
    s=supplied_cube(tmp_path,negative_counts=True); q='原生 Cube 等值面阈值 0.23'
    assert run_request(q,sources=[s],destination=tmp_path/'no-unit')['status']=='failed'
    assert run_request(q+'，坐标单位 angstrom',sources=[s],destination=tmp_path/'with-unit')['status']=='succeeded'
    m=supplied_cube(tmp_path,multi=True)
    assert run_request(q,sources=[m],destination=tmp_path/'multi')['status']=='failed'
    assert not (tmp_path/'multi').exists() and not (tmp_path/'no-unit').exists()

def test_other_modes_are_not_downgraded_or_promoted(tmp_path):
    s=supplied_cube(tmp_path)
    for q in ('不要原生，把 Cube 等值面渲染成 PNG','Cube 等值面 Hybrid 混合交付'):
        p=plan_request(q,sources=[s]); assert p['route']['route']=='rendered_3d_scene'
        r=run_request(q,sources=[s],destination=tmp_path/'no-output')
        assert r['status']=='needs_input' and not (tmp_path/'no-output').exists()
        assert 'kind=isosurface' in str(r['action_registry']['missing_parameters'])
    assert request_options('正负等值面 ±2.1e-2，仰角 −15，坐标单位 Å')=={'magnitude':.021,'elevation':-15,'length_unit':'angstrom'}

def test_contcar_is_not_a_reference_json_or_a_bond_list(tmp_path):
    s=tmp_path/'CONTCAR';s.write_text('Synthetic lattice\n1\n5.6 0 0\n0 5.6 0\n0 0 5.6\nNa Cl\n1 1\nDirect\n0 0 0\n0.5 0.5 0.5\n')
    r=run_request('把下面的CONTCAR制作成球棍模型，像VESTA那样，保留PPT原生可编辑',sources=[s],destination=tmp_path/'wrong')
    assert r['metadata']['route']=='crystal_structure' and r['status']=='needs_input' and not (tmp_path/'wrong').exists()
    r=run_request('把下面的CONTCAR制作成原生晶胞和原子点阵 PPT',sources=[s],destination=tmp_path/'cell')
    assert r['status']=='succeeded'
    rep=r['artifacts']['result_1']['metadata']['report']['structure']
    assert rep['site_count']==2 and rep['elements']==['Cl','Na'] and rep['source_sha256']==hashlib.sha256(s.read_bytes()).hexdigest()


@pytest.mark.parametrize('q,opts',[
    ('画正负等值面0.17',{'magnitude':.17}),('轨道正负等值面，阈值0.17',{'magnitude':.17}),
    ('不要正负等值面，只画密度阈值 0.02 e/Å³',{'level':.02,'scalar_unit':'e/Å³'}),
    ('native positive and negative isosurfaces; isovalue 0.1 a.u.',{'magnitude':.1,'scalar_unit':'a.u.'})])
def test_scalar_level_kind_and_attached_units(q,opts):
    assert request_options(q)==opts
