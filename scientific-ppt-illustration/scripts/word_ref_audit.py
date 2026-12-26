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
        if n.tag in _INLINE:
            continue
        if (n.getparent() is None or n.getparent().tag != W + "rPr"
                or n.tag in {W + x for x in ("vanish", "webHidden", "specVanish", "rPrChange")}):
            return False
    return True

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
            known[name] = (bounds, [sequences[n][1] for n in span if n in sequences and sequences[n][0] < end],
                           "".join(n.text or "" for n in span if n.tag == W + "t") if plain else None)
        bounds, seq, expected = known[name]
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
    counts = Counter(n.get(W + "fldCharType") for n in nodes if n.tag == W + "fldChar")
    completed = sum(f.end is not None for f in fields)
    return {"fields":rows, "counts":dict(Counter(r["status"] for r in rows)),
            "unbalanced_fields":counts["begin"] != completed or counts["end"] != completed,
            "scope":"Saved active main story, one DOCX only; REF/PAGEREF never resolve against the companion. "
                    "A target not found here may exist in another story in this same DOCX (e.g. a header/footer); "
                    "it is not proven broken. Plain inline REF compares saved characters, not refreshed SEQ values, page numbers, artwork "
                    "or the author’s intended target. Empty fields list does not verify textual citations."}
