# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_scales import levels_and_colors, origin_binding, scale


def test_linear_scale_uses_declared_numeric_domain_and_interpolates_stops():
    spec = scale({
        "quantity": "charge density",
        "unit": "e Å-3",
        "domain": [-1, 1],
        "normalization": "two_slope",
        "center": 0,
        "colors": ["#0000FF", "#FFFFFF", "#FF0000"],
        "bands": 5,
        "source": "user data",
    })
    edges, colors = levels_and_colors(spec)
    assert edges == pytest.approx([-1.0, -0.6, -0.2, 0.2, 0.6, 1.0])
    assert len(colors) == 5
    assert colors[0].startswith("#") and colors[-1].startswith("#")


def test_origin_binding_rejects_hidden_palette_overrides():
    spec = scale({
        "quantity": "intensity", "unit": "a.u.", "domain": [0, 10],
        "colors": ["#FFFFFF", "#000000"],
    })
    bound = origin_binding({"kind": "contour", "x": [0, 1]}, spec)
    assert bound["visual_scale"]["quantity"] == "intensity"
    with pytest.raises(ValueError, match="palette overrides"):
        origin_binding({"kind": "contour", "palette": ["red"]}, spec)
