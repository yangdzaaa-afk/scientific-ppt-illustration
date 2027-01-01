# SPDX-License-Identifier: MIT
"""Explicit action registration for scientific workflow plans.

The route planner only declares actions.  This module is the boundary where a
caller explicitly supplies the Python callables that may run them.  It keeps
host-specific work opt-in and makes missing actions visible before or during a
workflow run.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import re
import time
from tempfile import TemporaryDirectory
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping
from zipfile import BadZipFile

from workflow_engine import Artifact, NodeContext, WorkflowEngine


Action = Callable[[NodeContext], Any]
from origin_saved_request import ROUTES as SAVED_ORIGIN

_PATCH = {"localized_style_edit", "figure_local_revision", "figure_reflow"}
_ORIGIN = {"scientific_data_plot", "origin_curve_analysis"}
_HOST_BUILDS = _ORIGIN | {"vesta_batch_si", "paper_linked_revision", "research_talk", "chemdraw_revision",
                          "origin_pie", "origin_lens", "origin_spectra", "origin_curve_style",
                          "figure_print", "powerpoint_motion", "origin_decks", "origin_batch",
                          "iteration_preview"}
_ORGANIC = {"organic_mechanism", "organic_synthesis_route", "coordination_diagram"}
_READ_ONLY = {"origin_error_preview","xrd_candidate_report", "xanes_report", "document_comparison", "publication_pdf_review", "style_audit", "figure_source_inspection",
              "manuscript_semantics", "manuscript_lint", "entity_provenance", "review_response_mapping",
              "paper_visual", "document_audit", "manuscript_review", "origin_delivery"}


_PANEL_ROUTES = {"field_panels", "microscopy", "rendered_3d_scene"}
_FIGURE_PRINT_OPTIONS = {"slides", "width_mm", "formats", "dpi"}
_EXTRA_SOURCES = {
    "word_xanes_briefing": ("companion","spectrum"),
    "origin_embedded_replacement": ("donor",),
    "origin_curve_style": ("spec",),
    "origin_spectra": (),
    "manuscript_format": ("spec",),
    "paper_linked_revision": ("changes",), "word_document_revision": ("changes",),
    "document_comparison": ("revised",), "review_response_mapping": ("revised", "request"),
    "chemdraw_revision": ("cdx", "changes"), "powerpoint_motion": ("changes",),
    # Polymorphic inputs: routed by suffix in route_support.template_style_inputs
    # (learn/apply/check/learn-apply/reuse-master); three sources at most.
    "template_style": ("rules", "target"), "paper_visual": ("revised",),
}
_OPTIONAL_SOURCES = {"native_cube_surface": ("volume_options",), "manuscript_lint": ("spec", "companion"), "publication_pdf_review": ("word",),
                     "origin_lens": ("reference",), "microscopy": ("spec",), "figure_print": ("spec",),
                     "paper_visual": ("previous",), "manuscript_review": ("previous",),
                     "origin_decks": ("report",), "origin_batch": ("reuse",),
                     "scene_workflow": ("baseline_pptx", "edited_pptx")}
_FILE_ROUTES = _HOST_BUILDS | _ORGANIC | _PATCH | _PANEL_ROUTES | {
    "origin_named_panels", "origin_layout_page", "origin_author_style",
    "word_xanes_briefing", "word_figure_sync", "origin_peer_style",
    "graphical_abstract", "image_placement", "native_scene", "experimental_device_scene",
    "reference_figure_reconstruction", "path_text_edit", "paper_visual_consistency",
    "word_document_revision", "scientific_text_formatting", "chemdraw_revision", "manuscript_format",
    "journal_guidelines", "template_style", "figure_contract", "scene_compile", "crystal_structure",
    "scene_workflow", "native_cube_surface", "xrd_peak_figure", "analysis_jobs_prepare", "origin_embedded_replacement",
}


def source_fields_ok(path):
    return path is not None and str(path).lower().endswith(".json")


def _spec_is_pipeline(args):
    """A spectra spec JSON that encodes the raw-scan screening pipeline."""
    if not isinstance(args, Mapping):
        return False
    spec = args.get("spec") or (args.get("source") if source_fields_ok(args.get("source")) else None)
    if not spec or not str(spec).lower().endswith(".json"):
        return False
    try:
        with open(spec, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and bool(data.get("screening") or data.get("pipeline") or data.get("phases_from_scan")) and bool(data.get("scan"))


def _is_patch(route, source):
    return route in _PATCH or (route == "scientific_text_formatting"
                               and Path(str(source)).suffix.lower() == ".pptx")


def source_fields(route, source):
    if route == "scientific_text_formatting" and not _is_patch(route, source):
        return ("changes",)
    if route == "reference_figure_reconstruction" and Path(str(source)).suffix.lower() in {".png", ".jpg", ".jpeg"}:
        return ("reference_plan",)
    if route == "origin_spectra":
        # Source is either an OPJU + spec JSON, or a single spec JSON.
        return ("spec",) if str(source or "").lower().endswith(".json") or not source else ("spec",)
    return _EXTRA_SOURCES.get(route, ())


def _missing_parameters(action, execution):
    route = action.removeprefix("route:")
    args = execution if isinstance(execution, Mapping) else {}
    if route in SAVED_ORIGIN:
        from origin_saved_request import missing
        return missing(route,args)
    if route == "scientific_data_plot" and (args.get("native_grouped_raw") or {}).get("reader_dependency"):
        return [args["native_grouped_raw"]["missing"]]  # Verify the table before requesting host access.
    if "velox_image" in args:
        if issue:=args.get("source_role_issue"):return [issue]
        if not args.get("velox_binding") or not args.get("source"):return ["one calibrated Velox image frame"]
        if not args.get("destination") or Path(args["destination"]).suffix:return ["new output directory, not a PPTX path"]
        return []
    if (args.get('raw_micrograph') or {}).get('missing'):return [args['raw_micrograph']['missing']]
    if (args.get('native_panel_grid') or {}).get('missing'):
        return [args['native_panel_grid']['missing']]
    if args.get("source_role_issue"):
        return [args["source_role_issue"]]
    if args.get("bode_binding") and args.get("destination") and Path(args["destination"]).suffix.lower()!=".opju":
        return ["one new native .opju for the prepared Bode magnitude spectrum"]
    if (args.get("polarization_binding") or {}).get("instrument") and args.get("destination") and Path(args["destination"]).suffix.lower()!=".opju":
        return ["one new native .opju output for the instrument trace; no fallback delivery"]
    if (args.get("destination") and any(p.get("native_line_group") for p in (args.get("polarization_binding") or {}).get("panels",[]))
            and Path(args["destination"]).suffix.lower()!=".opju"):
        return ["one new .opju path for the native electrochemical curve group"]
    if args.get("unsupported_followup"):
        return ["explicit inter-step bindings required (no changes made): " + " -> ".join(args["unsupported_followup"])]
    if route in {"word_figure_sync","origin_peer_style"}:
        if not args.get("source") or not args.get("mode"):
            return ["explicit saved input bindings"]
        from peer_sync_request import missing
        return missing(route, args)
    if route == "word_xanes_briefing":
        required = [k for k in ("source","companion","spectrum","destination") if not args.get(k)]
        if args.get("destination") and (Path(args["destination"]).suffix or not Path(args["destination"]).parent.is_dir()):
            required.append("new bundle directory under an existing parent")
        if args.get("ppt_review") == "required" and not args.get("allow_host"):
            required.append("explicit --allow-host for required private PowerPoint verification")
        if args.get("allow_host") and not args.get("ppt_review"):
            required.append("explicit private PowerPoint review request")
        return required
    if route=="reference_figure_reconstruction" and (args.get("shared_chart_series_edit") or args.get("chart_source_refresh")):
        return [k for k in ("source","shared_series_binding","destination") if not args.get(k)]
    if route=="reference_figure_reconstruction" and args.get("apparatus_move"):
        return [k for k in ("source","destination") if not args.get(k)]
    if route=="reference_figure_reconstruction" and args.get("reference_anchor_move"):
        return [k for k in ("source","anchor_receipt","destination") if not args.get(k)]
    if route=="scene_compile" and args.get("method_flow"):
        return [] if args.get("destination") and Path(args["destination"]).suffix.lower()==".pptx" else ["one new .pptx path"]
    if route=="scene_compile" and args.get("material_swatch"):
        return [] if args.get("destination") else ["destination"]
    if route=="origin_embedded_replacement":
        return [k for k in ("source","donor","origin_pair_binding","destination") if not args.get(k)]
    if route not in _FILE_ROUTES and route not in _READ_ONLY:
        return ["explicit action or direct script required"]
    if route=="analysis_jobs_prepare" and "athena_stored" in args:
        if not args.get("source"):return ["one original Athena .prj"]
        if args["athena_stored"].get("delivery")=="inventory":
            return ["inventory is read-only; omit --output"] if args.get("destination") else []
        out=Path(args["destination"]) if args.get("destination") else None
        return [] if out and not out.suffix and out.parent.is_dir() else ["new output directory for selected.csv and source.json"]
    if route=="analysis_jobs_prepare" and "vamas_xps" in args:
        if not args.get("source"):return ["one original VAMAS .vms"]
        if args["vamas_xps"].get("delivery")=="inventory":
            return ["inventory is read-only; omit --output"] if args.get("destination") else []
        out=Path(args["destination"]) if args.get("destination") else None
        return [] if out and not out.suffix and out.parent.is_dir() else ["new output directory for figure.pptx, selected.csv and source.json"]
    if route=="analysis_jobs_prepare" and "current_time_charge" in args:
        return [k for k in ("source","destination") if not args.get(k)]
    if route == "analysis_jobs_prepare" and "condition_mean" in args:
        from condition_mean import output_issue
        issue = args["condition_mean"].get("issue") or output_issue(args["condition_mean"],args.get("destination"))
        return [issue] if issue else ([] if args.get("source") else ["one original table"])
    if route == "analysis_jobs_prepare" and not args.get("analysis_jobs"):
        return ["Use an explicitly bound numerical jobs JSON and its existing local tables"]
    if route == "xrd_peak_figure" and (args.get("xrd_chart") or {}).get("missing"):
        return [args["xrd_chart"]["missing"]]
    if route == "reference_figure_reconstruction" and args.get("reference_plan_required"):
        return ["agent-reviewed object or scene plan with source hash; see reference_inspection (no PPTX written)"]
    if route == "rendered_3d_scene" and Path(str(args.get("source",""))).suffix.lower() in {".cube",".cub"}:
        return ["Rendered/Hybrid needs a render-scene JSON with explicit layers: kind=isosurface, unchanged original cube_text and explicit levels; --assemble supplies Hybrid PPTX. No native/raster substitution."]
    if route == "native_cube_surface":
        if args.get("cube_boundary"):
            return [args["cube_boundary"]]
        if not args.get("source") or Path(args["source"]).suffix.lower() not in {".cube",".cub"}:
            return ["original scalar .cube/.cub (never infer a field from a screenshot)"]
        if not args.get("volume_options") and not args.get("volume_level"):
            return ["explicit isovalue in original scalar units: e.g. 阈值 0.02 or 正负等值面 ±0.02; optional source-bound options JSON"]
    if route == "scene_workflow" and args.get("source") and not source_fields_ok(args["source"]):
        # A PPTX alone is not a Scene IR. Never try to decode a real deck as JSON.
        return ["Scene IR or scene workflow JSON (PPTX alone does not identify the editable source scene)"]
    if route == "scene_workflow" and args.get("baseline_pptx") and not args.get("edited_pptx"):
        return ["supply both the original baseline_pptx and the actual edited_pptx after the Scene IR"]
    if route == "manuscript_format" and args.get("joint_journal"):
        missing = [label for key, label in (("source", "main DOCX first"), ("companion", "SI DOCX second"))
                   if not args.get(key) or Path(args[key]).suffix.lower() != ".docx"]
        if args.get("journal_scope_issue"):
            missing.append(args["journal_scope_issue"])
        if not (args.get("profile") or args.get("local_style")):
            missing.append("authorized body typography for this journal, article type and submission stage")
        if not args.get("destination") or Path(args["destination"]).suffix:
            missing.append("new output directory, not a DOCX file")
        return missing
    if route == "template_style":
        plan = args.get("template_style") if isinstance(args.get("template_style"), Mapping) else {}
        needed = {
            "learn": ["source", "rules", "destination"],
            "learn-apply": ["source", "rules", "target", "destination"],
            "apply": ["profile", "target", "destination"],
            "check": ["profile", "target", "destination"],
            "reuse-master": ["template", "target", "destination", "allow_host"],
        }.get(plan.get("mode"), ["source", "roles JSON or profile JSON", "destination"])
        return [key for key in needed if (key == "allow_host" and args.get(key) is not True)
                or (key != "allow_host" and not args.get(key))]
    if route == "origin_decks":
        plan = args.get("origin_decks") if isinstance(args.get("origin_decks"), Mapping) else {}
        fields = ["source"]
        if plan.get("mode") == "restyle":
            fields.append("report")
        fields += ["destination", "allow_host"]
        return [key for key in fields if not args.get(key)
                or (key == "allow_host" and args[key] is not True)]
    fields = ["source", *source_fields(route, args.get("source"))]
    if route == "reference_figure_reconstruction" and args.get("reference_spec") and not args.get("reference_plan"):
        fields = ["source"]
    if route == "word_document_revision" and "word_figure_image" in args:
        fields = ["source", "replacement_image"] if args.get("word_image_binding") else ["verified Word Figure image binding"]
    if route == "word_document_revision" and args.get("word_literal_revision"):
        fields=["source"] if args.get("word_revision_binding") else ["unique source-bound text or revision pair"]
    if route == "origin_curve_style" and (args.get("ordered_group_palette") or args.get("saved_group_width")) and not args.get("spec"):
        fields = ["source"]
    if route == "origin_spectra" and _spec_is_pipeline(args):
        # A pipeline spec is the frozen source itself; only destination and host are needed.
        fields = []
    if route == "scientific_data_plot" and (args.get("native_grouped_raw") or {}).get("missing"):
        fields.append(args["native_grouped_raw"]["missing"])
    if (route == "scientific_data_plot" and (args.get("native_grouped_raw") or {}).get("xps")
            and args.get("destination") and Path(args["destination"]).suffix.lower() != ".opju"):
        return ["XPS overlay requires a new .opju project"]
    if (route=="scientific_data_plot" and (args.get("native_grouped_raw") or {}).get("delivery")=="embedded_origin_bundle"
            and args.get("destination") and Path(args["destination"]).suffix):
        return ["An embedded Origin PPT build needs a new bundle directory (figures.pptx and index.json), not a standalone file"]
    if route == "scientific_data_plot" and args.get("raw_overlay_needs_spec"):
        fields.append("Origin overlay plot specification JSON (columns, axes and output mapping)")
    if route == "figure_print" and args.get("source_artifact") == "result_1":
        fields = ["supported upstream PPTX output"] if args.get("missing_pptx_destination") else []
    if route == "microscopy" and args.get("scale_intent") == "apply" and not args.get("bound_scale_edit"):
        fields.append("spec")
    if route in {"origin_spectra", "origin_lens"} and args.get("raw"):
        # Raw table + request-derived plan: the frozen raw file is the source,
        # no JSON spec is needed.
        fields = ["source"]
    if route == "manuscript_format" and args.get("profile"):
        fields.remove("spec")
    if route == "experimental_device_scene" and args.get("device") in ("h_cell", "flow_cell", "three_electrode"):
        fields.remove("source")
    if route == "organic_mechanism" and args.get("smiles"):
        fields.remove("source")
    if route not in _READ_ONLY:
        fields.append("destination")
    if _is_patch(route, args.get("source")):
        fields.append("operations")
    if route in _HOST_BUILDS or (route == "figure_source_inspection"
                                 and Path(str(args.get("source"))).suffix.lower() in {".opj", ".opju"}):
        fields.append("allow_host")
    return [key for key in fields if not args.get(key)
            or (key == "allow_host" and args[key] is not True)]


class MissingWorkflowAction(KeyError):
    """Raised when strict binding finds a declared action without a callable."""


@dataclass(frozen=True)
class ActionSpec:
    name: str
    action: Action
    routes: tuple[str, ...] = ()
    host: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    default: bool = False


class ActionRegistry:
    """Map declared action names and routes to explicit Python callables."""

    def __init__(self, *, include_core: bool = True, include_route_handoffs: bool = True):
        self._actions: dict[str, ActionSpec] = {}
        self._include_route_handoffs = include_route_handoffs
        if include_core:
            self.register("freeze_sources", _freeze_sources, metadata={"host": "none"})
            self.register("resolve_entities", _resolve_entities, metadata={"host": "none"})
            self.register("delivery_gate", _delivery_gate, metadata={"host": "review"})

    def register(
        self,
        name: str,
        action: Action,
        *,
        routes: tuple[str, ...] | list[str] = (),
        host: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        replace: bool = False,
        default: bool = False,
    ) -> ActionSpec:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("action name must be nonempty text")
        if not callable(action):
            raise TypeError(f"action {name!r} must be callable")
        key = name.strip()
        if key in self._actions and not replace and not self._actions[key].default:
            raise ValueError(f"action already registered: {key}")
        route_values = tuple(str(item).strip() for item in routes if str(item).strip())
        spec = ActionSpec(key, action, route_values, host, dict(metadata or {}), default)
        self._actions[key] = spec
        for route in route_values:
            route_key = f"route:{route}"
            if (route_key in self._actions and not replace
                    and not self._actions[route_key].default
                    and self._actions[route_key].action is not action):
                raise ValueError(f"route already registered: {route}")
            self._actions[route_key] = spec
        return spec

    def register_route(
        self,
        route: str,
        action: Action,
        *,
        host: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        replace: bool = False,
    ) -> ActionSpec:
        if not isinstance(route, str) or not route.strip():
            raise ValueError("route must be nonempty text")
        return self.register(
            f"route:{route.strip()}",
            action,
            routes=(),
            host=host,
            metadata={"route": route.strip(), **dict(metadata or {})},
            replace=replace,
        )

    def get(self, name: str) -> Action | None:
        spec = self._actions.get(name)
        return spec.action if spec else None

    def spec(self, name: str) -> ActionSpec | None:
        return self._actions.get(name)

    def required_actions(self, plan: Mapping[str, Any]) -> list[str]:
        workflow = plan.get("workflow", plan)
        nodes = workflow.get("nodes", []) if isinstance(workflow, Mapping) else []
        result = []
        seen = set()
        for node in nodes:
            if not isinstance(node, Mapping):
                continue
            action = node.get("action")
            if isinstance(action, str) and action not in seen:
                result.append(action)
                seen.add(action)
        return result

    def _ensure_route_handoffs(self, plan: Mapping[str, Any]) -> None:
        """Bind built-ins lazily. Missing inputs are handled before execution."""
        if not self._include_route_handoffs:
            return
        workflow = plan.get("workflow", plan)
        for node in workflow.get("nodes", []) if isinstance(workflow, Mapping) else []:
            action = node.get("action") if isinstance(node, Mapping) else None
            if not isinstance(action, str) or not action.startswith("route:") or action in self._actions:
                continue
            self.register(
                action,
                _route_handoff,
                host="declared-entry",
                metadata={"default_handoff": True},
                default=True,
            )

    def inspect_plan(self, plan: Mapping[str, Any]) -> dict[str, Any]:
        self._ensure_route_handoffs(plan)
        required = self.required_actions(plan)
        registered = [name for name in required if name in self._actions]
        missing = [name for name in required if name not in self._actions]
        workflow = plan.get("workflow", plan)
        pending_defaulted = set()
        missing_parameters = {}
        if isinstance(workflow, Mapping):
            for node in workflow.get("nodes", []):
                if not isinstance(node, Mapping):
                    continue
                action = node.get("action")
                if action in self._actions and self._actions[action].default:
                    node_metadata = node.get("metadata", {})
                    execution = (node_metadata.get("execution")
                                 if isinstance(node_metadata, Mapping) else None)
                    missing_fields = _missing_parameters(action, execution)
                    if missing_fields:
                        missing_parameters[node["id"]] = missing_fields
                        pending_defaulted.add(action)
        defaulted = [name for name in registered if name in pending_defaulted]
        hosts = sorted({self._actions[name].host for name in registered if self._actions[name].host})
        return {
            "required_actions": required,
            "registered_actions": registered,
            "missing_actions": missing,
            "default_handoff_actions": defaulted,
            "missing_parameters": missing_parameters,
            "execution_ready": not missing and not defaulted,
            "registered_hosts": hosts,
            "completion_claim": (
                "explicit_callables_registered"
                if not missing and not defaulted
                else "direct_script_handoff_only"
                if not missing
                else "missing_actions"
            ),
        }

    def bind(self, plan: Mapping[str, Any], *, strict: bool = True) -> dict[str, Action]:
        report = self.inspect_plan(plan)
        if strict and report["missing_actions"]:
            raise MissingWorkflowAction(
                "Missing workflow actions: " + ", ".join(report["missing_actions"])
            )
        return {name: self._actions[name].action for name in report["registered_actions"]}

    def execute(
        self,
        plan: Mapping[str, Any],
        *,
        strict: bool = True,
        retry_failed: bool = False,
    ) -> dict[str, Any]:
        """Execute a plan using only explicitly registered callables."""
        workflow = plan.get("workflow", plan)
        if not isinstance(workflow, Mapping):
            raise ValueError("plan must contain a workflow object")
        actions = self.bind(plan, strict=strict)
        engine = WorkflowEngine(
            workflow.get("nodes", []),
            workflow_id=workflow.get("workflow_id"),
            artifacts=workflow.get("artifacts", {}),
            metadata=workflow.get("metadata", {}),
        )
        report = self.inspect_plan(plan)
        if report["default_handoff_actions"]:
            # Do not execute a partial set of writes or advance the delivery gate.
            state = engine.snapshot()
            state.update(status="needs_input", plan_only=True, execution_ready=False,
                         deliverable_ready=False, action_registry=report,
                         completion_claim="direct_script_handoff_only")
            return state
        conflicts = engine.validate_artifacts()
        if conflicts:
            raise ValueError("; ".join(conflicts))
        state = engine.run(actions, retry_failed=retry_failed)
        state["action_registry"] = report
        state["plan_only"] = False
        state["execution_ready"] = bool(state["action_registry"]["execution_ready"])
        delivery = state.get("artifacts", {}).get("delivery_report", {})
        delivery_status = (delivery.get("metadata") or {}).get("status")
        state["deliverable_ready"] = state["status"] == "succeeded" and delivery_status == "published"
        state["completion_claim"] = (
            "files_published_hash_verified"
            if state["deliverable_ready"]
            else "requires_output_and_review_evidence"
        )
        return state


def _value_artifact(artifact_id: str, metadata: Mapping[str, Any]) -> Artifact:
    return Artifact.from_value(artifact_id, {"kind": "value", "metadata": dict(metadata)})


def _freeze_sources(context: NodeContext) -> dict[str, Artifact]:
    request = context.inputs.get("request")
    text = (request.metadata or {}).get("text") if request else None
    source_rows = []
    for artifact_id, artifact in context.inputs.items():
        if artifact_id == "request":
            continue
        source_rows.append({
            "id": artifact_id,
            "path": artifact.path,
            "sha256": artifact.sha256,
            "kind": artifact.kind,
        })
    return {"source_manifest": _value_artifact(
        "source_manifest",
        {
            "frozen": True,
            "request_text": text,
            "source_paths": [row["path"] for row in source_rows if row["path"]],
            "sources": source_rows,
            "requires_input_manifest": not bool(source_rows),
        },
    )}


def _resolve_entities(context: NodeContext) -> dict[str, Artifact]:
    source = context.inputs.get("source_manifest")
    source_metadata = source.metadata if source else {}
    paths = list(source_metadata.get("source_paths") or [])
    labels = list(context.node.metadata.get("labels") or [])
    aliases = context.node.metadata.get("aliases")
    scan = None
    skipped = context.node.metadata.get("skip_scan") is True
    if paths and not skipped:
        from entity_source_scanner import scan_sources

        scan = scan_sources(paths, aliases=aliases, labels=labels, include_pending=bool(labels))
    candidates = (scan or {}).get("candidates", [])
    requires_review = any(row.get("status") in {"ambiguous", "pending"} for row in candidates)
    return {"entity_resolution": _value_artifact(
        "entity_resolution",
        {
            "status": "not_requested" if skipped else (
                "review_required" if requires_review else ("resolved" if candidates else "pending")),
            "source_manifest": source_metadata,
            "source_scan": scan,
            "candidates": candidates,
            "automatic_confirmation": False,
            "review_required": not skipped and (requires_review or not candidates),
        },
    )}


def _delivery_gate(context: NodeContext) -> dict[str, Artifact]:
    delivery = context.node.metadata.get("delivery")
    if delivery is not None:
        if not isinstance(delivery, Mapping):
            raise ValueError("delivery metadata must be an object")
        from delivery_protocol import DeliveryTransaction

        entries = delivery.get("entries")
        manifest = delivery.get("manifest")
        if not isinstance(entries, list) or not entries:
            raise ValueError("delivery.entries must be a nonempty list")
        if not isinstance(manifest, (str, Path)):
            raise ValueError("delivery.manifest must be a path")
        outputs = {Path(a.path).resolve(): a for a in context.inputs.values()
                   if a.producer and a.path and a.sha256}
        sources = {Path(a.path).resolve() for a in context.artifacts.values()
                   if a.path and not a.producer}
        checked = []
        for row in entries:
            candidate = Path(row["candidate"]).expanduser().resolve(strict=True)
            target = Path(row["destination"]).expanduser().resolve()
            if candidate in sources or target in sources:
                raise ValueError("delivery must preserve frozen sources")
            artifact = outputs.get(candidate)
            if artifact is None:
                raise ValueError("delivery candidate must be an upstream file result")
            if artifact.metadata.get("bundle") or artifact.metadata.get("review_required"):
                raise ValueError("review the full bundle before publishing")
            checked.append(dict(row, expected_sha256=artifact.sha256))
        transaction = DeliveryTransaction.prepare(
            checked,
            manifest,
            mode=delivery.get("mode", "atomic"),
        )
        report = transaction.publish()
        if report.get("status") != "published":
            raise RuntimeError(
                "delivery transaction failed: " + "; ".join(report.get("errors", []))
            )
        metadata = {
            "status": "published",
            "transaction_manifest": str(Path(manifest).resolve()),
            "entry_count": len(entries),
            "completion_claim": "files_published_hash_verified",
        }
    else:
        metadata = {
            "status": "pending_review",
            "input_artifacts": sorted(context.inputs),
            "host_visual_review": "required_for_host_outputs",
            "completion_claim": "requires_output_and_review_evidence",
        }
    return {"delivery_report": _value_artifact(
        "delivery_report",
        metadata,
    )}


def _device_recipe(kind):
    slide = {"components": [{"kind": kind, "box": [65, 124, 1070, 511]}],
             "annotations": []}
    if kind == "flow_cell":
        slide["components"][0]["box"] = [65, 72, 1070, 510]
        for i, label in enumerate(("流场板", "扩散层", "催化层", "膜", "催化层", "扩散层", "流场板")):
            slide["annotations"].append({"text": label, "box": [107 + i * 141, 580, 140, 54], "size": 21})
    else:
        shifts = (-60, 60, 0) if kind == "h_cell" else (-76, 0, 76)
        for (key, text), dx in zip((("working", "工作电极"), ("reference", "参比电极"),
                                    ("counter", "对电极")), shifts):
            anchor = kind + "." + key
            dy = -70 if key == "reference" else -63
            slide["annotations"].append({"text": text, "anchor": anchor, "offset": [dx, dy],
                                         "leader": True,
                                         "extent": [138, 46], "size": 22, "bold": True})
    return {"slides": [slide]}


def _compile_scene_ir(scene, destination, *, title=None, portable_spheres=False, report_emitted_types=False, verify_molecular_file=False, authored_svg_source=None):
    """Compatibility entry point used by the existing route handlers."""
    from scene_delivery import compile_scene_ir

    return compile_scene_ir(scene, destination, title=title, portable_spheres=portable_spheres, report_emitted_types=report_emitted_types,
                            **({"authored_svg_source":authored_svg_source} if authored_svg_source is not None else {}),
                            **({"verify_molecular_file":True} if verify_molecular_file else {}))


def _route_handoff(context: NodeContext) -> dict[str, Artifact]:
    """Only dispatch a supported, explicitly parameterized operation."""
    route = context.node.action.removeprefix("route:")
    if _missing_parameters(context.node.action, context.node.metadata.get("execution")):
        raise MissingWorkflowAction(route)
    args = context.node.metadata["execution"]
    if context.node.metadata.get("route", route) != route or len(context.node.outputs) != 1:
        raise ValueError("route metadata and action must agree and declare one output")
    output_id = context.node.outputs[0]
    manifest = context.inputs.get("source_manifest")
    frozen = {Path(row["path"]): row["sha256"] for row in
              (manifest.metadata["sources"] if manifest else []) if row["path"]}

    def source_path(key):
        path = Path(args[key]).resolve(strict=True)
        if path not in frozen or not frozen[path]:
            raise ValueError(f"{key} must be a frozen source")
        return path

    source = source_path("source") if args.get("source") else (source_path("spec") if args.get("spec") and route == "origin_spectra" and _spec_is_pipeline(args) else None)
    if route == "figure_print" and args.get("source_artifact") == "result_1":
        upstream = context.inputs.get("result_1")
        if not upstream or not upstream.producer or not upstream.path or not upstream.sha256:
            raise ValueError("Print needs an upstream, verified PPTX file")
        if args.get("resumed_print_input") and Path(upstream.path).is_symlink():
            raise ValueError("Preserved print input is no longer an ordinary file")
        source = Path(upstream.path).resolve(strict=True)
        from workflow_engine import _digest
        if source.suffix.lower() != ".pptx" or _digest(source) != upstream.sha256:
            raise ValueError("Upstream PPTX identity changed or is not a presentation")

    target = None
    scale_only = False
    assembled = args.get("assemble") is True
    host_free_profile = "host_free_vtk_profile" in context.node.metadata.get("matched_triggers", ())
    if host_free_profile and (not assembled or not args.get("vtk_mesh") or args.get("allow_host")):
        raise ValueError("The host-free VTK profile requires its frozen mesh and portable PPT assembly")
    if assembled and route not in _PANEL_ROUTES:
        raise ValueError("Assembly requires microscopy, field panels or a 3-D scene")
    if route in _FILE_ROUTES and not (route=="analysis_jobs_prepare" and ((args.get("condition_mean") or {}).get("delivery")=="stdout" or (args.get("vamas_xps") or args.get("athena_stored") or {}).get("delivery")=="inventory")):
        destination = Path(args["destination"])
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        bundles = (_HOST_BUILDS - {"chemdraw_revision", "origin_lens", "origin_pie", "origin_spectra",
                                   "powerpoint_motion"}) | {
            "microscopy", "field_panels", "reference_figure_reconstruction", "paper_visual_consistency"
        }
        # A PPTX under microscopy is a micrograph_scale deck (new PPTX output or
        # read-only inspection), not a panel bundle directory.
        scale_deck = (route == "microscopy" and not assembled and source is not None
                      and source.suffix.lower() == ".pptx")
        if destination.suffix.lower() == ".pptx" and not scale_deck and (assembled or route in bundles) and not (route == "reference_figure_reconstruction" and args.get("apparatus_move")):
            raise ValueError("This job produces a bundle. Supply a new output directory, without .pptx")
    if assembled:
        from panel_delivery import build

        if args.get("vtk_mesh"):
            from vtk_profile_request import bind, requested
            scope = requested(manifest.metadata["request_text"])
            mesh = source_path("vtk_mesh")
            if (not host_free_profile or route!="field_panels" or not scope or scope.get("issue")
                    or set(frozen)!={source,mesh} or bind([source,mesh])!=(source,mesh)):
                raise ValueError("The host-free VTK profile source or execution scope changed")
            report = build(route, source, destination, vtk_pins=frozen)
        else:
            report = build(route, source, destination, allow_host=args.get("allow_host") is True)
        target = destination / "figures.pptx"
    elif route in {"origin_error_preview","origin_author_style","origin_layout_page","origin_named_panels"}:
        from origin_saved_request import execute
        target,report=execute(route,manifest.metadata["request_text"],frozen,args)
    elif route in {"word_figure_sync","origin_peer_style"}:
        from peer_sync_request import execute
        target, report = execute(route, manifest.metadata["request_text"], frozen, destination, bool(args.get("allow_host")))
    elif route == "word_xanes_briefing":
        from word_xanes_report import build
        report = build(manifest.metadata["request_text"], list(frozen), frozen, destination, allow_host=bool(args.get("allow_host")))
        target = destination/"briefing.pptx"
    elif route=="origin_embedded_replacement":
        from saved_origin_pair import apply,requested
        edit=requested(manifest.metadata.get("request_text",""));target=Path(args["destination"])
        report=apply([source,source_path("donor")],edit,frozen,args.get("origin_pair_binding"),target)
    elif _is_patch(route, source):
        from edit_native import patch_pptx

        if args.get("expected_sha256", frozen[source]) != frozen[source]:
            raise ValueError("source SHA256 conflict")
        from named_native_grouping import requested as group_request,bind as group_bind
        group_edit=group_request(manifest.metadata.get("request_text",""))
        if group_edit or args.get("native_grouping_binding"):
            if not group_edit or group_edit.get("issue") or set(frozen)!={source}:raise ValueError("No unique full grouping authorization")
            bound=group_bind(source,group_edit)
            if bound.pop("operations")!=args["operations"] or bound!=args.get("native_grouping_binding") or bound["source_sha256"]!=frozen[source]:
                raise ValueError("Group/selected members changed after inspection")
        if args.get("native_chart_line_binding") or any("chart_line_rgb" in op for op in args["operations"]):
            from saved_chart_line import requested as saved_chart_request
            chosen=saved_chart_request(manifest.metadata.get("request_text",""));receipt=args.get("native_chart_line_binding") or {}
            if (not chosen or chosen.get("issue") or set(frozen)!={source} or receipt.get("source_sha256")!=frozen[source]
                    or args["operations"]!=[{"slide":receipt.get("slide"),"chart_line_rgb":chosen}]):
                raise ValueError("Current panel and exact line colour must be bound by the original saved-deck request")
        from named_mesh_edge import requested as mesh_edge_request, bind as bind_mesh_edge
        edge=mesh_edge_request(manifest.metadata.get("request_text",""))
        if edge or args.get("native_mesh_edge_binding"):
            if not edge or edge.get("issue") or set(frozen)!={source}:raise ValueError("Need one explicit source-edge edit")
            checked=bind_mesh_edge(source,edge)
            if checked.pop("operations")!=args["operations"] or checked!=args.get("native_mesh_edge_binding") or checked["source_sha256"]!=frozen[source]:
                raise ValueError("The source edge, intervals or requested widths changed after inspection")
        from named_layer_order import requested as layer_request, bind as layer_bind
        layer=layer_request(manifest.metadata.get("request_text",""))
        if layer or args.get("native_layer_order_binding"):
            if not layer or layer.get("issue") or set(frozen)!={source}:raise ValueError("No unique saved layer authorization")
            checked=layer_bind(source,layer)
            if checked.pop("operations")!=args["operations"] or checked!=args.get("native_layer_order_binding") or checked["source_sha256"]!=frozen[source]:
                raise ValueError("Layer target, neighbor or direction changed after inspection")
        from named_label_edit import group_request
        from saved_slide_title import requested as title_request
        request_text=manifest.metadata.get("request_text","")
        group_label=group_request(request_text) or title_request(request_text)
        label_binding=args.get("native_label_binding") or {}
        if group_label or {'within_group','named_slide_title'}.intersection(label_binding.get('parameters',{})):
            from named_label_edit import bind_saved_label
            if not group_label or group_label.get('issue') or set(frozen)!={source}:
                raise ValueError("Need one source and one complete scoped label instruction")
            checked=bind_saved_label(source,group_label)
            if checked.pop('operations')!=args['operations'] or checked!=label_binding or checked['source_sha256']!=frozen[source]:
                raise ValueError("Selected group, label or authorized replacement changed after binding")
        from named_script_digit import requested as digit_request
        digit=digit_request(manifest.metadata.get("request_text",""))
        digit_binding=args.get("native_label_binding") or {}
        if digit or "script_digit" in digit_binding.get("parameters",{}):
            from named_label_edit import bind_saved_label
            if not digit or digit.get("issue") or set(frozen)!={source}:raise ValueError("No unique saved native script-digit authorization")
            checked=bind_saved_label(source,digit)
            if checked.pop("operations")!=args["operations"] or checked!=digit_binding or checked["source_sha256"]!=frozen[source]:
                raise ValueError("Selected label, native baseline or target digits changed")
        from coordination_group_move import requested as coordination_move
        declared = coordination_move(manifest.metadata.get("request_text", ""))
        receipt = args.get("native_group_binding") or {}
        if declared or (receipt.get("parameters") or {}).get("coordination"):
            from named_group_move import bind_saved_group
            if not declared or declared.get("issue") or set(frozen)!={source}:
                raise ValueError("Unbound coordination-group move")
            checked = bind_saved_group(source, declared)
            if (checked.pop("operations") != args["operations"] or checked != receipt
                    or checked["source_sha256"] != frozen[source]):
                raise ValueError("The selected coordination group or authorized translation changed")
        target = Path(args["destination"])
        from named_gradient_stop import requested as stop_request
        stop=stop_request(manifest.metadata.get("request_text",""))
        fill=args.get("native_shape_fill_binding") or {}
        from scoped_shape_fill import execution_request
        scoped=execution_request(manifest.metadata.get("request_text",""),source)
        if scoped or "within_group" in fill.get("parameters",{}):
            from named_shape_fill import bind_saved_fill
            if not scoped or scoped.get("issue") or set(frozen)!={source}:raise ValueError("No unique saved parent and leaf authorization")
            bound=bind_saved_fill(source,scoped)
            if bound.pop("operations")!=args["operations"] or bound!=fill or bound["source_sha256"]!=frozen[source]:
                raise ValueError("The selected group, leaf or pigment changed after inspection")
        text=manifest.metadata.get("request_text","")
        if "pigment_group" in fill.get("parameters",{}) or ('组' in text and ('主色' in text or '配色' in text)):
            from group_pigment import requested as pigment_request, bind as pigment_binding
            pigment=pigment_request(text)
            if pigment or "pigment_group" in fill.get("parameters",{}):
                if not pigment or "issue" in pigment or set(frozen)!={source}:raise ValueError("No single authorized saved group palette")
                bound=pigment_binding(source,pigment)
                if bound.pop("operations")!=args["operations"] or bound!=fill or bound["source_sha256"]!=frozen[source]:
                    raise ValueError("The named group, original palette or proposed edits changed")
        from named_shape_fill import requested_preserved_fill
        preserved=requested_preserved_fill(manifest.metadata.get("request_text",""))
        if preserved or fill.get("parameters",{}).get("preserve_others"):
            from named_shape_fill import bind_saved_fill
            if not preserved or set(frozen)!={source}:raise ValueError("Only one saved shape and one explicit RGB are authorized")
            checked=bind_saved_fill(source,preserved)
            if checked.pop("operations")!=args["operations"] or checked!=fill or checked["source_sha256"]!=frozen[source]:
                raise ValueError("The saved target or the requested fill changed")
        if stop or fill.get("parameters",{}).get("gradient_stop"):
            from named_shape_fill import bind_saved_fill
            if not stop or set(frozen)!={source}:raise ValueError("One saved native gradient stop must be explicitly bound")
            bound=bind_saved_fill(source,stop)
            if bound.pop("operations")!=args["operations"] or bound!=fill or bound["source_sha256"]!=frozen[source]:
                raise ValueError("The source, selected stop or requested pigment/alpha changed after inspection")
        report = patch_pptx(source, target, args["operations"], expected_sha256=frozen[source])
        if "pigment_group" in fill.get("parameters",{}):
            from group_pigment import LABEL_BOUNDARY
            report["native_text_boundary"]=LABEL_BOUNDARY
        if layer:report["native_layer_order"]=args["native_layer_order_binding"]
        if digit:report["native_script_digit"]=digit_binding["targets"][0]
        if scoped:report["native_group_scoped_fill"]=fill["targets"][0]["group_scope"]
        if stop:report["native_gradient_stop"]=fill["targets"][0]
        if declared:
            report["coordination_target"] = receipt["targets"][0]
    elif route == "entity_provenance":
        from entity_source_scanner import scan_sources

        report = scan_sources(list(frozen))
        if {Path(row["path"]):row["sha256"] for row in report["sources"]} != frozen:
            raise ValueError("An entity-provenance source changed since freezing; scan the current sources again")
        if args.get("brief_entity_evidence") is True:
            from entity_provenance_brief import compact
            report = compact(report)  # before the workflow snapshot duplicates large logical artifacts
        report["automatic_confirmation"] = False
    elif route == "research_talk":
        from research_talk import build

        destination = Path(args["destination"])
        report = build(source, destination)
        target = destination / "talk.pptx"
    elif route in {"word_document_revision", "scientific_text_formatting"}:
        from manuscript_objects import apply

        target = Path(args["destination"])
        from word_literal_revision import intent, apply_bound
        request = manifest.metadata.get("request_text","")
        literal = intent(request) if route=="word_document_revision" else None
        from word_figure_image import image_sources, intent as image_intent, apply_bound as replace_figure
        figure = image_intent(request, doc_context="word_figure_image" in args) if route == "word_document_revision" else None
        if figure or "word_figure_image" in args:
            image = source_path("replacement_image")
            if (not figure or figure.get("issue") or figure != args.get("word_figure_image")
                    or image_sources(frozen,figure)[:2]!=(source,image)):
                raise ValueError("Unbound Word Figure edit or unexpected companion")
            report = replace_figure(source, image, target, figure["figure"], frozen, args.get("word_image_binding"),
                                    edit=figure)
        elif literal or args.get("word_literal_revision"):
            from word_caption_revision import document
            if literal is None or literal!=args.get("word_literal_revision") or literal.get("issue") or document(frozen,literal)!=source:
                raise ValueError("Unbound Word text revision or unexpected companion")
            other=next(((p,v) for p,v in frozen.items() if p!=source),None)
            report=apply_bound(source,target,literal,frozen[source],args.get("word_revision_binding"),**({"companion":other} if other else {}))
        else:
            report = apply(source, json.loads(source_path("changes").read_text("utf-8-sig")), target)
    elif route == "journal_guidelines":
        from journal_guidelines import generate

        target = destination
        report = generate(source, target)
    elif route == "figure_print":
        from figure_print import print_figures

        options = dict(args.get("figure_print") or {})
        if args.get("spec"):
            supplied = json.loads(source_path("spec").read_text("utf-8-sig"))
            if not isinstance(supplied, dict):
                raise ValueError("figure_print spec must be a JSON object")
            unknown = set(supplied) - _FIGURE_PRINT_OPTIONS
            if unknown:
                raise ValueError("Unknown figure_print options: " + ", ".join(sorted(unknown)))
            options.update({key: value for key, value in supplied.items() if value is not None})
        target = destination / "print.json"
        report = print_figures(
            source, destination,
            slides=options.get("slides"), width_mm=options.get("width_mm"),
            formats=tuple(options.get("formats") or ("pdf",)), dpi=options.get("dpi", 600),
        )
        if args.get("source_artifact"):
            record = json.loads(target.read_text("utf8"))
            pages = record.get("pages") or []
            if args.get("resumed_print_input"):
                from zipfile import ZipFile
                from figure_print import _selected

                with ZipFile(source) as z:
                    selected = [n for n, _, _ in _selected(z, options.get("slides"))[0]]
                if (record.get("source_sha256") != upstream.sha256 or _digest(source) != upstream.sha256
                        or [row.get("slide") for row in pages] != selected):
                    raise ValueError("Resumed print did not verify the preserved PPTX and all requested pages")
            requested = set(options.get("formats") or ["pdf"])
            if not pages or (options.get("slides") and [row["slide"] for row in pages] != options["slides"]):
                raise ValueError("Print branch did not deliver all selected slides")
            for row in pages:
                for fmt in requested:
                    output = destination / f"page-{int(row['slide'])}.{fmt}"
                    if (not output.is_file() or output.is_symlink() or not output.stat().st_size
                            or _digest(output) != row.get("files", {}).get(fmt, {}).get("sha256")):
                        raise ValueError(f"Missing or mismatched print output: {output.name}")
        report["print_record"] = target.name
    elif route == "powerpoint_motion":
        from powerpoint_motion import apply as add_motion

        target = Path(args["destination"])
        report = add_motion(
            source, json.loads(source_path("changes").read_text("utf-8-sig")), target
        )
    elif route == "template_style":
        import template_profile as profiles

        mode = (args.get("template_style") or {}).get("mode")
        overrides = (json.loads(source_path("overrides").read_text("utf-8-sig"))
                     if args.get("overrides") else None)
        if mode == "learn":
            if destination.suffix.lower() != ".json":
                raise ValueError("template_style learn writes a profile JSON; supply a new .json destination")
            rules = json.loads(source_path("rules").read_text("utf-8-sig"))
            profile = profiles.learn(source_path("source"), rules)
            target = destination
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(profile, ensure_ascii=False, indent=2) + "\n")
            report = {"mode": "learn", "profile": profile, "roles": {
                role["role"]: {"matched": role["matched"], "values": role["values"],
                               "conflicts": role["conflicts"], "review": role.get("review")}
                for role in profile["roles"]}}
        elif mode == "learn-apply":
            if destination.suffix.lower() != ".pptx":
                raise ValueError("template_style apply writes a new PPTX; supply a .pptx destination")
            rules = json.loads(source_path("rules").read_text("utf-8-sig"))
            profile = profiles.learn(source_path("source"), rules)
            destination.parent.mkdir(parents=True, exist_ok=True)
            result = profiles.apply_profile(source_path("target"), profile, destination, overrides=overrides)
            report = {"mode": "learn-apply", **result, "profile": profile}
            target = destination if destination.is_file() else None
        elif mode in ("apply", "check"):
            profile = json.loads(source_path("profile").read_text("utf-8-sig"))
            if mode == "check":
                if destination.suffix.lower() != ".json":
                    raise ValueError("template_style check writes a JSON report; supply a new .json destination")
                result = profiles.compare_masters(source_path("target"), profile)
                target = destination
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("x", encoding="utf-8") as stream:
                    stream.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
                report = {"mode": "check", **result}
            else:
                if destination.suffix.lower() != ".pptx":
                    raise ValueError("template_style apply writes a new PPTX; supply a .pptx destination")
                destination.parent.mkdir(parents=True, exist_ok=True)
                result = profiles.apply_profile(source_path("target"), profile, destination, overrides=overrides)
                report = {"mode": "apply", **result}
                target = destination if destination.is_file() else None
        elif mode == "reuse-master":
            if args.get("allow_host") is not True:
                raise ValueError("template_profile.reuse_master drives PowerPoint; pass allow_host=True (--allow-host)")
            if destination.suffix.lower() != ".pptx":
                raise ValueError("template_style reuse-master writes a new PPTX; supply a .pptx destination")
            destination.parent.mkdir(parents=True, exist_ok=True)
            result = profiles.reuse_master(source_path("template"), source_path("target"), destination)
            report = {"mode": "reuse-master", **result}
            target = destination
        else:
            raise MissingWorkflowAction(route)
    elif route == "origin_decks":
        import origin_decks as deck_review

        mode = (args.get("origin_decks") or {}).get("mode") or "restyle"
        if mode == "review":
            if destination.suffix.lower() != ".json":
                raise ValueError("origin_decks review writes a review JSON; supply a new .json destination")
            target = destination
            target.parent.mkdir(parents=True, exist_ok=True)
            deck_review.review(source, target)
            data = json.loads(target.read_text(encoding="utf-8"))
            report = {"mode": "review", "summary": data["summary"], "manifest": data["manifest"],
                      "panels": sorted(data["panels"])}
        else:
            deck_review.restyle(source, source_path("report"), destination)
            target = destination / "verified.json"
            verified = json.loads(target.read_text(encoding="utf-8"))
            report = {"mode": "restyle", "decks": sorted(verified["manifest"]["files"]),
                      "checked": sorted(verified["checked"]), "verified": target.name}
    elif route == "origin_batch":
        from origin_batch import projects

        options = args.get("origin_batch") or {}
        formats, width_mm = options.get("formats"), options.get("width_mm")
        if formats and width_mm is None:
            raise ValueError("origin_batch exports need a print width in mm (e.g. 85 mm 宽) with the formats")
        reuse = None
        if args.get("reuse"):
            index = source_path("reuse")
            if index.name != "index.json":
                raise ValueError("origin_batch reuse expects the index.json of a previous output folder")
            reuse = index.parent
        summary = projects(source, destination, formats=formats, width_mm=width_mm,
                           dpi=options.get("dpi", 600), reuse=reuse)
        target = destination / "index.json"
        report = {"mode": "batch", "summary": summary, "index": target.name}
    elif route == "figure_contract":
        from figure_task_contract import prepare

        target = destination
        report = prepare(source, target)
    elif route == "iteration_preview":
        from iteration_preview import preview

        report = preview(source, destination, cache_dir=destination.parent / ".preview-cache")
        target = destination / "preview.json"
    elif route == "origin_curve_style" and "saved_group_width" in args:
        from origin_group_width import execute as execute_width
        target = destination
        spec = source_path("spec") if args.get("spec") else None
        report = execute_width(manifest.metadata["request_text"], source, spec, target, frozen, args["saved_group_width"])
    elif route == "origin_curve_style":
        from origin_projects import edit as origin_edit

        target = destination
        config_file = source_path("spec") if args.get("spec") else None
        from route_support import origin_group_palette_intent
        from origin_group_width import requested as width_request
        if width_request(manifest.metadata["request_text"]):
            raise ValueError("Missing or conflicting group-width binding; no manual JSON edit will run")

        intent = origin_group_palette_intent(manifest.metadata["request_text"]) or {}
        if intent.get("issue"):
            raise ValueError(intent["issue"])
        colors = intent.get("colors")
        if args.get("ordered_group_palette") != colors:
            raise ValueError("Origin palette binding differs from the requested ordered colors")
        if config_file is not None:
            data = config_file.read_bytes()
            if colors:
                from hashlib import sha256
                if sha256(data).hexdigest() != frozen[config_file]:
                    raise ValueError("The frozen group-palette selector changed")
            config = json.loads(data.decode("utf-8-sig"))
            if colors:
                from origin_changes import agree_group_palette

                supplied = config
                config = agree_group_palette(supplied, colors, frozen[source])
                if "source_sha256" not in supplied:
                    # An older unpinned JSON is not a way to silently pick one
                    # of several lookalike groups. Compare it to the same
                    # unique live selection used when no selector is attached.
                    from origin_figures import inventory
                    from origin_series import bind_unique_group_palette

                    observed = bind_unique_group_palette(inventory(source), colors)
                    if (config.get("graph", observed["graph"]) != observed["graph"]
                            or config["group_palette"]["datasets"] != observed["group_palette"]["datasets"]):
                        raise ValueError("Unpinned selector differs from the unique group in the saved Origin project")
                    config = observed | {"source_sha256": frozen[source]}
            report = origin_edit(source, config, target, base=config_file.parent)
        elif colors:
            from origin_figures import inventory
            from origin_series import bind_unique_group_palette

            # Inspect a disposable copy, then pin the subsequent edit to the exact source.
            config = bind_unique_group_palette(inventory(source), colors)
            report = origin_edit(source, config | {"source_sha256": frozen[source]}, target)
        else:
            raise MissingWorkflowAction(route)
    elif route == "origin_spectra":
        from origin_spectra import edit

        target = destination
        if args.get("raw"):
            # Raw scan + request-derived plan (no user JSON): peak finding ->
            # phase screening -> native Origin labels/sticks from the frozen scan.
            from xrd_pipeline import run as xrd_pipeline_run

            from route_support import explicit_xrd_card_request, xrd_peak_figure_parameters
            request = manifest.metadata["request_text"]
            candidate_scope = explicit_xrd_card_request(request)
            if candidate_scope:
                declared = xrd_peak_figure_parameters(request, native=True)
                if (declared.get("missing") or args.get("sample_source") != "candidate_cards"
                        or args.get("phases") != declared.get("phases") or args.get("radiation") != declared.get("radiation")
                        or args.get("composition") or args.get("substrate")):
                    raise ValueError("Unbound XRD candidate card or radiation; refusing element fallback")
            report = xrd_pipeline_run(
                source_path("raw"), target, phases=args.get("phases"),
                **({"candidate_only": True} if candidate_scope else {}),
                composition=args.get("composition"), substrate=args.get("substrate"),
                radiation=args.get("radiation"), tolerance=args.get("tolerance"),
                shift=args.get("shift"), zero_shift=args.get("zero_shift"), top=args.get("top"),
                annotate=args.get("annotate", True), sticks=args.get("sticks", True),
                max_peaks=args.get("max_peaks", 8), label_pt=args.get("label_pt"),
                print_width_mm=args.get("print_width_mm"), rotation=args.get("rotation", 0),
                colors=args.get("colors"), resolve=args.get("resolve"), co_label=args.get("co_label"),
            )
            if args.get("sample_source"):
                report["sample_source"] = args["sample_source"]
            if args.get("sample_elements"):
                report["sample_elements"] = list(args["sample_elements"])
        else:
            spec_file = source_path("spec") if args.get("spec") else source
            spec = json.loads(spec_file.read_text("utf-8-sig"))
            if isinstance(spec, dict) and (spec.get("screening") or spec.get("pipeline") or spec.get("phases_from_scan")):
                # Raw scan -> peak finding -> phase screening -> native Origin labels/sticks.
                from xrd_pipeline import run as xrd_pipeline_run

                scan = Path(spec.get("scan") or args.get("scan") or spec.get("source"))
                if not scan.is_absolute():
                    scan = (spec_file.parent / scan).resolve()
                # The scan may be a sibling of the frozen pipeline spec; accept that
                # explicit relative reference, but never an arbitrary path.
                if scan not in frozen and scan != spec_file.resolve():
                    if scan.parent != spec_file.parent:
                        raise ValueError("scan must be a frozen source")
                pipeline = xrd_pipeline_run(
                    scan, target, phases=spec.get("phases"), composition=spec.get("composition"),
                    substrate=spec.get("substrate"), radiation=spec.get("radiation"),
                    tolerance=spec.get("tolerance"), shift=spec.get("shift"),
                    zero_shift=spec.get("zero_shift"), top=spec.get("top"),
                    annotate=spec.get("annotate", True), sticks=spec.get("sticks", True),
                    max_peaks=spec.get("max_peaks", 8), label_pt=spec.get("label_pt"),
                    print_width_mm=spec.get("print_width_mm"), rotation=spec.get("rotation", 0),
                    colors=spec.get("colors"), resolve=spec.get("resolve"), co_label=spec.get("co_label"),
                    origin_plot=spec.get("origin_plot"),
                    plot_list=spec.get("plot_list"), keep_intermediate=spec.get("keep_intermediate"),
                )
                report = pipeline
            else:
                report = edit(source, spec, target)
    elif route == "manuscript_semantics":
        from manuscript_semantics import build_index

        report = build_index(source, front_fields=args.get("front_fields", ()))
        if report["source_sha256"] != frozen[source]:
            raise ValueError("The read-only manuscript changed during extraction")
    elif route == "manuscript_format" and args.get("joint_journal"):
        from cli_runtime import publish_new_directory
        from manuscript_format import journal_review_bundle

        companion = source_path("companion")
        if source == companion:
            raise ValueError("Supply distinct main and SI manuscripts")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=destination.parent) as tmp:
            stage = Path(tmp) / "bundle"
            stage.mkdir()
            if args.get("local_style"):
                from journal_local_typography import bind, read_style
                paths = list(frozen)
                request = manifest.metadata["request_text"]
                verified = bind(request, paths)
                local = source_path("local_style")
                if (Path(verified["source"]) != source or Path(verified["companion"]) != companion
                        or Path(verified["local_style"]) != local or args["journal_request"] != request):
                    raise ValueError("Journal request source roles changed")
                style = read_style(local, frozen[local],required_role=verified.get("required_style_role"))
                report = journal_review_bundle(source, companion, stage, verified["review_request"], local_style=style,
                                               style_source={"name": local.name, "sha256": frozen[local]})
            else:
                report = journal_review_bundle(source, companion, stage, args["journal_request"])
            if (report["format"]["source_sha256"] != frozen[source]
                    or report["lint"]["companion"]["source_sha256"] != frozen[companion]):
                raise ValueError("Main or SI changed after the sources were frozen")
            publish_new_directory(stage, destination)
        target = destination / "journal-review.json"
    elif route == "manuscript_format" and args.get("line_origin"):
        from word_line_start import apply,bind
        req=manifest.metadata["request_text"];checked=bind(req,list(frozen));si=args.get("protected_si");spec=source_path("spec");target=destination
        if (Path(checked["source"])!=source or Path(checked["spec"])!=spec or checked.get("protected_si")!=si
                or checked["line_origin"]!=args["line_origin"] or args["line_origin"]["profile_sha256"]!=frozen[spec]
                or (si and source_path("protected_si") in (source,spec)) or target.suffix.lower()!='.docx'):
            raise ValueError("Main, protected SI or author-confirmed line-number profile binding changed")
        report=apply(source,spec,target,req,expected_main=frozen[source],expected_profile=frozen[spec],
                     protected_companion=(source_path('protected_si'),frozen[source_path('protected_si')]) if si else None)
    elif route == "manuscript_format":
        from manuscript_format import apply_styles

        target = destination
        report = apply_styles(source, source_path("spec") if args.get("spec") else None,
                              target, profile=args.get("profile"), allow_host=args.get("allow_host", False),
                              request_text=manifest.metadata["request_text"])
    elif route == "manuscript_lint":
        from manuscript_lint import lint
        from caption_bindings import native_refs_requested, journal_ref_roles
        from journal_document_roles import bind_lint_pair, lint_declaration, lint_roles as read_roles, lint_text

        raw = manifest.metadata["request_text"]
        request = lint_text(raw)
        lint_roles=read_roles(raw)
        if lint_declaration(raw) and lint_roles != "joint":
            raise ValueError("Named main/SI roles require a verified joint review")
        if lint_roles=="conflict":raise ValueError("Conflicting manuscript roles")
        if lint_roles in {"main","si"}:
            from journal_document_roles import bind_lint_single
            doc,rule=bind_lint_single(raw,lint_roles,[r["path"] for r in manifest.metadata["sources"] if r.get("path")])
            if (source!=doc or args.get("companion") or args.get("explicit_lint_part")!=lint_roles or
                    any(args.get(k) for k in ("allow_host","destination","renderer","assemble","operations")) or
                    (source_path("spec") if args.get("spec") else None)!=rule):
                raise ValueError("Frozen single-manuscript role or rule binding changed")
        if lint_roles=="joint":
            paths=[r["path"] for r in manifest.metadata["sources"] if r.get("path")]
            main, si, rule, basis = bind_lint_pair(raw, paths)
            if (source != main or not args.get("companion") or source_path("companion") != si
                    or (source_path("spec") if args.get("spec") else None) != rule
                    or args.get("lint_role_basis") != basis):
                raise ValueError("Frozen joint review document or rules-file roles differ")
            if rule:
                from hashlib import file_digest
                with rule.open("rb") as f:
                    if file_digest(f, "sha256").hexdigest() != frozen[rule]:
                        raise ValueError("Supplied joint review rules changed since binding")
        field_roles = journal_ref_roles(request, joint_read_only=True) if lint_roles == "joint" else None
        report = lint(source, single_role=lint_roles if lint_roles in {"main","si"} else "provided",
                      native_refs=("main" in field_roles if field_roles is not None else native_refs_requested(request)),
                      companion_native_refs=("si" in field_roles if field_roles is not None else None),
                      spec=source_path("spec") if args.get("spec") else None,
                      spec_name=args.get("profile"),
                      companion=source_path("companion") if args.get("companion") else None)
        if field_roles is not None:
            if report["source_sha256"] != frozen[main] or report["companion"]["source_sha256"] != frozen[si]:
                raise ValueError("Bound manuscript changed since joint review request")
            if basis != "explicit positional order":
                report["document_scope"]["role_basis"] = basis
            if rule:
                with rule.open("rb") as f:
                    if file_digest(f, "sha256").hexdigest() != frozen[rule]:
                        raise ValueError("Supplied joint review rules changed during the audit")
                report["document_scope"]["rule_file"] = {"file": rule.name, "sha256": frozen[rule]}
            report["document_scope"]["native_ref_roles"] = [r for r in ("main", "si") if r in field_roles]
        if lint_roles in {"main","si"}:
            from workflow_engine import _digest
            if report["source_sha256"]!=frozen[source] or (rule and _digest(rule)!=frozen[rule]):
                raise ValueError("Selected manuscript or rules changed since single-document binding")
            report["document_scope"]={"mode":"single_read_only","role_basis":"user-selected role; contrary established filename labels excluded",
                                       **({"rule_file":{"file":rule.name,"sha256":frozen[rule]}} if rule else {}),"documents":[{"role":lint_roles,"file":source.name,
                                       "source_sha256":report["source_sha256"],"profile":report["spec"]}]}
        if report["status"] == "review":
            report["review_required"] = True
    elif route == "review_response_mapping":
        from manuscript_objects import responses

        report = responses(
            source, source_path("revised"),
            json.loads(source_path("request").read_text("utf-8-sig")),
        )
        report["review_required"] = bool(report["unlinked_comments"]) or any(
            row["status"] != "linked" for row in report["responses"])
    elif route == "chemdraw_revision":
        from chemdraw_update import update
        from check_chemdraw import inspect_presentation

        spec = json.loads(source_path("changes").read_text("utf-8-sig"))
        target = destination
        review = update(source, spec["key"], source_path("cdx"), target, spec["expected"], spec.get("bond_pt"))
        report = {"drawings": inspect_presentation(target, edited=True), **(review or {})}
    elif route == "paper_linked_revision":
        from paper_series import step

        destination = Path(args["destination"])
        request = manifest.metadata["request_text"].casefold()
        baseline = json.loads(source.read_text("utf-8-sig"))
        documents = baseline["documents"]
        if "linked_styles" in context.node.metadata.get("matched_triggers", []):
            updates = json.loads(source_path("changes").read_text("utf-8-sig"))
            styles = updates.get("word_styles", {})
            if not styles or any(name not in styles for name in documents if name.lower().endswith(".docx")):
                raise ValueError("Bind a word_styles rule for each registered Word document")
            if not (updates.get("origin_palette") or updates.get("palette_bindings", baseline.get("palette_bindings"))
                    or updates.get("auto_bind_semantics") or updates.get("auto_bind_manuscript")):
                raise ValueError("Bind the requested scientific palette")
            if "origin" in request and not (updates.get("origin_palette") or updates.get("auto_bind_manuscript")):
                raise ValueError("Supply origin_palette bindings for the requested Origin series")
        roles = {d.get("role", "talk" if name.lower().endswith(".pptx") else "main")
                 for name, d in documents.items() if d.keys() & {"links", "image", "origin"}}
        if "linked_figure_caption_edit" in context.node.metadata.get("matched_triggers", []):
            # This route names *both Word manuscripts*. A series step processes
            # every registered output, so do not expand it to a third host.
            required = {"main", "si"}
            if roles - required or any(not name.lower().endswith(".docx") for name in documents):
                raise ValueError("The registered series contains outputs outside the requested main/SI Word scope")
        else:
            required = {role for role, cue in {
                "si": r"(?<![a-z0-9])si(?![a-z0-9])|supporting information|补充材料",
                "talk": r"汇报|(?<![a-z])talk(?![a-z])", "main": "正文",
            }.items() if re.search(cue, request)}
        from route_support import linked_figure_selection, linked_panel_documents

        number, mark = linked_figure_selection(request, declared="linked_figure_caption_edit" in
                                              context.node.metadata.get("matched_triggers", []))
        if mark:
            required = linked_panel_documents(request)
            registered_roles = {d.get("role", "talk" if name.lower().endswith(".pptx") else "main")
                                for name, d in documents.items()}
            if registered_roles - required:
                raise ValueError("Review required: registered outputs outside the requested panel/document scope")
        if required - roles:
            raise ValueError("Missing linked document roles: " + ", ".join(sorted(required - roles)))
        report = step(source, source_path("changes"), destination, expected_figure=number, expected_panel=mark)
        target = destination / "series.json"
    elif route in {"field_panels", "microscopy"}:
        if route == "field_panels":
            from visual_fields import run

            destination = Path(args["destination"])
            run(source, destination)
            target = destination / "fields.json"
            report = {"files": sorted(p.name for p in destination.iterdir()), "visual_validation": "not_run"}
        elif "velox_image" in args:
            from velox_image import build,request as velox_request
            opts=velox_request(manifest.metadata["request_text"],attached=True)
            companion=source_path("velox_calibration_tiff") if args.get("velox_calibration_tiff") else None
            if opts!=args["velox_image"] or set(frozen)!=({source,companion} if companion else {source}):raise ValueError("Velox source/request binding changed")
            report=build(source,destination,opts,args["velox_binding"],frozen[source],
                         companion=companion,companion_sha=frozen.get(companion));target=destination/"microscopy.pptx"
        elif args.get('bound_scale_edit'):
            from raw_micrograph import revise_bar,revision_request
            if revision_request(manifest.metadata['request_text'])!=args['bound_scale_edit']:
                raise ValueError('Scale edit does not match the frozen request')
            target=destination;scale_only=True
            report=revise_bar(source,target,args['bound_scale_edit'],frozen[source])
        elif args.get('raw_micrograph'):
            from raw_micrograph import build as build_raw,raw_plan
            calibration=source_path('spec') if args.get('spec') else None
            current=raw_plan(manifest.metadata['request_text'],source,calibration)
            if current!=args['raw_micrograph'] or not current or current.get('missing') or current['source_sha256']!=frozen[source]:
                raise ValueError('Raw input/calibration does not match the frozen source plan')
            report=build_raw(source,destination,current)
            target=destination/'microscopy.pptx'
        elif source.suffix.lower() == ".pptx":
            # A deck is handled by micrograph_scale: a calibration spec JSON
            # binds native scale bars into a new PPTX; without one, only the
            # embedded micrographs are inspected (no output is written).
            from micrograph_scale import run as run_scale

            scale_only = True
            spec_file = source_path("spec") if args.get("spec") else None
            try:
                if spec_file is None or args.get("scale_intent") == "inspect":
                    report = run_scale(source)
                else:
                    target = Path(args["destination"])
                    report = run_scale(source, json.loads(spec_file.read_text("utf-8-sig")), target)
            except BadZipFile as error:
                raise ValueError("micrograph_scale needs a readable PowerPoint .pptx source") from error
        else:
            from visual_micro import run

            destination = Path(args["destination"])
            typed_repeats = args.get("repeat_distribution")
            if typed_repeats:
                from particle_repeats import particle_repeat_intent
                if particle_repeat_intent(manifest.metadata["request_text"]) is not True:
                    raise ValueError("Unbound particle-repeat frequency request")
                run(source, destination, expected_repeat_sha256=frozen[source])
            else:
                run(source, destination)
            target = destination / "measurements.json"
            report = {"files": sorted(p.name for p in destination.iterdir()), "visual_validation": "not_run"}
            if typed_repeats:
                facts = json.loads(target.read_text("utf8"))
                report.update(statistic=facts["statistic"], counts=facts["counts"], edges=facts["edges"],
                              repeat_sources=facts["repeat_sources"], native_figure_created=False)
    elif route == "vesta_batch_si":
        from vesta_si import build

        destination = Path(args["destination"])
        renderer = args.get("renderer", "direct")
        report = build(source, destination, renderer=renderer)
        target = destination / "SI_Figures.pptx"
    elif route == "xrd_peak_figure":
        from xrd_pipeline import portable_peak_figure
        from route_support import xrd_peak_figure_parameters
        spec = xrd_peak_figure_parameters(manifest.metadata["request_text"])
        if "missing" in spec:
            raise ValueError(spec["missing"])
        report = portable_peak_figure(source, destination, spec, frozen[source])
        target = destination / "figure.pptx"
    elif route=="analysis_jobs_prepare" and "athena_stored" in args:
        from athena_stored import request, run
        text=manifest.metadata["request_text"]
        if (set(frozen)!={source} or request(text,attached=source.suffix.lower()==".prj")!=args["athena_stored"]
                or any(args.get(k) for k in ("operations","renderer","allow_host","assemble"))):
            raise ValueError("Use one frozen .prj and a bound group/channel; no unrelated operations")
        target,report=run(source,frozen[source],args["athena_stored"],args.get("destination"))
    elif route=="analysis_jobs_prepare" and "vamas_xps" in args:
        from vamas_xps import request, run
        text=manifest.metadata["request_text"]
        if (set(frozen)!={source} or request(text,attached=source.suffix.lower()==".vms")!=args["vamas_xps"]
                or any(args.get(k) for k in ("operations","renderer","allow_host","assemble"))):
            raise ValueError("Use one frozen .vms and a bound block/channel; no unrelated operations")
        target,report=run(source,frozen[source],args["vamas_xps"],args.get("destination"))
    elif route=="analysis_jobs_prepare" and "current_time_charge" in args:
        from current_time_charge import request,run
        text=manifest.metadata["request_text"]
        if set(frozen)!={source} or request(text)!=args["current_time_charge"] or any(args.get(k) for k in ("operations","renderer","allow_host","assemble")):
            raise ValueError("One frozen current table and the exact source/charge scope required")
        target,report=run(source,frozen[source],text,destination)
    elif route == "analysis_jobs_prepare" and "condition_mean" in args:
        from condition_mean import requested, run
        text = manifest.metadata["request_text"]
        if (set(frozen)!={source} or requested(text)!=args["condition_mean"]
                or any(args.get(k) for k in ("allow_host","operations","assemble","renderer"))):
            raise ValueError("One frozen source table and the exact declared calculation are required")
        target,report = run(source,frozen[source],text,args.get("destination"))
    elif route == "analysis_jobs_prepare":
        from analysis_handoff import intent, prepare, requested_mode
        if requested_mode(manifest.metadata["request_text"])=="xrd_waterfall" and any(args.get(k) for k in ("allow_host","operations","renderer","assemble")):
            raise ValueError("Offset-CSV-only does not allow host, edit, render or assembly flags")
        if intent(manifest.metadata["request_text"]) is not True:
            raise ValueError("Cannot collapse an additional operation into an analysis-only handoff")
        target,report=prepare(source,destination,frozen,request=manifest.metadata["request_text"])
    elif route=="xrd_candidate_report":
        from xrd_readonly import run
        if set(frozen)!={source} or any(args.get(k) for k in ("destination","allow_host","renderer","assemble","operations")):
            raise ValueError("One frozen scan and no host, edit or figure output are required")
        report=run(source,frozen[source],manifest.metadata["request_text"])
    elif route == "xanes_report":
        from origin_spectra import raw_xanes_report
        from route_support import xanes_report_parameters

        declared = xanes_report_parameters(manifest.metadata["request_text"])
        if declared is None:
            raise ValueError("Separate read-only XANES edge analysis from any figure edits")
        if source.suffix.lower()==".xdi" and (set(frozen)!={source} or any(args.get(k) for k in ("operations","allow_host","renderer","assemble"))):
            raise ValueError("Bind one XDI scan with its named signal; do not silently substitute a reference or activate a host")
        report = raw_xanes_report(source, expected_sha256=frozen[source], **declared)
    elif route == "figure_source_inspection":
        from pptx_object_inventory import intent, inspect as inspect_objects
        selection = intent(manifest.metadata["request_text"])
        if selection and "exact_name" in selection and (
                set(frozen)!={source} or source.suffix.lower()!=".pptx"
                or any(args.get(k) for k in ("destination","operations","allow_host","assemble","renderer"))):
            raise ValueError("Name lookup requires one frozen PPTX and no host, file output or edits")
        if source.suffix.lower() == ".pptx":
            from edit_native import read_inventory
            report = (inspect_objects(source,frozen[source],**selection) if selection is not None
                      else read_inventory(source))
        elif source.suffix.lower() in {".opj", ".opju"}:
            from origin_figures import inventory
            report = inventory(source, objects=True)
            report["source_sha256"] = frozen[source]
        else:
            raise ValueError("Inspect the original PPTX, OPJ or OPJU, not a rendered copy")
        report.update(review_required=True, scope="inventory_only",
                      required_inputs=context.node.metadata["support"]["required_inputs"])
    elif route == "origin_lens":
        from origin_lens import build, magnify_from_data, upgrade
        from route_support import spectral_csv

        target = destination
        if source.suffix.lower() == ".opju":
            from origin_lens import bind_saved_range
            bound, exact = bind_saved_range(manifest.metadata["request_text"])
            if bound != args.get("saved_lens_range") or (bound and (bound.get("issue") or len(frozen) != 1)):
                raise ValueError("Saved sampling range is not bound to this request and frozen OPJU; no edit")
            if bound:
                from origin_lens import set_saved_xrange
                report = set_saved_xrange(source, target, exact, source_sha256=frozen[source])
            else:
                report = upgrade(source, target)
        elif args.get("raw"):
            # Raw shared-X spectrum + request-derived plan (no user JSON): the
            # XANES region/question comes from the data, the window from the
            # main axes; non-CSV tables are normalized in a private temp dir.
            cleanups = []
            try:
                data, cleanup = spectral_csv(source_path("raw"))
                if cleanup is not None:
                    cleanups.append(cleanup)
                reference = None
                if args.get("reference"):
                    reference, cleanup = spectral_csv(source_path("reference"))
                    if cleanup is not None:
                        cleanups.append(cleanup)
                columns = args.get("columns")
                # When the request names one column of the same CSV as the reference
                # (e.g. "以 Ag foil 为参考"), pass it to the multi-sample analysis
                # without drawing it twice: reference name travels in the spec.
                spec_opt = None
                if args.get("reference_name"):
                    spec_opt = {"reference_series": args["reference_name"]}
                report = magnify_from_data(
                    data, target, technique=args.get("technique") or "XANES",
                    question=args.get("question"), reference=reference,
                    columns=tuple(columns) if columns else None,
                    diameter=args.get("diameter", 28.0), margin=args.get("margin", 2.0),
                    page_ratio=args.get("page_ratio", 0.75), prefer=args.get("prefer"),
                    region=args.get("region"), window=args.get("window"), axes=args.get("axes"),
                    spec=spec_opt)
                # The helper may read temporary normalized CSVs. The caller
                # needs the original, frozen acquisition tables after cleanup.
                mapping = report.setdefault("mapping", {})
                raw = source_path("raw")
                mapping.update(data=str(raw), source_sha256=frozen[raw])
                if args.get("reference"):
                    ref = source_path("reference")
                    mapping.update(reference_data=str(ref), reference_sha256=frozen[ref])
            finally:
                for cleanup in cleanups:
                    cleanup.cleanup()
        else:
            spec = json.loads(source.read_text("utf-8-sig"))
            reference = (source_path("reference") if args.get("reference") else
                         source.parent / spec["reference"] if spec.get("reference") else None)
            if spec.get("xanes") or (spec.get("technique") or "").upper() == "XANES" and spec.get("region") is None:
                # XANES region recommendation -> Origin magnifier in one chain.
                report = magnify_from_data(
                    source.parent / spec["source"], target,
                    technique="XANES", question=spec.get("question"), spec=spec.get("xanes_spec"),
                    reference=reference,
                    columns=tuple(spec["columns"]) if spec.get("columns") else None,
                    diameter=spec.get("diameter", 28.0),
                    margin=spec.get("margin", 2.0), page_ratio=spec.get("page_ratio", 0.75),
                    prefer=spec.get("prefer"), region=spec.get("region"), window=spec.get("window"),
                    axes=spec.get("axes"))
            else:
                report = build(source.parent / spec["source"], target, spec["region"], spec["window"],
                               axes=spec.get("axes"))
    elif route == "origin_pie":
        from origin_pie import build

        target = destination
        report = build(source, destination, request=manifest.metadata["request_text"])
    elif route in _ORIGIN and ("reviewed_bode_magnitude" in context.node.metadata.get("matched_triggers",()) or args.get("bode_binding")):
        from origin_bode_source import request,build
        if "reviewed_bode_magnitude" not in context.node.metadata.get("matched_triggers",()) or not request(manifest.metadata["request_text"]) or not args.get("bode_binding") or args.get("allow_host") is not True or destination.suffix.lower()!=".opju" or any(args.get(k) for k in ("operations","assemble","renderer")):
            raise ValueError("Expected one source-bound prepared Bode spectrum and explicitly authorised native OPJU")
        target=build(source,destination,args["bode_binding"],frozen)
        report={"prepared_bode":args["bode_binding"],"desktop_edit_writeback":"not tested"}
    elif route in _ORIGIN:
        destination = Path(args["destination"]).absolute()
        if not _is_origin_analysis(source):
            group_panel = (args.get("native_grouped_raw") or {}).get("panel")
            grouped=args.get("native_grouped_raw") or {}
            from route_support import _group_ppt_delivery, grouped_raw_request, origin_group_build_intent
            text=manifest.metadata.get("request_text","")
            from route_support import xps_overlay_intent
            from polarization_sources import matches as polarization_request, inspect as inspect_polarization
            if args.get("polarization_binding") or polarization_request(source,text):
                checked=inspect_polarization(source, [p for p in frozen if p!=source],text)
                if checked!=args.get("polarization_binding") or checked["source_sha256"]!=frozen.get(source):
                    raise ValueError("Polarization source/axes or selected readings changed prior to native build")
                if checked.get("instrument"):
                    from instrument_origin import build as instrument_build
                    target=instrument_build(source,[p for p in frozen if p!=source],text,destination,checked)
                else:target=_origin_build(source,destination,polarization_binding=checked)
                report={"polarization_source_checks":checked,"edit_writeback":"not tested","visual_validation":"not_run"}
            elif grouped.get("xps") or xps_overlay_intent(text):
                if (not grouped.get("xps") or destination.suffix.lower() != ".opju"
                        or set(frozen) != {source} or grouped_raw_request(text,source) != grouped):
                    raise ValueError("Unbound XPS source, axis or measurement roles")
                target = _origin_build(source, destination, group_panel=group_panel)
                report = dict(xps=grouped["xps"],table=grouped["table"],source_sha256=frozen[source],
                              review_required=True, visual_validation="not_run")
            elif (grouped.get("delivery")=="embedded_origin_bundle"
                    or (origin_group_build_intent(text) and _group_ppt_delivery(text)[1])):
                if (grouped.get("delivery")!="embedded_origin_bundle" or set(frozen)!={source}
                        or grouped_raw_request(text,source)!=grouped):
                    raise ValueError("Unbound grouped Origin table or PPT delivery")
                target=_origin_build(source,destination,group_panel=group_panel,
                                     required_group={"table":grouped["table"],"source_sha256":frozen[source]})
                checked=json.loads((target.parent/"index.json").read_text(encoding="utf-8-sig"))["embedded_group_check"]
                report={"embedded_group_check":checked,"activation":"not tested","edit_writeback":"not tested"}
            else:
                if group_panel and ("sheet" in group_panel or "colors" in group_panel) and (set(frozen)!={source} or grouped_raw_request(text,source)!=grouped):
                    raise ValueError("The grouped project no longer matches the explicitly bound worksheet")
                report = {"edit_writeback": "not tested", "visual_validation": "not_run"}
                if not group_panel and source.suffix.lower()==".json" and destination.suffix.lower()==".opju":
                    target = _origin_build(source, destination, style_receipt=report)
                else:
                    target = _origin_build(source, destination, group_panel=group_panel) if group_panel else _origin_build(source, destination)
        else:
            # Analysis jobs JSON: analyze() computes the peak fit / DRT / DOS ...
            # analysis and derives a figures request, then Origin builds it.
            from origin_analysis import analyze
            from origin_figures import build

            target, report = _origin_analysis_build(source, destination, analyze, build)
    elif route == "organic_mechanism" and "saved_electron_relink" in args:
        from organic_overlay_request import apply, intent
        edit = intent(manifest.metadata.get("request_text", ""))
        if not edit or edit.get("issue") or edit != args.get("saved_electron_relink") or set(frozen) != {source}:
            raise ValueError("Unbound saved electron-overlay request")
        target = Path(args["destination"])
        report = apply(source, target, frozen[source], edit, args.get("electron_overlay_binding"))
    elif route in _ORGANIC:
        from organic_synthesis import build
        from check_chemdraw import inspect_presentation

        target = Path(args["destination"])
        if target.suffix.lower() != ".pptx" or target.exists() or target.is_symlink():
            raise ValueError("supply a new PPTX output")
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as tmp:
            candidate = Path(tmp) / "chemistry.pptx"
            if source is None:
                from chemdraw_ole import add_chemdraw
                from pptx_primitives import Canvas

                canvas = Canvas(800, 450, portable=True)
                w = canvas.presentation.slide_width / 12700
                h = canvas.presentation.slide_height / 12700
                add_chemdraw(canvas.slide, "Compound 1", args["smiles"],
                             (0.12 * w, 0.12 * h, 0.76 * w, 0.76 * h))
                canvas.save(candidate)
                report = {"slides": 1, "molecules": 1}
            else:
                event_binding = None
                if route == "organic_mechanism":
                    from organic_event_request import read_bound, requested as requested_events
                    named = requested_events(manifest.metadata.get("request_text",""))
                else:
                    named = None
                if named or "named_organic_events" in args:
                    if (not named or named.get("issue") or named!=args.get("named_organic_events") or set(frozen)!={source}):
                        raise ValueError("Unbound named chemical event request")
                    spec,event_binding=read_bound(source,frozen[source],named)
                    if event_binding!=args.get("organic_event_binding"):
                        raise ValueError("Explicit reaction event declaration changed")
                elif receipt:=args.get("reaction_rows"):
                    from hashlib import sha256 as source_digest
                    raw=source.read_bytes()
                    if set(frozen)!={source} or receipt["source_sha256"]!=frozen[source] or source_digest(raw).hexdigest()!=frozen[source]:
                        raise ValueError("The checked reaction-row source changed; confirm the current recipe")
                    spec = json.loads(raw.decode("utf-8-sig"))
                else:
                    spec = json.loads(source.read_text("utf-8-sig"))
                if route == "coordination_diagram" and any(
                        p.get("kind") != "biomolecules" or p.get("view") != "coordination"
                        for p in spec["pages"]):
                    raise ValueError("Expected native coordination pages")
                report = build(spec, candidate, root=source.parent)
                if receipt:=args.get("reaction_rows"):
                    if ((receipt["one_page"] and report["slides"]!=1) or report["molecules"]!=receipt["molecule_occurrences"]):
                        raise ValueError("Rendered page or editable molecular-object count does not match the declared ordinary reaction rows")
                    report["reaction_rows"]=receipt
                if event_binding:
                    from hashlib import sha256 as source_digest
                    if source_digest(source.read_bytes()).hexdigest()!=frozen[source]:
                        raise ValueError("The author's mechanism plan changed during compilation")
                    report["event_declarations"]=event_binding
            if route == "coordination_diagram":
                from organic_biomolecules import verify_coordination

                report.update(native_coordination=True, review_required=True,
                              native_groups=verify_coordination(candidate, spec["pages"]))
            else:
                report["drawings"] = inspect_presentation(candidate)
            os.link(candidate, target)
    elif route in {"graphical_abstract", "image_placement"}:
        from graphical_abstract import build

        target = Path(args["destination"])
        if route=='graphical_abstract' and args.get('native_panel_grid'):
            from native_panel_grid import build_grid
            grid=args['native_panel_grid']
            if grid.get('preserve_source_photo'):
                from native_panel_photo import request as photo_request, requested_charts
                wanted=manifest.metadata['request_text']
                if photo_request(wanted)!='preserve' or requested_charts(wanted)!=grid.get('source_chart_count'):
                    raise ValueError('Photo preservation or native-chart scope no longer matches the original request')
            count=len(grid['reference_layout']['donors'])+1 if grid.get('reference_layout') else grid['rows']*grid['columns']
            ordered=([source] if 'source_pages' in grid else [source]+[source_path('panel_'+str(i+1)) for i in range(1,count)])
            report=build_grid(ordered,target,grid,frozen)
        elif route == "image_placement" and source.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            from PIL import Image
            from pptx import Presentation
            from pptx.util import Mm

            if target.suffix.lower() != ".pptx":
                raise ValueError("Image placement requires a PPTX destination")
            with Image.open(source) as image:
                w, h = image.size
            ppt = Presentation()
            ppt.slide_width, ppt.slide_height = Mm(180), Mm(180 * h / w)
            slide = ppt.slides.add_slide(ppt.slide_layouts[6])
            slide.shapes.add_picture(str(source), 0, 0, ppt.slide_width, ppt.slide_height)
            target.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=target.parent) as tmp:
                candidate = Path(tmp) / "image.pptx"
                ppt.save(candidate)
                os.link(candidate, target)
            report = {"mode": "single_picture", "editable_components": False}
        else:
            report = build(source, target)
    elif route=="native_scene" and args.get("tabular_info"):
        from tabular_slide import build
        target,report=build(manifest.metadata["request_text"],frozen,destination,args["tabular_info"])
    elif route in {"native_scene", "experimental_device_scene"}:
        from visual_scenes import run

        single = destination.suffix.lower() == ".pptx"
        destination.parent.mkdir(parents=True, exist_ok=True)
        report = {"visual_validation": "not_run"}
        # A JSON scene may be the compact component recipe (visual_scenes) or
        # the executable Scene IR (scene_compiler).  The Scene IR is recognised
        # by its own schema; both compile to editable native PowerPoint objects
        # and neither starts a host.
        scene_ir = None
        if source is not None and source.suffix.lower() == ".json":
            loaded = json.loads(source.read_text("utf-8-sig"))
            if isinstance(loaded, dict) and loaded.get("schema_version") == 1 and "objects" in loaded and "page" in loaded:
                scene_ir = loaded
        if scene_ir is not None:
            target, report = _compile_scene_ir(scene_ir, destination)
        else:
            with TemporaryDirectory(dir=destination.parent) as folder:
                config = source
                if source is None:
                    device = args["device"]
                    recipe = _device_recipe(device)
                    config = Path(folder) / "scene.json"
                    config.write_text(json.dumps(recipe), encoding="utf-8")
                    report["conceptual_template"] = device
                review = {"count": 0, "findings": []}
                target = run(config, Path(folder) / "deck" if single else destination, review=review)
                if review["count"]:
                    report.update(scene_review=review, review_required=True)
                if single:
                    os.link(target, destination)
                    target = destination
    elif route == "scene_compile" and args.get("method_flow"):
        from method_flow import build, parse
        request = manifest.metadata["request_text"]
        if frozen or args["method_flow"] != parse(request):
            raise ValueError("Inline workflow identity changed; bind the original request again")
        target = destination
        report = build(request, target)
    elif route == "scene_compile":
        # Explicit Scene IR JSON (schema_version 1, page, objects) -> editable
        # native PPTX, with the extended scientific adapters registered.
        if args.get("finite_molecule"):
            from molecular_file_request import bind,scene as molecule_scene
            src,data,r=bind(list(frozen),manifest.metadata["request_text"],frozen)
            if src!=source or r!=args["finite_molecule"] or (destination.suffix and destination.suffix.lower()!=".pptx"):
                raise ValueError("Finite molecule source binding changed, or destination is not a new PPTX/directory")
            loaded=molecule_scene(data,r)
        elif args.get("material_swatch"):
            from native_material_swatch import scene as swatch_scene, requested as request_swatch
            swatch=request_swatch(manifest.metadata["request_text"])
            if swatch!=args["material_swatch"] or frozen or (destination.suffix and destination.suffix.lower()!=".pptx"):
                raise ValueError("Standalone native swatch requires the declared material, no attachment, and a new PPTX/directory")
            loaded=swatch_scene(swatch)
        elif source.suffix.lower() == ".emf":
            from emf_native import source_numbered_scene, MAX_BYTES
            from svg_conversion_request import emf_conversion_requested
            if (not manifest or not emf_conversion_requested(manifest.metadata.get("request_text",""))
                    or len(frozen)!=1 or source.stat().st_size>MAX_BYTES
                    or (destination.suffix and destination.suffix.lower()!=".pptx")):
                raise ValueError("Supply one bounded EMF, an explicit editable-vector conversion, and a new PPTX or directory")
            loaded=source_numbered_scene(source.read_bytes())
            if loaded["metadata"]["emf"]["sha256"] != frozen[source]:
                raise ValueError("Original EMF differs from its frozen source")
        elif source.suffix.lower() == ".svg":
            from svg_import import import_svg, MAX_BYTES

            if source.stat().st_size > MAX_BYTES: raise ValueError("SVG source exceeds 1 MB limit")
            from svg_conversion_request import component_request, conversion_mode, verify_component_dashes
            text=manifest.metadata.get("request_text","") if manifest else ""
            component=component_request(text)
            if component is not None and (component.get("issue") or len(frozen)!=1 or len(manifest.metadata["sources"])!=1
                    or any(args.get(k) for k in ("operations","assemble","renderer","allow_host"))
                    or (destination.suffix and destination.suffix.lower()!=".pptx")):
                raise ValueError(component.get("issue") or "只转换一份 SVG 到新 PPTX 或新输出目录；不合并其他操作。")
            mode=conversion_mode(text)
            svg_source_bytes=source.read_bytes()
            if mode=="native-approximation" and (len(manifest.metadata["sources"])!=1 or
                    (destination.suffix and destination.suffix.lower()!=".pptx")):
                raise ValueError("Use one authored SVG and a new PPTX or extensionless directory for native gradient approximation")
            loaded = import_svg(svg_source_bytes,static_classes=mode=="strict" and len(manifest.metadata["sources"])==1 and len(frozen)==1,
                                affine_strokes="outline" if mode=="outline" else "strict",
                                gradient_mode="native-approximation" if mode=="native-approximation" else "strict")
            if loaded['metadata']['source_sha256'] != frozen[source]:
                raise ValueError('Supplied SVG differs from the frozen source')
            verify_component_dashes(component,loaded)
        elif args.get("authored_scene"):
            from authored_scene_input import read
            if destination.suffix and destination.suffix.lower()!=".pptx":
                raise ValueError("Supply a new .pptx file or a directory without a file extension")
            loaded, declaration = read(source,frozen[source])
            if declaration!=args["authored_scene"]:raise ValueError("The supplied scene binding changed")
        else:
            loaded = json.loads(source.read_text("utf-8-sig"))
        if not (isinstance(loaded, dict) and loaded.get("schema_version") == 1
                and "objects" in loaded and "page" in loaded):
            raise ValueError("scene_compile requires Scene IR JSON (schema_version 1 with page and objects)")
        svg_opacity_source=(svg_source_bytes if source is not None and source.suffix.lower()==".svg" and loaded.get("metadata",{}).get("svg_opacity") else None)
        if svg_opacity_source is not None and destination.suffix and destination.suffix.lower()!=".pptx":
            raise ValueError("Supply a new PPTX or extensionless directory for this native SVG conversion")
        target, report = _compile_scene_ir(loaded, destination, **({"authored_svg_source":svg_opacity_source} if svg_opacity_source is not None else {}), **({"portable_spheres":True} if args.get("portable_spheres") is True or (args.get("finite_molecule") or {}).get("atom_paint_requested") is True else {}),
                                           **({"report_emitted_types":True} if args.get("authored_scene") or args.get("material_swatch") else {}),
                                           **({"verify_molecular_file":True} if args.get("finite_molecule") else {}))
        if args.get("finite_molecule"):
            from molecular_file_request import BOUNDARY
            report["finite_molecule"]={**r,"display_camera":loaded["objects"][0]["geometry"]["camera"],"saved":report.pop("finite_molecule_saved"),"boundary":BOUNDARY}
        if args.get("authored_scene"):
            report["authored_native_export"]={"input_sha256":frozen[source],"emitted_scene_types":report.pop("emitted_scene_types"),
                                             "boundary":"Native shapes from the authored plan, not automatic image reconstruction or visual acceptance."}
        if args.get("material_swatch"):
            report["material_swatch"]={**swatch,"emitted_scene_types":report.pop("emitted_scene_types"),
                                      "boundary":"Illustrative native shapes; not measured microstructure or freely rotatable 3-D."}
        elif source.suffix.lower() == ".emf":
            report["emf_native"]={**loaded["metadata"]["emf"],
                "boundary":"Editable paths in paint-record order (emr-N), not live Origin data, molecular bonds, a 3-D model, or editable text from outlined glyphs."}
        elif source.suffix.lower() == ".svg":
            if loaded["metadata"]["gradient_policy"]["mode"]=="native-approximation":
                from svg_conversion_request import gradient_receipt
                report["source_gradient_approximation"]=gradient_receipt(loaded)
            report.update(source_svg_sha256=loaded["metadata"]["source_sha256"],
                          source_boundary="Editable authored vector geometry and text, not an inferred chemical structure")
            report.update({k:loaded["metadata"][k] for k in ("svg_opacity","svg_point_caps","svg_dashed_strokes","svg_static_classes","svg_intrinsic_viewport") if k in loaded["metadata"]})
            if "affine_stroke_outlines" in loaded["metadata"]:
                report["affine_stroke_outlines"] = loaded["metadata"]["affine_stroke_outlines"]
            if "compound_fills" in loaded["metadata"]:
                report["compound_fills"] = loaded["metadata"]["compound_fills"]
    elif route == "crystal_structure":
        from crystal_scene import build_scene, load_structure, options_from_request

        if source is None:
            raise ValueError("crystal_structure requires a CIF or POSCAR/VASP source file")
        structure = load_structure(source)
        request_text = (manifest.metadata.get("request_text") if manifest is not None else None) or ""
        options = options_from_request(request_text, structure=structure)
        contacts = None
        from periodic_display_contacts import coordinate_source, wants_contacts, request_policy, build_scene as contact_scene
        if coordinate_source(source):
            if wants_contacts(request_text):
                contacts=request_policy(request_text)
                if contacts is None:
                    raise ValueError("No distance policy or explicit connection table for the requested ball-and-stick model.")
                if frozen[source] != structure.source_sha256:
                    raise ValueError("Source coordinates changed after freezing.")
        if contacts:
            if destination.suffix and destination.suffix.lower() != ".pptx":
                raise ValueError("Fixed-view native contacts require a new .pptx file or an output directory without a file suffix, not a PNG/PDF/rendered model.")
            if set(options)-{"camera"}:
                raise ValueError("Contact mode supports one cell and an optional view; it does not silently discard supercells or planes.")
            scene, receipt=contact_scene(structure,contacts,camera=options.get("camera"))
        else:
            scene = build_scene(structure, destination_name="crystal", **options)
        target, report = _compile_scene_ir(scene, destination, **({"portable_spheres":True}
            if contacts and contacts.get("portable_display_atom_paint") is True else {}))
        if contacts: report["display_contacts"]=receipt
        if options.get("site_callouts"):
            count=scene.get("metadata",{}).get("callout_label_count",0)
            report["site_label_callouts"]={"status":"placed" if count else "no_site_label_collision",
                "affected_labels":count,"atom_positions_changed":False,"live_attachment":False}
        report["structure"] = {
            "source_name": structure.source_name,
            "source_format": structure.source_format,
            "source_sha256": structure.source_sha256,
            "site_count": len(structure.sites),
            "elements": sorted({site.element for site in structure.sites}),
            "symmetry": structure.symmetry[:120],
        }
        report["request_options"] = options
        if options.get("slices") or any(" @" in p["label"] for p in options.get("planes",())):
            report["miller_sections"]={"planes":[{"hkl":p["hkl"],"offset":p["offset"]} for p in options.get("planes",())],
                "slices":[{k:s[k] for k in ("hkl","lower","upper")} for s in options.get("slices",())],
                "source_sha256":structure.source_sha256,"meaning":"h dot fractional; inclusive slice marks, all sites retained; no physical cutaway or surface termination."}
    elif route == "scene_workflow":
        from scene_workflow import read_request_source, preview_only_request, run as run_scene_workflow

        request_text = (manifest.metadata.get("request_text") if manifest is not None else None) or ""
        loaded, plan, _, digest = read_request_source(source, request_text, frozen[source])
        decks = {k: source_path(k) for k in ("baseline_pptx", "edited_pptx") if args.get(k)}
        if plan is not None:
            result_path, report = run_scene_workflow(source, destination, spec_override=plan, expected_scene_sha256=digest, **decks)
        else:
            result_path, report = run_scene_workflow(source, destination, spec_override=loaded,
                                                     preview_only=preview_only_request(request_text), **decks)
        target = result_path
    elif route=="reference_figure_reconstruction" and (args.get("shared_chart_series_edit") or args.get("chart_source_refresh")):
        if args.get("chart_source_refresh"):
            from chart_source_refresh import requested,execute
            mode="chart_source_refresh"
        else:
            from shared_chart_series_edit import requested,execute
            mode="shared_chart_series_edit"
        from reference_anchor_move import output_path
        edit=requested(manifest.metadata["request_text"])
        if not edit or edit.get("issue") or edit!=args[mode] or args.get("allow_host") or args.get("operations"):
            raise ValueError("Unbound shared chart series edit or extra operation")
        report=execute(list(frozen),edit,frozen,destination,args["shared_series_binding"]);target=output_path(destination)/"figure.pptx"
    elif route=="reference_figure_reconstruction" and args.get("apparatus_move"):
        from apparatus_workflow import move_request, bind_move, publish
        edit = move_request(manifest.metadata.get("request_text",""))
        if not edit or edit != args["apparatus_move"] or len(frozen) != 1:
            raise ValueError("Unbound apparatus move")
        bound = bind_move(source,edit)
        if not bound:
            raise ValueError("No matching apparatus in the saved PPTX")
        report = publish(source,destination,frozen,edit=bound,mode="saved_move")
        target = destination if destination.suffix.lower()==".pptx" else destination/"figure.pptx"
    elif route=="reference_figure_reconstruction" and args.get("reference_anchor_move"):
        from reference_anchor_move import execute,requested,output_path
        edit=requested(manifest.metadata.get("request_text",""))
        if not edit or edit!=args["reference_anchor_move"]:raise ValueError("Unbound logical-anchor request")
        report=execute(list(frozen),edit,frozen,destination,expected_binding=args["anchor_receipt"])
        target=output_path(destination)/"figure.pptx"
    elif route == "reference_figure_reconstruction":
        from reference_reconstruction import build as build_reference

        config = source
        if args.get("reference_plan"):
            config = source_path("reference_plan")
            from reference_reconstruction import bound_reference_plan
            spec = bound_reference_plan(config,source,frozen[source],expected_plan_sha256=frozen[config],require_portable=args.get("require_portable_reference") is True)
        elif source.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            from figure_reconstruction import flat_objects
            spec = args.get("reference_spec") or flat_objects(source)
        else:
            spec = json.loads(source.read_text("utf-8-sig"))
        if not isinstance(spec, dict):
            raise ValueError("A reference reconstruction needs a reviewed JSON object plan")
        spec = dict(spec)
        if args.get("scheme_split_native"):
            if str(spec.get("delivery_mode", "Native")).lower() != "native" or spec.get("require_split") is False:
                raise ValueError("All editable scheme elements require split Native output, not a Hybrid or single-object substitute")
            spec["require_split"] = True
        request_text = (manifest.metadata.get("request_text") if manifest is not None else None) or ""
        from reference_group_contract import declared, bind_plan
        required_groups=declared(request_text)
        bind_plan(spec,required_groups)
        from reference_style import bind_enhancement_request
        bind_enhancement_request(spec.get('style_policy'),request_text)
        from reference_visible_disks import reject_known_full_disks
        reject_known_full_disks(spec,request_text)
        if "chart_figure" in spec:
            from reference_chart_figure import bind_chart_instructions
            from chart_source_columns import bind as bind_source_columns
            spec=bind_source_columns(bind_chart_instructions(spec,request_text),request_text)
        objects = spec.get("objects")
        # An explicitly requested single primitive is a valid native drawing;
        # retain the prior one-object contract without disabling an explicit
        # split-editability request or the multi-object/advanced workflow gate.
        if (isinstance(objects,list) and len(objects)==1 and isinstance(objects[0],dict)
                and objects[0].get("kind") in {"rect","ellipse","path","label"}
                and not any(spec.get(key) for key in ("relations","particle_fields","composition"))
                and not re.search(r"拆分|拆成|分拆|split.editable|separate objects", request_text, re.I)):
            spec.setdefault("require_split", False)
        if spec.get("visual_review") and args.get("allow_host") is not True:
            raise ValueError("PowerPoint visual review requires --allow-host")
        # The dedicated CLI defaults to native review on Windows; the unified
        # boundary must never start a host without explicit permission.
        if args.get("allow_host") is not True:
            spec.setdefault("visual_review", False)
        else:
            import sys
            spec.setdefault("visual_review", sys.platform == "win32")
        if "apparatus_map" in spec:
            from apparatus_workflow import publish
            if source.suffix.lower() not in {".png", ".jpg", ".jpeg"} or args.get("scheme_split_native"):
                raise ValueError("Use the exact raster and apparatus plan, not a standalone file or chemistry task")
            report = publish(source, destination, frozen, spec=spec,
                             mode="reviewed_map" if args.get("reference_plan") else "local_trace")
        else:
            report = build_reference(config, destination, spec_override=spec,
                                     **({"required_groups":required_groups} if required_groups else {}),
                                     **({"expected_plan_sha256":frozen[config]} if spec.get("portable_spheres") is True or "shared_opaque_depth" in spec else {}))
        target = destination / "figure.pptx"
    elif route == "path_text_edit":
        from path_text import build

        target = Path(args["destination"])
        report = build(source, target)
    elif route == "paper_visual_consistency":
        from semantic_palette import plan_semantic_palette

        destination = Path(args["destination"])
        spec = json.loads(source.read_text("utf-8-sig"))
        if "documents" in spec:
            from palette_apply import apply
            report = apply(source, destination)
            target = destination / "palette.json"
        else:
            result = plan_semantic_palette(spec)
            destination.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
            with destination.open("x", encoding="utf-8") as stream:
                stream.write(data)
            target = destination
            report = {"palette": result, "review_required": True}
    elif route == "native_cube_surface":
        from native_cube_surface import build
        options = None
        if args.get("volume_options"):
            options_path = source_path("volume_options")
            if options_path.suffix.lower() != ".json" or options_path.stat().st_size > 65536:
                raise ValueError("Volume options require a small JSON file bound to the Cube hash")
            options = json.loads(options_path.read_text("utf-8-sig"))
        target, report = build(source,destination,manifest.metadata.get("request_text",""),
                               expected_sha256=frozen[source],options=options)
    elif route == "rendered_3d_scene":
        from rendered_scientific_3d import render_scientific_3d_png

        destination = Path(args["destination"])
        spec = json.loads(source.read_text("utf-8-sig"))
        if isinstance(spec, list):
            spec = {"layers": spec}
        if destination.suffix.lower() != ".png" or not isinstance(spec, dict) or "output" in spec:
            raise ValueError("3-D rendering needs a scene and a new PNG")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=destination.parent) as tmp:
            candidate = Path(tmp) / "scene.png"
            report = render_scientific_3d_png(output=candidate, **spec)
            os.link(candidate, destination)
        report["path"] = str(destination)
        target = destination
    elif route == "paper_visual":
        from paper_visual import review as review_decks

        revised = source_path("revised")
        if source.suffix.lower() != ".pptx" or revised.suffix.lower() != ".pptx":
            raise ValueError("paper_visual compares two PowerPoint decks (.pptx)")
        native = bool((args.get("paper_visual") or {}).get("native"))
        if native and args.get("allow_host") is not True:
            raise ValueError("paper_visual native geometry probes open PowerPoint and Origin; pass allow_host=True")
        previous = (json.loads(source_path("previous").read_text("utf-8-sig"))
                    if args.get("previous") else None)
        report = review_decks([source, revised], native=native, previous=previous)
    elif route == "document_audit":
        from document_audit import audit as audit_documents

        report = audit_documents(json.loads(source.read_text("utf-8-sig")), root=source.parent)
    elif route == "manuscript_review":
        from quantity_ref_review import requested, run
        text = manifest.metadata["request_text"]
        if "manifest_pair" in args or requested(text) is not None:
            from workflow_engine import _digest
            if (set(frozen) != {source} or _digest(source) != frozen[source]
                    or set(args) != {"source", "manifest_pair"}):
                raise ValueError("Use exactly the bound read-only manifest and selected scope; no other operations")
            report = run(source, text, args["manifest_pair"])
            if _digest(source) != frozen[source]:
                raise ValueError("Manifest changed during review")
        else:
            from manuscript_review import evaluate
            previous = (json.loads(source_path("previous").read_text("utf-8-sig"))
                        if args.get("previous") else None)
            report = evaluate(json.loads(source.read_text("utf-8-sig")), root=source.parent, previous=previous)
    elif route == "origin_delivery":
        from origin_delivery import validate as validate_delivery

        if source.name not in {"figures.pptx", "index.json"}:
            raise ValueError("origin_delivery validates a built folder: pass its figures.pptx or index.json")
        report = validate_delivery(source.parent)
    elif route == "document_comparison":
        revised = source_path("revised")
        if source.suffix.lower() not in {".docx", ".pptx"} or source.suffix.lower() != revised.suffix.lower():
            raise ValueError("comparison needs two documents of the same type")
        if source.suffix.lower() == ".docx":
            from manuscript_objects import compare
        else:
            from presentation_compare import compare
        report = compare(source, revised)
        if source.suffix.lower() == ".docx" and (report["source_sha256"] != frozen[source]
                                                 or report["revised_sha256"] != frozen[revised]):
            raise ValueError("Word version source changed since the comparison inputs were frozen")
    elif route == "publication_pdf_review":
        from paper_pdf_review import review

        if args.get("word_pdf_figure") or args.get("word_placed_type"):
            from word_pdf_print import paths as pdf_word_paths
            if args.get("word_placed_type"):
                from word_placed_pdf_type import inspect as inspect_figure, parameters
                mode = "word_placed_type"
            else:
                from word_pdf_print import inspect as inspect_figure, parameters
                mode = "word_pdf_figure"
            pdf, word = pdf_word_paths(frozen)
            scope = parameters(manifest.metadata["request_text"])
            if (scope != args[mode] or not scope or scope.get("issue") or pdf != source
                    or word != source_path("word") or args.get("allow_host") or args.get("destination")):
                raise ValueError("Frozen print-review request, PDF or Word source differs")
            report = inspect_figure(pdf, word, scope, frozen)
        elif args.get("pdf_type_review") or args.get("pdf_image_review"):
            from route_support import pdf_source_threshold
            mode = "pdf_image_review" if args.get("pdf_image_review") else "pdf_type_review"
            metric = "min_ppi" if mode == "pdf_image_review" else "min_pt"
            stated = args[mode]
            if (pdf_source_threshold(manifest.metadata.get("request_text","")) != {mode:stated}
                    or metric not in stated or set(frozen)!={source}
                    or (mode == "pdf_image_review" and (args.get("destination") or args.get("allow_host")))):
                raise ValueError("Use one explicitly bound threshold and one final PDF")
            report=review(source,**{metric:stated[metric]})
            if report["source_sha256"]!=frozen[source] or frozen[source]!=args[mode.replace("_review","_binding")]["source_sha256"]:
                raise ValueError("The PDF source changed between inspection and measurement")
        else:
            report = review(source, word=source_path("word") if args.get("word") else None)
    elif route == "style_audit":
        from edit_native import read_inventory
        from figure_styles import template_inventory

        report = {"objects": read_inventory(source), "theme": template_inventory(source),
                  "scope": "PPTX inventory only, no consistency verdict"}
    else:
        raise MissingWorkflowAction(route)
    metadata = {"route": route, "report": report, "status": "inspected",
                "completion_claim": "structural_report_only"}
    if route == "xrd_peak_figure":
        metadata.update(bundle=True, review_required=True)
    if route in {"xanes_report","xrd_candidate_report"}:
        metadata.update(review_required=True, completion_claim="numerical_report_only")
    if route == "entity_provenance":
        metadata.update(review_required=True, completion_claim="entity_candidates_only")
    if assembled:
        metadata.update(bundle=True, host_started=report["host_started"])
    elif route in SAVED_ORIGIN:
        metadata.update(host_started=bool(args.get("needs_host")),review_required=True)
    elif route == "figure_source_inspection":
        metadata.update(host_started="graphs" in report, completion_claim="source_inventory_only")
    elif route == "reference_figure_reconstruction":
        metadata.update(bundle=target!=destination, host_started=False if (args.get("apparatus_move") or args.get("reference_anchor_move") or args.get("shared_chart_series_edit") or args.get("chart_source_refresh")) else bool(spec.get("visual_review")))
    elif route in {"chemdraw_revision", "origin_pie", "origin_lens", "origin_spectra", "origin_curve_style",
                   "figure_print", "powerpoint_motion", "origin_decks", "origin_batch", "iteration_preview"}:
        metadata.update(host_started=True, review_required=True)
    elif route == "manuscript_format" and (report.get("layout") or {}).get("toc_updated"):
        metadata.update(host_started=True, review_required=True)
    elif route not in _HOST_BUILDS:
        metadata["host_started"] = False
    elif target.suffix.lower() != ".opju":
        metadata["bundle"] = True
    if isinstance(report, dict) and (report.get("review") or report.get("pending") or
                                     report.get("findings") or report.get("review_required")):
        metadata["review_required"] = True
    if target is None:
        if route=="analysis_jobs_prepare" and "arithmetic_mean" in report:metadata["completion_claim"]="selected_arithmetic_mean_only"
        return {output_id: _value_artifact(output_id, metadata)}
    if not target.is_file() or not target.stat().st_size:
        raise ValueError("expected nonempty candidate file was not produced")
    metadata.update(output=str(target.resolve()), status="executed_native",
                    completion_claim="candidate_written_review_pending")
    if assembled:
        metadata.update(status="assembled", review_required=True)
    elif route in _ORGANIC | _HOST_BUILDS | {"graphical_abstract"} or (
        route == "reference_figure_reconstruction" and report.get("delivery_mode") != "Native"
    ):
        metadata.update(status="candidate_written")
    if route == "origin_author_style":
        metadata.update(status="candidate_written", completion_claim="style_json_only_not_applied")
    if route in {"word_figure_sync","origin_peer_style"}:
        stage = report["stage"]
        metadata.update(bundle=stage=="review", host_started=stage!="candidate", review_required=True,
                        completion_claim={"review":"visual_review_packet_only","candidate":"word_candidate_layout_unverified",
                                          "peer_ppt":"embedded_style_candidate_review_pending",
                                          "style_candidate":"styled_opju_not_placed_in_deck"}[stage])
    if route == "word_xanes_briefing":
        metadata.update(bundle=True, review_required=True, host_started=report["powerpoint_validation"]!="not_run")
    if route == "manuscript_format" and args.get("joint_journal"):
        metadata.update(bundle=True, review_required=True, host_started=False)
    if route == "paper_visual_consistency":
        if target == destination:
            metadata.update(status="proposed", completion_claim="palette_proposal_only")
        else:
            metadata.update(bundle=True, review_required=True)
    if route == "rendered_3d_scene" and not assembled:
        metadata.update(status="rendered", completion_claim="raster_only")
    if route == "image_placement":
        metadata.update(status="placed", completion_claim="picture_placement_only")
    if route == "powerpoint_motion":
        # A single new deck with transplanted native motion timelines, not a bundle.
        metadata.update(bundle=False, review_required=True,
                        completion_claim="candidate_written_review_pending")
    if route == "analysis_jobs_prepare":
        metadata.update(bundle=True, status="prepared", host_started=False, review_required=True,
                        completion_claim="numerical_results_and_plot_inputs_only")
        if report.get("delivery")=="vamas_native_trace":metadata.update(status="candidate_written",completion_claim="original_axis_native_chart_and_source_mapping")
        if report.get("delivery")=="signed_current_time_charge":metadata.update(status="candidate_written",completion_claim="signed_charge_csv_and_native_chart")
        if report.get("delivery")=="offset_csv_only":metadata.update(bundle=False,completion_claim="offset_table_only")
        if "arithmetic_mean" in report:metadata.update(bundle=False,completion_claim="selected_arithmetic_mean_only")
        if "athena_stored" in args:metadata.update(bundle=True,completion_claim="selected_stored_arrays_only")
        if "group_summaries" in report:metadata.update(bundle=False,status="candidate_written",completion_claim="grouped_chart_and_table_candidate")
    if route == "figure_print":
        metadata.update(bundle=True, review_required=True)
    if route == "template_style":
        # learn/apply/check never start a host; reuse-master drives PowerPoint.
        metadata.update(host_started=mode == "reuse-master", review_required=True)
    if route == "origin_decks" and mode == "review":
        # A read-back report of the embedded panels, not a deliverable bundle.
        metadata.update(bundle=False, review_required=True)
    if route in {"origin_batch", "iteration_preview", "scene_workflow"}:
        metadata.update(bundle=True, review_required=True)
    if route == "figure_contract":
        metadata.update(review_required=True, completion_claim="contract_frozen_review_pending")
    if route == "scene_workflow":
        metadata.update(host_started=False,
                        completion_claim="scene_workflow_round_complete_review_pending")
    if scale_only:
        # micrograph_scale writes one new PPTX (or only inspects without a spec).
        metadata.update(bundle=False, review_required=True)
    if route in {"field_panels", "microscopy"} and not assembled and not scale_only:
        metadata.update(bundle=True, status="prepared", completion_claim="panel_preparation_only")
    if args.get("raw_micrograph") or "velox_image" in args:
        metadata.update(bundle=True,status="assembled",completion_claim="source_bound_hybrid_micrograph_review_pending",review_required=True)
    return {output_id: Artifact(output_id, path=str(target.resolve()), metadata=metadata)}


def _is_origin_analysis(source):
    """True for an analysis jobs JSON (``jobs`` list, no ``figures`` request)."""
    if source is None or Path(source).suffix.lower() != ".json":
        return False
    try:
        data = json.loads(Path(source).read_text("utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and "jobs" in data and "figures" not in data


def _rename_stage(stage, destination, *, attempts=60, delay=0.25):
    """Rename a finished stage folder; Origin may hold a file handle briefly."""
    for attempt in range(attempts):
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        try:
            stage.rename(destination)
            return
        except PermissionError:
            if attempt + 1 == attempts:
                raise
            time.sleep(delay)


def _origin_analysis_build(source, destination, analyze, build):
    """analyze(jobs) -> derived request.json -> Origin build, as one bundle.

    The derived tables (``analysis/``: analysis.json, request.json and the
    derived CSVs) stay inside the delivered folder so index.json's relative
    ``source_base`` ("analysis") keeps resolving after the stage is renamed.
    """
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if destination.suffix.lower() == ".opju":
        raise ValueError("Origin analysis produces a bundle directory, not an OPJU file")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp)
        derived = root / "derived"
        analyze(source, derived)
        stage = root / "figures"
        build(derived / "request.json", stage)
        if not (stage / "figures.pptx").is_file() or not (stage / "figures.pptx").stat().st_size:
            raise RuntimeError("Origin build did not produce figures.pptx")
        analysis = json.loads((derived / "analysis.json").read_text("utf-8-sig"))
        # Keep the derived tables in the delivered folder and point index.json at
        # them, so the relative source_base stays valid after the stage rename.
        index = stage / "index.json"
        data = json.loads(index.read_text("utf-8-sig"))
        data["source_base"] = "analysis"
        index.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        derived.rename(stage / "analysis")
        _rename_stage(stage, destination)
    report = {"edit_writeback": "not tested", "visual_validation": "not_run",
              "analysis": analysis, "derived": "analysis", "jobs": sorted(analysis)}
    return destination / "figures.pptx", report


def _origin_build(source, destination, *, group_panel=None, required_group=None, polarization_binding=None, style_receipt=None):
    """Keep a failed desktop build out of the requested output path."""
    from origin_figures import build

    explicit = {"group_panel": group_panel} if group_panel is not None else {}
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if polarization_binding is not None:explicit["polarization_binding"]=polarization_binding
    if required_group is not None:
        from hashlib import sha256
        explicit["preserve_group_sheet"] = True
        if destination.suffix or group_panel is None or sha256(source.read_bytes()).hexdigest()!=required_group["source_sha256"]:
            raise ValueError("Supply the original unchanged source and a new directory for the grouped Origin OLE bundle")
    if destination.suffix.lower() == ".opju":
        result = build(source, destination, **explicit)
        if style_receipt is not None and isinstance(result, dict) and "point_storage" in result:
            style_receipt["point_storage"] = result["point_storage"]
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "figures"
        try:
            build(source, stage, **explicit)
        except ModuleNotFoundError as exc:
            if required_group is not None and exc.name in {"originpro","win32api","win32event","win32process","win32com","pythoncom"}:
                raise RuntimeError("Creating and reopening editable Origin OLE requires Windows OriginPro and PowerPoint; no fallback image") from exc
            raise
        index = stage / "index.json"
        data = json.loads(index.read_text("utf-8-sig"))
        if required_group is not None:
            from origin_figures import recover
            verify=Path(tmp)/"readback"
            recover(stage,verify,required_group=required_group)
            actual=json.loads((verify/"verification.json").read_text("utf-8-sig"))["1/panel1"]
            table=required_group["table"]
            if (actual.get("equal") is not True or actual.get("compared")!=table["rows"]*len(table["columns"])
                    or (actual.get("group") or {}).get("source_series")!=table["columns"][1:]
                    or (actual.get("group") or {}).get("source_worksheet")!=table.get("sheet")
                    or "colors" in group_panel and (actual.get("group") or {}).get("colors")!=group_panel["colors"]
                    or sha256(source.read_bytes()).hexdigest()!=required_group["source_sha256"]):
                raise ValueError("Embedded Origin group did not pass source, data and legend readback")
            data["embedded_group_check"]=actual
        data["source_base"] = (os.path.relpath(source.parent, destination)
                               if source.drive == destination.drive else str(source.parent))
        index.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if not (stage / "figures.pptx").is_file() or not (stage / "figures.pptx").stat().st_size:
            raise RuntimeError("Origin build did not produce figures.pptx")
        _rename_stage(stage, destination)
    return destination / "figures.pptx"


def _load_plan(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("workflow plan must be a JSON object")
    return data


def load_registry_module(registry: ActionRegistry, source: str | Path) -> ActionRegistry:
    """Load an explicit registration module and call its ``register`` hook."""
    if not isinstance(registry, ActionRegistry):
        raise TypeError("registry must be an ActionRegistry")
    if isinstance(source, Path) or (isinstance(source, str) and Path(source).is_file()):
        path = Path(source).expanduser().resolve(strict=True)
        spec = importlib.util.spec_from_file_location(f"scientific_workflow_actions_{path.stem}", path)
        if spec is None or spec.loader is None:
            raise ValueError(f"cannot load action module: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    else:
        module = importlib.import_module(str(source))
    hook = getattr(module, "register", None)
    if not callable(hook):
        raise ValueError("action module must expose register(registry)")
    result = hook(registry)
    return result if isinstance(result, ActionRegistry) else registry


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--actions-module", help="explicit module or .py file exposing register(registry)")
    parser.add_argument("--non-strict", action="store_true", help="record missing actions as failed nodes")
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args(argv)
    plan = _load_plan(args.plan)
    registry = ActionRegistry()
    if args.actions_module:
        registry = load_registry_module(registry, args.actions_module)
    if args.execute:
        result = registry.execute(
            plan,
            strict=not args.non_strict,
            retry_failed=args.retry_failed,
        )
    else:
        result = registry.inspect_plan(plan)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.execute and result["status"] != "succeeded":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
