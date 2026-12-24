# SPDX-License-Identifier: MIT
"""Keep journal choices and bounds intact through extraction, lint and formatting."""

import re
from collections import defaultdict

_ROLES = {
    "running_title": r"running (?:title|head)|short title|短标题|页眉标题",
    "subtitle": r"subtitle|副标题",
    "figure_title": r"figure titles?|图标题",
    "figure_lettering": r"figure lettering|axis labels?|figure labels?|artwork|illustrations?|图内|图中|坐标轴",
    "table_footnote": r"table footnotes?|表脚注",
    "heading2": r"sub[- ]?headings?|二级标题|小标题",
    "heading1": r"(?:section )?headings?|章标题|一级标题",
    "supplementary": r"supplementary (?:text|materials?|information)|supporting information|补充材料",
    "abstract": r"abstracts?|摘要",
    "Figure": r"figure (?:captions?|legends?)|图注",
    "Table": r"table (?:captions?|titles?)|表题",
    "title": r"(?:article |manuscript )?title|标题",
    "reference_item": r"references|bibliography|参考文献",
    "body": r"body (?:text|copy)|正文|main text|manuscript text",
}
_ROLE = re.compile("|".join(f"(?<![a-z])(?P<{k}>{v})(?![a-z])" for k, v in _ROLES.items()), re.IGNORECASE)
_FONT = re.compile(
    r"\b(?:Times New Roman|Times|Calibri|Arial|Helvetica|Cambria|Georgia|Verdana|Garamond|Courier New|Symbol)\b|仿宋|宋体|黑体",
    re.IGNORECASE,
)
_VALUE = re.compile(
    r"(?<![\d.])(?P<a>\d+(?:\.\d+)?)"
    r"(?:\s*(?:pt|points?|磅|words?)?\s*(?P<sep>or|或|to|至|[-–—~]|and)\s*"
    r"(?P<b>\d+(?:\.\d+)?))?\s*[- ]?(?P<unit>pt\b|points?\b|磅|words?\b|字)",
    re.IGNORECASE,
)
_MIN = r"at least|minimum|no (?:smaller|less|fewer) than|not (?:less|smaller) than|≥|至少|不小于|不得低于"
_MAX = r"at most|maximum|up to|no (?:larger|greater|more|longer) than|not (?:exceed|more than)|≤|不得超过|不超过|至多"
_BODY_RULES = {"body", "title", "running_title", "subtitle", "heading1", "heading2", "abstract",
               "Figure", "Table", "reference_item"}


def context_line(heading, text):
    """Retain a section or column heading when the sentence has no explicit scope."""
    if (heading and not _ROLE.search(text)
            and (_ROLE.search(heading) or re.search(r"figures?|tables?|footnotes?|图稿|表格", heading, re.IGNORECASE))):
        return f"{heading} — {text}"
    return text


def _strength(line):
    if re.search(r"\b(?:except|unless|excluding)\b|除外|例外|除非", line):
        return "exception"
    if re.search(r"\b(?:if|when|provided that|depending on)\b|若|如果|针对|适用于", line):
        return "conditional"
    bare = re.sub(_MIN + "|" + _MAX, "", line)
    if re.search(r"\b(?:not|never|avoid|forbidden)\b|不得|不可|不要|禁用|禁止|不宜|不使用", bare):
        return "prohibited"
    if re.search(r"\b(?:recommend(?:ed|ation)?|suggest(?:ed)?|should|preferably|preferred)\b|建议|推荐|优先", line):
        return "recommended"
    if re.search(r"\b(?:may|can|optional|permitted)\b|可选|可使用|可用|可采用", line):
        return "optional"
    return "required"


def _fields(line):
    fonts = list(dict.fromkeys(_FONT.findall(line)))
    if fonts and (not any(f.casefold() == "times" for f in fonts)
                  or re.search(r"\bfont|typeface|正文|字体", line)):
        yield "font_candidates", "allowed" if len(fonts) > 1 else "fixed", fonts
    for m in _VALUE.finditer(line):
        key = "words" if m["unit"].startswith(("word", "字")) else "size_pt"
        value = float(m["a"])
        kind = "fixed"
        if m["b"]:
            kind = "allowed" if m["sep"] in {"or", "或"} else "range"
            value = sorted({value, float(m["b"])})
            if len(value) == 1:
                kind, value = "fixed", value[0]
            elif m["sep"] == "and" and "between" not in line:
                kind = "unspecified"
        else:
            prefix = re.split(r"[,;，；]|\band\b", line[:m.start()])[-1]
            if re.search(_MIN, prefix):
                kind = "minimum"
            elif re.search(_MAX, prefix):
                kind = "maximum"
            elif re.search(r"\b(?:less|smaller|fewer|more|greater|larger) than\b|[<>]", prefix):
                kind = "unspecified"
        if key == "size_pt" and not all(5 <= v <= 48 and (2*v).is_integer()
                                       for v in (value if isinstance(value, list) else [value])):
            kind = "unspecified"
        yield key, kind, value
    choices = [
        value for pattern, value in (
            (r"\bsingle(?:[- ](?:line )?spac|-?\s+or\s+double)|单倍行距", 1),
            (r"\b1\.5\s*[- ]?(?:倍|lines?|spacing|spaced|or double)", 1.5),
            (r"\bdouble[- ](?:line )?spac|双倍行距", 2),
        ) if re.search(pattern, line)
    ]
    if choices:
        if len(choices) == 1:
            yield "line_spacing", "fixed", choices[0]
        else:
            yield "line_spacing", "allowed" if re.search(r"\bor\b|或", line) else "unspecified", choices


def parse(text):
    """The first result keeps legacy scalar defaults. Only constraints authorize changes."""
    evidence, review = [], []
    groups = defaultdict(list)
    lines = re.split(r"[\r\n]+|(?<=[。；])|(?<=\.)\s+(?=[A-Z])", text)
    for quote in dict.fromkeys(" ".join(s.split()) for s in lines):
        if not quote or len(quote) > 1500:
            continue
        line = quote.casefold()
        fields = list(_fields(line))
        if not fields:
            continue
        roles = {m.lastgroup for m in _ROLE.finditer(line)}
        if (len(roles) > 1 or "symbol" in line or re.search(r"e\.g\.|例如|无需|不要求|no requirement", line)
                or (not roles and re.search(r"figure|table|legend|footnote|表格|图例|脚注", line))):
            review.append(quote)
            continue
        role = next(iter(roles), "body")
        strength = _strength(line)
        if not roles and not re.search(r"manuscript|document|text|font|spacing|spaced|全文|字体|行距", line):
            strength = "unspecified"
        pending = strength in {"conditional", "exception", "optional", "prohibited", "unspecified"} or role not in _BODY_RULES
        for key, kind, value in fields:
            if key == "font_candidates":
                value = list(dict.fromkeys(_FONT.findall(quote)))
                if len(value) > 1 and not re.search(r"\bor\b|或", line):
                    kind = "unspecified"
            if kind == "unspecified":
                pending = True
            row = {"role": role, "property": key, "kind": kind, "strength": strength, "value": value, "quote": quote}
            evidence.append(row)
            if kind != "unspecified" and strength in {"required", "recommended"}:
                groups[role, key].append(row)
        if pending:
            review.append(quote)
    rules = {}
    for (role, key), rows in groups.items():
        required = [r for r in rows if r["strength"] == "required"]
        active = required or rows
        variants = {(r["kind"], str(r["value"])) for r in active}
        if len(variants) != 1:
            for row in active:
                row["conflict"] = True
            review.append({"role": role, "conflict": key, "options": [r["value"] for r in active]})
        elif (role in _BODY_RULES and key != "words"
              and (active[0]["kind"] == "fixed" or key == "font_candidates")):
            rules.setdefault(role, {})[key] = active[0]["value"]
    return rules, evidence, review


def accepts(value, row):
    """None means the effective value or rule cannot be established."""
    if value is None or row.get("conflict") or row["kind"] == "unspecified":
        return None
    target, kind = row["value"], row["kind"]
    if row["property"] == "font_candidates":
        ok = value.casefold() in {s.casefold() for s in target}
    elif kind == "allowed":
        ok = value in target
    elif kind == "range":
        ok = target[0] <= value <= target[1]
    elif kind == "minimum":
        ok = value >= target
    elif kind == "maximum":
        ok = value <= target
    elif kind == "fixed":
        ok = value == target
    else:
        return None
    return not ok if row.get("strength") == "prohibited" else ok


def correction(value, row):
    if accepts(value, row) or row.get("conflict") or row.get("strength") != "required":
        return None
    if row["property"] == "words" or row["kind"] == "unspecified":
        return None
    target = row["value"]
    if row["property"] == "font_candidates":
        return target
    if value is None:
        if row["kind"] == "allowed" and row["property"] == "line_spacing":
            return target[0]
        return target if row["kind"] == "fixed" else None
    if isinstance(target, list):
        return min(target, key=lambda option: abs(value-option))
    return target


def by_role(spec):
    """Explicit constraints supersede scalar fallbacks only for the same role and key."""
    result = defaultdict(dict)
    for role, fields in spec.get("roles", {}).items():
        for key, value in fields.items():
            kind = "allowed" if key == "font_candidates" else "fixed"
            result[role][key] = {"property": key, "value": value, "kind": kind, "strength": "required"}
    seen = set()
    for rule in spec.get("constraints", []):
        role, key = rule["role"], rule["property"]
        fields = result[role]
        if (role, key) not in seen:
            seen.add((role, key))
            fields[key] = rule
        elif rule["strength"] == "required":
            previous = fields[key]
            if (previous["strength"] == "required"
                    and (previous.get("conflict")
                         or (previous["kind"], previous["value"]) != (rule["kind"], rule["value"]))):
                rule = dict(rule, conflict=True)
            fields[key] = rule
    return result


def paragraph_values(row):
    fmt = row["format"]
    spacing = fmt["line"]
    return {
        "line_spacing": (int(spacing) / 240 if spacing and spacing.isdigit()
                         and fmt["line_rule"] in {"auto", None} else None),
        "alignment": fmt["alignment"], "before_pt": fmt["before_pt"], "after_pt": fmt["after_pt"],
        "first_line_indent_pt": int(fmt["first_line"] or 0) / 20,
        "hanging_indent_pt": int(fmt.get("hanging") or 0) / 20,
    }
