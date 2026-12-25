# SPDX-License-Identifier: MIT
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree as E
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR,MSO_SHAPE
from pptx.util import Mm,Pt
import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N,patch_pptx,set_semantic_metadata
from scientific_ppt import main,plan_request,run_request
from named_label_edit import requested_edit

def question(n='mark:A',distance='2'):return f'把第1页标签“{n}”向右移动 {distance} 毫米'
def native(directory,kind='free'):
    p=Presentation();p.slide_width=Mm(150);p.slide_height=Mm(75)
    s=p.slides.add_slide(p.slide_layouts[6]);sh=s.shapes;rows=sh.add_group_shape().shapes if kind=='group' else sh
    t=rows.add_textbox(Mm(15),Mm(9),Mm(30),Mm(12));t.name='Panel A'
    set_semantic_metadata(t,{'id':'mark:A','role':'panel_mark'})
    para=t.text_frame.paragraphs[0];r=para.add_run();r.text='G';r.font.name='Arial';r.font.size=Pt(14)
    r=para.add_run();r.text='site';r.font.name='Liberation Serif';r.font.size=Pt(12);r.font.italic=True
    r._r.get_or_add_rPr().set('baseline','-37200')
    other=sh.add_shape(MSO_SHAPE.RECTANGLE,Mm(76),Mm(31),Mm(19),Mm(11));other.name='Panel B';other.text='keep'
    if kind=='native' or kind=='padded id':
        line=sh.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(45),Mm(15),Mm(76),Mm(36));line.begin_connect(t,3);line.end_connect(other,1)
        if kind=='padded id':line._element.find('.//a:stCxn',N).set('id',f'{t.shape_id:03}')
    if kind=='anchor':set_semantic_metadata(t,{'id':'mark:A','anchor_id':'sensor'})
    if kind=='outbound-pinned':set_semantic_metadata(t,{'id':'mark:A','diagnostics':{'pinned':True}})
    if kind=='inbound-relation':set_semantic_metadata(other,{'id':'leader','relation':{'target':'mark:A','source':'sensor'}})
    if kind=='inbound-shape-id':set_semantic_metadata(other,{'id':'leader','target_shape_id':t.shape_id})
    if kind=='identity-only-provenance':set_semantic_metadata(t,{'id':'mark:A','role':'label','source_box_px':[5,7,30,15],'source_sha256':'a'*64})
    if kind=='bad-provenance':set_semantic_metadata(t,{'id':'mark:A','source_box_px':{'anchor_id':'elsewhere'}})
    if kind=='lock':E.SubElement(t._element.find('p:nvSpPr/p:cNvSpPr',N),'{'+N['a']+'}spLocks',noMove='1')
    if kind=='unknown-ext':E.SubElement(t._element.find('p:nvSpPr/p:cNvPr/a:extLst',N),'{'+N['a']+'}ext',uri='unreviewed')
    if kind=='hidden':t._element.find('p:nvSpPr/p:cNvPr',N).set('hidden','1')
    if kind=='slide hidden':s._element.set('show','0')
    if kind=='rotated':t.rotation=20
    if kind=='duplicate':other.name='mark:A'
    if kind=='placeholder':E.SubElement(t._element.find('p:nvSpPr/p:nvPr',N),'{'+N['p']+'}ph')
    if kind=='animation':
        tim=E.SubElement(s._element,'{'+N['p']+'}timing');build=E.SubElement(tim,'{'+N['p']+'}bldLst');E.SubElement(build,'{'+N['p']+'}bldP',spid=str(t.shape_id),grpId='0')
    if kind=='off-page originally':t.left=Mm(-5)
    if kind=='missing offset':t._element.find('p:spPr/a:xfrm/a:off',N).attrib.pop('x')
    f=directory/'source.pptx';p.save(f);return f

def parts(p):
    with ZipFile(p) as z:return {k:z.read(k) for k in z.namelist()}

def assert_move(a,b,delta):
    x,y=parts(a),parts(b);assert set(x)==set(y)
    assert {k for k in x if x[k]!=y[k]}<={'ppt/slides/slide1.xml','docProps/core.xml'}
    orig,after=[E.fromstring(p['ppt/slides/slide1.xml']) for p in (x,y)]
    old,new=[r.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="Panel A"]]/p:spPr/a:xfrm/a:off',namespaces=N)[0] for r in (orig,after)]
    assert [int(new.get(k))-int(old.get(k)) for k in ('x','y')]==delta
    new.attrib.update(old.attrib);assert E.tostring(orig,method='c14n')==E.tostring(after,method='c14n')
    assert Presentation(b).slides[0].shapes[0].text_frame.paragraphs[0].runs[1]._r.get_or_add_rPr().get('baseline')=='-37200'


@pytest.mark.parametrize('kind',['free','identity-only-provenance'])
def test_move_twice_brief_execute_and_whole_slide_after_restoring_offset(tmp_path,kind,capsys):
    src=native(tmp_path,kind);orig=src.read_bytes();q=question();control=tmp_path/'low.pptx'
    for i in (1,2):
        files=set(tmp_path.iterdir());main(['--brief','--source',str(src),'--request',q]);b=json.loads(capsys.readouterr().out)
        r=b['source_binding'];assert r['state']=='bound_not_executed' and r['target_count']==1
        assert r['source_sha256']==sha256(src.read_bytes()).hexdigest() and set(tmp_path.iterdir())==files
        before=r['targets'][0]['before_bounds_emu'];after=r['targets'][0]['after_bounds_emu']
        assert after==[before[0]+72000,*before[1:]] and 'offset' in b['boundary']
        out=tmp_path/f'out{i}.pptx';main(['--brief','--execute','--source',str(src),'--request',q,'--output',str(out)])
        assert json.loads(capsys.readouterr().out)['status']=='succeeded'
        assert_move(src,out,[72000,0])
        if i==1:
            patch_pptx(src,control,[{'slide':1,'semantic_id':'mark:A','move_mm':[2,0]}]);assert parts(control)==parts(out)
        src=out
    assert (tmp_path/'source.pptx').read_bytes()==orig


@pytest.mark.parametrize('kind,name,distance',[(k,'mark:A','2') for k in (
    'native','padded id','anchor','outbound-pinned','inbound-relation','inbound-shape-id','bad-provenance',
    'lock','unknown-ext','hidden','slide hidden','rotated','duplicate','placeholder','animation','group',
    'off-page originally','missing offset')]+[('free','Panel B','2'),('free','mark:A','250'),('free','mark:A','0')])
def test_unsafe_or_ambiguous_moves_never_write(tmp_path,kind,name,distance):
    src=native(tmp_path,kind);orig=src.read_bytes();q=question(name,distance);out=tmp_path/'no.pptx'
    receipt=plan_request(q,sources=src)['source_binding']
    assert receipt['state']=='invalid_supplied_input' and not receipt.get('targets')
    assert run_request(q,sources=src,destination=out)['status']!='succeeded'
    assert not out.exists() and src.read_bytes()==orig


@pytest.mark.parametrize('q',[question().replace('第1页',''),question().replace('“mark:A”','')])
def test_partial_scope_requires_input(tmp_path,q):
    src=native(tmp_path);assert plan_request(q,sources=src)['source_binding']['state']=='needs_input'
    assert run_request(q,sources=src,destination=tmp_path/'no.pptx')['status']!='succeeded'
    assert not (tmp_path/'no.pptx').exists()


@pytest.mark.parametrize('q',[question()+'，并且给 A 加引线','解释这句话：'+question(),'请不要'+question(),
    question().replace('毫米','像素'),'把第1页标签“Panel A”和“Panel B”向右移动 2 mm'])
def test_movements_do_not_bind_negated_multiple_or_relative_requests(q):assert requested_edit(q) is None


def test_extra_or_existing_output_and_conflicting_operations(tmp_path):
    src=native(tmp_path);out=tmp_path/'no.pptx';q=question()
    # The dispatcher deduplicates repeated identical paths. Use a true second source to test ambiguity.
    second=tmp_path/'second.pptx';second.write_bytes(src.read_bytes())
    result=run_request(q,sources=[src,second],destination=out);assert result['status']!='succeeded' and not out.exists()
    result=run_request(q,sources=src,destination=out,operations=[{'slide':1,'name':'Panel B','move_mm':[2,0]}])
    assert result['status']!='succeeded' and not out.exists()
    out.write_bytes(b'previous');assert run_request(q,sources=src,destination=out)['status']!='succeeded' and out.read_bytes()==b'previous'
