# SPDX-License-Identifier: MIT
"""Order only registered, pixel-reviewed parallel strips by their current saved drawing, not by ID."""
import re
from hashlib import sha256
from math import hypot,isfinite
from pathlib import Path

from named_native_grouping import Q

HELP='请指定已审过的条带组、计数方向、第几根条带及一个 #RRGGBB。同方向有多个组时用条带组“组名”，多页稿需页码；旧稿可按原生形状名改色。'
NUMBERS={s:i for i,s in enumerate(('一','二','三','四','五','六','七','八','九','十','十一','十二','十三','十四','十五','十六','十七','十八','十九','二十'),1)}
REG='reviewed_ruled_family_v1'


def requested(text):
    if not isinstance(text,str) or len(text)>4096 or '第' not in text or '根' not in text:return None
    scope=r'(织物区域|织带区域|矩形试样|条带组(?:\s*('+Q+r'))?)'
    if (not re.search(scope,re.sub(Q,'""',text)) or not re.search(r'条带|织带|标线',text)
            or not re.search(r'(?:改成|改为|设为|换成)\s*#[A-Fa-f0-9]{6}',text)):return None
    # Exact single action only. A verb inside quoted content or an extra requested change never authorizes a partial fill.
    m=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)\s*(?:第\s*([1-9]\d{0,3})\s*页(?:的)?)?\s*'+scope+
        r'(?:内|中|里)?(?:的)?\s*从([左右上下])(?:(?:往|向|到)([左右上下]))?(?:数)?\s*第\s*([1-9][0-9]?|[一二三四五六七八九十]{1,3})\s*根'
        r'(?:条带|织带|标线)(?:的填充色)?(?:单独)?(?:改成|改为|设为|换成)\s*#([0-9A-Fa-f]{6})'
        r'(?:\s*[，,；;]\s*(?:其余|其他)(?:所有内容|对象|条带)?(?:都)?(?:保持)?不变)?\s*[。.]?\s*',text)
    if m:
        page,scope_text,group,start,end,num,color=m.groups()
        n=int(num) if num.isascii() else NUMBERS.get(num,0)
        end=end or {'左':'右','右':'左','上':'下','下':'上'}[start]
        if start+end in ('左右','右左','上下','下上') and 1<=n<=20:
            return {'within_group':group[1:-1] if group else None,'slide':int(page) if page else None,
                    'ruled_pattern':({'织物区域':'interlaced','织带区域':'interlaced','矩形试样':'rectangular-single'}.get(scope_text)),
                    'ruled_ordinal':n,'count_direction':start+end,'fill_rgb':color.upper()}
    # Read-only / caption / reconstruction text is not a request to modify a saved shape.
    return {'within_group':None,'issue':HELP} if re.match(r'\s*(?:请)?(?:只)?(?:把|将)',text) else None


def _point_cloud(node,frame,page_size):
    from edit_native import N,_local
    from panel_child_frames import _transform
    props=node.find('p:spPr',N); paths=props.findall('a:custGeom/a:pathLst/a:path',N)
    if len(paths)!=1:raise ValueError('Measured strips need one native compound path')
    p=paths[0];ww=int(p.get('w','0'));hh=int(p.get('h','0'))
    x,y,w,h,_,_,_,_,rot,fh,fv=_transform(node,False)
    if min(w,h,ww,hh)<=0 or rot or fh or fv or not 5<=len(p)<=105 or len(p)%5:
        raise ValueError('Unsupported or altered strip frame or contour')
    # Preserve sibling offsets and all ancestor frame maps, including page clipping.
    # Sorting arbitrary shape bounding boxes would not establish ink order.
    sx,sy,tx,ty=frame;out=[]
    for j in range(0,len(p),5):
        commands=p[j:j+5]
        if list(map(_local,commands))!=['moveTo','lnTo','lnTo','lnTo','close']:raise ValueError('Unsupported strip contour')
        pts=[]
        for op in commands[:4]:
            q=op.find('a:pt',N)
            if len(op)!=1 or q is None:raise ValueError('Missing explicit native strip vertex')
            px,py=int(q.get('x','-1')),int(q.get('y','-1'))
            if not 0<=px<=ww or not 0<=py<=hh:raise ValueError('Unresolved native path coordinate')
            point=((x+w*px/ww)*sx+tx,(y+h*py/hh)*sy+ty)
            if any(not -1<=v<=lim+1 for v,lim in zip(point,page_size)):raise ValueError('部分条带超出页面，不据此数可见序号')
            pts.append(point)
        out.append(pts)
    return out


def _separated_order(rows,direction):
    # Find the shared long axis from genuine parallel, straight-sided segments.
    # The normal projection of *all* points of each strip must be narrow and
    # disjoint. AABB-center sort would misread oblique or overlapping strips.
    a,b,c,_=rows[0][2][0];wanted=0 if direction in ('左右','右左') else 1;valid=[]
    for first,second in ((a,b),(b,c)):
        dx,dy=second[0]-first[0],second[1]-first[1];length=hypot(dx,dy)
        if length<1:continue
        nx,ny=-dy/length,dx/length
        axis=0 if abs(nx)>abs(ny) else 1
        sign=1 if (nx,ny)[axis]>0 else -1; nx*=sign;ny*=sign
        intervals=[];bad=False
        for row,node,quads in rows:
            cross=[];long=[];lows=[];highs=[]
            for quad in quads:
                if any(abs(quad[0][k]+quad[2][k]-quad[1][k]-quad[3][k])>40 for k in (0,1)):
                    bad=True;break
                t=[x*nx+y*ny for x,y in quad]
                cross.extend(t);long.extend(x*ny-y*nx for x,y in quad);lows.append(min(t));highs.append(max(t))
                # Exactly two opposite edges follow the same stripe direction.
                delta=[abs(t[k]-t[(k+1)%4]) for k in range(4)];width=max(t)-min(t)
                if width<1 or not (max(delta[::2])<=max(25,.002*width) or max(delta[1::2])<=max(25,.002*width)):
                    bad=True;break
            if (bad or max(long)-min(long)<2*(max(cross)-min(cross))
                    or max(lows)-min(lows)>max(40,.002*(max(cross)-min(cross)))
                    or max(highs)-min(highs)>max(40,.002*(max(cross)-min(cross)))):bad=True;break
            intervals.append((min(cross),max(cross),row,node))
        if bad:continue
        order=sorted(intervals,key=lambda e:e[0])
        if all(a[1]+25<b[0] for a,b in zip(order,order[1:])):valid.append((order,axis,nx,ny))
    if len(valid)!=1:raise ValueError('无法证实这一整组是互相分开的平行条带；请按形状名选择')
    order,axis,nx,ny=valid[0]
    if abs((nx,ny)[axis])<1.5*abs((ny,nx)[axis]):raise ValueError('斜向接近对角线，不能确定从左数还是从上数')
    if axis!=wanted:return None
    return list(reversed(order)) if direction in ('右左','下上') else order


def bind(source,edit):
    from edit_native import N,_identity,_metadata,_local,_shape_row,_SlideIndex,_patch_input,_parse
    from panel_child_frames import _transform,slide_coordinate_frame
    from scoped_shape_fill import _names
    from named_shape_fill import _eligible_shape,_bind_one
    page=edit.get('slide') or 1;data=Path(source).read_bytes()
    members,pages=_patch_input(data,[{'slide':page}]);root=pages[0][2];pres=_parse(members['ppt/presentation.xml'])
    size=pres.find('p:sldSz',N)
    if size is None:raise ValueError('Missing slide size')
    page_size=tuple(int(size.get(k,'0')) for k in ('cx','cy'))
    if not edit.get('slide') and len(pres.findall('p:sldIdLst/p:sldId',N))!=1:
        raise ValueError('多页稿请指定页码，不猜当前页')
    slide_coordinate_frame(root);tree=root.find('p:cSld/p:spTree',N)
    if tree is None or tree.xpath('.//mc:AlternateContent',namespaces={'mc':'http://schemas.openxmlformats.org/markup-compatibility/2006'}):
        raise ValueError('No single saved shape tree')
    try:idx=_SlideIndex(root)
    except (ValueError,TypeError) as exc:raise ValueError('Invalid or ambiguous saved shape identity') from exc
    chosen=edit.get('within_group');direction=edit['count_direction'];matches=[]
    if chosen and sum(chosen in _names(n) for n,_ in idx.entries)!=1:raise ValueError(HELP)
    for g,_ in idx.entries:
        if _local(g)!='grpSp' or chosen and chosen not in _names(g):continue
        frame=_metadata(_identity(g));stored=frame.get('metadata');tag=stored.get(REG) if isinstance(stored,dict) else None
        if not isinstance(tag,dict):continue
        if edit.get('ruled_pattern') and tag.get('pattern')!=edit['ruled_pattern']:continue
        count=tag.get('count');gid=frame.get('scene_id');axis=tag.get('axis')
        if (frame.get('scene_type')!='group' or not re.fullmatch('[a-f0-9]{64}',str(frame.get('source_sha256','')))
                or type(count) is not int or not 2<=count<=20 or axis not in ('u','v')
                or not isinstance(gid,str) or not gid.endswith('-'+axis)
                or not re.fullmatch('[a-f0-9]{64}',str(tag.get('source_sha256','')))):raise ValueError(HELP)
        sx=sy=1.;tx=ty=0.
        ancestors=[g,*g.iterancestors('{'+N['p']+'}grpSp')]
        if len(ancestors)>24:raise ValueError(HELP)
        for anc in ancestors:
            t=_transform(anc,True);props=anc.find('p:grpSpPr',N)
            if any(_local(c)!='xfrm' for c in props):raise ValueError('Unknown native group paint/effects')
            if any(t[8:]) or len(idx.ids.get(int(_identity(anc).get('id')),()))!=1:raise ValueError(HELP)
            kx,ky=map(float,t[6:8]);tx=t[0]+(tx-t[4])*kx;ty=t[1]+(ty-t[5])*ky;sx*=kx;sy*=ky
            if not all(map(isfinite,(sx,sy,tx,ty))):raise ValueError(HELP)
        direct=[n for n in g if _local(n) not in ('nvGrpSpPr','grpSpPr')]
        if len(direct)!=count or any(_local(n)!='sp' for n in direct):raise ValueError(HELP)
        rows=[];ids=[]
        for n in direct:
            row,_=_shape_row(n,[]);meta=row['metadata'];pid=meta.get('scene_id')
            if not isinstance(pid,str) or meta.get('scene_type')!='path' or frame.get('source_sha256')!=meta.get('source_sha256'):raise ValueError(HELP)
            ids.append(pid);_eligible_shape(root,idx,n,row,row['name'])
            if (not row['fill']['locally_editable_rgb'] or row['fill']['transforms']
                    or n.find('p:spPr/a:ln/a:noFill',N) is None
                    or n.xpath('./p:spPr/a:effectLst/* | ./p:spPr/a:effectDag',namespaces=N)):
                raise ValueError('只对已验证的无轮廓实色条带按序号改色')
            rows.append((row,n,_point_cloud(n,(sx,sy,tx,ty),page_size)))
        if set(ids)!={f'{gid}-{j:02d}' for j in range(1,count+1)}:raise ValueError(HELP)
        order=_separated_order(rows,direction)
        if order:matches.append((g,order))
    if len(matches)>1:
        families='、'.join(str(_identity(g).get('name',''))[:100] for g,_ in matches[:6])
        raise ValueError('同方向有多个已审条带组：'+families+'。请用条带组“组名”指明一个。')
    if not matches:raise ValueError(HELP)
    group,order=matches[0];i=edit['ruled_ordinal']
    if not 1<=i<=len(order):raise ValueError('所选方向没有这么多条带')
    _,_,row,node=order[i-1];op,target=_bind_one(node,row,row['name'],page,edit['fill_rgb'])
    target['group_scope']={'requested_group':chosen,'group_shape_id':int(_identity(group).get('id')),
        'group_name':_identity(group).get('name'),'count_direction':direction,'ordinal':i,'eligible_strips':len(order)}
    return {'operations':[op],'source_sha256':sha256(data).hexdigest(),'parameters':dict(edit),'target_count':1,'targets':[target]}
