# SPDX-License-Identifier: MIT
"""An authored isolated group is composited once; the substrate must remain a real object."""
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_import import import_svg
from svg_clip import ClipOptions
def doc(body=''):
    return '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100"><rect id="paper" width="160" height="100" fill="#CCBB99"/>'+body+'</svg>'
def group(children,alpha='.4',extra=''):
    return '<g id="film" opacity="'+alpha+'" '+extra+'>'+children+'</g>'
a='<rect id="a" x="15" y="10" width="86" height="56" fill="#679AAB"/>'
b='<rect id="b" x="62" y="33" width="60" height="48" fill="#AD8C62"/>'
def leaves(sc):return sc['objects'][0]['children'][-1]['children']
def source(c):return c['metadata']['source_id']
def test_overlapping_opaque_interiors_resolve_once_not_baked():
    pytest.importorskip('shapely');sc=import_svg(doc(group(a+b)));p,q=leaves(sc)
    assert [source(p),source(q)]==['a','b'] and p['type']=='path' and q['type']=='svg_path'
    assert p['style']['fill']==['679AAB',40] and q['style']['fill']==['AD8C62',40]
    assert p['metadata']['svg_isolated_paint']['opaque_members_in_front']==[q['id']]
    assert q['metadata']['svg_isolated_paint']['opaque_members_in_front']==[] and sc['metadata']['svg_opacity']['clipped_members']==1
    assert sc['objects'][0]['children'][0]['style']['fill']=='CCBB99'
def test_hidden_paint_is_reported_and_backdrop_not_flattened():
    pytest.importorskip('shapely');sc=import_svg(doc(group(a+b.replace('x="62" y="33" width="60" height="48"','x="7" y="5" width="126" height="82"'))))
    assert [source(n) for n in leaves(sc)]==['b'];record=sc['objects'][0]['children'][-1]['metadata']['svg_isolated_group']
    assert [r['source_id'] for r in record['fully_hidden_members']]==['a']
def test_nonoverlap_and_single_curve_do_not_require_boolean_backend(monkeypatch):
    import svg_clip
    def unexpected(*v,**kw):raise AssertionError('unneeded geometry backend')
    monkeypatch.setattr(svg_clip.ClipEngine,'fill',unexpected)
    c='<ellipse id="oval" cx="18" cy="20" rx="12" ry="7" fill="#556677" fill-opacity=".625"/>'
    sc=import_svg(doc(group(c+b,'.36')));p,q=leaves(sc);assert p['type']==q['type']=='svg_path'
    assert p['style']['fill']==['556677',22.5] and q['style']['fill']==['AD8C62',36]
    lone=import_svg(doc(c.replace('fill-opacity=".625"','opacity=".625"')))
    assert lone['objects'][0]['children'][1]['style']['fill']==['556677',62.5]
def test_child_opacity_and_group_opacity_are_distinct_values():
    s=import_svg(doc(group(a.replace('/>',' fill-opacity=".8" opacity=".3"/>'),'.5')));c=leaves(s)[0]
    assert c['style']['fill']==['679AAB',12] and c['metadata']['svg_object_opacity']['native_alpha']==12000
    s=import_svg(doc(group(a.replace('/>',' opacity="inherit"/>'),'.5')));assert leaves(s)[0]['style']['fill'][1]==25
def test_inline_style_overrides_attribute_with_existing_fill_alpha():
    s=import_svg(doc(group(a.replace('/>',' fill-opacity=".75"/>'),'.2','style="opacity:.48"')));assert leaves(s)[0]['style']['fill']==['679AAB',36]
def test_lower_translucency_under_opaque_only():
    pytest.importorskip('shapely');s=import_svg(doc(group(a.replace('/>',' fill-opacity=".5"/>')+b,'.4')));assert [p['style']['fill'][1] for p in leaves(s)]==[20,40]
@pytest.mark.parametrize('fragment',[
    group(a+b.replace('/>',' fill-opacity=".6"/>')),
    group(a+b.replace('/>',' opacity=".6"/>')),group(a+'<g>'+b+'</g>'),group(a+'<text x="2" y="2">no</text>'),
    group(a.replace('/>',' stroke="red"/>')),group('<path d="M1,1 L24,3 L19,20" fill="red"/>'),
    group(a,'0'),group(a,'1.01'),group(a,'.0000001'),group(a.replace('fill="#679AAB"','fill="none"')),
    group(a+'<ellipse cx="75" cy="33" rx="40" ry="20"/>'),group(a.replace('/>',' clip-path="url(#c)"/>')),
    '<g opacity=".5"><use href="#a"/></g>'+a,
    '<rect width="80" height="40" stroke="red" opacity=".5"/>',
    ])
def test_unbound_compositing_never_returns_flattened_art(fragment):
    with pytest.raises(ValueError):import_svg(doc(fragment))
def test_clipping_work_budget_applies_to_opaque_internal_difference():
    with pytest.raises(ValueError,match='budget'):import_svg(doc(group(a+b)),clip_options=ClipOptions(max_boolean_operations=1))
def test_independent_translucent_groups_not_clipped_against_each_other():
    sc=import_svg(doc(group(a,'.4')+group(b,'.6').replace('id="film"','id="other"')))
    g,h=sc['objects'][0]['children'][1:];assert g['children'][0]['type']==h['children'][0]['type']=='svg_path' and sc['metadata']['svg_opacity']['clipped_members']==0

def test_directory_original_and_saved_readback_are_bound(tmp_path):
    from scene_delivery import compile_scene_ir
    from hashlib import sha256
    from zipfile import ZipFile
    from lxml import etree as E
    from svg_group_opacity import verify_saved
    data=doc(group(a+b)).encode();sc=import_svg(data);out=tmp_path/'out';deck,r=compile_scene_ir(sc,out,authored_svg_source=data)
    assert (out/'authored-source.svg').read_bytes()==data
    assert r['svg_source_retention']=={'sha256':sha256(data).hexdigest(),'storage':'authored-source.svg','saved_native_alpha_verified':2,'saved_isolated_groups_verified':1}
    assert sc['metadata']['svg_opacity']['editable_source_id_examples']==['svg:a','svg:b']
    altered=tmp_path/'altered.pptx'
    with ZipFile(deck) as z,ZipFile(altered,'w') as q:
        for it in z.infolist():
            v=z.read(it)
            if it.filename=='ppt/slides/slide1.xml':
                root=E.fromstring(v);next(root.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}alpha')).set('val','60000');v=E.tostring(root)
            q.writestr(it,v)
    with pytest.raises(ValueError,match='opacity'):verify_saved(altered,sc)
    with pytest.raises(ValueError,match='source-bound'):compile_scene_ir(sc,tmp_path/'wrong',authored_svg_source=data+b' ')
    assert not (tmp_path/'wrong').exists()
def test_single_file_keeps_source_external_and_use_ids_stay_ambiguous(tmp_path):
    from scene_delivery import compile_scene_ir
    raw=doc('<defs>'+group(a+b)+'</defs><use href="#film"/><use href="#film" x="12"/>').encode()
    sc=import_svg(raw);assert sc['metadata']['svg_opacity']['editable_source_id_examples']==[]
    f,r=compile_scene_ir(sc,tmp_path/'result.pptx',authored_svg_source=raw)
    assert f.exists() and r['svg_source_retention']['storage']=='original_input_not_embedded' and not (tmp_path/'authored-source.svg').exists()
