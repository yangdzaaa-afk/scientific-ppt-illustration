# SPDX-License-Identifier: MIT
"""Visible-color fitting on independently authored, ordered opaque faces; never geometry inference."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
from PIL import Image,ImageDraw
import pytest

K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from reference_reconstruction import build,plan
from scientific_ppt import run_request
from reference_face_paint import resolve

def face(name,points,color):
    return {'type':'path','id':name,'geometry':{'commands':[['M',*points[0]],*[['L',*p]for p in points[1:]],['Z']]},
            'style':{'fill':color,'stroke':None}}

def rect(name,x,y,w,h,c):return face(name,[(x,y),(x+w,y),(x+w,y+h),(x,y+h)],c)

def scene():
    return {'schema_version':1,'page':{'width':160,'height':100},'objects':[{'id':'Stack','type':'group','children':[
        rect('Support',10,10,140,80,'706259'),rect('Hidden',41,23,20,20,'AC8570'),rect('Collector',28,9,120,84,'A08B7A')]}]}

def setup(tmp,flat=True):
    s=scene();raw=Image.new('RGB',(360,240),'white');d=ImageDraw.Draw(raw)
    # Scene x/y are half the source-crop coordinates; origin not at top left.
    d.rectangle((40,40,320,200),fill='#355878')
    if flat:d.rectangle((76,38,316,206),fill='#BB5219')
    else:
        for x in range(76,317):
            t=(x-76)/240;d.line((x,38,x,206),fill=(round(90+110*t),round(67+97*t),round(56+80*t)))
    f=tmp/'source.png';raw.save(f);j={'source':f.name,'sha256':sha256(f.read_bytes()).hexdigest(),'scene_ir':s,
        'face_paint':'visible_opaque_faces','region_px':[20,20,320,200],'delivery_mode':'Native',
        'style_policy':{'mode':'preserve','source_look':'flat' if flat else 'light_shading'},'visual_review':False}
    cfg=tmp/'plan.json';cfg.write_text(json.dumps(j));return cfg,j,f

def test_real_route_fits_only_visible_face_keeps_groups_and_unseen_face(tmp_path):
    cfg,j,source=setup(tmp_path);pins=[sha256(p.read_bytes()).digest()for p in (cfg,source)]
    q='请把这张材料参考图原样还原成原生可编辑PPT，保留原配色。'
    out=tmp_path/'bundle';result=run_request(q,sources=[source,cfg],destination=out)
    assert result['status']=='succeeded',result['nodes']
    meta=json.loads((out/'reconstruction.json').read_text())
    audit=out/meta['face_paint']['audit']
    assert meta['face_paint']['changed_faces']==2 and meta['face_paint']['audit_sha256']==sha256(audit.read_bytes()).hexdigest()
    rows={r['id']:r for r in json.loads(audit.read_text())['faces']}
    assert rows['Hidden']['reason']=='hidden_or_insufficient_interior'
    resolved=json.loads((out/'scene.source.json').read_text());children=resolved['objects'][0]['children']
    assert [x['style']['fill'] for x in children]==['355878','AC8570','BB5219']
    for before,after in zip(j['scene_ir']['objects'][0]['children'], children):
        assert before['geometry']==after['geometry'] and before['id']==after['id']
    assert pins==[sha256(p.read_bytes()).digest()for p in (cfg,source)]
    fig=out/'figure.pptx'
    with ZipFile(fig)as z:
        xml=z.read('ppt/slides/slide1.xml')
        assert b'gradFill' not in xml and not any(n.startswith('ppt/media/')for n in z.namelist())
        assert {n for n in ('Stack','Hidden','Support','Collector')if (f'name="{n}"'.encode() in xml)}=={'Stack','Hidden','Support','Collector'}
    assert meta['quality_gate']['reference_visual_comparison']=='not_run' and meta['delivery_status']=='draft_pending_visual_review'
    edited=tmp_path/'edit.pptx'
    assert run_request('只把第1页形状“Support”的填充色改为 #227766',sources=[fig],destination=edited)['status']=='succeeded'
    ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
    def page(f):
        with ZipFile(f)as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))
    a,b=page(fig),page(edited);el=b.xpath('//p:sp[p:nvSpPr/p:cNvPr[@name="Support"]]/p:spPr/a:solidFill/a:srgbClr',namespaces=ns)[0]
    assert el.get('val')=='227766';el.set('val','355878');assert E.tostring(a,method='c14n')==E.tostring(b,method='c14n')

def test_ramp_single_existing_native_face_and_flat_override(tmp_path):
    cfg,j,f=setup(tmp_path,False);out=tmp_path/'out';report=build(cfg,out)
    r=json.loads((out/'scene.source.json').read_text());fill=r['objects'][0]['children'][-1]['style']['fill']
    assert fill['angle']==0 and 2<=len(fill['stops'])<=9
    assert report['native_style_gate']['native_paint_counts']['gradFill']==1
    # Object reviewed as flat must not get a measured gradient.
    j['scene_ir']['objects'][0]['children'][-1]['metadata']={'reference_look':'flat'}
    cfg.write_text(json.dumps(j));build(cfg,tmp_path/'flat');s=json.loads((tmp_path/'flat/scene.source.json').read_text())
    assert isinstance(s['objects'][0]['children'][-1]['style']['fill'],str)

def test_register_before_measurement_and_skip_paper(tmp_path):
    cfg,j,src=setup(tmp_path);j['scene_ir']['objects'][0]['children'].append(rect('Outside',0,0,130,8,'542367'))
    cfg.write_text(json.dumps(j));s,rep=resolve(src,j['scene_ir'],j['region_px'],{'plain_native_guard':True})
    assert rep['faces'][-1]['reason']=='possible_paper_or_geometry_mismatch'
    assert s['objects'][0]['children'][-1]==j['scene_ir']['objects'][0]['children'][-1]

@pytest.mark.parametrize('problem',['bad-mode','enhance','hybrid','layout','translate','outboard','star','curve','stroke','transparent','theme','not-scene','stale'])
def test_ambiguous_paint_or_occluder_is_not_guessed(tmp_path,problem):
    cfg,j,src=setup(tmp_path);s=j['scene_ir'];leaf=s['objects'][0]['children'][0]
    if problem=='bad-mode':j['face_paint']=True
    if problem=='enhance':j['style_policy']={'mode':'enhance','source_look':'flat','requested_change':'make glossy'}
    if problem=='hybrid':j['delivery_mode']='Hybrid'
    if problem=='layout':leaf['layout']={'anchor':'page'}
    if problem=='translate':s['objects'][0]['transform']={'translate':[2,1]}
    if problem=='outboard':leaf['geometry']['commands'][0][1]=-1
    if problem=='star':leaf['geometry']['commands']=[['M',10,10],['L',90,40],['L',0,40],['L',90,10],['Z']]
    if problem=='curve':leaf['geometry']['commands'][1]=['C',15,20,18,22,30,30]
    if problem=='stroke':leaf['style']['stroke']='112233'
    if problem=='transparent':leaf['style']['fill']=['112233',60]
    if problem=='theme':leaf['style']['fill']='accent1'
    if problem=='not-scene':del j['scene_ir'];j['objects']=[]
    if problem=='stale':j['sha256']='0'*64
    cfg.write_text(json.dumps(j));out=tmp_path/'none'
    with pytest.raises(ValueError):build(cfg,out)
    assert not out.exists() and sha256(src.read_bytes()).hexdigest()!='0'*64

def test_absence_of_option_preserves_existing_plan_and_no_unbound_input(tmp_path):
    cfg,j,src=setup(tmp_path);del j['face_paint'];cfg.write_text(json.dumps(j));out=tmp_path/'usual'
    report=build(cfg,out);assert 'face_paint' not in report and not (out/'face-paint.audit.json').exists()
    assert json.loads((out/'scene.source.json').read_text())==j['scene_ir']
    r=run_request('把这张材料参考图原样还原成可编辑原生PPT。',sources=[src],destination=tmp_path/'none')
    assert r['status']=='needs_input' and not (tmp_path/'none').exists()
