# SPDX-License-Identifier: MIT
"""Fast first-pass routing for common Scientific PPT Illustration tasks.

The router deliberately returns pointers instead of loading reference documents
or importing optional rendering libraries.  It is the mandatory first step for
reference redraws and targeted PPT styling so a long natural-language request
does not cause the agent to inspect the whole skill or write a replacement
script before selecting an existing workflow.
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

from cli_runtime import configure_utf8_output

ROOT = Path(__file__).resolve().parents[1]


ROUTES = (
    {
        "route": "reference_figure_reconstruction",
        "patterns": (
            "重绘文章图稿", "重绘文章图表", "重绘文章图标", "参考附件ppt",
            "根据附件ppt重绘", "照参考图重绘", "按参考图重绘",
            "图稿不像", "保留原图构图",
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
            "保留三维效果重新配色", "保留三维效果改色", "材料颜色",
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
        "route": "figure_reflow",
        "patterns": (
            "重新排列figure", "重新排列图", "调整子图顺序", "多面板组图",
            "整理面板", "整理图表", "重新组织图表", "图稿重排", "重新分栏",
        ),
        "primary": "scripts/figure_reflow.py",
        "documents": ("references/local-editing.md",),
        "secondary": ("scripts/figure_panels.py", "scripts/figure_styles.py"),
        "verification": "review",
        "required_mode": "native",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C116",),
        "priority": 1,
    },
    {
        "route": "paper_linked_revision",
        "patterns": (
            "同步更新论文图稿", "正文si和ppt", "正文和si联动", "同步正文和si",
            "同步正文与si", "图稿联动", "论文级换图", "同步替换图",
        ),
        "primary": "scripts/paper_series.py",
        "documents": ("references/paper-series.md", "references/manuscript-workflow.md"),
        "secondary": ("scripts/figure_revision.py", "scripts/office_text.py"),
        "verification": "native",
        "required_mode": "native_or_hybrid",
        "forbid_full_slide_picture": True,
        "capability_ids": ("C118",),
        "priority": 2,
    },
    {
        "route": "path_text_edit",
        "patterns": (),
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
        "patterns": (),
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
        "route": "graphical_abstract",
        "patterns": (),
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
    "paper_linked_revision": ("不同步", "不要同步", "不联动", "不更新正文"),
}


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
    }


def _catalog_fallback(query, constraints):
    """Use the maintained catalog to suggest a route after trigger matching.

    This fallback is deliberately advisory. It lets new natural-language
    phrasing reach an existing workflow without adding a route-specific phrase
    for every sentence a researcher may use.
    """
    from query_capabilities import discover, read_catalog

    by_capability = {
        capability: item for item in ROUTES for capability in item.get("capability_ids", ())
    }
    matches = discover(read_catalog(), query)
    suggestions = []
    for rank, row in enumerate(matches[:6]):
        item = by_capability.get(row.get("id"))
        if item is None:
            continue
        hits = list(row.get("matched_terms", []))[:6]
        score = max(100, 700 - rank * 35)
        suggestions.append(_route_summary(item, hits, score))
    if not suggestions:
        return None
    primary = suggestions[0]
    return {
        "matched": True,
        "advisory": True,
        "query": query,
        "route": primary["route"],
        "primary": primary["primary"],
        "secondary": primary["secondary"],
        "documents": primary["documents"],
        "matched_triggers": primary["matched_triggers"],
        "required_mode": primary["required_mode"],
        "verification": primary["verification"],
        "forbid_full_slide_picture": primary["forbid_full_slide_picture"],
        "capability_ids": primary["capability_ids"],
        "constraints": sorted(set(constraints)),
        "suggestions": suggestions,
        "load_order": ["task_router.py", "query_capabilities.py", primary["primary"], *primary["documents"]],
        "instruction": "这是由完整能力目录推导的组合工作流建议，不是能力限制。请继续查看所有相关能力与限制，再复用已有入口。",
    }


def route(query: str) -> dict:
    """Return the highest-confidence existing workflow for *query*.

    Matching is phrase based and deterministic.  A miss is explicit so callers
    can fall back to ``query_capabilities.py`` without pretending that a route
    was selected.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be nonempty text")
    source, compact = _normalise(query)
    candidates = []
    constraints = []
    for order, item in enumerate(ROUTES):
        negations = [phrase for phrase in _NEGATIONS.get(item["route"], ())
                     if _present(phrase, source, compact)]
        if negations:
            constraints.extend(negations)
        hits = [pattern for pattern in item["patterns"] if _present(pattern, source, compact)]
        if hits:
            # Prefer a longer phrase and a route-specific trigger over a generic
            # mention such as “图”.  Declaration order breaks exact ties.
            score = item["priority"] * 1000 + max(len(_normalise(pattern)[0]) for pattern in hits) * 100 + len(hits)
            if negations:
                continue
            candidates.append((score, -order, item, hits))
    if not candidates:
        fallback = _catalog_fallback(query, constraints)
        if fallback is not None:
            return fallback
        return {
            "matched": False,
            "query": query,
            "advisory": True,
            "confidence": "low",
            "constraints": sorted(set(constraints)),
            "suggestions": [],
            "next": "python scripts/query_capabilities.py --query <request> --limit 8",
            "load_order": ["task_router.py", "query_capabilities.py"],
            "instruction": "路由未给出高置信建议时继续查询完整能力目录，不要据此判断项目不支持该任务。",
        }
    candidates.sort(key=lambda value: (value[0], value[1]), reverse=True)
    suggestions = [_route_summary(item, hits, score) for score, _, item, hits in candidates]
    primary = suggestions[0]
    result = {
        "matched": True,
        "advisory": True,
        "query": query,
        "route": primary["route"],
        "primary": primary["primary"],
        "secondary": primary["secondary"],
        "documents": primary["documents"],
        "matched_triggers": primary["matched_triggers"],
        "required_mode": primary["required_mode"],
        "verification": primary["verification"],
        "forbid_full_slide_picture": primary["forbid_full_slide_picture"],
        "constraints": sorted(set(constraints)),
        "suggestions": suggestions,
        "load_order": ["task_router.py", "query_capabilities.py", primary["primary"], *primary["documents"]],
        "instruction": "这是组合工作流建议，不是能力限制。先查询完整能力目录，再按所有相关建议组合已有入口。未完成查询前不要手写替代脚本。",
    }
    return result


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", required=True)
    args = parser.parse_args(argv)
    print(json.dumps(route(args.query), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
