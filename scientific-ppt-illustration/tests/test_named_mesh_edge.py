# SPDX-License-Identifier: MIT
"""A saved physically addressed edge, not a name fragment, arrow or reconstructed mesh."""
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile
import sys
import pytest
from lxml import etree as E
from pptx import Presentation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import N,_identity,_metadata,set_semantic_metadata
from named_mesh_edge import requested
from scientific_ppt import plan_request,run_request
from scene_compiler import SceneCompiler
NAME='Mount / Plate / edge 0-1'
Z=f'把第1页可见棱线“{NAME}”的线宽从0.8磅改为1.6磅。'
EN=f'On slide 1 restore the line width of visible mesh edge "{NAME}" from 1.6 pt to 0.8 pt.'
def scene():
    def layer(k,box,z,fill):
        x,y,r,b=box
        return {'name':k,'vertices':[[a,c,z] for a,c in ((x,y),(r,y),(r,b),(x,b))],'faces':[[0,1,2,3]],'fill':fill}
    return {'schema_version':1,'page':{'width':400,'height':240},'objects':[{'id':'Mount','type':'mesh_scene','geometry':{
        'layers':[layer('Plate',[-3,-1,3,1],0,'7696A4'),layer('Clamp',[-1,-2,1,0],1,'D5A45A')],
        'camera':{'azimuth':0,'elevation':0,'origin':[190,110],'scale':32},'ambient':1,'seam_width':0,
        'opaque_visibility':{'mode':'local_depth','edge_mode':'all','edge_width':1,'edge_color':'334951'}}}]}
@pytest.fixture(scope='module')
def source(tmp_path_factory):
    p=tmp_path_factory.mktemp('scene')/'native.pptx';SceneCompiler().compile(scene()).canvas.save(p);return p
def extract(path):
    with ZipFile(path) as z: return {k:z.read(k) for k in z.namelist()}
def test_edits_only_one_width_and_undoes_it(source,tmp_path):
    old=source.read_bytes();b=plan_request(Z,sources=[source])['source_binding']
    t,=b['targets'];assert b['mode']=='native_mesh_edge' and t['source_edge']==['Plate',0,1] and len(t['visible_intervals'])==2
    d,r=tmp_path/'edit.pptx',tmp_path/'undo.pptx'
    assert run_request(Z,sources=[source],destination=d)['status']=='succeeded'
    assert run_request(EN,sources=[d],destination=r)['status']=='succeeded'
    a,b,c=map(extract,[source,d,r]);key='ppt/slides/slide1.xml';assert a.keys()==b.keys()==c.keys()
    assert {k for k in a if a[k]!=b[k] or b[k]!=c[k]}<={key,'docProps/core.xml'}
    nodes=[E.fromstring(j[key]) for j in (a,b,c)];canon=lambda n:E.tostring(n,method='c14n')
    assert canon(nodes[0])==canon(nodes[2]);line,=nodes[1].xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name=$n]]/p:spPr/a:ln',n=NAME,namespaces=N)
    assert line.get('w')=='20320';line.set('w','10160');assert canon(nodes[0])==canon(nodes[1]) and source.read_bytes()==old
@pytest.mark.parametrize('kind',['ordinary','no_role','no_source','wrong_owner','addr','dup_name','dup_address','no_intervals','changed_gap','wrong_path','scaled_group','hidden','locked','alternate','stale','negative','wrong_page','missing','repeat','multi','operations','assemble','host','chain','inspect'])
def test_rejects_unqualified_edits(source,tmp_path,kind):
    d=Presentation(source);s=d.slides[0];g=s.shapes[0];t=next(x for x in g.shapes if x.name==NAME);n=t._element;md=_metadata(_identity(n));grp=_metadata(_identity(g._element));q=Z
    if kind=='ordinary':q=q.replace(NAME,g.shapes[0].name)
    if kind=='no_role':md.pop('role')
    if kind=='no_source':grp.pop('source_sha256')
    if kind=='wrong_owner':grp['scene_type']='group'
    if kind=='addr':md['opaque_visibility_source'][2]=3
    if kind=='dup_name':g.shapes[0].name=NAME
    if kind=='dup_address':set_semantic_metadata(g.shapes[0],md)
    if kind=='no_intervals':md['visible_intervals']=[]
    if kind=='changed_gap':md['visible_intervals'][0][1]=.1
    if kind=='wrong_path':n.find('.//a:lnTo',N).tag='{'+N['a']+'}quadBezTo'
    if kind=='scaled_group':g._element.find('p:grpSpPr/a:xfrm/a:chExt',N).set('cx','21000')
    if kind=='hidden':_identity(g._element).set('hidden','1')
    if kind=='locked':E.SubElement(n.nvSpPr.cNvSpPr,'{'+N['a']+'}spLocks',noSelect='1')
    if kind=='alternate':n.addnext(E.Element('{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent'))
    set_semantic_metadata(t,md);set_semantic_metadata(g,grp)
    f=tmp_path/'original.pptx';d.save(f);before=f.read_bytes();paths=[f];kw={}
    if kind=='stale':q=q.replace('0.8磅','0.9磅')
    if kind=='negative':q=q.replace('1.6磅','-1.6磅')
    if kind=='wrong_page':q=q.replace('第1页','第2页')
    if kind=='missing':paths=[]
    if kind=='repeat':paths=[f,f]
    if kind=='multi':paths.append(source)
    if kind=='operations':kw={'operations':[{'slide':1,'shape_id':t.shape_id,'line_pt':3}]}
    if kind=='assemble':kw={'assemble':True}
    if kind=='host':kw={'allow_host':True}
    if kind=='chain':q+='然后把图层重新排列。'
    if kind=='inspect':q='只读检查，不要改动：'+q
    out=tmp_path/'never.pptx';assert run_request(q,sources=paths,destination=out,**kw)['status']!='succeeded' and not out.exists() and f.read_bytes()==before
@pytest.mark.parametrize('q',['把第1页箭头“A”的线宽改为2磅。','把第1页标签“Caption”的文字改为“visible mesh edge”','把第1页文字为“可见棱线”的文本框改成“普通图例”','请复原这份三维网格的表面。'])
def test_not_a_generic_stroke_or_raster_command(q):assert requested(q) is None
