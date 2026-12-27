# SPDX-License-Identifier: MIT
"""Recognize a bounded, ordered reconstruction and two dependent revisions.

The parser never executes edits. An unclear delivery list is not three orders.
"""
import re

_VERBS = r'(?:change|recolou?r|rename|replace|move|resize|shorten|lengthen|rotate|scale|remove|hide|enlarge|reduce)'
_KEEP = re.compile(r'(?:[.;!]\s*|\band\s+)(?:please\s+)?(?:keep|save|retain|preserve)\s+(?:that|the|this)\s+(?:original(?:\s+(?:version|copy|deck))?|first\s+(?:version|copy|deck))\s*[.;!,]', re.I)
_SECOND = re.compile(r'[.;!,]\s*(?:for|in|as)\s+(?:a|the)\s+(?:separate\s+)?(?:second\s+(?:version|copy|deck)|version\s+(?:two|2))\s*,?\s*(?:please\s+)?'+_VERBS+r'\b', re.I)
_NEXT = re.compile(r'[.;!]\s*(?:then|next),?\s+(?:(?:starting|working)\s+(?:with|from)|from)\s+(?P<base>(?:that|this|the)\s+(?:[\w-]+\s+){0,4}(?:version|copy|deck))\s*,\s*(?:please\s+)?'+_VERBS+r'\b', re.I)
# Only a direct imperative at the end can certify the delivery list, not a
# substring of "need not show", a draft caption or a subsequent override.
_DELIVER = re.compile(r'(?:[.;!,]\s*|\band\s+)(?:please\s+)?(?:show(?:\s+me)?|let\s+me\s+see|return|provide|deliver|save)\s+(?:all\s+)?(?:three|3)\s+(?:(?:separate|editable|PowerPoint|PPTX?)\s+){0,2}(?:versions|copies|decks|files)\b(?:\s+separately)?\s*[.!]?\s*$', re.I)
_RESTRICT = re.compile(r"\b(?:only|just)\s+(?:the\s+)?(?:first|second|third|original|final|last)\b|\b(?:fourth|version\s+4)\b|\b(?:do\s+not|don['’]t|never|need\s+not)\s+(?:\w+\s+){0,2}(?:deliver|save|provide|show|return)\b", re.I)
_ZACT = r'(?:(?:只|仅)?(?:把|将)[^，,。；;！!？?]{1,40}?(?:改成|改为|改名|重命名|移到|移至|下移|上移|缩短|加长|旋转|放大|缩小|删除)|(?:只|仅)?(?:修改|更改|移动|缩短|加长|旋转|放大|缩小|重命名|删除))'
_ZKEEP = re.compile(r'[，,。；;！!]\s*(?:请)?(?:保留|保存|另存)(?:这份|该)?(?:原始版本|第一版|原稿|原版)\s*[，,。；;！!]')
_ZSECOND = re.compile(r'[，,。；;！!]\s*(?:在)?(?:第二版|第2版)(?:中|里)?[，,]?\s*'+_ZACT)
_ZNEXT = re.compile(r'[，,。；;！!]\s*(?:然后|接着|随后)[，,]?\s*(?:从|基于|以)(?P<base>[^，,。；;！!？?]{0,15}?(?:版本|版|原稿))(?:为基础|继续|开始|出发)?[，,]\s*'+_ZACT)
_ZDELIVER = re.compile(r'[，,。；;！!]\s*(?:最后[，,]?)?(?:请)?(?:分别)?(?:交付|给我|提供|保存|返回|发给我)(?:全部|所有|这)?(?:三|3)(?:(?:份|个)(?:独立|单独|可编辑|的|\s|PPTX?|PowerPoint){0,4}(?:文件|版本)|(?:份|个)?版本)\s*[。！!]?\s*$', re.I)
_ZRESTRICT = re.compile(r'(?:只|仅)(?:需|要)?(?:交付|给我|提供|保存|保留|返回|发给我)|(?:不要|不用|不必|无需|(?<!分)别)(?:再|分别)?(?:交付|给我|提供|保存|返回|发给我)|第四版|第4版')
_FINAL = re.compile(r'(?:[.;!,]\s*|\band\s+)(?:please\s+)?(?:(?:return|provide|deliver|show(?: me)?)\s+(?:only|just)|(?:only|just)\s+(?:return|provide|deliver|show(?: me)?))\s+(?:the\s+)?(?:final|last)\s+(?:version|file|copy|deck)\s*[.!]?\s*$', re.I)
_NEG_THREE = re.compile(r"(?:need\s+not|do\s+not|don['’]t|never)\s+(?:show(?:\s+me)?|return|deliver|provide)\s+(?:all\s+)?(?:three|3)\s+(?:versions|copies|decks|files)\b", re.I)
_OTHER_DELIVERY = re.compile(r'\b(?:show|see|return|provide|deliver|save|send)\b', re.I)
_ZFINAL = re.compile(r'[，,。；;！!]\s*(?:请)?(?:只|仅)(?:需|要)?(?:交付|给我|提供|返回|发给我)(?:最后一版|最终版|最终版本|第三版|第3版)\s*[。！!]?\s*$')
_ZNEG_THREE = re.compile(r'(?:不必|不要|不用|无需|(?<!分)别)(?:分别)?(?:交付|给我|提供|返回|发给我)(?:全部|这)?(?:三|3)(?:份文件|个版本|份版本)')
_ZOTHER_DELIVERY = re.compile(r'交付|给我|提供|保存|返回|发给我')
_COLORS = {'plum','orange','purple','red','blue','green','yellow','gray','grey','brown','black','white','pink','teal'}

def _prior(base, second, chinese):
    """Use complete qualifiers, never a word contained inside a negation."""
    if chinese:
        if base in {'原版','原稿','原始版本','第一版','第1版'}:
            return 'version_1'
        if base in {'第二版','第2版','这版','该版本','这个版本','刚修改的版本'}:
            return 'version_2'
        color = re.fullmatch(r'([\u4e00-\u9fff]{1,4}色)版(?:本)?', base)
        if color and re.search(r'(?:改成|改为)'+re.escape(color[1])+r'\s*[。；;！!]?\s*$', second):
            return 'version_2'
    else:
        determiner, *qualifiers, _ = base.casefold().split()
        qualifier = ' '.join(qualifiers)
        if qualifier in {'original','first','initial','unedited'}:
            return 'version_1'
        if qualifier in {'second','edited','modified','recolored','recoloured'} or (not qualifier and determiner in {'this','that'}):
            return 'version_2'
        if qualifier in _COLORS and re.search(r'\bto\s+'+re.escape(qualifier)+r'\s*[.;!]?\s*$', second, re.I):
            return 'version_2'
    return 'confirm_named_prior_version'

def intent(request):
    """Return (three literal work stages, authorized delivery scope), or None."""
    from route_support import unquoted_text
    if not isinstance(request, str) or len(request)>4096:
        return None
    s = unquoted_text(request)
    zh = bool(re.match(r'^\s*(?:请)?(?:按|照着|根据|参照|把|将|重建|重绘|复刻)', s))
    if zh:
        if re.search(r'如果|假设|示例|举例|是否|[?？]', s):
            return None
        keep = _ZKEEP.search(s)
        producer = s[:keep.start()] if keep else ''
        if re.search(r'(?:不要|不用|不必|无需|并非|禁止|别)(?:再|整图|原样)?(?:重建|重绘|复刻|重画)', producer):
            return None
        if not all(re.search(p, producer, re.I) for p in ('参考图|这张图','重建|重绘|复刻|重画','可编辑','PPTX?|PowerPoint')):
            return None
        second_re, next_re, deliver_re, restrict_re = _ZSECOND, _ZNEXT, _ZDELIVER, _ZRESTRICT
    else:
        if (not re.match(r'^\s*(?:please\s+)?(?:remake|make|rebuild|reconstruct|recreate|draw|reproduce)\b', s, re.I)
                or re.search(r'\b(?:hypothetical|if|might|whether|example)\b|[?？]', s, re.I)):
            return None
        keep = _KEEP.search(s)
        producer = s[:keep.start()] if keep else ''
        if not all(re.search(p, producer, re.I) for p in (r'\beditable\b',r'\b(?:PowerPoint|PPTX?)\b',r'\breference\b|\b(?:this|the attached)\s+(?:figure|image|diagram)\b')):
            return None
        second_re, next_re, deliver_re, restrict_re = _SECOND, _NEXT, _DELIVER, _RESTRICT
    if not keep:
        return None
    second = second_re.search(s, keep.end()-1)
    third = next_re.search(s, second.end()) if second else None
    if not third:
        return None
    i, j = second.start()+1, third.start()+1
    tail = s[third.end():]
    override = re.search(r'\b(?:instead|ignore|cancel)\b|改为只|取消|改为仅', s, re.I)
    scope = 'all_three' if deliver_re.search(tail) and not restrict_re.search(s) and not override else 'confirm_requested_files'
    # "Need not show all three. Return only the final deck" specifies one
    # delivery, but still requires the intermediate work. Conflicting positive
    # instructions or unfamiliar alternatives stay unresolved.
    final = (_ZFINAL if zh else _FINAL).search(tail)
    if final and not override:
        prefix = (_ZNEG_THREE if zh else _NEG_THREE).sub('', tail[:final.start()])
        if not (_ZOTHER_DELIVERY if zh else _OTHER_DELIVERY).search(prefix):
            scope = 'final_only'
    prior = _prior(third['base'], s[i:j], zh)
    stages = [dict(request=request[lo:hi].strip(),route=route,version='version_'+str(n),input_from=source)
              for n,(lo,hi,route,source) in enumerate(((0,i,'reference_figure_reconstruction','reviewed_reference_plan'),
                      (i,j,'figure_local_revision','version_1'),(j,len(request),'figure_local_revision',prior)),1)]
    return stages, scope

def pending(request):
    """Only report separate requested copies when the request actually affirms them."""
    result = intent(request)
    return result[0] if result and result[1]=='all_three' else None

# A shorter pair is not an instance of the three-copy grammar. Match only an
# affirmative artifact boundary plus a concrete edit, never arbitrary "then".
_PAIR_EN = re.compile(r'(?:[.;!]\s*|\s+and\s+)(?P<next>(?:then|next),?\s+(?:please\s+)?(?:make|create|save|provide|deliver)\s+(?:a|the)\s+(?:separate\s+)?second\s+(?:version|copy|deck|file)\s+(?:by\s+)?(?P<action>changing|recolou?ring|renaming|moving|resizing|shortening|rotating|replacing|in\s+which\s+the\s+only\s+change\s+is)\b)', re.I)
_PAIR_ZH = re.compile(r'[，,；;。！!]\s*(?P<next>(?:然后|接着|随后|再)(?:再)?(?:制作|做|生成|另存)(?:一份|一个)?第二(?:版|份(?:文件|副本))[，,：:]\s*(?P<action>(?:只|仅)?(?:把|将|修改|更改|移动|替换|缩短|旋转|调整)))')
_PAIR_OTHER = re.compile(r'\b(?:third|fourth|instead|cancel|unless|if|hypothetical|example|later|optional)\b|[?？]|第三版|第四版|如果|取消|示例|日后|(?:[.;!]\s*|\band\s+)(?:then|next)\b|[。；！]\s*(?:然后|接着|随后)', re.I)

# Only an explicit terminal deliverable clause can be removed from the edit
# instruction. Never discard extra prose or extra edits after it.
_PAIR_FINAL_EN = re.compile(r'(?:[.;!,]\s*|\band\s+)(?:please\s+)?(?:return|provide|deliver|send(?:\s+me)?)\s+(?:only|just)\s+(?:the\s+)?(?:final|revised|edited|second)\s+(?:file|copy|deck|version)\s*[.!]?\s*$',re.I)
_PAIR_FINAL_ZH = re.compile(r'[，,。；;！!]\s*(?:最后[，,]?)?(?:请)?(?:只|仅)(?:需|要)?(?:交付|返回|给我|提供|发给我)(?:最终(?:版|版本)|最后一版|第二版|修改版|修改后的版本)(?:\s*(?:PPTX?|文件))?\s*[。！!]?\s*$',re.I)
_PAIR_BOTH_EN = re.compile(r'(?:[.;!,]\s*|\band\s+)(?:please\s+)?(?:return|provide|deliver|send(?:\s+me)?)\s+(?:(?:both|(?:the\s+)?two)\s+(?:copies|decks|versions|files)|both\s+(?:the\s+)?(?:original|unchanged\s+reconstruction)\s+and\s+(?:the\s+)?(?:second|revised|edited)\s+(?:copy|file|version|deck))\s*[.!]?\s*$',re.I)
_PAIR_BOTH_ZH = re.compile(r'[，,。；;！!]\s*(?:最后[，,]?)?(?:请)?(?:分别)?(?:交付|返回|给我|提供|发给我)(?:这)?(?:两|2)(?:份文件|个版本|份副本|版)\s*[。！!]?\s*$')


def pair_intent(request, raster_name, *, include_edit=False):
    """For a named reference and requested second copy, keep work and deliveries separate."""
    from route_support import unquoted_text
    if not isinstance(request,str) or len(request)>4096:
        return None
    s=unquoted_text(request)
    zh=bool(re.match(r'^\s*(?:请)?(?:按|根据|照着|参照|把|将|重建|重绘|复刻)',s))
    m=(_PAIR_ZH if zh else _PAIR_EN).search(s)
    if not m:
        return None
    i=m.start('next'); producer=s[:i]; tail=s[m.end():]
    named=bool(re.search(r'(?<![\w.-])'+re.escape(raster_name)+r'(?![\w-]|\.[A-Za-z0-9])',producer,re.I)) if not zh else raster_name in producer
    if zh:
        if (not all(re.search(p,producer,re.I) for p in ('可编辑','PowerPoint|PPTX?','重建|重绘|复刻|重画'))
                or not (named or re.search('参考图|这张图',producer))
                or re.search(r'(?:不要|不用|禁止|别)(?:原样)?(?:重建|重绘|复刻|重画)',producer)):
            return None
    elif (not re.match(r'^\s*(?:please\s+)?(?:recreate|rebuild|remake|reconstruct|reproduce|redraw|make)\b',producer,re.I)
            or not all(re.search(p,producer,re.I) for p in (r'\beditable\b',r'\b(?:PowerPoint|PPTX?)\b'))
            or not (named or re.search(r'\b(?:this|the attached)\s+(?:image|figure|diagram)|\b(?:the|this)\s+reference\b',producer,re.I))):
        return None
    # A negation, additional stage, or competing count is not a two-file
    # promise. Preserve the original clauses for a human instead of guessing.
    scope='original_and_second'
    # A generic "reference" later in an English clause cannot rebind a
    # different explicitly named raster to the attachment.
    names=re.findall(r'(?<![\w.-])([\w.-]+\.(?:png|jpe?g))(?=$|[^\w-])',producer,re.I) if not zh else []
    mismatched=any(name.casefold()!=raster_name.casefold() for name in names)
    final=(_PAIR_FINAL_ZH if zh else _PAIR_FINAL_EN).search(tail) or (_ZFINAL if zh else _FINAL).search(tail)
    restricted=(_ZRESTRICT if zh else _RESTRICT).search(tail)
    withdrawn=re.search(r"\b(?:do not|don['’]t|never)\s+(?:actually\s+)?(?:make|create|write|produce)\b|(?:不要|不用|不必)(?:再)?(?:生成|制作|另存)",tail,re.I)
    if mismatched or _PAIR_OTHER.search(producer) or _PAIR_OTHER.search(tail) or withdrawn:
        scope='confirm_requested_files'
    elif final and not (_ZOTHER_DELIVERY if zh else _OTHER_DELIVERY).search(tail[:final.start()]):
        scope='final_only'
    elif restricted or re.search(r'\b(?:only|just)\s+(?:one|two|three|[123])\s+(?:files?|versions?|copies)\b|\b(?:three|four|[34])\s+(?:files|versions|copies)\b|(?:三|四|[34])份文件',tail,re.I):
        scope='confirm_requested_files'
    end=len(request)
    if include_edit:
        closing=final if scope=='final_only' else (_PAIR_BOTH_ZH if zh else _PAIR_BOTH_EN).search(tail)
        if closing: end=m.end()+closing.start()
    return ([dict(request=request[:i].strip(),route='reference_figure_reconstruction',version='version_1',input_from='confirm_named_reference' if mismatched else 'reviewed_reference_plan'),
             dict(request=request[i:].strip(),route='figure_local_revision',version='version_2',input_from='version_1',
                  **({'edit_clause':request[m.start('action'):end]} if include_edit else {}))],scope)
