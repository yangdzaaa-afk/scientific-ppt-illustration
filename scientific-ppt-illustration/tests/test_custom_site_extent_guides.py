# SPDX-License-Identifier: MIT
"""A saved custom port's predefined half/quarter guide is not a guessed visual attachment."""
from math import cos,sin,radians
from pathlib import Path
from zipfile import ZipFile
import sys
from lxml import etree as E
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_connections import connection_sites,connect_shapes
from pptx_primitives import Canvas
from edit_native import N
from test_named_label_move import native,question
from pptx import Presentation
from scientific_ppt import plan_request,run_request

A='{'+N['a']+'}'
def custom(sh,x,y,shadow=None):
    sp=sh._element.find('p:spPr',N);old=sp.find('a:prstGeom',N);cg=E.Element(A+'custGeom')
    av=E.SubElement(cg,A+'avLst');gd=E.SubElement(cg,A+'gdLst')
    if shadow:E.SubElement(av if shadow=='adjust' else gd,A+'gd',name=x,fmla='val 27')
    E.SubElement(cg,A+'ahLst');cs=E.SubElement(cg,A+'cxnLst');E.SubElement(E.SubElement(cs,A+'cxn',ang='0'),A+'pos',x=x,y=y)
    E.SubElement(cg,A+'rect',l='l',t='t',r='r',b='b');path=E.SubElement(E.SubElement(cg,A+'pathLst'),A+'path')
    for op,u,v in [('moveTo','l','t'),('lnTo','r','t'),('lnTo','r','b'),('lnTo','l','b')]:
        E.SubElement(E.SubElement(path,A+op),A+'pt',x=u,y=v)
    E.SubElement(path,A+'close');sp.replace(old,cg)

@pytest.mark.parametrize('x,y,fx,fy',[('wd2','t',.5,0),('wd4','hd2',.25,.5),('l','hd4',0,.25)])
@pytest.mark.parametrize('rot,fh,fv',[(0,False,False),(90,True,False),(33.25,False,True)])
def test_extent_fraction_follows_target_rotation_flips_and_resize(x,y,fx,fy,rot,fh,fv):
    c=Canvas();peer=c.rect('Declared port',110,54,83,157,'778899');custom(peer,x,y);peer.rotation=rot
    xf=peer._element.find('p:spPr/a:xfrm',N);xf.set('flipH',str(int(fh)));xf.set('flipV',str(int(fv)))
    for i in range(2):
        w,h=peer.width,peer.height;dx=((1-fx if fh else fx)-.5)*w;dy=((1-fy if fv else fy)-.5)*h
        co,si=cos(radians(rot)),sin(radians(rot))
        expected=(round(peer.left+w/2+dx*co-dy*si),round(peer.top+h/2+dx*si+dy*co))
        assert connection_sites(peer)==(expected,)
        peer.width+=12345;peer.height+=39753

@pytest.mark.parametrize('token,shadow',[('wd3',None),('Wd2',None),('unknown',None),('wd2','adjust'),('wd4','guide')])
def test_unqualified_and_shadowed_guide_is_not_guessed(token,shadow):
    c=Canvas();a=c.rect('Target',45,24,92,73,'7A8B88');b=c.rect('Label',220,105,70,22,'899273');custom(a,token,'t',shadow)
    before=E.tostring(c.slide._element,method='c14n')
    with pytest.raises(ValueError):connect_shapes(c,'Must not attach',b,a,target_site=0)
    assert E.tostring(c.slide._element,method='c14n')==before

@pytest.mark.parametrize('token',['vc','hd2'])
def test_saved_named_move_does_not_detach_or_shift_peer(tmp_path,token):
    src=native(tmp_path,'native');p=Presentation(src);label,peer,line=list(p.slides[0].shapes);custom(peer,'l',token)
    line._element.find('.//a:endCxn',N).set('idx','0');inp=tmp_path/'source-port.pptx';p.save(inp);before=inp.read_bytes()
    q=question()+'，并让相连的引线同步';binding=plan_request(q,sources=inp)['source_binding'];assert binding['state']=='bound_not_executed'
    a,b=binding['targets'][0]['connector']['after_emu'];assert list(b)==[peer.left,peer.top+peer.height//2] and list(a)==[label.left+label.width+72000,label.top+label.height//2]
    out=tmp_path/'moved.pptx';assert run_request(q,sources=inp,destination=out)['status']=='succeeded' and inp.read_bytes()==before
    with ZipFile(out) as z:r=E.fromstring(z.read('ppt/slides/slide1.xml'))
    assert r.xpath('//a:endCxn/@idx',namespaces=N)==['0'] and r.xpath('//a:cxn/a:pos/@y',namespaces=N)==[token]
