# SPDX-License-Identifier: MIT
"""Dedicated reference-figure reconstruction workflow.

This entry point keeps a raster reference as provenance while requiring an
explicit object plan for the editable reconstruction. It never claims that an
unannotated image has been semantically decomposed automatically.
"""
from __future__ import annotations

import argparse
import json
import re
from hashlib import sha256
import sys
from pathlib import Path

from figure_reconstruction import describe, reconstruct, compare_regions, visual_risks, expand_objects
from audit_pptx import audit
from reference_scene import decompose, label_risks

MODES = {"Native", "Hybrid", "Rendered"}


def _measure_reference(data):
    # All pixel-derived observations describe the very same bytes.
    from io import BytesIO
    from reference_style import source_style
    info = describe(data)
    return {**info, "style_policy":source_style(BytesIO(data)),
            "scene_candidates":decompose(BytesIO(data))}


def inspect_reference(path: Path) -> dict:
    from reference_observations import observe

    path = Path(path)
    return {
        "source": path.name,
        **observe(path.read_bytes(), _measure_reference),
        "workflow": "reference_figure_reconstruction",
        "requires_explicit_objects": True,
        "supported_delivery_modes": ["Native", "Hybrid"],
        "rendered_only_allowed": False,
        "limitations": [
            "Complex scientific semantics require user annotations or a reviewed plan",
            "The reference image is provenance and is not itself split into editable objects",
        ],
    }


def _signed_surface_handoff(request, source_sha):
    """Guide the agent when the requested picture is explicitly a signed field."""
    terms = ("电子云", "分子轨道", "原子轨道", "轨道波瓣", "正负等值面",
             "orbital", "electron cloud", "signed isosurface", "phase-colored surface",
             "phase-coloured surface")
    text = str(request or "").casefold()
    if "orbital shaker" in text or not any(term in text for term in terms):
        return []
    return [{
        "visual_feature": "signed field / orbital lobes: bind displayed phases and view to this image",
        "entry": "scene_ir mesh_scene (explicit finite surface vertices/faces)",
        "doc": "references/figure-reconstruction.md#signed-surface-reference",
        "reference_sha256": source_sha,
        "review_in_scene_metadata": {
            "field_source": "Supplied scalar grid/mesh or separately declared analytic model; PNG alone is not a field.",
            "phase_display_anchors": "For each display color, bind a visible labeled lobe/region, sample location and RGB on this reference. Red is not universally positive.",
            "view_framing": "Record screen-axis direction, roll, projected bounds, uniform scale and a front/back overlap landmark. Unknown physical camera/level stays unknown.",
            "occlusion_edit": "If one ring can hide and reveal another part, share a camera and depth order across layers; name logical components for count-checked batch edits.",
        },
        "acceptance": "Compare each displayed color region separately on the real exported slide; verify an edit of one named component and the unchanged remainder.",
    }]



def _all_scheme_parts_editable(request):
    """An editable arrow on a raster molecule is not a request for an all-native figure."""
    for clause in re.split(r"[,，;；。]", request):
        if re.search(r"不必|无需|不需要|不用|并非|不是|not all", clause, re.I):
            continue
        if not re.search(r"可(?:以)?(?:独立|单独|二次)?编辑|能(?:独立|单独|二次)?编辑|可在.{0,12}(?:编辑|改)|editable", clause, re.I):
            continue
        if ((re.search(r"箭头|arrows?", clause, re.I) and re.search(r"分子|结构式|molecules?", clause, re.I))
                or re.search(r"(?:所有|全部|每个)(?:的)?(?:元素|对象|组分)|all (?:parts|elements|objects)", clause, re.I)
                or re.fullmatch(r"\s*(?:要求|需要|希望)?(?:全部|全都|都)可编辑\s*[.!！]?", clause)):
            return True
    return False


def requested_portable_reference(text):
    """One explicit request, never infer an edit protocol from a caption or a sphere's subject."""
    return bool(re.fullmatch(r"\s*(?:请)?(?:按|根据)(?:这张)?参考图(?:重建|复刻)(?:为|成)支持跨环境球体改色的原生\s*PPTX[。.]?\s*",text,re.I))


def reconstruction_handoff(path: Path, request: str = "") -> dict:
    """Give the calling agent evidence and concrete existing routes, not guessed science."""
    path = Path(path)
    inspected = inspect_reference(path)
    from drawingml import EMU_PER_LOGICAL_PX, EMU_PER_PT
    style=inspected["style_policy"]
    w, h = inspected["size_px"]
    # Logical scene pixels are not necessarily the original image pixels.
    scale = min(1.0, 5040 / max(w, h))
    scene_page = {"width": round(w * scale, 6), "height": round(h * scale, 6)}
    packet = {
        **inspected,
        "reference_path": str(path.resolve()),
        "user_request": request,
        "stage": "inspect_then_agent_plan",
        "science_first": ("Identify the subject and read each panel as a claim. For a schematic, check how it works "
                          "against applicable source material; resolve genuine gaps with primary sources. "
                          "A redraw alone is not a demand for exact copying. Correct only confirmed depiction errors "
                          "in a new draft and disclose them separately. Preserve explicit exact copies and style-only "
                          "scope, report doubts separately. Never alter measurements or specified molecular identity. "
                          "Re-read the export without its caption."),
        "style_policy":style,
        "style_instruction":"Match the observed visual treatment by default. Flat fills, line art and plain paper schematics stay flat. Measured gentle shading need not be made glossy. Recreate visible lighting on the relevant objects only. Explicit enhancement is a separate requested change, never implied by a material name or by a stress-test example.",
        "plan_template": {"style_policy":{"mode":"preserve"}, "source": str(path.resolve()), "sha256": inspected["sha256"],
                          "width_mm": 160, "delivery_mode": "Native", "objects": []},
        "chart_plan_template": {"style_policy":{"mode":"preserve"},"source":str(path.resolve()),"sha256":inspected["sha256"],"delivery_mode":"Native","width_mm":180,"chart_figure":{"panels":[]}},
        "advanced_plan_template": {"style_policy":{"mode":"preserve"}, "source": str(path.resolve()), "sha256": inspected["sha256"],
                                   "delivery_mode": "Native", "scene_ir": {"schema_version": 1, "page": scene_page, "objects": []}},
        "other_scientific_input_guides":{"disk_layers":"Whole white page: disk-layers PNG NEW_PLAN.json (review hidden arcs/order; --visible-only for opaque flat disks). One agent-reviewed rim: local-arcs IMAGE BOXES.json NEW_DIR (evidence only).", "visible_flat_polygons":"For a flat projected diagram, run reference_reconstruction.py visible-polygons PNG NEW_DIR for numbered measured perimeter candidates; review IDs, never infer hidden parts. See references/reference-reproduction.md#visible-polygon-candidates.", "signed_surface":"references/figure-reconstruction.md#signed-surface-reference"},
        "capability_handoffs": [
            *_signed_surface_handoff(request, inspected["sha256"]),
            {"visual_feature":"flat diagrams, line art, ordinary publication schematics and modest tonal ramps",
             "entry":"scripts/reference_reconstruction.py", "parameters":["rect", "ellipse", "path", "stroke", "width_pt", "style_policy.mode=preserve"],
             "doc":"references/figure-reconstruction.md",
             "native_labels": {
                 "basic":"label: box_px, text, size_pt, optional font_name, bold, italic, color, rotation; one centered native text box.",
                 "advanced":"scene_ir text: geometry.text or geometry.runs; style.font_name, font_size, font_bold, font_italic and text_alignment.",
                 "scripts":"Use _{...} or ^{...} for actual native script runs at the label's nominal size (baseline -25000/+30000); not a second small text box. Arbitrary source baselines are not inferred or exposed by these standard labels.",
                 "font_evidence":"Only specify a family supplied or deliberately reviewed by the author. Raster/outlined text alone does not identify it; font availability and actual rendering remain separate checks. Isolate main and script ink from nearby lines."},
             "unit_contract": {
                 "basic_objects": {"width_pt":"final_slide_pt", "size_pt":"final_slide_pt"},
                 "advanced_scene_ir": {"style.line_width":"logical_scene_px", "style.font_size":"pt"},
                 "emu_per_logical_scene_px":EMU_PER_LOGICAL_PX, "emu_per_pt":EMU_PER_PT,
                 "template_scene_px_per_reference_px":scale,
                 "use":"For the unmodified full-image advanced_plan_template, multiply measured reference stroke pixels by this uniform scale to obtain root-level style.line_width. Do not convert that width to points. Recompute mapping for a new crop, page or group transform. Font size is a nominal point size, not measured glyph ink height."},
             "boundary":"Start with the simplest source-matching native paint; no unobserved shadows, glossy highlights or bevels."},
            {"visual_feature":"flat measured line, scatter and column panels with editable underlying values",
             "entry":"scripts/reference_reconstruction.py build reviewed-plan.json OUTPUT",
             "parameters":["chart_figure", "source-pinned original CSV, panel boxes, axes, category/XY series"],
             "doc":"references/figure-reconstruction.md",
             "boundary":"Use actual numeric tables, never estimated pixels; native PPT charts have embedded workbooks, not Origin OLE."},
            {"visual_feature": "shaded particles, surfaces, metal/oxide roles and material light direction",
             "entry": "scripts/reference_reconstruction.py", "parameters": ["sphere", "surface", "appearance=auto", "light_from", "particle_fields"],
             "doc": "references/figure-reconstruction.md"},
            {"visual_feature": "causal arrows, transport trails, labels bound to objects",
             "entry": "scripts/reference_reconstruction.py", "parameters": ["relations", "trail", "anchor_id", "relation_field", "composition"],
             "reviewed_components":"Basic objects may use component_groups for contiguous IDs. Basic objects and Native scene_ir text nodes can pin required_labels {id: exact native text}. Check visibility, position and arrow direction separately.",
             "attached_native_markers":"For one reviewed attached scene_ir.connections edge, head is its source/start marker (default none), tail its target/end marker (default triangle). Set both from the reference without swapping the endpoints or duplicating the line. Use none for a known unmarked end; do not infer direction from subject matter. See references/native-connections.md.",
             "simple_native_direction":{"scene_ir":"path.geometry.commands: one open path; geometry.end_marker: triangle, stealth or arrow, or {type,width,length} with sm/med/lg size classes; style.fill:null plus explicit visible RGB stroke and positive line_width",
                  "use":"Keeps the marker on the last path point, even inside a semantic group. Later edit that named arrow's stroke on a saved slide. Plain legacy objects.path uses arrow:true for a triangular end.",
                  "boundary":"Choose only an observed direction. Separate filled icons or unlabeled lines do not imply arrowheads; a free arrow is not an attached connector, routed relation or molecular mechanism."},
             "doc": "references/figure-reconstruction.md"},
            {"visual_feature":"visible slots, cutaway face outlines and apertures in a planar plate, mask or device cross-section",
             "entry":"scripts/reference_reconstruction.py build reviewed-plan.json OUTPUT (scene_ir; advanced_plan_template.scene_ir.objects; resubmit original image + reviewed plan through the unified entry)",
             "parameters":["region","geometry.op=difference","geometry.a: reviewed polygon","geometry.b: reviewed cut contour"],
             "doc":"references/scene-regions.md",
             "boundary":"Only subtract a visible, explicitly reviewed opening. The result is an editable compound path, not a white overlay, an inferred hidden cavity, an automatic 3D cut, or a live Boolean in PowerPoint. Preserve the source finish; a slot does not imply gloss."},
            {"visual_feature":"an explicitly modelled open angular sector through an axisymmetric tube or tapered sleeve",
             "entry":"scripts/reference_reconstruction.py build reviewed-plan.json OUTPUT (advanced_plan_template.scene_ir.objects: mesh_scene with geometry.porous_shell and opaque_visibility.mode=local_depth)",
             "parameters":["porous_shell","stations: height, inner_radius, outer_radius", "start_deg, sweep_deg (retained arc)", "segments", "colors: exterior, lumen, section"],
             "doc":"references/scene-mesh.md",
             "boundary":"Requires supplied or separately reviewed illustrative profile and camera; no radii, wall thickness or angular span are inferred from this raster. The cut extends through the whole axial height; use reviewed 2D contours for a merely visible partial opening. No implicit gloss."},
            {"visual_feature": "native projected 2.5D solids, hollow pipes, periodic cells, editable paths and grouped structures",
             "entry": "scripts/reference_reconstruction.py build reviewed-plan.json OUTPUT (scene_ir; extended registry)", "parameters": ["sphere_material", "hollow_revolution", "hollow_surface", "spatial_sweep", "periodic_structure", "ball_stick", "visual_region"],
             "doc": "references/scene-compiler.md",
             "fine_plain_rules":"For a reviewed flat level diagram, line_profiles=[group or straight-rule IDs] measures only small transverse offsets and thickness; see references/reference-reproduction.md. Not OCR, arrowheads or endpoint recovery.",
             "reviewed_polygon_paint":"For an opaque projected assembly made of unoutlined convex M/L/Z faces, face_paint=visible_opaque_faces samples only their visible interiors; see references/reference-reproduction.md. Explicit geometry and stacking order are still required.",
             "visible_paint_vs_material":{
                 "known_3d":"sphere_material.material.base_rgb is an input to its particular native lighting recipe, not the RGB measured in a rendered bead. Display samples do not determine physical pigment, roughness or an unknown light.",
                 "authored_2d":"If the author's actual 2D stops and focus are known, use a native ellipse with style.fill.stops ([position %, RGB, opacity %]), path=circle and shape-relative focus. A nonuniform/offset SVG radius or another renderer's interpolation is not automatically equivalent. Plain or weakly linear paint should stay plain or measured linear.",
                 "check":"Use a named isolated review_regions rectangle and a real exported PNG: reference_reconstruction.py assess ... --reference SOURCE --preview EXPORT --tone-region NAME=RRGGBB (declared paper). Compare source/preview means and signed RGB evidence, not a numeric inverse or an automatic acceptance."},
             "optional_native_reedit": {"reviewed_plan_field": {"portable_spheres": True},
                 "requires":"Native advanced scene_ir with author-reviewed coordinated sphere or atom/bond geometry; no coordinates or light are inferred from this PNG.",
                 "effect":"Keep identical native appearance; capture original sphere plans for later scoped base-color edits. Not for flat or projected-gloss substitutes.",
                 "doc":"references/portable-native-spheres.md"}},
            {"visual_feature": "glossy projected particles from a screen-space reference, separately editable reflection and light direction",
             "entry": "scripts/reference_reconstruction.py build reviewed-plan.json OUTPUT (scene_ir, sphere_material)",
             "parameters": ["appearance.kind=projected_gloss", "aspect_y", "light_from", "rim_light_from"],
             "doc": "references/sphere-material.md",
             "boundary": "Choose after actual visual comparison; this is a 2D projection recipe, not a calibrated 3D model or inferred XYZ."},
            {"visual_feature": "layered catalyst slabs, slanted particle rows, visible front and side walls with native occlusion order",
             "entry": "scripts/reference_reconstruction.py build reviewed-plan.json OUTPUT (scene_ir, projected_surface)",
             "parameters": ["projected_surface", "rows", "radii", "palette", "light_from"],
             "doc": "references/projected-surface.md",
             "boundary": "Use reviewed visible screen-space landmarks; not a CIF or inferred molecular structure."},
            {"visual_feature": "oblique editable metal faces or tube-side profiles with one page-aligned highlight, not repeated local color bands",
             "entry": "scripts/reference_reconstruction.py build reviewed-plan.json OUTPUT (scene_ir, closed path/svg_path)",
             "parameters": ["style.fill.page_affine_rgb.start", "style.fill.page_affine_rgb.end", "opaque RGB stops"],
             "doc": "references/scene-compiler.md",
             "boundary": "Fixed 2D illustration only; does not infer optical properties or 3D flow. For observed single-pigment opacity changes only, separate reviewed closed shapes may use style.fill.page_affine_alpha with a shared page axis. Keep plain fills/line art plain; not refraction."},
            {"visual_feature": "actual three-dimensional geometry or Cube field with measured coordinates",
             "entry": "scripts/rendered_scientific_3d.py", "parameters": ["supplied structure/field", "camera", "material", "Hybrid when a rendered body is authorized"],
             "doc": "references/rendered-3d.md"},
            {"visual_feature": "editable multi-panel publication layout and already-native component reuse",
             "entry": "scripts/graphical_abstract.py", "parameters": ["native panel", "page_mm", "panel composition"],
             "doc": "references/graphical-abstract.md"},
            {"visual_feature": "subsequent versioned object, relation, color or shape edit",
             "entry": "scripts/reference_reconstruction.py refresh / scripts/edit_native.py / scripts/scene_workflow.py",
             "parameters": ["reconstruction.json", "semantic_id", "saved PPTX", "Scene IR"],
             "doc": "references/local-editing.md"},
        ],
        "next_action": "Inspect the actual image and preserve its visual style unless enhancement was explicitly requested; build an explicit object/Scene IR plan with the applicable existing tools. Preserve source hash, object roles, depth, lighting, occlusion, verified connections and editable boundaries. For quantitative plots, bind original numeric tables and verified axes instead of tracing or estimating values. Compare the actual exported candidate against the reference before final delivery. The agent prepares the plan; ask the user only about unresolved scientific intent, not routine JSON syntax.",
        "automatic_reconstruction": "Only exact separated flat primitives may be recovered without a reviewed plan; never infer a molecular or 3D structure solely from a reference image.",
    }
    if re.search(r"(?:反应|化学|催化).{0,4}机理|有机反应|合成路线|电子箭头|结构式|分子结构|"
                 r"分子.{0,5}箭头|箭头.{0,5}分子|reaction mechanism|reaction scheme|electron[- ]flow",request or "",re.I):
        packet["chemistry_handoff"] = {
            "reference_sha256": inspected["sha256"],
            "require_split_native": _all_scheme_parts_editable(request),
            "visual": {"entry": "scripts/scientific_ppt.py", "request": request,
                       "sources": [str(path.resolve()), "reviewed-plan.json"],
                       "plan": "advanced_plan_template",
                       "review": "Use named visible molecule/stage groups, paths, labels and directed arrows. "
                                 "Do not use the page image as a reconstruction. For an authored compatible SVG, "
                                 "use the direct editable vector route in references/organic-synthesis.md."},
            "chemical_model": {"route": "organic_synthesis_route / organic_mechanism",
                               "entry": "scripts/scientific_ppt.py", "request": "绘制有机反应机理",
                               "route_request": "绘制完整有机合成路线图，使用所给结构和条件，保留可编辑化学分子和电子箭头",
                               "inputs": "Separately verified structures, atom/bond anchors and author-defined steps; "
                                         "preserve unresolved identities, charge and stereochemistry as unknown.",
                               "doc": "references/organic-synthesis.md"},
            "boundary": "Native DrawingML edits the appearance; it is not a bond graph. A separately verified "
                        "chemical model can use ChemDraw molecular objects and native PPT arrows. Never guess "
                        "molecular identity, bond order or electron direction from an unclear raster.",
        }
        packet["next_action"] = ("Use chemistry_handoff: distinguish a redrawn appearance from atom/bond "
                                 "editing, and use the author source for scientific identities. " + packet["next_action"])
    from reference_style import reviewed_enhancement_candidate
    from reference_finish_intent import clauses, constraints, _negative
    keep=constraints(request)
    if keep:packet['reference_finish_constraints']=keep
    change=reviewed_enhancement_candidate(request)
    if change:
        packet['review_enhancement_request']={'mode':'enhance','requested_change':change}
        packet['next_action']="An explicit change of finish was requested. Preserve other regions, prepare a reviewed plan for the named change, and record that change separately from matching the source. " + packet['next_action']
    if requested_portable_reference(request):
        packet["portable_sphere_request"]="Supply the authored scene and its reviewed advanced plan with portable_spheres:true; the image alone cannot identify eligible spheres. Keep plain artwork plain."
        if not style["plain_native_guard"]:
            packet["advanced_plan_template"]["portable_spheres"]=True
    if style['plain_native_guard'] and not change:
        # Discovery is not a checklist. Keep layout/paths/labels/re-editing
        # active; make source-incompatible recipes discoverable but not the
        # default instructions for a visibly flat drawing.
        optical={'sphere','sphere_material','appearance.kind=projected_gloss','projected_surface','camera'}
        all_routes=packet['capability_handoffs']
        deferred=[r for r in all_routes if optical.intersection(r.get('parameters',()))]
        packet['capability_handoffs']=[r for r in all_routes if r not in deferred]
        packet['optional_for_changed_style_or_separate_data']=[r['entry'] for r in deferred]
    # Antialiasing or a varied palette can leave the image finish unreviewed.
    # Offer this recipe only for named site arrays and source/plain intent;
    # the hint itself does not approve the match or supply any landmarks.
    site_term=re.compile(r'位点阵列|站点阵列|投影[位站]点|表面[位站]点|读出点阵|检测点阵|\b(?:projected sites?|site arrays?|readout arrays?)\b',re.I)
    flat_term=re.compile(r'(?:纯色|实色)椭圆|\b(?:unlit|flat|solid[- ]colou?r(?:ed)?)\s+(?:sites?|ellipses?|arrays?)\b',re.I)
    parts=clauses(request)
    site_array=any(site_term.search(part) and not _negative(part) for part in parts)
    flat_words=[part for part in parts if flat_term.search(part)]
    if site_array and not change and not any(_negative(p) for p in flat_words) and (style['plain_native_guard'] or flat_words):
        packet['capability_handoffs'].append({'visual_feature':'Explicit flat site array with reviewed row/column landmarks',
            'entry':'reviewed scene_ir projected_surface with appearance.mode=flat',
            'parameters':['projected_surface','appearance.mode=flat','rows','radii','palette'],
            'doc':'references/projected-surface.md','boundary':'Only if flat sites match the author reference. Supply the observed centers and row/column identities; no generated glow, hidden sites or inferred lattice.'})
    layered_leader=(re.search(r'引线|标注线|leader',request,re.I) and re.search(r'遮挡|叠放|前后|occlu|paint order',request,re.I))
    grouped_link=(re.search(r'引线|标注线|连接符|连接线|箭头|leader|connector|arrow',request,re.I) and
                  re.search(r'同一组|同组|成组|一起分组|组内|同一个组|same group|group together|grouped (?:arrow|connector|leader)',request,re.I))
    if layered_leader or grouped_link:
        packet['attached_leader_layers']={
            'plan':'Use reviewed scene_ir.connections with explicit rect/ellipse or fixed unrotated text-frame IDs and native sites; tail:none for a leader. Endpoints are at the root by default. If the line and endpoints must move as one authored group, within_group names their direct parent. paint_before names a foreground sibling immediately above the line.',
            'boundary':'Never infer hidden geometry, link ownership or scientific direction. A real editable connector remains behind the foreground. Without a reviewed layer, ordinary connections retain overlay order.',
            'doc':'references/native-connections.md'}
    if re.search(r'标签|标注|caption|label',request,re.I) and re.search(r'引线|leader',request,re.I):
        packet['text_leader_anchor']={
            'reviewed_plan':'A fixed unrotated text node (explicit text_alignment, width and height) can be a source or target in scene_ir.connections. Use its rectangle frame sites 0 top / 1 left / 2 bottom / 3 right, not inferred glyph edges. Multiple declared leaders can share it in the same container.',
            'scope':'Keep a bare label as text; no plaque, proxy or automatic connection for nearby labels. Use tail:none when the observed leader has no arrow. A literal edit on its saved text box need not edit each line.',
            'doc':'references/native-connections.md'}
    if path.suffix.lower()=='.png':
        packet['other_scientific_input_guides']['visible_ruled_plane']='Visible parallel bands on a reviewed flat patch: visible-ruled-plane (references/reference-reproduction.md#visible-ruled-plane).'
    if path.suffix.lower()=='.png' and re.search(r'格栅|栅格|平行细条|平行条纹|交叉网格|交织网|编织网|织带|(?:两组|平行)(?:细|深色|浅色)?(?:条带|标线)|条带阵列|woven (?:mesh|strips|bands)|grille|ruled (?:plane|grid)|parallel (?:strips|stripes|slats)|crosshatched (?:plane|grid)',request,re.I):
        packet['review_visible_ruled_plane']={'candidate_command':'scripts/reference_reconstruction.py visible-ruled-plane PNG reviewed-patch.json NEW_DIR',
            'scope':'For one isolated white-page plane, review the fitted corners (single-visible-paper-island); otherwise supply 4 reviewed corners. Distinct flat pigments; measures each visible band. For visibly interwoven strips use crossings:measure-visible with u_ink and v_ink to read every junction; no alternation, hidden rows, equal spacing or scientific mesh inferred. See references/reference-reproduction.md#visible-ruled-plane.'}
    if path.suffix.lower()=='.png' and re.search(r'孔洞|开孔|孔隙|穿孔|多孔|镂空|开窗|窗口|perforat|cut[ -]?outs?|apertures?',request,re.I):
        packet['review_visible_cutouts']={
            'candidate_command':'scripts/reference_reconstruction.py visible-polygons PNG NEW_REVIEW_DIR',
            'after_review':'select-visible-polygons PNG candidates.json names.json PLAN.json --expected-sha256 HASH; then supply PNG + PLAN.json to this native reconstruction request.',
            'scope':'Review visible flat straight-sided contours, not inferred physical holes. An accepted compound face remains one editable shape with transparent exclusions; curved or unclear internal edges require a reviewed plan.'}
    if re.search(r'相互遮挡|交错遮挡|相交面|交叉遮挡|共同深度|共享深度|局部深度|相机深度|shared depth|interleav.*occlusion',request,re.I):
        packet['shared_opaque_mesh_guide']={'declaration':{'shared_opaque_depth':{'group':'<reviewed root group>','output':'editable_visible_faces'}},
            'scope':'For two or more reviewed opaque mesh components in the same orthographic world/camera. Their local depth is solved together; the PNG alone does not identify depth or hidden geometry. See references/scene-mesh.md.'}
    if path.suffix.lower()=='.png' and re.search(r'球面|凸面|凹面|球形颗粒|微球|径向明暗|中心.{0,7}边缘.{0,5}明暗|radial (?:tone|shading)|shaded (?:disk|bead)',request,re.I):
        packet['visible_radial_tone_guide']={'disk_only':'White-page circular marks only: disk-layers produces numbered candidates for human review; hidden arcs and ordering remain hypotheses.',
            'mixed_scene':'For mixed shapes, review actual page-space ellipses/rectangles/convex faces and their order. Native face_paint:visible_opaque_faces can match an opaque centered tone from visible evidence. Not a light-source or 3D reconstruction.'}
    from reference_visible_disks import requested as visible_disks_requested
    if path.suffix.lower()=='.png' and visible_disks_requested(request):
        packet['visible_disk_edit_boundary']={'review':'reference_reconstruction.py disk-layers PNG NEW_PLAN.json --visible-only',
            'scope':'Opaque, uniformly colored disk projections only. Check visible boundaries and order before supplying this plan; covered pieces stop at the foreground. A complete inferred circle is not a visible-only copy. Ambiguous contacts, shading and mixed ink need manual review.'}
    if re.search(r'观察窗|观察室|视窗|玻璃池|observation window|viewing window|transparent cell',request,re.I):
        packet['reviewed_optical_window']={'entry':'scene_ir.objects[].type=optical_vessel (references/optical-layers.md)',
            'scope':'Use the reviewed aperture, level, display pigment, alpha and explicit behind_liquid/interior/in_front inserts. For an unembellished pane use geometry.flat_window; never replace a curved aperture with a rectangle or infer optical constants. Keep any differently shaded bezel outside.',
            'edit':'After a reviewed source-bound draft, issue a named saved-file liquid recolor in a separate copy. For a specified unobstructed composite, use: 只把第1页“已审核组名”里的无遮挡液体的可见色从 #旧色 改为 #新色。 This is not a raw-pigment edit. Preserve glass, inserts and native alpha.'}
    # A fixed-view tonal drawing is not a declaration of dimensions, a camera
    # or a light. Surface words alone (especially a plain ring) do not opt in.
    surface=r'柱面|圆柱|曲壳|曲面|cylind(?:er|rical)|curved (?:shell|surface)|tube[ -]side'
    if path.suffix.lower()=='.png' and len(request)<=4096 and re.search(surface,request,re.I):
        for clause in re.split(r'[。；;.!?！？]',request):
            if not re.search(surface,clause,re.I) or re.search(r'热力图|数值场|伪彩|色标|heat[ -]?map|color[ -]?bar|scalar field',clause,re.I):continue
            if re.search(r'(?:无|勿|不要|不加|不添加|不需要|不采用|without|no |not ).{0,8}(?:渐变|明暗|色调变化|shading|gradient)',clause,re.I):continue
            if re.search(r'(?:保留|匹配|保持|呈现|带有|可见|显示|retain|match|preserve).{0,50}(?:明暗|漫射色调|色调变化|diffuse (?:tone|shading)|tonal variation)',clause,re.I):
                packet['review_visible_curved_tone']={'entry':'Reviewed screen-space closed path/svg_path + style.fill.page_affine_rgb + opaque stops; references/reference-reproduction.md#visible-curved-tone.',
                    'review':'Measure an exposed cross-section in the PNG; check a second unobscured section. Keep only visible curves, holes and occlusion notches. Leave flat faces flat; inconsistent sections do not justify a common ramp.',
                    'boundary':'An optional fixed 2D tone, not a detected cylinder, hidden cap, lighting estimate or 3D reconstruction.'}
                break
    if re.search(r'(?:全部|所有|逐字|英文|原始).{0,9}(?:原标签|标签原文|标签|标注原文)|(?:exact|original) (?:native )?labels',request,re.I):
        packet['review_required_native_labels']={'declaration':'required_labels: {reviewed text object ID: exact source text}; basic objects or explicit Native scene_ir text nodes, including group children.',
            'boundary':'Verify the saved text; still compare the rendered position, visibility and arrow direction. Not OCR or a check on hidden scientific meaning.'}
    from scene_oblique_tube import request_guide
    guide=request_guide(request)
    if guide:packet['reviewed_oblique_frustum']=guide
    from apparatus_workflow import relevant, handoff
    if relevant(request):
        packet["apparatus_review"] = handoff(path, inspected["sha256"], w, h)
    return packet


def bound_reference_plan(config, source, source_sha256, *, expected_plan_sha256=None, require_portable=False):
    """Check attachment identity before parsing any plan geometry."""
    if config.suffix.lower() != ".json":
        raise ValueError("reference_plan must be a reviewed JSON file")
    data = config.read_bytes()
    if expected_plan_sha256 is not None and sha256(data).hexdigest() != expected_plan_sha256:
        raise ValueError("Reviewed reference plan changed")
    spec = json.loads(data.decode("utf-8-sig"))
    if (not isinstance(spec, dict) or not isinstance(spec.get("source"), str)
            or (config.parent / spec["source"]).resolve() != source.resolve()):
        raise ValueError("reviewed plan must identify the exact supplied reference image")
    if require_portable and spec.get("portable_spheres") is not True:
        raise ValueError("The requested portable sphere edit needs portable_spheres:true in the reviewed advanced plan")
    if spec.get("sha256") != source_sha256:
        raise ValueError("Reference hash changed")
    return spec


def _load_request(path: Path) -> dict:
    return _normalise_request(json.loads(path.read_text(encoding="utf-8-sig")))


def _normalise_request(data) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Reference reconstruction request must be a JSON object")
    data = dict(data)
    if "relation_basis" in data and (not data.get("relations") or any(k in data for k in (
            "scene_ir", "chart_figure", "apparatus_map"))):
        raise ValueError("relation_basis only applies to reviewed object plans with explicit relations")
    mode = data.get("delivery_mode", "Native")
    if isinstance(mode, str):
        mode = mode.capitalize()
    if mode not in MODES:
        raise ValueError("delivery_mode must be Native, Hybrid or Rendered")
    if mode == "Rendered":
        raise ValueError(
            "Reference reconstruction requires Native or Hybrid output. "
            "Use the image-placement workflow for a Rendered-only delivery."
        )
    data["delivery_mode"] = mode
    if "component_groups" in data and (
            "scene_ir" in data or "chart_figure" in data or "objects" not in data):
        raise ValueError("component_groups need a basic objects plan")
    if "required_labels" in data and ("chart_figure" in data or ("scene_ir" in data and (mode!="Native" or "objects" in data))
            or ("objects" not in data and "scene_ir" not in data)):
        raise ValueError("required_labels needs basic objects or a single reviewed Native scene_ir")
    if 'shared_opaque_depth' in data and (not isinstance(data.get('scene_ir'),dict) or 'objects' in data or 'chart_figure' in data):
        raise ValueError('shared_opaque_depth requires a reviewed native mesh scene, not raster or chart inference')
    if 'line_profiles' in data and (not isinstance(data.get('scene_ir'),dict) or 'objects' in data or 'chart_figure' in data):
        raise ValueError('line_profiles requires an explicit Native scene_ir')
    if 'face_paint' in data and (not isinstance(data.get('scene_ir'),dict) or 'objects' in data or 'chart_figure' in data):
        raise ValueError('face_paint requires an explicit reviewed native polygon scene_ir')
    if "portable_spheres" in data:
        if type(data["portable_spheres"]) is not bool:
            raise ValueError("portable_spheres must be boolean")
        if data["portable_spheres"] and (mode != "Native" or not isinstance(data.get("scene_ir"),dict)
                                         or "chart_figure" in data or "objects" in data):
            raise ValueError("Portable sphere re-editing requires one reviewed Native scene_ir, not basic objects, charts or Hybrid")
    if "allow_reference_image" in data:
        if type(data["allow_reference_image"]) is not bool:
            raise ValueError("allow_reference_image must be boolean")
        if data.get("embed_reference", data["allow_reference_image"]) != data["allow_reference_image"]:
            raise ValueError("Conflicting reference embedding options")
        data.setdefault("embed_reference", data["allow_reference_image"])
        data.pop("allow_reference_image")
    data.setdefault("embed_reference", False)
    data.setdefault("require_split", True)
    data.setdefault("visual_review", sys.platform == "win32")
    for key in ("visual_review", "require_split", "embed_reference", "preview_layout"):
        if key in data and type(data[key]) is not bool:
            raise ValueError(f"{key} must be boolean")
    return data


def plan(request: Path, destination: Path | None = None) -> dict:
    request = Path(request)
    return _plan(request, _load_request(request), destination)


def _plan(request, spec, destination=None, *, shortlist=None):
    if "chart_figure" in spec:
        from reference_chart_figure import chart_plan
        result = chart_plan(request, spec)
        if destination is not None:
            destination=Path(destination)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("x",encoding="utf8") as f: json.dump(result,f,ensure_ascii=False,indent=2)
        return result
    if "scene_ir" in spec:
        from reference_scene_bridge import plan_scene_reference
        result = plan_scene_reference(request, spec)
        if destination is not None:
            destination = Path(destination)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
        return result
    source = request.parent / spec["source"]
    if not source.is_file():
        raise FileNotFoundError(source)
    info = inspect_reference(source)
    if spec.get("sha256") != info["sha256"]:
        raise ValueError("Reference hash changed")
    objects = spec.get("objects")
    if not isinstance(objects, list) or not objects:
        raise ValueError("A reviewed reference reconstruction plan must list objects")
    result = {
        "workflow": "reference_figure_reconstruction",
        "source": spec["source"],
        "source_sha256": info["sha256"],
        "delivery_mode": spec["delivery_mode"],
        "allow_reference_image": bool(spec.get("embed_reference")),
        "require_split": bool(spec.get("require_split")),
        "object_count": len(objects),
        "objects": [
            {"id": item.get("id"), "kind": item.get("kind"), "role": item.get("role", item.get("kind"))}
            for item in objects if isinstance(item, dict)
        ],
        "review_required": ["Confirm object semantics and source boxes before build"],
    }
    if len(result["objects"]) != len(objects) or any(
            not isinstance(item[k], str) or not item[k].strip()
            for item in result["objects"] for k in ("id", "kind")):
        raise ValueError("Every planned object needs a non-empty id and kind")
    from reference_composition import compose
    prepared, scene = compose(spec, source, info["size_px"], shortlist=shortlist)
    spec.pop("composition", None)
    result["scene_candidates"] = info["scene_candidates"]
    result["scene"] = scene
    if spec.get("review_regions", {}) == {} and "region_px" not in spec:
        regions = info["scene_candidates"]["review_regions"]
        if len(regions) > 1:
            spec["review_regions"] = regions
    spec["objects"] = prepared
    spec.pop("relations", None)
    spec.pop("relation_basis", None)
    spec.pop("particle_fields", None)
    spec.pop("light_from", None)
    expanded = list(expand_objects(prepared))
    if len({item["id"] for item in expanded}) != len(expanded):
        raise ValueError("Duplicate object IDs")
    result["expanded_object_count"] = len(expanded)
    if "component_groups" in spec:
        from figure_reconstruction import component_operations
        component_operations(expanded, spec["component_groups"])
        result["component_groups"] = spec["component_groups"]
    if "required_labels" in spec:
        result["required_labels"] = spec["required_labels"]
    result["visual_risks"] = visual_risks(expanded) + scene["risks"] + label_risks(expanded)
    if destination is not None:
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
    return result


def build(request: Path, output: Path, *, spec_override=None, expected_plan_sha256=None, required_groups=None) -> dict:
    """Execute the same reviewed reconstruction pipeline from CLI or unified entry."""
    request = Path(request)
    spec = _load_request(request) if spec_override is None else _normalise_request(spec_override)
    if "chart_figure" in spec:
        from reference_chart_figure import build_chart_reference
        return build_chart_reference(request, output, spec)
    if "scene_ir" in spec:
        from reference_scene_bridge import build_scene_reference
        if required_groups:
            return build_scene_reference(request,output,spec,expected_plan_sha256=expected_plan_sha256,required_groups=required_groups)
        if spec.get("portable_spheres") is True or "shared_opaque_depth" in spec:
            return build_scene_reference(request,output,spec,expected_plan_sha256=expected_plan_sha256)
        return build_scene_reference(request, output, spec)
    shortlist = []
    planned = _plan(request, spec, shortlist=shortlist)
    if shortlist:
        from reference_composition import select_previews

        return select_previews(request, Path(output), spec, planned, shortlist)
    return reconstruct(request, output, spec=spec, scene=planned["scene"],
                       candidates=planned["scene_candidates"])


def assess(pptx: Path, report_path: Path | None = None, *, reference=None, preview=None, tone_regions=None, panel_dir=None, panel_regions=None, required_labels=None) -> dict:
    """Assess an existing reconstruction without modifying it.

    This deliberately separates package validity from visual fidelity. It is
    useful for legacy outputs that were built before delivery boundaries and
    host review were recorded.
    """
    pptx = Path(pptx)
    package = audit(pptx)
    result = {
        "workflow": "reference_figure_reconstruction",
        "file": str(pptx),
        "structural_errors": package["errors"],
        "delivery_mode": package["delivery_mode"],
        "visual_fidelity": "unverified",
        "review_required": [],
        "quality_findings": [],
    }
    if report_path is None:
        candidate = pptx.parent / "reconstruction.json"
        report_path = candidate if candidate.is_file() else None
    stored = None
    if report_path is not None and Path(report_path).is_file():
        stored = json.loads(Path(report_path).read_text(encoding="utf-8-sig"))
    if required_labels is not None and not (isinstance(stored, dict) and stored.get("sha256") and stored.get("figure_sha256")):
        raise ValueError("Required labels need a source-bound reconstruction report")
    want_panels = panel_dir is not None or panel_regions is not None
    captures = {}
    if want_panels:
        if (panel_dir is None or not isinstance(panel_regions,(list,tuple)) or not 1<=len(panel_regions)<=8
                or not all(isinstance(name,str) and name for name in panel_regions)
                or len(set(panel_regions))!=len(panel_regions) or not reference or not preview
                or not isinstance(stored,dict) or not stored.get("figure_sha256")
                or not isinstance(stored.get("review_regions"),dict)
                or any(name not in stored["review_regions"] for name in panel_regions)):
            raise ValueError("Comparison panels need 1..8 distinct stored review regions, a new output directory, a bound deck report, original reference and actual preview")
        from compare_reference import panel, save_selected
        def capture(name,box,a,b):
            if name in panel_regions:captures[name]=(box,panel(a,b))
    if tone_regions is not None and (not reference or not preview or not isinstance(stored,dict) or not stored.get("figure_sha256")):
        raise ValueError("Tone review needs a bound deck report, original reference, exported preview and named review region")
    if not isinstance(stored, dict):
        result["quality_findings"].append("missing reconstruction report and delivery boundary")
        result["review_required"].append("rebuild with reference_reconstruction.py")
        return result
    if stored.get("figure_sha256") and stored["figure_sha256"] != sha256(pptx.read_bytes()).hexdigest():
        raise ValueError("Report belongs to a different deck")
    if "required_labels" in stored or required_labels is not None:
        from figure_reconstruction import verify_saved_label_rows
        from edit_native import read_inventory
        scene=stored.get('backend')=='scene_ir'
        # A Scene IR leaf carries its compiler's digest, not the PNG's.
        # The source-bound report links these to the exact saved deck.
        if scene and (not stored.get('figure_sha256') or not re.fullmatch('[a-f0-9]{64}',str(stored.get('sha256','')))
                      or stored.get('source_sha256')!=stored.get('sha256')):
            raise ValueError('Scene IR label checks need a bound reference, scene and saved-deck report')
        digest=stored.get('scene_source_sha256') if scene else stored["sha256"]
        rows=read_inventory(pptx,slide=1)['slides'][0]['shapes']
        if "required_labels" in stored:
            result["native_labels"]=verify_saved_label_rows(rows,stored["required_labels"],digest,scene=scene)
        if required_labels is not None:
            result["additional_native_labels"]=verify_saved_label_rows(rows,required_labels,digest,scene=scene)
    if stored.get("delivery_mode") not in MODES:
        result["quality_findings"].append("missing Native/Hybrid/Rendered declaration")
    elif stored["delivery_mode"] != result["delivery_mode"]:
        result["quality_findings"].append("declared mode differs from visible slide")
    if "quality_gate" not in stored:
        result["quality_findings"].append("legacy report has no visual-fidelity quality gate")
    if stored.get("powerpoint_validation") not in {"pass", "confirmed"}:
        result["review_required"].append("PowerPoint reopen and human visual inspection")
    result["review_required"].append("Compare reference and preview for each panel, including arrows and legend")
    if reference or preview:
        if not reference or not preview or sha256(Path(reference).read_bytes()).hexdigest() != stored.get("sha256"):
            raise ValueError("Supply the original reference and exported preview")
        regions = stored.get("review_regions")
        if tone_regions is not None and not regions:
            raise ValueError("Tone review selects stored review regions; an automatic grid is not an object mask")
        if not regions and stored["region_px"] == [0, 0, *stored.get("size_px", [])]:
            candidates = decompose(reference)["review_regions"]
            if len(candidates) > 1:
                regions = candidates
        result["region_differences"] = compare_regions(reference,preview,stored["region_px"],regions,
                                                      **({"tone_regions":tone_regions} if tone_regions is not None else {}),
                                                      **({"_on_region":capture} if want_panels else {}))
        if tone_regions is not None:
            result["visible_tone_boundary"]="Observed 8-bit display RGB after white alpha compositing. Crop reference to region_px and resize the exported page to its pixel dimensions; no geometric alignment is inferred. The explicit source mask is not semantic segmentation or a material base colour, and there is no automatic correction or render certification."
        result["comparison_source"] = "caller_supplied_preview"
    objects = stored.get("objects", [])
    result["visual_risks"] = visual_risks([o["annotation"] for o in objects if "annotation" in o])
    result["visual_risks"] += stored.get("scene", {}).get("risks", [])
    from reference_feedback import inspect_labels, local_risks
    annotations = [o["annotation"] for o in objects if "annotation" in o]
    if preview:
        sampled = inspect_labels(preview, annotations, stored["region_px"])
    else:
        feedback = stored.get("quality_gate", {}).get("label_feedback", {})
        sampled = feedback.get("candidate" if feedback.get("status") == "applied" else "before", [])
    result["visual_risks"] += local_risks(annotations, sampled)
    kinds = {item.get("annotation", {}).get("kind") for item in objects if isinstance(item, dict)}
    if kinds and kinds <= {"rect", "ellipse", "path", "label"} and not stored.get("style_policy",{}).get("plain_native_guard"):
        result["quality_findings"].append(
            "primitive-only reconstruction: compare with the source; primitives are sufficient when the source is flat. Check for missing shading only where actually visible"
        )
    if package.get("rendered_only_candidate"):
        result["quality_findings"].append("no native text or drawing objects detected")
    result["package"] = {
        "top_level_picture_count": package.get("top_level_picture_count", 0),
        "picture_coverage_ratio": package.get("picture_coverage_ratio", 0.0),
        "shape_count": sum(slide["counts"].get("p:sp", 0) for slide in package["slides"]),
    }
    if want_panels:
        result["comparison_panels"] = save_selected(panel_dir,panel_regions,captures)
    result["visual_fidelity"] = "unverified"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    local=commands.add_parser("local-arcs",help="Inspect visible circular rim evidence in agent-declared source boxes; not a drawing operation")
    local.add_argument("reference",type=Path)
    local.add_argument("declaration",type=Path)
    local.add_argument("output",type=Path,help="New review directory; no geometry or PPTX issued")
    disks=commands.add_parser("disk-layers", help="Propose screen-space circles, overlap order and paint for review")
    disks.add_argument("--visible-only",action="store_true",help="For opaque flat disks, clip rear native pieces at foreground rims instead of supplying inferred whole disks")
    disks.add_argument("reference",type=Path)
    disks.add_argument("output",type=Path,help="New review plan JSON only")
    ruled=commands.add_parser("visible-ruled-plane",help="Measure visible bands on one reviewed affine patch; no hidden continuation")
    ruled.add_argument("reference",type=Path)
    ruled.add_argument("declaration",type=Path,help="Source SHA, plane ID, four reviewed corners and displayed pigments")
    ruled.add_argument("output",type=Path,help="New review folder only; no PPTX")
    ruled.add_argument("--whole-page",action="store_true",help="Also write a candidate plan if the patch is the whole white-page drawing")
    polygon_parser=commands.add_parser("visible-polygons", help="Measure plain visible polygon candidates (not a semantic reconstruction)")
    polygon_parser.add_argument("reference",type=Path)
    polygon_parser.add_argument("output",type=Path,help="New review directory; no PPTX is written")
    select_parser=commands.add_parser("select-visible-polygons", help="Approve candidate IDs and native names; produce a reviewed plan")
    select_parser.add_argument("reference", type=Path)
    select_parser.add_argument("candidates", type=Path)
    select_parser.add_argument("names", type=Path, help="Small JSON object mapping reviewed candidate IDs to shape names")
    select_parser.add_argument("output", type=Path)
    select_parser.add_argument("--expected-sha256", required=True)
    inspect = commands.add_parser("inspect")
    inspect.add_argument("reference", type=Path)
    plan_parser = commands.add_parser("plan")
    plan_parser.add_argument("request", type=Path)
    plan_parser.add_argument("output", type=Path)
    build_parser = commands.add_parser("build")
    build_parser.add_argument("request", type=Path)
    build_parser.add_argument("output", type=Path)
    update = commands.add_parser("refresh")
    for name in ("pptx", "report", "changes", "output"):
        update.add_argument(name, type=Path)
    assess_parser = commands.add_parser("assess")
    assess_parser.add_argument("pptx", type=Path)
    assess_parser.add_argument("report", type=Path, nargs="?")
    assess_parser.add_argument("--reference", type=Path)
    assess_parser.add_argument("--preview", type=Path)
    assess_parser.add_argument("--required-labels", type=Path, help="JSON mapping reviewed object IDs to exact native text")
    assess_parser.add_argument("--tone-region",action="append",metavar="NAME=RRGGBB",
                               help="Measure visible display RGB only in selected stored region, excluding its declared source background")
    assess_parser.add_argument("--panel-dir",type=Path,help="Optional new directory for source-registered side-by-side PNGs")
    assess_parser.add_argument("--panel-region",action="append",metavar="NAME",
                               help="Compare this exact stored region (up to 8); does not identify or revise objects")
    args = parser.parse_args(argv)
    if args.action == "local-arcs":
        from reference_local_arcs import propose
        result=propose(args.reference,args.declaration,args.output)
    elif args.action == "disk-layers":
        from reference_disks import propose
        result=propose(args.reference,args.output,visible_only=args.visible_only)
    elif args.action == "visible-ruled-plane":
        from reference_ruled_plane import propose
        result=propose(args.reference,args.declaration,args.output,whole_page=args.whole_page)
    elif args.action == "visible-polygons":
        from reference_visible_polygons import propose
        result=propose(args.reference,args.output)
    elif args.action == "select-visible-polygons":
        from reference_visible_polygons import selected_plan
        if args.names.stat().st_size>32_000:raise ValueError("Reviewed selection exceeds budget")
        result=selected_plan(args.reference,args.candidates,args.expected_sha256,json.loads(args.names.read_text(encoding="utf-8-sig")),args.output)
    elif args.action == "inspect":
        result = inspect_reference(args.reference)
    elif args.action == "plan":
        result = plan(args.request, args.output)
    elif args.action == "refresh":
        from reference_update import refresh
        prior = json.loads(args.report.read_text(encoding="utf-8-sig"))
        if prior.get("backend") == "native_chart_figure":
            raise ValueError("Use PowerPoint Edit Data on the native chart or edit_native for scoped shape edits, not legacy geometry refresh")
        if prior.get("backend") == "scene_ir":
            raise ValueError("Scene IR reconstruction retains scene.source.json; use scene_workflow for source updates or edit_native for semantic patches")
        full = refresh(args.pptx, args.report, args.changes, args.output)
        result = {key: full[key] for key in ("delivery_mode", "delivery_status", "powerpoint_validation", "refresh")}
    elif args.action == "build":
        full = build(args.request, args.output)
        result = {key: full[key] for key in ("delivery_mode", "delivery_boundary", "delivery_status",
                                            "powerpoint_validation", "review_required")}
        result["visual_risks"] = full["quality_gate"]["visual_risks"]
        feedback = full["quality_gate"]["label_feedback"]
        result["label_feedback"] = {"status": feedback["status"], "updates": feedback.get("updates", {})}
        result["report"] = str(args.output / "reconstruction.json")
        if full["powerpoint_review"]:
            result["review_error"] = full["powerpoint_review"].get("error")
            result["preview"] = full["powerpoint_review"].get("output_dir")
            if full["powerpoint_review"].get("refinement_error"):
                result["label_feedback"]["error"] = full["powerpoint_review"]["refinement_error"]
    else:
        selected={}
        for item in args.tone_region or []:
            name,sep,background=item.rpartition("=")
            if not sep or not name or name in selected:
                parser.error("--tone-region expects one unique NAME=RRGGBB per region")
            selected[name]=background.removeprefix("#")
        result = assess(args.pptx,args.report,reference=args.reference,preview=args.preview,
                        required_labels=json.loads(args.required_labels.read_text("utf-8-sig")) if args.required_labels else None,
                        panel_dir=args.panel_dir,panel_regions=args.panel_region,
                        **({"tone_regions":selected} if selected else {}))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
