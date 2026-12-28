# SPDX-License-Identifier: MIT
"""Bind named native shapes to one explicit solid RGB, never convert their paints."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re


PRESERVE_HELP='请指定一份已保存的 PPTX、页码（单页可省）及一个准确的原生形状名或语义 ID；不会按颜色、方位或轮廓猜选。'


def requested_preserved_fill(text):
    """One complete recolor directive. “其余图形保持原样” is a limit, not a redraw."""
    from plain_ordinal_fill import requested as plain_ordinal
    if ordinal:=plain_ordinal(text):return ordinal
    if not isinstance(text,str) or len(text)>4096 or '#' not in text or not ('其余' in text or '其他' in text):return None
    from named_native_grouping import Q
    tail=r'\s*[，,；;]\s*(?:其余|其他)(?:所有)?(?:原生)?(?:图形|形状|色块|对象|面|表面)(?:的颜色)?(?:均|都)?保持(?:原样|不变)[。.]?\s*'
    # Never turn an unquoted spatial description into a selector expression.
    # Its entire literal value must equal one saved name/semantic ID or we stop.
    target=r'(?:(?:原生)?(?:形状|图形|色块|面)?(?:名为|名称为|语义ID为)?\s*('+Q+r')|([\w.:-]{1,96}?))'
    shade=r'[深浅淡暗亮]?[红橙黄绿青蓝紫粉棕褐灰黑白玫藕茶金银绛靛驼]{1,4}色'
    color=r'(?:#([0-9a-fA-F]{6})|'+shade+r'\s*(?:（\s*#([0-9a-fA-F]{6})\s*）|\(\s*#([0-9a-fA-F]{6})\s*\)))'
    head=r'\s*(?:请)?(?:(?:只|仅)?(?:把|将)|(?:只|仅)改)\s*(?:第\s*([1-9][0-9]{0,3})\s*页(?:的)?\s*)?'
    m=re.fullmatch(head+target+r'(?:的)?(?:填充颜色|填充色|填色)?(?:单独)?(?:改为|改成|设为|换成|为)\s*'+color+tail,text)
    if not m:return None
    page,quoted,bare,hex_code,chip,ascii_chip=m.groups()
    if bare and re.search(r'重绘|重建|复刻|复原|重画|绘制|生成|参考图|原图|整页|导出|检查|核查|不要|禁止|删除|移动|所有|全部|图注|标签|文字',bare):return None
    if bare and re.search(r'和|与|以及',bare):return {'preserve_others':True,'issue':PRESERVE_HELP}
    return {'preserve_others':True,'slide':int(page) if page else None,
            'shape':quoted[1:-1] if quoted else bare,'fill_rgb':(hex_code or chip or ascii_chip).upper()}


def requested_fill(text):
    from scoped_shape_fill import requested as scoped
    scope=scoped(text)
    if scope:return scope
    from named_gradient_stop import requested as requested_stop
    stop=requested_stop(text)
    if stop:return stop
    if preserved:=requested_preserved_fill(text):return preserved
    # A quoted delimiter is part of a name, not another member. Never infer a
    # whole class from shared pigment, a caption, an approximate role or pixels.
    if len(text)<=4096 and any(c in text for c in ('、',',','，','和','与','及')):
        from named_native_grouping import Q
        names=Q+r'(?:\s*(?:、|,|，|和|与|以及|及)\s*'+Q+r'){1,23}'
        many=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)?\s*第\s*([1-9][0-9]{0,3})\s*页(?:的)?\s*'
                          r'(?:形状|图形)?\s*('+names+r')\s*(?:的)?(?:填充颜色|填充色|填色)\s*'
                          r'(?:统一|一起|都)?(?:改为|改成|设为|换成)\s*#([0-9a-fA-F]{6})'
                          r'(?:\s*[，,]\s*(?:保留原透明度|保持透明度不变))?\s*[。.]?\s*',text,re.I)
        if many:
            return {'slide':int(many[1]), 'shapes':[q[1:-1] for q in re.findall(Q,many[2])],
                    'fill_rgb':many[3].upper()}
    match=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:第([1-9]\d{0,3})页(?:的)?)?\s*形状\s*'
                       r'(?:(?:名为|名称为|语义ID为)?\s*[“"]([^”"\r\n]{1,128})[”"])?\s*(?:的)?'
                       r'(?:填充颜色|填充色|填色)\s*(?:改为|改成|设为|换成)\s*#([0-9a-fA-F]{6})'
                       r'(?:\s*[，,]\s*(?:保留原透明度|保持透明度不变))?\s*[。.]?\s*',text,re.I)
    return ({'slide':int(match[1]) if match[1] else None,'shape':match[2],'fill_rgb':match[3].upper()}
            if match else None)


def bind_saved_fill(source,edit):
    from edit_native import _SlideIndex,_patch_input,_identity,_metadata,_semantic_ids,_shape_row
    if edit.get('issue'):raise ValueError(edit['issue'])
    if 'pigment_group' in edit:
        from group_pigment import bind
        return bind(source,edit)
    if 'plain_ordinal' in edit:
        from plain_ordinal_fill import bind
        return bind(source,edit)
    if 'ruled_ordinal' in edit:
        from ruled_ordinal_fill import bind
        return bind(source,edit)
    page=edit['slide'];names=edit.get('shapes',[edit.get('shape')])
    implicit=edit.get('preserve_others') and page is None
    if ((not page and not implicit) or not isinstance(names,list) or not 1<=len(names)<=24
            or any(not isinstance(n,str) or not n.strip() for n in names)
            or len(set(names))!=len(names)):
        raise ValueError('Specify one slide and distinct quoted native shape names or semantic IDs')
    data=Path(source).read_bytes();members,pages=_patch_input(data,[{'slide':page or 1}]);root=pages[0][2]
    if edit.get('preserve_others') and root.xpath('.//mc:AlternateContent',namespaces={'mc':'http://schemas.openxmlformats.org/markup-compatibility/2006'}):
        raise ValueError('存在可能改变当前图形身份的替代内容，不能确认唯一原生对象。')
    if implicit:
        from edit_native import _parse,N
        if len(_parse(members['ppt/presentation.xml']).findall('p:sldIdLst/p:sldId',N))!=1:raise ValueError('多页稿请指定页码；不猜当前页。')
        page=1
    # One scan of saved names and semantic aliases. Distinct selectors that
    # refer to the same shape are not distinct authorized visual objects.
    try:idx=_SlideIndex(root)
    except (ValueError,TypeError) as exc:raise ValueError('Invalid native identity on selected slide') from exc
    hits={name:[] for name in names};scope=None
    if 'within_group' in edit:
        from scoped_shape_fill import resolve
        if len(names)!=1 or 'shapes' in edit or 'gradient_stop' in edit:raise ValueError('Select one scoped solid fill')
        row,node,scope=resolve(idx,root,edit['within_group'],names[0]);hits[names[0]].append((row,node))
    for node,parents in (() if scope else idx.entries):
        identity=_identity(node)
        selectors={identity.get('name'),*_semantic_ids(_metadata(identity))}
        chosen=selectors.intersection(hits)
        if chosen:
            try:entry=_shape_row(node,parents)
            except (TypeError,ValueError) as exc:
                raise ValueError('Selected object has malformed native geometry or paint; cannot bind a saved edit') from exc
            for name in chosen:hits[name].append(entry)
    ids=set();operations=[];targets=[]
    for name in names:
        if len(hits[name])!=1:
            if edit.get('preserve_others'):
                if hits[name]:raise ValueError('这一页存在重复的原生名称或语义 ID，请明确组和对象：'+name)
                # List a few actual names, never nearest-color or position guesses.
                from edit_native import _local
                from itertools import islice
                examples=list(islice((_identity(n).get('name','')[:96] for n,_ in idx.entries if _local(n)=='sp'),6))
                raise ValueError(PRESERVE_HELP+(' 该页部分原生对象名：'+'、'.join(examples) if examples else ''))
            raise ValueError('No unique shape name/semantic ID on the selected slide: '+name)
        row,node=hits[name][0]
        if row['shape_id'] in ids:raise ValueError('Two selectors point to the same saved shape: '+name)
        try:
            _eligible_shape(root,idx,node,row,name)
            if 'gradient_stop' in edit:
                from named_gradient_stop import bind
                op,target=bind(node,row,edit)
            else:op,target=_bind_one(node,row,name,page,edit['fill_rgb'])
        except ValueError as error:
            if len(names)==1:raise
            raise ValueError(f'Cannot recolor {name!r}: {error}') from error
        if edit.get('preserve_others'):target['slide']=page
        if scope:target['group_scope']=scope
        ids.add(row['shape_id']);operations.append(op);targets.append(target)
    return {'operations':operations,'source_sha256':sha256(data).hexdigest(),
            'parameters':dict(edit),'target_count':len(targets),'targets':targets}


def _painted_closed_path(segments):
    """Sufficient positive certificate for literal native line/Q/C fill, no rasterization.

    A Bézier and its chord have the same winding about a point outside their
    control box. Split ambiguous pieces at 1/2 with exact integer arithmetic;
    an odd winding proves interior for either winding rule. Failure to find
    a bounded witness is not proof of emptiness and does not authorize an edit.
    """
    if not segments or len(segments)>4096:return False
    xs,ys=zip(*(v for part in segments for v in part))
    x,y=min(xs),min(ys);w,h=max(xs)-x,max(ys)-y
    if not w or not h:return False
    budget=200_000
    def winding(pts,depth):
        nonlocal budget
        budget-=1
        if budget<0:return None
        a,b=pts[0],pts[-1];cross=a[0]*b[1]-a[1]*b[0]
        outside=any(all(s*v[k]>0 for v in pts) for k in (0,1) for s in (-1,1))
        if outside or len(pts)==2:
            if not outside and not cross:return None  # witness on a line segment
            return int(a[1]<=0<b[1] and cross>0)-int(b[1]<=0<a[1] and cross<0)
        if depth==7:return None
        levels=[pts];degree=len(pts)-1
        while len(levels[-1])>1:
            v=levels[-1];levels.append([(p[0]+q[0],p[1]+q[1]) for p,q in zip(v,v[1:])])
        def side(j):
            return [(v[j][0]<<(degree-i),v[j][1]<<(degree-i)) for i,v in enumerate(levels)]
        l=winding(side(0),depth+1)
        if l is None:return None
        r=winding(side(-1)[::-1],depth+1)
        return None if r is None else l+r
    probes=[(8,8*x+i*w,8*y+j*h) for i,j in ((4,4),(2,4),(6,4),(4,2),(4,6),(2,2),(6,2),(2,6),(6,6),(1,4),(7,4),(4,1),(4,7))]
    # Segment/control triangle centroids can reach a long thin diagonal region
    # that a regular grid misses. These are only proposals; every hit is proved.
    for index,seg in enumerate(segments[:24]):
        a,b,c=seg[0],seg[1],seg[2] if len(seg)>2 else segments[(index+1)%len(segments)][-1]
        if (b[0]-a[0])*(c[1]-a[1])!=(b[1]-a[1])*(c[0]-a[0]):
            probes.append((3,a[0]+b[0]+c[0],a[1]+b[1]+c[1]))
    for scale,qx,qy in probes:
        if budget<=0:return False
        number=0
        for segment in segments:
            n=winding([(scale*a-qx,scale*b-qy) for a,b in segment],0)
            if n is None:break
            number+=n
        else:
            if number%2:return True
    return False


def _eligible_shape(root,idx,node,row,name):
    from edit_native import N,_identity,_local
    if row['type']!='sp' or row['text'] or len(idx.ids.get(row['shape_id'],()))!=1:
        raise ValueError('Select one native drawing shape, not a group, text label, connector, chart or picture')
    nv=node.find('p:nvSpPr/p:cNvSpPr',N)
    if (nv is None or nv.get('txBox','0') not in ('0','false') or node.find('p:nvSpPr/p:nvPr/p:ph',N) is not None
            or root.get('show','1') not in ('1','true') or any(
                _identity(n).get('hidden','0') not in ('0','false') for n in (node,*node.iterancestors())
                if _local(n) in ('sp','grpSp') and _identity(n) is not None)):
        raise ValueError('Hidden, text-box or placeholder targets are not a visible native shape fill')
    for ancestor in (node,*node.iterancestors()):
        if _local(ancestor) in ('sp','grpSp') and ancestor.xpath(
                './p:nvSpPr/p:cNvSpPr/a:spLocks[@noSelect and not(@noSelect="0" or @noSelect="false" or @noSelect="off")]|'
                './p:nvGrpSpPr/p:cNvGrpSpPr/a:grpSpLocks[@noSelect and not(@noSelect="0" or @noSelect="false" or @noSelect="off")]',namespaces=N):
            raise ValueError('Selected native shape or parent group is locked against selection: '+name)
    sp=node.find('p:spPr',N);preset=sp.find('a:prstGeom',N) if sp is not None else None
    paths=sp.findall('a:custGeom/a:pathLst/a:path',N) if sp is not None else []
    def closed(p):
        parts=list(p);move_tag='{'+N['a']+'}moveTo';close_tag='{'+N['a']+'}close'
        if not parts or p.get('fill')=='none':return False
        def coord(pt):
            if (pt.tag!='{'+N['a']+'}pt' or len(pt) or set(pt.attrib)!={'x','y'} or
                    any(not re.fullmatch(r'-?[0-9]{1,12}',pt.get(k,'')) for k in ('x','y'))):return None
            return tuple(int(pt.get(k)) for k in ('x','y'))
        # A final valid pen move after close paints nothing. It never contributes
        # coordinates to the fill proof and is not stripped from the saved XML.
        tail=len(parts)>=2 and parts[-2].tag==close_tag and parts[-1].tag==move_tag
        if tail:
            end=parts.pop()
            if len(end)!=1 or end.attrib or ''.join(end.itertext()).strip() or coord(end[0]) is None:return False
        opened=False;count=0;drawn=False;segments=[];literal=True
        for part in parts:
            k=_local(part)
            if k=='moveTo' and not opened:
                if len(part)!=1:return False
                start=pos=coord(part[0]);opened=True;drawn=False
                if pos is None:literal=False
            elif k=='close' and opened and drawn:
                if literal:segments.append((pos,start))
                opened=False;count+=1
            elif opened and k in ('lnTo','quadBezTo','cubicBezTo','arcTo'):
                drawn=True
                if k=='arcTo':literal=False;continue
                if len(part)!={'lnTo':1,'quadBezTo':2,'cubicBezTo':3}[k]:return False
                pts=tuple(coord(pt) for pt in part)
                if any(v is None for v in pts):literal=False
                if literal:segments.append((pos,*pts));pos=pts[-1]
            else:return False
        if not count or opened:return False
        # An existing structurally closed guided/arc path keeps its previous
        # boundary. Never use that fallback to expand eligibility for a tail.
        if not literal:return not tail
        return _painted_closed_path(segments)
    simple_presets={'rect','roundRect','ellipse','triangle','rtTriangle','diamond','hexagon','trapezoid','parallelogram'}
    if (not row['bounds_emu'] or min(row['bounds_emu'][2:])<=0 or (preset is not None)==bool(paths)
            or (preset is not None and preset.get('prst') not in simple_presets) or not all(closed(p) for p in paths)
            or sp.find('a:sp3d',N) is not None or sp.find('a:scene3d',N) is not None):
        raise ValueError('An existing filled preset or explicitly closed native shape path is required')


def _bind_one(node,row,name,page,rgb):
    from lxml import etree as E
    from edit_native import N,_edit
    sp=node.find('p:spPr',N)
    summary=row['fill']
    if not summary['locally_editable_rgb']:
        raise ValueError('Use a shape with explicit solid RGB; do not flatten theme, gradient, inherited or picture paint')
    paint=sp.find('a:solidFill/a:srgbClr',N);alpha=100000
    if paint is None:raise ValueError('No explicit RGB colour found')
    if len(paint):
        if (len(paint)!=1 or paint[0].tag!='{'+N['a']+'}alpha' or len(paint[0]) or set(paint[0].attrib)!={'val'}
                or not re.fullmatch(r'[0-9]{1,6}',paint[0].get('val',''))):
            raise ValueError('Complex fill transforms are not a simple RGB-only request')
        alpha=int(paint[0].get('val'))
        if not 0<alpha<=100000:raise ValueError('Invisible or invalid source opacity; no visible fill was bound')
    op={'slide':page,'shape_id':row['shape_id'],'fill_rgb':rgb}
    check=deepcopy(node);_edit(check,row,op)
    colour=check.find('p:spPr/a:solidFill/a:srgbClr',N)
    if colour is None or colour.get('val')!=rgb:raise ValueError('Bound fill RGB was not retained in native preflight')
    colour.set('val',summary['rgb'])
    if E.tostring(check,method='c14n')!=E.tostring(deepcopy(node),method='c14n'):
        raise ValueError('The native editor would change more than the existing RGB value')
    return op,{'shape_id':row['shape_id'],'name':row['name'],'semantic_id':row.get('semantic_id'),
               'previous_rgb':summary['rgb'],'opacity_percent':alpha/1000,'type':row['type'],
               'matched_selectors':(['name'] if row['name']==name else [])
                                  +(['semantic_id'] if name in row.get('semantic_ids',[]) else [])}


def equivalent_explicit(operations,binding):
    """Exact same selectors and pigment only. Reordering independent RGB edits adds no authority."""
    from edit_native import _rgb
    if not binding or not isinstance(operations,list) or len(operations)!=binding['target_count']:
        return False
    edit=binding['parameters']
    if {'gradient_stop','within_group','pigment_group'}.intersection(edit) or edit.get('preserve_others'):return False  # Only the exact bound canonical operation may accompany the request.
    names=edit.get('shapes',[edit.get('shape')])
    expected={(key,name):t['shape_id'] for name,t in zip(names,binding['targets'])
              for key in t['matched_selectors']}
    seen=set()
    for op in operations:
        if not isinstance(op,dict) or type(op.get('slide')) is not int or op['slide']!=edit['slide']:return False
        try:colour=_rgb(op.get('fill_rgb'),'fill_rgb')
        except ValueError:return False
        if colour!=edit['fill_rgb']:return False
        key=next((k for k in ('name','semantic_id') if set(op)=={'slide','fill_rgb',k}),None)
        if not key or not isinstance(op[key],str):return False
        target=expected.get((key,op[key]))
        if target is None or target in seen:return False
        seen.add(target)
    return True
