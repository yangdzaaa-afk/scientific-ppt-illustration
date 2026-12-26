# SPDX-License-Identifier: MIT
"""Bind one local operation on authored slide-local atom/bond anchors; never infer chemistry."""
from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
from zipfile import BadZipFile

# Admit only the re-link operation, scope and explicit preservation clauses. Unknown targets
# (e.g. a new atom), additional styling/reactions or page ranges must not disappear.
_PAGE = re.compile(r"第\s*(\d{1,5})\s*页|(?:slide|page)\s+(\d{1,5})\b", re.I)
_VERB = re.compile(r"重新(?:对齐|连接|锚定)|重连|\b(?:relink|realign|re-anchor)\b", re.I)
_MARK = re.compile(r"电子(?:流(?:动)?(?:箭头)?|箭头|标注)|鱼钩(?:箭头)?|孤对电子|\b(?:electron(?:[- ]flow)?\s+(?:arrows?|annotations?)|fishhooks?|lone[- ]pairs?)\b", re.I)
_KEEP_ZH = re.compile(r"(?:不(?:要)?(?:改|修改|更改|改变|动)|保留|保持)(?:(?:原有|现有|原)(?:的)?|分子结构|结构|其他(?:页面|页)|其它(?:页面|页)|其余(?:页面|页)|和|与|、|及|不变)+")
# Postpositive preservation, not a wildcard for arbitrary nouns or edits.
_PRESERVED = r"(?:分子结构|其他(?:页面|页)|其它(?:页面|页)|其余(?:页面|页))"
_KEEP_AFTER_ZH = re.compile(_PRESERVED + r"(?:(?:和|与|、|及)" + _PRESERVED + r")*(?:均|都)?(?:保持)?不变")
_KEEP_EN = re.compile(r"\b(?:without chang(?:ing|es to)|preserv(?:e|ing)|keep(?:ing)?)\s+(?:(?:the|original|molecular|structures?|other|slides?|and|unchanged)\b\s*)+",
                      re.I)
_VOCAB = re.compile(r"分子对象|分子框|分子|已保存|已(?!(?:有|保存))|之后|以后|后|到|原来的?|原有的?|原先的?|"
                    r"原子|化学键|键|已有的?|现有的?|保持不变|和|与|及|以及|请|把|将|当前|这份|机理图|中|上的?|的|"
                    r"\b(?:please|the|this|saved|on|in|existing|"
                    r"molecul(?:ar|es?)|frames?|to|their|original|atom(?:s)?|bond(?:s)?|anchors?|and)\b|[\s,，、;；.。!！:：]+",re.I)


def intent(request):
    s = unicodedata.normalize("NFKC", request).strip()
    if not _MARK.search(s) or not _VERB.search(s):
        return None
    pages = _PAGE.findall(s)
    if len(pages) != 1 or int(pages[0][0] or pages[0][1]) < 1:
        return {"issue": "请指定已有机理图中的唯一一页（如第 2 页），不能猜测或批量修改。"}
    tail = s
    prior_move = re.compile(r"已(?:经)?(?:被)?(?:平移|移动)|(?:平移|移动)(?:了)?(?:分子(?:对象|框)?)?(?:之|以)?后|"
                            r"\bafter\s+(?:translating|moving)\b|\b(?:frames?|molecules?)\s+(?:were|have been)\s+(?:translated|moved)\b", re.I)
    for pattern in (_KEEP_AFTER_ZH, _KEEP_ZH, _KEEP_EN, _PAGE, _VERB, _MARK, prior_move, _VOCAB):
        tail = pattern.sub(" ", tail)
    if tail.strip():
        return {"issue": "仅支持将该页已有电子标注对齐到原来的原子或键；请单独确认改结构、改锚点、改样式或其他操作。"}
    return {"slide": int(pages[0][0] or pages[0][1])}


def preflight(source, digest, edit, output=None):
    from lxml.etree import XMLSyntaxError
    from organic_links import relink
    try:
        result = relink(source, output, slide=edit["slide"], expected_sha=digest)
    except (BadZipFile, XMLSyntaxError, KeyError, IndexError, AttributeError, TypeError) as exc:
        raise ValueError("Saved mechanism PPTX or its original atom/bond bindings are missing or invalid") from exc
    if not result["updated"]:
        raise ValueError("No translated linked molecule frames on this slide; nothing to realign. No output created.")
    return result


def apply(source, target, digest, edit, binding):
    if not binding or binding.get("slide") != edit["slide"] or binding.get("source_sha256") != digest:
        raise ValueError("Rebind the source deck and slide before relinking")
    target = Path(target)
    if target.suffix.lower() != ".pptx" or target.exists() or target.is_symlink():
        raise ValueError("Supply a new PPTX destination; the source is never overwritten")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "relinked.pptx"
        report = preflight(source, digest, edit, staged)
        if report != binding or sha256(Path(source).read_bytes()).hexdigest() != digest:
            raise ValueError("The source or local geometry changed after binding")
        os.link(staged, target)
    return report
