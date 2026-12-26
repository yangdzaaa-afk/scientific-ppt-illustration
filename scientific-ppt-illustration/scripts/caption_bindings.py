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
                start=c["title_start"] if "title_start" in c else caption_pattern.match(c["text"]).end()
                after=c["text"][start:].lstrip()
                records[(kind,c["label"].casefold())].append({
                    "document_role":role,"file":Path(index["source"]).name,
                    "source_sha256":index["source_sha256"],"paragraph":c["paragraph"],
                    "label":c["label"],**({"declaration_basis":c["declaration_basis"]} if "declaration_basis" in c else {}),
                    "declared_panels":sorted({m[1].lower() for m in _MARKER.finditer(after)}) if kind in ("Figure","Scheme") else []})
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


def journal_ref_roles(request):
    """REF evidence is opt-in in the review stage, not a formatting/protection instruction."""
    from route_support import request_documents, unquoted_text
    request = unquoted_text(request)
    wanted, excluded = set(), set()
    for clause in re.split(r"[,，;；。!?！？]|(?:并|且|同时)(?=保留|保护|不改|不刷新|不要刷新)", request):
        check = re.search(r"(?P<no>不必|不用|无需|不要|别|不)?(?:再)?\s*"
                          r"(?:核查|检查|核对|审查|校对|复核|\b(?:inspect|check|review)\b)", clause, re.I)
        if not check or not re.search(_NATIVE_REF_TERMS, clause[check.end():], re.I):
            continue
        named = set(request_documents(clause)) & {"main", "si"}
        # “与 SI 一起核查” includes the formatted main. An explicit single
        # document check does not indiscriminately expand to its companion.
        if named == {"si"} and re.search(r"(?:和|与|同|连同).{0,12}(?:一起|一并|联合)", clause):
            named.add("main")
        (excluded if check["no"] else wanted).update(named or {"main","si"})
    return wanted - excluded


def journal_field_refresh(unquoted):
    """An appended/inherited 'refresh these fields' is still an unfinished Word action."""
    if requested_field_refresh(unquoted):
        return True
    stages = re.split(r"[,，;；。!?！？]|(?:并且|并|同时|随后|然后)(?=\s*(?:刷新|更新))", unquoted)
    for s in stages:
        s = re.sub(r"^(?:(?:请|再|最后|顺便|一并)\s*)+", "", s.strip(), flags=re.I)
        if requested_field_refresh(s):
            return True
        if re.fullmatch(r"(?:刷新|更新)\s*(?:word\s*)?(?:全部|所有|这些|上述|现有)?(?:的)?(?:原生)?"
                        r"(?:域|字段)(?:缓存|结果)?(?:一下|一遍)?|"
                        r"(?:将|把)(?:这些|上述|全部|所有)(?:的)?(?:原生)?(?:域|字段)(?:缓存|结果)?(?:刷新|更新)(?:一下|一遍)?|"
                        r"(?:please\s+)?(?:refresh|update)\s+(?:all\s+|these\s+|the\s+)?(?:word\s+)?fields",s,re.I):
            return True
    return False
