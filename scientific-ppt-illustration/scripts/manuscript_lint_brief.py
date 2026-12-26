# SPDX-License-Identifier: MIT
"""Summarise repetitive confirmed text lookups, never findings or ambiguous identities."""
from collections import Counter

# Tiny reports keep their full schema. Omissions affect only the indicated
# rows in the CLI brief, not the check, the complete report or its hashes.
_SHOW = 3
_THRESHOLD = 12


def _view(rows, matching):
    counts = Counter(row["status"] for row in rows)
    if counts[matching] <= _THRESHOLD:
        return None
    examples, other = [], []
    for row in rows:
        if row["status"] != matching:
            other.append(row)
        elif len(examples) < _SHOW:
            examples.append(row)
    return {"total": len(rows), "by_status": dict(counts), "summarized_status": matching,
            "examples": examples, "omitted_matching_rows": counts[matching] - len(examples),
            "all_other_rows": other}


def compact(report):
    if report.get("schema") != "scientific-manuscript-lint-v1":
        return report
    out = dict(report)
    changed = False
    view = _view(report.get("citation_bindings", ()), "exact_caption")
    if view:
        out.pop("citation_bindings")
        out["citation_bindings_brief"] = view
        changed = True
    native = report.get("native_word_references")
    if native:
        view = _view(native.get("fields", ()), "saved_text_matches")
        if view:
            out["native_word_references"] = {k:v for k,v in native.items() if k != "fields"}
            out["native_word_references"]["fields_brief"] = view
            changed = True
    if "companion" in report:
        linked = compact(report["companion"])
        if linked is not report["companion"]:
            out["companion"] = linked
            changed = True
    if not changed:
        return report
    out.update(schema="scientific-manuscript-lint-brief-v1", full_schema=report["schema"],
               details="Only repetitive exact caption-text or matching cached-field rows are sampled. All other rows, findings and manual-review policies are retained. Matching text is not proof of scientific identity. Use --audit-json NEW.json with the same brief read-only call for every row, or omit --brief.")
    return out
