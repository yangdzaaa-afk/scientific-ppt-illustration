# SPDX-License-Identifier: MIT
"""Named native grouping via saved PowerPoint, compared to unchanged child XML/parts."""
from pathlib import Path
from hashlib import sha256
import sys
from zipfile import ZipFile
from types import SimpleNamespace
from lxml import etree as E
from pptx import Presentation
from pptx.util import Mm
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import plan_request,run_request
from native_connections import connect_shapes
from edit_native import set_semantic_metadata
from named_native_grouping import requested

P="http://schemas.openxmlformats.org/presentationml/2006/main"; A="http://schemas.openxmlformats.org/drawingml/2006/main";N={"p":P,"a":A}
def content(deck):
    with ZipFile(deck) as z:return {n:z.read(n) for n in z.namelist()}
def c14(n):return E.tostring(n,method="c14n",exclusive=True)
def exact(src,out,page,name,ids):
    """Check every native member and sibling, internal refs, plus untouched package bytes."""
    a,b=content(src),content(out);slide=f"ppt/slides/slide{page}.xml"
    assert a.keys()==b.keys() and {k for k in a if a[k]!=b[k]}<={slide,"docProps/core.xml"}
    r=E.fromstring(b[slide]);g,=r.xpath(".//p:grpSp[p:nvGrpSpPr/p:cNvPr[@name=$key]]",namespaces=N,key=name)
    xf,=g.xpath("p:grpSpPr/a:xfrm",namespaces=N)
    assert xf.attrib=={} and xf.find("a:off",N).attrib==xf.find("a:chOff",N).attrib and xf.find("a:ext",N).attrib==xf.find("a:chExt",N).attrib
    children=list(g)[2:]
    assert [int(n.xpath("string(./*/p:cNvPr/@id)",namespaces=N)) for n in children]==ids
    for child in children:g.addprevious(child)
    g.getparent().remove(g)
    assert c14(r)==c14(E.fromstring(a[slide]))
def make(path,mode='normal'):
    d=Presentation();s=d.slides.add_slide(d.slide_layouts[6])
    objs=[]
    for i,k in enumerate(("Lead","Sample","Label","Other")):
        sh=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(10+i*25),Mm(24),Mm(20),Mm(10));sh.name=k;objs.append(sh)
    set_semantic_metadata(objs[1],{"id":"sample-42","role":"carrier"})
    if mode in ('boundary','free'):
        edge=connect_shapes(SimpleNamespace(slide=s),'Edge',objs[1],objs[3])
        if mode=='free':
            pr=edge._element.nvCxnSpPr.cNvCxnSpPr;pr.remove(pr.endCxn)
    elif mode=='duplicate':objs[-1].name='Label'
    elif mode=='ambiguous_id':set_semantic_metadata(objs[-1],{"id":"Label"})
    elif mode=='scientific':set_semantic_metadata(objs[1],{"id":"sample-42","source_sha256":"source-pinned"})
    elif mode=='hidden':objs[1]._element.nvSpPr.cNvPr.set("hidden","1")
    elif mode=='locked':
        locks=OxmlElement("a:spLocks");locks.set('noGrp','1');objs[1]._element.nvSpPr.cNvSpPr.append(locks)
    d.save(path);return path

GROUP='请把第1页的“Label”和“sample-42”组合成名为“Panel A”的原生组，保持位置和叠放顺序不变。'
SPLIT='请解除第1页原生组“Panel A”的组合，保持位置和叠放顺序不变。'

def test_scoped_group_discovery_then_existing_move_and_exact_inverse(tmp_path):
    src=make(tmp_path/'original.pptx');before=src.read_bytes();new=tmp_path/'grouped.pptx'
    p=plan_request(GROUP,sources=[src]);b=p["source_binding"]
    assert b["mode"]=="native_grouping" and b["member_ids_in_saved_order"]==[3,4] and b['source_sha256']==sha256(before).hexdigest()
    assert run_request(GROUP,sources=[src],destination=new)["status"]=="succeeded"
    exact(src,new,1,"Panel A",[3,4]);undo=tmp_path/'restored.pptx'
    assert run_request(SPLIT,sources=[new],destination=undo)["status"]=="succeeded"
    x,y=content(src),content(undo)
    for k in x:
        if k=='ppt/slides/slide1.xml':assert c14(E.fromstring(x[k]))==c14(E.fromstring(y[k]))
        elif k!='docProps/core.xml':assert x[k]==y[k]
    moved=tmp_path/'moved.pptx';assert run_request('把第1页的组“Panel A”向右移动 2 mm。',sources=[new],destination=moved)['status']=='succeeded'
    def g(f):return next(s for s in Presentation(f).slides[0].shapes if s.name=='Panel A')
    assert g(moved).left-g(new).left==72000 and [c14(s._element) for s in g(moved).shapes]==[c14(s._element) for s in g(new).shapes]
    forbidden=tmp_path/'forbidden.pptx';assert run_request(SPLIT,sources=[moved],destination=forbidden)['status']=='needs_input'
    assert not forbidden.exists() and src.read_bytes()==before

@pytest.mark.parametrize('case',["gap","boundary","free","duplicate","ambiguous_id","scientific","hidden","locked","duplicate_member","name_used","notfound","wrong_page","second_source","host","manual","read_only","extra_action","raster"])
def test_nothing_is_regrouped_without_exact_scientific_and_operation_scope(tmp_path,case):
    src=make(tmp_path/'input.pptx',case);query=GROUP;paths=[src];extra={}
    if case=='gap':query=query.replace('Label','Other')
    if case=='free':query='把第1页的“Other”和“Edge”组合成“Panel A”。'
    if case=='duplicate_member':query=query.replace('Label','sample-42')
    if case=='name_used':query=query.replace('Panel A','Other')
    if case=='notfound':query=query.replace('Label','Not there')
    if case=='wrong_page':query=query.replace('第1页','第4页')
    if case=='second_source':paths.append(make(tmp_path/'second.pptx'))
    if case=='host':extra['allow_host']=True
    if case=='manual':extra['operations']=[{'slide':1,'name':'Other','move_mm':[12,0]}]
    if case=='read_only':query='只检查是否可以执行以下编组，不修改文件：'+GROUP
    if case=='extra_action':query=query.rstrip('。')+'，然后把所有形状都改成红色。'
    if case=='raster':f=tmp_path/'r.png';from PIL import Image;Image.new('RGB',(4,4)).save(f);paths=[f]
    dst=tmp_path/'forbidden.pptx';old=[p.read_bytes() for p in paths]
    r=run_request(query,sources=paths,destination=dst,**extra)
    assert r['status']!='succeeded' and not dst.exists() and old==[p.read_bytes() for p in paths]

def test_does_not_capture_unrelated_page_assembly_or_inventory():
    assert requested('把第1页和第2页组合成一张汇报海报。') is None
    assert requested('只检查第1页有哪些原生组合，不修改文件。') is None

@pytest.mark.parametrize("query",[
    "将第 1 页的“Sample”和“Label”组合为“Panel A”。",
    "将第1页的“Sample”与“Label”编组，命名为“Panel A”。"])
def test_common_whole_request_group_forms(query):
    assert requested(query)=={"action":"group","slide":1,"members":["Sample","Label"],"name":"Panel A"}


def test_original_or_existing_destination_never_overwritten(tmp_path):
    src=make(tmp_path/'original.pptx');dst=tmp_path/'existing.pptx';dst.write_bytes(b'keep me')
    frozen=src.read_bytes()
    for target in (src,dst):
        state=run_request(GROUP,sources=[src],destination=target)
        assert state["status"]!="succeeded" and src.read_bytes()==frozen and dst.read_bytes()==b'keep me'
