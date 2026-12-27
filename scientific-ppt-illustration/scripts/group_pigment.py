# SPDX-License-Identifier: MIT
"""Bind a known base and its reversible RGB tints/shades in one plain native group."""
from hashlib import sha256
from pathlib import Path
import re

HELP = '请指定唯一原生组名、原主色与新主色（多页稿另给页码） #RRGGBB；只换组内显式同基色色阶，不猜测混合材质。'
LABEL_BOUNDARY = '只保护 PowerPoint 原生文字及其格式。转曲字/矢量标注是普通绘图对象，不能自动识别，可能随组内绘图换色。'
LABEL_REVIEW = LABEL_BOUNDARY + ' 若还要保留这些标注，请指明确切对象，先单独核实；若允许绘图路径一起换色，请明确只保留原生文字。'
BOUNDARY = ('Only named-group drawing fills and strokes in one reversible RGB white/black tint family; '
            'preserve gradient stops, alpha, geometry, native text, neutral inks and other groups. '
            'Not a physical material or perceptual-brightness guarantee. '+LABEL_BOUNDARY)


def requested(text):
    from named_native_grouping import Q, PAGE, PREFIX
    if not isinstance(text, str) or len(text)>4096 or '组' not in text or not ('配色' in text or '主色' in text):
        return None
    head = PREFIX+'(?:'+PAGE+')?'+'('+Q+r')\s*(?:原生)?组(?:的)?(?:整套)?(?:配色|主色)(?:从|由)'
    if not re.match(head,text):return None
    # A quoted group name is data, not a label-preservation instruction.
    scope = text[re.match(head,text).end():]
    if re.search(r'转曲|转路径|矢量标注|轮廓字|(?<!原生文字)标签',scope):
        return {'pigment_group':None,'issue':LABEL_REVIEW}
    opt=r'(?:\s*[，,；;]\s*(?:保留|保持)(?:组内)?(?:原有)?(?:的)?(?:明暗|深浅|渐变|透明度|(?:原生)?文字(?:标签)?)(?:(?:、|和|与|及)(?:明暗|深浅|渐变|透明度|(?:原生)?文字(?:标签)?))*(?:不变)?)?'
    m=re.fullmatch(head+r'\s*#([0-9A-Fa-f]{6})\s*(?:换成|改成|改为|换为)\s*#([0-9A-Fa-f]{6})'+opt+
        r'(?:\s*[，,；;]\s*(?:其余|其他)组(?:都)?(?:不动|不变|保持不变))?\s*[。.]?\s*',text)
    if not m:return {'pigment_group':None,'issue':HELP}
    return {'slide':int(m[1]) if m[1] else None,'pigment_group':m[2][1:-1],'from_rgb':m[3].upper(),'to_rgb':m[4].upper()}


def _tone(pixel, anchor, new):
    """Feasible 8-bit rounding interval along the anchor-to-white or -black ray."""
    if pixel==anchor:return new
    for neutral in (0,255):
        lo,hi=0.,1.
        for v,a in zip(pixel,anchor):
            step=neutral-a
            if not step:
                if v!=a:break
                continue
            ends=sorted(((v-.5-a)/step,(v+.5-a)/step))
            lo=max(lo,ends[0]);hi=min(hi,ends[1])
        else:
            if lo<=hi:
                t=(lo+hi)/2
                if tuple(round(a+(neutral-a)*t) for a in anchor)==pixel:
                    return tuple(round(b+(neutral-b)*t) for b in new)
    raise ValueError('组内有不属于指定旧主色的可证黑白色阶；未写出部分换色。')


def bind(source,edit):
    from edit_native import N,FILL_TAGS,_SlideIndex,_patch_input,_parse,_local,_identity,_simple_stop_opacity
    if edit.get('issue'):raise ValueError(edit['issue'])
    page=edit['slide'];source_data=Path(source).read_bytes()
    members,pages=_patch_input(source_data,[{'slide':page or 1}])
    if page is None:
        if len(_parse(members['ppt/presentation.xml']).findall('p:sldIdLst/p:sldId',N))!=1:raise ValueError('多页稿请指明页码；不猜当前页。')
        page=1
    root=pages[0][2];idx=_SlideIndex(root)
    hits=idx.names.get(edit['pigment_group'],())
    if len(hits)!=1 or _local(hits[0][0])!='grpSp':raise ValueError('没有唯一匹配的已保存原生组：'+edit['pigment_group'])
    group=hits[0][0];gp='{'+N['p']+'}grpSp';A='{'+N['a']+'}';P='{'+N['p']+'}'
    if root.get('show','1') not in ('1','true') or root.xpath('.//mc:AlternateContent',namespaces={'mc':'http://schemas.openxmlformats.org/markup-compatibility/2006'}):
        raise ValueError('隐藏页或替代形状树不在已支持的原生范围。')
    def safe_owner(n, check_children=True):
        ident=_identity(n)
        if (ident is None or len(idx.ids.get(int(ident.get('id')),()))!=1 or ident.get('hidden','0') not in ('0','false')
                or any(len(e)!=1 or e[0].tag!='{http://schemas.microsoft.com/office/drawing/2014/main}creationId'
                       or len(e[0]) for e in ident.findall('a:extLst/a:ext',N)) or (ident.get('descr') or '').lstrip().startswith('{')
                or n.xpath('./*/*/*[@noSelect and not(@noSelect="0" or @noSelect="false" or @noSelect="off")]|./*/p:nvPr/p:ph',namespaces=N)):
            raise ValueError('成员身份重复、隐藏、受保护或带有材质归属；不能按普通组换色。')
        if n.tag==gp and (n.find('p:grpSpPr',N) is None or (check_children and any(c.tag not in {P+x for x in ('nvGrpSpPr','grpSpPr','sp','grpSp','cxnSp')} or (c.tag in (P+'sp',P+'cxnSp',gp) and _identity(c) is None) for c in n))
               or any(c.tag!=A+'xfrm' for c in n.find('p:grpSpPr',N))):
            raise ValueError('图片、图表、未识别的组成员或组级材质需要单独审查。')
    # Outside siblings are not targets. An enclosing group may own the material.
    for anc in group.iterancestors(gp):safe_owner(anc,False)
    old,new=[tuple(bytes.fromhex(edit[k]))for k in ('from_rgb','to_rgb')]
    if old==new or min(old)==max(old) or min(new)==max(new):raise ValueError('需要两种不同的非中性主色。')
    tones={};operations=[];targets=[];visible_change=False
    def color(p):
        nonlocal visible_change
        opacity=_simple_stop_opacity(p)
        if opacity is None or set(p[0].attrib)!={'val'}:raise ValueError('只处理显式 RGB 和原有透明度；不解析或压平主题色。')
        cur=p[0].get('val').upper();rgb=tuple(bytes.fromhex(cur))
        if min(rgb)==max(rgb):return None
        if cur not in tones:
            mapped=_tone(rgb,old,new)
            if min(mapped)==max(mapped) or _tone(mapped,new,old)!=rgb:raise ValueError('色阶在 8 位 RGB 中无法往返还原；需明确逐色色板。')
            tones[cur]=bytes(mapped).hex().upper()
        if tones[cur]!=cur:
            visible_change |= opacity>0
            return tones[cur]
        return None
    def explicit(parent,allowed):
        paints=[] if parent is None else [c for c in parent if _local(c) in FILL_TAGS]
        if len(paints)!=1 or paints[0].tag not in {A+x for x in allowed}:raise ValueError('未解析的继承色、主题、图像或非原生色阶；不做部分改色。')
        return paints[0]
    for n,_ in idx.entries:
        if n is not group and group not in n.iterancestors(gp):continue
        safe_owner(n)
        if n.tag==gp:continue
        ident=_identity(n);sid=int(ident.get('id'));pr=n.find('p:spPr',N)
        if pr is None or n.xpath('./p:spPr/a:effectLst/*|./p:spPr/a:effectDag|./p:spPr/a:scene3d|./p:spPr/a:sp3d|./p:style/a:effectRef[@idx!="0"]',namespaces=N):
            raise ValueError('不猜测材质效果、三维面或继承样式。')
        textbox=n.find('p:nvSpPr/p:cNvSpPr',N)
        if textbox is not None and textbox.get('txBox') in ('1','true'):
            if not n.xpath('./p:style|./p:spPr/a:ln/*[not(self::a:noFill)]|./p:spPr/*[not(self::a:xfrm or self::a:prstGeom or self::a:noFill or self::a:ln or self::a:effectLst)]',namespaces=N):continue
            raise ValueError('带绘图颜料的文字框需单独确认。')
        fields={}
        if n.tag==P+'sp':
            paint=explicit(pr,('noFill','solidFill','gradFill'))
            if paint.tag==A+'solidFill':
                if pigment:=color(paint):fields['fill_rgb']=pigment
            elif paint.tag==A+'gradFill':
                stops=paint.findall('a:gsLst/a:gs',N)
                if len(stops)<2:raise ValueError('无完整渐变色站。')
                updates=[{'index':i,'rgb':rgb}for i,stop in enumerate(stops,1)if (rgb:=color(stop))]
                if updates:fields['gradient_stops']=updates
        line=explicit(pr.find('a:ln',N),('noFill','solidFill'))
        if line.tag==A+'solidFill' and (rgb:=color(line)):fields['line_rgb']=rgb
        if fields:
            operations.append(dict(slide=page,shape_id=sid,**fields))
            targets.append(dict(shape_id=sid,name=ident.get('name'),fields=sorted(fields)))
    if edit['from_rgb'] not in tones or not visible_change:raise ValueError('组内缺少确切的原主色或可见的换色对象；未根据相似颜色猜选。')
    return dict(operations=operations,source_sha256=sha256(source_data).hexdigest(),parameters={**edit,'slide':page},
                target_count=len(targets),targets=targets,tones=tones)
