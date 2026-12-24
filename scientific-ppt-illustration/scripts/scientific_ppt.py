# SPDX-License-Identifier: MIT
"""Unified, lightweight entry point for planning a scientific figure task.

This command combines advisory routing and capability discovery in one process.
It does not import Office, Origin, VESTA, RDKit or optional 3-D backends.  The
returned plan is an aid for the agent and does not prevent using another
existing capability after reviewing the complete catalog.
"""

from __future__ import annotations

import argparse
import json

from cli_runtime import configure_utf8_output
from query_capabilities import _summary, discover, read_catalog
from task_router import route
from workflow_engine import WorkflowEngine


def _workflow_plan(request: str, routed: dict) -> dict:
    """Build a declarative, resumable plan from an advisory route.

    The unified entry remains side-effect free.  This plan records the data
    hand-offs that an executor must perform and keeps route selection separate
    from completion.  Host-specific actions are intentionally unregistered
    here, so a plan cannot accidentally claim that PowerPoint, Origin, VESTA
    or Word work has already run.
    """
    suggestions = []
    for row in routed.get("suggestions", []):
        if isinstance(row, dict) and row.get("route"):
            suggestions.append(row)
    if not suggestions and routed.get("route"):
        suggestions = [routed]
    unique = []
    seen = set()
    for row in suggestions:
        route_id = str(row["route"])
        if route_id not in seen:
            unique.append(row)
            seen.add(route_id)

    nodes = [
        {
            "id": "freeze_sources",
            "action": "freeze_sources",
            "inputs": ["request"],
            "outputs": ["source_manifest"],
            "metadata": {"purpose": "capture source paths, hashes and edit scope"},
        },
        {
            "id": "resolve_entities",
            "action": "resolve_entities",
            "depends_on": ["freeze_sources"],
            "inputs": ["source_manifest"],
            "outputs": ["entity_resolution"],
            "metadata": {
                "purpose": "resolve unique aliases and preserve review/pending conflicts",
                "conservative": True,
            },
        },
    ]
    route_nodes = []
    for index, row in enumerate(unique):
        route_id = str(row["route"])
        node_id = f"route_{index + 1}_{route_id}"
        route_nodes.append(node_id)
        nodes.append({
            "id": node_id,
            "action": f"route:{route_id}",
            "depends_on": ["resolve_entities"],
            "inputs": ["source_manifest", "entity_resolution"],
            "outputs": [f"result_{index + 1}"],
            "metadata": {
                "route": route_id,
                "entry": row.get("primary") or row.get("entry"),
                "capability_ids": list(row.get("capability_ids", [])),
                "required_mode": row.get("required_mode"),
                "verification": row.get("verification"),
                "support": row.get("support", {}),
            },
        })
    nodes.append({
        "id": "delivery_gate",
        "action": "delivery_gate",
        "depends_on": route_nodes or ["resolve_entities"],
        "inputs": ["entity_resolution", *[f"result_{i + 1}" for i in range(len(route_nodes))]],
        "outputs": ["delivery_report"],
        "metadata": {
            "purpose": "report per-file success, review, pending and failure states",
            "completion_claim": "requires_executor_and_verification",
        },
    })
    engine = WorkflowEngine(
        nodes,
        artifacts={"request": {"kind": "value", "metadata": {"text": request}}},
        metadata={
            "request": request,
            "route": routed.get("route"),
            "advisory": True,
            "execution_ready": False,
            "host_actions_registered": False,
        },
    )
    snapshot = engine.snapshot()
    snapshot["plan_only"] = True
    snapshot["execution_ready"] = False
    snapshot["registered_actions"] = []
    return snapshot


def plan_request(request: str, *, limit: int = 8) -> dict:
    if not isinstance(request, str) or not request.strip():
        raise ValueError("request must be nonempty text")
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be positive")
    records = read_catalog()
    routed = route(request)
    matches = discover(records, request)
    capabilities = [_summary(row, request.casefold().split()) for row in matches[:limit]]
    return {
        "schema": "scientific-ppt-task-plan-v1",
        "request": request,
        "advisory": True,
        "route": routed,
        "capabilities": capabilities,
        "workflow": _workflow_plan(request, routed),
        "instruction": "Review all relevant capabilities and combine existing workflows before writing custom code.",
    }


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True)
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args(argv)
    print(json.dumps(plan_request(args.request, limit=args.limit), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
