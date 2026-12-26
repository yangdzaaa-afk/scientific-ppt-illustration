# SPDX-License-Identifier: MIT
"""Keep generated field results separate from authored scientific object evidence."""
import re

from native_scripts import W, M

MANAGED = re.compile(
    r"^\s*ADDIN\s+(ZOTERO_ITEM|ZOTERO_BIBL|CSL_CITATION|CSL_BIBLIOGRAPHY|EN\.CITE|EN\.REFLIST)\b",
    re.IGNORECASE,
)
_WORD_SOURCE = re.compile(r"^\s*(?:BIBLIOGRAPHY|CITATION)(?=\s|$)",re.I)
_DIRECTORY = re.compile(r"^\s*TOC(?=\s|\\|$)",re.I|re.ASCII)
LITERATURE, DIRECTORY, UNCERTAIN_DIRECTORY = 1,2,4
TOKEN_EDGE = "\ufff9"  # Internal token-continuation boundary; never written to the document.
_MARK = {W+"fldSimple", W+"fldChar"}
_TEXT = {W+"t", W+"tab", W+"br", W+"cr", M+"t"}


def _source_field(code):
    match = MANAGED.match(code)
    if match:
        tail = code[match.end():]
        return not tail or tail[0].isspace() or (
            match[1].upper()=="EN.CITE" and re.match(r"^\.DATA(?:\s|$)", tail, re.I))
    return _WORD_SOURCE.match(code)


def _operator_confirmed(field,nodes,order):
    # The generic saved-field inventory joins this owner's instruction runs.
    # Never synthesize "T" + nested operand + "OC" into a known directory.
    if field.node.tag==W+"fldSimple":return True
    prefix=""
    for i in range(order[field.node]+1,len(nodes)):
        n=nodes[i]
        if n.tag==W+"fldSimple" or n.tag==W+"fldChar" and n.get(W+"fldCharType")=="begin":return False
        if n.tag==W+"fldChar":break
        if n.tag==W+"instrText":
            chunk=n.text or "";prefix+=(chunk if prefix else chunk.lstrip())[:4-len(prefix)]
            if len(prefix)>=4:return bool(_DIRECTORY.match(prefix))
    return prefix.upper()=="TOC"


def managed_nodes(root):
    """One native field inventory for both literature and table-of-contents results."""
    def source(code):
        return DIRECTORY if _DIRECTORY.match(code) else LITERATURE if _source_field(code) else 0
    if (not any(source(n.get(W+"instr","")) for n in root.iter(W+"fldSimple"))
            and not any((n.text or "").lstrip()[:1].upper() in {"A","B","C","T"} for n in root.iter(W+"instrText"))):
        return {}, {}
    from manuscript_objects import _structure, _visible
    unfinished=[]
    nodes,order,fields,_=_structure(root,unfinished=unfinished)
    excluded,uncertain,intervals={},{},{}
    def mark(seq,kind):
        for n in seq:
            if n.tag in _TEXT or n.tag in _MARK:excluded[n]=excluded.get(n,0)|kind
    for field in (*fields,*unfinished):
        kind=source(field.code)
        if not kind:continue
        if field.node.tag==W+"fldSimple":
            mark(_visible(field.node),kind)
        else:
            unclear=field.end is None or kind==DIRECTORY and not _operator_confirmed(field,nodes,order)
            if unclear:
                p=next(field.node.iterancestors(W+"p"),None)
                if p is not None:uncertain[p]=uncertain.get(p,0)|kind
            mask=kind | (UNCERTAIN_DIRECTORY if unclear and kind==DIRECTORY else 0)
            intervals.setdefault(mask,[]).append((order[field.node],order[field.end]+1 if field.end is not None else len(nodes)))
    for kind,spans in intervals.items():
        stop=0
        for a,b in sorted(spans):
            if b>stop:
                mark(nodes[max(a,stop):b],kind);stop=b
    return excluded,uncertain


def only_directory_text(text,spans):
    """Prove that all non-whitespace visible characters are inside this specific source."""
    last=0
    for start,end in spans:
        if text[last:start].strip():return False
        last=end
    return bool(spans) and not text[last:].strip()


def local_object_text(row):
    """Cut hard boundaries for generated text, preserving ordinary prose on either side."""
    if row.get("bibliography_entry"):
        return ""
    ranges=row.get("managed_citation_ranges",())
    directory=row.get("directory_result_ranges",())
    if directory and ranges:
        merged=[]
        for a,b in sorted([*ranges,*directory]):
            if merged and a<=merged[-1][1]:merged[-1][1]=max(merged[-1][1],b)
            else:merged.append([a,b])
        ranges=merged
    elif directory:ranges=directory
    if not ranges:
        return row["text"]
    pieces, last = [], 0
    for start, end in ranges:
        cache = row["text"][start:end]
        # A delimiter may be visible, but do not complete a local identifier
        # where an omitted result can continue it (e.g. "Figure 1" + "0").
        left = TOKEN_EDGE if not cache or cache[0].isalnum() else ""
        right = TOKEN_EDGE if not cache or cache[-1].isalnum() else ""
        pieces.extend((row["text"][last:start], left+"\ufffc"+right))
        last = end
    pieces.append(row["text"][last:])
    return "".join(pieces)
