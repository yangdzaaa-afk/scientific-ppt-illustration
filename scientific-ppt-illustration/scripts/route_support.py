# SPDX-License-Identifier: MIT
"""Explain route boundaries and composition requirements.

This module is deliberately deterministic.  It does not claim that a route has
executed a scientific task.  It reports what the selected entry can consume,
what it can produce, and which host or human review boundary remains.
"""
from __future__ import annotations

import re
from typing import Any


ROUTE_SUPPORT: dict[str, dict[str, Any]] = {
    "journal_guidelines": {
        "implementation_status": "partial", "required_inputs": ["journal search JSON or guide", "new JSON"],
        "produces": ["evidenced Word role rules"], "execution": "journal_guidelines.generate",
        "host_boundary": "仅保存明确的排版规则，冲突和适用稿型需复核。",
        "evidence_level": "guide extraction", "missing_defaults": ["journal or guide"],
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
        "host_boundary": "白底共用 X 的线性或 log10 折线图，可设主图断轴。在 Origin 内拖动，PPT 使用带工作表的 Origin OLE，另验收嵌入稿。",
        "execution": "origin_lens.build or origin_lens.upgrade for existing SPI OPJU",
        "evidence_level": "synthetic shared-X curves",
        "missing_defaults": ["CSV data", "confirmed region", "clear window placement"],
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
        "required_inputs": ["visual_micro JSON and source images", "calibration", "output folder"],
        "produces": ["measurements and configured microscopy panels", "with --assemble, figures.pptx and panels/"],
        "host_boundary": "pixels remain raster, verify calibration and presentation separately",
        "execution": "visual_micro.run or panel_delivery.build",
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
        "required_inputs": ["source table or Origin project", "column mapping", "analysis parameters"],
        "produces": ["analysis report", "editable Origin panel or export"],
        "host_boundary": "Origin desktop is required for OPJU editing and OLE write-back",
        "execution": "configuration-driven analysis and bounded build",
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
        "required_inputs": ["source table or Origin project", "column mapping", "error/analysis policy"],
        "produces": ["editable Origin panel or export", "data and style report"],
        "host_boundary": "Origin desktop is required for OPJU editing and visual acceptance",
        "execution": "configuration-driven scientific data plot",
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
    "rendered_3d_scene": {
        "implementation_status": "partial",
        "required_inputs": ["structure/field source", "render settings", "delivery mode"],
        "produces": ["PNG or --assemble bundle with a rendered image and editable captions"],
        "host_boundary": "complex 3-D body may remain a single rendered image",
        "execution": "rendered or hybrid scene build",
        "evidence_level": "bounded renderer evidence",
        "missing_defaults": ["structure or field source", "camera/material settings"],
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
    if route in {"manuscript_format", "manuscript_lint"}:
        from manuscript_spec import journal_profile

        if journal_profile(request):
            required = ["DOCX", "JACS Article without template, typography only"]
            missing = ["DOCX"]
            if route == "manuscript_format":
                required.append("new DOCX path")
                missing.append("new DOCX path")
    if "linked_styles" in result.get("matched_triggers", []):
        required.extend(["word_styles per DOCX", "semantic_palette and target bindings",
                         "origin_palette for Origin curves"])
    if route == "figure_source_inspection":
        task = (result.get("matched_triggers") or ["unspecified_position"])[0]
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
    support = {
        "route": route,
        "advisory": True,
        "implementation_status": status,
        "composition_required": len(domains) > 1 or len(suggestions) > 1,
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
    result["support"] = support
    return result
