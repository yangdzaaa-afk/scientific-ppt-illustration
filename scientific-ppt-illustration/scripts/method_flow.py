# SPDX-License-Identifier: MIT
"""Bounded, source-free method diagrams from explicitly declared steps/arrows.

No scientific relationship, feedback edge, decision, data point or missing stage is inferred.
Adjacent ranks (at most two lanes) are geometric placement, not an experimental timescale.
"""
import itertools
from pathlib import Path
import re

HELP = '请明确给出步骤和箭头，例如：把以下步骤画成一页原生可编辑的研究流程图：“取样”→“过滤”→“留样”。分支条件写成 判断“通过”[是]→输出“保存”。'
HEADER = re.compile(
    r'^\s*(?:请)?(?:帮我)?(?:(?:把|将)(?:以下|下列|下面的)(?:步骤|关系|流程|节点和边)'
    r'(?:画成|绘制成|做成|整理成|生成)|画|绘制|生成|做)(?:一页|一张|一个)?'
    r'(?:原生)?可编辑的?(?:PPT\s*)?(?:研究流程图|科研流程图|研究方法流程图)\s*[:：]', re.I)
BARE_NODE = r"[A-Za-z0-9\u3400-\u9fff][ A-Za-z0-9\u3400-\u9fff]{0,11}"
BARE_CHAIN = re.compile(rf"{BARE_NODE}(?:\s*(?:→|->)\s*{BARE_NODE})+")
LABEL = re.compile(r'\s*(?:(输入|步骤|处理|判断|输出)\s*)?(?:“([^“”\r\n]{1,28})”|"([^"\r\n]{1,28})")\s*')
ARROW = re.compile(r'\s*(?:\[([^\[\]\r\n]{1,12})\]\s*)?(?:→|->)\s*')
ROLES = {"输入":"input","步骤":"step","处理":"step","判断":"decision","输出":"output"}


def requested(text):
    return HEADER.match(text) is not None


def _label(x):
    if not x.strip() or x != x.strip() or any(ord(c) < 32 for c in x):
        raise ValueError(HELP)
    return x


def parse(text):
    header = HEADER.match(text)
    if not header or len(text) > 1500:
        raise ValueError(HELP)
    body = text[header.end():].strip()
    if body.endswith(("。",".")):
        body = body[:-1]
    # An ordinary single chain needs no markup. Compound verbs or file/export
    # requests are ambiguous without explicit quoting: never silently consume a tail.
    if BARE_CHAIN.fullmatch(body):
        names = [v.strip() for v in re.split(r"→|->", body)]
        if any(re.search(r"不要|请|再|同时|并且|然后|另外|生成|导出|改为|替换|忽略|\b(?:and|also|then|export|replace)\b", v, re.I) for v in names):
            raise ValueError("请用引号区分节点名与附加操作。")
        body = "→".join("“"+v+"”" for v in names)
    roles, ids, edges, pairs = {}, {}, [], set()
    def node(pos):
        match = LABEL.match(body,pos)
        if not match:
            raise ValueError(HELP)
        label = _label(match[2] or match[3])
        ident = ids.setdefault(label,"n"+str(len(ids)+1))
        if match[1]:
            role = ROLES[match[1]]
            old = roles.setdefault(ident,role)
            if old != role:
                raise ValueError("同名步骤角色冲突，请给不同对象使用不同名称。")
        return ident,match.end()
    pos=0
    while True:
        src,pos=node(pos)
        for row in itertools.count():
            link=ARROW.match(body,pos)
            if not link:
                if row==0:raise ValueError(HELP)
                break
            dst,pos=node(link.end()); condition=_label(link[1]) if link[1] is not None else None
            if src==dst or (src,dst) in pairs:
                raise ValueError("同一条边不得重复或自指。")
            pairs.add((src,dst));edges.append({"source":src,"target":dst,"condition":condition})
            if len(ids)>10 or len(edges)>12:raise ValueError("单页流程超出 10 节点 / 12 边的范围。")
            src=dst
        if pos == len(body):break
        if body[pos] not in "；;":raise ValueError(HELP)
        pos+=1
    graph={"nodes":[{"id":v,"label":k,"role":roles.get(v,"step")} for k,v in ids.items()],"edges":edges}
    layers(graph)  # reject inconsistent roles, unsupported topology and omitted branches before dispatch
    return graph


def layers(graph):
    nodes,edges=graph["nodes"],graph["edges"]
    before={n["id"]:[] for n in nodes};after={k:[] for k in before}
    for e in edges:
        before[e["target"]].append(e["source"]);after[e["source"]].append(e)
    seen=set()
    def visit(k):
        if k in seen:return
        seen.add(k)
        for n in before[k]+[e["target"] for e in after[k]]:visit(n)
    visit(nodes[0]["id"])
    if len(seen)!=len(nodes):raise ValueError("不把互不相连的图推断为一个方法。")
    for n in nodes:
        k=n["id"];role=n["role"]
        if (role=="input" and before[k]) or (role=="output" and after[k]):
            raise ValueError("输入/输出角色与声明的方向冲突。")
        cond=[e["condition"] for e in after[k]]
        if (role=="decision" and (len(cond)!=2 or not all(cond) or len(set(cond))!=2)) or (role!="decision" and any(cond)):
            raise ValueError("判断节点须声明两条不同且有条件文字的出边；不推断条件。")
    levels={}; cols=[]
    while len(levels)<len(nodes):
        row=[k for k in before if k not in levels and all(parent in levels for parent in before[k])]
        if not row:raise ValueError("显式反馈/环路请使用 C043 端口方案，不展开或删除回边。")
        if len(row)>2 or len(cols)==5:raise ValueError("此入口仅排布至多五列、每列两行。")
        levels.update(dict.fromkeys(row,len(cols)));cols.append(row)
    if any(levels[e["target"]]!=levels[e["source"]]+1 for e in edges):
        raise ValueError("存在跨列连线，请提供 C043 显式端口方案。")
    for order in itertools.product(*(itertools.permutations(col) for col in cols)):
        lane={key:i for col in order for i,key in enumerate(col)}
        if all(levels[a["source"]]!=levels[b["source"]] or
               (lane[a["source"]]-lane[b["source"]])*(lane[a["target"]]-lane[b["target"]])>=0
               for a,b in itertools.combinations(edges,2)):
            return order
    raise ValueError("不能无交叉排布声明的连线，请明确端口或拆页。")


def _intersects(seg,box):
    # Segment vs a closed rectangle (parametric slab intersection).
    (x,y),(xx,yy)=seg; l,t,r,b=box
    lo,hi=0.,1.
    for pos,delta,low,high in ((x,xx-x,l,r),(y,yy-y,t,b)):
        if not delta:
            if not low<=pos<=high:return False
        else:
            s,u=sorted(((low-pos)/delta,(high-pos)/delta))
            lo,hi=max(lo,s),min(hi,u)
            if lo>hi:return False
    return True


def _layout(graph,face):
    from font_metrics import measure_text, TextRun
    from native_scripts import _scientific_runs
    def extent(value,points):
        runs=tuple(TextRun(segment,scale=.72 if base else 1.,baseline_shift=-(base or 0)/100000)
                   for segment,base in _scientific_runs(value,True))
        return measure_text(runs,face,size=points).box_size
    nodes={n["id"]:n for n in graph["nodes"]}; cols=layers(graph)
    boxes={}; widths={}; heights={}; gap=135
    for k,n in nodes.items():
        w,h=extent(n["label"],16)
        widths[k]=max(100,w+16) if n["role"]!="decision" else max(142,2*w+8)
        heights[k]=max(44,h+2) if n["role"]!="decision" else max(80,2*h+6)
        if widths[k]>270:raise ValueError("节点文字过长，请使用作者确认的简短标签。")
    height=310 if any(len(c)>1 for c in cols) else 130
    x=27
    for col in cols:
        width=max(widths[k] for k in col)
        for i,k in enumerate(col):
            cy=height/2 if len(col)==1 else (70 if i==0 else height-70)
            # Uniform width within each rank keeps split/merge endpoints aligned.
            boxes[k]=(x,cy-heights[k]/2,x+width,cy+heights[k]/2)
        x+=width+gap
    page=(x-gap+27,height)
    points=[]
    for e in graph["edges"]:
        l,t,r,b=boxes[e["source"]]; a,y,c,d=boxes[e["target"]]
        points.append(((r,(t+b)/2),(a,(y+d)/2)))
    conds={}
    for i,e in enumerate(graph["edges"]):
        if not e["condition"]:continue
        w,h=extent(e["condition"],12)
        if w>gap-18:raise ValueError("条件过长，请给出简短分支标签。")
        (x,y),(u,v)=points[i]; slope=(v-y)/(u-x); side=1 if slope>0 else -1
        for frac,orient in itertools.product((.58,.48,.68),(side,-side)):
            cx=x+(u-x)*frac;cy=y+(v-y)*frac+orient*(4+h/2+abs(slope)*(w/2+2))
            box=(cx-w/2,cy-h/2,cx+w/2,cy+h/2)
            if min(box[:2])<2 or box[2]>page[0]-2 or box[3]>height-2:continue
            if any(not (box[2]+2<l or box[0]-2>r or box[3]+2<t or box[1]-2>b)
                   for l,t,r,b in (*boxes.values(),*conds.values())):continue
            if not any(_intersects(seg,box) for seg in points):
                conds[i]=box;break
        else:raise ValueError("条件标签无法无重叠放置；请使用显式端口/标签方案。")
    return page,boxes,conds


def build(text,destination):
    from pptx.enum.text import MSO_ANCHOR,MSO_AUTO_SIZE,PP_ALIGN
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    from pptx import Presentation
    from font_metrics import resolve_font
    from pptx_primitives import Canvas, el, A
    from native_connections import connect_shapes
    from edit_native import set_semantic_metadata
    from native_scripts import _scientific_runs
    from tempfile import TemporaryDirectory
    import os
    dst=Path(destination)
    if dst.suffix.lower()!=".pptx" or dst.exists() or dst.is_symlink():raise ValueError("请选择新的 PPTX 路径。")
    graph=parse(text); nodes,edges=graph["nodes"],graph["edges"]
    prose="".join(n["label"] for n in nodes)+"".join(e["condition"] or "" for e in edges)
    face=(resolve_font("Noto Sans CJK SC",fallback_families=("Microsoft YaHei","PingFang SC")) if re.search(r"[\u3400-\u9fff]",prose)
          else resolve_font("Arial",fallback_families=("Liberation Sans","DejaVu Sans")))
    page,boxes,conds=_layout(graph,face); c=Canvas(*page); shapes={}
    ink="283F46"
    def label(shape,value,size):
        tf=shape.text_frame;tf.clear()
        tf.word_wrap=False;tf.auto_size=MSO_AUTO_SIZE.NONE;tf.vertical_anchor=MSO_ANCHOR.MIDDLE
        tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
        p=tf.paragraphs[0]; p.alignment=PP_ALIGN.CENTER
        for content,base in _scientific_runs(value,True):
            r=p.add_run();r.text=content;r.font.name=face.family;r.font.size=Pt(size);r.font.color.rgb=RGBColor.from_string(ink)
            props=r._r.get_or_add_rPr();props.append(el("ea",typeface=face.family))
            if base:props.set("baseline",str(base))
    def same_label(shape,value):
        # Compare native baselines, not just apparent text. Plain 2 and a
        # source-authored subscript ₂ are distinct scientific declarations.
        expect=[(ch,base or 0) for content,base in _scientific_runs(value,True) for ch in content]
        actual=[(ch,int(r._r.get_or_add_rPr().get("baseline","0"))) for p in shape.text_frame.paragraphs for r in p.runs for ch in r.text]
        return actual==expect
    for n in nodes:
        k=n["id"];role=n["role"];x,y,r,b=boxes[k];w,h=r-x,b-y;cx,cy=(x+r)/2,(y+b)/2
        if role=="decision":
            shape=c.path(k,[("M",x,cy),("L",cx,y),("L",r,cy),("L",cx,b),("Z",)],"FFFFFF",ink,1.0)
            sites=shape._element.find(".//{"+A+"}cxnLst")
            for angle,sx,sy in ((16200000,"hc","t"),(10800000,"l","vc"),(5400000,"hc","b"),(0,"r","vc")):
                site=el("cxn",ang=angle);site.append(el("pos",x=sx,y=sy));sites.append(site)
        else:
            shape=c.rect(k,x,y,w,h,"F1F5F4" if role=="output" else None,ink if role=="input" else None,rounded=role=="output")
        label(shape,n["label"],16);shapes[k]=shape
        set_semantic_metadata(shape,{"method_node":k,"role":role})
    for i,e in enumerate(edges):
        k=f"edge{i+1}";sh=connect_shapes(c,k,shapes[e["source"]],shapes[e["target"]],color=ink,width=1.2)
        set_semantic_metadata(sh,{"method_edge":k,"source":e["source"],"target":e["target"]})
        if i in conds:
            x,y,r,b=conds[i];sh=c.rect(k+" condition",x,y,r-x,b-y,None,None)
            label(sh,e["condition"],12);set_semantic_metadata(sh,{"condition_of":k})
    dst.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        stage=Path(tmp)/"figure.pptx";c.save(stage)
        slide=Presentation(stage).slides[0]
        byname={s.name:s for s in slide.shapes}
        if len(byname)!=len(nodes)+len(edges)+len(conds):raise ValueError("Unexpected saved native shape inventory")
        for n in nodes:
            if not same_label(byname[n["id"]],n["label"]):raise ValueError("Native node label mismatch after reopen")
        for i,e in enumerate(edges):
            key=f"edge{i+1}";s=byname[key]._element
            for tag,ident in (("stCxn",e["source"]),("endCxn",e["target"])):
                if s.xpath(".//a:"+tag)[0].get("id")!=str(byname[ident].shape_id):raise ValueError("Saved connector binding mismatch")
            if s.xpath(".//a:tailEnd")[0].get("type")!="triangle":raise ValueError("Saved connection lacks target arrowhead")
            if e["condition"] and not same_label(byname[key+" condition"],e["condition"]):raise ValueError("Saved condition missing")
        os.link(stage,dst)
    return {"method_flow":True,"node_count":len(nodes),"edge_count":len(edges),"conditions":len(conds),
            "order":[list(layer) for layer in layers(graph)],"graph":graph,"font":face.family,
            "layout":"left_to_right_adjacent_ranks","native_reopened":True,"visual_validation":"not_run",
            "boundary":"Only author-declared relations; no inferred scientific content or automatic PowerPoint rerouting check."}
