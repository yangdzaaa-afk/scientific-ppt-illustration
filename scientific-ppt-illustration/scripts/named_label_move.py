# SPDX-License-Identifier: MIT
"""Move one saved in-page label; moving an attached endpoint requires explicit consent."""
import re
from math import isfinite


def requested_move(text, prefix):
    name=r'(?:(?:名为|名称为|语义ID为)?\s*(?:“([^“”"\r\n]{1,128})”|"([^“”"\r\n]{1,128})"))?'
    m=re.fullmatch(prefix+r'(?:原生)?标签\s*'+name+r'\s*(?:(?:向|往)([左右上下])(?:移动|平移|移)?|([左右上下])移)'
                   r'\s*(\d{1,4}(?:\.\d{1,5})?)\s*(?:mm|毫米)\s*(?:[，,]?\s*(并让相连的引线同步(?:移动)?))?\s*[。.]?\s*',text,re.I)
    if not m:return None
    page,curl,straight,direction,short,distance,follow=m.groups()
    axis={'左':(-1,0),'右':(1,0),'上':(0,-1),'下':(0,1)}[direction or short]
    return {'slide':int(page) if page else None,'label':curl or straight,'move_mm':[k*float(distance) for k in axis],
            **({'follow_leader':True} if follow else {})}


def _guard_links(root,node,row,index,*,connected_label=False):
    from edit_native import N,_identity,_metadata,META_URI,META_NS
    # Both native endpoints and timing/build targets use drawing-element IDs,
    # including noncanonical spellings like "002". Do not silently detach.
    sid=row['shape_id']
    def matches(v):
        try:return int(v)==sid
        except (ValueError,TypeError):return False
    if sum(matches(n.get('id')) for n in root.findall('.//p:cNvPr',N))!=1:
        raise ValueError('The native shape ID is ambiguous in the selected slide')
    if not connected_label and any(matches(n.get('id')) for n in root.xpath('.//a:stCxn|.//a:endCxn',namespaces=N)):
        raise ValueError('This label has an attached connector; use a reviewed connected move')
    if any(matches(v) for v in root.xpath('.//@spid')):
        raise ValueError('This label is a build/animation target; do not move it separately')

    # A figure-reconstruction note can be pinned without any native connector.
    # id/role/source_box_px/source_sha256 alone are identity and provenance;
    # source_box_px describes the *original* reference, not a live position.
    passive={'id','role','source_box_px','source_sha256'}
    ids={row['name'],*row.get('semantic_ids',())}
    for other,_ in index.entries:
        ident=_identity(other);md=index.metadata[other] if other in index.metadata else _metadata(ident)
        ext=[e for e in ident.findall('a:extLst/a:ext',N) if e.get('uri')==META_URI]
        if (len(ext)>1 or ext and (len(ext[0])!=1 or ext[0][0].tag!='{'+META_NS+'}metadata')
                or 'unparsed' in md):
            raise ValueError('Unresolved native semantic metadata; inspect the source binding first')
        if other is node:
            if (set(md)=={'scene_id','scene_type','source_sha256','metadata'} and md.get('scene_type')=='text'
                    and isinstance(md.get('scene_id'),str) and isinstance(md.get('source_sha256'),str)
                    and re.fullmatch('[0-9a-f]{64}',md['source_sha256'])):
                raise ValueError("Scene-owned label: the saved PPTX alone cannot prove whether the source has a layout anchor. "
                                 "Use scene.source.json with the true original and latest deck; inspect/accept any changed native component before moving it through reviewed/scene.json (references/scene-baseline.md).")
            role=md.get('role','label');box=md.get('source_box_px')
            if connected_label and md.get('anchor_id') and md.get('source_sha256'):
                raise ValueError('A reference anchor_id is not a native connector. With the matching saved reconstruction.json use reference_reconstruction.py refresh <pptx> <report> <changes.json> <new-directory>; move_px uses source pixels and may pin the label, not create a leader.')
            if (md.keys()-passive or not isinstance(role,str) or role not in (
                    {'label','panel_mark','equation'} if row['type']=='sp' else {'label','leader','connector'})
                    or 'id' in md and (not isinstance(md['id'],str) or not md['id'].strip())):
                raise ValueError('Pinned, anchored or structured label metadata; use its source-aware editor')
            if {'source_sha256','source_box_px'} & md.keys() and not (
                    isinstance(md.get('source_sha256'),str) and re.fullmatch('[0-9a-fA-F]{64}',md['source_sha256'])
                    and isinstance(box,list) and len(box)==4 and all(type(v) in (int,float) and abs(v)<=1e12 and isfinite(v) for v in box)):
                raise ValueError('Unresolved reference provenance; inspect the source-aware layout')
            continue
        # A *different* shape may name this label as an anchor or relation
        # endpoint. Reject exact IDs in non-provenance metadata, not names
        # inferred from the appearance of a nearby line.
        todo=[(k,v) for k,v in md.items() if k not in passive]
        while todo:
            k,v=todo.pop()
            if ((isinstance(v,str) and v in ids) or (k in {'shape_id','spid','target_shape_id','anchor_shape_id'}
                    and type(v) in (str,int) and matches(v))):
                raise ValueError('Another shape refers to this label in its semantic metadata')
            if isinstance(v,dict):todo.extend(v.items())
            elif isinstance(v,list):todo.extend((k,item) for item in v)


def _guard_extensions(node):
    from edit_native import N,_identity,META_URI
    for e in node.xpath('.//*[local-name()="extLst"]/*',namespaces=N):
        if e.get('uri')==META_URI and e.getparent().getparent() is _identity(node):continue
        if len(e)==1 and e[0].tag=='{http://schemas.microsoft.com/office/drawing/2014/main}creationId':continue
        raise ValueError('Unknown object extension; inspect its bindings before moving')


def preflight_label_move(root,node,row,index,members,op,*,scoped=False):
    from lxml import etree as E
    from edit_native import N,_edit,_parse
    box=node.find('p:nvSpPr/p:cNvSpPr',N);sp=node.find('p:spPr',N);body=node.find('p:txBody',N)
    if ((not scoped and node.getparent().tag!='{'+N['p']+'}spTree') or box is None or box.get('txBox') not in ('true','1')
            or node.find('p:nvSpPr/p:nvPr/p:ph',N) is not None or sp is None or body is None
            or not (row['text'] or '').strip()):
        raise ValueError('Choose a top-level native text box, not a group child, placeholder, caption or picture')
    para=body.find('a:p',N)
    if (len(body.findall('a:p',N))!=1 or not para.findall('a:r',N)
            or any(el.tag not in {'{'+N['a']+'}'+n for n in ('pPr','r','endParaRPr')} for el in para)
            or node.xpath('.//a:hlinkClick|.//a:hlinkMouseOver|.//p:custDataLst|.//a:sp3d|.//a:scene3d',namespaces=N)):
        raise ValueError('A field, link or structured text box needs a reviewed move')
    _guard_extensions(node)
    if any(e.get(k,'0') not in ('0','false') for e in (
            *box.findall('a:spLocks',N),*node.getparent().findall('p:nvGrpSpPr/p:cNvGrpSpPr/a:grpSpLocks',N))
           for k in ('noMove','noSelect')):
        raise ValueError('Movement-locked or selection-locked label')
    xfrm=sp.find('a:xfrm',N);geom=sp.find('a:prstGeom',N)
    if (xfrm is None or geom is None or geom.get('prst')!='rect' or sp.find('a:custGeom',N) is not None
            or xfrm.get('rot','0')!='0' or any(xfrm.get(k,'0') not in ('0','false') for k in ('flipH','flipV'))):
        raise ValueError('An unrotated rectangular text box with explicit native bounds is required')
    connected="move_connected" in op
    _guard_links(root,node,row,index,connected_label=connected)
    bounds=row['bounds_emu'];sz=_parse(members['ppt/presentation.xml']).find('p:sldSz',N)
    if sz is None or not bounds or min(bounds[2:])<=0:raise ValueError('Missing positive slide/label bounds')
    from scoped_label_position import frame_maps,page_bounds,numeric
    maps=frame_maps(root,node,index) if scoped else []
    if scoped:
        from panel_child_frames import _transform
        _transform(node,False)  # exactly one explicit off and ext
    local=bounds
    bounds=page_bounds(local,maps)
    w,h=int(sz.get('cx','0')),int(sz.get('cy','0'));x,y,cx,cy=bounds
    def inside(x,y):return 0<=x<=w-cx and 0<=y<=h-cy
    if not inside(x,y):raise ValueError('Label box is not fully inside the slide before moving')
    old=E.tostring(root,method='c14n');off=xfrm.find('a:off',N);prev=dict(off.attrib)
    leader={}
    if connected:
        from named_connected_leader import preview
        leader['connector']=preview(root,node,row,index,op)
    else:
        _edit(node,row,op)  # real low-level operation, on the source-bound in-memory slide
    xx,yy=int(off.get('x')),int(off.get('y'))
    after=page_bounds([xx,yy,*local[2:]],maps)
    if after==bounds or not inside(*after[:2]):raise ValueError('Movement rounds to zero or takes the label box outside the slide')
    if scoped:
        from fractions import Fraction
        if any(abs(after[i]-bounds[i]-36000*Fraction(str(v)))>1 for i,v in enumerate(op['move_mm'])):
            raise ValueError('Slide displacement cannot be represented within one EMU in this parent frame')
    off.attrib.clear();off.attrib.update(prev)
    if E.tostring(root,method='c14n')!=old:raise ValueError('Editor would change more than the one label offset')
    return {'before_bounds_emu':numeric(bounds),'after_bounds_emu':numeric(after),'slide_size_emu':[w,h],**leader}
