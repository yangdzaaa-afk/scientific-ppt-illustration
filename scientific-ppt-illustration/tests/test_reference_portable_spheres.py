# SPDX-License-Identifier: MIT
"""Reference-locked native issuance: no implicit lighting, source replacement or visual pass."""
from copy import deepcopy
from hashlib import sha256
import json,sys
from pathlib import Path
from zipfile import ZipFile
import pytest
from PIL import Image
from lxml import etree
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import plan_request,run_request
from reference_reconstruction import build,bound_reference_plan
from sphere_portable import NS
EXPLICIT='按参考图重建为支持跨环境球体改色的原生PPTX'
REFERENCE='按参考图重建可编辑PPT'
H=lambda p:sha256(p.read_bytes()).hexdigest()

def source(folder):
    ref=folder/'original.png';im=Image.new('RGB',(160,100))
    # Synthetic art and separately authored ideal geometry, not an image inversion.
    im.putdata([(105+x//2,125+y//3,142) for y in range(100) for x in range(160)])
    im.save(ref)
    return ref,{'source':ref.name,'sha256':H(ref),'delivery_mode':'Native','style_policy':{'mode':'preserve','source_look':'shaded'},
                'scene_ir':{'schema_version':1,'page':{'width':160,'height':100},'objects':[
                  {'id':'sample','type':'sphere_material','geometry':{'frame':{'center':[80,50],'radius':25},
                                                                     'material':{'material':'metal','base_rgb':'526D73'}}}]},
                'portable_spheres':True}
def save(d,sc):
    p=d/'plan.json';p.write_text(json.dumps(sc));return p

def test_reference_real_handoff_issue_and_two_edits(tmp_path):
    ref,sc=source(tmp_path);before=H(ref);p=save(tmp_path,sc);plan_sha=H(p)
    start=plan_request(EXPLICIT,sources=[ref]);template=start['reference_inspection']['advanced_plan_template']
    assert start['source_binding']['state']=='needs_input' and template['portable_spheres'] is True
    assert template['scene_ir']['objects']==[] and template['sha256']==before
    brief=plan_request(EXPLICIT,sources=[ref,p])['source_binding']
    assert brief['state']=='bound_not_executed' and brief['reviewed_plan_sha256']==plan_sha
    assert brief['source_sha256']==before and brief['parameters']=={'portable_spheres':True,'declared_sphere_owners':[{'scene_id':'sample','type':'sphere_material'}]}
    out=tmp_path/'bundle';assert run_request(EXPLICIT,sources=[ref,p],destination=out)['status']=='succeeded'
    report=json.loads((out/'reconstruction.json').read_text());deck=out/'figure.pptx'
    assert report['reviewed_plan_sha256']==plan_sha and report['source_sha256']==before
    assert report['scene_source_sha256']==report['portable_sphere_issuance']['source_sha256']
    assert report['figure_sha256']==H(deck) and report['delivery_status']=='draft_pending_visual_review'
    assert not report['delivery_boundary']['reference_image_used'] and report['quality_gate']['scientific_fidelity']=='requires_human_review'
    with ZipFile(deck) as z:assert NS.encode() in z.read('ppt/presentation.xml') and not any(k.startswith('ppt/media/') for k in z.namelist())
    previous=deck
    for c in ['D28420','3768C3']:
        q=f'把第1页球体“sample”的基色改为 #{c}';bound=plan_request(q,sources=[previous])['source_binding'];assert bound['target_count']==1
        dest=tmp_path/(c+'.pptx');assert run_request(q,sources=[previous],destination=dest)['status']=='succeeded';previous=dest
    assert H(ref)==before and H(p)==plan_sha and H(deck)==report['figure_sha256']

@pytest.mark.parametrize('kind',['missing','false','string','hybrid','ordinary','flat_guard','enhancement','projected','chart','basic','wrong-image','wrong-sha'])
def test_explicit_never_substitutes_or_ignores_reviewed_intent(tmp_path,kind):
    ref,sc=source(tmp_path)
    if kind=='missing':del sc['portable_spheres']
    elif kind=='false':sc['portable_spheres']=False
    elif kind=='string':sc['portable_spheres']='true'
    elif kind=='hybrid':sc['delivery_mode']='Hybrid'
    elif kind=='ordinary':sc['scene_ir']['objects']=[{'id':'paper','type':'rect','geometry':{'x':0,'y':0,'width':100,'height':40}}]
    elif kind=='flat_guard':sc['style_policy']['source_look']='line_art'
    elif kind=='enhancement':sc['style_policy']={'mode':'enhance','requested_change':'添加高光'}
    elif kind=='projected':sc['scene_ir']['objects'][0]['geometry']['appearance']={'kind':'projected_gloss'}
    elif kind=='chart':sc['chart_figure']={'panels':[]}
    elif kind=='basic':sc['objects']=[]
    elif kind=='wrong-sha':sc['sha256']='0'*64
    elif kind=='wrong-image':
        other=tmp_path/'other.png';other.write_bytes(ref.read_bytes());sc['source']=other.name
    p=save(tmp_path,sc);out=tmp_path/'no-output'
    assert plan_request(EXPLICIT,sources=[ref,p])['source_binding']['state']=='invalid_supplied_input'
    assert run_request(EXPLICIT,sources=[ref,p],destination=out)['status']!='succeeded' and not out.exists()

def test_untoggled_projected_style_stays_legacy(tmp_path):
    ref,sc=source(tmp_path);del sc['portable_spheres'];sc['scene_ir']['objects'][0]['geometry']['appearance']={'kind':'projected_gloss'}
    p=save(tmp_path,sc);out=tmp_path/'normal';r=run_request(REFERENCE,sources=[ref,p],destination=out)
    assert r['status']=='succeeded'
    with ZipFile(out/'figure.pptx') as z:assert NS.encode() not in z.read('ppt/presentation.xml') and b'gradFill' in z.read('ppt/slides/slide1.xml')
    report=json.loads((out/'reconstruction.json').read_text());assert 'portable_sphere_issuance' not in report

@pytest.mark.parametrize('subject',['plan','source'])
def test_changed_during_publication_leaves_no_candidate(tmp_path,monkeypatch,subject):
    ref,sc=source(tmp_path);p=save(tmp_path,sc);out=tmp_path/'no';import reference_style
    original=reference_style.inspect_native_paint
    def modified(deck,policy):
        result=original(deck,policy)
        if subject=='plan':p.write_bytes(p.read_bytes()+b'\n')
        else:Image.new('RGB',(160,100),'#335566').save(ref)
        return result
    monkeypatch.setattr(reference_style,'inspect_native_paint',modified)
    with pytest.raises(ValueError,match='changed during build'):build(p,out)
    assert not out.exists()
def test_frozen_plan_digest_and_override_guard(tmp_path):
    ref,sc=source(tmp_path);p=save(tmp_path,sc);out=tmp_path/'no';d=H(p)
    with pytest.raises(ValueError,match='changed'):bound_reference_plan(p,ref,H(ref),expected_plan_sha256='0'*64)
    override=deepcopy(sc);override['scene_ir']['objects'][0]['geometry']['frame']['radius']=25.0 # visually identical, but not the reviewed JSON token
    with pytest.raises(ValueError,match='exact reviewed plan'):build(p,out,spec_override=override,expected_plan_sha256=d)
    assert not out.exists() and H(p)==d
def test_plain_picture_not_auto_upgraded_on_explicit_request(tmp_path):
    ref,_=source(tmp_path);im=Image.new('RGB',(160,100),'#FFFFFF');im.paste('#657577',(10,40,140,56));im.save(ref)
    packet=plan_request(EXPLICIT,sources=[ref]);assert 'portable_spheres' not in packet['reference_inspection']['advanced_plan_template']
    assert packet['source_binding']['state']=='needs_input'
    out=tmp_path/'none';result=run_request(EXPLICIT,sources=[ref],destination=out);assert result['status']!='succeeded' and not out.exists()

def test_flat_reference_rejects_any_coordinated_owner_in_brief(tmp_path):
    ref,sc=source(tmp_path)
    # This is declaration-level: unlike a standalone sphere, a ball_stick node
    # used to pass the style precheck and fail only at the emitted XML audit.
    sc["style_policy"]["source_look"]="flat"
    sc["scene_ir"]["objects"][0]["type"]="ball_stick"
    plan=plan_request(EXPLICIT,sources=[ref,save(tmp_path,sc)])["source_binding"]
    assert plan["state"]=="invalid_supplied_input" and "flat/line-art" in plan["input_issue"]
