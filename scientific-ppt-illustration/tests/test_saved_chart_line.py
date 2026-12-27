# SPDX-License-Identifier: MIT
"""A native single-panel series edit must preserve every other XML leaf and workbook."""
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO
import json,sys
import pytest
from lxml import etree as E
from openpyxl import load_workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from test_reference_chart_figure import fixture
from reference_reconstruction import build
from saved_chart_line import requested
N={'c':'http://schemas.openxmlformats.org/drawingml/2006/chart','a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main'}
Q='只把下面放大图里“Amber”的曲线颜色改成 #885533，其他不动。'
def deck(tmp,shared=False,side_by_side=False):
    _,cfg,s=fixture(tmp);c=s['chart_figure']
    if not shared:c.pop('shared_legend');c['native_legend']={'each':'top'}
    for i,p in enumerate(c['panels']):
        p['kind']='line';p['title']=('Overview','Timing detail')[i]
        if not side_by_side:p['box']=[.025,.14+.42*i,.95,.39]
    cfg.write_text(json.dumps(s));build(cfg,tmp/'issued');return tmp/'issued/figure.pptx'

def check(orig,out):
    with ZipFile(orig)as a,ZipFile(out)as z:
        assert a.namelist()==z.namelist()
        member='ppt/charts/chart2.xml';assert [k for k in a.namelist()if a.read(k)!=z.read(k)]==[member]
        e=E.fromstring(a.read(member));sr=e.xpath('.//c:ser[2]/c:spPr/a:ln/a:solidFill/a:srgbClr',namespaces=N);assert len(sr)==1;sr[0].set('val','885533')
        assert E.tostring(e,method='c14n')==E.tostring(E.fromstring(z.read(member)),method='c14n')

def test_recolor_one_chart_unchanged_everywhere_else(tmp_path):
    f=deck(tmp_path);out=tmp_path/'edit.pptx';q=run_request(Q,sources=[f],destination=out);assert q['status']=='succeeded';check(f,out)
    for n,name in enumerate(('图表“p1”','“Timing detail”面板')):
        d=tmp_path/f'n{n}.pptx';assert run_request(f'将第1页{name}中名为“Amber”的系列线条颜色改为#885533。',sources=[f],destination=d)['status']=='succeeded';check(f,d)

def test_purpose_and_disambiguation_do_not_write(tmp_path):
    f=deck(tmp_path);out=tmp_path/'forbidden.pptx'
    for q,expect in [('只把“Amber”的曲线颜色改为#885533。','p0, p1'),(Q.replace('Amber','Ghost'),'Blue, Amber'),('只把下面放大图的第2条曲线改成#885533，上面的原图不动。','Amber')]:
        r=run_request(q,sources=[f],destination=out);assert not out.exists() and r['status']=='needs_input';assert expect in str(r['action_registry']['missing_parameters'])
    for q in [Q+'还要修改数据。', Q.replace('改成','不要改成'), Q.replace('#885533','红色')]:
        assert run_request(q,sources=[f],destination=out)['status']!='succeeded' and not out.exists()
    assert requested('把所有面板和共享图例中系列“Amber”的颜色改为#885533。') is None
    assert run_request(Q,sources=[f],destination=out,operations=[{'slide':1,'name':'p1','move_mm':[1,0]}])['status']!='succeeded' and not out.exists()

@pytest.mark.parametrize('kind',['shared_key','unsorted','duplicate_name','stale_workbook','shared_part','hidden','off_canvas','marker'])
def test_refuse_unqualified_targets(tmp_path,kind):
    f=deck(tmp_path,shared=kind=='shared_key',side_by_side=kind=='unsorted')
    if kind not in ('shared_key','unsorted'):
        edited=tmp_path/'given.pptx'
        with ZipFile(f)as a,ZipFile(edited,'w')as z:
            for info in a.infolist():
                v=a.read(info)
                if kind=='stale_workbook' and info.filename=='ppt/embeddings/Microsoft_Excel_Sheet2.xlsx':
                    w=load_workbook(BytesIO(v));w.active['B1']='Not the plotted Blue';t=BytesIO();w.save(t);v=t.getvalue()
                if info.filename=='ppt/charts/chart2.xml' and kind in ('duplicate_name','marker'):
                    root=E.fromstring(v);series=root.xpath('.//c:ser',namespaces=N)
                    if kind=='duplicate_name':series[0].xpath('c:tx/c:strRef/c:strCache/c:pt/c:v',namespaces=N)[0].text='Amber'
                    else:series[-1].find('c:marker/c:symbol',N).set('val','circle')
                    v=E.tostring(root)
                if info.filename=='ppt/slides/slide1.xml' and kind in ('shared_part','hidden','off_canvas'):
                    root=E.fromstring(v);f0,f1=root.xpath('.//p:graphicFrame',namespaces=N)
                    if kind=='hidden':f1.find('p:nvGraphicFramePr/p:cNvPr',N).set('hidden','1')
                    elif kind=='off_canvas':f1.find('p:xfrm/a:off',N).set('x','-80000000')
                    else:f0.find('.//c:chart',N).attrib.update(f1.find('.//c:chart',N).attrib)
                    v=E.tostring(root)
                z.writestr(info,v)
        f=edited
    out=tmp_path/'no.pptx';r=run_request(Q.replace('下面放大图里','图表“p1”中') if kind=='off_canvas' else Q,sources=[f],destination=out);assert r['status']!='succeeded' and not out.exists()
