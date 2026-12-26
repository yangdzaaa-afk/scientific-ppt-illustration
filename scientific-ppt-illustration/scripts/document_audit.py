# SPDX-License-Identifier: MIT
"""Combine series, Word and PowerPoint revision checks into one report."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from manuscript_objects import compare as compare_word
from paper_series import audit as audit_series
from presentation_compare import compare as compare_ppt


def _path(root, value):
    path = Path(value)
    return path if path.is_absolute() else (root / path).resolve(strict=True)


def audit(request, *, root=None):
    if not isinstance(request, dict) or request.keys() - {
        "series",
        "bindings",
        "previous",
        "word",
        "ppt",
    }:
        raise ValueError("Supply series bindings and/or Word and PPT comparison pairs")
    base = Path(root) if root is not None else Path.cwd()
    series = _path(base, request["series"]) if request.get("series") else None
    if request.get("bindings") and series is None:
        raise ValueError("A series manifest is required for binding checks")
    if request.get("previous") and not request.get("bindings"):
        raise ValueError("The previous report applies to a series binding check")
    root = base if root is not None or series is None else series.parent
    report = {"series": str(series) if series else None, "checks": {}, "review": []}
    comparison_bytes = {}
    if request.get("bindings"):
        bindings = _path(root, request["bindings"])
        current = audit_series(
            series,
            bindings,
            _path(root, request["previous"]) if request.get("previous") else None,
        )
        report["checks"]["series"] = current
        report["review"].extend(
            dict(item, source="series") for item in current["review"]
        )
        report["review"].extend(
            dict(item, source="series_pending", id=key)
            for key, item in current.get("pending", {}).items()
        )
    for kind, compare, label in (
        ("word", compare_word, "Word"),
        ("ppt", compare_ppt, "PowerPoint"),
    ):
        spec = request.get(kind)
        if spec is None:
            continue
        if not isinstance(spec, dict) or set(spec) != {"before", "after"}:
            raise ValueError(f"{kind} comparison needs before and after")
        result = compare(_path(root, spec["before"]), _path(root, spec["after"]))
        report["checks"][kind] = result
        comparison_bytes[kind] = result["byte_identical"]
        changed = {
            key: value
            for key, value in result.items()
            if key.endswith("changes") and value
        }
        if kind == "ppt" and result.get("slide_count", {}).get("before") != result.get(
            "slide_count", {}
        ).get("after"):
            changed["slide_count"] = result["slide_count"]
        if kind == "word" and result.get("unverified_origin_copies"):
            report["review"].append({"source": label, "reason": "word_origin_copy_unverified",
                                     "count": len(result["unverified_origin_copies"])})
        if kind == "word" and result.get("unverified_picture_bindings") and not result["byte_identical"]:
            report["review"].append({"source": label, "reason": "word_picture_binding_unverified",
                                     "count": len(result["unverified_picture_bindings"])})
        if kind=="ppt" and result.get("unverified_native_chart_sources"):
            report["review"].append({"source":label,"reason":"native_chart_source_unverified",
                                     "count":len(result["unverified_native_chart_sources"])})
        if changed:
            report["review"].append({"source": label, "changes": sorted(changed)})
    if not report["checks"]:
        raise ValueError("Request at least one binding check or comparison pair")
    report["byte_identical"] = comparison_bytes
    if report["review"]:
        report["status"] = "review_required"
    elif comparison_bytes and all(comparison_bytes.values()):
        report["status"] = "identical"
    else:
        report["status"] = "no_findings"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(
        json.loads(args.request.read_text(encoding="utf-8-sig")),
        root=args.request.resolve().parent,
    )
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
