# SPDX-License-Identifier: MIT
"""Clause-scoped permission to change a reference finish. Not image analysis or a generic NLP model."""
import re

# Never split a shared negative in "do not add highlights or shadows" /
# "不要添加高光和阴影". A contrast starts a new instruction; an explicit
# preservation/negative conjunct can be removed from the positive quote.
_CLAUSE = re.compile(
    r'[，。；！？,.!?;\n]+|但是|但(?!凡)|不过(?!度|量|分)|然而|而是|'
    r'\b(?:but|however|whereas)\b|'
    r'\band\s+(?=(?:please\s+)?(?:do not|don[\'’]t|never|keep|retain|preserve|leave)\b)|'
    r'(?:同时|并且|并|且)(?=(?:不(?:要|再|改|增|加|增强)|保持|保留|维持|避免))', re.I)
_FINISH = re.compile(r'高光|反光|阴影|光泽|倒角|立体(?:效果|特效|感)|质感|材质|纹理|磨砂|哑光|渐变|色调|光照|明暗|光影|'
    r'\b(?:gloss(?:y|ier)?|shin(?:y|ier)|highlights?|shadows?|bevels?|reflections?|lighting|'
    r'shad(?:ing|ed)|texture[sd]?|finish(?:es)?|matte|metallic|gradients?|material)\b', re.I)
_ACTION = re.compile(r'增强|加强|强化|添加|增加|增添|加深|加重|加上|加入|加点|加一点|加(?=柔和|阴影|高光|反光|渐变)|'
    r'提亮|加亮|压暗|压深|淡化|削弱|降低|减弱|减轻|弱化|减少|去除|去掉|移除|替换|改变|更改|修改|调整|改成|改为|换成|换为|调成|调高|调低|美化|重新设计|'
    r'\b(?:add|enhance|intensify|redesign|restyle|increase|decrease|remove|reduce|strengthen|'
    r'soften|darken|lighten|boost|change|adjust|replace)\b', re.I)
_MAKE_FINISH = re.compile(r'\bmake\b.{0,65}\b(?:glossy|glossier|shiny|shinier|matte|metallic|darker|lighter|softer|stronger|more reflective)\b',re.I)
# Apply the negator to the verb, rather than looking for the substring "不"
# everywhere ("添加不透明阴影" is affirmative). A missing modifier is not consent.
_NEG = re.compile(r'无需|无须|毋须|不用|不应|不得|禁止|避免|不必|不要|不能|不需要|不希望|不想|不允许|别(?:再|去|加|改|增|添|替|调|增强|美化)|'
    r'不(?:再|额外|另行|额外地|做任何|做|去|进行|继续|主动|擅自|重新|仅仅)?(?:增|加|改|添|调|强化|加强|美化|替换|去除|做|使用)|'
    r'\b(?:no|not|never|without|avoid|avoiding|skip|don[\'’]t|mustn[\'’]t|shouldn[\'’]t|'
    r'doesn[\'’]t|can[\'’]t|instead of|rather than|leave unchanged)\b',re.I)
_KEEP = re.compile(r'保持|保留|维持|不变|原样保留|照搬|照抄|还原|复原|复刻|匹配|'
    r'\b(?:preserv(?:e|ing)|retain(?:ing)?|keep(?:ing)?|match(?:ing)?|unchanged|as[ -]is|leave.{0,32}alone)\b',re.I)
_TENTATIVE = re.compile(r'是否|能否|可否|是不是|要不要|如果|假如|考虑|建议是否|'
                         r'\b(?:whether|if|maybe|consider|should (?:i|we))\b',re.I)


_JOIN = re.compile(r'(?:然后|同时|并且|而且|并|且|、|\band\s+)(?=(?:请|仅|只|再|please\s+)?(?:' + _ACTION.pattern + r'|make\b))',re.I)
_BEFORE_ACTION = re.compile(r'不(?:要|会|再|额外|需要|允许|必须|用|去|进行|做|任何|一点|继续|主动|擅自|重新)*\s*(?:' + _ACTION.pattern + r')',re.I)


def _negative(part):
    # "不因为…就擅自增加" can put arbitrarily many words between the negator
    # and action. Fail closed on an unresolved 不, without treating a material
    # adjective like 不透明/不锈钢 as a prohibition.
    return (_NEG.search(part) or _BEFORE_ACTION.search(part) or
            re.search(r"不(?!透明|锈钢|规则|均匀|对称|连续|同(?:部位|区域|材质|位置|方向))",part))


def clauses(text):
    parts=[]
    for piece in _CLAUSE.split(text or ''):
        start=0
        for join in _JOIN.finditer(piece):
            prior=piece[start:join.start()].strip()
            # Without "but", a leading prohibition can cover coordinated
            # verbs. Never promote its second verb to an independent consent.
            if not prior:
                start=join.end()
            elif not _negative(prior):
                parts.append(prior);start=join.end()
        remainder=piece[start:].strip()
        if remainder:parts.append(remainder)
    return parts


def affirmative(part):
    # Keep contrast operands isolated. A recognisable old finish ("existing
    # shadows" / "原有阴影") is an object, not a forbidden action by itself.
    if _negative(part) or _TENTATIVE.search(part):return False
    action=_ACTION.search(part) or _MAKE_FINISH.search(part)
    if action is None:return False
    if _KEEP.search(part):
        # A redraw/keep instruction alone isn't a finish change. After an
        # explicit keep + conjunction only a separately declared change counts.
        return False
    return True


def changes(request):
    return [part for part in clauses(request) if _FINISH.search(part) and affirmative(part)]


def constraints(request):
    return [part for part in clauses(request) if (_FINISH.search(part) or re.search(
        r'(?:不要|不再|别|无需)(?:美化|增强)|(?:保持|保留)(?:原貌|原样)',part))
            and (_negative(part) or _KEEP.search(part)) and not affirmative(part)]


def check_bound(policy, request):
    """Keep an explicitly reviewed spec honest about *this* request, including separate positive clauses."""
    if not request:return  # direct reviewed-spec API, outside the natural-language pipeline
    desired=changes(request)
    if policy['mode']=='preserve':
        if desired:raise ValueError('The supplied preserve plan would ignore an explicit change of finish; supply a matching reviewed enhancement plan.')
        return
    offered=clauses(policy['requested_change'])
    exact={part.casefold() for part in clauses(request)}
    quoted={q.casefold() for q in offered}
    if (not offered or any(q.casefold() not in exact or not affirmative(q) for q in offered)
            or any(x.casefold() not in quoted for x in desired)):
        raise ValueError('Enhancement requires complete explicit affirmative change clauses from this request; do not quote a prohibition or drop a requested finish change.')
