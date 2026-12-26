# SPDX-License-Identifier: MIT
"""Native EMF playback states must not silently become colors, paths or Origin semantics."""
import json,sys
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import run_request,_brief_result
from emf_native import import_emf
from svg_conversion_request import emf_conversion_requested
from test_emf_native import record,emf

ASK='把这张 EMF 原样转成可编辑原生 PPT'
save=lambda:record(33)
restore=lambda n:record(34,n&0xffffffff)
sel=lambda i:record(37,i)


def test_nested_paint_restores_and_source_number_selects_one_saved_shape(tmp_path):
    raw=emf(sel(0x80000008),record(39,1,0,0x113355,0),record(39,2,0,0x6688aa,0),
            sel(1),record(43,24,20,140,80),save(),sel(2),record(43,45,52,170,114),save(),
            sel(0x80000004),record(42,74,70,128,105),restore(-2),record(43,200,80,280,105))
    src=tmp_path/'specimen.emf';dst=tmp_path/'figure.pptx';src.write_bytes(raw)
    state=run_request(ASK,sources=[src],destination=dst);assert state['status']=='succeeded'
    report=_brief_result(state)['result']['metadata']['report']['emf_native']
    assert report['sha256']==sha256(raw).hexdigest() and report['frame_mm']==pytest.approx([80,50])
    assert report['saved_dc']=={'saves':2,'restores':1,'max_depth':2,'unrestored_at_eof':0}
    def root(f):
        with ZipFile(f) as z:
            assert not any(k.startswith(('ppt/media/','ppt/embeddings/')) for k in z.namelist())
            return E.fromstring(z.read('ppt/slides/slide1.xml'))
    n=root(dst);rows=n.xpath('.//p:sp',namespaces=n.nsmap)
    assert [(r.xpath('string(./p:nvSpPr/p:cNvPr/@name)',namespaces=n.nsmap),r.xpath('string(./p:spPr/a:solidFill/a:srgbClr/@val)',namespaces=n.nsmap))
            for r in rows]==[('emr-6','553311'),('emr-9','AA8866'),('emr-12','000000'),('emr-14','553311')]
    out=tmp_path/'edited.pptx'
    op=run_request('只把第1页形状“emr-9”的填充色改为 #6849B2',sources=[dst],destination=out);assert op['status']=='succeeded'
    y=root(out);c=y.xpath('.//p:spPr/a:solidFill/a:srgbClr[@val="6849B2"]',namespaces=y.nsmap);assert len(c)==1
    c[0].set('val','AA8866');assert E.tostring(n,method='c14n')==E.tostring(y,method='c14n') and src.read_bytes()==raw


@pytest.mark.parametrize('cmds',[[restore(1)],[restore(0)],[restore(-1)],[save(),restore(-2)],
    [save()]*33,[record(27,8,8),record(59),record(27,12,14),save()],
    [record(39,1,0,0x111111,0),sel(1),save(),sel(0x80000000),record(40,1)]])
def test_unsafe_state_never_writes_even_after_a_valid_primitive(tmp_path,cmds):
    src=tmp_path/'mixed.emf';out=tmp_path/'new.pptx';raw=emf(record(43,10,15,40,50),*cmds);src.write_bytes(raw)
    assert run_request(ASK,sources=[src],destination=out)['status']=='failed'
    assert not out.exists() and src.read_bytes()==raw


@pytest.mark.parametrize('ask,want',[(ASK,True),('按参考图重建可编辑PPT',True),('Convert this EMF to an editable PowerPoint',True),
    ('不要'+ASK,False),(ASK+'并补全反应中间体',False),('Convert this SVG to an editable PPTX',False),
    ('只读检查 EMF，别写文件',False),('把 Origin 数据重新生成 EMF',False)])
def test_bound_pure_source_conversion(ask,want):
    assert emf_conversion_requested(ask)==want


def test_saved_winding_is_not_native_parity_and_single_self_crossing_refused():
    def rings(x):
        return [record(59),record(27,x,15),record(54,x+110,15),record(54,x+110,130),record(54,x,130),record(61),
                record(27,x+24,37),record(54,x+75,37),record(54,x+75,103),record(54,x+24,103),record(61),
                record(60),record(62,x,15,x+110,130)]
    source=emf(sel(0x80000008),sel(0x80000004),record(19,2),save(),record(19,1),*rings(20),restore(-1),*rings(165))
    pytest.importorskip('shapely')
    x=import_emf(source)['objects'][0]['children'];assert x[0]['metadata']['svg_clip']['holes']==1 and x[1]['metadata']['svg_compound_fill']['holes']==0
    with pytest.raises(ValueError,match='self-crossing|invalid filled ring'):
        import_emf(emf(record(19,2),sel(0x80000004),record(3,50,60,450,295,5,333,60,403,286,219,147,446,147,263,286)))
