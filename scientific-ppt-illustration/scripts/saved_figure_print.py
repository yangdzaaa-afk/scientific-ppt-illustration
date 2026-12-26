# SPDX-License-Identifier: MIT
"""Bind an explicit whole-figure export to one already attached deck, never create artwork."""
import re
import unicodedata

from route_support import figure_print_parameters

_SUBJECT = (r"(?:这[张份幅套个]|该|此|现有的?|附件(?:中|里|内)的?)?(?:科研(?:示意)?图稿?|科学图稿?|论文插图|图稿|成品图|"
            r"整页图|幻灯片|演示文稿|pptx?)(?:文件)?|这[张幅]图")
_VALUE = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
_PAGE = r"(?:第\s*\d+(?:\s*(?:页?\s*[-–—~～至到]\s*第?|、|,|和|与)\s*\d+)*\s*页|slides?\s+\d+(?:\s*(?:[-–—~]|,|and|to)\s*\d+)*)"
# Only a finite option vocabulary; unknown geometry, resampling, side effects, format choices,
# and incomplete numeric clauses must not disappear from an otherwise successful print handoff.
_TOKEN = re.compile(r"\s+|"+_PAGE+"|"+_VALUE+r"\s*(?:mm|cm|毫米|厘米|dpi)|"
    r"pdf|png|tiff?|位图|每页|整页|印刷宽度|宽度|宽|用于投稿|投稿|分辨率|"
    r"按|以|为|成|的|和|与|及|以及|或者|或|同时|输出格式|格式|[,，、;；:=+]|"
    r"\b(?:at|as|a|and|or|to|wide|width|dpi|each page|per page)\b",re.I)


def _consumed(text):
    index=0
    while index<len(text):
        m=_TOKEN.match(text,index)
        if m is None:return False
        index=m.end()
    return True


def binding(request, source=None):
    """Return declared options or a precise stop; None means this isn't a simple saved-deck job."""
    s=unicodedata.normalize("NFKC",request).strip().lower().rstrip("。.!！")
    if not s or len(s)>600:return None
    prefix=r"(?:请\s*)?(?:(?:帮我|将|把)\s*){0,2}(?:"+_SUBJECT+r")"
    m=re.fullmatch(prefix+r"(?P<pre>.*?)(?:导出|输出|另存)(?P<post>.*)",s)
    if not m:
        m=re.fullmatch(r"(?:请\s*)?(?:导出|输出|另存)\s*(?:"+_SUBJECT+r")(?P<pre>)(?P<post>.*)",s)
    if not m:
        m=re.fullmatch(r"(?:please\s+)?export\s+(?:(?:this|the|my|the attached)\s+)?"
                       r"(?:scientific\s+)?(?:figures?|illustrations?|diagrams?|artwork|slide deck|presentation|pptx)\b(?P<pre>)(?P<post>.*)",s)
    if not m:return None
    pre,post=m['pre'],m['post']
    # A preceding non-print action or explicit refusal isn't permission to export the original.
    if re.search(r"(?:不要|不再|禁止|别|勿|不必|无需)\s*$",pre):
        return {"issue":"没有肯定的整页导出指令；未执行导出。"}
    if not _consumed(pre):
        # An unresolved numeric range before the verb is still an export clarification,
        # whereas a preceding template, edit or preparation task belongs to its own route.
        leftover=_TOKEN.sub("",pre)
        if re.fullmatch(r"[0-9.\s+\-/–—~×至到]+",leftover):
            return {"issue":"印刷规格含未绑定的数字或范围，请给出唯一宽度和位图 DPI。"}
        return None
    if re.search(r"或|\bor\b",pre+post):return {"issue":"请确认唯一印刷规格和实际需要的格式，不把备选项当作同时输出。"}
    if not _consumed(post):
        return {"issue":"仅绑定整页导出。请明确唯一宽度、PDF/PNG/TIFF 格式及位图 DPI；单独确认其他操作、未识别选项或格式。"}
    try:
        options=figure_print_parameters(s)
        lengths=re.findall("("+_VALUE+r")\s*(mm|cm|毫米|厘米)",s)
        widths={round(float(n)*(10 if u in ("cm","厘米") else 1),6) for n,u in lengths}
        dpis=re.findall("("+_VALUE+r")\s*dpi",s)
        if len(widths)>1:raise ValueError("只可指定一个印刷宽度")
        if widths and not 1<=next(iter(widths))<=500:raise ValueError("宽度必须为 1–500 mm")
        if len(set(dpis))>1 or any(n not in {"300","600"} for n in dpis):
            raise ValueError("请指定同一个受支持的位图分辨率：300 或 600 dpi")
        if widths and options.get("width_mm") not in widths:raise ValueError("请写明印刷宽度，如“宽 90 mm”")
        missing=[]
        if not options.get("formats"):missing.append("输出格式（PDF / PNG / TIFF）")
        if "width_mm" not in options:missing.append("一个印刷宽度（mm 或 cm）")
        if set(options.get("formats",[]))-{"pdf"} and not dpis:missing.append("位图分辨率（300 或 600 dpi）")
        if missing:raise ValueError("请补充"+"、".join(missing))
        if source is not None and options.get("slides"):
            # Use the same one-based presentation order as the backend, before host consent.
            from zipfile import ZipFile,BadZipFile
            from lxml.etree import XMLSyntaxError
            from figure_print import _selected
            try:
                with ZipFile(source) as archive:_selected(archive,options["slides"])
            except (ValueError,KeyError,BadZipFile,XMLSyntaxError,TypeError,AttributeError) as exc:
                raise ValueError("请核对原始 PPTX 和实际存在的页码；未启动宿主或导出。") from exc
    except ValueError as exc:
        return {"issue":str(exc)}
    return {"options":options}


def followup_binding(text, source):
    """The edited copy retains the slide list. Supply only an implicit deck subject."""
    if re.search(r"附件|原稿|原文件|原图|修改前|编辑前|\b(?:original|attached|unmodified)\b",text,re.I):
        return {"issue":"该组合只打印编辑后的副本；如需导出原稿，请另行指定。"}
    bound = binding(text, source)
    if bound is None:
        remainder = re.sub(r"^\s*(?:请)?\s*(?:把|将)?\s*", "", text, count=1)
        if re.match(r"^(?:please\s+)?export\s+",remainder,re.I):
            implied = re.sub(r"^(?:please\s+)?export\s+", "Export this figure ", remainder, count=1, flags=re.I)
        else:
            # "把编辑后的图稿…" and a bare "按…导出…" both mean the first-stage artifact.
            revised = re.match(r"(?:编辑|修改)后的?(?:图稿|幻灯片|pptx?)", remainder, re.I)
            implied = "把PPT" + (remainder[revised.end():] if revised else remainder)
        bound = binding(implied, source)
    return bound or {"issue":"请明确对编辑后的整页导出哪些页、格式和印刷规格；不猜测额外操作。"}
