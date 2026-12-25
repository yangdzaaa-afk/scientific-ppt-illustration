# SPDX-License-Identifier: MIT
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree as E
from openpyxl import load_workbook
from pptx import Presentation
from pptx.chart.data import XyChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE,MSO_CONNECTOR
from pptx.util import Mm,Pt
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N,set_semantic_metadata
from scientific_ppt import main,plan_request,run_request
from saved_panel_order import requested

def q(rev=False,third=False):
    ids=['Chart','Plate']+(['Cell']if third else [])
    if not rev:ids=ids[::-1]
    seq='、'.join(f'“{n}”（连同“{n} TXT”）'for n in ids)
    return f'将第1页面板从{"上到下" if third else "左到右"}排为：{seq}，沿用原版位，不缩放，其余对象保持原位'

def fixture(d,mode='valid',three=False):
    p=Presentation();p.slide_width=Mm(140);p.slide_height=Mm(190 if three else 70);sl=p.slides.add_slide(p.slide_layouts[6]);s=sl.shapes
    def label(name,x,y,txt):
        t=s.add_textbox(Mm(x),Mm(y),Mm(40),Mm(9));t.name=name;p0=t.text_frame.paragraphs[0];r=p0.add_run();r.text=txt;r.font.name='Arial';r.font.size=Pt(11)
        r=p0.add_run();r.text='ads';r.font.size=Pt(10);r._r.get_or_add_rPr().set('baseline','-33400');return t
    data=XyChartData();series=data.add_series('Measured')
    for x,y in ((1.5,10),(2.75,13.2),(7,5.4)):series.add_data_point(x,y)
    for i,n in enumerate(['Chart','Plate']+(['Cell']if three else [])):
        x,y=(10,15+i*54)if three else (10+i*65,15)
        if i==0:t=s.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES,Mm(x),Mm(y),Mm(48),Mm(30),data)
        else:
            t=s.add_group_shape();o=t.shapes.add_shape(MSO_SHAPE.OVAL,Mm(x),Mm(y),Mm(48),Mm(30));o.name=n+' particle'
            set_semantic_metadata(o,{'id':'dot-'+n,'role':'dot'})
        t.name=n;label(n+' TXT',x,y-9,n)
    fixed=label('Fixed',11,175 if three else 58,'stay')
    if mode=='collision':fixed.left=Mm(20);fixed.top=Mm(20)
    if mode=='ambiguous':fixed.name='Plate'
    if mode=='source binding':set_semantic_metadata(fixed,{'id':'fixed','anchor_id':'Plate'})
    if mode=='wrong chart':
        chart=s[0];chart.name='not selected';rect=s.add_shape(MSO_SHAPE.RECTANGLE,Mm(10),Mm(15),Mm(48),Mm(30));rect.name='Chart'
    if mode=='lock':
        nv=s[2]._element.find('p:nvGrpSpPr/p:cNvGrpSpPr',N);E.SubElement(nv,'{'+N['a']+'}grpSpLocks',noMove='1')
    if mode=='timing':
        tm=E.SubElement(sl._element,'{'+N['p']+'}timing');lst=E.SubElement(tm,'{'+N['p']+'}bldLst');E.SubElement(lst,'{'+N['p']+'}bldP',spid=str(s[2].shape_id),grpId='0')
    if mode=='connector':
        cn=s.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(50),Mm(27),Mm(78),Mm(25));cn.end_connect(s[2].shapes[0],1)
    if mode=='offpage':s[2].left=Mm(111)
    if mode=='row mismatch':s[2].top=Mm(52)
    if mode=='fixed slide diagonal':fixed.rotation=13
    if mode=='duplicate semantic':set_semantic_metadata(fixed,{'id':'Chart'})
    if mode=='unbound label':s[3].name='temporarily not named'
    if mode=='no cache':
        row=s[0].chart.part._element.xpath('.//c:ser')[0]
        for k in list(row.xpath('.//c:numCache')):k.getparent().remove(k)
    dest=d/'src.pptx';p.save(dest);return dest

def parts(p):
    with ZipFile(p)as z:return {k:z.read(k)for k in z.namelist()}

@pytest.mark.parametrize('three',[False,True])
def test_real_cli_keeps_native_series_workbook_formula_tree_and_reorders_again(tmp_path,capsys,three):
    src=fixture(tmp_path,three=three);orig=parts(src)
    for i in (0,1):
        text=q(bool(i),three);frozen=sha256(src.read_bytes()).hexdigest();prev=set(tmp_path.iterdir())
        main(['--brief','--request',text,'--source',str(src)]);r=json.loads(capsys.readouterr().out)['source_binding']
        assert set(tmp_path.iterdir())==prev and r['state']=='bound_not_executed' and r['source_sha256']==frozen
        assert r['fixed_objects']==['Fixed'] and r['target_count']==(3 if three else 2)
        out=tmp_path/f'save{i}.pptx';main(['--brief','--execute','--request',text,'--source',str(src),'--output',str(out)])
        assert json.loads(capsys.readouterr().out)['status']=='succeeded'
        p=parts(out);assert set(p)==set(orig) and all(p[k]==v for k,v in orig.items() if k not in ('ppt/slides/slide1.xml','docProps/core.xml'))
        rr=Presentation(out).slides[0];objs={s.name:s for s in rr.shapes};order=[z['body'] for z in r['targets']]
        assert order==sorted(order,key=lambda n:objs[n].top if three else objs[n].left)
        ch=objs['Chart'].chart;ss=list(ch.series)[0]
        assert tuple(ss.values)==(10.,13.2,5.4) and ss.name=='Measured'
        b=load_workbook(BytesIO(ch.part.chart_workbook.xlsx_part.blob),read_only=True,data_only=True)
        assert list(b.active.values)[1:]==[(1.5,10),(2.75,13.2),(7,5.4)];b.close()
        root=E.fromstring(p['ppt/slides/slide1.xml']);assert root.xpath('.//a:rPr[@baseline="-33400"]',namespaces=N)
        assert sha256(src.read_bytes()).hexdigest()==frozen;src=out
    assert parts(src)['ppt/slides/slide1.xml']==orig['ppt/slides/slide1.xml']


@pytest.mark.parametrize('case',['collision','ambiguous','source binding','wrong chart','lock','timing','connector','offpage',
    'row mismatch','fixed slide diagonal','duplicate semantic','unbound label','no cache'])
def test_never_flatten_or_guess(tmp_path,case):
    p=fixture(tmp_path,case);before=p.read_bytes();out=tmp_path/'no.pptx';r=plan_request(q(),sources=p)['source_binding']
    assert r['state']=='invalid_supplied_input' and not r.get('targets')
    assert run_request(q(),sources=p,destination=out)['status']!='succeeded' and not out.exists() and p.read_bytes()==before


def test_noop_conflicts_and_stated_remaining_scope(tmp_path):
    p=fixture(tmp_path);o=tmp_path/'no.pptx'
    assert plan_request(q(True),sources=p)['source_binding']['state']=='already_in_requested_order'
    assert run_request(q(True),sources=p,destination=o)['status']!='succeeded' and not o.exists()
    assert run_request(q().replace('，其余对象保持原位',''),sources=p,destination=o)['status']!='succeeded'
    assert run_request(q(),sources=p,destination=o,operations=[{'slide':1,'name':'Fixed','move_mm':[2,0]}])['status']!='succeeded'
    second=tmp_path/'second.pptx';second.write_bytes(p.read_bytes());assert run_request(q(),sources=[p,second],destination=o)['status']!='succeeded'
    assert not o.exists()

@pytest.mark.parametrize('text',[q()+'，然后修改原始数据','不要'+q(),q().replace('不缩放','都放大两倍'),q().replace('“Plate”','左边的图'),
                                 '引用文章中的这句话：'+q()])
def test_only_a_complete_explicit_physical_scope(text):assert requested(text) is None
