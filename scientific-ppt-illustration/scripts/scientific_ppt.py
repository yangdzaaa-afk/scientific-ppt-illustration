# SPDX-License-Identifier: MIT
"""Discover scientific figure tools or execute a supported, parameterized task."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cli_runtime import configure_utf8_output
from task_router import route
from workflow_engine import WorkflowEngine


def _normalise_sources(sources) -> list[Path]:
    if sources is None:
        return []
    if isinstance(sources, (str, Path)):
        sources = [sources]
    if not isinstance(sources, (list, tuple)):
        raise ValueError("sources must be a path or a list of paths")
    paths = []
    seen = set()
    for raw in sources:
        path = Path(raw).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"source must be a file: {path}")
        if path not in seen:
            paths.append(path)
            seen.add(path)
    return paths


def _workflow_plan(request: str, routed: dict, sources=(), entity_labels=(), entity_aliases=None) -> dict:
    """Build a declarative, resumable plan from an advisory route.

    The unified entry remains side-effect free.  This plan records the data
    hand-offs that an executor must perform and keeps route selection separate
    from completion.  Host-specific actions are intentionally unregistered
    here, so a plan cannot accidentally claim that PowerPoint, Origin, VESTA
    or Word work has already run.
    """
    # Discovery alternatives are not independent instructions to write files.
    unique = [routed]

    source_paths = list(sources)
    source_ids = [f"source_{index + 1}" for index in range(len(source_paths))]
    nodes = [
        {
            "id": "freeze_sources",
            "action": "freeze_sources",
            "inputs": ["request", *source_ids],
            "outputs": ["source_manifest"],
            "metadata": {
                "purpose": "capture source paths, hashes and edit scope",
                "source_ids": source_ids,
            },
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
                "labels": list(entity_labels),
                "aliases": entity_aliases,
            },
        },
    ]
    route_nodes = []
    for index, row in enumerate(unique):
        route_id = str(row["route"])
        from route_support import assess_route

        route_detail = assess_route(dict(row), request)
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
                "support": route_detail.get("support", {}),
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
        artifacts={
            "request": {"kind": "value", "metadata": {"text": request}},
            **{source_id: path for source_id, path in zip(source_ids, source_paths)},
        },
        metadata={
            "request": request,
            "route": routed.get("route"),
            "source_paths": [str(path) for path in source_paths],
            "source_count": len(source_paths),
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


def execute_plan(plan: dict, *, registry=None, strict: bool = True,
                 retry_failed: bool = False, require_host_actions: bool = False) -> dict:
    """Execute a plan through registered actions or safe direct-entry handoffs.

    The default registry records the selected script, missing task inputs and
    host boundary without starting desktop software.  A caller that needs real
    file edits registers the route callable explicitly.  ``require_host_actions``
    keeps a hard gate for batch jobs that must refuse handoff-only execution.
    """
    from workflow_actions import ActionRegistry, MissingWorkflowAction

    if not isinstance(plan, dict):
        raise ValueError("plan must be an object returned by plan_request")
    active = registry if registry is not None else ActionRegistry()
    if not isinstance(active, ActionRegistry):
        raise TypeError("registry must be an ActionRegistry")
    if require_host_actions:
        report = active.inspect_plan(plan)
        if report["default_handoff_actions"]:
            raise MissingWorkflowAction(
                "Explicit route actions required: "
                + ", ".join(report["default_handoff_actions"])
            )
    return active.execute(plan, strict=strict, retry_failed=retry_failed)


def plan_request(request: str, *, limit: int = 8, sources=None,
                 entity_labels=None, entity_aliases=None) -> dict:
    if not isinstance(request, str) or not request.strip():
        raise ValueError("request must be nonempty text")
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be positive")
    source_paths = _normalise_sources(sources)
    labels = [str(item).strip() for item in (entity_labels or []) if str(item).strip()]
    if entity_aliases is not None and not isinstance(entity_aliases, dict):
        raise ValueError("entity_aliases must be an object mapping IDs to aliases")
    routed = route(request)
    capabilities = routed["matches"][:limit]
    return {
        "schema": "scientific-ppt-task-plan-v1",
        "request": request,
        "advisory": True,
        "route": routed,
        "capabilities": capabilities,
        "sources": [str(path) for path in source_paths],
        "entity_labels": labels,
        "workflow": _workflow_plan(request, routed, source_paths, labels, entity_aliases),
        "executor": {
            "module": "scripts.workflow_actions",
            "class": "ActionRegistry",
            "strict_default": True,
            "host_startup": "linked revision requires --allow-host, other hosts require custom actions",
        },
        "instruction": "Review all relevant capabilities and combine existing workflows before writing custom code.",
    }


def run_request(request, *, sources=(), destination=None, operations=None, allow_host=False):
    """Run the primary task with frozen inputs in user-supplied order."""
    plan = plan_request(request, sources=sources)
    paths = plan["sources"]
    route_id = plan["route"]["route"]
    args = {}
    if paths:
        args["source"] = paths[0]
    second = {"document_comparison": "revised", "paper_linked_revision": "changes",
              "publication_pdf_review": "word"}.get(route_id)
    if len(paths) > (2 if second else 1):
        raise ValueError("unexpected extra source for " + route_id)
    if len(paths) == 2:
        args[second] = paths[1]
    if destination is not None:
        if route_id in {"document_comparison", "style_audit", "publication_pdf_review"}:
            raise ValueError("read-only reports go to stdout")
        args["destination"] = str(Path(destination).expanduser().absolute())
    if operations is not None:
        from workflow_actions import _PATCH
        if route_id not in _PATCH:
            raise ValueError("operations require a native PPTX edit route")
        args["operations"] = operations
    if allow_host:
        args["allow_host"] = True
    for node in plan["workflow"]["nodes"]:
        if node["action"].startswith("route:"):
            node["metadata"]["execution"] = args
        elif node["action"] == "resolve_entities":
            node["metadata"]["skip_scan"] = True
    return execute_plan(plan)


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True)
    parser.add_argument("--brief", action="store_true", help="show only relevant entries or execution results")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path, help="new candidate path or new output directory")
    parser.add_argument("--operations", type=Path, help="edit_native operations JSON list")
    parser.add_argument("--allow-host", action="store_true", help="permit paper_series host execution")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--source", action="append", default=[], help="source file to freeze in the workflow plan")
    parser.add_argument("--entity-label", action="append", default=[], help="label to resolve during source scanning")
    parser.add_argument("--entity-aliases", type=Path, help="JSON mapping of entity IDs to aliases")
    args = parser.parse_args(argv)
    if args.brief and not args.execute:
        if args.source or args.operations or args.output or args.entity_label or args.entity_aliases or args.allow_host:
            parser.error("brief discovery takes request and limit only")
        if args.limit < 1:
            parser.error("limit must be positive")
        routed = route(args.request)
        print(json.dumps({
            "route": routed["route"], "entry": routed.get("primary"),
            "documents": routed.get("documents", []), "constraints": routed.get("constraints", []),
            "boundary": routed["support"]["host_boundary"],
            "candidates": [{k: row[k] for k in ("id", "entry", "doc", "command") if k in row}
                           for row in routed["matches"][:args.limit]],
        }, ensure_ascii=False))
        return
    if args.execute:
        if args.entity_label or args.entity_aliases:
            parser.error("use the entity resolver separately before explicit edits")
        operations = json.loads(args.operations.read_text("utf-8-sig")) if args.operations else None
        state = run_request(args.request, sources=args.source, destination=args.output,
                            operations=operations, allow_host=args.allow_host)
        result = state
        if args.brief:
            result = {"status": state["status"], "route": state["metadata"]["route"],
                      "result": state["artifacts"].get("result_1"),
                      "errors": [n["error"] for n in state["nodes"] if n.get("error")],
                      "deliverable_ready": state["deliverable_ready"],
                      "missing": state["action_registry"]["missing_parameters"]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if state["status"] != "succeeded":
            raise SystemExit(2)
        return
    if args.output or args.operations or args.allow_host:
        parser.error("execution options require --execute")
    aliases = None
    if args.entity_aliases:
        aliases = json.loads(args.entity_aliases.read_text(encoding="utf-8-sig"))
    print(json.dumps(plan_request(
        args.request,
        limit=args.limit,
        sources=args.source,
        entity_labels=args.entity_label,
        entity_aliases=aliases,
    ), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
