# SPDX-License-Identifier: MIT
"""Read narrow Word caption declaration evidence, not a writable figure or panel identity."""
import re
from manuscript_objects import W, _structure, _visible
from word_ref_audit import _adjacent_label, _ordinary_text, _plain

_CODE=re.compile(r'\s*SEQ\s+(Figure|Table|Scheme|Equation)(?:\s+\\r\s+([1-9][0-9]{0,8}))?(?:\s+\\\*\s+ARABIC)?\s*',re.I)
_PREFIX=re.compile(r'^\s*(Figure|Fig\.?|Table|Scheme|Equation|Eq\.?)(?:(?<=\.)\s*|\s+)(S?)([1-9][0-9]{0,8})(?=\s|$)',re.I)


def _boundary(last):
    """Require ordinary separation from a descriptive title, or end-of-paragraph."""
    for i,n in enumerate(last.itersiblings()):
        if i>=20:return False
        if n.tag in {W+'bookmarkStart',W+'bookmarkEnd'}:continue
        if n.tag!=W+'r':return False
        content=[c for c in n if c.tag!=W+'rPr']
        if not content:continue
        first=content[0]
        return first.tag==W+'tab' or (first.tag==W+'t' and (first.text or '')[:1].isspace())
    return True


def saved_prefixes(root):
    """One active-story pass, lazily used only for a native Caption candidate."""
    nodes,order,fields,_=_structure(root)
    direct=set();depth=0
    for n in nodes:
        tag=n.tag;mark=n.get(W+'fldCharType') if tag==W+'fldChar' else None
        if not depth and (tag==W+'fldSimple' or mark=='begin'):direct.add(n)
        if mark=='begin':depth+=1
        elif mark=='end':
            depth-=1
            if depth<0:return {}
    if depth:return {}
    result={};sequence_paras=set()
    for f in fields:
        if f.node not in direct:continue  # not a caption nested in another complex field's cache
        if not re.match(r'\s*SEQ\b',f.code,re.I) or next(f.node.iterancestors(W+'fldSimple'),None) is not None:continue
        p=next(f.node.iterancestors(W+'p'),None)
        if p is None or p.getparent().tag!=W+'body':continue
        if p in sequence_paras:
            result.pop(p,None);continue  # compound numbering is not a single label
        sequence_paras.add(p)
        m=_CODE.fullmatch(f.code)
        if not m or not re.fullmatch(r'[1-9][0-9]{0,8}',f.value) or (m[2] and m[2]!=f.value):continue
        prefix=_adjacent_label(f,declaration=True)
        if not prefix or prefix[1] is None or prefix[0].casefold()!=m[1].casefold():continue
        if f.node.tag==W+'fldSimple':
            content=list(_visible(f.node))[1:];last=f.node
        else:
            if (f.separator is None or f.end is None or f.separator.getparent().getparent() is not p
                    or f.end.getparent().getparent() is not p):continue
            span=nodes[order[f.node]:order[f.end]+1]
            if [n.get(W+'fldCharType') for n in span if n.tag==W+'fldChar']!=['begin','separate','end']:continue
            if any(n.tag==W+'fldSimple' for n in span):continue
            content=nodes[order[f.separator]+1:order[f.end]];last=f.end.getparent()
        if (not _plain(content) or not _ordinary_text(content) or
                any(n.tag in {W+'fldSimple',W+'fldChar',W+'instrText'} for n in content) or not _boundary(last)):continue
        result[p]=(prefix[0],prefix[1]+f.value)
    return result


def declaration(text,evidence):
    if not evidence:return None
    kind,label=evidence;prefix=_PREFIX.match(text)
    if not prefix or (prefix[2]+prefix[3]).upper()!=label.upper():return None
    literal=prefix[1].rstrip('.').casefold()
    if {"fig":"figure","eq":"equation"}.get(literal,literal)!=kind.casefold():return None
    title=text[prefix.end():].strip()
    # Do not reinterpret a second number, separated subpanel, or a range as a title.
    if title and (not title[0].isalpha() or re.match(r'(?:and|or|to|through)\b|[Ss][0-9]|[a-z](?:[).:]|$)',title,re.I)):return None
    return {'kind':kind,'label':label,'prefix_end':prefix.end(),'basis':'saved SEQ + explicit Caption style'}
