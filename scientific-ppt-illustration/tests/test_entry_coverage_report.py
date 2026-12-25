# SPDX-License-Identifier: MIT
"""Keep docs/unified-entry-coverage-review.md in step with the routed entry.

The report is written for humans; this test recomputes the same facts from
task_router, workflow_actions and assets/capabilities.json through
tools/entry_coverage_audit.py and fails when the report or its archived JSON
drifts away from the code.  Regenerate both with::

    python tools/entry_coverage_audit.py --write-json docs/entry-coverage.json \
        --update-report docs/unified-entry-coverage-review.md
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
REPO = SKILL.parent
SCRIPTS = SKILL / "scripts"
REPORT = REPO / "docs" / "unified-entry-coverage-review.md"
ARCHIVE = REPO / "docs" / "entry-coverage.json"
CATALOG = SKILL / "assets" / "capabilities.json"

for entry in (SCRIPTS, REPO / "tools"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import entry_coverage_audit as audit_tool
import task_router
import workflow_actions

TIERS = {"A_route", "B_indirect", "C_script_only", "D_planned_or_no_script"}


@pytest.fixture(scope="module")
def audit():
    return audit_tool.audit()


@pytest.fixture(scope="module")
def report():
    assert REPORT.is_file(), f"missing coverage report: {REPORT}"
    return REPORT.read_text(encoding="utf-8")


def _section(text, heading):
    """Body of the first Markdown section whose heading contains ``heading``."""
    start = text.find(heading)
    assert start >= 0, f"missing section: {heading}"
    body = text[start + len(heading):]
    match = re.search(r"\n#{1,6} ", body)
    return body if match is None else body[:match.start()]


def _rows(section):
    """Data rows of the first Markdown table in ``section`` (backticks removed)."""
    rows = []
    for line in section.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            if rows:
                break
            continue
        if set(line) <= set("|-: "):
            continue
        rows.append([cell.strip().strip("`") for cell in line.strip("|").split("|")])
    assert rows, "section has no table"
    return rows[1:]


def test_report_snapshot_matches_recomputed_audit(report, audit):
    start, end = report.find(audit_tool.SNAPSHOT_START), report.find(audit_tool.SNAPSHOT_END)
    assert 0 <= start < end, "report has no audit snapshot block"
    block = report[start:end]
    found = {}
    for line in block.splitlines():
        if not line.startswith("|") or set(line) <= set("|-: "):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if cells == ["指标", "数值"]:
            continue
        found[cells[0]] = cells[1]
    expected = dict(audit_tool.snapshot_rows(audit))
    assert set(found) == set(expected), "snapshot labels drifted from SNAPSHOT_LABELS"
    assert found == expected


def test_declared_routes_are_runnable_or_listed_unreachable(report, audit):
    runnable = set(workflow_actions._FILE_ROUTES) | set(workflow_actions._READ_ONLY)
    rows = {row["route"]: row for row in audit["routes"]}
    unreachable = _section(report, "未接入 run_request 的路由")
    for item in task_router.ROUTES:
        route = item["route"]
        if route not in runnable:
            assert f"`{route}`" in unreachable, route
            continue
        row = rows[route]
        assert row["run_request"]["accepted"] and row["dispatch"]["present"], route
        assert row["reachable"], route
        assert row["primary_exists"], route
        assert row["dispatch"]["lines"], route
    for route in audit["summary"]["routes_not_run_request"]:
        assert f"`{route}`" in unreachable, route
    assert audit["summary"]["routes_run_request_without_dispatch"] == 0
    assert audit["summary"]["routes_dispatch_not_runnable"] == 0
    assert audit["summary"]["route_primary_missing"] == 0


def test_every_route_capability_exists_in_catalog(audit):
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))["capabilities"]
    known = {record["id"] for record in catalog}
    for item in task_router.ROUTES:
        assert set(item.get("capability_ids", ())) <= known, item["route"]
    for row in audit["routes"]:
        assert not row["unknown_capability_ids"], row["route"]
        assert set(row["capability_ids"]) <= known, row["route"]
        assert set(row["suggestion_capability_ids"]) <= known, row["route"]
    for row in audit["capabilities"]:
        assert set(row["routes_declared"]) <= {item["route"] for item in task_router.ROUTES}
        assert not row["implementation_missing"], row["id"]


def test_capability_tiers_partition_the_catalog(audit):
    summary = audit["summary"]
    assert (summary["tier_A_route"] + summary["tier_B_indirect"]
            + summary["tier_C_script_only"] + summary["tier_D_planned_or_no_script"]
            == summary["capabilities_total"])
    assert summary["tier_A_route"] == summary["capabilities_referenced_any"]
    for row in audit["capabilities"]:
        assert row["tier"] in TIERS
        if row["tier"] == "A_route":
            assert row["routes_any"], row["id"]
        else:
            assert not row["routes_declared"], row["id"]
            assert not row["routes_any"], row["id"]
    # Every capability matched by the catalog fallback must already own exactly one route.
    for row in audit["capabilities"]:
        if row["catalog_fallback_route"] is not None:
            assert row["routes_declared"] == [row["catalog_fallback_route"]]


def test_report_route_table_covers_every_route(report, audit):
    section = _section(report, "路由覆盖总表")
    listed = [row[0] for row in _rows(section)]
    assert set(listed) == {row["route"] for row in audit["routes"]}
    assert len(listed) == len(set(listed))
    declared = {item["route"] for item in task_router.ROUTES}
    assert declared <= set(listed)


def test_report_examples_run_through_the_unified_entry(report, audit):
    rows = {row["route"]: row for row in audit["routes"]}
    examples = _rows(_section(report, "已通过统一入口可执行的真实入口示例"))
    assert len(examples) >= 10
    seen = set()
    for cells in examples:
        _, request, route, primary, _inputs, _evidence = cells
        assert request not in seen, request
        seen.add(request)
        routed = task_router.route(request)
        assert routed["route"] == route, (request, routed["route"], route)
        assert (routed.get("primary") or "") == primary, request
        assert (SKILL / primary.split(":")[0]).is_file(), primary
        row = rows[route]
        assert row["run_request"]["accepted"] and row["reachable"], route


def test_archived_audit_json_is_current(audit):
    assert ARCHIVE.is_file(), (
        "run: python tools/entry_coverage_audit.py --write-json docs/entry-coverage.json "
        "--update-report docs/unified-entry-coverage-review.md")
    archived = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    # Test-inventory fields are archived for reference only: adding a test file
    # must not invalidate the routing audit (see audit_tool.coverage_core).
    assert (audit_tool.coverage_core(archived)
            == audit_tool.coverage_core(json.loads(json.dumps(audit, ensure_ascii=False))))
