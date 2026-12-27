# SPDX-License-Identifier: MIT
"""Bind one native XY series on one saved panel; no data edits, reconstruction or shared-key claims."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

HELP='请指定已有 PPT 页、目标图（如“下面放大图”或确切图名）、引号中的唯一曲线名称和一个 #RRGGBB；其他面板不改。'
BOUNDARY='One existing native XY line, not group/Origin/marker/data editing; its own native legend follows the series. No host or visual approval.'
_QUOTE=r'(?:“([^“”"\r\n]{1,128})”|"([^“”"\r\n]{1,128})")'
def requested(text):
    if not isinstance(text,str) or len(text)>2048:return None
    from route_support import unquoted_text
    raw=unquoted_text(text)
    if re.search(r'共享|共用|所有面板|全部面板|Origin',raw,re.I):return None
    if not (re.search(r'曲线|系列|图线',raw) or ('线条颜色' in raw and re.search(r'面板|图表|放大图',raw))) or not re.search(r'改成|改为|设为|换成|改色',raw) or not re.search(r'颜色|改色|#[0-9a-fA-F]{6}',raw):return None
    s=text.strip().rstrip('。.');m=re.fullmatch(r'(?:请)?(?:只)?(?:把|将)?(?:第([1-9][0-9]{0,3})页(?:的)?)?\s*(.*)',s)
    if not m:return {'issue':HELP}
    page=int(m[1]) if m[1] else None;s=m[2]
    panel=None;pid=None
    pos=re.match(r'(上|下)(?:方|面)(?:的)?(?:放大图|主图|面板|图表|图)\s*(?:中|里|内|的)?\s*',s)
    named=(re.match(_QUOTE+r'\s*(?:图表|面板)(?:中|里|内|的)?\s*',s)
           or re.match(r'(?:图表|面板)\s*'+_QUOTE+r'(?:中|里|内|的)?\s*',s))
    if pos:panel='lower' if pos[1]=='下' else 'upper';s=s[pos.end():]
    elif named:panel='named';pid=named[1] or named[2];s=s[named.end():]
    pattern=(r'(?:名为|系列|曲线)?\s*'+_QUOTE+r'\s*(?:的)?(?:系列|曲线|图线)?(?:的)?(?:线条颜色|线色|颜色)?'
             r'\s*(?:改成|改为|设为|换成)\s*#([0-9A-Fa-f]{6})'
             r'(?:[。；;，,]\s*(?:其余不动|其他不动|其余保持不变|上面的原图不动|其余曲线和原始数据不动))?')
    hit=re.fullmatch(pattern,s)
    if not hit:
        ordinal=re.fullmatch(r'第([1-9][0-9]?)条曲线(?:的颜色)?(?:改成|改为|设为|换成)\s*#[0-9A-Fa-f]{6}(?:[。；;，,]\s*(?:上面的原图不动|其他不动|其余不动))?',s)
        if pos and ordinal:return {'page':page,'panel':panel,'name':None,'series':None,'rgb':'','confirm_ordinal':int(ordinal[1])}
        return {'issue':HELP}

    return {'page':page,'panel':panel,'name':pid,'series':hit[1] or hit[2],'rgb':hit[3].upper()}

def inspect(raw,edit,apply=False):
    from pptx import Presentation
    from openpyxl import load_workbook
    from openpyxl.utils.cell import column_index_from_string
    from shared_chart_series_edit import _series,_one
    from edit_native import _patch_input
    keys={'page','panel','name','series','rgb'}
    ordinal=edit.get('confirm_ordinal') if isinstance(edit,dict) else None
    if (not isinstance(edit,dict) or set(edit)!=(keys|({'confirm_ordinal'} if ordinal else set())) or ordinal and (apply or type(ordinal)!=int or not 1<=ordinal<=99) or edit['panel'] not in (None,'upper','lower','named')
        or edit['page'] is not None and (type(edit['page'])!=int or edit['page']<1)
        or not ordinal and not isinstance(edit['series'],str) or not isinstance(edit['rgb'],str)):
        raise ValueError(HELP)
    if len(raw)>64*1024**2:raise ValueError('Chart deck exceeds this scoped edit budget')
    with ZipFile(BytesIO(raw)) as zip_:
        if len(zip_.infolist())>1600 or sum(m.file_size for m in zip_.infolist())>192*1024**2:raise ValueError('Chart package exceeds inspection budget')
    _patch_input(raw,[{'slide':edit.get('page') or 1}])
    deck=Presentation(BytesIO(raw));page=edit.get('page')
    if page is None and len(deck.slides)!=1:raise ValueError('请指定页码：此演示文稿不止一页。')
    page=page or 1
    if not 1<=page<=len(deck.slides):raise ValueError('页码不在当前PPT内。')
    slide=deck.slides[page-1]
    if (slide._element.get('show','1') not in ('1','true') or slide._element.xpath('p:timing')
        or slide._element.findall('.//{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')):raise ValueError('Hidden, animated or alternate chart contents require review')
    shapes=list(slide.shapes);frames=[s for s in shapes if s.has_chart]
    ids=slide._element.xpath('.//p:cNvPr/@id')
    if len(set(ids))!=len(ids):raise ValueError('Ambiguous shape identifiers in this slide')
    if not frames or len(frames)!=len(slide._element.xpath('.//c:chart')):raise ValueError('需要可见顶层 PowerPoint 原生图表，不处理图片、OLE 或组内图表。')
    if any(re.match(r'legend \d+ (sample|label)',s.name,re.I) for s in shapes):raise ValueError('Detached/shared legend detected. Choose its separate saved-group workflow; no single-panel edit.')
    for f in frames:
        el=f._element
        if (el.xpath('p:nvGraphicFramePr/p:nvPr/p:ph|.//a:hlinkClick|.//a:hlinkMouseOver')
              or el.xpath('p:nvGraphicFramePr/p:cNvPr')[0].get('hidden','0') not in ('0','false')
              or any(v not in ('0','false') for v in el.xpath('.//a:graphicFrameLocks/@noSelect'))
              or any(el.xpath('p:xfrm')[0].get(v,'0') not in ('0','false') for v in ('rot','flipH','flipV'))):raise ValueError('Hidden, locked, transformed or placeholder chart frame')
    def on_canvas(f):
        return (min(f.width,f.height)>0 and f.left>=0 and f.top>=0 and
                f.left+f.width<=deck.slide_width and f.top+f.height<=deck.slide_height)
    mode=edit['panel'];names=', '.join(f.name for f in frames)
    if mode=='named':
        hits=[f for f in frames if f.name==edit['name'] or (f.chart.has_title and f.chart.chart_title.has_text_frame and f.chart.chart_title.text_frame.text==edit['name'])]
        if len(hits)!=1:raise ValueError('图名不能唯一定位。当前图：'+names)
        f=hits[0]
    elif mode in ('lower','upper'):
        ordered=sorted(frames,key=lambda s:s.top)
        if (len(ordered)!=2 or ordered[0].top+ordered[0].height>ordered[1].top
            or max(f.left for f in ordered)>=min(f.left+f.width for f in ordered)
            or not all(map(on_canvas,ordered))):
            raise ValueError('当前页并非两个上下分离的图；请指明确切图名：'+names)
        f=ordered[mode=='lower']
    elif len(frames)==1:f=frames[0]
    else:raise ValueError('请先选面板（名称或上/下图）：'+names)
    if not on_canvas(f):raise ValueError("Selected chart is clipped or outside the visible slide")
    chart=f.chart;cp=chart.part
    # One relationship can be reused by two frames; check real uses, including nested ones.
    owner=sum(1 for sl in deck.slides for elt in sl._element.xpath('.//c:chart') if sl.part.related_part(elt.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')) is cp)
    rel_owners=sum(1 for rel in deck.part.package.iter_rels() if not rel.is_external and rel.reltype.endswith('/chart') and rel.target_part is cp)
    if (owner!=1 or rel_owners!=1 or cp._element.xpath('.//c:pivotSource|.//c:protection|.//c:userShapes|.//c:extLst')
            or len(chart.plots)!=1 or chart.plots[0]._element.tag.rsplit('}',1)[-1]!='scatterChart'):raise ValueError('Not a uniquely owned ordinary native XY chart')
    if len(frames)>1 and not chart.has_legend:raise ValueError('No local native legend on this multi-panel chart; shared-key scope cannot be excluded')
    sers=list(chart.series);labels=[s.name for s in sers]
    if not 1<=len(sers)<=48 or not all(isinstance(v,str) and 0<len(v)<=128 for v in labels) or len(set(labels))!=len(labels) or (not ordinal and edit['series'] not in labels):raise ValueError('需要面板中唯一的确切曲线名称：'+', '.join(str(v) for v in labels[:48]))
    wb=cp.chart_workbook.xlsx_part
    if wb is None:raise ValueError('Native series name must be corroborated by its internal data workbook')
    with ZipFile(BytesIO(wb.blob)) as z:
        if len(z.infolist())>128 or sum(m.file_size for m in z.infolist())>96*1024**2:raise ValueError('Chart workbook exceeds inspection budget')
    book=load_workbook(BytesIO(wb.blob),read_only=True,data_only=False)
    try:
        # Generic native XY workbooks may stack the next series below the first.
        headers={}
        for s,label in zip(sers,labels):
            cache='c:tx/c:strRef/c:strCache/'
            if (_one(s._element,cache+'c:ptCount').get('val')!='1' or _one(s._element,cache+'c:pt').get('idx')!='0'
                    or _one(s._element,cache+'c:pt/c:v').text!=label):raise ValueError('Ambiguous cached series label')
            form=_one(s._element,'c:tx/c:strRef/c:f').text or ''
            m=re.fullmatch(r"(?:'([^']+)'|([^'!]+))!\$?([A-Z]{1,2})\$?([1-9][0-9]{0,5})",form)
            if not m or (m[1] or m[2]) not in book.sheetnames:raise ValueError('Need a local literal series-name cell')
            sheet=m[1] or m[2];row,col=int(m[4]),column_index_from_string(m[3]);cells=headers.setdefault(sheet,{})
            if row>100100 or col>64 or (row,col) in cells:raise ValueError('Ambiguous or out-of-scope series-name cells')
            cells[row,col]=label
        # Stream each sheet only once. Never trust the chart's cached name alone.
        if sum(max(p[0] for p in cells)*max(p[1] for p in cells) for cells in headers.values())>6500000:raise ValueError('Series headers exceed inspection budget')
        for sheet,cells in headers.items():
            ws=book[sheet];end=max(r for r,c in cells);right=max(c for r,c in cells)
            if ws.sheet_state!='visible':raise ValueError('Hidden series-name sheet')
            for r,values in enumerate(ws.iter_rows(max_row=end,max_col=right),1):
                for c,cell in enumerate(values,1):
                    if (r,c) in cells and (cell.data_type not in ('s','inlineStr') or cell.value!=cells.pop((r,c))):raise ValueError('Workbook header and saved chart legend disagree')
            if cells:raise ValueError('Missing series-name cell')
    finally:book.close()
    if ordinal:
        if ordinal>len(labels):raise ValueError('该图没有这个序号；可选：'+', '.join(labels))
        raise ValueError(f'所选图 {f.name} 的原生系列顺序中第 {ordinal} 条名称为“{labels[ordinal-1]}”。请按这个确切名称确认，未修改。')
    idx=labels.index(edit['series']);(before,dash),nodes=_series(sers[idx],'line');new=edit['rgb']
    if not re.fullmatch('[A-F0-9]{6}',new) or new==before:raise ValueError('Supply a different explicit RGB')
    if apply:nodes[0].set('val',new)
    part=str(cp.partname).lstrip('/')
    return {'slide':page,'shape_id':f.shape_id,'name':f.name,'series':labels[idx],'series_number':idx+1,
            'before_rgb':before,'after_rgb':new,'native_dash':dash,'changed_part':part},(cp.blob if apply else None)

def bind(source,edit):
    if Path(source).stat().st_size>64*1024**2:raise ValueError('Chart deck exceeds this scoped edit budget')
    raw=Path(source).read_bytes();r,_=inspect(raw,edit)
    return {**r,'source_sha256':sha256(raw).hexdigest(),'operations':[{'slide':r['slide'],'chart_line_rgb':edit}]}
