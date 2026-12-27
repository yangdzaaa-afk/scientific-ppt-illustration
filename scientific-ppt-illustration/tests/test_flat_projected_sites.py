# SPDX-License-Identifier: MIT
"""A flat declared palette is not a synonym for turning off the glint layer."""
from copy import deepcopy
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree as E
import pytest
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_style import check_reviewed_scene_look,inspect_native_paint
from reference_reconstruction import reconstruction_handoff
from edit_native import N,_identity,_metadata
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_projected_surface import register_projected_surface_scene
def compiler(**kw):return SceneCompiler(register_projected_surface_scene(default_registry(),PreparedGeometry),**kw)
def scene():
    return {'schema_version':1,'page':{'width':320,'height':190},'objects':[{'id':'Sites','type':'projected_surface',
        'transform':{'translate':[8,12],'scale':1.5},'geometry':{
        'radii':[12,7],'palette':{'base':'629394','match':'C79B52'},'corners':[[28,37],[138,25],[150,53],[35,68]],
        'rows':[{'sites':['base','match','base']},{'v':.6,'span':[.1,.7],'radii':[11,5],'offsets':{'1':[2.5,-1]},'reverse':True,'sites':['match','base','match']}],
        'appearance':{'mode':'flat','gloss':False}}}]}
flatpolicy={'mode':'preserve','source_look':'flat','plain_native_guard':True}
def doc(p):
    with ZipFile(p) as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))
def test_scoped_opaque_cells_keep_native_identity_geometry_order_and_exact_cost(tmp_path):
    s=scene();legacy=deepcopy(s);del legacy['objects'][0]['geometry']['appearance']['mode']
    c=compiler();base=c.prepare(legacy)[3][0].geometry;got=c.prepare(s)[3][0].geometry
    assert got.bounds==base.bounds and got.shape_count==base.shape_count==15 and got.path_commands==0
    p=tmp_path/'s.pptx';c.compile(s).canvas.save(p);root=doc(p)
    assert not root.xpath('.//a:gradFill|.//a:scene3d|.//a:outerShdw|.//p:pic',namespaces=N)
    body=root.xpath('.//p:sp[p:spPr/a:prstGeom[@prst="ellipse"]]',namespaces=N);assert len(body)==6
    recipe=[_metadata(_identity(n)) for n in body]
    assert [r['column'] for r in recipe]==[1,2,3,3,2,1] and all(r['role']=='body' for r in recipe)
    for n,r in zip(body,recipe):
        assert n.find('p:spPr/a:solidFill/a:srgbClr',N).get('val')==s['objects'][0]['geometry']['palette'][r['palette_key']]
    check_reviewed_scene_look(s['objects'][0],flatpolicy);inspect_native_paint(p,flatpolicy)
    check=tmp_path/'legacy.pptx';c.compile(legacy).canvas.save(check)
    assert len(doc(check).xpath('.//a:gradFill',namespaces=N))==6
    with pytest.raises(ValueError):check_reviewed_scene_look(legacy['objects'][0],flatpolicy)
    with pytest.raises(ValueError):inspect_native_paint(check,flatpolicy)
@pytest.mark.parametrize('bad',[{'light_from':[1,0]},{'rim_light_from':[1,0]},{'rim_fraction':0},{'gloss':True},{'gloss':0},{'mode':'metal'},{'opacity':85},{'shadow':False}])
def test_no_conflicting_paint_or_hidden_assumptions(bad):
    s=scene();o=s['objects'][0];o['geometry']['appearance'].update(bad)
    with pytest.raises(ValueError):compiler().prepare(s)
    with pytest.raises(ValueError):check_reviewed_scene_look(o,flatpolicy)
def test_flat_never_skips_budget_styles_or_legacy_look(tmp_path):
    s=scene();o=s['objects'][0];g=o['geometry']
    with pytest.raises(ValueError):compiler(max_shapes=14).prepare(s)
    g['material']={'material':'glass','opacity':50}
    with pytest.raises(ValueError):compiler().prepare(s)
    del g['material'];o['native3d']={'depth':3}
    with pytest.raises(ValueError):check_reviewed_scene_look(o,flatpolicy)
def test_only_requested_flat_sites_are_a_source_handoff(tmp_path):
    p=tmp_path/'flat.png';im=Image.new('RGB',(180,120),'white');im.paste('#779988',(40,20,100,85));im.save(p)
    for q,want in [('按参考图原样复原表面位点阵列，不要加高光',True),('按参考图复原线框，不要加高光',False)]:
        h=reconstruction_handoff(p,q)
        assert bool([x for x in h['capability_handoffs'] if 'appearance.mode=flat' in x['parameters']])==want
        assert not any('appearance.kind=projected_gloss' in x['parameters'] for x in h['capability_handoffs'])

@pytest.mark.parametrize('q,want',[
    ('按参考图复原读出点阵，保留原图里的实色椭圆。',True),
    ('Match the readout array with the author’s solid-colored ellipses.',True),
    ('复原表面位点，图中没有明确的材质信息。',False),
    ('复原表面位点，不要使用纯色椭圆。',False),
    ('不要使用表面位点阵列，保留纯色椭圆。',False),
    ('Use the website array of flat ellipses as an index.',False),
])
def test_varied_palette_handoff_requires_explicit_site_and_flat_intent(tmp_path,q,want):
    im=Image.new('RGB',(160,100),'white')
    for i in range(12):im.paste((20*i,240-15*i,50+7*i),(i*12,0,i*12+10,90))
    p=tmp_path/'varied.png';im.save(p)
    h=reconstruction_handoff(p,q)
    assert not h['style_policy']['plain_native_guard']
    assert bool([r for r in h['capability_handoffs'] if 'appearance.mode=flat' in r['parameters']])==want
