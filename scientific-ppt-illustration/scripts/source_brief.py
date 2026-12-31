# SPDX-License-Identifier: MIT
"""Explain already bound source-aware actions without running a scientific job."""
from pathlib import Path
from zipfile import BadZipFile
import json


def source_mode(plan):
    if plan["route"].get("source_context")=="reviewed_bode_magnitude":return "reviewed_bode_magnitude"
    if plan.get("word_placed_type"):return "word_placed_type"
    if plan.get("word_pdf_figure"):return "word_pdf_figure"
    if plan.get("pdf_image_review"):return "pdf_image_review"
    if plan.get("pdf_type_review"):return "pdf_type_review"
    if plan.get("saved_panel_order"):return "saved_panel_order"
    if plan.get("chart_source_refresh"):return "chart_source_refresh"
    if plan.get("shared_chart_series_edit"):return "shared_chart_series_edit"
    if plan.get("apparatus_move"):return "apparatus_move"
    if plan.get("reference_anchor_move"):return "reference_anchor_move"
    route = plan["route"]["route"]
    if route in {"scientific_data_plot","origin_curve_analysis"} and plan.get("sources"):
        from polarization_sources import matches
        if matches(plan["sources"][0],plan.get("source_request",plan["request"])):return "origin_polarization"
    if "saved_origin_project_inventory" in plan["route"].get("matched_triggers",()):return "origin_project_inventory"
    if "native_material_swatch" in plan["route"].get("matched_triggers",()):return "native_material_swatch"
    if "authored_native_scene" in plan["route"].get("matched_triggers",()):return "authored_native_scene"
    if route=="origin_embedded_replacement":return route
    if route == "entity_provenance" and plan["sources"]:
        return "entity_candidate_scan"
    if "scoped_word_text_revision" in plan["route"].get("matched_triggers",[]):return "scoped_word_text_revision"
    if "scoped_word_figure_image" in plan["route"].get("matched_triggers", ()):
        return "word_figure_image"
    if route == "microscopy" and "per_repeat_particle_frequencies" in plan["route"].get("matched_triggers", []):
        return "particle_repeat_frequencies"
    if route == "origin_curve_style":
        from origin_group_width import requested as width_request
        if width_request(plan.get("source_request", plan["request"])):
            return "origin_saved_group_width"
        from route_support import origin_group_palette_intent
        if origin_group_palette_intent(plan.get("source_request", plan["request"])):
            return "origin_saved_group_palette"
    if route == "origin_spectra":
        from route_support import explicit_xrd_card_request, _RAW_TABLE_SUFFIXES
        paths = plan["sources"]
        if explicit_xrd_card_request(plan.get("source_request", plan["request"])) and (not paths or Path(paths[0]).suffix.lower() in _RAW_TABLE_SUFFIXES):
            return "origin_xrd_candidate_cards"
    if route=="scientific_data_plot" and "native_grouped_raw_lines" in plan["route"].get("matched_triggers",[]):return "origin_grouped_raw"
    if "saved_electron_relink" in plan["route"].get("matched_triggers", ()):
        return "saved_electron_relink"
    if route == "organic_mechanism":
        from organic_event_request import requested
        if requested(plan.get("source_request",plan["request"])):return "named_organic_events"
    if route == "scene_workflow" and plan["sources"] and Path(plan["sources"][0]).suffix.lower() == ".json":
        return "scene_request"
    if plan.get("portable_sphere_edit"):return "portable_sphere_edit"
    if plan.get("portable_sphere_issue"):return "portable_sphere_issue"
    if route=="manuscript_semantics":return route
    if route=="manuscript_lint":
        from journal_document_roles import lint_roles
        role=lint_roles(plan["request"])
        if role=="joint":return "explicit_joint_lint"
        if role in {"main","si","conflict"}:return "explicit_single_lint"
        if len(plan["sources"])<=1:return route
    if plan.get("native_shape_fill"):
        return "native_shape_fill"
    if plan.get("native_label_edit"):
        return "native_label_edit"

    if plan.get("native_chart_line"):return "native_chart_line"
    if plan.get("native_mesh_edge"):return "native_mesh_edge"
    if plan.get("native_layer_order"):return "native_layer_order"
    if plan.get("native_grouping"):return "native_grouping"
    if plan.get("native_group_move"):
        return "native_group_move"
    if plan.get("native_arrow_edit"):
        return "native_arrow_edit"
    if plan.get("optical_liquid_edit"):
        return "optical_liquid_edit"
    if plan.get("native_panel_grid"):
        return "native_panel_grid"
    if plan.get("raw_micrograph") or plan["route"].get("source_context") == "raw_microscopy":
        return "raw_micrograph"
    if plan.get("bound_scale_edit"):
        return "bound_micrograph_edit"
    if route in {"analysis_jobs_prepare","native_cube_surface","xrd_peak_figure","xrd_candidate_report","xanes_report"}:
        return route
    if route == "reference_figure_reconstruction" and plan.get("reference_inspection"):
        return route
    if route == "crystal_structure" and len(plan["sources"]) == 1:
        from periodic_display_contacts import coordinate_source,wants_contacts
        if coordinate_source(plan["sources"][0]) and wants_contacts(plan["request"]):
            return route
    return None


# Output wording and display names, not a second set of executable validators.
_DESCRIPTIONS = {
    "reviewed_bode_magnitude": ("origin_figures.build","new .opju",["one figures JSON, one named positive frequency (Hz) and prepared |Z| (Ω) CSV/TSV trace","licensed Windows Origin for native OPJU"]),
    "origin_polarization": ("origin_figures.build","new .opju or new output directory",["one explicit figures JSON with local LSV/CV tables, or one declared two-column CV/LSV table","matching measured units, reference and current/area basis","private licensed Windows Origin"]),
    "native_material_swatch": ("material_compiler.emit_material","new .pptx or output directory",["one named standalone swatch shape, recipe and base colour; no file required"]),
    "authored_native_scene": ("scene_delivery.compile_scene_ir","new .pptx or output directory",["one authored Scene IR JSON with page and native objects"]),
    "origin_project_inventory": ("origin_figures.inventory",None,["one .opj/.opju project","--allow-host and licensed Windows Origin to inspect all saved pages/layers"]),
    "origin_embedded_replacement": ("origin_package.replace","new .pptx",["named original and donor PPTX","one existing slide/object key in each"]),
    "scoped_word_text_revision": ("manuscript_objects.apply","new .docx",["one current DOCX", "unique quoted text/pair, or that complete selection in one explicitly quoted Word comment"]),
    "origin_xrd_candidate_cards": ("xrd_pipeline.run", "new .opju",
                                  ["one measured 2theta/intensity table", "explicit candidate cards and radiation", "private Windows OriginPro"]),
    "origin_grouped_raw": ("origin_figures.build","new OPJU or new output directory",["one raw shared-X numeric table","declared X/Y column roles and common ordinate title","private registered Windows OriginPro; PowerPoint additionally for an embedded PPT"]),
    "particle_repeat_frequencies": ("visual_micro.run", "new directory",
                                   ["one repeats JSON with distinct particle tables, common unit and bins"]),
    "origin_saved_group_width": ("origin_projects.edit", "new .opju",
                                 ["saved OPJU", "one uniform width in pt on one existing line group", "private Windows OriginPro"]),
    "origin_saved_group_palette": ("origin_projects.edit", "new .opju",
                                   ["saved OPJ/OPJU", "ordered #RRGGBB group palette", "private Windows OriginPro"]),
    "word_placed_type": ("word_placed_pdf_type.inspect",None,["one complete single-page Figure PDF", "one DOCX with an explicitly named picture", "author-specified type threshold in pt"]),
    "word_pdf_figure": ("word_pdf_print.inspect",None,["one final PDF", "one DOCX with a named embedded raster", "explicit positive minimum effective PPI"]),
    "pdf_image_review": ("paper_pdf_review.review",None,["one saved final PDF","one author-supplied positive effective-PPI threshold"]),
    "pdf_type_review": ("paper_pdf_review.review",None,["one saved final PDF","one author-supplied positive point-size threshold"]),
    "saved_panel_order": ("edit_native.patch_pptx","new .pptx",["one saved native PPTX","explicit slide, complete ordered panel identities and companion labels","one existing row or column; retain current sizes"]),
    "chart_source_refresh": ("chart_source_refresh.execute","new directory",["issued native chart PPTX + matching reconstruction.json","original and revised full CSVs; one exact Y header (panel ID when ambiguous)"]),
    "shared_chart_series_edit": ("shared_chart_series_edit.execute","new directory",["issued native chart figure.pptx and matching reconstruction.json","all panels and shared legend; one exact series; explicit RGB or stroke preset"]),
    "apparatus_move": ("apparatus_workflow.publish", "new .pptx or directory", ["one mapped PPTX", "one named part and direction or pixel offset"]),
    "reference_anchor_move": ("reference_update.refresh","new directory",["exact saved flat native PPTX and its matching reconstruction.json","page, unique label, physical displacement and explicit logical-anchor intent; original reference raster optional"]),
    "scene_request": ("scene_workflow.run","new directory",["original Scene IR JSON", "finite edit or explicit lifecycle instruction"]),
    "portable_sphere_edit": ("edit_native.patch_pptx","new .pptx",["newly issued portable PPTX","one native sphere/explicit atom and RGB"]),
    "portable_sphere_issue": ("scene_delivery.compile_scene_ir","new .pptx or output directory",["authored Scene IR with supported top-level sphere or ball-and-stick owners"]),
    "manuscript_semantics": ("manuscript_semantics.build_index", None, ["one saved DOCX manuscript"]),
    "manuscript_lint": ("manuscript_lint.lint", None, ["saved DOCX; optional companion/spec for a separate joint check"]),
    "entity_candidate_scan": ("entity_source_scanner.scan_sources", None, ["one or more source files for a read-only candidate scan"]),
    "word_figure_image": ("word_figure_image.apply_bound", "new .docx", ["one target DOCX; an optional distinct named main/SI companion requires an explicit target role", "one replacement PNG/JPEG", "one verified whole Figure 2 or Figure S2 adjacent to one inline picture"]),
    "saved_electron_relink": ("organic_links.relink", "new .pptx", ["one saved chemical PPTX", "one explicit slide with existing atom/bond bindings and translated frames"]),
    "named_organic_events": ("organic_synthesis.build", "new .pptx", ["one authored mechanism JSON", "matching explicit HAT/SET/PCET event(s) with complete reactants and products"]),
    "native_shape_fill": ("edit_native.patch_pptx","new .pptx",
                          ["existing PPTX","one explicit slide; unique quoted shape name(s) or semantic ID(s)","one six-digit fill RGB"]),
    "native_label_edit": ("edit_native.patch_pptx","new .pptx",
                          ["saved native PPTX","explicit slide and unique label","literal replacement or explicit native script markup"]),

    "native_chart_line": ("edit_native.patch_pptx","new .pptx",["one saved native chart PPTX","one unambiguous panel, exact quoted series label and RGB"]),
    "native_mesh_edge": ("edit_native.patch_pptx","new .pptx",["one saved native PPTX","explicit slide and visible mesh edge name","old and new line widths in pt"]),
    "native_layer_order": ("edit_native.patch_pptx","new .pptx",["one saved PPTX","slide and one uniquely named native shape; direct parent group when nested","forward/backward one layer"]),
    "native_grouping": ("edit_native.patch_pptx","new .pptx",["one saved PPTX","one slide, exact member names/IDs and a new group name; for ungroup, one plain original group"]),
    "native_group_move": ("edit_native.patch_pptx","new .pptx",
                          ["saved PPTX","explicit slide and one unique native group","one direction in mm, or a horizontal and vertical displacement each in pt/mm"]),
    "native_arrow_edit": ("edit_native.patch_pptx","new .pptx",
                          ["saved PPTX","explicit slide and unique arrow name/semantic ID","one RGB or width in pt"]),
    "optical_liquid_edit": ("edit_native.patch_pptx","new .pptx",
                           ["one saved native optical PPTX","unique slide/vessel and six-digit display RGB"]),
    "native_panel_grid": ("native_panel_grid.build_grid","new .pptx",
                          ["ordered one-slide PPTX panels", "rows × columns in the request"]),
    "raw_micrograph": ("raw_micrograph.build","new output directory",
                       ["original single-frame image", "explicit Hybrid/keep-photo request", "calibrated pixel size for a physical bar or reviewed source-pixel ROI"]),
    "bound_micrograph_edit": ("raw_micrograph.revise_bar","new .pptx",
                             ["existing source-bound microscopy PPTX", "panel and new physical bar length"]),
    "analysis_jobs_prepare": ("origin_analysis.analyze","new directory",["one supplied jobs JSON and its local numerical tables"]),
    "native_cube_surface": ("native_cube_surface.build","new .pptx or output directory",
                            ["scalar .cube/.cub", "explicit isovalue or source-bound options JSON"]),
    "xrd_peak_figure": ("xrd_pipeline.portable_peak_figure","new output directory",
                        ["measured 2theta/intensity table", "candidate phases and radiation"]),
    "explicit_single_lint": ("manuscript_lint.lint", None, ["one saved DOCX in the explicitly requested role; no companion required"]),
    "explicit_joint_lint": ("manuscript_lint.lint", None, ["two distinct main/SI DOCX, ordered or explicitly named", "at most one optional rule JSON"]),
    "xrd_candidate_report": ("origin_spectra.identify_scan",None,["one labeled 2theta in degrees and observed intensity scan","exact candidate phases and stated radiation"]),
    "xanes_report": ("origin_spectra.raw_xanes_report",None,["one energy/absorption table with known unit, or one XDI 1.x energy scan with explicitly selected signal"]),
    "crystal_structure": ("periodic_display_contacts.build_scene","new .pptx or output directory",
                          ["supported CIF or POSCAR/CONTCAR coordinates", "explicit periodic display-contact rule"]),
    "reference_figure_reconstruction": ("reference_reconstruction.build","new output directory",
                                        ["PNG/JPEG reference", "exact supported flat primitives or source-bound reviewed plan"]),
}


def describe_binding(mode, plan, args, *, inspect_content, reviewed_brief=False):
    from workflow_actions import _missing_parameters
    route = plan["route"]["route"]
    missing = _missing_parameters("route:"+route,args)
    executor, output, required = _DESCRIPTIONS[mode]
    receipt = {"mode":mode, "executor":executor, "source_count":len(plan["sources"]),
               "required_inputs":required, "missing_inputs":[v for v in missing if v != "destination"],
               "run_output":("--output <" + output + ">" if output else "stdout; no --output"), "validation":"binding only; no scientific result or output produced"}
    path = Path(plan["sources"][0]) if plan["sources"] else None
    digest = (plan["workflow"]["artifacts"].get("source_1") or {}).get("sha256")
    parameters = {}
    # These existing source validators are also used by the actual builders.
    # Do not run the solver/mesh extractor, compile scenes, or open a desktop.
    try:
        if mode == "entity_candidate_scan":
            receipt["delivery_boundary"] = "Read-only candidate evidence, not confirmed identity or a written graph. Unsupported source types are reported as skipped; no Office or Origin host."
            parameters["sources"] = [{"name":Path(path).name, "sha256":plan["workflow"]["artifacts"]["source_"+str(i)]["sha256"]}
                                     for i,path in enumerate(plan["sources"],1)]
        elif mode=="reviewed_bode_magnitude":
            from origin_bode_source import BOUNDARY
            receipt["delivery_boundary"]=BOUNDARY
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            elif args.get("bode_binding"):
                parameters=args["bode_binding"]
                receipt["source_sha256"]=parameters["source_sha256"]
        elif mode=="origin_polarization":
            from polarization_sources import BOUNDARY
            receipt["delivery_boundary"]=BOUNDARY
            from gitt_trace import active as time_profile,BOUNDARY as TIME_BOUNDARY
            from polarization_sources import config,active as measured_profile
            from polarization_voltage import raw_technique
            cfg=(config(path) or {}) if path else {}
            from nyquist_trace import active as nyquist_profile,BOUNDARY as NYQUIST_BOUNDARY
            from tafel_trace import active as tafel_profile, BOUNDARY as TAFEL_BOUNDARY
            types={("tafel" if tafel_profile(p) else "gitt" if time_profile(p) else "nyquist" if nyquist_profile(p) else "polarization") for sh in cfg.get("figures",[]) if isinstance(sh,dict)
                   for p in sh.get("panels",[]) if measured_profile(p)}
            mode_from_raw=raw_technique(path,plan.get("source_request",plan["request"])) if path else None
            if mode_from_raw in ("GITT","EIS","Tafel"):
                types.add({"GITT":"gitt","EIS":"nyquist","Tafel":"tafel"}[mode_from_raw])
            if "tafel" in types:
                receipt["mode"]="origin_tafel_trace" if len(types)==1 else "origin_electrochem_profiles"
                receipt["delivery_boundary"]=TAFEL_BOUNDARY
                receipt["required_inputs"]=["prepared log10 current-density and overpotential columns, with source units" if len(types)==1 else "explicit per-panel measured roles, units and axes for every electrochemical profile","licensed Windows Origin for native delivery"]
            elif "nyquist" in types:
                receipt["mode"]="origin_nyquist_trace" if len(types)==1 else "origin_electrochem_profiles"
                receipt["delivery_boundary"]=NYQUIST_BOUNDARY
                receipt["required_inputs"]=["one measured Nyquist figures JSON or one clear two-column Re/Im table","original impedance units, imaginary sign and common area basis","licensed Windows Origin for native delivery"]
            elif "gitt" in types:
                receipt["mode"]="origin_gitt_trace" if len(types)==1 else "origin_electrochem_profiles"
                receipt["delivery_boundary"]=TIME_BOUNDARY if len(types)==1 else BOUNDARY+" "+TIME_BOUNDARY
                receipt["required_inputs"]=["one electrochemical figures JSON or one explicit two-column GITT table","measured time/voltage units and electrode or cell identity","licensed Windows Origin for native delivery"]
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            elif checked:=args.get("polarization_binding"):
                receipt["delivery_boundary"]=checked["scope"]
                receipt["source_sha256"]=checked["source_sha256"]
                if any(p.get("native_line_group") for p in checked["panels"]):
                    receipt.update(mode="origin_polarization_group",run_output="--output <new .opju>",required_inputs=["one CV/LSV figures panel or measured shared-X table with explicit X/Y roles","two or more uniquely named ordinary current traces on a common axis","licensed Windows Origin for native group delivery"])
                parameters={"panel_count":len(checked["panels"]),"panels":[
                    {"id":p["id"],"source":p["source"],"table_sha256":checked["table_sha256"][p["source"]],"axes":p["axes"],
                     **({"group":{"mode":"require","status":"bound_not_created","member_count":len(p["native_line_group"]["members"]),"first_members":p["native_line_group"]["members"][:4]}} if p.get("native_line_group") else {}),
                     "rows":p["table_rows"],"curves":p["curve_count"],"first_curve":{k:v for k,v in p["curves"][0].items() if not k.endswith("_sha256")}}
                    for p in checked["panels"][:4]]}
                if "instrument" in checked:
                    parameters["instrument"]=checked["instrument"]
                    receipt.update(run_output="--output <new .opju>",required_inputs=["identified instrument data; checksum-bound column roles/units for headerless IDF","licensed Windows Origin for native output"])
        elif mode=="native_material_swatch":
            from native_material_swatch import BOUNDARY
            receipt["delivery_boundary"]=BOUNDARY
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            if args.get("material_swatch"):parameters=args["material_swatch"]
        elif mode=="authored_native_scene":
            from authored_scene_input import BOUNDARY
            receipt["delivery_boundary"]=BOUNDARY
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            elif args.get("authored_scene"):parameters=args["authored_scene"]
        elif mode=="origin_project_inventory":
            from saved_origin_inventory import BOUNDARY
            receipt["delivery_boundary"]=BOUNDARY
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            elif digest:receipt["source_sha256"]=digest
            parameters={"scope":"all saved graph pages and layers; no changes or host activation during discovery"}
        elif mode == "origin_embedded_replacement":
            from saved_origin_pair import BOUNDARY
            receipt["delivery_boundary"]=BOUNDARY
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            if args.get("origin_pair_binding"):parameters=args["origin_pair_binding"]
        elif mode == "scoped_word_text_revision":
            receipt["delivery_boundary"]="New DOCX copy; native inline tracked text only. Keep other fields, formats and prior revisions. No desktop activation or refresh."
            bound=args.get("word_revision_binding")
            if bound:
                receipt["source_sha256"]=bound["source_sha256"]
                parameters={**args["word_literal_revision"],"paragraph":bound["paragraph"]}
                if "figure_caption" in args["word_literal_revision"]:
                    receipt["required_inputs"]=["one numbered Figure caption in a DOCX with a unique selected literal or revision pair; for two DOCX files specify main or SI explicitly"]
                    parameters["target_document"]=Path(args["source"]).name
                if args["word_literal_revision"].get("preserve_document"):
                    receipt["required_inputs"]=["a main DOCX with one bound text or revision pair; if SI is attached, both filenames must identify their roles"]
                    parameters["target_document"]=Path(args["source"]).name
                if "comment_id" in bound:parameters["comment_id"]=bound["comment_id"]
                if "revisions" in bound["operations"]:parameters["pair"]=bound["operations"]["revisions"]
        elif mode == "origin_xrd_candidate_cards":
            receipt["delivery_boundary"] = "Specified COD calculations are candidates only. No elemental expansion, ICDD cards, phase confirmation, PPT, or OLE. Windows OriginPro is needed for a new OPJU."
            if args.get("raw") and args.get("sample_source") == "candidate_cards":
                from xrd_library import select, radiation, card_receipts
                cards, missing_cards = select({"phases": args["phases"]})
                if missing_cards:
                    raise ValueError("Missing declared XRD candidates")
                parameters = {"candidate_cards": card_receipts(cards),
                              "radiation":args["radiation"], "radiation_components_angstrom":radiation(args), "candidate_only":True}
                receipt["source_sha256"] = digest
        elif mode == "particle_repeat_frequencies":
            parameters = args.get("repeat_distribution", {})
            if digest:
                receipt["source_sha256"] = digest
            if args.get("source_role_issue"):
                receipt["input_issue"] = args["source_role_issue"]
            receipt["delivery_boundary"] = "Separate bin frequencies, measurements.json, Repeats.csv and request.json only. No pooling, uncertainty estimates, PPTX, OPJU, or desktop validation."
        elif mode == "origin_saved_group_width":
            from origin_group_width import BOUNDARY
            width = args.get("saved_group_width") or {}
            parameters = {"line_pt": width.get("line_pt"), "selection": width.get("selection") or "unique native group; live inventory required",
                          "selection_basis": "source-pinned and subject to native confirmation" if width.get("source_pinned") else "must match unique live group"}
            if digest: receipt["source_sha256"] = digest
            if args.get("source_role_issue"): receipt["input_issue"] = args["source_role_issue"]
            receipt["delivery_boundary"] = BOUNDARY
        elif mode == "origin_saved_group_palette":
            parameters = {"ordered_colors": args.get("ordered_group_palette"),
                          "selection": args.get("declared_group_selector") or "one complete native line group; inventory required"}
            if args.get("declared_group_selector"):
                parameters["selection_basis"] = ("source-pinned selector; native membership check pending"
                    if args.get("group_selector_source_pinned") else "unpinned selector; must match unique live group inventory")
            if digest:
                receipt["source_sha256"] = digest
            if args.get("source_role_issue"):
                receipt["input_issue"] = args["source_role_issue"]
            receipt["delivery_boundary"] = ("Group membership and the saved worksheet/legend are not verified by discovery. "
                "Private Windows OriginPro must inspect the selected group and reopen the new OPJU; no PPT or OLE write-back.")
            from route_support import origin_group_palette_intent
            if (origin_group_palette_intent(plan.get("source_request", plan["request"])) or {}).get("scope")=="one_group_member":
                parameters={"selection":"one group member requested; not bound"}
                receipt.update(required_inputs=["verify the member and existing color-increment list in Origin"],
                    executor="not bound",run_output="none; no member edit is bound",
                    delivery_boundary="No whole-group palette or individual color override will run for this request.")
                if not path:receipt.pop("input_issue",None)
        elif mode=="analysis_jobs_prepare":
            parameters = args.get("analysis_jobs",{})
            receipt.update(source_sha256=digest,delivery_boundary="Only numerical results, derived tables and reusable request.json; no Origin project, native Office graphic or manuscript has been created.")
            if "current_time_charge" in args:
                from current_time_charge import BOUNDARY
                parameters=args["current_time_charge"]
                receipt.update(executor="current_time_charge.run",delivery_boundary=BOUNDARY,required_inputs=["one declared XLSX sheet, units and selected windows; literal observed values and visibility checked on execution" if "workbook" in parameters else "one time/current CSV and declared interval scope"],run_output="--output <new directory>")
                if args.get("source_role_issue") and path:receipt["input_issue"]=args["source_role_issue"]
            if "condition_mean" in args:
                from condition_mean import BOUNDARY, GROUP_BOUNDARY
                parameters=args["condition_mean"]
                receipt.update(executor="condition_mean.run",delivery_boundary=GROUP_BOUNDARY if parameters.get("delivery")=="pptx" else parameters.get("issue") or BOUNDARY,
                               required_inputs=["one original CSV or explicitly named XLSX worksheet"],
                               run_output={"csv":"--output <one new .csv>","pptx":"--output <one new .pptx>","stdout":"stdout; no --output"}.get(parameters.get("delivery"),"not bound"))
                if args.get("source_role_issue") and path:receipt["input_issue"]=args["source_role_issue"]
            if "ordered_xrd_offset_csv" in plan["route"].get("matched_triggers",()):
                from analysis_handoff import WATERFALL_BOUNDARY
                receipt.update(delivery_boundary=WATERFALL_BOUNDARY,required_inputs=["one explicit xrd_waterfall jobs JSON and its declared local table"])
                if args.get("source_role_issue") and path:receipt["input_issue"]=args["source_role_issue"]
        elif mode=="origin_grouped_raw":
            group=args.get("native_grouped_raw",{})
            if group.get("reader_dependency"):
                receipt["dependency"] = group["reader_dependency"]
            if group.get("panel"):
                from hashlib import sha256
                if inspect_content and (path is None or sha256(path.read_bytes()).hexdigest()!=digest):
                    raise ValueError("The grouped Origin table changed during inspection")
                receipt.update(source_sha256=digest,table=group["table"])
                parameters={"panel":group["panel"],"series_in_source_order":group["table"]["columns"][1:]}
                if "declared_series_count" in group:parameters["declared_series_count"]=group["declared_series_count"]
                if group.get("xps"):
                    parameters["xps"] = {k: group["xps"][k] for k in (
                        "region", "source_reference_eV", "measured_column", "supplied_envelope", "intensity", "boundary")}
                    receipt["run_output"] = "--output <new OPJU>"
                if group.get("delivery"):
                    parameters["delivery"]=group["delivery"]
                    receipt["run_output"]="--output <new directory containing figures.pptx and index.json>"
            receipt["delivery_boundary"]=("A new editable Origin OLE PPT bundle requires private Windows OriginPro and PowerPoint, including clipboard use; verification reopens the embedded project. Desktop double-click and write-back are separate, untested."
                if group.get("delivery") else "A native project requires Windows OriginPro; a PPT bundle additionally requires PowerPoint and the clipboard. No native host was started by discovery.")
        elif mode in {"word_pdf_figure","word_placed_type"}:
            if mode == "word_placed_type":
                from word_placed_pdf_type import BOUNDARY
            else:
                from word_pdf_print import BOUNDARY
            parameters=dict(plan[mode])
            if args.get("source_role_issue"):
                receipt["input_issue"]=args["source_role_issue"]
            else:
                artifacts={a["path"]:a["sha256"] for a in plan["workflow"]["artifacts"].values() if a.get("path")}
                parameters["inputs"]={k:{"file":Path(args[k]).name,"sha256":artifacts[args[k]]} for k in ("source","word")}
            receipt["delivery_boundary"]=BOUNDARY
        elif mode in {"pdf_type_review","pdf_image_review"}:
            parameters=plan[mode]
            receipt.update(args.get(mode.replace("_review","_binding"),{}))
            if args.get('source_role_issue') and (plan['sources'] or parameters.get('issue')):receipt['input_issue']=args['source_role_issue']
            receipt['delivery_boundary']=("Read-only; each saved raster placement on every page at its actual PDF size. Either image axis strictly below the stated PPI; no resampling, visual-quality or journal certification."
                                          if mode=="pdf_image_review" else "Read-only; existing extractable PDF spans at actual page size, not source-PPT font declarations or OCR. Smaller scripts may be intentional. No readability certification.")
        elif mode=="saved_panel_order":
            bound=args.get('panel_order_binding',{})
            parameters=bound.get('parameters',plan['saved_panel_order'])
            receipt.update({k:v for k,v in bound.items() if k!='parameters'})
            if args.get('source_role_issue') and not bound:receipt['input_issue']=args['source_role_issue']
            receipt['delivery_boundary']="Only named charts, illustration groups and named companions translate into existing body slots. Other objects, chart/workbook/cache, group geometry and type stay unchanged; rectangular clearance only."
        elif mode in ("shared_chart_series_edit","chart_source_refresh"):
            if mode=="chart_source_refresh":from chart_source_refresh import BOUNDARY
            else:from shared_chart_series_edit import BOUNDARY
            parameters=plan[mode];receipt.update(args.get("shared_series_binding",{}))
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]=BOUNDARY
        elif mode=="apparatus_move":
            parameters=plan["apparatus_move"]
            if args.get("source_role_issue"):
                receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]="Move one part and reroute its own lines in a new PPTX. No manual drag automation."
        elif mode=="reference_anchor_move":
            bound=args.get('anchor_receipt',{})
            parameters=bound.get('parameters',plan['reference_anchor_move'])
            receipt.update({k:v for k,v in bound.items() if k!='parameters'})
            if args.get('source_role_issue') and not args.get('anchor_input_missing'):receipt['input_issue']=args['source_role_issue']
            receipt['delivery_boundary']="New figure.pptx and reconstruction.json; retain the logical anchor, pin this label. No native leader, scientific inference, visual acceptance or source overwrite."
        elif mode == "scene_request":
            from scene_request_brief import describe_raw
            binding = describe_raw(path, plan["request"], args, digest)
            if binding is None:
                return None
            parameters = binding.pop("parameters")
            receipt.update(binding)
        elif mode == "portable_sphere_edit":
            bound=args.get("portable_sphere_binding");parameters=bound["parameters"] if bound else plan["portable_sphere_edit"]
            if bound:receipt.update({k:bound[k] for k in ("source_sha256","targets","target_count")})
            elif args.get("source_role_issue") and parameters.get("slide") and (parameters.get("sphere") or parameters.get("owner")):
                receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]="Exact captured sphere owner and plan; no historical fallback, no geometry inference or author authentication."
        elif mode == "portable_sphere_issue":
            parameters={"declared_owners":args.get("portable_declared_owners",[])}
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]="Forward-only opt-in; exact native geometry, receipt size and saved bytes checked during generation, not by this brief."
        elif mode == "native_shape_fill":
            bound=args.get("native_shape_fill_binding")
            parameters=bound["parameters"] if bound else plan["native_shape_fill"]
            if bound:
                receipt.update({k:bound[k] for k in ("source_sha256","targets","target_count")})
            elif args.get("source_role_issue") and parameters.get("slide") and (parameters.get("shape") or parameters.get("shapes")):
                receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]="Existing shape fill RGB only; preserve opacity, stroke, geometry, group and connections. No redraw or material inference."
            if "pigment_group" in parameters:
                from group_pigment import BOUNDARY, HELP
                receipt["required_inputs"]=[HELP]
                receipt["delivery_boundary"]=BOUNDARY
                if bound:receipt["tones"]=bound["tones"]
                if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            if "within_group" in parameters:
                receipt["required_inputs"]=["one saved PPTX","slide, unique quoted parent group, unique quoted descendant","one solid RGB"]
                if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
                receipt["delivery_boundary"]="Only this saved descendant RGB in the named parent, not same-named peers, another instance, or an edit to the shared source."
            if parameters.get("preserve_others"):
                receipt["required_inputs"]=["one saved PPTX", "one exact native shape name or semantic ID; page if multiple", "one explicit six-digit RGB"]
                if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
                receipt["delivery_boundary"]="One existing solid fill RGB only; no reconstruction or interpretation of location, color descriptions or outlines."
            if parameters.get("plain_ordinal"):
                receipt["required_inputs"]=["one saved native PPTX","one colour, counting direction and ordinal; slide if multiple","one explicit target RGB"]
                receipt["delivery_boundary"]="One uniquely aligned family of separate, same-size, exact-colour solid native rectangles. Later-object bounds must not potentially cover any band completely. Ambiguity refuses. Only the selected existing RGB changes; no geometry or occluder edit."
            if parameters.get("ruled_ordinal"):
                receipt["required_inputs"]=["one saved PPTX with a reviewed ruled family", "a counting direction and ordinal; page if multiple", "one solid RGB"]
                receipt["delivery_boundary"]="Use current separated native ink in one registered measured family; refuse ambiguous groups/directions. Only one existing strip's RGB changes."
            if parameters.get("gradient_stop"):
                receipt["required_inputs"]=["saved PPTX", "explicit slide, unique quoted shape and existing stop index or exact position", "one RGB, opacity or transparency"]
                receipt["delivery_boundary"]="One existing native gradient stop only; preserve other stops, geometry, lighting direction, overlap order, and the source. UI transparency is one minus opacity. Not a live edit of a reference or a material recipe."
            if parameters.get("shapes"):
                receipt["delivery_boundary"]+=" Explicit names only; if any target is ineligible, no copy is written. This does not bind a chart series or create a live group."
        elif mode == "native_label_edit":
            bound=args.get("native_label_binding")
            parameters=bound["parameters"] if bound else plan["native_label_edit"]
            if bound:
                receipt.update({k:bound[k] for k in ("source_sha256","targets","target_count")})
            elif args.get("source_role_issue") and parameters.get("slide") and (parameters.get("label") or (path and parameters.get("text_equals"))):
                receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]="One simple native label only; keep box and formatting, no chemical interpretation or guarantee longer text will fit."
            if 'text_equals' in parameters:
                receipt["required_inputs"]=["one saved native PPTX","explicit slide and unique complete current text","literal replacement"]
                if not path:receipt["missing_inputs"]=["one saved native PPTX"]
                elif not parameters.get("slide"):receipt["missing_inputs"]=["explicit slide number"]
                receipt["delivery_boundary"]="Match exact current text on the selected slide only. No object-name fallback, substring replacement, chart/data edit or automatic resizing."
            if parameters.get('named_slide_title'):
                from saved_slide_title import BOUNDARY
                receipt['required_inputs']=['one saved native PPTX','one numbered slide and its named ordinary title','quoted complete old and new text']
                receipt['delivery_boundary']=BOUNDARY
                if args.get('source_role_issue'):receipt['input_issue']=args['source_role_issue']
            if 'within_group' in parameters:
                receipt['required_inputs']=['one saved native PPTX','one slide, unique quoted parent and descendant label','one literal replacement']
                receipt['delivery_boundary']='Only this single plain native text box inside the named saved group changes; no change to same-named labels elsewhere, data or chart geometry.'
                if args.get('source_role_issue'):receipt['input_issue']=args['source_role_issue']
            if 'script_digit' in parameters:
                from named_script_digit import BOUNDARY
                receipt["required_inputs"]=["one saved PPTX","explicit slide and unique native label","existing complete explicitly raised or lowered digits and replacement digits"]
                receipt["delivery_boundary"]=BOUNDARY
                if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            if 'move_mm' in parameters:
                receipt["required_inputs"]=["saved PPTX","explicit slide and unique standalone native label","direction and distance in mm"]
                receipt["delivery_boundary"]="Only this in-page text-box offset changes; no layout, connector, source plan or sidecar is updated."
                if 'within_group' in parameters:
                    receipt['required_inputs']=['one saved PPTX','one slide, unique quoted parent and descendant label','one slide direction and distance (mm or inches)']
                    receipt['delivery_boundary']='Only the free label offset inside the selected axis-aligned group changes. Both reported bounds are slide EMU; no parent, connector or same-named sibling is moved.'
            if parameters.get('follow_leader'):
                receipt["required_inputs"]=["saved PPTX","explicit slide and unique native label","direction/distance in mm","one verified two-ended native straight connector"]
                receipt["delivery_boundary"]="Move this label and only its attached end of one native straight connector. Keep the other endpoint and both site bindings; no invented leader or layout."
        elif mode in {"native_grouping","native_layer_order","native_mesh_edge","native_chart_line"}:
            if mode=="native_chart_line":
                from saved_chart_line import BOUNDARY
            elif mode=="native_mesh_edge":
                from named_mesh_edge import BOUNDARY
            elif mode=="native_layer_order":
                from named_layer_order import BOUNDARY
            else:
                from named_native_grouping import BOUNDARY
            parameters=plan[mode];bound=args.get(mode+"_binding",{})
            receipt.update({k:v for k,v in bound.items() if k!="parameters"})
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]=BOUNDARY
        elif mode == "native_group_move":
            bound=args.get("native_group_binding")
            parameters=bound["parameters"] if bound else plan["native_group_move"]
            if bound:
                receipt.update({k:bound[k] for k in ("source_sha256","targets","target_count")})
            elif args.get("source_role_issue") and (parameters.get("coordination") or parameters.get("group") and parameters.get("slide")):
                receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]="A rigid group translation. Preserve descendant XML and internal attachments; do not reroute external connectors."
        elif mode == "native_arrow_edit":
            bound=args.get("native_arrow_binding")
            parameters=bound["parameters"] if bound else plan["native_arrow_edit"]
            if bound:
                receipt.update({k:bound[k] for k in ("source_sha256","targets","target_count")})
            elif args.get("source_role_issue") and parameters.get("slide") and parameters.get("arrow"):
                receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]="One existing arrow's line RGB or width; tips, endpoint bindings, geometry, dash and other styles retained."
        elif mode == "optical_liquid_edit":
            # _source_args already used the exact same read-only validator
            # and source hash used for execution. Do not guess from the text.
            bound=args.get("optical_liquid_binding")
            parameters=(bound["parameters"] if bound else plan["optical_liquid_edit"])
            if bound:
                receipt.update({k:bound[k] for k in ("source_sha256","group","targets","target_count")})
            elif args.get("source_role_issue") and parameters.get("vessel"):
                receipt["input_issue"]=args["source_role_issue"]
            receipt["delivery_boundary"]="RGB-only changes in a new saved deck; original alpha, geometry and z-order retained; no redraw."
        elif mode == "native_panel_grid":
            from native_panel_grid import require_one_slide,print_type_handoff
            if "width_mm" in plan["native_panel_grid"]:receipt["print_type_review"]=print_type_handoff(plan["native_panel_grid"]["width_mm"])
            parameters = {k:v for k,v in plan["native_panel_grid"].items() if k != "missing"}
            if 'reference_layout' in parameters:
                actual=args.get('native_panel_grid',{})
                receipt['required_inputs']=['one specifically named one-page layout with native panel frames','one named native donor per slot','new .pptx']
                receipt['delivery_boundary']='Reference page geometry only, and exactly the named labels if requested; no reference artwork, master, notes or data are copied. Author images are not auto-segmented.'
                if actual.get('missing'):receipt['input_issue']=actual['missing']
                else:parameters['bound_reference']=actual.get('bound_reference',{})
            elif 'source_pages' in parameters:
                actual=args.get('native_panel_grid',{})
                receipt['required_inputs']=['one native PPTX','complete ordered list of visible source slides','rows × columns and a new output file']
                receipt['delivery_boundary']='Actual presentation order only; no unselected slides or notes are imported; native contents and themes verified at execution.'
                if actual.get('missing'):receipt['input_issue']=actual['missing']
                else:parameters['bound_pages']=actual.get('bound_pages',[])
            elif inspect_content and not receipt["missing_inputs"]:
                for item in plan["sources"]:
                    require_one_slide(Path(item))
            if parameters.get("preserve_source_photo"):
                receipt["delivery_boundary"]="Hybrid only after a separate original photo, native overlays, fitting crop, preserved internal bytes and native chart data are verified. No photo provenance or desktop rendering is inferred."
        elif mode == "raw_micrograph":
            micro=plan.get("raw_micrograph") or {}
            parameters={k:micro[k] for k in ("size_px","bar_requested","bar_nm","bar_unit","roi_px") if k in micro}
            if micro.get("calibration"):
                parameters["calibrated_nm_per_px"]=micro["calibration"]["step_nm"]
            receipt["delivery_boundary"]="Hybrid preserves original photograph; annotations only, not particle counts"
        elif mode=="explicit_single_lint":
            from caption_bindings import native_refs_requested
            from journal_document_roles import lint_text
            role=args.get("explicit_lint_part")
            receipt["delivery_boundary"]="Read-only in the selected document; fields use only saved local evidence. No other manuscript, Word refresh or write."
            parameters={"documents":[role] if role in {"main","si"} else [],"operations":["lint_manuscript"]}
            if issue:=args.get("source_role_issue"):
                if path or plan.get("rejected_lint_sources"):receipt["input_issue"]=issue
            elif path:
                receipt["source_sha256"]=digest
                parameters.update(selected_document={"role":role,"file":path.name},native_ref_roles=[role] if native_refs_requested(lint_text(plan["request"])) else [])
                if not args.get("spec") and (plan["route"].get("parameters",{}).get("journal") or args.get("profile")):
                    from journal_library import lint_profile
                    prof=lint_profile(lint_text(plan["request"]),part=role) or {}
                    policy=prof.get("provenance",{})
                    parameters["journal"]={k:policy[k] for k in ("id","article_type","part","stage") if k in policy}
                if args.get("spec"):parameters["rule_file"]=Path(args["spec"]).name
        elif mode=="explicit_joint_lint":
            from caption_bindings import journal_ref_roles
            from journal_document_roles import lint_text
            native = journal_ref_roles(lint_text(plan["request"]), joint_read_only=True)
            receipt["delivery_boundary"]="Read-only; use verified names or main-then-SI order. No figure, Word field refresh or journal compliance is certified."
            if native:
                receipt["delivery_boundary"] += " Inspect saved local main-story REF/PAGEREF only in the listed roles; never resolve across files."
            if args.get("companion") and not args.get("source_role_issue"):
                roles=[]
                artifacts = {a["path"]: a for a in plan["workflow"]["artifacts"].values() if a.get("path")}
                for role, field in (("main","source"), ("si","companion")):
                    a=artifacts[args[field]]
                    roles.append({"role":role,"file":Path(a["path"]).name,"source_sha256":a["sha256"]})
                spec = artifacts.get(args.get("spec"))
                parameters={"role_basis":args["lint_role_basis"],"documents_in_order":roles,
                            "native_ref_roles":[r for r in ("main","si") if r in native],
                            "journal":None if spec else plan["route"].get("parameters",{}).get("journal")}
                if spec:
                    parameters["rule_file"]={"file":Path(spec["path"]).name,"sha256":spec["sha256"]}
        elif mode == "bound_micrograph_edit":
            parameters=plan.get("bound_scale_edit") or {}
            if inspect_content and path and not receipt["missing_inputs"]:
                from raw_micrograph import checks
                part=parameters["panel"]
                matches=[r for r in checks(path)["panels"] if r.get("id")=="micro:"+part+":calibration"]
                if len(matches)!=1:
                    raise ValueError("No unique verified source-bound bar on the selected panel")
        elif mode == "native_cube_surface":
            from native_cube_surface import source_options
            parameters = args.get("volume_level") or {}
            if inspect_content and not receipt["missing_inputs"]:
                cfg = json.loads(Path(args["volume_options"]).read_text("utf-8-sig")) if args.get("volume_options") else None
                parameters = {k:v for k,v in source_options(plan["request"],cfg,digest).items() if k in {"level", "magnitude"}}
        elif mode == "xrd_peak_figure":
            from route_support import xrd_chart_source_table
            parameters = {k:v for k,v in (args.get("xrd_chart") or {}).items() if k != "missing"}
            if inspect_content and path:
                t = xrd_chart_source_table(path, radiation=parameters.get("radiation"), allow_windows=True)
                receipt["table"] = {"columns":t["header"],"rows":t["rows"]}
        elif mode in {"manuscript_semantics", "manuscript_lint"}:
            if issue := args.get("source_role_issue"):
                receipt["input_issue"] = issue
            elif digest:
                receipt["source_sha256"] = digest
                receipt["input_kind"] = "DOCX with Word main part; contents not audited in discovery"
            if args.get("front_fields"):
                parameters["requested_fields"] = list(args["front_fields"])
        elif mode == "word_figure_image":
            bound = args.get("word_image_binding")
            if args.get("source_role_issue"):
                receipt["input_issue"] = args["source_role_issue"]
            if bound:
                receipt["source_sha256"] = bound["source_sha256"]
                parameters = dict(bound)
            receipt["delivery_boundary"] = "New DOCX; only a verified embedded raster occurrence. No caption rewrite, REF/SEQ refresh or desktop Word verification."
        elif mode == "saved_electron_relink":
            bound = args.get("electron_overlay_binding")
            if args.get("source_role_issue"):
                receipt["input_issue"] = args["source_role_issue"]
            if bound:
                receipt["source_sha256"] = bound["source_sha256"]
                parameters = dict(bound)
            receipt["delivery_boundary"] = "Existing native electron/proton annotations on one slide only. Molecule CDX, previews, other slides and paint stay intact. No ChemDraw or PowerPoint host starts."
        elif mode == "named_organic_events":
            bound = args.get("organic_event_binding")
            if args.get("source_role_issue"):
                receipt["input_issue"] = args["source_role_issue"]
            if bound:
                receipt["source_sha256"] = bound["source_sha256"]
                parameters = dict(bound)
            receipt["delivery_boundary"] = "Authored chemical structures are ChemDraw OLE; arrows/labels are PowerPoint objects. Discovery checks event declarations, not reaction plausibility or a real ChemDraw desktop roundtrip."
        elif mode=="xrd_candidate_report":
            from xrd_readonly import BOUNDARY, read_table
            parameters=args.get("xrd_candidates",{})
            receipt["delivery_boundary"]=BOUNDARY
            if args.get("source_role_issue"):receipt["input_issue"]=args["source_role_issue"]
            elif inspect_content and path:
                t=read_table(path,digest,parameters)
                receipt.update(source_sha256=digest,table={"columns":t["header"],"rows":t["rows"]})
        elif mode == "xanes_report":
            from route_support import xanes_source_table
            parameters = args.get("xanes") or {}
            if inspect_content and path:
                t, factor = xanes_source_table(path,**{k:v for k,v in parameters.items() if k in ("energy_unit","declared_absorption","question","sample_count","xdi_mode")})
                receipt["table"] = {"columns":t["header"],"rows":t["rows"], "energy_scale_to_eV":factor}
                if t.get("xdi_binding"): receipt["xdi_binding"]=t["xdi_binding"]
        elif mode == "crystal_structure":
            parameters = plan.get("contact_policy") or {}
            receipt["source_sha256"]=digest
            receipt["delivery_boundary"]="Fixed-view native editable atoms/rods from a declared distance rule; not inferred chemical bonding or an interactive 3-D model. CIF symmetry and site checks run before rendering."
        elif mode == "reference_figure_reconstruction":
            if args.get("reference_data_source"):
                receipt["source_roles"]={"visual_reference":Path(path).name,"quantitative_source":Path(args["reference_data_source"]).name,
                    "mapping_verified":False,"next":"Review the supplied table and scientific series mapping; never infer source values from pixels."}
            if args.get("reference_plan") and inspect_content:
                from reference_reconstruction import bound_reference_plan
                config=Path(args["reference_plan"])
                plan_sha=(plan["workflow"]["artifacts"].get("source_2") or {}).get("sha256")
                spec = bound_reference_plan(config,path,digest,expected_plan_sha256=plan_sha,require_portable=args.get("require_portable_reference") is True)
                from reference_visible_disks import reject_known_full_disks
                reject_known_full_disks(spec,plan["request"])
                from reference_style import bind_enhancement_request
                bind_enhancement_request(spec.get("style_policy"),plan["request"])
                if "chart_figure" in spec:
                    from reference_chart_figure import bind_chart_instructions
                    from chart_source_columns import bind as bind_source_columns
                    spec=bind_source_columns(bind_chart_instructions(spec,plan["request"]),plan["request"])
                    if isinstance(spec["chart_figure"],dict) and "native_legend" in spec["chart_figure"]:
                        parameters={"native_legend":spec["chart_figure"]["native_legend"]}
                    panels=spec["chart_figure"].get("panels") if isinstance(spec["chart_figure"],dict) else None
                    if isinstance(panels,list) and any(isinstance(p,dict) and "reverse_x" in p for p in panels):
                        parameters={**(parameters or {}),"numeric_x_display":[{"id":p.get("id"),"reverse_x":p["reverse_x"]} for p in panels if isinstance(p,dict) and "reverse_x" in p]}
                    if isinstance(panels,list) and any(isinstance(p,dict) and "workbook_layout" in p for p in panels):
                        parameters={**(parameters or {}),"panel_workbooks":[{"id":p.get("id"),"layout":p["workbook_layout"]}
                                    for p in panels if isinstance(p,dict) and "workbook_layout" in p]}
                scene_check=None
                if "portable_spheres" in spec:
                    from reference_reconstruction import _normalise_request
                    normalized=_normalise_request(spec)
                    if normalized["portable_spheres"]:
                        from reference_scene_bridge import plan_scene_reference
                        scene_check=plan_scene_reference(config,normalized)
                        receipt.update(source_sha256=digest,reviewed_plan_sha256=plan_sha,
                                       delivery_boundary="Declared source-bound native sphere owners; actual issuance, shape/size/style checks and visual review remain separate.")
                        parameters={"portable_spheres":True,"declared_sphere_owners":scene_check["declared_sphere_owners"]}
                receipt["plan_kind"] = ("scene_ir" if "scene_ir" in spec else
                                        "chart_figure" if "chart_figure" in spec else "object plan")
                if spec.get("relations") and receipt["plan_kind"] == "object plan":
                    from reference_relations import review_declared
                    receipt["relation_review"] = review_declared(spec)
                if "apparatus_map" in spec:
                    from apparatus_workflow import describe_map
                    graph=describe_map(spec,path,digest)
                    receipt.update(plan_kind="reviewed apparatus map", apparatus_map=True,
                                   delivery_boundary="Bound components and endpoints; no physical inference or automatic visual acceptance.")
                    parameters={"nodes":len(graph["nodes"]), "links":len(graph["links"])}
                elif reviewed_brief and not receipt["missing_inputs"] and plan_sha and digest:
                    if "scene_ir" in spec:
                        from reference_handoff_brief import reviewed_scene
                        summary=reviewed_scene(config,spec,digest,plan_sha,checked=scene_check)
                        if summary:receipt["bound_scene_brief"]=summary
                    elif not (spec.get("objects") or spec.get("chart_figure") or spec.get("composition")):
                        raise ValueError("Supply a reviewed, nonempty set of objects, a scene or a chart plan")
            elif args.get("reference_spec"):
                if "apparatus_map" in args["reference_spec"]:
                    graph=args["reference_spec"]["apparatus_map"]
                    receipt.update(plan_kind="local apparatus trace", apparatus_map=True,
                                   delivery_boundary="Offline OCR and line trace; inspect labels and direction after rendering.")
                    parameters={"nodes":len(graph["nodes"]), "links":len(graph["links"])}
                else:
                    receipt["plan_kind"] = "exact flat primitives"
    except (ValueError, OSError, KeyError, BadZipFile) as error:
        # Invalid supplied content is distinct from an absent attachment.
        receipt["input_issue"] = str(error)
        if mode in {"scene_request","xrd_candidate_report"}:
            receipt["missing_inputs"] = [str(error)]
    receipt["state"] = "invalid_supplied_input" if receipt.get("input_issue") else "needs_input" if receipt["missing_inputs"] else "bound_not_executed"
    if mode=="saved_panel_order" and args.get('panel_order_binding') and not args.get('operations'):receipt["state"]="already_in_requested_order"
    if mode == "scene_request" and receipt["state"] == "bound_not_executed" and receipt.get("guarded_inputs"):
        receipt["state"] = "intent_bound_native_review_pending"
    if parameters:
        receipt["parameters"] = parameters
    return receipt
