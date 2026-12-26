# SPDX-License-Identifier: MIT
"""Authored SVG display text is distinct from formula shorthand in native objects."""
from pathlib import Path
from hashlib import sha256
import sys
from zipfile import ZipFile

import pytest
from lxml import etree as E
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx_primitives import Canvas
from edit_native import patch_pptx
from scientific_ppt import run_request
from svg_import import import_svg

N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
   'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}


def slide(path):
    with ZipFile(path) as pkg:
        assert not any(member.startswith('ppt/media/') for member in pkg.namelist())
        return E.fromstring(pkg.read('ppt/slides/slide1.xml'))


def runs(node):
    return [(r.findtext('a:t',namespaces=N),r.find('a:rPr',N).get('baseline'))
            for r in node.findall('.//a:r',N)]


def test_svg_native_text_preserves_braced_id_and_electrode_punctuation_after_scoped_edit(tmp_path):
    src=tmp_path/'f.svg'; dst=tmp_path/'f.pptx'
    src.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="180">'
         '<g id="panel"><rect id="mark" width="20" height="20" fill="#123456"/>'
         '<text id="sample" x="30" y="55" font-size="22">scan_{ref} | '
         '<tspan fill="#117766" font-weight="bold">A^{2} | V_RHE | CO₂</tspan> : end</text></g></svg>')
    raw=src.read_bytes()
    state=run_request('把这张 SVG 原样转成可编辑原生 PPT',sources=[src],destination=dst)
    assert state['status']=='succeeded'
    assert state['artifacts']['result_1']['metadata']['report']['source_svg_sha256']==sha256(raw).hexdigest()
    first=slide(dst)
    r=runs(first)
    assert r==[('scan_{ref} |',None),(' A^{2} | V_RHE | CO',None),('2','-25000'),(' : end',None)]
    for el in first.findall('.//a:r',N)[1:3]:
        assert el.find('a:rPr',N).get('b')=='1'
        assert el.find('a:rPr/a:solidFill/a:srgbClr',N).get('val')=='117766'
    edited=tmp_path/'edited.pptx'
    patch_pptx(dst,edited,[{'slide':1,'semantic_id':'svg:sample','run':1,'text':'run_{new} |'}])
    second=slide(edited)
    assert runs(second)==[('run_{new} |',None),*r[1:]]
    for dom in (first,second):
        assert len(dom.findall('.//a:custGeom',N))==1
    assert E.tostring(first.find('.//a:custGeom/..',N),method='c14n')==E.tostring(
           second.find('.//a:custGeom/..',N),method='c14n')
    assert src.read_bytes()==raw


def test_source_and_authoring_shapes_remain_distinct_when_saved_twice(tmp_path):
    c=Canvas()
    s='scan_{ref} | A^{2} | V_RHE'
    c.text('import',s,5,5,500,50,literal_text=True)
    c.text('formula',s,5,60,500,50)
    for i in range(2):
        dst=tmp_path/f'{i}.pptx';c.save(dst)
        a,b=slide(dst).findall('.//p:sp',N)
        assert runs(a)==[(s,None)]
        assert runs(b)==[('scan',None),('ref','-25000'),(' | A',None),('2','30000'),(' | V',None),('RHE','-25000')]


def test_mixed_filename_scripts_and_unsupported_tspan(tmp_path):
    s=tmp_path/'k.svg'; dst=tmp_path/'k.pptx'
    s.write_text('<svg width="500" height="150"><text x="10" y="60">run_{CO₂}.csv</text></svg>')
    assert run_request('Convert this SVG to editable native PowerPoint',sources=[s],destination=dst)['status']=='succeeded'
    assert runs(slide(dst))==[('run_{CO',None),('2','-25000'),('}.csv',None)]
    with pytest.raises(ValueError,match='baseline-shift'):
        import_svg('<svg width="500" height="150"><text x="10" y="60">CO<tspan baseline-shift="sub">2</tspan></text></svg>')
