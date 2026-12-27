# SPDX-License-Identifier: MIT
"""Distinguish source tables from reference pictures; issue only a reviewed numeric XY slide."""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

APPROVE = "Use the reviewed native XY slide plan and its CSV as-is."
ZH_APPROVE = "按审定的原生 XY 单页配置和 CSV 原样生成可编辑 PPT。"
XY_HELP = ("Supply the original numeric CSV plus a reviewed native_xy_slide JSON naming its SHA-256, "
           "shared X and ordered Y headers, axis titles/units, slide title and exact copy-ready text "
           "(or empty text for a chart alone). Then request: "+APPROVE)
EDGE_HELP = ("A directed edge table is not a reference picture or an authored slide. Supply reviewed "
             "Scene IR JSON with named native nodes, directed connections/sites, edge labels, layout "
             "and exact caption. Compile that JSON as-is; do not infer extra edges or performance.")
CHART_HELP = ("Clarify what each supplied column represents, its unit (or confirm it is dimensionless), "
              "and its intended role: sample identifier/category, measured coordinate or response. "
              "Confirm which series and units may share an axis, the intended comparison and any "
              "checked wording before choosing a chart. No XY mapping or result sentence is assumed.")
# Only discard a complete absence statement, never a positive redraw request elsewhere.
_ABSENT_REF = re.compile(r"(?:(?:we|i) (?:have no|do not have (?:a|any)|don['’]t have (?:a|any)) "
                         r"reference (?:image|picture|figure)|(?:there is )?no reference (?:image|picture|figure)"
                         r"(?: (?:was |is )?(?:provided|available|attached))?|(?:没有|未提供|没有提供)参考图(?:片)?)")
def intent(request, paths):
    if request.strip().startswith((APPROVE,ZH_APPROVE)):return 'xy'
    suffix=sorted(Path(p).suffix.lower() for p in paths)
    if suffix not in (['.csv'],['.csv','.json']):return None
    from route_support import unquoted_text
    q=unquoted_text(request).casefold()
    q=';'.join(s for s in re.split(r'[.!?;。！？；]',q) if not _ABSENT_REF.fullmatch(s.strip()))
    if re.search(r'reference (?:image|figure|picture)|screenshot|redraw|reconstruct|参考图|截图|复刻|重绘|\borigin(?:pro)?\b',q):
        return None
    if not re.search(r'powerpoint|\bpptx?\b|\bslide\b|单页|一页|幻灯片',q) or not re.search(r'native|editable|可编辑|原生',q):return None
    if re.search(r'feedback diagram|directed (?:relations|edges|graph)|反馈(?:图|回路)|有向图|边表',q):return 'edges'
    if (re.search(r'\bscatter(?:plot)?\b|\bxy\b|散点图',q)
        or (re.search(r'\bchart\b|图表',q) and re.search(r'quantitative.{0,16}(?:axis|spacing)|spacing.{0,20}quantitative|unequal (?:gaps|spacing)|不等距|定量横轴',q))):
        return 'xy'
    # A request for a chart from a table is not evidence of a quantitative X.
    if (suffix==['.csv'] and re.search(r'\bchart\b|图表',q)
            and re.search(r'\b(?:table|csv|columns?)\b|表格|数据表|原始表|这[张份]表|附表|列名',q)):
        return 'chart'
    return None

def _no_write(request):
    from route_support import unquoted_text
    return re.search(r"read[- ]only|inspect only|only (?:inspect|check|review)|只读|仅检查|只检查|不(?:要|需)?(?:创建|生成|输出|绘制)|(?:do not|don.t|never)\s+(?:create|generate|make|draw|write|produce|build)", unquoted_text(request), re.I)

def _csv(paths):
    return next(Path(p) for p in paths if Path(p).suffix.lower()=='.csv')

def inspect(request, paths, kind):
    """Return an observed schema and actionable missing inputs. No layout or prose inference."""
    suffix=sorted(Path(p).suffix.lower() for p in paths)
    if suffix not in (['.csv'],['.csv','.json']):return {},XY_HELP
    raw=_csv(paths);info={'file':raw.name}
    try:
        if raw.stat().st_size>2_000_000:raise ValueError('CSV exceeds the native slide input limit')
        data=raw.read_bytes()
        from io import StringIO
        head=next(csv.reader(StringIO(data.decode('utf-8-sig'),newline=''),strict=True),[])
        if not 2<=len(head)<=25 or any(len(s)>128 or not s.strip() for s in head) or len(set(head))!=len(head):
            raise ValueError('Supply distinct, nonempty original column headers')
        info.update(headers=head,table_sha256=hashlib.sha256(data).hexdigest())
        if _no_write(request):return info,'Read-only or negated generation: no slide will be written.'
        if kind in ('chart','edges'):
            if kind=='edges' and head!=['from','to','meaning']:
                return info,'Identify the source node, destination node and relation label columns. '+EDGE_HELP
            rows=csv.reader(StringIO(data.decode('utf-8-sig'),newline=''),strict=True);next(rows)
            count=0
            for row in rows:
                count+=1
                if count>10_000 or len(row)!=len(head) or (kind=='edges' and not all(c.strip() for c in row)):
                    raise ValueError('Provide a bounded rectangular table; directed edges need named endpoints and labels')
            info['rows']=count
            if not count:raise ValueError('The supplied table has headers but no observed rows')
            if kind=='chart':
                return info,'Observed columns: '+', '.join(head)+'. '+CHART_HELP
            info.update(source_fields=['from','to','meaning'])
            return info,EDGE_HELP
        from reference_chart_figure import _read_table
        _,rows=_read_table({'csv':data.decode('utf8'),'sha256':info['table_sha256'],'provenance':'provided'})
        info['rows']=len(rows)
        if request.strip() not in (APPROVE,ZH_APPROVE) or len(paths)!=2:return info,XY_HELP
        spec=next(Path(p) for p in paths if Path(p).suffix.lower()=='.json')
        if spec.stat().st_size>16_384:raise ValueError('Chart plan too large')
        def distinct(items):
            if len(dict(items))!=len(items):raise ValueError('Duplicate field in reviewed native XY plan')
            return dict(items)
        obj=json.loads(spec.read_text('utf-8-sig'),object_pairs_hook=distinct)
        if not isinstance(obj,dict) or set(obj)!={'native_xy_slide'}:raise ValueError(XY_HELP)
        c=obj['native_xy_slide']
        if not isinstance(c,dict) or set(c)!={'source_sha256','x','series','axes','title','text'}:
            raise ValueError(XY_HELP)
        if (c['source_sha256']!=info['table_sha256'] or c['x']!=head[0] or c['series']!=head[1:]):
            raise ValueError('Reviewed CSV hash or complete shared-X/ordered-Y binding differs')
        if not isinstance(c['axes'],list) or len(c['axes'])!=2:raise ValueError('Supply two reviewed axis titles')
        def label(s,n,empty=False):
            return isinstance(s,str) and (bool(s.strip()) or (empty and s=='')) and len(s)<=n and all(ord(k)>=32 for k in s)
        if (len(head)>5 or not all(label(s,56) for s in [*head,*c['axes'],c['title']]) or not label(c['text'],460,True)):
            raise ValueError('A single readable slide requires 1–4 series, short title/axis labels and <=460 characters of approved copy')
        info.update(axes=c['axes'],title=c['title'],text=c['text'])
        return info,None
    except (OSError,ValueError,TypeError,RecursionError,csv.Error,StopIteration) as exc:return info,str(exc)

def build(request, frozen, dest, expected):
    paths=list(frozen);info,issue=inspect(request,paths,'xy')
    if issue or info!=expected or any(hashlib.sha256(p.read_bytes()).hexdigest()!=digest for p,digest in frozen.items()):
        raise ValueError(issue or 'Native XY inputs changed before build')
    if dest.suffix.lower()!='.pptx':raise ValueError('Supply one new .pptx, not a bundle directory')
    import numpy as np
    from pptx.enum.chart import XL_MARKER_STYLE
    from pptx_primitives import Canvas,U
    from shared_axis_xy import SharedAxisXY
    from panel_delivery import _chart
    from reference_chart_figure import _read_table,verify_chart_tables
    from pptx import Presentation
    from pptx.enum.text import MSO_AUTO_SIZE
    raw=_csv(paths).read_bytes()
    names,rows=_read_table({'csv':raw.decode('utf8'),'sha256':info['table_sha256'],'provenance':'provided'})
    c=Canvas(1200,675,portable=True);c.text('Title',info['title'],40,18,1120,58,size=30,bold=True)
    panel={'id':'Measured observations','kind':'scatter','axes':info['axes'],'workbook_layout':'source_columns'}
    h=405 if info['text'] else 540
    s=_chart(c,panel,names,np.array(rows),1080,h,xy_data=SharedAxisXY(names[0]))
    s.left=int(60*U);s.top=int(86*U)
    styles=(XL_MARKER_STYLE.CIRCLE,XL_MARKER_STYLE.SQUARE,XL_MARKER_STYLE.DIAMOND,XL_MARKER_STYLE.TRIANGLE)
    for i,series in enumerate(s.chart.series):
        series.marker.style=styles[i];series.marker.size=6+i*3
        if i:series.marker.format.fill.background()
    if info['text']:
        box=c.text('Reviewed copy',info['text'],40,499,1120,153,size=17)
        box.text_frame.word_wrap=True;box.text_frame.auto_size=MSO_AUTO_SIZE.NONE
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as td:
        deck=Path(td)/'slide.pptx';c.save(deck)
        verified=verify_chart_tables(deck,[(panel,names,rows)])
        text=[s.text for s in Presentation(deck).slides[0].shapes if s.has_text_frame]
        if info['title'] not in text or (info['text'] and info['text'] not in text):
            raise ValueError('Reviewed editable copy changed')
        os.link(deck,dest)
    return dest,{'mode':'native_xy_slide','source_sha256':info['table_sha256'],'verification':verified,
                 'visual_validation':'not_run','powerpoint_validation':'not_run'}
