# SPDX-License-Identifier: MIT
"""Bind explicitly named, saved slide artwork to the existing native group editor."""
from hashlib import sha256
from pathlib import Path
import re

Q=r'(?:“[^“”"\r\n]{1,128}”|"[^“”"\r\n]{1,128}")'
PAGE=r'第\s*([1-9]\d{0,3})\s*页(?:中|上)?(?:的)?\s*'
PREFIX=r'\s*(?:请)?(?:只)?(?:把|将)?\s*'
KEEP=r'(?:\s*[，,]\s*(?:保持(?:原有|原)?位置和(?:叠放|堆叠)顺序不变|保持原位置|不改变位置和层级))?\s*[。.]?\s*'
HELP="请指定一张已有 PPTX 的页码、2–24 个用双引号列明的唯一对象名/语义 ID 和新组名；解除组合请给唯一组名。一次只做分组，不猜选、不兼做移动或导出。"
BOUNDARY="Only a new identity-coordinate group around explicitly named contiguous top-level shapes, or removal of a plain unmoved group wrapper. Saved order, children, internal attachments and other package parts (except normal core edit metadata) are retained; no host or redesign."

def requested(text):
    # Keep quoted names opaque. Read-only or compound requests cannot authorize a partial edit.
    if '组' not in text or '页' not in text or not re.search(Q,text):return None
    mask=re.sub(Q,'#',text)
    if "#" not in mask or not re.search(r'第\s*[0-9]+\s*页',mask) or not re.search(r'组合[成为]|编[为成]一组|编组|解除组合|解除.{0,20}(?:的)?组合|取消组合',mask):return None
    if not re.search(r'组合[成为]\s*#|(?:名为|组名为|命名为|叫作|叫做)\s*#|(?:原生)?(?:组|组合)\s*#|#\s*(?:的)?(?:原生)?(?:组|组合)|编[成为]一组',mask):
        return None  # ordinary page assembly or inventory is not grouping named objects
    items=Q+r'(?:\s*(?:、|,|，|和|与|及|以及)\s*'+Q+r'){1,23}'
    for form in (r'\s*组合[成为](?:一[个组])?(?:名为|叫作|叫做)?\s*('+Q+r')(?:的)?(?:原生)?(?:组|组合)?',
                 r'\s*(?:编[为成]一组|编组|组合[成为]一组)\s*[，,]\s*(?:命名为|组名为)\s*('+Q+r')'):
        m=re.fullmatch(PREFIX+PAGE+r'(?:对象|图形)?\s*('+items+r')'+form+KEEP,text)
        if m:
            members=[s[1:-1] for s in re.findall(Q,m[2])];name=m[3][1:-1]
            if not name.strip() or any(not s.strip() for s in members) or len(set(members))!=len(members):break
            return {"action":"group","slide":int(m[1]),"members":members,"name":name}
    for f in (r'\s*(?:请)?(?:只)?解除\s*'+PAGE+r'(?:原生)?(?:组|组合)\s*('+Q+r')\s*的组合',
              PREFIX+PAGE+r'(?:原生)?(?:组|组合)\s*('+Q+r')\s*(?:解除组合|取消组合)'):
        m=re.fullmatch(f+KEEP,text)
        if m:return {"action":"ungroup","slide":int(m[1]),"name":m[2][1:-1]}
    return {"issue":HELP}

def bind(source,edit):
    from edit_native import N,_patch_input,_SlideIndex,_identity,_make_group,_ungroup,_local,_metadata
    if edit.get("issue"):raise ValueError(edit["issue"])
    if edit.get("action") not in ("group","ungroup") or type(edit.get("slide")) is not int or edit["slide"]<1:
        raise ValueError(HELP)
    data=Path(source).read_bytes();page=edit["slide"]
    _,pages=_patch_input(data,[{"slide":page}]);rt=pages[0][2]
    if rt.get("show","1") not in ("1","true"):raise ValueError("Hidden slide; no grouping")
    idx=_SlideIndex(rt)
    if any(len(v)!=1 for v in idx.ids.values()):raise ValueError("Ambiguous native shape IDs")
    def hits(name):
        return {node:row for key in ("name","semantic_id") for row,node in idx.candidates({key:name})}
    def select(name):
        found=hits(name)
        if len(found)!=1:raise ValueError(f"Expected one unique saved shape name or semantic ID: {name}")
        node,row=next(iter(found.items()))
        if row["parent_path"]:raise ValueError("This edit selects top-level siblings only")
        return row,node
    def check(node):
        if _local(node) not in ("sp","pic","cxnSp") or _identity(node).get("hidden","0") not in ("0","false"):
            raise ValueError("Only visible native shapes, pictures or fully contained connectors; no chart/OLE/placeholder/nested group")
        if _local(node)=="cxnSp" and any(len(node.findall("p:nvCxnSpPr/p:cNvCxnSpPr/a:"+k,N))!=1 for k in ("stCxn","endCxn")):
            raise ValueError("Free/partially attached connector: no inferred group membership for its endpoints")
        if node.xpath(".//*[@noSelect='1' or @noSelect='true' or @noUngrp='1' or @noUngrp='true']",namespaces=N):
            raise ValueError("Select unlocked artwork")
        if _metadata(_identity(node)).keys()-{"id","role"}:
            raise ValueError("Source-bound material/scene components require their own reviewed workflow")
    if edit["action"]=="group":
        if hits(edit["name"]):raise ValueError("New group name collides with an existing name or semantic ID")
        selected=[select(s) for s in edit["members"]]
        for _,n in selected:check(n)
        op={"slide":page,"group":{"name":edit["name"],"members":[{"shape_id":r["shape_id"]} for r,_ in selected]}}
        # Preflight the actual low-level operation on this isolated XML; it validates
        # stacking continuity, shape locks, animations and external native connectors.
        result=_make_group(rt,page,op["group"]);ids=result["member_ids"];gid=result["shape_id"]
    else:
        row,node=select(edit["name"])
        if not row["group"] or _identity(node).get("hidden","0") not in ("0","false"):raise ValueError("Expected one visible ordinary native group")
        for child in node:
            if _local(child) not in ("nvGrpSpPr","grpSpPr"):check(child)
        ids=_ungroup(rt,node);gid=row["shape_id"];op={"slide":page,"shape_id":gid,"ungroup":True}
    return {"parameters":edit,"source_sha256":sha256(data).hexdigest(),"group_shape_id":gid,
            "member_ids_in_saved_order":ids,"member_count":len(ids),"operations":[op]}
