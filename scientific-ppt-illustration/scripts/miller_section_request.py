# SPDX-License-Identifier: MIT
"""Explicit unitless sections only. Do not read a distance, camera or atom cutaway as a Miller offset."""
from fractions import Fraction
import re
import unicodedata

NUMBER=r'[+-]?(?:\d{1,9}/[1-9]\d{0,8}|(?:\d{1,9}(?:\.\d{1,17})?|\.\d{1,17}))'
MARK=re.compile(r'分数层位|晶面偏移|晶体切层|晶体薄层|miller\s+(?:slice|offset)|fractional\s+(?:level|offset)',re.I)
# Existing bare (hkl) requests retain their old schematic section. A named
# physical displacement or another, unbound level equation is NOT bare (hkl).
INDEX=re.compile(r'\([+\-\d,\s]+\)')
UNBOUND=re.compile(r'偏移|位移|层位|厚度|薄层|切层|切片|薄片|截取|(?:法向|法线)\s*平移|厚\s*[+\-\d.]|'
    r'\b(?:offset|slab|slice|thickness)\b|(?:\b[xyz]|f[xyz]|h\s*[·⋅.]\s*f)\s*=|分数坐标\s*[xyz]\s*=',re.I)
SECTION=re.compile(r'(?P<h>\([+\-\d,\s]+\))\s*(?:的)?\s*(?P<kind>晶体切层|晶体薄层|晶面|miller\s+(?:slice|plane))'
 r'\s*[,;:]?\s*(?:分数层位|晶面偏移|fractional\s+(?:levels?|offset))\s*(?:为|是|:|=)?\s*(?P<lo>'+NUMBER+r')'
 r'(?:\s*(?:到|至|~|\.\.|\bto\b)\s*(?P<hi>'+NUMBER+r'))?(?=\s*(?:[,;。.!?]|$))',re.I)
HELP='Specify (h k l) 晶面，分数层位 0.25 or (h k l) 晶体切层，分数层位 0.25 到 0.75; only inclusive source-fractional annotations are supported'


def _value(s):
    exact=Fraction(s);n=float(exact)
    if abs(n)>1e6 or Fraction(str(n))!=exact:
        raise ValueError('Miller levels need a bounded exactly round-trippable decimal; use a terminating fraction or a stated decimal')
    return n


def parse(text,structure,plane_parser):
    text=unicodedata.normalize('NFKC',str(text or '')).replace('−','-')
    text=re.sub(r'(\d)[\u0304\u0305]',r'-\1',text)
    if not MARK.search(text):
        if INDEX.search(text) and UNBOUND.search(text):raise ValueError(HELP)
        return text,[],[]
    if re.search(r'不(?:要|生成|标|画|绘|写)|无需|别|只读|仅检查|只检查|仅核查|只核查|(?:只|仅)(?:保留|显示|绘制|画)层内|隐藏|移除|删除|剔除|裁掉|切除|裁剪|替换|取代|截取|表面终止|只保留|仅保留|单位|纳米|毫米|埃|[ÅÅ]|(?<![A-Za-z])(?:nm|pm|mm|angstroms?)(?![A-Za-z])|read.only|inspect|without|remove|hide|discard|clip\s+(?:away|the)|only\s+(?:keep|show)',text,re.I):
        raise ValueError(HELP+'; no read-only, negated, removal, or clipping request is rendered')
    planes=[];slices=[];remainder=[];last=0
    for m in SECTION.finditer(text):
        # A period terminating a decimal token is not permission to truncate
        # more digits/range endpoints, unit symbols or additional qualifiers.
        if re.search(r'\([^()]*\)\s*(?:和|与|及|以及|、|或|and|or)\s*$',text[:m.start()],re.I):
            raise ValueError(HELP+'; bind each indexed section to its own level')
        tail=text[m.end():].lstrip()
        if tail.startswith('.') and len(tail)>1 and tail[1] not in ' ;,':raise ValueError(HELP)
        base=plane_parser(m['h'],structure)
        if len(base)!=1:raise ValueError(HELP)
        p=base[0];lo=_value(m['lo']);is_slice=m['kind'].lower() not in ('晶面','miller plane')
        if is_slice!=(m['hi'] is not None):raise ValueError(HELP)
        if is_slice:
            hi=_value(m['hi'])
            if lo>=hi:raise ValueError('Slice lower level must be strictly below its upper level')
            item={'hkl':p['hkl'],'lower':lo,'upper':hi,'label':p['label']+' ['+m['lo']+','+m['hi']+']'}
            if item not in slices:slices.append(item)
        else:
            item={**p,'offset':lo,'label':p['label']+' @'+m['lo']}
            if item not in planes:planes.append(item)
        if len(planes)+2*len(slices)>16:raise ValueError('Miller annotation boundary budget exceeded')
        remainder.append(text[last:m.start()]);last=m.end()
    remainder.append(text[last:]);rest=''.join(remainder)
    if not (planes or slices) or MARK.search(rest) or (INDEX.search(rest) and UNBOUND.search(rest)):raise ValueError(HELP)
    return rest,planes,slices
