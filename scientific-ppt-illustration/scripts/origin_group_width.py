# SPDX-License-Identifier: MIT
"""Bind one uniform line width to one existing native Origin plot group."""
import json
import math
import os
import re
from sys import platform as _PLATFORM
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory

from origin_package import digest

_GROUP = r"(?:这(?:一)?组(?:曲线|折线|谱线)|同组(?:曲线|折线|谱线)|整组(?:曲线|折线|谱线)|(?:曲线|折线|谱线)组)"
_ITEM = r"(?:原始数据|原数据|原生分组|既有分组|原有分组|原生图例|图例|其他曲线|其余曲线|其他系列|其余系列|其他图层|其余图层|其他图页|其余图页|原有配色|现有配色|配色|组色表|色表|颜色|原有坐标范围|坐标范围)"
_EDIT = r"(?:改为|改成|修改为|换成|设为|设置为|调整为|调成)"
_ACTION = r"(?:改|调|设|统一|换|加粗|加宽|变细|批量)"
BOUNDARY = ("Only the stored native line-width properties of one verified existing group are requested. "
             "The scoped edit requires ordinary worksheet-bound native lines with verifiable group color increments. Private Windows OriginPro must verify the live group, plotted worksheet ranges, group colors and "
             "preserved project, then save and reopen a new OPJU. No PPT/OLE write-back or desktop rendering here.")


def requested(text):
    s = unicodedata.normalize("NFKC", text).strip()
    if not re.search(r"origin(?:pro)?|opju?", s, re.I):
        return None
    if (re.search(r"新建|创建|绘制|画图|新画", s) and not re.search(r"已保存|保存好|已有|原有|现有|当前|opju", s,re.I)):
        return None  # Do not bind a new figure request as a saved-project edit.
    # Isolate a positive width instruction from a separate request to keep an
    # existing value. Unrecognized positive scopes must never run another JSON.
    group = r"(?:组.{0,7}(?:曲线|折线|谱线)|(?:曲线|折线|谱线).{0,5}组|按组|组内)"
    width_word = r"(?:线宽|宽度|粗细|线粗|linewidth)"
    clauses = []
    for clause in re.split("[,;。]", re.sub(r"\s+", "", s)):
        if (re.fullmatch(r"(?:并)?(?:保持|保留).{0,20}" + width_word + r".{0,8}不变", clause)
                or re.search(r"(?:现有|原有|当前|目前).{0,5}" + width_word + r"(?:为|是)", clause)
                and not re.search(_ACTION, clause)):
            continue
        clauses.append(clause)
    candidate = "".join(clauses)
    if not (re.search(group, candidate) and re.search(width_word, candidate) and re.search(_ACTION, candidate)):
        return None
    pattern = (r"(?:请\s*)?(?:(?:给我|帮我)\s*)?(?:把|将|在)?\s*(?:(?:已保存|保存好|已有)的?\s*)?"
               r"(?:Origin(?:Pro)?|OPJU)\s*(?:工程|项目|图)?\s*(?:里|中|内)?\s*的?\s*(?:把|将)?\s*"
               + _GROUP + r"\s*的?\s*(?:线宽|线条宽度)\s*(?:全部|统一|批量)?\s*"
               + _EDIT + r"\s*(\d+(?:\.\d+)?)\s*(?:pt|磅)"
               + rf"(?:\s*[,;]\s*(?:并)?(?:保留|保持)\s*{_ITEM}(?:\s*(?:和|与|及|、)\s*{_ITEM})*(?:不变)?)?\s*[。.]?")
    m = re.fullmatch(pattern, s, re.I)
    if not m or not 0.01 <= (width := float(m[1])) <= 200:
        return {"issue": "Specify one existing Origin line group and one uniform width in pt (0.01–200); no partial or unrelated edit will run"}
    return {"line_pt": width}


def selector(spec, width, source_pin):
    """Use the existing groups/members JSON, but only as evidence for the exact request."""
    if not isinstance(spec, dict):
        raise ValueError("The attached group-width selector must be a JSON object")
    data = dict(spec)
    pinned = "source_sha256" in data
    if pinned and data.pop("source_sha256") != source_pin:
        raise ValueError("The group-width selector belongs to a different saved project")
    from origin_changes import split
    parts = split(data)
    if len(parts) != 1:
        raise ValueError("Select one native group for this width edit")
    row = parts[0]
    if (set(row)-{"graph","layer","groups","linked"} or row.get("linked",False) or not isinstance(row.get("groups"), list)
            or len(row["groups"]) != 1 or not isinstance(row["groups"][0], dict)):
        raise ValueError("Attach only one unlinked native group-width edit, not axis, palette or individual plot changes")
    g = row["groups"][0]; names = g.get("datasets"); members = g.get("members")
    if (set(g) != {"index","datasets","members"} or type(g["index"]) is not int or g["index"]<0
            or not isinstance(names,list) or len(names)<2 or not all(isinstance(n,str) and n.strip() for n in names)
            or len(set(names))!=len(names) or not isinstance(members,list) or len(members)!=len(names)
            or any(not isinstance(m,dict) or set(m)!={"line_pt"} or type(m["line_pt"]) not in (float,int)
                   or not math.isfinite(m["line_pt"]) or m["line_pt"]!=width for m in members)):
        raise ValueError("Need distinct ordered datasets and exactly the requested width on every native group member")
    if not isinstance(row.get("graph"), str) or not row["graph"].strip():
        raise ValueError("An attached selector must name its exact graph page")
    return {"graph":row["graph"], "layer":row.get("layer",0), "index":g["index"], "datasets":names}, pinned


def bind(intent, source, spec, pin):
    if "issue" in intent:
        raise ValueError(intent["issue"])
    result = dict(line_pt=intent["line_pt"], selection=None, source_pinned=False)
    if source:
        path = Path(source)
        if path.suffix.lower()!=".opju" or not path.is_file():
            raise ValueError("Supply the saved native OPJU first, not a PPTX or table")
        with path.open("rb") as f:
            if f.read(5)!=b"CPYUA":
                raise ValueError("Unrecognized saved OPJU project header")
    if spec:
        spec = Path(spec)
        if spec.suffix.lower()!=".json":
            raise ValueError("Optional width selector must be an Origin edit JSON")
        result["selection"], result["source_pinned"] = selector(json.loads(spec.read_text("utf-8-sig")), intent["line_pt"], pin)
    return result


def resolve(pages, job):
    """Use actual inventory group membership, never merely a sequence of plot names."""
    candidates = []
    for page in pages:
        for layer in page["layers"]:
            plots = layer["plots"]
            for names in layer["groups"]:
                ix = [i for i in range(len(plots)-len(names)+1) if plots[i:i+len(names)]==names]
                identified = (layer["parent_layer"] is None and not layer["x_link"] and not layer["y_link"]
                              and len(names)>=2 and len(set(names))==len(names) and len(ix)==1)
                candidates.append({"graph":page["graph"], "layer":layer["layer"], "index":ix[0], "datasets":names}
                                  if identified else None)
    selected = job["selection"]
    if (not job["source_pinned"] and (len(candidates)!=1 or candidates[0] is None
                                      or selected is not None and selected!=candidates[0])):
        raise ValueError("Cannot identify one unique unlinked existing native line group; use a verified source-pinned selector")
    if selected is None and len(candidates)==1:
        selected = candidates[0]
    if selected is None or candidates.count(selected)!=1:
        raise ValueError("Selected graph, layer, member order or first plot does not match one native group")
    return selected


def extra_state(op, pages, target):
    """Freeze true native XY source/range and current color increments, not just plot labels.
    Ordinary line-only projects are supported for this scoped action; do not guess how
    an unfamiliar plot, group increment or third-party dataset would survive this edit.
    """
    from origin_peer_style import _group_colors
    fields = ("spiLensPlotX","spiLensPlotY","spiLensPlotRows","spiLensPlotUnit","spiLensPlotLabel")
    var = "spiGroupWidthProbe"
    prior = {k:op.get_lt_str(k) for k in (*fields,var)}
    try:
        # Reuse the shipped read-only XY probe, metadata mode only (no energy units/ROI assumption).
        op.set_lt_str(var,str(Path(__file__).with_name("origin_lens_range.c").resolve()))
        if op.lt_float('run.LoadOC("%(spiGroupWidthProbe$)",16)')!=0:
            raise ValueError("Cannot inspect native line worksheet bindings")
        state = {}
        selected = target["groups"][0]
        first = selected["index"]
        for name,g in pages.items():
            g.activate()
            for i,l in enumerate(g):
                l.activate(); plots=l.plot_list(); curves=[]
                for j,p in enumerate(plots):
                    if l.get_int(f"plot{j+1}.pid")!=200 or op.lt_float(f"spi_saved_lens_plot({j},0,0,0)")!=1:
                        raise ValueError("Unverified plot; group-width transaction requires ordinary worksheet-bound native lines")
                    binding = tuple(op.get_lt_str(k) for k in fields)
                    if not all(binding[:3]):
                        raise ValueError("Missing native worksheet X/Y or row range")
                    if (name==target["graph"] and i==target["layer"]
                            and first<=j<first+len(selected["datasets"])
                            and binding[1]!=selected["datasets"][j-first]):
                        raise ValueError("Selected group label is not the actual native Y dataset binding")
                    curves.append((p.name, p.group, p.colorinc, binding))
                state[(name,i)] = (curves, _group_colors(op,plots))
        return state
    finally:
        for k,v in prior.items():op.set_lt_str(k,v or "")


def execute(request, source, spec, destination, frozen, bound):
    intent = requested(request)
    if not intent or "issue" in intent or not source or not destination:
        raise ValueError("Unverified native group-width instruction")
    if digest(source.read_bytes())!=frozen[source] or spec and digest(spec.read_bytes())!=frozen[spec]:
        raise ValueError("Frozen group-width source or selector changed")
    if bind(intent, source, spec, frozen[source])!=bound:
        raise ValueError("Group width/selector differs from the frozen instruction")
    from origin_projects import edit, receipt
    journal = receipt(destination)
    if (destination.suffix.lower()!=".opju" or destination.exists() or destination.is_symlink()
            or journal.exists() or journal.is_symlink()):
        raise ValueError("Supply a new OPJU destination and undo receipt; the original project is never overwritten")
    if _PLATFORM!="win32":
        raise ValueError("Private Windows OriginPro is required for native group-width editing; no project written")
    from origin_figures import inventory
    from origin_session import origin_session
    # One private session; inventory and transactional edit use successive
    # disposable copies. edit rechecks the same source pin on its own stage.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        saved = Path(tmp)/"verified.opju"
        with origin_session() as op:
            s = resolve(inventory(source, session=op), bound)
            group = {"index":s["index"], "datasets":s["datasets"],
                     "members":[{"line_pt":bound["line_pt"]} for _ in s["datasets"]]}
            config = {"graph":s["graph"],"layer":s["layer"],"groups":[group],"source_sha256":frozen[source]}
            result = edit(source, config, saved, guard_group_width=True)
        if (digest(source.read_bytes())!=frozen[source] or spec and digest(spec.read_bytes())!=frozen[spec]
                or result["after"]!=digest(saved.read_bytes()) or json.loads(receipt(saved).read_text())!=result):
            raise ValueError("Source, selector or verified group-width output changed before publication")
        # Link only complete checked files; never truncate an existing candidate.
        os.link(receipt(saved),journal)
        try:
            os.link(saved,destination)
        except OSError:
            if journal.exists() and journal.samefile(receipt(saved)):
                journal.unlink()
            raise
        return result
