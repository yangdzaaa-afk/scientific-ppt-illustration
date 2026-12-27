# SPDX-License-Identifier: MIT
"""The saved order, not a name heuristic or a reconstructed scene, authorizes one swap."""
from pathlib import Path
from zipfile import ZipFile
import sys
import pytest
from lxml import etree as E
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
from pptx.oxml.xmlchemy import OxmlElement
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from edit_native import N, set_semantic_metadata
from named_layer_order import requested
from scientific_ppt import run_request, plan_request

Z='请将第 2 页的组“Optics”内的图形“Window”向前移动1层。'
EN='Move shape "Window" inside group "Optics" on slide 2 backward one layer.'
def artwork(p,mode='ordinary'):
    d=Presentation()
    def shape(shapes,name,x):
        s=shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(x),Mm(20),Mm(15),Mm(10));s.name=name;return s
    shape(d.slides.add_slide(d.slide_layouts[6]).shapes,'Window',10)
    slide=d.slides.add_slide(d.slide_layouts[6]);shapes=slide.shapes
    shape(shapes,'Window',10);g=shapes.add_group_shape();g.name='Optics'
    t=shape(g.shapes,'Window',25);o=shape(g.shapes,'Wall',32)
    if mode=='duplicate':o.name='Window'
    if mode=='duplicate_parent':shape(shapes,'Optics',41)
    if mode=='hidden_page':slide._element.set('show','0')
    if mode.startswith('hidden_') and mode!='hidden_page':
        {'hidden_parent':g,'hidden_target':t,'hidden_neighbor':o}[mode]._element[0][0].set('hidden','1')
    if mode=='locked':
        lock=OxmlElement('a:spLocks');lock.set('noSelect','1');o._element.nvSpPr.cNvSpPr.append(lock)
    if mode=='source_bound':set_semantic_metadata(g,{'id':'model','source_sha256':'pinned'})
    if mode=='placeholder':o._element.nvSpPr.nvPr.append(OxmlElement('p:ph'))
    if mode=='animated':slide._element.append(OxmlElement('p:timing'))
    if mode=='duplicate_id':o._element.nvSpPr.cNvPr.set('id',str(t.shape_id))
    if mode=='alternate':
        ac=E.Element('{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')
        t._element.addnext(ac)
    if mode=='other_kind':
        nested=g.shapes.add_group_shape();nested.name='Nested';shape(nested.shapes,'Face',39);t._element.addnext(nested._element)
    d.save(p);return p
def xml(deck):
    with ZipFile(deck) as z:return {n:z.read(n) for n in z.namelist()}
def canon(raw):return E.tostring(E.fromstring(raw),method='c14n')
def test_local_swap_and_restore_do_not_rewrite_science_or_neighbors(tmp_path):
    a=artwork(tmp_path/'a.pptx');b=tmp_path/'b.pptx';c=tmp_path/'c.pptx'
    spec=plan_request(Z,sources=[a])['source_binding'];assert spec['mode']=='native_layer_order'
    assert spec['crossed_shape']['name']=='Wall' and spec['parent_group_id'] is not None
    assert run_request(Z,sources=[a],destination=b)['status']=='succeeded'
    scope=list(Presentation(b).slides[1].shapes);assert [x.name for x in scope]==['Window','Optics']
    assert [x.name for x in scope[1].shapes]==['Wall','Window']
    assert run_request(EN,sources=[b],destination=c)['status']=='succeeded'
    x,y,z=map(xml,(a,b,c))
    assert x.keys()==y.keys()==z.keys()
    assert {k for k in x if x[k]!=y[k] or y[k]!=z[k]}<={'ppt/slides/slide2.xml','docProps/core.xml'}
    assert canon(x['ppt/slides/slide2.xml'])==canon(z['ppt/slides/slide2.xml'])
@pytest.mark.parametrize('mode',('duplicate','duplicate_parent','hidden_page','hidden_target','hidden_neighbor',
    'hidden_parent','locked','source_bound','placeholder','animated','duplicate_id','alternate','other_kind',
    'boundary','missing_shape','wrong_group','wrong_page','implicit_nested','read_only','extra_action',
    'extra_source','repeat_source','manual','host','assemble','no_source','unquoted','compound_override'))
def test_unsupported_or_ambiguous_order_never_changes_saved_artwork(tmp_path,mode):
    p=artwork(tmp_path/'a.pptx',mode);q=Z;params={};sources=[p];old=p.read_bytes()
    if mode=='boundary':q=EN
    if mode=='missing_shape':q=q.replace('Window','Missing')
    if mode=='wrong_group':q=q.replace('Optics','Missing')
    if mode=='wrong_page':q=q.replace('2','1')
    if mode=='implicit_nested':q=q.replace('组“Optics”内的','')
    if mode=='read_only':q='只检查这个请求，不改文件：'+q
    if mode=='extra_action':q=q.rstrip('。')+'，然后把所有图形设为透明。'
    if mode=='extra_source':sources.append(artwork(tmp_path/'another.pptx'))
    if mode=='repeat_source':sources.append(p)
    if mode=='manual':params['operations']=[{'slide':2,'name':'Wall','z_order':'back'}]
    if mode=='host':params['allow_host']=True
    if mode=='assemble':params['assemble']=True
    if mode=='no_source':sources=[]
    if mode in ('unquoted','compound_override'):
        q=Z.replace('“','').replace('”','') if mode=='unquoted' else Z+'再将整个装置改色。'
        params['operations']=[{'slide':2,'name':'Wall','z_order':'back'}]
    dest=tmp_path/'out.pptx'
    assert run_request(q,sources=sources,destination=dest,**params)['status']!='succeeded'
    assert not dest.exists() and p.read_bytes()==old
def test_no_order_inference_from_caption_or_distance():
    for q in ('把第2页标签“说明”的文字改为“Detector 形状前移一层”','把第2页形状“窗口”向前移动 1 mm','给我画一个立体透视前景图'):
        assert requested(q) is None
