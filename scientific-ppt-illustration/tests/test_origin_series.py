# SPDX-License-Identifier: MIT
"""Physical sizes, linked legends and series-specific native Origin styling."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_legend import ink_mask, legend_rows, legend_text, policy
from origin_profiles import prepare_profiles
from origin_publication import source_points, stored_points, targets
from origin_series import apply_series, resolve_plots, validate_windows, windows


def test_order_stable_with_errors():
    a = {"source": "a.csv", "series": ["Ag", "Cu"], "kind": "line_symbol"}
    b = {
        "source": "b.csv",
        "series": ["Cu", "Ag"],
        "kind": "line_symbol",
        "curve_styles": [{}, {"line_style": 4}],
    }
    cfg = {
        "figures": [{"panels": [a, b]}],
        "series_styles": {
            "Ag": {"marker": "square"},
            "Cu": {"marker": "circle", "fill": "open"},
        },
        "series_colors": {"Cu": "#515151", "Ag": "#F14040"},
    }
    prepare_profiles(cfg, {})
    assert a["colors"] == b["colors"][::-1]
    assert b["curve_styles"][0] == a["curve_styles"][1]
    assert b["curve_styles"][1] == {"marker": "square", "line_style": 4}
    resolve_plots(b, [{"yerr": 2}, {"yerr": -1}])
    plots = [Mock(), Mock(), Mock()]
    layer = Mock()
    layer.plot_list.return_value = plots
    apply_series(layer, b, symbol_pt=8.5)
    assert not plots[1].mock_calls
    assert plots[0].symbol_size == plots[2].symbol_size == 8.5
    plots[0].set_int.assert_any_call("symbol.kind", 2)
    plots[2].set_int.assert_any_call("line.type", 4)
    b["legend_policy"] = {"order": ["Ag", "Cu"]}
    text = r"\l(1) %(1)" + "\r\n" + r"\l(3) %(3)"
    rows = legend_rows(b, text)
    assert rows == [r"\l(3) %(3)", r"\l(1) %(1)"]
    assert legend_rows(b, legend_text(rows, 2)) == rows
    with pytest.raises(ValueError, match="linked XY"):
        legend_rows(b, text + " extra")
    b["legend_policy"]["order"] = ["Ag"]
    with pytest.raises(ValueError, match="every distinct"):
        legend_rows(b, text)


@pytest.mark.parametrize(
    "options",
    [
        {"columns": True},
        {"columns": 0},
        {"order": "unknown"},
        {"order": ["A", "A"]},
    ],
)
def test_policy(options):
    with pytest.raises(ValueError):
        policy(options)


def test_light_trace():
    im = Image.new("RGB", (60, 40), "white")
    im.paste("#F1F2F3", (0, 10, 60, 11))
    assert ink_mask(im).sum() == 60


def test_limits_and_ticks():
    spec = {
        "axis_options": {"x": {"range": [-0.85, 0.15], "step": 0.2, "minor_count": 1}}
    }
    validate_windows(spec)
    layer = Mock()
    layer.axis.return_value = SimpleNamespace(
        scale=1, limits=(-0.85, 0.15, 0.2), set_limits=Mock()
    )
    layer.get_int.return_value = 1
    windows(layer, spec)
    layer.axis("x").set_limits.assert_called_with(-0.85, 0.15, step=0.2)
    windows(layer, spec, verify=True)
    layer.axis("x").limits = (-0.85, 0.15, 0.3)
    with pytest.raises(ValueError, match="window"):
        windows(layer, spec, verify=True)


@pytest.mark.parametrize(
    "options",
    [
        {"range": [1, 0]},
        {"range": [0, float("inf")]},
        {"step": True},
        {"minor_count": 1.5},
        {"step": 0},
        {"max": 4},
    ],
)
def test_bad_windows(options):
    with pytest.raises(ValueError):
        validate_windows({"axis_options": {"x": options}})


def test_marker_interval_and_roundtrip():
    p = {"curve_styles": [{"marker_every": 10}], "kind": "line_symbol"}
    resolve_plots(p, [{"yerr": -1}])
    layer = Mock()
    trace = Mock()
    layer.plot_list.return_value = [trace]
    apply_series(layer, p)
    trace.set_cmd.assert_called_once_with("-skip 10")
    trace.get_int.side_effect = {"symbol.skip": 1, "symbol.skippts": 10}.__getitem__
    apply_series(layer, p, verify=True)
    trace.get_int.side_effect = None
    trace.get_int.return_value = 0
    with pytest.raises(ValueError, match="interval"):
        apply_series(layer, p, verify=True)
    with pytest.raises(ValueError, match="error"):
        resolve_plots(p, [{"yerr": 2}])
    with pytest.raises(ValueError, match="line_symbol"):
        resolve_plots(p, [{"kind": "scatter", "yerr": -1}])


def test_print_dimensions_respect_source_overrides_and_plot_kinds():
    spec = {"publication_pt": {"symbol_pt": 3.5, "legend_pt": 7}}
    assert targets(spec, {}, {"kind": "line_symbol"}) == spec["publication_pt"]
    assert targets(spec, {}, {"symbol_pt": 12, "kind": "scatter"}) == {"legend_pt": 7}
    assert targets(spec, {}, {"kind": "line", "legend": "hide"}) == {}
    assert targets(spec, {}, {"kind": "scatter", "drawing": {"diameters": 1}}) == {}
    assert stored_points(source_points(spec["publication_pt"], 100, 50, 1)) == {
        "symbol_pt": 7,
        "legend_pt": 14,
    }
