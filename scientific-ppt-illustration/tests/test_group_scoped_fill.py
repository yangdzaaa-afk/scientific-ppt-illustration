# SPDX-License-Identifier: MIT
"""A saved group is part of a shape selector. A stale operation must not replace it."""
from pathlib import Path
from zipfile import ZipFile
import sys
import pytest
from pptx import Presentation
from pptx.util import Mm
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from lxml import etree as E

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request,plan_request
from edit_native import N,_identity,set_semantic_metadata
from scoped_shape_fill import requested
Q='只把第1页组“B”里的形状“Pad”的填充色改为 #994E72'

def add(shapes,name):
    s=shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(22),Mm(12),Mm(24),Mm(30));s.name=name
    s.fill.solid();s.fill.fore_color.rgb=RGBColor.from_string('886644')
    return s

def fixture(p,variant=''):
    pr=Presentation();sl=pr.slides.add_slide(pr.slide_layouts[6])
    a=sl.shapes.add_group_shape();a.name='A';twin=add(a.shapes,'Pad')
    b=sl.shapes.add_group_shape();b.name='B';nest=b.shapes.add_group_shape();nest.name='Sensors'
    s=add(nest.shapes,'Pad');outside=add(sl.shapes,'Pad')
    if variant=='collision-group':outside.name='z';set_semantic_metadata(outside,{'id':'B'})
    if variant=='duplicate-scope':a.name='B'
    if variant=='duplicate-leaf':add(b.shapes,'other').name='Pad'
    if variant=='bad-parent-id':_identity(a._element).set('id',str(b.shape_id))
    if variant=='bad-leaf-id':_identity(outside._element).set('id',str(s.shape_id))
    if variant=='hidden':_identity(nest._element).set('hidden','1')
    if variant=='locked':
        x=b._element.find('p:nvGrpSpPr/p:cNvGrpSpPr',N);E.SubElement(x,'{'+N['a']+'}grpSpLocks',noSelect='1')
    if variant=='outside':s.name='Other'
    if variant=='theme':s.fill.fore_color.theme_color=1
    if variant=='text':s.text='Plate'
    if variant=='recipe':set_semantic_metadata(nest,{'kind':'sphere_material_layer'})
    if variant=='alternative':E.SubElement(sl._element.cSld.spTree,'{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')
    if variant=='alias-twin':
        set_semantic_metadata(s,{'scene_id':'leaf-1','metadata':{'source_tag':'path','source_id':'authorPad'}})
        t=add(b.shapes,'authorPad')
    pr.save(p);return p,s.shape_id,twin.shape_id

@pytest.mark.parametrize('variant,shape',[('', 'Pad'),('collision-group','Pad'),('duplicate-scope','Pad'),
    ('duplicate-leaf','Pad'),('bad-parent-id','Pad'),('bad-leaf-id','Pad'),('hidden','Pad'),('locked','Pad'),
    ('outside','Pad'),('theme','Pad'),('text','Pad'),('recipe','Pad'),('alternative','Pad'),('alias-twin','authorPad')])
def test_binding_or_atomic_refusal_on_exact_saved_hierarchy(tmp_path,variant,shape):
    src,target,twin=fixture(tmp_path/'source.pptx',variant);raw=src.read_bytes()
    dst=tmp_path/'edited.pptx';q=Q.replace('“Pad”','“'+shape+'”');brief=plan_request(q,sources=[src])['source_binding']
    r=run_request(q,sources=[src],destination=dst)
    if variant:
        assert brief['state']=='invalid_supplied_input' and brief['input_issue']
        assert r['status']!='succeeded' and not dst.exists()
    else:
        assert brief['targets'][0]['group_scope']['descendant_depth']==2
        assert brief['targets'][0]['shape_id']==target and r['status']=='succeeded'
        with ZipFile(src) as a,ZipFile(dst) as b:
            assert a.namelist()==b.namelist()
            for key in a.namelist():
                if key not in ('ppt/slides/slide1.xml','docProps/core.xml'):assert a.read(key)==b.read(key)
            x,y=[E.fromstring(z.read('ppt/slides/slide1.xml')) for z in (a,b)]
            clr,=y.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@id=$k]]/p:spPr/a:solidFill/a:srgbClr',namespaces=N,k=str(target))
            assert clr.get('val')=='994E72'
            clr.set('val','886644');assert E.tostring(x,method='c14n')==E.tostring(y,method='c14n')
    assert src.read_bytes()==raw

@pytest.mark.parametrize('how',['twin','unscoped','other-rgb','added-operation','wrong-group','readonly','extra','unquoted','multi-source','wrong-source'])
def test_stale_operations_cannot_authorize_wrong_instance_color_or_source(tmp_path,how):
    src,target,twin=fixture(tmp_path/'source.pptx');q=Q
    ops=[{'slide':1,'shape_id':target,'fill_rgb':'994E72'}];paths=[src]
    if how=='twin':ops[0]['shape_id']=twin
    if how=='unscoped':ops[0].pop('shape_id');ops[0]['name']='Pad'
    if how=='other-rgb':ops[0]['fill_rgb']='123456'
    if how=='added-operation':ops.append(dict(ops[0],shape_id=twin))
    if how=='wrong-group':q=q.replace('“B”','“Absent”')
    if how=='readonly':q='只读检查，不要执行：'+q
    if how=='extra':q+='，并同时移动其他对象'
    if how=='unquoted':q=q.replace('“B”','B').replace('“Pad”','Pad')
    if how=='multi-source':paths.append(fixture(tmp_path/'another.pptx')[0])
    if how=='wrong-source':
        paths=[tmp_path/'input.svg'];paths[0].write_text('<svg/>')
    r=run_request(q,sources=paths,destination=tmp_path/'no.pptx',operations=ops)
    assert r['status']!='succeeded' and not (tmp_path/'no.pptx').exists()

@pytest.mark.parametrize('q',[Q,Q.replace('组“B”里','“B”组内'),Q.replace('“','"').replace('”','"')+'，保留原透明度。'])
def test_closed_grammar(q):
    assert requested(q)=={'slide':1,'within_group':'B','shape':'Pad','fill_rgb':'994E72'}

def test_other_flat_routes_remain_untouched():
    assert requested('只把第1页形状“B”的填充色改为 #994E72') is None
    assert requested('只把第1页形状“甲组内的形状模版”的填充色改为 #994E72') is None
    assert requested('把第1页标签“标题”的文字改为“组内形状的填充色”') is None
    assert requested('只把第1页 panel-c 的“Reader head”组内名为“phase-chip”的色块填充改为 RGB(182,111,82)。') is None

def test_show_and_revalidate_public_print_continuation_without_real_host(tmp_path):
    from unittest.mock import patch
    src,target,twin=fixture(tmp_path/'source.pptx')
    q=Q+'，然后把修改后的图稿第1页按 87 mm 宽导出 PDF'
    dst=tmp_path/'copy.pptx'
    with patch('figure_print.print_figures',side_effect=RuntimeError('mocked host unavailable')) as host:
        denied=run_request(q,sources=src,destination=dst)
        assert not dst.exists() and not host.called and denied['status']!='succeeded'
        r=run_request(q,sources=src,destination=dst,allow_host=True)
        assert [j['status'] for j in r['requested_deliverables']]==['succeeded','failed']
        assert host.call_args.args[0]==dst

def test_missing_parent_and_unrecognized_protection_do_not_fall_back_to_other_deck_objects(tmp_path):
    src,target,twin=fixture(tmp_path/'source.pptx')
    for q in (Q.replace('“B”','“never”'),Q+'，但也不要改 Pad 的原色。'):
        r=run_request(q,sources=src,destination=tmp_path/'missing.pptx',operations=[{'slide':1,'shape_id':twin,'fill_rgb':'994E72'}])
        assert r['status']!='succeeded' and not (tmp_path/'missing.pptx').exists()

@pytest.mark.parametrize('flags',[{'assemble':True},{'renderer':'direct'},{'allow_host':True}])
def test_unrequested_host_or_assembly_not_an_instance_edit(tmp_path,flags):
    src,target,twin=fixture(tmp_path/'src.pptx')
    r=run_request(Q,sources=[src],destination=tmp_path/'no.pptx',**flags)
    assert not (tmp_path/'no.pptx').exists() and r['status']!='succeeded'

def test_repeated_attachment_refuses_before_edit(tmp_path):
    src,target,twin=fixture(tmp_path/'src.pptx')
    r=run_request(Q,sources=[src,src],destination=tmp_path/'no.pptx')
    assert not (tmp_path/'no.pptx').exists() and r['status']!='succeeded'

@pytest.mark.parametrize('stale',['operations','receipt','both'])
def test_rebind_actual_group_member_at_write_time(tmp_path,monkeypatch,stale):
    import scientific_ppt
    src,target,twin=fixture(tmp_path/'saved.pptx')
    execute=scientific_ppt.execute_plan
    def old_selection(plan,*args,**kwargs):
        step=next(n for n in plan['workflow']['nodes'] if n['action'].startswith('route:'))
        execution=step['metadata']['execution']
        if stale in ('operations','both'):execution['operations'][0]['shape_id']=twin
        if stale in ('receipt','both'):
            execution['native_shape_fill_binding']['targets'][0]['group_scope']['requested_group']='A'
        return execute(plan,*args,**kwargs)
    monkeypatch.setattr(scientific_ppt,'execute_plan',old_selection)
    dest=tmp_path/'never.pptx'
    before=src.read_bytes()
    r=run_request(Q,sources=src,destination=dest)
    assert r['status']=='failed' and not dest.exists() and src.read_bytes()==before
