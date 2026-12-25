# SPDX-License-Identifier: MIT
"""Keep journal choices and bounds intact through extraction, lint and formatting."""

import re
from collections import defaultdict

# Canonical roles mirror the paragraph roles produced by manuscript_semantics so
# a parsed rule can be applied to a real DOCX.  ``canonical_role`` folds aliases.
_ROLES = {
    "running_title": r"running (?:title|head)|short(?:ened)? title|ribbon title|短标题|页眉标题|眉题",
    "subtitle": r"subtitles?|副标题",
    "figure_lettering": (
        r"figure lettering|lettering (?:in|on) (?:figures?|artwork)|"
        r"(?:axis|figure|graph) labels?|artwork|illustrations?|"
        r"图内文字|图中文字|图内|图中|坐标轴标签"
    ),
    "figure_title": r"figure titles?|图题",
    "Figure": r"figure (?:captions?|legends?)|图注",
    "table_title": r"table titles?|表题",
    "Table": r"table (?:captions?|legends?)",
    "table_footnote": r"table (?:footnotes?|notes?)|表脚注|表下注|表注",
    "heading2": r"sub[- ]?headings?|second[- ]level headings?|二级标题|小标题",
    "heading1": r"(?:section |first[- ]level )?headings?|章标题|节标题|一级标题",
    "supplementary": r"supplementary (?:text|materials?|information)|supporting information|补充材料|补充信息",
    "abstract": r"abstracts?|摘要",
    "title": r"(?:article |manuscript |paper )?title(?![ -]page)|标题|题名|篇名",
    "reference_item": r"references|bibliography|参考文献",
    "body": r"body (?:text|copy)|正文|main text|manuscript text|main body",
}
_ROLE = re.compile("|".join(f"(?<![a-z])(?P<{k}>{v})(?![a-z])" for k, v in _ROLES.items()), re.IGNORECASE)
_ALIASES = {
    "article_title": "title", "short_title": "running_title",
    "figure_caption": "Figure", "figure_legend": "Figure", "figure_title": "Figure",
    "table_caption": "Table", "table_legend": "Table", "table_title": "Table",
    "section_heading": "heading1", "subheading": "heading2",
    "main_text": "body", "body_text": "body", "references": "reference_item",
}
_FONT = re.compile(
    r"\b(?:Times New Roman|Times|Calibri|Arial|Helvetica|Cambria|Georgia|Verdana|Garamond|"
    r"Courier New|Symbol)\b|仿宋|宋体|黑体|楷体|微软雅黑|等线",
    re.IGNORECASE,
)
_BODY_RULES = {"body", "title", "running_title", "subtitle", "heading1", "heading2", "abstract",
               "Figure", "Table", "figure_title", "table_title", "reference_item"}
_COUNT_PROPERTIES = {"words", "characters", "characters_with_spaces", "references",
                     "sentences", "paragraphs", "count"}
_FORMAT_PROPERTIES = {"font_candidates", "size_pt", "line_spacing", "bold", "italic", "alignment",
                      "before_pt", "after_pt", "first_line_indent_pt", "hanging_indent_pt"}
_UNIT = {
    "font_candidates": "font", "size_pt": "pt", "line_spacing": "multiple", "words": "words",
    "characters": "characters", "characters_with_spaces": "characters_with_spaces",
    "references": "references",
}

_DASH = r"[-–—~～]"
_STEP = r"\s*(?:" + _DASH + r"\s*)?(?:or|to|and|或|至|和|/|" + _DASH + r")\s*(?:" + _DASH + r"\s*)?"
_MEASURE = re.compile(
    r"(?<![\d.])(?P<a>\d+(?:\.\d+)?)"
    r"(?:(?P<sep>" + _STEP + r")(?P<b>\d+(?:\.\d+)?))?"
    r"(?P<hy>-)?\s*"
    r"(?P<unit>pts?\b\.?|points?\b|磅|words?\b|chars?\b|characters?\b|letters?\b|"
    r"词|汉字|字符|个字|字|条|篇|references?\b)"
    r"(?P<qual>\s*\(?\s*(?:including|with|excluding|without)\s+spaces?\s*\)?|\s*含空格|\s*不含空格)?",
    re.IGNORECASE,
)
_MIN = (
    r"at least|minimum(?: of| length| size)?|no (?:smaller|less|fewer) than|"
    r"not (?:be )?(?:smaller|less|fewer) than|cannot be (?:smaller|less|fewer) than|"
    r"(?:greater|more|larger|longer) than|greater than or equal(?: to)?|≥|>=|"
    r"至少|不少于|不得少于|不小于|不得小于|不低于|不得低于|最少|最低|(?<![不得能宜要可勿])超过|"
    r"(?<![不得能宜要可勿])高于|(?<![不得能宜要可勿])大于"
)
_MAX = (
    r"at most|maximum(?: of| length| size)?|up to|no (?:larger|greater|more|longer) than|"
    r"not (?:be )?(?:larger|greater|more|longer) than|less than|fewer than|under|below|"
    r"(?:not |never )?exceed(?:ing)?|≤|<=|"
    r"至多|最多|不超|不超过|不得超过|不宜超过|不能超过|不要超过|不可超过|勿超过|上限|"
    r"不大于|不得大于|不能大于|不可大于|小于|少于|(?<![不得])低于"
)
# "no more than"/"not be more than" must not be read as the bare "more than" minimum.
_MIN = _MIN.replace(r"(?:greater|more|larger|longer) than",
                    r"(?<!not be )(?<!not )(?<!no )(?:greater|more|larger|longer) than")
_COMPARE = re.compile(_MIN + "|" + _MAX, re.IGNORECASE)
_TAIL_MAX = re.compile(r"^\s*(?:or\s+(?:fewer|less|below)\b|max(?:imum|\.)?\b|at most|"
                       r"以内|以下|或以下|或更少|及以下)", re.IGNORECASE)
_TAIL_MIN = re.compile(r"^\s*(?:or\s+(?:more|greater|above)\b|min(?:imum|\.)?\b|at least|"
                       r"以上|或以上|或更多|及以上|起)", re.IGNORECASE)

_CN_SIZES = {
    "初号": 42.0, "小初": 36.0, "一号": 26.0, "小一": 24.0, "二号": 22.0, "小二": 18.0,
    "三号": 16.0, "小三": 15.0, "四号": 14.0, "小四": 12.0, "五号": 10.5, "小五": 9.0,
    "六号": 7.5, "小六": 6.5, "七号": 5.5, "小七": 5.0, "八号": 5.0,
}
_CN_SIZE = re.compile("|".join(re.escape(k) for k in sorted(_CN_SIZES, key=len, reverse=True)))

_SPACING_TOKEN = re.compile(r"(?<![a-z])(?:single|double)(?![a-z])|单倍|一倍|双倍|两倍|二倍", re.IGNORECASE)
_SPACING_NUMBER = re.compile(r"(?<![\d.])(?:1[.,]5|[12](?:\.\d+)?|3(?:\.0+)?)(?!\d|\.\d)")
_SPACING_UNIT = re.compile(
    r"\s*[-–]?\s*(?:cm|mm|in\b|inch|pt\b|points?|磅|%|columns?|栏|页|margin|fold|次|天|周|hours?\b|min\b|dpi)",
    re.IGNORECASE,
)
_INCLUDED_ITEM = (
    r"(?:references?|bibliography|figures?|tables?|figure\s+(?:captions?|legends?|titles?)|"
    r"table\s+(?:captions?|legends?|titles?)|footnotes?|legends?|schemes?|equations?|"
    r"参考文献|图表|图注|图题|表注|表题|图|表)"
)
_INCLUDED = re.compile(
    r"(?:\b(?:including|excluding|not\s+including|plus|besides)\b\s+(?:the\s+)?|"
    r"(?:包括|包含|含|不包括|不含))\s*" + _INCLUDED_ITEM +
    r"(?:\s*(?:,|，|and|&|or|、|和|及|与)\s*" + _INCLUDED_ITEM + r")*",
    re.IGNORECASE,
)
_INHERIT = re.compile(
    r"\b(?:same|follow(?:s|ing)?|match(?:es|ing)?|identical|consistent|according)\b|"
    r"\bas\s+(?:in|for|used for)\b|同|与|按照|参照|一致|沿用",
    re.IGNORECASE,
)


def canonical_role(role):
    """Map guideline wording onto the paragraph roles produced by manuscript_semantics."""
    return _ALIASES.get(role, role)


def context_line(heading, text):
    """Retain a section or column heading when the sentence has no explicit scope."""
    if (heading and not _ROLE.search(text)
            and (_ROLE.search(heading) or re.search(r"figures?|tables?|footnotes?|图稿|表格", heading, re.IGNORECASE))):
        return f"{heading} — {text}"
    return text


def _number(value):
    value = float(value)
    return int(value) if value.is_integer() else round(value, 2)


def _sentences(text):
    return re.split(r"[\r\n]+|(?<=[。；;])|(?<=\.)\s+(?=[A-Z])", text)


def _condition(line):
    line = line.casefold()
    match = re.match(r"\s*(?:if|when|whenever|provided that|where)\b(.+?)[,，]", line)
    if match:
        return match.group(1).strip()
    match = re.search(r"\b(?:if|when|whenever|provided that)\b(.+)$", line)
    if match:
        return match.group(1).strip(" .;；")
    match = re.match(r"\s*(?:若|如果|当|如)(.+?)[,，]", line)
    return match.group(1).strip() if match else None


def _strength(line):
    line = line.casefold()
    if re.search(r"\b(?:except|unless|excluding|other than)\b|除外|例外|除非", line):
        return "exception"
    if re.search(
            r"\b(?:if|when|whenever|provided that|depending on|where|only)\b|"
            r"\b(?:for|in|at) (?:the )?(?:revis(?:ed|ion)|initial|final|accepted|resubmission)\b|"
            r"\b(?:revised|initial|accepted|final) (?:submissions?|manuscripts?|articles?|versions?)\b|"
            r"若|如果|当|针对|适用于|仅限|修回稿|初投稿|终稿", line):
        return "conditional"
    bare = _COMPARE.sub(" ", line)
    if re.search(r"\b(?:not|never|avoid|forbidden|prohibited|cannot|can't|mustn't|shouldn't)\b|"
                 r"不得|不可|不要|禁用|禁止|不宜|不使用|严禁|不允许", bare):
        return "prohibited"
    if re.search(r"\b(?:recommend(?:ed|ation|s)?|suggest(?:ed|s)?|should|preferably|preferred|"
                 r"encouraged?|ideally)\b|建议|推荐|优先|宜(?!不)|最好", line):
        return "recommended"
    if re.search(r"\b(?:may|can|optional|permitted|allowed)\b|可选|可使用|可用|可采用|允许", line):
        return "optional"
    return "required"


def _bound_prefix(line, start):
    return re.split(r"[,;，；]|\band\b|\bor\b", line[:start])[-1]


def _comparison_kind(prefix):
    if re.search(_MIN, prefix, re.IGNORECASE):
        return "minimum"
    if re.search(_MAX, prefix, re.IGNORECASE):
        return "maximum"
    return "fixed"


def _tail_kind(tail):
    if _TAIL_MAX.match(tail):
        return "maximum"
    if _TAIL_MIN.match(tail):
        return "minimum"
    return None


def _sep_kind(sep):
    text = sep.casefold()
    if re.search(r"or|或|/|versus|vs\.?", text):
        return "allowed"
    if re.search(r"\band\b|和", text):
        return "conjunction"
    return "range"


def _measure_property(unit, qual, role):
    unit = unit.casefold().rstrip(".")
    if unit in {"pt", "pts", "point", "points", "磅"}:
        return "size_pt", "pt"
    if unit in {"word", "words", "词"}:
        return "words", "words"
    if unit in {"char", "chars", "character", "characters", "letter", "letters", "字符", "汉字", "字", "个字"}:
        if qual and re.search(r"including|with|含空格", qual, re.IGNORECASE) and not re.search(
                r"excluding|without|不含", qual, re.IGNORECASE):
            return "characters_with_spaces", "characters_with_spaces"
        return "characters", "characters"
    if unit in {"条", "篇", "reference", "references"}:
        if canonical_role(role) == "reference_item":
            return "references", "references"
        return None, None
    return None, None


def _cn_size_ok(line, match):
    before = line[max(0, match.start() - 8):match.start()]
    after = line[match.end():match.end() + 8]
    if re.match(r"\s*(?:字|体|号|宋|黑|楷|仿|微软雅黑|等线)", after):
        return True
    return bool(re.search(r"(?:字号|字体|使用|采用|用|为|是|按)\s*$", before))


def _cn_sizes(line):
    rows = []
    for match in _CN_SIZE.finditer(line):
        if not _cn_size_ok(line, match):
            continue
        prefix = _bound_prefix(line, match.start())
        kind = _comparison_kind(prefix)
        if kind == "fixed":
            kind = _tail_kind(line[match.end():]) or "fixed"
        rows.append({"property": "size_pt", "kind": kind, "value": _CN_SIZES[match.group()], "unit": "pt"})
    return rows


def _measures(line, role):
    rows = []
    for match in _MEASURE.finditer(line):
        prop, unit = _measure_property(match["unit"], match["qual"], role)
        if prop is None:
            continue
        a = float(match["a"])
        b = float(match["b"]) if match["b"] else None
        if b is not None:
            values = sorted({_number(a), _number(b)})
            if len(values) == 1:
                kind, value = "fixed", values[0]
            elif _sep_kind(match["sep"]) == "allowed":
                kind, value = "allowed", values
            elif _sep_kind(match["sep"]) == "range":
                kind, value = "range", values
            elif re.search(r"\bbetween\b|\bfrom\b|介于|从", line):
                kind, value = "range", values
            else:
                kind, value = "unspecified", values
        else:
            value = _number(a)
            prefix = _bound_prefix(line, match.start())
            kind = _comparison_kind(prefix)
            if kind == "fixed":
                kind = _tail_kind(line[match.end():]) or "fixed"
            if kind == "fixed" and match["hy"] and prop == "words" and re.search(r"\b(?:a|an)\s*$", prefix):
                kind = "maximum"
        if prop == "size_pt":
            values = value if isinstance(value, list) else [value]
            if not all(4 <= v <= 96 and (2 * v).is_integer() for v in values):
                kind = "unspecified"
        row = {"property": prop, "kind": kind, "value": value, "unit": unit}
        if isinstance(value, list):
            row["values"] = value
        rows.append(row)
    return rows


def _spacing(line):
    hits = []
    for match in _SPACING_TOKEN.finditer(line):
        token = match.group()
        context = line[max(0, match.start() - 32):match.end() + 32]
        if not re.search(r"spac|行距|line|倍", context, re.IGNORECASE):
            continue
        token = token.casefold()
        if token in {"single", "单倍", "一倍"}:
            value = 1
        elif token == "double" or token in {"双倍", "两倍", "二倍"}:
            value = 2
        else:
            value = 1.5
        hits.append((match.start(), match.end(), float(value)))
    for match in _SPACING_NUMBER.finditer(line):
        if _SPACING_UNIT.match(line[match.end():]):
            continue
        if not re.search(r"line\s*spacing|行距|\bspac(?:ed|ing|e)?\b|倍|\blines?\b", line, re.IGNORECASE):
            continue
        hits.append((match.start(), match.end(), float(match.group().replace(",", "."))))
    if not hits:
        return None
    hits.sort()
    values = sorted({_number(value) for _, _, value in hits})
    if len(values) == 1:
        return "fixed", values[0]
    connectors = [line[hits[i][1]:hits[i + 1][0]] for i in range(len(hits) - 1)]
    if all(re.search(r"\bor\b|或|/|versus|vs\.?|\band\b|和", connector, re.IGNORECASE) for connector in connectors):
        kind = "allowed"
    elif all(re.search(r"\bto\b|至|" + _DASH, connector, re.IGNORECASE) for connector in connectors):
        kind = "range"
    else:
        kind = "unspecified"
    return kind, values


def _fields(line, role):
    rows = []
    fonts = list(dict.fromkeys(_FONT.findall(line)))
    if fonts and (not any(f.casefold() == "times" for f in fonts)
                  or re.search(r"\bfont|typeface|正文|字体", line, re.IGNORECASE)):
        kind = "allowed" if len(fonts) > 1 else "fixed"
        if len(fonts) > 1 and not re.search(r"\bor\b|或", line, re.IGNORECASE):
            kind = "unspecified"
        rows.append({"property": "font_candidates", "kind": kind, "value": fonts,
                     "values": fonts, "unit": "font"})
    rows.extend(_cn_sizes(line))
    rows.extend(_measures(line, role))
    spacing = _spacing(line)
    if spacing:
        kind, value = spacing
        row = {"property": "line_spacing", "kind": kind, "value": value, "unit": "multiple"}
        if isinstance(value, list):
            row["values"] = value
        rows.append(row)
    return rows


def _role_hits(line):
    return [(m.lastgroup, m.start(), m.end()) for m in _ROLE.finditer(line)]


def _inheritance(line, hits):
    """Recognise "<role> follows the same <format> as <source role>"."""
    if len(hits) < 2:
        return None
    first, last = hits[0], hits[-1]
    subject, source = canonical_role(first[0]), canonical_role(last[0])
    if subject == source or first[2] > last[1]:
        return None
    between = line[first[2]:last[1]]
    if not _INHERIT.search(between):
        return None
    properties = []
    if re.search(r"\bfonts?\b|typeface|字体", between):
        properties.append("font_candidates")
    if re.search(r"\bsizes?\b|\d+(?:\.\d+)?\s*pt|字号|磅", between):
        properties.append("size_pt")
    if re.search(r"spac|行距", between):
        properties.append("line_spacing")
    return {"role": first[0], "source": last[0], "properties": properties or ["format"]}


def _split_multi(line):
    """Split a coordinated sentence into single-role clauses when it is unambiguous."""
    parts = [part.strip(" ,，、") for part in
             re.split(r"\s+(?:and|while|whereas|but)\s+|\s*[,，、]\s*", line)]
    parts = [part for part in parts if part]
    if len(parts) < 2:
        return None
    for part in parts:
        if len(_role_hits(part)) != 1 or not _fields(part, _role_hits(part)[0][0]):
            return None
    return parts


def _simple_rows(quote, line):
    """Return (rows, roles, pending) for one clause that is not an exception."""
    scope = _INCLUDED.sub(" ", line)
    hits = _role_hits(scope)
    roles = list(dict.fromkeys(hit[0] for hit in hits))
    if len(roles) > 1:
        inherited = _inheritance(scope, hits)
        if inherited:
            strength = _strength(line)
            rows = []
            for prop in inherited["properties"]:
                row = {"role": inherited["role"], "property": prop, "kind": "unspecified", "value": None,
                       "unit": _UNIT.get(prop), "strength": strength, "source": quote, "quote": quote,
                       "inherits": inherited["source"]}
                rows.append(row)
            return rows, [inherited["role"]], strength not in {"required"}
    numeric_line = re.sub(
        r"(?<![\d.,])\d{1,3}(?:[,\u202f\u00a0 ]\d{3})+(?![\d.,]\d)",
        lambda m: re.sub(r"[,\s]", "", m[0]), line)
    fields = _fields(numeric_line, roles[0] if len(roles) == 1 else "body")
    if not fields:
        return [], roles, False
    if len(roles) > 1:
        return [], roles, True
    if ("symbol" in line.casefold() or re.search(r"e\.g\.|例如|无需|不要求|no requirement", line, re.IGNORECASE)
            or (not roles and re.search(r"figure|table|legend|footnote|表格|图例|脚注", scope))):
        return [], roles, True
    role = roles[0] if roles else "body"
    strength = _strength(line)
    if not roles and not re.search(r"manuscript|document|text|font|spacing|spaced|全文|字体|行距|字号", line, re.IGNORECASE):
        strength = "unspecified"
    pending = strength in {"conditional", "exception", "optional", "prohibited", "unspecified"} \
        or canonical_role(role) not in _BODY_RULES
    rows = []
    for field in fields:
        if field["kind"] == "unspecified":
            pending = True
        row = {"role": role, "property": field["property"], "kind": field["kind"],
               "value": field["value"]}
        if field["property"] in _COUNT_PROPERTIES and _INCLUDED.search(line):
            row["count_scope"] = "unresolved"
            pending = True
        if "values" in field:
            row["values"] = field["values"]
        row.update({"unit": field.get("unit"), "strength": strength, "source": quote, "quote": quote})
        if strength == "conditional":
            condition = _condition(line)
            if condition:
                row["condition"] = condition
        rows.append(row)
    return rows, roles, pending


def _quote_rows(quote, line):
    """Parse one sentence, splitting exception and coordinated clauses when safe."""
    match = re.search(r"(?:,\s*|\s+)(?:except(?:\s+for)?|other than)\s+", line, re.IGNORECASE)
    if match and match.start() > 0:
        left, right = line[:match.start()].strip(" ,"), line[match.end():].strip()
        left_rows, left_roles, left_pending = _simple_rows(quote, left)
        right_rows, right_roles, right_pending = _simple_rows(quote, right)
        if left_rows and right_roles:
            for row in left_rows:
                row["except_roles"] = list(dict.fromkeys(right_roles))
            return left_rows + right_rows, left_pending or right_pending or not right_rows
    rows, roles, pending = _simple_rows(quote, line)
    if not rows and len(roles) > 1:
        parts = _split_multi(line)
        if parts:
            combined, part_pending = [], False
            for part in parts:
                part_rows, _, pending = _simple_rows(quote, part)
                if not part_rows:
                    combined = None
                    break
                combined.extend(part_rows)
                part_pending = part_pending or pending
            if combined:
                return combined, part_pending
    return rows, pending


def parse(text):
    """The first result keeps legacy scalar defaults. Only constraints authorize changes."""
    evidence, review = [], []
    groups = defaultdict(list)
    for quote in dict.fromkeys(" ".join(s.split()) for s in _sentences(text)):
        if not quote or len(quote) > 1500:
            continue
        rows, pending = _quote_rows(quote, quote)
        if not rows and not pending:
            continue
        for row in rows:
            evidence.append(row)
            if (row["kind"] != "unspecified" and row["strength"] in {"required", "recommended"}
                    and not row.get("inherits")):
                groups[canonical_role(row["role"]), row["property"]].append(row)
        if pending:
            review.append(quote)
    rules = {}
    for (role, key), rows in groups.items():
        required = [r for r in rows if r["strength"] == "required"]
        active = required or rows
        # Compatible lower and upper bounds are an intersection, not two
        # contradictory prescriptions. Keep all original evidence quotes.
        if (len({r["strength"] for r in active}) == 1
                and {r["kind"] for r in active} == {"minimum", "maximum"}):
            lo = max(r["value"] for r in active if r["kind"] == "minimum")
            hi = min(r["value"] for r in active if r["kind"] == "maximum")
            if lo <= hi:
                for r in active:
                    r.update(kind="range", value=[lo, hi], values=[lo, hi])
        variants = {(r["kind"], repr(r["value"])) for r in active}
        if len(variants) != 1:
            for row in active:
                row["conflict"] = True
            review.append({"role": role, "conflict": key, "options": [r["value"] for r in active]})
        elif (role in _BODY_RULES and key not in _COUNT_PROPERTIES
              and (active[0]["kind"] == "fixed" or key == "font_candidates")):
            rules.setdefault(role, {})[key] = active[0]["value"]
    return rules, evidence, review


def accepts(value, row):
    """None means the effective value or rule cannot be established."""
    if (value is None or row.get("conflict") or row["kind"] == "unspecified"
            or row.get("inherits")):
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
    if (row.get("conflict") or row.get("strength") != "required" or row.get("inherits")
            or row["kind"] == "unspecified" or accepts(value, row)):
        return None
    if row["property"] not in _FORMAT_PROPERTIES:
        return None
    target = row["value"]
    if row["property"] == "font_candidates":
        return target
    if value is None:
        if row["kind"] == "allowed" and row["property"] == "line_spacing":
            return target[0]
        return target if row["kind"] == "fixed" else None
    if isinstance(target, list):
        return min(target, key=lambda option: abs(value - option))
    return target


def by_role(spec):
    """Explicit constraints supersede scalar fallbacks only for the same role and key."""
    result = defaultdict(dict)
    for role, fields in spec.get("roles", {}).items():
        role = canonical_role(role)
        for key, value in fields.items():
            kind = "allowed" if key == "font_candidates" else "fixed"
            result[role][key] = {"property": key, "value": value, "kind": kind, "strength": "required"}
    seen = set()
    inherited = []
    for rule in spec.get("constraints", []):
        role, key = canonical_role(rule["role"]), rule["property"]
        if rule.get("inherits"):
            inherited.append((role, rule))
            continue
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
    for role, rule in inherited:
        source_role = canonical_role(rule["inherits"])
        source = result.get(source_role, {})
        keys = list(source) if rule["property"] == "format" else [rule["property"]]
        for key in keys:
            if key not in source or key in result[role]:
                continue
            copied = dict(source[key])
            copied.update(role=role, inherited_from=source_role, strength=source[key]["strength"])
            if rule["strength"] == "recommended" and copied["strength"] == "required":
                copied["strength"] = "recommended"
            elif rule["strength"] in {"prohibited", "optional"}:
                copied["strength"] = rule["strength"]
            for extra in ("source", "quote"):
                if extra in rule:
                    copied[extra] = rule[extra]
            result[role][key] = copied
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
