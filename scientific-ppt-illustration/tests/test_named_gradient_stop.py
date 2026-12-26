# SPDX-License-Identifier: MIT
"""Scoped follow-up edits must not reset a gradient or recolor every coincident face."""
import sys
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
from lxml import etree as E
import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
from pptx.dml.color import RGBColor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from named_gradient_stop import requested
from named_shape_fill import bind_saved_fill
from edit_native import N,patch_pptx

A='{'+N['a']+'}';P='{'+N['p']+'}'
Q='只把第1页形状“Facet”的第2个渐变色标的颜色改为 #87B4C0'
def inp(tmp,mode=''):
    from office_output import username
    p=Presentation();p.core_properties.last_modified_by=username();s=p.slides.add_slide(p.slide_layouts[6]);g=s.shapes.add_group_shape();g.name='Assembly'
    for i in (1,2):
        x=g.shapes.add_shape(MSO_SHAPE.OVAL,Mm(i*13),Mm(10),Mm(28),Mm(19));x.name='Facet' if i==1 or mode=='duplicate' else 'Other'
        x.fill.solid();x.fill.fore_color.rgb=RGBColor.from_string('ABCDEF')
        sp=x._element.find(P+'spPr');original=sp.find(A+'solidFill')
        if mode=='flat':continue
        grad=E.Element(A+'gradFill');sp.replace(original,grad);ls=E.SubElement(grad,A+'gsLst')
        for j,(position,color,alpha) in enumerate([(0,'3C4050',None),(46125,'77958D',57430),(100000,'D3D1AF',None)]):
            stop=E.SubElement(ls,A+'gs',pos=str(position));c=E.SubElement(stop,A+'srgbClr',val=color)
            if alpha is not None:E.SubElement(c,A+'alpha',val=str(alpha))
            if j==1 and i==1:
                if mode=='missing':del stop.attrib['pos']
                if mode=='theme':c.tag=A+'schemeClr';c.set('val','accent2')
                if mode=='transform':E.SubElement(c,A+'tint',val='50000')
                if mode=='zero':c[0].set('val','0')
                if mode=='same':stop.set('pos','0')
        meth=E.SubElement(grad,A+'path',path='circle');E.SubElement(meth,A+'fillToRect',l='50000',r='50000',t='50000',b='50000')
    nv=g._element.find(P+'nvGrpSpPr')
    if mode=='hidden':nv.find(P+'cNvPr').set('hidden','1')
    if mode=='locked':E.SubElement(nv.find(P+'cNvGrpSpPr'),A+'grpSpLocks',noSelect='1')
    if mode=='owner':
        pr=nv.find(P+'cNvPr');ext=E.SubElement(pr,A+'extLst');E.SubElement(ext,A+'ext',uri='urn:scientific-ppt-illustration:native-sphere-paint:v1')
    p.save(tmp/'source.pptx');return tmp/'source.pptx'
@pytest.mark.parametrize('selector',['第2个渐变色标','渐变填充的第二个色标','第2个色站','在46.125%位置的渐变色标','渐变中位于46.125%的色标'])
def test_parse_and_bind_each_real_syntax(tmp_path,selector):
    q=Q.replace('第2个渐变色标',selector);f=inp(tmp_path);b=bind_saved_fill(f,requested(q))
    assert b['operations'][0]['gradient_stops']==[{'index':2,'rgb':'87B4C0'}]
    assert b['targets'][0]['position_percent']==46.125 and b['targets'][0]['old_opacity_percent']==57.43
@pytest.mark.parametrize(('field','val','want'),[('透明度','100%','0'),('不透明度','100%','100000'),('透明度','14.367%','85633'),('不透明度','0%','0')])
def test_alpha_not_transparency_and_only_one_leaf(tmp_path,field,val,want):
    f=inp(tmp_path);o=tmp_path/'out.pptx';q=Q.replace('颜色改为 #87B4C0',field+'设为'+val);pin=sha256(f.read_bytes()).hexdigest()
    b=bind_saved_fill(f,requested(q));patch_pptx(f,o,b['operations'],expected_sha256=pin)
    with ZipFile(f) as a,ZipFile(o) as z:
        part='ppt/slides/slide1.xml';r=E.fromstring(a.read(part));r2=E.fromstring(z.read(part));t=r.xpath('//p:sp[p:nvSpPr/p:cNvPr[@name="Facet"]]/p:spPr/a:gradFill/a:gsLst/a:gs[2]/a:srgbClr/a:alpha',namespaces=N)[0];t.set('val',want)
        assert E.tostring(r,method='c14n')==E.tostring(r2,method='c14n') and all(a.read(n)==z.read(n) for n in a.namelist() if n!=part)
    assert sha256(f.read_bytes()).hexdigest()==pin
@pytest.mark.parametrize('mode',['flat','theme','transform','zero','same','missing','duplicate','hidden','locked','owner'])
def test_no_flatten_no_guess_or_bound_recipe(tmp_path,mode):
    with pytest.raises(ValueError):bind_saved_fill(inp(tmp_path,mode),requested(Q))
@pytest.mark.parametrize('q',[Q.replace('第2个','第9个'),Q.replace('第2个','在46.124%位置的'),Q.replace('第2个','第0个'),Q.replace('#87B4C0','#77958D'),Q.replace('颜色改为 #87B4C0','透明度改为101%'),Q.replace('第1页','')])
def test_no_nearest_no_phantom_no_noop(tmp_path,q):
    with pytest.raises(ValueError):bind_saved_fill(inp(tmp_path),requested(q))
@pytest.mark.parametrize('q',[Q+'，并重绘所有形状','只检查'+Q,Q.replace('第2个','最亮的'),Q.replace('形状“Facet”','形状“Facet”和“Other”'),Q.replace('颜色改为 #87B4C0','透明度设为20'),Q.replace('第2个','第2.1个')])
def test_scope_not_discarded(q):assert requested(q) is None

def test_wrong_sources_and_renderer_do_not_choose_or_write(tmp_path):
    from scientific_ppt import run_request
    from shutil import copyfile
    f=inp(tmp_path);second=tmp_path/'second.pptx';copyfile(f,second);out=tmp_path/'forbidden.pptx'
    for sources,options in [([f,second],{}),([] ,{}),([f],{'allow_host':True}),([f],{'assemble':True})]:
        result=run_request(Q,sources=sources,destination=out,**options)
        assert result['status']!='succeeded' and not out.exists()
