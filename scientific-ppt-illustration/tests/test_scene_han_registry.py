# SPDX-License-Identifier: MIT
"""Portable Han is a named, optional glyph fallback, not a replacement for exact fonts."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest
from PIL import Image,ImageDraw,ImageFont
from pptx import Presentation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from font_metrics import FontFace
from scene_registry import default_sans_faces, scene_font_faces, font_registry_receipt
from scientific_ppt import run_request
from edit_native import patch_pptx,read_inventory
from reference_reconstruction import build


def label_scene(*,fallback=True,meta=None):
    row={'id':'site','source_id':'diagram:site','text':'催化剂 β / Cu²⁺ 与 TiO₂',
         'size':18,'anchor':[175,84],'fixed_top_left':[28,54],
         'font':{'family':'sans',**({'fallbacks':['han']} if fallback else {})}}
    geom={'canvas':[430,180],'obstacles':[],'labels':[row]}
    return {'schema_version':1,'metadata':meta or {},'page':{'width':430,'height':180},'objects':[
        {'id':'bar','type':'rect','geometry':{'x':25,'y':107,'width':370,'height':5},
         'style':{'fill':'599180','stroke':None}},
        {'id':'labels','type':'label_scene','geometry':geom}]}


def mixed_reference(folder,faces,scene):
    # A simple, independent source raster. Build its labels from original
    # native font files. It is not a screenshot of our own PowerPoint result.
    im=Image.new('RGB',(430,180),'white');draw=ImageDraw.Draw(im)
    x=32
    for text,alias,dy,pt in [('催化剂','han',0,22),(' β / Cu','sans',0,22),('2+','sans',-6,17),
                             (' 与','han',0,22),(' TiO','sans',0,22),('2','sans',5,17)]:
        face=faces[alias];font=ImageFont.truetype(face.path,pt,index=face.index)
        draw.text((round(x),80+dy),text,anchor='ls',fill='#27383D',font=font);x+=font.getlength(text)
    draw.rectangle((25,107,395,112),fill='#599180')
    ref=folder/'mixed.png';im.save(ref)
    cfg=folder/'source-bound-scene.json'
    cfg.write_text(json.dumps({'source':ref.name,'sha256':sha256(ref.read_bytes()).hexdigest(),
                               'delivery_mode':'Native','scene_ir':scene,'visual_review':False},ensure_ascii=False))
    return ref,cfg


def test_portable_alias_degrades_only_the_optional_slot_and_exact_requests_are_not_fallbacks(monkeypatch):
    import font_metrics
    calls=[]
    def machine(family,**kw):
        alternatives=kw.get('fallback_families',())
        calls.append((family,tuple(alternatives)))
        if family=='Arial':return FontFace('/a','Arial','Regular',0,'Arial',False)
        if 'Microsoft YaHei' in alternatives:return FontFace('/b','Microsoft YaHei','Regular',0,family,True)
        raise ValueError('requested font family is unavailable')
    monkeypatch.setattr(font_metrics,'resolve_font',machine)
    faces=default_sans_faces();receipt=font_registry_receipt(faces)
    assert receipt['han']=={'family':'Microsoft YaHei','requested':'Noto Sans CJK SC','fallback':True,'style':'Regular','face_index':0}
    for key in ('registry_sans_family','registry_han_family'):
        with pytest.raises(ValueError):scene_font_faces({'metadata':{key:'missing-exact-family'}})
        assert ('missing-exact-family',()) in calls
    def no_han(family,**kw):
        if family=='Arial':return machine(family,**kw)
        raise ValueError('no Han font installed')
    monkeypatch.setattr(font_metrics,'resolve_font',no_han)
    assert set(default_sans_faces())=={'sans'}
    with pytest.raises(ValueError):default_sans_faces(exact_han_family='missing-exact-family')


def test_unavailable_exact_han_rejects_reference_before_creating_output(tmp_path):
    # The grey rectangle is a real flat reference shape, independent of any
    # local fonts. No fallback should fabricate the requested family.
    image=tmp_path/'ref.png';im=Image.new('RGB',(430,180),'white');ImageDraw.Draw(im).rectangle((25,107,395,112),fill='#599180');im.save(image)
    plan=tmp_path/'source.json';plan.write_text(json.dumps({'source':image.name,'sha256':sha256(image.read_bytes()).hexdigest(),
      'scene_ir':label_scene(meta={'registry_han_family':'Missing exact CJK typeface 76F9'})}))
    with pytest.raises(ValueError,match='font family is unavailable'):build(plan,tmp_path/'wrong')
    assert not (tmp_path/'wrong').exists()


def test_real_mixed_label_retains_registered_faces_baselines_and_edits_only_selected_leaf(tmp_path):
    pytest.importorskip('shapely')
    faces=default_sans_faces()
    if not faces or 'han' not in faces:pytest.skip('portable sans + Han coverage unavailable')
    meta={'registry_sans_family':faces['sans'].family,'registry_han_family':faces['han'].family}
    s=label_scene(meta=meta)
    ref,cfg=mixed_reference(tmp_path,faces,s)
    out=tmp_path/'deck';state=run_request('按参考图重绘成可编辑原生 PPT，保留中文、希腊字母与科学上下标',sources=[ref,cfg],destination=out)
    assert state['status']=='succeeded',state
    report=state['artifacts']['result_1']['metadata']['report']
    assert report['backend']=='scene_ir' and report['source_sha256']==sha256(ref.read_bytes()).hexdigest()
    assert report['registry_fonts']==font_registry_receipt(scene_font_faces(s))
    src=out/'figure.pptx';original=src.read_bytes();deck=Presentation(src)
    bar,grp=deck.slides[0].shapes;label=grp.shapes[0]
    native=label._element.xpath('.//a:r');assert ''.join(r.xpath('./a:t/text()')[0] for r in native)=='催化剂 β / Cu2+ 与 TiO2'
    levels={r.xpath('./a:rPr/@baseline')[0] for r in native if r.xpath('./a:rPr/@baseline')}
    assert {'30000','-25000'}<=levels
    for r in native:
        txt=r.xpath('./a:t/text()')[0];ea=r.xpath('./a:rPr/a:ea/@typeface')[0]
        if any(c in txt for c in '催化剂与'):assert ea==faces['han'].family
        if 'β' in txt:assert ea==faces['sans'].family
    rows=read_inventory(src)['slides'][0]['shapes']
    evidence=next(r['metadata']['font_evidence'] for r in rows if r.get('semantic_id')=='labels/label:site')
    for row in evidence:
        face=faces[row['alias']]
        assert (row['index'],row['family'])==(face.index,face.family)
        assert row['sha256']==sha256(Path(face.path).read_bytes()).hexdigest()
    dst=tmp_path/'edited.pptx'
    patch_pptx(src,dst,[{'slide':1,'batch_edit':{'select':{'semantic_id':'labels/label:site'},'expected':1,'set':{'text_rgb':'B75838'}}}])
    changed=Presentation(dst).slides[0].shapes
    assert src.read_bytes()==original and changed[0]._element.xml==bar._element.xml
    edited=changed[1].shapes[0]
    assert edited.text==label.text
    assert (edited.left,edited.top,edited.width,edited.height)==(label.left,label.top,label.width,label.height)
    assert edited._element.xpath('.//a:rPr/@baseline')==label._element.xpath('.//a:rPr/@baseline')
    assert edited._element.xpath('.//a:rPr/a:ea/@typeface')==label._element.xpath('.//a:rPr/a:ea/@typeface')
    assert {v.upper() for v in edited._element.xpath('.//a:rPr/a:solidFill/a:srgbClr/@val')}=={'B75838'}


def test_registering_han_does_not_substitute_for_strict_sans_label(tmp_path):
    faces=default_sans_faces()
    if not faces or 'han' not in faces:pytest.skip('portable sans + Han coverage unavailable')
    # This contract is meaningful only for a Latin sans without Han coverage.
    if faces['sans'].family not in ('Arial','Liberation Sans','DejaVu Sans'):pytest.skip('a Latin-only sans is needed')
    path=tmp_path/'exact.json';path.write_text(json.dumps(label_scene(fallback=False,meta={'registry_sans_family':faces['sans'].family})))
    state=run_request('compile scene IR into editable PPTX',sources=[path],destination=tmp_path/'unrequested')
    assert state['status']!='succeeded' and not (tmp_path/'unrequested').exists()
