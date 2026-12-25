# SPDX-License-Identifier: MIT
"""An explicit, reviewed family can be retained without substituting tiny text for script runs."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from PIL import Image, ImageDraw
from lxml import etree as E
from pptx import Presentation
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import main,run_request
from edit_native import N

ASK='按这张参考图如实复刻成可编辑原生PPT，保留原来标签，不添加新风格'


def inputs(tmp_path,fonts):
    ref=tmp_path/'ref.png';img=Image.new('RGB',(320,160),'white')
    ImageDraw.Draw(img).line((10,85,310,85),fill='#404040',width=2)
    img.save(ref);spec={'source':str(ref),'sha256':sha256(ref.read_bytes()).hexdigest(),
        'width_mm':120,'style_policy':{'mode':'preserve'},'delivery_mode':'Native','objects':[
            {'id':'energy','kind':'label','text':'ΔG_{ads}^{2−}','box_px':[15,10,130,50],
             'color':'263953','size_pt':19.5,**fonts},
            {'id':'current','kind':'label','text':'j_{geo}','box_px':[166,76,120,54],
             'color':'39784B','size_pt':13.25,'font_name':'DejaVu Sans Mono'}]}
    path=tmp_path/'plan.json';path.write_text(json.dumps(spec));return ref,path


def xml(p):
    with ZipFile(p) as pkg:return E.fromstring(pkg.read('ppt/slides/slide1.xml'))


def obj(root,name):
    return root.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name=$name]]',namespaces=N,name=name)[0]


def runs(node):
    return [(r.findtext('a:t',namespaces=N),r.find('a:rPr/a:latin',N).get('typeface'),
             r.find('a:rPr',N).get('sz'),r.find('a:rPr',N).get('baseline'))
            for r in node.xpath('p:txBody/a:p/a:r',namespaces=N)]


def test_brief_and_two_explicit_families_and_saved_formula_edit(tmp_path,capsys):
    src,spec=inputs(tmp_path,{'font_name':'Liberation Serif'})
    original=[p.read_bytes() for p in (src,spec)]
    main(['--brief','--request',ASK,'--source',str(src)])
    packet=json.loads(capsys.readouterr().out)['reference_inspection']
    contract,=[e['native_labels'] for e in packet['capability_handoffs'] if 'native_labels' in e]
    assert 'font_name' in contract['basic'] and 'geometry.runs' in contract['advanced']
    assert 'does not identify' in contract['font_evidence'] and 'infer' in contract['scripts']
    output=tmp_path/'candidate'
    assert run_request(ASK,sources=[src,spec],destination=output)['status']=='succeeded'
    ppt=output/'figure.pptx';before=xml(ppt);a=obj(before,'energy');b=obj(before,'current')
    assert runs(a)==[('ΔG','Liberation Serif','1950',None),('ads','Liberation Serif','1950','-25000'),('2−','Liberation Serif','1950','30000')]
    assert runs(b)==[('j','DejaVu Sans Mono','1325',None),('geo','DejaVu Sans Mono','1325','-25000')]
    assert not before.xpath('.//p:pic',namespaces=N)
    target=tmp_path/'saved.pptx'
    result=run_request('把第1页的“energy”改为X_{B}^{−}，使用原生上下标',sources=[ppt],destination=target)
    assert result['status']=='succeeded' and len(Presentation(target).slides[0].shapes)==2
    after=xml(target);assert runs(obj(after,'energy'))==[('X','Liberation Serif','1950',None),('B','Liberation Serif','1950','-25000'),('−','Liberation Serif','1950','30000')]
    assert E.tostring(obj(after,'current'),method='c14n')==E.tostring(b,method='c14n')
    assert [p.read_bytes() for p in (src,spec)]==original


@pytest.mark.parametrize('fonts',[
    {'font_name':None},{'font_name':''},{'font_name':' F '},{'font_name':'F\nG'},
    {'font_name':27},{'font_name':'x'*256},{'font_name':'DejaVu Sans','baseline':-37500},
    {'font_name':'DejaVu Sans','runs':[{'text':'a','size':7}]},
])
def test_invalid_face_or_unknown_format_is_not_a_flattened_scientific_label(tmp_path,fonts):
    src,spec=inputs(tmp_path,fonts);output=tmp_path/'invalid'
    assert run_request(ASK,sources=[src,spec],destination=output)['status']!='succeeded'
    assert not (output/'figure.pptx').exists()
