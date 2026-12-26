# SPDX-License-Identifier: MIT
"""Bound the closed signed Cube painter to what its fixed camera actually verifies."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from itertools import product
import sys
import pytest
from pptx import Presentation
import numpy as np

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
from scientific_ppt import run_request, _brief_result
from scene_delivery import compile_scene_ir

A=((1,0,-.65),(0,1,.5),(-1.1,.5,1))
UNIT=((1,0,0),(0,1,0),(0,0,1))
Q='将 Gaussian Cube 的正负等值面生成原生可编辑 PPT，阈值 ±0.081，坐标单位 Å，标量单位 fixture，方位角 0，仰角 0'


def make_cube(path, *, n=6, vectors=A, impulses=None):
    vals=impulses or {(2,2,2):1,(3,2,2):-1}
    path.write_text('\n'.join(['Synthetic closed signed lobes','X outer, Y middle, Z inner','1 0 0 0',
        *(f'{-n} '+ ' '.join(map(str,v)) for v in vectors),'6 6 0 0 0',
        ' '.join(str(vals.get(p,0)) for p in product(range(n),repeat=3))])+'\n')


def run(path, output):
    original=sha256(path.read_bytes()).hexdigest()
    state=run_request(Q,sources=[path],destination=output)
    assert state['status']=='succeeded' and state['artifacts']['result_1']['metadata']['report']['source_sha256']==original
    assert sha256(path.read_bytes()).hexdigest()==original and not _brief_result(state)['deliverable_ready']
    return state


def inside(shape,xy):
    path,=shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')
    assert [n.tag.rsplit('}',1)[-1] for n in path]==['moveTo','lnTo','lnTo','close']
    local=np.array([[int(p.get(k)) for k in ('x','y')] for p in path.xpath('./*/a:pt')])
    verts=(np.array([shape.left,shape.top])+local*[shape.width/int(path.get('w')),shape.height/int(path.get('h'))])/10160.
    uv=np.linalg.solve((verts[1:]-verts[0]).T,xy-verts[0])
    return min(*uv,1-uv.sum())>1e-6


@pytest.mark.parametrize('reverse',[False,True])
def test_closed_overlap_saved_editable_faces_only_change_order(tmp_path,reverse):
    pytest.importorskip('shapely',minversion='2')
    src=tmp_path/'lobe.cube'; k=-1 if reverse else 1;make_cube(src,impulses={(2,2,2):k,(3,2,2):-k})
    dest=tmp_path/'result';state=run(src,dest);meta=state['artifacts']['result_1']['metadata']['report']
    assert meta['cross_sign_depth']=='bounded_whole_face_order' and meta['surfaces'][0]['faces']==meta['surfaces'][1]['faces']==24
    assert all(s['boundary_status']=='closed_within_sampled_volume' for s in meta['surfaces'])
    scene=json.loads((dest/'scene.record.json').read_bytes())['source_scene'];g=scene['objects'][0]['geometry']
    assert g['cull_backfaces'] is True and g['seam_width']==.32
    camera=g['camera'];p=np.array([.349,-3.691])*camera['scale']+camera['origin']
    # Independent source-tetra ray at world (.349,3.691): depths of the
    # first and second impulse surfaces are 1.695287037... and 1.720815.
    # Same shape after swapping signs; only the labels/paints exchange.
    near='positive' if reverse else 'negative';far='negative' if reverse else 'positive'
    fixed=Presentation(dest/'scenes.pptx').slides[0].shapes[0]
    assert Counter(s.name.split(' / ')[1] for s in fixed.shapes)=={'positive':12,'negative':12}
    assert [s.name.split(' / ')[1] for s in fixed.shapes if inside(s,p)]==[far,near]
    # Rendering the same raw source with the old ordering policy must preserve
    # each original path transform, geometry, material and cosmetic seam.
    del g['depth_order'];old=tmp_path/'mean.pptx';compile_scene_ir(scene,old)
    legacy=Presentation(old).slides[0].shapes[0]
    assert [s.name.split(' / ')[1] for s in legacy.shapes if inside(s,p)]==[near,far]
    assert {s.name:s._element.spPr.xml for s in legacy.shapes}=={s.name:s._element.spPr.xml for s in fixed.shapes}


def test_disjoint_closed_signs_do_not_require_depth_backend(tmp_path,monkeypatch):
    src=tmp_path/'separate.cube';make_cube(src,vectors=UNIT,impulses={(1,2,2):1,(4,2,2):-1})
    monkeypatch.setitem(sys.modules,'shapely',None)
    report=run(src,tmp_path/'out')['artifacts']['result_1']['metadata']['report']
    assert report['cross_sign_depth']=='separate_camera_extents' and 'depth_order' not in report


@pytest.mark.parametrize('case',['missing_backend','large'])
def test_closed_signed_fallback_is_explicit_in_brief(tmp_path,monkeypatch,case):
    src=tmp_path/'field.cube'
    if case=='large':
        impulses={v:(1 if (sum(v)//2)%2 else -1) for v in product((2,4,6,8),(2,4,6,8),(2,4))}
        make_cube(src,n=10,impulses=impulses)
    else:
        make_cube(src);monkeypatch.setitem(sys.modules,'shapely',None)
    state=run(src,tmp_path/'out');r=state['artifacts']['result_1']['metadata']['report']
    assert r['cross_sign_depth']=='unverified'
    doc=_brief_result(state)
    row=doc['result']['metadata']['report']
    assert row['visual_validation']=='depth_not_verified' and not doc['deliverable_ready']
    assert ('512 input faces' if case=='large' else 'Shapely 2') in row['review_required'][0]
    assert 'wrong sign' in row['review_required'][0]
    assert sum(s['faces'] for s in r['surfaces'])==(768 if case=='large' else 48)


def test_culled_mesh_whole_face_order_on_two_disjoint_tetrahedra(tmp_path):
    pytest.importorskip('shapely',minversion='2')
    def layer(name,points,rgb):
        xyz=np.array(points);faces=[]
        for i in range(4):
            a,b,c=[n for n in range(4) if n!=i]
            if np.cross(xyz[b]-xyz[a],xyz[c]-xyz[a])@(xyz[i]-xyz[a])>0:b,c=c,b
            faces.append([a,b,c])
        return {'name':name,'vertices':points,'faces':faces,'fill':rgb}
    # Positive front face z=3x has mean z=6; near the small tetrahedron
    # z=1.65, below its z=2.5 top. No world-space intersections.
    layers=[layer('positive',[[0,0,0],[3,0,9],[3,3,9],[2,1,5.9]],'A14432'),
            layer('negative',[[.35,.10,2.5],[.65,.10,2.5],[.65,.30,2.5],[.55,.16,2.1]],'4378AA')]
    cam={'projection':'orthographic','azimuth':0,'elevation':0,'scale':120,'origin':[50,410]}
    g={'layers':layers,'camera':cam,'cull_backfaces':True,'seam_width':.32}
    scene={'schema_version':1,'page':{'width':500,'height':480},'objects':[{'type':'mesh_scene','id':'mesh','geometry':g}]}
    p=np.array([.55,-.15])*120+cam['origin'];seq=[]
    for name in ('mean','checked'):
        if name=='checked':g['depth_order']='culled_whole_face_overlap'
        f=tmp_path/(name+'.pptx');compile_scene_ir(scene,f)
        seq.append([s.name.split(' / ')[1] for s in Presentation(f).slides[0].shapes[0].shapes if inside(s,p)])
    assert seq==[['negative','positive'],['positive','negative']]


def test_bounded_solver_uncertainty_does_not_fall_back(tmp_path,monkeypatch):
    pytest.importorskip('shapely',minversion='2')
    import scene_mesh
    from mesh_visibility import VisibilityAmbiguity
    def uncertain(*args,**kwargs):raise VisibilityAmbiguity('Synthetic undetermined order')
    monkeypatch.setattr(scene_mesh,'prepare_opaque_scene',uncertain)
    src=tmp_path/'field.cube';make_cube(src);out=tmp_path/'out'
    state=run_request(Q,sources=[src],destination=out)
    assert state['status']=='failed' and not out.exists() and 'undetermined order' in str(state['nodes'])
