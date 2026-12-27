# SPDX-License-Identifier: MIT
"""Repository-local entry point for the workflow benchmark.

Runs the maintained ``docs/benchmarks/workflow_measure.py`` report and appends
unified-entry measurements for the task router and plan builder: warm and
stat-cached catalog reads, uncached and repeated routing, plan size, cold CLI
startup and a source-token estimate of each JSON envelope.  No PowerPoint,
Word, Origin, VESTA or network host is started.
"""
from __future__ import annotations

import argparse
import json
import runpy
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "scientific-ppt-illustration"
SCRIPTS = SKILL / "scripts"
DOCS_BENCHMARK = ROOT / "docs" / "benchmarks" / "workflow_measure.py"

GOAL_REQUESTS = (
    "帮我把这组 XRD 标注好晶面，加上对应的参考物相。",
    "把这篇论文按照 JACS 的投稿要求整理好，正文和 SI 一起检查。",
    "将全文 Ni&Fe–TiO₂/Ti、Ni–TiO₂/Ti 和 Fe–TiO₂/Ti 三种催化剂的颜色统一。",
    "把 Ag K-edge XANES 的近边区域放大，保留 Origin 原生联动。",
    "将 Figure 3c 换成最新的图，同时更新正文和 SI 中对应的位置，其他地方保持不变。",
)


def _median_ms(callback, repeats):
    samples = []
    value = None
    for _ in range(repeats):
        started = time.perf_counter()
        value = callback()
        samples.append((time.perf_counter() - started) * 1000)
    return round(statistics.median(samples), 3), value


def _source_tokens(text):
    try:
        import tiktoken

        return len(tiktoken.get_encoding("o200k_base").encode(text)), "tiktoken:o200k_base"
    except Exception:
        return max(1, len(text) // 4), "UTF-8 character estimate / 4"


def entry_metrics(requests=GOAL_REQUESTS, *, repeats=5, cli_repeats=1):
    """Measure routing, planning, cache reuse and envelope sizes in-process."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import query_capabilities
    import scientific_ppt
    import task_router

    report = {
        "scope": "same machine, in-process routing/planning and CLI subprocess cold start; no Office, Origin or VESTA host launched",
        "python": sys.version.split()[0],
        "repeats": repeats,
        "cli_repeats": cli_repeats,
        "catalog": {},
        "requests": {},
        "summary": {},
    }
    started = time.perf_counter()
    rows = query_capabilities.read_catalog()
    report["catalog"]["cold_read_ms"] = round((time.perf_counter() - started) * 1000, 3)
    report["catalog"]["records"] = len(rows)
    # Full JSON parse + reference validation without the cache, for comparison.
    report["catalog"]["full_validation_median_ms"], _ = _median_ms(
        query_capabilities._read_catalog_uncached, max(3, repeats)
    )
    warm_ms, _ = _median_ms(query_capabilities.read_catalog, max(3, repeats))
    report["catalog"]["warm_read_median_ms"] = warm_ms
    report["catalog"]["cached"] = True

    entry = SCRIPTS / "scientific_ppt.py"

    def uncached_route(request):
        task_router._ROUTE_CACHE.clear()
        return task_router.route(request)

    for request in requests:
        task_router._ROUTE_CACHE.clear()
        uncached_ms, routed = _median_ms(lambda: uncached_route(request), repeats)
        repeat_ms, _ = _median_ms(lambda: task_router.route(request), repeats)
        task_router._ROUTE_CACHE.clear()
        plan_ms, plan = _median_ms(lambda: scientific_ppt.plan_request(request), max(1, repeats - 1))
        route_text = json.dumps(routed, ensure_ascii=False)
        plan_text = json.dumps(plan, ensure_ascii=False)
        cli_samples = []
        brief_text = ""
        for _ in range(cli_repeats):
            cli_start = time.perf_counter()
            completed = subprocess.run(
                [sys.executable, "-B", str(entry), "--request", request, "--brief"],
                cwd=str(SKILL), check=True, capture_output=True, text=True,
            )
            cli_samples.append((time.perf_counter() - cli_start) * 1000)
            brief_text = completed.stdout
        route_tokens, token_method = _source_tokens(route_text)
        plan_tokens, _ = _source_tokens(plan_text)
        brief_tokens, _ = _source_tokens(brief_text)
        report["requests"][request] = {
            "route": routed.get("route"),
            "entry": routed.get("entry"),
            "route_uncached_median_ms": uncached_ms,
            "route_repeated_median_ms": repeat_ms,
            "plan_median_ms": plan_ms,
            "brief_cli_wall_median_ms": round(statistics.median(cli_samples), 3),
            "route_matches": len(routed.get("matches", [])),
            "route_json_chars": len(route_text),
            "route_json_tokens": route_tokens,
            "route_compact_tokens": brief_tokens,
            "plan_json_chars": len(plan_text),
            "plan_json_tokens": plan_tokens,
            "plan_capabilities": len(plan.get("capabilities", [])),
        }
    rows = list(report["requests"].values())
    report["summary"] = {
        "catalog_full_validation_median_ms": report["catalog"]["full_validation_median_ms"],
        "catalog_warm_read_median_ms": warm_ms,
        "route_uncached_median_ms": round(statistics.median(r["route_uncached_median_ms"] for r in rows), 3),
        "route_repeated_median_ms": round(statistics.median(r["route_repeated_median_ms"] for r in rows), 3),
        "plan_median_ms": round(statistics.median(r["plan_median_ms"] for r in rows), 3),
        "brief_cli_wall_median_ms": round(statistics.median(r["brief_cli_wall_median_ms"] for r in rows), 3),
        "mean_route_json_tokens": round(statistics.mean(r["route_json_tokens"] for r in rows), 1),
        "mean_route_compact_tokens": round(statistics.mean(r["route_compact_tokens"] for r in rows), 1),
        "mean_plan_json_tokens": round(statistics.mean(r["plan_json_tokens"] for r in rows), 1),
        "token_method": token_method,
    }
    return report


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/benchmarks/workflow_latest.json"))
    parser.add_argument("--repeats", type=int, default=3)
    known, _ = parser.parse_known_args(arguments)
    if known.repeats < 1:
        parser.error("--repeats must be positive")

    if not DOCS_BENCHMARK.is_file():
        parser.error("This maintenance benchmark needs the full repository checkout, not the installed skill bundle. "
                     "Run python scientific-ppt-illustration/scripts/workflow_benchmark.py from the checkout. "
                     "Ordinary installed skill workflows do not require the benchmark.")
    previous = sys.argv
    sys.argv = [str(DOCS_BENCHMARK), *arguments]
    try:
        runpy.run_path(str(DOCS_BENCHMARK), run_name="__main__")
    finally:
        sys.argv = previous

    output = known.output if known.output.is_absolute() else ROOT / known.output
    report = json.loads(output.read_text(encoding="utf-8"))
    report["unified_entry"] = entry_metrics(
        repeats=max(3, min(9, known.repeats * 2 + 1)),
        cli_repeats=max(1, known.repeats),
    )
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
