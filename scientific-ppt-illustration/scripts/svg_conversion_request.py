# SPDX-License-Identifier: MIT
"""Bound the complete authored-vector conversion intent before choosing a paint representation."""
import re


def _source_fidelity(text, *, svg_replica=True):
    """A single as-authored conversion; preservation clauses name no edits."""
    src = re.fullmatch(
        r'(?:请)?(?:把|将)(?:这张|这幅|这份|此)?'
        r'(?:(?P<subject>[\u3400-\u9fffA-Za-z0-9·-]{0,32}?)(?:示意图?|图稿|原图|矢量图|流程图|原理图|结构图))?svg(?:源文件|文件)?'
        r'(?:原样|忠实)(?P<verb>转成|转换成|转换为|转为|导入为|复刻为|复刻成)(?:一页)?'
        r'(?:原生可编辑|可编辑(?:的)?原生)(?:的)?(?:pptx?|powerpoint)'
        r'(?:[：:，,；;](?P<tail>.+?))?[。.]*',text)
    if not src or (not svg_replica and src['verb'].startswith('复刻')):return False
    # A documentary subject is not a free-form instruction slot.
    if re.search(r'不|勿|仅|先|再|另|请|改|替|删|增加|移|调|导出|分析|不要|忽略|只|叠加|还是|是否|禁止',src['subject'] or ''):return False
    return _preservation_clauses(src['tail'])


# A conjunction can be inside an authored property (实段与间隙), or it can
# separate properties. Match whole properties first; never discard an unknown
# operation. The free-text occlusion qualifier cannot consume a list separator.
_PROPERTY = (r'(?:(?:原有|原来|原图|每层)(?:的)?)?(?:分组|层级|文字|文本|标签|箭头方向|布局|构图|尺寸|(?:原)?配色|颜色|线型|图层顺序|'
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


# A component-editability phrase is a property of the *new destination*.
# It is not authority to ungroup a saved slide, trace a bitmap or edit source art.
_SVG_SOURCE_TRANSFER = (r"(?:请)?(?:把|将)?(?:这张|这幅|此|这份)?(?:有机反应|反应|化学|催化)?"
    r"(?:机理图?|方案|图稿|矢量图)?svg(?:矢量图|原图|文件)?(?:原样|忠实)?"
    r"(?:转成|转换成|转换为|转为|导入为)")
_COMPONENT = re.compile(_SVG_SOURCE_TRANSFER +
    r"(?:可(?:以)?|能(?:够)?)(?:拆(?:开|分)(?:编辑)?|分开编辑|逐个编辑)(?:的)?(?:原生)?(?:pptx?|powerpoint)"
    r"(?:[。.;；,，:：](.*?))?[。.]*")
_DASH_OBSERVATION = re.compile(r"(?:(?P<n>[1-9]|[一二两三四五六七八九])种)?虚线(?:原来)?"
    r"(?:各自的|各有各的)(?:长短|实段)(?:和|与)(?:间隔|间隙)(?:[,，](?:别|不要)变成同一种线)?")
_COMPONENT_HELP = "可把这一份 SVG 转为原生可编辑对象；附加条件未绑定。请分开说明要保持的来源属性和额外改动；没有写出文件。"


def component_request(request):
    """None: no such conversion. Otherwise consume the entire instruction or hold."""
    if len(request)>4096:return None
    text="".join(request.casefold().split())
    m=_COMPONENT.fullmatch(text)
    if not m:return None
    tail=m[1] or ""
    if not tail:return {}
    dash=_DASH_OBSERVATION.fullmatch(tail)
    if not dash and not _preservation_clauses(tail):return {"issue":_COMPONENT_HELP}
    if "虚线" not in tail:return {}
    # Several strokes may carry the same dash/gap cycle. A stated count
    # describes styles, never the number of paths and never geometry to add.
    counts=set()
    for token in re.findall(r"([1-9一二两三四五六七八九])种(?:信号)?虚线",tail):
        counts.add(int(token) if token.isascii() else "一二三四五六七八九".index(token.replace("两","二"))+1)
    if len(counts)>1:return {"issue":_COMPONENT_HELP}
    return {"dash_families":next(iter(counts),None)}


def verify_component_dashes(intent,scene):
    """Count distinct authored dash/gap cycles at slide scale, not curve objects."""
    if not intent or "dash_families" not in intent:return
    from decimal import Decimal
    styles=set()
    def walk(nodes):
        for n in nodes:
            st=n.get("style",{});dash=st.get("line_dash")
            if dash:
                pairs=tuple(Decimal(str(st["line_width"]))*v for v in dash)
                styles.add(pairs[:2] if len(pairs)==4 and pairs[:2]==pairs[2:] else pairs)
            walk(n.get("children",()))
    walk(scene["objects"])
    if not styles or (intent["dash_families"] is not None and len(styles)!=intent["dash_families"]):
        raise ValueError(f"源 SVG 可绑定的原生虚线实段/间距有 {len(styles)} 种，与要求不符；不补画或统一线型。")


def conversion_mode(request, *, svg_replica=True):
    """Only an explicit conversion; do not quietly discard an additional chemistry edit."""
    # An outline is a filled, editable shape, NOT an editable centerline with
    # a native pen width. Only a complete conversion with a positive suffix
    # authorizes that trade; never strip arbitrary modifiers or extra actions.
    component=component_request(request)
    if component is not None:return None if component.get('issue') else 'strict'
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
    zh = (_SVG_SOURCE_TRANSFER + r"(?:可编辑)?(?:的)?(?:原生)?(?:pptx?|powerpoint)"
          r"(?:原生对象|原生图形)?[。.]?")
    en = (r"(?:please )?(?:convert|import) (?:this |the )?(?:chemical |reaction )?"
          r"svg(?: file)? (?:to|as|into) (?:an? )?(?:editable |native ){1,2}(?:pptx?|powerpoint)"
          r"(?: shapes| deck| slide)?[.]?")
    reference = (r"(?:请)?(?:按|根据|照着)(?:这张|这幅)?(?:参考图|矢量原图|原图)(?:原样|忠实)?"
                 r"(?:复刻|重建|重绘|转换)(?:为|成)?(?:一页)?(?:可编辑(?:的)?(?:原生)?|原生可编辑)"
                 r"(?:的)?(?:pptx?|powerpoint)(?:[：:，,；;](.+?))?[。.]?")
    ref=re.fullmatch(reference,compact)
    return choice if (re.fullmatch(zh,compact) or _source_fidelity(compact,svg_replica=svg_replica) or (ref and _preservation_clauses(ref[1]))
                or re.fullmatch(en,request.strip(),re.I)) else None


def emf_conversion_requested(request):
    """Same bounded conversion verbs, only for an actual EMF (or a generic reference).

    Do not interpret a request naming SVG, an outline qualifier, an OLE
    project, a read-only inspection, or an additional chemistry edit as EMF
    conversion. Filename/number of sources are separately bound by the entry.
    """
    if re.search('svg',request,re.I):
        return False
    mapped=re.sub('emf','SVG',request,flags=re.I)
    return component_request(mapped) is None and conversion_mode(mapped,svg_replica=False) == 'strict'
