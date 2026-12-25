# SPDX-License-Identifier: MIT
"""Named native arrow strokes: bind/execute parity and protected endpoints."""
from hashlib import sha256
from pathlib import Path
import json
import sys
from zipfile import ZipFile

from lxml import etree as E
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR,MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Mm,Pt
import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N,read_inventory,patch_pptx,set_semantic_metadata
from named_arrow_edit import requested_edit
from scientific_ppt import main,run_request,plan_request


def command(identity='transport:flow',field='线色',value='#883355',page=1):
    return f'把第{page}页箭头“{identity}”的{field}改为 {value}'

def diagram(path,mode=''):
    prs=Presentation();s=prs.slides.add_slide(prs.slide_layouts[6])
    a=s.shapes.add_shape(MSO_SHAPE.OVAL,Mm(10),Mm(20),Mm(14),Mm(10));a.name='left site'
    b=s.shapes.add_shape(MSO_SHAPE.OVAL,Mm(56),Mm(22),Mm(14),Mm(10));b.name='right site'
    arrow=s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(24),Mm(25),Mm(56),Mm(27))
    arrow.name='Transport';arrow.begin_connect(a,3);arrow.end_connect(b,1)
    arrow.line.color.rgb=RGBColor.from_string('246789');arrow.line.width=Pt(1.75)
    set_semantic_metadata(arrow,{'id':'transport:flow','role':'verified connector'})
    ln=arrow._element.find('p:spPr/a:ln',N)
    pigment=ln.find('a:solidFill/a:srgbClr',N);E.SubElement(pigment,'{'+N['a']+'}alpha',val='36000')
    E.SubElement(ln,'{'+N['a']+'}prstDash',val='dash')
    if mode!='no marker':E.SubElement(ln,'{'+N['a']+'}tailEnd',type='stealth',w='sm',len='lg')
    if mode=='hidden':arrow._element.find('p:nvCxnSpPr/p:cNvPr',N).set('hidden','1')
    if mode=='transparent':pigment[0].set('val','0')
    if mode=='line zero':ln.set('w','0')
    if mode=='no paint':ln.find('a:solidFill',N).tag='{'+N['a']+'}noFill'
    if mode=='two names':a.name='Transport'
    if mode=='name-id collision':a.name='transport:flow'
    if mode=='other theme':pigment.tag='{'+N['a']+'}schemeClr';pigment.set('val','accent2')
    if mode=='stale endpoint':arrow._element.find('p:nvCxnSpPr/p:cNvCxnSpPr/a:stCxn',N).set('id','9999')
    p=s.shapes.add_textbox(Mm(2),Mm(4),Mm(58),Mm(11));p.text='manual PF / subscript';p.name='Caption'
    prs.save(path);return path

def slide_xml(path):
    with ZipFile(path) as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))

def target_record(root,tag,name):
    return root.xpath('.//p:'+tag+'[.//p:cNvPr[@name=$name]]',namespaces=N,name=name)[0]

def xml(n):return E.tostring(n,method='c14n')

@pytest.mark.parametrize('identity,field,value,tag,attr,original,desired',[
    ('transport:flow','线色','#883355','a:solidFill/a:srgbClr','val','246789','883355'),
    ('Transport','线宽','4.5 pt','','w','22225','57150')])
def test_scoped_real_connector_ends_survive_and_brief_does_not_write(tmp_path,capsys,monkeypatch,identity,field,value,tag,attr,original,desired):
    src=diagram(tmp_path/'src.pptx');before=src.read_bytes();q=command(identity,field,value)
    import edit_native
    with monkeypatch.context() as m:
        m.setattr(edit_native,'patch_pptx',lambda *a,**k:pytest.fail('discovery attempted edit'))
        main(['--brief','--request',q,'--source',str(src)])
    receipt=json.loads(capsys.readouterr().out)
    assert receipt['entry']=='scripts/scientific_ppt.py' and 'missing_inputs' not in receipt
    bind=receipt['source_binding'];r=bind['targets'][0]
    assert bind['target_count']==1 and r['name']=='Transport' and r['semantic_id']=='transport:flow'
    assert bind['state']=='bound_not_executed' and bind['source_sha256']==sha256(before).hexdigest()
    assert r['arrowheads']=={'tailEnd':{'type':'stealth','w':'sm','len':'lg'}}
    assert len(r['connection_sites'])==2 and [v['site'] for v in r['connection_sites']]==['3','1']
    assert set(tmp_path.iterdir())=={src}
    dst=tmp_path/'out.pptx';main(['--brief','--execute','--request',q,'--source',str(src),'--output',str(dst)])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded'
    a,b=map(slide_xml,(src,dst));ln=target_record(b,'cxnSp','Transport').find('p:spPr/a:ln',N)
    el=ln.find(tag,N) if tag else ln;assert el.get(attr)==desired;el.set(attr,original)
    assert xml(a)==xml(b) and src.read_bytes()==before
    with ZipFile(src) as x,ZipFile(dst) as y:
        assert set(x.namelist())==set(y.namelist())
        changed={k for k in x.namelist() if x.read(k)!=y.read(k)}
        assert changed in ({'ppt/slides/slide1.xml'},{'ppt/slides/slide1.xml','docProps/core.xml'})
        if 'docProps/core.xml' in changed:
            from office_output import EDITOR,username
            before_core,after_core=[E.fromstring(z.read('docProps/core.xml')) for z in (x,y)]
            old,new=before_core.find(EDITOR),after_core.find(EDITOR)
            assert new is not None and new.text==username()
            if old is None:after_core.remove(new)
            else:new.text=old.text
            assert xml(before_core)==xml(after_core)
    assert Presentation(dst).slides[0].shapes
    # The existing connector movement guard still refuses to disconnect a node.
    with pytest.raises(ValueError,match='attached connectors'):
        patch_pptx(dst,tmp_path/'unsafe.pptx',[{'slide':1,'name':'left site','move_mm':[4,0]}])
    assert not (tmp_path/'unsafe.pptx').exists()


@pytest.mark.parametrize('mode,name,field,value,page',[
    ('two names','Transport','线色','#883355',1),('name-id collision','transport:flow','线色','#883355',1),
    ('no marker','Transport','线宽','3 pt',1),('hidden','Transport','线宽','3 pt',1),
    ('transparent','Transport','线色','#883355',1),('no paint','Transport','线色','#883355',1),
    ('line zero','Transport','线宽','3 pt',1),('','Transport','线宽','60 pt',1),('','Caption','线宽','3 pt',1),
    ('other theme','Transport','线色','#883355',1),('stale endpoint','Transport','线宽','3 pt',1),
    ('','Transport','线宽','0 pt',1),('','Transport','线宽','-3 pt',1),('','Transport','线宽','99999 pt',1),
    ('','Missing','线色','#883355',1),('','Transport','线色','#883355',3)])
def test_unsafe_binding_refuses_and_reports_actual_barrier(tmp_path,mode,name,field,value,page):
    src=diagram(tmp_path/'src.pptx',mode);before=src.read_bytes();q=command(name,field,value,page)
    plan=plan_request(q,sources=[src]); b=plan['source_binding']
    assert b['input_issue'] and b['state']=='invalid_supplied_input' and 'targets' not in b
    dest=tmp_path/'no.pptx';result=run_request(q,sources=[src],destination=dest)
    assert result['status']!='succeeded' and not dest.exists() and src.read_bytes()==before


@pytest.mark.parametrize('text',['把第1页箭头的线色改成 #AA1122','把箭头“Transport”的线色改成 #AA1122'])
def test_missing_explicit_scope_means_no_output(tmp_path,text):
    src=diagram(tmp_path/'src.pptx');p=plan_request(text,sources=[src])
    assert p['source_binding']['state']=='needs_input' and 'targets' not in p['source_binding']
    result=run_request(text,sources=[src],destination=tmp_path/'no.pptx')
    assert result['status']!='succeeded' and not (tmp_path/'no.pptx').exists()


@pytest.mark.parametrize('text',['图注提到把第1页箭头“Transport”的线色改成 #883355',
    '只检查第1页箭头“Transport”的线宽，不要修改','把第1页箭头“Transport”的线色改为 #883355，并改动标签',
    '移动第1页箭头“Transport”及电极 2 mm','重绘第1页箭头“Transport”的线色为 #883355',
    '把第1页标签“Transport”的线色改为 #883355','把第1页箭头“Transport”的线宽改为 2 mm'])
def test_read_only_captions_and_unrelated_actions_are_not_arrow_edits(text):
    assert requested_edit(text) is None


@pytest.mark.parametrize('file,name,field,value',[
    ('apparatus.pptx','Link 1','线色','#8C3545'),('apparatus.pptx','Link 3','线宽','5 pt'),
    ('mechanism.pptx','Mechanism 4','线色','#775097'),('mechanism.pptx','Mechanism 5','线宽','4 pt')])
def test_two_existing_styles_stay_native_with_same_shape_and_all_other_parts(tmp_path,file,name,field,value):
    src=ROOT.parent/'docs/gallery'/file;dst=tmp_path/'local.pptx';q=command(name,field,value)
    a=slide_xml(src);before=sha256(src.read_bytes()).digest()
    assert run_request(q,sources=[src],destination=dst)['status']=='succeeded'
    b=slide_xml(dst);one,two=[target_record(x,'sp',name).find('p:spPr/a:ln',N) for x in (a,b)]
    if field=='线色':
        c1,c2=[ln.find('a:solidFill/a:srgbClr',N) for ln in (one,two)]
        assert c2.get('val')==value[1:];c2.set('val',c1.get('val'))
    else:
        assert int(two.get('w'))==int(float(value.split()[0])*12700);two.set('w',one.get('w'))
    assert xml(a)==xml(b) and sha256(src.read_bytes()).digest()==before


def test_explicit_conflicting_ops_do_not_override_bound_target(tmp_path):
    src=diagram(tmp_path/'src.pptx');dst=tmp_path/'out.pptx'
    r=run_request(command(),sources=[src],destination=dst,operations=[{'slide':1,'name':'Caption','text':'wrong'}])
    assert r['status']!='succeeded' and not dst.exists()
