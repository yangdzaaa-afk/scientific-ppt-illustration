# SPDX-License-Identifier: MIT
"""An existing approximate representation is not a default vector conversion."""
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_conversion_request import conversion_mode,emf_conversion_requested
from scientific_ppt import run_request,_brief_result
from edit_native import N,_identity,_metadata

ZH='按参考图重建可编辑PPT'
EN='Convert the SVG to editable PowerPoint'
Q=ZH+'，源图的渐变可用原生渐变做未校准的视觉近似'
EQ=EN+'; approximate source gradients with native gradients'
XML='ppt/slides/slide1.xml'
SRC=b'''<svg xmlns="http://www.w3.org/2000/svg" width="240" height="150">
  <defs><linearGradient id="field" gradientUnits="userSpaceOnUse" x1="12" y1="10" x2="127" y2="87">
  <stop stop-color="#445566"/><stop offset=".5" stop-color="#ADBBAC"/><stop offset="1" stop-color="#E2DBC6"/></linearGradient></defs>
  <g id="holder"><path id="Tilt" d="M13 41L119 10L151 77L48 94Z" fill="url(#field)"/>
  <rect id="Cover" x="56" y="31" width="18" height="28" fill="#C5916B"/></g></svg>'''

@pytest.mark.parametrize('q',[Q,EQ,Q+'，不给实色处新增高光。',ZH+'，仅对原图中已有的渐变使用原生渐变近似',
    '请把这张校准片示意图SVG原样转为可编辑原生PPT，源渐变可用原生渐变近似',
    EN+'; allow an uncalibrated native gradient approximation for the existing gradients; do not add highlights elsewhere.'])
def test_exact_positive_conversion(q):
    assert conversion_mode(q)=='native-approximation'
    assert not emf_conversion_requested(q)

@pytest.mark.parametrize('q',[ZH+'，保留渐变',Q.replace('可用','不能用'),Q.replace('可用','是否可用'),Q+'，再移动夹具',
    Q+'，必须达到像素级精确', '仅检查'+Q,Q+'，把全部物体改为球体',Q+'，非等比描边展开为独立可编辑轮廓',
    EQ.replace('approximate','do not approximate'),EQ+'; change the support too',EQ+'; require exact visible equality',
    '请把像素精确结构图SVG原样转为可编辑原生PPT，源渐变可用原生渐变近似',
    '请把反应SVG转换成可编辑PPT，并预测产物，源渐变可用原生渐变近似'])
def test_do_not_take_keyword_negation_or_extra_edits(q):
    assert conversion_mode(q) is None
    assert not emf_conversion_requested(q)

def test_public_real_file_bound_mode_and_report(tmp_path):
    src=tmp_path/'drawing.svg';src.write_bytes(SRC)
    assert conversion_mode(ZH)=='strict' and conversion_mode(ZH+'，非等比描边展开为独立可编辑轮廓')=='outline'
    bad=tmp_path/'strict.pptx';assert run_request(ZH,sources=[src],destination=bad)['status']!='succeeded' and not bad.exists()
    out=tmp_path/'native.pptx';r=run_request(Q,sources=[src],destination=out)
    assert r['status']=='succeeded'
    rep=r['artifacts']['result_1']['metadata']['report']['source_gradient_approximation']
    assert _brief_result(r)['result']['metadata']['report']['source_gradient_approximation']==rep
    assert rep['mode']=='native-approximation' and rep['source_gradient_shapes']==1 and rep['rendered_error_bound'] is None
    with ZipFile(out) as z:root=E.fromstring(z.read(XML))
    assert not root.xpath('//p:pic|//a:blip',namespaces=N)
    assert [_metadata(_identity(n))['metadata']['source_id'] for n in root.findall('.//p:sp',N)]==['Tilt','Cover']
    assert len(root.xpath('//p:sp/p:spPr/a:gradFill/a:lin',namespaces=N))==1
    assert root.xpath('//p:sp[2]/p:spPr/a:solidFill/a:srgbClr',namespaces=N)[0].get('val')=='C5916B'

def test_permission_does_not_apply_a_paint_to_a_plain_object_or_unused_def(tmp_path):
    src=tmp_path/'drawing.svg';src.write_bytes(SRC.replace(b'url(#field)',b'#42657C'))
    files=[];scene_hashes=[]
    for q in (ZH,EQ):
        idx=len(files);out=tmp_path/f'result{idx}.pptx';r=run_request(q,sources=[src],destination=out)
        assert r['status']=='succeeded'
        with ZipFile(out) as z:files.append(z.read(XML))
        rep=r['artifacts']['result_1']['metadata']['report']
        scene_hashes.append(rep['source_sha256'].encode())
        if idx:assert rep['source_gradient_approximation']['source_gradient_shapes']==0
        else:assert 'source_gradient_approximation' not in rep
    # The same source SVG in two declared import policies has two distinct
    # scene hashes, bound in semantic metadata. All remaining XML is unchanged.
    assert scene_hashes[0]!=scene_hashes[1] and all(h in v for h,v in zip(scene_hashes,files))
    assert files[0].replace(scene_hashes[0],scene_hashes[1])==files[1]
    assert not E.fromstring(files[1]).xpath('//a:gradFill',namespaces=N)

@pytest.mark.parametrize('case',['raster','missing','two','compound','unsupported','wrong_destination','emf'])
def test_no_cross_source_permission_or_derived_authorization(tmp_path,case):
    from PIL import Image
    a=tmp_path/'source.svg';a.write_bytes(SRC);sources=[a];q=Q;out=tmp_path/'bad.pptx'
    if case=='raster':
        image=tmp_path/'source.png';Image.new('RGB',(240,150),'white').save(image);sources=[image]
    if case=='missing':sources=[]
    if case=='two':
        second=tmp_path/'other.svg';second.write_bytes(SRC.replace(b'Cover',b'Other'));sources.append(second)
    if case=='compound':q=Q+'，再画两个高光'
    if case=='unsupported':
        a.write_bytes(SRC.replace(b'linearGradient',b'radialGradient').replace(b'x1="12" y1="10" x2="127" y2="87"',b'cx=".5" cy=".5" fx=".1" r=".4"'))
    if case=='wrong_destination':out=tmp_path/'bad.pdf'
    if case=='emf':
        f=tmp_path/'source.emf';f.write_bytes(SRC);sources=[f]
    if case=='two':
        with pytest.raises(ValueError,match='unexpected extra source'):
            run_request(q,sources=sources,destination=out)
        assert not out.exists()
    else:
        r=run_request(q,sources=sources,destination=out)
        assert r['status']!='succeeded' and not out.exists()

def test_optin_alone_cannot_authorize_affine_stroke_or_gradient_pen(tmp_path):
    for i,payload in enumerate((
        SRC.replace(b'fill="url(#field)"',b'fill="url(#field)" transform="scale(1 .5)" stroke="black" stroke-width="2"'),
        SRC.replace(b'fill="url(#field)"',b'fill="none" stroke="url(#field)" stroke-width="3"'))):
        src=tmp_path/f'case{i}.svg';src.write_bytes(payload);out=tmp_path/f'case{i}.pptx'
        assert run_request(Q,sources=[src],destination=out)['status']!='succeeded' and not out.exists()


def test_existing_qualified_radial_keeps_native_path_and_alpha(tmp_path):
    src=tmp_path/'concentric.svg';src.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="140"><defs>'
        '<radialGradient id="lens" r="70.71067811865475%"><stop stop-color="#A2BFC5" stop-opacity=".6"/>'
        '<stop offset="1" stop-color="#405A61"/></radialGradient></defs>'
        '<circle id="Aperture" cx="100" cy="70" r="40" fill="url(#lens)"/></svg>')
    out=tmp_path/'saved.pptx';r=run_request(EQ,sources=[src],destination=out);assert r['status']=='succeeded'
    with ZipFile(out) as z:root=E.fromstring(z.read(XML))
    g,=root.findall('.//p:sp/p:spPr/a:gradFill',N)
    assert g.find('a:path',N).get('path')=='circle'
    assert g.find('a:gsLst/a:gs/a:srgbClr/a:alpha',N).get('val')=='60000'
