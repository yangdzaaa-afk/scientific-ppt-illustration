# SPDX-License-Identifier: MIT
"""Read-only publication checks for numbered objects and manuscript text."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from manuscript_semantics import _CAPTION, build_index
from manuscript_spec import load_spec, role_format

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
        if not row["text"].strip() or row["role"] in {"Figure", "Table", "Scheme", "Equation"}:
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
        text = row["text"]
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
    for row in index["paragraphs"]:
        expected = role_format(spec, row["role"])
        if not expected or not row["text"].strip():
            continue
        actual = row["run_format"]
        line = row["format"].get("line")
        if spec.get("name") == "jacs_article" and line and (
                line not in {"360", "480"} or row["format"].get("line_rule") not in {None, "auto"}):
            findings.append(_finding("line_spacing_mismatch", "warning",
                "JACS non-template Article allows 1.5 or double spacing",
                paragraph=row["paragraph"], observed=line))
        candidates = expected.get("font_candidates")
        if candidates and actual["fonts"] and not set(actual["fonts"]) & set(candidates):
            findings.append(_finding("font_mismatch", "warning",
                f"{row['role']} font is outside the selected spec",
                paragraph=row["paragraph"], role=row["role"],
                expected=candidates, observed=actual["fonts"]))
        size = expected.get("size_pt")
        if size is not None and actual["sizes_pt"] and size not in actual["sizes_pt"]:
            findings.append(_finding("font_size_mismatch", "warning",
                f"{row['role']} size differs from the selected spec",
                paragraph=row["paragraph"], role=row["role"],
                expected=size, observed=actual["sizes_pt"]))
        if expected.get("bold") is True and not actual.get("all_bold", actual["bold"]):
            findings.append(_finding("bold_missing", "warning",
                f"{row['role']} should be bold", paragraph=row["paragraph"], role=row["role"]))
    return findings


def lint(source, *, spec=None, spec_name=None, companion=None):
    index = build_index(source)
    selected = load_spec(spec, name=spec_name) if spec is not None or spec_name else None
    if companion is None:
        return lint_index(index, selected)
    other = build_index(companion)
    result = lint_index(index, selected, companions=[other])
    linked = lint_index(other, selected, companions=[index])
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
