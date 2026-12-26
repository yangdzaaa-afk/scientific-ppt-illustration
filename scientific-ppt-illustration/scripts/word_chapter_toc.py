# SPDX-License-Identifier: MIT
"""Identify standalone saved chapter TOCs, not cached lines or caption directories."""
import re
from word_story_fields import _UNSET, walk_fields

_OPERATOR=re.compile(r"^TOC(?=\s|\\|$)",re.I|re.ASCII)
_TOKEN=re.compile(r'''\s*(?:"([^"]*)"|(\\[a-z*])(?=\s|\\|"|$)|([^\s\\"]+))''',re.I|re.ASCII)
_LIMIT=4097


def _refuse(reason):
    raise ValueError("chapter_toc_scope: "+reason+"；保留原稿及所有原生域，不自动添加、删除或刷新目录。")


def _kind(tail):
    """Classify only known content selectors; quoted option values are never switches."""
    tokens=[];tail=tail.strip();pos=0
    while pos<len(tail):
        part=_TOKEN.match(tail,pos)
        if not part:_refuse("TOC 域开关或引号无法解析")
        quote,switch,bare=part.groups()
        tokens.append((bool(switch),switch[1:].lower() if switch else quote if quote is not None else bare))
        pos=part.end()
    opts={};i=0
    while i<len(tokens):
        switch,key=tokens[i];i+=1
        if not switch or key in opts:_refuse("TOC 域含有意外参数或重复开关")
        arg=None
        if i<len(tokens) and not tokens[i][0]:
            arg=tokens[i][1];i+=1
        if key in ("c","a","s"):
            valid=bool(arg and re.fullmatch(r"[^\W\d][\w-]*(?: [\w-]+)*",arg))
        elif key in ("o","n"):
            levels=re.fullmatch(r"([1-9])-([1-9])",arg or "")
            valid=arg is None or levels and levels[1]<=levels[2]
        elif key in ("u","h","z","w","x"):valid=arg is None
        elif key in ("p","d"):valid=arg is not None and len(arg)==1
        elif key=="*":valid=(arg or "").upper() in ("MERGEFORMAT","CHARFORMAT")
        else:valid=False  # custom/TC styles and bookmark subsets do not prove global chapter scope
        if not valid:_refuse("TOC 域的来源、范围或参数未获证实")
        opts[key]=arg
    caption=opts.keys() & {"a","c"}
    if len(caption)>1 or caption and opts.keys() & {"o","u"}:_refuse("TOC 域含有混合目录来源")
    return "caption" if caption else "chapter"


def chapter_toc_scope(body):
    counts={"chapter":0,"caption":0}
    def record(code,location,provisional):
        m=_OPERATOR.match(code)
        if not m:
            if _UNSET in code and "TOC".startswith(code.split(_UNSET,1)[0].upper()):
                _refuse("目录域操作符可能跨越嵌套或修订")
            return
        if location!="top" or provisional or _UNSET in code or len(code)==_LIMIT:
            _refuse("目录域位于不明外层、修订、独立内容或其指令边界无法确认")
        counts[_kind(code[m.end():])]+=1
    walk_fields(body,record,_refuse,limit=_LIMIT,strict=True)
    if counts["chapter"]>1:_refuse("已有多个可能的整篇章节目录，不能任选或自动去重")
    return counts


def explicit_refresh(request):
    """An unquoted, affirmative action clause; mentions or contradictory instructions do not open Word."""
    from route_support import unquoted_text
    text=unquoted_text(request)
    if re.search(r"不|勿|无须|无需|禁止|别|\b(?:no|without|never|skip|not|cannot)\b|n['’]t\b",text,re.I|re.S):
        return False
    return any(re.fullmatch(r"(?:请)?(?:只|仅)?(?:刷新|更新)(?:全文)?章节目录|(?:please )?(?:refresh|update) (?:only )?(?:the )?chapter table of contents",c.strip(),re.I)
               for c in re.split(r"[,，;；。.!！？?]",text))
