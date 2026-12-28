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
    if (not paths or any(Path(p).name in ('1r','procs','fid','acqus','ser','2rr','proc2s') for p in paths)):
        from bruker_pdata import intent as nmr_intent
        if nmr_intent(request,paths):return 'bruker_processed_1d'
    if '.xdi' in suffix and re.search('ppt|powerpoint',request,re.I):
        from xdi_native_trace import request as xdi_request
        if xdi_request(request):return 'xdi_single_transmission'
    if '.raw' in suffix and re.search(r'powerpoint|ppt',request,re.I) and re.search(r'XRD|diffraction|衍射|Bruker',request,re.I):
        return 'bruker_raw_scan'
    if '.spa' in suffix and re.search(r'powerpoint|\bpptx?\b|ppt',request,re.I):
        return 'spa_primary'
    if ('阶梯' in request or '阶跃' in request) and (not suffix or '.csv' in suffix):
        from held_xy import requested
        if requested(request) is not None:return 'held_xy'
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
    if kind=='independent_native_instrument_pair':
        from native_source_panels import inspect as inspect_pair
        return inspect_pair(request,paths)
    if kind=='xdi_single_transmission':
        from xdi_native_trace import inspect as inspect_xdi
        return inspect_xdi(request,paths)
    if kind=='bruker_processed_1d':
        from bruker_pdata import inspect as inspect_pdata
        return inspect_pdata(request,paths)
    if kind=='bruker_raw_scan':
        from bruker_powder import inspect as inspect_raw
        return inspect_raw(request,paths)
    if kind=='spa_primary':
        from omnic_primary import inspect as inspect_spa
        return inspect_spa(request,paths)
    if kind=='held_xy':
        from held_xy import inspect as inspect_held
        return inspect_held(request,paths)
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
        from reference_chart_figure import _read_table,_log_axes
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
        if not isinstance(c,dict) or set(c)-{'log_axes'}!={'source_sha256','x','series','axes','title','text'}:
            raise ValueError(XY_HELP)
        if (c['source_sha256']!=info['table_sha256'] or c['x']!=head[0] or c['series']!=head[1:]):
            raise ValueError('Reviewed CSV hash or complete shared-X/ordered-Y binding differs')
        if not isinstance(c['axes'],list) or len(c['axes'])!=2:raise ValueError('Supply two reviewed axis titles')
        def label(s,n,empty=False):
            return isinstance(s,str) and (bool(s.strip()) or (empty and s=='')) and len(s)<=n and all(ord(k)>=32 for k in s)
        if (len(head)>5 or not all(label(s,56) for s in [*head,*c['axes'],c['title']]) or not label(c['text'],460,True)):
            raise ValueError('A single readable slide requires 1–4 series, short title/axis labels and <=460 characters of approved copy')
        if 'log_axes' in c:info['log_axes']=_log_axes({'kind':'scatter','log_axes':c['log_axes']},rows)
        info.update(axes=c['axes'],title=c['title'],text=c['text'])
        return info,None
    except (OSError,ValueError,TypeError,RecursionError,csv.Error,StopIteration) as exc:return info,str(exc)

def _reviewed_state(prs, info, *, preparing=False):
    """Bind literal glyph+baseline to its own textbox/axis; retain the generated formatting and chart."""
    from copy import deepcopy
    from lxml import etree
    from native_scripts import A, script_char
    def fail():
        raise ValueError('Reviewed editable copy, owner or formatting changed')
    if len(prs.slides)!=1:fail()
    shapes=list(prs.slides[0].shapes)
    if [s.name for s in shapes]!=['Title','Measured observations']+(['Reviewed copy'] if info['text'] else []):fail()
    if not shapes[1].has_chart:fail()
    slide=deepcopy(prs.slides[0]._element)
    chart=deepcopy(shapes[1].chart._chartSpace)
    texts=slide.xpath('./p:cSld/p:spTree/p:sp/p:txBody')
    literal=[info['title']]+([info['text']] if info['text'] else [])
    if len(texts)!=len(literal):fail()
    plot=chart.chart.plotArea
    ids=[e.get('val') for e in plot.xpath('./c:scatterChart/c:axId')]
    if len(ids)!=2 or len(set(ids))!=2:fail()
    for id_,value in zip(ids,info['axes'],strict=True):
        owners=[axis for axis in plot.xpath('./c:valAx') if axis.xpath('./c:axId/@val')==[id_]]
        rich=owners[0].xpath('./c:title/c:tx/c:rich') if len(owners)==1 else []
        if len(rich)!=1:fail()
        texts.append(rich[0]);literal.append(value)
    def xml(node):
        return etree.tostring(node,method='c14n',exclusive=True)
    styles=[]
    roles=['Title']+(['Reviewed copy'] if info['text'] else [])+['X axis title','Y axis title']
    for body,want,role in zip(texts,literal,roles,strict=True):
        pp=body.findall(A+'p')
        if len(pp)!=1:fail()
        actual=[]; fmt=[]
        for run in list(pp[0]):
            if run.tag in (A+'pPr',A+'endParaRPr'):continue
            if run.tag!=A+'r' or [c.tag for c in run] not in ([A+'t'],[A+'rPr',A+'t']):fail()
            props=run.find(A+'rPr')
            level=int(props.attrib.pop('baseline','0')) if props is not None else 0
            # Only the baseline is normalized. Compare every remaining run property
            # per character, so splitting/merging identical runs is harmless.
            leaf=run.find(A+'t');raw=leaf.text or '';leaf.text=None
            if len(leaf):fail()
            if props is not None and not props.attrib and not len(props):run.remove(props)
            fmt_key=xml(run)
            for ch in raw:
                glyph,shift=script_char(ch) if preparing and not level else (ch,None)
                actual.append((glyph,shift or level));fmt.append(fmt_key)
            pp[0].remove(run)
        if actual!=[(glyph,shift or 0) for glyph,shift in map(script_char,want)]:
            raise ValueError(f'{role}: characters or native sub/superscripts differ from approved text. '
                             'Use approved literal text and Unicode scripts, not inferred or mixed markup.')
        styles.append(fmt)
    # The runs above belonged only to the named objects. No other slide/chart
    # change (extra shape, other axis, new text, move, marker change) is equivalent.
    return styles,hashlib.sha256(xml(slide)).digest(),hashlib.sha256(xml(chart)).digest()


def build(request, frozen, dest, expected):
    if expected.get('mode')=='independent_native_instrument_pair':
        from native_source_panels import build as build_pair
        return build_pair(request,frozen,dest,expected)
    if expected.get('mode')=='xdi_single_transmission':
        from xdi_native_trace import build as build_xdi
        return build_xdi(request,frozen,dest,expected)
    if expected.get('mode')=='bruker_processed_1d':
        from bruker_pdata import build as build_pdata
        return build_pdata(request,frozen,dest,expected)
    if expected.get('mode')=='bruker_raw_pattern':
        from bruker_powder import build as build_raw
        return build_raw(request,frozen,dest,expected)
    if expected.get('mode')=='omnic_primary_spectrum':
        from omnic_primary import build as build_spa
        return build_spa(request,frozen,dest,expected)
    if expected.get('mode')=='independent_held_xy' or '阶梯' in request or '阶跃' in request:
        from held_xy import requested,build as build_held
        if expected.get('mode')=='independent_held_xy' or requested(request) is not None:
            return build_held(request,frozen,dest,expected)
    paths=list(frozen);info,issue=inspect(request,paths,'xy')
    if issue or info!=expected or any(hashlib.sha256(p.read_bytes()).hexdigest()!=digest for p,digest in frozen.items()):
        raise ValueError(issue or 'Native XY inputs changed before build')
    if dest.suffix.lower()!='.pptx':raise ValueError('Supply one new .pptx, not a bundle directory')
    from pptx.enum.chart import XL_MARKER_STYLE
    from pptx_primitives import Canvas,U
    from shared_axis_xy import SharedAxisXY
    from panel_delivery import _chart
    from reference_chart_figure import _read_table,precision_scope,verify_chart_tables,_set_log_axes
    from pptx import Presentation
    from pptx.enum.text import MSO_AUTO_SIZE
    raw=_csv(paths).read_bytes()
    names,rows=_read_table({'csv':raw.decode('utf8'),'sha256':info['table_sha256'],'provenance':'provided'})
    c=Canvas(1200,675,portable=True);c.text('Title',info['title'],40,18,1120,58,size=30,bold=True)
    panel={'id':'Measured observations','kind':'scatter','axes':info['axes'],'workbook_layout':'source_columns'}
    h=405 if info['text'] else 540
    s=_chart(c,panel,names,rows,1080,h,xy_data=SharedAxisXY(names[0]))
    if 'log_axes' in info:
        panel['log_axes']=info['log_axes'];_set_log_axes(s.chart,info['log_axes'])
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
        reviewed=_reviewed_state(c.presentation,info,preparing=True)
        deck=Path(td)/'slide.pptx';c.save(deck)
        verified=verify_chart_tables(deck,[(panel,names,rows)])
        if _reviewed_state(Presentation(deck),info)!=reviewed:
            raise ValueError('Reviewed editable copy, owner or formatting changed')
        os.link(deck,dest)
    return dest,{'mode':'native_xy_slide','source_sha256':info['table_sha256'],'verification':verified,'numeric_precision':precision_scope(),
                 'visual_validation':'not_run','powerpoint_validation':'not_run'}


def build_sampled_line(path,digest,dest,info,rows,*,title,chart_name,mode):
    """Publish one verified native XY line with its instrument receipt, without resampling."""
    from pptx.enum.chart import XL_AXIS_CROSSES, XL_TICK_LABEL_POSITION
    from pptx.util import Pt
    from pptx_primitives import Canvas,U
    from panel_delivery import _chart
    from reference_chart_figure import verify_chart_tables
    from shared_axis_xy import SharedAxisXY
    from native_scripts import normalize_runs
    c=Canvas(960,620,portable=True)
    names=[info['x_label'],info['y_label']]
    p={'kind':'line','axes':names,'id':chart_name,'workbook_layout':'source_columns',
       'reverse_x':info['x_last']<info['x_first']}
    c.text('Title',title,54,19,850,46,size=24)
    sh=_chart(c,p,names,rows,830,503,xy_data=SharedAxisXY(names[0]))
    sh.left=int(55*U);sh.top=int(76*U)
    ch=sh.chart;ch.series[0].format.line.width=Pt(1.6)
    ch.category_axis.minimum_scale=min(info['x_first'],info['x_last'])
    ch.category_axis.maximum_scale=max(info['x_first'],info['x_last'])
    if p['reverse_x']:
        ch.category_axis.reverse_order=True
        ch.value_axis.tick_label_position=XL_TICK_LABEL_POSITION.NEXT_TO_AXIS
        ch.category_axis.crosses=XL_AXIS_CROSSES.MAXIMUM
    for axis in [ch.category_axis,ch.value_axis]:
        normalize_runs(axis.axis_title.text_frame._txBody,braced=True)
    # Persist evidence with the saved chart, not just an ephemeral task log.
    source_receipt={k:v for k,v in info.items() if k!='file'}
    sh._element.xpath('./p:nvGraphicFramePr/p:cNvPr')[0].set('descr',json.dumps(source_receipt,ensure_ascii=False,separators=(',',':')))
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as td:
        tmp=Path(td)/'primary.pptx';c.save(tmp)
        verified=verify_chart_tables(tmp,[(p,names,rows)])
        from workflow_engine import _digest
        if _digest(path)!=digest:raise ValueError('Instrument source changed during native chart generation.')
        os.link(tmp,dest)
    return dest,dict(info,mode=mode,verification=verified,
                     visual_validation='not_run',powerpoint_validation='not_run')
