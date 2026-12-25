# SPDX-License-Identifier: MIT
"""Bounded RGB fields on oblique native paths, including an actual rendering."""
from copy import deepcopy
import json
from pathlib import Path
import shutil,subprocess,sys
import pytest
from pptx import Presentation
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from scene_compiler import SceneCompiler
from scientific_ppt import run_request


def paint(start=(32,90), end=(48,122)):
    return {'stops':[[0,'182A42',100],[42,'FAFAFA',100],[100,'213446',100]],
            'page_affine_rgb':{'start':list(start),'end':list(end)}}


def path(name,a,b,style=None):
    points=[(32+192*a,90-96*a),(32+192*b,90-96*b),(48+192*b,122-96*b),(48+192*a,122-96*a)]
    node={'id':name,'type':'path','geometry':{'commands':[['M',*points[0]]]+[['L',*p] for p in points[1:]]+[['Z']]}}
    if style:node['style']={'fill':style}
    return node


def scene(roots,fill=None):
    return {'schema_version':1,'page':{'width':290,'height':162},'style':{'fill':fill or paint(),'stroke':None},'objects':roots}


def test_field_preserved_through_unified_entry_and_native_stop_edit(tmp_path):
    from edit_native import patch_pptx,read_inventory
    nodes=[path('short',0,.37),path('long',.37,1)];s=scene(nodes)
    p=tmp_path/'source.json';p.write_text(json.dumps(s));deck=tmp_path/'artifact.pptx'
    status=run_request('用场景 JSON 编译出可编辑 PPTX',sources=[p],destination=deck)
    assert status['status']=='succeeded'
    shapes=read_inventory(deck)['slides'][0]['shapes']
    assert len(shapes)==2 and all(x['type']=='sp' and x['fill']['type']=='gradFill' for x in shapes)
    assert all(any(st['rgb']=='FAFAFA' for st in x['fill']['stops']) for x in shapes)
    a,b=Presentation(deck).slides[0].shapes
    # One page direction, unequal native fill bounds, not repeating the same local ramp.
    assert [n.get('ang') for n in a._element.xpath('.//a:lin')]==[n.get('ang') for n in b._element.xpath('.//a:lin')]
    assert [n.get('pos') for n in a._element.xpath('.//a:gs')]!=[n.get('pos') for n in b._element.xpath('.//a:gs')]
    idx=next(x['index'] for x in shapes[0]['fill']['stops'] if x['rgb']=='FAFAFA')
    patched=tmp_path/'local.pptx';patch_pptx(deck,patched,[{'slide':1,'semantic_id':'short','gradient_stops':[{'index':idx,'rgb':'FFAAAA'}]}])
    out=Presentation(patched);assert out.slides[0].shapes[1]._element.xml==b._element.xml


def test_parameter_binding_and_svg_transform_use_final_page_commands():
    from scene_diff import diff_scenes
    src={'id':'oblique','type':'svg_path','geometry':{'d':'M 0 0 L 66 0 Q 90 10 66 20 L 0 20 Z','matrix':[.9,-.3,.4,1.1,20,55]}}
    a=scene([{'id':'part','type':'group','transform':{'translate':[25,10],'scale':1.5},'children':[src]}],paint((30,90),('ex',122)))
    a['parameters']={'ex':55};b=deepcopy(a);b['parameters']['ex']=74
    old=SceneCompiler().compile(a);new=SceneCompiler().compile(b)
    assert old.objects['oblique']._element.xml!=new.objects['oblique']._element.xml
    changes=diff_scenes(a,b);assert 'oblique' in changes['affected_ids']


@pytest.mark.parametrize('defect',['transparent','open','rect','theme','coincident','mix','unsorted','stroke'])
def test_bad_fields_reject_no_substitution_or_output(tmp_path,defect):
    n=path('k',0,1);f=paint()
    if defect=='transparent':f['stops'][1][2]=65
    if defect=='open':n['geometry']['commands'].pop()
    if defect=='rect':n={'id':'k','type':'rect','geometry':{'x':10,'y':10,'width':40,'height':20}}
    if defect=='theme':f['stops'][0][1]='accent1'
    if defect=='coincident':f['page_affine_rgb']['end']=f['page_affine_rgb']['start']
    if defect=='mix':f['angle']=15
    if defect=='unsorted':f['stops'].reverse()
    s=scene([n],f)
    if defect=='stroke':s['style']={'fill':'CCCCCC','stroke':f}
    with pytest.raises(ValueError):SceneCompiler().compile(s)


def test_render_oblique_shared_field_not_repeating_on_unequal_strips(tmp_path):
    soffice=shutil.which('soffice') or shutil.which('libreoffice')
    if not soffice:pytest.skip('LibreOffice rendering host unavailable')
    fitz=pytest.importorskip('fitz');np=pytest.importorskip('numpy')
    base=paint(); local={'stops':base['stops'],'angle':63.4349488229}
    inputs={'whole':scene([path('one',0,1)]),'split':scene([path('a',0,.37),path('b',.37,1)]),
            'local':scene([path('a',0,.37),path('b',.37,1)],local)}
    files=[]
    for key, val in inputs.items():
        f=tmp_path/(key+'.pptx');SceneCompiler().compile(val).canvas.save(f);files.append(f)
    subprocess.run([soffice,'-env:UserInstallation='+(tmp_path/'office').as_uri(),'--headless','--convert-to','pdf','--outdir',str(tmp_path),*map(str,files)],
                   check=True,timeout=90,capture_output=True)
    def pixels(k):
        with fitz.open(tmp_path/(k+'.pdf')) as doc:
            pg=doc[0];p=pg.get_pixmap(matrix=fitz.Matrix(290/pg.rect.width,162/pg.rect.height),alpha=False)
        return np.frombuffer(p.samples,np.uint8).reshape(p.height,p.width,3).astype(int)
    a,b,c=[pixels(k) for k in ('whole','split','local')]
    yy,xx=np.indices(a.shape[:2]);rx,ry=xx-32,yy-90
    u=(rx*192-ry*96)/(192**2+96**2);v=(rx*16+ry*32)/(16**2+32**2)
    mask=(u>.03)&(u<.96)&(abs(u-.37)>.025)&(v>.1)&(v<.88)
    assert mask.sum()>3000
    assert abs(a-b)[mask].mean()<2.5
    assert abs(a-c)[mask].mean()>15
