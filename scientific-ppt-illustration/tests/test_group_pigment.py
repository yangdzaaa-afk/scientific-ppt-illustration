# SPDX-License-Identifier: MIT
from pathlib import Path
from zipfile import ZipFile
import sys

from lxml import etree as E
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from pptx_primitives import Canvas,gradient
from edit_native import N
from group_pigment import requested, _tone
from scientific_ppt import run_request

ASK='只把第1页“Channel”组的配色从 #306090 换成 #609030，保持明暗和透明度不变，其他组不动。'
A='{'+N['a']+'}';P='{'+N['p']+'}'

def sample(tmp,problem=None):
    c=Canvas(440,180);groups=[]
    for pos,name in [(12,'Channel'),(215,'Matched control')]:
        f=c.rect('Layer',pos,18,180,49,gradient([(0,'98B0C8',35),(50,'306090',75),(100,'183048',100)],45),'183048')
        path=c.path('Contour',[('M',pos,94),('L',pos+161,94)],None,'306090',1.4)
        nested=c.group('Nested forms',[f,path])
        text=c.text('Same-color text','Fe',pos,50,60,30,hex_color='306090')
        group=c.group(name,[nested,text])
        groups.append(group)
        if name!='Channel':continue
        pr=f._element.spPr;stop=pr.find('a:gradFill/a:gsLst/a:gs',N)
        if problem=='extra pigment':stop[0].set('val','BF4728')
        if problem=='inherited':
            pr.remove(pr.find('a:gradFill',N))
        if problem=='theme':
            stop[0].tag=A+'schemeClr';stop[0].set('val','accent2')
        if problem=='unknown material':
            E.SubElement(E.SubElement(group._element.find('p:nvGrpSpPr/p:cNvPr',N),A+'extLst'),A+'ext',uri='urn:other:material')
        if problem=='native creation id' or not problem:
            e=E.SubElement(E.SubElement(group._element.find('p:nvGrpSpPr/p:cNvPr',N),A+'extLst'),A+'ext',uri='{FF2B5EF4-FFF2-40B4-BE49-F238E27FC236}')
            E.SubElement(e,'{http://schemas.microsoft.com/office/drawing/2014/main}creationId',id='{3F8937C2-7BA8-4162-94EC-0B2274F8263F}')
        if problem=='hidden':group._element.find('p:nvGrpSpPr/p:cNvPr',N).set('hidden','1')
        if problem=='lock':
            E.SubElement(nested._element.find('p:nvGrpSpPr/p:cNvGrpSpPr',N),A+'grpSpLocks',noSelect='1')
        if problem=='group paint':E.SubElement(nested._element.find('p:grpSpPr',N),A+'grpFill')
        if problem=='duplicate id':
            path._element.find('p:nvSpPr/p:cNvPr',N).set('id',str(f.shape_id))
    if problem=='duplicate group':groups[1].name='Channel'
    src=tmp/'source.pptx';c.save(src);return src

def unpack(path):
    with ZipFile(path)as z:return {n:z.read(n)for n in z.namelist()}

def test_nested_gradient_and_line_without_a_global_color_search(tmp_path):
    src=sample(tmp_path);dst=tmp_path/'different.pptx';original=unpack(src)
    assert run_request(ASK,sources=[src],destination=dst)['status']=='succeeded'
    end=unpack(dst);slide='ppt/slides/slide1.xml'
    assert {k for k in end if end[k]!=original[k]}=={slide}
    source,edited=map(E.fromstring,(original[slide],end[slide]))
    can=lambda v:E.tostring(v,method='c14n')
    groups=source.xpath('p:cSld/p:spTree/p:grpSp',namespaces=N);after=edited.xpath('p:cSld/p:spTree/p:grpSp',namespaces=N)
    assert can(groups[1])==can(after[1])
    for rgb in groups[0].xpath('.//p:spPr//a:srgbClr',namespaces=N):
        v=rgb.get('val');rgb.set('val',v[2:]+v[:2])  # specified RGB channel permutation: independent oracle
    assert can(source)==can(edited)
    rev=ASK.replace('#306090','@').replace('#609030','#306090').replace('@','#609030')
    out=tmp_path/'back.pptx'
    assert run_request(rev,sources=[dst],destination=out)['status']=='succeeded'
    assert can(E.fromstring(unpack(out)[slide]))==can(E.fromstring(original[slide]))
    assert unpack(src)==original

@pytest.mark.parametrize('problem',['duplicate group','duplicate id','extra pigment','hidden','lock','theme','inherited','group paint','unknown material'])
def test_unresolved_whole_group_is_never_partially_recolored(tmp_path,problem):
    src=sample(tmp_path,problem);before=src.read_bytes();dst=tmp_path/'no.pptx'
    assert run_request(ASK,sources=[src],destination=dst)['status']!='succeeded'
    assert not dst.exists() and src.read_bytes()==before

@pytest.mark.parametrize('what',['duplicate source','extra source','operations','host','compound','absent','wrong base','flat','unproven tone'])
def test_scope_not_widened(tmp_path,what):
    src=sample(tmp_path);paths=[src];q=ASK;dst=tmp_path/'no.pptx';args={}
    if what=='duplicate source':paths.append(src)
    if what=='extra source':
        extra=tmp_path/'another.pptx';extra.write_bytes(src.read_bytes());paths.append(extra)
    if what=='operations':args['operations']=[{'slide':1,'name':'Matched control','rename':'wrong'}]
    if what=='host':args['allow_host']=True
    if what=='compound':q=ASK+'然后把文字改成绿色。'
    if what=='absent':q=q.replace('Channel','Unseen')
    if what=='wrong base':q=q.replace('#306090','#163881')
    if what=='flat':q=q.replace('#609030','#303030')
    if what=='unproven tone':q=q.replace('#609030','#090A0A')
    assert run_request(q,sources=paths,destination=dst,**args)['status']!='succeeded'
    assert not dst.exists()


def test_quoted_or_readonly_prose_not_recolor_authority():
    assert requested('只检查，不要编辑：'+ASK) is None
    assert requested('把标题改成“'+ASK+'”') is None


def test_nonpermuted_palette_keeps_exact_recoverable_half_tones():
    old=(48,96,144);new=(154,104,62)
    for rgb,want in [((152,176,200),(205,180,159)),((24,48,72),(77,52,31))]:
        assert _tone(rgb,old,new)==want and _tone(want,new,old)==rgb


@pytest.mark.parametrize('alter',['operation','receipt'])
def test_recompute_authorized_group_before_publishing(tmp_path,monkeypatch,alter):
    import scientific_ppt
    src=sample(tmp_path);before=src.read_bytes();dst=tmp_path/'no.pptx'
    execute=scientific_ppt.execute_plan
    def changed(plan,*args,**kw):
        step=next(n for n in plan['workflow']['nodes'] if n['action'].startswith('route:'))
        state=step['metadata']['execution']
        if alter=='operation':state['operations'][0]['line_rgb']='112233'
        else:state['native_shape_fill_binding']['tones'].clear()
        return execute(plan,*args,**kw)
    monkeypatch.setattr(scientific_ppt,'execute_plan',changed)
    assert run_request(ASK,sources=[src],destination=dst)['status']=='failed'
    assert src.read_bytes()==before and not dst.exists()


def test_can_omit_page_for_one_saved_slide_only(tmp_path):
    from pptx import Presentation
    src=sample(tmp_path);q=ASK.replace('第1页','');dst=tmp_path/'one.pptx'
    assert run_request(q,sources=[src],destination=dst)['status']=='succeeded'
    deck=Presentation(src);deck.slides.add_slide(deck.slide_layouts[6]);multi=tmp_path/'many.pptx';deck.save(multi)
    out=tmp_path/'no.pptx'
    assert run_request(q,sources=[multi],destination=out)['status']!='succeeded' and not out.exists()


def test_unqualified_label_preservation_requires_real_scope(tmp_path):
    from group_pigment import LABEL_BOUNDARY
    src=sample(tmp_path);out=tmp_path/'ambiguous.pptx';q=ASK.replace('明暗和透明度','明暗、透明度和标签')
    assert run_request(q,sources=[src],destination=out)['status']!='succeeded' and not out.exists()
    for what in ('文字','原生文字','原生文字标签'):
        dst=tmp_path/(what+'.pptx')
        state=run_request(q.replace('标签',what),sources=[src],destination=dst)
        assert state['status']=='succeeded'
        assert state['artifacts']['result_1']['metadata']['report']['native_text_boundary']==LABEL_BOUNDARY
