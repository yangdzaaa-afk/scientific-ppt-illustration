# SPDX-License-Identifier: MIT
"""Bind a free note in an explicitly named 2D group. Coordinates in the brief are on the slide."""
from fractions import Fraction as F
import re

from named_native_grouping import PAGE,PREFIX,Q


def requested(text):
    if not isinstance(text,str) or len(text)>4096 or '组' not in text or '标签' not in text:return None
    noun=r'(?:原生)?(?:组合|组)'
    inside=r'\s*(?:里|内|中)(?:的)?\s*(?:原生)?标签\s*'
    masked=re.sub(Q,'~',text)
    if (not re.search(r'(?:'+noun+r'\s*~|~\s*'+noun+r')'+inside,masked)
            or not re.search(r'(?:向|往)[上下左右]|[上下左右]移',masked)):return None
    motion=(r'\s*(?:(?:向|往)([左右上下])(?:移动|平移|移)?|([左右上下])移)\s*'
            r'(\d{1,4}(?:\.\d{1,5})?)\s*(mm|毫米|英寸|inches|inch|in)'
            r'(?:\s*[（(]幻灯片实际距离[）)])?(?:\s*[，,]\s*只移动这一个标签)?'
            r'(?:\s*[，,]\s*(?:其他|其它|其余)(?:对象)?(?:保持)?(?:不动|不变))?\s*[。.]?\s*')
    for owner in (noun+r'\s*('+Q+r')',r'('+Q+r')\s*'+noun):
        m=re.fullmatch(PREFIX+PAGE+owner+inside+'('+Q+')'+motion,text,re.I)
        if m:
            page,parent,leaf,de,ds,distance,unit=m.groups()
            mm=F(distance)*(1 if unit.lower() in ('毫米','mm') else F('25.4'))
            axis={'左':(-1,0),'右':(1,0),'上':(0,-1),'下':(0,1)}[de or ds]
            return {'slide':int(page),'within_group':parent[1:-1],'label':leaf[1:-1],
                    'move_mm':[float(mm*v) for v in axis]}
    return {'within_group':None,'issue':'Specify one page, quoted group and member label, and one slide distance/direction.'}


def frame_maps(root,node,index):
    from edit_native import N,_identity,_metadata
    from panel_child_frames import _transform,slide_coordinate_frame
    ancestors=list(node.iterancestors('{'+N['p']+'}grpSp'))
    if not 1<=len(ancestors)<=24:raise ValueError('Select an ordinary label in a bounded native group tree')
    slide_coordinate_frame(root)
    if any(v not in ('false','0') for v in root.xpath(
            './p:cSld/p:spTree/p:nvGrpSpPr/p:cNvGrpSpPr/a:grpSpLocks/@noMove | '
            './p:cSld/p:spTree/p:nvGrpSpPr/p:cNvGrpSpPr/a:grpSpLocks/@noSelect',namespaces=N)):
        raise ValueError('Locked slide frame: no independent label move')
    maps=[]
    try:refs={int(v) for v in root.xpath('.//a:stCxn/@id|.//a:endCxn/@id|.//@spid',namespaces=N)}
    except ValueError:raise ValueError('Unresolved attachment or animation in the saved slide') from None
    for g in ancestors:
        ident=_identity(g);gid=int(ident.get('id'))
        if len(index.ids.get(gid,()))!=1 or gid in refs:
            raise ValueError('Attached, animated or ambiguous parent group: no independent label move')
        nv=g.find('p:nvGrpSpPr',N);props=g.find('p:grpSpPr',N)
        if (_metadata(ident) or ident.get('descr') or props is None or any(
                c.tag!='{'+N['a']+'}xfrm' for c in props) or
                g.find('p:extLst',N) is not None or nv.xpath(
                './/a:hlinkClick|.//a:hlinkMouseOver|.//p:custDataLst|.//a:grpSpLocks[@noMove and not(@noMove="0" or @noMove="false") or @noSelect and not(@noSelect="0" or @noSelect="false")]',
                namespaces=N)):
            raise ValueError('Locked, source-bound or structured parent group: no independent label move')
        for ext in nv.xpath('.//*[local-name()="extLst"]/*'):
            if len(ext)!=1 or ext[0].tag!='{http://schemas.microsoft.com/office/drawing/2014/main}creationId':
                raise ValueError('Unknown native parent-group extension')
        t=_transform(g,True)
        if any(t[8:]):raise ValueError('Only positive axis-aligned unrotated, unflipped parent frames are qualified')
        maps.append(t)
    return maps


def page_bounds(local,maps):
    from panel_child_frames import _project
    x,y,w,h=local;box=(x,y,x+w,y+h)
    for t in maps:
        # Do not move a note outside its saved author frame or misread the
        # group frame as a slide offset. Never reframe/resize the group.
        ox,oy,sx,sy=t[4:8];l,top,r,b=box
        if not (ox<=l<=r<=ox+t[2]/sx and oy<=top<=b<=oy+t[3]/sy):
            raise ValueError('Label would be outside its authored group frame')
        box=_project(box,t,group=True)
    l,top,r,b=box
    return [l,top,r-l,b-top]


def numeric(box):
    return [int(v) if int(v)==v else float(v) for v in box]
