# SPDX-License-Identifier: MIT
"""Existing annular-wall mesh exposed via the bounded scene and comparison routes."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from math import pi,sin
from pathlib import Path
import sys
from zipfile import ZipFile
import pytest
from lxml import etree as ET
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from porous_shell import porous_shell,shell_layers
from scene_compiler import SceneCompiler
from scene_diff import diff_scenes
from scientific_ppt import plan_request,run_request
from edit_native import patch_pptx,read_inventory
from reference_style import check_reviewed_scene_look


def scene(*,keep=240,flat=False):
    return {'schema_version':1,'page':{'width':480,'height':360},'objects':[{
        'id':'Sleeve','type':'mesh_scene','geometry':{
            'camera':{'azimuth':20,'elevation':24,'origin':[240,245],'scale':62},
            'light':[-1,1,2],'ambient':1 if flat else .48,
            'opaque_visibility':{'mode':'local_depth','edge_mode':'none'},
            'porous_shell':{'stations':[{'height':0,'inner_radius':1,'outer_radius':1.5},
                                       {'height':2,'inner_radius':1,'outer_radius':1.5}],
                'segments':16,'start_deg':140 if keep!=360 else 0,'sweep_deg':keep,
                'colors':{'exterior':'7B8688' if flat else '929DA9','lumen':'7B8688' if flat else '667481',
                          'section':'7B8688' if flat else 'AA7844'}}}}]}


def geo(s):return s['objects'][0]['geometry']


def expand(s):
    s=deepcopy(s);g=geo(s);d=g.pop('porous_shell');rows=[tuple(r[k]for k in ('height','inner_radius','outer_radius'))for r in d['stations']]
    mesh=porous_shell(rows,segments=d['segments'],start_deg=d['start_deg'],sweep_deg=d['sweep_deg'])
    c=d['colors'];layers=shell_layers(mesh,outer=c['exterior'],inner=c['lumen'],section=c['section'])
    g['layers']=[{'name':j.name,'vertices':list(map(list,j.mesh.vertices)),'faces':list(map(list,j.mesh.faces)),'fill':j.fill}for j in layers]
    return s,mesh


def compile_to(s,d):
    f=d.with_suffix('.json');f.write_text(json.dumps(s))
    result=run_request('用场景 JSON 编译出可编辑 PPTX',sources=[f],destination=d)
    assert result['status']=='succeeded',result
    return d


def shape_table(f):
    n={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
    with ZipFile(f)as z:
        assert not any(k.startswith('ppt/media/') for k in z.namelist())
        root=ET.fromstring(z.read('ppt/slides/slide1.xml'))
    return {s.find('p:nvSpPr/p:cNvPr',n).get('name'):(ET.tostring(s.find('p:spPr/a:custGeom',n),method='c14n'),
        dict(s.find('p:spPr/a:xfrm/a:off',n).attrib),dict(s.find('p:spPr/a:xfrm/a:ext',n).attrib),
        s.find('p:spPr/a:solidFill/a:srgbClr',n).get('val')) for s in root.findall('.//p:sp',n)}


@pytest.mark.parametrize('keep,flat',[(240,False),(360,True)])
def test_closed_material_and_existing_mesh_equivalence(tmp_path,keep,flat):
    pytest.importorskip('shapely')
    s=scene(keep=keep,flat=flat);ex,m=expand(s);direct=shape_table(compile_to(s,tmp_path/'compact.pptx'))
    assert direct==shape_table(compile_to(ex,tmp_path/'expanded.pptx'))
    edges=Counter((a,b)for f in m.faces for a,b in zip(f,f[1:]+f[:1]))
    assert all(v==1 and edges[b,a]==1 for (a,b),v in edges.items())
    assert len(m.vertices)-len(edges)//2+len(m.faces)==(0 if keep==360 else 2)
    def vol(a,b,c):
        return (a[0]*(b[1]*c[2]-b[2]*c[1])+a[1]*(b[2]*c[0]-b[0]*c[2])+a[2]*(b[0]*c[1]-b[1]*c[0]))/6
    volume=sum(vol(m.vertices[f[0]],m.vertices[f[i]],m.vertices[f[i+1]])for f in m.faces for i in range(1,len(f)-1))
    # Exact volume of the faceted annular prism, not the smooth limit.
    assert volume==pytest.approx((1.5**2-1**2)*16*sin(keep*pi/180/16),rel=1e-12)
    assert {k.split(' / ')[1]for k in direct}=={'exterior','lumen','section'}
    if flat:assert {r[-1]for r in direct.values()}=={'7B8688'}


def test_semantic_lumen_color_regenerate_and_native_one_face_edit(tmp_path):
    pytest.importorskip('shapely');a=scene();b=deepcopy(a);geo(b)['porous_shell']['colors']['lumen']='B87755'
    src=compile_to(a,tmp_path/'original.pptx');out=compile_to(b,tmp_path/'lumen.pptx');a0,b0=shape_table(src),shape_table(out)
    assert a0.keys()==b0.keys() and all(a0[k][:-1]==b0[k][:-1] for k in a0)
    assert {k for k in a0 if a0[k][-1]!=b0[k][-1]}=={k for k in a0 if '/ lumen /' in k}
    diff=diff_scenes(a,b);assert diff['affected_ids']==['Sleeve']
    assert next(x for x in diff['changes'] if x['scene_id']=='Sleeve')['effective_changes']==['style']
    target=next(x for x in read_inventory(out)['slides'][0]['shapes'] if '/ section /' in x['name'])
    single=tmp_path/'selected.pptx';patch_pptx(out,single,[{'slide':1,'shape_id':target['shape_id'],'fill_rgb':'443377'}]);c=shape_table(single)
    assert {k for k in c if c[k]!=b0[k]}=={target['name']} and c[target['name']][:-1]==b0[target['name']][:-1]


def test_parameter_dependency_and_strict_plain_raster():
    pytest.importorskip('shapely');s=scene();s['parameters']={'degrees':240}
    geo(s)['porous_shell']['sweep_deg']='degrees'
    other=deepcopy(s);other['parameters']['degrees']=360
    diff=diff_scenes(s,other)
    assert 'Sleeve' in diff['affected_ids']
    policy={'mode':'preserve','source_look':'flat','plain_native_guard':True}
    with pytest.raises(ValueError,match='ambient'):check_reviewed_scene_look(s['objects'][0],policy)
    check_reviewed_scene_look(scene(flat=True)['objects'][0],policy)


@pytest.mark.parametrize('invalid',[
    'both','no_source','unordered','no_thickness','zero_inner','extra_station','missing_color','rgb_alpha',
    'segment_bool','segment_fraction','excess_segments','sweep_zero','sweep_over','start_over','no_visibility',
    'perspective','no_cull','face_budget','vertex_budget','index_budget','too_few_roles'])
def test_strict_input_and_no_centroid_fallback(invalid):
    s=scene();g=geo(s);d=g['porous_shell'];r=d['stations'][0]
    if invalid=='both':g['layers']=[]
    elif invalid=='no_source':del g['porous_shell']
    elif invalid=='unordered':r['height']=2
    elif invalid=='no_thickness':r['outer_radius']=r['inner_radius']
    elif invalid=='zero_inner':r['inner_radius']=0
    elif invalid=='extra_station':r['radius']=1.7
    elif invalid=='missing_color':del d['colors']['section']
    elif invalid=='rgb_alpha':d['colors']['exterior']=['00AABB',50]
    elif invalid=='segment_bool':d['segments']=True
    elif invalid=='segment_fraction':d['segments']=3.5
    elif invalid=='excess_segments':d['segments']=121
    elif invalid=='sweep_zero':d['sweep_deg']=0
    elif invalid=='sweep_over':d['sweep_deg']=361
    elif invalid=='start_over':d['start_deg']=-361
    elif invalid=='no_visibility':del g['opaque_visibility']
    elif invalid=='perspective':g['camera']['projection']='perspective'
    elif invalid=='no_cull':g['cull_backfaces']=False
    elif invalid=='face_budget':g['opaque_visibility']['budget']={'max_faces':65}
    elif invalid=='vertex_budget':g['max_vertices']=203
    elif invalid=='index_budget':g['opaque_visibility']['budget']={'max_indices':263}
    elif invalid=='too_few_roles':g['max_layers']=2
    with pytest.raises(ValueError):SceneCompiler().prepare(s)


def test_reference_brief_exposes_bounded_source_but_does_not_guess(tmp_path):
    f=tmp_path/'reference.png';im=Image.new('RGB',(200,150),'white');im.paste('black',(20,20,120,60));im.save(f)
    req='按这张参考图原样重建为可编辑原生PPT';h=plan_request(req,sources=[f])['reference_inspection']
    assert h['advanced_plan_template']['scene_ir']['objects']==[] and h['sha256']==sha256(f.read_bytes()).hexdigest()
    row=next(x for x in h['capability_handoffs']if 'porous_shell' in x.get('parameters',[]));assert row['doc']=='references/scene-mesh.md'
