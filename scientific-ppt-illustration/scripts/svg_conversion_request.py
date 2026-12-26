# SPDX-License-Identifier: MIT
"""Bound the complete authored-vector conversion intent before choosing a paint representation."""
import re


def conversion_mode(request):
    """Only an explicit conversion; do not quietly discard an additional chemistry edit."""
    # An outline is a filled, editable shape, NOT an editable centerline with
    # a native pen width. Only a complete conversion with a positive suffix
    # authorizes that trade; never strip arbitrary modifiers or extra actions.
    choice='strict'
    suffix=re.fullmatch(r'(.+?)[,，;；]\s*(?:仅)?(?:把|将)?(?:非等比|非均匀)(?:变换的?)?描边'
                        r'(?:展开|转换|转)(?:为|成)(?:独立)?可编辑轮廓[。.]?',request.strip())
    english=re.fullmatch(r'(.+?)[,;]\s*outline (?:the )?(?:nonuniform|non-uniform|affine) strokes as editable shapes[.]?',request.strip(),re.I)
    if suffix or english:request=(suffix or english)[1];choice='outline'
    compact = "".join(request.lower().split())
    zh = (r"(?:请)?(?:把|将)?(?:这张|这幅|此|这份)?(?:有机反应|反应|化学|催化)?"
          r"(?:机理图?|方案|图稿|矢量图)?svg(?:矢量图|原图|文件)?(?:原样|忠实)?"
          r"(?:转成|转换成|转换为|转为|导入为)(?:可编辑)?(?:的)?(?:原生)?(?:pptx?|powerpoint)"
          r"(?:原生对象|原生图形)?[。.]?")
    en = (r"(?:please )?(?:convert|import) (?:this |the )?(?:chemical |reaction )?"
          r"svg(?: file)? (?:to|as|into) (?:an? )?(?:editable |native ){1,2}(?:pptx?|powerpoint)"
          r"(?: shapes| deck| slide)?[.]?")
    reference = (r"(?:请)?(?:按|根据|照着)(?:这张|这幅)?(?:参考图|矢量原图|原图)(?:原样|忠实)?"
                 r"(?:复刻|重建|重绘|转换)(?:为|成)?可编辑(?:的)?(?:原生)?(?:pptx?|powerpoint)[。.]?")
    return choice if (re.fullmatch(zh,compact) or re.fullmatch(reference,compact)
                or re.fullmatch(en,request.strip(),re.I)) else None


def emf_conversion_requested(request):
    """Same bounded conversion verbs, only for an actual EMF (or a generic reference).

    Do not interpret a request naming SVG, an outline qualifier, an OLE
    project, a read-only inspection, or an additional chemistry edit as EMF
    conversion. Filename/number of sources are separately bound by the entry.
    """
    if re.search('svg',request,re.I):
        return False
    return conversion_mode(re.sub('emf','SVG',request,flags=re.I)) == 'strict'
