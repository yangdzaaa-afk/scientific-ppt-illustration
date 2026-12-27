# SPDX-License-Identifier: MIT
"""Opt-in callouts for colliding *site labels*, never moves a periodic site.

Reuse the crystal ink footprints, measured fonts and compass frames. Each
co-projected column gets one short common leader and individually editable
near-to-far labels; different projected points aren't silently merged.
"""
from dataclasses import dataclass
from math import hypot,isfinite,ulp
import re

def requested(text):
    chunks=[q.strip() for q in re.split(r'[，,。.;；！？!?]',str(text or ''))]
    match=r'(?:请)?(?:用引线错开(?:相互)?重叠的原子标签|把(?:相互)?重叠的原子标签用引线错开)'
    valid=[q for q in chunks if re.fullmatch(match,q)]
    neg=r'(?:不要|不用|不必|无需|别)'
    hints=[q for q in chunks if '引线' in q and ('原子标签' in q or '原子标注' in q) and re.search('错开|重叠|避让',q)]
    if not valid:
        if any(not re.fullmatch(neg+match,q) for q in hints):
            raise ValueError('请单独指定“用引线错开重叠的原子标签”；只移动碰撞的点阵文字，不改变科学位置。')
        return False
    if (len(valid)!=1 or len(hints)!=1 or re.search(r'(?:不要|不用|无需|禁止|无)\s*(?:使用|添加|画)?引线|改变字号|修改颜色|调整字号|移动所有标签',text) or re.search(r'只读|(?:只|仅)(?:检查|审查|核对|查看)|不要(?:生成|创建|写入)',text)
            or re.search(r'(?:移动|挪动|移开|错开)(?:所有)?原子(?!的?(?:标签|标注|文字))(?:坐标|位置|点)?',re.sub(r'(?:不|不要|不许|无需)(?:移[动开]|挪动)(?:任何)?原子(?:坐标|位置|点)?','',text))):
        raise ValueError('Conflicting or read-only request; never move atoms to separate labels')
    return True


def affected(crystal):
    """Use the native text rectangles, not apparent closeness of atom centers."""
    # This adapter measures file-bound site IDs as plain glyphs, including
    # literal ASCII underscores, carets and braces; it does not parse formulae.
    labels=[p for p in crystal.primitives if p.role=='atom_label']
    if len(labels)>64:raise ValueError('Site callouts support at most 64 displayed sites')
    def emu(p):
        x,y,w,h=(round(n*10160) for n in p.box);return x,y,x+w,y+h
    def pairs(boxes):
        for i,(l,t,r,b) in enumerate(boxes):
            for j in range(i):
                a,c,d,e=boxes[j]
                if min(r,d)>max(l,a) and min(b,e)>max(t,c):yield i,j
    possible=tuple(pairs([emu(p) for p in labels]))
    if not possible:return ()
    from font_metrics import measure_text
    font=_font();ink={}
    for i in {i for pair in possible for i in pair}:
        p=labels[i]
        if not p.text.isascii() or not p.text.isprintable():
            raise ValueError('Rich site labels need explicit measured runs; never flatten them')
        metric=measure_text(p.text,font,size=crystal.style.label_size_pt,padding=(0,0,0,0))
        a,b,d,e=metric.ink_bounds;x,y=p.box[:2]
        # All ordinary source site labels share a single baseline and the same
        # native text-frame insets. Common translations cancel in comparisons.
        ink[i]=(x+a-1,y+b-1,x+d+1,y+e+1)
    selected=set()
    for i,j in possible:
        l,t,r,b=ink[i];a,c,d,e=ink[j]
        if min(r,d)>max(l,a) and min(b,e)>max(t,c):selected.update((int(labels[i].key),int(labels[j].key)))
    return tuple(sorted(selected))


def _font():
    from font_metrics import resolve_font
    return resolve_font('Arial',fallback_families=('Liberation Sans','Noto Sans','DejaVu Sans'),style='Regular')


@dataclass(frozen=True)
class Callout:
    anchor: tuple
    points: tuple
    rows: tuple     # (actual ordered atom index, full native string, x,y,w,h)
    frame: tuple
    grid_crossings: tuple

@dataclass(frozen=True)
class RoutedSites:
    base: object
    page: tuple
    font: str
    font_sha256: str
    fallback: bool
    callouts: tuple
    bounds: tuple
    @property
    def shape_count(self):return self.base.shape_count+len(self.callouts)
    @property
    def path_commands(self):return self.base.path_commands+2*len(self.callouts)


def prepare(base,page):
    if (not isinstance(page,(tuple,list)) or len(page)!=2 or
            any(type(v) not in (int,float) or not isfinite(v) or not 100<=v<=4000 for v in page)):
        raise ValueError('Site callouts require an explicit 100..4000 px page')
    c=base.crystal;selected=affected(c)
    if not selected:return base
    from shapely.geometry import box,LineString
    from crystal_annotations import crystal_obstacles,_parts,_native
    from label_layout import _frame,DEFAULT_DIRECTIONS
    from font_metrics import measure_text
    if len(selected)>24 or len(c.primitives)>192:raise ValueError('Site callout geometry/label budget exceeded')
    labels={int(p.key):p for p in c.primitives if p.role=='atom_label'}
    font=_font()
    hard=[(o.role,o.identity,_parts(o.polygons).to_geometry()) for o in crystal_obstacles(c) if o.policy=='protect_ink']
    for p in c.primitives:
        if p.text and not (p.role=='atom_label' and int(p.key) in selected):
            x,y,w,h=p.box;hard.append(('fixed_text',p.role+':'+p.key,box(x,y,x+w,y+h)))
    groups={}
    for i in selected:
        xy=c.atoms[i].screen[:2];groups.setdefault(tuple(round(v*10160) for v in xy),[]).append(i)
    if len(groups)>16:raise ValueError('At most 16 site-label callouts per bounded drawing')
    unchangeable=tuple(hard);placed=[];occupied=[];leaders=[];digest=None
    for g in sorted(groups.values(),key=lambda a:(-len(a),a)):
        ids=tuple(sorted(g,key=lambda i:-c.atoms[i].screen[2]));anchor=c.atoms[ids[0]].screen[:2]
        # Rounding onto the same native grid point alone is not permission to
        # assert projection coincidence or rank effectively equal depths.
        if any(hypot(*(u-v for u,v in zip(anchor,c.atoms[i].screen[:2])))>1e-8 for i in ids):
            raise ValueError('Distinct sites collapse on the native screen grid; review the view')
        # Independently require a world-space displacement along the viewing
        # axis to the rounding scale of the source coordinates. A close but
        # noncollinear pair may map to one native center: do not combine it.
        eye=c.camera.view_direction;ref=c.atoms[ids[0]].world
        for i in ids[1:]:
            point=c.atoms[i].world;delta=tuple(a-b for a,b in zip(point,ref))
            cross=tuple(delta[(j+1)%3]*eye[(j+2)%3]-delta[(j+2)%3]*eye[(j+1)%3] for j in range(3))
            scale=max(hypot(*delta),*map(abs,(*ref,*point)))
            if hypot(*cross)>32*ulp(scale):
                raise ValueError('Distinct site displacement is not collinear with the viewing axis; no shared label')
        if any(abs(c.atoms[i].screen[2]-c.atoms[j].screen[2])<1e-9 for i,j in zip(ids,ids[1:])):
            raise ValueError('Projection column has unresolved relative depth')
        own={f'atom_point:{i}' for i in ids};dims=[]
        for k,i in enumerate(ids,1):
            original=labels[i].text
            if not original.isascii() or not original.isprintable():
                raise ValueError('Site callouts require simple source site labels; no scientific rich run is flattened')
            tag='near' if k==1 else 'far' if k==len(ids) else 'depth'
            text=original+(f'  [{tag} {k}/{len(ids)}]' if len(ids)>1 else '')
            metric=measure_text(text,font,size=c.style.label_size_pt,padding=(6,3,6,3),layout_margin=3)
            digest=metric.font_sha256;dims.append((i,text,*metric.box_size))
        w=max(d[2] for d in dims);h=sum(d[3] for d in dims)+3*(len(dims)-1);choices=[]
        for gap in (18,32,55,85,130,185):
            for ix,direction in enumerate(DEFAULT_DIRECTIONS):
                frame=_frame(anchor,direction,(w,h),gap);l,t,r,b=frame
                if l<3 or t<3 or r>page[0]-3 or b>page[1]-3:continue
                region=box(*frame)
                if any(region.distance(geo)<2 for _,_,geo in hard) or any(region.distance(ob)<2 for ob in (*occupied,*leaders)):continue
                target=(max(l,min(r,anchor[0])),max(t,min(b,anchor[1])))
                dx,dy=target[0]-anchor[0],target[1]-anchor[1];length=hypot(dx,dy)
                if length<c.style.atom_radius_px+6:continue
                u,v=dx/length,dy/length
                start=(anchor[0]+u*(c.style.atom_radius_px+1),anchor[1]+v*(c.style.atom_radius_px+1))
                end=(target[0]-u*2,target[1]-v*2);points=_native((start,end))
                if len(set(points))!=2:continue
                ink=LineString(points).buffer(.35);probe=LineString((anchor,*points)).buffer(.35)
                if any(probe.distance(geo)<1 for role,key,geo in hard if key not in own and role not in ('cell_edge','miller_section')):continue
                if any(ink.distance(ob)<2 for ob in (*occupied,*leaders)):continue
                cross=tuple(key for role,key,geo in unchangeable if role in ('cell_edge','miller_section') and ink.intersects(geo))
                choices.append((length+12*len(cross),ix,frame,points,cross))
        if not choices:raise ValueError('No clear bounded site-label callout at this view; atoms were not displaced')
        _,_,frame,points,cross=min(choices);x,y=frame[:2];rows=[]
        for i,text,_,height in dims:
            rows.append((i,text,x,y,w,height));y+=height+3
        placed.append(Callout(tuple(anchor),points,tuple(rows),frame,cross))
        occupied.append(box(*frame));leaders.append(LineString(points).buffer(.35))
    boxes=[g.frame for g in placed]
    for p in c.primitives:
        if p.role=='atom_label' and int(p.key) in selected:continue
        if p.box:
            x,y,w,h=p.box;boxes.append((x,y,x+w,y+h))
        coords=[(q[k],q[k+1]) for q in p.commands for k in range(1,len(q),2)]
        if coords:
            xx,yy=zip(*coords);boxes.append((min(xx),min(yy),max(xx),max(yy)))
    for group in placed:
        xx,yy=zip(*group.points);boxes.append((min(xx),min(yy),max(xx),max(yy)))
    bound=(min(f[0] for f in boxes),min(f[1] for f in boxes),max(f[2] for f in boxes),max(f[3] for f in boxes))
    result=RoutedSites(base,tuple(page),font.family,digest,font.fallback,tuple(placed),bound)
    if result.shape_count>base.budget.max_shapes or result.path_commands>base.budget.max_commands:
        raise ValueError('Site callouts exceed the native shape/path budget')
    return result


def emit(canvas,name,plan):
    from scene_periodic_structure import emit_periodic_scene,_snapshot,_restore
    from edit_native import _identity,_metadata,set_semantic_metadata
    from pptx.enum.text import MSO_AUTO_SIZE,MSO_ANCHOR
    from pptx.util import Pt
    expected=(canvas.presentation.slide_width/10160,canvas.presentation.slide_height/10160)
    if tuple(plan.page)!=expected or prepare(plan.base,plan.page)!=plan:
        raise ValueError('Saved crystal callout plan differs from page/source replay')
    tree=canvas.slide._element;before=_snapshot(tree)
    try:
        group=emit_periodic_scene(canvas,name,plan.base)
        leaves={s.name:s for s in group.shapes};c=plan.base.crystal
        for n,g in enumerate(plan.callouts,1):
            members=[]
            for rank,(i,text,x,y,w,h) in enumerate(g.rows,1):
                atom=c.atoms[i];site=plan.base.structure.sites[atom.basis_index].identity
                sh=leaves[f'{name} / atom_label {i}'];tf=sh.text_frame;rr=tf.paragraphs[0].runs
                if len(tf.paragraphs)!=1 or len(rr)!=1 or rr[0].font.name!=plan.font:
                    raise ValueError('Native label face/runs differ from the measured ordinary source text')
                rr[0].text=text;rr[0].font.name=plan.font
                tf.auto_size=MSO_AUTO_SIZE.NONE;tf.word_wrap=False;tf.vertical_anchor=MSO_ANCHOR.TOP
                tf.margin_left=Pt(4.8);tf.margin_right=Pt(4.8);tf.margin_top=Pt(2.4);tf.margin_bottom=Pt(2.4)
                sh.left,sh.top,sh.width,sh.height=(round(v*10160) for v in (x,y,w,h))
                member={'site':site,'cell':list(atom.cell),'depth_angstrom':atom.screen[2],'front_to_back_rank':rank}
                members.append(member);set_semantic_metadata(sh,{**_metadata(_identity(sh._element)),
                    'label_callout':n,'source_anchor':g.anchor,**member})
            line=canvas.path(f'{name} / site label leader {n}',(('M',*g.points[0]),('L',*g.points[1])),None,'627684',.65)
            set_semantic_metadata(line,{'role':'periodic_site_label_leader','source_sha256':plan.base.structure.source_sha256,
                'source_anchor':g.anchor,'front_to_back':members,'grid_crossings':g.grid_crossings,
                'boundary':'Fixed-view label guide to a site or projected column, not a bond or live attachment.'})
            group._element.append(line._element)
        group._element.recalculate_extents()
        set_semantic_metadata(group,{**_metadata(_identity(group._element)),'shape_count':plan.shape_count,
            'path_commands':plan.path_commands,'site_label_callouts':{'leaders':len(plan.callouts),
            'labels':sum(len(g.rows) for g in plan.callouts),'font':plan.font,'font_sha256':plan.font_sha256,
            'font_fallback':plan.fallback,'scope':'Intersecting native frames and guarded measured text; atoms and projection unchanged; not a live connector.'}})
        return group
    except BaseException:_restore(before);raise
