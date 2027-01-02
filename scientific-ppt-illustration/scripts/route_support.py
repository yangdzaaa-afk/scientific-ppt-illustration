# SPDX-License-Identifier: MIT
"""Explain route boundaries and composition requirements.

This module is deliberately deterministic.  It does not claim that a route has
executed a scientific task.  It reports what the selected entry can consume,
what it can produce, and which host or human review boundary remains.
"""
from __future__ import annotations

import math
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

from origin_saved_request import ROUTES as SAVED_ORIGIN

_ROOT = Path(__file__).resolve().parents[1]


ROUTE_SUPPORT: dict[str, dict[str, Any]] = {
    **{route: {"implementation_status":"partial", "required_inputs":[boundary],
               "produces":[suffix or "read-only report"], "execution":executor,
               "host_boundary":boundary, "evidence_level":"source-bound candidate; review required",
               "missing_defaults":[boundary]}
       for route,(executor,suffix,boundary) in SAVED_ORIGIN.items()},
    "journal_guidelines": {
        "implementation_status": "partial", "required_inputs": ["journal search JSON or guide", "new JSON"],
        "produces": ["evidenced Word role rules"], "execution": "journal_guidelines.generate",
        "host_boundary": "仅保存明确的排版规则，冲突和适用稿型需复核。",
        "evidence_level": "guide extraction", "missing_defaults": ["journal or guide"],
    },
    "origin_curve_style": {
        "implementation_status": "partial", "required_inputs": ["OPJU", "JSON patch (group_palette/plots/legend/x/y) or explicit ordered group RGBs", "--allow-host", "new OPJU"],
        "produces": ["edited Origin project with per-field readback"],
        "execution": "origin_projects.edit (origin_figures.py edit)",
        "host_boundary": "单图页原生曲线颜色/线宽/符号/图例位置/坐标范围与标题；保存重开读回并比对工作表数据哈希，原工程保留。",
        "evidence_level": "existing host-verified edits; group palette API contract plus native host gate", "missing_defaults": ["OPJU", "patch JSON", "new OPJU path"],
    },
    "analysis_jobs_prepare": {
        "implementation_status":"partial", "required_inputs":["analysis jobs JSON, its local numerical tables, new output directory"],
        "produces":["analysis.json, derived CSVs, reusable request.json and hash-bound handoff.json"],
        "execution":"origin_analysis.analyze via analysis_handoff.prepare",
        "host_boundary":"只准备分析结果和建图请求，不启动 Origin/PowerPoint，不生成 PPTX/OPJU。",
        "evidence_level":"portable numerical jobs and subsequent figure request inspection",
        "missing_defaults":["explicit jobs and data sources"],
    },
    "xrd_peak_figure": {
        "implementation_status": "partial", "required_inputs": ["one measured 2theta/intensity table", "candidate phases, radiation", "new output directory"],
        "produces": ["native PowerPoint XY chart with point-bound candidate hkl, complete observed-peak/phase screening report"],
        "execution": "xrd_pipeline.portable_peak_figure", "host_boundary": "原生 PPT 图表含工作簿；不是 Origin OLE，不确认物相或定量。",
        "evidence_level": "point/workbook and label bindings", "missing_defaults": ["raw scan, candidate names and radiation"],
    },
    "word_figure_sync": {
        "implementation_status":"partial", "required_inputs":["saved DOCX + PPTX with unambiguous complete slide/caption labels",
            "new review directory and --allow-host, or visual approval + pinned review.json and candidate.docx"],
        "produces":["old/new full-size images and ROI paths, review SHA; only after review, a new candidate DOCX"],
        "execution":"figure_sync.prepare / candidate via peer_sync_request.execute",
        "host_boundary":"核对预览须私有 PowerPoint；未确定不能判缺失；生成候选稿不启动宿主，不替换原件。",
        "evidence_level":"staged review; preservation of non-target Word XML, native Word layout not inferred",
        "missing_defaults":["saved files, explicit complete labels, new stage output"],
    },
    "origin_peer_style": {
        "implementation_status":"partial", "required_inputs":["explicit target and at least two explicitly selected comparable OPJU files or named PPT objects","new .opju or explicitly requested new .pptx","--allow-host"],
        "produces":["native Origin style candidate or a new deck with one verified replacement"],
        "execution":"origin_peer_style.run or return_to_deck via peer_sync_request.execute",
        "host_boundary":"私有 Origin。仅明确指定同页目标并要求新 PPT 副本时使用剪贴板和私有 PowerPoint，不改原件。",
        "evidence_level":"effective layer (not placeholder) dimensions and traceable peer selection",
        "missing_defaults":["target, comparable peer selection, new OPJU and explicit host permission"],
    },
    "word_xanes_briefing": {
        "implementation_status": "partial", "required_inputs": ["main DOCX, SI DOCX, shared-X XANES CSV/TSV, new directory"],
        "produces": ["one native editable PPTX, complete local REF and crossing audits, source-bound receipt"],
        "execution": "word_xanes_report.build", "evidence_level": "portable package and numerical readback",
        "host_boundary": "No Word or Origin. Optional private PowerPoint validation only with explicit request and --allow-host.",
        "missing_defaults": ["named or role-bound sources; spectrum count, unit and new directory"],
    },
    "xrd_candidate_report": {
        "implementation_status":"partial","required_inputs":["one labeled 2theta/degree and measured intensity table","explicit candidate phases and acquisition radiation"],
        "produces":["read-only peak and candidate hkl report"],"execution":"origin_spectra.identify_scan",
        "host_boundary":"Read-only candidate evidence; no figure or desktop host.","evidence_level":"synthetic scan",
        "missing_defaults":["one original two-column scan plus stated candidates and radiation"],
    },
    "xanes_report": {
        "implementation_status": "partial", "required_inputs": ["energy/absorption table with known units; alternatively a single XDI 1.x energy scan with explicit signal selection (not normalized half-height)"],
        "produces": ["source-bound edge/white-line analysis or conditional half-height crossings, not an Origin or PowerPoint file"],
        "execution": "origin_spectra.raw_xanes_report", "host_boundary": "只读数值分析，不启动桌面宿主，不从位图估数。",
        "evidence_level": "numerical report", "missing_defaults": ["energy/absorption table"],
    },
    "origin_spectra": {
        "implementation_status": "partial", "required_inputs": ["OPJU", "JSON", "--allow-host", "new OPJU"],
        "produces": ["native spectrum and readback"], "execution": "origin_spectra.edit",
        "host_boundary": "单图层数据集，晶面按明确参考峰表或内置 COD 物相库/CIF 计算线匹配，候选物相另行筛选。",
        "evidence_level": "synthetic spectrum", "missing_defaults": ["dataset and reference or style"],
    },
    "origin_lens": {
        "implementation_status": "partial",
        "required_inputs": ["JSON: source (shared-X CSV), region [xmin,xmax,ymin,ymax], window [left,top,width] %",
                            "--allow-host", "new OPJU path"],
        "produces": ["Origin graph with independent sampling and detail window drag events"],
        "host_boundary": "独立 OPJU 中可拖动放大；此入口不直接输出原生曲线组或嵌入 PPT。",
        "execution": "origin_lens.build or origin_lens.upgrade for existing SPI OPJU",
        "evidence_level": "synthetic shared-X curves",
        "missing_defaults": ["CSV data", "confirmed region", "clear window placement"],
    },
    "origin_embedded_replacement": {
        "implementation_status":"implemented",
        "required_inputs":["two named PPTX files with genuine Origin OLE and EMF","slide and object name in each","new PPTX path"],
        "produces":["one new PPTX with a fixed-frame whole Origin object replacement"],
        "host_boundary":"Transfers existing native project and preview bytes without activating Origin; no per-layer edit or live writeback.",
        "execution":"origin_package.replace",
        "evidence_level":"package identity, content/preview hashes and frame geometry",
        "missing_defaults":["both named base and donor PPTX files","a new PPTX path"],
    },
    "figure_source_inspection": {
        "implementation_status": "partial",
        "required_inputs": ["当前 PPTX 或可信 OPJ/OPJU（工程另加 --allow-host）"],
        "produces": ["source object inventory only"],
        "host_boundary": "只读定位。Word 图片不能证明源图不可编辑。禁止用整图平移或位图替换冒充图内修改。",
        "execution": "inspect PPTX objects or inventory a disposable Origin project copy",
        "evidence_level": "object identity and geometry only",
        "missing_defaults": ["current figure source", "confirmed object or layer"],
    },
    "origin_pie": {
        "implementation_status": "partial",
        "required_inputs": ["JSON with categories, counts, colors and dimension", "--allow-host", "new OPJU path"],
        "produces": ["Origin pie project"],
        "host_boundary": "先核对分类、分母和版本。仅生成 Origin 工程，PPT 嵌入和实机预览另行验证。",
        "execution": "origin_pie.build",
        "evidence_level": "bounded Origin recipe",
        "missing_defaults": ["confirmed category counts", "pie recipe", "new OPJU path"],
    },
    "image_placement": {
        "implementation_status": "implemented",
        "required_inputs": ["PNG or JPEG", "new PPTX path"],
        "produces": ["single-picture PPTX"],
        "host_boundary": "image pixels remain fixed, PowerPoint review is separate",
        "execution": "explicit picture placement without reconstruction",
        "evidence_level": "bounded file tests", "missing_defaults": ["image", "new PPTX path"],
    },
    "research_talk": {
        "implementation_status": "partial",
        "required_inputs": ["talk JSON with outline, artwork and manuscript bindings", "new directory"],
        "produces": ["talk.pptx", "sources.json", "plan.json"],
        "host_boundary": "animation can start PowerPoint, supplied raster artwork stays raster",
        "execution": "research_talk.build with explicit host permission",
        "evidence_level": "file tests without animation", "missing_defaults": ["talk recipe"],
    },
    "manuscript_semantics": {
        "implementation_status": "partial",
        "required_inputs": ["DOCX"], "produces": ["role index and front matter"],
        "host_boundary": "只读提取段落和前置信息，分类需复核。",
        "execution": "manuscript_semantics.build_index",
        "evidence_level": "DOCX file tests", "missing_defaults": ["DOCX path"],
    },
    "manuscript_format": {
        "implementation_status": "partial",
        "required_inputs": ["DOCX", "confirmed JSON role spec", "new DOCX path"],
        "produces": ["Word paragraph styles and tracked format changes"],
        "host_boundary": "只改已配置角色，混合段只改安全文字，保留域、公式、上下标等对象。需复核分页。",
        "execution": "manuscript_format.apply_styles",
        "evidence_level": "DOCX file tests", "missing_defaults": ["DOCX", "confirmed style spec"],
    },
    "manuscript_lint": {
        "implementation_status": "partial",
        "required_inputs": ["DOCX", "optional companion DOCX and JSON spec"],
        "produces": ["caption, reference, unit and formatting findings"],
        "host_boundary": "read-only DOCX XML, no Word field refresh or visual check",
        "execution": "manuscript_lint.lint",
        "evidence_level": "DOCX file tests", "missing_defaults": ["DOCX path"],
    },
    "graphical_abstract": {
        "implementation_status": "partial",
        "required_inputs": ["panel recipe JSON", "new PPTX path"],
        "produces": ["graphical abstract PPTX"],
        "host_boundary": "image panels stay images, PowerPoint visual review is separate",
        "execution": "graphical_abstract.build",
        "evidence_level": "mixed panel PPTX tests", "missing_defaults": ["panel recipe", "output path"],
    },
    "field_panels": {
        "implementation_status": "partial",
        "required_inputs": ["visual_fields jobs JSON and data", "output folder"],
        "produces": ["panel data and fields.json", "with --assemble, figures.pptx and panels/"],
        "host_boundary": "--assemble uses Office XML, --assemble --allow-host enables Origin plotting",
        "execution": "visual_fields.run or panel_delivery.build",
        "evidence_level": "bounded field jobs", "missing_defaults": ["jobs", "field sources"],
    },
    "microscopy": {
        "implementation_status": "partial",
        "required_inputs": ["visual_micro JSON and source images", "calibration", "output folder",
                            "or a PPTX source with an optional scale spec JSON (step/unit/bar/sha256) and a new PPTX path"],
        "produces": ["measurements and configured microscopy panels", "with --assemble, figures.pptx and panels/",
                     "bound native scale bars in a new PPTX (micrograph_scale apply)",
                     "embedded micrograph inventory only (micrograph_scale inspect, no spec)",
                     "raw microscope photo + physical bar/ROI: source-bound Hybrid microscopy.pptx and measurements.json"],
        "host_boundary": "pixels remain raster, verify calibration and presentation separately; a PPTX source uses "
                         "micrograph_scale (native bars/labels/inset frames bound to the calibrated embedded image, no PowerPoint needed)",
        "execution": "visual_micro.run or panel_delivery.build; micrograph_scale.run when the source is a PPTX",
        "evidence_level": "bounded image cases", "missing_defaults": ["image sources", "calibration"],
    },
    "chemdraw_revision": {
        "implementation_status": "partial",
        "required_inputs": ["PPTX", "revised CDX", "JSON with key and expected identity", "--allow-host", "new PPTX path"],
        "produces": ["candidate deck with replaced ChemDraw frame"],
        "host_boundary": "No direct atom or bond recoloring of arbitrary embedded drawings",
        "execution": "replace a selected drawing with a trusted CDX",
        "evidence_level": "bounded replacement only",
        "missing_defaults": ["frame key", "revised CDX"],
    },
    "native_scene": {
        "implementation_status": "partial",
        "required_inputs": ["visual_scenes JSON", "new PPTX path or output directory"],
        "produces": ["scenes.pptx"],
        "host_boundary": "PowerPoint visual review is separate",
        "execution": "compile supplied scene geometry and labels",
        "evidence_level": "bounded native scenes",
        "missing_defaults": ["scene recipe", "output directory"],
    },
    "origin_curve_analysis": {
        "implementation_status": "partial",
        "required_inputs": ["source table or Origin project", "column mapping", "analysis parameters",
                            "jobs.json（jobs[].mode=peaks/drt/arrhenius/…）或 figures 请求 JSON",
                            "--allow-host", "new bundle folder or OPJU path"],
        "produces": ["analysis report (analysis.json)", "derived tables and request.json",
                     "editable Origin panel or export"],
        "host_boundary": "Origin desktop is required for OPJU editing, OLE write-back and figures build; "
                         "the analysis itself is computed before the host starts",
        "execution": "origin_analysis.analyze + origin_figures.build (jobs config) or origin_figures.build (figures request)",
        "evidence_level": "partial host evidence",
        "missing_defaults": ["source path", "column mapping", "fit or normalization parameters"],
    },
    "vesta_batch_si": {
        "implementation_status": "implemented",
        "required_inputs": ["POSCAR/CONTCAR/.vesta or ZIP", "CSV order or grouping", "explicit entity binding"],
        "produces": ["VESTA projects", "plate images", "PPT/Word SI"],
        "host_boundary": "Both renderers require VESTA and --allow-host. Only --renderer powerpoint requires PowerPoint.",
        "execution": "bounded batch plan plus rendering/export",
        "evidence_level": "Windows sample evidence",
        "missing_defaults": ["structure source", "group/order manifest", "element-to-entity binding"],
    },
    "localized_style_edit": {
        "implementation_status": "partial",
        "required_inputs": ["PPTX source", "stable object selector or semantic binding", "expected selection count", "style operation"],
        "produces": ["candidate PPTX", "object audit"],
        "host_boundary": "PowerPoint visual review remains separate and complex OLE/theme objects may be unsupported",
        "execution": "native OOXML patch with guarded selection",
        "evidence_level": "bounded PowerPoint cases",
        "missing_defaults": ["PPTX path", "selector or binding", "expected count", "requested style"],
    },
    "style_audit": {
        "implementation_status": "partial",
        "required_inputs": ["PPTX"],
        "produces": ["native object and theme inventory"],
        "host_boundary": "the audit can inspect declared native objects, while rasterized and OLE content needs host review",
        "execution": "read-only style inventory without a consistency verdict",
        "evidence_level": "bounded native style cases",
        "missing_defaults": ["PPTX path"],
    },
    "figure_local_revision": {
        "implementation_status": "partial",
        "required_inputs": ["Figure/PPTX source", "stable panel or object selector", "explicit local edit"],
        "produces": ["candidate Figure/PPTX", "localized change report"],
        "host_boundary": "native OOXML changes are checked structurally and require PowerPoint visual review",
        "execution": "fingerprint-guarded local figure revision",
        "evidence_level": "bounded native revision cases",
        "missing_defaults": ["PPTX path", "panel or object selector", "explicit local edit"],
    },
    "figure_reflow": {
        "implementation_status": "workflow",
        "required_inputs": ["PPTX source", "panel identities or selectors", "target columns/layout", "preserve constraints"],
        "produces": ["reflowed candidate PPTX", "layout report"],
        "host_boundary": "layout structure can be checked, while final PowerPoint appearance needs review",
        "execution": "metadata-driven native reflow",
        "evidence_level": "bounded native reflow evidence",
        "missing_defaults": ["PPTX path", "panel map", "layout target"],
    },
    "word_document_revision": {
        "implementation_status": "partial",
        "required_inputs": ["DOCX source", "explicit document scope", "field or text rules"],
        "produces": ["DOCX candidate", "document structure report"],
        "host_boundary": "Word review required. No automatic creation of a list of figures or tables",
        "execution": "document structure inspection and bounded Word edits",
        "evidence_level": "bounded Word file cases",
        "missing_defaults": ["DOCX path", "document scope", "edit or review rules"],
    },
    "scientific_text_formatting": {
        "implementation_status": "partial",
        "required_inputs": ["DOCX/PPTX source", "explicit formula or symbol rules", "editable text scope"],
        "produces": ["native formula/text candidate", "formatting audit"],
        "host_boundary": "PowerPoint and Word renderers can differ for native runs and OMML",
        "execution": "explicit formula-run or document-formatting operation",
        "evidence_level": "formula-run and bounded document tests",
        "missing_defaults": ["source path", "formatting rules", "editable text scope"],
    },
    "scientific_data_plot": {
        "implementation_status": "partial",
        "required_inputs": ["source table or Origin project", "column mapping", "error/analysis policy",
                            "figures request JSON or jobs.json analysis config", "--allow-host",
                            "new bundle folder or OPJU path"],
        "produces": ["editable Origin panel or export", "data and style report",
                     "analysis report when a jobs JSON is supplied"],
        "host_boundary": "Origin desktop is required for OPJU editing and visual acceptance",
        "execution": "configuration-driven scientific data plot; a jobs JSON runs origin_analysis.analyze "
                     "then origin_figures.build",
        "evidence_level": "bounded Origin figure cases",
        "missing_defaults": ["source path", "column mapping", "error or analysis policy"],
    },
    "document_comparison": {
        "implementation_status": "partial",
        "required_inputs": ["before and after document paths", "comparison scope", "object identity policy"],
        "produces": ["object/style/content change report", "unchanged-object checks"],
        "host_boundary": "package comparison cannot prove every rendered or animated difference",
        "execution": "read-only structural comparison with source fingerprints",
        "evidence_level": "bounded PPTX and DOCX comparison cases",
        "missing_defaults": ["before/after paths", "comparison scope"],
    },
    "review_response_mapping": {
        "implementation_status": "partial",
        "required_inputs": ["original DOCX with comments", "revised DOCX with bookmarks", "response JSON"],
        "produces": ["comment-to-location mapping", "manual confirmation checklist"],
        "host_boundary": "semantic mapping does not decide scientific correctness or accept edits automatically",
        "execution": "document bookmark and response mapping",
        "evidence_level": "bounded manuscript response cases",
        "missing_defaults": ["review comments", "document paths", "revision scope"],
    },
    "experimental_device_scene": {
        "implementation_status": "partial",
        "required_inputs": ["visual_scenes JSON for custom geometry", "new PPTX path or output directory"],
        "produces": ["editable native device scene"],
        "host_boundary": "PowerPoint visual inspection is required for depth, labels and connector appearance",
        "execution": "parameterized native component scene",
        "evidence_level": "bounded component geometry cases",
        "missing_defaults": ["dimensions", "component list", "connection/label rules"],
    },
    "paper_linked_revision": {
        "implementation_status": "workflow",
        "required_inputs": ["registered manifest", "stable panel keys", "source fingerprints", "destination documents"],
        "produces": ["per-file candidates", "change and review manifest"],
        "host_boundary": "registration and per-file checks do not provide global transaction rollback",
        "execution": "fingerprint-guarded linked revision",
        "evidence_level": "limited linked-document cases",
        "missing_defaults": ["registration manifest", "panel/document bindings", "source and destination paths"],
    },
    "paper_visual_consistency": {
        "implementation_status": "partial",
        "required_inputs": ["explicit entity registry", "palette policy", "document/object bindings"],
        "produces": ["palette proposal or a new folder of explicitly bound PPTX copies and palette.json"],
        "host_boundary": "palette planning does not automatically modify every host object",
        "execution": "semantic_palette planning or palette_apply for documents with palette_bindings",
        "evidence_level": "proposal and bounded object edits",
        "missing_defaults": ["entity registry", "palette domain/polarity", "per-host bindings"],
    },
    "entity_provenance": {
        "implementation_status": "workflow",
        "required_inputs": ["entity graph spec", "source files", "explicit aliases or manual bindings"],
        "produces": ["provenance manifest", "unique/ambiguous/pending resolution report"],
        "host_boundary": "does not inspect image pixels or infer identity from filenames alone",
        "execution": "conservative cross-file registration and source-hash verification",
        "evidence_level": "Python regression and manifest round-trip",
        "missing_defaults": ["entity registry", "source files", "explicit entity binding"],
    },
    "publication_pdf_review": {
        "implementation_status": "partial",
        "required_inputs": ["PDF", "optional Word/PPT source", "review thresholds"],
        "produces": ["structural PDF report", "extractable regions/assets"],
        "host_boundary": "PDF structure checks cannot prove all visual or print defects",
        "execution": "read-only PDF inspection and region extraction",
        "evidence_level": "structural PDF evidence",
        "missing_defaults": ["PDF path"],
    },
    "figure_print": {
        "implementation_status": "partial",
        "required_inputs": ["PPTX", "--allow-host", "new output folder",
                            "optional width_mm (mm), formats (pdf/png/tif), dpi (300/600), slides (one-based)"],
        "produces": ["print.json", "page-N.pdf", "page-N.png / page-N.tif", "print-width and resolution metrics"],
        "host_boundary": "PowerPoint desktop renders each selected page; embedded images are restored to their "
                         "original pixels, pages are rescaled to the requested mm width and the source PPTX stays unchanged",
        "execution": "figure_print.print_figures",
        "evidence_level": "PowerPoint page print tests",
        "missing_defaults": ["PPTX path", "print width/dpi/formats", "new output folder"],
    },
    "powerpoint_motion": {
        "implementation_status": "partial",
        "required_inputs": ["PPTX", "motion request JSON (slide + one shape selector + points_mm)",
                            "--allow-host", "new PPTX path"],
        "produces": ["new PPTX with transplanted native motion timelines", "motion path report"],
        "host_boundary": "PowerPoint authors the motion timeline and only the native timing XML is transplanted "
                         "into the original package; animation playback still needs PowerPoint review",
        "execution": "powerpoint_motion.apply",
        "evidence_level": "OOXML timing transplant tests",
        "missing_defaults": ["PPTX path", "motion request JSON", "new PPTX path"],
    },
    "organic_mechanism": {
        "implementation_status": "workflow",
        "required_inputs": ["SMILES/CDX or confirmed structures", "explicit steps and arrows", "conditions"],
        "produces": ["native/hybrid mechanism or route deck", "chemical identity readback"],
        "host_boundary": "ChemDraw and PowerPoint versions affect OLE and preview behavior",
        "execution": "explicit chemistry recipe compilation",
        "evidence_level": "Windows ChemDraw/PowerPoint bounded cases",
        "missing_defaults": ["structure source", "explicit reaction steps", "arrow edits"],
    },
    "coordination_diagram": {
        "implementation_status": "partial",
        "required_inputs": ["coordination page JSON", "new PPTX path"],
        "produces": ["native editable metal centres, ligands, labels and optional bridge paths"],
        "host_boundary": "二维配位示意，配体顺序、桥联端点与构型由输入指定。需检查遮挡。",
        "execution": "organic_synthesis.build with coordination entries",
        "evidence_level": "native PowerPoint coordination examples",
        "missing_defaults": ["metal centres, geometry, ordered ligands, charge and explicit bridge endpoints"],
    },
    "organic_synthesis_route": {
        "implementation_status": "partial",
        "required_inputs": ["confirmed structures", "ordered reaction steps", "conditions and yields"],
        "produces": ["native synthesis-route Figure/deck", "structure and arrow audit"],
        "host_boundary": "ChemDraw or PowerPoint editability and chemical appearance require host review",
        "execution": "explicit route compilation without inferring missing chemistry",
        "evidence_level": "bounded synthesis-route cases",
        "missing_defaults": ["structure source", "ordered steps", "conditions/yields"],
    },
    "path_text_edit": {
        "implementation_status": "partial",
        "required_inputs": ["PPTX source", "explicit path selector", "label text and direction"],
        "produces": ["native label/path patch", "geometry report"],
        "host_boundary": "final typography and overlap need PowerPoint review",
        "execution": "bounded native path text edit",
        "evidence_level": "limited path geometry evidence",
        "missing_defaults": ["PPTX path", "path selector", "label text"],
    },
    "reference_figure_reconstruction": {
        "implementation_status": "workflow",
        "required_inputs": ["white PNG with separate solid rectangles/ellipses or approved reconstruction JSON", "new directory"],
        "produces": ["Native or Hybrid PPTX", "split-editable audit and preview"],
        "host_boundary": "visual equivalence and complex 3-D/image content require review",
        "execution": "plan-first reconstruction with explicit object boundaries",
        "evidence_level": "bounded reconstruction cases",
        "missing_defaults": ["reference file", "panel inventory", "approved object plan"],
    },
    "native_cube_surface": {
        "implementation_status":"partial",
        "required_inputs":["one scalar .cube/.cub source","explicit isovalue or symmetric +/- magnitude in original scalar units","new PPTX or directory"],
        "produces":["fixed-view editable native mesh faces and original-field fingerprint"],
        "host_boundary":"no GUI needed; native projected faces, not a rotatable 3-D solid; no silent resampling, scientific-unit inference or raster fallback",
        "execution":"Cube reader, indexed isosurface extraction and shared-camera native mesh compilation",
        "evidence_level":"bounded scalar-volume source tests",
        "missing_defaults":["scalar Cube","isovalue: e.g. 阈值 0.02 or 正负等值面 ±0.02; optional source-bound options JSON"],
    },
    "rendered_3d_scene": {
        "implementation_status": "partial",
        "required_inputs": ["structure/field source", "render settings", "delivery mode"],
        "produces": ["PNG or --assemble bundle with a rendered image and editable captions"],
        "host_boundary": "complex 3-D body may remain a single rendered image",
        "execution": "rendered or hybrid scene build",
        "evidence_level": "bounded renderer evidence",
        "missing_defaults": ["structure or field source", "camera/material settings"],
    },
    "template_style": {
        "implementation_status": "partial",
        "required_inputs": ["template PPTX + roles JSON [{role, select, fields}] (learn)",
                            "profile JSON + target PPTX (+ optional overrides JSON) (apply/check)",
                            "POTX template + PPTX source + --allow-host (reuse-master)"],
        "produces": ["profile JSON with uniform role values and conflicts (learn)",
                     "new PPTX with uniform or approved fields (apply / learn-apply / reuse-master)",
                     "master compatibility JSON (check)"],
        "host_boundary": "learn/apply/check are pure file operations; only reuse-master drives "
                         "PowerPoint ApplyTemplate on a private copy. Mixed or inherited values stay in review.",
        "execution": "template_profile.learn / apply_profile / compare_masters / reuse_master",
        "evidence_level": "synthetic PPTX profile tests",
        "missing_defaults": ["template PPTX and roles JSON, or profile JSON and target PPTX", "new output file"],
    },
    "paper_visual": {
        "implementation_status": "partial",
        "required_inputs": ["two PPTX decks (e.g. main and SI)", "optional previous review JSON",
                            "optional --allow-host for native geometry probes"],
        "produces": ["cross-deck consistency findings (dominant fonts, axis frames, legend ink, alignment) "
                     "as a read-only report"],
        "host_boundary": "the default review reads only package and EMF metadata; native geometry probes "
                         "(text overflow/overlap) open PowerPoint and Origin and reuse cached panel bindings",
        "execution": "paper_visual.review -> paper_scope.learn + evaluate",
        "evidence_level": "bounded deck comparison tests",
        "missing_defaults": ["two PPTX decks"],
    },
    "origin_decks": {
        "implementation_status": "partial",
        "required_inputs": ["origin_decks config JSON (decks, style, roles, targets)", "--allow-host",
                            "new review JSON path (review) or review JSON + new output folder (restyle)"],
        "produces": ["read-back review JSON of embedded Origin panels (review)",
                     "restyled PPTX copies with verified embedded panels (restyle)"],
        "host_boundary": "review opens each embedded Origin project in Origin for read-back; restyle rebuilds "
                         "selected panels in Origin, pastes them into PowerPoint and re-reads typography, "
                         "axes and data fingerprints",
        "execution": "origin_decks.review / origin_decks.restyle",
        "evidence_level": "Origin/PowerPoint embedded panel tests",
        "missing_defaults": ["origin_decks config JSON", "new output path"],
    },
    "origin_batch": {
        "implementation_status": "partial",
        "required_inputs": ["Origin figures request JSON with raw table panels", "new output folder", "--allow-host",
                            "optional formats + width_mm + dpi for per-panel exports",
                            "optional previous output index.json for reuse"],
        "produces": ["projects/<id>.opju per panel", "exports/<id>/figure.<fmt> (with formats)", "index.json summary"],
        "host_boundary": "one private Origin session builds and optionally exports every panel; sources stay unchanged",
        "execution": "origin_batch.projects",
        "evidence_level": "Origin batch build tests",
        "missing_defaults": ["Origin panels request JSON", "new output folder"],
    },
    "document_audit": {
        "implementation_status": "partial",
        "required_inputs": ["audit request JSON: series + bindings (optional previous) and/or word / ppt before-after pairs"],
        "produces": ["combined series, Word and PowerPoint audit report"],
        "host_boundary": "read-only: compares packages and series bindings, never edits documents",
        "execution": "document_audit.audit -> paper_series.audit + manuscript_objects.compare + presentation_compare.compare",
        "evidence_level": "synthetic DOCX/PPTX comparison tests",
        "missing_defaults": ["audit request JSON"],
    },
    "manuscript_review": {
        "implementation_status": "partial",
        "required_inputs": ["manuscript review manifest JSON (sources, objects, documents; optional cells, colors, "
                            "quantities, samples, citations, semantics, lint)", "optional previous review JSON"],
        "produces": ["cross-file review report of object identities, values, colors and captions"],
        "host_boundary": "read-only file checks; semantic and lint findings are recorded for human review",
        "execution": "manuscript_review.evaluate",
        "evidence_level": "manifest review tests",
        "missing_defaults": ["manuscript review manifest JSON"],
    },
    "origin_delivery": {
        "implementation_status": "partial",
        "required_inputs": ["figures.pptx or index.json of a built Origin delivery folder"],
        "produces": ["deterministic delivery validation report (panel mapping, fingerprints, provenance, temp files)"],
        "host_boundary": "post-build gate; reads the built package only, no Origin or PowerPoint session",
        "execution": "origin_delivery.validate",
        "evidence_level": "delivery bundle tests",
        "missing_defaults": ["built delivery folder (figures.pptx or index.json)"],
    },
    "figure_contract": {
        "implementation_status": "implemented",
        "required_inputs": ["figure task contract request JSON (task, scope, constraints, sources, outputs, panels)",
                            "new contract JSON path"],
        "produces": ["frozen figure-task contract JSON with source hashes and review gates"],
        "host_boundary": "pure file operation: freeze scope and constraints before editing, validate after",
        "execution": "figure_task_contract.prepare",
        "evidence_level": "contract prepare/validate tests",
        "missing_defaults": ["figure task contract request JSON", "new contract JSON path"],
    },
    "iteration_preview": {
        "implementation_status": "implemented",
        "required_inputs": ["iteration preview config JSON {decks: [{source, slides, width_px, roundtrip, label}]}",
                            "--allow-host", "new output folder"],
        "produces": ["deck-NN/page-N.png previews", "powerpoint-roundtrip.pptx (optional)",
                     "preview.json with cache keys and hits"],
        "host_boundary": "missing previews are rendered by one private PowerPoint session; unchanged decks reuse "
                         "the content-addressed preview cache",
        "execution": "iteration_preview.preview -> figure_panels.preview_batch",
        "evidence_level": "preview cache tests",
        "missing_defaults": ["decks config JSON", "new output folder"],
    },
    "scene_compile": {
        "implementation_status": "implemented",
        "required_inputs": ["Scene IR JSON (schema_version 1 with page and objects)", "new PPTX path or output directory"],
        "produces": ["editable native PPTX (scenes.pptx)", "scene.record.json in the output directory",
                     "scenes.sidecar.json when a structure record exceeds 16 KiB metadata"],
        "host_boundary": "pure Python PPTX build; no Office host is started",
        "execution": "scene_compiler.SceneCompiler with scene_registry.extended_registry (26 generator kinds)",
        "evidence_level": "scene compiler tests and native scene compile e2e",
        "missing_defaults": ["Scene IR JSON", "output directory"],
    },
    "crystal_structure": {
        "implementation_status": "implemented",
        "required_inputs": ["CIF or POSCAR/VASP structure file", "optional supercell/planes/camera stated in the request",
                            "new PPTX path or output directory"],
        "produces": ["editable native crystal scene PPTX", "crystal.record.json + full structure sidecar when needed"],
        "host_boundary": "pure Python PPTX build; declared symmetry is expanded explicitly, no group search",
        "execution": "crystal_scene.load_structure/build_scene -> SceneCompiler periodic_structure adapter",
        "evidence_level": "periodic structure tests and crystal_structure route e2e",
        "missing_defaults": ["CIF/POSCAR file", "output directory"],
    },
    "scene_workflow": {
        "implementation_status": "implemented",
        "required_inputs": ["Scene IR with finite edit request, or scene workflow JSON; optional retained base and edited PPTX pair",
                            "new output directory"],
        "produces": ["baseline.pptx and latest-edited.pptx", "update.plan.json / updated.pptx + journal",
                     "analyze.json", "resolution.preview/plan/journal or acceptance.preview.json",
                     "accepted-0 and accepted-1 bundles only for explicit acceptance"],
        "host_boundary": "pure Python PPTX update; without a supplied edited deck, the original baseline is used "
                         "unchanged. No Office host or simulated manual edit. Host review is separate.",
        "execution": "scene_workflow.run -> SceneCompiler + scene_diff + scene_update + scene_baseline/scene_versions "
                     "(guarded) or scene_resolution (conflict)",
        "evidence_level": "scene workflow round e2e tests",
        "missing_defaults": ["scene workflow JSON", "output directory"],
    },
    "scientific_ppt_illustration": {
        "implementation_status": "advisory",
        "required_inputs": ["task-specific source files", "explicit output and verification level"],
        "produces": ["capability discovery only"],
        "host_boundary": "no execution is selected by this fallback",
        "execution": "advisory discovery",
        "evidence_level": "not a completion claim",
        "missing_defaults": ["task type", "source files", "desired output"],
    },
}

_DOMAIN_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("data_analysis", ("lsv", "cv", "eis", "xps", "tafel", "dos", "pdos", "cohp", "xrd", "raman", "gitt", "数据", "谱")),
    ("structure_render", ("poscar", "contcar", "vesta", "构型", "吸附", "cube", "晶体", "等值面")),
    ("molecular_chemistry", ("smiles", "chemdraw", "机理", "hat", "pcet", "全合成", "分子", "反应物")),
    ("ppt_edit", ("ppt", "figure", "图稿", "面板", "对象", "原生形状", "拟合线", "改色")),
    ("document_link", ("word", "正文", "si", "pdf", "excel", "汇报", "图注", "交叉引用", "联动")),
    ("review_recovery", ("失败", "恢复", "继续", "重开", "耗时", "缓存", "版本比较")),
)


def _domains(request: str) -> list[str]:
    source = str(request or "").casefold()
    return [name for name, terms in _DOMAIN_PATTERNS if any(
        re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", source)
        if term.isascii() else term in source for term in terms)]


def inline_inputs(route_id, request):
    """Only accept complete, unambiguous instructions with no extra edits."""
    args = {}
    if route_id == "experimental_device_scene":
        match = re.fullmatch(
            r"(?:请|帮我)?(?:画|绘制|生成)(?:一个|个|一张)?(?:可编辑的?)?(?:电催化)?"
            r"(H型电解池|H型池|H-cell|流动池|三电极池)(?:示意图|装置图)?"
            r"(?:[，,]?(?:(?:放在|放到|做成|生成)(?:一页|1页)?(?:可编辑的?)?PPTX?[里中]?|要求可编辑))?[。.]?",
            "".join(request.split()), re.I)
        if match:
            args["device"] = {"流动池": "flow_cell", "三电极池": "three_electrode"}.get(match[1], "h_cell")
    if route_id == "organic_mechanism":
        match = re.fullmatch(
            r"(?:请|帮我)?(?:用|根据)?\s*SMILES(?:\s*[:：]\s*|\s+)"
            r"([A-Za-z0-9@%+\-\[\]()=#./\\]+)\s*[，,]?\s*"
            r"(?:画|绘制|生成)(?:一个|一张)?(?:可编辑的?)?(?:分子结构图?|化学结构图?)[。]?",
            request.strip(), re.I)
        if match:
            args["smiles"] = match[1]
    return args


# ---------------------------------------------------------------------------
# Task parameters and protected scope
#
# A route names an entry point; these helpers extract the deterministic
# arguments a user already stated (journal, documents, figure targets, sample
# identities, technique/edge) and the scope that must stay untouched.  They
# only read the request text and cached package metadata; nothing is executed.
# ---------------------------------------------------------------------------

_PROTECT_RULES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(
        r"(?:其他|其余|其它)(?:的)?(?:地方|部分|位置|内容|对象|页面|图稿|图|区域)?(?:都)?(?:保持|维持)?不变"
        r"|(?:保持|维持)(?:其他|其余|其它)[^，。,；;]{0,8}不变"
        r"|未(?:提及|指定|说明|要求)的?(?:部分|地方|位置|内容|对象)?(?:保持|维持)?不变"
        r"|(?:leave|keep)\s+(?:the\s+)?(?:rest|others?|everything else)[^,.;]{0,24}unchanged",
        re.I), "unchanged", "unspecified_locations"),
    (re.compile(
        r"(?:保留|保持)(?:Origin\s*)?原生(?:联动|链接|关联|编辑(?:能力)?|对象|OLE)"
        r"|(?:保留|保持)\s*Origin(?:\s*原生)?(?:联动|链接|关联|编辑|OLE|对象)?"
        r"|(?:保留|保持)(?:Origin\s*)?联动"
        r"|keep\s+(?:the\s+)?(?:native\s+)?origin\s+(?:link|linkage|ole|editing)",
        re.I), "preserve", "origin_native_linkage"),
    (re.compile(
        r"(?:不要|别|不能|禁止|无需|不得|勿)(?:再)?(?:修改|改动|改|动|碰|调整|更改|替换|删除|移动|重排|覆盖|同步)"
        r"\s*([^，。,；;]+)"), "do_not_modify", "target"),
    (re.compile(
        r"(?:只要|只需|仅|只)(?:修改|改动|改|调整|替换|更新|处理|检查|动|换)\s*([^，。,；;]+)"),
     "only", "target"),
)


def protected_scope(text: str) -> list[dict[str, str]]:
    """Return explicit untouched/preserved constraints stated by the user."""
    records: list[dict[str, str]] = []
    seen: set[tuple] = set()
    for pattern, rule, applies in _PROTECT_RULES:
        for hit in pattern.finditer(str(text)):
            clause = hit.group(0).strip()
            record = {"text": clause, "rule": rule, "applies_to": applies}
            if applies == "target":
                target = (hit.group(1) or "").strip(" 的，,。.;；")
                if not target:
                    continue
                record["target"] = target
            key = (rule, clause, record.get("target"))
            if key in seen:
                continue
            seen.add(key)
            records.append(record)
    return records


def request_documents(text: str) -> list[str]:
    """Documents named by the request, in the project's role vocabulary."""
    source = unicodedata.normalize("NFKC", str(text)).casefold()
    compact = re.sub(r"\s+", "", source)
    roles = []
    if re.search(r"正文|主稿|主文(?!档|件|本)|main\s*text|main\s*manuscript|(?<![a-z])main(?![a-z])", source):
        roles.append("main")
    if re.search(r"(?<![a-z])si(?![a-z])|supporting\s*information|supplementary\s*(?:information|materials?)|补充材料|补充信息", source):
        roles.append("si")
    if re.search(r"汇报|(?<![a-z])talk(?![a-z])|答辩|组会", source):
        roles.append("talk")
    if re.search(r"ppt|pptx|powerpoint", compact):
        roles.append("ppt")
    return roles


_FIGURE_TARGET = re.compile(
    r"(?<![a-z])(?:figure|fig\.?)\s*(?P<num>[1-9]\d*)\s*(?P<panel>[a-z](?![a-z0-9]))?"
    r"|图\s*(?P<cnum>[1-9]\d*)\s*(?P<cpanel>[a-z](?![a-z0-9]))?",
    re.I,
)


def figure_targets(text: str) -> list[dict[str, str]]:
    """Figure/panel identifiers such as ``Figure 3c`` or ``图 2b``."""
    normalized = unicodedata.normalize("NFKC", str(text))
    found: list[dict[str, str]] = []
    seen = set()
    for match in _FIGURE_TARGET.finditer(normalized):
        number = match.group("num") or match.group("cnum")
        panel = (match.group("panel") or match.group("cpanel") or "").lower()
        key = (number, panel)
        if key in seen:
            continue
        seen.add(key)
        found.append({"figure": number, "panel": panel,
                      "label": f"Figure {number}{panel}"})
    return found


def linked_figure_selection(text, *, declared=False):
    """Bounded upstream Figure selection, not an unrelated downstream citation."""
    normalized = _NEGATED_ACTION.sub("", unicodedata.normalize("NFKC", str(text)))
    upstream = re.split(r"同步|联动|再更新|然后更新|同时更新", normalized, maxsplit=1)[0]
    if re.search(r"(?<![a-z])(?:figure|fig\.?|图)\s*(?:s[0-9]+|0[0-9]*)", upstream, re.I):
        raise ValueError("Review required: cannot infer a main Figure from this numbering scheme")
    matches = list(_FIGURE_TARGET.finditer(upstream))
    # An explicitly illustrative example is not the selected artwork. Do not
    # require a fixed edit-verb spelling for the remaining numbered targets.
    if not declared:
        matches = [m for m in matches if not (
            re.search(r"(?:以|拿|用)$", upstream[:m.start()].rstrip()) and re.match(r"(?:作为?|为)(?:示例|例子?)", upstream[m.end():])
            or re.search(r"(?:参考|参照|仿照|借鉴)$", upstream[:m.start()].rstrip())
            and re.match(r"的(?:配色|样式|风格|格式)", upstream[m.end():].lstrip()))]
    numbers = {m.group("num") or m.group("cnum") for m in matches}
    if len(numbers) > 1 or any(re.match(r"(?:[.．,，、/–—~至到与及和或-])\s*[1-9]\d*", upstream[m.end():].lstrip())
                               for m in matches):
        raise ValueError("Review required: one registered series cannot select multiple or compound Figure numbers")
    if declared and not numbers:
        raise ValueError("Review required: no unambiguous main Figure number in this artwork selection")
    marks = set()
    for m in matches:
        mark = m.group("panel") or m.group("cpanel")
        raw_tail = upstream[m.end():]
        tail = raw_tail.lstrip()
        # The shared Figure matcher consumes any spaces following the number.
        attached = m.end() == m.end("num" if m.group("num") else "cnum")
        if not mark:
            local = re.match(r"^(?:\(\s*([a-z])\s*\)|(?:,\s*)?(?:的\s*)?(?:子图|面板|panel)\s*"
                             r"(?:\(([a-z])\)|([a-z])\b)|(?:的\s*)?([a-z])\s*(?:子图|面板))", tail, re.I | re.ASCII)
            if local:
                mark = next(v for v in local.groups() if v)
                tail = tail[local.end():].lstrip()
            elif (attached and re.match(r"[a-z]", raw_tail, re.I)) or re.match(r"\(\s*[a-z]", tail, re.I):
                raise ValueError("Review required: unsupported or compound Figure panel selection")
        # Ambiguous punctuation, shorthand ranges or multiple adjacent letters
        # must not turn a subpanel request into a whole-Figure update.
        if re.match(r"^(?:[,、/&+–—~至到与及和或-]|and\b|to\b)\s*\(?[a-z](?:\)|(?=[^a-z]|$))"
                    r"|^(?:[,、/&+–—~至到与及和或-])\s*[1-9]\d*|^\(\s*[a-z]\s*\)", tail, re.I):
            raise ValueError("Review required: unsupported or compound Figure panel selection")
        marks.add(mark.casefold() if mark else None)
    if len(marks) > 1:
        raise ValueError("Review required: select one Figure panel, not several marks or the entire Figure")
    return next(iter(numbers), None), next(iter(marks), None)


def linked_panel_documents(text):
    """Only the direct objects of a positive sync/update clause authorize linked files."""
    text = unicodedata.normalize("NFKC", str(text))
    # Ignore quoted examples and parenthetical notes when finding permission;
    # keep their offsets to detect conflicting mentions outside that permission.
    visible = re.sub(r"""“[^”]*”|‘[^’]*’|「[^」]*」|『[^』]*』|"[^"]*"|'[^']*'|\([^()]*\)""",
                     lambda m: "#" * len(m[0]), text)
    role = (r"(?:正文|主文稿?|主稿|补充材料|补充信息|汇报稿?|组会|答辩|"
            r"(?<![a-z0-9])(?:si|supporting information|supplementary (?:information|materials?)|"
            r"main(?: manuscript| text)?|talk)(?![a-z0-9]))")
    names = rf"(?P<names>{role}(?:\s*(?:以及|[、&及和与]|and\b)\s*{role})*)"
    verb = r"(?:同步(?:更新)?|更新|联动|\b(?:sync|update)\b)"
    patterns = [rf"{verb}\s*(?:the\s+)?{names}",
                rf"(?:将|把)\s*{names}\s*(?:的|中)?(?:题注|图注|面板引用|交叉引用|图片|图像)?\s*{verb}"]
    granted, spans = set(), []
    for pattern in patterns:
        for m in re.finditer(pattern, visible, re.I):
            lead = re.split(r"[,。；;!?！]", visible[:m.start()])[-1]
            tail = re.split(r"[,。；;!?！]", visible[m.end():], maxsplit=1)[0]
            if (re.search(r"不要|禁止|不得|无需|勿|别|不(?:要|再)?\s*$|(?:do not|don't|never|without)\s*$"
                          r"|示例|例如|例子|比如|如需|如果|假设|example", lead, re.I)
                    or re.search(r"示例|例子|example|保持不变|不(?:要|得)?(?:动|改|更新)|untouched|unchanged", tail, re.I)):
                continue
            granted.add(frozenset(request_documents(m["names"])))
            spans.append(m.span("names"))
    if len(granted) != 1:
        raise ValueError("Review required: supply one explicit positive list of documents to synchronize")
    allowed = granted.pop()
    outside = list(text)
    for a, b in spans:
        outside[a:b] = " " * (b - a)
    if not allowed or allowed.intersection(request_documents("".join(outside))):
        raise ValueError("Review required: ambiguous or conflicting instructions for a linked document")
    return allowed


def linked_figure_number(text, *, declared=False):
    return linked_figure_selection(text, declared=declared)[0]


_SAMPLE_SCOPE = re.compile(
    r"(?:全文|整篇(?:论文|文章|稿件)?|全部|所有|这几张图(?:里|中)?|这些图(?:里|中)?|图中|图里)"
    r"(?:的|中|里)*的?(?P<body>[^。；;]+?)(?:的)?(?:颜色|配色|色彩)"
)
_SAMPLE_TRAILING = re.compile(
    r"\s*(?:[一二两三四五六七八九十\d]+\s*(?:种|个|类|组|张))?(?:的)?"
    r"(?:催化剂|样品|材料|体系|图稿|图|面板)?\s*$"
)


def sample_entities(text: str) -> list[str]:
    """Catalyst/sample names listed before a colour-unification phrase."""
    match = _SAMPLE_SCOPE.search(str(text))
    if not match:
        return []
    names, seen = [], set()
    for part in re.split(r"[、,，;；]|以及|和|及|与", match.group("body")):
        name = _SAMPLE_TRAILING.sub("", part.strip()).strip(" 的、")
        if not (2 <= len(name) <= 48) or name in seen:
            continue
        if not re.search(r"[A-Z][a-z]?(?![a-z])", name):
            continue
        if not re.search(r"[0-9₀-₉/&@–—\-]|TiO|NP|foil|sheet|mesh|film", name):
            continue
        seen.add(name)
        names.append(name)
    return names


_XRD_TERMS = re.compile(r"xrd|x-ray diffraction|衍射|晶面|米勒|hkl|物相|参考谱|标准谱|棒图", re.I)
_XRD_ANNOTATE = re.compile(r"标注|标出|标好|标上|标记|加上|添加|annotate|label", re.I)
_XRD_PHASES = re.compile(r"物相|参考谱|标准谱|棒图|参考衍射|phase|phases", re.I)


@lru_cache(maxsize=4)
def _xrd_phase_count(path: str, mtime_ns: int, size: int) -> int:
    from xrd_library import load

    return len(load(Path(path)))


def _xrd_library_info() -> dict[str, Any]:
    """Presence and size of the offline powder reference index (cached)."""
    try:
        from xrd_library import LIBRARY

        path = Path(LIBRARY).resolve()
        info = os.stat(path)
        relative = path.relative_to(_ROOT).as_posix() if path.is_relative_to(_ROOT) else str(path)
        return {"path": relative, "available": True,
                "phases": _xrd_phase_count(str(path), info.st_mtime_ns, info.st_size)}
    except Exception:
        return {"available": False}


def _xrd_parameters(text: str) -> dict[str, Any]:
    operations = []
    if _XRD_ANNOTATE.search(text) and re.search(r"晶面|米勒|hkl|plane|planes", text, re.I):
        operations.append("annotate_hkl")
    if _XRD_PHASES.search(text):
        operations.append("reference_phases")
    block: dict[str, Any] = {
        "technique": "XRD",
        "operations": operations or ["annotate_hkl"],
        "phase_source": "xrd_library",
        "library": _xrd_library_info(),
        "spec_options": ["phases", "cifs", "tolerance", "prominence", "max_peaks"],
    }
    if "reference_phases" in block["operations"]:
        block["phase_selection"] = "from_composition_or_observed_peaks"
    return block


_XANES_TECHNIQUE = re.compile(r"xanes|exafs|xps|xrd|raman|ftir|uv-?vis|epr|nmr", re.I)
_XANES_EDGE = re.compile(r"(?<![a-z])([A-Z][a-z]?)\s*(K|L[123]?)\s*[- ]?\s*edge", re.I)
_XANES_REGION = re.compile(r"近边|吸收边|边前|白线|near[- ]edge|pre[- ]edge|absorption edge", re.I)


def _xrd_pipeline_parameters(text: str) -> dict[str, Any]:
    """How far the XRD request already covers: raw scan -> phases -> Origin plot.

    A request is a full pipeline only when it combines raw-data screening with
    the native plot step; single-word requests stay single-step.
    """
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text)))
    screening = bool(re.search(r"自动寻峰|寻峰|识别.{0,6}(?:物相|相|峰)|候选物相|物相筛选|物相检索|标准卡片|参照物相|判断.{0,4}物相", compact))
    native_plot = bool(re.search(r"origin|opju|晶面|标注|棒图|参考衍射", compact, re.I))
    if not (screening and native_plot):
        return {}
    steps = ["peak_finding", "phase_screening"]
    if re.search(r"晶面|hkl", compact, re.I):
        steps.append("annotate_hkl")
    if re.search(r"棒图|参考衍射|标准谱", compact):
        steps.append("reference_sticks")
    if re.search(r"origin|opju", compact, re.I):
        steps.append("native_origin")
    return {"steps": steps, "pipeline": True,
            "origin_steps": ["annotate_hkl", "reference_sticks", "native_origin"]}


_PARAMETERS_TEXT = re.compile(r"\d+(?:\.\d+)?")
_PEAK_LIST = re.compile(r"(?:(?<!\d)\d{1,3}(?:\.\d+)?\s*(?:°|度|deg(?:ree)?s?)?\s*[、,，和/]\s*){1,}(?<!\d)\d{1,3}(?:\.\d+)?\s*(?:°|度|deg(?:rees)?)")
_ENERGY_SPAN = re.compile(r"(\d+(?:\.\d+)?)\s*(?:至|到|~|-|–)\s*(\d+(?:\.\d+)?)\s*(?:eV|keV)", re.I)


def _peak_angles(text: str) -> list[float]:
    """Angle values written as a list such as 44.34°, 64.50°; a lone angle is not enough."""
    out: list[float] = []
    for m in _PEAK_LIST.finditer(str(text)):
        out.extend(float(x) for x in re.findall(r"\d{1,3}(?:\.\d+)?", m.group(0)))
    return out


def _energy_span(text: str) -> list[float]:
    m = _ENERGY_SPAN.search(str(text))
    if not m:
        return []
    from spectral_inputs import energy_coordinate
    shift = 3 if m.group(0).lower().endswith("kev") else 0
    return [energy_coordinate(m[i], shift) for i in (1, 2)]


def _xrd_tolerance(text: str) -> float | None:
    m = re.search(r"容差\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:°|度|deg)?|tolerance\s*[:=]?\s*(\d+(?:\.\d+)?)", str(text), re.I)
    return float(m.group(1) or m.group(2)) if m else None


def _magnification_question(text: str, focus: str) -> str:
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text)))
    if re.search(r"位移|移动|shift", compact, re.I):
        return "edge_shift"
    if re.search(r"白线|white[- ]?line", compact, re.I):
        return "white_line"
    if re.search(r"差异|差别|对比|reference|foil|参考谱|标准样|difference", compact, re.I):
        return "difference"
    if re.search(r"特征峰|次峰|feature", compact, re.I):
        return "feature"
    if focus == "near_edge":
        return "overall"
    return "edge_shift"


def _magnification_pipeline(text: str) -> dict[str, Any]:
    """Describe the chained XANES-analysis -> region -> Origin-magnifier handoff."""
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text)))
    explicit = bool(re.search(r"XANES|吸收(?:谱|边)", text, re.I))
    if not explicit or not _XANES_REGION.search(text):
        return {}
    focus = "near_edge"
    return {
        "auto_region": True,
        "handoff": ["origin_spectra.xanes_zoom", "origin_lens.window_for_region", "origin_lens.build"],
        "builder": "origin_lens.magnify_from_data",
        "question": _magnification_question(text, focus),
        "technique": "XANES",
    }


def _magnification_parameters(text: str) -> dict[str, Any]:
    technique = _XANES_TECHNIQUE.search(text)
    edge = _XANES_EDGE.search(text)
    block: dict[str, Any] = {
        "technique": technique.group(0).upper() if technique else None,
        "region_focus": "near_edge" if _XANES_REGION.search(text) else "local_region",
        "native_linkage_required": True,
        "requires_selection": True,
        "spec_options": ["region", "window", "axes"],
    }
    if edge:
        block["edge"] = f"{edge.group(1)} {edge.group(2).upper()}-edge"
    return {key: value for key, value in block.items() if value is not None}


_JOURNAL_CONTEXT = re.compile(
    r"投稿要求|投稿规范|投稿指南|期刊(?:的)?(?:规范|要求|指南|排版|格式|样式)|"
    r"journal\s+(?:guidelines?|requirements?|style)|author\s+guidelines|投稿",
    re.I,
)
_JOURNAL_ACTION = re.compile(
    r"整理|排版|格式|检查|核对|修改|统一|规范|要求|模板|template|处理|应用|准备|check|format|prepare|apply",
    re.I,
)
_JOURNAL_LOOKUP_HINT = re.compile(
    r"jacs|journal|期刊|angew|nature|science|acs|rsc|wiley|elsevier|cell|pnas|化学会|化学志|投稿|guideline",
    re.I,
)


def journal_scope(text: str, documents: list[str] | None = None) -> dict[str, Any] | None:
    """Resolve one journal, type, stage and applicable profile from the offline library."""
    if not _JOURNAL_LOOKUP_HINT.search(text):
        return None
    try:
        import journal_library
    except Exception:
        return None
    parts = list(documents) if documents else request_documents(text)
    part = "si" if "si" in parts and "main" not in parts else "main"
    try:
        report = journal_library.lookup(text, part=part)
    except Exception:
        report = None
    if not report:
        return None
    profile = None
    if not report["template"]:
        try:
            # Keep the same document part as the rules above. Reconstructing
            # a scope from journal/type/stage alone silently turns SI into main.
            candidate = journal_library.profile(text, part=part)
            if isinstance(candidate, dict):
                candidate = candidate.get("name") or report["id"]
            profile = candidate
        except Exception:
            profile = None
    return {
        "id": report["id"],
        "name": report["journal"],
        "publisher": report.get("publisher"),
        "article_type": report["article_type"],
        "stage": report["stage"],
        "template": bool(report["template"]),
        "profile": profile,
        "rules": len(report["rules"]),
        "parts": parts or ["main"],
        "library_version": report["version"],
        "checked": report["checked"],
        "url": (report.get("source") or {}).get("url"),
        "pending": list(report.get("pending", [])),
    }


_NEGATED_ACTION = re.compile(
    r"(?:不要|别|不能|禁止|无需|不得|勿)(?:再)?(?:修改|改动|改|动|碰|调整|更改|替换|删除|移动|重排|覆盖|同步)"
    r"[^，。,；;]*")


def actionable_text(text: str) -> str:
    """Compact normalized request with negated edit clauses removed.

    Verb detection must not read "不要修改图片" as a request to modify.
    """
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text)))
    return _NEGATED_ACTION.sub("", compact)


def _journal_no_write_clause(text):
    """A complete protective clause, never a matching prefix of another action."""
    compact = "".join(unicodedata.normalize("NFKC", text).lower().split())
    return bool(re.fullmatch(
        r"(?:但)?(?:不要|别|不)(?:再)?(?:"
        r"(?:修改|改动|改|动)(?:si|补充材料|补充信息|原件|原稿)|"
        r"(?:刷新|更新)(?:这些|上述|所有|全部)?(?:的)?(?:word)?(?:原生)?(?:pageref|ref|seq)?域)", compact))


def joint_journal_scope(request, parameters):
    """A joint check does not authorize editing SI, or an explicitly protected main."""
    si = r"(?:(?<![a-z])si(?![a-z])|supporting information|supplementary (?:information|materials?)|补充(?:材料|信息))"
    for item in parameters.get("protected_scope", []):
        if item.get("rule") != "do_not_modify" or not re.fullmatch(si, str(item.get("target", "")).strip(), re.I):
            return "resolve protected scope before formatting the main manuscript"
    if re.search(r"(?:正文|主稿|main (?:text|manuscript))[^,，；;.。]{0,8}"
                 r"(?:保持不变|原样保留|不能改|不要改|不改|untouched|unchanged)", request, re.I):
        return "the request protects the main manuscript from changes"
    # Only bind SI as an untouched companion when it is in a check-only clause.
    # Ambiguous/new actions in its clause must not be reported as completed.
    clauses = re.split(r"[，,；;。.!！]|(?:(?<!一)并|然后|再|and then)\s*(?=检查|核对|核查|check|lint|review)",
                       request, flags=re.I)
    scoped = [clause for clause in clauses if re.search(si, clause, re.I)]
    checks = r"检查|核对|核查|审查|校对|check|lint|review"
    edit = r"排版|整理|修改|重排|统一|重写|格式化|改写|format(?:ting)?|restyle|rewrite"
    for clause in scoped:
        if not _journal_no_write_clause(clause.strip("。.!！")) and re.search(edit, actionable_text(clause), re.I):
            return "SI rewriting is not authorized by a main-text profile; specify a separate SI scope"
    if not any(re.search(checks, clause, re.I) for clause in scoped):
        return "specify that the SI is to be preserved and checked jointly"
    return None


def _journal_operations(text: str) -> list[str]:
    compact = actionable_text(text)
    operations = []
    if re.search(r"整理|排版|格式|统一|修改|应用|套用|format|apply", compact, re.I):
        operations.append("apply_journal_styles")
    if re.search(r"检查|核对|核查|校对|查|check|lint", compact, re.I):
        operations.append("lint_manuscript")
    return operations


# ---------------------------------------------------------------------------
# Raw experimental data -> execution plan
#
# The unified entry accepts the raw table itself (CSV/TSV/TXT/XY/DAT/XLSX):
# its columns decide XANES vs XRD, and the request text supplies the sample
# phases, substrate, radiation and plotting flags.  Nothing is written next to
# the user's data; JSON specs and OPJU projects keep their existing paths.
# ---------------------------------------------------------------------------

_RAW_TABLE_SUFFIXES = {".csv", ".tsv", ".txt", ".xy", ".dat", ".xlsx", ".xlsm"}


def _blank_cell(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _numeric_cell(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip()) if not isinstance(value, (int, float)) else float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _table_from_rows(path: Path, rows: list[list[Any]], *, decoded_labels=False, keep_x_tokens=False) -> dict[str, Any]:
    """Validate numeric rows into named columns with actionable error messages."""
    cleaned = []
    for row in rows:
        cells = list(row)
        while cells and _blank_cell(cells[-1]):
            cells.pop()
        if any(not _blank_cell(v) for v in cells):
            cleaned.append(cells)

    def pair(row):
        if len(row) < 2:
            return None
        a, b = _numeric_cell(row[0]), _numeric_cell(row[1])
        return (a, b) if a is not None and b is not None else None

    if not cleaned:
        raise ValueError(f"{path.name} 是空表，无法读取原始谱图数据")
    start = 1 if pair(cleaned[0]) is None else 0
    data = cleaned[start:]
    if not data:
        raise ValueError(f"{path.name} 只有表头，没有数值行")
    shortest = min(len(row) for row in data)
    if shortest < 2:
        bad = next(i for i, row in enumerate(data) if len(row) < 2)
        raise ValueError(
            f"{path.name} 第 {start + bad + 1} 行只有 {len(data[bad])} 列，原始谱图至少需要两列数值（能量/2θ 与强度）"
        )
    if any(len(row) != shortest for row in data):
        raise ValueError(f"{path.name}: inconsistent number of spectral columns; no Y columns may be silently dropped")
    ncol = shortest
    header: list[str] | None = None
    if start == 1:
        if len(cleaned[0]) != ncol:
            raise ValueError(f"{path.name}: header and data column counts differ; no spectral series may be silently dropped")
        if decoded_labels:
            # After CSV unescaping, a literal '#' or space in a sample ID is data.
            names = [v if v.strip() else "" for v in cleaned[0]]
        else:
            names = [str(v).strip().lstrip("#").strip() if v is not None else "" for v in cleaned[0]]
        header = [name or ("X" if i == 0 else f"Y{i}") for i, name in enumerate(names)]
    if header is None:
        header = ["X"] + [f"Y{i}" for i in range(1, ncol)]

    columns: list[list[float]] = [[] for _ in range(ncol)]
    for offset, row in enumerate(data):
        line = start + offset + 1
        if len(row) < ncol:
            raise ValueError(f"{path.name} 第 {line} 行只有 {len(row)} 列，需要 {ncol} 列数值")
        for j in range(ncol):
            number = _numeric_cell(row[j])
            if number is None:
                shown = str(row[j]).strip()[:24]
                raise ValueError(
                    f"{path.name} 第 {line} 行第 {j + 1} 列（{header[j]}）不是有限数值：{shown!r}；"
                    "原始谱图数据需为数值列（能量/2θ 与强度）"
                )
            columns[j].append(number)
    if len(data) < 5:
        raise ValueError(f"{path.name} 只有 {len(data)} 行数值，至少需要 5 行数据点")
    xs = columns[0]
    ascending = all(b > a for a, b in zip(xs, xs[1:]))
    descending = all(b < a for a, b in zip(xs, xs[1:]))
    if not (ascending or descending):
        raise ValueError(
            f"{path.name} 的第 1 列（{header[0]}）不是单调递增或递减的数值轴；请检查能量/2θ 列"
        )
    table = {"path": path, "header": header, "columns": columns, "rows": len(data)}
    if keep_x_tokens:
        table["x_tokens"] = [row[0] for row in data]  # retain textual X through optional unit conversion
    return table


def _read_raw_table(path: str | Path, *, quoted_series=False, keep_x_tokens=False) -> dict[str, Any]:
    """Read a raw numeric table (CSV/TSV/TXT/XY/DAT/XLSX) without touching it."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise ValueError(f"{path.name}: 读取 Excel 原始数据需要 openpyxl") from None
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            from spectral_inputs import scan_worksheet
            rows = [list(row) for row in scan_worksheet(workbook).iter_rows(values_only=True)]
        finally:
            workbook.close()
        return _table_from_rows(path, rows, keep_x_tokens=keep_x_tokens)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_text(encoding="gb18030", errors="replace")
    if quoted_series and suffix in {".csv", ".tsv"} and '"' in text:
        import csv
        from io import StringIO

        # These report routes retain named series in JSON, chart caches and
        # XLSX. Decode actual delimited records before testing identity/roles;
        # a bad quoted record must not fall back to a literal string split.
        # A leading # on the header is the supported instrument-comment prefix.
        text = re.sub(r"^(\s*)# ?", r"\1", text, count=1)
        candidates = []
        for sep in (",", "\t", ";"):
            try:
                rows = list(csv.reader(StringIO(text, newline=""), delimiter=sep, strict=True))
            except csv.Error:
                continue
            if any(len(row) >= 2 and all(_numeric_cell(v) is not None for v in row[:2]) for row in rows):
                candidates.append(rows)
        if len(candidates) != 1:
            raise ValueError(f"{path.name}: malformed or ambiguous quoted spectral records; provide one consistent CSV/TSV delimiter")
        return _table_from_rows(path, candidates[0], decoded_labels=True, keep_x_tokens=keep_x_tokens)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"{path.name} 是空文件，无法读取原始谱图数据")
    best: tuple[int, list[list[str]]] | None = None
    for delimiter in (",", "\t", ";", None):
        split = []
        for line in lines:
            body = line.lstrip("#").strip() if line.startswith("#") else line
            split.append(body.split(delimiter) if delimiter else body.split())
        numeric = sum(
            1 for row in split
            if len(row) >= 2 and _numeric_cell(row[0]) is not None and _numeric_cell(row[1]) is not None
        )
        if numeric and (best is None or numeric > best[0]):
            best = (numeric, split)
    if best is None:
        raise ValueError(
            f"{path.name} 中没有可解析的数值列；原始谱图需为两列数值（能量/2θ 与强度），例如 Energy_eV,Normalized_absorption"
        )
    return _table_from_rows(path, best[1], keep_x_tokens=keep_x_tokens)


def spectral_csv(path: str | Path) -> tuple[Path, Any]:
    """Return ``(csv_path, cleanup)`` for origin_lens.

    A CSV that ``origin_lens.read_xy`` already accepts is passed through
    untouched; any other raw table (TSV/whitespace XY/XLSX or a headerless
    spectrum) is copied once into a private temporary CSV that the caller
    cleans up.  Nothing is written next to the user's data.
    """
    from tempfile import TemporaryDirectory

    path = Path(path)
    try:
        from origin_lens import read_xy

        header, _ = read_xy(path)
        if any(_numeric_cell(value) is None for value in header):
            return path, None
    except Exception:  # not directly readable: normalize after validation
        pass
    table = _read_raw_table(path, keep_x_tokens=True)
    cleanup = TemporaryDirectory(prefix="spi-raw-")
    target = Path(cleanup.name) / "spectrum.csv"
    import csv

    with target.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(table["header"])
        writer.writerows(zip(table["x_tokens"], *table["columns"][1:], strict=True))
    return target, cleanup


# ---- XRD request text -> pipeline arguments -------------------------------

_RADIATION = re.compile(
    r"(?<![A-Za-z])(Cu|Co|Mo|Cr|Fe|Ni|Ag)\s*(?:K\s*(?:α|alpha|a(?![a-z]))\s*([12])?|靶)"
    r"|(铜|钴|钼|铬|铁)\s*靶",
    re.I,
)
_RADIATION_CN = {"铜": "Cu", "钴": "Co", "钼": "Mo", "铬": "Cr", "铁": "Fe"}
_SAMPLE_STOP = r"(?=\s*(?:[，,。;；\n]|基底|衬底|substrate|使用|采用|radiation|扫描|测试|XRD|$))"
# Natural phrasings that state a sample and a substrate without the keyword
# "样品": "负载在 Ti 网基底上的 Ag", "把 Ag 负载在 Ti 上", "Ag on Ti", "Ti 网上的 Ag".
_XRD_LOADED_SUBSTRATE = re.compile(
    r"(?:负载|担载|沉积|生长|电沉积|生长在|支撑|原位生长|镀|涂覆|supported|loaded|deposited|grown)"
    r"(?:在|于|onto|on|in)?\s*(?P<sub>[A-Za-z][A-Za-z0-9./-]{0,12}?)"
    r"(?:\s*(?:网|网板|网架|泡沫|片|箔|膜|基底|衬底|mesh|foam|foil|sheet|substrate|net)){0,2}"
    r"(?:上(?:(?:面|方|边))?|表面)?(?:的|(?=\s*(?:并|和|以及|，|,|。|$)))\s*(?P<sample>.+?)" + _SAMPLE_STOP,
    re.I,
)
_XRD_ON_SUFFIX = re.compile(
    r"(?<![A-Za-z])(?P<sample>[A-Z][A-Za-z0-9&/+.\-]*?)\s*(?:/|on|负载在|负载于|负载)\s*"
    r"(?P<sub>[A-Z][A-Za-z0-9.+/-]{0,12}?)(?:\s*(?:网|泡沫|片|箔|mesh|foam|foil|sheet))?"
    r"(?=\s*(?:基底|衬底|substrate|上|的|[，,。;；]|$))"
)
_SAMPLE_CLAUSE = re.compile(
    r"(?:样品|试样|sample)\s*(?:是|为|is|包括|含|：|:|=)\s*(?P<body>.+?)" + _SAMPLE_STOP
    + r"|(?:物相|sample)\s+(?=[A-Za-z])(?P<body_ascii>.+?)" + _SAMPLE_STOP
    + r"|phases?\s*[:=]\s*(?P<body_colon>.+?)" + _SAMPLE_STOP,
    re.I,
)
_SUBSTRATE_CLAUSE = re.compile(
    r"(?:基底|衬底|substrate)\s*(?:(?:是|为|is|：|:|=)\s*)?"
    r"([A-Za-z][A-Za-z0-9&/+.\-]*(?:\s*(?:、|和|与|及)\s*[A-Za-z][A-Za-z0-9&/+.\-]*)*)",
    re.I,
)
_SUBSTRATE_SUFFIX = re.compile(r"(?<![A-Za-z])([A-Z][a-z]?\d*)\s*(?:基底|衬底|foil|substrate)")
_SAMPLE_NOISE = re.compile(
    r"(?:的)?(?:薄膜|膜|薄片|片|样品|试样|粉体|粉末|块体|晶体|基底|衬底|纳米颗粒|合金|箔|"
    r"foil|film|powder|sample|substrate)$",
    re.I,
)
_NO_ANNOTATE = re.compile(
    r"(?:不要|不|别|无需|禁止|取消|不做|不加)\s*(?:做|加|带|生成|保留|显示)?\s*(?:晶面)?\s*(?:标注|标出|标记)"
    r"|no\s+(?:hkl\s+)?(?:labels?|annotat\w*)",
    re.I,
)
_NO_STICKS = re.compile(
    r"(?:不要|不|别|无需|禁止|取消|不做|不加|不画)\s*(?:画|加|带|生成|保留|显示)?\s*(?:参考)?\s*(?:衍射)?\s*(?:棒图|棒线图)"
    r"|no\s+sticks?",
    re.I,
)


@lru_cache(maxsize=1)
def _xrd_element_set() -> frozenset[str]:
    from xrd_library import load

    return frozenset(element for row in load() for element in row.get("elements", []))


# The numeric backend already supports Kα1 + Kα2. Do not silently map an
# explicit doublet to the conventional weighted single wavelength.
_DOUBLET = re.compile(
    r"(?<![A-Za-z])(?P<element>Cu|Co|Mo)\s*K\s*(?:α|alpha|a)\s*"
    r"(?:1\s*[/+、和与及&]\s*(?:(?P=element)\s*)?(?:K\s*)?(?:α|alpha|a)\s*2"
    r"|[- ]*(?:双线|双重线|doublet))(?![A-Za-z0-9])", re.I)


def _radiation_key(text: str) -> str | float | None:
    """Use explicit numeric wavelengths in Å or nm; never substitute Cu for an invalid declaration."""
    from xrd_library import SOURCES, wavelength

    text = unicodedata.normalize("NFKC", text)
    doubles = list(_DOUBLET.finditer(text))
    if doubles:
        rest = _DOUBLET.sub(" ", text)
        if (len(doubles) != 1 or _RADIATION.search(rest) or
                re.search(r"λ|波长|wavelength|强度比|权重|ratio|(?:α|alpha)\s*[12]|"
                          r"(?:排除|不用|不要|不使用|禁用|去除|剥离|strip)\s*$", rest, re.I)
                or re.search(r"(?:排除|不用|不要|不使用|禁用|去除|剥离|strip)\s*$", text[:doubles[0].start()], re.I)
                or re.match(r"\s*[(（]?\s*[0-9.]+\s*[:/]\s*[0-9.]+", text[doubles[0].end():])):
            raise ValueError("Specify one supported K-alpha doublet; do not silently override components or their ratio")
        return doubles[0]["element"].capitalize() + "Ka-doublet"
    if re.search(r"(?:双重?线|doublet|(?:K?α|Kalpha)1\s*[/+]\s*(?:K?α|Kalpha)?2)", text, re.I):
        raise ValueError("Specify one supported radiation doublet, e.g. Cu Kα 双线")
    values = []
    for tag in re.finditer(r"λ|波长|wavelength", text, re.I):
        value = re.match(r"\s*(?:(?:为|是|[:=])\s*)?([0-9]*\.?[0-9]+)\s*(angstroms?|Å|埃|nm)(?![A-Za-z])",
                         text[tag.end():], re.I)
        if not value:
            raise ValueError("Specify wavelength with an explicit Å or nm unit")
        values.append(wavelength(float(value[1]) * (10 if value[2].casefold() == "nm" else 1)))
    keys = []
    for match in _RADIATION.finditer(text):
        element = _RADIATION_CN[match[3]] if match[3] else match[1].capitalize()
        key = f"{element}Ka{match[2] or ''}"
        if key not in SOURCES:
            raise ValueError(f"内置 XRD 物相库只支持 Cu/Co/Mo 的 Kα 辐射，收到 {match[0]!r}")
        keys.append(key)
    if re.search(r"(?<![A-Za-z])(?:K\s*)?(?:α|alpha)\s*[12]", _RADIATION.sub(" ", text), re.I):
        raise ValueError("Unbound K-alpha component; specify one wavelength or an explicit Kα1/Kα2 doublet")
    if not values and not keys and re.search(r"同步辐射|synchrotron", text, re.I):
        raise ValueError("Supply the synchrotron wavelength in Å or nm; the Cu default does not apply")
    all_values = values + [SOURCES[key] for key in keys]
    if all_values and max(all_values) - min(all_values) > 1e-6:
        raise ValueError("Conflicting XRD wavelengths or radiation names")
    return values[0] if values else (keys[0] if keys else None)


def _phase_rows_for(token: str) -> list[dict[str, Any]]:
    """Library rows matched by one typed phase token (exact, trimmed or leading ASCII)."""
    from xrd_library import select

    candidates = [token.strip()]
    trimmed = _SAMPLE_NOISE.sub("", token.strip()).strip(" 的")
    if trimmed and trimmed not in candidates:
        candidates.append(trimmed)
    leading = re.match(r"[A-Za-z0-9&/+.\-]+", token.strip())
    if leading and leading.group(0) not in candidates:
        candidates.append(leading.group(0))
    for candidate in candidates:
        if not candidate:
            continue
        rows, _ = select({"phases": [candidate]})
        if rows:
            return rows
    return []


def _parse_sample_body(body: str) -> dict[str, Any]:
    """Classify a sample phrase as explicit phases or a composition string."""
    body = re.sub(r"\s+", " ", body).strip(" 的、,，;；")
    if not body:
        return {}
    compact = body.replace(" ", "").strip("的、,，;；")
    if re.search(r"[&/]", compact):
        from xrd_library import select

        rows, _ = select({"composition": compact})
        if not rows:
            raise ValueError(
                f"组成 {compact!r} 中的元素在内置 XRD 物相库中没有匹配的候选物相；请核对元素或改用明确物相（如 Ag、Ti）"
            )
        return {"composition": compact}
    tokens = [t.strip(" 的") for t in re.split(r"[、,，]|和|与|及|\band\b", body, flags=re.I) if t.strip(" 的")]
    names, missing = [], []
    for token in tokens:
        rows = _phase_rows_for(token)
        if not rows:
            missing.append(token)
            continue
        names.extend(row["name"] for row in rows)
    if missing:
        raise ValueError(
            f"物相 {', '.join(missing)} 不在内置 XRD 物相库中；请核对名称（如 Ag、Ti、TiO2），"
            "或改写成组成（如 Ni&Fe-TiO2/Ti）"
        )
    return {"phases": list(dict.fromkeys(names))}


def _xrd_formula_elements(text: str) -> list[str]:
    """Element symbols mentioned in free text as formula tokens (radiation removed)."""
    known = _xrd_element_set()
    cleaned = _RADIATION.sub(" ", _DOUBLET.sub(" ", str(text)))
    cleaned = re.sub(
        r"(?<![A-Za-z])(?:xrd|xps|xanes|exafs|xrf|xas|sem|tem|eds|origin(?:pro)?|opju?|csv|tsv|pptx?|"
        r"excel|spi|figure|fig)(?![A-Za-z])",
        " ",
        cleaned,
        flags=re.I,
    )
    found = []
    for run in re.findall(r"(?:[A-Z][a-z]?\d*(?:\.\d+)?)+", cleaned):
        found.extend(symbol for symbol in re.findall(r"[A-Z][a-z]?", run) if symbol in known)
    return list(dict.fromkeys(found))


def _xrd_request_spec(text: str) -> dict[str, Any]:
    """Deterministic XRD pipeline arguments stated in the request text.

    Never raises: unresolvable phrases are recorded in ``problems`` so routing
    and discovery keep working, and raw-data execution reports them verbatim.
    """
    source = unicodedata.normalize("NFKC", str(text or ""))
    spec: dict[str, Any] = {
        "phases": [], "composition": None, "substrate": [], "radiation": None,
        "tolerance": None, "zero_shift": None, "max_peaks": 8,
        "annotate": not _NO_ANNOTATE.search(source),
        "sticks": not _NO_STICKS.search(source),
        "sample_source": None, "elements": [], "problems": [],
    }
    if explicit_xrd_card_request(source):
        # Keep the named scope even if another field (e.g. radiation) still
        # needs clarification. Never parse COD/ICDD text as element symbols.
        spec["sample_source"] = "candidate_cards"
        spec["sticks"] = "参考棒图" in source
        try:
            spec["phases"] = _declared_xrd_ids(source)
            spec["radiation"] = _radiation_key(source)
        except ValueError as error:
            spec["problems"].append(str(error))
        return spec
    for match in _SAMPLE_CLAUSE.finditer(source):
        body = next((group for group in match.groups() if group), None)
        if not body:
            continue
        try:
            parsed = _parse_sample_body(body)
        except ValueError as exc:
            spec["problems"].append(str(exc))
            continue
        if parsed.get("phases"):
            spec["phases"].extend(parsed["phases"])
        if parsed.get("composition"):
            spec["composition"] = parsed["composition"]
    spec["phases"] = list(dict.fromkeys(spec["phases"]))

    # Natural phrasing fallback: "负载在 Ti 网基底上的 Ag" / "Ag on Ti" / "Ti 网上的 Ag".
    # Front style first: "<sample> 负载在 <sub> 上/上/泡沫/网..." e.g. "Ag 负载在泡沫镍上", "Pt/C 负载在碳布上"
    if not spec["phases"] and not spec["composition"]:
        front = re.search(r"(?P<sample>[A-Za-z][A-Za-z0-9&/+.\-]{0,20})\s*负载\s*(?:在|于)?\s*", source + " ", re.I)
        if front is not None:
            parsed = None
            try:
                parsed = _parse_sample_body(front.group("sample"))
            except ValueError:
                parsed = None
            # "load" phrasing: substrate token = ASCII phase word after 负载在,
            # or a common substrate noun right after the verb.
            after = source[front.end():]
            sub_word = None
            m = re.match(r"\s*([A-Za-z][A-Za-z0-9./-]{0,12})", after)
            if m and _phase_rows_for(m.group(1)):
                sub_word = m.group(1)
            else:
                for word, phase in (("泡沫镍", "Ni"), ("泡沫铜", "Cu"), ("泡沫铁", "Fe"), ("钛网", "Ti"),
                                    ("碳布", "C (graphite)"), ("碳纸", "C (graphite)"), ("铜箔", "Cu"),
                                    ("镍网", "Ni"), ("不锈钢", "Fe")):
                    if after.lstrip().startswith(word):
                        sub_word = phase
                        break
            sub_rows = _phase_rows_for(sub_word) if sub_word else []
            if parsed and sub_rows:
                if parsed.get("phases"):
                    spec["phases"].extend(parsed["phases"])
                else:
                    spec["composition"] = parsed.get("composition")
                spec["substrate"].extend(row["name"] for row in sub_rows)
    if not spec["phases"] and not spec["composition"]:
        for pattern in (_XRD_LOADED_SUBSTRATE, _XRD_ON_SUFFIX):
            found = False
            for match in pattern.finditer(source):
                sub_body, sample_body = match.group("sub"), match.group("sample")
                # Match the sample token group only (the whole sentence is not
                # a material; keep the first plausible formula/phrase).
                candidates = []
                for cand in (sample_body, sample_body.split("，")[0], sample_body.split(" ")[0], sample_body.split("的")[-1]):
                    cand = cand.strip(" 的")
                    if cand and cand not in candidates:
                        candidates.append(cand)
                parsed = None
                for cand in candidates:
                    try:
                        parsed = _parse_sample_body(cand)
                    except ValueError:
                        parsed = None
                    if parsed:
                        break
                if not parsed:
                    continue
                sub_rows = _phase_rows_for(sub_body)
                if not sub_rows:
                    continue
                if parsed.get("phases"):
                    spec["phases"].extend(parsed["phases"])
                else:
                    spec["composition"] = parsed.get("composition")
                spec["substrate"].extend(row["name"] for row in sub_rows)
                found = True
            if found:
                break
    # "基底" may also be implied by common substrate nouns (网/泡沫镍/碳布...).
    if not spec["substrate"]:
        for word, phase in (("泡沫镍", "Ni"), ("nickel foam", "Ni"), ("钛网", "Ti"), ("碳布", "C (graphite)"),
                            ("carbon cloth", "C (graphite)"), ("碳纸", "C (graphite)"), ("铜箔", "Cu"), ("copper foil", "Cu")):
            if word in source.casefold():
                rows = _phase_rows_for(phase)
                if rows:
                    spec["substrate"].extend(row["name"] for row in rows)
        spec["substrate"] = list(dict.fromkeys(spec["substrate"]))
    spec["phases"] = list(dict.fromkeys(spec["phases"]))

    substrate_tokens = []
    for match in _SUBSTRATE_CLAUSE.finditer(source):
        substrate_tokens.extend(
            token for token in re.split(r"[、和与及]", match.group(1)) if token.strip()
        )
    for token in dict.fromkeys(t.strip() for t in substrate_tokens if t.strip()):
        rows = _phase_rows_for(token)
        if not rows:
            spec["problems"].append(
                f"基底物相 {token!r} 不在内置 XRD 物相库中；请核对名称（如 Ti、Si、SiO2）"
            )
            continue
        spec["substrate"].extend(row["name"] for row in rows)
    # "Ti 基底 / Ti foil / Ti substrate": only a token that resolves to a
    # library phase counts, so ordinary prose before "substrate" is ignored.
    for match in _SUBSTRATE_SUFFIX.finditer(source):
        rows = _phase_rows_for(match.group(1))
        spec["substrate"].extend(row["name"] for row in rows)
    spec["substrate"] = list(dict.fromkeys(spec["substrate"]))

    try:
        spec["radiation"] = _radiation_key(source)
    except ValueError as exc:
        spec["problems"].append(str(exc))
    tolerance = _xrd_tolerance(source)
    if tolerance is not None:
        if 0 < tolerance <= 5:
            spec["tolerance"] = tolerance
        else:
            spec["problems"].append("峰位匹配容差需在 0–5° 之间")
    match = re.search(
        r"(?:零点偏移|零点|zero[_\s-]?shift)\s*(?:为|是|：|:|=)?\s*(-?\d+(?:\.\d+)?)\s*(?:°|度|deg)?",
        source, re.I,
    )
    if match:
        value = float(match.group(1))
        if -5 <= value <= 5:
            spec["zero_shift"] = value
        else:
            spec["problems"].append("零点偏移需在 -5–5° 之间")
    match = re.search(
        r"(?:最多|至多|max[_\s-]?peaks?\s*[:=]?|top\s*[:=]?)\s*(?:标注|标出|标)?\s*(\d{1,2})\s*(?:个峰|个|条|peaks?)?",
        source, re.I,
    )
    if match:
        value = int(match.group(1))
        if 1 <= value <= 40:
            spec["max_peaks"] = value
        else:
            spec["problems"].append("最多标注峰数需在 1–40 之间")
    spec["elements"] = _xrd_formula_elements(source)
    if spec["phases"]:
        spec["sample_source"] = "phases"
    elif spec["composition"]:
        spec["sample_source"] = "composition"
    return spec


def _xrd_raw_plan(request: str, paths: list[Path]) -> dict[str, Any]:
    if len(paths) > 1:
        raise ValueError("XRD 原始扫描直读只需要一个数据文件；JSON 规格请单独作为唯一 source 传入")
    path = paths[0]
    table = _read_raw_table(path)
    xs = table["columns"][0]
    low, high = min(xs), max(xs)
    if not (0 < low and high < 180):
        raise ValueError(
            f"{path.name} 第 1 列（{table['header'][0]}）的范围 {low:g}–{high:g} 不在 2θ 衍射角 0–180° 内，不能按 XRD 原始扫描处理"
        )
    from spectral_inputs import check_twotheta, check_xrd_observation

    if explicit_xrd_card_request(request):
        binding = xrd_peak_figure_parameters(request, native=True)
        if binding.get("missing"):
            raise ValueError(binding["missing"])
        xrd_chart_source_table(path, native=True, radiation=binding["radiation"])
        return {"route":"origin_spectra", "raw":str(path), "phases":binding["phases"],
                "radiation":binding["radiation"], "sample_source":"candidate_cards",
                "annotate":True, "sticks":"参考棒图" in request}
    check_twotheta(table["header"][0])
    check_xrd_observation(table["header"][1])
    if re.search(r"(?:嵌入|插入|插到|放入)\s*(?:新建|新)?\s*(?:pptx?|powerpoint)", request, re.I):
        return {"route":"origin_spectra","raw":str(path),"source_role_issue":"XRD 原生 OPJU 不等于嵌入新 PPT 的 Origin 对象，不自动替代交付"}
    spec = _xrd_request_spec(request)
    if spec["problems"]:
        raise ValueError("；".join(dict.fromkeys(spec["problems"])))
    phases, composition = spec["phases"], spec["composition"]
    sample_source = spec["sample_source"]
    if not phases and not composition:
        if not spec["elements"]:
            raise ValueError(
                "请求没有说明样品物相或组成（例如“样品是 Ag”或“组成 Ni&Fe-TiO2/Ti”），"
                "无法限定候选物相；请补充样品信息后重试"
            )
        composition, sample_source = "".join(spec["elements"]), "inferred_elements"
    return {
        "route": "origin_spectra",
        "raw": str(path),
        "phases": phases or None,
        "composition": composition,
        "substrate": spec["substrate"] or None,
        "radiation": spec["radiation"],
        "tolerance": spec["tolerance"],
        "zero_shift": spec["zero_shift"],
        "max_peaks": spec["max_peaks"],
        "annotate": spec["annotate"],
        "sticks": spec["sticks"],
        "sample_source": sample_source,
        "sample_elements": spec["elements"],
    }


# ---- XANES raw CSV -> origin_lens magnifier --------------------------------


class ExplicitLensWindowError(ValueError):
    """The supplied abscissa interval cannot yield a data-bound native lens."""


def _sampled_lens_region(xs, y_columns, lo, hi):
    # Use measured coordinate positions, never a count of ordinates pooled across samples.
    first, multiple = None, False
    v_lo, v_hi = math.inf, -math.inf
    for i, x in enumerate(xs):
        if lo <= x <= hi:
            if first is None:
                first = x
            elif x != first:
                multiple = True
            for column in y_columns:
                v = column[i]
                if v < v_lo: v_lo = v
                if v > v_hi: v_hi = v
    if not multiple:
        raise ExplicitLensWindowError(f"能量范围 {lo:g}–{hi:g} eV 内不足两个不同的实测横坐标；"
                                      "请扩大取样范围，不插值或补点。")
    if v_lo != v_hi:
        pad = .06 * (v_hi - v_lo)
    else:
        # Flat *local* data: keep the established relative padding, without a
        # unit-dependent absolute floor. At zero use the selected source's span.
        a, b = min(min(col) for col in y_columns), max(max(col) for col in y_columns)
        if a == b:
            raise ExplicitLensWindowError("已选实测曲线纵轴无跨度；无法自动定位放大窗，请明确纵轴范围及窗口。")
        pad = .05 * (abs(v_lo) if v_lo else b-a)
    bottom, top = v_lo-pad, v_hi+pad
    if bottom == v_lo: bottom = math.nextafter(v_lo, -math.inf)
    if top == v_hi: top = math.nextafter(v_hi, math.inf)
    if not (math.isfinite(bottom) and math.isfinite(top) and bottom < top and math.isfinite(top-bottom)):
        raise ExplicitLensWindowError("取样区间的纵轴范围无法用有限坐标表示；请核对数值和单位。")
    # These values drive native plot geometry; rounding belongs to display labels only.
    return [lo, hi, bottom, top]


def _lens_columns(text, headers, filename):
    """One ordered, affirmative list of source Y ordinals. Never select just its first item."""
    syntax = unquoted_text(text).casefold()
    # The first source column is the common abscissa, not a Y selection.
    syntax = re.sub(r"第\s*[1一]\s*列\s*(?:为|是|作为)\s*(?:横轴|x(?:轴)?)(?![a-z])", "", syntax)
    digits = "一二三四五六七八九"
    n = r"(?:[0-9]+|[一二三四五六七八九十]+)"
    sep = r"\s*(?:、|,(?:\s*and\b)?|以及|和|与|及|&|\band\b)\s*"
    cn = rf"第\s*{n}(?:\s*列)?(?:{sep}(?:第\s*)?{n}(?:\s*列)?)*"
    en = rf"(?<![a-z0-9_])columns?\s+{n}(?:{sep}(?:columns?\s+)?{n})*"
    selections = []
    for m in re.finditer(cn + "|" + en, syntax):
        if m[0].startswith("第") and not m[0].rstrip().endswith("列"):
            # A rank for a figure/page need not refer to a column.
            if not re.match(r"[^,;。项幅页张次]{0,16}列", syntax[m.end():]):
                continue
            raise ExplicitLensWindowError("请用完整列号列表指定光谱，例如第2列和第4列；不默认截取其中一列。")
        before, after = syntax[:m.start()].rstrip(), syntax[m.end():].lstrip()
        if re.match(r"(?:和|与|及|以及|、|,|and)\s*(?:第\s*[^ ,;。]{1,8}\s*列|columns?\b|[0-9]\s*列)", after):
            raise ExplicitLensWindowError("不能部分读取列列表；请明确每条曲线的来源列号。")
        if (re.search(r"(?:排除|除去|除了?|不(?:包含|包括|画|用|选)|except|exclude|not)\s*$", before)
                or re.match(r"(?:以外|之外|除外|不(?:用|画|选)|(?:为|作(?:为)?|做)(?:参考|参比)|as (?:the )?reference|(?:[-–—~至到]|to\b|through\b)\s*(?:第|列|columns?\s+|[0-9]))", after)):
            raise ExplicitLensWindowError("参考谱、排除项和范围不等于要绘制的列列表；请分别明确系列和参考。")
        if selections:
            raise ExplicitLensWindowError("出现多个分离的列选择；请用一个有序列表明确所有要绘制的 Y 列。")
        for token in re.findall(n, m[0]):
            value = (int(token) if token.isdecimal() and len(token) <= 3 else
                     digits.index(token)+1 if len(token)==1 and token in digits else 0)
            if value < 2 or value > len(headers):
                raise ExplicitLensWindowError(f"所选 Y 列 {token} 无效，{filename} 只有 {len(headers)} 列，第1列为 X。")
            if value-1 in selections:
                raise ExplicitLensWindowError("所选 Y 列重复；请按图例顺序只指定一次。")
            selections.append(value-1)
    if not selections and re.search(r"第\s*[0-9一二三四五六七八九十][^,;。]{0,12}列|\bcolumns?\s+[0-9]", syntax):
        raise ExplicitLensWindowError("未能完整绑定列列表；请明确要绘制的 Y 列。")
    return [0, *selections] if selections else None


def _lens_handoff(text):
    """Bind positive deliverables, not incidental slide/reference mentions."""
    syntax = unquoted_text(unicodedata.normalize("NFKC", text)).casefold()
    group = r"(?:原生(?:曲线)?分组|原生曲线组|曲线(?:原生)?(?:分组|成组)|(?:组内批量|整组|按组批量)(?:换|调|改)色|\bnative plot group|\bgrouped (?:curves|plots)|\bgroup (?:the )?(?:curves|plots))"
    deck = r"(?<![a-z0-9_])(?:pptx?|powerpoint)(?![a-z0-9_])"
    create = r"(?:嵌入|插入|插到|放入|放到|粘贴到|贴到|导出|输出|生成|交付|保存为|做成|embed(?:ded)?|paste|insert|export|deliver|output|save)"
    target = rf"{create}\s*(?:(?:到|为|成|一份|一个|新的?|新建的?|可编辑的?)\s*|(?:the|a|an|in|into|to|as|new|editable)\s+)*{deck}"
    in_deck = rf"{deck}\s*(?:中|内|里)(?:的|保留|需|要|仍能|能|可|可以)?\s*(?:双击|回到\s*origin|(?:origin\s*)?ole)"
    group_needed = ole_needed = False
    for clause in re.split(r"[,;。.!?\n]", syntax):
        # Text describing an already-made example is not a destination or a
        # request to alter it. Check only explicit drawing/transfer operations.
        group_scope = re.sub(r"(?:参照|参考|沿用|借鉴|来自|以|from)\s*[^,;。]{0,48}?(?:为参考|的(?:配色|布局|样式)|为例)", "", clause)
        negative = r"(?:不要|无需|不需要|不用|不做|不生成|不输出|不嵌入|不插入|without|no|do not|don't)\s*"
        group_needed |= bool(re.search(group,re.sub(negative + group,"",group_scope)))
        scoped = re.sub(negative + rf"(?:{target}|{deck})","",clause)
        # A source like "参考 PPT 中的 OLE" is not a new document.
        ole_needed |= bool(re.search(target,scoped) or
                           re.search(in_deck,scoped) and not re.search(r"参考|参照|已有|原稿|来源|reference|existing",scoped))
    if not (group_needed or ole_needed):
        return {}
    steps = ["origin_lens: build/reopen the independent native two-layer OPJU on Windows"]
    review = ["verify source rows, both plot bindings, linked legend and native sample/detail movement"]
    if group_needed:
        steps.append("native two-layer curve grouping and coupled styles require host review; do not substitute fixed colors")
        review.append("edit the group palette, inspect both layers, save and reopen")
    if ole_needed:
        steps.append("origin_figures.build: bind the saved project and its returned graph name as an existing OPJU panel")
        review.append("open the embedded Origin Graph Object in PowerPoint, edit worksheet/plot, update and reopen the deck")
    names="、".join(x for x,b in (("原生曲线组",group_needed),("嵌入 PPT 的 Origin OLE",ole_needed)) if b)
    return {"source_role_issue":f"此放大入口仅生成独立 OPJU，不能直接交付{names}。原请求与已绑定参数保留供 Windows 分步交接，未生成图或启动宿主。",
            "origin_lens_handoff":{"status":"planned_not_executed","native_group":group_needed,"embedded_origin_ole":ole_needed,
                                  "steps":steps,"acceptance":review}}


def _lens_raw_plan(request: str, paths: list[Path]) -> dict[str, Any]:
    if len(paths) > 2:
        raise ValueError("origin_lens 原始数据直读最多接受样品 CSV 和一份参考谱 CSV（sources=[样品, 参考]）")
    path = paths[0]
    table = _read_raw_table(path, keep_x_tokens=True)
    xs = table["columns"][0]
    low, high = min(xs), max(xs)
    text = unicodedata.normalize("NFKC", str(request or ""))
    compact = re.sub(r"\s+", "", text).casefold()

    columns = _lens_columns(text, table["header"], path.name)

    reference = None
    if len(paths) == 2:
        _read_raw_table(paths[1])
        reference = str(paths[1])

    technique_match = re.search(r"xanes|exafs|xps|xrd|raman|ftir|uv-?vis|epr|nmr", text, re.I)
    technique = technique_match.group(0).upper() if technique_match else None
    if technique is None and re.search(r"吸收谱|吸收边|近边", text):
        technique = "XANES"

    if technique in ("XANES", "XPS", None):
        from spectral_inputs import energy_coordinate, energy_scale

        if energy_scale(table["header"][0]) == 1000:
            xs = [energy_coordinate(v, 3) for v in table["x_tokens"]]
        low, high = min(xs), max(xs)

    focus = "near_edge" if _XANES_REGION.search(text) else "local_region"
    question = None
    if re.search(r"位移|shift|edge position", compact):
        question = "edge_shift"
    elif re.search(r"白线|white[-_ ]?line", compact):
        question = "white_line"
    elif re.search(r"差异|差别|对比|reference|foil|参考谱|标准样|difference", compact):
        question = "difference"
    elif re.search(r"特征峰|次峰|feature", compact):
        question = "feature"
    elif focus == "near_edge":
        question = "overall"
    # "差异/突出样品差异" with a single multi-column CSV: the difference region
    # is computed between the samples in the file (optionally naming a column as
    # the reference, e.g. "以 Ag foil 为参考/基准"); only a one-sample CSV needs
    # a separate reference file.
    difference_names = None
    if question == "difference" and reference is None and len(table["columns"]) <= 2:
        raise ValueError(
            "“差异/对比”放大需要多样品或参考谱：请在同一个 CSV 中提供多列样品曲线，"
            "或把参考 CSV 作为第二个 source 一起传入（sources=[样品.csv, 参考.csv]）"
        )
    # Match the declared reference, not the first column name appearing anywhere.
    named = re.search(r"(?:以|用|将|把)\s*([^，,。；;]{1,80}?)\s*(?:作为|为|作)\s*(?:参考|基准)"
                      r"|(?:reference(?:\s+column)?\s*[:=]\s*)([^,;，；。]+)"
                      r"|(?:using|use)\s+([^,;，；。]+?)\s+as\s+(?:the\s+)?reference", text, re.I)
    if named:
        name = next(part for part in named.groups() if part is not None).strip(" \"'“”")
        # In unpunctuated prose an earlier 把/用 may precede the actual 以 X 为参考 clause.
        name = re.split(r"以|用|将|把", name)[-1].strip(" \"'“”")
        headers = (_read_raw_table(paths[1]) if reference else table)["header"]
        def norm(t):
            return re.sub(r"\s+", "", unicodedata.normalize("NFKC", t)).casefold()

        hits = [i for i in range(1, len(headers)) if norm(headers[i]) == norm(name)]
        if len(hits) != 1:
            raise ValueError(f"参考列 {name!r} 不存在或不唯一；请使用表中精确列名")
        if reference and (len(headers) != 2 or hits != [1]):
            raise ValueError("单独参考文件需只包含一列能量和一列指定参考谱")
        if not reference:
            difference_names = {"reference_column": hits[0], "reference_name": headers[hits[0]]}

    region = None
    span = _energy_span(text)
    if span:
        lo_sel, hi_sel = max(span[0], low), min(span[1], high)
        if not hi_sel > lo_sel:
            raise ValueError(f"请求的能量范围 {span[0]:g}–{span[1]:g} eV 不在数据范围 {low:g}–{high:g} eV 内")
        y_columns = [table["columns"][i] for i in columns[1:]] if columns else table["columns"][1:]
        region = _sampled_lens_region(xs, y_columns, lo_sel, hi_sel)
        question = None  # the explicit energy window supersedes automatic region choice
    if region is None:
        technique = technique or "XANES"
        if technique != "XANES":
            raise ValueError(
                f"自动推荐放大区域目前只支持 XANES；{technique} 请求未给出能量范围，"
                "请写明如“25510 至 25520 eV”或说明是 XANES 近边"
            )
    else:
        technique = technique or "XANES"

    diameter = 28.0
    match = re.search(
        r"(?:直径|diameter|放大窗(?:直径)?)\s*(?:为|是|=|:|：)?\s*(\d+(?:\.\d+)?)\s*%?", text, re.I
    )
    if match:
        diameter = float(match.group(1))
        if not 5.0 <= diameter <= 60.0:
            raise ValueError("放大窗直径需在 5–60（页面百分比）之间")
    return {
        "route": "origin_lens",
        "raw": str(path),
        "technique": technique,
        "question": question,
        "reference": reference,
        "columns": list(columns) if columns else None,
        "region": region,
        "diameter": diameter,
        "margin": 2.0,
        "page_ratio": 0.75,
        "prefer": None,
        **({"reference_column": difference_names["reference_column"],
            "reference_name": difference_names["reference_name"]} if difference_names else {}),
    }


def raw_spectra_plan(request: str, sources, route: str) -> dict[str, Any] | None:
    """Route arguments planned directly from raw data + request text.

    Returns ``None`` when the first source is not a raw table (JSON spec,
    OPJU project, PPTX ...), so the existing explicit-spec and OPJU+JSON paths
    stay unchanged.  For a raw table the returned mapping is merged into the
    execution arguments (``raw``.. plus parsed phases/substrate/radiation or
    technique/question/region).  Unusable data or an under-specified request
    raises ``ValueError`` with the concrete missing item.
    """
    paths = [Path(path) for path in (sources or [])]
    if not paths or route not in {"origin_lens", "origin_spectra"}:
        return None
    handoff = _lens_handoff(str(request or "")) if route=="origin_lens" else {}
    if route == "origin_lens":
        # A deck/image is neither a numerical reference spectrum nor a lens
        # JSON/OPJU. Preserve it for visual review without ever decoding it as
        # a table or fabricating a native project from it (either source order).
        visual = [p for p in paths if p.suffix.lower() in {".pptx",".pdf",".svg",".png",".jpg",".jpeg",".tif",".tiff"}]
        if visual:
            numeric = [str(p) for p in paths if p.suffix.lower() in _RAW_TABLE_SUFFIXES]
            return {**handoff, "lens_input_roles":{"visual_references":[str(p) for p in visual], "numerical_tables":numeric},
                    "source_role_issue":"附带 PPT 或图像不是数值参考谱，也不是原生放大工程。已分别保留附件角色，先核对视觉参考；不将其作为数据或独立 OPJU 执行。"
                                         + (" "+handoff["source_role_issue"] if handoff else "")}
    if paths[0].suffix.lower() not in _RAW_TABLE_SUFFIXES or (route=="origin_lens" and
            any(p.suffix.lower()==".opju" for p in paths)):
        return handoff or None  # No raw-table reinterpretation of a saved-project lens request.
    if route == "origin_spectra":
        return _xrd_raw_plan(str(request or ""), paths)
    return {**_lens_raw_plan(str(request or ""), paths), **handoff}


def pdf_type_parameters(text):
    """Bind only a user-supplied, strict lower-type review of a final PDF at its own size."""
    if (not re.search(r'PDF',text,re.I) or not re.search(r'文字|字号|字体|字形|文本|font|text',text,re.I)
            or not re.search(r'(?:低于|小于|不超过|至少|below|under)\s*[-+]?\d|\d+(?:\.\d+)?\s*(?:pt|px|磅|点)\s*以下',text,re.I)):
        return None
    pattern=(r'\s*(?:请)?(?:检查|核查|核对|审查)\s*(?:这份|该)?\s*(?:最终|投稿|出版)?\s*(?:figure|图版)?\s*PDF'
             r'\s*[，,]?\s*(?:列出|查找|找出)\s*(?:所有)?(?:字号)?(?:低于|小于)\s*(\d{1,3}(?:\.\d{1,4})?)\s*pt'
             r'\s*的(?:可提取)?(?:文字|文本|字形)(?:\s*[，,]\s*不修改(?:原)?文件)?[。.]?\s*')
    m=re.fullmatch(pattern,text,re.I)
    if not m or float(m[1])<=0:
        return {'issue':'Use one explicit positive threshold in pt for all extractable text in the supplied PDF at its actual page size; no subset, second condition or editing is inferred'}
    return {'min_pt':float(m[1]),'relation':'strictly_below','pages':'all'}


def pdf_image_threshold_request(text):
    return (re.search(r'PDF', text, re.I)
            and re.search(r'检查|核查|核对|审查|列出|找出|查找|标出|\b(?:check|review|inspect)\b', text, re.I)
            and re.search(r'分辨率|像素密度|ppi|dpi', text, re.I)
            and re.search(r'低于|小于|以下|不足|不超过|至少|[<≤>≥]|below|under|\d\s*(?:ppi|dpi)', text, re.I))


def pdf_source_threshold(text):
    """Return the one author-specified whole-PDF measurement, or an explicit scope issue."""
    size = pdf_type_parameters(text)
    if size:
        return {"pdf_type_review": size}
    if not pdf_image_threshold_request(text):
        return {}
    # Consume the whole instruction. Do not drop a page, named object, edit or second limit.
    img = r'(?:栅格图像|光栅图像|位图|图片|图像)'
    number = r'(\d+(?:\.\d+)?)\s*ppi'
    limit = r'(?:有效分辨率|有效像素密度)?(?:低于|小于)\s*' + number
    head = (r'\s*(?:请)?(?:只读)?(?:检查|核查|核对|审查)\s*(?:这份|该|所附)?\s*'
            r'(?:最终|投稿|出版)?\s*(?:Figure|图版)?\s*PDF\s*')
    end = r'(?:\s*[，,]\s*不修改(?:原)?文件)?[。.]?\s*'
    for pattern in (head + r'[，,]?\s*(?:列出|找出|查找|标出)\s*(?:所有)?' + limit + r'\s*的' + img + end,
                    head + r'(?:里|中)哪些' + img + r'的' + limit + end,
                    r'\s*(?:check|review|inspect) (?:this |the )?(?:final )?(?:figure )?PDF for '
                    r'(?:raster )?images (?:below|under) ' + number + r'\.?\s*'):
        m = re.fullmatch(pattern, text, re.I)
        if m:
            break
    if not m or not (0 < float(m[1]) < math.inf):
        return {"pdf_image_review": {"issue": "请明确一个正数 ppi 下限，只核查这份 PDF 所有页的位图放置。不推断第二个条件、局部图像、DPI 或编辑操作。"}}
    return {"pdf_image_review": {"min_ppi": float(m[1]), "relation": "strictly_below", "pages": "all"}}


def figure_print_parameters(text: str) -> dict[str, Any]:
    """Print/export options stated in a figure_print request.

    Only explicit values are returned: width in mm ("180 mm 宽", "宽 180 mm",
    "18 cm"), dpi ("600 dpi"), formats ("PDF 和 600 dpi PNG" -> pdf, png)
    and selected slides ("第 2 页" -> [2]).  Unstated options are omitted so
    the caller keeps figure_print's own defaults.
    """
    source = unicodedata.normalize("NFKC", str(text or "")).casefold()
    options: dict[str, Any] = {}
    length = r"(\d+(?:\.\d+)?)\s*(mm|毫米|cm|厘米)"
    widths = (list(re.finditer(r"(?:宽度?|width)\s*(?:为|是|=|:)?\s*" + length, source))
              + list(re.finditer(length + r"\s*(?:宽|wide)", source)))
    if not widths:
        # Do not treat an unrelated physical length (e.g. a margin) as a width.
        # Keep the documented shorthand "按 18 cm 导出".
        widths = list(re.finditer(r"(?:按|at)\s*" + length + r"(?=\s*(?:导出|输出|export))", source))
    if widths:
        values = {round(float(m[1]) * (10 if m[2] in ("cm", "厘米") else 1), 6) for m in widths}
        if len(values) != 1:
            raise ValueError("Ambiguous physical print width; specify one width in mm")
        options["width_mm"] = values.pop()
    dpi = re.search(r"(\d+)\s*dpi", source)
    if dpi:
        options["dpi"] = int(dpi.group(1))
    formats, excluded = [], set()
    for clause in re.split(r"[,。;.!]", source):
        negative = False
        for token in re.finditer(r"不要|不需要|不导出|不输出|无需|不含|排除|而不是|禁止|别导出|"
                                 r"\b(?:except|without|not)\b|仅导出|只导出|改为|而只|"
                                 r"(?<![a-z])(?:pdf|png|tiff?)(?![a-z])|位图", clause):
            term = token[0]
            if term in {"仅导出", "只导出", "改为", "而只"}:
                negative = False
            elif term in {"pdf", "png", "tif", "tiff", "位图"}:
                fmt = {"tiff": "tif", "位图": "png"}.get(term, term)
                if negative:
                    excluded.add(fmt)
                elif fmt not in formats:
                    formats.append(fmt)
            else:
                negative = True
    if formats or excluded:
        options["formats"] = [fmt for fmt in formats if fmt not in excluded]
        if not options["formats"]:
            raise ValueError("No unambiguous requested output format; specify PDF, PNG or TIFF")
    # Normalize both "第 2 至第 4 页" and "第 2 页到第 4 页" without dropping interiors.
    scope = re.sub(r"(第\s*\d+)\s*页?\s*([-–—~～至到])\s*第\s*(?=\d+\s*页)", r"\1\2", source)
    if re.search(r"奇数页|偶数页|最后一页|末页|首页|(?:除了?|排除|不要|不输出|不导出|跳过)\s*(?:第|slides?)?\s*\d+", scope):
        raise ValueError("Unsupported slide exclusion/relative scope; explicitly list the pages to export")
    slides = []
    numbers = r"\d+(?:\s*(?:[-–—~～至到、,和与]|and|to)\s*\d+)*"
    groups = list(re.finditer(r"第\s*(" + numbers + r")\s*页", scope))
    groups.extend(re.finditer(r"\bslides?\s+(" + numbers + r")", scope))
    for m in groups:
        tokens = re.split(r"\s*([-–—~～至到、,和与]|and|to)\s*", m[1])
        start = int(tokens[0])
        selected = [start]
        for k in range(1, len(tokens), 2):
            end = int(tokens[k + 1])
            if tokens[k] in {"-", "–", "—", "~", "～", "至", "到", "to"}:
                if not start <= end <= start + 4095:
                    raise ValueError("Invalid or excessive selected slide range")
                selected.extend(range(start + 1, end + 1))
            else:
                selected.append(end)
            start = end
        if not all(n > 0 for n in selected):
            raise ValueError("Slide numbers start at one")
        slides.extend(n for n in selected if n not in slides)
    residual = scope
    for m in sorted(groups, key=lambda item: item.start(), reverse=True):
        residual = residual[:m.start()] + " " + residual[m.end():]
    if slides:
        options["slides"] = slides
    if re.search(r"第[^,。;]{1,16}页|第\s*\d+|\d+\s*页|\bslides?\s+\d+", residual):
        raise ValueError("Cannot resolve selected slides; specify for example 第 2–3 页")
    return options


_TEMPLATE_DECKS = (".pptx", ".potx")


def _read_only_intent(text: str) -> bool:
    """A review-only request or a direct prohibition overrides edit keywords."""
    return bool(re.search(r"只(?:需|要)?(?:做)?(?:检查|核对|看|读|审阅|比较|盘点)|只读|仅(?:检查|核对|审查|审阅)|"
                          r"(?:不要|不用|不得|别|无需|禁止|不做|不)\s*(?:再|做)?\s*(?:修改|改动|套用|应用|写入|重排|调整|改写|统一)|"
                          r"\bread[- ]only\b|\bdo not (?:modify|apply|write)\b", text, re.I))


def microscopy_inspect_only(text: str) -> bool:
    return _read_only_intent(text) or bool(re.search(r"盘点|清点|列出|inspect|inventory", text, re.I))


def template_style_inputs(request: str, paths) -> dict[str, Any]:
    """Bind template_profile inputs to roles by the frozen sources' suffixes.

    * ``[template.pptx, roles.json]`` -> learn (new profile JSON)
    * ``[profile.json, target.pptx(, overrides.json)]`` -> apply or check (JSON report)
    * ``[template.pptx, roles.json, target.pptx]`` -> learn-apply (new PPTX, profile in the report)
    * ``[lab.potx, source.pptx]`` -> reuse-master (new PPTX, PowerPoint host)
    """
    files = [Path(path) for path in paths]
    suffixes = [path.suffix.lower() for path in files]
    text = unicodedata.normalize("NFKC", str(request or "")).casefold()
    compact = re.sub(r"\s+", "", text)
    only_check = _read_only_intent(compact)
    if only_check and suffixes[:2] != [".json", ".pptx"]:
        raise ValueError("Read-only template compatibility needs profile.json and a target PPTX; nothing was changed")
    if len(files) == 2 and set(suffixes) == {".potx", ".pptx"}:
        return {"mode": "reuse-master",
                "template": str(files[suffixes.index(".potx")]),
                "target": str(files[suffixes.index(".pptx")])}
    if len(files) == 3 and suffixes[0] in _TEMPLATE_DECKS and suffixes[1] == ".json" and suffixes[2] == ".pptx":
        return {"mode": "learn-apply", "source": str(files[0]),
                "rules": str(files[1]), "target": str(files[2])}
    if len(files) == 2 and suffixes[0] in _TEMPLATE_DECKS and suffixes[1] == ".json":
        apply_to_target = re.search(r"套用|应用|apply|目标|target|styled|另一个|再套", compact)
        plan = {"mode": "learn-apply" if apply_to_target else "learn",
                "source": str(files[0]), "rules": str(files[1])}
        return plan
    if len(files) == 1 and suffixes[0] in _TEMPLATE_DECKS:
        # A template alone can only learn; the roles JSON is still missing.
        return {"mode": "learn", "source": str(files[0])}
    if len(files) == 1 and suffixes[0] == ".json":
        # A profile alone can only be applied or checked against a target.
        return {"mode": "apply", "profile": str(files[0])}
    if len(files) in (2, 3) and suffixes[0] == ".json" and suffixes[1] == ".pptx":
        check_only = only_check or bool(re.search(r"检查|核对|比较|兼容|校验|对比|是否|check|compare", text)) and not bool(
            re.search(r"套用|应用|写入|改成|改为|修改|apply", text))
        plan = {"mode": "check" if check_only else "apply", "source": str(files[0]),
                "profile": str(files[0]), "target": str(files[1])}
        if len(files) == 3:
            if suffixes[2] != ".json":
                raise ValueError("template_style overrides must be a JSON role map")
            plan["overrides"] = str(files[2])
        return plan
    raise ValueError(
        "template_style sources must be [template.pptx, roles.json], [template.pptx, roles.json, target.pptx], "
        "[profile.json, target.pptx(, overrides.json)] or [lab.potx, source.pptx]")


def origin_decks_parameters(text: str) -> dict[str, Any]:
    """Review (read back differences) or restyle (rewrite embedded panels)."""
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or "")).casefold())
    review = re.search(r"审查|审阅|评审|评估|核对|读回|差异|对比|盘点|清点|检查|review", compact)
    restyle = re.search(r"改成|改为|改到|套用|应用|统一成|统一为|重排|重设|重新排|修改|调整|统一|restyle", compact)
    phrased_as_check = re.search(r"(?:是否|有无|检查|核对).{0,8}统一(?:[，,。；;?？]|$)", compact)
    return {"mode": "review" if _read_only_intent(compact) or (review and (not restyle or phrased_as_check)) else "restyle"}


def origin_batch_parameters(text: str) -> dict[str, Any]:
    """Export width, dpi and formats stated for per-panel Origin exports."""
    stated = figure_print_parameters(text)
    return {key: stated[key] for key in ("formats", "width_mm", "dpi") if key in stated}


def paper_visual_parameters(text: str) -> dict[str, Any]:
    """Native geometry probes open PowerPoint/Origin only when explicitly asked."""
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or "")).casefold())
    native = re.search(r"原生测量|原生几何|文本框几何|文本框是否溢出|溢出|重叠|native|实机|渲染后|powerpoint里|幻灯片里", compact)
    return {"native": bool(native)}


def task_parameters(route: str, request: str) -> dict[str, Any]:
    """Deterministic arguments and protection scope extracted from one request."""
    text = str(request or "")
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    parameters: dict[str, Any] = {}
    documents = request_documents(text)
    targets = figure_targets(text)
    protected = protected_scope(text)
    if documents:
        parameters["documents"] = documents
    if targets:
        parameters["targets"] = targets
    if protected:
        parameters["protected_scope"] = protected
        if any(row["rule"] == "unchanged" and row["applies_to"] == "unspecified_locations"
               for row in protected):
            parameters["preserve_unspecified"] = True
    if route == "origin_spectra" and _XRD_TERMS.search(text):
        parameters["xrd"] = _xrd_parameters(text)
        # Sample phases / composition / substrate / radiation stated in the
        # request text; the same parse feeds raw-scan execution.
        stated = _xrd_request_spec(text)
        for key in ("phases", "composition", "substrate", "radiation", "tolerance", "zero_shift"):
            if stated.get(key):
                parameters["xrd"][key] = stated[key]
        parameters["xrd"].update(_xrd_pipeline_parameters(text))
    if route == "origin_lens":
        parameters["magnification"] = _magnification_parameters(text)
        pipeline = _magnification_pipeline(text)
        if pipeline:
            parameters["magnification"]["pipeline"] = pipeline
    if route == "figure_print":
        stated = figure_print_parameters(text)
        if stated:
            parameters["print"] = stated
    if route in {"paper_visual_consistency"}:
        entities = sample_entities(text)
        if entities:
            parameters["entities"] = entities
        if re.search(r"全文|整篇|整篇论文|论文|全文图稿", compact):
            parameters["scope"] = "full_manuscript"
        if re.search(r"颜色|配色|色彩|统一", compact):
            parameters["operations"] = ["unify_entity_colors"]
            parameters["palette"] = "semantic_palette"
    if route == "paper_linked_revision" and ("targets" in parameters or documents):
        operations = []
        if re.search(r"换成|替换|换掉|换图|更换|replace|swap", compact, re.I):
            operations.append("replace_panel_source")
        if any(role in documents for role in ("main", "si", "talk")):
            operations.append("update_linked_locations")
        if operations:
            parameters["operations"] = operations
    if route in {"manuscript_format", "manuscript_lint", "manuscript_semantics",
                 "journal_guidelines", "paper_linked_revision"} and _JOURNAL_LOOKUP_HINT.search(text):
        journal = journal_scope(text, documents)
        if journal:
            parameters["journal"] = journal
            operations = _journal_operations(text)
            if route == "manuscript_lint" and "lint_manuscript" not in operations:
                operations.append("lint_manuscript")
            if route == "manuscript_format" and "apply_journal_styles" not in operations:
                operations.insert(0, "apply_journal_styles")
            if operations:
                parameters["operations"] = operations
    return parameters


def assess_route(result: dict[str, Any], request: str) -> dict[str, Any]:
    """Describing a source or edit is not evidence that its inputs are bound."""
    route = str(result.get("route") or "scientific_ppt_illustration")
    spec = ROUTE_SUPPORT.get(route, ROUTE_SUPPORT["scientific_ppt_illustration"])
    missing = list(spec["missing_defaults"])
    required = list(spec["required_inputs"])
    if inline_inputs(route, request):
        required = missing = ["new PPTX path"]
    domains = _domains(request)
    suggestions = result.get("suggestions") or []
    status = str(spec.get("implementation_status", "unknown"))
    parameters = task_parameters(route, request)
    if route in {"manuscript_format", "manuscript_lint"}:
        from journal_library import lint_profile
        from manuscript_spec import journal_profile

        profile = lint_profile(request) if route == "manuscript_lint" else journal_profile(request)
        if not profile:
            # A request naming both main text and SI is ambiguous for the
            # single-part profile lookup; resolve the journal scope instead.
            profile = (parameters.get("journal") or {}).get("profile")
        if profile:
            details = (profile.get("provenance", {}) if isinstance(profile, dict) else {}) or parameters.get("journal", {})
            journal = "JACS" if details.get("id") == "jacsat" else details.get("journal") or details.get("name")
            label = " ".join(filter(None, (journal, details.get("article_type"))))
            purpose = "resolved journal checks" if route == "manuscript_lint" else "authorized journal typography"
            required = ["DOCX", f"{label}: {purpose}" if label else purpose]
            missing = ["DOCX"]
            if route == "manuscript_format":
                if ({"main", "si"} <= set(parameters.get("documents", ()))
                        and "lint_manuscript" in parameters.get("operations", ())):
                    required.extend(["main DOCX first, SI DOCX second", "new output directory for both candidates and joint report"])
                    missing = ["main DOCX", "SI DOCX", "new output directory"]
                else:
                    required.append("new DOCX path")
                    missing.append("new DOCX path")
    if "linked_styles" in result.get("matched_triggers", []):
        required.extend(["word_styles per DOCX", "semantic_palette and target bindings",
                         "origin_palette for Origin curves"])
    if route == "figure_source_inspection":
        task = (result.get("matched_triggers") or ["unspecified_position"])[0]
        if task == "pptx_object_inventory":
            from pptx_object_inventory import intent as inventory_intent
            selection=inventory_intent(request)
            if selection and selection["slide"] is not None:
                parameters["requested_slide"]=selection["slide"]
            required = ["One original PPTX; read-only package inventory, no output path, calibration or host"]
            missing = ["original PPTX"]
        else:
            required.append({
                "data_window": "按数值和单位定位原始数据区间，核对所有系列、取样圈和放大窗的实际范围。平移标记不能改变放大数据。",
                "unspecified_position": "结合前文或截图确认移动对象、固定对象和方向，不凭图号或元素名猜测目标。",
                "inset": "分别定位取样圈、放大窗和引线，检查是否由辅助层 XY 曲线绘制。确认改取样范围还是移动窗口，近边可能指吸收边。",
                "peak_labels": "核对参考谱图层、峰位、晶面对应和坐标范围，仅标指定峰。",
                "plot_fill": "区分曲线填充、分区背景与线条，核对目标系列。",
                "plot_style": "区分谱线、分峰填充、标注与 PPT 字体，按参照图逐项映射。",
            }.get(task, "核对所选图层与对象。"))
        if any(s["route"] == "paper_linked_revision" for s in suggestions):
            required.append("先验收源图，再按明确范围同步 Word 或 SI。")
    composition = len(domains) > 1 or len(suggestions) > 1
    if not composition and parameters:
        # A task that carries its own protected scope or binds several sample
        # entities to one palette operation is a compound task even when the
        # wording names only one host domain.
        bound = (len(parameters.get("entities") or ()) > 1
                 or (parameters.get("scope") == "full_manuscript" and bool(parameters.get("palette")))
                 or len(parameters.get("targets") or ()) > 0
                 or bool(parameters.get("protected_scope")))
        composition = bound or composition
    support = {
        "route": route,
        "advisory": True,
        "implementation_status": status,
        "composition_required": composition,
        "detected_domains": domains,
        "required_inputs": required,
        "missing_inputs": missing,
        "produces": list(spec["produces"]),
        "host_boundary": spec["host_boundary"],
        "execution_boundary": spec["execution"],
        "evidence_level": spec["evidence_level"],
        "completion_claim": "route_selected_only",
        "next_steps": [
            "freeze source files and selectors before execution",
            "pass declared artifacts and parameters to the next workflow node",
            "record per-file status and review before delivery",
        ],
    }
    result = dict(result)
    result.setdefault("route", route)
    if parameters:
        result["parameters"] = parameters
    result["support"] = support
    return result


def xrd_peak_figure_intent(request):
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", request)).casefold()
    s = re.sub(r"(?:不启动|不使用|不用|无需|不打开)origin(?:pro)?", "", s)
    return ("xrd" in s and not re.search(r"origin|opju|只读|只查|只看", s)
            and re.search(r"可编辑(?:的)?(?:pptx?|powerpoint)|原生(?:的)?(?:pptx?|powerpoint)|(?:pptx?|powerpoint)原生", s)
            and re.search(r"晶面|hkl", s))


_COMMERCIAL_XRD_CARD = re.compile(r"icdd|jcpds|pdf\s*[-#号]?\s*\d+[-–]\d+|pdf\s*(?:标准)?卡|商业(?:参考|标准)?卡", re.I)


def explicit_xrd_card_request(request):
    text = unicodedata.normalize("NFKC", request)
    return bool(re.search(r"候选(?:物相|相)\s*(?:为|是|[:=])|(?:内置|预存)(?:的)?(?:参考卡片?|计算参考谱)|(?<![A-Za-z])COD[- #:]?\d+", text, re.I)
                or _COMMERCIAL_XRD_CARD.search(text))


_XRD_CARD_NAME = re.compile(r"(?:候选物相|候选相|样品|物相)\s*(?:是|为|[:=])\s*(.+)", re.I)
_XRD_CARD_ID = re.compile(r"(?:用|按|使用|采用|依据)?(?:内置|预存)?(?:参考卡片?|卡号)?\s*(COD-\d{7})", re.I)


def _declared_xrd_ids(text):
    """Only exact catalog IDs, names, formulae or aliases; no elemental lookup."""
    from xrd_library import select
    if _COMMERCIAL_XRD_CARD.search(text):
        raise ValueError("内置 COD 计算参考谱不是 ICDD/JCPDS 商业 PDF 卡；请提供有权使用的特定卡数据，不会按元素代搜。")
    ids = []
    for clause in re.split(r"[,，;；。]", text):
        q = _XRD_CARD_NAME.fullmatch(clause.strip()) or _XRD_CARD_ID.fullmatch(clause.strip())
        if not q:
            continue
        if ids:
            raise ValueError("请用一处声明列出全部候选，勿将候选物相与样品认定或组成混用。")
        for name in re.split(r"[、和与及]", q[1]):
            rows, unknown = select({"phases":[name.strip()]})
            if unknown or not rows:
                raise ValueError(f"未知候选物相 {name.strip()!r}；不会改按元素或近似相搜索。")
            ids.extend(row["id"] for row in rows)
    return list(dict.fromkeys(ids))


def xrd_peak_figure_parameters(request, *, native=False):
    """Build a bounded portable chart only when all requested work is bound."""
    text = unicodedata.normalize("NFKC", request).strip()
    guidance = ("例如：从 XRD 数据自动寻峰，标注晶面，做成可编辑 PPT，候选物相为 Fe，使用 Cu Kα 双线。"
                "只按已知辐射筛选候选，不拟合、定量或构建 Origin 工程。")
    if native:
        guidance = "例如：读取原始 XRD 数据，用内置参考卡片标注候选晶面，候选物相为 Si，使用 Cu Kα 双线，生成 Origin 工程。"
    clauses = [v.strip() for v in re.split(r"[,，;；。]", text) if v.strip()]
    try:
        phases = _declared_xrd_ids(text)
    except ValueError as error:
        return {"missing":str(error)}
    rad = None
    if native and re.search(r"pptx?|powerpoint", text, re.I):
        return {"missing":"此 XRD 原生工程入口只生成 OPJU，不能把它当作已嵌入可编辑 Origin 对象的 PPT。请单独导出或选择原生 PPT XY 图表。"}
    for clause in clauses:
        if _XRD_CARD_NAME.fullmatch(clause) or _XRD_CARD_ID.fullmatch(clause):
            continue
        rad_part = re.sub(r"^(?:使用|采用|用|辐射为|辐射[:=])\s*", "", clause, flags=re.I)
        if single:=re.fullmatch(r"(.+?)\s*单线",rad_part):
            component=_RADIATION.fullmatch(single[1].strip())
            if component and component[2] in ("1","2"):rad_part=single[1].strip()
        if (_DOUBLET.fullmatch(rad_part) or _RADIATION.fullmatch(rad_part)
                or re.fullmatch(r"(?:λ|波长|wavelength)\s*[:=]?\s*[.0-9]+\s*(?:Å|埃|nm|angstroms?)", rad_part, re.I)):
            try:
                new = _radiation_key(rad_part)
            except ValueError as e:
                return {"missing": str(e)}
            if rad is not None and rad != new:
                return {"missing": "检测到冲突的辐射条件。"}
            rad = new
            continue
        rest = re.sub(r"\s+", "", clause.casefold())
        # The built-in cards are computed references, never commercial standards.
        rest = re.sub(r"(?:用|按|依据|根据|使用)?(?:内置|预存)(?:的)?(?:参考卡片|参考卡|计算参考谱)(?:中)?", "", rest)
        rest = rest.replace("候选晶面", "晶面")
        if native:
            # Origin/XRD is a different deliverable from the no-host PPT XY chart.
            rest = re.sub(r"(?:并)?(?:生成|建立|新建|绘制)(?:带晶面标注(?:和参考棒图)?的)?(?:可编辑)?(?:origin(?:pro)?(?:原生)?工程|opju)$", "", rest)
            rest = re.sub(r"(?:在|用)?origin(?:pro)?(?:中|里)?", "", rest)
            rest = rest.replace("读取", "").replace("核对候选峰位", "").replace("自动识别物相", "").replace("参考棒图","")
        # Bounded creation phrase: accepting a measured scan is not permission to change scan conditions.
        if not native and re.fullmatch(r"(?:请)?(?:用|从|把)(?:这份)?(?:原始)?xrd扫描(?:做|做成|生成)(?:一张)?(?:可编辑的?|原生的?)(?:pptx?|powerpoint)(?:曲线图|谱图)",rest):continue
        words = (r"不启动origin|不使用origin|不用origin|无需origin|不打开origin|"
                 r"自动寻峰|自动标注|原始数据|寻峰|作图|绘图|曲线|图表|谱图|"
                 r"可编辑|原生|powerpoint|pptx?|xrd|hkl|标注|晶面|从|请|帮我|把|用|这份|数据|"
                 r"并|做成|生成|绘制|画成|画出|制作|的|图")
        if re.sub(words, "", rest):
            return {"missing": "有未绑定的操作或参数，未写入图稿。" + guidance}
    if len(phases) > 12:
        return {"missing":"请将单次候选范围限定在 1–12 条已存参考记录。"}
    if not phases or rad is None:
        return {"missing": "需要明确的" + "和".join(x for x,absent in (("候选物相",not phases),("辐射条件",rad is None)) if absent) + "。" + guidance}
    return {"phases": list(dict.fromkeys(phases)), "radiation": rad}


def _normalized_crossings(text):
    """Bind an explicit all-crossings analysis without inventing a unit or normalization."""
    count = unit = None
    crossings = False
    for clause in filter(None, re.split(r"[,。;!?]+", text)):
        clause = clause.removeprefix("请")
        sample = re.fullmatch(r"(?:这|共有)?([一二两三四五六七八九1-9])条(?:已)?归一化的?xanes(?:光)?谱", clause)
        axis = re.fullmatch(r"(?:第一列|首列|横轴)(?:为|是)?(?:光子)?能量(?:单位)?(?:为|是|:|=)?(kev|ev)", clause)
        if sample and count is None:
            n = sample[1].replace("两", "二")
            count = int(n) if n.isdigit() else "一二三四五六七八九".index(n)+1
        elif axis and unit is None:
            unit = axis[1]
        elif not crossings and re.fullmatch(
                r"(?:按相邻点线性插值)?(?:列出|给出|计算|分析)(?:全部|所有)(?:0\.50*)?半高交点", clause):
            crossings = True
        elif not re.fullmatch(r"区分上下穿|区分上穿和下穿|有歧义要指出|注明歧义|不改原表|"
                              r"不启动(?:origin或office|origin|office)|简短说结果|在同目录另存json", clause):
            return None
    if count and unit and crossings:
        return {"question":"half_height", "energy_unit":unit, "sample_count":count}


def xanes_report_parameters(request):
    """Accept an analysis-only request; never satisfy extra edits with a report."""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", request).casefold())
    xdi = "xdi" in text or any(k in text for k in ("ln(i0/itrans)","mutrans","mufluor"))
    xdi_mode = None
    if xdi:
        # Match the whole channel clause: negation, competing modes, arbitrary
        # formulas and extra operations must never collapse to one projection.
        parts = re.split(r"[，,。.;；]+", text)
        for i,part in enumerate(parts):
            m = re.fullmatch(r"(?:使用|采用|按|用)?(?:透射(?:用|为|按)?)?(ln\(i0/itrans\))|(?:直接)?读取(mutrans|mufluor)列", part)
            if m:
                if xdi_mode is not None: return None
                xdi_mode = m[1] or m[2]
                parts[i] = ""
        text = ",".join(parts).replace("xdi","")
        if "半高" in text: return None  # A raw signal is not an edge-normalized trace.
    if "半高交点" in text:
        return _normalized_crossings(text)
    edge = bool(re.search(r"吸收边|边位|边能", text))
    white = "白线" in text
    if edge == white or "xanes" not in text or not re.search(r"分析|核对|检查|计算|报告|看看|算一下|在哪|是多少", text):
        return None
    if "半高边位" in text:
        # Keep compound edits and detector transformations out of this read-only job.
        units = re.findall(r"(?:第一列|首列|横轴)(?:为|是|:|=)?(?:能量)?(kev|ev)", text)
        rest = re.sub(r"(?:第一列|首列|横轴)(?:为|是|:|=)?(?:能量)?(?:kev|ev)", "", text)
        rest = re.sub(r"其余([一二两三四五六七八九1-9])列为样品谱", r"\1条谱", rest)
        counts = re.findall(r"([一二两三四五六七八九1-9])条", rest)
        rest = re.sub(r"[一二两三四五六七八九1-9]条", "", rest)
        words = (r"不用导数峰代替|不启动origin|不用powerpoint|不改源文件|核实半高定义|"
                 r"xanes(?:\.csv)?|只读|帮我|分析|计算|看看|核对|各自|半高边位|归一化谱|其余|为|样品|谱|的|里")
        if len(counts)>1 or len(units)>1 or re.sub(r"[,。.;:?？]+", "", re.sub(words,"",rest)):
            return None
        count = None
        if counts:
            n = counts[0].replace("两","二")
            count = int(n) if n.isdigit() else "一二三四五六七八九".index(n)+1
        return {"question":"half_height", "energy_unit":units[0] if units else None,
                "sample_count":count}
    # Only an explicitly declared column unit overrides the conventional
    # implicit eV of the lower-level API. A requested window is not a unit.
    units = re.findall(r"(?:第一列|首列|横轴|能量轴)(?:的?单位)?(?:为|是|:|=)?(kev|ev)", text)
    if len(units) > 1:
        return None
    text = re.sub(r"(?:第一列|首列|横轴|能量轴)(?:的?单位)?(?:为|是|:|=)?(?:kev|ev)", "", text)
    absorb = r"(?:第二列|纵轴)(?:为|是|:|=)(?:吸收信号|吸收系数|吸光度|μt|mu\*t)"
    stated_absorption = bool(re.search(absorb, text))
    text = re.sub(absorb, "", text)
    # Recommending a window is a report, unlike moving/creating an inset.
    text = re.sub(r"(?:和|及|并)?(?:推荐|建议)(?:局部)?放大(?:范围|区间|窗口)", "", text)
    words = r"不修改原始数据|不改原数据|只读|原始数据|分析报告|给我|帮我|这份|这个|这条|数据表|数据|谱图|光谱|吸收边|边位置|边能量|边位|边能|白线|半高宽|宽度|位置|在哪里|在哪儿|在哪|是多少|看看|算一下|报告|计算|核对|分析|检查|请|吗|只|仅|的|并|输出|给出|生成|xanes|不画图|不绘图|不(?:启动|打开|使用)origin"
    if re.sub(r"[，,。.;；:：?？]+", "", re.sub(words, "", text)):
        return None
    return {"energy_unit": units[0] if units else None, "declared_absorption": stated_absorption,
            "question": "white_line" if white else "edge_shift", **({"xdi_mode": xdi_mode or "not_selected"} if xdi else {})}


def _unresolved_origin_palette(text, token):
    """Refusal only: a clearly requested color-list edit may not fall back to an unrelated JSON.

    No graph, dataset, color list or action is bound by this broader check.
    Contextual color examples in ordinary axis/legend edits are not actions.
    """
    if not re.search(r"origin(?:pro)?|opju?", text, re.I):
        return False
    text = re.sub(r"\s+", "", text)
    group = r"(?:组(?:内|的)?(?:折线|曲线|谱线)|(?:折线|曲线|谱线)组|组(?:配色|色表)|按组|组内批量)"
    action = (r"(?:改(?:成|为|用)|换(?:成|为)|调(?:整)?(?:成|为)|设(?:置|定)?(?:成|为)|指定为|"
              r"(?:改|换|调)(?:配色|色表|颜色|色)|套用|应用|采用|使用)"
              r"(?:(?:按顺序|依次|以下|下列|新的|这套|颜色|配色|色表|顺序))*[:：]?")
    for m in re.finditer(rf"{token}(?:[,、/;和与→|]*{token})+", text, re.I):
        before = re.split(r"[;。!?！？]", text[:m.start()])[-1]
        after = re.split(r"[;。!?！？]", text[m.end():])[0]
        if not re.search(group, before + after):
            continue
        clause = re.split(r"[,，]", before)[-1]
        if re.search(r"(?:不要|无需|禁止|不必|不再|(?<!分)别|不)(?:再)?(?:改|换|设|调|用|套用)", clause):
            continue
        if re.search(action + "$", clause):
            return True
        palette = r"(?:颜色|配色|色表|线色)"
        # Less standard connecting words ("分别调成下面这几个色") must not
        # make the file authoritative again. This branch only requests review.
        operator = r"(?:更改|修改|改|换|替换|设置|设成|设为|调整|调成|套用|换用|请用|分别用|依次用)"
        if (re.search(palette + r".{0,8}" + operator + r".{0,16}$", clause)
                or re.search(operator + r".{0,8}" + palette + r".{0,8}$", clause)
                or re.search(group + r".{0,6}" + operator + r".{0,12}$", clause)):
            # An explicitly *existing* example in an independently requested
            # axis/legend edit is not permission to edit the group palette.
            if not re.search(r"(?:现有|原有|目前|当前|已有|原来)" + palette + r"(?:是|为|包括)?[:：]?$", clause):
                return True
        if re.match(r"(?:给|来给|用于|作为|设为).{0,16}" + group, after) and re.search(
                r"换色|改色|配色|色表", after):
            return True
    return False


def _selected_origin_group_color(text):
    """Refusal only: a color for one group member is not an ordered palette or a per-plot override."""
    # A quoted label may identify a member, but text inside it is never an action.
    if not re.search(r"origin(?:pro)?|opju?", text, re.I):return False
    plain = re.sub(r"\x00+", "<label>", unquoted_text(text))
    if not (re.search(r"origin(?:pro)?|opju?", plain, re.I) and re.search(
            r"(?:曲线|折线|谱线)组|组(?:内|中|里|的)?(?:曲线|折线|谱线)|组内", plain)):
        return False
    which = (r"第[一二两三四五六七八九十0-9]+条|(?:选中|选定|指定)的(?:那条|这条)?(?:曲线|谱线|折线)|"
             r"(?:只|仅)(?:把|将|改|调|设置)?(?:系列|曲线|折线|谱线)?<label>|"
             r"(?:其中|组内|组中|组里)(?:的)?(?:系列|曲线|折线|谱线)?(?:名为)?<label>|"
             r"(?:系列|曲线|折线|谱线)(?:名为)?<label>")
    style = r"(?:颜色|线色|配色)"
    action = (r"(?:改|调|设|换).{0,12}(?:#[0-9a-fA-F]{6}|颜色|线色|配色|[红橙黄绿青蓝紫黑白灰粉]色)"
              r"|" + style + r"(?:请|单独|从原色)?(?:改|调|设|换)")
    clauses = re.split(r"[,;。!?]", re.sub(r"\s+", "", plain))
    for i, clause in enumerate(clauses):
        if not re.search(which, clause):
            continue
        if re.search(action, clause) or (i+1 < len(clauses) and re.match(style + r"(?:改|调|设|换)", clauses[i+1])):
            return True
    return False


def origin_group_palette_intent(request: str):
    """A stated group color list is authoritative, even if a second file is supplied."""
    text = unicodedata.normalize("NFKC", request).strip()
    if _selected_origin_group_color(text):
        return {"scope":"one_group_member", "issue": "只改组内一条曲线不等于替换整组色表，也不授权把某条曲线颜色写死。"
                         "请在 Origin 核对该成员与当前组颜色递增表；此请求不会应用附带的样式补丁。"}
    token = r"#[0-9a-fA-F]{6}"
    colors = rf"{token}(?:\s*[,、/，]\s*{token})+"
    core = (r"(?:请\s*)?(?:(?:帮我|给我)\s*)?(?:把|将)?\s*(?:(?:已有|已保存|保存好)的?\s*)?"
            r"(?:Origin(?:Pro)?|OPJU)\s*(?:工程|项目|图)?\s*(?:里|中|内)?\s*的?\s*"
            r"(?:这(?:一)?组(?:曲线|折线)|同组曲线|曲线组|整组曲线)\s*(?:的)?\s*(?:配色|颜色|(?:组)?色表)?\s*"
            r"(?:按顺序|依次)?\s*(?:批量)?\s*(?:改为|改成|换为|换成|设为|设置为)\s*[:：]?\s*"
            r"(?=#)")
    match = re.match(core, text, re.I)
    if not match:
        if _unresolved_origin_palette(text, token):
            return {"issue": "Unresolved Origin group-palette selection or wording; no JSON edit will run"}
        return None
    ordered = re.match(colors, text[match.end():])
    if not ordered:
        return {"issue": "Supply at least two complete, ordered #RRGGBB colors for the existing group"}
    # Only protection of existing properties may follow the ordered colors.
    # Do not drop an additional styling/axis/lens request or silently let a
    # stale JSON stand in for an unverified compound operation.
    what = r"(?:原始数据|原有数据|原数据|数据|原生图例|原有图例|原图例|图例|其他图页|其余图页|其他系列|其余系列)"
    keep = rf"(?:[,;。]\s*(?:并)?(?:保留|保持)\s*{what}(?:\s*(?:和|与|及|、)\s*{what})*(?:不变)?)?"
    if not re.fullmatch(rf"\s*{keep}\s*[。.]?", text[match.end() + ordered.end():]):
        return {"issue": "Additional or unsupported group-palette instructions need review; no partial Origin edit"}
    return {"colors": [c.upper() for c in re.findall(token, ordered[0])]}


def ordered_origin_group_palette(request: str):
    return (origin_group_palette_intent(request) or {}).get("colors")


def _group_ppt_delivery(text):
    """Only a separate, explicit new-embedded-PPT clause; never insert into an old deck."""
    clauses=re.split(r"[,，;；。]",text)
    embed=r"(?:并(?:将(?:该|此)图)?|再)?\s*(?:作为\s*可编辑\s*(?:origin(?:pro)?\s*(?:ole\s*)?)?对象\s*)?(?:嵌入|插入|插到|放入|放到)\s*(?:(?:新建|新)(?:的)?\s*)?(?:pptx?|powerpoint)(?:演示文稿)?(?:里|中)?"
    hits=[i for i,c in enumerate(clauses) if re.fullmatch(embed,c.strip(),re.I)]
    if len(hits)!=1:return text,False
    keep=r"(?:并)?(?:保留|保持)(?:原始|原)?数据(?:和|与|及)(?:原生|原有|原)?图例(?:不变)?"
    reopen=r"(?:可|可以)(?:双击|打开)(?:后)?(?:回到|返回)?\s*(?:origin(?:pro)?)?\s*(?:后)?(?:按组|组内)批量(?:改|调|换)色"
    return ",".join(c for i,c in enumerate(clauses) if i!=hits[0] and not re.fullmatch(keep+"|"+reopen,c.strip(),re.I)),True


_EDITABLE_GROUP = re.compile(r"(?:做|建)成一个可编辑的(?:原生曲线)?组")
_LATER_PALETTE = re.compile(r"(?:创建|建好)后(?:可以|能)(?:整组|一起)换色")
_CURVE_COUNT = re.compile(r"(?<![第0-9一二两三四五六七八九十])([1-9][0-9]?|[两一二三四五六七八九])条(?=(?:原生分组)?(?:曲线|折线))")


_COUNT_Y=r"[1-9][0-9]?|[两一二三四五六七八九]"
_GROUP_FRAME = re.compile(r"("+_COUNT_Y+r")条(?:谱|谱线|曲线)画在(?:同)?一个(?:图)?框里")
_GROUP_EDIT_LATER = re.compile(r"(?:^|[,;。])\s*回(?:去|到origin)改颜色的时候(?:我)?(?:想|希望)(?:一组一起|整组)(?:换|改)(?:色)?(?:\s*[,;]\s*不要逐条点)?\s*(?=[,;。.]|$)", re.I)
_FOLLOWING_Y=re.compile(r"后面\s*("+_COUNT_Y+r")\s*列\s*(?:均|都)?(?:是|为|作(?:为)?)\s*[Yy](?:轴)?")


def source_group_creation(request):
    """Source-aware supplement, called only for one raw table, never a saved graph."""
    if 'origin' not in request.casefold():return False
    try:_,rest=_group_fields(request)
    except ValueError:return False
    text=rest.casefold()
    if 'origin' not in text or not re.search(r'(?:第[一1]列|首列)\s*(?:为|是|作为|做)?\s*x',text):return False
    # A current, explicit group + shared axes doesn't depend on a future edit slogan.
    # A pair of plotted spectra alone does not establish grouping; in the second
    # form the separately declared group-level editing requirement supplies it.
    return bool((_EDITABLE_GROUP.search(text) and '同一坐标轴' in text) or
                (_GROUP_FRAME.search(text) and _GROUP_EDIT_LATER.search(text)))


def _series_count(token):
    return int(token) if token.isascii() else "一二三四五六七八九".index(token.replace("两","二"))+1


def origin_group_build_intent(request):
    """An explicit request to build grouped raw-data lines, not edit an OPJU or its lens."""
    text = unicodedata.normalize("NFKC", request).casefold()
    if not re.search(r"绘制|绘图|叠绘|画图|新建|创建|建成", text) and _selected_origin_group_color(text):
        return False  # a selected member of an existing group is not a new raw-data plot
    from polarization_group import draw_intent
    if re.search(r"origin|opju",text) and draw_intent(text):return True
    return (bool(re.search(r"origin|opju", text)) and
            (("同一坐标轴" in text and _EDITABLE_GROUP.search(text) and _LATER_PALETTE.search(text)) or
             bool(re.search(r"原生分组|曲线原生组|曲线组内|组内批量(?:换|改|调)色|原生曲线组|原生折线组", text)) or
             (_group_ppt_delivery(text)[1] and re.search(r"绘制|画(?:一组|多条)|叠绘",text) and re.search(r"按组批量(?:换|调|改)色",text))) and
            not re.search(r"不要|无需|禁止|(?<!分)别|不分组|不用|不想|不必|只读|放大|取样圈|缩放|inset|zoom", text))


def xps_overlay_intent(request):
    """Allow a check plus native output only with affirmative plotting intent."""
    text = unicodedata.normalize("NFKC", request)
    return (bool(re.search(r"(?<![A-Za-z])XPS(?![A-Za-z])", text, re.I)) and "实测" in text
            and "包络" in text and origin_group_build_intent(text))


def _xps_overlay(request, source):
    from hashlib import sha256

    # Normalize syntax, never the identity of a quoted scientific column. MS₁
    # and MS1 may both exist and are not interchangeable dataset identifiers.
    clauses = re.split(r"\s*[,，;；。]\s*", request.strip().rstrip("。."))
    fields = {}
    patterns = {
        "region": r"(?:请)?(?:核查|检查)\s*XPS\s*([A-Za-z]{1,2}\s*\d[spdf])",
        "energy": r"第[一1]列(?:为|是)结合能\s*\(eV\)",
        "reference": r"来源基准(?:为|是)?\s*(\d+(?:\.\d+)?)\s*eV",
        "report": r"报告实测(?:最高点|峰顶)",
        "plot": r"(?:请)?用\s*Origin\s*原生分组叠绘",
        "scope": r"不重新分峰",
    }
    name=r'(?:“([^”]{1,96})”|"([^"]{1,96})"|「([^」]{1,96})」|([^,，;；。\s"“”「」]{1,96}))'
    for clause in clauses:
        role=re.fullmatch(name+r"\s*(?:为|是)(实测计数率|实测计数|来源拟合包络)",clause)
        if role:
            value=next(v for v in role.groups()[:4] if v is not None)
            key="envelope" if role[5]=="来源拟合包络" else "counts"
            if key in fields:raise ValueError("重复指定了 XPS 实测或包络的角色")
            fields[key]=value
            if key=="counts":fields["rate"]=role[5]=="实测计数率"
            continue
        for field, pattern in patterns.items():
            match = re.fullmatch(pattern, unicodedata.normalize("NFKC",clause), re.I)
            if match and field not in fields:
                fields[field] = match[1] if match.groups() else True
                break
        else:
            raise ValueError("XPS 请求有重复或未绑定的操作，请单独指定实测和来源包络叠绘。")
    if set(fields) != set(patterns)|{"counts","rate","envelope"}:
        raise ValueError("明确 XPS 谱区、结合能(eV)、实测计数/计数率、同单位来源包络的列名及来源基准；不重新分峰。")
    # Syntax/role errors above need no optional numerical reader.
    import numpy as np
    from origin_native import table
    from xps_peak_track import _energy_header, check_workbook_fields
    from xps_source_identity import overlay_ordinate
    columns, values = table(Path(source), {"group_curves":"require"})
    if len(columns)!=3:raise ValueError("XPS 叠绘需要明确的结合能、实测和来源包络三列")
    _energy_header(columns[0])
    if columns[1:] != [fields["counts"], fields["envelope"]] or len(set(columns)) != 3:
        raise ValueError("实测和来源包络的列名、顺序必须与原表一致")
    ordinate=overlay_ordinate(columns[1],columns[2],fields["rate"])
    check_workbook_fields({},Path(source),columns,values,columns)
    x,y = values[:,0], values[:,1]
    step = np.diff(x)
    if len(x) < 3 or not (np.all(step>0) or np.all(step<0)) or np.any(y<0):
        raise ValueError("要求严格单调的结合能和非负实测计数")
    reference = float(fields["reference"])
    if not math.isfinite(reference):
        raise ValueError("无效的来源基准")
    maxima = np.flatnonzero(y == y.max())
    return dict(panel=dict(kind="line",group_curves="require",axes=[columns[0],"Intensity ("+ordinate["unit"]+")"],reverse_x=True),
                table=dict(columns=columns,rows=len(x),numbers_sha256=sha256(values.astype("<f8").tobytes()).hexdigest()),
                xps=dict(region=fields["region"],source_reference_eV=reference,energy_range_eV=[float(x.min()),float(x.max())],
                         measured_column=columns[1],supplied_envelope=columns[2],intensity=ordinate,
                         max_observed_intensity=float(y.max()),**({"max_count_rate_cps":float(y.max())} if fields["rate"] else {"max_counts":float(y.max())}),
                         maxima_eV=x[maxima].tolist(),edge_maximum=bool(maxima[0]==0 or maxima[-1]==len(x)-1),
                         boundary="来源基准仅按声明记录。最高点取自实测采样，不重校准、不重新分峰、不据此指认化学态。"))


def _group_fields(request):
    """Normalize command syntax, not a quoted worksheet identity or scientific label."""
    axis_prefix = r"(?:共同|公共)?(?:纵轴|[Yy]轴)(?:标题|名称|标签)?\s*(?:为|是|写为|标为|[:=])?\s*$"
    sheet_prefix = r"(?:只|仅)?(?:使用|选用|选择|读取|用|取|从)?\s*(?:Excel\s*)?工作表(?:名(?:称)?为|为)?\s*[:=]?\s*$"
    quotes = r"""“([^”\r\n]{1,96})”|‘([^’\r\n]{1,96})’|["＂]([^"＂\r\n]{1,96})["＂]|['＇]([^'＇\r\n]{1,96})['＇]"""
    fields, rest, start = {}, [], 0
    for match in re.finditer(quotes, request):
        # Normalized offsets cannot index the original Unicode string.
        head=unicodedata.normalize("NFKC",request[start:match.start()])
        for key,prefix in (("axis",axis_prefix),("sheet",sheet_prefix)):
            if marker:=re.search(prefix,head,re.I):
                value=next(part for part in match.groups() if part is not None)
                if key in fields or (key=="sheet" and (len(value)>31 or not value.strip())):
                    raise ValueError("请只给一个共同纵轴和一个精确的工作表名；不合并多个选择。")
                fields[key]=value.strip() if key=="axis" else value
                rest.append(head[:marker.start()])
                break
        else:
            rest.append(head+match[0])  # an unbound quoted operand is not an instruction
        start=match.end()
    rest.append(unicodedata.normalize("NFKC",request[start:]))
    return fields,"".join(rest)


def grouped_raw_request(request, source):
    """Bind actual source rows, or explain an absent optional reader before host authorization."""
    try:
        return _grouped_raw_request(request, source)
    except ModuleNotFoundError as exc:
        from importlib.util import find_spec
        expected = ["numpy"] + (["openpyxl"] if source and Path(source).suffix.lower() == ".xlsx" else [])
        if exc.name not in expected:
            raise
        profile = Path(__file__).resolve().parents[1] / "requirements-origin.txt"
        try:
            absent = [n for n in expected if find_spec(n) is None]
            lines = profile.read_text("utf-8").splitlines()
            matches = [[line for line in lines if re.match(r"^" + n + r"(?=[<>=!~;\s]|$)", line)] for n in absent]
            specs = [part[0] for part in matches if len(part) == 1]
        except (ImportError, ValueError, OSError):
            absent, specs = [], []
        if exc.name not in absent or len(specs) != len(absent):
            raise  # Broken installed package, unrelated import, or unverified requirements.
        message = ("原始表尚未核验：当前解释器缺少 " + "、".join(specs) +
                   "。这是读取数据的依赖，不是宿主授权；完整 Origin 配置见 requirements-origin.txt。未自动安装。")
        return {"missing": message, "reader_dependency": {"stage": "source_table_preflight",
                "modules": absent, "requirements": specs, "profile": "requirements-origin.txt",
                "source_bound": False, "host_started": False}}


def _grouped_raw_request(request, source):
    """Require an explicit common-X mapping and Y title, never guess the shared axis."""
    guidance = ('例如：“用 Origin 在同一图框绘制原生分组折线，第一列为 X，其余列为 Y，'
                '纵轴为‘归一化吸收’，组内批量换色”。此入口只建原生折线，不拟合或变换数据。')
    if source is None or Path(source).suffix.lower() not in {".csv", ".tsv", ".txt", ".xlsx"}:
        return {"missing": "请提供一个共享 X 的原始 CSV/TSV/TXT 或 XLSX（多表需指明工作表）。" + guidance}
    if xps_overlay_intent(request):
        try:
            return _xps_overlay(request, source)
        except (OSError, TypeError, ValueError) as exc:
            return {"missing": str(exc)}
    try:
        fields, rest = _group_fields(request)
    except ValueError as exc:
        return {"missing":str(exc)}
    title=fields.get("axis")
    sheet={"sheet":fields["sheet"]} if "sheet" in fields else {}
    if sheet and Path(source).suffix.lower()!=".xlsx":
        return {"missing":"工作表名只能绑定到原始 XLSX；文本表不含工作表。"}
    if not sheet and re.search(r"(?:两|多|[2-9])(?:张|个)?工作表",rest):
        return {"missing":"多张工作表不能作为一个共享 X 曲线组自动合并；请逐表明确原工作表名、X/Y 列、共同纵轴及相应色序，分别建立新工程。也可提供经核实的分面绘图规格。"}
    if not title:
        return {"missing": "请在请求中用引号给出共同纵轴名（含已知单位）。" + guidance}
    rest,embed = _group_ppt_delivery(rest)
    # An ordered list belongs only to an independent, affirmative source-order clause.
    rgb=r"#[0-9A-Fa-f]{6}"
    palette=re.search(r"(?:^|[,;。])\s*按(?:源列|原表列|[Yy]列)顺序(?:使用|用|设为)\s*("+rgb+
                      r"(?:\s*[,、]\s*"+rgb+r")*)\s*(?=[,;。.]|$)",rest)
    colors=None
    if palette:
        colors=[v.upper() for v in re.findall(rgb,palette[1])]
        rest=rest[:palette.start()]+","+rest[palette.end():]
    following=list(_FOLLOWING_Y.finditer(rest))
    if len(following)>1:return {"missing":"请明确唯一的一组 Y 列。"}
    expected_y=_series_count(following[0][1]) if following else None
    if following:rest=_FOLLOWING_Y.sub("其余列为 Y",rest)
    rest=_GROUP_FRAME.sub(lambda m:m[1]+"条曲线放在同一坐标轴上",rest)
    rest=_GROUP_EDIT_LATER.sub(",原生曲线组",rest)
    mapping = re.search(r"(?:第[一1]列|首列)\s*(?:作[为]?|[做当用]作|为|是|当|做|用)?\s*[Xx](?:轴)?\s*[,、;: ]*"
                        r"(?:其余|其他|剩余)(?:各|所有|数据)?列\s*(?:均|全|都)?(?:作[为]?|[做当用]作|为|是|当|做|用)?\s*[Yy](?:轴)?", rest)
    if not mapping:
        return {"missing": "请明确“第一列为 X，其余列为 Y”，或按实际列定义单个 panel 规格。" + guidance}
    rest = rest[:mapping.start()] + rest[mapping.end():]
    # A count is a constraint, not filler. Keep extra Y columns from becoming
    # undeclared group members when ordinary wording names two (or more) curves.
    counts = _CURVE_COUNT.findall(rest)
    if len(counts)>1:return {"missing":"请只指定一个原生曲线组及其成员数。"}
    count=None
    if counts:
        count=_series_count(counts[0])
        rest=_CURVE_COUNT.sub("",rest,count=1)
    rest = _EDITABLE_GROUP.sub("原生曲线组", _LATER_PALETTE.sub("组内批量换色", rest))
    # Any additional scientific transformation or other unbound action must not
    # disappear merely because its sentence also mentions native curve groups.
    rest = re.sub(r"[\s,。;:、.!]+", "", rest.casefold())
    words = ("放在同一坐标轴上", "同一坐标轴上",
             "同一张图上", "同一张图", "同一图框", "同一个图框", "同一个图层", "同一图层", "原生曲线组",
             "原生折线组", "原生分组", "曲线原生组", "组内", "成组", "批量换色", "批量调色", "批量改色",
             "originpro", "origin", "opju", "xlsx", "csv", "tsv", "txt", "数据表", "这份", "这个",
             "绘制", "叠绘", "叠加", "绘图", "画图", "作图", "画出", "生成", "新建", "创建", "修改配色",
             "样品", "曲线", "折线", "叠图", "在", "内", "里", "中", "回", "后", "并且", "并", "能", "可以",
             "可", "请", "帮我", "使用", "用", "把", "将", "多条", "分别", "图", "的", "为", "画", "一组")
    pattern = re.compile("|".join(map(re.escape, sorted(words, key=len, reverse=True))))
    if pattern.sub("", rest):
        return {"missing": "分组之外还有未绑定的要求；请拆开，或提供包含全部操作的绘图规格。" + guidance}
    from origin_native import table
    try:
        headers, values = table(Path(source), {"group_curves":"require", "axes":[None, title], **sheet})
    except (OSError, ValueError, TypeError) as exc:
        return {"missing": "原始表无法作为共享 X 数值表读取：" + str(exc)}
    if values.shape[1] < 3 or len(set(headers)) != len(headers):
        return {"missing": "原生组需要一列 X、至少两列 Y 和各不相同的表头。"}
    if title.endswith((")", "]")) and any(h.rstrip().endswith((")", "]")) for h in headers[1:]):
        # This route plots unconverted source columns on one shared Y axis. Only
        # a recognized, explicitly named measurement (not a sample/condition label)
        # provides evidence that the column's own physical unit conflicts with it.
        from manuscript_quantities import HEADER_UNIT, _unit
        axis_unit = HEADER_UNIT.search(title)
        if axis_unit and (target := _unit(axis_unit[1] or axis_unit[2])):
            for col, header in enumerate(headers[1:], 2):
                m = HEADER_UNIT.search(header.strip())
                if m and (declared := _unit(m[1] or m[2])) and declared != target:
                    quantity = header.strip()[:m.start()].strip().casefold()
                    if quantity == declared[0].replace("_", " "):
                        return {"missing": f"第 {col} 列 {header!r} 的声明单位与共同纵轴 {title!r} 不符；"
                                "此原始曲线组不作换算。请另选同量纲列、分图，或提供注明换算的已审表。"}
    if expected_y is not None and expected_y!=len(headers)-1:
        return {"missing":f"声明 X 后面有 {expected_y} 个 Y 列，但原表实际为 {len(headers)-1}；不猜选或丢弃额外的列。"}
    if count is not None and len(headers)-1!=count:
        return {"missing":f"要求 {count} 条曲线，但源表有 {len(headers)-1} 个 Y 列；请明确成员，不自动增减。"}
    from hashlib import sha256
    result={"panel":{"kind":"line","group_curves":"require","axes":[headers[0],title],**sheet},
            "table":{**sheet,"columns":headers,"rows":len(values),
                     "numbers_sha256":sha256(values.astype("<f8").tobytes()).hexdigest()}}
    if count is not None:result["declared_series_count"]=count
    if colors is not None:
        if len(colors)!=len(headers)-1:return {"missing":"组内色序与实际 Y 列数不一致；每条原始系列需要一个确切 #RRGGBB，不循环补色。"}
        result["panel"]["colors"]=colors
    if embed:result["delivery"]="embedded_origin_bundle"
    return result


def xanes_source_table(source, *, energy_unit=None, declared_absorption=False, question=None, sample_count=None, xdi_mode=None):
    """Check the actual table contract, without running the numerical analysis."""
    from spectral_inputs import energy_scale

    source = Path(source)
    if source.suffix.lower() == ".xdi":
        from xdi_transmission import source_table
        if declared_absorption or question == "half_height" or sample_count is not None:
            raise ValueError("Do not assume XDI detector positions or normalization; bind the named signal and transform")
        return source_table(source, xdi_mode, energy_unit)
    if xdi_mode is not None:
        raise ValueError("Explicit XDI signal binding requires the original XDI file")
    if source.suffix.lower() not in {".csv", ".tsv", ".txt", ".dat", ".xy"}:
        raise ValueError("Supply a two-column delimited energy/absorption table (not a bitmap or project)")
    table = _read_raw_table(source, quoted_series=True)
    half = question == "half_height"
    if half:
        labels = table["header"]
        if len(labels)<2 or len({x.strip().casefold() for x in labels}) != len(labels):
            raise ValueError("Expected named spectra with distinct columns")
        if sample_count is not None and len(labels)-1 != sample_count:
            raise ValueError("Requested spectrum count differs from table")
    elif len(table["header"]) != 2:
        raise ValueError("Select a single known energy/absorption column pair; do not infer detector or sample roles")
    x_name, *signals = table["header"]
    # XAS photon energy is not XPS electron binding energy. A unit declaration
    # cannot override an explicit, conflicting physical axis identity.
    axis_name = unicodedata.normalize("NFKC", x_name).casefold()
    if re.search(r"binding[\s_\-]*energ(?:y|ies)|结合能|束缚能", axis_name):
        raise ValueError("XANES requires photon energy, not an XPS binding-energy axis")
    # A bare X/E (including a headerless scan) is not evidence of physical units.
    header_scale = energy_scale(x_name)
    explicit = bool(re.search(r"eV", x_name, re.I))
    if not explicit and not energy_unit:
        raise ValueError("Declare the energy unit, e.g. 横轴单位为 eV or keV")
    factor = energy_scale(energy_unit) if energy_unit else header_scale
    if explicit and factor != header_scale:
        raise ValueError("Declared energy unit contradicts the source column")
    detector = re.compile(r"(?:i[0-9]+|i[_ -]?(?:trans|fluo)|counts?|cps|detector)(?:$|[^a-z0-9])", re.I)
    # Instrument exports often put the channel or count unit after the
    # sample name. Crossing 0.5 in detector units is not an absorption edge.
    counts = re.compile(r"(?<![a-z0-9])(?:counts?|cps|detector|i[0-9]+|i[_ -]?(?:trans|fluo)|"
                        r"raw[ _-]*intensity|un[ -]?normalized)(?![a-z0-9])|计数|探测器|未归一化", re.I)
    if any(detector.match(name.strip()) or
           (half and counts.search(unicodedata.normalize("NFKC", name))) for name in signals):
        raise ValueError("Detector intensity is not an absorption spectrum; supply the measured absorption column")
    if half:
        return table, factor
    y_name = signals[0]
    if not declared_absorption and not re.search(r"absorp|absorb|(?<![a-z])mu(?:t|\*t)?(?![a-z])|μ|吸收|吸光", y_name, re.I):
        raise ValueError("Confirm the second column is absorption, e.g. 第二列为吸收信号")
    return table, factor


_XRD_ACQUISITION_FIELD = re.compile(
    r"(?:^|,\s*)(?:(?:acquisition|incident|x-ray)\s+|(?:采集|入射))?(λ|wavelength|波长|radiation|辐射)\s*[:=]\s*(.*)", re.I)


def _candidate_scan_conditions(names, requested):
    """Check declared table metadata, not filenames, sample names or a plausible peak pattern."""
    from xrd_library import radiation
    from spectral_inputs import check_twotheta, check_xrd_observation
    labels = []
    for name in names:
        kept = []
        for field in re.split(r"[()\[\]|;]", unicodedata.normalize("NFKC", name)):
            field = field.strip()
            declaration = _XRD_ACQUISITION_FIELD.search(field)
            if not declaration:
                kept.append(field)
                continue
            kept.append(field[:declaration.start()])
            key, value = declaration.groups()
            if key.casefold() in ("radiation", "辐射") and (
                    _DOUBLET.fullmatch(value.strip()) or _RADIATION.fullmatch(value.strip()) and "靶" not in value):
                source = _radiation_key(value.strip())
            elif re.fullmatch(r"[0-9]*\.?[0-9]+\s*(?:angstroms?|Å|埃|nm)", value.strip(), re.I):
                source = _radiation_key("λ=" + value.strip())
            else:
                raise ValueError(f"Clarify the acquisition wavelength (Å or nm) or radiation component(s) in {name!r}")
            if requested is not None:
                a, b = radiation({"radiation":source}), radiation({"radiation":requested})
                if len(a) != len(b) or any(abs(x-y)>1e-6 or w!=v for (x,w),(y,v) in zip(a,b)):
                    raise ValueError(f"Requested radiation {requested!r} disagrees with the acquisition field {field.strip()!r}; "
                                     "confirm the scan conditions before comparing reference lines")
        labels.append(" ".join(kept))
    check_twotheta(labels[0], require_explicit=True)
    check_xrd_observation(names[1], require_named=True)


def xrd_chart_source_table(scan, *, native=False, radiation=None, allow_windows=False):
    """Validate one explicitly labeled measured trace, without matching or charting."""
    scan = Path(scan)
    if scan.suffix.lower() not in ({".csv", ".tsv", ".txt", ".xy", ".dat"} | ({".xlsx"} if native else set())):
        raise ValueError("Supply a two-column delimited scan with a 2theta/degree header and named intensity")
    table = _read_raw_table(scan)
    names, cols = table["header"], table["columns"]
    if allow_windows and not native and len(cols)==3 and names[2]=="scan_window":
        from xrd_windows import spans,verify_window_codes
        verify_window_codes(scan,cols[2])
        table["scan_windows"]=spans(cols[0],cols[2])
        names,cols=names[:2],cols[:2]
    if len(cols) != 2 or (not native and table["rows"] > 20000) or names[0].casefold() == "x":
        raise ValueError("Specify one 2theta/degree and one intensity column (up to 20,000 measured rows)")
    _candidate_scan_conditions(names, radiation)
    x = cols[0]
    if allow_windows and "scan_windows" not in table:
        from xrd_windows import ambiguous_jump
        if ambiguous_jump(x):
            raise ValueError("Unusually large step between locally regular XRD runs: supply a reviewed scan_window per row (one ID explicitly confirms a continuous acquisition); no gaps inferred or connected")
    if not 0 < min(x) < max(x) < 180:
        raise ValueError("2theta must be within (0, 180) degrees")
    return table


def unquoted_text(request):
    """Mask literal quoted payloads without changing character offsets."""
    pairs = {"“": "”", "‘": "’", "「": "」", "『": "』", '"': '"', "'": "'"}
    out = list(request)
    closing = None
    escaped = False
    for i, char in enumerate(request):
        if closing is not None:
            out[i] = "\x00"
            if char == closing and not escaped:
                closing = None
            escaped = char == "\\" and not escaped
        elif char in pairs and not (char == "'" and i > 0 and request[i-1].isalnum()):
            closing = pairs[char]
            out[i] = "\x00"
            escaped = False
    return "".join(out)


def bound_journal_review_tail(parts, stages, routed):
    """Only collapse the two stages already executed by journal_review_bundle."""
    if (len(stages) != 2 or stages[0] != "manuscript_format" or routed["route"] != "manuscript_format"
            or stages[1] not in {"manuscript_lint", "word_document_revision"}):
        return False
    from journal_library import _catalog, _normal, _STAGES, _TYPES
    journal = routed.get("parameters", {}).get("journal")
    first = journal_scope(parts[0])
    if (not journal or not first or first["id"] != journal["id"]
            or request_documents(parts[0]) != ["main"]):
        return False
    # Consume the whole producer too: journal names and resolved type/stage
    # are not permission to delete a figure, translate text or impose a new layout.
    _, _, names = _catalog()
    producer = names.sub("@", _normal(parts[0]))
    for token in (_TYPES.get(first["article_type"]), _STAGES.get(first["stage"])):
        if token:
            producer = re.sub(r"(?<![a-z])(?:" + token + r")(?![a-z])", "@", producer)
    producer = "".join(producer.split())
    allowed = (r"@|请|帮我|先|把|将|按照|根据|按|依照|遵照|这篇|这份|论文|稿件|文档|主稿|主文|正文|"
               r"的|期刊|投稿要求|投稿规范|投稿指南|排版要求|格式要求|原生样式|排版|格式化|格式|"
               r"整理好|整理|套用|应用|样式|进行|重新|一下|好")
    if not re.search(r"整理|排版|格式化|套用|应用",producer) or not re.fullmatch(rf"(?:{allowed})+",producer):
        return False
    second = "".join(unicodedata.normalize("NFKC",parts[1]).lower().split()).strip("。.!！")
    # Only peel entire, trailing protective clauses. Positive, mixed or
    # unrecognized clauses remain in the input for the full grammar to reject.
    clauses = re.split(r"[,;]", second)
    while len(clauses) > 1 and _journal_no_write_clause(clauses[-1]):
        clauses.pop()
    second = ",".join(clauses)
    docs = set(request_documents(second))
    together = docs == {"si"} and re.search(r"(?:与|同|和|连同)(?:si|补充材料|补充信息)(?:一起|一并|联合)",second)
    if docs != {"main","si"} and not together:
        return False
    check = r"核查|核对|检查|审查|校对|复核"
    if not re.search(check,second):
        return False
    # Bound the complete review, not just a matching prefix. A new export,
    # refresh, rewrite or scientific interpretation is not implemented here.
    topics = r"图表|图号|表号|编号|题注|图注|表注|面板|交叉引用|引用|书签|(?:page)?ref|seq|域|格式|字体|单位|排版"
    terms = rf"{check}|{topics}|正文|主文|主稿|si|补充材料|补充信息|word|原生|文档|两份|一起|联合|一并|只读|缓存|目标|是否|一致|失效|完整|对应|有效|及|与|和|的|同|连同|、"
    return bool(re.search(topics,second) and re.fullmatch(rf"(?:{terms})+",second))


def _intent_parts(request):
    """Only advisory. Do not treat one panel's protection as a veto on another."""
    text = unicodedata.normalize("NFKC", unquoted_text(request))
    for part in re.split(r"[，,；;。！!\n]|(?:然后|另行|另外|同时|但是|而是|并且)|\b(?:then|but|also)\b", text, flags=re.I):
        part = part.strip()
        if part and not re.search(r"不(?:用|需|必|要|准|得|许|能|再|可|画|加|补|做|解释)|别(?:再)?[加画做补]|"
                                  r"无需|无须|禁止|省略|去掉|删[掉除]|切勿|勿画|免去|\b(?:not|never|without|skip|avoid)\b|n't\b", part, re.I):
            yield part


def new_schematic(text):
    """Drawing intent only. Preserve English word boundaries; mask quoted titles."""
    parts = list(_intent_parts(text))
    view = r"(?:剖[面视切]|截面|透视|[俯仰侧]视|轴测|爆炸|分解视|拆解|内[部侧]结构|外观|斜[上下]方|斜[看视]|半透明|光路|成像的?图|受力图|结构图|构造图|装配图|电路图)"
    # Keep a viewpoint that modifies a preceding request, without borrowing it
    # from a different panel or an instruction to leave something untouched.
    for i, clause in enumerate(parts):
        if re.search(r"原样|还原|复刻|照着|临摹|重绘|重画|重建|复原|这[张幅]|原图|附图|已有|只改|只读|翻译|解释这句", clause):
            continue
        if re.search(r"给定分子|分子.{0,5}结构|ChemDraw|SMILES|化学结构式|结构式|原始数据|原始曲线|公式换算", clause, re.I) and not re.search(
                r"机理|机制|原理|mechanism", clause, re.I):
            continue
        if re.search(r"(?:画|绘制|设计|制作|生成|做(?:一?[张幅个页份])|加|补)(?:一?[张幅个页份])?.{0,100}(?:示意图|机理图|原理图|机制图)|"
                     r"\b(?:draw|illustrate|create|add)\b.{0,100}\b(?:schematic|mechanism)\b", clause, re.I):
            return True
        if re.search(r"参考|原稿|已有|附图|截图|文字|模板|文字框|标题|表格|数字|字符|图标|只(?:换|调|修)|仅(?:调|换|改)|布局|组图|图例|流程图|表格|散点图|折线图|柱状图|曲线|谱图|数据图|拟合|配色|标题|字号|图注|照片|电镜图|显微图|结构文件|\b(?:plot|chart|graph|dataset|font|caption|micrograph)\b", clause, re.I):
            continue
        # A visual explanation can describe the process without naming the output format.
        reason = r"怎么|怎样|如何|为什么|为何|工作原理|从哪[里儿]?来"
        if (re.search(r"(?:画清楚|画明白|画出|画[一张幅个]|做[一张幅个]|绘制|绘出|用图|画图|图解)", clause)
                and re.search(reason, clause)
                and not re.search(r"怎么(?:画|做图|排版|绘制)|如何(?:画|做图|排版|绘制)|教学步骤|教程|操作方法|数据|坐标轴|公式|图表|操作流程", clause)):
            return True
        if re.search(r"\b(?:draw|depict|illustrate|sketch|create|show)\b.{0,120}\b(?:cross[- ]section(?:al)?|cutaway|exploded|view|ray diagram|apparatus|device|assembly|schematic|transparent|perspective)\b", clause, re.I):
            return True
        if re.search(r"(?:绘制|绘出|画出?|示出|做[一个张幅]|生成|制作|设计|加一|补一)", clause):
            following = parts[i+1] if i+1 < len(parts) else ""
            continuation = re.match(r"(?:从|由|用|以|按|想看|给个|采用|呈现|内部|局部)?"+view, following)
            faces = re.search(r"(?:正面|背面|朝向|内表面|外表面|上表面|下表面|不透明)", following)
            if re.search(view, clause) or continuation or faces or re.search(
                    r"(?:画|绘制|绘出|生成|制作|设计|做)一?(?:台|座|套|个|块|支|只|根).{1,42}"
                    r"(?:器|仪|装置|系统|管|池|板|芯片|电极|电池|机|泵|阀|杯|反应室|组件|探头|镜|电路|微球|颗粒|薄膜|单元|腔|器件)(?:$|的)", clause):
                return True
    return False


def preserve_figure(request):
    clauses = list(_intent_parts(request))
    exact = any(re.search(
        r"原样|保持原貌|一模一样|完全照[抄搬]|逐像素|保留.{0,5}(?:错误|原貌)|(?:只|仅)(?:改|调整|修改)(?:样式|配色|颜色|字体|格式|排版)|"
        r"\b(?:exact(?:ly)?|verbatim|as[- ]is|style only)\b", c, re.I)
        and not re.search(r"原样.{0,5}(?:配色|字体|画风|风格)", c) for c in clauses)
    if re.search(r"不(?:要)?(?:改动?|修正|纠正)(?:原图|内容|错误|关系|科学内容)", unquoted_text(request)):
        exact = True
    return exact


def figure_review(routed, request, sources=()):
    """Return scoped review work, never a claim of verified science or authority to edit."""
    route = routed["route"]
    context = routed.get("source_context") or ""
    triggers = routed.get("matched_triggers", ())
    clauses = list(_intent_parts(request))
    text = "，".join(clauses)
    provided = bool(sources) or bool(re.search(r"给定|原始|已有|另[加画]|再[加画]|并[加画]|Origin|ChemDraw|SMILES", text, re.I))
    schematic = new_schematic(request)
    interpret = any(re.search(
        r"(?:解释|推断|分析|判断|确定|推导|标注|标明|辨认).{0,22}(?:机理|机制|峰.{0,3}归属|作用原理|反应路径)|"
        r"(?:峰位?|谱峰)归属(?:分析|判断)|\b(?:interpret|explain|infer|assign)\b.{0,50}\b(?:peaks?|mechanism)\b",
        c, re.I) and not re.search(r"只(?:改|调整)|仅(?:改|调整)|已有.{0,6}标注|照抄|逐字|按给定", c) for c in clauses)
    reference = route == "reference_figure_reconstruction" and (
        any(Path(p).suffix.lower() in {".png", ".jpg", ".jpeg"} for p in sources)
        or re.search(r"原图|参考图|复刻|还原|重建|重绘|redraw|reconstruct", text, re.I))
    # A title, a named existing object, or an instruction to leave it alone is
    # not evidence of a new claim. New interpretations are separate assignments.
    work = []
    if reference and not context.startswith("saved_"):
        exact = preserve_figure(request)
        work.append("preserve_source" if exact else "review_reference")
    declared = {"declared_method_flow", "scientific_process_graph"}.intersection(triggers)
    if declared:
        work.append("declared_steps")
    if interpret or (schematic and provided and not declared):
        work.append("new_claim")
    elif not work and not context.startswith("saved_") and not re.search(r"(?:只|仅)(?:改|调整|替换|修改|插入|检查)", text):
        if (route == "experimental_device_scene" or (route == "native_scene" and not context)
                or context == "new_schematic" or (schematic and not sources)):
            work.append("new_schematic")
    if not work:
        return None
    guidance = {
        "preserve_source": "明确要求原样或仅改样式：保留原图科学内容及方向，疑点单列；不得按普通还原自行更正。",
        "review_reference": "普通还原先辨认对象与条件，核实原理。只有错误和改法均有依据且不改变事实时才在新稿最小修正，另告知；明确要求原样的部分保持不变。",
        "declared_steps": "核对明示的步骤、方向、分支与条件，不自行增加步骤；仅新增原理解释需查证。",
        "new_claim": "按面板分开：仅对新增判断核实条件、解释与依据，缺口再查一手资料。数据和换算核对原值、单位与公式；给定分子核结构身份，不附加调研。",
        "new_schematic": "新绘示意先调研：核清对象、工作过程、成立条件，再选表达。先用已有可靠资料，缺依据查对应一手资料；模板不是依据。",
    }
    result = {"status": "agent_review_pending", "scope": work, "before_drawing": " ".join(guidance[k] for k in work),
              "guide": "references/scientific-design.md#先核实再表达"}
    if set(work) - {"declared_steps"}:
        from figure_reasoning import checks_for
        result["checks"] = checks_for(text, preserve="preserve_source" in work)
        result["render_review"] = {"guide": "references/render-readback.md", "entry": "--readback prepare",
                                   "mode": ("preserve" if "preserve_source" in work else
                                            "reconstruct" if "review_reference" in work else "create")}
        result["readback"] = ("从对象与工况推断最易画错的关系，找反例。涉及空间时先定实际位置和连接，再选投影；"
                              "允许有意半透明、剖切或拆解，不能换面。重开实图反读，区分显露手法与实物。")
    return result
