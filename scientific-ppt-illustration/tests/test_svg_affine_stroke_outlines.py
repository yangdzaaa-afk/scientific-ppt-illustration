# SPDX-License-Identifier: MIT
"""Public conversion, strict/default preservation, preflights and editable source-paint identities."""
import importlib.util,json,sys
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as E
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from svg_conversion_request import conversion_mode
from svg_import import import_svg
from svg_clip import ClipOptions
from scientific_ppt import run_request,_brief_result
from compile_svg import main as compile_svg

REQ='按参考图重建可编辑PPT，非等比描边展开为独立可编辑轮廓'
BASE='按参考图重建可编辑PPT'
GEO=pytest.mark.skipif(importlib.util.find_spec('shapely') is None,reason='optional SVG area geometry backend')
M='matrix(-1.2 .16 .55 .93 227 29)'
def doc(what):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="340" height="220">'+what+'</svg>').encode()
def plate():
    return doc('<rect id="rear" x="23" y="22" width="125" height="91" fill="#AACCDD"/>'
               '<path id="window" d="M12 20 L109 16 L136 72 L79 111 L22 93 Z" transform="'+M+'" '
               'fill="#C79A48" fill-opacity=".55" stroke="#32454B" stroke-opacity=".8" stroke-linejoin="bevel" stroke-width="8"/>'
               '<rect id="gauge" x="113" y="79" width="10" height="61" fill="#A93646"/>')
def xml(f):
    with ZipFile(f) as z:
        assert not any(k.startswith('ppt/media/') for k in z.namelist())
        return E.fromstring(z.read('ppt/slides/slide1.xml'))
def meta(n):
    val=n.xpath('./p:nvSpPr/p:cNvPr//*[local-name()="metadata"]|./p:nvGrpSpPr/p:cNvPr//*[local-name()="metadata"]',namespaces=n.nsmap)
    return json.loads(val[0].text)['metadata'] if val else {}
def leaves(n):
    return [(meta(s),s) for s in n.xpath('.//p:sp',namespaces=n.nsmap)]
def c14n(n):return E.tostring(n,method='c14n')


@pytest.mark.parametrize('q,mode',[(BASE,'strict'),(REQ,'outline'),
    ('convert this svg to editable powerpoint; outline the affine strokes as editable shapes','outline'),
    ('不要'+REQ,None),(REQ+'再补一条管道',None),(BASE+'，不要把非等比描边展开为独立可编辑轮廓',None),
    ('只检查是否需要非等比描边展开为独立可编辑轮廓，不要生成PPT',None)])
def test_complete_conversion_authorizes_representation_change_only(q,mode):
    assert conversion_mode(q)==mode


@GEO
def test_real_layer_stack_verified_hole_and_single_saved_role_edit(tmp_path):
    raw=plate();src=tmp_path/'window.svg';src.write_bytes(raw);dst=tmp_path/'layers.pptx'
    refused=run_request(BASE,sources=[src],destination=tmp_path/'strict.pptx')
    assert refused['status']=='failed' and not (tmp_path/'strict.pptx').exists()
    res=run_request(REQ,sources=[src],destination=dst);assert res['status']=='succeeded'
    brief=_brief_result(res)['result']['metadata']['report'];assert brief['affine_stroke_outlines']['count']==1
    rows=leaves(xml(dst));assert [(a['source_id'],a.get('role')) for a,b in rows]==[('rear',None),('window','fill'),('window','stroke'),('gauge',None)]
    assert rows[2][0]['outline_region']['holes']==1 and 'svg_clip' not in rows[2][0]
    for (m,s),col,alpha in zip(rows[1:3],('C79A48','32454B'),('55000','80000'),strict=True):
        rgb=s.xpath('./p:spPr/a:solidFill/a:srgbClr',namespaces=s.nsmap)[0]
        assert rgb.get('val')==col and rgb[0].get('val')==alpha
        assert not s.xpath('./p:spPr/a:ln/a:solidFill',namespaces=s.nsmap)
    ops=tmp_path/'ops.json';ops.write_text(json.dumps([{'slide':1,'within_semantic_id':'svg:window','role':'stroke','fill_rgb':'67489A'}]))
    target=tmp_path/'edit.pptx'
    from edit_native import patch_pptx
    patch_pptx(dst,target,json.loads(ops.read_text()))
    new=xml(target);c=leaves(new)[2][1].xpath('./p:spPr/a:solidFill/a:srgbClr',namespaces=new.nsmap)[0]
    assert c.get('val')=='67489A';c.set('val','32454B');assert c14n(xml(dst))==c14n(new) and src.read_bytes()==raw


@GEO
def test_scoped_direct_cli_and_unpainted_line_default(tmp_path):
    src=tmp_path/'wire.svg';raw=doc('<line id="lead" x1="15" y1="30" x2="120" y2="104" stroke="#364958" stroke-width="9" transform="'+M+'"/>')
    src.write_bytes(raw);out=tmp_path/'wire.pptx';compile_svg(['--svg',str(src),'--output',str(out),'--affine-strokes','outline'])
    [(m,s)]=leaves(xml(out));assert m['role']=='stroke' and m['source_id']=='lead'
    srcscene=json.loads(out.with_suffix('.scene.json').read_bytes())['source_scene']
    assert srcscene['metadata']['outline_work']['paint_entities']==1 and 'clipping' not in srcscene['metadata']
    for opt in (ClipOptions(max_transformed_vertices=3),ClipOptions(max_output_commands=3)):
        with pytest.raises(ValueError,match='budget'):import_svg(raw,affine_strokes='outline',clip_options=opt)
    missing=doc('<path d="M10 10 H30 V40 Z M20 16 H41 V56 Z" transform="'+M+'" stroke="blue" fill="red"/>')
    with pytest.raises(ValueError,match='compound'):import_svg(missing,affine_strokes='outline')


def test_compact_controls_still_use_native_pen_without_optional_geometry():
    raw=doc('<path d="M20 30 H145" transform="rotate(5)" stroke="blue" fill="none"/><rect x="20" y="55" width="34" height="13"/>')
    assert import_svg(raw)==import_svg(raw,affine_strokes='outline')
    with pytest.raises(ValueError,match='strict or outline'):import_svg(raw,affine_strokes='average')
