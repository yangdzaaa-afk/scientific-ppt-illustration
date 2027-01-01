# SPDX-License-Identifier: MIT
"""Freeze the scope, visual constraints and verification state of a figure task.

The contract is intentionally small. It records the files and decisions that
must remain stable while an agent iterates on a figure, and it refuses to
publish a result when an input changed or a required review has not been
recorded. It does not infer scientific meaning or judge aesthetics.
"""
from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path
from typing import Any

MODES = {"Native", "Hybrid", "Rendered"}
VERIFICATION = {"quick", "review", "native", "scientific"}
REQUIRED_REVIEW_KEYS = {
    "reference_comparison",
    "print_scale",
    "semantic_objects",
    "delivery_boundary",
}


def _digest(path: Path) -> str:
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _text_list(value: Any, field: str, *, required: bool = False) -> list[str]:
    if value is None:
        value = []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{field} must be a list of non-empty strings")
    result = [item.strip() for item in value]
    if required and not result:
        raise ValueError(f"{field} must not be empty")
    return result


def _path_list(value: Any, field: str, base: Path, *, require_exists: bool) -> list[dict[str, str]]:
    rows = _text_list(value, field, required=True)
    result = []
    for raw in rows:
        path = (base / raw).resolve()
        if require_exists and not path.is_file():
            raise FileNotFoundError(path)
        result.append({"path": raw, "absolute": str(path), "sha256": _digest(path) if path.is_file() else ""})
    return result


def _normalise_panel(row: Any, index: int) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise ValueError(f"panels[{index}] must be an object")
    panel = dict(row)
    for key in ("id", "role"):
        if not isinstance(panel.get(key), str) or not panel[key].strip():
            raise ValueError(f"panels[{index}].{key} must be a non-empty string")
        panel[key] = panel[key].strip()
    if "source" in panel and (not isinstance(panel["source"], str) or not panel["source"].strip()):
        raise ValueError(f"panels[{index}].source must be a non-empty string")
    if "box_mm" in panel:
        box = panel["box_mm"]
        if not isinstance(box, list) or len(box) != 4 or any(type(v) not in (int, float) or v <= 0 for v in box):
            raise ValueError(f"panels[{index}].box_mm must contain four positive numbers")
        panel["box_mm"] = [float(v) for v in box]
    panel.setdefault("editability", "Native")
    if panel["editability"] not in MODES:
        raise ValueError(f"panels[{index}].editability must be Native, Hybrid or Rendered")
    return panel


def prepare(request: Path, output: Path | None = None) -> dict[str, Any]:
    """Create a frozen contract from a reviewed JSON request."""
    request = Path(request).resolve(strict=True)
    data = json.loads(request.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Figure task contract request must be a JSON object")
    task = data.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("task must be a non-empty string")
    mode = data.get("delivery_mode", "Native")
    if isinstance(mode, str):
        mode = mode.capitalize()
    if mode not in MODES:
        raise ValueError("delivery_mode must be Native, Hybrid or Rendered")
    verification = data.get("verification", "review")
    if verification not in VERIFICATION:
        raise ValueError("verification must be quick, review, native or scientific")
    scope = data.get("scope")
    if not isinstance(scope, dict):
        raise ValueError("scope must contain include and exclude lists")
    include = _text_list(scope.get("include"), "scope.include", required=True)
    exclude = _text_list(scope.get("exclude"), "scope.exclude")
    constraints = _text_list(data.get("constraints"), "constraints", required=True)
    sources = _path_list(data.get("sources"), "sources", request.parent, require_exists=True)
    outputs = _text_list(data.get("outputs"), "outputs", required=True)
    panels = [_normalise_panel(row, i) for i, row in enumerate(data.get("panels", []))]
    if not panels:
        raise ValueError("panels must list at least one panel with a scientific role")
    if len({panel["id"] for panel in panels}) != len(panels):
        raise ValueError("Duplicate panel id: one identity cannot own two panels")
    bound = {row["absolute"] for row in sources}
    for panel in panels:
        if "source" in panel and str((request.parent / panel["source"]).resolve()) not in bound:
            raise ValueError(f"{panel['id']}: panel source was not frozen in sources")
    review = data.get("review") or {}
    if not isinstance(review, dict):
        raise ValueError("review must be an object")
    required_review = _text_list(review.get("required", sorted(REQUIRED_REVIEW_KEYS)), "review.required")
    unknown = set(required_review) - REQUIRED_REVIEW_KEYS
    if unknown:
        raise ValueError(f"Unknown review requirements: {sorted(unknown)}")
    contract = {
        "schema": "scientific-ppt-figure-task-v1",
        "task": task.strip(),
        "delivery_mode": mode,
        "verification": verification,
        "scope": {"include": include, "exclude": exclude},
        "constraints": constraints,
        "sources": sources,
        "outputs": outputs,
        "panels": panels,
        "review": {
            "required": required_review,
            "status": "pending",
            "findings": [],
        },
        "publication": dict(data.get("publication") or {}),
        "source_contract_sha256": sha256(request.read_bytes()).hexdigest(),
    }
    if output is not None:
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            raise FileExistsError(output)
        output.write_text(json.dumps(contract, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return contract


def validate(contract_path: Path, *, require_outputs: bool = False, review: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate a frozen contract against current files and review state."""
    contract_path = Path(contract_path).resolve(strict=True)
    contract = json.loads(contract_path.read_text(encoding="utf-8-sig"))
    if contract.get("schema") != "scientific-ppt-figure-task-v1":
        raise ValueError("Unsupported figure task contract schema")
    errors: list[str] = []
    for row in contract.get("sources", []):
        path = Path(row["absolute"])
        if not path.is_file():
            errors.append(f"missing source: {path}")
        elif _digest(path) != row.get("sha256"):
            errors.append(f"source changed after contract freeze: {path}")
    output_rows = []
    for raw in contract.get("outputs", []):
        path = (contract_path.parent / raw).resolve()
        exists = path.is_file()
        output_rows.append({"path": raw, "absolute": str(path), "exists": exists})
        if require_outputs and not exists:
            errors.append(f"missing output: {path}")
    required = set(contract.get("review", {}).get("required", []))
    supplied = review if review is not None else contract.get("review", {})
    if supplied.get("status") == "pass":
        missing = required - set(supplied.get("completed", []))
        if missing:
            errors.append(f"review marked pass without completed gates: {sorted(missing)}")
    # A valid draft may be inspected and edited even when its review is pending.
    # An old "pass" cannot be reused for a different exported file.
    ready = bool(output_rows) and supplied.get("status") == "pass" and not errors
    for row in output_rows:
        if row["exists"]:
            row["sha256"] = _digest(Path(row["absolute"]))
        expected = supplied.get("output_sha256") or {}
        if not row["exists"] or not isinstance(expected, dict) or row["sha256"] != expected.get(row["path"]):
            ready = False
    result = {
        "review_current": ready,
        "schema": contract.get("schema"),
        "valid": not errors,
        "errors": errors,
        "source_count": len(contract.get("sources", [])),
        "output_count": len(output_rows),
        "outputs": output_rows,
        "scope": contract.get("scope", {}),
        "delivery_mode": contract.get("delivery_mode"),
        "verification": contract.get("verification"),
        "review": supplied,
        "publication": contract.get("publication", {}),
    }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prepare_parser = commands.add_parser("prepare")
    prepare_parser.add_argument("request", type=Path)
    prepare_parser.add_argument("output", type=Path)
    validate_parser = commands.add_parser("validate")
    validate_parser.add_argument("contract", type=Path)
    validate_parser.add_argument("--require-outputs", action="store_true")
    validate_parser.add_argument("--require-current-review", action="store_true",
                                 help="Require review to cover the exact unchanged outputs")
    args = parser.parse_args(argv)
    if args.action == "prepare":
        result = prepare(args.request, args.output)
    else:
        result = validate(args.contract, require_outputs=args.require_outputs or args.require_current_review)
        if args.require_current_review and not result["review_current"]:
            result["errors"].append("Current outputs have not passed review")
            result["valid"] = False
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.action == "validate" and args.require_current_review and not result["valid"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
