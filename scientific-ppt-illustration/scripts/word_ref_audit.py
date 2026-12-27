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
_KIND_PREFIX = re.compile(r"(?<![a-z0-9_])(Figure|Fig\.?|Table|Scheme|Equation|Eq\.?|图|表)(\s*)(S)?$",re.I)


_PAREN_EQ = re.compile(r"(?<![a-z0-9_])(Equation|Eq\.?)(?:(?<=\.)[ \t]*|[ \t]+)\([ \t]*(S?)$",re.I)


def _right_marker(field):
    if field.node.tag == W+"fldSimple":return field.node
    if field.end is None or field.separator is None:return None
    run=field.end.getparent()
    if (run.tag==W+"r" and run.getparent() is field.node.getparent().getparent()
            and [c for c in run if c.tag!=W+"rPr"]==[field.end]):
        return run


def _closing_parenthesis(field):
    marker=_right_marker(field)
    if marker is None or marker.getparent().tag!=W+"p":return False
    closed=False
    for i,run in enumerate(marker.itersiblings()):
        if i>=16:return False
        if run.tag in {W+"bookmarkStart",W+"bookmarkEnd"}:continue
        if (run.tag!=W+"r" or not _baseline(run) or not _plain(list(run.iter()))
                or any(c.tag not in {W+"rPr",W+"t"} for c in run)):return False
        text="".join(t.text or "" for t in run.findall(W+"t"))
        if not closed:
            text=text.lstrip(" \t")
            if not text:continue
            if not text.startswith(")"):return False
            closed=True;text=text[1:]
        if text:return not (text[0].isalnum() or text[0]=="_")
    return closed


_QUALIFIED = re.compile(r"(?:\b(?:supplement(?:al|ary)?|supporting(?:\s+information)?|extended\s+data|appendix|s\.?i\.?)|补充(?:材料|信息)?|附(?:录)?)[\s:：-]*$",re.I)

def _baseline(run):
    props=run.find(W+"rPr")
    return props is None or (not any(props.find(W+k) is not None for k in ("rStyle","vanish","webHidden","specVanish")) and
           all(v.get(W+"val")=="baseline" for v in props.findall(W+"vertAlign")) and
           all(v.get(W+"val")=="0" for v in props.findall(W+"position")))

def _ordinary_text(nodes):
    return all(n.getparent().tag==W+"r" and _baseline(n.getparent()) for n in nodes if n.tag==W+"t")

def _adjacent_label(field, *, declaration=False, wrapped_equation=False):
    """Ordinary literal text immediately before this field; do not cross story, field or object boundaries."""
    marker = field.node
    if marker.tag == W+"fldChar":
        run = marker.getparent()
        if run.tag != W+"r" or any(c.tag not in {W+"rPr",W+"fldChar"} for c in run):
            return None
        marker = run
    if marker.getparent().tag != W+"p" or any(n.tag in {W+"fldSimple",W+"hyperlink"} for n in marker.iterancestors()):
        return None
    text, uncertain_style = "", ""
    complete = True
    uncertain_left = False
    for count, prev in enumerate(marker.itersiblings(preceding=True)):
        if count >= 20: return None
        if prev.tag in {W+"bookmarkStart",W+"bookmarkEnd"}:
            continue
        if prev.tag != W+"r" or any(c.tag not in {W+"rPr", W+"t"} for c in prev) or not _plain(list(prev.iter())):
            uncertain_left = prev.tag != W+"pPr"
            complete = complete and not uncertain_left
            break
        raw = "".join(t.text or "" for t in prev.findall(W+"t"))
        chunk = raw[-48:]
        complete = complete and len(raw)==len(chunk)
        text = chunk + text
        uncertain_style = ("." if _baseline(prev) else "?")*len(chunk) + uncertain_style
        if len(text)>=40:
            complete=False
            break
    m = _KIND_PREFIX.search(text)
    if not m and wrapped_equation and (eq:=_PAREN_EQ.search(text)):
        if (not (uncertain_left and eq.start()==0) and "?" not in uncertain_style[eq.start():]
                and _closing_parenthesis(field)):
            return "Equation",None if not eq[2] and _QUALIFIED.search(text[:eq.start()]) else eq[2].upper()
    if not m or (uncertain_left and m.start()==0):return None
    # Marker None means "not proven", distinct from the verified empty prefix.
    marker = "S" if m[3] else ""
    if ((declaration and (not complete or text[:m.start()].strip())) or "?" in uncertain_style[m.start():]
            or (not m[3] and _QUALIFIED.search(text[:m.start()]))
            or (m[3] and not m[2] and m[1][-1] not in ".图表")):
        marker=None
    return _KINDS[m[1].lower().rstrip(".")],marker


def _attached_panel(field, *, declaration=False):
    """An ordinary letter outside the cached number, not an enumerated child of a parent caption."""
    marker=_right_marker(field)
    if marker is None:return None
    p = marker.getparent()
    if p is None or p.tag != W+"p":return None
    if declaration:
        style = p.find(W+"pPr/"+W+"pStyle")
        if style is None or style.get(W+"val","").casefold()!="caption":return None
    text = ""
    # A known delimiter is enough; never read across a second field, break,
    # tracked insertion, anchor/hyperlink, or styled scientific superscript.
    for i,run in enumerate(marker.itersiblings()):
        if i>=16:return None
        if run.tag in {W+"bookmarkStart",W+"bookmarkEnd"}:continue
        if (run.tag!=W+"r" or not _baseline(run) or not _plain(list(run.iter()))
                or any(n.tag not in {W+"rPr",W+"t"} for n in run)):
            return None
        text += "".join(t.text or "" for t in run.findall(W+"t"))[:12]
        if text and not re.match(r"^[A-Za-z]",text):return None
        if len(text)>1:
            # A comma, dash or adjacency to more letters could be a list,
            # range or word. Do not allege a single-panel target discrepancy.
            return text[0].lower() if text[1] in (".:：" if declaration else ".。;；)]）】") else None
    return text.lower() if not declaration and re.fullmatch("[A-Za-z]",text) else None


def _field_flags(node):
    # Only the owning fldSimple or complex begin marker, not arbitrary descendants,
    # settings.updateFields, or the markers of an enclosing citation manager.
    flags={}
    for label,attr in (("dirty","dirty"),("locked","fldLock")):
        raw=node.get(W+attr)
        if raw is not None:
            flags[label]=(True if raw in ("true","1","on") else
                          False if raw in ("false","0","off") else "unrecognized")
    return flags


def _cache_review(row):
    states={"reference":row.get("field_flags",{})}
    # A bounded REF displaying bookmark *text* depends on an enclosed SEQ's
    # cached characters. PAGEREF/position switches do not read that number.
    if (row["status"] in ("saved_text_matches","stale_cache","caption_kind_mismatch","caption_series_mismatch","caption_panel_mismatch")
            and len(row.get("target_sequences",()))==1):
        states["bookmarked_sequence"]=row["target_sequences"][0].get("field_flags",{})
    dirty=[k for k,f in states.items() if f.get("dirty") is True]
    unknown=[k+"."+key for k,f in states.items() for key,value in f.items() if value=="unrecognized"]
    if not dirty and not unknown:return
    row["cache_review"]={"dirty_at":dirty,"unrecognized_at":unknown,
                         "locked_at":[k for k,f in states.items() if f.get("locked") is True]}
    if row["status"]=="saved_text_matches":
        # Preserve the true equality of the saved strings, but this row must no
        # longer be grouped/sampled as an ordinary matched cache in a brief.
        row.update(status="cache_marked_dirty" if dirty else "unrecognized_field_flag",cache_text_matches=True)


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
    seq_labels = {f.node:_adjacent_label(f,declaration=True) for f in fields if f.node in sequences and f.node not in nested}
    seq_panels = {f.node:_attached_panel(f,declaration=True) for f in fields
                  if seq_labels.get(f.node) and seq_labels[f.node][0] in ("Figure","Scheme")}
    known = {}
    for f in fields:
        op = re.match(r"\s*(PAGEREF|REF)\b", f.code, re.I)
        if not op:
            continue
        parsed = f.parsed()
        row = {"field":op[1].upper(), "paragraph":para(f.node), "saved_value":f.value[:160]}
        flags=_field_flags(f.node)
        if flags:row["field_flags"]=flags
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
            if len(seq_nodes)==1 and bounds[0] is not None and bounds[0]==bounds[1]:
                node=seq_nodes[0]
                # The field must be complete inside this bookmark, not an
                # embedded field result or a partly clipped simple-field tag.
                if (node not in nested and next(node.iterancestors(W+"fldSimple"),None) is None
                        and node not in nodes[end].iterancestors() and (flags:=_field_flags(node))):
                    seq=[dict(seq[0],field_flags=flags)]
            target = seq_labels.get(seq_nodes[0]) if len(seq_nodes)==1 else None
            if target and target[0].casefold()!=seq[0]["kind"].casefold():target=None
            if target and not _ordinary_text(span):target=(target[0],None)
            known[name] = (bounds, seq, "".join(n.text or "" for n in span if n.tag == W + "t")
                           if plain else None, target, seq_panels.get(seq_nodes[0]) if len(seq_nodes)==1 else None)
        bounds, seq, expected, target, panel = known[name]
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
            if (f.node not in nested and target and row["status"]=="saved_text_matches"
                    and re.fullmatch(r"[0-9]{1,9}", seq[0]["saved_value"])
                    and expected.upper() in {seq[0]["saved_value"],"S"+seq[0]["saved_value"]}):
                cited = _adjacent_label(f,wrapped_equation=_ordinary_text(contents))
                if cited and cited[0]!=target[0]:
                    row.update(status="caption_kind_mismatch",literal_kind=cited[0],
                               target_sequence_kind=target[0],cache_text_matches=True)
                elif cited and cited[1] is not None and target[1] is not None and _ordinary_text(contents):
                    shown=cited[1]+f.value.upper()
                    target_label=target[1]+seq[0]["saved_value"]
                    if shown!=target_label:
                        row.update(status="caption_series_mismatch",literal_kind=cited[0],
                                   literal_label=shown,target_sequence_kind=target[0],
                                   target_label=target_label,cache_text_matches=True)
                    elif panel and (cited_panel:=_attached_panel(f)) and panel!=cited_panel:
                        row.update(status="caption_panel_mismatch",literal_kind=cited[0],
                                   literal_label=shown+cited_panel,target_sequence_kind=target[0],
                                   target_label=target_label+panel,cache_text_matches=True)
    for row in rows:_cache_review(row)
    counts = Counter(n.get(W + "fldCharType") for n in nodes if n.tag == W + "fldChar")
    completed = sum(f.end is not None for f in fields)
    return {"fields":rows, "counts":dict(Counter(r["status"] for r in rows)),
            "unbalanced_fields":counts["begin"] != completed or counts["end"] != completed,
            "scope":"Saved active main story, one DOCX only; REF/PAGEREF never resolve against the companion. "
                    "A target not found here may exist in another story in this same DOCX (e.g. a header/footer); "
                    "it is not proven broken. Plain inline REF compares saved characters, not refreshed SEQ values, page numbers, artwork "
                    "or the author’s intended target. Explicit dirty on a reference or one complete non-nested SEQ in its compared "
                    "bookmark text is not a clean cache match. Lock alone is not an error; no field was recalculated or unlocked. "
                    "For ordinary numeric inline references, conflicting adjacent literal and local "
                    "sequence kinds, literal S-series labels or separately captioned compact panel suffixes are flagged; matching labels do not prove semantic identity. Empty fields list does not verify textual citations."}
