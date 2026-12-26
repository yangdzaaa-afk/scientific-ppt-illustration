# SPDX-License-Identifier: MIT
"""Read-only locations for native manuscript caption citations; do not inspect or infer figure artwork."""
from collections import defaultdict
from pathlib import Path
import re

# An explicit caption enumeration, not a unit "(s)" or an incidental "see (b)".
_MARKER = re.compile(r"(?:^|[;；。：:.])\s*\(([A-Za-z])\)\s*(?=\w)")
_PANEL = re.compile(r"([sS]?\d+)([A-Za-z])$")


def catalog(documents, caption_pattern):
    records=defaultdict(list)
    for role,index,captions in documents:
        for kind,group in captions.items():
            for c in group:
                after=c["text"][caption_pattern.match(c["text"]).end():]
                records[(kind,c["label"].casefold())].append({
                    "document_role":role,"file":Path(index["source"]).name,
                    "source_sha256":index["source_sha256"],"paragraph":c["paragraph"],
                    "label":c["label"],"declared_panels":sorted({m[1].lower() for m in _MARKER.finditer(after)}) if kind in ("Figure","Scheme") else []})
    return records


def resolve(records, kind, label):
    key=(kind,label.casefold());direct=records.get(key,[])
    m=_PANEL.fullmatch(label) if kind in ("Figure","Scheme") else None
    base=(kind,m[1].casefold()) if m else None
    parents=records.get(base,[]) if base else []
    owners=list(direct)
    if m:
        # Explicitly numbered individual caption wins over an unmarked general
        # caption, but two explicit providers of the same label are ambiguous.
        owners+= [p for p in parents if m[2].casefold() in p["declared_panels"]]
    if len(owners)>1 or (not direct and len(parents)>1):
        return "ambiguous", list(direct)+list(parents), base if not direct else key
    if direct:return "exact_caption",direct,key
    if owners:return "explicit_panel",owners,base
    if not parents:return "missing",[],key
    return "parent_only_unverified",parents,base


def requested_roles(request):
    """Joint means check both, not 'check the main only, do not inspect SI'."""
    from route_support import request_documents
    if not {"main","si"}<=set(request_documents(request)):return None
    role={"main":r"(?:正文|主文|主稿|main manuscript|main text)",
          "si":r"(?:SI|补充(?:材料|信息)|supplementary (?:information|materials)|supporting information)"}
    check=r"(?:检查|核查|审核|审查|审阅|读取|查看)"
    no=r"(?:不要|不必|不用|无需|不|别)"
    excluded=set()
    for k,n in role.items():
        if re.search(no+check+r"\s*"+n+r"(?![A-Za-z])|"+n+r"\s*"+no+check,request,re.I):
            excluded.add(k)
        if re.search(r"(?:只|仅)"+check+r"\s*"+n+r"(?=\s*[,，。；;]|$|里|中)",request,re.I):
            excluded.add("si" if k=="main" else "main")
    return ("conflict" if len(excluded)==2 else "si" if "main" in excluded else "main" if "si" in excluded else "joint")


_NATIVE_REF_TERMS = r"(?:(?<![a-z0-9_])(?:pageref|ref)(?![a-z0-9_])|书签|bookmarks?\b|交叉引用|cross[- ]references?\b)"
_EXCLUDED_NATIVE_REFS = re.compile(r"(?:不必|不用|无需|不要|别|不|skip|ignore|do not|without)\s*(?:(?:检查|核查|核对|查看|校验|验证|查|看|check(?:ing)?|inspect(?:ing)?)\s*)?(?:Word\s*)?" + _NATIVE_REF_TERMS, re.I)


def native_refs_requested(text):
    return bool(re.search(_NATIVE_REF_TERMS, text, re.I) and not _EXCLUDED_NATIVE_REFS.search(text))


def requested_field_refresh(unquoted):
    """An imperative field refresh is not a read-only check of an earlier update."""
    target = r"(?:(?<![a-z0-9_])(?:SEQ|REF|PAGEREF)(?![a-z0-9_])|交叉引用|cross[- ]reference|图表(?:题注|编号)?域)"
    verb = r"^(?:(?:请|帮我|先|再|只|仅)\s*)*(?:(?:检查|核查|核对)(?:并|后再)\s*)?(?:更新|刷新)|^(?:please\s+)?(?:check\s+and\s+)?(?:refresh|update)\b"
    for clause in re.split(r"[,，;；。!?！？]", unquoted):
        clause = clause.strip()
        m = re.match(verb, clause, re.I)
        if (re.match(r"^(?:请|帮我|先|再)?(?:将|把)", clause)
                and re.search(target+r".{0,12}(?:刷新|更新)(?:一下|一遍|到当前编号)?$",clause,re.I)):
            return True
        if m and not re.match(r"(?:后|前|过|完|了|后的|是否|有没有)", clause[m.end():].lstrip()):
            if re.search(target, clause[m.end():], re.I):
                return True
    return False
