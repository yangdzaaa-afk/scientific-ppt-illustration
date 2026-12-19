# SPDX-License-Identifier: MIT
"""Measure public-figure inspection cost and source-token changes."""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scientific-ppt-illustration/scripts/origin_figures.py"


def median_call(command, repeats=3):
    samples = []
    for _ in range(repeats):
        started = time.perf_counter()
        subprocess.run(command, cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        samples.append(time.perf_counter() - started)
    return {"median_seconds": round(statistics.median(samples), 4), "runs": [round(v, 4) for v in samples]}


def token_count(text):
    try:
        import tiktoken
    except ImportError:
        return {"encoding": "utf8-bytes", "tokens": len(text.encode("utf8"))}
    return {"encoding": "o200k_base", "tokens": len(tiktoken.get_encoding("o200k_base").encode(text))}


def source_tokens(path, ref=None):
    current = path.read_text(encoding="utf8")
    result = {"current": token_count(current)}
    if ref:
        old = subprocess.run(
            ["git", "show", f"{ref}:{path.relative_to(ROOT).as_posix()}"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        ).stdout.decode("utf8")
        result["baseline"] = token_count(old)
        result["change_percent"] = round(100 * (result["current"]["tokens"] - result["baseline"]["tokens"]) / max(1, result["baseline"]["tokens"]), 2)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx", type=Path)
    parser.add_argument("--project", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, default=Path("docs/benchmarks/latest.json"))
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1 or not args.pptx.is_file():
        raise SystemExit("Supply an existing PPTX and a positive repeat count")
    report = {
        "scope": "same machine, same public files, subprocess wall time, no interactive steps",
        "baseline": "0043056",
        "inputs": {"pptx": args.pptx.name, "projects": [p.name for p in args.project]},
        "measurements": {
            "inspect_default": median_call([sys.executable, "-B", str(CLI), "inspect", str(args.pptx)], args.repeats),
            "inspect_summary": median_call([sys.executable, "-B", str(CLI), "inspect", str(args.pptx), "--summary"], args.repeats),
        },
        "tokens": {
            "skill": source_tokens(ROOT / "scientific-ppt-illustration/SKILL.md", "0043056"),
            "origin_cli": source_tokens(ROOT / "scientific-ppt-illustration/scripts/origin_figures.py", "0043056"),
        },
        "limitations": [
            "Token counts use o200k_base source text, not a model invoice.",
            "Origin inventory is omitted when no --project is supplied.",
            "A median from one workstation does not describe every Office or Origin installation.",
        ],
    }
    if args.project:
        report["measurements"]["inventory_summary"] = median_call(
            [sys.executable, "-B", str(CLI), "inventory", *map(str, args.project), "--summary"],
            args.repeats,
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
