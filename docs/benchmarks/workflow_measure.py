# SPDX-License-Identifier: MIT
"""Measure cold and warm costs of representative publication workflows.

The benchmark uses an existing public panel image and a ZIP containing only
structure member names. VESTA itself is deliberately not launched. Results are
machine-specific and describe file assembly, routing and planning costs.
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scientific-ppt-illustration" / "scripts"


def _timed(call, repeats):
    samples = []
    for _ in range(repeats):
        started = time.perf_counter()
        call()
        samples.append(time.perf_counter() - started)
    return {
        "median_seconds": round(statistics.median(samples), 4),
        "runs": [round(value, 4) for value in samples],
    }


def _cold(command, repeats, root):
    def call():
        completed = subprocess.run(
            command(), cwd=root, check=True, capture_output=True, text=True
        )
        if not completed.stdout.strip():
            raise RuntimeError("benchmark command returned no report")

    return _timed(call, repeats)


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/benchmarks/workflow_latest.json"))
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args(argv)
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    work_root = ROOT / "work"
    work_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="scientific-ppt-benchmark-", dir=work_root) as temp:
        root = Path(temp)
        panel = root / "panel.png"
        shutil.copy2(ROOT / "docs/gallery/output/flow-cell/figure.png", panel)
        abstract_config = root / "abstract.json"
        _write_json(
            abstract_config,
            {
                "page_mm": [180, 100],
                "title": "CO₂ reduction",
                "panels": [{"id": "panel", "source": panel.name, "box_mm": [20, 25, 140, 65]}],
            },
        )
        dimension_config = root / "dimensions.json"
        _write_json(
            dimension_config,
            {
                "page": [1200, 675],
                "dimensions": [{"id": "width", "axis": "x", "start": [180, 300], "end": [980, 300], "offset": 30, "label": "10 mm"}],
            },
        )
        path_config = root / "path.json"
        _write_json(
            path_config,
            {
                "page": [1200, 675],
                "labels": [{"id": "route", "text": "CO₂ flow", "points": [[180, 420], [600, 220], [1020, 420]]}],
            },
        )
        palette_config = root / "palette-request.json"
        _write_json(palette_config, {
            "palette": "diverging",
            "entities": [
                {"id": "negative", "role": "charge", "polarity": "negative"},
                {"id": "neutral", "role": "charge", "polarity": "neutral"},
                {"id": "positive", "role": "charge", "polarity": "positive"},
            ],
        })
        structures = root / "structures.zip"
        with ZipFile(structures, "w") as archive:
            for group, count in (("Cu", 12), ("Ag", 12)):
                for index in range(1, count + 1):
                    archive.writestr(f"{group}/CONTCAR.{index}", "")

        python = sys.executable
        graphical = SCRIPTS / "graphical_abstract.py"
        dimensions = SCRIPTS / "dimension_annotations.py"
        path_text = SCRIPTS / "path_text.py"
        vesta_plan = SCRIPTS / "vesta_plan.py"
        query = SCRIPTS / "query_capabilities.py"
        palette = SCRIPTS / "semantic_palette.py"
        delivery = ROOT / "docs" / "benchmarks" / "end_to_end_delivery.py"

        def output_for(stem, index):
            return root / f"{stem}-{index}.pptx"

        report = {
            "scope": "same machine, subprocess cold starts and in-process warm calls, supplied public panel image, no external Office or VESTA session",
            "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "python": sys.version.split()[0],
            "repeats": args.repeats,
            "measurements": {},
            "limitations": [
                "VESTA measurement covers ZIP discovery and SI pagination only. VESTA desktop rendering was not launched.",
                "Warm calls still create a fresh output file and therefore measure incremental file assembly, not a persistent host session.",
                "No model-token invoice is available. This report records wall time and source or tool work only.",
            ],
        }

        report["measurements"]["semantic_palette_cold"] = _cold(
            lambda: [python, "-B", str(palette), str(palette_config), str(root / f"palette-{time.time_ns()}.json")],
            args.repeats,
            ROOT,
        )
        report["measurements"]["capability_query_cold"] = _cold(
            lambda: [python, "-B", str(query), "--query", "沿曲线路径排布文字", "--limit", "3"],
            args.repeats,
            ROOT,
        )
        report["measurements"]["graphical_abstract_cold"] = _cold(
            lambda: [python, "-B", str(graphical), str(abstract_config), str(output_for("abstract-cold", time.time_ns()))],
            args.repeats,
            ROOT,
        )
        report["measurements"]["dimension_annotation_cold"] = _cold(
            lambda: [python, "-B", str(dimensions), str(dimension_config), str(output_for("dimension-cold", time.time_ns()))],
            args.repeats,
            ROOT,
        )
        report["measurements"]["path_text_cold"] = _cold(
            lambda: [python, "-B", str(path_text), str(path_config), str(output_for("path-cold", time.time_ns()))],
            args.repeats,
            ROOT,
        )
        report["measurements"]["vesta_plan_cold"] = _cold(
            lambda: [python, "-B", str(vesta_plan), str(structures), str(root / f"vesta-{time.time_ns()}.json"), "--start", "S31", "--per-page", "6", "--columns", "2"],
            args.repeats,
            ROOT,
        )
        report["measurements"]["end_to_end_delivery_cold"] = _cold(
            lambda: [python, "-B", str(delivery), "--case", str(ROOT / "docs/gallery/publication-study"),
                     "--output", str(root / f"delivery-cold-{time.time_ns()}")],
            args.repeats,
            ROOT,
        )

        sys.path.insert(0, str(SCRIPTS))
        from dimension_annotations import build as build_dimensions
        from evidence_layout import plan as plan_evidence
        from semantic_palette import plan_semantic_palette
        from graphical_abstract import build as build_abstract
        from path_text import build as build_path_text
        from query_capabilities import query, read_catalog
        from vesta_plan import plan
        sys.path.insert(0, str(ROOT / "docs" / "benchmarks"))
        from end_to_end_delivery import run_delivery

        report["measurements"]["semantic_palette_warm"] = _timed(
            lambda: plan_semantic_palette(json.loads(palette_config.read_text(encoding="utf8"))), args.repeats
        )
        report["measurements"]["evidence_layout_warm"] = _timed(
            lambda: plan_evidence([{"id": "design", "role": "design"}, {"id": "performance", "role": "performance"}, {"id": "mechanism", "role": "mechanism"}], primary=["mechanism"], columns=2), args.repeats
        )
        report["measurements"]["capability_query_warm"] = _timed(
            lambda: query(read_catalog(), text="沿曲线路径排布文字"), args.repeats
        )
        report["measurements"]["graphical_abstract_warm"] = _timed(
            lambda: build_abstract(abstract_config, output_for("abstract-warm", time.time_ns())), args.repeats
        )
        report["measurements"]["dimension_annotation_warm"] = _timed(
            lambda: build_dimensions(dimension_config, output_for("dimension-warm", time.time_ns())), args.repeats
        )
        report["measurements"]["path_text_warm"] = _timed(
            lambda: build_path_text(path_config, output_for("path-warm", time.time_ns())), args.repeats
        )
        report["measurements"]["vesta_plan_warm"] = _timed(
            lambda: plan(structures, root / f"vesta-warm-{time.time_ns()}.json", start="S31", per_page=6, columns=2), args.repeats
        )
        report["measurements"]["end_to_end_delivery_warm"] = _timed(
            lambda: run_delivery(ROOT / "docs/gallery/publication-study", root / f"delivery-warm-{time.time_ns()}"), args.repeats
        )
        token_files = [ROOT / "scientific-ppt-illustration" / name for name in ("SKILL.md", "scripts/semantic_palette.py", "scripts/query_capabilities.py", "scripts/evidence_layout.py")]
        try:
            import tiktoken
            encoder = tiktoken.get_encoding("o200k_base")
            token_counts = {str(path.relative_to(ROOT)): len(encoder.encode(path.read_text(encoding="utf8"))) for path in token_files}
            token_method = "tiktoken:o200k_base"
        except Exception:
            token_counts = {str(path.relative_to(ROOT)): max(1, len(path.read_text(encoding="utf8")) // 4) for path in token_files}
            token_method = "UTF-8 character estimate / 4"
        report["token_metrics"] = {"source_input_tokens": token_counts, "method": token_method, "model_billing_tokens": None, "model_billing_note": "No model invoice is available to this local benchmark."}

    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    _write_json(output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
