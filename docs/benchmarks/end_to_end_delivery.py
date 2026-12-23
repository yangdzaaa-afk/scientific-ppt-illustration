# SPDX-License-Identifier: MIT
"""Measure a complete local visual-design delivery without desktop hosts."""
from __future__ import annotations
import argparse, json, shutil, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scientific-ppt-illustration" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from evidence_layout import plan as plan_layout
from manuscript_visual_semantics import analyze
from semantic_palette import plan_semantic_palette


def run_delivery(case_dir, output_dir):
    case_dir, output_dir = Path(case_dir).resolve(strict=True), Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    phases = {}
    started = time.perf_counter()
    t = time.perf_counter()
    semantics = analyze(case_dir / "SI-with-equations.docx", figure=case_dir / "SI_Figures.pptx")
    phases["semantic_analysis_seconds"] = time.perf_counter() - t
    entities = [{"id": row["id"], "role": "sample"} for row in semantics["entities"]]
    t = time.perf_counter()
    palette = plan_semantic_palette({"entities": entities}) if entities else None
    phases["palette_seconds"] = time.perf_counter() - t
    t = time.perf_counter()
    panel_rows = [{"id": f"slide-{row['slide']}", "role": (row.get("roles") or ["other"])[0]} for row in semantics["figure_slides"]]
    layout = plan_layout(panel_rows, columns=2, preserve_order=True) if panel_rows else None
    phases["layout_seconds"] = time.perf_counter() - t
    t = time.perf_counter()
    delivered = []
    for name in ("SI-with-equations.docx", "SI_Figures.pptx", "plate.pdf"):
        destination = output_dir / name
        shutil.copy2(case_dir / name, destination)
        delivered.append(name)
    manifest = {
        "schema": "scientific-ppt-end-to-end-delivery-v1",
        "delivered": delivered,
        "entity_count": len(entities),
        "panel_count": len(panel_rows),
        "palette_colors": palette["colors"] if palette else {},
        "layout_preserves_all_panels": layout["preserves_all_panels"] if layout else True,
        "phases": {key: round(value, 6) for key, value in phases.items()},
        "ready_seconds": round(time.perf_counter() - started, 6),
        "cleanup_seconds": None,
        "model_billing_tokens": None,
        "limitations": ["No PowerPoint, Origin or VESTA desktop session was launched.",
                        "ready_seconds ends after local copies and manifest are written."],
    }
    (output_dir / "delivery-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=Path, default=ROOT / "docs/gallery/publication-study")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(run_delivery(args.case, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
