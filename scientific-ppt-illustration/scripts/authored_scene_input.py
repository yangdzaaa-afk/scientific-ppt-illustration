# SPDX-License-Identifier: MIT
"""A bounded, file-backed request to render an existing authored native scene as-is."""
from collections import Counter
from hashlib import sha256
import json
import re
import unicodedata
from pathlib import Path

HELP = "请附一份已编写的场景 JSON（schema_version: 1、page、objects）。此操作只按方案输出原生 PPTX，不从图片推测结构或另加效果。"
BOUNDARY = "Author-declared scene only. Preserve its geometric/style instructions; no bitmap inference, inferred chemistry, desktop activation or visual-fidelity certification."
_SOURCE = r"(?:这(?:份|个)|该|所附(?:的)?|附件(?:中|里)?的?|已有的?)?(?:(?:科研)?绘图方案|图形方案|场景(?:描述|文件|方案|配置)?|场景图稿)(?:json)?"
_OUT = r"(?:一(?:份|页|张))?(?:(?:可编辑|原生)(?:的)?){1,2}(?:pptx?|powerpoint)(?:图稿|幻灯片)?"
_VERB = r"(?:生成|导出(?:为|成)?|输出(?:为|成)?|画成|绘制成|做成|转成|转换成)"
_ZH = re.compile(r"(?:请)?(?:帮我)?(?:按(?:照)?|根据|用|把|将)"+_SOURCE+r"(?:原样|直接|照原样)?"+_VERB+_OUT,re.I)
_EN = re.compile(r"(?:please )?(?:render|export|compile|convert) (?:this|the|the supplied|the attached) (?:authored |scientific |drawing )?(?:scene|scene plan|drawing plan)(?: file| json)? (?:as|to|into) (?:an? )?(?:(?:native|editable) ){1,2}(?:powerpoint|pptx?)(?: slide| deck)?",re.I)
_PROP = r"(?:已有的?|现有的?|原有的?|原来的?|原始的?|里面的)?(?:几何(?:形状)?|分组|组|标签|标注|文字|配色|颜色|材质|纹理|前后(?:遮挡关系|顺序)|遮挡(?:关系)?|局部深度(?:遮挡)?|层次|光照|形状|样式|布局|结构|箭头|连线|晶格|轮廓)"
_PROPS = _PROP + r"(?:(?:、|和|及|与|以及)"+_PROP+r")*"
_KEEP = re.compile(r"(?:(?:请)?(?:保留|保持|沿用|不要改动?|不改动?)"+_PROPS+r"(?:不变)?|不要改动方案|不要额外美化|不另加效果|不要美化)")
_KEEP_EN = re.compile(r"(?:preserv(?:e|ing)|keep(?:ing)?) (?:its |the |original |existing )?(?:geometry|groups|labels|materials|colors|layout|occlusion|lighting)(?:(?: and |, )(?:geometry|groups|labels|materials|colors|layout|occlusion|lighting))*",re.I)


def requested(text):
    """None: another intent; False: the explicit render also requests unbound work."""
    text = unicodedata.normalize("NFKC", text).strip().rstrip("。.!！")
    if len(text)>768:return None
    clauses = [x.strip() for x in re.split(r"[,，;；。]",text) if x.strip()]
    if not clauses:return None
    compact = re.sub(r"\s+","",clauses[0]).lower()
    if m:=_ZH.match(compact):
        return m.end()==len(compact) and all(_KEEP.fullmatch(re.sub(r"\s+","",x)) for x in clauses[1:])
    if m:=_EN.match(clauses[0]):
        return m.end()==len(clauses[0]) and all(_KEEP_EN.fullmatch(x) for x in clauses[1:])
    return None


def read(path, expected):
    """Bind raw bytes as well as structural declarations. Full compiler validation stays at execution."""
    p=Path(path)
    if p.suffix.lower()!=".json" or not expected:raise ValueError(HELP)
    with p.open("rb") as f: raw=f.read(2_000_001)
    if len(raw)>2_000_000:raise ValueError("Scene exceeds the 2 MB input budget")
    if sha256(raw).hexdigest()!=expected:raise ValueError("Scene source changed; rebind the current file")
    def pairs(items):
        out = {}
        for key,value in items:
            if key in out:raise ValueError("Duplicate JSON key in scene: "+str(key)[:60])
            out[key]=value
        return out
    try: data=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=pairs)
    except (ValueError,UnicodeError,RecursionError) as e:raise ValueError("Invalid authored scene JSON: "+str(e)[:160]) from e
    if (not isinstance(data,dict) or type(data.get("schema_version")) is not int or data["schema_version"]!=1 or
            not isinstance(data.get("page"),dict) or not {"width","height"}<=data["page"].keys() or
            not isinstance(data.get("objects"),list) or not data["objects"]):raise ValueError(HELP)
    pending=[(row,1) for row in data["objects"]];counts=Counter();ids=set()
    while pending:
        row,depth=pending.pop()
        if depth>16 or len(ids)>=2000:raise ValueError("Authored scene exceeds the object/depth budget")
        if not isinstance(row,dict):raise ValueError("An authored scene object must name its id and type")
        kind,identifier=row.get("type"),row.get("id")
        if not isinstance(kind,str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}",kind) or not isinstance(identifier,str) or not identifier.strip() or len(identifier)>128 or identifier in ids:
            raise ValueError("Invalid or duplicate authored object identity/type")
        if kind.startswith("rendered_"):
            raise ValueError("This plan requests a rendered picture; select Hybrid explicitly, not a wholly native export")
        counts[kind]+=1;ids.add(identifier)
        if "children" in row:
            if kind!="group" or not isinstance(row["children"],list):raise ValueError("Only a group may declare child objects")
            pending.extend((x,depth+1) for x in row["children"])
    if len(counts)>40:raise ValueError("Unsupported number of distinct scene kinds")
    return data,{"source_sha256":expected,"declared_objects":len(ids),"declared_kinds":dict(sorted(counts.items()))}
