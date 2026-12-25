# SPDX-License-Identifier: MIT
"""Page-fixed single-pigment opacity is opt-in, not simulated refraction."""
import json
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from pptx import Presentation

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_color_field import page_affine_alpha_fill
from scene_compiler import SceneCompiler
from scene_diff import diff_scenes
from scientific_ppt import run_request

C='145B8B'

def field(start=(0,0),end=(100,0),stops=None):
    return {'stops':stops or [[0,C,10],[50,C,90],[100,C,20]],
            'page_affine_alpha':{'start':list(start),'end':list(end)}}

def shape(name,points):
    return {'id':name,'type':'path','geometry':{'commands':[['M',*points[0]]]+[['L',*p] for p in points[1:]]+[['Z']]}}

def scene(objects,fill=None):
    return {'schema_version':1,'page':{'width':290,'height':162},'objects':objects,
            'style':{'fill':fill or field(),'stroke':None}}

def rectpath():
    return shape('glass',[(25,10),(75,10),(75,30),(25,30)])

def test_unified_native_clipped_opacities_and_scene_diff(tmp_path):
    s=scene([rectpath()]); p=tmp_path/'case.json';p.write_text(json.dumps(s))
    deck=tmp_path/'artifact.pptx'
    assert run_request('将场景 JSON 编译为可编辑 PPTX',sources=[p],destination=deck)['status']=='succeeded'
    sh=Presentation(deck).slides[0].shapes[0]
    gs=sh._element.xpath('.//a:gs')
    assert [int(x.get('pos')) for x in gs]==[0,50000,100000]
    assert [x[0].get('val') for x in gs]==[C,C,C]
    assert [int(x[0][0].get('val')) for x in gs]==[50000,90000,55000]
    assert not sh._element.xpath('.//a:blip')
    other=deepcopy(s);other['style']['fill']['page_affine_alpha']['end']=[150,0]
    assert 'glass' in diff_scenes(s,other)['affected_ids']
    assert SceneCompiler().compile(other).objects['glass']._element.xml!=sh._element.xml

@pytest.mark.parametrize('bad',['changing RGB','theme','unsorted','negative','above','nan','bool',
                            'conflicting precision','both','local','opaque contract','open','3d','stroke','rect'])
def test_invalid_gradients_reject_without_silent_paint_substitution(bad):
    n=rectpath();f=field();s=scene([n],f)
    if bad=='changing RGB':f['stops'][1][1]='777777'
    if bad=='theme':f['stops'][0][1]='accent1'
    if bad=='unsorted':f['stops'].reverse()
    if bad in ('negative','above','nan','bool'):f['stops'][1][2]={'negative':-1,'above':101,'nan':float('nan'),'bool':True}[bad]
    if bad=='conflicting precision':f['stops'].insert(2,[50.000001,C,2])
    if bad=='both':f['page_affine_rgb']=f['page_affine_alpha']
    if bad=='local':f['angle']=0
    if bad=='opaque contract':f['page_affine_rgb']=f.pop('page_affine_alpha')
    if bad=='open':n['geometry']['commands'].pop()
    if bad=='3d':n['native3d']={'extrusion':10}
    if bad=='stroke':s['style']={'fill':'CCCCCC','stroke':f}
    if bad=='rect':s['objects']=[{'id':'r','type':'rect','geometry':{'x':1,'y':1,'width':45,'height':22}}]
    with pytest.raises(ValueError):SceneCompiler().compile(s)

def test_alpha_clamp_and_native_precision():
    path=shape('p',[(-25,0),(150,0),(150,10),(-25,10)])
    result=page_affine_alpha_fill([[0,C,0],[42,C,85.1234],[100,C,100]],start=(0,0),end=(100,0),commands=path['geometry']['commands'])
    assert [r[2] for r in result['stops']]==[0,0,85.123,100,100]
    assert result['angle']==0

def test_real_export_two_backdrops_against_independent_compositing(tmp_path):
    office=shutil.which('soffice') or shutil.which('libreoffice')
    if not office:pytest.skip('LibreOffice rendering host unavailable')
    fitz=pytest.importorskip('fitz');np=pytest.importorskip('numpy')
    stops=[[0,C,12],[42,C,85],[100,C,22]]
    reg=field((32,90),(48,122),stops)
    local={'angle':63.4349488229,'stops':stops}
    def strip(name,a,b):
        return shape(name,[(32+192*a,90-96*a),(32+192*b,90-96*b),(48+192*b,122-96*b),(48+192*a,122-96*a)])
    files=[];bgs=('E6E2CB','435464')
    for bg in bgs:
        backdrop={'id':'bg','type':'rect','geometry':{'x':0,'y':0,'width':290,'height':162},'style':{'fill':bg}}
        for key,objects,fill in [('whole',[strip('one',0,1)],reg),('split',[strip('a',0,.37),strip('b',.37,1)],reg),
                                 ('local',[strip('a',0,.37),strip('b',.37,1)],local)]:
            path=tmp_path/(bg+key+'.pptx');SceneCompiler().compile(scene([backdrop,*objects],fill)).canvas.save(path);files.append(path)
    subprocess.run([office,'-env:UserInstallation='+(tmp_path/'office').as_uri(),'--headless','--convert-to','pdf','--outdir',str(tmp_path),*map(str,files)],
                   check=True,timeout=90,capture_output=True)
    def pixels(stem):
        with fitz.open(tmp_path/(stem+'.pdf')) as doc:
            p=doc[0]; pix=p.get_pixmap(matrix=fitz.Matrix(290/p.rect.width,162/p.rect.height),alpha=False)
        return np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,3).astype(float)
    for bg in bgs:
        whole,split,wrong=[pixels(bg+key) for key in ('whole','split','local')]
        yy,xx=np.indices(whole.shape[:2]);rx,ry=xx-32,yy-90
        u=(rx*192-ry*96)/(192**2+96**2);v=(rx*16+ry*32)/(16**2+32**2)
        mask=(u>.03)&(u<.96)&(abs(u-.37)>.025)&(v>.1)&(v<.88)
        assert mask.sum()>4000
        alpha=np.interp(v,[0,.42,1],[.12,.85,.22])[...,None]
        oracle=alpha*np.array(tuple(bytes.fromhex(C)))+(1-alpha)*np.array(tuple(bytes.fromhex(bg)))
        delta=abs(split-whole)[mask].mean()
        assert delta<3 and abs(wrong-whole)[mask].mean()>4*delta
        assert abs(oracle-split)[mask].mean()<5

def test_reopen_and_edit_one_actual_stop_only(tmp_path):
    from edit_native import patch_pptx,read_inventory
    from zipfile import ZipFile
    from lxml import etree as ET
    a=rectpath();b=deepcopy(a);b['id']='untouched'
    src=tmp_path/'source.pptx';SceneCompiler().compile(scene([a,b])).canvas.save(src)
    original=src.read_bytes();rows=read_inventory(src)['slides'][0]['shapes']
    assert [s['opacity'] for s in rows[0]['fill']['stops']]==[50,90,55]
    dst=tmp_path/'edited.pptx'
    op={'slide':1,'semantic_id':'glass','gradient_stops':[{'index':2,'opacity':0}]}
    patch_pptx(src,dst,[op]);assert src.read_bytes()==original
    sa,sb=Presentation(src).slides[0].shapes;ea,eb=Presentation(dst).slides[0].shapes
    assert sb._element.xml==eb._element.xml
    alpha=ea._element.xpath('.//a:gs')[1][0][0]
    assert alpha.get('val')=='0'
    alpha.set('val','90000')
    assert ea._element.xml==sa._element.xml  # reverting one attribute restores entire object
    with ZipFile(src) as x,ZipFile(dst) as y:
        assert set(x.namelist())==set(y.namelist())
        assert [p for p in x.namelist() if x.read(p)!=y.read(p)]==['ppt/slides/slide1.xml']
    dst2=tmp_path/'recolor.pptx'
    patch_pptx(dst,dst2,[dict(op,gradient_stops=[{'index':2,'rgb':'FF3663'}])])
    updated=read_inventory(dst2)['slides'][0]['shapes'][0]['fill']['stops']
    assert updated[1]['opacity']==0 and updated[1]['rgb']=='FF3663'
    # Existing source without a:alpha also supports edits. Create/remove
    # this color transform through a saved native shape, not a mocked package.
    prs=Presentation(src);st=prs.slides[0].shapes[0]._element.xpath('.//a:gs')[1][0];st.remove(st[0])
    plain=tmp_path/'plain.pptx';prs.save(plain)
    modified=tmp_path/'not-opaque.pptx';patch_pptx(plain,modified,[op])
    assert read_inventory(modified)['slides'][0]['shapes'][0]['fill']['stops'][1]['opacity']==0
    from edit_native import N
    for tr in ('alphaMod','alphaOff','tint','unknownTransform','alpha'):
        prs=Presentation(src);st=prs.slides[0].shapes[0]._element.xpath('.//a:gs')[1][0]
        ET.SubElement(st,'{'+N['a']+'}'+tr,val='50000')
        unusual=tmp_path/(tr+'.pptx');prs.save(unusual);before=unusual.read_bytes()
        assert read_inventory(unusual)['slides'][0]['shapes'][0]['fill']['stops'][1]['opacity'] is None
        with pytest.raises(ValueError):patch_pptx(unusual,tmp_path/'refused.pptx',[op])
        assert not (tmp_path/'refused.pptx').exists() and unusual.read_bytes()==before

@pytest.mark.parametrize('entries',[
    [{'index':2,'opacity':101}],[{'index':2,'opacity':-1}],[{'index':2,'opacity':True}],
    [{'index':0,'opacity':10}],[{'index':4,'opacity':90}],[{'index':2,'opacity':90},{'index':2,'rgb':'FFFFFF'}],
    [{'index':1,'rgb':'FFFFFF','opacity':20}]])
def test_bad_stop_edit_is_atomic(tmp_path,entries):
    from edit_native import patch_pptx
    src=tmp_path/'in.pptx';dst=tmp_path/'refused.pptx'
    SceneCompiler().compile(scene([rectpath()])).canvas.save(src);before=src.read_bytes()
    with pytest.raises(ValueError):patch_pptx(src,dst,[{'slide':1,'semantic_id':'glass','gradient_stops':entries}])
    assert src.read_bytes()==before and not dst.exists()
