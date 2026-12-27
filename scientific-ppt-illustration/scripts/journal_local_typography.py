# SPDX-License-Identifier: MIT
"""Bind an explicitly supplied role typography file, separate from JACS publication rules."""
import hashlib
import json
from pathlib import Path
import re

CANON = "按 JACS Communication 投稿要求排版正文，核查正文和 SI"
HELP = "请依次提供正文 DOCX、SI DOCX、明确指名的本地样式 JSON，例如：用本地样式 style.json 排版正文，按 JACS Communication 投稿要求核查正文和 SI。只生成审阅候选稿。"


def candidate(request, paths):
    return bool(re.search(r"JACS", request, re.I) and re.search(r"Communication|通讯|快报", request, re.I)
                and re.search(r"SI|补充材料|补充信息", request, re.I)
                and (re.search(r"(?:本地|自定义|实验室)(?:排版)?(?:样式|格式)", request)
                     or (re.search(r"排版|格式化|套用|应用", request) and
                         (".json" in request.lower() or any(p.suffix.lower() == ".json" for p in paths)))))


def bind(request, sources):
    paths = list(map(Path, sources))
    if (len(paths) != 3 or [p.suffix.lower() for p in paths] != [".docx", ".docx", ".json"]
            or paths[0].samefile(paths[1])):
        raise ValueError(HELP)
    from journal_document_roles import bind_pair
    main, si, request = bind_pair(request, paths[:2])
    name = "|".join(re.escape(s) for s in (paths[2].name, str(paths[2])))
    # Do not strip or alter the named filename; everything else must be bound
    # to this one host-free action. Positive edit clauses never match a prefix.
    ref = rf'(?:“(?-i:{name})”|"(?-i:{name})"|`(?-i:{name})`|(?-i:{name}))'
    style = rf"(?:仅|只)?(?:用|使用|按|按照|套用|应用)(?:我(?:指定|提供)的)?(?:本地|自定义|实验室)(?:排版)?(?:样式|格式)(?:文件)?\s*{ref}\s*(?:仅|只)?(?:排版|格式化)(?:主文|正文|主稿)(?:的(图注|表注))?"
    journal = r"(?:按|按照|根据)\s*JACS\s+Communication\s*(?:的)?(?:投稿要求|投稿规范|投稿指南)?"
    sep = r"\s*[,，;；]\s*"
    audit = r"(?:并|再|然后)?(?:只读)?(?:核查|检查|核对)(?:正文|主文|主稿)\s*(?:和|与|及)\s*SI"
    topic = r"(?:标题|摘要|题注|图注|图号|表号|公式编号|表格|书签|交叉引用|(?:原生\s*)?(?:Word\s*)?(?:PAGE)?REF\s*域|修订(?:状态)?|投稿前修订)"
    audit += rf"(?:\s*的\s*{topic}(?:\s*(?:、|和|及|与)\s*{topic})*)?"
    audit += rf"(?:{sep}另(?:核查|检查|核对)(?:正文|主文|主稿|SI)的(?:原生\s*)?(?:Word\s*)?(?:PAGE)?REF\s*域(?:和书签)?)?"
    protect = r"(?:不修改\s*(?:原稿|SI)|SI\s*保持不变|仅生成审阅候选稿|保留已有修订|不刷新域)"
    pattern = rf"\s*(?:请)?(?:{style}{sep}{journal}|{journal}{sep}{style}{sep})(?P<audit>{audit})(?:{sep}{protect})*[。.]?\s*"
    # Keep name case exact (even on case-insensitive hosts) before matching prose.
    match = re.fullmatch(pattern, request, re.I)
    if not match:
        raise ValueError(HELP)
    scope = re.search(style,request,re.I)[1]
    role = {"图注":"Figure","表注":"Table"}.get(scope)
    if role:
        # The author authorized one role, not every role a named file requests.
        spec=json.loads(paths[2].read_bytes().decode("utf-8-sig"))
        check_role(spec,role)
    return {**({"required_style_role":role} if role else {}), "source": str(main), "companion": str(si), "local_style": str(paths[2]),
            "review_request": "按 JACS Communication 投稿要求" + match["audit"]}


def check_role(spec,role):
    if role and (not isinstance(spec,dict) or not isinstance(spec.get("roles"),dict) or set(spec["roles"])!={role}):
        raise ValueError(f"Local style scope mismatch: the request authorizes only {role}; provide a standalone style for that role.")


def read_style(path, expected_sha, *, required_role=None):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha:
        raise ValueError("Local typography changed after binding")
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError("Duplicate local style property")
            obj[k] = v
        return obj
    spec = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
    if (not isinstance(spec, dict) or set(spec) - {"schema", "name", "roles"}
            or spec.get("schema", "scientific-manuscript-spec-v1") != "scientific-manuscript-spec-v1"
            or not isinstance(spec.get("roles"), dict) or not spec["roles"]
            or ("name" in spec and not isinstance(spec["name"], str))):
        raise ValueError("Use standalone role typography only; no inherited files, journal policy, layout or operations")
    check_role(spec,required_role)  # enforce again on the frozen, decoded execution bytes
    from manuscript_format import _format_style
    from docx import Document
    target = Document().styles["Normal"]
    for role, fields in spec["roles"].items():
        if role not in {"title", "abstract", "body", "Figure", "Table", "Scheme", "heading1", "heading2", "heading3"} or not isinstance(fields, dict):
            raise ValueError("Unsupported local role typography")
        _format_style(target, fields)
    return dict(spec, name=spec.get("name") or path.stem)
