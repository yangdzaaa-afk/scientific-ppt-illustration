# SPDX-License-Identifier: MIT
"""Two independent raw XY series: an explicitly held state and unconnected observations."""
import csv
import hashlib
import math
import os
import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

HELP=('请按顺序提供两份各含 X/Y 的原始 CSV，X 名及单位相同。第一份须指明后阶梯（新值从该时刻起保持）'
      '或前阶梯（新值保持至该时刻）；第二份只画点不连线。给出共同纵轴名称/单位。原始数据与绘图辅助顶点分开。')
BOUNDARY=('One native XY chart with a genuinely unconnected marker series. Source sheet = supplied rows; '
          'StepVertices = fixed-row formulas, not additional measurements. No endpoint extrapolation or sorting. '
          'Native workbook formula links verified; live PowerPoint/Excel activation and cache refresh not tested.')
RGB=('285C78','AE5C2D')


def requested(text):
    """Consume the complete, affirmative two-source request, not subject words in labels."""
    if not isinstance(text,str) or len(text)>4096 or not re.search('阶梯|阶跃',text):return None
    axis=r'(?:共同)?(?:纵轴|Y轴)(?:标题|名称)?(?:为|是|写为)?\s*(?:“([^”\r\n]{1,96})”|"([^"\r\n]{1,96})")'
    labels=list(re.finditer(axis,text,re.I))
    q=re.sub(axis,'AXIS',text,flags=re.I)  # Do not normalize the actual author-supplied label.
    q=''.join(q.lower().split())
    if not re.search(r'阶梯|阶跃',q) or not re.search(r'(?:把|将|用)?(?:这)?两(?:个|份)csv',q) or not re.search(r'原生|可编辑',q) or not re.search(r'xy图|散点图',q):return None
    if len(labels)!=1:return {'issue':HELP}
    result={};clauses=re.split(r'[，,。.;；：:]+',q.rstrip('。.'))
    for c in clauses:
        if re.fullmatch(r'(?:请)?(?:把|将|用)?(?:这)?两(?:个|份)csv(?:画在|画成|做成|绘制为|放在|放到)(?:同一张|一张)(?:原生可编辑|可编辑原生|原生|可编辑)(?:的)?(?:xy图|xy散点图)(?:中|里)?',c):
            key,value='create',True
        elif m:=re.fullmatch(r'第一份(?:数据)?(?:用|按|画成|画)?(前|后)?(?:阶梯|阶跃)(?:线|图)',c):
            key,value='step',m[1] or ''
        elif c in ('新值从该时刻起保持','新值从记录时刻开始保持','新值保持至该时刻','新值保持到记录时刻'):
            key,value='when','后' if '从' in c else '前'
        elif m:=re.fullmatch(r'(?:第二份|另一份)(?:数据)?(?:只|仅)(?:画|用)(圆点|方点|三角点)(?:不(?:要)?连线|不连接)',c):
            key,value='marker',{'圆点':'circle','方点':'square','三角点':'triangle'}[m[1]]
        elif c in ('各用各的x','各用各自的x','保留各自的x'):key,value='independent',True
        elif c in ('显示原生图例','保留原生图例'):key,value='legend',True
        elif c in ('两条系列同色','两组同色'):key,value='same_color',True
        elif c=='axis':key,value='y_axis',next(s for s in labels[0].groups() if s)
        else:return {'issue':'还有未绑定的操作、条件或否定句；不做部分图。'+HELP}
        if key in result:return {'issue':HELP}
        result[key]=value
    if not {'create','step','marker','y_axis'}<=result.keys() or not(result['step'] or result.get('when')):return {'issue':HELP}
    if result['step'] and 'when' in result and result['step']!=result['when']:return {'issue':'前/后阶梯与给出的保持规则冲突。'+HELP}
    return {'hold':'post' if (result['step'] or result['when'])=='后' else 'pre','marker':result['marker'],
            'y_axis':result['y_axis'],'same_color':bool(result.get('same_color'))}


def vertices(n,hold):
    # Pairs of source row indices, never fabricated X/Y interpolation or extrapolation.
    yield 0,0
    for i in range(1,n):
        yield (i,i-1) if hold=='post' else (i-1,i)
        yield i,i


def read(text,paths,*,with_rows=False):
    from reference_chart_figure import _read_table,_text
    spec=requested(text);paths=list(map(Path,paths))
    if not spec or 'issue' in spec:raise ValueError((spec or {}).get('issue',HELP))
    if len(paths)!=2 or len(set(paths))!=2 or any(p.suffix.lower()!='.csv'for p in paths):raise ValueError(HELP)
    names=[];series=[];hashes=[];seen=[{},{}]
    for i,p in enumerate(paths):
        if p.stat().st_size>2_000_000:raise ValueError('CSV exceeds the native XY input limit')
        raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest()
        head,rows=_read_table({'csv':raw.decode('utf8'),'sha256':digest,'provenance':'provided'},seen=seen,min_rows=2 if i==0 else 1)
        if len(head)!=2 or (i and (head[0]!=names[0] or head[1] in names)):raise ValueError('两份表必须有完全相同的X表头、各自唯一的单个Y系列，不合并/猜选列。')
        if not names:names.append(head[0])
        names.append(head[1]);series.append(rows);hashes.append(digest)
    def unit(label):
        m=re.search(r'(?:\(([^()]*)\)|\[([^\[\]]*)\])\s*$',label)
        return next(v for v in m.groups() if v is not None) if m else None
    units=[unit(k) for k in (*names[1:],_text(spec['y_axis']))]
    if not unit(names[0]) or not all(units) or len(set(units))!=1:
        raise ValueError('X 表头须写明单位，两个Y系列与共同纵轴的括号/方括号单位须相符（无量纲写 [1]）；不静默换算或重标单位。')
    if series[0][-1][0]<=series[0][0][0] or any(b[0]<a[0] for a,b in zip(series[0],series[0][1:])):
        raise ValueError('阶梯状态表的X必须按输入非递减并包含一个非零区间；不排序，保留同X事件顺序。')
    spec.update(mode='independent_held_xy',file=paths[0].name,source_files=[p.name for p in paths],source_sha256=hashes,
                columns=names,source_rows=[len(v)for v in series],display_vertices=2*len(series[0])-1,
                coincident_state_transitions=sum(a[0]==b[0] for a,b in zip(series[0],series[0][1:])),
                interval_rule=('[x_i, x_i+1) holds y_i' if spec['hold']=='post' else '(x_i-1, x_i] holds y_i'))
    return (spec,series) if with_rows else spec


def inspect(text,paths):
    try:return read(text,paths),None
    except (ValueError,TypeError,OSError,UnicodeError,csv.Error) as e:return {},str(e)


def _chart_data(names,step,events,ix):
    from shared_axis_xy import IndependentAxisXY
    from xlsxwriter import Workbook
    class SourceAndVertices(IndependentAxisXY):
        def series_name_ref(self,s):return 'Source!$'+('D' if s.index else 'B')+'$1'
        def x_values_ref(self,s):return ('Source!$C$2:$C$' if s.index else 'StepVertices!$A$2:$A$')+str(len(s)+1)
        def y_values_ref(self,s):return ('Source!$D$2:$D$' if s.index else 'StepVertices!$B$2:$B$')+str(len(s)+1)
        @property
        def xlsx_blob(self):
            buf=BytesIO()
            with Workbook(buf,{'in_memory':True}) as wb:
                raw=wb.add_worksheet('Source');path=wb.add_worksheet('StepVertices')
                for j,(label,points) in enumerate(zip(names[1:],(step,events))):
                    raw.write_string(0,2*j,names[0]);raw.write_string(0,2*j+1,label)
                    for k,row in enumerate(points,1):raw.write_row(k,2*j,row)
                path.write_row(0,0,['Plot X','Plot Y']);path.write_string(0,3,'Display vertices; source observations are on Source.')
                for k,(x,y) in enumerate(ix,1):
                    path.write_formula(k,0,'=Source!A'+str(x+2),None,step[x][0])
                    path.write_formula(k,1,'=Source!B'+str(y+2),None,step[y][1])
                raw.set_column(0,3,25);path.set_column(0,1,18)
            return buf.getvalue()
    return SourceAndVertices(names[0])


def build(text,frozen,dest,expected):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_MARKER_STYLE,XL_LEGEND_POSITION
    from pptx.util import Pt
    from pptx_primitives import Canvas,U
    from shared_axis_xy import longest_cache_first
    from panel_delivery import _chart
    if dest.suffix.lower()!='.pptx' or dest.exists():raise ValueError('Choose a new .pptx destination')
    # The workflow manifest is keyed by path; retain the declared attachment
    # order from the binder, rechecking each file against its original digest.
    ordered=list(frozen)
    info,rows=read(text,ordered,with_rows=True)
    if info!=expected or [frozen[p] for p in ordered]!=info['source_sha256']:raise ValueError('Source series or hold convention changed before execution')
    names=info['columns'];step,points=rows;ix=list(vertices(len(step),info['hold']))
    xy=[[(step[x][0],step[y][1]) for x,y in ix],points]
    panel={'id':'State and observations','kind':'line_symbol','axes':[names[0],info['y_axis']],
           'colors':[RGB[0],RGB[0] if info['same_color'] else RGB[1]]}
    c=Canvas(760,425);shape=_chart(c,panel,names,None,760,425,xy_data=_chart_data(names,step,points,ix),xy_rowsets=xy)
    shape.left=round(9*U);shape.top=round(7*U);shape.width=round(742*U);shape.height=round(410*U)
    ch=shape.chart;line,marks=ch.series
    from pptx.oxml.xmlchemy import OxmlElement
    for series in (line,marks):
        existing=series._element.xpath('./c:smooth')
        smooth=existing[0] if existing else OxmlElement('c:smooth')
        if not existing:series._element.insert_element_before(smooth,'c:extLst')
        smooth.set('val','0')
    line.marker.style=XL_MARKER_STYLE.NONE;line.format.line.width=Pt(1.75)
    marks.format.line.fill.background();marks.marker.style=XL_MARKER_STYLE[info['marker'].upper()];marks.marker.size=7
    ch.legend.position=XL_LEGEND_POSITION.TOP;ch.legend.font.size=Pt(11);ch.legend.include_in_layout=False
    for axis in (ch.category_axis,ch.value_axis):axis.tick_labels.font.size=Pt(10);axis.axis_title.text_frame.paragraphs[0].font.size=Pt(11)
    longest_cache_first(ch,xy)
    dest.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=dest.parent) as td:
        tmp=Path(td)/'chart.pptx';c.save(tmp);verify(tmp,info,rows)
        os.link(tmp,dest)
    return dest,dict(info,boundary=BOUNDARY,alignment='independent X coordinates, source row order; no interpolation',
                     workbook='Source: original values; StepVertices: display-only formulas with cached values')


def verify(deck,info,rows):
    from pptx import Presentation
    from openpyxl import load_workbook
    from reference_chart_figure import _preserve_distinctions
    from pptx.enum.chart import XL_MARKER_STYLE
    p=Presentation(deck)
    if len(p.slides)!=1 or len(p.slides[0].shapes)!=1 or not p.slides[0].shapes[0].has_chart:
        raise ValueError('Expected exactly one editable native chart')
    ch=p.slides[0].shapes[0].chart
    step,events=rows;ix=list(vertices(len(step),info['hold']));expected=[[(step[a][0],step[b][1])for a,b in ix],events]
    def need(ok):
        if not ok:raise ValueError('Saved chart differs from its independent raw data, display vertices, markers or native legend')
    seen=[{},{}]
    def numeric(actual,want,j):
        need(type(actual)in (int,float) and math.isclose(actual,want,rel_tol=2e-14,abs_tol=0))
        _preserve_distinctions(seen[j],actual,want,'Raw or native XY readback')
    blob=ch.part.chart_workbook.xlsx_part.blob;wb=load_workbook(BytesIO(blob));wc=load_workbook(BytesIO(blob),data_only=True)
    try:
        need(ch.has_legend and not ch._chartSpace.xpath('.//c:legendEntry') and wb.sheetnames==wc.sheetnames==['Source','StepVertices'] and len(ch.series)==2)
        raw=wb['Source'];path=wb['StepVertices'];cached=wc['StepVertices']
        need(raw.max_column==4 and raw.max_row==1+max(map(len,rows)) and path.max_row==len(ix)+1)
        for n,(series,points)in enumerate(zip(ch.series,rows)):
            ct='{http://schemas.openxmlformats.org/drawingml/2006/chart}'
            need(series._element.xpath('./c:tx/c:strRef/c:f/text()')==[('Source!$D$1' if n else 'Source!$B$1')]
                 and series.name==info['columns'][n+1] and raw.cell(1,2*n+1).value==info['columns'][0]
                 and raw.cell(1,2*n+2).value==info['columns'][n+1] and series._element.xpath('./c:smooth/@val')==['0'])
            for j in (0,1):
                for k,point in enumerate(points,2):numeric(raw.cell(k,2*n+j+1).value,point[j],j)
                need(all(raw.cell(k,2*n+j+1).value is None for k in range(len(points)+2,raw.max_row+1)))
                parent='c:xVal' if j==0 else 'c:yVal';r=series._element.xpath('./'+parent+'/c:numRef')[0]
                col=('CD' if n else 'AB')[j];sheet='Source' if n else 'StepVertices'
                need(r.findtext(ct+'f')==f'{sheet}!${col}$2:${col}${len(expected[n])+1}')
                pts=r.findall(ct+'numCache/'+ct+'pt')
                need(r.find(ct+'numCache/'+ct+'ptCount').get('val')==str(len(expected[n])) and len(pts)==len(expected[n]))
                for k,(pt,pair) in enumerate(zip(pts,expected[n])):need(int(pt.get('idx'))==k);numeric(float(pt.findtext(ct+'v')),pair[j],j)
        for k,(x,y) in enumerate(ix,2):
            for j,(col,row)in enumerate(zip('AB',(x,y))):
                need(path.cell(k,j+1).value==f'=Source!{col}{row+2}');numeric(cached.cell(k,j+1).value,step[row][j],j)
        need(ch.series[0].marker.style==XL_MARKER_STYLE.NONE and ch.series[1].marker.style==XL_MARKER_STYLE[info['marker'].upper()]
             and bool(ch.series[1]._element.xpath('./c:spPr/a:ln/a:noFill')) and not ch.series[0]._element.xpath('./c:spPr/a:ln/a:noFill'))
    finally:wb.close();wc.close()
