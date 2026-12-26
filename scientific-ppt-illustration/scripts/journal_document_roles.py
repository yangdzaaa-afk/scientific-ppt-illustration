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
