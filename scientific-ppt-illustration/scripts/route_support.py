# SPDX-License-Identifier: MIT
"""Explain route boundaries and composition requirements.

This module is deliberately deterministic.  It does not claim that a route has
executed a scientific task.  It reports what the selected entry can consume,
what it can produce, and which host or human review boundary remains.
"""
from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]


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
    if re.search(r"正文|主稿|main\s*text|main\s*manuscript|(?<![a-z])main(?![a-z])", source):
        roles.append("main")
    if re.search(r"(?<![a-z])si(?![a-z])|supporting\s*information|补充材料|补充信息", source):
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
    lo, hi = float(m.group(1)), float(m.group(2))
    unit = m.group(0).lower().endswith("kev")
    return [lo * 1000, hi * 1000] if unit else [lo, hi]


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
    part = "si" if parts == ["si"] else "main"
    try:
        report = journal_library.lookup(text, part=part)
    except Exception:
        report = None
    if not report:
        return None
    profile = None
    if not report["template"]:
        try:
            candidate = journal_library.profile(text)
            if candidate is None:
                canonical = " ".join(str(report[key]) for key in
                                      ("journal", "article_type", "stage") if report.get(key))
                candidate = journal_library.profile(canonical)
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


def _journal_operations(text: str) -> list[str]:
    compact = actionable_text(text)
    operations = []
    if re.search(r"整理|排版|格式|统一|修改|应用|套用|format|apply", compact, re.I):
        operations.append("apply_journal_styles")
    if re.search(r"检查|核对|核查|校对|查|check|lint", compact, re.I):
        operations.append("lint_manuscript")
    return operations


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
        parameters["xrd"].update(_xrd_pipeline_parameters(text))
    if route == "origin_lens":
        parameters["magnification"] = _magnification_parameters(text)
        pipeline = _magnification_pipeline(text)
        if pipeline:
            parameters["magnification"]["pipeline"] = pipeline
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
    if route in {"manuscript_format", "manuscript_lint"}:
        from manuscript_spec import journal_profile

        profile = journal_profile(request)
        if not profile:
            # A request naming both main text and SI is ambiguous for the
            # single-part profile lookup; resolve the journal scope instead.
            scope = journal_scope(request)
            profile = scope.get("profile") if scope else None
        if profile:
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
    parameters = task_parameters(route, request)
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
