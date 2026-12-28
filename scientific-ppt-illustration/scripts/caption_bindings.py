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


_NATIVE_REF_TERMS = r"(?:(?<![a-z0-9_])(?:pageref|ref)(?![a-z0-9_])|书签|bookmarks?\b|交叉引用|cross[- ]references?\b)"
_READ = r"(?:检查|核查|核对|审核|审查|审阅|校对|复核|读取|查看|\b(?:inspect|check|review)\b)"
_NO = r"(?:不要|不必|不用|无需|别|不|do not\s+)"
_ROLES = {"main": r"(?:正文|主文|主稿|main manuscript|main text)",
          "si": r"(?:SI|补充(?:材料|信息)|supplementary (?:information|materials)|supporting information)"}


def _read_clauses(request):
    # “图注和书签” is one list. “检查两稿图注并仅核查 SI 的书签”
    # has two checks, each owning its own role words.
    return re.split(r"[,，;；。!?！？]|(?:并且|并|同时|随后|然后|且)(?=\s*(?:(?:仅|只|另|再)|"+_NO+r")*\s*(?:"
                    + _READ + r"|保留|保护|不改|不刷新|不要刷新))", request, flags=re.I)


def _local_ref_only(clause):
    """A field-only subtask is not permission to include/exclude an entire manuscript."""
    lead = re.match(
        r"^\s*(?:(?:另行|另外|另|然后|再|同时|并|但|只|仅|不要|不必|不用|无需|不|别)\s*)*"
        + _READ + r"\s*(?:" + "|".join(_ROLES.values()) + r")"
        r"(?:\s*(?:文档|文稿|里|中|内|的))*\s*", clause, re.I)
    if not lead:
        return False
    rest = clause[lead.end():]
    if not re.search(_NATIVE_REF_TERMS, rest, re.I):
        return False
    # Require the *whole* object list to be field-specific; a request not to
    # inspect SI itself or additional SI content cannot be reinterpreted.
    return not re.sub(r"原生|现有|本地|已保存|Word|PAGEREF|REF|交叉引用|书签|字段|域|缓存|结果|目标|"
                      r"[的和与及、/\s]", "", rest, flags=re.I)


def requested_roles(request):
    """Joint means check both, not 'check the main only, do not inspect SI'."""
    from route_support import request_documents, unquoted_text
    request = unquoted_text(request)
    if not {"main","si"}<=set(request_documents(request)):return None
    clauses = _read_clauses(request)
    # Only narrow a secondary field check if another affirmative clause
    # actually asks to inspect both manuscripts. Whole-document exclusions win.
    if any({"main", "si"} <= set(request_documents(c))
           and re.search(_READ, c, re.I) and not re.search(_NO + r"\s*" + _READ, c, re.I)
           for c in clauses):
        request = "；".join(c for c in clauses if not _local_ref_only(c))
    role, check, no = _ROLES, _READ, _NO
    excluded=set()
    for k,n in role.items():
        if re.search(no+check+r"\s*"+n+r"(?![A-Za-z])|"+n+r"\s*"+no+check,request,re.I):
            excluded.add(k)
        if re.search(r"(?:只|仅)"+check+r"\s*"+n+r"(?=\s*[,，。；;]|$|里|中)",request,re.I):
            excluded.add("si" if k=="main" else "main")
    return ("conflict" if len(excluded)==2 else "si" if "main" in excluded else "main" if "si" in excluded else "joint")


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


def _joint_read_object_list(request):
    """A comma before 以及 can join two objects of the same explicit read-only verb."""
    role = "(?:" + "|".join(_ROLES.values()) + ")"
    roles = role + r"(?:\s*(?:和|与)\s*" + role + r")?"
    label = r"(?:[图表]号|[图表题]注)"
    labelled = label + r"(?:\s*(?:[、和与及]|以及)\s*" + label + r")*"
    m = re.fullmatch(r"\s*(?:请)?只读" + _READ + r"\s*(?P<roles>" + roles
                     + r")\s*的\s*" + labelled + r"\s*(?P<join>[,，]\s*以及\s*)(?P=roles)\s*的\s*"
                       r"(?P<fields>[^，,。；;!?！？]+?)(?:[,，]\s*不修改原稿)?[。.]?\s*", request, re.I)
    if m and _local_ref_only("检查正文的"+m["fields"]):
        # Canonicalize the sole conjunction; any further scope or action is
        # outside this complete grammar and falls back to the unchanged parser.
        return request[:m.start("join")]+"，另核查"+request[m.end("join"):]
    return request


def journal_ref_roles(request, *, joint_read_only=False):
    """REF evidence is opt-in in the review stage, not a formatting/protection instruction."""
    from route_support import request_documents, unquoted_text
    request = unquoted_text(request)
    if joint_read_only:
        request = _joint_read_object_list(request)
    wanted, excluded, limited = set(), set(), set()
    for clause in _read_clauses(request):
        check = re.search(r"(?P<no>"+_NO+r")?(?:再)?\s*"+_READ, clause, re.I)
        if not check or not re.search(_NATIVE_REF_TERMS, clause[check.end():], re.I):
            continue
        named = set(request_documents(clause)) & {"main", "si"}
        # “与 SI 一起核查” includes the formatted main. An explicit single
        # document check does not indiscriminately expand to its companion.
        if named == {"si"} and re.search(r"(?:和|与|同|连同).{0,12}(?:一起|一并|联合)", clause):
            named.add("main")
        (excluded if check["no"] else wanted).update(named or {"main","si"})
        if (not check["no"] and len(named) == 1 and _local_ref_only(clause)
                and re.search(r"(?:只|仅)\s*"+_READ, clause, re.I)):
            # A later specific “但只检查 SI 的原生 REF 域” qualifies a broad
            # joint cross-reference check. Do not widen the expensive native audit.
            limited.update(named)
    return (wanted & limited if limited else wanted) - excluded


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
