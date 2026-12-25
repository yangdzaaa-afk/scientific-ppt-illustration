# SPDX-License-Identifier: MIT
"""Discover scientific figure tools or execute a supported, parameterized task."""

from __future__ import annotations

import argparse
import json
import re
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
    """Plan only the selected task. Alternatives are discovery hints."""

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
    route_id = routed["route"]
    node_id = f"route_1_{route_id}"
    support = routed["support"]
    nodes.append({
        "id": node_id,
        "action": f"route:{route_id}",
        "depends_on": ["resolve_entities"],
        "inputs": ["source_manifest", "entity_resolution"],
        "outputs": ["result_1"],
        "metadata": {
            "route": route_id,
            "matched_triggers": routed.get("matched_triggers", []),
            "entry": routed.get("primary") or routed.get("entry"),
            "capability_ids": list(routed.get("capability_ids", [])),
            "required_mode": routed.get("required_mode"),
            "verification": routed.get("verification"),
            # The complete support object stays once on the route; the node
            # keeps the fields the execution boundary actually consumes.
            "support": {key: support[key] for key in (
                "required_inputs", "missing_inputs", "host_boundary", "completion_claim",
                "composition_required") if key in support},
        },
    })
    nodes.append({
        "id": "delivery_gate",
        "action": "delivery_gate",
        "depends_on": [node_id],
        "inputs": ["entity_resolution", "result_1"],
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

    Unbound plans report missing inputs. The default registry runs built-in
    actions with explicit execution parameters, including desktop work when
    permitted. Custom actions can replace the defaults. Set require_host_actions
    to reject incomplete built-in bindings before execution.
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
    if (routed["route"] == "figure_source_inspection" and len(source_paths) == 2
            and not re.search(r"只读|只看|看看|检查|核对|核查|不要|不改|不修改|禁止|无需|别改|inspect|read.only", request, re.I)
            and source_paths[0].suffix.lower() == ".opju" and source_paths[1].suffix.lower() == ".json"
            and set(routed["matched_triggers"]) & {"plot_fill", "plot_style", "peak_labels"}):
        routed = route("执行谱图修改")
    capabilities = routed["matches"][:limit]
    # ``capabilities`` already carries the ranked catalog matches; drop the
    # identical list from the embedded route summary to avoid sending every
    # candidate twice in one plan.
    route_plan = {key: value for key, value in routed.items() if key != "matches"}
    route_plan["matches_reference"] = "capabilities"
    return {
        "schema": "scientific-ppt-task-plan-v1",
        "request": request,
        "advisory": True,
        "route": route_plan,
        "capabilities": capabilities,
        "sources": [str(path) for path in source_paths],
        "entity_labels": labels,
        "workflow": _workflow_plan(request, routed, source_paths, labels, entity_aliases),
        "executor": {
            "module": "scripts.workflow_actions",
            "class": "ActionRegistry",
            "strict_default": True,
            "host_startup": "linked revision, talk, Origin, ChemDraw edits and VESTA builds require --allow-host",
        },
        "instruction": "Review all relevant capabilities and combine existing workflows before writing custom code.",
    }


def _named_atom_edit(request, source):
    """Accept only a complete instruction with explicit count, element and RGB."""
    match = re.fullmatch(
        r"(?:请)?(?:把|将)?(?:第([1-9][0-9]*)页的?)?([1-9][0-9]*)个"
        r"([氧氢氮碳铜银]|[A-Z][a-z]?)原子(?:的?颜色)?(?:改成|改为|设为)#([0-9a-fA-F]{6})"
        r"(?:[，,]保留([A-Z][a-z]?)/([1-9][0-9]*)不变)?[。.]?", "".join(request.split()))
    if not match or Path(source).suffix.lower() != ".pptx":
        return None
    from edit_native import read_inventory
    page, count, element, rgb, excluded, index = match.groups()
    element = dict(氧="O", 氢="H", 氮="N", 碳="C", 铜="Cu", 银="Ag").get(element, element)
    if excluded and excluded != element:
        return None
    slides = read_inventory(source, slide=int(page) if page else None)["slides"]
    if len(slides) != 1:
        return None
    rows = {}
    for row in slides[0]["shapes"]:
        atom = re.fullmatch(re.escape(element) + r"\s*/\s*([1-9][0-9]*)", row["name"], re.I)
        if not atom:
            continue
        key = atom[1]
        if (key in rows or not row["name"].startswith(element) or row["type"] != "sp"
                or row["metadata"] or row.get("text") or row["parent_path"]
                or not row["fill"]["locally_editable_rgb"] or row["fill"].get("transforms")):
            return None
        rows[key] = row["name"]
    if len(rows) != int(count) or (index and (index not in rows or len(rows) < 2)):
        return None
    change = {"select": {"element": element}, "expected": len(rows) - bool(index),
              "set": {"fill_rgb": rgb.upper()}}
    if index:
        change["except"] = {"name": rows[index]}
    return [{"slide": slides[0]["slide"], "batch_edit": change}]


def run_request(request, *, sources=(), destination=None, operations=None, allow_host=False, assemble=False, renderer=None):
    """Run the primary task with frozen inputs in user-supplied order."""
    plan = plan_request(request, sources=sources)
    paths = plan["sources"]
    route_id = plan["route"]["route"]
    args = {}
    if paths:
        args["source"] = paths[0]
    from workflow_actions import _READ_ONLY, _OPTIONAL_SOURCES, _is_patch, source_fields

    extras = source_fields(route_id, args.get("source")) + _OPTIONAL_SOURCES.get(route_id, ())
    if route_id == "manuscript_lint" and len(paths) > 1 and Path(paths[1]).suffix.lower() == ".docx":
        extras = ("companion", "spec")
    if route_id != "entity_provenance" and len(paths) > 1 + len(extras):
        raise ValueError("unexpected extra source for " + route_id)
    args.update(zip(extras, paths[1:]))
    if paths and route_id in {"origin_lens", "origin_spectra"}:
        # Raw experimental data needs no user-written JSON: the table's columns
        # decide XANES vs XRD and the request text supplies the phases,
        # substrate, radiation, question or energy window.  JSON specs and
        # OPJU projects are left on their existing paths (plan is None).
        from route_support import raw_spectra_plan

        raw = raw_spectra_plan(request, paths, route_id)
        if raw:
            args.update(raw)
    if route_id == "manuscript_lint" and not args.get("spec"):
        from journal_library import lint_profile

        args["profile"] = lint_profile(request, part="main" if args.get("companion") else None)
        if args.get("profile") and args.get("companion"):
            args["profile"]["supplement_spec"] = lint_profile(request, part="si")
    elif route_id == "manuscript_format" and not args.get("spec"):
        from manuscript_spec import journal_profile

        args["profile"] = journal_profile(request)
    if route_id == "figure_print":
        # Print width, dpi, formats and slides stated in the request text (an
        # optional spec JSON second source overrides them in the handoff).
        from route_support import figure_print_parameters

        stated = figure_print_parameters(request)
        if stated:
            args["figure_print"] = stated
    if route_id == "template_style" and paths:
        # Inputs are bound by suffix: [template.pptx, roles.json], [profile.json, target.pptx(,
        # overrides.json)], [template.pptx, roles.json, target.pptx] or [lab.potx, source.pptx].
        from route_support import template_style_inputs

        for key in ("source", "rules", "target", "profile", "overrides", "template"):
            args.pop(key, None)
        profile_plan = template_style_inputs(request, paths)
        args.update(profile_plan)
        args["template_style"] = profile_plan
    if route_id == "origin_decks":
        from route_support import origin_decks_parameters

        args["origin_decks"] = origin_decks_parameters(request)
    if route_id == "origin_batch":
        from route_support import origin_batch_parameters

        args["origin_batch"] = origin_batch_parameters(request)
    if route_id == "paper_visual":
        from route_support import paper_visual_parameters

        args["paper_visual"] = paper_visual_parameters(request)
    if route_id == "origin_spectra" and args.get("spec") and not args.get("source"):
        # A spectra spec JSON carries its own path; expose it as the frozen source.
        args["source"] = args.pop("spec")
    if assemble:
        args["assemble"] = True
    if renderer is not None:
        if route_id != "vesta_batch_si" or renderer not in ("direct", "powerpoint"):
            raise ValueError("renderer applies only to VESTA plates")
        args["renderer"] = renderer
    if not paths:
        from route_support import inline_inputs

        args.update(inline_inputs(route_id, request))
    if destination is not None:
        if route_id in _READ_ONLY:
            raise ValueError("read-only reports go to stdout")
        args["destination"] = str(Path(destination).expanduser().absolute())
    if operations is None and paths and destination and route_id == "localized_style_edit":
        operations = _named_atom_edit(request, paths[0])
    if operations is None and paths and route_id == "scientific_text_formatting" and _is_patch(route_id, paths[0]):
        match = re.fullmatch(
            r"(?:请)?(?:把|将)第([1-9]\d*)页的?[“\"]([^”\"\n]+)[”\"]改为"
            r"([A-Za-z0-9()+−-]*(?:[_^]\{[A-Za-z0-9+−-]+\}[A-Za-z0-9()+−-]*)+)"
            r"[，,]使用原生上下标[。.]?", request.strip())
        if match:
            operations = [{"slide": int(match[1]), "name": match[2], "formula": match[3]}]
    if operations is not None:
        if not _is_patch(route_id, args.get("source")) or len(paths) > 1:
            raise ValueError("operations require a native PPTX edit route")
        args["operations"] = operations
    if allow_host:
        args["allow_host"] = True
    for node in plan["workflow"]["nodes"]:
        if node["action"].startswith("route:"):
            node["metadata"]["execution"] = args
        elif node["action"] == "resolve_entities":
            node["metadata"]["skip_scan"] = True
    state = execute_plan(plan)
    state["metadata"]["advisory"] = state["plan_only"]
    state["metadata"]["execution_ready"] = state["execution_ready"]
    return state


def _brief_result(state):
    artifact = state["artifacts"].get("result_1")
    if artifact and state["metadata"]["route"] == "figure_source_inspection":
        meta = dict(artifact["metadata"])
        report = dict(meta["report"])
        if "slides" in report:
            report["slides"] = [
                {"slide": page["slide"], "objects": len(page["shapes"]),
                 "origin": [row["name"] for row in page["shapes"]
                            if row.get("ole", {}).get("prog_id", "").lower().startswith("origin")],
                 "ellipses": [row["name"] for row in page["shapes"] if row.get("geometry") == "ellipse"
                              and row["type"] == "sp"],
                 "pictures": sum(row["type"] == "pic" for row in page["shapes"])}
                for page in report["slides"]]
            report["details"] = "edit_native.py inventory SOURCE --slide N, origin_figures.py inspect SOURCE --full"
        artifact = dict(artifact, metadata=dict(meta, report=report))
    if artifact and artifact.get("path"):
        meta = dict(artifact["metadata"])
        report = meta.get("report")
        if isinstance(report, dict) and len(json.dumps(report, ensure_ascii=False)) > 1600:
            summary = {k: report[k] for k in (
                "slides", "molecules", "backend", "visual_validation", "editability", "review_required"
            ) if k in report}
            summary["details"] = "omit --brief for the complete report"
            meta["report"] = summary
            artifact = dict(artifact, metadata=meta)
    return {"status": state["status"], "route": state["metadata"]["route"],
            "result": artifact, "errors": [n["error"] for n in state["nodes"] if n.get("error")],
            "deliverable_ready": state["deliverable_ready"],
            "missing": state["action_registry"]["missing_parameters"]}


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True)
    parser.add_argument("--brief", action="store_true", help="show only relevant entries or execution results")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path, help="new candidate path or new output directory")
    parser.add_argument("--operations", type=Path, help="edit_native operations JSON list")
    parser.add_argument("--allow-host", action="store_true", help="permit trusted linked, talk, Origin, ChemDraw edits or VESTA jobs")
    parser.add_argument("--assemble", action="store_true", help="assemble field, microscopy or 3-D panels into a PPTX bundle")
    parser.add_argument("--renderer", choices=("direct", "powerpoint"), help="VESTA plate export backend")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--source", action="append", default=[], help="source file to freeze in the workflow plan")
    parser.add_argument("--entity-label", action="append", default=[], help="label to resolve during source scanning")
    parser.add_argument("--entity-aliases", type=Path, help="JSON mapping of entity IDs to aliases")
    args = parser.parse_args(argv)
    if args.brief and not args.execute:
        if args.source or args.operations or args.output or args.entity_label or args.entity_aliases or args.allow_host or args.assemble or args.renderer:
            parser.error("brief discovery takes request and limit only")
        if args.limit < 1:
            parser.error("limit must be positive")
        routed = route(args.request)
        brief = {
            "route": routed["route"], "entry": routed.get("primary"),
            "documents": routed.get("documents", []), "constraints": routed.get("constraints", []),
            "boundary": routed["support"]["host_boundary"],
            "required_inputs": routed["support"]["required_inputs"],
            "candidates": [{k: row[k] for k in ("id", "entry", "doc", "command") if k in row}
                           for row in routed["matches"][:args.limit]],
        }
        # Parsed arguments and protected scope are what an agent needs to keep
        # a compound edit inside the stated range; omit them when empty.
        for key in ("parameters", "missing_inputs"):
            value = (routed.get(key) if key == "parameters"
                     else routed["support"].get("missing_inputs"))
            if value:
                brief[key] = value
        print(json.dumps(brief, ensure_ascii=False))
        return
    if args.execute:
        if args.entity_label or args.entity_aliases:
            parser.error("use the entity resolver separately before explicit edits")
        operations = json.loads(args.operations.read_text("utf-8-sig")) if args.operations else None
        if args.operations and (not isinstance(operations, list) or not operations):
            parser.error("--operations must contain a nonempty JSON list")
        state = run_request(args.request, sources=args.source, destination=args.output,
                            operations=operations, allow_host=args.allow_host,
                            assemble=args.assemble, renderer=args.renderer)
        result = _brief_result(state) if args.brief else state
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if state["status"] != "succeeded":
            raise SystemExit(2)
        return
    if args.output or args.operations or args.allow_host or args.assemble or args.renderer:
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
