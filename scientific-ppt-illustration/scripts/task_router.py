# SPDX-License-Identifier: MIT
"""Advisory main router for Scientific PPT Illustration.

The router is a fast planning layer. It selects likely existing workflows and
returns the complete catalog matches needed to compose a task. It never blocks
an agent from inspecting or combining other capabilities.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import unicodedata
from collections import OrderedDict
from pathlib import Path

from cli_runtime import configure_utf8_output

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from query_capabilities import (  # noqa: E402
    _summary,
    discover,
    origin_pie_request,
    read_catalog,
    route_constraints,
    route_task,
)
from route_support import (  # noqa: E402
    actionable_text,
    assess_route,
    figure_targets,
    journal_scope,
    request_documents,
    sample_entities,
)

# Kept for cache guards: tests may monkeypatch these module globals to observe
# how many times routing consults the catalog or the high-risk detector.
_ORIGINAL_READ_CATALOG = read_catalog
_ORIGINAL_ROUTE_TASK = route_task


_COORDINATION_TERMS = ("桥联配体", "桥联配合物", "配位几何", "配位示意图", "配位标记",
                       "配位化合物示意图", "bridging ligand", "bridging ligands",
                       "coordination diagram", "coordination geometry")

ROUTES = (
    {
        "route": "journal_guidelines",
        "patterns": ("期刊规范检索", "检索期刊", "生成期刊规范", "解析期刊", "期刊指南提取",
                     "提取期刊", "检索投稿指南", "journal guidelines"),
        "primary": "scripts/journal_guidelines.py",
        "documents": ("references/manuscript-semantics-lint.md",),
        "secondary": ("scripts/manuscript_spec.py",),
        "verification": "review", "required_mode": "metadata_or_manual",
        "forbid_full_slide_picture": False, "capability_ids": ("C126",), "priority": 7,
    },
    {
        "route": "origin_spectra",
        "patterns": ("origin spectra edit", "执行晶面标注", "执行谱图修改"),
        "primary": "scripts/origin_spectra.py",
        "documents": ("references/origin-figures.md",),
        "secondary": ("scripts/origin_figures.py",),
        "verification": "scientific", "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": True, "capability_ids": ("C017",), "priority": 7,
    },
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
        "route": "manuscript_semantics",
        "patterns": ("manuscript semantics",),
        "primary": "scripts/manuscript_semantics.py",
        "documents": ("references/manuscript-semantics-lint.md",),
        "secondary": ("scripts/manuscript_lint.py",),
        "verification": "review", "required_mode": "metadata_or_manual",
        "forbid_full_slide_picture": False, "capability_ids": ("C126",), "priority": 5,
    },
    {
        "route": "manuscript_format",
        "patterns": ("manuscript format styles",),
        "primary": "scripts/manuscript_format.py",
        "documents": ("references/manuscript-semantics-lint.md",),
        "secondary": ("scripts/manuscript_spec.py", "scripts/manuscript_lint.py"),
        "verification": "review", "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": False, "capability_ids": ("C126",), "priority": 5,
    },
    {
        "route": "manuscript_lint",
        "patterns": ("manuscript lint", "论文格式检查", "论文编号检查"),
        "primary": "scripts/manuscript_lint.py",
        "documents": ("references/manuscript-semantics-lint.md",),
        "secondary": ("scripts/manuscript_semantics.py", "scripts/manuscript_review.py"),
        "verification": "review", "required_mode": "metadata_or_manual",
        "forbid_full_slide_picture": False, "capability_ids": ("C126",), "priority": 5,
    },
    {
        "route": "field_panels",
        "patterns": ("neb", "流线", "矢量场", "多物理场"),
        "primary": "scripts/visual_fields.py:run",
        "documents": ("references/visual-fields.md",),
        "secondary": ("scripts/panel_delivery.py", "scripts/origin_figures.py", "scripts/neb_projection.py"),
        "verification": "scientific", "required_mode": "rendered_or_hybrid",
        "forbid_full_slide_picture": False, "capability_ids": ("C030",), "priority": 3,
    },
    {
        "route": "microscopy",
        "patterns": ("显微图", "micrograph", "EDS mapping", "比例尺", "标尺", "scale bar",
                     "放大区域", "晶格条纹"),
        "primary": "scripts/visual_micro.py:run",
        "documents": ("references/visual-micro.md", "references/micrograph-scale.md"),
        "secondary": ("scripts/micrograph_scale.py", "scripts/panel_delivery.py"),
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
            "流动池", "三电极池", "反应器示意",
        ),
        "primary": "scripts/scientific_components.py",
        "documents": ("references/glassware.md", "references/workflow-execution.md"),
        "secondary": ("scripts/visual_scenes.py", "scripts/dimension_annotations.py", "scripts/scene_optical.py"),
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
        "secondary": ("scripts/palette_apply.py", "scripts/paper_series.py", "scripts/figure_styles.py", "scripts/manuscript_visual_semantics.py"),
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
        "secondary": ("scripts/panel_delivery.py", "scripts/scientific_lighting.py", "scripts/scene_rendered_structures.py"),
        "verification": "scientific",
        "required_mode": "rendered_or_hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C113",),
        "priority": 1,
    },
    {
        "route": "origin_curve_analysis",
        "patterns": ("tafel", "lsv", "cv", "eis", "xps分峰", "origin曲线",
                     "分峰", "峰拟合", "分峰拟合", "峰面积", "shirley", "背景扣除", "基线扣除",
                     "drt", "弛豫时间", "arrhenius", "阿伦尼乌斯", "活化能", "火山图",
                     "rietveld", "精修", "tauc", "kubelka", "mott-schottky",
                     "operando", "原位拉曼", "原位红外", "原位xps", "原位xrd", "原位光谱", "原位表征",
                     "sisso", "pca", "主成分", "t-sne", "umap", "自由能", "台阶图",
                     "dos", "pdos", "能带", "eis拟合", "阻抗拟合", "等效电路",
                     "xps拟合", "拟合峰", "残差图", "shap", "gitt", "小波", "wt-exafs",
                     "正态分布", "箱线图", "小提琴图", "raincloud"),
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
        "route": "coordination_diagram",
        "patterns": _COORDINATION_TERMS,
        "primary": "scripts/organic_biomolecules.py:render_biomolecules",
        "documents": ("references/organic-biomolecules.md",),
        "secondary": ("scripts/organic_synthesis.py",),
        "verification": "scientific", "required_mode": "native",
        "forbid_full_slide_picture": True, "capability_ids": ("C069",), "priority": 6,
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
    {
        "route": "figure_print",
        "patterns": (
            "整页导出", "印刷宽度", "投稿图导出", "导出投稿图", "print figures",
            "按宽度导出", "按 mm 导出", "每页导出", "幻灯片导出", "ppt 导出", "pptx 导出",
            "导出投稿", "印刷分辨率",
        ),
        "primary": "scripts/figure_print.py",
        "documents": ("references/figure-print.md", "references/export-policy.md"),
        "secondary": ("scripts/figure_pdf.py", "scripts/origin_figures.py", "scripts/paper_pdf_review.py"),
        "verification": "review",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": False,
        "capability_ids": ("C075",),
        "priority": 2,
    },
    {
        "route": "powerpoint_motion",
        "patterns": (
            "运动路径", "路径动画", "motion path", "motion paths", "添加动画", "加上动画",
            "加入动画", "动画效果", "电子转移动画", "分子运动动画", "科研动画",
        ),
        "primary": "scripts/powerpoint_motion.py",
        "documents": ("references/powerpoint-motion.md",),
        "secondary": ("scripts/edit_native.py", "scripts/office_session.py"),
        "verification": "review",
        "required_mode": "native",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C092",),
        "priority": 2,
    },
)

_CONTRACT_ROUTES = frozenset({
    "figure_source_inspection",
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


def _catalog_matches(text, *, limit=8, top_route=None):
    catalog = read_catalog()
    rows = discover(catalog, text, prioritize_query=True, _top_route=top_route)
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
    # Subject words from a refusal are not permission to guess another edit.
    if constraints:
        return None
    # A shared capability ID is not enough to infer a specialized operation.
    by_capability = {}
    for item in ROUTES:
        for capability in item.get("capability_ids", ()):
            by_capability.setdefault(capability, []).append(item)
    blocked_routes = set()
    signals = _signal_ids(query_text)
    if "C115" not in signals:
        blocked_routes.add("vesta_batch_si")
    if "C069" not in signals:
        blocked_routes.add("organic_mechanism")
    if not any(word in query_text.casefold() for word in ("同步", "联动", "替换", "换图", "refresh")):
        blocked_routes.update(("paper_linked_revision", "figure_local_revision"))
    suggestions = []
    selected = set()
    for rank, row in enumerate(matches[:8]):
        choices = by_capability.get(row.get("id"), [])
        if len(choices) != 1 or choices[0]["route"] in blocked_routes:
            continue
        item = choices[0]
        if item["route"] in selected or item["route"] in {
                "publication_pdf_review", "path_text_edit", "graphical_abstract"}:
            continue
        selected.add(item["route"])
        hits = list(row.get("matched_terms", []))[:6]
        score = max(100, 800 - rank * 35)
        suggestions.append(_route_summary(item, hits, score))
    if not suggestions:
        return None
    return _advice(query_text, suggestions, constraints, matches,
                   "这是由完整能力目录推导的组合工作流建议，不是能力限制。请继续查看所有相关能力与限制，再复用已有入口。")


def _advice(query_text, suggestions, constraints, matches, instruction):
    """Build a consistent envelope for explicit, composite and inferred routes."""
    primary = suggestions[0]
    return {
        **{k: v for k, v in primary.items() if k not in {"score", "confidence"}},
        "matched": True,
        "advisory": True,
        "query": query_text,
        "entry": primary["primary"],
        "constraints": sorted(set(constraints)),
        "suggestions": suggestions,
        "matches": matches,
        "load_order": ["task_router.py", "query_capabilities.py", primary["primary"], *primary["documents"]],
        "instruction": instruction,
    }


def _source_task(compact):
    """Identify internal plot edits before treating Figure/SI as layout or sync."""
    if re.search(r"放大|圈选|取样|图中图|inset", compact) and re.search(
            r"\d(?:ev|kev)?(?:至|到|[-–—~−])\d", compact):
        return "data_window"
    if re.search(r"放大[图窗圆圈框区]|圈住的地方|圈选区|图中图|inset|取样框|小圆标记|取样圈", compact) and re.search(
            r"移|拖|调整|往[上下左右]|位置|圈住|向[上下左右]|近边|选不", compact):
        return "inset"
    if re.search(r"晶面|米勒指数|hkl|衍射峰", compact) and re.search(r"标记|标注|标出|加标", compact):
        return "peak_labels"
    if re.search(r"曲线|线条下|峰下|分峰|谱线", compact) and re.search(r"渐变|填充", compact):
        return "plot_fill"
    if re.search(r"xps|xanes|exafs", compact) and re.search(r"统一|跟随|改色|调整配色", compact):
        return "plot_style"
    if re.search(r"正文|补充材料|(?<![a-z])si(?![a-z])|figure", compact) and re.search(
            r"移动到(?:下面|上面|左边|右边)|太靠近中间", compact):
        return "unspecified_position"
    return None


_MANUSCRIPT_FIGURE = re.compile(
    r"(?<![a-z])(?:figure|fig\.?)\s*s?\d+[a-z]?|图\s*s?\d+[a-z]?", re.I)


def _manuscript_figure_target(compact):
    """A numbered manuscript figure/panel is located before editing its source."""
    source, compacted = _normalise(compact)
    return bool(_MANUSCRIPT_FIGURE.search(compacted)) and bool(
        re.search(r"正文|si|补充材料|supportinginformation|图稿|figure", compacted))


# Origin analysis jobs (`origin_figures analyze` -> `origin_figures.build`):
# peak deconvolution, distribution of relaxation times, Arrhenius activation
# energy, volcano plots, Rietveld refinement, Tauc/Kubelka-Munk, operando maps,
# PCA/SISSO, free-energy steps, DOS/bands, EIS equivalent-circuit fits and
# parity/residual diagrams.  These share the Origin figures entry but consume
# a jobs JSON ({"jobs": [{"id", "mode", "source", ...}]}) instead of figures.
_ORIGIN_ANALYSIS_CUES = re.compile(
    r"分峰|峰拟合|峰面积|解卷积|deconvolut\w*|shirley|背景扣除|基线扣除|"
    r"(?<![a-z0-9])drt(?![a-z0-9])|弛豫时间|(?<![a-z0-9])arrhenius(?![a-z0-9])|阿伦尼乌斯|活化能|"
    r"火山图|(?<![a-z0-9])volcano(?![a-z0-9])|"
    r"(?<![a-z0-9])rietveld(?![a-z0-9])|(?:xrd|衍射|晶体|结构|谱)[^，,。；;]{0,8}精修|精修(?:结构|xrd|衍射)|"
    r"(?<![a-z0-9])tauc(?![a-z0-9])|kubelka|mott[- ]?schottky|"
    r"(?<![a-z0-9])operando(?![a-z0-9])|"
    r"原位(?:拉曼|红外|xps|xrd|光谱|raman|ir|表征|吸收|荧光|电化学|电镜|tem|sem|xanes|测试)|"
    r"(?<![a-z0-9])sisso(?![a-z0-9])|(?<![a-z0-9])pca(?![a-z0-9])|主成分|t-sne|(?<![a-z0-9])umap(?![a-z0-9])|"
    r"自由能|台阶图|"
    r"(?<![a-z0-9])pdos(?![a-z0-9])|(?<![a-z0-9])dos(?![a-z0-9])|能带|"
    r"eis\s*拟合|阻抗拟合|等效电路|xps\s*拟合|拟合峰|残差图|"
    r"(?<![a-z0-9])parity(?![a-z0-9])|(?<![a-z0-9])shap(?![a-z0-9])|(?<![a-z0-9])gitt(?![a-z0-9])|小波|wt[- ]?exafs|"
    r"正态分布|箱线图|小提琴图|raincloud",
    re.I)
_ANALYSIS_NEGATION = re.compile(
    r"(?:不要|别|不用|无需|禁止|不做|不进行|不拟合|不分析)[^，,。；;]{0,8}(?:分峰|拟合|分析|精修|扣除|处理)")


def _journal_blocked(compact):
    """A refused journal instruction is not permission to apply one.

    Negating only a template ("不要模板") keeps the journal rules and is left
    to the library's own template scope flag.
    """
    return re.search(
        r"不要按|不按|不要用|别用|别按|不用该|不用(?!模板)|禁止用|不得用|不采用|不要采用|"
        r"不要参考|不参考|do not use|don't use|instead of",
        compact, re.I) is not None


def _local_route(query_text, matches, aliases, blocked, constraints):
    source, compact = _normalise(query_text)
    candidates = []
    # Composite document-link requests must win over isolated SI/VESTA terms.
    # This uses semantic groups so punctuation and word order do not change the
    # route, while a plain Word/PDF formatting request remains on its own path.
    document_terms = ("正文", "si", "supporting information", "word", "汇报", "talk")
    artwork_terms = ("figure", "图", "图稿", "面板", "ppt", "图版")
    action_terms = ("同步", "联动", "替换", "更新", "修改", "换图")
    positive_actions = re.sub(
        r"(?:不需要|不要|无需|禁止|不)(?:" + "|".join(action_terms) + ")", "", compact)
    comparing = any(term in compact for term in ("比较", "版本对比", "版本差异", "compare"))
    word = any(term in compact for term in ("word", "docx"))
    ppt = any(term in compact for term in ("ppt", "powerpoint"))
    pdf = _present("pdf", source, compact)
    checking = any(term in compact for term in ("检查", "核查", "审查", "lint", "校对", "查查", "查一下", "看一下", "看看", "对不对"))
    plotting = any(term in compact for term in ("绘", "画", "图", "谱", "曲线", "plot", "figure"))
    techniques = [a for a in aliases["C017"] + aliases["C121"]
                  if a.isascii() and a.casefold() not in {"origin", "originpro", "opju", "fe"}
                  and _present(a, source, compact)]
    chemistry = [a for a in aliases["C069"] if _present(a, source, compact)]
    task = _source_task(compact)
    coordination = (
        re.search("配合物|配位化合物|配位图|双核|多核|配位中心|metalcomplex", compact)
        and re.search("桥联|氯桥|氧桥|μ[-−]|η/κ|cis/trans|fac/mer|平面四方|四方平面|八面体|四面体|顺反异构|面式|经式", compact)
        or any(_present(term, source, compact) for term in _COORDINATION_TERMS)
    )
    if coordination and (checking or "只读" in compact) and not (word or pdf or comparing):
        choice = next(item for item in ROUTES if item["route"] == "style_audit")
        return _advice(query_text, [_route_summary(choice, ["inspect_style"], 9000)],
                       constraints, matches, "只读清点原生对象，配位关系需对照输入核实。")
    if (not checking and re.search("只读|只看|核对|不要|禁止|不改|不修改|无需|别改|inspect|readonly", compact)
            and re.search("xrd|xps|xanes|exafs|晶面标注|谱图修改", compact)):
        item = {"route": "figure_source_inspection", "primary": "scripts/origin_figures.py",
                "documents": ("references/origin-figures.md",), "secondary": (),
                "verification": "scientific", "required_mode": "native_or_hybrid",
                "forbid_full_slide_picture": True, "capability_ids": ("C017",)}
        return _advice(query_text, [_route_summary(item, ["inspect"], 9000)], constraints,
                       matches, "只核对原始图和数据，不写入谱图。")
    # Native Origin project edits driven by a patch JSON (colour, line width,
    # legend position, axis ranges).  "换数据" stays with the data-curve route;
    # PPT-only colour edits stay with localized_style_edit.
    if (not comparing and not checking and "origin_spectra" not in blocked
            and re.search(r"origin|opju|originpro", compact)
            and re.search(r"曲线|图例|坐标轴|线宽|颜色|配色|换数据|改图例|样式|图页|图层|轴标题|坐标范围", compact)
            and re.search(r"改|换|调整|调|设置|设为|移动|挪|移|统一|修改|编辑|重新|变", compact)
            and not re.search(r"xrd|xps|xanes|exafs|晶面|谱图|放大|饼图", compact)
            and not re.search(r"画出|绘制|画一张|画张|生成|作图|build|新建", compact)
            and not re.search(r"(?:不要|别|禁止|不)(?:改|动|用)", compact)):
        item = {"route": "origin_curve_style", "primary": "scripts/origin_figures.py",
                "documents": ("references/origin-research.md", "references/origin-figures.md"),
                "secondary": ("scripts/origin_projects.py",), "verification": "scientific",
                "required_mode": "native_or_hybrid", "forbid_full_slide_picture": True,
                "capability_ids": ("C017",)}
        hits = ["origin_native_style"]
        if re.search(r"图例", compact):
            hits.append("legend_position")
        if re.search(r"线宽|颜色|样式", compact):
            hits.append("plot_style")
        if re.search(r"坐标轴|坐标范围|轴标题|range|range".replace("range|range","range"), compact):
            hits.append("axis_range")
        return _advice(query_text, [_route_summary(item, hits, 8700)], constraints, matches,
                       "使用 origin_figures.py edit 的补丁 JSON 修改副本 OPJU（plots/legend/x/y 字段）；先用 inventory 核对图层与数据集名，保留原工程。")
    if (not comparing and not checking and "paper_linked_revision" not in blocked
            and re.search("实体|样品", compact) and re.search("自动绑定|自动配色|自动建立|自动识别", compact)
            and re.search("配色|颜色", compact) and not re.search("不要|禁止|无需|不修改", compact)):
        choice = next(item for item in ROUTES if item["route"] == "paper_linked_revision")
        return _advice(query_text, [_route_summary(choice, ["auto_bind_manuscript"], 9000)],
                       constraints, matches, "全文实体证据与原生形状、Origin 列长名交叉匹配。")
    # Journal-guided manuscript work resolved from the offline journal library:
    # "按照 <journal> 的投稿要求整理好，正文和 SI 一起检查" is one composite
    # plan (风格应用 + 联合检查), not an unknown request.
    if (not comparing and not pdf and not _journal_blocked(compact)
            and re.search(r"投稿要求|投稿规范|投稿指南|期刊(?:的)?(?:规范|要求|指南|排版|格式)", compact)
            and re.search(r"整理|排版|检查|核对|核查|修改|统一|格式|规范|模板", compact)):
        journal = journal_scope(query_text)
        if journal:
            actions = actionable_text(query_text)
            wants_format = bool(re.search(r"整理|排版|修改|统一|格式|应用|套用|format|apply", actions))
            wants_check = bool(re.search(r"检查|核对|核查|校对|check|lint", actions))
            steps = []
            if wants_format or not wants_check:
                steps.append(("manuscript_format", "journal_manuscript_format"))
            if wants_check:
                steps.append(("manuscript_lint", "journal_manuscript_lint"))
            choices = [_route_summary(next(row for row in ROUTES if row["route"] == name),
                                      [trigger], 8200 - index)
                       for index, (name, trigger) in enumerate(steps) if name not in blocked]
            if choices:
                return _advice(query_text, choices, constraints, matches,
                               "按离线期刊库解析出的期刊、稿型和投稿阶段套用可撤销的 Word 原生样式，"
                               "并联合检查正文与 SI 的图号、题注、单位及排版；未指定期刊的规则保持原稿。")
    if not comparing and not checking and re.search(r"检索|获取|解析|生成|查找|抽取|提取", compact) and re.search(
            r"期刊规范|期刊指南|投稿指南|作者指南|期刊排版规范|投稿规范", compact):
        choice = next(item for item in ROUTES if item["route"] == "journal_guidelines")
        return _advice(query_text, [_route_summary(choice, ["journal_guidelines"], 9000)],
                       constraints, matches, "提取可追溯的期刊规则并复核冲突。")
    if (not comparing and not checking and "scientific_data_plot" not in blocked
            and not re.search("不改|不要|无需|禁止", compact)
            and not _manuscript_figure_target(compact)
            and (re.search("执行晶面标注|自动标注晶面|自动匹配晶面|晶面自动标注|执行谱图修改", compact)
                 or (re.search("xrd|衍射|cif", compact)
                     and re.search("晶面|物相|参考谱|衍射谱|标准卡片|棒图", compact))
                 or re.search("可能的?物相|候选物相|物相检索|识别.{0,6}物相", compact)
                 or (re.search("标注|标出|标记|加标", compact)
                     and re.search("晶面|衍射峰|基底的?峰|物相", compact))
                 or re.search("xps|xanes|exafs", compact) and re.search("线宽|填充|线型|局部样式|修改颜色|坐标范围|峰色", compact))):
        choice = next(item for item in ROUTES if item["route"] == "origin_spectra")
        hits = ["origin_spectra"]
        if re.search(r"晶面|米勒|hkl", compact) and re.search(r"标注|标出|标好|标上|标记|加上|添加", compact):
            hits.append("xrd_hkl_annotation")
        if re.search(r"物相|参考谱|标准谱|棒图|参考衍射", compact):
            hits.append("xrd_reference_phases")
        return _advice(query_text, [_route_summary(choice, hits, 9000)],
                       constraints, matches,
                       "先按组成或指定物相用 xrd_library 筛选候选，再在 Origin 副本上用 phases/cifs 自动标注并复查 pending。")
    if (not comparing and not checking and not pdf and "paper_linked_revision" not in blocked
            and (not task or word and "同步" in compact)
            and (word or "正文" in compact or "全文" in compact)
            and re.search("格式|排版|样式|字体", compact) and re.search("配色|改色|统一颜色", compact)
            and re.search("统一|修改|调整|同步|联动|改色|排版", positive_actions)
            and not re.search("不.{0,4}(?:改|配色|统一|排版)|禁止|无需|只改", compact)
            and (ppt or "origin" in compact or "si" in compact or "图稿" in compact)):
        choices = [_route_summary(next(item for item in ROUTES if item["route"] == name),
                                  ["linked_styles"], 8000 - i)
                   for i, name in enumerate(("paper_linked_revision", "manuscript_format",
                                             "paper_visual_consistency"))]
        return _advice(query_text, choices, constraints, matches,
                       "一次执行已绑定的曲线和图形配色、换图、Word 原生样式及正文与 SI 联查。")
    if not comparing and not pdf and not ppt:
        scope = word or any(t in compact for t in ("全文", "论文", "文稿", "稿件", "zotero", "正文"))
        selection = None
        if scope and checking and (word or re.search("格式|排版|字体|图号|引用|图注", compact)):
            selection = "manuscript_lint"
        elif scope and re.search(r"识别|提取|解析|抽取", compact) and re.search(
                r"摘要|关键词|文档结构|全文结构|段落角色|论文结构", compact):
            selection = "manuscript_semantics"
        elif (scope and not checking and not task and re.search("排版|格式|字体|字号|行距|原生样式|页眉|页脚|章节|自动目录|复杂表格", compact)
              and re.search("统一|调整|修改|批量|排版|更改|应用|替换|生成|设置", positive_actions)
              and not re.search(r"(?:别|禁止|不要|无需|不)(?:再)?(?:改|修改|排版|调整|统一)", compact)
              and not re.search("化学式|上下标|题注|图注|换图|跨图|图表字体|图内字体", compact)):
            selection = "manuscript_format"
        if selection:
            names = [selection]
            if selection == "manuscript_format" and "配色" in compact and not re.search("不.{0,3}配色", compact):
                names.append("paper_visual_consistency")
                if "si" in compact:
                    names.append("paper_linked_revision")
            choices = [_route_summary(next(item for item in ROUTES if item["route"] == name),
                                      [name], 8000 - i) for i, name in enumerate(names) if name not in blocked]
            if choices:
                return _advice(query_text, choices, constraints, matches,
                               "按首项执行，其他项需独立绑定和验收。期刊规则以已确认的规范为准。")
    # Full-manuscript colour unification of named catalyst samples belongs to
    # the semantic palette workflow (identity -> palette -> host bindings),
    # not to a single-object local recolour.
    if (not comparing and not checking and not word and not ppt and not pdf
            and "paper_visual_consistency" not in blocked
            and re.search(r"全文|整篇|全部|所有|跨图|跨figure|多张|几张图|这些图|同一样品", compact)
            and re.search(r"(?:颜色|配色|色彩).{0,4}(?:统一|一致)|统一.{0,6}(?:颜色|配色|色彩)|配色统一|颜色统一", compact)
            and not re.search(r"(?:不要|别|无需|禁止|不)(?:再)?(?:改|修改|统一|调整|换)(?:颜色|配色)|保持原(?:有)?(?:颜色|配色)", compact)):
        item = next(row for row in ROUTES if row["route"] == "paper_visual_consistency")
        triggers = ["full_text_color_unification"]
        if sample_entities(query_text):
            triggers.append("sample_entities")
        return _advice(query_text, [_route_summary(item, triggers, 8600)], constraints, matches,
                       "先解析并登记全文样品身份，再按语义配色生成统一方案，经确认后写入已绑定的 PPT/Origin 原生对象；未登记的实体保留候选。")
    # Spectral magnification (XANES near-edge etc.) keeping native Origin
    # linkage uses the editable sample-ring/detail-window Origin workflow.
    if (not comparing and not checking and "scientific_data_plot" not in blocked
            and re.search(r"xanes|exafs|xps|xrd|吸收谱|光谱|谱图", compact)
            and re.search(r"放大|近边区域|吸收边区域|边前|白线|取样圈|放大窗|inset|zoom", compact)
            and re.search(r"origin|原生|联动|可拖动|拖|大圈|小圈|保留", compact)
            and not re.search(r"不要(?:用|打开|保留)?\s*origin|不用\s*origin|禁止联动|不要联动|不联动|无需联动|"
                              r"不要放大|不放大|不要局部放大|只移动", compact)):
        item = {"route": "origin_lens", "primary": "scripts/origin_lens.py",
                "documents": ("references/origin-figures.md",),
                "secondary": ("scripts/origin_figures.py",), "verification": "scientific",
                "required_mode": "native_or_hybrid", "forbid_full_slide_picture": True,
                "capability_ids": ("C017",)}
        triggers = ["native_linked_magnification"]
        if re.search(r"近边|吸收边|边前|xanes", compact):
            triggers.append("near_edge_region")
        return _advice(query_text, [_route_summary(item, triggers, 8600)], constraints, matches,
                       "用共享 X 原始数据或现有 SPI OPJU 建取样圈与放大窗，重开核对原生联动、拖动和缩放；保留原工程、原始数据列与图页。")
    if (not comparing and not checking and "scientific_data_plot" not in blocked
            and re.search(r"小圈|小圆|取样圈|放大镜|放大窗|放大图|放大圈|大圈|联动放大", compact)
            and re.search(r"跟着变|随动|联动|动态放大|拖动.*更新|实时放大|圈动线不动|拖.*(?:大圈|放大圈).*曲线", compact)
            and not re.search(r"不要联动|禁止联动|不联动|无需联动|只移动", compact)):
        item = {"route": "origin_lens", "primary": "scripts/origin_lens.py",
                    "documents": ("references/origin-figures.md",),
                    "secondary": ("scripts/origin_figures.py",), "verification": "scientific",
                    "required_mode": "native_or_hybrid", "forbid_full_slide_picture": True,
                    "capability_ids": ("C017",)}
        return _advice(query_text, [_route_summary(item, ["draggable_zoom"], 8000)], constraints,
                       matches, "按原始曲线建双层联动放大图，重开验证取样圈的移动和缩放。")
    if not comparing and not checking and "scientific_data_plot" not in blocked:
        pie = origin_pie_request(compact, blocked)
        if pie or task:
            item = {
                "route": "origin_pie" if pie else "figure_source_inspection",
                "primary": "scripts/origin_pie.py" if pie else "scripts/origin_figures.py",
                "documents": ("references/origin-figures.md",),
                "secondary": ("scripts/origin_figures.py", "scripts/semantic_palette.py") if pie
                else ("scripts/edit_native.py", "scripts/presentation_compare.py"),
                "verification": "scientific", "required_mode": "native_or_hybrid",
                "forbid_full_slide_picture": True, "capability_ids": ("C017", "C123" if pie else "C117"),
            }
            hit = _route_summary(item, ["origin_pie" if pie else task], 8000)
            suggestions = [hit]
            if "paper_linked_revision" not in blocked and re.search(
                    r"(?:同步|更新|替换).{0,12}(?:word|docx|正文|si|补充材料)", positive_actions):
                linked = next(row for row in ROUTES if row["route"] == "paper_linked_revision")
                suggestions.append(_route_summary(linked, ["after_source_review"], 1000))
            return _advice(query_text, suggestions, constraints, matches,
                           "先核对来源和可编辑对象。目标预览通过后，才按授权范围联动下游文件。")
    if (word and not checking and not comparing and "paper_linked_revision" not in blocked
            and re.search(r"更新|同步|替换", positive_actions) and "图注" in compact
            and (ppt or "手动调整" in compact or "手改" in compact or "换图" in compact)):
        item = next(row for row in ROUTES if row["route"] == "paper_linked_revision")
        return _advice(query_text, [_route_summary(item, ["manual_artwork_and_caption"], 7000)],
                       constraints, matches, "以当前手调稿为准，核对版本和图号后同步图片与图注。")
    if (not comparing and not any(word in source for word in ("重绘", "复刻", "参考", "文章", "题注", "图表目录", "交叉引用", "图片引用", "图注"))
            and any(_present(term, source, compact) for term in document_terms)
            and any(_present(term, source, compact) for term in artwork_terms)
            and any(term in positive_actions for term in action_terms)
            and "paper_linked_revision" not in blocked):
        item = next(row for row in ROUTES if row["route"] == "paper_linked_revision")
        hit = _route_summary(item, ["composite_document_link"], item["priority"] * 1000 + 1)
        return _advice(query_text, [hit], constraints, matches,
                       "这是按数据域组合识别出的论文联动建议，仍需核对注册 manifest、面板绑定和宿主边界。")
    # A numbered panel replacement without any linked document in scope is a
    # local single-deck revision; "其他保持不变" becomes protected scope.
    if (not comparing and not checking and "figure_local_revision" not in blocked
            and figure_targets(query_text) and not request_documents(query_text)
            and not any(word in source for word in ("重绘", "复刻", "参考", "附件"))
            and re.search(r"换成|换掉|替换|更换|换图|只换|换第|换一", compact)
            and not re.search(r"(?:不要|别|禁止|无需|不)(?:再)?(?:换|替换|修改)", compact)):
        item = next(row for row in ROUTES if row["route"] == "figure_local_revision")
        return _advice(query_text, [_route_summary(item, ["figure_panel_replacement"], 7000)],
                       constraints, matches,
                       "只在指定图版内替换目标面板并保留其他对象；替换后核对面板绑定、图内文字与来源指纹，需要时再单独同步正文和 SI。")
    # Whole-page print/export (figure_print): a deck plus an export verb and a
    # physical width / dpi / print spec.  Origin-only exports stay with the
    # Origin routes; checking an already exported PDF stays publication_pdf_review.
    if (not comparing and "figure_print" not in blocked
            and re.search(r"pptx|ppt|powerpoint|幻灯片", compact)
            and re.search(r"导出|export|输出|另存", compact)
            and re.search(r"dpi|印刷|投稿|tiff?|tif|位图|整页|每页|分辨率|宽度|"
                          r"\d+(?:\.\d+)?(?:mm|毫米|cm|厘米)", compact)):
        item = next(row for row in ROUTES if row["route"] == "figure_print")
        hits = ["整页导出"]
        if re.search(r"dpi", compact):
            hits.append("dpi")
        if re.search(r"宽度|\d+(?:\.\d+)?(?:mm|毫米|cm|厘米)", compact):
            hits.append("width_mm")
        if re.search(r"tiff?|tif|png|位图", compact):
            hits.append("raster_formats")
        return _advice(query_text, [_route_summary(item, hits, 8700)], constraints, matches,
                       "把 PPTX 整页按印刷宽度导出：figure_print.print_figures 由 PowerPoint 宿主渲染每页，"
                       "回填原图像素并按 width_mm/dpi/formats 输出 PDF/PNG/TIFF 与 print.json；需 --allow-host。")
    # Micrograph scale bars / inset bindings (micrograph_scale for a PPTX):
    # native scale bars bound to a calibrated embedded image, not a recolour.
    if (not comparing and "microscopy" not in blocked
            and re.search(r"比例尺|标尺|scale\s*bar", compact)):
        item = next(row for row in ROUTES if row["route"] == "microscopy")
        hits = ["比例尺"]
        if re.search(r"放大|局部|区域|inset|绑定|框", compact):
            hits.append("放大区域")
        return _advice(query_text, [_route_summary(item, hits, 8700)], constraints, matches,
                       "显微图比例尺：源为 PPTX 时走 micrograph_scale.run（原生比例尺/标签绑定到校准过的嵌入显微图，"
                       "未给校准 JSON 时只读清点，给了就写新的 PPTX）；源为显微配置 JSON 时仍走 visual_micro.run。")
    # Native PowerPoint motion paths (powerpoint_motion): a talk that merely
    # animates stays with research_talk.
    if (not comparing and "powerpoint_motion" not in blocked
            and re.search(r"运动路径|路径动画|motion\s*path|动画", compact)
            and re.search(r"pptx|ppt|powerpoint|幻灯片|slide|对象|分子|原子|电子|离子|形状|示意", compact)
            and not re.search(r"汇报|talk|答辩|开题|组会", compact)):
        item = next(row for row in ROUTES if row["route"] == "powerpoint_motion")
        hits = [hit for hit in ("运动路径", "路径动画", "动画") if hit in compact] or ["motion"]
        return _advice(query_text, [_route_summary(item, hits, 8700)], constraints, matches,
                       "powerpoint_motion.apply 由 PowerPoint 写入原生运动路径时间线并只把 timing XML 移植回原包，"
                       "输出新 PPTX；需要动作请求 JSON（slide、一个形状选择器、points_mm）和 --allow-host。")
    # Analysis jobs JSON for the Origin figures entry (XPS peak fit, DRT, ...).
    # Cues are matched on the spaced and the compact text: ASCII words keep
    # their boundaries ("Tauc plot") while spaced Chinese still joins ("分 峰").
    analysis_text = source + "\n" + compact
    if (not comparing and not checking and "origin_curve_analysis" not in blocked
            and not _ANALYSIS_NEGATION.search(compact)
            and _ORIGIN_ANALYSIS_CUES.search(analysis_text)):
        item = {"route": "origin_curve_analysis", "primary": "scripts/origin_figures.py",
                "documents": ("references/origin-figures.md", "references/origin-research.md"),
                "secondary": ("scripts/origin_analysis.py", "scripts/semantic_palette.py"),
                "verification": "scientific", "required_mode": "native_or_hybrid",
                "forbid_full_slide_picture": False, "capability_ids": ("C017", "C121")}
        hits = list(dict.fromkeys(m.group(0).casefold()
                                  for m in _ORIGIN_ANALYSIS_CUES.finditer(analysis_text)))[:6]
        return _advice(query_text, [_route_summary(item, hits, 8600)], constraints, matches,
                       "这是 Origin 分析链：jobs 配置（{\"jobs\":[{\"id\",\"mode\",\"source\",…}]}）先由 "
                       "origin_analysis.analyze 计算并派生建图请求，再交 origin_figures.build 用 Origin 原生建图；"
                       "峰数、基线端点、模型与单位必须由用户确认，需 --allow-host。")
    for order, item in enumerate(ROUTES):
        # Document structure requests use the Word entry even when they contain
        # the broad phrase “整理图表”. Keep that phrase available for genuine
        # figure reflow and exclude only the document-specific context.
        if (item["route"] == "figure_reflow"
                and any(word in source for word in ("word", "目录", "题注", "交叉引用"))):
            continue
        if item["route"] in blocked:
            continue
        if item["route"] == "origin_curve_analysis" and _ANALYSIS_NEGATION.search(compact):
            continue
        if item["route"] in {"coordination_diagram", "organic_mechanism"} and coordination and (
                checking or comparing or re.search("只读|不要画|不绘制|无需绘制|禁止绘制|配位多面体|晶体结构|cif|poscar|vesta|三维|3d", compact)):
            continue
        hits = [pattern for pattern in item["patterns"] if _present(pattern, source, compact)]
        if item["route"] == "coordination_diagram" and coordination and not hits:
            hits = ["coordination"]
        if item["route"] == "manuscript_lint" and checking and not pdf and not comparing and (
                word or "论文" in compact or "正文" in compact or "补充材料" in compact
                or _present("si", source, compact) or "supportinginformation" in compact) and any(term in compact for term in (
                    "编号", "引用", "题注", "图号", "表号", "格式", "单位", "图注", "排版")):
            hits = ["document_lint"]
        if item["route"] == "style_audit" and checking and any(
                term in compact for term in ("配色", "颜色", "线宽", "字号", "字体")) and not (word or pdf):
            hits = ["inspect_style"]
            item = dict(item, priority=5)
        if item["route"] == "publication_pdf_review" and pdf and checking:
            hits = ["pdf_checks"]
            item = dict(item, priority=8)
        if item["route"] == "figure_local_revision" and "figure" in compact and (
                "修改" in compact or re.search(r"改(?:一下|一改)?figure", compact)):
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
                token in compact for token in ("题注", "图注", "公式", "化学式", "上下标", "表号", "omml", "图片引用", "交叉引用")):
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
        if item["route"] == "localized_style_edit" and "原子" in compact and not checking:
            if "#" in compact:
                hits.append("atom_rgb")
            elif any(cue in compact for cue in ("颜色", "改色", "换色")):
                hits.append("atom_color")
                item = dict(item, priority=4)
        if item["route"] == "figure_reflow" and any(k in compact for k in ("面板", "figure", "组图", "子图", "图表")) and any(
                k in compact for k in ("交换位置", "排成", "重排", "重新排", "阅读顺序", "调整顺序", "子图的顺序", "图表顺序")):
            hits.append("panel_layout")
            item = dict(item, priority=3)
        if item["route"] == "paper_visual_consistency" and not checking and (
                "视觉编码" in compact or ("统一配色" in compact and any(
                    term in compact for term in ("几张图", "所有图", "多张图", "多幅图", "整篇", "同一样品")))):
            hits.append("visual_encoding")
            item = dict(item, priority=5)
        if hits:
            score = item["priority"] * 1000 + max(len(_normalise(pattern)[0]) for pattern in hits) * 100 + len(hits)
            candidates.append((score, -order, item, hits))
    if not candidates:
        return None
    candidates.sort(key=lambda value: (value[0], value[1]), reverse=True)
    suggestions = [_route_summary(item, hits, score) for score, _, item, hits in candidates]
    return _advice(query_text, suggestions, constraints, matches,
                   "这是组合工作流建议，不是能力限制。先查询完整能力目录，再按所有相关建议组合已有入口。未完成查询前不要手写替代脚本。")


_ROUTE_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()
_ROUTE_CACHE_LIMIT = 48
_CACHE_ASSETS = ("assets/capabilities.json", "assets/journals/catalog.json",
                 "assets/xrd/phases.json", "assets/techniques.json")


def _assets_stamp() -> tuple:
    """Cheap freshness token for package catalogs that influence routing."""
    stamp = []
    for relative in _CACHE_ASSETS:
        try:
            info = os.stat(ROOT / relative)
            stamp.append((info.st_mtime_ns, info.st_size))
        except OSError:
            stamp.append(None)
    return tuple(stamp)


def route(text: str) -> dict:
    """Return an advisory plan while preserving the full catalog discovery path.

    Identical requests are served from a small in-process cache keyed by the
    request and the package catalog timestamps.  Results are deep-copied so a
    caller can adjust a plan without affecting later callers.  If tests or
    callers replace ``read_catalog`` or ``route_task``, caching is bypassed so
    every observation call reaches the replaced function.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("query must be nonempty text")
    cacheable = (read_catalog is _ORIGINAL_READ_CATALOG
                 and route_task is _ORIGINAL_ROUTE_TASK)
    key = (text, _assets_stamp()) if cacheable else None
    if key is not None:
        hit = _ROUTE_CACHE.get(key)
        if hit is not None:
            _ROUTE_CACHE.move_to_end(key)
            return copy.deepcopy(hit)
    result = _route_uncached(text)
    if key is not None:
        _ROUTE_CACHE[key] = copy.deepcopy(result)
        while len(_ROUTE_CACHE) > _ROUTE_CACHE_LIMIT:
            _ROUTE_CACHE.popitem(last=False)
    return result


def _route_uncached(text: str) -> dict:
    # Explicit attachment wording has a legacy figure_reconstruction entry that
    # remains useful for existing callers. The maintained route_task handles
    # generic high-risk reference redraws before ordinary reflow matching.
    source, compact = _normalise(text)
    explicit_attachment = any(_present(term, source, compact) for term in
                              ("参考附件ppt", "根据附件ppt重绘", "照参考图重绘", "按参考图重绘"))
    blocked = route_constraints(compact)
    constraints = sorted({hit for hits in blocked.values() for hit in hits})
    top = route_task(text, _blocked=blocked)
    matches, aliases = _catalog_matches(text, top_route=top)
    if ("chemdraw_revision" not in blocked and "chemdraw" in compact
            and any(word in compact for word in ("改", "替换", "颜色", "edit", "recolor"))):
        return assess_route({
            "route": "chemdraw_revision", "matched": True, "advisory": True,
            "entry": "scripts/chemdraw_update.py", "primary": "scripts/chemdraw_update.py",
            "documents": ["references/chemdraw-ole.md"], "matches": matches, "constraints": constraints,
            "suggestions": [], "capability_ids": ["C069"], "required_mode": "hybrid",
            "load_order": ["task_router.py", "query_capabilities.py", "scripts/chemdraw_update.py"],
        }, text)
    local = _local_route(text, matches, aliases, blocked, constraints)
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
