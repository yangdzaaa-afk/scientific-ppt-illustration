# SPDX-License-Identifier: MIT
"""Read the actual fill, bind its current digest and change one RGB only."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json,sys
from lxml import etree as E
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE,MSO_CONNECTOR
from pptx.dml.color import RGBColor
from pptx.util import Mm,Pt
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N,set_semantic_metadata
from named_shape_fill import requested_fill
from scientific_ppt import main,plan_request,run_request

def query(n='sheet-id',v='A376B8'):return f'只把第1页形状“{n}”的填充色改为 #{v}'

def fixture(p,mode='solid'):
    prs=Presentation();page=prs.slides.add_slide(prs.slide_layouts[6]);shape=page.shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(10),Mm(8),Mm(26),Mm(17))
    shape.name='Sheet';set_semantic_metadata(shape,{'id':'sheet-id','role':'native colour patch'})
    shape.fill.solid();shape.fill.fore_color.rgb=RGBColor.from_string('639EFF')
    shape.line.color.rgb=RGBColor.from_string('355060');shape.line.width=Pt(2)
    sp=shape._element.find('p:spPr',N);fill=sp.find('a:solidFill',N);color=fill.find('a:srgbClr',N)
    E.SubElement(color,'{'+N['a']+'}alpha',val='43750')
    label=page.shapes.add_textbox(Mm(65),Mm(10),Mm(45),Mm(12));label.name='Caption';label.text='manual lab label'
    label.fill.solid();label.fill.fore_color.rgb=RGBColor.from_string('639EFF')
    g=page.shapes.add_group_shape();g.name='Group'
    peer=g.shapes.add_shape(MSO_SHAPE.OVAL,Mm(50),Mm(30),Mm(14),Mm(12));peer.name='Neighbor';peer.fill.solid();peer.fill.fore_color.rgb=RGBColor.from_string('639EFF')
    link=page.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(10),Mm(5),Mm(60),Mm(10));link.name='Bound link';link.begin_connect(shape,2);link.end_connect(label,1)
    if mode=='no fill':sp.replace(fill,E.Element('{'+N['a']+'}noFill'))
    if mode=='theme':color.tag='{'+N['a']+'}schemeClr';color.set('val','accent1')
    if mode=='gradient':fill.tag='{'+N['a']+'}gradFill'
    if mode=='inherited':sp.remove(fill)
    if mode=='ambiguous paint':sp.append(E.Element('{'+N['a']+'}noFill'))
    if mode=='complex':E.SubElement(color,'{'+N['a']+'}alphaMod',val='50000')
    if mode=='transparent':color[0].set('val','0')
    if mode=='duplicate':peer.name='Sheet'
    if mode=='name-id collision':peer.name='sheet-id'
    if mode=='hidden':shape._element.find('p:nvSpPr/p:cNvPr',N).set('hidden','1')
    if mode=='group hidden':g._element.find('p:nvGrpSpPr/p:cNvPr',N).set('hidden','1')
    if mode=='unclosed compound':
        pr=sp.find('a:prstGeom',N);new=E.Element('{'+N['a']+'}custGeom');lst=E.SubElement(new,'{'+N['a']+'}pathLst');path=E.SubElement(lst,'{'+N['a']+'}path',w='20',h='20')
        for typ in ('moveTo','lnTo','lnTo','close','moveTo','lnTo'):
            z=E.SubElement(path,'{'+N['a']+'}'+typ)
            if typ!='close':E.SubElement(z,'{'+N['a']+'}pt',x='3',y='7')
        sp.replace(pr,new)
    prs.save(p);return p

def slide(p):
    with ZipFile(p) as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))
def can(x):return E.tostring(x,method='c14n')

@pytest.mark.parametrize('lookup',['Sheet','sheet-id'])
def test_cli_binds_and_keeps_existing_alpha_stroke_parentage_links_and_all_parts(tmp_path,lookup,capsys,monkeypatch):
    import edit_native
    p=fixture(tmp_path/'source.pptx');before=p.read_bytes();q=query(lookup)
    with monkeypatch.context() as m:
        m.setattr(edit_native,'patch_pptx',lambda *a,**k:pytest.fail('discovery tried to write'))
        main(['--source',str(p),'--request',q,'--brief'])
    receipt=json.loads(capsys.readouterr().out);bind=receipt['source_binding'];t=bind['targets'][0]
    assert bind['state']=='bound_not_executed' and bind['source_sha256']==sha256(before).hexdigest()
    assert bind['target_count']==1 and t['semantic_id']=='sheet-id' and t['previous_rgb']=='639EFF'
    assert t['opacity_percent']==43.75 and receipt['parameters']['fill_rgb']=='A376B8'
    assert 'missing_inputs' not in receipt and set(tmp_path.iterdir())=={p}
    dst=tmp_path/'edited.pptx';main(['--source',str(p),'--request',q,'--brief','--execute','--output',str(dst)])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded' and before==p.read_bytes();assert Presentation(dst).slides[0].shapes
    old,new=map(slide,(p,dst));colour=new.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="Sheet"]]/p:spPr/a:solidFill/a:srgbClr',namespaces=N)[0]
    assert colour.get('val')=='A376B8' and colour[0].get('val')=='43750';colour.set('val','639EFF')
    assert can(old)==can(new) and len(new.xpath('.//a:stCxn|.//a:endCxn',namespaces=N))==2
    with ZipFile(p) as x, ZipFile(dst) as y:
        assert set(x.namelist())==set(y.namelist());d={n for n in x.namelist() if x.read(n)!=y.read(n)}
        assert d in ({'ppt/slides/slide1.xml'},{'ppt/slides/slide1.xml','docProps/core.xml'})
        if 'docProps/core.xml' in d:
            from office_output import EDITOR,username
            a,b=[E.fromstring(z.read('docProps/core.xml')) for z in (x,y)];l,h=a.find(EDITOR),b.find(EDITOR);assert h.text==username()
            if l is None:b.remove(h)
            else:h.text=l.text
            assert can(a)==can(b)

@pytest.mark.parametrize('mode,n',[('no fill','Sheet'),('theme','Sheet'),('gradient','Sheet'),('inherited','Sheet'),
    ('ambiguous paint','Sheet'),('complex','Sheet'),('transparent','Sheet'),('duplicate','Sheet'),('name-id collision','sheet-id'),
    ('hidden','Sheet'),('group hidden','Neighbor'),('unclosed compound','Sheet'),('solid','Caption'),('solid','Group'),('solid','Bound link'),('solid','unknown')])
def test_uncertain_or_ineligible_fills_never_flatten_or_edit(tmp_path,mode,n):
    p=fixture(tmp_path/'input.pptx',mode);src=p.read_bytes();q=query(n);b=plan_request(q,sources=p)['source_binding']
    assert b['state']=='invalid_supplied_input' and 'targets' not in b and b['input_issue']
    dst=tmp_path/'no.pptx';assert run_request(q,sources=p,destination=dst)['status']!='succeeded'
    assert src==p.read_bytes() and not dst.exists()

@pytest.mark.parametrize('q',['把形状“Sheet”的填充色改为 #556677','把第1页形状的填充色改为 #556677'])
def test_missing_slide_or_name_is_not_a_guess(tmp_path,q):
    p=fixture(tmp_path/'a.pptx');assert plan_request(q,sources=p)['source_binding']['state']=='needs_input'
    dst=tmp_path/'no.pptx';assert run_request(q,sources=p,destination=dst)['status']!='succeeded' and not dst.exists()

@pytest.mark.parametrize('q',['图注中提到：把第1页形状“Sheet”的填充色改为 #556677','只检查第1页形状“Sheet”的填充色，不修改',
        '把第1页形状“Sheet”的填充色改为 #556677，再移动电极','把第1页标签“Sheet”的填充色改为 #556677',
        '把红色的东西都改蓝','禁止把第1页形状“Sheet”的填色改成 #556677'])
def test_caption_and_composite_requests_are_not_permission(q):assert requested_fill(q) is None

def test_conflicting_explicit_ops_do_not_override_scope(tmp_path):
    p=fixture(tmp_path/'s.pptx');dest=tmp_path/'no.pptx'
    r=run_request(query(),sources=p,destination=dest,operations=[{'slide':1,'name':'Neighbor','fill_rgb':'A376B8'}])
    assert r['status']!='succeeded' and not dest.exists()

@pytest.mark.parametrize("key,name",[("name","Sheet"),("semantic_id","sheet-id")])
def test_identical_existing_explicit_operation_remains_compatible(tmp_path,key,name):
    p=fixture(tmp_path/'original.pptx');out=tmp_path/'new.pptx'
    r=run_request(query(name),sources=p,destination=out,operations=[{'slide':1,key:name,'fill_rgb':'#a376b8'}])
    assert r['status']=='succeeded' and out.is_file()

@pytest.mark.parametrize("tail,accepted", [("move",True),("segment",False),("malformed",False),("only-close",False)])
def test_final_move_after_closed_contour_changes_only_paint(tmp_path,tail,accepted):
    source=fixture(tmp_path/"original.pptx")
    prs=Presentation(source);s=prs.slides[0].shapes[0];sp=s._element.find('p:spPr',N)
    pgeom=sp.find('a:prstGeom',N);tag=lambda k:'{'+N['a']+'}'+k
    geometry=E.Element(tag('custGeom'));path=E.SubElement(E.SubElement(geometry,tag('pathLst')),tag('path'),w='80',h='60')
    def point(what,x,y):
        elem=E.SubElement(path,tag(what));return E.SubElement(elem,tag('pt'),x=str(x),y=str(y))
    point('moveTo',10,10)
    if tail!='only-close':point('lnTo',50,10);point('lnTo',30,40)
    E.SubElement(path,tag('close'));pt=point('moveTo',20,15)
    if tail=='segment':point('lnTo',24,18)
    if tail=='malformed':pt.set('x','unknown')
    sp.replace(pgeom,geometry);prs.save(source);before=source.read_bytes();out=tmp_path/"edited.pptx"
    r=run_request(query('Sheet'),sources=[source],destination=out)
    assert source.read_bytes()==before and out.exists()==accepted
    if not accepted:assert r['status']=='needs_input';return
    assert r['status']=='succeeded'
    inp=Presentation(source).slides[0].shapes[0];edited=Presentation(out).slides[0].shapes[0]
    assert E.tostring(inp._element.find('.//a:pathLst',N),method='c14n')==E.tostring(edited._element.find('.//a:pathLst',N),method='c14n')
    assert str(edited.fill.fore_color.rgb)=='A376B8'

def test_only_a_certified_painted_interior_counts_as_geometry():
    from named_shape_fill import _painted_closed_path as visible
    A=(0,0);B=(6,6);C=(17,17)
    assert not visible([(A,A),(A,A)])
    assert not visible([(A,B),(B,C),(C,A)])
    assert not visible([(A,B),(B,(9,1)),((9,1),B),(B,A)])
    outer=[((0,0),(80,0)),((80,0),(80,80)),((80,80),(0,80)),((0,80),(0,0))]
    assert not visible(outer+outer)  # EVEN-ODD would be empty, so cannot certify
    assert visible(outer+[((20,20),(20,60)),((20,60),(60,60)),((60,60),(60,20)),((60,20),(20,20))])
    assert visible([((0,0),(899,900)),((899,900),(900,901)),((900,901),(0,0))])  # thin genuine triangle
    assert visible([((0,0),(80,0),(30,60),(0,0)),((0,0),(0,0))])  # same ends, positive-area curve
