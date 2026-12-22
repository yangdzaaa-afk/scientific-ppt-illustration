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


def audit(request):
    if not isinstance(request, dict) or "series" not in request:
        raise ValueError("Supply a series manifest and optional document comparisons")
    series = Path(request["series"]).resolve(strict=True)
    root = series.parent
    report = {"series": str(series), "checks": {}, "review": []}
    if request.get("bindings"):
        bindings = _path(root, request["bindings"])
        current = audit_series(series, bindings, _path(root, request["previous"]) if request.get("previous") else None)
        report["checks"]["series"] = current
        report["review"].extend(dict(item, source="series") for item in current["review"])
    for kind, compare, label in (("word", compare_word, "Word"), ("ppt", compare_ppt, "PowerPoint")):
        spec = request.get(kind)
        if spec is None:
            continue
        if not isinstance(spec, dict) or set(spec) != {"before", "after"}:
            raise ValueError(f"{kind} comparison needs before and after")
        result = compare(_path(root, spec["before"]), _path(root, spec["after"]))
        report["checks"][kind] = result
        changed = {
            key: value for key, value in result.items()
            if key.endswith("changes") and value
        }
        if kind == "ppt" and result.get("slide_count", {}).get("before") != result.get("slide_count", {}).get("after"):
            changed["slide_count"] = result["slide_count"]
        if changed:
            report["review"].append({"source": label, "changes": sorted(changed)})
    report["status"] = "review_required" if report["review"] else "clean"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(json.loads(args.request.read_text(encoding="utf-8-sig")))
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
