# SPDX-License-Identifier: MIT
"""Goal-level natural-language commands: route, parameters and protection scope."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from scientific_ppt import plan_request
from task_router import route

XRD_REQUEST = "帮我把这组 XRD 标注好晶面，加上对应的参考物相。"
JACS_REQUEST = "把这篇论文按照 JACS 的投稿要求整理好，正文和 SI 一起检查。"
COLOR_REQUEST = "将全文 Cu&Ag–TiO₂/Ti、Cu–TiO₂/Ti 和 Ag–TiO₂/Ti 三种催化剂的颜色统一。"
XANES_REQUEST = "把 Ag K-edge XANES 的近边区域放大，保留 Origin 原生联动。"
FIGURE_REQUEST = "将 Figure 3c 换成最新的图，同时更新正文和 SI 中对应的位置，其他地方保持不变。"


def test_xrd_planes_and_reference_phases_are_one_origin_spectra_plan():
    result = route(XRD_REQUEST)
    assert result["matched"] is True
    assert result["route"] == "origin_spectra"
    assert result["primary"] == "scripts/origin_spectra.py"
    assert result["capability_ids"] == ["C017"]
    assert (ROOT / "scripts/origin_spectra.py").is_file()
    assert "xrd_hkl_annotation" in result["matched_triggers"]
    assert "xrd_reference_phases" in result["matched_triggers"]
    xrd = result["parameters"]["xrd"]
    assert xrd["technique"] == "XRD"
    assert xrd["operations"] == ["annotate_hkl", "reference_phases"]
    assert xrd["phase_source"] == "xrd_library"
    assert xrd["phase_selection"] == "from_composition_or_observed_peaks"
    assert xrd["library"]["available"] is True and xrd["library"]["phases"] > 0
    assert {"phases", "cifs", "tolerance", "prominence", "max_peaks"} <= set(xrd["spec_options"])
    # Direct XRD editing must not claim the read-only inspection route.
    inspection = route("这个 XRD 只读核对，不要修改")
    assert inspection["route"] == "figure_source_inspection"
    assert not inspection.get("parameters", {}).get("xrd")


def test_jacs_requirement_routes_to_journal_library_format_and_joint_lint():
    result = route(JACS_REQUEST)
    assert result["matched"] is True
    assert result["route"] == "manuscript_format"
    assert result["primary"] == "scripts/manuscript_format.py"
    assert [row["route"] for row in result["suggestions"]] == [
        "manuscript_format", "manuscript_lint"]
    assert "C126" in result["capability_ids"]
    journal = result["parameters"]["journal"]
    assert journal["id"] == "jacsat"
    assert journal["name"] == "Journal of the American Chemical Society"
    assert journal["article_type"] == "Article"
    assert journal["stage"] == "initial"
    assert journal["template"] is False
    assert journal["profile"] == "jacs_article"
    # The catalog may carry provenance notes (e.g. journal-specific page not in
    # the downloaded corpus); no scope gap may be reported for this request.
    assert isinstance(journal["pending"], list)
    assert not any("没有适用" in item for item in journal["pending"])
    assert journal["rules"] > 0 and journal["url"]
    assert result["parameters"]["documents"] == ["main", "si"]
    assert result["parameters"]["operations"] == ["apply_journal_styles", "lint_manuscript"]
    assert result["support"]["composition_required"] is True
    assert any("JACS Article" in item for item in result["support"]["required_inputs"])


def test_jacs_check_only_starts_with_lint_and_uses_the_same_library_profile():
    result = route("按 JACS 的投稿要求检查正文和 SI")
    assert result["route"] == "manuscript_lint"
    assert result["primary"] == "scripts/manuscript_lint.py"
    assert [row["route"] for row in result["suggestions"]] == ["manuscript_lint"]
    assert result["capability_ids"] == ["C126"]
    assert result["parameters"]["journal"]["profile"] == "jacs_article"
    assert result["parameters"]["operations"] == ["lint_manuscript"]
    assert result["parameters"]["documents"] == ["main", "si"]


def test_jacs_template_scope_and_refused_journal_instruction():
    templated = route("按 JACS 的投稿要求整理，不要模板")
    assert templated["route"] == "manuscript_format"
    assert templated["parameters"]["journal"]["template"] is True
    assert templated["parameters"]["journal"]["profile"] is None
    refused = route("不要用 JACS 的投稿要求整理这篇论文")
    assert refused["route"] != "manuscript_format"
    assert refused["matched"] is False


def test_negated_edit_clause_does_not_become_the_requested_operation():
    result = route("按 JACS 投稿要求检查正文，不要修改图片")
    assert result["route"] == "manuscript_lint"
    assert result["parameters"]["operations"] == ["lint_manuscript"]
    assert result["parameters"]["protected_scope"] == [
        {"text": "不要修改图片", "rule": "do_not_modify", "applies_to": "target", "target": "图片"}]


def test_full_text_catalyst_color_unification_uses_semantic_palette():
    result = route(COLOR_REQUEST)
    assert result["matched"] is True
    assert result["route"] == "paper_visual_consistency"
    assert result["primary"] == "scripts/semantic_palette.py"
    assert {"C123", "C125", "C126"} <= set(result["capability_ids"])
    params = result["parameters"]
    assert params["entities"] == ["Cu&Ag–TiO₂/Ti", "Cu–TiO₂/Ti", "Ag–TiO₂/Ti"]
    assert params["scope"] == "full_manuscript"
    assert params["palette"] == "semantic_palette"
    assert params["operations"] == ["unify_entity_colors"]
    assert result["support"]["composition_required"] is True


def test_single_object_recolor_stays_local_when_no_full_text_scope_is_given():
    result = route("按填充模型修改分子颜色")
    assert result["route"] == "localized_style_edit"
    assert "entities" not in result.get("parameters", {})


def test_xanes_near_edge_magnification_keeps_native_origin_linkage():
    result = route(XANES_REQUEST)
    assert result["matched"] is True
    assert result["route"] == "origin_lens"
    assert result["primary"] == "scripts/origin_lens.py"
    assert result["capability_ids"] == ["C017"]
    assert "near_edge_region" in result["matched_triggers"]
    magnification = result["parameters"]["magnification"]
    assert magnification["technique"] == "XANES"
    assert magnification["edge"] == "Ag K-edge"
    assert magnification["region_focus"] == "near_edge"
    assert magnification["native_linkage_required"] is True
    assert magnification["requires_selection"] is True
    assert result["parameters"]["protected_scope"] == [
        {"text": "保留 Origin 原生联动", "rule": "preserve",
         "applies_to": "origin_native_linkage"}]


def test_refused_magnification_linkage_is_not_routed_to_origin_lens():
    for text in ("把 XANES 近边区域放大，不要联动",
                 "不要用 Origin 放大 XANES 近边区域"):
        result = route(text)
        assert result["route"] != "origin_lens", text


def test_figure_panel_replacement_updates_documents_and_protects_unspecified_locations():
    result = route(FIGURE_REQUEST)
    assert result["matched"] is True
    assert result["route"] == "paper_linked_revision"
    assert result["primary"] == "scripts/paper_series.py"
    assert "composite_document_link" in result["matched_triggers"]
    assert "C118" in result["capability_ids"]
    assert result["contract_required"] is True
    params = result["parameters"]
    assert params["targets"] == [{"figure": "3", "panel": "c", "label": "Figure 3c"}]
    assert params["documents"] == ["main", "si"]
    assert params["operations"] == ["replace_panel_source", "update_linked_locations"]
    assert params["preserve_unspecified"] is True
    assert {"text": "其他地方保持不变", "rule": "unchanged",
            "applies_to": "unspecified_locations"} in params["protected_scope"]
    assert result["support"]["composition_required"] is True


def test_panel_replacement_without_linked_documents_is_a_local_figure_revision():
    result = route("给 Figure 3c 换成最新的图，其他地方保持不变")
    assert result["route"] == "figure_local_revision"
    assert result["primary"] == "scripts/figure_revision.py"
    assert result["parameters"]["targets"] == [
        {"figure": "3", "panel": "c", "label": "Figure 3c"}]
    assert "documents" not in result["parameters"]
    assert result["parameters"]["preserve_unspecified"] is True


def test_incomplete_journal_request_keeps_scope_and_reports_missing_docx():
    plan = plan_request("按 JACS 的投稿要求整理论文")
    assert plan["route"]["route"] == "manuscript_format"
    journal = plan["route"]["parameters"]["journal"]
    assert journal["id"] == "jacsat" and journal["parts"] == ["main"]
    assert "documents" not in plan["route"]["parameters"]
    assert "DOCX" in plan["route"]["support"]["missing_inputs"]
    assert plan["workflow"]["plan_only"] is True
    assert plan["workflow"]["execution_ready"] is False


def test_plan_deduplicates_capabilities_but_keeps_them_discoverable():
    plan = plan_request(JACS_REQUEST, limit=3)
    assert "matches" not in plan["route"]
    assert plan["route"]["matches_reference"] == "capabilities"
    assert 0 < len(plan["capabilities"]) <= 3
    assert plan["route"]["parameters"]["journal"]["id"] == "jacsat"
    # The direct route still carries the catalog matches for capability discovery.
    direct = route(JACS_REQUEST)
    assert direct["matches"]
    assert any(row["id"] == "C126" for row in direct["matches"])
    # Plan JSON stays smaller than the route JSON plus the duplicated match list.
    streamed = len(json.dumps(direct, ensure_ascii=False))
    assert len(json.dumps(plan, ensure_ascii=False)) < streamed * 3


def test_route_rejects_blank_request():
    with pytest.raises(ValueError):
        route("   ")
