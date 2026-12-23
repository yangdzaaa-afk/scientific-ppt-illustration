# SPDX-License-Identifier: MIT

import json
import sys

import pytest

ROOT = __import__("pathlib").Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from semantic_palette import (  # noqa: E402
    ciede2000,
    ciede2000_lab,
    contrast_ratio,
    evaluate_palette,
    export_palette,
    apply_palette_to_config,
    load_palette,
    merge_palette_colors,
    origin_series_styles,
    oklab,
    oklch,
    plan_semantic_palette,
    simulate_color,
)


def test_ciede2000_matches_sharma_reference_pair():
    first = (50.0000, 2.6772, -79.7751)
    second = (50.0000, 0.0000, -82.7485)
    assert ciede2000_lab(first, second) == pytest.approx(2.0425, abs=0.0001)
    assert ciede2000_lab(first, second) == pytest.approx(ciede2000_lab(second, first), abs=1e-12)
    assert ciede2000("#336699", "#336699") == pytest.approx(0)


def test_color_metrics_and_machado_modes_are_deterministic():
    assert contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21)
    assert len(oklab("#336699")) == 3
    lightness, chroma, hue = oklch("#336699")
    assert 0 <= lightness <= 1
    assert chroma >= 0
    assert 0 <= hue < 360
    assert simulate_color("#336699", "normal") == "#336699"
    assert simulate_color("#336699", "gray") != "#336699"


def test_semantic_plan_preserves_existing_colors_and_adds_redundant_encoding():
    request = {
        "background": "#FFFFFF",
        "palette": "categorical",
        "entities": [
            {"id": "Cu", "role": "catalyst"},
            {"id": "Ag", "role": "catalyst"},
            {"id": "experiment", "role": "sample"},
        ],
        "existing": {"Cu": "#00585B"},
    }
    first = plan_semantic_palette(request)
    second = plan_semantic_palette(request)
    assert first == second
    assert first["colors"]["Cu"] == "#00585B"
    assert first["encodings"]["Ag"]["redundancy"] == "color_plus_marker_and_line"
    assert set(first["metrics"]["modes"]) == {"normal", "gray", "protan", "deutan", "tritan"}
    assert first["provenance"]["semantic_inference"] == "none; roles and polarity are caller-provided"


def test_manifest_keeps_scale_domain_unit_confidence_and_exports_assets(tmp_path):
    result = plan_semantic_palette({
        "palette": "sequential",
        "entities": [{
            "id": "time",
            "role": "time",
            "meaning": "reaction time",
            "scale_type": "sequential",
            "domain": [0, 120],
            "unit": "s",
            "confidence": "confirmed",
            "source": "user request",
        }],
    })
    entity = result["entities"][0]
    assert entity["domain"] == [0.0, 120.0]
    assert entity["unit"] == "s"
    assert entity["confidence"] == "confirmed"
    paths = export_palette(result, tmp_path)
    assert {__import__("pathlib").Path(path).name for path in paths} == {"palette.json", "palette.csv", "palette.css"}
    assert "--scientific-time:" in (tmp_path / "palette.css").read_text(encoding="utf-8")


def test_diverging_roles_are_ordered_by_explicit_polarity():
    result = plan_semantic_palette({
        "palette": "diverging",
        "entities": [
            {"id": "positive", "role": "charge", "polarity": "positive"},
            {"id": "negative", "role": "charge", "polarity": "negative"},
            {"id": "zero", "role": "charge", "polarity": "neutral"},
        ],
    })
    assert set(result["colors"]) == {"positive", "negative", "zero"}
    assert result["entities"][0]["id"] == "negative"
    assert result["entities"][1]["id"] == "zero"
    assert result["entities"][2]["id"] == "positive"


def test_evaluate_palette_reports_pairs_without_claiming_certification():
    report = evaluate_palette({"Cu": "#00585B", "Ag": "#607A9C"})
    assert report["pairs"][0]["pair"] == ["Cu", "Ag"]
    assert "screening_thresholds" in report
    assert report["screening_thresholds"]["minimum_background_contrast"] == 3


def test_cli_writes_manifest(tmp_path):
    request = tmp_path / "request.json"
    output = tmp_path / "palette.json"
    request.write_text(json.dumps({"entities": [{"id": "Cu", "role": "catalyst"}]}), encoding="utf-8")
    from semantic_palette import main

    main([str(request), str(output)])
    assert json.loads(output.read_text(encoding="utf-8"))["schema"] == "scientific-ppt-semantic-palette-v1"


def test_downstream_palette_loader_and_conflict_guard(tmp_path):
    result = plan_semantic_palette({
        "entities": [{"id": "Cu", "role": "catalyst"}],
        "existing": {"Cu": "#00585B"},
    })
    path = tmp_path / "palette.json"
    path.write_text(json.dumps(result), encoding="utf-8")
    assert load_palette(path)["colors"] == {"Cu": "#00585B"}
    assert merge_palette_colors({"Cu": "#00585B"}, path) == {"Cu": "#00585B"}
    cfg = {"figures": [], "series_colors": {"Cu": "#00585B"}}
    apply_palette_to_config(cfg, path)
    assert cfg["semantic_palette"]["schema"] == "scientific-ppt-semantic-palette-v1"
    with pytest.raises(ValueError, match="Conflicting semantic palette color"):
        merge_palette_colors({"Cu": "#FFFFFF"}, path)


def test_origin_style_bridge_keeps_supported_redundant_encodings():
    result = plan_semantic_palette({
        "entities": [
            {"id": "Cu", "role": "catalyst"},
            {"id": "Ag", "role": "catalyst"},
            {"id": "experiment", "role": "sample"},
        ],
    })
    styles = origin_series_styles(result)
    assert styles["Ag"]["marker"] == "circle"
    assert styles["Cu"]["line_style"] == 1


def test_ordered_palettes_preserve_numeric_and_polarity_mapping():
    sequential = plan_semantic_palette({
        "palette": "sequential",
        "entities": [
            {"id": "high", "role": "time", "scale_type": "sequential", "order": 10},
            {"id": "low", "role": "time", "scale_type": "sequential", "order": 0},
        ],
    })
    assert sequential["entities"][0]["id"] == "low"
    assert sequential["colors"]["low"] == "#F7FBFF"
    assert sequential["colors"]["high"] == "#084594"
    diverging = plan_semantic_palette({
        "palette": "diverging",
        "entities": [
            {"id": "positive", "role": "charge", "polarity": "positive"},
            {"id": "negative", "role": "charge", "polarity": "negative"},
            {"id": "neutral", "role": "charge", "polarity": "neutral"},
        ],
    })
    assert diverging["colors"] == {"negative": "#3B4CC0", "neutral": "#F7F7F7", "positive": "#B40426"}


def test_ordered_palettes_reject_missing_semantic_order():
    with pytest.raises(ValueError, match="explicit order"):
        plan_semantic_palette({
            "palette": "sequential",
            "entities": [
                {"id": "a", "role": "time", "scale_type": "sequential"},
                {"id": "b", "role": "time", "scale_type": "sequential"},
            ],
        })
    with pytest.raises(ValueError, match="explicit negative"):
        plan_semantic_palette({
            "palette": "diverging",
            "entities": [{"id": "charge", "role": "charge"}],
        })


def test_existing_redundant_encodings_are_stable_across_palette_extension():
    result = plan_semantic_palette({
        "entities": [{"id": "Cu"}, {"id": "Ag"}, {"id": "new"}],
        "existing_encodings": {"Cu": {"marker": "hexagon", "line_style": "dash"}},
    })
    assert result["encodings"]["Cu"]["marker"] == "hexagon"
    assert result["encodings"]["Cu"]["line_style"] == "dash"


def test_custom_aliases_canonicalize_and_locked_colors_require_preservation():
    result = plan_semantic_palette({
        "entities": [{"id": "sample", "aliases": ["my sample"], "color_policy": "locked"}],
        "existing": {"my sample": "#123456"},
    })
    assert result["colors"] == {"sample": "#123456"}
    assert result["locked_entities"] == ["sample"]
    with pytest.raises(ValueError, match="Locked semantic palette"):
        merge_palette_colors({"sample": "#FFFFFF"}, result)


def test_locked_entity_without_existing_color_is_rejected():
    with pytest.raises(ValueError, match="Locked entities"):
        plan_semantic_palette({"entities": [{"id": "Cu", "color_policy": "locked"}]})


def test_numeric_domain_value_uses_continuous_scale_metadata():
    result = plan_semantic_palette({
        "palette": "sequential",
        "entities": [{"id": "time", "role": "time", "scale_type": "sequential",
                      "domain": [0, 100], "value": 25}],
    })
    assert result["continuous_scales"]["time"]["domain"] == [0.0, 100.0]
    assert result["continuous_scales"]["time"]["interpolation_space"] == "oklab"
    assert result["colors"]["time"].startswith("#")
