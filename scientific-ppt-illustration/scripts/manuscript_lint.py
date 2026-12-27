# SPDX-License-Identifier: MIT
"""Read-only publication checks for numbered objects and manuscript text."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from caption_source_scope import TOKEN_EDGE, local_object_text
from manuscript_constraints import accepts, by_role, paragraph_values
from manuscript_semantics import _ABSTRACT_END_REVIEW, _CAPTION, _FRONT_STRIP, _TABLE_FRONT_REVIEW, build_index, table_front_candidate
from manuscript_spec import load_spec

_TOKEN = r"(?:[Ss]?\d{1,9}[A-Za-z]?|[A-Z])(?![A-Za-z0-9" + TOKEN_EDGE + "])"
# Only an explicit equation introducer owns parenthesized equation numbers.
# Bare notebook IDs, (sub)panel letters and mathematics are not captions.
_EQ_NUM = r"\([ \t]*([Ss]?[0-9]{1,9})[ \t]*\)(?![A-Za-z0-9_" + TOKEN_EDGE + "])"
_LABEL = re.compile("(?<!" + TOKEN_EDGE + r")\b(?:((?i:Figures?|Figs?\.?|Tables?|Schemes?|Equations?|Eqs?\.?))(?:(?<=\.)\s*|\s+)(" + _TOKEN +
                    r")|(?i:(Equations?|Eqs?\.?))(?:(?<=\.)[ \t]*|[ \t]+)" + _EQ_NUM + ")")
_EQ_NEXT = re.compile(r"[ \t]*(,(?:[ \t]*(?i:and)\b)?|(?i:and)\b|[–—-])[ \t]*" + _EQ_NUM)
_NEXT = re.compile(r"\s*(?P<sep>,(?:\s*(?i:and))?|(?i:and)\b|[–—-])\s*(?P<label>" + _TOKEN + r")")
_UNIT = re.compile(r"(?<![A-Za-z])\d(?:[\d,.]*\d)?(°C|°F|K|mV|V|A|mA|μA|uA|nA|nm|μm|um|mm|cm|mL|μL|uL|L|mg|g|kg|mol|mmol|μmol|%)\b")
_FULLWIDTH = re.compile(r"[，。；：！？]" )


def _kind(value):
    value = value.casefold().rstrip(".").removesuffix("s")
    return {"fig": "Figure", "figure": "Figure", "table": "Table",
            "scheme": "Scheme", "eq": "Equation", "equation": "Equation"}[value]


def _number(value):
    match = re.match(r"S?(\d+)", value, re.IGNORECASE)
    return (value[:1].upper() == "S", int(match.group(1))) if match else (False, None)


def _finding(code, severity, message, **extra):
    return {"code": code, "severity": severity, "message": message, **extra}


def _declaration(row, text):
    match=_CAPTION.match(text)
    if match:return _kind(match[1]),match[2],match.end()
    native=row.get("native_caption")
    if native and text[:native["prefix_end"]] == row["text"][:native["prefix_end"]]:return native["kind"],native["label"],native["prefix_end"]
    return None


def _captions(index):
    result = defaultdict(list)
    for row in index["paragraphs"]:
        if row.get("role") == "text_box" or row.get("container") == "text_box":
            continue
        text=local_object_text(row)
        declaration=_declaration(row, text)
        if declaration:
            kind,label,end=declaration
            result[kind].append({"label":label,"paragraph":row["paragraph"],"title_start":end,
                                 "text": text, "role": row["role"],
                                 **({"declaration_basis":row["native_caption"]["basis"]} if row.get("native_caption") else {})})
    return result


def _check_numbers(captions, *, gaps_verified=True):
    findings = []
    for kind, rows in captions.items():
        seen = defaultdict(list)
        for row in rows:
            seen[row["label"].upper()].append(row["paragraph"])
        for label, locations in seen.items():
            if len(locations) > 1:
                findings.append(_finding("duplicate_caption_number", "error",
                    f"{kind} {label} appears more than once",
                    kind=kind, paragraphs=locations))
        if not gaps_verified:continue  # unresolved native directory may conceal a real caption
        for series in (False, True):
            values = sorted({number for label in seen
                             for supplement, number in [_number(label)]
                             if supplement == series and number is not None})
            gaps = [(a+1, b-1) for a, b in pairwise(values) if b > a+1]
            if gaps:
                # Bound output for typos such as Figure 20261224.
                missing = ([n for a, b in gaps for n in range(a, b+1)]
                           if sum(b-a+1 for a, b in gaps) <= 1000 else [])
                summary = ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in gaps)
                findings.append(_finding("caption_number_gap", "warning",
                    f"{kind} numbering skips {summary}", kind=kind, supplement=series,
                    missing=missing, missing_ranges=gaps))
    return findings


_PANEL_SEP = r"(?:[,、](?:\s*and\b)?|and\b|[–—-])"
_PAREN_PANELS = re.compile(r"\s*\(\s*([a-z](?:\s*" + _PANEL_SEP + r"\s*[a-z])*)\s*\)(?![A-Za-z0-9" + TOKEN_EDGE + "])",re.I|re.ASCII)
_WRAPPED_JOIN = re.compile(r"\s*(" + _PANEL_SEP + r"|to\b|through\b)\s*(?=\()", re.I|re.ASCII)
_EXPLICIT_PANEL_RANGE = re.compile(r"\s*([–—-]|to\b|through\b)\s*",re.I|re.ASCII)
_RANGE_SEPARATORS = {"-","–","—","to","through"}
_SHORT_PANEL = re.compile(r"\s*(?P<sep>,(?:\s*and)?|and\b|[–—-])\s*(?P<letter>[a-z])(?![A-Za-z0-9" + TOKEN_EDGE + "])")
_SPLIT_PANEL = re.compile("(" + _PANEL_SEP + ")",re.I|re.ASCII)


def _interior_letters(left,right):
    uppercase=left.isupper() and right.isupper()
    return (chr(v).upper() if uppercase else chr(v) for v in range(ord(left.lower())+1,ord(right.lower())))


def _citation_labels(text, *, equation_text=None):
    """Expand common numeric and panel ranges without guessing unbounded identities."""
    consumed=0
    for match in _LABEL.finditer(text):
        if match.start()<consumed:continue  # explicit repeated kind at a range endpoint
        if match[3]:
            plain=equation_text if equation_text is not None else text
            if plain[match.start():match.end()]!=match[0]:continue
            previous=match[4]; pos=match.end()
            yield "Equation",previous
            while (more:=_EQ_NEXT.match(plain,pos)):
                sep,label=more[1],more[2]
                if sep in {"-","–","—"}:
                    left,right=_number(previous),_number(label)
                    if left[0]==right[0] and 0<right[1]-left[1]<=1000:
                        for n in range(left[1]+1,right[1]):
                            yield "Equation",("S" if left[0] else "")+str(n)
                    else:yield "pending_range",text[match.start():more.end()][:160]
                elif not match[3].rstrip(".").lower().endswith("s"):break
                yield "Equation",label
                pos,previous=more.end(),label
            continue
        kind, previous = _kind(match[1]), match[2]
        pos=match.end()
        def parenthesized(label, at):
            m=_PAREN_PANELS.match(text,at) if kind in ("Figure","Scheme") and re.fullmatch(r"[sS]?\d+",label) else None
            if not m:return [label],at
            pieces=[p.strip() for p in _SPLIT_PANEL.split(m[1])]
            letters=[pieces[0]]
            for sep,nxt in zip(pieces[1::2],pieces[2::2]):
                if sep in "-–—":
                    lo,hi=ord(letters[-1].lower()),ord(nxt.lower())
                    if hi<=lo:return [],m.end()
                    letters.extend(_interior_letters(letters[-1],nxt))
                letters.append(nxt)
            return [label+c for c in letters],m.end()
        labels,pos=parenthesized(previous,pos)
        if not labels:yield "pending_range",text[match.start():pos][:160];continue
        for label in labels:yield kind,label
        previous=labels[-1]
        while True:
            single_left=len(labels)==1
            panel=re.fullmatch(r"([sS]?\d+)([A-Za-z])",previous) if kind in ("Figure","Scheme") else None
            # Only an already established Figure/Scheme panel supplies the parent
            # of a following "(c)". Never promote bare "(c)" elsewhere in prose.
            dash=_EXPLICIT_PANEL_RANGE.match(text,pos) if panel else None
            repeated=_LABEL.match(text,dash.end()) if dash else None
            wrapped=_WRAPPED_JOIN.match(text,pos) if panel else None
            short=_SHORT_PANEL.match(text,pos) if panel else None
            more=_NEXT.match(text,pos)
            if repeated and repeated[1] and _kind(repeated[1])==kind:
                sep=dash[1].casefold()
                labels,pos=parenthesized(repeated[2],repeated.end())
                consumed=pos
            elif wrapped:
                sep=wrapped[1].casefold()
                labels,end=parenthesized(panel[1],wrapped.end())
                if end==wrapped.end():
                    if sep in _RANGE_SEPARATORS:
                        # The author wrote a range but its second endpoint is
                        # not a supported panel. Do not silently certify it.
                        stop=text.find(")",end,end+40)
                        yield "pending_range",f"{kind} {previous}{wrapped[1]}{text[end:stop+1] if stop!=-1 else '(…)'}"
                    break  # e.g. "and (a.u.)" is not another panel
                pos=end
            elif short:
                sep=short["sep"];labels=[panel[1]+short["letter"]];pos=short.end()
            elif more:
                sep,token=more["sep"],more["label"]
                # Preserve the SI series in "Figs. S3–5(a)"; its whole-to-panel
                # interior is not established, but the explicit end is S5a, not 5a.
                if sep in {"–","—","-"} and re.fullmatch(r"[sS]\d+",previous) and token.isdigit():
                    token=previous[0]+token
                labels,pos=parenthesized(token,more.end())
            else:break
            if not labels:yield "pending_range",text[match.start():pos][:160];break
            label=labels[0]
            if sep in _RANGE_SEPARATORS:
                right=re.fullmatch(r"([sS]?\d+)([A-Za-z])",label)
                if panel and right:
                    if (single_left and len(labels)==1 and panel[1].casefold()==right[1].casefold()
                            and panel[2].lower()<right[2].lower()):
                        for letter in _interior_letters(panel[2],right[2]):yield kind,panel[1]+letter
                    else:yield "pending_range",f"{kind} {previous}–{', '.join(labels)}"
                elif panel or (right and kind in ("Figure","Scheme")):
                    yield "pending_range",f"{kind} {previous}–{label}"
                start=re.fullmatch(r"([sS]?)([0-9]+)",previous)
                stop=re.fullmatch(r"([sS]?)([0-9]+)",label)
                if start and stop and start[1].lower()==(stop[1] or start[1]).lower():
                    low,high=int(start[2]),int(stop[2])
                    if 1<high-low<=1000:
                        for number in range(low+1,high):yield kind,start[1]+str(number)
                    elif high-low>1000:yield "pending_range",f"{kind} {previous}–{labels[0]}"
            for word in labels:yield kind,word
            previous=labels[-1]


def _check_references(index, captions, require=True, companions=(), role="provided"):
    from caption_bindings import catalog, resolve
    other_role = "si" if role == "main" else "main" if role == "si" else "companion"
    records = catalog([(role,index,captions)] + [(other_role,c,_captions(c)) for c in companions], _CAPTION)
    findings, first_seen, evidence = [], {}, []
    open_scope = any(row.get("unclosed_citation_field") or row.get("unverified_directory_field") for doc in (index,*companions) for row in doc["paragraphs"])
    rows_by_doc = ((doc, row) for doc in (index, *companions) for row in doc["paragraphs"])
    for doc, row in rows_by_doc:
        text = local_object_text(row)
        if not text.strip() or row["role"] == "text_box" or row.get("container") == "text_box":
            continue
        # A caption's own number is a declaration, not a citation. Subsequent
        # references in its prose (e.g. "see Fig. S4") still need real targets.
        declaration = _declaration(row, text)
        caption = bool(declaration or not row.get("managed_citation_ranges") and not row.get("directory_result_ranges") and
                       row["role"] in {"Figure", "Table", "Scheme", "Equation"})
        eq=local_object_text({**row,"text":row["equation_citation_text"]}) if "equation_citation_text" in row else None
        if declaration:
            text = text[declaration[2]:]
            if eq is not None:eq=eq[declaration[2]:]
        for kind, label in _citation_labels(text,equation_text=eq):
            if kind == "pending_range":
                if doc is index:
                    findings.append(_finding("citation_range_unverified", "warning",
                        f"Range cannot be expanded unambiguously within bounds: {label}", paragraph=row["paragraph"]))
                continue
            status,targets,key = resolve(records,kind,label)
            if open_scope and status != "ambiguous":
                status = "unverified_caption_scope"
            if doc is index:
                observation={"document_role":role, "paragraph":row["paragraph"], "kind":kind, "label":label,
                             "context":"caption" if caption else "body", "status":status, "targets":targets}
                evidence.append(observation)
                if status=="unverified_caption_scope":
                    findings.append(_finding("caption_target_scope_unverified","warning",
                        f"{kind} {label}: target absence or uniqueness cannot be proved across an unresolved generated field scope", **observation))
                elif status=="ambiguous":
                    findings.append(_finding("ambiguous_caption_target","warning",
                        f"{kind} {label}: more than one caption location; no target selected", **observation))
                elif status=="parent_only_unverified" and targets[0]["declared_panels"]:
                    findings.append(_finding("panel_not_declared","warning",
                        f"{kind} {label}: parent found, requested panel not among the explicitly enumerated letters; inspect the figure", **observation))

            if not caption:
                # Keep "cited in body text" distinct from "mentioned by a caption".
                first_seen.setdefault(key, row["paragraph"])
            if doc is index and status == "missing":
                findings.append(_finding("missing_caption", "error",
                    f"{kind} {label} has no matching caption", paragraph=row["paragraph"],
                    kind=key[0], label=label, **({"context": "caption"} if caption else {})))
    uncertain = [row["paragraph"] for row in index["paragraphs"] if row.get("unclosed_citation_field")]
    if uncertain:
        findings.append(_finding("citation_field_scope_unverified", "warning",
            "An identified citation or bibliography field is unclosed. Its tail is not evidence of authored object references.",
            paragraphs=uncertain))
    uncertain_directories=[row["paragraph"] for row in index["paragraphs"] if row.get("unverified_directory_field")]
    if uncertain_directories:
        findings.append(_finding("directory_field_scope_unverified","warning",
            "A possible directory field lacks a complete boundary or a certain literal operator. Its cached lines are not proof of manuscript captions.",
            paragraphs=uncertain_directories))
    # If local prose might resume beyond an undelimited field in either
    # document, absence of a citation is not proved.
    if require and not open_scope:
        for kind, rows in captions.items():
            for row in rows:
                key = (kind, row["label"].casefold())
                if key not in first_seen:
                    findings.append(_finding("unreferenced_caption", "warning",
                        f"{kind} {row['label']} is never cited in body text",
                        paragraph=row["paragraph"], kind=kind, label=row["label"]))
    duplicates=[{"kind":kind,"label":rows[0]["label"],"targets":rows} for (kind,_),rows in records.items()
                if len({r["document_role"] for r in rows})>1]
    return findings, evidence, duplicates


def _check_text(index, check_units=True):
    findings = []
    for row in index["paragraphs"]:
        if row["role"] in {"reference_item", "references_heading", "text_box","directory_cache"}:
            continue
        text = re.sub(r"https?://\S+|\b10\.\d{4,9}/\S+|(?:[a-z]:\\|/)\S+|\S+\.(?:docx|opju|csv|tsv|txt|xlsx|png|tiff?)\b",
                      "", local_object_text(row) if row.get("directory_result_ranges") else row["text"], flags=re.IGNORECASE)
        if not text.strip():
            continue
        latin = bool(re.search(r"[A-Za-z]{3,}", text))
        cjk = bool(re.search(r"[\u3400-\u9fff]", text))
        if _FULLWIDTH.search(text) and latin and not cjk:
            findings.append(_finding("mixed_punctuation", "warning",
                "English structural text contains full-width punctuation",
                paragraph=row["paragraph"]))
        if check_units:
            for match in _UNIT.finditer(text):
                if match.group(1) != "%":
                    findings.append(_finding("unit_spacing", "warning",
                        f"Add a space before unit {match.group(1)}",
                        paragraph=row["paragraph"], unit=match.group(1),
                        match=match.group(0)))
    return findings


def _word_count(text):
    return len(re.findall(r"[\w]+(?:[-’'][\w]+)*", text))


_JACS_END = re.compile(
    r"acknowledg(?:e)?ments?|associated content|supporting information|author information|"
    r"author contributions?|competing interests?|conflicts? of interest|funding sources|data availability(?: statement)?|references|bibliography|致谢|参考文献|补充(?:材料|信息)", re.I)
_JACS_START = re.compile(
    r"introduction|background|results(?: and discussion)?|discussion|experimental(?: section)?|引言|结果与讨论", re.I)


def _communication_subtotal(index):
    """Only native main-story text from the abstract/main start, never front or back matter."""
    rows = [r for r in index["paragraphs"] if r.get("container") == "body" and r["text"].strip()]
    # Without an explicit abstract start, a recognized main section gives a
    # safe partial count; do not guess the beginning from unstyled bylines.
    start = next((i for i,r in enumerate(rows) if r["role"] in {"abstract", "abstract_heading"}), None)
    if start is None:
        start = next((i for i,r in enumerate(rows) if r["role"].startswith("heading")
                      and _JACS_START.fullmatch(r["text"].strip(" :："))), None)
    if start is None:
        return [], "no identifiable abstract or main-text start"
    roles = {"body", "abstract", "Figure", "Table", "Scheme", "Equation", "equation"}
    words = []
    for i,r in enumerate(rows[start:], start):
        text = r["text"].strip()
        label = re.split(r"[:：]", text, maxsplit=1)[0].strip()
        if r["role"] == "references_heading" or _JACS_END.fullmatch(label):
            if any(t["role"].startswith("heading") and _JACS_START.fullmatch(t["text"].strip(" :："))
                   for t in rows[i+1:]):
                return [], "ambiguous end of main text: a scientific section follows an apparent end-matter marker"
            break
        if r["role"] in roles:
            words.append(re.sub(r"^(?:abstract|摘要)\s*[:：]\s*", "", text, flags=re.I)
                         if r["role"] == "abstract" else text)
    return words, "visible text subtotal only; confirm section boundaries, graphical text and figure footnotes manually"


def _check_format(index, spec):
    findings, pending, executed = [], [], set()
    if not spec:
        return findings, pending, executed
    fields = by_role(spec)
    blocks = defaultdict(list)
    table_front = set()
    uncertain_abstract = any(row.get("uncertain_abstract_end") for row in index["paragraphs"])
    labels = {"size_pt": "font_size_mismatch", "font_candidates": "font_mismatch",
              "line_spacing": "line_spacing_mismatch", "bold": "bold_missing"}
    for row in index["paragraphs"]:
        role, content = row["role"], row["text"].strip()
        if not content or (role == "abstract" and uncertain_abstract):
            continue
        if table_front_candidate(row):
            table_front.add(role)
            continue
        strip = _FRONT_STRIP.get(role)
        if strip:
            content = re.sub(strip, "", content, flags=re.IGNORECASE)
        blocks[role].append(content)
        actual = row["run_format"]
        observed = {"font_candidates": actual["fonts"], "size_pt": actual["sizes_pt"],
                    "line_spacing": [paragraph_values(row)["line_spacing"]],
                    "bold": [actual.get("all_bold", actual["bold"])]}
        for key, values in observed.items():
            rule = fields.get(role, {}).get(key)
            if not rule or rule["strength"] not in {"required", "prohibited", "recommended"}:
                continue
            if key == "bold" and not rule["value"]:
                values = [actual["bold"]]
            checks = [accepts(v, rule) for v in values]
            if any(v is not None for v in checks):
                executed.add((role, key))
            if False in checks:
                findings.append(_finding(labels[key], "warning",
                    f"{role} {key} differs from the selected spec", paragraph=row["paragraph"],
                    role=role, expected=rule["value"], observed=values,
                    kind=rule["kind"], strength=rule["strength"]))
    for policy in spec.get("policies", []):
        if not isinstance(policy, dict) or policy.get("strength") != "prohibited":
            continue
        terms = policy.get("excluded_title_words")
        if not isinstance(terms, list) or not terms or not all(isinstance(t, str) and t.strip() for t in terms):
            continue
        pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, terms)) + r")\b", re.I)
        for row in index["paragraphs"]:
            if row["role"] != "title" or table_front_candidate(row) or not row["text"].strip():
                continue
            executed.add(("title", "excluded_title_words"))
            hits = pattern.findall(row["text"])
            if hits:
                findings.append(_finding("prohibited_title_word", "error",
                    "The selected journal excludes these words from the manuscript title",
                    role="title", paragraph=row["paragraph"], observed=hits,
                    strength="prohibited", source_url=policy.get("source")))
        if ("title", "excluded_title_words") not in executed:
            pending.append({"role": "title", "property": "excluded_title_words",
                            "reason": _TABLE_FRONT_REVIEW if "title" in table_front else "no recognized manuscript title"})
    prov = spec.get("provenance", {})
    for role, rules in fields.items():
        for key, rule in rules.items():
            if (key not in {"words", "characters", "characters_with_spaces"} or rule.get("conflict")
                    or rule["strength"] not in {"required", "prohibited", "recommended"}):
                continue
            if rule.get("count_scope") == "unresolved":
                # Do not substitute a bare body count for a requested total.
                continue
            values = blocks.get(role, [])
            if role == "manuscript":
                # The JACS Communication rule includes graphical elements but
                # excludes references. A visible-text subtotal alone may prove
                # excess, never compliance when graphics/notes remain unchecked.
                if (key != "words" or rule["kind"] != "maximum"
                        or (prov.get("id", prov.get("journal_id")), prov.get("article_type")) != ("jacsat", "Communication")):
                    continue
                values, reason = _communication_subtotal(index)
                pending.append({"role": role, "property": key, "reason": reason,
                                "visible_subtotal": _word_count(" ".join(values)) if values else None,
                                "value": rule["value"]})
            if not values:
                continue
            # A word limit on an abstract can cover multiple paragraphs;
            # separate captions/titles have individual limits.
            units = ([" ".join(values)] if role in {"body", "abstract", "manuscript", "supplementary"}
                     else values)
            for content in units:
                n = (_word_count(content) if key == "words" else
                     len(content) if key == "characters_with_spaces" else len(re.sub(r"\s", "", content)))
                verdict = accepts(n, rule)
                if verdict is None:
                    continue
                executed.add((role, key))
                if not verdict:
                    findings.append(_finding("word_count_mismatch" if key == "words" else "character_count_mismatch",
                        "warning", f"Check the {role} {key} count", role=role, property=key,
                        expected=rule["value"], observed=n, kind=rule["kind"], strength=rule["strength"],
                        **({"source_url": rule["source"]} if isinstance(rule.get("source"), str)
                           and rule["source"].startswith(("https://", "http://")) else {})))
    for role, rules in fields.items():
        for key, rule in rules.items():
            if (role, key) not in executed:
                pending.append({"role": role, "property": key, "reason": (_ABSTRACT_END_REVIEW if role == "abstract" and uncertain_abstract
                                          else _TABLE_FRONT_REVIEW if role in table_front and not blocks.get(role)
                                          else "not evaluated: missing recognized text/format or unsupported/conditional rule"),
                                "kind": rule["kind"], "value": rule["value"]})
    return findings, pending, executed


def lint(source, *, spec=None, spec_name=None, companion=None, companion_spec=None, native_refs=False, companion_native_refs=None, single_role="provided"):
    selected = load_spec(spec, name=spec_name) if spec is not None or spec_name else None
    def preflight(rule):
        return (rule or {}).get("provenance", {}).get("id") == "jacsat"
    index = build_index(source, native_refs=native_refs, revision_preflight=preflight(selected))
    if companion is None:
        return lint_index(index, selected, document_role=single_role)
    if Path(source).resolve()==Path(companion).resolve():
        raise ValueError("A joint review needs distinct main manuscript and SI sources")
    companion_spec = companion_spec or (selected or {}).get("supplement_spec")
    linked_spec = (load_spec(name=companion_spec) if isinstance(companion_spec, str)
                   else load_spec(companion_spec) if companion_spec else None)
    other = build_index(companion, native_refs=native_refs if companion_native_refs is None else companion_native_refs,
                        revision_preflight=preflight(linked_spec))
    result = lint_index(index, selected, companions=[other], document_role="main")
    linked = lint_index(other, linked_spec, companions=[index], document_role="si")
    result["companion"] = linked
    result["document_scope"] = {"mode":"joint_read_only",
        "role_basis":"first file is main, second is SI; the supplied order is not inferred from file names",
        "documents":[{"role":role,"file":Path(r["source"]).name,"source_sha256":r["source_sha256"],"profile":r["spec"]}
                     for role,r in (("main",result),("si",linked))]}
    if linked["status"] == "review":
        result["status"] = "review"
    return result


def lint_index(index, selected=None, *, companions=(), document_role="provided"):
    """Check the same immutable snapshot used for role inspection."""
    captions = _captions(index)
    findings = []
    findings.extend(_check_numbers(captions,gaps_verified=not any(r.get("unverified_directory_field") for r in index["paragraphs"])))
    lint_options = (selected or {}).get("lint", {})
    ref_findings, refs, duplicates = _check_references(index,captions,require=lint_options.get("require_caption_references",True),
                                           companions=companions,role=document_role)
    findings.extend(ref_findings)
    native = index.get("native_word_references")
    flag_reviews=[]
    if native is not None:
        for item in native["fields"]:
            if item["status"] not in ("saved_text_matches","cache_marked_dirty","unrecognized_field_flag"):
                detail = (f"literal {item['literal_kind']} points to SEQ {item['target_sequence_kind']}; "
                          "same cached number does not verify identity" if item["status"] == "caption_kind_mismatch"
                          else f"shown {item['literal_kind']} {item['literal_label']}, local bookmark points to "
                               f"{item['target_sequence_kind']} {item['target_label']}; cache matches, check intended target"
                               if item["status"] in ("caption_series_mismatch","caption_panel_mismatch") else item["status"])
                findings.append(_finding("word_ref_" + item["status"], "warning",
                    f"{item['field']} {item.get('bookmark', '')}: {detail}",
                    paragraph=item["paragraph"], document_role=document_role))
            if review:=item.get("cache_review"):
                flag_reviews.append(review)
                code="cache_marked_dirty" if review["dirty_at"] else "unrecognized_field_flag"
                detail=("Saved cache marked dirty at "+", ".join(review["dirty_at"])
                        if review["dirty_at"] else "Unrecognized saved field flags")
                if review["unrecognized_at"]:detail+="; unknown: "+", ".join(review["unrecognized_at"])
                if review["locked_at"]:detail+="; recalculation locked at "+", ".join(review["locked_at"])
                findings.append(_finding("word_ref_"+code,"warning",
                    f"{item['field']} {item.get('bookmark','')}: {detail}. No refresh or unlock was performed.",
                    paragraph=item["paragraph"],document_role=document_role,cache_review=review))
        if native["unbalanced_fields"]:
            findings.append(_finding("word_ref_incomplete_field_structure", "warning",
                "Unbalanced field markers in this document; the native field inventory may be incomplete.",
                document_role=document_role))
    markup = index.get("submission_markup")
    if markup and markup["submission_markup_status"] != "no_detected_markup":
        findings.append(_finding("submission_markup_review", "warning",
            "Check saved revisions/comments separately from Track Changes before submission. Annotated files belong to review only.",
            document_role=document_role, source_url="https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat"))
    findings.extend(_check_text(index, lint_options.get("check_units", True)))
    format_findings, pending, executed = _check_format(index, selected)
    findings.extend(format_findings)
    policies = (selected or {}).get("policies", [])
    provenance = (selected or {}).get("provenance", {})
    source_pending = provenance.get("pending", []) + provenance.get("review", [])
    manual_review = bool(pending or policies or source_pending)
    errors = sum(item["severity"] == "error" for item in findings)
    warnings = sum(item["severity"] == "warning" for item in findings)
    return {
        "schema": "scientific-manuscript-lint-v1",
        "source": index["source"], "source_sha256": index["source_sha256"],
        "spec": selected.get("name") if selected else None,
        **({"journal_scope": {k: provenance[k] for k in ("id", "article_type", "article_type_basis", "part", "stage")
                              if k in provenance}} if provenance.get("id") else {}),
        "status": "review" if findings or manual_review or duplicates or any(r["status"]=="parent_only_unverified" for r in refs) else "found",
        **({"native_word_references": dict(native, document_role=document_role)} if native is not None else {}),
        **({"submission_markup": markup} if markup else {}),
        "citation_bindings": refs, "cross_document_duplicate_captions":duplicates,
        **({"excluded_literature_evidence": {
            "bibliographic_paragraphs":sum(bool(r.get("bibliography_entry")) for r in index["paragraphs"]),
            "paragraphs_with_managed_result_boundaries":sum(bool(r.get("managed_citation_ranges")) for r in index["paragraphs"])
        }} if any(r.get("bibliography_entry") or r.get("managed_citation_ranges") for r in index["paragraphs"]) else {}),
        **({"excluded_directory_evidence":{"paragraphs_with_directory_result_boundaries":n}}
           if (n:=sum(bool(r.get("directory_result_ranges")) for r in index["paragraphs"])) else {}),
        "citation_boundary": "Caption text only. Parent lookup does not prove a subpanel, image content, Word REF target or scientific claim.",
        "findings": findings,
        "rule_coverage": {"evaluated": [list(pair) for pair in sorted(executed)],
                          "pending": pending, "manual_policies": policies,
                          "source_review": source_pending},
        "summary": {"errors": errors, "warnings": warnings,
                    **({"field_flag_review":{"reference_rows":len(flag_reviews),
                          "dirty_reference":sum("reference" in v["dirty_at"] for v in flag_reviews),
                          "dirty_bookmarked_sequence":sum("bookmarked_sequence" in v["dirty_at"] for v in flag_reviews),
                          "rows_with_lock":sum(bool(v["locked_at"]) for v in flag_reviews),
                          "rows_with_unknown_flags":sum(bool(v["unrecognized_at"]) for v in flag_reviews)}}
                       if flag_reviews else {}),
                    "captions": sum(map(len, captions.values())),
                    "paragraphs": index["summary"]["paragraph_count"]},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--spec-name")
    parser.add_argument("--companion", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = lint(args.source, spec=args.spec, spec_name=args.spec_name, companion=args.companion)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(text + "\n")
    print(text)
    return 0 if result["status"] == "found" else 1


if __name__ == "__main__":
    raise SystemExit(main())
