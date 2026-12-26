# SPDX-License-Identifier: MIT
"""Import a self-contained, plain native chart + its own editable workbook.

Copy the selected chart tree, never an entire donor deck or unrelated slides.
Reject unknown relationships rather than flattening or losing chart data.
"""
from io import BytesIO
import re
from zipfile import ZipFile
from lxml import etree as E

C='{http://schemas.openxmlformats.org/drawingml/2006/chart}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
SS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
XLSX='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def is_chart_frame(frame):
    blocks=list(frame.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}graphicData'))
    return len(blocks)==1 and blocks[0].get('uri')==C[1:-1] and len(blocks[0])==1 and blocks[0][0].tag==C+'chart'


def _xml(data):
    return E.fromstring(data,parser=E.XMLParser(resolve_entities=False,no_network=True))


def _check_workbook(blob,formulas):
    """Bound active/linked content and unexpected hidden workbook payloads."""
    if len(blob)>32*1024**2:raise ValueError('Embedded chart workbook exceeds 32 MiB')
    with ZipFile(BytesIO(blob)) as z:
        info=z.infolist()
        if len(info)>1500 or sum(i.file_size for i in info)>96*1024**2:raise ValueError('Chart workbook exceeds inspection budget')
        names=z.namelist()
        if len(set(names))!=len(names) or any(i.flag_bits&1 for i in info):raise ValueError('Cannot copy encrypted or ambiguous chart workbook')
        # Only the ordinary single-worksheet XLSX data package is within this
        # import boundary. Do not silently carry hidden tabs, custom objects,
        # comments, external links, macros, drawings, formulas or connections.
        allowed=re.compile(r'^(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:core|app)\.xml|xl/(?:_rels/workbook\.xml\.rels|workbook\.xml|styles\.xml|sharedStrings\.xml|theme/theme\d+\.xml|worksheets/sheet\d+\.xml))$')
        if any(not allowed.fullmatch(n) for n in names):raise ValueError('Expected a plain single-sheet chart workbook without additional/active parts')
        wb=_xml(z.read('xl/workbook.xml'));sheets=wb.findall(SS+'sheets/'+SS+'sheet')
        if len(sheets)!=1 or sheets[0].get('state','visible')!='visible' or len(wb.findall(SS+'definedNames/'+SS+'definedName')):
            raise ValueError('Cannot silently import hidden/additional worksheets or defined names')
        sheetnames=[n for n in names if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)]
        if len(sheetnames)!=1:raise ValueError('Expected one visible chart worksheet')
        data=_xml(z.read(sheetnames[0]))
        if (data.find('.//'+SS+'f') is not None or any(v.get('hidden') not in (None,'0','false')
            for tag in ('row','col') for v in data.iter(SS+tag))):
            raise ValueError('Chart workbook contains formulas or hidden rows/columns; supply a self-contained visible data sheet')
        # Imported data must be the chart's source range(s), not an entire
        # unrelated worksheet hidden inside a presentation attachment.
        from openpyxl.utils.cell import range_boundaries,coordinate_to_tuple
        refs=[];sheet=sheets[0].get('name')
        for expr in formulas:
            if not isinstance(expr,str) or '!' not in expr:raise ValueError('Native chart requires direct worksheet ranges')
            ws,addr=expr.rsplit('!',1)
            ws=ws[1:-1].replace("''", "'") if ws.startswith("'") and ws.endswith("'") else ws
            if (ws!=sheet or not re.fullmatch(r'\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6}(?::\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6})?',addr)):
                raise ValueError('Named/external/multiple-sheet chart ranges need explicit review')
            refs.append(range_boundaries(addr.replace('$','')))
        if not 1<=len(refs)<=1024:raise ValueError('Chart workbook must have bounded directly referenced ranges')
        used_strings=set()
        for cell in data.iter(SS+'c'):
            if cell.find(SS+'v') is None and cell.find(SS+'is') is None:continue
            row,col=coordinate_to_tuple(cell.get('r',''))
            if not any(c1<=col<=c2 and (r1<=row<=r2 or (row==1 and r1==2)) for c1,r1,c2,r2 in refs):
                raise ValueError('Embedded chart workbook contains unplotted non-header cells; provide a chart-only copy before assembly')
            if cell.get('t')=='s':used_strings.add(int(cell.findtext(SS+'v')))
        if 'xl/sharedStrings.xml' in names:
            ss=_xml(z.read('xl/sharedStrings.xml')).findall(SS+'si')
            if used_strings!=set(range(len(ss))):raise ValueError('Embedded workbook contains unused or invalid shared strings')
        for n in names:
            if n.endswith('.rels') and any(v.get('TargetMode')=='External' for v in _xml(z.read(n))):
                raise ValueError('External workbook relationships cannot be imported')


def scale_explicit_paint(root, scale):
    """Scale only authored absolute lengths, never worksheet/chart values or relative positions."""
    from math import isfinite
    if not isfinite(scale) or scale<=0:raise ValueError('Invalid physical scaling of a native chart')
    if abs(scale-1)<1e-10:return {}
    a='{http://schemas.openxmlformats.org/drawingml/2006/main}';counts={}
    def change(node,attr,key,lo,hi):
        old=node.get(attr)
        if old is None:return
        if not re.fullmatch('[0-9]+',old):raise ValueError('Invalid native chart '+key)
        val=round(int(old)*scale)
        if not lo<=val<=hi:raise ValueError('Scaled chart '+key+' outside native display limits; enlarge panel or review explicitly')
        node.set(attr,str(val));counts[key]=counts.get(key,0)+1
    for el in root.iter():
        if el.tag in (a+'rPr',a+'defRPr',a+'endParaRPr'):change(el,'sz','font_size',100,400000)
        elif el.tag==a+'ln':change(el,'w','line_width',0,20116800)
        elif el.tag==C+'size' and el.getparent().tag==C+'marker':change(el,'val','marker_size',2,72)
    return counts


def copy_chart(source, slide, *, physical_scale=1.):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part
    from pptx.parts.chart import ChartPart

    if source.content_type!='application/vnd.openxmlformats-officedocument.drawingml.chart+xml':
        raise ValueError('Unsupported native chart part')
    chart=ChartPart.load(slide.part.package.next_partname('/ppt/charts/chart%d.xml'),source.content_type,
                         slide.part.package,source.blob)
    rels=list(source.rels.values());extern=chart._element.findall(C+'externalData')
    data=[r for r in rels if r.reltype==RT.PACKAGE]
    # MS-ODRAWXML chart and colour styles are optional, ordinary XML parts.
    # Their contents must remain intact, including scheme-colour references.
    styles={'http://schemas.microsoft.com/office/2011/relationships/chartStyle':('application/vnd.ms-office.chartstyle+xml','chartStyle','style'),
            RT.CHART_COLOR_STYLE:('application/vnd.ms-office.chartcolorstyle+xml','colorStyle','colors')}
    if (len(data)!=1 or len(extern)!=1 or any(r.is_external for r in rels)
            or extern[0].get(R+'id')!=data[0].rId or any(r.reltype not in {RT.PACKAGE,*styles} for r in rels)
            or len({r.reltype for r in rels})!=len(rels)):
        raise ValueError('Native chart import requires one internal editable XLSX and optional self-contained chart styles; linked/cached-only/other chart resources are not supported')
    original=data[0].target_part
    if original.content_type!=XLSX or len(original.rels):
        raise ValueError('Expected an independent ordinary XLSX chart workbook')
    ids={r.rId for r in rels}
    if any(v not in ids for el in chart._element.iter() for k,v in el.attrib.items() if k.startswith(R)):
        raise ValueError('Unresolved chart relationship')
    _check_workbook(original.blob,[f.text for f in chart._element.iter(C+'f')])
    pkg=slide.part.package
    book=Part(pkg.next_partname('/ppt/embeddings/figure-data%d.xlsx'),XLSX,pkg,original.blob)
    remap={data[0].rId:chart.relate_to(book,RT.PACKAGE)}
    for rel in rels:
        if rel is data[0]:continue
        ct,tag,stem=styles[rel.reltype];source_style=rel.target_part
        if (len(source_style.rels) or source_style.content_type!=ct or len(source_style.blob)>4*1024**2):
            raise ValueError('Expected a self-contained native chart style part')
        root=_xml(source_style.blob)
        if root.tag!='{http://schemas.microsoft.com/office/drawing/2012/chartStyle}'+tag or any(
                k.startswith(R) for child in root.iter() for k in child.attrib):
            raise ValueError('Native chart style contains an unresolved relationship or incorrect root')
        cloned=Part(pkg.next_partname('/ppt/charts/'+stem+'%d.xml'),ct,pkg,source_style.blob)
        remap[rel.rId]=chart.relate_to(cloned,rel.reltype)
    for el in chart._element.iter():
        for k,v in list(el.attrib.items()):
            if k.startswith(R):el.set(k,remap[v])
    scale_explicit_paint(chart._element,physical_scale)
    return chart


def _theme_info(slide):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    p='{http://schemas.openxmlformats.org/presentationml/2006/main}'
    a='{http://schemas.openxmlformats.org/drawingml/2006/main}'
    master=slide.slide_layout.slide_master;part=master.part.part_related_by(RT.THEME)
    if len(part.rels) or len(part.blob)>3*1024**2 or any(
            r.reltype.endswith('/themeOverride') for owner in (slide,slide.slide_layout,master) for r in owner.part.rels.values()):
        raise ValueError('Native panels with dependent or overridden themes need a reviewed explicit theme')
    mapping=dict(master._element.find(p+'clrMap').attrib)
    for owner in (slide.slide_layout,slide):
        override=owner._element.find(p+'clrMapOvr/'+a+'overrideClrMapping')
        if override is not None:mapping=dict(override.attrib)
    return part,mapping


def same_theme(original,slide):
    left,lc=_theme_info(original);right,rc=_theme_info(slide)
    return left.blob==right.blob and lc==rc


def share_figure_theme(new_deck,donors):
    """Adopt one verified common local theme, not donor masters, notes or slides."""
    return share_selected_themes(new_deck,(d.slides[0] for d in donors))

def share_selected_themes(new_deck,slides):
    from pptx.opc.package import Part
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    themes=[_theme_info(s) for s in slides]
    part,mapping=themes[0]
    if any(t.blob!=part.blob or m!=mapping for t,m in themes[1:]):
        raise ValueError('Native panel sources use different themes or colour maps. Use one matching theme; do not silently recolour series')
    root=_xml(part.blob)
    if root.tag!='{http://schemas.openxmlformats.org/drawingml/2006/main}theme' or any(
            k.startswith(R) for child in root.iter() for k in child.attrib):
        raise ValueError('Cannot import a theme with external or dependent resource references')
    target=new_deck.slide_master.part.part_related_by(RT.THEME)
    if type(target) is not Part:raise ValueError('Unsupported destination theme for native grid')
    target._blob=part.blob
    target_map=new_deck.slide_master._element.find('{http://schemas.openxmlformats.org/presentationml/2006/main}clrMap')
    target_map.attrib.clear();target_map.attrib.update(mapping)
