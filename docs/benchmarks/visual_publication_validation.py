# SPDX-License-Identifier: MIT
"""Run a reproducible structure-level visual workflow on the bundled paper case.

This deliberately reports the boundary between OOXML/PDF inspection and a
desktop application's visual rendering. It never presents a structural pass as
PowerPoint, Origin or VESTA desktop validation.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scientific-ppt-illustration" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from evidence_layout import plan as plan_layout
from manuscript_visual_semantics import analyze
from semantic_palette import plan_semantic_palette


def run(case_dir: Path):
    manuscript = case_dir / "SI-with-equations.docx"
    deck = case_dir / "SI_Figures.pptx"
    pdf = case_dir / "plate.pdf"
    started = time.perf_counter()
    semantics = analyze(manuscript, figure=deck)
    entities = [
        {"id": item["id"], "role": "sample", "color_policy": "preserve"}
        for item in semantics["entities"]
    ]
    palette = plan_semantic_palette({"entities": entities}) if entities else None
    slides = semantics["figure_slides"]
    panels = [
        {
            "id": f"slide-{row['slide']}",
            "role": (row.get("roles") or ["other"])[0],
            "weight": 1.0,
        }
        for row in slides
    ]
    layout = plan_layout(panels, columns=2, preserve_order=True) if panels else None
    elapsed = time.perf_counter() - started
    return {
        "schema": "scientific-ppt-visual-publication-validation-v1",
        "case": {"manuscript": str(manuscript), "figure": str(deck), "pdf": str(pdf)},
        "inputs_exist": all(path.is_file() for path in (manuscript, deck, pdf)),
        "semantic_index": {
            "entity_count": len(semantics["entities"]),
            "figure_slide_count": len(semantics["figure_slides"]),
            "storyline_roles": [row["role"] for row in semantics["scientific_storyline"]["roles"]],
        },
        "palette": {
            "entity_count": len(palette["colors"]) if palette else 0,
            "metrics": palette["metrics"] if palette else None,
            "status": "deterministic proposal from explicit aliases",
        },
        "evidence_layout": {
            "panel_count": len(layout["panels"]) if layout else 0,
            "preserves_all_panels": layout["preserves_all_panels"] if layout else True,
            "status": "structural layout plan, no scientific conclusion inference",
        },
        "timing": {"semantic_palette_layout_seconds": round(elapsed, 6)},
        "validation_boundary": {
            "structure": "pass",
            "office_visual_render": "not_run",
            "origin_desktop": "not_run",
            "vesta_desktop": "not_run",
            "pdf_print_visual": "not_run",
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=Path, default=ROOT / "docs/gallery/publication-study")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    report = run(args.case.resolve(strict=True))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
