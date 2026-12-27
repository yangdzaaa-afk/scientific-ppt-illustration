# SPDX-License-Identifier: MIT
"""Bind a read-only, named-candidate powder XRD screening to one measured trace."""
from pathlib import Path
import re
import unicodedata

BOUNDARY = "Candidate hkl/phase evidence only, never automatic phase confirmation or quantification; no figure, Origin, or PowerPoint."
HELP = "明确给出一个 2θ（度）/实测强度双列表、候选物相和辐射条件；只做 XRD 候选筛查，不拟合、不定量、不建图。"
HEAD = re.compile(
    r"(?:(?:请)?(?:只读|只|仅)(?:分析|核查|核对|筛查)(?:(?:所附|附件中|这份|这条|该)(?:的)?)?"
    r"\s*(?:原始)?\s*XRD\s*(?:原始)?(?:扫描|数据|谱图|谱线)|"
    r"(?:please )?(?:only analyze|only screen|screen only) (?:the |this |the attached )?(?:raw )?xrd (?:scan|data))", re.I)
CAND = re.compile(r"(?:候选(?:物相|相)(?:限定为|限于|为|是|[:=])|candidate phases?\s*[:=])\s*(.+)", re.I)
MATCHES = re.compile(r"(?:请)?(?:列出|报告|给出|返回)(?:(?:观测峰|实测峰)(?:与|和))?(?:候选)?(?:晶面|hkl)(?:的)?(?:匹配(?:证据|情况)?|归属证据)|report (?:candidate )?hkl matches", re.I)
VETO = re.compile(r"(?:不|不要|无需|不用)(?:作图|画图|绘图|(?:启动|打开|使用)\s*Origin(?:Pro)?|(?:生成|制作|输出)\s*(?:PPTX?|OPJU))|no (?:figures?|plots?|origin|pptx?)",re.I)


def requested(text):
    if not re.search(r"xrd",text,re.I) or not re.search(r"候选(?:物相|相|晶面)|candidate phases?|hkl match",text,re.I):
        return None
    parts=[s.strip() for s in re.split(r"[,;。\n]",unicodedata.normalize("NFKC",text).strip().rstrip(".")) if s.strip()]
    if not parts or not HEAD.fullmatch(parts[0]):
        return None
    from route_support import _DOUBLET, _RADIATION, _radiation_key
    from xrd_library import select
    names = None
    rad = None
    for clause in parts[1:]:
        if m:=CAND.fullmatch(clause):
            if names is not None:return {"issue":"只接受一组明确候选物相；不覆盖前一处声明。"}
            names=[n.strip() for n in re.split(r"、|和|与|及|\s+and\s+",m[1],flags=re.I)]
            continue
        r=re.sub(r"^(?:辐射(?:为|是|[:=])|采用|使用|radiation\s*[:=])\s*","",clause,flags=re.I)
        if (_DOUBLET.fullmatch(r) or _RADIATION.fullmatch(r) or
                re.fullmatch(r"(?:λ|波长|wavelength)\s*[:=]?\s*[.\d]+\s*(?:Å|埃|nm|angstroms?)",r,re.I)):
            if rad is not None:return {"issue":"请仅声明一次采集辐射，不合并或覆盖多种辐射条件。"}
            try:rad=_radiation_key(r)
            except ValueError as exc:return {"issue":str(exc)}
        elif not (VETO.fullmatch(clause) or MATCHES.fullmatch(clause)):
            return {"issue":HELP+" 未绑定的附加操作/条件："+clause}
    if not names or not rad:return {"issue":HELP+" 不能默认 Cu Kα 或按组成猜候选。"}
    if not all(names) or len(names)>12:return {"issue":"请指定 1–12 个明确的预存候选。"}
    records,unknown=select({"phases":names})
    if unknown or not 1<=len(records)<=12:
        return {"issue":"候选须精确匹配 1–12 张内置计算卡，不替换成相近名称、元素组成或商业卡："+", ".join(unknown)}
    return {"phases":[v["id"] for v in records],"radiation":rad}


def read_table(path, pin, spec):
    from route_support import xrd_chart_source_table
    from workflow_engine import _digest
    path=Path(path)
    if path.suffix.lower() not in {".csv",".tsv",".txt",".dat",".xy"} or path.stat().st_size>8_000_000:
        raise ValueError("Supply one small (≤8 MB) measured two-column scan, not a workbook, screenshot or project")
    if not pin or _digest(path)!=pin:
        raise ValueError("Frozen XRD scan changed before screening")
    table=xrd_chart_source_table(path,radiation=spec["radiation"])
    if _digest(path)!=pin:
        raise ValueError("Frozen XRD scan changed during inspection")
    return table


def run(path, pin, text):
    from origin_spectra import identify_scan
    from xrd_library import select, card_receipts
    spec=requested(text)
    if not spec or spec.get("issue"):
        raise ValueError((spec or {}).get("issue",HELP))
    table=read_table(path,pin,spec)
    # The exact same numerical entry used by origin_spectra.py identify.
    report=identify_scan(*table["columns"],dict(spec,top=len(spec["phases"])))
    cards,_=select({"phases":spec["phases"]})
    return dict(report,source=Path(path).name,source_sha256=pin,source_columns=table["header"],
                source_rows=table["rows"],declared_cards=card_receipts(cards),boundary=BOUNDARY)


def brief(report):
    rows=[]
    for c in report["candidates"]:
        rows.append({**{k:c[k] for k in ("id","name","status","matched_count","missing_count")},
                     "match_examples":[{k:m[k] for k in ("observed","hkl","reference","residual","shared_with")}
                                       for m in c["matched"][:5]]})
    return {**{k:report[k] for k in ("source","source_sha256","source_columns","source_rows","radiation","review_required","boundary")},
            "peaks":len(report["peaks"]),"candidates":rows,"confirmation":report["assessment"]["confirmation"],
            "unresolved_observed":len(report["assessment"]["unresolved_observed"]),
            "shared_reflections":len(report["shared_reflections"]),
            "details":"--audit-json NEW.json saves every peak, candidate match, overlap, residual and caveat; examples above are bounded."}
