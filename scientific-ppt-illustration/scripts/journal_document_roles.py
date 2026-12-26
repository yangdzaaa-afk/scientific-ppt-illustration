# SPDX-License-Identifier: MIT
"""Main-only journal candidate: keep an ordered pair or bind two exact declared names."""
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
