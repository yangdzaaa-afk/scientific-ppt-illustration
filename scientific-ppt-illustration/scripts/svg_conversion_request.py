# SPDX-License-Identifier: MIT
"""Bound the complete authored-vector conversion intent before choosing a paint representation."""
import re


def _source_fidelity(text):
    """A single as-authored conversion; preservation clauses name no edits."""
    src = re.fullmatch(
        r'(?:请)?(?:把|将)(?:这张|这幅|这份|此)?'
        r'(?:([\u3400-\u9fffA-Za-z0-9·-]{0,32}?)(?:示意图?|图稿|原图|矢量图|流程图|原理图|结构图))?svg(?:源文件|文件)?'
        r'(?:原样|忠实)(?:转成|转换成|转换为|转为|导入为)(?:一页)?'
        r'(?:原生可编辑|可编辑(?:的)?原生)(?:的)?(?:pptx?|powerpoint)'
        r'(?:[：:，,；;](.+?))?[。.]*',text)
    if not src:return False
    # A documentary subject is not a free-form instruction slot.
    if re.search(r'不|勿|仅|先|再|另|请|改|替|删|增加|移|调|导出|分析|不要|忽略|只|叠加|还是|是否|禁止',src[1] or ''):return False
    return _preservation_clauses(src[2])


# A conjunction can be inside an authored property (实段与间隙), or it can
# separate properties. Match whole properties first; never discard an unknown
# operation. The free-text occlusion qualifier cannot consume a list separator.
_PROPERTY = (r'(?:(?:原有|原来|原图|每层)(?:的)?)?(?:分组|层级|文字|文本|标签|箭头方向|布局|构图|尺寸|配色|颜色|线型|图层顺序|'
             r'(?:[一两二三四几多]种)?(?:信号)?虚线(?:各自)?(?:的实段与间隙)?|'
             r'(?:(?:(?![和与及])[\u3400-\u9fff]){1,8}的)?遮挡)')
_PROPERTY_LIST = re.compile(_PROPERTY+r'(?:(?:、|以及|和|与|及)'+_PROPERTY+r')*')


def _preservation_clauses(tail):
    """Allow explicit source fidelity only, not new operations or new style."""
    if not tail:return True
    clauses=re.split(r'[，,；;]|、(?=不|勿|别)',tail)
    for c in clauses:
        if c in ('不要贴整图','不要自行美化','不要贴整图或自行美化','不要栅格化','不加高光',
                 '不美化','不改科学关系','不改图中标注'):continue
        if not c.startswith('保留'):return False
        if not _PROPERTY_LIST.fullmatch(c[2:]):return False
    return True

def _source_gradient_permission(request):
    """An affirmative *final* qualifier, not a keyword anywhere in the prompt."""
    zh=(r'(.+?)[,，;；]\s*(?:'
        r'源(?:图|文件)?(?:中|里)?(?:的)?渐变(?:可(?:以)?|允许)用原生渐变(?:做|作)?(?:未校准的)?(?:视觉)?近似'
        r'|(?:仅|只)对(?:原图|源图)(?:中|里)?(?:的|已有的)?渐变使用原生渐变近似)'
        r'(?:[,，;；]\s*(?:不加高光|不新增高光|不给实色处新增高光))?[。.]?')
    en=(r'(.+?)[,;]\s*(?:approximate (?:only )?(?:the )?(?:source|existing) gradients with (?:uncalibrated )?native gradients'
        r'|allow (?:an? )?(?:uncalibrated )?native gradient approximation for (?:the )?(?:source|existing) gradients)'
        r'(?:[,;]\s*do not add highlights(?: elsewhere)?)?[.]?')
    m=re.fullmatch(zh,request.strip()) or re.fullmatch(en,request.strip(),re.I)
    return m[1] if m else None


def gradient_receipt(scene):
    """Report only source-authored gradient leaves in the compiled scene input."""
    def count(nodes):
        return sum(bool(n.get('metadata',{}).get('paint_gradient'))+count(n.get('children',())) for n in nodes)
    return {**scene['metadata']['gradient_policy'],'source_gradient_shapes':count(scene['objects']),
            'boundary':'Source gradient fills only; native interpolation is not calibrated to SVG. '
                       'No highlights added, no certified visual equivalence or rendered error bound. '
                       'After native remapping a saved stop position can differ from its SVG offset.'}


def conversion_mode(request):
    """Only an explicit conversion; do not quietly discard an additional chemistry edit."""
    # An outline is a filled, editable shape, NOT an editable centerline with
    # a native pen width. Only a complete conversion with a positive suffix
    # authorizes that trade; never strip arbitrary modifiers or extra actions.
    choice='strict'
    suffix=re.fullmatch(r'(.+?)[,，;；]\s*(?:仅)?(?:把|将)?(?:非等比|非均匀)(?:变换的?)?描边'
                        r'(?:展开|转换|转)(?:为|成)(?:独立)?可编辑轮廓[。.]?',request.strip())
    english=re.fullmatch(r'(.+?)[,;]\s*outline (?:the )?(?:nonuniform|non-uniform|affine) strokes as editable shapes[.]?',request.strip(),re.I)
    gradient=_source_gradient_permission(request)
    if gradient is not None:
        if re.search(r'像素(?:级)?(?:精确|精准)|逐像素(?:还原|一致|匹配)|(?:精确|精准)(?:校色|还原|复原|匹配)|零误差|无损',gradient):return None
        request=gradient;choice='native-approximation'
    elif suffix or english:request=(suffix or english)[1];choice='outline'
    compact = "".join(request.lower().split())
    zh = (r"(?:请)?(?:把|将)?(?:这张|这幅|此|这份)?(?:有机反应|反应|化学|催化)?"
          r"(?:机理图?|方案|图稿|矢量图)?svg(?:矢量图|原图|文件)?(?:原样|忠实)?"
          r"(?:转成|转换成|转换为|转为|导入为)(?:可编辑)?(?:的)?(?:原生)?(?:pptx?|powerpoint)"
          r"(?:原生对象|原生图形)?[。.]?")
    en = (r"(?:please )?(?:convert|import) (?:this |the )?(?:chemical |reaction )?"
          r"svg(?: file)? (?:to|as|into) (?:an? )?(?:editable |native ){1,2}(?:pptx?|powerpoint)"
          r"(?: shapes| deck| slide)?[.]?")
    reference = (r"(?:请)?(?:按|根据|照着)(?:这张|这幅)?(?:参考图|矢量原图|原图)(?:原样|忠实)?"
                 r"(?:复刻|重建|重绘|转换)(?:为|成)?(?:一页)?(?:可编辑(?:的)?(?:原生)?|原生可编辑)"
                 r"(?:的)?(?:pptx?|powerpoint)(?:[：:，,；;](.+?))?[。.]?")
    ref=re.fullmatch(reference,compact)
    return choice if (re.fullmatch(zh,compact) or _source_fidelity(compact) or (ref and _preservation_clauses(ref[1]))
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
