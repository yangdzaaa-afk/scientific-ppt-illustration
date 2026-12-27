# SPDX-License-Identifier: MIT
"""Bind supplied Word document roles without inferring them from scientific content."""
from pathlib import Path
import re

_HINTS = {
    "main": {"main", "manuscript", "main manuscript", "main text", "正文", "主文", "主稿"},
    "si": {"si", "supplement", "supplementary information", "supporting information",
           "supplementary material", "supplementary materials", "补充材料", "补充信息"},
}
_HELP = "正文与 SI 的身份不明或文件名与指定角色相反，不生成候选。请核对两份文件、使用可区分的名称，并按正文、SI 的顺序提供。"


def _hint(path):
    stem = re.sub(r"[-_\s]+", " ", path.stem.casefold()).strip()
    return next((role for role, names in _HINTS.items() if stem in names), None)


def verify_pair(main, supplement):
    """Filenames may invalidate a role, never silently authorize swapping a pair."""
    main, supplement = Path(main), Path(supplement)
    if (_hint(main) == "si" or _hint(supplement) == "main" or main.samefile(supplement)
            or main.name.casefold() == supplement.name.casefold()):
        raise ValueError(_HELP)
    # Two independent paths to byte-identical manuscripts do not establish two roles.
    # Skip file IO when sizes differ; stream rather than loading both packages.
    if main.stat().st_size == supplement.stat().st_size:
        with main.open("rb") as a, supplement.open("rb") as b:
            while (chunk := a.read(65536)) == b.read(65536):
                if not chunk:
                    raise ValueError(_HELP)


def bind_pair(request, docs):
    a, b = docs
    def literal(name):
        # Case-exact even where the surrounding source-role words are not.
        s = re.escape(name)
        return rf'(?-i:{s}|“{s}”|"{s}"|`{s}`)'
    labels = {"main":r"(?:正文|主文|主稿)", "si":r"(?:SI|补充材料|补充信息)"}
    matches = []
    for main, si in ((a, b), (b, a)):
        terms = {role:labels[role] + r"\s*[:：=]\s*" + literal(path.name)
                 for role, path in (("main", main), ("si", si))}
        for first, second in (("main", "si"), ("si", "main")):
            m = re.match(r"^\s*" + terms[first] + r"\s*[,，;；]\s*" + terms[second] +
                         r"\s*[,，;；。]\s*", request, re.I)
            if m:
                matches.append((main, si, request[m.end():]))
    if len(matches) > 1:
        raise ValueError(_HELP)
    main, si, remaining = matches[0] if matches else (a, b, request)
    try:
        verify_pair(main, si)
    except ValueError as error:
        raise ValueError(f"{error} 本地样式排版请求也可在开头写“正文=正文文件名，SI=补充材料文件名；”。") from error
    return main, si, remaining

def comparison_pair(request, paths):
    """Ordinary CLI is before/after. Explicit attachment ordinals or role=name take precedence."""
    if len(paths) != 2 or any(Path(p).suffix.lower() != ".docx" for p in paths):
        raise ValueError("Word 版本对照需要且只需要两份 DOCX，按旧稿、新稿提供，或明确指定两份附件的角色。")
    slots = {}
    def assign(role, index):
        if ((role in slots and slots[role] != index)
                or (1-role in slots and slots[1-role] == index)):
            raise ValueError("新旧稿角色矛盾；请核对两份附件，不猜测比较方向。")
        slots[role] = index
    roles = r"旧稿|旧版|原稿|新稿|新版|修订稿"
    if re.search(r"(?:第[一二12](?:份|个)(?:附件|文件|文稿)?\s*(?:不|非|并非)|"
                 r"(?:不|不要|别|禁止)(?:把|将)第[一二12](?:份|个))[^，,。；;]{0,8}(?:"+roles+r")", request):
        raise ValueError("请直接肯定地指定哪份是旧稿、哪份是新稿，不从否定描述推断方向。")
    def key(word):
        return int(word in {"新稿", "新版", "修订稿"})
    for number, role in re.findall(r"第([一二12])(?:份|个)(?:附件|文件|文稿)?\s*(?:是|为|作为|[=：:])\s*("+roles+r")", request):
        assign(key(role), int(number in {"二","2"}))
    for match in re.finditer(r"("+roles+r")\s*[=：:]\s*", request):
        tail = request[match.end():]
        hits = []
        for i, path in enumerate(paths):
            name = re.escape(Path(path).name)
            if re.match(r'(?:“'+name+'”|"'+name+'"|`'+name+'`|'+name+r')(?=$|[\s，,。；;])', tail):
                hits.append(i)
        if len(hits) != 1:
            raise ValueError("新旧稿文件名须准确、区分大小写并唯一对应附件；或按旧稿、新稿顺序上传。")
        assign(key(match[1]), hits[0])
    old = slots[0] if 0 in slots else (1-slots[1] if 1 in slots else 0)
    return paths[old], paths[1-old]


# A name declaration is input metadata, not a journal, manuscript type or
# instruction (e.g. “Science Review REF.docx”). Syntax alone authorizes no read.
_LINT_ROLE = r"(?:正文|主文|主稿|SI|补充材料|补充信息)"
_DOC_NAME = r'(?:“[^”\n]{1,255}”|"[^"\n]{1,255}"|`[^`\n]{1,255}`|[^,，;；。\n]{1,255}?\.docx)'
_TERM = _LINT_ROLE + r"\s*[:：=]\s*" + _DOC_NAME
_LINT_PREFIX = re.compile(r"^\s*"+_TERM+r"\s*[,，;；]\s*"+_TERM+r"\s*[,，;；。]\s*", re.I)
_LINT_DECL = re.compile(r"(?:^|[,，;；。])\s*"+_LINT_ROLE+r"\s*([:：=])", re.I)
_LINT_HELP = "联合检查需要两份不同 DOCX；默认依次传正文、SI。显式声明请在开头写“正文=实际文件名，SI=实际文件名；”，只允许另外一份规则 JSON。"


def lint_text(request):
    match = _LINT_PREFIX.match(request)
    return request[match.end():] if match else request


def lint_declaration(request):
    from route_support import unquoted_text
    # “正文：检查标题” is ordinary prose; “正文=Missing.docx” is a role
    # declaration even if the name is unknown. Do not inspect a quoted example.
    for match in _LINT_DECL.finditer(unquoted_text(request)):
        if match[1] == "=":
            return True
        value = re.match(_DOC_NAME+r"(?=\s*[,，;；。]|\s*$)", request[match.end():].lstrip(), re.I)
        if value and value[0].strip('“”"`').lower().endswith((".docx", ".json")):
            return True
    return False


def lint_roles(request):
    from caption_bindings import requested_roles
    from route_support import request_documents, unquoted_text
    rest = lint_text(request)
    if rest == request:
        scope=requested_roles(request)
        if scope is not None:return scope
        # “只读检查 SI 的…REF” identifies the sole doc, without requiring
        # “不要读主文”. Do not infer its identity from a topic or quoted text.
        from caption_bindings import native_refs_requested
        task=unquoted_text(request)
        named=set(request_documents(task)) & {"main","si"}
        if (len(named)==1 and native_refs_requested(task) and not re.search(r"(?:不要|禁止|不要再|别|不必|无需)\s*(?:只读|仅|只)(?:检查|核查|核对)",task) and re.search(
                r"(?<!不)(?:只读|仅|只)(?:检查|核查|核对)(?:这份|所附)?\s*(?:Word\s*)?"
                r"(?:主文|正文|主稿|补充材料|补充信息|SI)(?![a-z])",task,re.I)):
            return named.pop()
        return None
    rest = unquoted_text(rest)
    named = set(request_documents(rest)) & {"main", "si"}
    # File declarations do not override a single-document or excluded-part request.
    if len(named) == 1:
        return named.pop() if not re.search(r"(?:不要|不|无需|别)(?:检查|读取|核查|核对)", rest) else "conflict"
    return requested_roles(rest) if named else "joint"


def bind_lint_single(request, role, paths):
    """Text declares the single role; known contrary filenames veto, never select a substitute."""
    paths=list(map(Path,paths))
    if lint_declaration(request):raise ValueError("两稿身份声明不能替代只检查一稿的明确选取。")
    if role not in {"si","main"} or not paths or paths[0].suffix.lower()!=".docx":
        raise ValueError("只附所选角色的一份 DOCX；不会读取排除的稿件。")
    if _hint(paths[0]) not in (None,role):
        raise ValueError(f"请求只检查 {role}，但文件名 {paths[0].name!r} 明确指向另一角色；请提供正确稿件。")
    if len(paths)>1:
        # A supplied rules file may guide the existing linter, but a second
        # manuscript or competing named journal/profile cannot be substituted.
        from route_support import unquoted_text
        q=unquoted_text(request)
        if (len(paths)!=2 or paths[1].suffix.lower()!=".json" or not re.search(r"(?:所附|附件|提供的|本地)(?:的)?(?:规则|规范|样式|\s*JSON)",q,re.I)):
            raise ValueError("单稿检查请仅提供选中的 DOCX；只有明确要求的本地规则 JSON 可另附。")
        from journal_library import lint_profile
        if lint_profile(q,part=role):
            raise ValueError("请明确选择期刊规则或本地 JSON，不将两套要求静默替换或合并。")
        import json
        rule=paths[1]
        if rule.stat().st_size>2_097_152:raise ValueError("本地规则超出 2 MiB；请提供独立的单稿规则。")
        payload=json.loads(rule.read_text("utf-8-sig"))
        if (not isinstance(payload,dict) or not isinstance(payload.get("provenance",{}),dict)
                or payload.get("provenance",{}).get("part") not in (None,role)
                or "supplement_spec" in payload or "extends" in payload):
            raise ValueError("请提供与所选稿件角色一致的独立规则，不隐式读取父规则或另一稿的规则。")
    return paths[0],paths[1] if len(paths)==2 else None


def bind_lint_pair(request, paths):
    from route_support import unquoted_text
    paths = [Path(p).resolve(strict=True) for p in paths]
    docs = [p for p in paths if p.suffix.lower() == ".docx"]
    specs = [p for p in paths if p.suffix.lower() == ".json"]
    if (len(docs) != 2 or len(specs) > 1 or len(paths) != 2+len(specs)
            or len(set(paths)) != len(paths) or docs[0].samefile(docs[1])):
        raise ValueError(_LINT_HELP)
    rest = lint_text(request)
    if lint_declaration(rest):
        raise ValueError(_LINT_HELP)  # malformed, incomplete, repeated or misplaced declaration
    if rest != request:
        main, si, parsed = bind_pair(request, docs)
        if parsed != rest or not rest.strip():
            raise ValueError(_LINT_HELP)
        basis = "explicit exact main/SI filenames"
    else:
        if paths[:2] != docs:
            raise ValueError(_LINT_HELP)
        # Different files, even byte-identical independent copies, may be checked
        # under different policies using the established read-only positional contract.
        main, si = docs
        basis = "explicit positional order"
    # One supplied spec may itself define an independent supplement_spec.
    # The runner cannot merge it with *another explicitly requested* catalog.
    if specs:
        task = unquoted_text(rest)
        if (re.search(r"同时|分别|两套", task) and re.search(r"内置|离线(?:期刊|目录)|目录(?:规则|规范)", task)
                and re.search(r"(?:所附|本地|附件)(?:的)?(?:规则|规范|样式|\s*JSON)", task, re.I)
                and not re.search(r"(?:不使用|不用|不采用|不按|排除|忽略)(?:该|所附|本地|内置|离线)", task)):
            raise ValueError("本次只能按一份明确规则源联合核查：请选择内置期刊规范或提供的 JSON，不能声称已合并两份独立规范。")
    return main, si, (specs[0] if specs else None), basis
