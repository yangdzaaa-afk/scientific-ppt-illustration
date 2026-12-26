# SPDX-License-Identifier: MIT
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile
import numpy as np
from PIL import Image
import pytest

K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from reference_reconstruction import build
from reference_line_profiles import resolve
from scientific_ppt import run_request

def line(name,pts,w,c):
    return dict(id=name,type='path',geometry={'commands':[['M',*pts[0]],['L',*pts[1]]]},
                style={'fill':None,'stroke':c,'line_width':w})
def setup(tmp,change=None):
    paper=np.array([244,246,239]);ink=np.array([40,69,106]);im=np.full((240,360,3),paper,dtype='uint8')
    # Analytic per-pixel coverage independent of the measurement algorithm.
    def stroke(axis,center,width,start,stop):
        v=im if axis=='h' else im.transpose(1,0,2)
        for y in range(int(center-width)-2,int(center+width)+3):
            opacity=max(0.,min(y+1,center+width/2)-max(y,center-width/2))
            v[y,start:stop]=np.rint(paper+(ink-paper)*opacity).astype('uint8')
    stroke('h',90.4,4.25,44,311);stroke('v',68.8,3.3,41,201)
    # Strong unrelated overprint in some sections, invisible/ambiguous lines should not be snapped.
    im[81:101,151:178]=[166,69,24]
    if change=='parallel':stroke('h',96.3,1.5,44,311)
    if change=='shift-half':
        im[81:103,174:312]=paper;stroke('h',93.2,4.25,174,312)
    if change=='no-contrast':im[:]=paper
    if change=='wrong-pigment':im[86:95,44:311]=[180,38,33]
    f=tmp/'source.png';Image.fromarray(im).save(f)
    h=line('HRule',[(12,35.7),(145.5,35.7)],1.9,'28456A')
    v=line('VRule',[(24.1,10.5),(24.1,90.5)],1.8,'28456A')
    arrow=line('Arrow',[(130,20),(125,70)],1.6,'28456A');arrow['geometry']['end_marker']='triangle'
    scene={'schema_version':1,'page':{'width':160,'height':100},'objects':[{'id':'Frame','type':'group','children':[h,v,arrow]}]}
    j=dict(source=f.name,sha256=sha256(f.read_bytes()).hexdigest(),delivery_mode='Native',region_px=[20,20,320,200],
           style_policy={'mode':'preserve','source_look':'line_art'},line_profiles=['Frame'],scene_ir=scene,visual_review=False)
    c=tmp/'plan.json';c.write_text(json.dumps(j));return c,j,f

def test_named_group_measures_only_supported_strokes_after_crop_and_scale(tmp_path):
    c,j,f=setup(tmp_path);original=[sha256(i.read_bytes()).digest()for i in (c,f)]
    out=tmp_path/'bundle';state=run_request('请把这张装置参考图原样还原为可编辑原生PPT，保留线条。',sources=[f,c],destination=out)
    assert state['status']=='succeeded'
    rep=json.loads((out/'reconstruction.json').read_text());bound=rep['line_profiles'];assert bound['eligible_strokes']==2
    assert bound['excluded_group_leaves']==1 and bound['adjusted_strokes']==2
    file=out/bound['audit'];assert bound['audit_sha256']==sha256(file.read_bytes()).hexdigest()
    r=json.loads((out/'scene.source.json').read_text());h,v,arrow=r['objects'][0]['children'];orig=j['scene_ir']['objects'][0]['children']
    for item,index,center,width,old in [(h,2,90.4,4.25,orig[0]),(v,1,68.8,3.3,orig[1])]:
        coords=item['geometry']['commands'];assert [p[index] for p in coords]==pytest.approx([(center-20)/2]*2,abs=.01)
        assert [p[3-index]for p in coords]==[p[3-index]for p in old['geometry']['commands']]
        assert item['style']['line_width']==pytest.approx(width/2,abs=.01)
    assert arrow==orig[2] and [sha256(i.read_bytes()).digest() for i in (c,f)]==original
    with ZipFile(out/'figure.pptx')as z:
        s=z.read('ppt/slides/slide1.xml');assert b'gradFill' not in s and not [n for n in z.namelist()if n.startswith('ppt/media/')]
    assert rep['quality_gate']['reference_visual_comparison']=='not_run'

@pytest.mark.parametrize('change',['parallel','shift-half','no-contrast','wrong-pigment'])
def test_ambiguous_or_unsupported_cross_sections_retain_author_values(tmp_path,change):
    c,j,f=setup(tmp_path,change);orig=deepcopy(j['scene_ir']);r,a=resolve(f,j['scene_ir'],j['region_px'],['HRule'])
    assert r==orig==j['scene_ir'] and a['strokes'][0]['decision']=='kept'

@pytest.mark.parametrize('problem',['unknown','overlap','duplicate','empty','marker','layout','transform','outboard','linked','enhance','mixed','hybrid','combine','short','edge'])
def test_invalid_binding_and_untestable_regions(tmp_path,problem):
    cfg,j,f=setup(tmp_path);h=j['scene_ir']['objects'][0]['children'][0];group=j['scene_ir']['objects'][0]
    if problem=='unknown':j['line_profiles']=['Absent']
    if problem=='overlap':j['line_profiles']=['Frame','HRule']
    if problem=='duplicate':j['line_profiles']=['HRule','HRule']
    if problem=='empty':j['line_profiles']=[]
    if problem=='marker':j['line_profiles']=['Arrow']
    if problem=='layout':group['layout']={'anchor':'page'}
    if problem=='transform':group['transform']={'translate':[4,0]}
    if problem=='outboard':h['geometry']['commands'][0][1]=-1
    if problem=='linked':j['scene_ir']['connections']=[{}]
    if problem=='enhance':j['style_policy']={'mode':'enhance','source_look':'line_art','requested_change':'add gloss'}
    if problem=='mixed':j['style_policy']['source_look']='mixed'
    if problem=='hybrid':j['delivery_mode']='Hybrid'
    if problem=='combine':j['face_paint']='visible_opaque_faces'
    if problem=='short':h['geometry']['commands'][1][1]=14
    if problem=='edge':
        for point in h['geometry']['commands']:point[2]=.5
    cfg.write_text(json.dumps(j));out=tmp_path/'out'
    if problem in ('short','edge'):
        j['line_profiles']=['HRule'];cfg.write_text(json.dumps(j));r=build(cfg,out);audit=json.loads((out/r['line_profiles']['audit']).read_text())
        assert audit['strokes'][0]['decision']=='kept' and json.loads((out/'scene.source.json').read_text())==j['scene_ir']
    else:
        with pytest.raises(ValueError):build(cfg,out)
        assert not out.exists()
