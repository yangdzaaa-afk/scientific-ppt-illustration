# SPDX-License-Identifier: MIT
"""Read-only publication checks for numbered objects and manuscript text."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from manuscript_constraints import accepts, by_role, paragraph_values
from manuscript_semantics import _CAPTION, build_index
from manuscript_spec import load_spec

_LABEL = re.compile(r"\b(Figure|Fig\.?|Table|Scheme|Equation|Eq\.?)\s+(S?\d+[A-Za-z]?|[A-Z])(?![A-Za-z0-9])", re.IGNORECASE)
_UNIT = re.compile(r"(?<![A-Za-z])\d(?:[\d,.]*\d)?(°C|°F|K|mV|V|A|mA|μA|uA|nA|nm|μm|um|mm|cm|mL|μL|uL|L|mg|g|kg|mol|mmol|μmol|%)\b")
_FULLWIDTH = re.compile(r"[，。；：！？]" )


def _kind(value):
    value = value.casefold().rstrip(".")
    return {"fig": "Figure", "figure": "Figure", "table": "Table",
            "scheme": "Scheme", "eq": "Equation", "equation": "Equation"}[value]


def _number(value):
    match = re.match(r"S?(\d+)", value, re.IGNORECASE)
    return (value[:1].upper() == "S", int(match.group(1))) if match else (False, None)


def _finding(code, severity, message, **extra):
    return {"code": code, "severity": severity, "message": message, **extra}


def _captions(index):
    result = defaultdict(list)
    for row in index["paragraphs"]:
        if row.get("role") == "text_box" or row.get("container") == "text_box":
            continue
        match = _CAPTION.match(row["text"])
        if match:
            kind = _kind(match[1])
            result[kind].append({"label": match[2], "paragraph": row["paragraph"],
                                 "text": row["text"], "role": row["role"]})
    return result


def _check_numbers(captions):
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


def _check_references(index, captions, require=True, companions=()):
    known = {(kind, row["label"].casefold()) for kind, rows in captions.items() for row in rows}
    for other in companions:
        known.update((kind, row["label"].casefold()) for kind, rows in _captions(other).items() for row in rows)
    findings, first_seen = [], {}
    rows_by_doc = ((doc, row) for doc in (index, *companions) for row in doc["paragraphs"])
    for doc, row in rows_by_doc:
        if not row["text"].strip() or row["role"] in {"Figure", "Table", "Scheme", "Equation", "text_box"}:
            continue
        for match in _LABEL.finditer(row["text"]):
            key = (_kind(match[1]), match[2].casefold())
            if key not in known and key[0] in {"Figure", "Scheme"}:
                parent = (key[0], re.sub(r"(?<=\d)[a-z]$", "", key[1]))
                if parent in known:
                    key = parent
            first_seen.setdefault(key, row["paragraph"])
            if doc is index and key not in known:
                findings.append(_finding("missing_caption", "error",
                    f"{match[0]} has no matching caption", paragraph=row["paragraph"],
                    kind=key[0], label=match[2]))
    if require:
        for kind, rows in captions.items():
            for row in rows:
                key = (kind, row["label"].casefold())
                if key not in first_seen:
                    findings.append(_finding("unreferenced_caption", "warning",
                        f"{kind} {row['label']} is never cited in body text",
                        paragraph=row["paragraph"], kind=kind, label=row["label"]))
    return findings


def _check_text(index, check_units=True):
    findings = []
    for row in index["paragraphs"]:
        if row["role"] in {"reference_item", "references_heading", "text_box"}:
            continue
        text = re.sub(r"https?://\S+|\b10\.\d{4,9}/\S+|(?:[a-z]:\\|/)\S+|\S+\.(?:docx|opju|csv|tsv|txt|xlsx|png|tiff?)\b",
                      "", row["text"], flags=re.IGNORECASE)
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


def _check_format(index, spec):
    findings = []
    if not spec:
        return findings
    fields = by_role(spec)
    words = defaultdict(int)
    labels = {"size_pt": "font_size_mismatch", "font_candidates": "font_mismatch",
              "line_spacing": "line_spacing_mismatch", "bold": "bold_missing"}
    for row in index["paragraphs"]:
        role = row["role"]
        if not row["text"].strip() or role not in fields:
            continue
        if "words" in fields[role]:
            content = re.sub(r"^(abstract|摘要)\s*[:：]\s*", "", row["text"].strip(), flags=re.IGNORECASE)
            words[role] += len(re.findall(r"[\w]+(?:[-’'][\w]+)*", content))
        actual = row["run_format"]
        observed = {"font_candidates": actual["fonts"], "size_pt": actual["sizes_pt"],
                    "line_spacing": [paragraph_values(row)["line_spacing"]],
                    "bold": [actual.get("all_bold", actual["bold"])]}
        for key, values in observed.items():
            rule = fields[role].get(key)
            if not rule or rule["strength"] not in {"required", "prohibited", "recommended"}:
                continue
            if key == "bold" and not rule["value"]:
                values = [actual["bold"]]
            if any(accepts(v, rule) is False for v in values):
                findings.append(_finding(labels[key], "warning",
                    f"{role} {key} differs from the selected spec", paragraph=row["paragraph"],
                    role=role, expected=rule["value"], observed=values,
                    kind=rule["kind"], strength=rule["strength"]))
    for role, total in words.items():
        rule = fields[role]["words"]
        if rule["strength"] in {"required", "recommended", "prohibited"} and accepts(total, rule) is False:
            findings.append(_finding("word_count_mismatch", "warning", f"Check the {role} word count",
                                     role=role, expected=rule["value"], observed=total,
                                     kind=rule["kind"], strength=rule["strength"]))
    return findings


def lint(source, *, spec=None, spec_name=None, companion=None, companion_spec=None):
    index = build_index(source)
    selected = load_spec(spec, name=spec_name) if spec is not None or spec_name else None
    if companion is None:
        return lint_index(index, selected)
    other = build_index(companion)
    result = lint_index(index, selected, companions=[other])
    companion_spec = companion_spec or (selected or {}).get("supplement_spec")
    linked_spec = (load_spec(name=companion_spec) if isinstance(companion_spec, str)
                   else load_spec(companion_spec) if companion_spec else None)
    linked = lint_index(other, linked_spec, companions=[index])
    result["companion"] = linked
    if linked["findings"]:
        result["status"] = "review"
    return result


def lint_index(index, selected=None, *, companions=()):
    """Check the same immutable snapshot used for role inspection."""
    captions = _captions(index)
    findings = []
    findings.extend(_check_numbers(captions))
    lint_options = (selected or {}).get("lint", {})
    findings.extend(_check_references(index, captions,
        require=lint_options.get("require_caption_references", True), companions=companions))
    findings.extend(_check_text(index, lint_options.get("check_units", True)))
    findings.extend(_check_format(index, selected))
    errors = sum(item["severity"] == "error" for item in findings)
    warnings = sum(item["severity"] == "warning" for item in findings)
    return {
        "schema": "scientific-manuscript-lint-v1",
        "source": index["source"], "source_sha256": index["source_sha256"],
        "spec": selected.get("name") if selected else None,
        "status": "found" if not findings else "review",
        "findings": findings,
        "summary": {"errors": errors, "warnings": warnings,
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
