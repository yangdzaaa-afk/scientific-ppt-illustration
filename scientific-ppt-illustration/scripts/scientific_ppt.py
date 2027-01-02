# SPDX-License-Identifier: MIT
"""Discover scientific figure tools or execute a supported, parameterized task."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from cli_runtime import configure_utf8_output
from reference_observations import inspection_scope
from route_support import figure_review, new_schematic, unquoted_text as _unquoted_text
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


_THEN = re.compile(r"[,，;；。]?\s*(?:然后|随后|接着|再把|[,，;；]\s*再|and then)\s*", re.I)
_PARALLEL = re.compile(r"[,，;；。]\s*(?:同时|并且|另行)\s*")
_PARALLEL_COMMAND = re.compile(r"^(?:请|再)?\s*(?:检查|核对|核查|审查|修改|设置|绘制|生成|导出|输出|格式化|分析|绘出|更新|制作|创建|将|把|给|统一修改)")
_SCOPED_EDITS = ("optical_liquid_edit", "native_arrow_edit", "native_label_edit", "native_group_move",
                 "native_shape_fill", "portable_sphere_edit", "saved_panel_order","native_grouping","native_layer_order","native_mesh_edge","native_chart_line")
_PPTX_PRINT_PRODUCERS = {"scene_compile", "crystal_structure", "template_style", "figure_reflow",
                         "localized_style_edit", "figure_local_revision", "powerpoint_motion",
                         "scientific_text_formatting", "microscopy"}


def _split_unquoted(request, pattern):
    parts, start = [], 0
    for match in pattern.finditer(_unquoted_text(request)):
        parts.append(request[start:match.start()].strip())
        start = match.end()
    parts.append(request[start:].strip())
    return parts


def _print_intent(request):
    stated = _unquoted_text(request)
    return bool(re.search(r"导出|输出|export", stated, re.I)
                and re.search(r"pdf|png|tiff?|位图", stated, re.I)
                and not re.search(r"(?:不要|不用|不再|禁止|别)\s*(?:再)?(?:导出|输出)", stated))


def _chain_parts(request):
    """Preserve literal text and distinguish an extra deliverable from print options."""
    sequential = _split_unquoted(request, _THEN)
    result = []
    for part in sequential:
        parallel = _split_unquoted(part, _PARALLEL)
        result.append(parallel[0])
        for following in parallel[1:]:
            if (_print_intent(following) or (_PARALLEL_COMMAND.match(following)
                    and route(following)["route"] != "scientific_ppt_illustration")):
                result.append(following)
            else:
                # A layout option such as “同时保留 2 mm 白边” is not a separate workflow.
                result[-1] += "，同时" + following
    return result


def _drawing_intent(routed, request):
    # Only source-free planning: preserve references, specialized executors and edit limits.
    # A partial "fringes" match isn't enough to turn a ray diagram into a micrograph.
    optical = (routed["route"] == "microscopy"
               and re.search(r"光路|干涉|衍射|光栅|偏振|相干光|双缝", request)
               and not re.search(r"显微|晶格条纹|电镜|标尺|比例尺|放大区域|标定|micrograph|scale bar|TEM图", request, re.I))
    if (not (optical or routed["route"] in {"scientific_ppt_illustration", "reference_figure_reconstruction",
                                "research_talk", "localized_style_edit", "crystal_structure"})
            or not new_schematic(request)
            or re.search(r"参考|原图|截图|复刻|还原|附件|按照|照着|重[建绘画]|已有|现有|修改|换色|编辑原|"
                         r"演讲稿|汇报稿|整套|多页|一套|(?:\d+|[两三四五六七八九十])页|报告大纲|导出|只读|"
                         r"SMILES|ChemDraw|Origin|CIF|POSCAR|Excel|\.png|\.jpg|\.svg|\.pptx?", request, re.I)):
        return routed
    result = route("编译场景")
    result.update(query=request, constraints=routed.get("constraints", []), source_context="new_schematic",
                  matched_triggers=["new_schematic"], matches=[],
                  documents=["references/scientific-design.md", "references/scene-compiler.md"])
    result["support"].update(missing_inputs=["Agent 核实依据后编排场景；不要求用户提供参考图或编写 JSON。"],
                             required_inputs=["Agent 编排的场景", "新输出路径"])
    return result


def _stage_route(request, *, secondary=False):
    if not request:
        return "scientific_ppt_illustration"
    if secondary and _print_intent(request):
        return "figure_print"
    result = route(request)
    return (_drawing_intent(result, request) if secondary else result)["route"]


def _print_chain(parts, stages):
    """A bounded two-step producer -> print chain. Other actions need binding."""
    if (len(parts) == 2 and all(parts) and stages[0] in _PPTX_PRINT_PRODUCERS
            and stages[1] == "figure_print" and _print_intent(parts[1])):
        return parts[0], parts[1]
    return None


def _workflow_plan(request: str, routed: dict, sources=(), entity_labels=(), entity_aliases=None, print_request=None) -> dict:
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
    last_node = node_id
    if print_request:
        last_node = "route_2_figure_print"
        nodes.append({
            "id": last_node, "action": "route:figure_print", "depends_on": [node_id],
            "inputs": ["result_1"], "outputs": ["result_2"],
            "metadata": {"route": "figure_print", "request": print_request},
        })
    nodes.append({
        "id": "delivery_gate",
        "action": "delivery_gate",
        "depends_on": [last_node],
        "inputs": ["entity_resolution", "result_1"] + (["result_2"] if print_request else []),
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
    state = active.execute(plan, strict=strict, retry_failed=retry_failed)
    if plan.get("figure_review"):
        state["figure_review"] = plan["figure_review"]
    return state


def _authored_svg_request(request):
    from svg_conversion_request import conversion_mode
    return conversion_mode(request) is not None


def _group_pigment_request(text):
    if '组' in text and ('主色' in text or '配色' in text):
        from group_pigment import requested
        return requested(text)
    return None


def _saved_edits(text,group=None):
    """Parse the complete producer clause once, without opening a file or choosing a target."""
    from coordination_group_move import requested as coordination
    from named_group_move import requested_move
    from named_shape_fill import requested_fill
    from named_arrow_edit import requested_edit as arrow
    from named_label_edit import requested_edit as label
    from optical_liquid_edit import requested_edit as liquid
    from saved_panel_order import requested as order
    from sphere_portable import request_edit as sphere
    return {k:v for k,v in (("panel",order(text)), ("group",group or coordination(text) or requested_move(text)),
                            ("fill",requested_fill(text)), ("arrow",arrow(text)), ("label",label(text)),
                            ("liquid",liquid(text)), ("sphere",sphere(text))) if v}


def _quoted_figure_instruction(text):
    """A language task with quoted/reported drawing instructions, not quoted figure labels."""
    meta=re.compile(r'翻译|解释|评价|评估|复述|转述|引用|点评|\b(?:translate|explain|evaluate|assess|paraphrase|restate|quote)\b',re.I)
    build=re.compile(r'重绘|重画|重建|复刻|复原|还原|绘制|生成|制作|\b(?:reconstruct|recreate|redraw|rebuild|draw|create|generate|make)\b',re.I)
    # Inline/fenced Markdown is literal too, including an unfinished quote.
    code=re.sub(r'(?P<tick>`+)[\s\S]*?(?:(?P=tick)(?!`)|$)',lambda m:'\x00'*len(m[0]),text)
    masked=_unquoted_text(code)
    first=masked.find('\x00')
    # An unquoted colon after a language task may introduce its operand too.
    # For quoted operands test only their content: an outer redraw after a
    # quoted label is not a quoted instruction.
    if first>=0:
        outer=masked.replace('\x00',' ')
        marks=list(re.finditer('\x00+',masked))
        spans=[text[m.start():m.end()] for m in marks]
        head=re.split(r'[:：]',text[:first],maxsplit=1)
        if len(head)==2 and meta.search(head[0]) and build.search(head[1]):
            # The colon introduced an instruction; its own quoted label
            # does not end the scope of "translate/explain this instruction".
            spans.append(text[len(head[0])+1:])
        # Same-delimiter nesting can be ambiguous. When the outer text
        # itself names an instruction, the entire quoted extent is data.
        if len(marks)>1 and re.search(r'指令|命令|\b(?:instruction|prompt|command)\b',outer,re.I):
            spans.append(text[marks[0].start():marks[-1].end()])
    else:
        head=re.split(r'[:：]',text,maxsplit=1)
        if len(head)!=2:
            head=re.split(r'指令|命令|\b(?:instruction|command|prompt)\b',text,maxsplit=1,flags=re.I)
        if len(head)!=2:return False
        outer,body=head;spans=[body]
    artifact=r'图|幻灯|可编辑|\b(?:pptx?|powerpoint|slides?|image|figure|diagram)\b'
    if first<0:return bool(meta.search(outer) and any(re.search(artifact,x,re.I) for x in spans))
    # Consult the same figure router as the entry point when an idiom is
    # not a literal build verb; don't add a fresh synonym every time.
    operands=[x.strip("\x00 \t\r\n“”‘’「」『』\"'`") for x in spans if re.search(artifact,x,re.I)]
    if not outer.strip(' \t\r\n，,。.;；:：!?！？'):return True
    if not any(build.search(x) or route(x)['route']=='reference_figure_reconstruction' for x in operands):
        return bool(operands and meta.search(outer) and not build.search(outer))
    # Multiple quoted spans can be nesting, examples or revisions. Do not
    # grant an exception; in particular never discard the text between them.
    if len(marks)!=1:return True
    before,after=text[:first],text[marks[-1].end():]
    # A quoted caption can itself sound like an imperative. Remove its
    # *entire literal slot* only if it ends the request after a full instruction.
    if not after.strip(' 。.;；'):
        before=re.sub(r'[。，,.;；]\s*(?:the caption is|标签为|标题为|图注为)\s*$', '',before,flags=re.I)
    order=(before+' '+after).strip(' \t\r\n，,。.;；:：')
    figure=r'(?:这[张幅份])?(?:参考图|原图|附图|图)'
    verb=r'(?:重建|重绘|复刻|复原)'
    direct=(r'(?:请)?(?:现在|直接)?(?:按(?:照)?(?:已核对的|已审定的)?(?:计划|方案|指令)执行|'
            r'执行(?:这(?:条|项)|该)?(?:指令|计划|方案)|'
            r'(?:(?:按(?:照)?|根据)'+figure+r'(?:原样|忠实)?'+verb+'|'+verb+figure+r')'
            r'(?:(?:为|成|一[张页])?原生可编辑的?\s*PPTX?|(?:为|成|一[张页])?可编辑(?:的|原生)?\s*PPTX?)?)|'
            r'(?:please\s+)?(?:(?:execute|carry out|follow) (?:the |this |that )(?:reviewed )?(?:instruction|plan)|'
            r'(?:redraw|rebuild|reconstruct) (?:the |this |that )(?:reference |attached )?(?:figure|image)'
            r'(?: as (?:an? )?(?:editable |native )?(?:slide|PPTX?))?)')
    # Full scope, not a verb prefix. Unaccounted-for qualifications may turn
    # even a complete-looking first sentence into an example or an open choice.
    return re.fullmatch(direct,order,re.I) is None


def _discover(request: str, *, limit: int = 8, sources=None,
                 entity_labels=None, entity_aliases=None) -> dict:
    if not isinstance(request, str) or not request.strip():
        raise ValueError("request must be nonempty text")
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be positive")
    source_paths = _normalise_sources(sources)
    # Do not dispatch or bind a reviewed drawing plan from the operand of a
    # translation/explanation. It is text, not permission. Keep the original
    # wording for the receipt; no source file is needed to explain this hold.
    quoted_request=None
    source_types=[p.suffix.lower() for p in source_paths]
    if (len(source_types) in (1,2) and sum(t in {'.png','.jpg','.jpeg'} for t in source_types)==1
            and source_types.count('.json')==len(source_types)-1 and _quoted_figure_instruction(request)):
        quoted_request,request,source_paths=request,'仅讨论所引文字',[]
    repeated_attachments=isinstance(sources,(list,tuple)) and len(sources)!=len(source_paths)
    from named_mesh_edge import requested as requested_mesh_edge
    mesh_edge=requested_mesh_edge(request)
    if mesh_edge and repeated_attachments:mesh_edge={"issue":"Attach one saved PPTX exactly once"}
    if len(source_paths) == 1 and "半高交点" in request:
        # File names are context only when bound to the single supplied spectrum.
        from route_support import xanes_report_parameters
        source = source_paths[0]
        if source.suffix.casefold() in (".csv", ".tsv"):
            for prefix in (str(source), source.name):
                matched = re.match(r"^\s*" + re.escape(prefix) + r"\s*是\s*", request)
                if matched and xanes_report_parameters(request[matched.end():]):
                    request = request[matched.end():]
                    break
    from journal_local_typography import candidate as local_journal_candidate
    local_journal = local_journal_candidate(request, source_paths)
    from journal_document_roles import lint_text
    raw_lint = lint_hint = None
    semantic = lint_text(request)
    typed_pair = (any(f.suffix.lower() == ".docx" for f in source_paths)
                  and (semantic != request or (any(f.suffix.lower() == ".json" for f in source_paths)
                       and re.search(r"正文|主文|主稿|main", semantic, re.I)
                       and re.search(r"补充|(?<![a-z])SI(?![a-z])|supplement", semantic, re.I)))
                  and re.search(r"检查|核查|核对|审查|\bcheck\b", semantic, re.I))
    if not local_journal and semantic.strip() and (semantic != request or typed_pair):
        candidate = route(semantic)
        if typed_pair and candidate["route"] == "scientific_ppt_illustration":
            # A DOCX can supply the Word type, never the task or a different set of rules.
            hinted = route("Word " + semantic)
            if hinted["route"] == "manuscript_lint" and {"main","si"} <= set(hinted["parameters"].get("documents", ())):
                lint_hint = candidate = dict(hinted, query=semantic, source_context="attached_joint_word_rules")
        if candidate["route"] == "manuscript_lint":
            lint_hint = candidate
            if semantic != request:
                raw_lint, request = request, semantic  # full authorization remains in frozen manifest
    labels = [str(item).strip() for item in (entity_labels or []) if str(item).strip()]
    if entity_aliases is not None and not isinstance(entity_aliases, dict):
        raise ValueError("entity_aliases must be an object mapping IDs to aliases")
    from word_xanes_report import candidate as joint_report_candidate
    # The compound action validates every clause as one bound request; avoid
    # splitting its independent read-only inputs from their authorized output.
    from peer_sync_request import route_for as peer_stage
    from molecular_file_request import candidate as molecule_candidate
    from method_flow import requested as method_flow_requested
    from named_native_grouping import requested as requested_grouping
    from quantity_ref_review import requested as manifest_pair_request
    # Only this bounded manifest review owns these two read-only clauses.
    manifest_pair = (manifest_pair_request(request) if not source_paths or any(
        p.suffix.lower() == ".json" for p in source_paths) else None)
    if manifest_pair is not None and repeated_attachments:
        manifest_pair = {"issue": "请只提供一次已绑定的稿件审查清单。"}
    from vtk_profile_request import requested as vtk_profile_intent
    vtk_profile = vtk_profile_intent(request)
    from named_layer_order import requested as requested_layer_order
    layer_order=requested_layer_order(request)
    if layer_order and repeated_attachments:layer_order={"issue":"Attach the saved PPTX exactly once"}
    from named_script_digit import requested as requested_digit
    digit_edit=requested_digit(request)
    native_grouping=requested_grouping(request)
    # Recognize only an explicitly scoped raster/review pair, before a Chinese
    # "然后" can be split from the predecessor it names.
    reference_versions = None
    if (not repeated_attachments and len(source_paths) in (1, 2)
            and source_paths[0].suffix.lower() in {".png", ".jpg", ".jpeg"}
            and (len(source_paths) == 1 or source_paths[1].suffix.lower() == ".json")):
        from reference_version_chain import intent, pair_intent
        reference_versions = intent(request) or pair_intent(request,source_paths[0].name)
    from named_group_move import requested_vector
    vector = requested_vector(request) if any(p.suffix.lower()=='.pptx' for p in source_paths) else None
    if vector and (len(source_paths)!=1 or repeated_attachments):
        vector={'issue':'Supply the one saved PPTX exactly once for this group translation'}
    pigment = _group_pigment_request(request)
    parts = [request] if pigment or vector or reference_versions or vtk_profile is not None or manifest_pair is not None or native_grouping or layer_order or digit_edit or local_journal or method_flow_requested(request) or molecule_candidate(request) or joint_report_candidate(request) or peer_stage(request) else _chain_parts(request)
    one_deck = len(source_paths)==1 and source_paths[0].suffix.lower()==".pptx"
    has_print_tail = one_deck and any(re.search(r"导出|输出|另存|\b(?:export|print)\b",_unquoted_text(t),re.I)
                                      for t in parts[1:])
    if mesh_edge:parts,has_print_tail=[request],False
    edits = _saved_edits(parts[0] if has_print_tail else request,group=vector) if one_deck else {}
    # Route the actual scoped edit, not a generic text-only route inferred from
    # the print suffix. Never let a caller's old operations file replace it.
    whole, tail = request, parts[1:] if has_print_tail and edits else []
    if tail:
        request, parts = parts[0], parts[:1]
    from saved_figure_print import binding as saved_print_binding
    saved_print=(saved_print_binding(request,source_paths[0]) if len(parts)==1 and len(source_paths)==1
                 and source_paths[0].suffix.lower()==".pptx" else None)
    new_route=None
    if manifest_pair is not None:
        routed = route("稿件联合审查")
        routed.update(query=request, source_context="declared_quantity_and_field_review")
        stages, chain = [routed["route"]], None
    elif local_journal:
        from journal_local_typography import CANON
        routed = route(CANON)
        routed.update(query=request, source_context="local_typography_journal_candidate")
        stages, chain = [routed["route"]], None
    elif saved_print is not None:
        # The attachment supplies only the missing deck type, not the print specification.
        # Reuse the registered host route; replace its discovery-example parameters entirely.
        stages=["figure_print"];chain=None
        routed=route("把 PPT 整页导出")
        routed.update(query=request,source_context="attached_saved_figure",parameters={})
        if "options" in saved_print:routed["parameters"]["print"]=saved_print["options"]
        routed["support"].update(required_inputs=["当前 PPTX、新输出目录、明确允许 Windows 桌面 PowerPoint"],
                                 missing_inputs=([saved_print["issue"]] if saved_print.get("issue") else [])+
                                                ["new output directory","--allow-host (Windows desktop PowerPoint)"])
    elif parts == [request]:
        routed = lint_hint or route(request)
        if routed["route"] in {"chemdraw_revision","reference_figure_reconstruction","scientific_ppt_illustration"} and len(source_paths)==1 and source_paths[0].suffix.lower()==".json":
            from organic_event_request import new_route_binding
            new_route=new_route_binding(request,source_paths)
            if new_route is not None:
                if repeated_attachments:new_route={"issue":"Attach the one declared route recipe only once"}
                routed=route("画一条有机合成路线")
                routed.update(query=request,source_context="declared_new_organic_route",required_mode="hybrid")
                routed["support"].update(required_inputs=["one declared molecular route recipe", "new .pptx destination"],
                    missing_inputs=[new_route["issue"]] if new_route.get("issue") else [],
                    produces=["ChemDraw molecular objects with previews; PowerPoint arrows and labels"],
                    host_boundary="Local CDX/package readback; actual ChemDraw desktop activation is not verified.")
        stages, chain = [routed['route']], None
    else:
        stages = [_stage_route(part, secondary=i > 0) for i, part in enumerate(parts)]
        chain = _print_chain(parts, stages)
        routed = route(chain[0] if chain else request)
    if not source_paths and not chain and len(parts) == 1:
        routed = _drawing_intent(routed, request)
    pending_chain = None
    if not chain and len(parts) >= 2 and all(parts):
        # The generic discovery route often covers a bare “导出 PDF”; classify
        # explicit secondary output requests above before assessing composition.
        unbound_scene_stage = False
        if stages[0] == routed["route"] == "scene_workflow":
            # A scene's own “then save baseline” is not a second tool chosen
            # by a weak catalogue match on “save”. Keep genuine extra jobs.
            from scene_workflow import bound_control_stages
            controls = bound_control_stages(source_paths[0] if source_paths else None, parts)
            stages = ["scene_workflow" if i in controls else stage for i, stage in enumerate(stages)]
            # An unrecognized extra deliverable must not be explained away as
            # a weak generic match after resolving the scene control.
            unbound_scene_stage = bool(controls) and any(stage != "scene_workflow" for stage in stages)
        concrete = set(stages) - {"scientific_ppt_illustration"}
        has_export = "figure_print" in stages[1:]
        journal_candidate = (stages[0] == routed["route"] == "manuscript_format"
                             and routed.get("parameters", {}).get("journal")
                             and {"main","si"} <= set(routed["parameters"].get("documents", ())))
        if journal_candidate:
            from route_support import bound_journal_review_tail
            unbound_composition = not bound_journal_review_tail(parts, stages, routed)
        else:
            unbound_composition = (len(concrete) > 1 and routed["route"] not in
                                   {"paper_linked_revision", "word_document_revision"})
        if has_export or unbound_scene_stage or unbound_composition:
            pending_chain = [{"request": p, "route": r} for p, r in zip(parts, stages)]
            routed = route(parts[0])
    field_refresh_issue = None
    if (not chain and not pending_chain and source_paths
            and (all(p.suffix.lower()==".docx" for p in source_paths) or
                 (routed["route"] == "manuscript_lint" and any(p.suffix.lower()==".docx" for p in source_paths)
                  and all(p.suffix.lower() in {".docx", ".json"} for p in source_paths)))
            and (routed["route"] in {"manuscript_lint", "word_document_revision", "scientific_ppt_illustration",
                                     "paper_linked_revision"} or (routed["route"] == "manuscript_format"
                                     and routed.get("parameters", {}).get("journal")))):
        from caption_bindings import requested_field_refresh, journal_field_refresh
        terms = _unquoted_text(request)
        refresh = (journal_field_refresh(terms) if routed["route"] in {"manuscript_format", "manuscript_lint"}
                   else requested_field_refresh(terms))
        if refresh:
            field_refresh_issue = ("请求包含实际刷新 Word 原生域，不能用只读报告或普通文字替换代替。"
                                   "请先在每份 DOCX 核对本地目标书签；刷新不会纠正错绑，也不跨文件绑定。"
                                   "现有 manuscript_objects.py refresh INPUT NEW.docx 是单文档 Windows Word "
                                   "刷新工具，不是仅改指定图号的补丁。本入口未刷新域或写出新稿。")
            if routed["route"] != "manuscript_format":
                routed = route("更新 Word 原生题注和交叉引用")
            routed.update(query=request, source_context="explicit_word_field_refresh")
            routed["support"].update(missing_inputs=[field_refresh_issue], host_boundary=field_refresh_issue)
        elif (routed["route"] == "scientific_ppt_illustration"
              and re.fullmatch(r"(?:请)?(?:只读|仅|只)(?:核查|核对|检查)[^，,。；;]{0,90}(?<![a-z0-9_])(?:page)?ref\s*域(?:缓存|书签)?"
                               r"(?:[，,；;]\s*(?:不修改|不写入|不刷新)(?:任何)?(?:文件|文档|原稿|域))?[。.]?", _unquoted_text(request), re.I)):
            routed = route("只读核查 Word 正文和 SI 的交叉引用")
            routed.update(query=request, source_context="explicit_saved_ref_inspection")

    # A pure vector-conversion request has an authoritative drawing source. Do
    # not route an authored reaction SVG to SMILES inference or raster tracing.
    single_svg = len(source_paths)==1 and source_paths[0].suffix.lower()==".svg" and not pending_chain and not chain
    svg_issue=None
    if single_svg:
        from svg_conversion_request import component_request
        component=component_request(request)
        svg_issue=(component or {}).get("issue")
        if component is not None and repeated_attachments:
            svg_issue="请只提供一次原始 SVG，避免把多份或重复输入当成同一幅图。"
    # A request naming the SVG as its source is not a bitmap-reconstruction job.
    # Preserve the old generic-reference paths when the request doesn't name SVG.
    names_svg="svg" in request.casefold()
    authorized_svg=(not chain and not pending_chain and (single_svg or names_svg)
                    and _authored_svg_request(request))
    if authorized_svg and names_svg and (not single_svg or repeated_attachments):
        svg_issue="原样转换需要一份明确的源 SVG；请仅附一次，不用位图或其他参考文件替代。"
    if svg_issue or (single_svg and authorized_svg):
        routed=route("编译 Scene IR")
        routed.update(query=request,source_context=("provided_vector_svg" if single_svg and not repeated_attachments
                                                     else "expected_one_vector_svg"))
    elif len(source_paths)==1 and source_paths[0].suffix.lower()==".emf" and not chain and not pending_chain:
        from svg_conversion_request import emf_conversion_requested
        if emf_conversion_requested(request):
            routed=route("编译 Scene IR")
            routed.update(query=request,source_context="provided_native_emf",documents=["references/emf-native.md"])
    if not chain and not pending_chain and any(p.suffix.lower() in (".mol",".xyz",".sdf") for p in source_paths) and molecule_candidate(request):
        routed=route("编译 Scene IR")
        routed.update(query=request,source_context="provided_finite_molecule",matched_triggers=["finite_molecule_file"],
                      documents=["references/ball-stick-scene.md"])
    # For a complete front-field request, a single attached DOCX can supply the
    # implicit document type (e.g. "只提取摘要与关键词"). No style or edit is inferred.
    if not chain and not pending_chain and len(source_paths) == 1 and source_paths[0].suffix.lower() == ".docx":
        from manuscript_semantics import requested_front_fields
        if requested_front_fields(request) and routed["route"] != "manuscript_semantics":
            routed = route("只读提取 Word 的摘要和关键词")
            routed.update(query=request, source_context="attached_readonly_docx")
    params = routed.get("parameters", {})
    joint_intent = (routed["route"] == "manuscript_format"
                    and params.get("journal")
                    and {"main", "si"} <= set(params.get("documents", ()))
                    and "lint_manuscript" in params.get("operations", ()))
    # An unsupported following route must not erase the two distinct Word
    # deliverables already requested in the joint journal workflow.
    if joint_intent and pending_chain:
        pending_chain.insert(1, {"request": pending_chain[0]["request"], "route": "manuscript_lint"})
    joint_journal = bool(joint_intent and not pending_chain)
    if (routed["route"] == "figure_source_inspection" and len(source_paths) == 2
            and not re.search(r"只读|只看|看看|检查|核对|核查|不要|不改|不修改|禁止|无需|别改|inspect|read.only", request, re.I)
            and source_paths[0].suffix.lower() == ".opju" and source_paths[1].suffix.lower() == ".json"
            and set(routed["matched_triggers"]) & {"plot_fill", "plot_style", "peak_labels"}):
        routed = route("执行谱图修改")
    contact_policy = None
    reference_inspection = None
    source_role_issue = svg_issue or (new_route or {}).get("issue") or field_refresh_issue or (saved_print.get("issue") if saved_print else None)
    if quoted_request:
        source_role_issue = ("所引内容是待翻译或讨论的指令，不是执行授权；没有生成文件。"
                             "如需制图，请在引文之外另行明确要求。 / Quoted instructions are text, not a drawing request.")
    bode=None
    if (not chain and not pending_chain and not source_role_issue and len(source_paths)==1 and source_paths[0].suffix.lower()=='.json'
            and ('bode' in request.lower() or '波特' in request)):
        from origin_bode_source import request as bode_request,bind as bode_bind
        if bode_request(request):
            # Reuse the generic native curve action, not a CV/EIS-fitting example.
            routed=route("Origin 曲线")
            routed.update(query=request,source_context="reviewed_bode_magnitude",matched_triggers=["reviewed_bode_magnitude"],
                          documents=["references/origin-curves.md"])
            try:
                if repeated_attachments:raise ValueError("Attach the one Bode configuration once")
                table_path,bode=bode_bind(source_paths[0])
                source_paths.append(table_path)
            except (OSError,ValueError,TypeError,KeyError) as exc:source_role_issue=str(exc)
    if (not chain and not pending_chain and not source_role_issue and source_paths and
            routed["route"] in {"scientific_ppt_illustration","scientific_data_plot","origin_curve_analysis"} and
            re.search(r"Origin|OPJU",request,re.I)):
        from instrument_origin import matches as instrument_input
        if any(p.suffix.lower()==".bin" for p in source_paths):
            from chi_lsv_text import matches as chi_text
            if (re.search(r"(?<![A-Za-z])CHI(?:[0-9]{1,4}[A-Za-z]?)?(?![A-Za-z])|CH Instruments|辰华",request,re.I)
                    or any(chi_text(p) for p in source_paths)):
                source_role_issue="未解码或配对 CHI BIN。请在原厂软件从指定原件 Convert to Text，提供带方法、列名单位的 TXT/CSV；同名不可证明同源。"
                routed["support"].update(missing_inputs=[source_role_issue])
        # A reviewed figures file declares its instrument attachment; file order is not a column mapping.
        if len(source_paths)==2 and source_paths[0].suffix.lower() in {".idf",".cor"} and source_paths[1].suffix.lower()==".json" and instrument_input(source_paths[1]):
            source_paths=source_paths[::-1]
        if instrument_input(source_paths[0]):
            if repeated_attachments:source_role_issue="Attach each instrument input and mapping exactly once"
            if routed["route"]=="scientific_ppt_illustration" and re.search(r"绘|画|作图|\b(?:plot|draw)\b",request,re.I):
                routed=route("用 Origin 绘制 CV 极化曲线");routed.update(query=request,source_context="instrument_measurement_plot")
    if (routed["route"]=="origin_batch" and source_paths and any(p.suffix.lower() in {".csv",".tsv",".txt",".xlsx"} for p in source_paths)
            and re.search(r"(?:不要|不得|禁止|(?<!分)别|不)\s*(?:使用|用|打开|启动|调用)\s*Origin(?:Pro)?(?![a-z])",_unquoted_text(request),re.I)):
        source_role_issue="原请求明确不使用 Origin；不能用批量建工程替代被禁止的原生建图操作。"
    raster_types = {".png", ".jpg", ".jpeg"}
    has_raster = any(p.suffix.lower() in raster_types for p in source_paths)
    reference_scope = None
    if repeated_attachments and routed["route"]=="manuscript_format" and ("行号" in request or "逐行编号" in request):
        source_role_issue="Attach each manuscript/profile once to bind the line-numbering scope"
    if reference_versions and not chain and not pending_chain and not source_role_issue:
        pending_chain, reference_scope = reference_versions
        routed = route("按这张参考图原样重建可编辑 PPT")
        routed.update(query=request,source_context="explicit_reference_version_chain")
    rejected_lint_sources=False
    # Reject a known contrary or explicitly excluded manuscript before the
    # workflow freezes inputs. Never hash/inspect a second DOCX to infer its role.
    if routed["route"]=="manuscript_lint":
        from journal_document_roles import lint_roles, bind_lint_single
        single=lint_roles(raw_lint or request)
        if single in {"main","si","conflict"}:
            try:
                if repeated_attachments:raise ValueError("请只附一次所选稿件；不把重复文件当作独立来源。")
                bind_lint_single(raw_lint or request,single,source_paths)
            except ValueError as err:
                source_role_issue=source_role_issue or str(err)
                rejected_lint_sources=bool(source_paths)
                source_paths=[]
    from periodic_display_contacts import coordinate_source, wants_contacts
    has_structure = any(coordinate_source(p) for p in source_paths)
    if (not chain and not pending_chain and has_raster and any(p.suffix.lower()==".docx" for p in source_paths)
            and all(p.suffix.lower() in raster_types|{".docx"} for p in source_paths)
            and "scoped_word_figure_image" not in routed.get("matched_triggers", ())):
        from word_figure_image import intent as word_image_intent
        if word_image_intent(request, doc_context=True):
            # A Word+raster edit; two manuscripts additionally require proven file roles.
            routed=route("把 Word 图1换成这张新图")
            routed.update(query=request,source_context="word_figure_raster_pair")

    if repeated_attachments and "scoped_word_text_revision" in routed.get("matched_triggers",()):
        from word_literal_revision import intent as literal_intent
        if (literal_intent(request) or {}).get("preserve_document"):
            source_role_issue="请各附一次主文和 SI；重复附件不能证明各自身份。"
    if repeated_attachments and "scoped_word_figure_image" in routed.get("matched_triggers",()):
        source_role_issue="重复提供的源不能声明两个文稿角色或多个独立供图；请只提供每份所需附件一次。"

    if repeated_attachments and routed["route"] == "document_comparison" and any(p.suffix.lower() == ".docx" for p in source_paths):
        source_role_issue = "请分别提供一份旧稿和一份新稿，不要多次附上同一路径。"

    if repeated_attachments and routed["route"] == "manuscript_lint":
        source_role_issue = "联合检查需要两份不同的来源文件，不能将重复的同一路径当作不同的文稿或规范。"

    # A CIF/POSCAR is a coordinate source, not a reconstruction JSON.
    # Lattice edges are not chemical bonds. Never call atom markers and
    # cell outlines a completed ball-and-stick model.
    if (not pending_chain and len(source_paths)==1 and
            has_structure and (source_paths[0].suffix.lower() not in {".cif",".mcif"} or wants_contacts(request))
            and routed["route"] in {"reference_figure_reconstruction","crystal_structure","rendered_3d_scene","scientific_ppt_illustration"}
            and re.search(r"原生|native|可编辑",request,re.I)
            and re.search(r"晶胞|原子点阵|球棍|ball.and.stick",request,re.I)
            and not re.search(r"参考图|截图|图片|不要画|仅检查|只检查|只读|仅导出|不生成",request)):
        if routed["route"] != "crystal_structure":
            routed=route("根据晶体结构绘制原生晶胞")
            routed["query"]=request
    if (not pending_chain and routed["route"] == "crystal_structure" and len(source_paths) == 1 and
            has_structure):
        if wants_contacts(request):
            from periodic_display_contacts import _HELP,request_policy
            try:
                contact_policy = request_policy(request)
                if not contact_policy:
                    source_role_issue=("CIF/POSCAR coordinates alone are not a bond list. "+_HELP)
            except ValueError as error:
                source_role_issue=str(error)
    if (routed["route"]=="reference_figure_reconstruction" and not pending_chain and len(source_paths)==2
            and source_paths[0].suffix.lower() in (".csv",".tsv",".xlsx")
            and source_paths[1].suffix.lower() in (".png",".jpg",".jpeg")):
        source_paths=[source_paths[1],source_paths[0]]  # data is not a reviewed reference JSON regardless of attachment order
    if (not pending_chain and has_raster and has_structure
            and routed["route"] in {"crystal_structure", "reference_figure_reconstruction"}):
        # Never silently ignore the reference image, infer coordinates from it,
        # or consume CIF bytes as a reviewed image plan (regardless of order).
        source_role_issue = ("CIF/POSCAR supplies crystal coordinates; the image is a visual reference. "
                             "A bound dual-source reconstruction is not supported. Build from the structure "
                             "alone then compare to the image, or use the image plus a reviewed Scene IR plan.")
    if (not pending_chain and has_raster and any(p.suffix.lower() == ".pptx" for p in source_paths)
            and routed["route"] in {"localized_style_edit", "figure_local_revision", "organic_mechanism",
                                    "organic_synthesis_route", "reference_figure_reconstruction", "chemdraw_revision"}):
        # Neither positional order makes a saved deck a reviewed image plan, or
        # a raster an editable deck/patch. Do not silently discard either one.
        source_role_issue = ("The PPTX is an existing editable deck; the PNG/JPEG is a visual reference. "
                             "For a local revision use the deck with scoped object edits reviewed against the image. "
                             "For a separate rebuild use the image with its source-bound reviewed plan. "
                             "No combined image-to-deck edit is bound; neither file was changed.")
    if (not pending_chain and not source_role_issue and source_paths and source_paths[0].suffix.lower() in raster_types
            and "scoped_word_figure_image" not in routed.get("matched_triggers", ())):
        # A raster attachment tells us the role when the text-only route
        # mistook a depicted crystal for a coordinate file. "Don't infer
        # coordinates" and "don't redraw" negate different operations.
        q = _unquoted_text(request)
        clauses = [x.strip() for x in re.split(r"[，,。;；]|(?:但是?|而)(?=不|别|勿)", q) if x.strip()]
        negative = r"(?:不要|无需|不需要|禁止|不必|不用|别|勿|不)"
        draw = r"(?:重绘|复原|复刻|重画|重建|重构|还原|绘制|画|做|制作|绘出|draw|reconstruct|recreate)"
        ref = r"(?:参考(?:图|这张图)|这[张个幅]图|图[中里]|附件|附图|reference(?: image)?|attached image)"
        positive = [x for x in clauses if not re.match(negative, x, re.I)]
        style_veto = re.compile(negative+r".{0,8}(?:加|引入|使用|改成|做成).{0,8}(?:立体|3d|渐变|光泽|高光|纹理|阴影|特效)",re.I)
        # “不要推断未画出的内部结构” forbids inference, not the separate
        # explicit redraw. Do not promote a noun, quoted example or this
        # negative clause alone into permission to build.
        rebuild_verb=r'(?:重绘|重画|重建|重构|复刻|复原)'
        redraw_directive=(r'^(?:请)?(?:(?:按(?:照)?|根据|依据)(?:这张|这幅|所附)?(?:参考图|原图|附图)'
                          r'(?:原样|整体|完整|忠实)?'+rebuild_verb+r'|(?:完整|整体)'+rebuild_verb+r'当前可见)')
        affirmed=any(re.search(redraw_directive,x) for x in positive)
        hidden_noun=(r'(?:内部(?:结构|几何|部件|轮廓)?|背面(?:结构|几何|轮廓)?|'
                     r'(?:隐藏|被遮挡|不可见)的?(?:结构|几何|部件|轮廓|表面)|结构|几何|部件|轮廓|厚度)')
        inference_clause=(r'(?:请)?'+negative+r'(?:推断|猜测|推测|臆测|反推)(?:(?:原图|参考图)[中上里]?|图[中上里])?'
                          r'(?:没有|未|没)(?:画出|绘出|绘制|描绘)的'+hidden_noun+
                          r'(?:(?:、|和|或|及)'+hidden_noun+r'){0,7}')
        # A mixed-language veto or cancellation remains outside this exception.
        bounded=(affirmed and re.search(r'原生|可编辑|PPTX?|PowerPoint',q,re.I) and not re.search(
            r"\b(?:no|not|never|without|avoid|skip|don['’]t)\b|取消(?:重建|重绘)|没(?:有)?要求(?:重建|重绘)|"
            r'是否|能否|可否|如果|假设|怎么|如何|[?？吗]|(?:仅|只)(?:放原图|插入|粘贴|保留原图)',q,re.I))
        from polarization_voltage import excludes_processing,scan_plot_context
        measured_redraw = bounded and scan_plot_context(q)
        consent_to_draw = not any(re.search(negative+r".{0,12}"+draw,x,re.I) and
                                  not (bounded and re.fullmatch(inference_clause,x)) and
                                  not (measured_redraw and excludes_processing(x)) and
                                  (not style_veto.search(x) or re.search(negative+r"\s*(?:重绘|重画|重建|复原|复刻)",x))
                                  for x in clauses)
        no_ppt = any(re.search(negative+r"\s*(?:再)?(?:生成|创建|输出|制作)\s*(?:新的?|任何|原生)?\s*(?:PPTX?|PowerPoint)",x,re.I)
                     for x in clauses)
        consent_to_draw = consent_to_draw and not no_ppt
        explicit_ref_draw = any(re.search(ref, x, re.I) and re.search(draw, x, re.I) for x in positive)
        placement = any(re.search(r"(?:插入|放到|放进|放入|置入|粘贴).{0,12}(?:图片|原图|PPT)|仅放原图|只放原图", x, re.I) for x in positive)
        inspect_only = any(re.search(r"只(?:做)?(?:检查|看|分析|核对)|仅(?:检查|核对|分析)|inspect only|read.only", x, re.I) for x in clauses)
        explicit_coords = any(re.search(r"(?:准确|精确|真实).{0,6}(?:原子坐标|晶格参数)|(?:恢复|还原|反推|提取|推断|导出|列出|给出).{0,6}原子坐标|(?:recover|infer).{0,10}coordinates|(?:从|依据|读取|使用)\s*(?:CIF|POSCAR|CONTCAR)", x, re.I) for x in positive)
        route_id = routed["route"]
        raster_routes = {"scientific_ppt_illustration", "rendered_3d_scene",
                         "crystal_structure", "reference_figure_reconstruction"}
        # An explicit positive redraw plus a negative inference clause can
        # incorrectly look like a local style edit to the text-only router.
        negated_coordinates = any(re.match(negative, x, re.I) and re.search(r"原子坐标|晶格参数|coordinates", x, re.I) for x in clauses)
        # "Redraw this reference, don't add 3D effects" is a complete
        # reconstruction with a style constraint, not a patch to a saved deck.
        # Require an affirmative rebuild verb + reference in one clause, not
        # a noun containing 画 (画布) or a request to recolor one object.
        preserve_redraw = (any(re.search(ref,x,re.I) and
                               re.search(r"复原|复刻|重绘|重画|重建|重构|还原|重新(?:绘制|画)|(?:照着?|按|用|根据).{0,9}(?:参考图|这张图|附件).{0,5}(?:画一[张幅]|绘制|画出)|reconstruct|recreate|redraw",x,re.I)
                               for x in positive) and
                           any(style_veto.search(x)
                               or re.search(r"(?:保留|保持|沿用).{0,8}(?:原|参考).{0,6}(?:风格|样式|配色|字体|线宽)",x,re.I)
                               for x in clauses))
        # “可在 PPT 里改” describes the *output*, not a request to patch an
        # existing deck. Only override these text-only routes for a depicted
        # subject and an affirmative redraw. A coordinate/grid/table or a
        # separately requested chemical model must retain its own contract.
        visual_sources = (len(source_paths) == 1 or
                          (len(source_paths) == 2 and source_paths[1].suffix.lower() == ".json"))
        # "复刻这张扫描电镜的装置图" refers to the attached picture even when
        # the depicted subject separates 这张 from 图. Do not promote every
        # mention of an apparatus or label into a reconstruction request.
        redraw_verb = r"(?:重绘|重画|复原|复刻|重建|重构|还原)"
        typed_picture = r"这[张幅](?:[\u3400-\u9fffA-Za-z0-9 /-]{0,18}?)(?:装置图|剖面图|结构图|原理图|示意图|流程图|机理图)"
        # A topical basis "按附件里的参考图，" and its whole-page action
        # can be separated by a comma. Do not bridge sentences, negations,
        # color-only references or local-object commands.
        topic_redraw = visual_sources and re.search(
            r"(?:^|[。；;！？!?])\s*(?:请\s*)?(?:按(?:照)?|根据|参照|照着)\s*"
            r"(?:(?:附件(?:中|里)?的?|所附的?|这[张幅]|该)[\w /-]{0,20}?)?(?:参考图|附图|原图|截图)\s*[，,：:]\s*"
            r"(?:请\s*)?(?:原样|忠实|完整地)?(?:复刻|重绘|重建|重画|复原)\s*(?:一[页张幅]|整[页张幅])"
            r"(?P<output>(?=[^，,。；;！？!?]{0,45}(?:可编辑|原生))[^，,。；;！？!?]{0,55}(?:PPTX?|PowerPoint)(?![A-Za-z0-9_]))", q, re.I)
        if topic_redraw and (re.search(r"局部|某个|单个|已有|现有|既有|已经存在|不可编辑|无[需须]可编辑",topic_redraw['output'])
                             or re.search(r"(?:只|仅)(?:做|作|进行)?局部(?:修正|修改|编辑|改动)",q)):
            topic_redraw=None
        from reference_group_contract import names_raster_as_original
        named_group_source = (visual_sources and not chain and
                              names_raster_as_original(request,source_paths[0].name))
        if named_group_source:
            native_grouping=None  # creating reference groups, not regrouping an existing PPTX
        explicit_ref_draw = explicit_ref_draw or bool(topic_redraw) or bool(named_group_source)
        depicted_redraw = visual_sources and (bool(topic_redraw) or bool(named_group_source) or any(
            re.search(r"按原图\s*(?:复刻|重绘|重建)(?:成|为)\s*(?:原生|可编辑)(?:的|可编辑|原生|\s)*(?:PPTX?|PowerPoint)", x, re.I)
            or (re.search(ref, x, re.I) and re.search(r"重绘|重画|复原|复刻|重建|重构|重新(?:绘制|画)|(?:画|绘制|做)成|redraw|recreate|reconstruct", x, re.I))
            # "还原" also means a local undo: require a whole reference as the
            # direct object and an explicitly native/editable PPT as its result.
            or re.search(r"(?:把|将)\s*(?:这|那)[张幅][\w /-]{0,24}?参考图\s*(?:原样|忠实|整体)?\s*"
                         r"还原(?:成|为)\s*(?:可编辑|原生)(?:的|可编辑|原生|\s)*(?:PPTX?|PowerPoint)\s*$", x, re.I)
            or re.search(redraw_verb+r"\s*"+typed_picture, x)
            or re.search(r"(?:把|将)\s*"+typed_picture+r"\s*(?:原样|忠实|整体)?\s*"+redraw_verb,x)
            for x in positive))
        # PNG + reviewed dimensions/colour is still a whole rebuild, not an edit of a missing PPTX.
        if visual_sources and not depicted_redraw and route_id=="localized_style_edit":
            from scene_oblique_tube import request_guide
            model=request_guide(q)
            if model and model["parameter_model_requested"]:
                depicted_redraw=any(re.search(redraw_verb+r"|reconstruct|recreate|redraw",x,re.I) for x in positive)
        model_requested = any(re.search(
            r"SMILES|ChemDraw|\bCDX(?:ML)?\b|(?:补全|推断|推测|反推|猜测|猜出).{0,12}(?:机理|中间体|分子(?:结构|身份)|键级|立体化学)"
            r"|(?:修改|改变|更改|替换).{0,5}(?:化学键|键级|取代基|立体化学)", x, re.I)
            for x in positive)
        device_preset = route_id == "experimental_device_scene" and any(
            re.search(r"(?:套用|使用|采用|改用|换成|改成|按照|按)(?:已有|内置|默认)?(?:装置)?(?:模板|预设)",x)
            for x in positive)
        candidate = (route_id in raster_routes or
                     (route_id == "localized_style_edit" and explicit_ref_draw and
                      (negated_coordinates or preserve_redraw)) or
                     (depicted_redraw and not device_preset and route_id in {
                         "localized_style_edit", "organic_mechanism", "organic_synthesis_route", "experimental_device_scene"}))
        local_only = any(re.search(r"(?:只|仅)\s*(?:修改|改动|调整|改|把.{0,16}改)|(?:单独|局部)(?:重绘|重画|重建)|(?:其[他余]|其余部分)不改|不(?:要)?改其[他余]", x) for x in clauses)
        local_only = local_only or any(re.search(redraw_verb+r"\s*"+typed_picture+
            r"(?:中|里|上|内)的(?:单个|一个|一条|局部|标签|标注|光路)",x) for x in positive)
        # For a whole-figure improvement the agent must read the evidence:
        # merely tracing the same flat shapes is not an improvement. Do not
        # grant a change of finish or override an explicit local/read-only job.
        redesign = (visual_sources and route_id in {"scientific_ppt_illustration", "reference_figure_reconstruction", "localized_style_edit"}
                    and re.fullmatch(r"(?:请)?(?:帮我)?(?:把|将)?(?:这[张幅](?:科研|示意|机理|结构)?图)?"
                                     r"(?:美化|优化)(?:一下|下)?(?:这[张幅](?:科研|示意|机理|结构)?图)?[。！!]?",
                                     re.sub(r"\s+", "", q)))
        if redesign:
            routed = route("按参考图重建可编辑 PPT")
            routed.update(query=request, source_context="figure_design_review",
                          documents=["references/scientific-design.md","references/figure-reconstruction.md"])
        elif ((candidate or (visual_sources and route_id=="experimental_device_scene")) and placement
                and (not consent_to_draw or not explicit_ref_draw) and not inspect_only and not no_ppt):
            routed = route("只插入图片")
            routed["query"] = request
        elif depicted_redraw and model_requested and (candidate or route_id == "chemdraw_revision"):
            source_role_issue = ("Native drawing paths are not editable chemical structures. Use verified author "
                                 "SMILES/CDX, atom/bond identities and electron-flow anchors for the organic "
                                 "mechanism/synthesis workflow. Do not infer missing identities from this raster.")
        elif candidate and local_only:
            source_role_issue = "A localized edit was requested; supply editable objects or a bounded local edit. No full reconstruction."
            # A later editability example is not authority to execute either stage.
            # For a mixed brief, explain the existing two-source roles without guessing an edit.
            if (any(re.search(redraw_verb, x) for x in positive) and
                    re.search(r"(?:保存|完成|做好|做完|画好|重绘|重建)(?:之|以)?后[，,、\s]*(?:希望|需要|想)?(?:能|可)", q)):
                source_role_issue += (" 如现在要按原图重建、只是希望日后能改，请分两步："
                                      "先单独用“按这张参考图原样重建可编辑 PPT”附原图，审阅可见对象计划；"
                                      "保存后再用新 PPTX 的页码和对象名做局部修改。本次未写文件。")
        elif candidate and (inspect_only or not consent_to_draw):
            source_role_issue = "原图未改，未生成 PPT。如需重建图中可见部分，请标明要编辑的对象及需要保留的遮挡关系（如有）。 / No PPT was created. To reconstruct the visible content, identify the editable objects and any occlusion boundaries."
        elif candidate and explicit_coords:
            source_role_issue = "Crystal coordinates require an explicit CIF/POSCAR, not a reference raster."
        elif candidate and (explicit_ref_draw or re.search(
                r"复原|复刻|重绘|重画|重建|照着?这张图|按这张图|可编辑.{0,4}ppt|native.{0,4}ppt", q, re.I)):
            if len(source_paths) == 1 or (len(source_paths) == 2 and source_paths[1].suffix.lower() == ".json"):
                saved_constraints = routed.get("constraints", [])
                # Appending words would still trigger the intentional
                # text-only crystal priority. Keep the actual user request.
                routed = route("按参考图重建可编辑 PPT")
                routed["query"] = request
                routed["constraints"] = saved_constraints
                routed["source_context"] = "raster_reference"
        if routed["route"] == "crystal_structure" and not source_role_issue:
            source_role_issue = "The supplied raster is not a CIF/POSCAR; no crystal coordinates will be inferred."
        if routed["route"] == "experimental_device_scene" and not source_role_issue:
            source_role_issue = ("An attached raster is not an apparatus scene configuration. For a redraw, "
                                 "bind the image to a reviewed reference plan; for a preset, use the device "
                                 "request or its explicit JSON, not the PNG/JPEG as configuration.")
        if chain and routed["route"] == "reference_figure_reconstruction":
            # After source-aware disambiguation the producer is a reviewed
            # bundle, not the single-deck local patch required by _print_chain.
            pending_chain = [{"request": chain[0], "route": routed["route"]},
                             {"request": chain[1], "route": "figure_print"}]
            chain = None
        if routed["route"] == "reference_figure_reconstruction" and not source_role_issue and not pending_chain:
            from reference_reconstruction import reconstruction_handoff
            reference_inspection = reconstruction_handoff(source_paths[0], request)
            if redesign:
                reference_inspection["design_review"] = (
                    "先从原图读出最可能被误解的一处关系，对照证据选择保留或澄清。"
                    "若已准确就保留；由 Agent 完成必要的改图方案，并从导出稿复读，不要求用户填表。")
    # A supplied data/edge table is not a raster reference. Do not invent an XY
    # mapping, manuscript sentence or a layout for a feedback cycle.
    from tabular_slide import intent as tabular_intent
    from bruker_pdata import explicit as exact_nmr
    exact_pdata=exact_nmr(request,source_paths)
    tabular = (tabular_intent(request,source_paths) if not chain and not pending_chain and not source_role_issue
               and (exact_pdata or routed["route"] in {"reference_figure_reconstruction","scientific_ppt_illustration",
                                       "scientific_data_plot","native_scene","scene_compile","figure_reflow"}) else None)
    if routed["route"]=="figure_reflow" and tabular!="edges" and not exact_pdata:tabular=None
    from native_source_panels import intent as pair_intent
    if not chain and not pending_chain and not source_role_issue and pair_intent(request,source_paths):
        tabular="independent_native_instrument_pair"
    if tabular:
        if repeated_attachments:source_role_issue="Attach each distinct source exactly once"
        routed=route("编译 Scene IR" if tabular=="edges" else "原生场景")
        routed.update(query=request,source_context="tabular_"+tabular,
                      primary="scripts/scene_compiler.py" if tabular=="edges" else "scripts/tabular_slide.py",
                      documents=["references/tabular-native-slide.md"])
    from reference_anchor_move import requested as requested_anchor_move
    anchor_edit=requested_anchor_move(request) if not chain and not pending_chain else None
    if anchor_edit:
        # This explicit existing-bundle action has its own source validator.
        # An ordinary local revision with a raster still follows the old guard.
        routed=route("按参考图重建可编辑 PPT")
        routed.update(query=request,source_context="saved_reference_anchor_move")
        source_role_issue=None;reference_inspection=None
    from shared_chart_series_edit import requested as requested_series_edit
    chart_edit=requested_series_edit(request) if not chain and not pending_chain else None
    from chart_source_refresh import requested as requested_chart_refresh
    refresh_edit=requested_chart_refresh(request) if not chain and not pending_chain else None
    if refresh_edit and repeated_attachments:refresh_edit={"issue":"Attach each of the four distinct chart sources exactly once"}
    if chart_edit or refresh_edit:
        routed=route("按参考图重建可编辑 PPT")
        routed.update(query=request,source_context="saved_chart_source_refresh" if refresh_edit else "saved_shared_chart_series_edit")
        source_role_issue=None;reference_inspection=None
    local_series=None
    if any(p.suffix.lower()=='.pptx' for p in source_paths) and not (chain or pending_chain or chart_edit or refresh_edit or edits or mesh_edge or native_grouping or layer_order) and ('曲线' in request or '系列' in request or '线条颜色' in request or '图线' in request):
        from saved_chart_line import requested as local_chart_request
        local_series=local_chart_request(request)
        if local_series and repeated_attachments:local_series={'issue':'Attach the saved chart PPTX exactly once.'}
    if local_series:
        routed=route('局部样式修改');routed.update(query=request,source_context='saved_single_chart_line')
    if mesh_edge:
        routed=route('局部样式修改');routed.update(query=request,source_context='saved_visible_mesh_edge')
        source_role_issue=None;reference_inspection=None
    if native_grouping or layer_order:
        routed=route('局部样式修改');routed.update(query=request,source_context='named_saved_layer_order' if layer_order else 'named_saved_native_grouping')
        source_role_issue=None;reference_inspection=None
    from saved_panel_order import requested as requested_panel_order
    panel_order=(edits.get("panel") if one_deck else requested_panel_order(request)) if not chain and not pending_chain else None
    if panel_order:
        routed=route("已有论文图面板重排，调整阅读顺序");routed.update(query=request,source_context="saved_mixed_panel_order")
        if len(source_paths)!=1 or source_paths[0].suffix.lower()!='.pptx':
            source_role_issue='Supply exactly one existing native PPTX for rigid panel ordering; multiple donors are not an existing page.'
    from native_panel_grid import request_grid,requested_edit
    native_grid=request_grid(request,source_paths) if not pending_chain else None
    panel_edit=(requested_edit(request) if not pending_chain and len(source_paths)==1
                and source_paths[0].suffix.lower()=='.pptx' else None)
    if native_grid or panel_edit:
        routed=route("图文摘要" if native_grid else "局部样式修改")
        routed['query']=request
        routed['source_context']='native_panel_grid' if native_grid else 'scoped_panel_edit'
    saved_scope=(not chain and not pending_chain and len(source_paths)==1 and source_paths[0].suffix.lower()=='.pptx')
    liquid_edit=edits.get('liquid') if saved_scope else None
    arrow_edit=edits.get('arrow') if saved_scope else None
    from coordination_group_move import requested as requested_coordination_move
    group_move = vector or (edits.get("group") if saved_scope else requested_coordination_move(request)
                  if not chain and not pending_chain else None)
    coordination_move = group_move if group_move and group_move.get("coordination") else None
    if coordination_move and (coordination_move.get("issue") or not saved_scope):
        source_role_issue = (coordination_move.get("issue") or
                             "请提供一份已经保存的原生配位 PPTX；不从 JSON、截图或多份稿件重建或猜选。")
    shape_fill=edits.get('fill') if saved_scope else None
    if not one_deck and not chain and not pending_chain:
        from named_gradient_stop import requested as requested_stop
        from scoped_shape_fill import requested as scoped_fill,ONE_FILE
        shape_fill=scoped_fill(request) or requested_stop(request)
        if shape_fill:source_role_issue=(ONE_FILE if 'within_group' in shape_fill else
            "只附一份已保存的原生 PPTX，再指定页码、形状和渐变色标；不从多份稿件、参考图或源计划猜选。")
    if not one_deck and not chain and not pending_chain and any(f.suffix.lower()=='.pptx' for f in source_paths):
        from named_shape_fill import requested_preserved_fill,PRESERVE_HELP
        if keep:=requested_preserved_fill(request):shape_fill=keep;source_role_issue=PRESERVE_HELP
    if shape_fill and shape_fill.get('preserve_others') and repeated_attachments:
        from named_shape_fill import PRESERVE_HELP
        shape_fill={**shape_fill,'issue':PRESERVE_HELP}
    if shape_fill and 'within_group' in shape_fill and repeated_attachments:
        from scoped_shape_fill import ONE_FILE
        shape_fill={**shape_fill,'issue':ONE_FILE}
    if (not pending_chain and not chain and len(source_paths)==1 and source_paths[0].suffix.lower() in ('.csv','.tsv','.txt','.xlsx')
            and routed['route'] in ('origin_curve_style','scientific_ppt_illustration','scientific_data_plot')):
        from route_support import source_group_creation
        if 'native_grouped_raw_lines' not in routed.get('matched_triggers',()) and source_group_creation(request):
            routed=route('用 Origin 在同一图框绘制原生曲线组')
            routed.update(query=request, source_context='attached_common_x_group_creation')
        if 'native_grouped_raw_lines' in routed.get('matched_triggers',()) and repeated_attachments:
            source_role_issue='请只提供一次原始表，不猜测重复来源。'
    if pigment:
        shape_fill = pigment
        if not one_deck or repeated_attachments:
            source_role_issue = "只提供一份已保存的 PPTX；不能从多稿或参考图片猜选要换色的组。"
    if group_move or shape_fill:
        routed=route('局部样式修改')
        routed.update(query=request,source_context='scoped_group_move' if group_move else 'scoped_shape_fill')
    from sphere_portable import request_issue as requested_portable_scene
    portable_issue=(not chain and not pending_chain and len(source_paths)==1 and source_paths[0].suffix.lower()=='.json'
                    and requested_portable_scene(request))
    sphere_edit=edits.get('sphere') if saved_scope else None
    if portable_issue or sphere_edit:
        routed=route('编译 Scene IR' if portable_issue else '局部样式修改')
        routed.update(query=request,source_context='portable_sphere_issue' if portable_issue else 'portable_sphere_edit')
    from named_label_edit import requested_edit as requested_label_edit
    label_request=(edits.get('label') if one_deck else requested_label_edit(request)) if not chain and not pending_chain else None
    label_edit=label_request if saved_scope else None
    if label_request and {'text_equals','within_group','named_slide_title'}.intersection(label_request) and (not saved_scope or repeated_attachments):
        label_edit=label_request
        source_role_issue='Attach exactly one saved native PPTX once for this label edit'
    if digit_edit:
        label_edit=dict(digit_edit)
        if not saved_scope or repeated_attachments:label_edit["issue"]="Attach one saved native PPTX exactly once for this digit edit"
    if not saved_scope and label_request and 'move_mm' in label_request:
        source_role_issue='Specify exactly one saved PPTX for the named label move; no file was selected.'
    if liquid_edit or arrow_edit or label_edit:
        routed=route('原生上下标' if label_edit and 'formula' in label_edit else '局部样式修改')
        context='scoped_native_label_edit' if label_edit else 'scoped_optical_liquid_edit' if liquid_edit else 'scoped_native_arrow_edit'
        routed.update(query=request,source_context=context)
    velox = None
    if not pending_chain and (any(p.suffix.lower()==".emd" for p in source_paths) or re.search(r"(?i)velox|emd",request)):
        from velox_image import request as velox_request, HELP as velox_help
        velox=velox_request(request,attached=any(p.suffix.lower()==".emd" for p in source_paths))
        if velox is not None:
            routed=route("显微图比例尺")
            routed.update(query=request,source_context="velox_calibrated_image")
            reference_inspection=None
            emd_paths=[p for p in source_paths if p.suffix.lower()==".emd"]
            tif_paths=[p for p in source_paths if p.suffix.lower() in {".tif",".tiff"}]
            if repeated_attachments or len(emd_paths)!=1 or len(tif_paths)>1 or len(source_paths)!=1+len(tif_paths):
                source_role_issue=velox_help
            else:source_paths=emd_paths+tif_paths
    raw_micro=None;raw_scale_edit=None
    if not pending_chain and len(source_paths)==1 and source_paths[0].suffix.lower()=='.pptx':
        from raw_micrograph import revision_request
        try:raw_scale_edit=revision_request(request)
        except ValueError as error:
            raw_scale_edit={"issue":str(error)};source_role_issue=str(error)
        if raw_scale_edit:
            routed=route("显微图比例尺");routed['query']=request;routed['source_context']='bound_micrograph_edit'
    if velox is None and not pending_chain and source_paths and source_paths[0].suffix.lower() in {'.tif','.tiff','.png','.jpg','.jpeg'}:
        from raw_micrograph import raw_plan,raw_intent
        if raw_intent(request,source_paths[0]):
            routed=route("显微图比例尺")
            routed['query']=request;routed['source_context']='raw_microscopy'
            reference_inspection=None
            if len(source_paths)>2 or (len(source_paths)==2 and source_paths[1].suffix.lower()!='.json'):
                source_role_issue='Use one original micrograph and optionally one source-bound calibration/attribution JSON'
            else:
                try:raw_micro=raw_plan(request,source_paths[0],source_paths[1] if len(source_paths)==2 else None)
                except (ValueError,OSError,TypeError) as error:raw_micro={'missing':str(error)}
    from route_support import pdf_source_threshold
    from word_pdf_print import parameters as pdf_figure_parameters
    from word_placed_pdf_type import parameters as placed_type_parameters
    pdf_review = routed["route"] == "publication_pdf_review" and not chain and not pending_chain
    placed_type = placed_type_parameters(request) if pdf_review else None
    pdf_figure = pdf_figure_parameters(request) if pdf_review and not placed_type else None
    if (placed_type or pdf_figure) and repeated_attachments:
        (placed_type or pdf_figure)["issue"] = "Supply each of the one PDF and one DOCX only once"
    pdf_threshold = pdf_source_threshold(request) if pdf_review and not (pdf_figure or placed_type) else {}
    if "pdf_image_review" in pdf_threshold and repeated_attachments:
        pdf_threshold["pdf_image_review"] = {"issue": "Supply the final PDF only once"}
    if vtk_profile is not None:
        from vtk_profile_request import bind as bind_profile, BOUNDARY as vtk_boundary
        try:
            if vtk_profile.get("issue") or repeated_attachments or routed["route"]!="field_panels":
                raise ValueError(vtk_profile.get("issue") or "请只绑定一次指定的多物理场剖面配置及网格。")
            recipe,mesh = bind_profile(source_paths)
            source_paths = [recipe,mesh]  # freeze the declared mesh as well as the recipe
        except (ValueError,OSError) as exc:
            source_role_issue = str(exc)
        routed["support"].update(host_boundary=vtk_boundary, required_inputs=["一份 VTK profile 配置、其网格和新输出目录"],
                                 missing_inputs=[source_role_issue] if source_role_issue else ["new output directory"])
    if routed["route"]=="xrd_candidate_report" and (len(source_paths)>1 or repeated_attachments):
        source_role_issue="Exactly one original XRD scan is required, attached once; no substitution of a spec, second series or project."
    athena=None
    if not pending_chain and "athena_stored" in routed.get("matched_triggers",()):
        from athena_stored import request as athena_request
        athena=athena_request(request)
    vamas = None
    if not pending_chain and (any(p.suffix.lower()==".vms" for p in source_paths) or "vamas_xps" in routed.get("matched_triggers",())):
        from vamas_xps import request as vamas_request
        vamas=vamas_request(request,attached=any(p.suffix.lower()==".vms" for p in source_paths))
        if vamas is not None and "vamas_xps" not in routed.get("matched_triggers",()):
            routed=route("列出 VAMAS XPS 谱块和通道")
            routed.update(query=request,source_context="attached_vamas_xps")
    analysis_jobs = condition_mean = current_time_charge = None
    if routed["route"] == "analysis_jobs_prepare" and not pending_chain:
        from analysis_handoff import check_modes, inputs, intent, requested_mode
        if athena is not None:
            if len(source_paths)!=1 or repeated_attachments:source_role_issue="Attach one original Athena .prj only once"
        elif vamas is not None:
            if len(source_paths)!=1 or repeated_attachments:
                source_role_issue="Attach exactly one original VAMAS .vms file once"
        elif "current_time_charge" in routed.get("matched_triggers",()):
            from current_time_charge import request as charge_request,source as charge_source,HELP as charge_help
            current_time_charge=charge_request(request) or {"issue":charge_help}
            if current_time_charge.get("issue"):source_role_issue=current_time_charge["issue"]
            elif repeated_attachments or len(source_paths)!=1:source_role_issue="Attach one original time/current CSV or a literally bound XLSX once"
            else:
                try:
                    if "workbook" in current_time_charge:
                        from current_time_workbook import extract
                        extract(source_paths[0],current_time_charge["workbook"],header_only=True)
                    else:charge_source(source_paths[0],current_time_charge)
                except (OSError,ValueError) as exc:source_role_issue=str(exc)
        elif "condition_mean" in routed.get("matched_triggers",()):
            from condition_mean import requested, validate, HELP
            condition_mean = requested(request) or {"issue":HELP}
            if condition_mean.get("issue"):
                source_role_issue = condition_mean["issue"]
            elif repeated_attachments or len(source_paths)!=1:
                source_role_issue = "Supply exactly one original CSV or named XLSX worksheet, attached once"
            else:
                try:validate(source_paths[0],condition_mean)
                except (ValueError,OSError) as exc:source_role_issue=str(exc)
        elif intent(request) is not True:
            source_role_issue = "Confirm a configuration-only numerical analysis; no unbound selection, extra edits or figure production"
        elif repeated_attachments and requested_mode(request)=="xrd_waterfall":
            source_role_issue = "Attach each declared waterfall source only once"
        elif not source_paths:
            source_role_issue = "Supply an existing jobs JSON with its local numerical tables"
        else:
            try:
                tables, jobs = inputs(source_paths[0], source_paths[1:], bind_wt=True, request=request)
                check_modes(request,jobs)
                source_paths = [source_paths[0], *tables]
                analysis_jobs = {"jobs":jobs, "tables":[f.relative_to(source_paths[0].parent).as_posix() for f in tables]}
            except (OSError, ValueError, TypeError) as error:
                source_role_issue = str(error)
    if routed["route"]=="figure_source_inspection" and "pptx_object_inventory" in routed.get("matched_triggers",[]):
        if source_paths and (len(source_paths)!=1 or source_paths[0].suffix.lower()!=".pptx"
                             or (repeated_attachments and "exact_object_name" in routed.get("parameters",{}))):
            source_role_issue="Supply one original PPTX for the requested deck inventory, not an Origin project, image or second file"
        routed["support"].update(missing_inputs=([source_role_issue] if source_role_issue else
                                 ([] if source_paths else ["original PPTX"])),
                                 host_boundary="Read-only PPTX package inspection; does not open PowerPoint or Origin")
    print_scope = None
    if tail:
        if len(tail)==1 and _print_intent(tail[0]) and routed["route"] in _PPTX_PRINT_PRODUCERS:
            from saved_figure_print import followup_binding
            print_scope = followup_binding(tail[0],source_paths[0])
            chain = (request,tail[0])
        else:
            pending_chain = [{"request":request,"route":routed["route"]}] + [
                {"request":t,"route":_stage_route(t,secondary=True)} for t in tail]
        request = whole
    apparatus_edit = None
    if len(source_paths) == 1 and source_types == [".pptx"] and not (chain or pending_chain or repeated_attachments or quoted_request):
        from apparatus_workflow import move_request, bind_move
        candidate = move_request(request)
        if candidate:
            try:
                bound = bind_move(source_paths[0], candidate)
            except ValueError as exc:
                bound = {"issue": str(exc)}
            if bound:
                apparatus_edit = candidate
                routed = route("按参考图重建可编辑 PPT")
                routed.update(query=request, source_context="saved_apparatus_move",
                              primary="scripts/apparatus_workflow.py", documents=["references/apparatus-map.md"])
                source_role_issue = bound.get("issue")
                reference_inspection = None
    capabilities = routed["matches"][:limit]
    # ``capabilities`` already carries the ranked catalog matches; drop the
    # identical list from the embedded route summary to avoid sending every
    # candidate twice in one plan.
    route_plan = {key: value for key, value in routed.items() if key != "matches"}
    route_plan["matches_reference"] = "capabilities"
    review = figure_review(routed, request, source_paths)
    return {
        "schema": "scientific-ppt-task-plan-v1",
        "request": quoted_request or raw_lint or request,
        **({"source_request": request} if quoted_request or raw_lint else {}),
        "advisory": True,
        "route": route_plan,
        **({"figure_review": review} if review else {}),
        "capabilities": capabilities,
        "sources": [str(path) for path in source_paths],
        "entity_labels": labels,
        "workflow": _workflow_plan(raw_lint or request, routed, source_paths, labels, entity_aliases, chain[1] if chain else None),
        **({"source_request": chain[0], "print_request": chain[1],
            "requested_deliverables": ["edited_pptx", "print_exports"]} if chain else {}),
        **({"scoped_edit_print":print_scope} if print_scope else {}),
        **({"unsupported_chain": pending_chain} if pending_chain else {}),
        **({"reference_delivery_scope": reference_scope} if reference_scope else {}),
        **({"manifest_pair": manifest_pair} if manifest_pair is not None else {}),
        **({"joint_journal": True} if joint_journal else {}),
        **({"rejected_lint_sources":True} if rejected_lint_sources else {}),
        **({"local_journal": True} if local_journal else {}),
        **({"reference_inspection": reference_inspection} if reference_inspection else {}),
        **({"tabular_slide":tabular} if tabular else {}),
        **({"reaction_rows":new_route["reaction_rows"]} if new_route and "reaction_rows" in new_route else {}),
        **({"contact_policy":contact_policy} if contact_policy else {}),
        **({"chart_source_refresh":refresh_edit} if refresh_edit else {}),
        **({"shared_chart_series_edit":chart_edit} if chart_edit else {}),
        **({"apparatus_move":apparatus_edit} if apparatus_edit else {}),
        **({"reference_anchor_move":anchor_edit} if anchor_edit else {}),
        **({"saved_panel_order":panel_order} if panel_order else {}),
        **({"saved_figure_print":saved_print, "source_binding":{"mode":"saved_figure_print",
            "executor":"figure_print.print_figures","delivery_boundary":"Whole pages from the original PPTX. No new desktop PowerPoint render on Linux; no alternate renderer substituted."}}
           if saved_print is not None else {}),
        **({"bode_binding":bode} if bode else {}),
        **({"analysis_jobs":analysis_jobs} if analysis_jobs else {}),
        **({"athena_stored":athena} if athena is not None else {}),
        **({"vamas_xps":vamas} if vamas is not None else {}),
        **({"current_time_charge":current_time_charge} if current_time_charge is not None else {}),
        **({"condition_mean":condition_mean} if condition_mean is not None else {}),
        **({"vtk_profile_request":vtk_profile} if vtk_profile is not None else {}),
        **({"word_placed_type":placed_type} if placed_type else {}),
        **({"word_pdf_figure":pdf_figure} if pdf_figure else {}),
        **pdf_threshold,
        **({"native_panel_grid":native_grid} if native_grid else {}),
        **({"native_panel_edit":panel_edit} if panel_edit else {}),
        **({"optical_liquid_edit":liquid_edit} if liquid_edit else {}),
        **({"native_group_move":group_move} if group_move else {}),
        **({"native_grouping":native_grouping} if native_grouping else {}),
        **({"native_chart_line":local_series} if local_series else {}),
        **({"native_mesh_edge":mesh_edge} if mesh_edge else {}),
        **({"native_layer_order":layer_order} if layer_order else {}),
        **({"native_shape_fill":shape_fill} if shape_fill else {}),
        **({"portable_sphere_issue":True} if portable_issue else {}),
        **({"portable_sphere_edit":sphere_edit} if sphere_edit else {}),
        **({"native_arrow_edit":arrow_edit} if arrow_edit else {}),
        **({"native_label_edit":label_edit} if label_edit else {}),
        **({"velox_image":velox} if velox is not None else {}),
        **({"bound_scale_edit":raw_scale_edit} if raw_scale_edit else {}),
        **({"raw_micrograph":raw_micro} if raw_micro else {}),
        **({"source_role_issue": source_role_issue} if source_role_issue else {}),
        "executor": {
            "module": "scripts.workflow_actions",
            "class": "ActionRegistry",
            "strict_default": True,
            "host_startup": "linked revision, talk, Origin, ChemDraw edits and VESTA builds require --allow-host",
        },
        "instruction": "Review all relevant capabilities and combine existing workflows before writing custom code.",
    }


from origin_saved_request import ROUTES as SAVED_ORIGIN

def _source_args(plan):
    """Bind positional files and natural-language request inputs; never run an action."""
    if plan.get("apparatus_move"):
        return {"source":plan["sources"][0], "apparatus_move":plan["apparatus_move"],
                "source_role_issue":plan.get("source_role_issue")}
    if issue:=(plan.get("native_group_move") or {}).get("issue"):
        return {"source_role_issue":issue}
    paths = plan["sources"]
    route_id = plan["route"]["route"]
    request = plan.get("source_request", plan["request"])
    if route_id in SAVED_ORIGIN:
        from origin_saved_request import bind
        try:
            return bind(route_id,request,paths)
        except (ValueError,OSError,ImportError) as error:
            return {"source_role_issue":str(error)}
    if paths and not plan.get('tabular_slide'):
        from bruker_pdata import explicit as exact_nmr, has_instrument_source, HELP as nmr_help
        if exact_nmr(request,()) and not has_instrument_source(paths):
            return {"source_role_issue":nmr_help}
    if plan.get('tabular_slide')!='bruker_processed_1d' and {Path(p).name for p in paths}=={'1r','procs'}:
        # A style, caption or unrelated request has no source roles for this
        # instrument pair. Preserve its existing route but never treat the
        # binary as a reference picture, manuscript, or component recipe.
        return {"source_role_issue":"The attached 1r and procs have no bound role in this request. Supply the requested source; no spectrum was drawn."}
    if route_id=="manuscript_format" and ("行号" in request or "逐行编号" in request):
        from word_line_start import bind, requested
        if requested(request):
            if plan.get("source_role_issue"):return {"source_role_issue":plan["source_role_issue"]}
            try:return bind(request,paths)
            except (OSError,ValueError) as error:return {"source_role_issue":str(error)}
    if "velox_image" in plan:
        from velox_image import inspect, HELP
        opts=plan["velox_image"]
        if issue:=plan.get("source_role_issue") or opts.get("issue"):
            return {"source_role_issue":issue,"velox_image":opts}
        if len(paths) not in (1,2):return {"source_role_issue":HELP,"velox_image":opts}
        extra={"velox_calibration_tiff":paths[1]} if len(paths)==2 else {}
        try: image,_=inspect(paths[0],opts,companion=extra.get("velox_calibration_tiff"))
        except (ValueError,OSError) as e:return {"source_role_issue":str(e),"velox_image":opts}
        return {"source":paths[0],"velox_image":opts,"velox_binding":image,**extra}
    if route_id == "xrd_candidate_report":
        from xrd_readonly import requested, HELP
        spec = requested(request) or {"issue":HELP}
        issue = plan.get("source_role_issue") or spec.get("issue")
        return {"xrd_candidates":spec, **({"source":paths[0]} if len(paths)==1 else {}),
                **({"source_role_issue":issue} if issue else {})}
    if route_id == "manuscript_lint":
        from journal_document_roles import lint_text
        request = lint_text(plan["request"])
    args = {}
    if plan.get("tabular_slide"):
        from tabular_slide import inspect
        info,issue=inspect(request,paths,plan["tabular_slide"])
        issue=plan.get("source_role_issue") or issue
        if info.get("pending") and plan["tabular_slide"]=="independent_native_instrument_pair":
            frozen={v["path"]:v["sha256"] for v in plan["workflow"]["artifacts"].values() if v["kind"]=="file"}
            for pending,path in zip(info["pending"],paths,strict=True):
                pending["source_sha256"]=frozen[str(path)]
        bound={"tabular_info":info}
        if plan['tabular_slide']=='independent_native_instrument_pair' and paths:bound['source']=paths[0]
        elif plan['tabular_slide']=='bruker_processed_1d' and 'file' in info:bound['source']=next(p for p in paths if Path(p).name=='1r')
        elif "file" in info:bound["source"]=next(p for p in paths if Path(p).suffix.lower()=={'spa_primary':'.spa','bruker_raw_scan':'.raw','xdi_single_transmission':'.xdi'}.get(plan['tabular_slide'],'.csv'))
        if issue:bound["source_role_issue"]=issue
        return bound
    fill_edit=plan.get("native_shape_fill") or {}
    if 'pigment_group' in fill_edit and (plan.get('source_role_issue') or len(paths)!=1 or Path(paths[0]).suffix.lower()!='.pptx'):
        return {'source_role_issue':plan.get('source_role_issue') or "仅支持一个已保存的 PPTX。"}
    if fill_edit.get('preserve_others') and (plan.get('source_role_issue') or len(paths)!=1 or Path(paths[0]).suffix.lower()!='.pptx'):
        from named_shape_fill import PRESERVE_HELP
        return {'source_role_issue':plan.get('source_role_issue') or PRESERVE_HELP}
    if "within_group" in fill_edit and (len(paths)!=1 or Path(paths[0]).suffix.lower()!=".pptx"):
        from scoped_shape_fill import ONE_FILE
        return {"source_role_issue":ONE_FILE}
    if fill_edit.get("gradient_stop") and (len(paths)!=1 or Path(paths[0]).suffix.lower()!=".pptx"):
        return {"source_role_issue":plan.get("source_role_issue") or "Attach one saved native PPTX for this gradient stop"}
    if paths:
        args["source"] = paths[0]
    if plan["route"].get("source_context")=="reviewed_bode_magnitude":
        if plan.get("source_role_issue"):return {**args,"source_role_issue":plan["source_role_issue"]}
        bound=plan["bode_binding"];art=plan["workflow"]["artifacts"]
        if [art[k]["sha256"] for k in ("source_1","source_2")]!=[bound["source_sha256"],bound["table_sha256"]]:
            return {**args,"source_role_issue":"Bode sources changed during binding"}
        return {**args,"bode_binding":bound}
    if plan.get("vtk_profile_request") is not None:
        if plan.get("source_role_issue"):
            return {"source_role_issue":plan["source_role_issue"]}
        return {"source":paths[0], "vtk_mesh":paths[1], "assemble":True}
    if plan.get("manifest_pair") is not None:
        from quantity_ref_review import bind
        try:
            _, args["manifest_pair"] = bind(paths, plan["manifest_pair"])
        except (OSError, ValueError) as exc:
            args["source_role_issue"] = str(exc)
        return args
    if route_id == "document_comparison" and any(Path(f).suffix.lower() == ".docx" for f in paths):
        from journal_document_roles import comparison_pair
        if plan.get("source_role_issue"):
            return {"source_role_issue": plan["source_role_issue"]}
        if len(paths) == 1:
            return args  # retain the existing missing-revised-input contract
        try:
            args["source"], args["revised"] = comparison_pair(request, paths)
        except ValueError as error:
            args["source_role_issue"] = str(error)
        return args
    if route_id in {"scientific_data_plot","origin_curve_analysis"} and paths:
        from polarization_sources import matches, inspect
        if matches(paths[0],request):
            if plan.get("source_role_issue"):
                from instrument_origin import matches as instrument_input
                if instrument_input(paths[0]):return {**args,"source_role_issue":plan["source_role_issue"]}
            try:
                bound=inspect(paths[0],paths[1:],request)
                if bound["source_sha256"]!=plan["workflow"]["artifacts"]["source_1"]["sha256"]:
                    raise ValueError("Polarization figure request changed during binding")
                args["polarization_binding"]=bound
            except (ValueError,OSError,KeyError,TypeError) as exc:
                args["source_role_issue"]=str(exc)
            return args
    if route_id == "origin_lens" and any(Path(f).suffix.lower() == ".opju" for f in paths):
        if len(paths)!=1:
            return {"source_role_issue":"已保存的联动工程需要一份已确认的 OPJU；不以附带的谱表或其他项目替代。"}
        from origin_lens import saved_range_request
        bound = saved_range_request(request)
        if bound:
            if bound.get("issue") or len(paths) != 1:
                return {**args, "source_role_issue": bound.get("issue") or "改取样圈范围只绑定一份已保存的 OPJU"}
            with Path(paths[0]).open("rb") as stream:
                if stream.read(5) != b"CPYUA":
                    return {**args, "source_role_issue": "需可辨识的已保存 OPJU，不能把其他附件当作现有联动图。"}
            return {**args, "saved_lens_range": bound}
    if "declared_method_flow" in plan["route"].get("matched_triggers", ()):
        from method_flow import parse
        if paths:
            return {"source_role_issue":"此流程仅执行请求内明示的关系，不读取或改写附件。"}
        try:
            return {"method_flow":parse(request)}
        except ValueError as error:
            return {"source_role_issue":str(error)}
    if plan.get("local_journal"):
        from journal_local_typography import bind
        try:
            return bind(request, paths)
        except (ValueError, OSError) as error:
            return {"source_role_issue": str(error)}
    from workflow_actions import _OPTIONAL_SOURCES, source_fields

    if "finite_molecule_file" in plan["route"].get("matched_triggers",()):
        from molecular_file_request import bind
        frozen={Path(p).resolve():plan["workflow"]["artifacts"]["source_"+str(i)]["sha256"] for i,p in enumerate(paths,1)}
        try:
            src,_,record=bind(paths,request,frozen)
        except (ValueError,OSError,UnicodeError,OverflowError,RecursionError) as error:
            return {**args,"source_role_issue":str(error)}
        return {"source":str(src),"finite_molecule":record}
    if "native_material_swatch" in plan["route"].get("matched_triggers",()):
        from native_material_swatch import requested,HELP
        declared=requested(request)
        if paths:args["source_role_issue"]="独立样块不引用已有文件；不要把本样块当作参考图重建或文件内材料编辑。"
        elif not declared or declared.get("issue"):args["source_role_issue"]=(declared or {}).get("issue",HELP)
        else:args["material_swatch"]=declared
        return args
    if "authored_native_scene" in plan["route"].get("matched_triggers",()):
        from authored_scene_input import requested,read,HELP
        if requested(request) is not True:
            return {**args,"source_role_issue":"此入口只按已给方案导出；另加的绘制、编辑或交付要求尚未绑定。"}
        if len(paths)!=1:return {**args,"source_role_issue":HELP}
        try:
            _,args["authored_scene"] = read(paths[0],plan["workflow"]["artifacts"]["source_1"].get("sha256"))
        except (ValueError,OSError) as e:args["source_role_issue"]=str(e)
        return args
    if plan["route"].get("source_context") == "explicit_word_field_refresh":
        return {**args, "source_role_issue": plan["source_role_issue"]}
    if "saved_origin_project_inventory" in plan["route"].get("matched_triggers",()):
        from saved_origin_inventory import requested
        if requested(request) is not True:
            args["source_role_issue"]="此入口只做全工程只读清点；未绑定指定层或其他编辑，请先确认范围。"
        elif len(paths)!=1 or Path(paths[0]).suffix.lower() not in (".opj",".opju"):
            args["source_role_issue"]="请附上一份已保存的 .opj/.opju；PPT 预览不能证明内部图层、工作表或曲线组身份。"
        return args
    if route_id=="origin_embedded_replacement":
        from saved_origin_pair import bind,requested
        edit=requested(request)
        pins={Path(v["path"]).resolve():v["sha256"] for v in plan["workflow"]["artifacts"].values() if v.get("path")}
        try:
            base,donor,binding=bind(paths,edit,pins)
            args.update(source=str(base),donor=str(donor),origin_pair_binding=binding)
        except (ValueError,OSError) as error:args["source_role_issue"]=str(error)
        return args
    if route_id in {"word_figure_sync", "origin_peer_style"}:
        from peer_sync_request import bind
        try:
            return bind(route_id, request, paths)
        except ValueError as exc:
            return {"source_role_issue": str(exc)}
    if route_id == "word_xanes_briefing":
        from word_xanes_report import bind
        try:
            return bind(request,paths)
        except ValueError as exc:
            return {"source_role_issue":str(exc)}
    if route_id == "analysis_jobs_prepare":
        if "athena_stored" in plan:
            from athena_stored import bind
            args["athena_stored"]=plan["athena_stored"]
            if paths and not plan.get("source_role_issue"):
                try:
                    args["athena_inventory"],issue=bind(paths[0],plan["athena_stored"])
                    if args["athena_inventory"] and args["athena_inventory"]["source_sha256"]!=plan["workflow"]["artifacts"]["source_1"]["sha256"]:
                        issue="Athena project changed during preflight"
                    if issue:args["source_role_issue"]=issue
                except (OSError,ValueError) as error:args["source_role_issue"]=str(error)
        elif "vamas_xps" in plan:
            from vamas_xps import bind
            args["vamas_xps"]=plan["vamas_xps"]
            if paths and not plan.get("source_role_issue"):
                try:
                    args["vamas_inventory"],issue=bind(paths[0],plan["vamas_xps"])
                    if args["vamas_inventory"] and args["vamas_inventory"]["source_sha256"]!=plan["workflow"]["artifacts"]["source_1"]["sha256"]:
                        issue="VAMAS source changed during preflight"
                    if issue:args["source_role_issue"]=issue
                except (OSError,ValueError) as error:args["source_role_issue"]=str(error)
        elif "current_time_charge" in plan:args["current_time_charge"]=plan["current_time_charge"]
        elif "condition_mean" in plan:args["condition_mean"]=plan["condition_mean"]
        else:args.update(analysis_jobs=plan.get("analysis_jobs",{}))
        if plan.get("source_role_issue"):
            args["source_role_issue"]=plan["source_role_issue"]
        return args
    if route_id == "microscopy" and "per_repeat_particle_frequencies" in plan["route"].get("matched_triggers", []):
        from particle_repeats import particle_repeat_intent
        if not particle_repeat_intent(request):
            args["source_role_issue"] = "This repeats workflow only reports separate frequencies on common bins; confirm any additional statistics or figure output"
        elif len(paths) != 1 or Path(paths[0]).suffix.lower() != ".json":
            args["source_role_issue"] = "Supply one mode=repeats JSON declaring the separate particle tables, common unit and bins"
        else:
            from particle_repeats import repeat_declaration
            try:
                args["repeat_distribution"] = repeat_declaration(json.loads(Path(paths[0]).read_text("utf-8-sig")))
            except (OSError, ValueError) as exc:
                args["source_role_issue"] = str(exc)
        return args
    if route_id == "origin_spectra":
        from route_support import explicit_xrd_card_request, raw_spectra_plan, _RAW_TABLE_SUFFIXES
        if explicit_xrd_card_request(request) and (not paths or Path(paths[0]).suffix.lower() in _RAW_TABLE_SUFFIXES):
            args["candidate_cards_request"] = True
            try:
                if not paths:
                    raise ValueError("请提供一份原始 2θ / 强度扫描表")
                args.update(raw_spectra_plan(request, paths, route_id))
            except (OSError, ValueError) as exc:
                args["source_role_issue"] = str(exc)
            return args
    if "scoped_word_figure_image" in plan["route"].get("matched_triggers", []):
        from word_figure_image import bind, image_sources, intent
        from zipfile import BadZipFile
        edit = intent(request, doc_context=True) or {}
        args = {"word_figure_image": edit}
        if issue:=edit.get("issue") or plan.get("source_role_issue"):
            args["source_role_issue"]=issue
        else:
            pins = {Path(v["path"]).resolve(): v["sha256"] for v in plan["workflow"]["artifacts"].values() if v.get("path")}
            try:
                doc,image,_=image_sources(paths,edit)
                args.update(source=str(doc),replacement_image=str(image))
                args["word_image_binding"]=bind(doc,image,edit["figure"],pins,edit=edit)
            except (KeyError,OSError,ValueError,BadZipFile) as error:
                args["source_role_issue"]=str(error)
        return args
    if "saved_electron_relink" in plan["route"].get("matched_triggers", ()):
        from organic_overlay_request import preflight, intent
        edit = intent(request) or {}
        args["saved_electron_relink"] = edit
        if edit.get("issue"):
            args["source_role_issue"] = edit["issue"]
        elif len(paths) != 1 or Path(paths[0]).suffix.lower() != ".pptx":
            args["source_role_issue"] = "Supply one saved PPTX with linked chemical overlays; no diagram will be rebuilt"
        else:
            try:
                args["electron_overlay_binding"] = preflight(paths[0], plan["workflow"]["artifacts"]["source_1"]["sha256"], edit)
            except (OSError, ValueError) as error:
                args["source_role_issue"] = str(error)
        return args
    if route_id == "organic_mechanism":
        from organic_event_request import bind, requested
        named = requested(request)
        if named:
            args["named_organic_events"] = named
            if named.get("issue"):
                args["source_role_issue"] = named["issue"]
            elif len(paths) != 1:
                args["source_role_issue"] = "Supply one authored event plan with explicit reaction participants; no event will be guessed"
            else:
                try:
                    args["organic_event_binding"] = bind(paths[0], plan["workflow"]["artifacts"]["source_1"]["sha256"], named)
                except (OSError, ValueError, TypeError) as error:
                    args["source_role_issue"] = str(error)
            return args
    if "scoped_word_text_revision" in plan["route"].get("matched_triggers",[]):
        from word_literal_revision import bind, intent, BadZipFile
        edit=intent(request) or {}
        args["word_literal_revision"]=edit
        if issue:=edit.get("issue") or plan.get("source_role_issue"):
            args["source_role_issue"]=issue
        else:
            try:
                from word_caption_revision import document
                doc=document(paths,edit);args["source"]=str(doc)
                frozen={Path(v["path"]).resolve():v["sha256"] for v in plan["workflow"]["artifacts"].values() if v.get("path") and v.get("sha256")}
                args["word_revision_binding"]=bind(doc,edit,frozen[doc])
            except (OSError,ValueError,KeyError,BadZipFile) as error:args["source_role_issue"]=str(error)
        return args
    if plan.get("word_pdf_figure") or plan.get("word_placed_type"):
        from word_pdf_print import paths as pdf_word_paths
        from manuscript_semantics import check_readonly_docx
        mode = "word_placed_type" if plan.get("word_placed_type") else "word_pdf_figure"
        scope = plan[mode]
        if scope.get("issue"):return {"source_role_issue":scope["issue"]}
        try:
            if mode == "word_placed_type":
                from word_placed_pdf_type import HELP as type_help
                pdf, word = pdf_word_paths(paths, help_text=type_help)
            else:
                pdf, word = pdf_word_paths(paths)
            check_readonly_docx(word)
            if mode == "word_placed_type":
                from paper_pdf_review import type_source
                frozen={v["path"]:v["sha256"] for v in plan["workflow"]["artifacts"].values() if v.get("path")}
                if type_source(pdf, frozen[str(pdf)])["page_count"] != 1:
                    raise ValueError("A single full-page source Figure PDF is required")
            return {"source":str(pdf), "word":str(word), mode:scope}
        except (OSError, ValueError) as error:
            return {"source_role_issue":str(error)}
    if plan.get('pdf_type_review') or plan.get('pdf_image_review'):
        mode = 'pdf_image_review' if plan.get('pdf_image_review') else 'pdf_type_review'
        ed=plan[mode]
        if ed.get('issue'):return {'source_role_issue':ed['issue']}
        if not paths:return {'source_role_issue':'Attach one final PDF to measure; no PPTX or raster estimate is substituted'}
        if len(paths)!=1 or Path(paths[0]).suffix.lower()!='.pdf':
            return {'source_role_issue':'Supply exactly one final PDF. Select the original separate Word/PDF workflow for a manuscript comparison'}
        from paper_pdf_review import type_source
        try:
            args[mode] = ed
            args[mode.replace('_review','_binding')] = type_source(paths[0],plan['workflow']['artifacts']['source_1']['sha256'])
        except (OSError,ValueError) as error:args['source_role_issue']=str(error)
        return args
    if plan.get("native_grouping") or plan.get("native_layer_order") or plan.get("native_mesh_edge") or plan.get("native_chart_line"):
        if plan.get("native_chart_line"):
            from saved_chart_line import bind
            mode="native_chart_line"
        elif plan.get("native_mesh_edge"):
            from named_mesh_edge import bind
            mode="native_mesh_edge"
        elif plan.get("native_layer_order"):
            from named_layer_order import bind
            mode="native_layer_order"
        else:
            from named_native_grouping import bind
            mode="native_grouping"
        from lxml.etree import XMLSyntaxError
        from zipfile import BadZipFile
        edit=plan[mode]
        if edit.get("issue"):return {**args,"source_role_issue":edit["issue"]}
        if len(paths)!=1 or Path(paths[0]).suffix.lower()!=".pptx":return {"source_role_issue":"Attach exactly one saved PPTX"}
        try:
            receipt=bind(paths[0],edit)
            if receipt["source_sha256"]!=plan["workflow"]["artifacts"]["source_1"]["sha256"]:raise ValueError("Saved layer source changed")
            args.update(operations=receipt.pop("operations"),expected_sha256=receipt["source_sha256"],**{mode+"_binding":receipt})
        except (ValueError,OSError,KeyError,TypeError,BadZipFile,XMLSyntaxError) as err:args["source_role_issue"]=str(err)
        return args
    if plan.get("saved_panel_order"):
        from saved_panel_order import bind
        if plan.get('source_role_issue'):
            return {**args,'source_role_issue':plan['source_role_issue']}
        try:
            bound=bind(paths[0],plan["saved_panel_order"])
            if bound['source_sha256']!=plan["workflow"]["artifacts"]["source_1"]["sha256"]:
                raise ValueError('Source changed during panel inspection')
            args.update(operations=bound.pop("operations"),expected_sha256=bound["source_sha256"],panel_order_binding=bound)
            if not args["operations"]:args["source_role_issue"]="Already in the requested order; no new candidate or data change needed."
        except (OSError,ValueError) as err:args["source_role_issue"]=str(err)
        return args
    if plan.get('shared_chart_series_edit') or plan.get('chart_source_refresh'):
        if plan.get('chart_source_refresh'):
            from chart_source_refresh import bind
            mode='chart_source_refresh'
        else:
            from shared_chart_series_edit import bind
            mode='shared_chart_series_edit'
        edit=plan[mode];args={mode:edit}
        frozen={Path(v['path']).resolve():v['sha256'] for v in plan['workflow']['artifacts'].values() if v.get('path') and v.get('sha256')}
        try:
            receipt=bind(paths,edit,frozen)
            args.update(source=str(next(p for p in paths if Path(p).suffix.lower()=='.pptx')),shared_series_binding=receipt)
        except (ValueError,OSError) as err:args['source_role_issue']=str(err)
        return args
    if plan.get('reference_anchor_move'):
        from reference_anchor_move import bind,MissingInputs
        edit=plan['reference_anchor_move'];args={'reference_anchor_move':edit}
        frozen={Path(v['path']).resolve():v['sha256'] for v in plan['workflow']['artifacts'].values() if v.get('path') and v.get('sha256')}
        try:
            info,_,ppt,_=bind(paths,edit,frozen)
            args.update(source=str(ppt),anchor_receipt=info)
        except (ValueError,OSError) as err:
            args.update(source_role_issue=str(err),anchor_input_missing=isinstance(err,MissingInputs))
        return args
    if route_id=="scientific_data_plot" and "native_grouped_raw_lines" in plan["route"].get("matched_triggers",[]):
        from route_support import grouped_raw_request
        if len(paths)>1 or plan.get("source_role_issue"):
            args["source_role_issue"]=plan.get("source_role_issue") or "Supply one shared-X table, not a second source or an existing PPTX"
        else:
            args["native_grouped_raw"]=grouped_raw_request(request,paths[0] if paths else None)
        return args
    generic_doc_check = (route_id == "scientific_ppt_illustration" and paths
                         and all(Path(path).suffix.lower() == ".docx" for path in paths)
                         and re.search(r"检查|核对|审查|check|lint", request, re.I))
    if (route_id == "manuscript_lint" or generic_doc_check) and not any(
            Path(path).suffix.lower() == ".json" for path in paths):
        from journal_library import unresolved_lint_scope
        issue = unresolved_lint_scope(request)
        if issue:
            args["source_role_issue"] = issue
            return args
    from journal_document_roles import bind_lint_pair, lint_declaration, lint_roles as read_roles
    lint_roles=read_roles(plan["request"]) if route_id=="manuscript_lint" else None
    if route_id == "manuscript_lint" and lint_declaration(plan["request"]) and lint_roles != "joint":
        args["source_role_issue"] = "两份文件的角色声明不能用于未核实的单稿检查；请只附明确选中的文稿，或明确联合检查。"
        return args
    if lint_roles in {"main","si","conflict"}:
        args["explicit_lint_part"]=lint_roles
        if plan.get("source_role_issue"):
            args["source_role_issue"]=plan["source_role_issue"]
        else:
            from journal_document_roles import bind_lint_single
            from manuscript_semantics import check_readonly_docx
            try:
                doc,rule=bind_lint_single(request,lint_roles,paths)
                check_readonly_docx(doc)
                if rule:args["spec"]=str(rule)
            except (ValueError,OSError) as err:args["source_role_issue"]=str(err)
        return args
    if lint_roles=="joint":
        args["explicit_joint_lint"]=True
        if plan.get("source_role_issue"):
            args["source_role_issue"] = plan["source_role_issue"]
            return args
        try:
            main, si, spec, basis = bind_lint_pair(plan["request"], paths)
        except (ValueError, OSError) as error:
            args["source_role_issue"] = str(error)
            return args
        args.update(source=str(main), companion=str(si), lint_role_basis=basis)
        if spec: args["spec"] = str(spec)
        return args
    extras = source_fields(route_id, args.get("source")) + _OPTIONAL_SOURCES.get(route_id, ())
    if plan.get("portable_sphere_issue"):
        from sphere_portable import declared_source
        try:args.update(portable_spheres=True,portable_declared_owners=declared_source(paths[0]))
        except (OSError,ValueError,TypeError) as err:args["source_role_issue"]=str(err)
    if plan.get("optical_liquid_edit") or plan.get("native_arrow_edit") or plan.get("native_label_edit") or plan.get("native_group_move") or plan.get("native_shape_fill") or plan.get("portable_sphere_edit"):
        from zipfile import BadZipFile
        from lxml.etree import XMLSyntaxError
        if plan.get("optical_liquid_edit"):
            from optical_liquid_edit import bind_saved_liquid as bind
            edit=plan["optical_liquid_edit"]; key="optical_liquid_binding"
        elif plan.get("native_label_edit"):
            from named_label_edit import bind_saved_label as bind
            edit=plan["native_label_edit"]; key="native_label_binding"

        elif plan.get("portable_sphere_edit"):
            from sphere_portable import bind_saved_sphere as bind
            edit=plan["portable_sphere_edit"]; key="portable_sphere_binding"
        elif plan.get("native_shape_fill"):
            from named_shape_fill import bind_saved_fill as bind
            edit=plan["native_shape_fill"]; key="native_shape_fill_binding"
        elif plan.get("native_group_move"):
            from named_group_move import bind_saved_group as bind
            edit=plan["native_group_move"]; key="native_group_binding"
        else:
            from named_arrow_edit import bind_saved_arrow as bind
            edit=plan["native_arrow_edit"]; key="native_arrow_binding"
        if "script_digit" in edit and edit.get("issue"):return {**args,"source_role_issue":edit["issue"]}
        if (edit.get("coordination") or "text_equals" in edit or plan.get("native_label_edit") and "within_group" in edit) and plan.get("source_role_issue"):
            args["source_role_issue"] = plan["source_role_issue"]
            return args
        try:
            bound=bind(paths[0],edit)
            frozen=(plan["workflow"]["artifacts"].get("source_1") or {}).get("sha256")
            if frozen and frozen!=bound["source_sha256"]:raise ValueError("Source changed during local edit inspection")
            args.update(operations=bound["operations"],expected_sha256=bound["source_sha256"])
            args[key]={k:v for k,v in bound.items() if k!="operations"}
        except (ValueError, OSError, KeyError, BadZipFile, XMLSyntaxError) as err:
            args["source_role_issue"]=str(err)
    if route_id == "manuscript_semantics" or (route_id == "manuscript_lint" and len(paths) <= 1):
        from manuscript_semantics import check_readonly_docx, requested_front_fields, unbound_front_request
        if len(paths) > 1:
            args["source_role_issue"] = "Select one saved manuscript for this read-only extraction"
        elif paths:
            try:
                check_readonly_docx(paths[0])
            except (OSError, ValueError) as error:
                args["source_role_issue"] = str(error)
        if route_id == "manuscript_semantics":
            if fields := requested_front_fields(request):
                args["front_fields"] = fields
            elif unbound_front_request(request):
                args["source_role_issue"] = "Specify the requested front fields separately; no partial edit or full-text export inferred"
        return args
    if plan.get("bound_scale_edit"):args["bound_scale_edit"]=plan["bound_scale_edit"]
    if plan.get("reaction_rows"):args["reaction_rows"]=plan["reaction_rows"]
    if plan.get("raw_micrograph"):args["raw_micrograph"]=plan["raw_micrograph"]
    if plan.get("native_panel_grid"):
        grid=dict(plan['native_panel_grid'])
        if grid.get('source_pages') and not grid.get('missing'):
            from native_panel_pages import selected_parts
            from zipfile import BadZipFile
            try:grid['bound_pages']=selected_parts(Path(paths[0]),grid['source_pages'])
            except (ValueError,OSError,KeyError,BadZipFile) as e:grid['missing']=str(e)
        if grid.get('reference_layout') and not grid.get('missing'):
            from native_panel_reference import extract
            from zipfile import BadZipFile
            try:
                spec=grid['reference_layout'];t=next(Path(p) for p in paths if Path(p).name==spec['template'])
                grid['bound_reference'],_=extract(t,spec,grid['labels'])
            except (ValueError,OSError,KeyError,BadZipFile) as error:grid['missing']=str(error)
        args['native_panel_grid']=grid
        extras=tuple('panel_'+str(i+1) for i in range(1,len(paths)))
    if plan.get("joint_journal"):
        if len(paths)>2 or len(paths)==2 and Path(paths[0]).resolve()==Path(paths[1]).resolve():
            args["source_role_issue"] = "Joint journal review needs distinct main and SI DOCX files only; no extra figure or rules source is substituted."
            return args
        extras = ("companion",)
    if route_id == "manuscript_lint" and len(paths) > 1 and Path(paths[1]).suffix.lower() == ".docx":
        extras = ("companion", "spec")
    if plan.get("source_role_issue"):
        args["source_role_issue"] = plan["source_role_issue"]
    elif route_id != "entity_provenance" and len(paths) > 1 + len(extras):
        if any(Path(p).name in ("1r","procs") for p in paths):
            return {"source_role_issue":"Unexpected extra instrument attachment(s) for "+route_id+"; supply only the files required by this action. No spectrum was drawn."}
        raise ValueError("unexpected extra source for " + route_id)
    args.update(zip(extras, paths[1:]))
    if (route_id=="reference_figure_reconstruction" and len(paths)==2
            and Path(paths[0]).suffix.lower() in (".png",".jpeg",".jpg")
            and Path(paths[1]).suffix.lower() in (".csv",".tsv",".xlsx")):
        args.pop("reference_plan",None)
        args["reference_data_source"]=str(paths[1])
        args["source_role_issue"]="已收到参考图与原始数据文件。数据表不是绘图 JSON；请先核定已有表页、坐标列、系列和单位，再由 Agent 生成绑定参考图与原始数值的审定图表方案；不需重新上传，也不从像素推算实验数值。"
    if route_id == "origin_curve_style":
        from route_support import origin_group_palette_intent

        from origin_group_width import bind as bind_width, requested as width_request
        width = width_request(request)
        if width:
            try:
                args["saved_group_width"] = bind_width(width, paths[0] if paths else None,
                    args.get("spec"), plan["workflow"]["artifacts"]["source_1"]["sha256"] if paths else None)
            except (OSError, ValueError, TypeError) as exc:
                args["source_role_issue"] = str(exc)
        intent = origin_group_palette_intent(request) or {}
        if intent.get("issue"):
            args["source_role_issue"] = intent["issue"]
        colors = intent.get("colors")
        if colors:
            args["ordered_group_palette"] = colors
        if colors and paths:
            if Path(paths[0]).suffix.lower() not in {".opj", ".opju"}:
                args["source_role_issue"] = "An ordered native group recolor needs the saved OPJ/OPJU, not a PPTX or table"
            elif args.get("spec"):
                from origin_changes import agree_group_palette

                try:
                    spec = Path(args["spec"])
                    if spec.suffix.lower() != ".json":
                        raise ValueError("The optional group selector must be an Origin edit JSON")
                    supplied = json.loads(spec.read_text("utf-8-sig"))
                    bound = agree_group_palette(supplied, colors,
                                                plan["workflow"]["artifacts"]["source_1"]["sha256"])
                    args["group_selector_source_pinned"] = "source_sha256" in supplied
                    args["declared_group_selector"] = {"graph": bound.get("graph"), "layer": bound.get("layer", 0),
                                                       "datasets": bound["group_palette"]["datasets"]}
                except (OSError, ValueError, TypeError) as exc:
                    args["source_role_issue"] = str(exc)
    if route_id == "native_cube_surface":
        from native_cube_surface import request_level
        try:
            args["volume_level"] = request_level(request)
        except ValueError as error:
            args["cube_boundary"] = str(error)
        display_conditions = re.sub(r"(?:不需要|无需|不要|不|非|without)\s*(?:透明|可旋转|transparency|rotation)", "", request, flags=re.I)
        if re.search(r"透明|translucen|transparen|可旋转|交互.{0,4}三维|rotatable",display_conditions,re.I):
            args["cube_boundary"]="Native Cube output is opaque fixed-view geometry, not a transparent or interactive solid. Select an opaque fixed view or explicitly request a Rendered/Hybrid scene."
    reference_inspection = plan.get("reference_inspection")
    if reference_inspection and reference_inspection.get("portable_sphere_request"):
        args["require_portable_reference"]=True
    if reference_inspection and (reference_inspection.get("chemistry_handoff") or {}).get("require_split_native"):
        args["scheme_split_native"] = True
    if reference_inspection and not args.get("reference_plan") and not args.get("reference_data_source"):
        # A plain reference is an inspection input, not a scientific object plan.
        # Recover the narrowly supported exact flat shapes only; complex artwork
        # returns a useful next-step packet rather than a failed/shallow deck.
        from reference_group_contract import has_list
        if has_list(request):
            args["reference_plan_required"]=True
            reference_inspection["automatic_limit"]="Named native groups require an image-bound reviewed Scene IR with explicit independently editable children."
        elif args.get("require_portable_reference"):
            args["reference_plan_required"]=True
            reference_inspection["automatic_limit"]=reference_inspection["portable_sphere_request"]
        elif (reference_inspection.get("reviewed_oblique_frustum") or {}).get("parameter_model_requested"):
            args["reference_plan_required"] = True
            reference_inspection["automatic_limit"] = "A flat outline is not the requested finite frustum model; supply reviewed endpoint radii, camera, dimensions and appearance."
        elif reference_inspection.get("design_review"):
            args["reference_plan_required"] = True
            reference_inspection["automatic_limit"] = "A literal trace cannot decide what the figure should communicate."
        elif reference_inspection.get("review_enhancement_request"):
            args["reference_plan_required"] = True
            reference_inspection["automatic_limit"] = "Exact flat recovery would ignore the requested change of finish; prepare a reviewed enhancement plan."
        elif reference_inspection.get("chemistry_handoff"):
            args["reference_plan_required"] = True
            reference_inspection["automatic_limit"] = "Flat primitives do not establish molecular identity, bond order or electron flow; review the author source before drawing."
        else:
            from figure_reconstruction import flat_objects
            path = Path(paths[0])
            limit = "JPEG needs an agent-reviewed object plan"
            if path.suffix.lower() == ".png":
                try:
                    args["reference_spec"] = flat_objects(path)
                except ValueError as error:
                    limit = str(error)
            if not args.get("reference_spec") and not args.get("source_role_issue"):
                from apparatus_workflow import automatic
                candidate = automatic(path, request, reference_inspection)
                if candidate:
                    args["reference_spec"] = candidate
                else:
                    args["reference_plan_required"] = True
                    reference_inspection["automatic_limit"] = limit
    if route_id == "xrd_peak_figure":
        from route_support import xrd_peak_figure_parameters
        args["xrd_chart"] = xrd_peak_figure_parameters(request)
    if route_id == "xanes_report":
        from route_support import xanes_report_parameters
        args["xanes"] = xanes_report_parameters(request)
    return args


def _original_lens_csv(plan):
    return (plan["route"]["route"]=="origin_lens" and not plan.get("unsupported_chain")
            and not plan.get("print_request") and not plan.get("source_role_issue")
            and len(plan["sources"])==1 and Path(plan["sources"][0]).suffix.lower()==".csv")


def _lens_parse_issue(plan, message):
    """An input error only. Never mark an ordinary natural request or its defaults as verified."""
    plan["source_binding"]={"mode":"raw_origin_lens_input_error","state":"invalid_supplied_input","input_issue":message}
    plan["route"]["support"]["missing_inputs"]=[message]
    for n in plan["workflow"]["nodes"]:
        if n["action"]=="route:origin_lens":n["metadata"]["support"]["missing_inputs"]=[message]


def _describe_source(plan, args=None, *, reviewed_brief=False):
    route_id = plan["route"]["route"]
    if route_id in SAVED_ORIGIN:
        from origin_saved_request import missing
        binding=_source_args(plan) if args is None else args
        plan["source_binding"]={k:v for k,v in binding.items() if k in ("source","origin_bound","needs_host","source_role_issue")}
        plan["route"]["support"]["missing_inputs"]=missing(route_id,binding)
        return
    if args is None and _original_lens_csv(plan):
        from route_support import raw_spectra_plan
        try:raw_spectra_plan(plan["request"],plan["sources"],route_id)
        except (ValueError,OSError) as error:
            _lens_parse_issue(plan,str(error))
            return
    if route_id=="manuscript_format" and ("行号" in plan["request"] or "逐行编号" in plan["request"]):
        from word_line_start import requested,HELP
        if requested(plan["request"]):
            args=_source_args(plan) if args is None else args;issue=args.get("source_role_issue")
            plan["source_binding"]={"mode":"scoped_line_number_origin","state":"needs_input" if issue else "profile_bound_document_checks_pending",
                                    "executor":"word_line_start.apply","parameters":args.get("line_origin",{}),"boundary":HELP}
            plan["route"]["support"].update(required_inputs=[HELP],missing_inputs=[issue] if issue else [])
            return
    if "velox_image" in plan:
        from velox_image import HELP,BOUNDARY
        a=_source_args(plan) if args is None else args;issue=a.get("source_role_issue")
        plan["source_binding"]={"mode":"velox_calibrated_image","executor":"velox_image.build",
            "state":"needs_input" if issue else "bound_not_executed","input_issue":issue,
            "parameters":a.get("velox_binding",{}),"delivery_boundary":BOUNDARY,
            "source_sha256":plan["workflow"]["artifacts"].get("source_1",{}).get("sha256")}
        plan["route"]["support"].update(required_inputs=[HELP],missing_inputs=[issue] if issue else [],host_boundary=BOUNDARY,
            produces=["Hybrid microscopy.pptx with an embedded raster, native horizontal scale bar and label; measurements.json"])
        return
    if "athena_stored" in plan:
        from athena_stored import HELP, BOUNDARY, summary
        bound=_source_args(plan) if args is None else args
        issue=bound.get("source_role_issue");info=bound.get("athena_inventory",{})
        plan["source_binding"]={"mode":"athena_stored","executor":"athena_stored.run",
            "state":"needs_input" if issue else "bound_not_executed","input_issue":issue,
            "parameters":summary(info),"source_sha256":info.get("source_sha256"),"delivery_boundary":BOUNDARY}
        plan["route"]["support"].update(required_inputs=[HELP],missing_inputs=[issue] if issue else [],
            host_boundary=BOUNDARY,produces=["stored group/channel inventory"] if plan["athena_stored"].get("delivery")=="inventory" else ["exact selected CSV plus stored group/channel receipt"])
        return
    if "vamas_xps" in plan:
        from vamas_xps import HELP, BOUNDARY, summary
        bound=_source_args(plan) if args is None else args
        issue=bound.get("source_role_issue");info=bound.get("vamas_inventory",{})
        plan["source_binding"]={"mode":"vamas_xps","executor":"vamas_xps.run",
            "state":"needs_input" if issue else "bound_not_executed","input_issue":issue,
            "parameters":summary(info),"source_sha256":info.get("source_sha256"),"delivery_boundary":BOUNDARY}
        plan["route"]["support"].update(required_inputs=[HELP],missing_inputs=[issue] if issue else [],
            host_boundary=BOUNDARY,produces=["block/channel inventory"] if plan["vamas_xps"].get("delivery")=="inventory" else ["native XY PPT and exact selected CSV with physical record mapping"])
        return
    if rows:=plan.get("reaction_rows"):
        plan["source_binding"]={"mode":"declared_molecular_reaction_rows","state":"bound_not_executed",
                                "executor":"organic_synthesis.build → organic_arrows.render_mechanism","parameters":rows}
        return
    if kind:=plan.get("tabular_slide"):
        from tabular_slide import XY_HELP,EDGE_HELP,CHART_HELP
        bound=_source_args(plan) if args is None else args
        issue=bound.get("source_role_issue")
        if kind=="independent_native_instrument_pair":
            from native_source_panels import HELP as help_text
        elif kind=="xdi_single_transmission":
            from xdi_native_trace import HELP as help_text
        elif kind=="bruker_processed_1d":
            from bruker_pdata import HELP as help_text
        elif kind=="bruker_raw_scan":
            from bruker_powder import HELP as help_text
        elif kind=="spa_primary":
            from omnic_primary import HELP as help_text
        elif kind=="held_xy":
            from held_xy import HELP as help_text
        else:help_text={"xy":XY_HELP,"edges":EDGE_HELP,"chart":CHART_HELP}[kind]
        plan["source_binding"]={"mode":"tabular_"+kind,"state":"needs_input" if issue else "bound_not_executed",
                                "parameters":bound["tabular_info"],"input_issue":issue,
                                "executor":{"independent_native_instrument_pair":"bound native traces → native_panel_grid.build_grid","xdi_single_transmission":"xdi_native_trace.build → native XY chart","bruker_processed_1d":"bruker_pdata.build → native XY chart","bruker_raw_scan":"bruker_powder.build → native XY chart","spa_primary":"omnic_primary.build → native XY chart","xy":"tabular_slide.build","held_xy":"tabular_slide.build → held_xy.build","edges":"scene_delivery.compile_scene_ir (after reviewed IR)",
                                            "chart":None}[kind]}
        plan["route"]["support"].update(required_inputs=[help_text],missing_inputs=[issue] if issue else [],
                                         host_boundary="Native single-slide .pptx, not a visual reference bundle; no desktop validation.")
        if kind=="independent_native_instrument_pair":
            for node in plan["workflow"]["nodes"]:
                if node["action"]=="route:native_scene":node["metadata"]["support"]=dict(plan["route"]["support"])
        return
    if plan.get("manifest_pair") is not None:
        from quantity_ref_review import BOUNDARY, HELP
        args = _source_args(plan) if args is None else args
        issue = args.get("source_role_issue")
        plan["source_binding"] = {"mode": "declared_quantity_and_field_review", "executor": "quantity_ref_review.run",
                                  "state": "needs_input" if issue else "bound_not_executed",
                                  "parameters": args.get("manifest_pair", {}), "delivery_boundary": BOUNDARY}
        plan["route"]["support"].update(required_inputs=[HELP], missing_inputs=[issue] if issue else [], host_boundary=BOUNDARY)
        return
    if route_id=="origin_lens" and any(Path(f).suffix.lower()==".opju" for f in plan["sources"]):
        binding=_source_args(plan) if args is None else args
        selection,issue=binding.get("saved_lens_range"),binding.get("source_role_issue")
        if selection or issue:
            plan["source_binding"]={"executor":"origin_lens.set_saved_xrange","state":"invalid_supplied_input" if issue else "bound_not_executed",
                    "parameters":selection, "source_sha256":plan["workflow"]["artifacts"].get("source_1",{}).get("sha256") if selection else None,
                    "missing_inputs":[issue] if issue else ["allow_host","new OPJU"],
                    "boundary":"No stored plotting coordinates or native graph verified until a private Origin host opens a copy."}
            plan["route"]["support"].update(missing_inputs=plan["source_binding"]["missing_inputs"],host_boundary=plan["source_binding"]["boundary"])
            return
    if "finite_molecule_file" in plan["route"].get("matched_triggers",()):
        from molecular_file_request import HELP,BOUNDARY
        binding=_source_args(plan) if args is None else args
        issue=binding.get("source_role_issue")
        plan["source_binding"]={"kind":"finite_molecule_file","state":"invalid_supplied_input" if issue and plan["sources"] else
                                "missing_input" if issue else "bound_not_executed","parameters":binding.get("finite_molecule",{}),
                                "missing_inputs":[issue] if issue else ["new .pptx or directory"],"boundary":BOUNDARY}
        plan["route"]["support"].update(required_inputs=[HELP],missing_inputs=plan["source_binding"]["missing_inputs"],host_boundary=BOUNDARY)
        return
    if "declared_method_flow" in plan["route"].get("matched_triggers", ()):
        from method_flow import HELP
        binding = _source_args(plan) if args is None else args
        issue = binding.get("source_role_issue")
        plan["source_binding"] = {"kind":"inline_method_graph", "executor":"method_flow.build",
                                  "state":"needs_input" if issue else "bound_not_executed",
                                  "graph":binding.get("method_flow")}
        plan["route"]["support"].update(required_inputs=[HELP], missing_inputs=[binding.get("source_role_issue","new .pptx")],
            host_boundary="Author-declared, bounded acyclic graph; no scientific inference or live PowerPoint test.")
        return
    if plan.get("local_journal"):
        from journal_local_typography import HELP
        binding = _source_args(plan) if args is None else args
        plan["source_binding"] = {k:binding[k] for k in ("source","companion","local_style") if k in binding}
        scoped = dict(required_inputs=[HELP], missing_inputs=[binding.get("source_role_issue", "new review directory")],
                      host_boundary="Local typography only; main review candidate plus unmodified SI, no Word host or submission clearance.")
        plan["route"]["support"].update(scoped)
        for node in plan["workflow"]["nodes"]:
            if node["action"] == "route:manuscript_format":
                node["metadata"]["support"].update(scoped)
        return
    if route_id in {"word_figure_sync", "origin_peer_style"}:
        binding = _source_args(plan) if args is None else args
        plan["source_binding"] = {k: binding[k] for k in ("source","deck","mode","labels","receipt","peers","target_panel") if k in binding}
        support = plan["route"]["support"]
        support["missing_inputs"] = ([binding["source_role_issue"]] if binding.get("source_role_issue") else
            (["new review directory", "--allow-host for private PowerPoint"] if binding.get("mode") == "review" else
             ["new candidate.docx in approved review directory"] if binding.get("mode") == "candidate" else
             ["new .pptx output", "--allow-host for private Origin, clipboard and PowerPoint"] if binding.get("mode") == "peer_ppt" else
             ["new .opju output", "--allow-host for private Origin"]))
        return
    if plan["route"]["route"] == "word_xanes_briefing":
        binding = _source_args(plan) if args is None else args
        plan["source_binding"] = {k: binding[k] for k in ("source","companion","spectrum","energy_unit","sample_count","ppt_review") if k in binding}
        plan["route"]["support"]["missing_inputs"] = ([binding["source_role_issue"]] if binding.get("source_role_issue") else []) + ["new output directory"]
        return
    if (plan.get("unsupported_chain") and plan["route"]["route"] == "reference_figure_reconstruction"
            and all("input_from" in step for step in plan["unsupported_chain"])):
        stages = plan["unsupported_chain"]
        plan["route"]["support"]["missing_inputs"] = ["Separate saved versions are not bound in a single reconstruction: generate the reviewed original, then edit the indicated prior copy for each version."]
        scope = plan.get("reference_delivery_scope")
        if scope == "original_and_second":
            plan["route"]["support"]["missing_inputs"] = ["Two files were requested: save the reviewed original, then edit the specified native object on that saved copy. No files written. / 原稿和修改稿需分别另存。"]
        if scope == "confirm_requested_files":
            plan["route"]["support"]["missing_inputs"] = ["Clarify which files to return; editing stages are not separate requested deliverables. / 请确认要交付哪些文件；修改步骤不等于交付清单。"]
            if stages[0].get("input_from") == "confirm_named_reference":
                plan["route"]["support"]["missing_inputs"] = ["The named reference does not match the supplied raster; confirm the source before creating either version."]
        elif scope == "final_only":
            plan["route"]["support"]["missing_inputs"] = (["Only the revised copy is requested; edit the saved original and deliver version_2 only. / 先编辑已保存的原稿，仅交付第二版。"] if len(stages)==2 else ["Only the final edited copy is requested; build from the saved intermediates, not the unedited original. / 只交付最终版，但必须先完成中间修改。"])
        plan["route"]["parameters"] = {"unbound_stages": stages, "state": "explicit_interstep_binding_required",
                                       "delivery_scope": scope,
                                       **({"bounded_execution_guide": "references/reviewed-reference-versions.md"} if len(stages)==3 else {}),
                                       **({"optional_pair_binding_guide":"references/reviewed-reference-versions.md"} if len(stages)==2 and scope in ("original_and_second","final_only") else {})}
        return
    if plan.get("unsupported_chain") and plan["route"]["route"] == "scene_workflow":
        # The executor refuses these exact unbound stages before inspecting or
        # compiling a source. Do not suggest the attached JSON is missing.
        from workflow_actions import _missing_parameters
        stages=plan["unsupported_chain"]
        routed=plan["route"]
        routed["support"]["missing_inputs"]=_missing_parameters(
            "route:scene_workflow", {"unsupported_followup":[s["route"] for s in stages]})
        routed["parameters"]={"unbound_stages":stages,"state":"explicit_interstep_binding_required"}
        return
    if not plan.get("unsupported_chain") and (not plan.get("print_request") or plan.get("scoped_edit_print")):
        from source_brief import describe_binding, source_mode
        mode = source_mode(plan)
        if mode:
            discovery = args is None
            if mode == "scene_request" and not discovery:
                return  # Execution uses the same parser followed by the full native guards.
            if discovery:
                try:
                    args = _source_args(plan)
                except ValueError as error:
                    args = {"source_role_issue": str(error)}
            binding = describe_binding(mode, plan, args, inspect_content=discovery,
                                       **({"reviewed_brief":True} if reviewed_brief and mode=="reference_figure_reconstruction" else {}))
            if binding is None:
                return
            plan["source_binding"] = binding
            routed = plan["route"]
            support = routed["support"]
            support.update(required_inputs=binding["required_inputs"], missing_inputs=binding["missing_inputs"],
                           execution_boundary=binding["executor"])
            if mode == "entity_candidate_scan":
                routed["primary"] = routed["entry"] = "scripts/entity_source_scanner.py"
                routed["parameters"] = {}  # pins are already shown once in the binding
                support["host_boundary"] = binding["delivery_boundary"]
            if mode in {"origin_polarization","reviewed_bode_magnitude"}:support["host_boundary"]=binding["delivery_boundary"]
            if mode=="reviewed_bode_magnitude":
                support.update(produces=["one native OPJU"],composition_required=False)
                routed["parameters"]={}
                routed["secondary"]=[]
            if mode=="origin_project_inventory":
                routed["parameters"]={}
                support["host_boundary"]=binding["delivery_boundary"]
            if mode == "origin_embedded_replacement":
                routed["parameters"]={}
                support["host_boundary"]=binding["delivery_boundary"]
            if mode == "particle_repeat_frequencies":
                routed["parameters"] = binding.get("parameters", {})
                routed["documents"] = ["references/visual-micro.md"]
                support["host_boundary"] = binding["delivery_boundary"]
            if mode == "scene_request":
                routed["parameters"] = binding.get("parameters", {})
                support["host_boundary"] = "Source and requested intent only; execution needs a new directory and remains guarded."
            if mode in {"authored_native_scene","native_material_swatch"}:
                routed["parameters"]={}
                support["host_boundary"]=binding["delivery_boundary"]
            if mode=="analysis_jobs_prepare":
                routed["parameters"]=binding.get("parameters",{})
                if "current_time_charge" in plan:
                    support.update(host_boundary=binding["delivery_boundary"],produces=["native I–t chart","signed charge CSV and report"])
                if "condition_mean" in plan:
                    support.update(host_boundary=binding["delivery_boundary"],produces={"csv":["one editable CSV"],"pptx":["one PPTX with native chart and table"],"stdout":["numeric stdout only"]}.get(plan["condition_mean"].get("delivery"),[]))
                if "ordered_xrd_offset_csv" in routed.get("matched_triggers",()):
                    support.update(host_boundary=binding["delivery_boundary"],produces=["one derived offset CSV"])
            if mode == "word_figure_image":
                routed["parameters"] = binding.get("parameters", {})
                routed["documents"] = ["references/manuscript-workflow.md"]
                support["host_boundary"] = binding["delivery_boundary"]
            if mode in {"pdf_type_review","pdf_image_review","word_pdf_figure","word_placed_type"}:
                routed["parameters"]=binding.get("parameters",{})
                routed["documents"]=["references/pdf-review.md"]
                support["host_boundary"]=binding["delivery_boundary"]
            if mode=="saved_panel_order":
                routed["parameters"]=binding.get("parameters",{})
                routed["documents"]=["references/local-editing.md"]
                support["host_boundary"]=binding["delivery_boundary"]
            if mode == "apparatus_move" or binding.get("apparatus_map"):
                routed["parameters"] = binding.get("parameters", {})
                routed["documents"] = ["references/apparatus-map.md"]
                support["host_boundary"] = binding["delivery_boundary"]
            if mode in ("reference_anchor_move","shared_chart_series_edit","chart_source_refresh"):
                routed["parameters"]=binding.get("parameters",{})
                routed["documents"]=["references/local-editing.md"]
                support["host_boundary"]=binding["delivery_boundary"]
            if mode == "optical_liquid_edit":
                routed["parameters"]=binding["parameters"]
                routed["documents"]=["references/optical-layers.md","references/local-editing.md"]
                support["host_boundary"]="Read-only native role binding; execution writes a new PPTX and changes only target RGB values."
            if mode == "native_label_edit":
                routed["parameters"]=binding["parameters"]
                routed["documents"]=["references/local-editing.md"]
                support["host_boundary"]=(binding["delivery_boundary"] if {"move_mm","script_digit","named_slide_title"}.intersection(binding["parameters"]) else
                                          "Inspect a single saved native text box; only explicitly supplied glyphs and requested native script runs change.")

            if mode in ("portable_sphere_edit","portable_sphere_issue"):
                routed["parameters"]=binding.get("parameters",{})
                routed["documents"]=["references/portable-native-spheres.md","references/local-editing.md"]
                support["host_boundary"]="Opt-in new sphere plans; read-only verification, no geometry replay on the editing host."
            if mode=="reference_figure_reconstruction" and binding.get("parameters",{}).get("portable_spheres"):
                routed["parameters"]=binding["parameters"]
                routed["documents"]=["references/figure-reconstruction.md","references/portable-native-spheres.md"]
            if mode == "native_shape_fill":
                routed["parameters"]=binding["parameters"]
                routed["documents"]=["references/local-edit-quick.md" if "pigment_group" in binding["parameters"] else "references/local-editing.md"]
                support["host_boundary"]=binding["delivery_boundary"] if {"gradient_stop","ruled_ordinal","plain_ordinal","pigment_group"}.intersection(binding["parameters"]) else "Inspect each explicitly named solid RGB fill; execution changes only those existing colour values in one new PPTX."
            if mode == "scoped_word_text_revision":
                routed["parameters"]=binding.get("parameters",{})
                routed["documents"]=["references/tracked-edits.md"]
                support["host_boundary"]=binding["delivery_boundary"]
            if mode == "origin_xrd_candidate_cards":
                routed["parameters"] = binding.get("parameters", {})
                routed["documents"] = ["references/xrd-phases.md"]
                support["host_boundary"] = binding["delivery_boundary"]
            if mode in {"origin_grouped_raw", "origin_saved_group_palette", "origin_saved_group_width"}:
                routed["parameters"]=binding.get("parameters",{})
                routed["documents"]=["references/origin-curves.md","references/origin-changes.md"]
                support["host_boundary"]=binding["delivery_boundary"]
            if mode in {"native_grouping","native_layer_order","native_mesh_edge","native_chart_line"}:
                routed["parameters"]=binding.get("parameters",{});routed["documents"]=["references/local-editing.md"]
                support["host_boundary"]=binding["delivery_boundary"]
            if mode == "native_group_move":
                routed["parameters"]=binding["parameters"]
                routed["documents"]=["references/local-editing.md"]
                support["host_boundary"]="Only the whole native group offset moves; cross-boundary attached connectors are not rerouted."
            if mode in {"named_organic_events", "saved_electron_relink"}:
                routed["parameters"] = binding.get("parameters", {})
                routed["documents"] = ["references/organic-electrons.md", "references/organic-synthesis.md"]
                support["host_boundary"] = binding["delivery_boundary"]
            if mode == "native_arrow_edit":
                routed["parameters"]=binding["parameters"]
                routed["documents"]=["references/local-editing.md"]
                support["host_boundary"]="Read actual arrow and attachment properties; execution changes only the requested stroke attribute in a new PPTX."
            if mode in {"explicit_joint_lint","explicit_single_lint"}:
                if mode=="explicit_single_lint":routed["parameters"]={}  # no generic apply-styles or main+SI plan
                routed["parameters"].update(binding.get("parameters",{}))
                support["host_boundary"]=binding["delivery_boundary"]
            if mode == "native_panel_grid":
                routed["primary"] = routed["entry"] = "scripts/scientific_ppt.py"
                routed["required_mode"] = "native"
                support["produces"] = ["one PPTX page with ordered native panel groups"]
                for ranked in routed.get("suggestions", ()):
                    if ranked.get("route") == routed["route"]:
                        ranked.update(primary=routed["primary"], required_mode="native")
                routed["documents"] = ["references/graphical-abstract.md"]
                support["host_boundary"] = binding["delivery_boundary"] if any(k in binding.get("parameters", {}) for k in ("source_pages","reference_layout")) else "Ordered one-slide PPTX sources; original objects stay editable. No host starts in discovery."
            for node in plan["workflow"]["nodes"]:
                if node["action"] == "route:" + routed["route"]:
                    node["metadata"]["entry"] = routed["primary"]
                    node["metadata"]["support"].update(required_inputs=support["required_inputs"], missing_inputs=support["missing_inputs"],
                                                      host_boundary=support["host_boundary"])


def plan_request(request: str, *, limit: int = 8, sources=None,
                 entity_labels=None, entity_aliases=None) -> dict:
    plan = _discover(request, limit=limit, sources=sources, entity_labels=entity_labels, entity_aliases=entity_aliases)
    _describe_source(plan)
    return plan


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


@inspection_scope()
def run_request(request, *, sources=(), destination=None, operations=None, allow_host=False, assemble=False, renderer=None, brief=False):
    """Run the primary task with frozen inputs in user-supplied order."""
    plan = _discover(request, sources=sources)
    request = plan.get("source_request", request)
    paths = plan["sources"]
    route_id = plan["route"]["route"]
    if plan.get("unsupported_chain"):
        stages = plan["unsupported_chain"]
        for node in plan["workflow"]["nodes"]:
            if node["action"].startswith("route:"):
                node["metadata"]["execution"] = {"unsupported_followup": [step["route"] for step in stages]}
        state = execute_plan(plan)
        if plan.get("reference_delivery_scope") == "confirm_requested_files":
            state["delivery_scope"] = {"state":"confirm_requested_files", "message":
                "Do not substitute the original for the requested edits. Confirm which saved files to return. / 不以原稿代替修改稿；请确认要交付哪些版本。"}
            state["requested_deliverables"] = []
        elif plan.get("reference_delivery_scope") == "final_only":
            state["delivery_scope"] = {"state":"final_only","required_work_versions":[s["version"] for s in stages]}
            state["requested_deliverables"] = [dict(stages[-1], status="pending", path=None)]
        else:
            state["requested_deliverables"] = [dict(step, status="pending", path=None) for step in stages]
        return state
    args = _source_args(plan)
    if plan["route"].get("source_context")=="reviewed_bode_magnitude" and (operations is not None or assemble or renderer):
        args["source_role_issue"]="One native Bode OPJU only; no extra edits, assembly or renderer"
        operations,assemble,renderer=None,False,None
    if plan["route"].get("source_context")=="provided_vector_svg" and (
            (destination and Path(destination).suffix and Path(destination).suffix.lower()!=".pptx")
            or operations is not None or allow_host or assemble or renderer):
        args["source_role_issue"]="SVG 原样转换只输出新 PPTX 或无后缀目录，不附加编辑、组装或宿主操作。"
        destination,operations,allow_host,assemble,renderer=None,None,False,False,None
    if args.get("explicit_lint_part") and (destination or operations is not None or allow_host or assemble or renderer):
        args["source_role_issue"]="单稿只读核查不修改稿件、刷新域或启动宿主；使用 stdout，或明确另存 --audit-json。"
        destination,operations,allow_host,assemble,renderer=None,None,False,False,None
    if "exact_object_name" in plan["route"].get("parameters",{}) and (destination or operations is not None or allow_host or assemble or renderer):
        args["source_role_issue"]="Exact saved-name lookup returns locations on stdout only; no edit, output, assembly, renderer or host."
        destination,operations,allow_host,assemble,renderer=None,None,False,False,None
    if plan.get("bound_scale_edit") and (operations is not None or allow_host or assemble or renderer):
        args["source_role_issue"]="Only one saved physical scale is bound; no assembly, extra edits, renderer or host actions"
        operations,allow_host,assemble,renderer=None,False,False,None
    if args.get("line_origin") and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="Only the line-number origin is authorized; no additional edits, host actions or renderer"
        operations,assemble,renderer,allow_host=None,False,None,False
    if plan.get("reaction_rows") and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="Build only the supplied ordinary molecular reaction rows; do not combine host or extra edit operations"
        operations,allow_host,assemble,renderer=None,False,False,None
    if plan.get("tabular_slide") and (operations is not None or allow_host or assemble or renderer):
        args["source_role_issue"]="Tabular native slide does not support extra edits, assembly or desktop execution"
        operations,allow_host,assemble,renderer=None,False,False,None
    if plan.get("vtk_profile_request") is not None and (allow_host or operations is not None or renderer is not None):
        args["source_role_issue"] = "已明确不启动 Origin；只交付无桌面剖面 PPT，不接受宿主、渲染或额外编辑选项。"
        allow_host,operations,renderer = False,None,None
    if route_id=="xrd_candidate_report" and (destination is not None or operations is not None or allow_host or assemble or renderer):
        args["source_role_issue"]="Read-only XRD: use stdout or --audit-json NEW.json; no host, figure, edit or renderer."
        destination,operations,allow_host,assemble,renderer=None,None,False,False,None
    if plan.get("manifest_pair") is not None and (destination is not None or operations is not None or allow_host or assemble or renderer):
        args["source_role_issue"] = "This bounded manifest review accepts no destination, host, renderer or edits"
        destination, operations, allow_host, assemble, renderer = None, None, False, False, None
    if (plan.get("pdf_image_review") or plan.get("word_pdf_figure") or plan.get("word_placed_type")) and (destination is not None or operations is not None or allow_host or assemble or renderer):
        args["source_role_issue"] = "This bound print audit only returns a report; no destination, host, renderer or edits"
        destination, operations, allow_host, assemble, renderer = None, None, False, False, None
    if (plan.get('native_panel_edit') or {}).get('preserve_other_content') and (operations is not None or assemble or renderer or allow_host):
        args['source_role_issue']='The specified panel fill is the only change; do not add other operations or a host/render override'
        operations,assemble,renderer,allow_host=None,False,None,False
    if (plan.get("native_panel_edit") or {}).get("background"):
        from native_panel_grid import panel_operations
        if operations is not None or assemble or renderer or allow_host:
            args["source_role_issue"]="Do not combine a panel background-only change with other operations, assembly or a renderer"
            operations,assemble,renderer,allow_host=None,False,None,False
        else:
            operations=panel_operations(paths[0],plan["native_panel_edit"])
            if not operations:args["source_role_issue"]="Need a unique full-frame native panel backdrop with an editable solid RGB fill; preserve inherited paper, gradients and theme colors rather than guessing"
    if (plan.get("native_panel_grid") or {}).get("source_pages") and (operations is not None or assemble or renderer or allow_host):
        args['source_role_issue']='Do not combine explicit slide selection with other edits, host execution, renderer or assembly overrides'
        operations,assemble,renderer,allow_host=None,False,None,False
    if (plan.get("native_label_edit") or {}).get("named_slide_title") and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="One saved slide title edit cannot include extra operations, assembly, a renderer or host authorization"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "text_equals" in (plan.get("native_label_edit") or {}) and (assemble or renderer or (allow_host and not plan.get("print_request"))):
        args["source_role_issue"]="A literal text-box edit does not assemble, render or start an unrelated host"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "within_group" in (plan.get("native_shape_fill") or {}) and (assemble or renderer or (allow_host and not plan.get("print_request"))):
        args["source_role_issue"]="A saved group-member fill cannot include assembly or unrelated renderer/host options"
        operations,assemble,renderer,allow_host=None,False,None,False
    if (plan.get("native_shape_fill") or {}).get("preserve_others") and (assemble or renderer or allow_host):
        args["source_role_issue"]="单对象改色不同时组装、渲染或启动宿主。"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "pigment_group" in (plan.get("native_shape_fill") or {}) and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="组内换色不接受额外操作、宿主或渲染选项。"
        operations,assemble,renderer,allow_host=None,False,None,False
    if (plan.get("native_shape_fill") or {}).get("gradient_stop") and (assemble or renderer or allow_host):
        args["source_role_issue"]="A single native gradient stop edit cannot include assembly, a renderer or a host action"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "within_group" in (plan.get("native_label_edit") or {}) and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="One group-member label edit cannot include external operations, assembly, renderer or host options"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "script_digit" in (plan.get("native_label_edit") or {}) and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="A one-run digit edit cannot include external operations, assembly, renderer or host options"
        operations,assemble,renderer,allow_host=None,False,None,False
    if (args.get("polarization_binding") or {}).get("instrument") and (operations is not None or assemble or renderer):
        args["source_role_issue"]="Instrument trace delivery does not include additional actions, assembly or a renderer"
        operations,assemble,renderer=None,False,None
    if plan.get("chart_source_refresh") and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="A source-table revision cannot include external operations, assembly, renderer or host options"
        operations,assemble,renderer,allow_host=None,False,None,False
    if (plan.get("native_grouping") or plan.get("native_layer_order") or plan.get("native_mesh_edge") or plan.get("native_chart_line")) and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="A scoped native edit cannot include other operations, assembly, renderer or host authorization"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "velox_image" in plan and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="Velox image export does not support extra operations, assembly or a host override"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "athena_stored" in plan and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="Stored Athena arrays require no host or extra operation"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "vamas_xps" in plan and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="VAMAS inventory/plot does not authorize host, external edits or extra rendering"
        operations,assemble,renderer,allow_host=None,False,None,False
    if ("current_time_charge" in plan or "condition_mean" in plan) and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="A source-bound arithmetic request cannot include host, edit, render or assembly flags" if "current_time_charge" in plan else "An exact conditional mean cannot include host, edit, render or assembly flags"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "ordered_xrd_offset_csv" in plan["route"].get("matched_triggers",()) and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="Offset-CSV-only does not allow host, edit, render or assembly flags"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "finite_molecule_file" in plan["route"].get("matched_triggers",()) and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="Finite molecule conversion cannot combine external rendering, host execution, assembly or additional operations"
        operations,assemble,renderer,allow_host=None,False,None,False
    if "declared_method_flow" in plan["route"].get("matched_triggers", ()) and (operations is not None or assemble or renderer or allow_host):
        args["source_role_issue"]="流程图不包含其他改写、组装、渲染器覆盖或主机执行。"
        operations, assemble, renderer, allow_host = None, False, None, False
    if route_id in SAVED_ORIGIN and (operations is not None or assemble or renderer):
        args["source_role_issue"]="不混合执行额外修改、组装或渲染。"
        operations,assemble,renderer=None,False,None
    if (plan.get("local_journal") or "word_figure_image" in args or route_id in {"word_figure_sync", "origin_peer_style"}) and (operations is not None or assemble or renderer):
        args["source_role_issue"] = "Unsupported extra operations, assembly or renderer override; no staged work will run"
        operations, assemble, renderer = None, False, None
    if {"authored_native_scene","native_material_swatch"}.intersection(plan["route"].get("matched_triggers",())) and (operations is not None or assemble or renderer):
        args["source_role_issue"]="An as-is native scene export cannot apply extra operations, assembly or renderer overrides"
        operations,assemble,renderer=None,False,None
    if route_id=="origin_embedded_replacement" and (operations is not None or assemble or renderer):
        args["source_role_issue"]="Only one existing Origin pair replacement is bound; remove other edit/build options"
        operations=None
    if args.get("saved_lens_range") and (operations is not None or assemble or renderer):
        args["source_role_issue"] = "只绑定一处原生取样圈横轴区间；混合操作不部分执行。"
        operations, assemble, renderer = None, False, None
    if brief and route_id == "entity_provenance":
        args["brief_entity_evidence"] = True
    _describe_source(plan,args)
    from workflow_actions import _READ_ONLY, _is_patch
    reference_inspection = plan.get("reference_inspection")
    if paths and route_id in {"origin_lens", "origin_spectra"} and not args.get("candidate_cards_request"):
        # Raw experimental data needs no user-written JSON: the table's columns
        # decide XANES vs XRD and the request text supplies the phases,
        # substrate, radiation, question or energy window.  JSON specs and
        # OPJU projects are left on their existing paths (plan is None).
        from route_support import ExplicitLensWindowError, raw_spectra_plan

        try:
            raw = raw_spectra_plan(request, paths, route_id)
        except (ValueError,OSError) as error:
            if _original_lens_csv(plan):
                _lens_parse_issue(plan,str(error))
            elif not isinstance(error,ExplicitLensWindowError):
                raise  # other sources and XRD retain their existing contracts
            args["source_role_issue"] = str(error)
        else:
            if raw:
                args.update(raw)
    if plan.get("joint_journal"):
        from journal_library import profile
        from route_support import joint_journal_scope

        args.update(joint_journal=True, journal_request=request, profile=profile(request, part="main"),
                    journal_scope_issue=joint_journal_scope(args.get("review_request", request), plan["route"]["parameters"]))
    elif route_id == "manuscript_lint" and not args.get("spec"):
        from journal_library import lint_profile
        from journal_document_roles import lint_text

        request = lint_text(plan["request"])
        args["profile"] = lint_profile(request, part=args.get("explicit_lint_part") or ("main" if args.get("companion") else None)) if args.get("explicit_lint_part")!="conflict" else None
        if args.get("profile") and args.get("companion"):
            args["profile"]["supplement_spec"] = lint_profile(request, part="si")
    elif route_id == "manuscript_format" and not args.get("spec"):
        from manuscript_spec import journal_profile

        args["profile"] = journal_profile(request)
    if (route_id == "scientific_data_plot" and "spectral_overlay_without_inset" in plan["route"].get("matched_triggers", [])
            and paths and Path(paths[0]).suffix.lower() not in {".json"}):
        args["raw_overlay_needs_spec"] = True
    if route_id == "microscopy" and paths and Path(paths[0]).suffix.lower() == ".pptx":
        from route_support import microscopy_inspect_only

        args["scale_intent"] = "inspect" if microscopy_inspect_only(request) else "apply"
    if route_id == "figure_print":
        # Print width, dpi, formats and slides stated in the request text (an
        # optional spec JSON second source overrides them in the handoff).
        from route_support import figure_print_parameters

        stated = (plan["saved_figure_print"].get("options",{}) if "saved_figure_print" in plan
                  else figure_print_parameters(request))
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
    if assemble and not args.get("raw_micrograph") and not args.get("bound_scale_edit"):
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
    scoped_edit=next((k for k in _SCOPED_EDITS if plan.get(k)),None)
    if scoped_edit and paths and destination:
        if scoped_edit=="native_shape_fill" and plan[scoped_edit].get("plain_ordinal") and not args.get("source_role_issue"):
            from plain_ordinal_fill import check_output
            try:check_output(paths[0],destination,plan[scoped_edit])
            except ValueError as exc:args["source_role_issue"]=str(exc)
        bound=args.get("operations")
        if scoped_edit=="native_shape_fill" and operations is not None and bound:
            from named_shape_fill import equivalent_explicit
            if equivalent_explicit(operations,args["native_shape_fill_binding"]):operations=bound
        if operations is not None and operations!=bound and not args.get("source_role_issue"):
            args["source_role_issue"]=("Explicit operations conflict with the scoped optical liquid edit" if plan.get("optical_liquid_edit")
                                      else "Explicit operations conflict with the named label edit" if plan.get("native_label_edit")
                                      else "Explicit operations conflict with the saved mixed-panel order" if plan.get("saved_panel_order")
                                      else "Explicit operations conflict with the named group move" if plan.get("native_group_move")
                                      else "Explicit operations conflict with the named shape fill edit" if plan.get("native_shape_fill")
                                      else "Explicit operations conflict with the portable sphere edit" if plan.get("portable_sphere_edit")
                                      else "Explicit operations conflict with the named arrow stroke edit")
        operations=bound if not args.get("source_role_issue") else None
    elif operations is None and paths and destination and route_id == "localized_style_edit":
        if plan.get('native_panel_edit'):
            from native_panel_grid import panel_operations
            operations=panel_operations(paths[0],plan['native_panel_edit'])
            if not operations:args['source_role_issue']='Select a unique named solid-fill native object inside the specified assembled panel; no changes made'
        else:
            operations = _named_atom_edit(request, paths[0])
    if not scoped_edit and operations is None and paths and route_id == "scientific_text_formatting" and _is_patch(route_id, paths[0]):
        match = re.fullmatch(
            r"(?:请)?(?:把|将)第([1-9]\d*)页的?[“\"]([^”\"\n]+)[”\"]改为"
            r"([A-Za-z0-9()+−-]*(?:[_^]\{[A-Za-z0-9+−-]+\}[A-Za-z0-9()+−-]*)+)"
            r"[，,]使用原生上下标[。.]?", request.strip())
        if match:
            operations = [{"slide": int(match[1]), "name": match[2], "formula": match[3]}]
    if plan.get('shared_chart_series_edit') and (operations is not None or assemble or allow_host):
        args['source_role_issue']='Do not combine a scoped shared-series edit with other operations, assembly or host execution'
        operations=None
    if plan.get("apparatus_move") and (operations is not None or assemble or allow_host or renderer):
        args["source_role_issue"] = "An apparatus move is an isolated host-free operation"
        operations = None
    if plan.get('reference_anchor_move') and (operations is not None or assemble or allow_host):
        args['source_role_issue']='Do not combine an anchored source refresh with native operations, assembly or host execution'
        operations=None
    if operations is not None and not plan.get("source_role_issue"):
        if not _is_patch(route_id, args.get("source")) or len(paths) > 1:
            raise ValueError("operations require a native PPTX edit route")
        args["operations"] = operations
    if args.get("repeat_distribution") and (assemble or (destination and Path(destination).suffix)):
        args["source_role_issue"] = "Separate frequencies produce a new directory of tables and an Origin request, not a PPTX or a native Origin project"
    if allow_host:
        args["allow_host"] = True
    followup = plan.get("print_request")
    print_args = {}
    continuation = None
    print_issue = None
    if followup:
        from route_support import figure_print_parameters

        # A second print job consumes the verified output of the first, never the original.
        try:
            if "scoped_edit_print" in plan:
                scope = plan["scoped_edit_print"]
                if "issue" in scope: raise ValueError(scope["issue"])
                print_options = scope["options"]
            else:
                print_options = figure_print_parameters(followup)
        except ValueError as exc:
            print_options = {}
            print_issue = f"印刷参数需要确认：{exc}"
        print_args = {"source_artifact":"result_1", "figure_print":print_options, "allow_host":bool(allow_host)}
        if print_issue:
            print_args["source_role_issue"] = print_issue
        if not destination:
            print_args["missing_pptx_destination"] = True
        elif not print_issue:
            from print_continuation import PrintContinuation

            continuation = PrintContinuation(destination, plan["workflow"], request, args, print_args["figure_print"])
            args["destination"] = str(continuation.deck)
            print_args["destination"] = str(continuation.export)
            print_issue = continuation.bind(plan["workflow"])
            if continuation.reused:
                print_args["resumed_print_input"] = True
            if print_issue:
                print_args["source_role_issue"] = print_issue
        if (route_id not in _PPTX_PRINT_PRODUCERS
                or (route_id == "microscopy" and args.get("scale_intent") != "apply")
                or (route_id == "template_style" and (args.get("template_style") or {}).get("mode")
                    not in {"learn-apply", "apply", "reuse-master"})):
            print_args["missing_pptx_destination"] = True
    for node in plan["workflow"]["nodes"]:
        if node["id"] == "route_2_figure_print":
            node["metadata"]["execution"] = print_args
        elif node["action"].startswith("route:"):
            node["metadata"]["execution"] = args
        elif node["action"] == "resolve_entities":
            node["metadata"]["skip_scan"] = True
    state = execute_plan(plan)
    if (args.get("native_grouped_raw") or {}).get("reader_dependency") and state["status"] == "needs_input":
        state["dependency"] = args["native_grouped_raw"]["reader_dependency"]
    if reference_inspection and args.get("reference_plan_required"):
        state["reference_inspection"] = reference_inspection
    if followup:
        if continuation is not None:
            continuation.finish(state, print_issue)
        state["requested_deliverables"] = [
            {"kind": kind, "status": state["nodes"][i + 2]["status"],
             "path": state["artifacts"].get("result_" + str(i + 1), {}).get("path")}
            for i, kind in enumerate(plan["requested_deliverables"])]
    if plan.get("joint_journal"):
        published = state["artifacts"].get("result_1", {}).get("metadata", {}).get("report", {})
        status = "succeeded" if published.get("files") else "failed" if state["status"] == "failed" else "pending"
        state["requested_deliverables"] = [
            {"kind": kind, "status": status,
             "path": str(Path(args["destination"]) / name) if status == "succeeded" else None}
            for kind, name in (("formatted_main", "main.docx"), ("unchanged_si", "SI.docx"),
                               ("joint_lint_report", "journal-review.json"))]
    state["metadata"]["advisory"] = state["plan_only"]
    state["metadata"]["execution_ready"] = state["execution_ready"]
    return state


def _saved_xanes_brief(report):
    """Keep interpretation, counts and bounds when full crossings were saved."""
    result = dict(report)
    summaries = []
    for crossing in report["crossings"]:
        events = crossing["events"]
        summary = {k: v for k, v in crossing.items() if k != "events"}
        summary["event_count"] = len(events)
        summary["up_count"] = sum(event["direction"] == "up" for event in events)
        summary["down_count"] = len(events) - summary["up_count"]
        summary["events"] = events if len(events) <= 6 else events[:3] + events[-3:]
        summary["events_omitted"] = len(events) - len(summary["events"])
        summaries.append(summary)
    result["crossings"] = summaries
    result["details"] = "Full ordered crossings are in the saved audit_json."
    return result


def _brief_result(state):
    artifact = state["artifacts"].get("result_1")
    if (artifact and state["metadata"]["route"] == "manuscript_lint"
            and isinstance(artifact.get("metadata", {}).get("report"), dict)):
        from manuscript_lint_brief import compact
        meta = artifact["metadata"]
        artifact = dict(artifact, metadata=dict(meta, report=compact(meta["report"])))
    if artifact and state["metadata"]["route"]=="xrd_candidate_report":
        from xrd_readonly import brief
        meta=artifact["metadata"]
        artifact=dict(artifact,metadata=dict(meta,report=brief(meta["report"])))
    if artifact and state["metadata"]["route"] == "entity_provenance":
        meta = artifact["metadata"]
        if meta["report"].get("schema") == "scientific-entity-source-scan-v1":
            from entity_provenance_brief import compact
            artifact = dict(artifact,metadata=dict(meta,report=compact(meta["report"])))
    if artifact and state["metadata"]["route"] == "figure_source_inspection":
        meta = dict(artifact["metadata"])
        report = dict(meta["report"])
        lookup=report.get("exact_name_lookup")
        if lookup and len(lookup["matches"])>12:
            report["exact_name_lookup"]=dict(lookup,matches=lookup["matches"][:12],omitted_matches=len(lookup["matches"])-12,
                                              details="Omit --brief for every match on stdout; never pick the first duplicate.")
        if "slides" in report:
            report["slides"] = [
                {"slide": page["slide"], "objects": len(page["shapes"]),
                 "origin": ([obj["name"] for obj in page["object_structure"]["packaged_compound_objects"]
                             if (obj["program"] or "").lower().startswith("origin")] if "object_structure" in page else
                            [row["name"] for row in page["shapes"]
                             if row.get("ole", {}).get("prog_id", "").lower().startswith("origin")]),
                 "ellipses": [row["name"] for row in page["shapes"] if row.get("geometry") == "ellipse"
                              and row["type"] == "sp"],
                 "pictures": sum(row["type"] == "pic" for row in page["shapes"]),
                 **({"groups":page["object_structure"]["groups"],
                     "custom_paths":len(page["object_structure"]["custom_path_shapes"]),
                     "native_shapes":page["object_structure"]["native_shapes"],
                     "native_text_shapes":page["object_structure"]["native_text_shapes"],
                     "connectors":page["object_structure"]["connectors"],
                     "declared_ole_frames":page["object_structure"]["declared_ole_frames"],
                     "packaged_compound_objects":page["object_structure"]["packaged_compound_objects"],
                     "chart_frames":page["object_structure"]["chart_frames"],
                     "table_frames":page["object_structure"]["table_frames"],
                     "slide_hidden":page["object_structure"]["slide_hidden"],
                     **({"unresolved_alternate_shape_containers":page["object_structure"]["unresolved_alternate_shape_containers"]}
                        if "unresolved_alternate_shape_containers" in page["object_structure"] else {})}
                    if "object_structure" in page else {})}
                for page in report["slides"]]
            if "editability_boundary" in report:
                # Full mode keeps every name. Short inventories must not expand every
                # generic ellipse in an atom cloud, especially on unrequested pages.
                for item,page in zip(report["slides"],meta["report"]["slides"]):
                    names=item["ellipses"]
                    if len(names)>6:
                        item.update(ellipse_count=len(names),ellipse_names_omitted=len(names)-6,
                                    ellipses=names[:3]+names[-3:])
                    for key in ("chart_frame_examples","picture_examples"):
                        if key in page["object_structure"]:item[key]=page["object_structure"][key]
            report["details"] = ("For exact per-shape IDs, parent groups and all names, add --audit-json NEW.json to the same read-only --brief --execute call, or omit --brief; "
                                 "origin_figures.py inspect SOURCE --full separately checks embedded project/EMF streams"
                                 if "editability_boundary" in report else
                                 "edit_native.py inventory SOURCE --slide N, origin_figures.py inspect SOURCE --full")
        artifact = dict(artifact, metadata=dict(meta, report=report))
    if artifact and artifact.get("path"):
        meta = dict(artifact["metadata"])
        report = meta.get("report")
        if (state["metadata"]["route"] == "xrd_peak_figure" and isinstance(report, dict)
                and report.get("backend") == "native_pptx_xy_chart"):
            # Use the builder's reopened native workbook/label evidence. It has already
            # published the complete screen beside the deck; don't ask for a second run.
            book = report["workbook_readback"]["measured_xrd"]
            report = {**{k: report[k] for k in ("backend", "source_sha256", "source_rows",
                    "source_order_preserved", "visual_validation", "review_required")},
                "workbook_rows": book["rows"], "cache_and_workbook_rows_match": book["cache_and_workbook_rows_match"],
                "observed_peaks": len(report["screening"]["peaks"]), "native_labels_added": len(report["labels"]),
                "phase_confirmation": report["screening"]["assessment"]["confirmation"],
                "report_file": "xrd-report.json", "details": "Complete evidence in report_file beside the delivered PPTX."}
            meta["report"] = report
            artifact = dict(artifact, metadata=meta)
        if isinstance(report,dict) and "finite_molecule" in report:
            report={k:report[k] for k in ("mode","object_count","finite_molecule") if k in report}
            meta["report"]=report;artifact=dict(artifact,metadata=meta)
        if (isinstance(report,dict) and report.get("mode")=="source_bound_micrograph"
                and ((report.get("calibration") or {}).get("kind")=="OME_XML_2016_06" or "OME-TIFF" in (report.get("calibration_warning") or ""))):
            report={k:report[k] for k in ("mode","delivery_mode","source_sha256","size_px","calibration","calibration_warning",
                                           "roi_px","bar_requested","bar_nm","calibration_boundary","host_validation") if k in report}
            meta["report"]=report;artifact=dict(artifact,metadata=meta)
        if isinstance(report,dict) and "material_swatch" in report:
            report={k:report[k] for k in ("mode","object_count","material_swatch") if k in report}
            meta["report"]=report;artifact=dict(artifact,metadata=meta)
        svg_features=("compound_fills","affine_stroke_outlines","svg_opacity","svg_point_caps","svg_dashed_strokes","source_gradient_approximation","svg_static_classes","svg_intrinsic_viewport")
        if (isinstance(report,dict) and state["metadata"]["route"]=="scene_compile"
                and any(k in report for k in svg_features)):
            report={k:report[k] for k in ("mode","object_count","source_svg_sha256",*svg_features,
                    "svg_source_retention","sidecar_required","sidecar_object_count") if k in report}
            meta["report"]=report;artifact=dict(artifact,metadata=meta)
        if isinstance(report,dict) and "emf_native" in report:
            report={k:report[k] for k in ("mode","object_count","emf_native","sidecar_required",
                    "sidecar_object_count") if k in report}
            meta["report"]=report;artifact=dict(artifact,metadata=meta)
        if isinstance(report,dict) and "authored_native_export" in report:
            report={k:report[k] for k in ("mode","object_count","authored_native_export","sidecar_required",
                    "sidecar_object_count") if k in report}
            meta["report"]=report
            artifact=dict(artifact,metadata=meta)
        # An optional final-PDF handoff must not evict the already useful
        # panel order and source evidence from a previously compact brief.
        sized=({k:v for k,v in report.items() if k!="print_type_review"}
               if isinstance(report,dict) and report.get("mode")=="native_publication_grid" else report)
        if isinstance(report, dict) and len(json.dumps(sized, ensure_ascii=False)) > 1600:
            summary = {k: report[k] for k in (
                "slides", "molecules", "backend", "visual_validation", "editability", "review_required", "scene_review", "structure_review", "view_review", "path_review", "render_review"
            ) if k in report}
            if (state["metadata"]["route"]=="localized_style_edit" and len(report.get("changes",[]))>=2
                    and all(c.get("fields")==["fill_rgb"] for c in report["changes"])):
                # The 1,600-byte general summary must not erase edited identities
                # or an existing scientific/Office warning for a larger quoted set.
                summary.update({k:report[k] for k in ("source_sha256","output_sha256","changed_parts","changes",
                                    "validation","untouched_parts","limitations") if k in report})
            if report.get("backend")=="scene_ir" and report.get("required_labels"):
                verified=(report.get("quality_gate") or {}).get("native_labels")
                if verified:
                    ids=verified["verified_ids"]
                    summary["native_labels"]={"verified_count":len(ids),"id_examples":ids[:4],"visibility":verified["visibility"]}
            if "native_text_boundary" in report:summary["native_text_boundary"]=report["native_text_boundary"]
            if "native_gradient_stop" in report:summary["native_gradient_stop"]=report["native_gradient_stop"]
            if "shared_opaque_depth" in report:summary["shared_opaque_depth"]=report["shared_opaque_depth"]
            if any(k in (report.get("face_paint") or {}) for k in ("centered_radial_count","unresolved_ellipse_count")):
                summary["face_paint"]={k:report["face_paint"][k] for k in ("centered_radial_count","radial_id_examples","unresolved_ellipse_count","unresolved_id_examples","audit","audit_sha256") if k in report["face_paint"]}
            if report.get("method_flow"):
                summary.update({k:report[k] for k in ("node_count","edge_count","conditions","order","graph","native_reopened","boundary")})
            if "review_copy" in report:
                summary["review_copy"] = report["review_copy"]
                if "typography_source" in report["format"]:
                    summary["typography_source"] = report["format"]["typography_source"]
                summary["journal_checks"] = {role: {k: item[k] for k in ("spec","status","summary")}
                    for role, item in (("main",report["lint"]), ("si",report["lint"]["companion"]))}
            if state["metadata"]["route"]=="analysis_jobs_prepare" and ("arithmetic_mean" in report or "group_summaries" in report):summary.update(report)
            if state["metadata"]["route"]=="analysis_jobs_prepare" and report.get("delivery")=="offset_csv_only":
                offsets=report["ordered_offsets"]
                summary.update({k:v for k,v in report.items() if k!="ordered_offsets"})
                summary.update(ordered_offsets=offsets[:8],series_count=len(offsets),omitted_offsets=max(0,len(offsets)-8))
            if state["metadata"]["route"] == "analysis_jobs_prepare" and "wt_condition_summary" in report:
                summary["wt_condition_summary"] = report["wt_condition_summary"]
            if state["metadata"]["route"] == "analysis_jobs_prepare" and "peak_fit_summary" in report:
                from analysis_handoff import brief_peak_fit
                summary.update({k: report[k] for k in ("analysis", "figure_request", "host_started", "figure_created")})
                summary["peak_fit_summary"] = brief_peak_fit(report["peak_fit_summary"])
            if state["metadata"]["route"] == "scientific_data_plot" and report.get("xps"):
                xps = report["xps"]
                maxima = xps["maxima_eV"]
                summary["xps"] = {k: v for k, v in xps.items() if k != "maxima_eV"}
                summary["xps"].update(maximum_count=len(maxima), maxima_examples_eV=maxima[:5])
                summary["source_sha256"] = report["source_sha256"]
            if report.get("technique") == "XRD" and "screening_range_deg" in report:
                summary.update({k: report[k] for k in ("peaks", "screening_range_deg", "radiation",
                    "phase_confirmation", "phase_selection_note", "labels_added") if k in report})
                summary["candidates"] = [{k:v for k,v in c.items() if k != "missing_strong"}
                                         for c in report["candidates"]]
            if report.get("mode")=="native_reference_layout":
                ref=report["reference_layout"]
                summary.update(mode=report["mode"],page_mm=report["page_mm"],template=ref["template"],
                               template_sha256=ref["source_sha256"],panel_bindings=[
                                   {"panel":p["id"],"source":p["source"],"art_box_mm":p["art_box_mm"],
                                    "native_charts":len(p["charts"])} for p in report["panels"]])
            if report.get("mode")=="native_publication_grid" and report.get("preserved_source_photo"):
                summary.update(delivery_mode="Hybrid",preserved_source_photo=report["preserved_source_photo"])
            if report.get("mode")=="native_publication_grid" and report.get("selected_source_pages"):
                summary["selected_source_pages"]=report["selected_source_pages"]
            if report.get("mode")=="native_publication_grid" and report.get("native_panel_backgrounds"):
                summary["native_panel_backgrounds"]=report["native_panel_backgrounds"]
            if report.get("mode")=="native_publication_grid" and report.get("print_type_review"):
                summary["print_type_review"]=report["print_type_review"]
            if state["metadata"]["route"]=="crystal_structure":
                if report.get("miller_sections"):summary["miller_sections"]=report["miller_sections"]
                if report.get("site_label_callouts"):summary["site_label_callouts"]=report["site_label_callouts"]
                camera=report.get("request_options",{}).get("camera",{})
                if "indexed_view" in camera:
                    iv=camera["indexed_view"]
                    summary["indexed_view"]={k:iv[k] for k in ("kind","indices","source_sha256")}
                    summary["indexed_view"].update(azimuth=camera["azimuth"],elevation=camera["elevation"])
            if report.get("display_contacts"):
                c=report["display_contacts"]
                summary["display_contacts"]={k:c[k] for k in ("counts","coordinate_unit","source_sha256","policy","meaning")}
                summary["structure"]=report["structure"]
            if report.get("workflow")=="chart_source_refresh":
                summary["chart_source_refresh"]=report["chart_source_refresh"]
            if report.get("workflow")=="shared_chart_series_edit":
                summary["shared_series_edit"]=report["shared_series_edit"]
            if state["metadata"]["route"] == "reference_figure_reconstruction":
                scene = report.get("scene")
                if isinstance(scene,dict) and scene.get("relations") and scene.get("mechanism"):
                    from reference_relations import relation_brief
                    summary["relation_review"] = relation_brief(scene["mechanism"],scene["risks"])
            if report.get("backend") == "apparatus_map":
                summary.update({k:report[k] for k in ("origin", "target", "changed", "rerouted", "dx", "dy", "delivery_status", "review") if k in report})
            if report.get("workflow")=="reference_anchor_move":
                summary.update({k:report[k] for k in ("updated_pptx","updated_report","delta_source_px","original_raster_checked")})
            if report.get("mode")=="independent_native_instrument_pair":
                summary["panels"]=[{"position":v["position"],"source":v["source"],**{k:v["instrument_binding"][k] for k in ("source_sha256","points","x_label","y_label")}} for v in report["panels"]]
            summary["details"] = "omit --brief for the complete report"
            if report.get("event_declarations"):
                ev=report["event_declarations"]
                summary["event_declarations"]={k:ev[k] for k in ("source_sha256","required_events","only_named_events","declaration_count","other_steps_or_pages","boundary")}
            meta["report"] = summary
            artifact = dict(artifact, metadata=meta)
    raw_native = ((state["artifacts"].get("result_1") or {}).get("metadata") or {}).get("report")
    if (artifact and state["metadata"]["route"] in {"localized_style_edit","figure_local_revision","figure_reflow","scientific_text_formatting"}
            and isinstance(raw_native,dict) and raw_native.get("checked_unchanged")
            and raw_native.get("file_effect") in ("byte_identical_copy","edited_copy")):
        # Preserve the distinction (and warnings) in a long repeated/partial
        # edit; only stage timings can be omitted in this brief.
        artifact=dict(artifact,metadata=dict(artifact["metadata"],report={
            k:v for k,v in raw_native.items() if k!="timings_ms"}))
    if artifact and state["metadata"]["route"] in {"word_figure_sync", "origin_peer_style"}:
        raw = state["artifacts"]["result_1"]["metadata"]["report"]
        keep = ("stage","review","review_sha256","visual_status","candidate_written","input_sha256","images","continuation",
                "candidate","sha256","verified_images","document_xml","word_render","output","output_sha256",
                "goal","effective_pt","place_full_page_mm","ppt_written","fingerprint","visual_checks",
                "target_panel","placement_mm","other_panels_verified","groups","activation","edit_writeback")
        if raw.get("reopened"):
            raw = dict(raw, reopened={k:raw["reopened"][k] for k in ("frame_mm","groups","layer_factor")})
            keep += ("reopened",)
        artifact = dict(artifact, metadata=dict(artifact["metadata"], report={k:raw[k] for k in keep if k in raw}))
    inspection = state.get("reference_inspection")
    if (inspection and state["status"] == "needs_input" and artifact is None
            and state["metadata"]["route"] == "reference_figure_reconstruction"):
        from reference_handoff_brief import compact
        inspection = compact(inspection)
    return {"status": state["status"], "route": state["metadata"]["route"],
            **({"figure_review": state["figure_review"]} if "figure_review" in state else {}),
            **({"dependency": state["dependency"]} if "dependency" in state else {}),
            **({"print_continuation": state["print_continuation"]} if "print_continuation" in state else {}),
            **({"requested_deliverables": state["requested_deliverables"]} if "requested_deliverables" in state else {}),
            **({"delivery_scope": state["delivery_scope"]} if "delivery_scope" in state else {}),
            **({"reference_inspection": inspection} if "reference_inspection" in state else {}),
            "result": artifact, "errors": [n["error"] for n in state["nodes"] if n.get("error")],
            "deliverable_ready": state["deliverable_ready"],
            "missing": state["action_registry"]["missing_parameters"]}


# Import names for the two distributions declared by this skill's base requirements.
# Query the interpreter only *after* an attempted import failed, not during discovery.
_BASE_DISTRIBUTIONS = {"lxml": "lxml", "pptx": "python-pptx"}


def _base_dependency(module):
    distribution = _BASE_DISTRIBUTIONS.get(module)
    if distribution is None:
        return None
    from importlib.util import find_spec
    try:
        absent = find_spec(module) is None
    except (ImportError, ValueError):
        return None
    if not absent:
        return None  # Present but broken / internal import: preserve the real error.
    requirements = Path(__file__).resolve().parents[1] / "requirements.txt"
    try:
        declared = re.findall(r"^([a-zA-Z0-9_.-]+)", requirements.read_text("utf-8"), re.M)
    except (OSError, UnicodeError):
        return None
    if distribution not in declared:
        return None
    return {"module": module, "distribution": distribution, "requirements": str(requirements),
            "help": "In the intended Python environment, install the skill's base requirements "
                    "with python -m pip install -r <requirements>. Nothing was installed."}


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True)
    parser.add_argument("--brief", action="store_true", help="show only relevant entries or execution results")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path, help="new candidate path or new output directory")
    parser.add_argument("--readback", choices=("prepare", "assess", "revise", "compare"),
                        help="Separate an independent reading of a rendered schematic from its evidence and review a local fix")
    parser.add_argument("--version-bindings",type=Path,help="reviewed-native-versions-v1: bind one or two exact scalar edits and the delivery scope")
    parser.add_argument("--operations", type=Path, help="edit_native operations JSON list")
    parser.add_argument("--allow-host", action="store_true", help="permit trusted linked, talk, Origin, ChemDraw edits or VESTA jobs")
    parser.add_argument("--assemble", action="store_true", help="assemble field, microscopy or 3-D panels into a PPTX bundle")
    parser.add_argument("--renderer", choices=("direct", "powerpoint"), help="VESTA plate export backend")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--source", action="append", default=[], help="source file to freeze in the workflow plan")
    parser.add_argument("--entity-label", action="append", default=[], help="label to resolve during source scanning")
    parser.add_argument("--entity-aliases", type=Path, help="JSON mapping of entity IDs to aliases")
    parser.add_argument("--audit-json", type=Path, help="optional new full report JSON for a host-free read-only --brief --execute; inputs stay unchanged")
    parser.add_argument("--reference-json", type=Path, help="save full reference measurements during --brief discovery and print a compact handoff")
    args = parser.parse_args(argv)
    try:
        return _cli_request(parser, args)
    except ModuleNotFoundError as exc:
        dep = _base_dependency(exc.name) if args.execute else None
        if dep is None:
            raise
        print(json.dumps({"status": "needs_dependency", "dependency": dep, "result": None,
                          "deliverable_ready": False, "errors": [str(exc)]}, ensure_ascii=False))
        raise SystemExit(2) from None


def _cli_request(parser, args):
    if args.readback:
        from figure_readback import run
        from route_support import preserve_figure
        from zipfile import BadZipFile
        try:
            if (not args.execute or args.version_bindings or args.operations or args.assemble or args.renderer
                    or args.entity_label or args.entity_aliases or args.audit_json or args.reference_json):
                raise ValueError("Use --readback with --execute as a separate review")
            preserve = preserve_figure(args.request) or bool(re.search(
                r"只读|仅检查|不要?修改|只审|read.only|do not (?:edit|change)", args.request, re.I))
            result = run(args.readback, args.source, args.output, allow_host=args.allow_host, preserve=preserve)
        except (ValueError, TypeError, KeyError, OSError, RuntimeError, BadZipFile) as exc:
            result = {"status": "needs_input", "errors": [str(exc)], "deliverable_ready": False}
        print(json.dumps(result, ensure_ascii=False, indent=None if args.brief else 2))
        if result["status"] == "needs_input":
            raise SystemExit(2)
        return
    if args.version_bindings is not None:
        from reference_bound_versions import run as bound_versions
        from zipfile import BadZipFile
        try:
            if (args.operations or args.allow_host or args.assemble or args.renderer or args.entity_label or
                    args.entity_aliases or args.audit_json or args.reference_json):
                raise ValueError("Bound reference versions do not accept additional operations, host actions or side outputs")
            result=bound_versions(args.request,args.source,args.version_bindings,args.output,execute=args.execute)
        except (ValueError,TypeError,KeyError,OSError,RuntimeError,BadZipFile) as exc:
            result={"status":"needs_input","errors":[str(exc)],"requested_deliverables":[],"result":None}
        print(json.dumps(result,ensure_ascii=False,indent=None if args.brief else 2))
        if result["status"]=="needs_input": raise SystemExit(2)
        return
    if args.execute and "半高交点" in args.request and re.search(r"在同目录另存json", re.sub(r"\s+", "", args.request.casefold())):
        if (len(args.source) != 1 or not args.audit_json or
                args.audit_json.resolve().parent != Path(args.source[0]).resolve().parent):
            parser.error("指定同目录另存交点时，请传一份谱表和同一目录下的新 --audit-json 路径")
    if args.reference_json is not None:
        if not args.brief or args.execute or len(args.source) != 1:
            parser.error("--reference-json requires --brief with one reference image and no execution")
        from readonly_report_file import new_target
        try:
            args.reference_json = new_target(args.reference_json)
        except ValueError as exc:
            parser.error(str(exc).replace("--audit-json", "--reference-json"))
    if args.audit_json is not None:
        from pptx_object_inventory import name_lookup
        from condition_mean import requested as mean_request
        if mean_request(args.request):parser.error("The requested conditional mean does not include an audit JSON")
        if name_lookup(args.request):parser.error("Exact saved-name lookup is stdout-only; do not supply --audit-json")
        if not args.brief or not args.execute or args.output or args.operations or args.allow_host or args.assemble or args.renderer:
            parser.error("--audit-json is for host-free read-only --brief --execute, not a new edit or output deck")
        from readonly_report_file import new_target
        try:
            args.audit_json = new_target(args.audit_json)
        except ValueError as exc:
            parser.error(str(exc))
    if args.brief and not args.execute:
        if args.operations or args.output or args.entity_label or args.entity_aliases or args.allow_host or args.assemble or args.renderer:
            parser.error("brief discovery takes request, source files and limit only")
        if args.limit < 1:
            parser.error("limit must be positive")
        from named_native_grouping import requested as native_grouping_request
        from named_layer_order import requested as layer_order_request
        from named_script_digit import requested as digit_request
        from chart_source_refresh import requested as refresh_edit
        from shared_chart_series_edit import requested as shared_edit
        from reference_anchor_move import requested as anchor_request
        from route_support import pdf_source_threshold
        from quantity_ref_review import requested as manifest_pair_request
        from bruker_pdata import explicit as exact_nmr
        routed = None if args.source or exact_nmr(args.request,()) or _group_pigment_request(args.request) or manifest_pair_request(args.request) is not None or native_grouping_request(args.request) or layer_order_request(args.request) or digit_request(args.request) or anchor_request(args.request) or shared_edit(args.request) or refresh_edit(args.request) or pdf_source_threshold(args.request) else route(args.request)
        # The data-only receipt must not promise the generic plot-request bundle, even without the jobs file.
        if routed and new_schematic(args.request):
            routed = None  # Preserve mixed task boundaries and the primary drawing intent.
        if routed and {"ordered_xrd_offset_csv","condition_mean","current_time_charge","vamas_xps","athena_stored"}.intersection(routed.get("matched_triggers",())):routed=None
        from journal_document_roles import lint_roles
        single_lint=bool(routed and routed["route"]=="manuscript_lint" and lint_roles(args.request) in {"main","si","conflict"})
        source_plan = None
        from named_mesh_edge import requested as mesh_edge_request
        if routed is None or mesh_edge_request(args.request) or {"authored_native_scene","native_material_swatch","finite_molecule_file","host_free_vtk_profile"}.intersection(routed.get("matched_triggers",())) or routed["route"] in {"xrd_peak_figure", "xanes_report", "xrd_candidate_report", "native_cube_surface"}:
            if (len(args.source)==2 and Path(args.source[0]).suffix.lower() in (".png",".jpg",".jpeg")
                    and Path(args.source[1]).suffix.lower()==".json" and not args.reference_json):
                # Keep the original bytes independently rechecked during shape preflight,
                # but measure an unchanged image only once within this discovery call.
                try:
                    with inspection_scope():
                        source_plan=_discover(args.request,sources=args.source,limit=args.limit)
                        _describe_source(source_plan,reviewed_brief=True)
                except FileNotFoundError as exc:
                    if not any(not Path(v).is_file() for v in args.source):raise
                    parser.error(f"Missing supplied source or reviewed plan: {exc.filename}. "
                                 "Supply existing files; to inspect an image alone, omit the missing plan.")
            else:
                source_plan = plan_request(args.request, sources=args.source, limit=args.limit)
            routed = {**source_plan["route"], "matches": source_plan["capabilities"]}
        elif single_lint or {"declared_method_flow", "ordered_group_palette", "group_palette_needs_review", "saved_group_width", "group_width_needs_review"}.intersection(routed.get("matched_triggers", ())):
            # No attachments: the established binders consume only this complete
            # request. Keep the accepted route, not a second catalog/file search.
            source_plan = {"request":args.request, "sources":[], "route":routed,
                           "workflow":_workflow_plan(args.request, routed)}
            _describe_source(source_plan)
        brief = {
            "route": routed["route"], "entry": routed.get("primary"),
            "documents": routed.get("documents", []), "constraints": routed.get("constraints", []),
            "boundary": routed["support"]["host_boundary"],
            "required_inputs": routed["support"]["required_inputs"],
            "candidates": [{k: row[k] for k in ("id", "entry", "doc", "command") if k in row}
                           for row in routed["matches"][:args.limit]],
        }
        if review := figure_review(routed, args.request, args.source):
            brief["figure_review"] = review
        if "scientific_process_graph" in routed.get("matched_triggers", ()):
            # An unrelated reference-image candidate cannot supply graph topology.
            brief.pop("candidates", None)
            brief.update(entry="scripts/scientific_ppt.py", scene_type="process_graph",
                         planning="先确认节点、端口、连线方向和条件，再编排 Scene IR。未知关系不补画。")
        if "pptx_object_inventory" in routed.get("matched_triggers",()):
            # This read-only operation already has an exact entry. Generic drawing
            # primitives from the catalog search aren't alternate inventory commands.
            brief.update(entry="scripts/scientific_ppt.py",executor="scripts/pptx_object_inventory.py",candidates=[])
        # Parsed arguments and protected scope are what an agent needs to keep
        # a compound edit inside the stated range; omit them when empty.
        for key in ("parameters", "missing_inputs"):
            value = (routed.get(key) if key == "parameters"
                     else routed["support"].get("missing_inputs"))
            if value:
                brief[key] = value
        if source_plan and source_plan.get("source_binding"):
            brief["entry"] = "scripts/scientific_ppt.py"  # Executable CLI; executor names the underlying Python function.
            # The selected binding outranks generic recipe/catalog alternatives.
            brief["source_binding"] = {k:v for k,v in source_plan["source_binding"].items()
                                       if k not in {"missing_inputs", "required_inputs"}}
            brief.pop("candidates", None)
        if source_plan and source_plan.get("scoped_edit_print"):
            brief["print_stage"] = {**source_plan["scoped_edit_print"], "input":"edited_pptx",
                                    "boundary":"New print output requires Windows desktop PowerPoint and --allow-host"}
        if source_plan and source_plan.get("unsupported_chain") and any(source_plan.get(k) for k in _SCOPED_EDITS):
            brief["unsupported_chain"] = source_plan["unsupported_chain"]
        if source_plan and source_plan.get("source_role_issue"):
            brief["source_role_issue"] = source_plan["source_role_issue"]
        if source_plan and source_plan.get("reference_inspection"):
            bound=brief.get("source_binding",{})
            stage=bound.pop("bound_scene_brief",None)
            brief["reference_inspection"] = (stage if stage and bound.get("state")=="bound_not_executed"
                                             else source_plan["reference_inspection"])
        if args.reference_json is not None:
            from readonly_report_file import save
            from reference_handoff_brief import compact
            if routed["route"] != "reference_figure_reconstruction" or "reference_inspection" not in brief:
                parser.error("No reference inspection for this request")
            packet = brief["reference_inspection"]
            summary = compact(packet)
            receipt = save(args.reference_json, packet)
            receipt["scope"] = "full reference_inspection for this image, not a reviewed drawing plan"
            summary["full_handoff"] = "Read the saved reference_json for measurements and templates."
            brief.update(reference_json=receipt, reference_inspection=summary)
        print(json.dumps(brief, ensure_ascii=False, separators=(",", ":")))
        return
    if args.execute:
        if args.entity_label or args.entity_aliases:
            parser.error("use the entity resolver separately before explicit edits")
        operations = json.loads(args.operations.read_text("utf-8-sig")) if args.operations else None
        if args.operations and (not isinstance(operations, list) or not operations):
            parser.error("--operations must contain a nonempty JSON list")
        state = run_request(args.request, sources=args.source, destination=args.output,
                            operations=operations, allow_host=args.allow_host,
                            assemble=args.assemble, renderer=args.renderer, brief=args.brief and args.audit_json is None)
        result = _brief_result(state) if args.brief else state
        if state["status"] == "failed" and not any(k.startswith("result_") for k in state["artifacts"]):
            # The workflow receipt retains typed exception text. Reclassify only a single
            # canonical missing-base error; keep the original nodes/errors in the output.
            failures = [n["error"] for n in state["nodes"] if n["status"] == "failed"]
            for module in _BASE_DISTRIBUTIONS:
                if failures == [f"ModuleNotFoundError: No module named '{module}'"]:
                    dep = _base_dependency(module)
                    if dep is not None:
                        result = dict(result, status="needs_dependency", dependency=dep)
                    break
        if args.audit_json is not None and state["status"] == "succeeded":
            artifact = state["artifacts"].get("result_1") or {}
            report = artifact.get("metadata", {}).get("report")
            from workflow_actions import _READ_ONLY
            if state["metadata"]["route"] not in _READ_ONLY or artifact.get("path") is not None or not isinstance(report, dict):
                parser.error("No read-only structured report to export")
            from readonly_report_file import save
            result["audit_json"] = save(args.audit_json, report)
            if args.brief and state["metadata"]["route"] == "xanes_report" and report.get("question") == "half_height":
                # Compact only after the authoritative complete report exists.
                returned = result["result"]
                result["result"] = dict(returned, metadata=dict(returned["metadata"], report=_saved_xanes_brief(report)))
        print(json.dumps(result, ensure_ascii=False, **({"separators": (",", ":")} if args.brief else {"indent": 2})))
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
