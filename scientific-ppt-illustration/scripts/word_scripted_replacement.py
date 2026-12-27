# SPDX-License-Identifier: MIT
"""Keep authored run formatting when a tracked replacement contains scientific scripts."""
from array import array
from collections import defaultdict
from copy import deepcopy
from difflib import SequenceMatcher
from itertools import groupby
from lxml import etree

from native_scripts import W, script_char, _align
from office_text import _fragment


def _keys(run):
    sample=deepcopy(run)
    sample.remove(sample.find(W+"t"))
    props=sample.find(W+"rPr")
    full=etree.tostring(sample,method="c14n",exclusive=True)
    if props is not None:
        for active in props.findall(W+"vertAlign"):
            props.remove(active)  # never remove historical rPrChange contents
        if not len(props) and not props.attrib:
            sample.remove(props)
    return full,etree.tostring(sample,method="c14n",exclusive=True)


# The public literal route is already bounded to 240 characters. For longer
# manual manifests, trim identical ends before diffing; do not explore an
# unbounded ambiguous middle or repeated mixed-format candidates.
_BUDGET=1_000_000


def _edits(previous,wanted):
    lo=0;end=len(previous);stop=len(wanted)
    while lo<min(end,stop) and previous[lo]==wanted[lo]:
        lo+=1
    while lo<min(end,stop) and previous[end-1]==wanted[stop-1]:
        end-=1;stop-=1
    if (end-lo)*(stop-lo)>_BUDGET:
        raise ValueError("科学修订的变动范围过长，无法有界核对格式；请拆分局部修订。")
    if lo:
        yield "equal",0,lo,0,lo
    for op,i,j,k,l in SequenceMatcher(None,previous[lo:end],wanted[lo:stop],autojunk=False).get_opcodes():
        yield op,lo+i,lo+j,lo+k,lo+l
    if end<len(previous):
        yield "equal",end,len(previous),stop,len(wanted)


def _check_origins(previous,wanted,owners,raw,full,style,plan):
    # A matching *whole* block can be unique while one formula in it could
    # equally have come from the next differently styled copy. Consider all
    # associations in any maximal retained subsequence, not just the diff tie.
    forms=defaultdict(set);styles=defaultdict(set)
    for token,i,ch in zip(previous,owners,raw):
        forms[token].add((ch,full[i]));styles[token].add(style[i])
    check=set()
    for j,(i,at) in enumerate(plan):
        choices=styles[wanted[j]] if at is None else forms[wanted[j]]
        expected=style[i] if at is None else (raw[at],full[i])
        if any(c!=expected for c in choices):check.add(j)
    if not check:return
    n,m=len(previous),len(wanted)
    if n*m>_BUDGET:
        raise ValueError("多种原格式的潜在匹配太长，不能有界确认来源；请缩小选区。")
    # A pair is part of an optimal alignment exactly when its prefix and
    # suffix lengths, plus this one glyph, equal the optimum. Compact rows.
    zero=lambda: array("I",[0])*(m+1)
    prefix=[zero()]
    for left in previous:
        old=prefix[-1];cur=zero()
        for j,right in enumerate(wanted):
            cur[j+1]=old[j]+1 if left==right else max(cur[j],old[j+1])
        prefix.append(cur)
    best=prefix[-1][-1];suffix=zero()
    for pos in reversed(range(n)):
        cur=zero();left=previous[pos];source=owners[pos]
        for j in reversed(range(m)):
            if left!=wanted[j]:
                cur[j]=max(cur[j+1],suffix[j]);continue
            cur[j]=1+suffix[j+1]
            if j not in check or prefix[pos][j]+cur[j]!=best:continue
            i,at=plan[j]
            different=(style[source]!=style[i] if at is None else
                       raw[pos]!=raw[at] or full[source]!=full[i])
            if different:
                raise ValueError("科学文字在不同作者格式的候选来源间不能唯一对齐；请缩小修订选区。")
        suffix=cur


def replacement(old, parts, paragraph, tables, *, script_origin=None):
    from word_literal_revision import _run_level

    owners, raw, previous, native = [], [], [], []
    full_keys,stylistic=zip(*(_keys(r) for r in old))
    for i,r in enumerate(old):
        actual=_run_level(r,paragraph,tables)
        native.append(actual)
        for ch in r.findtext(W+"t"):
            glyph,encoded=script_char(ch)
            if encoded is not None and actual is not None:
                raise ValueError("Cannot disambiguate double-applied scientific script")
            token=glyph,encoded or actual
            raw.append(ch);owners.append(i);previous.append(token)
    wanted=[(ch,level) for text,level in parts for ch in text]
    if script_origin is not None:
        from word_literal_revision import _quoted
        if (list(_quoted(script_origin)) != previous or previous == wanted or
                [c for c,_ in previous] != [c for c,_ in wanted]):
            raise ValueError("Quoted scientific baselines do not authorize a same-glyph correction")
        # One saved glyph ↔ one requested glyph, in order. Even a repeated
        # digit has its own original author/style. No diff or realignment.
        plan = [(owner,j if previous[j]==wanted[j] else None) for j,owner in enumerate(owners)]
        return _emit(old,raw,native,wanted,plan)
    edits=list(_edits(previous,wanted))
    def insertion(at,level):
        if at==0:return owners[0]
        if at==len(owners):return owners[-1]
        left,right=owners[at-1],owners[at]
        if stylistic[left]==stylistic[right]:return right
        l,lv=previous[at-1];r,rv=previous[at]
        if (lv==level)!=(rv==level):return left if lv==level else right
        if l.isspace()!=r.isspace():return right if l.isspace() else left
        raise ValueError("科学文字插入点两侧格式不同，不能确定所沿用的格式；请缩小修订选区。")

    plan=[]
    for op,start,end,a,b in edits:
        if op=="equal":
            plan.extend((owners[k],k) for k in range(start,end))
        elif op!="delete":
            if start<end and len({stylistic[i] for i in owners[start:end]})!=1:
                raise ValueError("被替换片段跨越不同作者格式或修订历史；请缩小选区，不套用首字格式。")
            plan.extend((owners[start] if start<end else insertion(start,wanted[j][1]),None)
                        for j in range(a,b))
    _check_origins(previous,wanted,owners,raw,full_keys,stylistic,plan)
    return _emit(old,raw,native,wanted,plan)


def _emit(old,raw,native,wanted,plan):
    result=[]
    for (i,kept,level),indices in groupby(range(len(plan)),key=lambda j:(
            plan[j][0],plan[j][1] is not None,wanted[j][1])):
        text="".join(raw[plan[j][1]] if kept else wanted[j][0] for j in indices)
        node=_fragment(old[i],W,text)
        if not kept and native[i]!=level:
            props=node.find(W+"rPr")
            if props is None:
                props=etree.Element(W+"rPr");node.insert(0,props)
            _align(props,W,level or 0)  # overrides inherited as well as direct run alignment
        result.append(node)
    return result
