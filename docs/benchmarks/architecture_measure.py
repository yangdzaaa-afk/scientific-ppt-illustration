# SPDX-License-Identifier: MIT
"""Measure the architecture-level entry, semantic index and batch edit path.

The benchmark creates a disposable native PPTX with named shapes.  It measures
the same operations an agent should use after loading the Skill and compares a
single atomic batch edit with repeatedly reopening the same source.  It does
not start PowerPoint, Origin or VESTA, and it never claims a model-token saving
without an available model invoice.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scientific-ppt-illustration" / "scripts"
sys.path.insert(0, str(SCRIPTS))


def _timed(call, repeats):
    samples = []
    for _ in range(repeats):
        started = time.perf_counter()
        call()
        samples.append(time.perf_counter() - started)
    return {
        "median_seconds": round(statistics.median(samples), 6),
        "runs": [round(value, 6) for value in samples],
    }


def _cold(command, repeats):
    return _timed(
        lambda: subprocess.run(command(), cwd=ROOT, check=True, capture_output=True),
        repeats,
    )


def _make_deck(path, count=24):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for index in range(count):
        row, column = divmod(index, 8)
        shape = slide.shapes.add_shape(
            MSO_SHAPE.OVAL, Mm(8 + column * 20), Mm(8 + row * 18), Mm(12), Mm(12)
        )
        shape.name = f"oxygen_site_{index + 1:02d}"
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string("BFC6CF")
        shape.line.color.rgb = RGBColor.from_string("304050")
        shape.line.width = Mm(0.3)
    prs.save(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/benchmarks/architecture_latest.json"))
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args(argv)
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    from edit_native import patch_pptx
    from scientific_ppt import plan_request
    from semantic_registry import build_index, load_index, query_index, write_index

    request = "把图中所有箭头线宽统一，其他对象不要动，并保留可编辑对象"
    with tempfile.TemporaryDirectory(prefix="scientific-ppt-architecture-", dir=ROOT / "work") as directory:
        temp = Path(directory)
        source = temp / "source.pptx"
        _make_deck(source)
        cached_index = temp / "semantic-index.json"
        write_index(source, cached_index)
        values = {"fill_rgb": "00585B", "line_rgb": "FFFFFF", "line_pt": 1.1}
        batch_operation = [{
            "slide": 1,
            "batch_edit": {
                "select": {"name_prefix": "oxygen_site_"},
                "expected": 24,
                "set": values,
            },
        }]

        def output(stem, index):
            return temp / f"{stem}-{index}.pptx"

        def batch_once(index):
            patch_pptx(source, output("batch", index), batch_operation)

        def repeated_single_cycle(index):
            current = source
            for item in range(24):
                destination = output(f"single-{index}", item)
                patch_pptx(
                    current,
                    destination,
                    [{"slide": 1, "name": f"oxygen_site_{item + 1:02d}", "fill_rgb": "00585B"}],
                )
                current = destination

        python = sys.executable
        entry = SCRIPTS / "scientific_ppt.py"
        report = {
            "schema": "scientific-ppt-architecture-benchmark-v1",
            "scope": "same machine, disposable native PPTX, subprocess cold starts and in-process warm calls",
            "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "python": sys.version.split()[0],
            "repeats": args.repeats,
            "input": {"objects": 24, "source": "disposable native shapes"},
            "measurements": {},
            "tokens": {
                "model_invoice": {"available": False, "note": "No model billing/token API is available to this local benchmark."},
                "source_text": {"available": False, "note": "Source-token comparison is intentionally omitted here because it does not measure model input."},
            },
            "limitations": [
                "No PowerPoint, Origin or VESTA desktop session was started.",
                "Warm calls are in-process function calls and do not claim a persistent Office session speedup.",
                "The 24-object example measures the editing path, not a full scientific figure or visual quality.",
            ],
        }
        report["measurements"]["unified_entry_cold"] = _cold(
            lambda: [python, "-B", str(entry), "--request", request, "--limit", "5"], args.repeats
        )
        report["measurements"]["unified_entry_warm"] = _timed(
            lambda: plan_request(request, limit=5), args.repeats
        )
        report["measurements"]["semantic_index_build_warm"] = _timed(
            lambda: build_index(source), args.repeats
        )
        cached = load_index(cached_index, source=source)
        report["measurements"]["semantic_index_lookup_warm"] = _timed(
            lambda: query_index(cached, metadata={}), args.repeats
        )
        report["measurements"]["batch_edit_24_warm"] = _timed(
            lambda: batch_once(time.time_ns()), args.repeats
        )
        report["measurements"]["single_edit_24x_warm"] = _timed(
            lambda: repeated_single_cycle(time.time_ns()), args.repeats
        )
        batch_seconds = report["measurements"]["batch_edit_24_warm"]["median_seconds"]
        single_seconds = report["measurements"]["single_edit_24x_warm"]["median_seconds"]
        report["ratios"] = {
            "single_cycle_divided_by_batch": round(single_seconds / batch_seconds, 2) if batch_seconds else None,
            "description": "The ratio compares one 24-object patch call with 24 sequential source-to-destination patches on the same disposable deck.",
        }

    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
