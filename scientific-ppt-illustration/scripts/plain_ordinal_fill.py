# SPDX-License-Identifier: MIT
"""Conservative ordinal edits of ordinary, unregistered flat rectangular bands."""
from colorsys import rgb_to_hsv
from hashlib import sha256
from pathlib import Path
import re

from ruled_ordinal_fill import NUMBERS

HELP = ("请提供一份已保存的单页 PPTX（多页需指出页码），明确条带颜色、计数方向、"
        "第几条及目标 #RRGGBB。仅自动选择同色、等宽等长、同轴且彼此分开的原生实色矩形；"
        "不同色号、装饰组、渐变、旋转或无法确定的对象请按确切原生名称改色。")
ONE = r'(?:请)?(?:只|仅)?(?:把|将)'
DIRECTIONS = {"左":"右","右":"左","上":"下","下":"上"}
HUES = {"红": (345, 15), "橙": (18, 42), "黄": (45, 70),
        "绿": (85, 150), "青": (165, 190), "蓝": (200, 255), "紫": (265, 300)}
_SIGNATURE = r'从[上下左右](?:(?:往|向|到)[上下左右])?(?:数)?\s*第\s*[一二三四五六七八九十\d]+\s*(?:条|根)\s*(?:[红橙黄绿青蓝紫]色|#[A-Fa-f0-9]{6})\s*(?:色?带|条带|条纹)'
# Output/guard clauses are not extra edits; anything else fails closed.
_GUARDS = (
    r'(?:其余|其他)(?:所有)?(?:对象|图形|形状|内容|色带)?(?:均|都)?(?:保持)?(?:原样|不变)',
    r'保留(?:前方[^，,。；;、]{0,20}遮挡|原有遮挡|遮挡顺序|原生可编辑性|其他对象|其余对象|其他图形)(?:[、和与](?:前方[^，,。；;、]{0,20}遮挡|原有遮挡|遮挡顺序|原生可编辑性|其他对象|其余对象|其他图形))*',
    r'(?:另存(?:为|到)?|输出至)\s*(?:同目录\s*)?(?:[\w. -]+\.pptx)',
    r'只处理(?:这个|该|本)(?:合成样本|文件|图稿|副本)',
    r'不(?:碰|操作|启动)(?:现有|已有)?\s*(?:Office|PowerPoint|PPT|其他任务)(?:\s*窗口)?',
    r'不改(?:仓库(?:或安装)?|安装|原稿|原文件|其他对象)',
    r'(?:简短|简洁)(?:报告|汇报)结果',
)


def requested(text):
    if not isinstance(text, str) or len(text)>4096 or not re.match(r'\s*'+ONE, text):
        return None
    if not re.search(_SIGNATURE, text):
        return None
    # A saved file name is optional. It is only a check, never an input path.
    match = re.match(r'\s*'+ONE+r'\s*(?:(?P<file>[\w./:\\\-\u4e00-\u9fff]+\.pptx)\s*(?:中|内|里)\s*)?'
        r'(?:第\s*(?P<slide>[1-9]\d{0,3})\s*页(?:的)?\s*)?'
        r'(?:(?:科研装置图|装置图|科研图稿|图稿|图中|图片中|PPT中|该图|本图)(?:中|内|的)?\s*)?'
        r'从(?P<start>[上下左右])(?:(?:往|向|到)(?P<end>[上下左右]))?(?:数)?\s*第\s*'
        r'(?P<num>[一二三四五六七八九十]{1,3}|[1-9]\d?)\s*(?:条|根)\s*'
        r'(?P<source_color>[红橙黄绿青蓝紫]色|#[A-Fa-f0-9]{6})\s*(?:色?带|条带|条纹)'
        r'(?:的)?(?:填充色|填充颜色)?(?:单独)?(?:改为|改成|设为|换成)\s*#(?P<target>[A-Fa-f0-9]{6})(?![A-Fa-f0-9])', text)
    invalid={"plain_ordinal":True,"preserve_others":True,"issue":HELP}
    if not match:return invalid
    tail=text[match.end():]
    if tail and not re.match(r'\s*[，,。；;]',tail):return invalid
    clauses=[x.strip() for x in re.split(r'[，,。；;]',tail) if x.strip()]
    if any(not any(re.fullmatch(g,x,re.I) for g in _GUARDS) for x in clauses):return invalid
    if any(re.search(r'移动|增加|删除|修改|重画|重排|替换|旋转|重新|隐藏|调整|复制',x)
           for x in clauses if x.startswith('保留')):return invalid
    outputs=[re.fullmatch(r'(?:另存(?:为|到)?|输出至)\s*(同目录\s*)?([\w. -]+\.pptx)',x,re.I)
             for x in clauses if re.match(r'另存|输出至',x)]
    if len(outputs)>1 or any(not x for x in outputs):return invalid
    v=match.groupdict();n=int(v["num"]) if v["num"].isascii() else NUMBERS.get(v["num"],0)
    direction=v["start"]+(v["end"] or DIRECTIONS[v["start"]])
    if direction not in ("左右","右左","上下","下上") or not 1<=n<=24:return invalid
    return {"plain_ordinal":n,"preserve_others":True,"slide":int(v["slide"]) if v["slide"] else None,
            "count_direction":direction,"source_color":v["source_color"].upper(),
            "fill_rgb":v["target"].upper(),"requested_file":v["file"],
            "requested_output":outputs[0][2].strip() if outputs else None,
            "same_directory":bool(outputs and outputs[0][1])}


def _matches(rgb, target):
    if not isinstance(rgb, str) or not re.fullmatch(r"[0-9A-Fa-f]{6}",rgb):return False
    if target.startswith("#"):return rgb.upper()==target[1:]
    h,s,v=rgb_to_hsv(*(int(rgb[i:i+2],16)/255 for i in (0,2,4)))
    if s<.35 or v<.18:return False
    lo,hi=HUES[target[0]];h*=360
    return lo<=h<=hi if lo<=hi else h>=lo or h<=hi


def _similar_hue(rgb,target):
    if target.startswith("#") or not isinstance(rgb,str) or not re.fullmatch(r"[0-9A-Fa-f]{6}",rgb):
        return False
    h,s,_=rgb_to_hsv(*(int(rgb[i:i+2],16)/255 for i in (0,2,4)))
    lo,hi=HUES[target[0]];h*=360;lo=(lo-10)%360;hi=(hi+10)%360
    return s>=.08 and (lo<=h<=hi if lo<=hi else h>=lo or h<=hi)


def check_output(source,destination,edit):
    if edit.get("requested_output") and Path(destination).name!=edit["requested_output"]:
        raise ValueError("The output filename does not match the explicitly requested filename")
    if edit.get("same_directory") and Path(destination).parent.resolve()!=Path(source).parent.resolve():
        raise ValueError("The requested saved copy belongs in the source directory")


def _covers_box(box, candidates):
    """Exact coverage of a rectangle by a union of conservative rectangles."""
    l,t,w,h=box;r,b=l+w,t+h
    clipped=[(max(l,x0),max(t,y0),min(r,x1),min(b,y1))
             for x0,y0,x1,y1 in candidates if max(l,x0)<min(r,x1) and max(t,y0)<min(b,y1)]
    if not clipped:return False
    edges=sorted({l,r,*(x for q in clipped for x in (q[0],q[2]))})
    for a,z in zip(edges,edges[1:]):
        if a==z:continue
        end=t
        for start,stop in sorted((y0,y1) for x0,y0,x1,y1 in clipped if x0<=a and x1>=z):
            if start>end:break
            end=max(end,stop)
            if end>=b:break
        if end<b:return False
    return True


def _check_known_exposure(tree, rows):
    # PresentationML shape-tree order increases with z-order. A later object's
    # rectangle is a conservative possible occluder, not a paint/alpha claim.
    # https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.presentation.shapetree
    from edit_native import N,_identity,_local,IDENTITY_PATHS
    from panel_child_frames import _transform,_project,protrusions
    stack=[n for n in tree if _local(n) in IDENTITY_PATHS]
    if len(stack)>256:raise ValueError("Too many native objects for ordinary-band exposure check; "+HELP)
    positions={n:i for i,n in enumerate(stack)}
    first=min(positions[n] for _,n,_ in rows);bands={n for _,n,_ in rows};obstacles=[]
    for index,node in enumerate(stack):
        if index<=first or node in bands:continue
        ident=_identity(node)
        if ident is None:raise ValueError("Unknown foreground native identity; "+HELP)
        if ident.get("hidden","0") in ("1","true"):continue
        group=_local(node)=="grpSp";form=_transform(node,group)
        x,y,w,h=form[:4]
        # Group frames are not clips: include visible member protrusions.
        # These are bounds only. For unverified paint, full coverage is
        # ambiguous, not a claim that the object is actually opaque.
        coords=[_project((x,y,x+w,y+h),form,group=False)]
        if group:
            coords.extend((a,c,a+d,c+e) for _,(a,c,d,e) in protrusions(node,(x,y,w,h)))
        obstacles.append((index,coords))
    # Reject if any candidate's entire frame could be covered. Never silently
    # omit that peer and shift the ordinal or recolour a hidden member.
    for row,node,box in rows:
        later=[b for index,bb in obstacles if index>positions[node] for b in bb]
        if _covers_box(box,later):
            raise ValueError("Foreground objects may completely cover band "+row["name"]+
                             "; visible ordinal is ambiguous. Select an exact saved name instead.")



def bind(source,edit):
    from edit_native import N,_identity,_metadata,_local,_shape_row,_SlideIndex,_patch_input,_parse
    from named_shape_fill import _eligible_shape,_bind_one
    from panel_child_frames import _transform,slide_coordinate_frame
    from pathlib import PureWindowsPath
    if edit.get("issue"):raise ValueError(edit["issue"])
    # An explicit source mention cannot select a different attachment.
    named=edit.get("requested_file")
    if named:
        slash=named.replace("\\","/")
        if "/" in slash:
            if not Path(named).is_absolute() or Path(named).resolve()!=Path(source).resolve():
                raise ValueError("The explicitly mentioned PPTX path is not the bound source")
        elif Path(source).name.casefold()!=PureWindowsPath(named).name.casefold():
            raise ValueError("The explicitly mentioned PPTX name is not the bound source")
    data=Path(source).read_bytes();page=edit.get("slide") or 1
    members,pages=_patch_input(data,[{"slide":page}]);root=pages[0][2]
    pres=_parse(members["ppt/presentation.xml"]);size=pres.find("p:sldSz",N)
    if size is None:raise ValueError("Missing saved slide size")
    width,height=(int(size.get(k,"0")) for k in ("cx","cy"))
    if not edit.get("slide") and len(pres.findall("p:sldIdLst/p:sldId",N))!=1:
        raise ValueError("多页稿请指定页码，不猜当前页。")
    slide_coordinate_frame(root)
    tree=root.find("p:cSld/p:spTree",N)
    if tree is None or tree.xpath(".//mc:AlternateContent",namespaces={"mc":"http://schemas.openxmlformats.org/markup-compatibility/2006"}):
        raise ValueError(HELP)
    idx=_SlideIndex(root);rows=[];possible_unknown=[]
    axis=1 if edit["count_direction"] in ("上下","下上") else 0
    for node,parents in idx.entries:
        if _local(node)!="sp":continue
        row,_=_shape_row(node,parents);props=node.find("p:spPr",N)
        rect=props is not None and props.find("a:prstGeom[@prst='rect']",N) is not None
        rgb=row["fill"]["rgb"]
        box=row["bounds_emu"]
        if not _matches(rgb,edit["source_color"]):
            # A visually similar band whose paint is not explicit is not proof
            # of exclusion; refuse rather than silently changing its ordinal.
            if rect and box and ((_similar_hue(rgb,edit["source_color"])) or (not row["fill"]["locally_editable_rgb"] and row["fill"]["type"]!="noFill")):
                possible_unknown.append((box,parents))
            continue
        if not rect or parents or row["metadata"] or row.get("text"):
            raise ValueError("Matching colour also occurs in a non-ordinary band; "+HELP)
        _eligible_shape(root,idx,node,row,row["name"])
        if (row["fill"]["transforms"] or props.find("a:ln/a:noFill",N) is None
                or props.xpath("./a:effectLst/* | ./a:effectDag | ./a:extLst",namespaces=N)):
            raise ValueError("Matching band has opacity, outline, effect or extra native metadata; "+HELP)
        x,y,w,h,*rest=_transform(node,False)
        if any(rest[-3:]) or not (w>0 and h>0 and x>=0 and y>=0 and x+w<=width and y+h<=height):
            raise ValueError("Matching band rotated/flipped, clipped or malformed; "+HELP)
        if (w<3*h if axis==1 else h<3*w):
            raise ValueError("Direction does not cross the short axes of the bands; "+HELP)
        rows.append((row,node,(x,y,w,h)))
    if not 2<=len(rows)<=24:
        raise ValueError("No unique set of at least two plain bands; "+HELP)
    _,_,first=rows[0]
    shared=1-axis
    if len({r[0]["fill"]["rgb"].upper() for r in rows})!=1 or any(
        b[shared]!=first[shared] or b[2:]!=first[2:] for _,_,b in rows):
        raise ValueError("Matching bands must form one aligned family of equal size and exact RGB; "+HELP)
    if any(parents or b[2:]==list(first[2:]) for b,parents in possible_unknown):
        raise ValueError("An additional native rectangle has unresolved paint; "+HELP)
    ordered=sorted(rows,key=lambda r:r[2][axis])
    if any(a[2][axis]+a[2][axis+2]>=b[2][axis] for a,b in zip(ordered,ordered[1:])):
        raise ValueError("Matching bands touch or overlap; "+HELP)
    _check_known_exposure(tree,rows)
    if edit["count_direction"] in ("下上","右左"):ordered.reverse()
    if not 1<=edit["plain_ordinal"]<=len(ordered):raise ValueError("Requested ordinal exceeds verified family")
    row,node,_=ordered[edit["plain_ordinal"]-1]
    operation,target=_bind_one(node,row,row["name"],page,edit["fill_rgb"])
    target.update(slide=page,plain_band_scope={"count_direction":edit["count_direction"],
        "ordinal":edit["plain_ordinal"],"eligible_shape_ids":[r["shape_id"] for r,_,_ in ordered],
        "basis":"current unrotated equal solid RGB rectangles in slide geometry; no possible full bounding-box coverage by later objects; no occluder changes"})
    return {"operations":[operation],"source_sha256":sha256(data).hexdigest(),"parameters":dict(edit),
            "target_count":1,"targets":[target]}
