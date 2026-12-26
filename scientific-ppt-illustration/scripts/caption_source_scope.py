# SPDX-License-Identifier: MIT
"""Distinguish local object mentions from managed citation and bibliography results."""
import re

from native_scripts import W, M

MANAGED = re.compile(
    r"^\s*ADDIN\s+(ZOTERO_ITEM|ZOTERO_BIBL|CSL_CITATION|CSL_BIBLIOGRAPHY|EN\.CITE|EN\.REFLIST)\b",
    re.IGNORECASE,
)
_WORD_SOURCE = re.compile(r"^\s*(?:BIBLIOGRAPHY|CITATION)(?=\s|$)",re.I)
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


def managed_nodes(root):
    """Reuse the live-story field parser, including split instructions and nested fields."""
    # Most figures use only local REF/SEQ fields. Avoid building a second
    # full field index for these; a split managed instruction still starts
    # with A, B or C in some (possibly single-character) instruction run.
    if (not any(_source_field(n.get(W+"instr","")) for n in root.iter(W+"fldSimple"))
            and not any((n.text or "").lstrip()[:1].upper() in {"A","B","C"} for n in root.iter(W+"instrText"))):
        return set(), set()
    from manuscript_objects import _structure, _visible
    unfinished = []
    nodes, order, fields, _ = _structure(root, unfinished=unfinished)
    excluded, open_paras, intervals = set(), set(), []
    for field in (*fields, *unfinished):
        if not _source_field(field.code):
            continue
        if field.node.tag == W+"fldSimple":
            excluded.update(n for n in _visible(field.node) if n.tag in _TEXT or n.tag in _MARK)
        else:
            intervals.append((order[field.node], order[field.end]+1 if field.end is not None else len(nodes)))
            if field.end is None:
                p = next(field.node.iterancestors(W+"p"), None)
                if p is not None:
                    open_paras.add(p)
    stop = 0
    for a,b in sorted(intervals):
        if b > stop:
            excluded.update(n for n in nodes[max(a,stop):b] if n.tag in _TEXT or n.tag in _MARK)
            stop = b
    return excluded, open_paras


def local_object_text(row):
    """Hard boundaries: removing a field must never splice 'Fig.' to its cached digit."""
    if row.get("bibliography_entry"):
        return ""
    ranges = row.get("managed_citation_ranges")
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
