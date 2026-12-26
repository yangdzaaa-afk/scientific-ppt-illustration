# SPDX-License-Identifier: MIT
"""Inspect stored native Word REF bindings, distinct from textual caption matching."""
from collections import Counter
import re

from manuscript_objects import W, _structure, _visible

_INLINE = {W + x for x in ("r", "t", "rPr", "bookmarkStart", "bookmarkEnd", "fldSimple", "instrText", "fldChar")}

def _plain(nodes):
    # A tab, break, tracked layout, embedded object or equation is not zero
    # characters. Don't infer its Word rendering by concatenating w:t nodes.
    for n in nodes:
        # A tracked formatting change stores the *previous* run properties.
        # Only allow a single plain history record, never hidden active text
        # or nested content masquerading as formatting.
        if n.tag == W + "rPrChange":
            safe = {W + k for k in ("rFonts", "sz", "szCs", "b", "i", "color", "lang")}
            if (n.getparent() is None or n.getparent().tag != W + "rPr"
                    or len(n) != 1 or n[0].tag != W + "rPr"
                    or any(prop.tag not in safe or len(prop) for prop in n[0])):
                return False
            continue
        if n.tag in _INLINE:
            continue
        if (n.getparent() is None or n.getparent().tag != W + "rPr"
                or n.tag in {W + x for x in ("vanish", "webHidden", "specVanish")}):
            return False
    return True

_KINDS = {"figure":"Figure", "fig":"Figure", "图":"Figure", "table":"Table", "表":"Table",
          "scheme":"Scheme", "equation":"Equation", "eq":"Equation"}
_KIND_PREFIX = re.compile(r"(?<![a-z0-9_])(Figure|Fig\.?|Table|Scheme|Equation|Eq\.?|图|表)\s*(?:S)?$",re.I)


def _adjacent_label(field):
    """Ordinary literal text immediately before this field; do not cross story, field or object boundaries."""
    marker = field.node
    if marker.tag == W+"fldChar":
        run = marker.getparent()
        if run.tag != W+"r" or any(c.tag not in {W+"rPr",W+"fldChar"} for c in run):
            return None
        marker = run
    if marker.getparent().tag != W+"p" or any(n.tag in {W+"fldSimple",W+"hyperlink"} for n in marker.iterancestors()):
        return None
    text = ""
    uncertain_left = False
    for count, prev in enumerate(marker.itersiblings(preceding=True)):
        if count >= 20: return None
        if prev.tag in {W+"bookmarkStart",W+"bookmarkEnd"}:
            continue
        if prev.tag != W+"r" or any(c.tag not in {W+"rPr", W+"t"} for c in prev) or not _plain(list(prev.iter())):
            uncertain_left = prev.tag != W+"pPr"
            break
        text = "".join(t.text or "" for t in prev.findall(W+"t"))[-48:] + text
        if len(text) >= 40:break
    m = _KIND_PREFIX.search(text)
    return _KINDS[m[1].lower().rstrip(".")] if m and not (uncertain_left and m.start()==0) else None


def inspect_local_refs(root):
    nodes, order, fields, marks = _structure(root)
    paras = {p:i for i,p in enumerate(root.iter(W + "p"), 1)}
    def para(n):
        return paras.get(next(n.iterancestors(W + "p"), None))
    named = {n.get(W + "name", "").casefold() for n in nodes if n.tag == W + "bookmarkStart"}
    sequences = {}
    rows = []
    for f in fields:
        parsed = f.parsed()
        if parsed and parsed[0] == "SEQ":
            end = order[f.end] if f.end is not None else order[f.node]
            sequences[f.node] = (end, {"kind": parsed[1], "saved_value": f.value[:120]})
    # A REF in another complex field's cached content (e.g. an ADDIN)
    # is not an ordinary author-written, stand-alone object citation.
    nested = set()
    depth = 0
    for node in nodes:
        boundary = node.get(W+"fldCharType") if node.tag==W+"fldChar" else None
        if boundary=="end": depth=max(0,depth-1)
        if depth and node.tag in {W+"fldChar",W+"fldSimple"}:nested.add(node)
        if boundary=="begin":depth+=1
    seq_labels = {f.node:_adjacent_label(f) for f in fields if f.node in sequences and f.node not in nested}
    known = {}
    for f in fields:
        op = re.match(r"\s*(PAGEREF|REF)\b", f.code, re.I)
        if not op:
            continue
        parsed = f.parsed()
        row = {"field":op[1].upper(), "paragraph":para(f.node), "saved_value":f.value[:160]}
        rows.append(row)
        if not parsed or '"' in parsed[1] or not parsed[1]:
            row["status"] = "unparsed_reference_instruction"
            continue
        code, key, switches = parsed
        row.update(bookmark=key, switches=switches)
        name = key.casefold()
        if name not in marks or not nodes[marks[name][1]].get(W + "id"):
            row["status"] = "ambiguous_or_malformed_local_bookmark" if name in named else "not_found_in_main_story"
            continue
        if name not in known:
            start, end = marks[name][1:]
            span = nodes[start+1:end]
            bounds = [para(nodes[start]), para(nodes[end])]
            plain = bounds[0] is not None and bounds[0] == bounds[1] and _plain(span)
            seq_nodes = [n for n in span if n in sequences and sequences[n][0] < end]
            seq = [sequences[n][1] for n in seq_nodes]
            target_kind = seq_labels.get(seq_nodes[0]) if len(seq_nodes)==1 else None
            if target_kind and target_kind.casefold()!=seq[0]["kind"].casefold():
                target_kind = None
            known[name] = (bounds, seq, "".join(n.text or "" for n in span if n.tag == W + "t")
                           if plain else None, target_kind)
        bounds, seq, expected, target_kind = known[name]
        row.update(target_paragraphs=bounds, target_sequences=seq)
        row["status"] = "local_target_cache_unverified"
        if code != "REF" or switches.lower() not in ("", r"\h") or not expected:
            continue
        if f.node.tag == W + "fldSimple":
            contents = list(_visible(f.node))[1:]
        elif f.separator is not None and f.end is not None and para(f.end) == row["paragraph"]:
            contents = nodes[order[f.separator]+1:order[f.end]]
        else:
            continue
        if f.value and _plain(contents):
            row.update(status="saved_text_matches" if f.value == expected else "stale_cache",
                       bookmark_text=expected[:160])
            if (f.node not in nested and target_kind and row["status"]=="saved_text_matches"
                    and re.fullmatch(r"[0-9]{1,9}", seq[0]["saved_value"])
                    and expected.upper() in {seq[0]["saved_value"],"S"+seq[0]["saved_value"]}):
                cited_kind = _adjacent_label(f)
                if cited_kind and cited_kind != target_kind:
                    row.update(status="caption_kind_mismatch", literal_kind=cited_kind,
                               target_sequence_kind=target_kind, cache_text_matches=True)
    counts = Counter(n.get(W + "fldCharType") for n in nodes if n.tag == W + "fldChar")
    completed = sum(f.end is not None for f in fields)
    return {"fields":rows, "counts":dict(Counter(r["status"] for r in rows)),
            "unbalanced_fields":counts["begin"] != completed or counts["end"] != completed,
            "scope":"Saved active main story, one DOCX only; REF/PAGEREF never resolve against the companion. "
                    "A target not found here may exist in another story in this same DOCX (e.g. a header/footer); "
                    "it is not proven broken. Plain inline REF compares saved characters, not refreshed SEQ values, page numbers, artwork "
                    "or the author’s intended target. For ordinary numeric inline references, conflicting adjacent literal and local "
                    "sequence labels are flagged; matching labels do not prove semantic identity. Empty fields list does not verify textual citations."}
