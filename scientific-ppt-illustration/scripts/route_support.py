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
        "host_boundary": "VESTA rendering and Office round-trip are host-specific",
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
    "figure_reflow": {
        "implementation_status": "workflow",
        "required_inputs": ["PPTX source", "panel identities or selectors", "target columns/layout", "preserve constraints"],
        "produces": ["reflowed candidate PPTX", "layout report"],
        "host_boundary": "layout structure can be checked, while final PowerPoint appearance needs review",
        "execution": "metadata-driven native reflow",
        "evidence_level": "bounded native reflow evidence",
        "missing_defaults": ["PPTX path", "panel map", "layout target"],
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
        "produces": ["palette proposal", "binding and review report"],
        "host_boundary": "palette planning does not automatically modify every host object",
        "execution": "deterministic palette and explicit binding plan",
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
        "required_inputs": ["reference image/deck", "panel/object inventory", "approved reconstruction plan"],
        "produces": ["Native or Hybrid PPTX", "split-editable audit and preview"],
        "host_boundary": "visual equivalence and complex 3-D/image content require review",
        "execution": "plan-first reconstruction with explicit object boundaries",
        "evidence_level": "bounded reconstruction cases",
        "missing_defaults": ["reference file", "panel inventory", "approved object plan"],
    },
    "rendered_3d_scene": {
        "implementation_status": "partial",
        "required_inputs": ["structure/field source", "render settings", "delivery mode"],
        "produces": ["rendered 3-D image plus editable annotations"],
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
    return [name for name, terms in _DOMAIN_PATTERNS if any(term in source for term in terms)]


def _provided_markers(request: str) -> set[str]:
    source = str(request or "").casefold()
    markers: set[str] = set()
    if re.search(r"(?:[a-z]:\\|/|\\|\.(?:csv|xlsx|opju|pptx|docx|pdf|vesta|cif|xyz|cube|cdx|svg|emf))", source):
        markers.add("source_path")
    if any(word in source for word in ("给定", "提供", "已有", "我的", "表格", "数据", "文件", "附件", "smiles")):
        markers.add("source_mentioned")
    if any(word in source for word in ("按", "排序", "分组", "绑定", "映射", "样品名", "实体")):
        markers.add("mapping_or_order")
    if any(word in source for word in ("只改", "修改", "改色", "替换", "更新", "画", "绘制", "生成", "排版")):
        markers.add("operation")
    if any(word in source for word in ("颜色", "色标", "线型", "点型", "范围", "归一化", "阈值", "单位")):
        markers.add("visual_parameters")
    return markers


def assess_route(result: dict[str, Any], request: str) -> dict[str, Any]:
    """Attach an honest execution boundary to a router result."""
    route = str(result.get("route") or "scientific_ppt_illustration")
    spec = ROUTE_SUPPORT.get(route, ROUTE_SUPPORT["scientific_ppt_illustration"])
    markers = _provided_markers(request)
    missing = list(spec["missing_defaults"])
    if "source_mentioned" in markers or "source_path" in markers:
        missing = [item for item in missing if item not in {"source path", "source file", "structure source", "reference file", "PPTX path", "PDF path"}]
    if "mapping_or_order" in markers:
        missing = [item for item in missing if item not in {"group/order manifest", "CSV order or grouping", "panel map", "per-host bindings", "explicit entity binding"}]
    if "operation" in markers:
        missing = [item for item in missing if item not in {"requested style", "arrow edits", "approved object plan", "label text"}]
    domains = _domains(request)
    suggestions = result.get("suggestions") or []
    status = str(spec.get("implementation_status", "unknown"))
    support = {
        "route": route,
        "advisory": True,
        "implementation_status": status,
        "composition_required": len(domains) > 1 or len(suggestions) > 1,
        "detected_domains": domains,
        "required_inputs": list(spec["required_inputs"]),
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
