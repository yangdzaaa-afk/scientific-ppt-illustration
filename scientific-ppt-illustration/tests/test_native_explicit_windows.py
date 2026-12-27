# SPDX-License-Identifier: MIT
"""One editable series, blank non-observations and exact source binding per declared window."""
from pathlib import Path
from hashlib import sha256
from io import BytesIO
import json,sys
from PIL import Image,ImageDraw
from openpyxl import load_workbook
from pptx import Presentation
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from reference_chart_figure import _window_slots,_window_request

Q="按参考图重建可编辑PPT。这份信号分两段采集，4 s与13 s之间缺测，不要连线。同一谱保留一个图例。"
def fixture(d,mode="measured",xs=None,wins=None):
    xs=xs or [1,2,4,13,17,19];ys=[10*i+2 for i in range(len(xs))]
    rf=d/'s.png'; im=Image.new('RGB',(400,235),'white');g=ImageDraw.Draw(im);g.line([(10,15),(10,200),(395,200)],fill='#9d9d9d',width=2);im.save(rf)
    raw='Time (s),Observed (V)\n'+''.join(f'{x},{y}\n' for x,y in zip(xs,ys))
    p={'id':'sample','mark':'a','kind':'line','box':[.025,.025,.95,.95],'axes':['Time (s)','Signal (V)'],'colors':['#32678A'],'table':{'csv':raw,'sha256':sha256(raw.encode()).hexdigest(),'provenance':'synthetic'}}
    if mode:p['data_windows']={'basis':mode,'windows':wins or [{'id':'first','source_rows':[1,3]},{'id':'second','source_rows':[len(xs)-2,len(xs)]}]}
    return rf,p,{'source':'s.png','sha256':sha256(rf.read_bytes()).hexdigest(),'delivery_mode':'Native','visual_review':False,'chart_figure':{'panels':[p]}}

def go(d,rf,s,q=Q):
    c=d/'plan.json';c.write_text(json.dumps(s));out=d/'out';r=run_request(q,sources=[rf,c],destination=out)
    return r,out

@pytest.mark.parametrize("basis,xs,q,selected",[("measured",[1,2,4,13,17,19],Q,[1,2,3,4,5,6]),
        ("measured",[19,17,13,4,2,1],Q,[1,2,3,4,5,6]),
        ("selected",[1,2,4,6,9,13,17,19],"按参考图重建可编辑PPT。显示两个局部区间；整个原始数据都有测量，不代表缺测。区间之间不要连线。",[1,2,3,6,7,8])])
def test_real_chart_slots_source_links_and_logical_owner(tmp_path,basis,xs,q,selected):
    rf,p,s=fixture(tmp_path,basis,xs);r,out=go(tmp_path,rf,s,q);assert r['status']=='succeeded',r['nodes']
    deck=Presentation(out/'figure.pptx');c=next(k.chart for k in deck.slides[0].shapes if k.has_chart)
    assert c.has_legend and len(c.series)==1 and c.series[0].name=='Observed (V)'
    wb=load_workbook(BytesIO(c.part.chart_workbook.xlsx_part.blob),read_only=False,data_only=False)
    assert wb.sheetnames==['Source','Sheet1'] and list(wb['Source'].values)==[('Time (s)','Observed (V)'),*[(x,10*i+2) for i,x in enumerate(xs)]]
    mapped=[*selected[:3],None,*selected[3:]];plot=list(wb['Sheet1'].values);wb.close()
    assert all(v is None for v in plot[4]) and [v[-2] for v in plot[1:]]==mapped
    assert [v[-3] for v in plot[1:]]==['first']*3+[None]+['second']*3
    assert [v[-1] for v in plot[1:]]==[basis]*3+[None]+[basis]*3
    assert all(plot[i+1][0]==f'=Source!$A${pos+1}' for i,pos in enumerate(mapped) if pos is not None)
    ser=c.series[0]._element
    for role,col in [('xVal','A'),('yVal','B')]:
        assert ser.xpath(f'c:{role}/c:numRef/c:f/text()')==[f'Sheet1!${col}$2:${col}$8']
        assert ser.xpath(f'c:{role}/c:numRef/c:numCache/c:pt/@idx')==['0','1','2','4','5','6']
    assert c._chartSpace.xpath('.//c:dispBlanksAs/@val')==['gap']
    assert json.loads((out/'reconstruction.json').read_text())['native_workbook_readback']['sample']['structural_gaps']==1

@pytest.mark.parametrize("variant",['unbound','overlap','empty','one-point','duplicate-X','same-label','duplicate-series','interpolate','wrong-unit','wrong-bounds','wrong-count','hidden','claim-unmeasured','claim-selected','omitted-measured'])
def test_refuse_without_publishing(tmp_path,variant):
    xs=[1,2,4,4,17,19] if variant=='duplicate-X' else [1,2,4,13,17,19]
    rf,p,s=fixture(tmp_path,None if variant=='unbound' else ('selected' if variant=='claim-unmeasured' else 'measured'),xs)
    q=Q
    if variant in ['overlap','empty','one-point']:p['data_windows']['windows'][1]['source_rows']={'overlap':[3,6],'empty':[5,4],'one-point':[5,5]}[variant]
    if variant=='same-label':p['data_windows']['windows'][1]['id']='FIRST'
    if variant=='duplicate-series':
        v=p['table']['csv'].replace('Observed (V)','Time (s)');p['table'].update(csv=v,sha256=sha256(v.encode()).hexdigest())
    if variant=='claim-selected':q="按参考图重建可编辑PPT。显示两个局部区间；整个原始数据都有测量，不代表缺测。区间之间不要连线。"
    if variant=='interpolate':q+='再用线性插值填补中间。'
    if variant=='wrong-unit':q=q.replace('4 s','4 ms')
    if variant=='wrong-bounds':q=q.replace('4 s与13 s','2 s 到 19 s')
    if variant=='wrong-count':q=q.replace('两段采集','三段采集')
    if variant=='hidden':p['legend']='hide'
    if variant=='omitted-measured':p['data_windows']['windows'][0]['source_rows']=[2,3]
    r,out=go(tmp_path,rf,s,q);assert r['status']!='succeeded' and not out.exists(),variant

def test_full_scan_control_does_not_split_large_jump(tmp_path):
    rf,p,s=fixture(tmp_path,None);r,out=go(tmp_path,rf,s,'按参考图重建可编辑PPT。')
    assert r['status']=='succeeded'
    c=next(k.chart for k in Presentation(out/'figure.pptx').slides[0].shapes if k.has_chart)
    assert c.series[0]._element.xpath('c:xVal/c:numRef/c:numCache/c:pt/@idx')==list(map(str,range(6)))

@pytest.mark.parametrize("change",["bridge","empty-cache-replaced","basis-label"])
def test_saved_window_mutation_refused(tmp_path,change):
    from reference_chart_figure import verify_chart_tables,_panel_tables
    from zipfile import ZipFile,ZIP_DEFLATED
    from io import BytesIO
    from lxml import etree as E
    rf,p,s=fixture(tmp_path);r,out=go(tmp_path,rf,s);assert r["status"]=="succeeded"
    dest=tmp_path/"wrong.pptx"
    with ZipFile(out/'figure.pptx') as za,ZipFile(dest,'w',compression=ZIP_DEFLATED) as zb:
        for n in za.namelist():
            b=za.read(n)
            if n=='ppt/charts/chart1.xml' and change!='basis-label':
                root=E.fromstring(b)
                if change=='bridge':root.xpath('//*[local-name()="dispBlanksAs"]')[0].set('val','span')
                else:root.xpath('//*[local-name()="yVal"]//*[local-name()="pt"][@idx="4"]')[0].set('idx','3')
                b=E.tostring(root,encoding='UTF-8',xml_declaration=True)
            elif n.startswith('ppt/embeddings/') and change=='basis-label':
                orig=BytesIO(b);result=BytesIO()
                with ZipFile(orig) as w,ZipFile(result,'w',compression=ZIP_DEFLATED) as w2:
                    for name in w.namelist():
                        v=w.read(name)
                        if name=='xl/sharedStrings.xml':assert b'>measured<' in v;v=v.replace(b'>measured<',b'>selected<')
                        w2.writestr(name,v)
                b=result.getvalue()
            zb.writestr(n,b)
    h,tab,_=_panel_tables(p)
    with pytest.raises(ValueError):verify_chart_tables(dest,[(p,h,tab)])

def test_window_and_direction_need_separate_bound_evidence(tmp_path):
    rf,p,s=fixture(tmp_path);p['ranges']={'x':[1,19,3]}
    q=Q+'横轴从19到1。'
    r,out=go(tmp_path,rf,s,q)
    assert r['status']=='succeeded',r['nodes']
    chart=next(k.chart for k in Presentation(out/'figure.pptx').slides[0].shapes if k.has_chart)
    ax=chart.plots[0]._element.getparent().xpath('c:valAx')
    assert ax[0].xpath('c:scaling/c:orientation/@val')==['maxMin']
    assert ax[1].xpath('c:crosses/@val')==['max'] and chart._chartSpace.xpath('.//c:dispBlanksAs/@val')==['gap']
    assert chart.series[0]._element.xpath('c:xVal/c:numRef/c:numCache/c:pt/@idx')==['0','1','2','4','5','6']
    for i,bad in enumerate((q+'换算为另一种单位。',q.replace('4 s与13 s','3 s与13 s'),q.replace('从19到1','从19到2'))):
        d=tmp_path/f'bad-{i}';d.mkdir();rr,pp,ss=fixture(d);pp['ranges']={'x':[1,19,3]}
        res,dst=go(d,rr,ss,bad);assert res['status']!='succeeded' and not dst.exists()
