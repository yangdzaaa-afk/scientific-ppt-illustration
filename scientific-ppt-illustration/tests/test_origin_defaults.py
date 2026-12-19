# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from origin_figures import apply_template
from origin_layout import resolve


def test_cuag_axis_weight_is_general_default_and_user_overrides(tmp_path):
    preset = json.loads((ROOT / "assets/origin-layout.json").read_text(encoding="utf8"))
    cfg = {"figures": [{"panels": [{"id": "panel", "source": "data.csv"}]}]}
    cfg, _ = apply_template(cfg, preset)
    opts, _ = resolve(
        {
            k: cfg.get(k, {}) | cfg["figures"][0].get(k, {})
            for k in ("layout_defaults", "project", "profile", "journal", "request")
        }
    )
    assert opts["tick_pt"] == 24
    assert opts["title_pt"] == 28
    assert opts["axis_pt"] == 3
    assert cfg["figures"][0]["layout_defaults"]["axis_pt"] == 3
    cfg["request"] = {"axis_pt": 1.5}
    opts, _ = resolve(
        {
            k: cfg.get(k, {}) | cfg["figures"][0].get(k, {})
            for k in ("layout_defaults", "project", "profile", "journal", "request")
        }
    )
    assert opts["axis_pt"] == 1.5


def test_explicit_axis_weight_resolves_after_project_and_journal():
    values, _ = resolve(
        {
            "project": {"axis_pt": 2},
            "journal": {"axis_pt": 2.5},
            "request": {"axis_pt": 3},
        }
    )
    assert values["axis_pt"] == 3


def test_existing_layout_defaults_are_preserved():
    cfg, _ = apply_template(
        {
            "layout_defaults": {"axis_pt": 2, "line_pt": 1.5},
            "figures": [
                {
                    "layout_defaults": {"axis_pt": 2.5},
                    "panels": [{"id": "p", "source": "data.csv"}],
                }
            ],
        },
        {},
    )
    defaults = cfg["figures"][0]["layout_defaults"]
    assert defaults["axis_pt"] == 2.5
    assert defaults["line_pt"] == 1.5


def test_analysis_preserves_style_and_relocates_references(tmp_path):
    from origin_analysis import analyze

    (tmp_path / "data.csv").write_text("x,y\n1,2\n2,4\n3,6\n", encoding="utf-8")
    config = {
        "jobs": [
            {
                "id": "fit",
                "source": "data.csv",
                "mode": "calibration",
                "symbol_pt": 6,
                "minor_ticks": False,
                "x": "x",
                "y": "y",
                "axes": ["X", "Y"],
            }
        ],
        "learn_from": "paper.pdf",
        "learn_pages": [2],
        "embed_fonts": True,
        "purpose": "si",
        "profile": {"font": "Arial"},
        "request": {"axis_pt": 2},
        "preset": "preset.json",
        "style_source": "style.json",
        "font_devices": ["device.json"],
        "palette": {"mode": "auto"},
        "unknown_analysis_setting": "must not leak",
    }
    source = tmp_path / "jobs.json"
    source.write_text(json.dumps(config), encoding="utf-8")
    output = tmp_path / "nested" / "prepared"
    analyze(source, output)
    request = json.loads((output / "request.json").read_text(encoding="utf-8"))
    for key in ("learn_pages", "purpose", "profile", "request", "palette"):
        assert request[key] == config[key]
    for key in ("learn_from", "preset", "style_source"):
        assert Path(request[key]) == (tmp_path / config[key]).resolve()
    assert Path(request["font_devices"][0]) == (tmp_path / "device.json").resolve()
    panel = request["figures"][0]["panels"][0]
    assert request["embed_fonts"] is True
    assert panel["symbol_pt"] == 6 and panel["minor_ticks"] is False
    assert "unknown_analysis_setting" not in request
    assert (output / request["figures"][0]["panels"][0]["source"]).is_file()


def test_derived_groups_reuse_explicit_colors():
    from unittest.mock import Mock
    from origin_layers import decorate

    plots = [Mock(color=(0, 0, 0)) for _ in range(4)]
    layer = Mock()
    layer.plot_list.return_value = plots
    item = {
        "drawing": {"groups": [0, 0, 1, 1]},
        "curves": [{"name": "A"}, {"name": "A"}, {"name": "B"}, {"name": "B"}],
    }
    colors = ["#123456", "#ABCDEF"]
    decorate(Mock(), [layer], item, None, {"colors": colors})
    assert [p.color for p in plots] == [colors[0], colors[0], colors[1], colors[1]]
    item["colors"] = ["#111111"] * 4
    for p in plots:
        p.color = (17, 17, 17)
    decorate(Mock(), [layer], item, None, {"colors": colors})
    assert all(p.color == (17, 17, 17) for p in plots)


def test_added_layer_uses_explicit_white_background():
    from unittest.mock import Mock
    from origin_layers import extra_layer

    op = Mock()
    op.ocolor.return_value = 16777215
    graph = Mock()
    layer = extra_layer(op, graph, (10, 20, 30, 40))
    op.ocolor.assert_called_once_with((255, 255, 255))
    layer.lt_exec.assert_any_call("layer.factor=1;layer.color=16777215;")


def test_four_equal_panels_balance_unless_columns_chosen():
    panels = [{"source": "x.csv", "id": str(i)} for i in range(4)]
    for override in ({}, {"columns": 3}, {"columns": 1}):
        cfg, _ = apply_template(
            {"figures": [{"panels": panels}], "layout_defaults": override}, {}
        )
        options, _ = resolve(cfg["figures"][0] | {"panels": panels})
        assert options["columns"] == override.get("columns", 2)


def test_geometric_plots_preserve_angles_without_cropping():
    import math
    from origin_layers import equal_limits

    limits = {"xlim": [-1, 2, 0.5], "ylim": [-2, 2, 0.5]}
    for aspect in (0.4, 1, 44.25 / 35.65, 2):
        x, y = equal_limits(limits, aspect)
        assert math.isclose((x[1] - x[0]) / (y[1] - y[0]), aspect)
        assert x[0] <= -1 and x[1] >= 2 and y[0] <= -2 and y[1] >= 2
        assert x[2] == y[2] == 0.5


def test_publication_source_points_scale_from_print_targets():
    from origin_publication import source_points, needs_change

    values = source_points({"tick_pt": 6, "title_pt": 7}, 44.25, 35.65, 1)
    assert values["tick_pt"] == 7.447
    assert values["title_pt"] == 8.689
    assert needs_change(
        {
            "print_targets": {"tick_pt": 6},
            "layer_mm": [44.25, 35.65],
            "layer_factor": 1,
            "source_points": {"tick_pt": 7.455},
        },
        35.65,
    ) is True
    assert needs_change(
        {
            "print_targets": {"tick_pt": 6},
            "layer_mm": [44.25, 44.25],
            "layer_factor": 1,
            "source_points": {"tick_pt": 7.455},
        },
        35.65,
    ) is False
