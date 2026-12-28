# SPDX-License-Identifier: MIT
"""Keep an ordinary slide table editable in a native grid without importing donor styles."""
from math import isfinite
from hashlib import sha256
from lxml import etree as ET
from origin_package import A, P, R

TABLE = 'http://schemas.openxmlformats.org/drawingml/2006/table'

def is_table_frame(frame):
    data=frame.find(A+'graphic/'+A+'graphicData')
    return data is not None and data.get('uri')==TABLE

def digest(tbl):
    return sha256(ET.tostring(tbl,method='c14n',exclusive=True)).hexdigest()

def _unsupported(reason):
    raise ValueError('Native table panel: '+reason)

def _style_registry(slide):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    rs=[r for r in slide.part.package.presentation_part.rels.values() if r.reltype==RT.TABLE_STYLES]
    if len(rs)!=1 or rs[0].is_external: _unsupported('expected one internal table-style registry')
    part=rs[0].target_part
    if len(part.rels) or len(part.blob)>4096 or part.content_type!='application/vnd.openxmlformats-officedocument.presentationml.tableStyles+xml':
        _unsupported('custom or dependent table styles are not imported')
    root=ET.fromstring(part.blob,parser=ET.XMLParser(resolve_entities=False,no_network=True))
    if root.tag!=A+'tblStyleLst' or len(root) or set(root.attrib)!={'def'}:
        _unsupported('expected the same built-in default table style; custom styles are not imported')
    return root.get('def')

def require_chart_paint(frame, source_slide):
    # A host-default chart can render perfectly in the source and lose its
    # entire plot at panel size. Without an authored base font or with a
    # separate chart-style part, do not guess the host's appearance.
    from native_panel_charts import C
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    rid=frame.find(A+'graphic/'+A+'graphicData/'+C+'chart').get(R+'id')
    chart=source_slide.part.related_part(rid)
    default=chart._element.find(C+'txPr/'+A+'p/'+A+'pPr/'+A+'defRPr')
    if default is None or not default.get('sz') or any(r.reltype!=RT.PACKAGE for r in chart.rels.values()):
        _unsupported('the accompanying chart needs an explicit base font and a plain local chart style before resizing')

def prepare(frame, original, slide, scale):
    """Validate before rebinding; scale explicit dimensions; keep built-in paint native."""
    from native_panel_charts import same_theme
    if not isfinite(scale) or scale<=0: _unsupported('invalid physical scale')
    if not same_theme(original,slide): _unsupported('table requires the same local theme and effective colour map')
    style=_style_registry(original)
    if not style or _style_registry(slide)!=style: _unsupported('different source and target table styles')
    # Only plain, directly editable text in a rectangular top-level table. No
    # unknown extension or relationship may enter through the chart/OLE copier.
    permitted={P+t for t in ('graphicFrame','nvGraphicFramePr','cNvPr','cNvGraphicFramePr','nvPr','xfrm')}|{A+t for t in (
        'graphicFrameLocks','off','ext','graphic','graphicData','tbl','tblPr','tableStyleId','tblGrid','gridCol','tr','tc','txBody','bodyPr','lstStyle','p','pPr','defRPr','r','rPr','t','endParaRPr','latin','ea','cs','tcPr','solidFill','srgbClr','schemeClr','noFill','lnL','lnR','lnT','lnB')}
    data=frame.find(A+'graphic/'+A+'graphicData');xf=frame.find(P+'xfrm')
    if (len(data)!=1 or data[0].tag!=A+'tbl' or xf is None or xf.attrib or
        any(e.tag not in permitted or any(k.startswith('{') for k in e.attrib if k!='{http://www.w3.org/XML/1998/namespace}space') for e in frame.iter())):
        _unsupported('linked, transformed, extended or non-text table content is not supported')
    if ([e.tag for e in frame]!=[P+'nvGraphicFramePr',P+'xfrm',A+'graphic'] or
        len(frame.find(A+'graphic'))!=1 or len(xf)!=2 or xf[0].tag!=A+'off' or xf[1].tag!=A+'ext'):
        _unsupported('ambiguous native frame or graphic contents')
    tbl=data[0];source_digest=digest(tbl);props=tbl.find(A+'tblPr');grid=tbl.find(A+'tblGrid');rows=tbl.findall(A+'tr')
    if props is None or props.findtext(A+'tableStyleId')!=style or len(props)!=1 or grid is None or not len(grid) or not rows or list(tbl)!=[props,grid,*rows]:
        _unsupported('expected an explicit built-in default style and rectangular grid')
    # A table has independent frame, rows and columns. Endpoint rounding keeps
    # adjacent cells aligned and makes their totals equal the new frame extents.
    def dimensions(items,attr,frame_extent):
        old=[int(n.get(attr)) for n in items]
        if any(v<=0 for v in old) or sum(old)!=int(frame_extent):
            _unsupported('grid dimensions must match the frame; merged/overflow tables need author review')
        a=b=0
        for n,v in zip(items,old):
            a+=v;end=round(a*scale)
            if end==b: _unsupported('a cell is below the native coordinate resolution')
            n.set(attr,str(end-b));b=end
    ext=xf.find(A+'ext')
    if ext is None or any(c.tag!=A+'gridCol' for c in grid): _unsupported('missing table extents or grid')
    cols=len(grid);dimensions(grid,'w',ext.get('cx'));dimensions(rows,'h',ext.get('cy'))
    for row in rows:
        if set(row.attrib)!={'h'}: _unsupported('nonstandard row geometry')
        if len(row)!=cols: _unsupported('ragged or merged cells are not supported')
        for cell in row:
            if cell.tag!=A+'tc' or cell.attrib: _unsupported('merged or spanning cells are not supported')
            tc=cell.find(A+'tcPr');body=cell.find(A+'txBody')
            if (tc is None or body is None or list(cell)!=[body,tc] or
                set(tc.attrib)-{'marL','marR','marT','marB','anchor'}):
                _unsupported('expected ordinary, unrotated table cells')
            bp=body.find(A+'bodyPr'); ls=body.find(A+'lstStyle'); paragraphs=body.findall(A+'p')
            if bp is None or bp.attrib or len(bp) or ls is None or len(ls) or list(body)!=[bp,ls,*paragraphs] or not paragraphs:
                _unsupported('inherited paragraph lists, rotated or autofit text cannot be scaled reliably')
            for edge,v in (('marL',91440),('marR',91440),('marT',45720),('marB',45720)):
                margin=int(tc.get(edge,v))
                if margin<0: _unsupported('negative table margins')
                tc.set(edge,str(round(margin*scale)))
            for edge in ('lnL','lnR','lnT','lnB'):
                line=tc.find(A+edge)
                if line is not None and line.get('w') is not None:
                    width=int(line.get('w'));new=round(width*scale)
                    if width and new<1: _unsupported('border below native resolution')
                    line.set('w',str(new))
            for para in body.findall(A+'p'):
                if any(c.tag not in (A+'pPr',A+'r',A+'endParaRPr') for c in para):
                    _unsupported('only literal table text runs are supported')
                default=para.find(A+'pPr/'+A+'defRPr')
                for r in para.findall(A+'r'):
                    run=r.find(A+'rPr')
                    if (run is None or not run.get('sz')) and (default is None or not default.get('sz')):
                        _unsupported('implicit table font sizes cannot be scaled exactly')
    from figure_panels import _scale_text_and_strokes
    _scale_text_and_strokes(tbl,scale)
    sizes=[int(e.get('sz'))/100 for e in tbl.iter() if e.tag in {A+'rPr',A+'defRPr'} and e.get('sz')]
    return {'rows':len(rows),'columns':cols,'style_id':style,'source_table_sha256':source_digest,
            'resized_table_sha256':digest(tbl),'smallest_explicit_font_pt':min(sizes,default=None),
            'grid_lines':'same native table style; inherited border widths are host-defined, not image-scaled'}
