# SPDX-License-Identifier: MIT

import json
import sys
from pathlib import Path

import pytest

ROOT = __import__("pathlib").Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from semantic_palette import (  # noqa: E402
    _PALETTES,
    ciede2000,
    ciede2000_lab,
    contrast_ratio,
    evaluate_palette,
    export_palette,
    apply_palette_to_config,
    load_palette,
    merge_palette_colors,
    oklch,
    origin_series_styles,
    oklab,
    plan_sample_palette,
    plan_semantic_palette,
    sample_identity,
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
    # The second primary uses the dotted line so color, marker and line differ jointly.
    assert styles["Cu"]["line_style"] == 3
    assert styles["experiment"]["line_style"] == 4
    assert result["encodings"]["Cu"]["line_style"] == "dot"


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


SAMPLES = ["Cu&Ag–TiO₂/Ti", "Cu–TiO₂/Ti", "Ag–TiO₂/Ti", "TiO₂/Ti", "Ti", "Cu foil", "Ag foil"]
SAMPLE_KEYS = ["Cu&Ag-TiO2/Ti", "Cu-TiO2/Ti", "Ag-TiO2/Ti", "TiO₂/Ti", "Ti", "Cu foil", "Ag foil"]
CONTROLS = ["Ti", "Cu foil", "Ag foil"]


def _worst_mode(values):
    return min(
        ciede2000(simulate_color(first, mode), simulate_color(second, mode))
        for mode in ("normal", "gray", "protan", "deutan", "tritan")
        for position, first in enumerate(values)
        for second in values[position + 1:]
    )


def test_sample_palette_keys_full_sample_identities_not_element_fragments():
    result = plan_sample_palette({"samples": SAMPLES})
    # Each key is the complete sample identity; element fragments never appear.
    assert set(result["colors"]) == set(SAMPLE_KEYS)
    # Element fragments such as Cu, Ag or TiO₂ never become keys on their own.
    assert not {"Cu", "Ag", "TiO₂"} & set(result["colors"])
    assert result["sample_identities"]["Cu&Ag–TiO₂/Ti"] == "Cu&Ag-TiO2/Ti"
    assert result["sample_identities"]["TiO₂/Ti"] == "TiO₂/Ti"
    assert len(set(result["colors"].values())) == len(SAMPLES)
    # Spellings that differ only typographically resolve to the same identity.
    assert sample_identity("Cu&Ag–TiO₂/Ti")[0] == sample_identity("Cu&Ag-TiO2/Ti")[0]
    assert sample_identity("Cu - TiO2 / Ti")[0] == "Cu-TiO2/Ti"
    assert sample_identity("Batch A")[0] == "Batch A"
    with pytest.raises(ValueError, match="complete sample identity"):
        sample_identity("Cu and Ag foil")
    with pytest.raises(ValueError, match="same sample identity"):
        plan_sample_palette({"samples": ["Cu&Ag–TiO₂/Ti", "Cu&Ag-TiO2/Ti"]})
    with pytest.raises(ValueError, match="must also be listed"):
        plan_sample_palette({"samples": SAMPLES[:2], "controls": ["Ti"]})


def test_sample_palette_colors_survive_reordering_and_multi_round_edits(tmp_path):
    first = plan_sample_palette({"samples": SAMPLES, "controls": CONTROLS})
    for order in (SAMPLES[::-1], [SAMPLES[i] for i in (3, 0, 6, 2, 5, 1, 4)]):
        again = plan_sample_palette({"samples": order, "controls": CONTROLS[::-1]})
        assert again["colors"] == first["colors"]
        assert again["encodings"] == first["encodings"]
    # Round two adds one sample and keeps every earlier color and encoding.
    extended = plan_sample_palette({"samples": [*SAMPLES, "Cu/Ag"], "controls": CONTROLS, "existing": first})
    assert {key: extended["colors"][key] for key in first["colors"]} == first["colors"]
    assert {key: extended["encodings"][key] for key in first["encodings"]} == first["encodings"]
    assert extended["colors"]["Cu/Ag"] not in first["colors"].values()
    # A dropped sample stays reserved, so re-adding it restores the same color.
    dropped = plan_sample_palette({"samples": [name for name in SAMPLES if name != "Ti"], "existing": first})
    assert "Ti" not in dropped["colors"] and dropped["retired_colors"] == {"Ti": first["colors"]["Ti"]}
    assert dropped["reserved_colors"] == [first["colors"]["Ti"]]
    assert first["colors"]["Ti"] not in dropped["colors"].values()
    restored = plan_sample_palette({"samples": SAMPLES, "existing": dropped})
    assert restored["colors"] == first["colors"]
    # A saved result on disk is accepted directly as the previous round.
    path = tmp_path / "round1.json"
    path.write_text(json.dumps(first), encoding="utf-8")
    loaded = plan_sample_palette({"samples": SAMPLES, "existing": str(path)})
    assert loaded["colors"] == first["colors"]


def test_author_colors_are_preserved_and_extended_not_regenerated():
    author = {"Cu&Ag–TiO₂/Ti": "#206040", "Ti": "#606060"}
    result = plan_sample_palette({"samples": SAMPLES, "controls": ["Ti"], "existing": author})
    assert result["colors"]["Cu&Ag-TiO2/Ti"] == "#206040"
    assert result["colors"]["Ti"] == "#606060"
    assert len(set(result["colors"].values())) == len(SAMPLES)
    assert all(contrast_ratio(value, "#FFFFFF") >= 3 for value in result["colors"].values())
    # Locked author colors survive later rounds and cannot be silently replaced.
    # The entity id is the material-normalized sample identity used by the palette keys.
    locked = plan_semantic_palette({
        "entities": [{"id": "Cu&Ag-TiO2/Ti", "role": "sample", "color_policy": "locked"}, {"id": "Ti"}],
        "existing": {"Cu&Ag-TiO2/Ti": "#206040"},
    })
    assert locked["colors"]["Cu&Ag-TiO2/Ti"] == "#206040"
    assert locked["locked_entities"] == ["Cu&Ag-TiO2/Ti"]


def test_controls_form_a_muted_dashed_hierarchy_below_main_samples():
    result = plan_sample_palette({"samples": SAMPLES, "controls": CONTROLS})
    hierarchy = result["hierarchy"]
    assert hierarchy["primary"] == ["Ag-TiO2/Ti", "Cu&Ag-TiO2/Ti", "Cu-TiO2/Ti", "TiO₂/Ti"]
    assert hierarchy["control"] == ["Ag foil", "Cu foil", "Ti"]
    # Legend order follows entities: main samples first, controls after.
    assert [entity["id"] for entity in result["entities"]] == [*hierarchy["primary"], *hierarchy["control"]]
    for key in hierarchy["control"]:
        assert result["encodings"][key]["line_style"] == "dash"
        assert result["encodings"][key]["hierarchy"] == "control"
        assert oklch(result["colors"][key])[1] <= 0.11
    for key in hierarchy["primary"]:
        assert result["encodings"][key]["line_style"] != "dash"
        assert result["encodings"][key]["hierarchy"] == "primary"
    # Controls still clear the background contrast screen.
    assert result["metrics"]["screen"]["background_contrast"] is True


def test_joint_color_marker_and_line_encoding_is_unique():
    entities = [{"id": f"sample-{index:02d}", "role": "sample"} for index in range(24)]
    result = plan_semantic_palette({"entities": entities})
    combos = [
        (result["colors"][key], value["marker"], value["line_style"])
        for key, value in result["encodings"].items()
    ]
    assert len(set(combos)) == len(combos) == 24
    # Markers and line styles are each reused, so the joint tuple carries the identity.
    assert len({marker for _, marker, _ in combos}) == 8
    assert len({line for _, _, line in combos}) == 3
    assert "dash" not in {line for _, _, line in combos}


def test_cvd_and_grayscale_separation_metrics_follow_machado_simulations():
    colors = plan_sample_palette({"samples": SAMPLES[:4]})["colors"]
    report = evaluate_palette(colors)
    values = list(colors.values())
    for mode in ("normal", "gray", "protan", "deutan", "tritan"):
        expected = min(
            ciede2000(simulate_color(first, mode), simulate_color(second, mode))
            for position, first in enumerate(values)
            for second in values[position + 1:]
        )
        assert report["mode_minimums"][mode] == pytest.approx(expected, abs=0.002)
    assert report["screening_thresholds"]["minimum_cvd_pair_ciede2000"] == 8
    assert report["screening_thresholds"]["minimum_grayscale_pair_ciede2000"] == 8
    assert report["screen"] == {
        "background_contrast": True,
        "normal": True,
        "cvd": min(report["mode_minimums"]["protan"], report["mode_minimums"]["deutan"]) >= 8,
        "grayscale": report["mode_minimums"]["gray"] >= 8,
    }
    assert all(report["screen"].values())
    # A pair that collapses under deuteranopia is reported as failing the CVD screen.
    weak = evaluate_palette({"first": "#0080FF", "second": "#C000FF"})
    assert weak["mode_minimums"]["normal"] > 20
    assert weak["screen"]["cvd"] is False
    assert weak["mode_minimums"]["deutan"] < 8


def test_categorical_refinement_reaches_best_screen_under_contrast_limit():
    from itertools import combinations

    seed = [value for value in _PALETTES["categorical"] if contrast_ratio(value, "#FFFFFF") >= 3]
    distance = {
        (first, second): _worst_mode([first, second])
        for position, first in enumerate(seed)
        for second in seed[position + 1:]
    }

    def worst(subset):
        return min(distance.get((a, b), distance.get((b, a))) for a, b in combinations(subset, 2))

    best = max(worst(subset) for subset in combinations(seed, 4))
    result = plan_sample_palette({"samples": SAMPLES[:4]})
    assert min(result["metrics"]["mode_minimums"].values()) == pytest.approx(best, abs=0.01)
    assert all(contrast_ratio(value, "#FFFFFF") >= 3 for value in result["colors"].values())


def test_dark_background_adapts_colors_and_reports_low_contrast():
    light = plan_sample_palette({"samples": SAMPLES, "controls": CONTROLS})
    dark = plan_sample_palette({"samples": SAMPLES, "controls": CONTROLS, "background": "#111111"})
    assert set(dark["colors"]) == set(light["colors"])
    assert dark["colors"] != light["colors"]
    assert all(contrast_ratio(value, "#111111") >= 3 for value in dark["colors"].values())
    assert dark["metrics"]["screen"]["background_contrast"] is True
    assert dark["metrics"]["relative_luminance"]["Ag foil"] > 0.3
    # A background with no valid candidate is reported instead of silently accepted.
    impossible = plan_semantic_palette({
        "background": "#808080",
        "entities": [{"id": "Cu"}, {"id": "Ag"}],
    })
    assert impossible["metrics"]["screen"]["background_contrast"] is False
    assert any("background contrast" in warning for warning in impossible["warnings"])


def test_sample_palette_cli_accepts_samples_request(tmp_path):
    request = tmp_path / "samples.json"
    output = tmp_path / "samples-palette.json"
    request.write_text(json.dumps({"samples": SAMPLES, "controls": CONTROLS}), encoding="utf-8")
    from semantic_palette import main

    main([str(request), str(output)])
    result = json.loads(output.read_text(encoding="utf-8"))
    assert set(result["colors"]) == set(SAMPLE_KEYS)
    assert result["hierarchy"]["control"] == ["Ag foil", "Cu foil", "Ti"]


def test_sample_palette_result_exports_through_palette_assets(tmp_path):
    import csv

    import palette_assets

    result = plan_sample_palette({"samples": SAMPLES, "controls": CONTROLS})
    paths = palette_assets.export(result, tmp_path, ("json", "csv", "css", "style"), "nature", "single", None)
    assert {Path(path).name for path in paths} == {"palette.json", "palette.csv", "palette.css", "figure-style.json"}
    rows = list(csv.DictReader((tmp_path / "palette.csv").read_text(encoding="utf-8").splitlines()))
    assert [row["entity_id"] for row in rows] == [*result["hierarchy"]["primary"], *result["hierarchy"]["control"]]
    control_rows = [row for row in rows if row["entity_id"] in CONTROLS]
    assert all(row["line_style"] == "dash" and row["marker"] != "none" for row in control_rows)
    style = json.loads((tmp_path / "figure-style.json").read_text(encoding="utf-8"))
    assert style["legend_order"] == [row["entity_id"] for row in rows]
    assert style["origin_request"]["series_styles"]["Ti"]["line_style"] == 2
    assert style["origin_request"]["series_styles"]["Ag-TiO2/Ti"]["line_style"] == 1
    css = (tmp_path / "palette.css").read_text(encoding="utf-8")
    assert "--scientific-cu-ag-tio2-ti:" in css
