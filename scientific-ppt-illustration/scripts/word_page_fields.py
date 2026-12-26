# SPDX-License-Identifier: MIT
"""Check whether an ordinary saved Word footer independently supplies a PAGE field."""
from dataclasses import dataclass
import re

from native_scripts import W

_MC="{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_PAGE=re.compile(r"^\s*PAGE(?=\s|\\|$)",re.I)
_UNSET="\ufffc"
# Markup with its own field interpretation or revision/representation choice.
_ISLANDS={W+k for k in ("ins","del","moveFrom","moveTo","txbxContent")} | {
    _MC+"Choice",_MC+"Fallback"}
_PROPS={W+k for k in ("pPr","rPr","tblPr","trPr","tcPr","sdtPr","sdtEndPr","customXmlPr")}


@dataclass
class _Frame:
    location: str
    simple: bool = False
    result: bool = False
    code: str = ""

    def add(self, chunk):
        # Only the operator and its boundary matter. Do not retain a full
        # citation payload or formula expression to identify PAGE.
        if len(self.code) < 5:
            self.code += (chunk if self.code else chunk.lstrip())[:5-len(self.code)]


def has_standalone_page(story):
    """Never infer a printed page value from a nested operand or its cached digits.

    True means there is a saved, independently placed PAGE field, not that its
    cache is up to date. False permits adding one; an uncertain range must not.
    """
    found=False
    uncertain=False

    def scope_error(reason):
        raise ValueError("page_field_scope: "+reason+"；不能确认已有独立页码，不刷新或追加重复域。")

    def record(code,location,provisional):
        nonlocal found,uncertain
        if location=="operand":
            return
        if _PAGE.match(code):
            if location=="top" and not provisional:
                found=True
            else:
                uncertain=True
        elif (token:=code.lstrip().split(maxsplit=1)) and _UNSET in token[0] and (
                "PAGE".startswith(token[0].split(_UNSET,1)[0].upper())):
            uncertain=True  # do not synthesize an operator name across a nested field

    def scan(container,base,provisional):
        stack=[]
        loose_code=False

        def location():
            if not stack:
                return base
            parent=stack[-1]
            return "operand" if parent.location=="operand" or not parent.result else "result"

        def start_nested():
            if stack and not stack[-1].result:
                stack[-1].add(_UNSET)
            return location()

        def visit(n):
            nonlocal loose_code
            tag=n.tag
            if tag in _PROPS:
                return
            flags = n.findall(W+"sdtPr/"+W+"showingPlcHdr") if tag==W+"sdt" else ()
            placeholder = len(flags)>1 or any(f.get(W+"val","1") not in ("0","off","false") for f in flags)
            if tag in _ISLANDS or placeholder:
                # Never pair a marker in a textbox, revision or compatibility
                # branch with an unrelated marker in its containing story.
                if scan(n,location(),True):
                    if stack and not stack[-1].result:stack[-1].add(_UNSET)
                    else:loose_code=True
                return
            if tag==W+"fldSimple":
                loc=start_nested()
                record(n.get(W+"instr","").lstrip()[:5],loc,provisional or next(n.iterancestors(W+"p"),None) is None)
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
                    stack.append(_Frame(start_nested()))
                elif not stack or stack[-1].simple or event not in ("separate","end"):
                    scope_error("发现不匹配的原生域标记")
                elif event=="separate":
                    if stack[-1].result:scope_error("同一复杂域的指令/结果分隔符不唯一")
                    stack[-1].result=True
                else:
                    item=stack.pop()
                    record(item.code,item.location,provisional)
                return
            if tag in {W+"instrText",W+"delInstrText"}:
                if stack and not stack[-1].result:
                    stack[-1].add(n.text or "")
                else:
                    loose_code=True
                return
            for child in n:visit(child)

        for n in container:visit(n)
        if stack:scope_error("页脚或其受保护区域内有未闭合的复杂域")
        return loose_code

    scan(story,"top",False)
    if uncertain and not found:
        scope_error("页码可能属于其他域的结果、修订、兼容分支或独立文本框")
    return found
