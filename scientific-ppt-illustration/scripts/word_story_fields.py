# SPDX-License-Identifier: MIT
"""Walk bounded Word field instructions without merging operands, caches, revisions or independent stories."""
from dataclasses import dataclass

from native_scripts import W

_MC="{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_UNSET="\ufffc"
# Markup with its own field interpretation or revision/representation choice.
_ISLANDS={W+k for k in ("ins","del","moveFrom","moveTo","txbxContent")} | {
    _MC+"Choice",_MC+"Fallback"}
_RANGES={W+base+end:(base,end) for base in ("moveFromRange","moveToRange","customXmlInsRange","customXmlDelRange",
         "customXmlMoveFromRange","customXmlMoveToRange") for end in ("Start","End")}
_PROPS={W+k for k in ("pPr","rPr","tblPr","trPr","tcPr","sdtPr","sdtEndPr","customXmlPr")}


@dataclass
class _Frame:
    location: str
    simple: bool = False
    result: bool = False
    code: str = ""
    unsafe_owner: bool = False

    def add(self, chunk, limit):
        if len(self.code)<limit:
            self.code += (chunk if self.code else chunk.lstrip())[:limit-len(self.code)]


def walk_fields(story,record,scope_error,*,limit,strict=False):
    """Call record(bounded instruction, owner, provisional), without evaluating any fields."""
    allowed={W+k for k in ("r","p","sdt","sdtContent")}
    def unsafe_path(node):
        if strict:
            for parent in node.iterancestors():
                if parent is story:break
                if parent.tag not in allowed:return True
        return False

    def scan(container,base,provisional):
        stack=[]
        active=set()
        loose_code=False

        def location():
            if not stack:
                return base
            parent=stack[-1]
            return "operand" if parent.location=="operand" or not parent.result else "result"

        def start_nested():
            if stack and not stack[-1].result:
                stack[-1].add(_UNSET,limit)
            return location()

        def visit(n):
            nonlocal loose_code
            tag=n.tag
            if tag in _PROPS:
                return
            if strict and tag in _RANGES:
                family,side=_RANGES[tag];key=(family,n.get(W+"id"))
                if key[1] is None or (key in active)!=(side=="End"):
                    scope_error("协作修订的起止范围不匹配")
                (active.add if side=="Start" else active.remove)(key)
                return
            flags = n.findall(W+"sdtPr/"+W+"showingPlcHdr") if tag==W+"sdt" else ()
            placeholder = len(flags)>1 or any(f.get(W+"val","1") not in ("0","off","false") for f in flags)
            isolated=strict and tag in {W+"tc",W+"hyperlink",W+"sdt",W+"customXml"}
            # A Word automatic TOC commonly lives in an unbound content control.
            # A placeholder/binding, cell, link or custom wrapper is not proof.
            optional=(tag!=W+"sdt" or n.find(W+"sdtPr/"+W+"dataBinding") is not None)
            if tag in _ISLANDS or placeholder or isolated:
                # Never pair a marker in a textbox, revision or compatibility
                # branch with an unrelated marker in its containing story.
                loose=scan(n,location(),provisional or bool(active) or tag in _ISLANDS or placeholder or optional)
                if strict and stack and not stack[-1].result:
                    stack[-1].add(_UNSET,limit)  # do not join instructions across an island
                elif loose:
                    if stack and not stack[-1].result:stack[-1].add(_UNSET,limit)
                    else:loose_code=True
                return
            if tag==W+"fldSimple":
                loc=start_nested()
                record(n.get(W+"instr","").lstrip()[:limit],loc,provisional or bool(active) or unsafe_path(n) or next(n.iterancestors(W+"p"),None) is None)
                item=_Frame(loc,simple=True,result=True)
                stack.append(item)
                for child in n:visit(child)
                if stack[-1] is not item:
                    scope_error("简单域内有未闭合的复杂域")
                stack.pop()
                return
            if tag==W+"fldChar":
                if n.getparent().tag!=W+"r" or next(n.iterancestors(W+"p"),None) is None:
                    scope_error("复杂域标记不在可核实的 Word 段落和 run 中")
                event=n.get(W+"fldCharType")
                if event=="begin":
                    stack.append(_Frame(start_nested(),unsafe_owner=bool(active) or unsafe_path(n)))
                elif not stack or stack[-1].simple or event not in ("separate","end"):
                    scope_error("发现不匹配的原生域标记")
                elif event=="separate":
                    if stack[-1].result:scope_error("同一复杂域的指令/结果分隔符不唯一")
                    stack[-1].result=True
                    stack[-1].unsafe_owner |= bool(active) or unsafe_path(n)
                else:
                    item=stack.pop()
                    record(item.code,item.location,provisional or item.unsafe_owner or bool(active) or unsafe_path(n))
                return
            if tag in {W+"instrText",W+"delInstrText"}:
                if strict and tag==W+"delInstrText":
                    loose_code=True
                    if stack and not stack[-1].result:stack[-1].add(_UNSET,limit)
                    return
                if stack and not stack[-1].result:
                    stack[-1].unsafe_owner |= bool(active) or unsafe_path(n)
                    stack[-1].add(n.text or "",limit)
                else:
                    loose_code=True
                return
            for child in n:visit(child)

        for n in container:visit(n)
        if stack:scope_error("文档区域内有未闭合的复杂域")
        if active:scope_error("协作修订范围未闭合")
        return loose_code

    if scan(story,"top",False) and strict:
        scope_error("发现不能归属到完整域的指令片段")
