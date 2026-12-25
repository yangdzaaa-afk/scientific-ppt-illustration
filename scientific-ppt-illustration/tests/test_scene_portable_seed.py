# SPDX-License-Identifier: MIT
"""Only original compiler-equivalent portable packages may establish a seed."""
from base64 import b64decode,b64encode
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json,sys,zlib
from lxml import etree as E
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from scene_delivery import compile_scene_ir
from scene_baseline import _verify_seed,seed_bundle,inspect_acceptance,accept_bundle
from sphere_portable import NS,N,read,owner_pin
from sphere_paint_replay import raw
from edit_native import patch_pptx

def scene():
    return {'schema_version':1,'page':{'width':340,'height':200},'objects':[
        {'type':'rect','id':'paper','geometry':{'x':0,'y':0,'width':340,'height':200},'style':{'fill':'ABCDEF','stroke':None}},
        {'type':'sphere_material','id':'bead','geometry':{'frame':{'center':[112,103],'radius':33},
                                                          'material':{'material':'metal','base_rgb':'5C8095'}}},
        {'type':'text','id':'free','geometry':{'x':17,'y':20,'width':74,'height':16,'text':'Test'}}]}
@pytest.fixture(scope='module')
def sources(tmp_path_factory):
    d=tmp_path_factory.mktemp('source');sc=scene();original,_=compile_scene_ir(sc,d/'new.pptx',portable_spheres=True)
    plain,_=compile_scene_ir(sc,d/'plain.pptx');col=d/'edited.pptx';patch_pptx(original,col,[{'slide':1,'name':'bead','portable_sphere_rgb':'CDC72D'}])
    return sc,original,plain,col
def patch(src,dst,fn):
    with ZipFile(src) as a:
        members={k:a.read(k) for k in a.namelist()};fn(members)
        with ZipFile(dst,'x') as b:
            for k,v in members.items():b.writestr(k,v)
            b.comment=a.comment
    return dst
def test_original_and_ordinary_have_their_own_strict_seeds(sources,tmp_path):
    sc,orig,plain,col=sources;source_before=orig.read_bytes()
    seed=seed_bundle(sc,orig,tmp_path/'seed',actor='fixture author',reason='verified actual original')
    assert seed.pptx.read_bytes()==source_before and orig.read_bytes()==source_before
    assert seed.manifest['full_regeneration_allowed'] is False and set(seed.manifest['overrides'])=={'bead'}
    assert {r['part'] for r in seed.manifest['package_context_overrides']}=={'ppt/presentation.xml','ppt/slides/slide1.xml'}
    acceptance=json.loads((seed.path/'acceptance.json').read_text())
    assert acceptance['preserved_original_issuance_owners']==['bead']
    old=seed_bundle(sc,plain,tmp_path/'plain',actor='fixture author',reason='ordinary compiler output')
    assert old.manifest['full_regeneration_allowed'] and old.manifest['overrides']=={} and 'preserved_original_issuance_owners' not in json.loads((old.path/'acceptance.json').read_text())
    with pytest.raises(ValueError,match='original issued sphere paint'):seed_bundle(sc,col,tmp_path/'notseed',actor='tester',reason='negative')
    assert not (tmp_path/'notseed').exists()

@pytest.mark.parametrize('case',['different-scene','missing-receipt','owner-mark','extra-presentation-attr','changed-related-shape','extra-package-member','changed-core','nested-carrier'])
def test_no_member_or_non_target_is_ignored(sources,tmp_path,case):
    sc,orig,plain,col=sources;sc=deepcopy(sc);dest=tmp_path/'damaged.pptx'
    def damage(m):
        if case=='different-scene':sc['objects'][1]['geometry']['frame']['radius']+=1;return
        if case=='extra-package-member':m['ppt/notes-unreviewed.txt']=b'not in source';return
        part={'changed-core':'docProps/core.xml','owner-mark':'ppt/slides/slide1.xml','changed-related-shape':'ppt/slides/slide1.xml','nested-carrier':'ppt/slides/slide1.xml'}.get(case,'ppt/presentation.xml')
        x=E.fromstring(m[part]);u=x.xpath('.//*[@uri=$u]',namespaces=N,u=NS)
        if case=='missing-receipt':u[0].getparent().remove(u[0])
        elif case=='owner-mark':u[0][0].set('issue','0'*32)
        elif case=='extra-presentation-attr':x.set('unreviewed','1')
        elif case=='nested-carrier':u[0].set('unexpected','1')
        elif case=='changed-related-shape':x.find('.//p:sp/p:spPr/a:solidFill/a:srgbClr',N).set('val','1F2E3D')
        elif case=='changed-core':E.SubElement(x,'unapproved').text='extra'
        m[part]=E.tostring(x,encoding='UTF-8',xml_declaration=True,standalone=True)
    patch(orig,dest,damage);before=dest.read_bytes()
    with pytest.raises(ValueError):_verify_seed(sc,dest)
    assert dest.read_bytes()==before

def test_seed_recomputes_coefficients_not_just_present_state(sources,tmp_path):
    from sphere_portable import inspect
    sc,orig,_,_=sources;dst=tmp_path/'different-origin-parameters.pptx'
    # Distinct representations of the SAME numeric coefficient render identically.
    # Even a self-consistent receipt describing them is not the author's exact emitted original.
    def alter(m):
        pres='ppt/presentation.xml';part='ppt/slides/slide1.xml';x,y=[E.fromstring(m[k]) for k in (pres,part)]
        c=read(x);row=c['owners'][0]['rows'][0];d=row['dials'][0];mantissa,power=d.split('p');row['dials'][0]=mantissa+'0p'+power
        assert float.fromhex(d)==float.fromhex(row['dials'][0])
        payload=raw(c);node=x.xpath('./p:extLst/p:ext[@uri=$u]/*',namespaces=N,u=NS)[0];node.set('pin',sha256(payload).hexdigest());node.text=b64encode(zlib.compress(payload,6)).decode()
        node=y.xpath('.//a:ext[@uri=$u]/*',namespaces=N,u=NS)[0];node.set('pin',owner_pin(c['owners'][0],c))
        m[pres],m[part]=[E.tostring(v,encoding='UTF-8',xml_declaration=True,standalone=True) for v in (x,y)]
        inspect(m[pres],y) # current package is internally consistent, not independently re-emitted
    patch(orig,dst,alter)
    with pytest.raises(ValueError,match='actual compiler output'):_verify_seed(sc,dst)
