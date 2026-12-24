# SPDX-License-Identifier: MIT
"""Advisory main router for Scientific PPT Illustration.

The router is a fast planning layer. It selects likely existing workflows and
returns the complete catalog matches needed to compose a task. It never blocks
an agent from inspecting or combining other capabilities.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

from cli_runtime import configure_utf8_output

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from query_capabilities import (  # noqa: E402
    _summary,
    discover,
    read_catalog,
    route_task,
)
from route_support import assess_route  # noqa: E402


ROUTES = (
    {
        "route": "research_talk",
        "patterns": ("组会汇报", "文献汇报", "学术汇报", "开题汇报", "答辩汇报"),
        "primary": "scripts/research_talk.py",
        "documents": ("references/research-talk.md",),
        "secondary": ("scripts/academic_talk.py",),
        "verification": "review", "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": False, "capability_ids": (), "priority": 1,
    },
    {
        "route": "manuscript_lint",
        "patterns": ("manuscript lint", "论文格式检查", "论文编号检查"),
        "primary": "scripts/manuscript_lint.py",
        "documents": ("references/manuscript-semantics-lint.md",),
        "secondary": ("scripts/manuscript_semantics.py", "scripts/manuscript_review.py"),
        "verification": "review", "required_mode": "metadata_or_manual",
        "forbid_full_slide_picture": False, "capability_ids": (), "priority": 5,
    },
    {
        "route": "field_panels",
        "patterns": ("neb", "流线", "矢量场", "多物理场"),
        "primary": "scripts/visual_fields.py:run",
        "documents": ("references/visual-fields.md",),
        "secondary": ("scripts/origin_figures.py", "scripts/neb_projection.py"),
        "verification": "scientific", "required_mode": "rendered_or_hybrid",
        "forbid_full_slide_picture": False, "capability_ids": ("C030",), "priority": 3,
    },
    {
        "route": "microscopy",
        "patterns": ("显微图", "micrograph", "EDS mapping"),
        "primary": "scripts/visual_micro.py:run",
        "documents": ("references/visual-micro.md", "references/micrograph-scale.md"),
        "secondary": ("scripts/micrograph_scale.py",),
        "verification": "scientific", "required_mode": "hybrid",
        "forbid_full_slide_picture": False, "capability_ids": ("C119",), "priority": 2,
    },
    {
        "route": "native_scene",
        "patterns": ("site_views", "原生场景", "visual scenes", "site-mechanism"),
        "primary": "scripts/visual_scenes.py:run",
        "documents": ("references/visual-scenes.md",),
        "secondary": ("scripts/origin_figures.py",),
        "verification": "review",
        "required_mode": "native",
        "forbid_full_slide_picture": True,
        "capability_ids": (),
        "priority": 2,
    },
    {
        "route": "reference_figure_reconstruction",
        "patterns": (
            "参考附件ppt", "根据附件ppt重绘", "照参考图重绘", "按参考图重绘",
            "图稿不像", "保留原图构图", "参考图重建", "科研图复刻",
        ),
        "primary": "scripts/figure_reconstruction.py",
        "documents": ("references/reference-reproduction.md",),
        "secondary": (
            "scripts/figure_styles.py", "scripts/figure_panels.py",
            "scripts/paper_series.py",
        ),
        "verification": "review",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C041",),
        "priority": 3,
    },
    {
        "route": "localized_style_edit",
        "patterns": (
            "按填充模型", "空间填充", "cpk颜色", "jmol颜色", "统一元素颜色",
            "改原子颜色", "只改颜色", "只改基底颜色", "只改分子颜色",
            "保留三维效果重新配色", "保留三维效果改色", "材料颜色", "批量改色",
        ),
        "primary": "scripts/edit_native.py",
        "documents": ("references/local-editing.md", "references/semantic-palette.md"),
        "secondary": ("scripts/figure_styles.py", "scripts/semantic_palette.py"),
        "verification": "review",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C117",),
        "priority": 2,
    },
    {
        "route": "style_audit",
        "patterns": (
            "检查配色", "检查颜色", "配色是否统一", "颜色是否统一",
            "检查字体和线宽", "检查字体线宽", "视觉一致性检查",
        ),
        "primary": "scripts/figure_styles.py",
        "documents": ("references/semantic-palette.md", "references/manuscript-visual-semantics.md"),
        "secondary": ("scripts/semantic_palette.py", "scripts/document_audit.py"),
        "verification": "review",
        "required_mode": "metadata_or_manual",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C123", "C125", "C126"),
        "priority": 3,
    },
    {
        "route": "figure_local_revision",
        "patterns": (
            "修改 figure", "只修改图稿", "仅修改图稿", "只改图稿", "只改图",
            "修改单个面板", "只修改一个面板", "局部修改图稿",
        ),
        "primary": "scripts/figure_revision.py",
        "documents": ("references/paper-series.md", "references/local-editing.md"),
        "secondary": ("scripts/edit_native.py", "scripts/panel_refresh.py"),
        "verification": "native",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C118",),
        "priority": 3,
    },
    {
        "route": "figure_reflow",
        "patterns": (
            "重新排列figure", "重新排列图", "调整子图顺序", "多面板组图",
            "整理面板", "整理组图", "整理图表", "重新组织组图", "重新组织图表",
            "图稿重排", "重新分栏",
            "面板间距", "出版排版", "按印刷字号调整",
        ),
        "primary": "scripts/figure_reflow.py",
        "documents": ("references/local-editing.md", "references/evidence-layout.md"),
        "secondary": ("scripts/figure_panels.py", "scripts/figure_styles.py", "scripts/evidence_layout.py"),
        "verification": "review",
        "required_mode": "native",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C116", "C124"),
        "priority": 1,
    },
    {
        "route": "word_document_revision",
        "patterns": (
            "图表目录", "整理图表目录", "更新图表目录", "图号和表号",
            "题注和交叉引用", "交叉引用", "原生 omml", "word 公式", "三线表",
            "word 化学式", "word 上下标",
        ),
        "primary": "scripts/manuscript_objects.py",
        "documents": ("references/scientific-review.md", "references/document-audit.md"),
        "secondary": ("scripts/manuscript_review.py", "scripts/office_documents.py"),
        "verification": "review",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C016",),
        "priority": 3,
    },
    {
        "route": "scientific_text_formatting",
        "patterns": (
            "化学式", "上下标", "价态", "电荷格式", "晶面格式", "同位素格式",
            "科学符号格式", "原生上下标",
        ),
        "primary": "scripts/chemistry.py",
        "documents": ("references/chemistry.md", "references/scientific-review.md"),
        "secondary": ("scripts/manuscript_objects.py", "scripts/office_documents.py"),
        "verification": "review",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C016",),
        "priority": 2,
    },
    {
        "route": "scientific_data_plot",
        "patterns": (
            "误差棒", "误差条", "整理实验数据", "数据整理成图", "科学数据图",
            "统计数据绘图", "数据绘图", "读取 excel 生成图表", "读取表格生成图表",
        ),
        "primary": "scripts/origin_figures.py",
        "documents": ("references/origin-figures.md", "references/origin-curves.md"),
        "secondary": ("scripts/origin_analysis.py", "scripts/semantic_palette.py"),
        "verification": "scientific",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C017",),
        "priority": 1,
    },
    {
        "route": "document_comparison",
        "patterns": (
            "比较两个 ppt", "比较两版 ppt", "比较两个 powerpoint", "对象变化",
            "版本比较", "比较两版 word", "比较文档变化",
        ),
        "primary": "scripts/presentation_compare.py",
        "documents": ("references/document-audit.md",),
        "secondary": ("scripts/manuscript_objects.py", "scripts/document_audit.py"),
        "verification": "review",
        "required_mode": "metadata_or_manual",
        "forbid_full_slide_picture": False,
        "capability_ids": (),
        "priority": 2,
    },
    {
        "route": "review_response_mapping",
        "patterns": (
            "审稿意见", "审稿意见映射", "修订清单", "待人工确认的修订",
            "reviewer comments", "review response",
        ),
        "primary": "scripts/manuscript_objects.py",
        "documents": ("references/scientific-review.md",),
        "secondary": ("scripts/scientific_review.py", "scripts/document_audit.py"),
        "verification": "review",
        "required_mode": "metadata_or_manual",
        "forbid_full_slide_picture": False,
        "capability_ids": (),
        "priority": 2,
    },
    {
        "route": "experimental_device_scene",
        "patterns": (
            "h 型电解池", "h型电解池", "h-cell", "电解池装置", "实验装置",
            "流动池", "反应器示意",
        ),
        "primary": "scripts/scientific_components.py",
        "documents": ("references/glassware.md",),
        "secondary": ("scripts/dimension_annotations.py", "scripts/scene_optical.py"),
        "verification": "review",
        "required_mode": "native",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C091",),
        "priority": 2,
    },
    {
        "route": "paper_linked_revision",
        "patterns": (
            "同步更新论文图稿", "正文si和ppt", "正文和si联动", "同步正文和si",
            "同步正文与si", "图稿联动", "论文级换图", "同步替换图", "同步正文图片",
            "替换正文图片", "更新局部图版", "换掉右侧面板",
        ),
        "primary": "scripts/paper_series.py",
        "documents": ("references/paper-series.md", "references/manuscript-workflow.md"),
        "secondary": ("scripts/figure_revision.py", "scripts/panel_refresh.py"),
        "verification": "native",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C118",),
        "priority": 2,
    },
    {
        "route": "entity_provenance",
        "patterns": (
            "科研实体", "实体身份", "统一身份", "同一对象", "样品名映射",
            "别名冲突", "来源绑定", "对象语义", "样品身份", "对象身份", "语义身份", "语义歧义",
        ),
        "primary": "scripts/scientific_entity_graph.py",
        "documents": ("references/workflow-execution.md",),
        "secondary": ("scripts/scientific_entities.py", "scripts/entity_source_scanner.py", "scripts/semantic_registry.py"),
        "verification": "review",
        "required_mode": "metadata_or_manual",
        "forbid_full_slide_picture": False,
        "capability_ids": (),
        "priority": 4,
    },
    {
        "route": "paper_visual_consistency",
        "patterns": (
            "全文图稿统一", "统一全文图稿", "全文图稿配色统一", "统一全文图稿配色",
            "全文配色统一", "跨figure统一配色", "跨图统一配色",
            "整篇论文视觉统一", "论文图稿风格统一", "统一所有figure的样式",
            "统一全文图表字体", "整篇图稿样式", "跨图同步配色",
        ),
        "primary": "scripts/semantic_palette.py",
        "documents": ("references/semantic-palette.md", "references/manuscript-visual-semantics.md"),
        "secondary": ("scripts/paper_series.py", "scripts/figure_styles.py", "scripts/manuscript_visual_semantics.py"),
        "verification": "review",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C123", "C125", "C126"),
        "priority": 2,
    },
    {
        "route": "publication_pdf_review",
        "patterns": (
            "投稿pdf检查", "投稿pdf质量", "检查导出pdf", "检查导出的pdf",
            "word导出pdf检查", "ppt导出pdf检查", "pdf印刷质量", "检查pdf字体",
            "检查pdf矢量图", "pdf图像分辨率",
        ),
        "primary": "scripts/paper_pdf_review.py",
        "documents": ("references/figure-print.md", "references/export-policy.md"),
        "secondary": ("scripts/figure_pdf.py", "scripts/figure_print.py", "scripts/document_audit.py"),
        "verification": "review",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C075",),
        "priority": 2,
    },
    {
        "route": "path_text_edit",
        "patterns": (
            "沿折线", "沿路径", "路径文字", "文字沿路径", "曲线路径排布文字",
            "可编辑路径文字", "沿线标签", "沿指定曲线", "沿曲线",
        ),
        "primary": "scripts/path_text.py",
        "documents": ("references/path-text.md",),
        "secondary": ("scripts/edit_native.py", "scripts/semantic_registry.py"),
        "verification": "review",
        "required_mode": "native",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C057",),
        "priority": 1,
    },
    {
        "route": "vesta_batch_si",
        "patterns": (
            "吸附构型排入si", "多个构型排入si", "批量构型", "vesta批量",
            "按位点分组", "Supporting Information", "supporting information",
        ),
        "primary": "scripts/vesta_plan.py",
        "documents": ("references/vesta-si.md",),
        "secondary": ("scripts/vesta_si.py", "scripts/vesta_revise.py"),
        "verification": "scientific",
        "required_mode": "hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C115",),
        "priority": 1,
    },
    {
        "route": "rendered_3d_scene",
        "patterns": ("三维构型", "真实材质", "环境光照", "等值面", "复杂三维"),
        "primary": "scripts/rendered_scientific_3d.py:render_scientific_3d_png",
        "documents": ("references/rendered-3d.md",),
        "secondary": ("scripts/scientific_lighting.py", "scripts/scene_rendered_structures.py"),
        "verification": "scientific",
        "required_mode": "rendered_or_hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C113",),
        "priority": 1,
    },
    {
        "route": "origin_curve_analysis",
        "patterns": ("tafel", "lsv", "cv", "eis", "xps分峰", "origin曲线"),
        "primary": "scripts/origin_figures.py",
        "documents": ("references/origin-figures.md", "references/origin-research.md"),
        "secondary": ("scripts/origin_analysis.py", "scripts/semantic_palette.py"),
        "verification": "scientific",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C017",),
        "priority": 1,
    },
    {
        "route": "organic_mechanism",
        "patterns": ("hat", "pcet", "夺氢机理", "电子箭头", "有机反应机理", "smiles"),
        "primary": "scripts/organic_arrows.py:render_mechanism",
        "documents": ("references/organic-electrons.md", "references/organic-synthesis.md"),
        "secondary": ("scripts/organic_routes.py", "scripts/organic_synthesis.py"),
        "verification": "scientific",
        "required_mode": "native",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C069",),
        "priority": 1,
    },
    {
        "route": "organic_synthesis_route",
        "patterns": (
            "天然产物多步全合成", "多步全合成路线", "天然产物全合成",
            "全合成路线", "合成路线", "synthetic route", "total synthesis",
        ),
        "primary": "scripts/organic_routes.py:render_routes",
        "documents": ("references/organic-synthesis.md",),
        "secondary": ("scripts/organic_synthesis.py", "scripts/chemical_layout.py"),
        "verification": "review",
        "required_mode": "native",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C069",),
        "priority": 2,
    },
    {
        "route": "graphical_abstract",
        "patterns": ("graphical abstract", "图文摘要"),
        "primary": "scripts/graphical_abstract.py",
        "documents": ("references/graphical-abstract.md",),
        "secondary": ("scripts/figure_panels.py", "scripts/semantic_palette.py"),
        "verification": "review",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C122",),
        "priority": 1,
    },
)

_NEGATIONS = {
    "reference_figure_reconstruction": ("不重绘", "不要重绘", "无需重绘", "不需要重绘"),
    "localized_style_edit": ("不改颜色", "不要改颜色", "无需改色", "不需要改色"),
    "figure_reflow": ("不重排", "不要重排", "保持原布局", "不改变布局"),
    "paper_linked_revision": ("不同步", "不要同步", "无需同步", "不需要同步", "不联动", "不要联动", "不更新正文", "不要更新正文", "不动正文", "不修改正文", "不要修改正文", "仅修改图稿", "只修改图稿"),
}

_CONTRACT_ROUTES = frozenset({
    "reference_figure_reconstruction", "localized_style_edit", "figure_reflow",
    "paper_linked_revision", "paper_visual_consistency", "article_figure_workflow",
    "publication_pdf_review", "scientific_ppt_illustration",
})


def _normalise(value: str) -> tuple[str, str]:
    value = unicodedata.normalize("NFKC", value).casefold().strip()
    return value, "".join(value.split())


def _present(pattern: str, source: str, compact: str) -> bool:
    pattern, packed = _normalise(pattern)
    if pattern.isascii() and any(char.isalnum() for char in pattern):
        return re.search(r"(?<![a-z0-9])" + re.escape(pattern) + r"(?![a-z0-9])", source) is not None
    return pattern in source or (packed and packed in compact)


def _route_summary(item, hits, score):
    return {
        "route": item["route"],
        "confidence": "high" if score >= 800 else "medium",
        "score": score,
        "primary": item["primary"],
        "secondary": list(item["secondary"]),
        "documents": list(item["documents"]),
        "matched_triggers": hits,
        "required_mode": item["required_mode"],
        "verification": item["verification"],
        "forbid_full_slide_picture": item["forbid_full_slide_picture"],
        "capability_ids": list(item.get("capability_ids", ())),
        "iteration_entry": "scripts/iteration_preview.py",
        "performance_mode": "cached_batch_preview",
        "performance_policy": "批量修改后用一次缓存预览，最终交付前再做一次完整 PowerPoint 验收",
        "contract_entry": "scripts/figure_task_contract.py",
        "contract_policy": "先冻结来源、范围、不可变视觉约束、面板语义和验收门禁，再开始编辑",
        "contract_required": item["route"] in _CONTRACT_ROUTES,
    }


def _signal_ids(text):
    source, compact = _normalise(text)
    signals = {
        "C113": ("三维", "材质", "光照", "遮挡", "透明等值面", "pbr", "ssao", "3d"),
        "C115": ("构型", "poscar", "contcar", "vesta"),
        "C116": ("子图顺序", "阅读顺序", "面板间距", "重新分栏", "plot frames", "paired controls"),
        "C057": ("路径文字", "沿折线", "沿路径", "曲线路径", "流路标签", "path text"),
        "C017": ("tafel", "lsv", "cv", "eis", "xps", "origin", "xrd"),
        "C069": ("hat", "pcet", "夺氢", "全合成", "smiles", "电子箭头"),
    }
    result = []
    for identity, terms in signals.items():
        if any(_present(term, source, compact) for term in terms):
            result.append(identity)
    return result


def _catalog_matches(text, *, limit=8):
    catalog = read_catalog()
    rows = discover(catalog, text, prioritize_query=True)
    signal_ids = _signal_ids(text)
    rows.sort(key=lambda row: signal_ids.index(row["id"]) if row["id"] in signal_ids else len(signal_ids))
    output = []
    for row in rows[:limit]:
        terms = row.get("matched_terms", []) or text.casefold().split()
        match = _summary(row, terms)
        if not match.get("entry"):
            command = match.get("command", "").split()
            if len(command) > 1 and (command[1].endswith(".py") or ".py:" in command[1]):
                match["entry"] = command[1]
            elif match.get("implementation"):
                match["entry"] = match["implementation"][0]
        output.append(match)
    return output, {row["id"]: row.get("aliases", []) for row in catalog}


def _catalog_fallback(query_text, constraints, matches):
    # A shared capability ID is not enough to infer a specialized operation.
    by_capability = {}
    for item in ROUTES:
        for capability in item.get("capability_ids", ()):
            by_capability.setdefault(capability, []).append(item)
    blocked_routes = {name for name, phrases in _NEGATIONS.items() if set(phrases) & set(constraints)}
    signals = _signal_ids(query_text)
    if "C115" not in signals:
        blocked_routes.add("vesta_batch_si")
    if "C069" not in signals:
        blocked_routes.add("organic_mechanism")
    if not any(word in query_text.casefold() for word in ("同步", "联动", "替换", "换图", "refresh")):
        blocked_routes.update(("paper_linked_revision", "figure_local_revision"))
    suggestions = []
    for rank, row in enumerate(matches[:8]):
        choices = by_capability.get(row.get("id"), [])
        if len(choices) != 1 or choices[0]["route"] in blocked_routes:
            continue
        item = choices[0]
        if item["route"] in {"publication_pdf_review", "path_text_edit", "graphical_abstract"}:
            continue
        hits = list(row.get("matched_terms", []))[:6]
        score = max(100, 800 - rank * 35)
        suggestions.append(_route_summary(item, hits, score))
    if not suggestions:
        return None
    primary = suggestions[0]
    result = {
        "matched": True,
        "advisory": True,
        "query": query_text,
        "route": primary["route"],
        "primary": primary["primary"],
        "entry": primary["primary"],
        "secondary": primary["secondary"],
        "documents": primary["documents"],
        "matched_triggers": primary["matched_triggers"],
        "required_mode": primary["required_mode"],
        "verification": primary["verification"],
        "forbid_full_slide_picture": primary["forbid_full_slide_picture"],
        "capability_ids": primary["capability_ids"],
        "iteration_entry": "scripts/iteration_preview.py",
        "performance_mode": "cached_batch_preview",
        "performance_policy": "批量修改后用一次缓存预览，最终交付前再做一次完整 PowerPoint 验收",
        "contract_entry": "scripts/figure_task_contract.py",
        "contract_policy": "先冻结来源、范围、不可变视觉约束、面板语义和验收门禁，再开始编辑",
        "contract_required": primary["route"] in _CONTRACT_ROUTES,
        "constraints": sorted(set(constraints)),
        "suggestions": suggestions,
        "matches": matches,
        "load_order": ["task_router.py", "query_capabilities.py", primary["primary"], *primary["documents"]],
        "instruction": "这是由完整能力目录推导的组合工作流建议，不是能力限制。请继续查看所有相关能力与限制，再复用已有入口。",
    }
    return result

def _local_route(query_text, matches, aliases):
    source, compact = _normalise(query_text)
    candidates = []
    constraints = []
    # Composite document-link requests must win over isolated SI/VESTA terms.
    # This uses semantic groups so punctuation and word order do not change the
    # route, while a plain Word/PDF formatting request remains on its own path.
    document_terms = ("正文", "si", "supporting information", "word", "汇报", "talk")
    artwork_terms = ("figure", "图", "图稿", "面板", "ppt", "图版")
    action_terms = ("同步", "联动", "替换", "更新", "修改", "换图")
    positive_actions = re.sub(
        r"(?:不需要|不要|无需|禁止|不)(?:" + "|".join(action_terms) + ")", "", compact)
    link_negations = _NEGATIONS["paper_linked_revision"]
    comparing = any(term in compact for term in ("比较", "版本对比", "版本差异", "compare"))
    word = any(term in compact for term in ("word", "docx"))
    ppt = any(term in compact for term in ("ppt", "powerpoint"))
    pdf = _present("pdf", source, compact)
    checking = any(term in compact for term in ("检查", "核查", "审查", "lint", "校对"))
    plotting = any(term in compact for term in ("绘", "画", "图", "谱", "曲线", "plot", "figure"))
    techniques = [a for a in aliases["C017"] + aliases["C121"]
                  if a.isascii() and a.casefold() not in {"origin", "originpro", "opju", "fe"}
                  and _present(a, source, compact)]
    chemistry = [a for a in aliases["C069"] if _present(a, source, compact)]
    if (not comparing and not any(word in source for word in ("重绘", "复刻", "参考", "文章", "题注", "图表目录", "交叉引用", "图注"))
            and any(_present(term, source, compact) for term in document_terms)
            and any(_present(term, source, compact) for term in artwork_terms)
            and any(term in positive_actions for term in action_terms)
            and not any(_present(term, source, compact) for term in link_negations)):
        item = next(row for row in ROUTES if row["route"] == "paper_linked_revision")
        hit = ["composite_document_link"]
        return {
            "matched": True,
            "advisory": True,
            "query": query_text,
            "route": item["route"],
            "primary": item["primary"],
            "entry": item["primary"],
            "secondary": list(item["secondary"]),
            "documents": list(item["documents"]),
            "matched_triggers": hit,
            "required_mode": item["required_mode"],
            "verification": item["verification"],
            "forbid_full_slide_picture": item["forbid_full_slide_picture"],
            "constraints": [],
            "suggestions": [_route_summary(item, hit, item["priority"] * 1000 + 1)],
            "matches": matches,
            "capability_ids": list(item.get("capability_ids", ())),
            "iteration_entry": "scripts/iteration_preview.py",
            "performance_mode": "cached_batch_preview",
            "performance_policy": "批量修改后用一次缓存预览，最终交付前再做一次完整 PowerPoint 验收",
            "contract_entry": "scripts/figure_task_contract.py",
            "contract_policy": "先冻结来源、范围、不可变视觉约束、面板语义和验收门禁，再开始编辑",
            "contract_required": True,
            "load_order": ["task_router.py", "query_capabilities.py", item["primary"], *item["documents"]],
            "instruction": "这是按数据域组合识别出的论文联动建议，仍需核对注册 manifest、面板绑定和宿主边界。",
        }, constraints
    for order, item in enumerate(ROUTES):
        # Document structure requests use the Word entry even when they contain
        # the broad phrase “整理图表”. Keep that phrase available for genuine
        # figure reflow and exclude only the document-specific context.
        if (item["route"] == "figure_reflow"
                and any(word in source for word in ("word", "目录", "题注", "交叉引用"))):
            continue
        negations = [phrase for phrase in _NEGATIONS.get(item["route"], ())
                     if _present(phrase, source, compact)]
        constraints.extend(negations)
        hits = [pattern for pattern in item["patterns"] if _present(pattern, source, compact)]
        if item["route"] == "manuscript_lint" and checking and not pdf and not comparing and (
                word or "论文" in compact or "正文" in compact or "补充材料" in compact
                or _present("si", source, compact) or "supportinginformation" in compact) and any(term in compact for term in (
                    "编号", "引用", "题注", "图号", "表号", "格式", "单位", "图注")):
            hits = ["document_lint"]
        if item["route"] == "publication_pdf_review" and pdf and checking:
            hits = ["pdf_checks"]
            item = dict(item, priority=8)
        if item["route"] == "figure_local_revision" and "figure" in compact and "修改" in compact:
            hits.append("figure_edit")
        if item["route"] == "entity_provenance" and "实体" in compact and "映射" in compact:
            hits.append("entity_map")
        if item["route"] == "document_comparison" and comparing and (word or ppt):
            hits = ["compare_documents"]
            item = dict(item, priority=10)
            if word and not ppt:
                item["primary"] = "scripts/manuscript_objects.py"
        if item["route"] == "word_document_revision" and not checking and not comparing and (
                word or "题注" in compact or "表号" in compact) and any(
                token in compact for token in ("题注", "图注", "公式", "化学式", "上下标", "表号", "omml")):
            hits = ["word_structure"]
            item = dict(item, priority=6)
        if item["route"] == "experimental_device_scene" and "h型池" in compact:
            hits.append("H-cell")
        if item["route"] == "native_scene" and "双位点" in compact and any(
                token in compact for token in ("示意", "机理图", "迁移", "假设")):
            hits.append("site_views")
        if item["route"] == "organic_mechanism" and chemistry and not hits:
            hits = chemistry
        if item["route"] == "organic_mechanism" and not any(
                word in compact for word in ("hat", "pcet", "机理", "电子", "箭头")):
            item = dict(item, primary="scripts/organic_synthesis.py:build", priority=0)
        if item["route"] == "scientific_data_plot" and plotting and not checking and (
                techniques or _present("nyquist", source, compact) or "excel" in compact or "光谱" in compact or "产率" in compact):
            hits = techniques or ["data_plot"]
            item = dict(item, priority=5 if not set(techniques) & {"LSV", "CV", "EIS", "Tafel"} else 0)
        if item["route"] == "localized_style_edit" and "原子" in compact and "#" in compact:
            hits.append("atom_rgb")
        if item["route"] == "figure_reflow" and any(k in compact for k in ("面板", "figure", "组图")) and any(
                k in compact for k in ("交换位置", "排成", "重排", "重新排", "阅读顺序")):
            hits.append("panel_layout")
            item = dict(item, priority=3)
        if item["route"] == "paper_visual_consistency" and "视觉编码" in compact:
            hits.append("visual_encoding")
            item = dict(item, priority=5)
        if hits and not negations:
            score = item["priority"] * 1000 + max(len(_normalise(pattern)[0]) for pattern in hits) * 100 + len(hits)
            candidates.append((score, -order, item, hits))
    if not candidates:
        return None, constraints
    candidates.sort(key=lambda value: (value[0], value[1]), reverse=True)
    suggestions = [_route_summary(item, hits, score) for score, _, item, hits in candidates]
    primary = suggestions[0]
    result = {
        "matched": True,
        "advisory": True,
        "query": query_text,
        "route": primary["route"],
        "primary": primary["primary"],
        "entry": primary["primary"],
        "secondary": primary["secondary"],
        "documents": primary["documents"],
        "matched_triggers": primary["matched_triggers"],
        "required_mode": primary["required_mode"],
        "verification": primary["verification"],
        "forbid_full_slide_picture": primary["forbid_full_slide_picture"],
        "constraints": sorted(set(constraints)),
        "suggestions": suggestions,
        "matches": matches,
        "capability_ids": primary["capability_ids"],
        "iteration_entry": "scripts/iteration_preview.py",
        "performance_mode": "cached_batch_preview",
        "performance_policy": "批量修改后用一次缓存预览，最终交付前再做一次完整 PowerPoint 验收",
        "contract_entry": "scripts/figure_task_contract.py",
        "contract_policy": "先冻结来源、范围、不可变视觉约束、面板语义和验收门禁，再开始编辑",
        "contract_required": primary["route"] in _CONTRACT_ROUTES,
        "load_order": ["task_router.py", "query_capabilities.py", primary["primary"], *primary["documents"]],
        "instruction": "这是组合工作流建议，不是能力限制。先查询完整能力目录，再按所有相关建议组合已有入口。未完成查询前不要手写替代脚本。",
    }
    return result, constraints


def route(text: str) -> dict:
    """Return an advisory plan while preserving the full catalog discovery path."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("query must be nonempty text")

    # Explicit attachment wording has a legacy figure_reconstruction entry that
    # remains useful for existing callers. The maintained route_task handles
    # generic high-risk reference redraws before ordinary reflow matching.
    source, compact = _normalise(text)
    explicit_attachment = any(_present(term, source, compact) for term in
                              ("参考附件ppt", "根据附件ppt重绘", "照参考图重绘", "按参考图重绘"))
    matches, aliases = _catalog_matches(text)
    if "chemdraw" in compact and any(word in compact for word in ("改", "替换", "颜色", "edit", "recolor")):
        return assess_route({
            "route": "chemdraw_revision", "matched": True, "advisory": True,
            "entry": "scripts/chemdraw_update.py", "primary": "scripts/chemdraw_update.py",
            "documents": ["references/chemdraw-ole.md"], "matches": matches,
            "suggestions": [], "capability_ids": ["C069"], "required_mode": "hybrid",
            "load_order": ["task_router.py", "query_capabilities.py", "scripts/chemdraw_update.py"],
        }, text)
    local, constraints = _local_route(text, matches, aliases)
    top = route_task(text)
    if not explicit_attachment and top.get("route") != "scientific_ppt_illustration":
        # A plain reflow request with a negated redraw/color condition should
        # remain a reflow plan. High-risk article/reference wording keeps the
        # maintained reconstruction route as primary.
        high_risk_words = ("重绘", "复刻", "参考", "文章", "论文", "附件", "pptskill")
        if local is not None and local.get("route") == "figure_reflow" and not any(word in source for word in high_risk_words):
            return assess_route(local, text)
        result = dict(top)
        result["query"] = text
        result["advisory"] = True
        result["entry"] = result.get("entry", result.get("primary", "scripts/query_capabilities.py"))
        result["primary"] = result["entry"]
        result["matches"] = matches
        ref_summary = {
            "route": "reference_figure_reconstruction",
            "confidence": "high",
            "score": 3000,
            "primary": "scripts/reference_reconstruction.py",
            "secondary": ["scripts/reference_relations.py", "scripts/reference_feedback.py"],
            "documents": ["references/figure-reconstruction.md"],
            "matched_triggers": top.get("matched_terms", []),
            "required_mode": "native_or_hybrid",
            "verification": "review",
            "forbid_full_slide_picture": True,
            "capability_ids": ["C128"],
        }
        if top["route"] == "image_placement":
            ref_summary = dict(top, primary=top["entry"], capability_ids=["C122"])
        result.update(matched=True, capability_ids=ref_summary["capability_ids"],
                      documents=ref_summary.get("documents", []))
        local_suggestions = local.get("suggestions", []) if local is not None else []
        result["suggestions"] = [ref_summary] + [item for item in local_suggestions
                                                   if item.get("route") != ref_summary["route"]]
        result["constraints"] = sorted(set(constraints))
        result["load_order"] = ["task_router.py", "query_capabilities.py", result["entry"]]
        result["iteration_entry"] = "scripts/iteration_preview.py"
        result["performance_mode"] = "cached_batch_preview"
        result["performance_policy"] = "批量修改后用一次缓存预览，最终交付前再做一次完整 PowerPoint 验收"
        result["contract_entry"] = "scripts/figure_task_contract.py"
        result["contract_policy"] = "先冻结来源、范围、不可变视觉约束、面板语义和验收门禁，再开始编辑"
        result["contract_required"] = True
        result["instruction"] = "这是高风险任务的主入口建议，不是能力限制。继续查看 matches 后组合其他已有入口。"
        return assess_route(result, text)

    if local is not None:
        return assess_route(local, text)

    fallback = _catalog_fallback(text, constraints, matches)
    if fallback is not None:
        return assess_route(fallback, text)
    return assess_route({
        "matched": False,
        "query": text,
        "advisory": True,
        "confidence": "low",
        "constraints": sorted(set(constraints)),
        "suggestions": [],
        "matches": matches,
        "next": "python scripts/query_capabilities.py --query <request> --limit 8",
        "load_order": ["task_router.py", "query_capabilities.py"],
        "iteration_entry": "scripts/iteration_preview.py",
        "performance_mode": "cached_batch_preview",
        "performance_policy": "批量修改后用一次缓存预览，最终交付前再做一次完整 PowerPoint 验收",
        "contract_entry": "scripts/figure_task_contract.py",
        "contract_policy": "先冻结来源、范围、不可变视觉约束、面板语义和验收门禁，再开始编辑",
        "contract_required": False,
        "instruction": "路由未给出高置信建议时继续查询完整能力目录，不要据此判断项目不支持该任务。",
    }, text)


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", nargs="?", help="natural-language scientific drawing request")
    parser.add_argument("--query", dest="query", help="alias for request")
    args = parser.parse_args(argv)
    request = args.query or args.request
    if not request:
        parser.error("a request is required")
    print(json.dumps(route(request), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
