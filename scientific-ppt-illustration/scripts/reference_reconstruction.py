# SPDX-License-Identifier: MIT
"""Dedicated reference-figure reconstruction workflow.

This entry point keeps a raster reference as provenance while requiring an
explicit object plan for the editable reconstruction. It never claims that an
unannotated image has been semantically decomposed automatically.
"""
from __future__ import annotations

import argparse
import json
from tempfile import TemporaryDirectory
from pathlib import Path

from figure_reconstruction import describe, reconstruct
from audit_pptx import audit

MODES = {"Native", "Hybrid", "Rendered"}


def inspect_reference(path: Path) -> dict:
    path = Path(path)
    info = describe(path.read_bytes())
    return {
        "source": path.name,
        **info,
        "workflow": "reference_figure_reconstruction",
        "requires_explicit_objects": True,
        "supported_delivery_modes": ["Native", "Hybrid"],
        "rendered_only_allowed": False,
        "limitations": [
            "Complex scientific semantics require user annotations or a reviewed plan",
            "The reference image is provenance and is not itself split into editable objects",
        ],
    }


def _load_request(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Reference reconstruction request must be a JSON object")
    data = dict(data)
    mode = data.get("delivery_mode", "Native")
    if isinstance(mode, str):
        mode = mode.capitalize()
    if mode not in MODES:
        raise ValueError("delivery_mode must be Native, Hybrid or Rendered")
    if mode == "Rendered":
        raise ValueError(
            "Reference reconstruction requires Native or Hybrid output. "
            "Use the image-placement workflow for a Rendered-only delivery."
        )
    data["delivery_mode"] = mode
    if "allow_reference_image" in data:
        if type(data["allow_reference_image"]) is not bool:
            raise ValueError("allow_reference_image must be boolean")
        data.setdefault("embed_reference", data["allow_reference_image"])
        data.pop("allow_reference_image")
    data.setdefault("embed_reference", mode == "Hybrid")
    data.setdefault("require_split", mode == "Native")
    data.setdefault("visual_review", False)
    return data


def plan(request: Path, destination: Path | None = None) -> dict:
    request = Path(request)
    spec = _load_request(request)
    source = request.parent / spec["source"]
    if not source.is_file():
        raise FileNotFoundError(source)
    info = inspect_reference(source)
    objects = spec.get("objects")
    if not isinstance(objects, list) or not objects:
        raise ValueError("A reviewed reference reconstruction plan must list objects")
    result = {
        "workflow": "reference_figure_reconstruction",
        "source": spec["source"],
        "source_sha256": info["sha256"],
        "delivery_mode": spec["delivery_mode"],
        "allow_reference_image": bool(spec.get("embed_reference")),
        "require_split": bool(spec.get("require_split")),
        "object_count": len(objects),
        "objects": [
            {"id": item.get("id"), "kind": item.get("kind"), "role": item.get("role", item.get("kind"))}
            for item in objects if isinstance(item, dict)
        ],
        "review_required": ["Confirm object semantics and source boxes before build"],
    }
    if len(result["objects"]) != len(objects) or any(not item["id"] or not item["kind"] for item in result["objects"]):
        raise ValueError("Every planned object needs a non-empty id and kind")
    if destination is not None:
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return result


def build(request: Path, output: Path) -> dict:
    request = Path(request)
    spec = _load_request(request)
    plan(request)
    # Normalize the wrapper-only alias before handing the request to the
    # conservative low-level builder. The source is made absolute so the
    # temporary request remains source-bound without copying the image.
    normalized = dict(spec)
    normalized["source"] = str((request.parent / spec["source"]).resolve())
    with TemporaryDirectory(dir=output.parent if output.parent.exists() else None) as folder:
        normalized_request = Path(folder) / "normalized-request.json"
        normalized_request.write_text(json.dumps(normalized, ensure_ascii=False), "utf-8")
        report = reconstruct(normalized_request, output)
    report["workflow"] = "reference_figure_reconstruction"
    report["source"] = spec["source"]
    report["object_plan_reviewed"] = True
    report["delivery_boundary"] = {
        "mode": report["delivery_mode"],
        "native_objects": len(report["objects"]),
        "rendered_components": report["rendered_components"],
        "reference_image_used": report["reference_image_used"],
    }
    report_path = Path(output) / "reconstruction.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return report


def assess(pptx: Path, report_path: Path | None = None) -> dict:
    """Assess an existing reconstruction without modifying it.

    This deliberately separates package validity from visual fidelity. It is
    useful for legacy outputs that were built before delivery boundaries and
    host review were recorded.
    """
    pptx = Path(pptx)
    package = audit(pptx)
    result = {
        "workflow": "reference_figure_reconstruction",
        "file": str(pptx),
        "structural_errors": package["errors"],
        "delivery_mode": None,
        "review_required": [],
        "quality_findings": [],
    }
    if report_path is None:
        candidate = pptx.parent / "reconstruction.json"
        report_path = candidate if candidate.is_file() else None
    stored = None
    if report_path is not None and Path(report_path).is_file():
        stored = json.loads(Path(report_path).read_text(encoding="utf-8-sig"))
    if not isinstance(stored, dict):
        result["quality_findings"].append("missing reconstruction report and delivery boundary")
        result["review_required"].append("rebuild with reference_reconstruction.py")
        return result
    result["delivery_mode"] = stored.get("delivery_mode")
    if result["delivery_mode"] not in MODES:
        result["quality_findings"].append("missing Native/Hybrid/Rendered declaration")
    if "quality_gate" not in stored:
        result["quality_findings"].append("legacy report has no visual-fidelity quality gate")
    if stored.get("powerpoint_validation") not in {"pass", "confirmed"}:
        result["review_required"].append("PowerPoint reopen and human visual inspection")
    objects = stored.get("objects", [])
    kinds = {item.get("annotation", {}).get("kind") for item in objects if isinstance(item, dict)}
    if kinds and kinds <= {"rect", "ellipse", "path", "label"}:
        result["quality_findings"].append(
            "primitive-only reconstruction requires visual comparison for gradients, materials, texture and 3D"
        )
    if package.get("rendered_only_candidate"):
        result["quality_findings"].append("full-slide picture is the only rendered subject")
    result["package"] = {
        "top_level_picture_count": package.get("top_level_picture_count", 0),
        "picture_coverage_ratio": package.get("picture_coverage_ratio", 0.0),
        "shape_count": sum(slide["counts"].get("p:sp", 0) for slide in package["slides"]),
    }
    result["visual_fidelity"] = "unverified"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    inspect = commands.add_parser("inspect")
    inspect.add_argument("reference", type=Path)
    plan_parser = commands.add_parser("plan")
    plan_parser.add_argument("request", type=Path)
    plan_parser.add_argument("output", type=Path)
    build_parser = commands.add_parser("build")
    build_parser.add_argument("request", type=Path)
    build_parser.add_argument("output", type=Path)
    assess_parser = commands.add_parser("assess")
    assess_parser.add_argument("pptx", type=Path)
    assess_parser.add_argument("report", type=Path, nargs="?")
    args = parser.parse_args(argv)
    if args.action == "inspect":
        result = inspect_reference(args.reference)
    elif args.action == "plan":
        result = plan(args.request, args.output)
    elif args.action == "build":
        result = build(args.request, args.output)
    else:
        result = assess(args.pptx, args.report)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
