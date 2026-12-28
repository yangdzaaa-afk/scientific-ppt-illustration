# SPDX-License-Identifier: MIT
"""Check declared dash patterns and protected group edits via an independent small source."""
from copy import deepcopy
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree as E
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_import import import_svg
from svg_conversion_request import conversion_mode
from named_group_move import requested_move,bind_saved_group
from scientific_ppt import run_request

def doc(body):
    return '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180">'+body+'</svg>'

def wire(d='M0 10h80',attr='stroke-dasharray="8 3"',extra=''):
    return '<path fill="none" stroke="#123456" stroke-width="2" '+attr+' '+extra+' d="'+d+'"/>'

@pytest.mark.parametrize('attr',[
    'stroke-dasharray="3 2 4 3"','stroke-dasharray="3 2 2 2 5 2"',
    'stroke-dasharray="3 0"','stroke-dasharray="3 -1"','stroke-dasharray="0.0001 1"',
    'stroke-dasharray="5"','stroke-dasharray="2,3,"','stroke-dasharray="3px,,5px"',
    'stroke-dasharray="10% 10%"','stroke-dasharray="2 3" stroke-linecap="round"',
    'stroke-dasharray="1 1" stroke-dashoffset="2"',
])
def test_no_substitution_for_unrepresentable_signals(attr):
    with pytest.raises(ValueError):import_svg(doc(wire(attr=attr)))

@pytest.mark.parametrize('d',['M3 3H55Z','M1 2h0','M10 10h40M30 30h50','M0 0L100000 0'])
def test_unsupported_shape_and_paint_budget(d):
    with pytest.raises(ValueError):import_svg(doc(wire(d)))

def test_inherited_pattern_and_local_solid_reset():
    src=doc('<g stroke-dasharray="8px, 3px, 2px, 3px" transform="scale(1.5)">'
        +wire('M10 10Q40 50 70 15',attr='')+wire('M10 60h55',attr='style="stroke-dasharray:none"')+'</g>')
    a,b=import_svg(src)['objects'][0]['children'][0]['children']
    assert a['style']['line_dash']==[400000,150000,100000,150000] and a['style']['line_width']==3
    assert 'line_dash' not in b['style']
    with pytest.raises(ValueError):import_svg(doc('<g transform="scale(1.5 2)">'+wire()+'</g>'),affine_strokes='outline')

def test_bounded_language_rejects_extra_actions():
    yes='请把这份电极流程图 SVG 忠实转成一页原生可编辑 PowerPoint：保留线型、文字和原来分组，不加高光'
    assert conversion_mode(yes)=='strict'
    for no in [yes+'，再反转箭头',yes.replace('保留','改变'),yes.replace('这份电极','未审查请先动电极'),yes+'？']:
        assert conversion_mode(no) is None
    assert requested_move('请在已保存的 PPTX 副本中，只把第 1 页的 ProbeUnit 组向左移动 3 mm，其他对象保持不变。')['group']=='ProbeUnit'
    assert requested_move('只把第1页的 ProbeUnit 组向左移动3mm，再换颜色') is None

def test_two_exact_source_bindings_not_merged(tmp_path):
    src=tmp_path/'ph.svg';src.write_text(doc('<defs><g id="Electrode"><path d="M0 0h30v20Z" fill="#987"/></g></defs>'
       '<use href="#Electrode" x="20" y="30"/><use href="#Electrode" x="150" y="30"/>'))
    dest=tmp_path/'ph.pptx'
    assert run_request('按参考图重建可编辑PPT',sources=[src],destination=dest)['status']=='succeeded'
    for name in ('Electrode','svg:Electrode','electrode','missing'):
        with pytest.raises(ValueError,match='unique'):
            bind_saved_group(dest,{'slide':1,'group':name,'move_mm':[0,1]})

def test_copy_preserves_source_dash_law_scoped_edit(tmp_path):
    src=tmp_path/'route.svg'
    src.write_text(doc('<g id="Reference"><path d="M1 1h12v6Z"/></g><g id="ProbeUnit">'+
        wire('M10 20Q40 65 100 100','id="a" stroke-dasharray="6 4 2 4"')+
        '<path d="M92 96L103 100L98 90Z" fill="#123456"/></g>'))
    dest=tmp_path/'native.pptx';edit=tmp_path/'moved.pptx'
    p=run_request('请把这份示意图 SVG 原样转换为原生可编辑 PPT，保留箭头方向以及原有分组',sources=[src],destination=dest)
    assert p['status']=='succeeded';rep=p['artifacts']['result_1']['metadata']['report']['svg_dashed_strokes']
    assert rep['count']==1 and rep['source_examples']==['a']
    assert run_request('只把第1页的 ProbeUnit 组整体向下移动3毫米，其他对象保持不变',sources=[dest],destination=edit)['status']=='succeeded'
    with ZipFile(dest) as a,ZipFile(edit) as b:
        assert [n for n in a.namelist() if a.read(n)!=b.read(n)]==['ppt/slides/slide1.xml']
        x,y=[E.fromstring(z.read('ppt/slides/slide1.xml')) for z in (a,b)]
        for root in (x,y):
            assert [(k.get('d'),k.get('sp')) for k in root.xpath('.//a:custDash/a:ds',namespaces=root.nsmap)]==[('300000','200000'),('100000','200000')]
            assert len(root.xpath('.//a:quadBezTo',namespaces=root.nsmap))==1
        offsets=lambda r:r.xpath('.//p:grpSpPr/a:xfrm/a:off',namespaces=r.nsmap)
        changed=[(i,j) for i,j in zip(offsets(x),offsets(y)) if i.attrib!=j.attrib]
        assert len(changed)==1;i,j=changed[0];assert int(j.get('y'))-int(i.get('y'))==108000
        j.set('y',i.get('y'));assert E.tostring(x,method='c14n')==E.tostring(y,method='c14n')

def test_attached_vector_reference_preservation_is_not_a_local_edit(tmp_path):
    q='按这张参考图原样重建为原生可编辑 PPT，保留每层构图、遮挡、文本与颜色，不美化、不改科学关系'
    src=tmp_path/'source.svg';src.write_text(doc('<rect id="layer" width="100" height="60" fill="#AABBCC"/>'))
    dst=tmp_path/'result.pptx'
    assert conversion_mode(q)=='strict'
    res=run_request(q,sources=[src],destination=dst)
    assert res['status']=='succeeded' and dst.is_file()
    for extra in ('，再翻转箭头','，换成蓝色','，不保留标签','，请修改分子结构'):
        assert conversion_mode(q+extra) is None

@pytest.mark.parametrize('request_text',[
    '请把这张SVG原样转为原生可编辑PPT，保留三种信号虚线各自的实段与间隙',
    '按参考图忠实重建为原生可编辑PPT，保留配色和多种虚线的实段与间隙以及文字',
    '把这张 SVG 转成能拆开的 PPT。',
    '把这张 SVG 转成能拆开的 PPT。三种虚线原来各有各的长短和间隔，别变成同一种线。',
])
def test_whole_preservation_properties_bind_and_retain_native_dash_patterns(tmp_path,request_text):
    src=tmp_path/'signals.svg'
    src.write_text(doc('<g id="Signals">'+
        wire('M10 20h90','stroke-dasharray="8 3"')+
        wire('M10 45h90','stroke-dasharray="4 2"')+
        wire('M10 70h90','stroke-dasharray="6 4 2 4"')+
        '</g><text x="10" y="95" font-size="12">Probe</text>'))
    out=tmp_path/'signals.pptx'
    r=run_request(request_text,sources=[src],destination=out)
    assert r['status']=='succeeded' and out.is_file()
    with ZipFile(out) as z:
        x=E.fromstring(z.read('ppt/slides/slide1.xml'));ns=x.nsmap
        assert x.xpath('.//a:t/text()',namespaces=ns)==['Probe']
        assert not x.xpath('.//p:pic',namespaces=ns)
        assert [[(e.get('d'),e.get('sp')) for e in dash] for dash in
                x.xpath('.//a:custDash',namespaces=ns)]==[
               [('400000','150000')],[('200000','100000')],[('300000','200000'),('100000','200000')]]
    for extra in ('以及反转箭头','与换成直线','、再加一条信号线'):
        assert conversion_mode(request_text+extra) is None

def test_component_destination_does_not_grant_other_actions_or_guess_source_styles(tmp_path):
    from svg_conversion_request import emf_conversion_requested
    q='把这张 SVG 转成能拆开的 PPT。'
    src=tmp_path/'one.svg';src.write_text(doc(wire('M10 20h90','stroke-dasharray="8 3"')+
                                               wire('M10 45h90','stroke-dasharray="8 3 8 3"')))
    original=src.read_bytes()
    # Two paths, the same repeating dash/gap cycle: don't invent a second style.
    for i,(phrase,expected) in enumerate([
        (q+'保留两种虚线各自的实段与间隙。','失败：虚线'),
        (q+'保留虚线但把箭头改成红色。','源属性未绑定'),
        ('只想了解能不能'+q,'非转换'),('把已有 PPT 里的 SVG 组拆开。','非转换'),
        ('把这张 SVG 当图片嵌入 PPT。','非转换')]):
        dst=tmp_path/f'no-{i}.pptx';state=run_request(phrase,sources=[src],destination=dst)
        assert state['status']!='succeeded' and not dst.exists() and src.read_bytes()==original
        if expected=='失败：虚线':
            assert any('1 种' in (n.get('error') or '') for n in state['nodes'])
        elif expected=='源属性未绑定':
            assert '附加条件未绑定' in str(state['action_registry']['missing_parameters'])
        else:assert conversion_mode(phrase) is None
    duplicate=tmp_path/'duplicate.pptx'
    assert run_request(q,sources=[src,src],destination=duplicate)['status']!='succeeded' and not duplicate.exists()
    assert not emf_conversion_requested(q.replace('SVG','EMF'))


def test_named_svg_replica_uses_the_existing_strict_transfer(tmp_path):
    from hashlib import sha256
    from edit_native import N
    from svg_conversion_request import emf_conversion_requested
    q='将这份SVG原样复刻为原生可编辑的PPT，保留分组、图层顺序、文字与原配色'
    src=tmp_path/'author.svg';src.write_text(doc(
        '<g id="panel"><rect id="band" x="13" y="14" width="52" height="23" fill="#34718d"/>'
        '<text id="name" x="15" y="70" font-family="Arial">sample A</text></g>'))
    original=src.read_bytes();dst=tmp_path/'copy.pptx'
    state=run_request(q,sources=[src],destination=dst)
    assert state['status']=='succeeded' and state['metadata']['route']=='scene_compile'
    assert state['artifacts']['result_1']['metadata']['report']['source_svg_sha256']==sha256(original).hexdigest()
    with ZipFile(dst) as z:slide=E.fromstring(z.read('ppt/slides/slide1.xml'))
    assert slide.xpath('//a:t/text()',namespaces=N)==['sample A']
    assert len(slide.findall('.//p:sp',N))==2 and not slide.findall('.//p:pic',N)
    assert src.read_bytes()==original
    for text in [q+'，然后添加高光',q.replace('原样复刻为','仅作为参考重设计为'),
                 '用 SVG 只作配色参考，按照片重新设计为原生可编辑PPT',q+'，转成位图']:
        assert conversion_mode(text) is None
    # The local EMF adapter maps its own conversion grammar, not literal SVG recreations.
    assert not emf_conversion_requested(q.replace('SVG','EMF'))


def test_named_svg_replica_does_not_choose_a_source_or_wrong_output(tmp_path):
    q='将这份 SVG 原样复刻为原生可编辑的 PPT'
    first,second=tmp_path/'first.svg',tmp_path/'second.svg'
    first.write_text(doc(wire()));second.write_text(doc(wire('M3 11h90')))
    original=first.read_bytes();out=tmp_path/'out.pptx'
    from PIL import Image
    raster=tmp_path/'role.png';Image.new('RGB',(32,24),'white').save(raster)
    for inputs in ([],[first,first],[first,second],[raster],[raster,first],[first,raster]):
        r=run_request(q,sources=inputs,destination=out)
        assert r['status']=='needs_input' and not out.exists()
    for path,options in ((tmp_path/'bad.pdf',{}),(out,{'assemble':True}),(out,{'allow_host':True}),(out,{'operations':[]})):
        assert run_request(q,sources=[first],destination=path,**options)['status']=='needs_input' and not path.exists()
    assert first.read_bytes()==original
