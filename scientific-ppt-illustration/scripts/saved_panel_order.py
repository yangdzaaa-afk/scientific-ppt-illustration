# SPDX-License-Identifier: MIT
"""Reorder named, rigid chart/illustration panels in the author's existing slots."""
import re
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile,BadZipFile


def requested(text):
    name=r'(?:“[^“”"\r\n]{1,128}”|"[^“”"\r\n]{1,128}")'
    item=name+r'(?:（(?:连同|含)'+name+r'(?:、'+name+r'){0,5}）)?'
    m=re.fullmatch(r'\s*(?:请)?(?:将|把)第([1-9]\d{0,3})页(?:的)?面板(?:按)?(从左到右|从上到下)(?:的顺序)?(?:排为|排列为|依次为)[：:]\s*('+
                   item+r'(?:、'+item+r'){1,7})\s*[，,](?:沿用原版位|沿用现有版位)[，,](?:不缩放|保持原尺寸)(?:[，,](其余对象保持原位|其余对象不动))?[。.]?\s*',text)
    if not m:return None
    groups=[]
    for part in re.finditer(item,m[3]):
        names=[z[0][1:-1] for z in re.finditer(name,part[0])]
        groups.append({'body':names[0],'companions':names[1:]})
    return {'slide':int(m[1]),'axis':'horizontal' if m[2]=='从左到右' else 'vertical','ordered_panels':groups,'remaining_fixed':bool(m[4])}


def _chart(ppt_shape,z):
    from lxml import etree as E
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from native_panel_charts import C,R,XLSX,_check_workbook
    chart=ppt_shape.chart.part;rels=list(chart.rels.values());books=[r for r in rels if r.reltype==RT.PACKAGE]
    extern=chart._element.findall(C+'externalData')
    if (len(books)!=1 or len(extern)!=1 or extern[0].get(R+'id')!=books[0].rId or any(r.is_external for r in rels)
            or books[0].target_part.content_type!=XLSX or len(books[0].target_part.rels)):
        raise ValueError('Select a self-contained editable native chart with its internal workbook; not a linked or cached picture')
    book=books[0].target_part;chart_bytes=z.read(str(chart.partname).lstrip('/'));book_bytes=z.read(str(book.partname).lstrip('/'))
    _check_workbook(book_bytes,[f.text for f in chart._element.iter(C+'f')])
    series=list(chart._element.iter(C+'ser'))
    if not series or any(not s.findall('.//'+C+'numCache/'+C+'pt/'+C+'v') for s in series):
        raise ValueError('Each native series needs a worksheet-backed numeric cache')
    return {'chart_part':str(chart.partname),'chart_sha256':sha256(chart_bytes).hexdigest(),'embedded_workbook_sha256':sha256(book_bytes).hexdigest(),
            'series_cache_sha256':[sha256(E.tostring(s,method='c14n',exclusive=True)).hexdigest() for s in series]}


def _joint(boxes):
    l=min(x for x,y,w,h in boxes);t=min(y for x,y,w,h in boxes)
    return [l,t,max(x+w for x,y,w,h in boxes)-l,max(y+h for x,y,w,h in boxes)-t]


def _overlap(a,b):
    return all(a[k]<b[k]+b[k+2] and b[k]<a[k]+a[k+2] for k in (0,1))


def _bind(source,edit):
    from lxml import etree as E
    from pptx import Presentation
    from edit_native import N,_identity,_patch_input,_parse,_SlideIndex,_edit,EMU_PER_MM,_metadata,META_URI,META_NS
    from native_panel_charts import is_chart_frame
    data=Path(source).read_bytes();page=edit['slide'];parts,pages=_patch_input(data,[{'slide':page}]);root=pages[0][2]
    sz=_parse(parts['ppt/presentation.xml']).find('p:sldSz',N);W,H=[int(sz.get(k,'0'))for k in ('cx','cy')]
    if min(W,H)<=0 or root.get('show','1') not in ('1','true'):raise ValueError('Hidden slide or unverified physical page size')
    idx=_SlideIndex(root);p='{'+N['p']+'}'
    ids={}
    for el in root.findall('.//p:cNvPr',N):
        key=int(el.get('id'));ids[key]=ids.get(key,0)+1
    if any(n!=1 for n in ids.values()):raise ValueError('Duplicate native shape IDs prevent a reliable panel map')
    for node,_ in idx.entries:
        md=_metadata(_identity(node))
        if set(md)-{'id','role'} or any(not isinstance(v,str) for v in md.values()):
            raise ValueError('A structured source/anchor binding requires its own coordinated layout; do not move its raw frames')
    def top(name):
        hits={node:row for k in ('name','semantic_id') for row,node in idx.candidates({k:name})}
        if len(hits)!=1:raise ValueError('No unique name/semantic ID for panel member: '+name)
        node,row=next(iter(hits.items()))
        if node.getparent().tag!=p+'spTree':raise ValueError('Panel bodies and independent companions must be top-level objects')
        return row,node
    def boxof(node,row,*,fixed=False):
        xf=(node.find('p:xfrm',N) if row['type']=='graphicFrame' else node.find('p:grpSpPr/a:xfrm' if row['group'] else 'p:spPr/a:xfrm',N))
        b=row['bounds_emu']
        if (not b or min(b[2:])<0 or (not fixed and min(b[2:])==0) or xf is None or int(xf.get('rot',0))%21600000
                or any(xf.get(k,'0') not in ('0','false') for k in ('flipH','flipV'))):
            raise ValueError('Only explicit, unrotated top-level bounds can define rigid slots and fixed obstacles')
        return b,xf.find('a:off',N)
    def inpage(b):return b[0]>=0 and b[1]>=0 and b[0]+b[2]<=W and b[1]+b[3]<=H
    prs=Presentation(BytesIO(data));native={s.shape_id:s for s in prs.slides[page-1].shapes}
    used={};items=[];types=set();seen_ids=set()
    with ZipFile(BytesIO(data)) as z:
        for spec in edit['ordered_panels']:
            components=[];chart=None
            for j,name in enumerate([spec['body'],*spec['companions']]):
                row,node=top(name);kind=row['type'];b,off=boxof(node,row)
                if node in used:raise ValueError('An object may belong to only one requested panel')
                if (not inpage(b) or node.xpath('.//p:ph|.//*[@noMove="true" or @noMove="1" or @noSelect="true" or @noSelect="1"]',namespaces=N)
                        or _identity(node).get('hidden','0') not in ('0','false')):
                    raise ValueError('A hidden, locked, out-of-slide or placeholder panel member cannot be reordered')
                for ext in node.xpath('.//*[local-name()="extLst"]/*'):
                    if (ext.get('uri')==META_URI and ext.getparent().getparent().tag==p+'cNvPr'
                            and len(ext)==1 and ext[0].tag=='{'+META_NS+'}metadata'):continue
                    if len(ext)==1 and ext[0].tag=='{http://schemas.microsoft.com/office/drawing/2014/main}creationId':continue
                    raise ValueError('Unknown panel extension or source relationship; use its reviewed layout workflow')
                if j==0:
                    if kind=='graphicFrame' and is_chart_frame(node):
                        chart=_chart(native[row['shape_id']],z);types.add('chart')
                    elif kind=='grpSp' and node.find('.//p:sp',N) is not None and not node.xpath('.//p:graphicFrame|.//p:pic|.//p:contentPart',namespaces=N):
                        types.add('group')
                    else:raise ValueError('Select a real native chart frame or a native illustration group, not a rectangle, bitmap, OLE frame or standalone text')
                elif (kind!='sp' or not (row['text']or '').strip() or node.find('p:nvSpPr/p:cNvSpPr',N).get('txBox') not in ('1','true')):
                    raise ValueError('A named companion must be an independent native text box')
                used[node]=len(items);seen_ids.update(int(t.get('id'))for t in node.iter(p+'cNvPr'))
                components.append((name,row,node,b,off))
            items.append((components,chart))
    if types!={'chart','group'}:raise ValueError('This saved mixed-panel route needs a native chart and a native scientific illustration group')
    if any(int(v) in seen_ids for v in root.xpath('.//@spid')):raise ValueError('An animated/build-target panel needs a separate motion edit')
    # Even coincident shapes in different panels cannot be moved separately
    # if a reference/leader crosses their rigid membership boundary.
    owner={int(t.get('id')):i for n,i in used.items() for t in n.iter(p+'cNvPr')}
    for r in root.xpath('.//a:stCxn|.//a:endCxn',namespaces=N):
        cn=next(r.iterancestors(p+'cxnSp'),None)
        if cn is None or owner.get(int(r.get('id'))) != owner.get(int(_identity(cn).get('id'))):
            raise ValueError('Native connector crosses a panel boundary; no implicit rerouting')
    axis=0 if edit['axis']=='horizontal' else 1;other=1-axis
    bounds=[_joint([m[3]for m in ms])for ms,_ in items];bodies=[ms[0][3]for ms,_ in items]
    order=sorted(range(len(items)),key=lambda i:bounds[i][axis])
    if (any(bounds[i][axis]+bounds[i][axis+2]>bounds[j][axis]for i,j in zip(order,order[1:]))
            or min(b[other]+b[other+2]for b in bodies)<=max(b[other]for b in bodies)):
        raise ValueError('Need one distinct existing row/column of nonoverlapping panel slots; no inferred grid or new sizing')
    from panel_child_frames import protrusions,slide_coordinate_frame
    slide_coordinate_frame(root)
    def extensions(row,node,b):
        return protrusions(node,b) if row['group'] else []
    extra=[extensions(ms[0][1],ms[0][2],ms[0][3]) for ms,_ in items]
    fixed_extra=[]
    def fixed_bounds():
        for node,parents in idx.entries:
            if parents or node in used:continue
            row=next(idx.candidates({'shape_id':int(_identity(node).get('id'))}))[0]
            b,_=boxof(node,row,fixed=True)
            fixed_extra.extend(extensions(row,node,b))
            if len(fixed_extra)>256:raise ValueError('Fixed group frame comparison budget exceeded')
            yield row['name'],b
    fixed=list(fixed_bounds())
    if fixed and not edit['remaining_fixed']:raise ValueError('Unassigned top-level objects remain: name the companions or explicitly keep other objects fixed')
    if sum(map(len,extra))+len(fixed_extra)>256:raise ValueError('Panel protruding-frame comparison budget exceeded')
    fixed_frames=[*fixed,*fixed_extra]
    comparisons=0
    def check(frames,others,phase):
        nonlocal comparisons
        comparisons+=len(frames)*len(others)
        if comparisons>250000:raise ValueError('Panel native frame comparison budget exceeded')
        for name,bx in frames:
            if not inpage(bx):raise ValueError(f'{phase}: native frame {name!r} extends outside the slide')
            for other,ob in others:
                if _overlap(bx,ob):raise ValueError(f'{phase}: native frames {name!r} and {other!r} overlap; no rigid swap')
    prior=[]
    for (ms,_),b,spill in zip(items,bounds,extra):
        frames=[(ms[0][0],b),*spill]
        check(frames,[*fixed_frames,*prior],'Original layout')
        prior.extend(frames)
    changes=[];dest_boxes=[];ops=[];original=E.tostring(root,method='c14n');offsets=[]
    for slot,(components,chart),b,spill in zip(order,items,bounds,extra):
        frombox=components[0][3];to=bodies[slot];dx,dy=to[0]-frombox[0],to[1]-frombox[1];nb=[b[0]+dx,b[1]+dy,*b[2:]]
        moved=[(name,[r[0]+dx,r[1]+dy,*r[2:]]) for name,r in spill]
        frames=[(components[0][0],nb),*moved]
        check(frames,[*fixed_frames,*dest_boxes],'Requested layout')
        dest_boxes.extend(frames);moves=[]
        for name,row,node,box,off in components:
            target=[box[0]+dx,box[1]+dy,*box[2:]];moves.append({'name':row['name'],'shape_id':row['shape_id'],'before_emu':box,'after_emu':target})
            if dx or dy:
                op={'slide':page,'shape_id':row['shape_id'],'move_mm':[dx/EMU_PER_MM,dy/EMU_PER_MM]}
                offsets.append((off,dict(off.attrib)));_edit(node,row,op)
                if [int(off.get(k))for k in ('x','y')]!=target[:2]:raise ValueError('Native move does not precisely preserve the requested slide offset')
                ops.append(op)
        changes.append({'body':components[0][0],'members':moves,**({'chart':chart} if chart else {}),
                        **({'protruding_member_frames':len(spill),'frame_examples':[{'name':name,
                            'before_emu':before,'after_emu':after} for (name,before),(_,after) in zip(spill[:4],moved[:4])]} if spill else {})})
    for off,prev in offsets:off.attrib.clear();off.attrib.update(prev)
    if E.tostring(root,method='c14n')!=original:raise ValueError('The actual native operations would change more than the requested offsets')
    return {'operations':ops,'source_sha256':sha256(data).hexdigest(),'parameters':dict(edit),'target_count':len(items),'targets':changes,
            'previous_order':[components[0][0]for components,_ in (items[i]for i in order)],'fixed_objects':[n for n,_ in fixed]}


def bind(source,edit):
    try:return _bind(source,edit)
    except (TypeError,KeyError,IndexError,AttributeError,OverflowError,BadZipFile) as e:raise ValueError('Malformed native slide/slot or chart dependency') from e
