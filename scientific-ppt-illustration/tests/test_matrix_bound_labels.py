# SPDX-License-Identifier: MIT
"""Matrix legend precision is a display choice, not a data transform."""
from math import nextafter
from pathlib import Path
import json
import sys

import numpy as np
import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from panel_delivery import _matrix_bound_labels, build


@pytest.mark.parametrize("lo,hi,expected", [
    (0.009729115609163175, 0.13202107948697592, ("0.009729", "0.132")),
    (-3.141592653589793e-12, 2.718281828459045e-12, ("-3.142e-12", "2.718e-12")),
    (-0.0, 7.0, ("-0.0", "7.0")),
    (0.125, 0.125, ("0.125", "0.125")),
    (1.0, nextafter(1.0, 2.0), ("1.0", "1.0000000000000002")),
])
def test_auto_bound_labels(lo, hi, expected):
    assert _matrix_bound_labels(lo, hi, {}) == expected


def test_relative_to_the_displayed_span_not_the_large_offset():
    lo, hi = 123.456789012341234, 123.456789042345678
    a, b = map(float, _matrix_bound_labels(lo, hi, {}))
    assert a < b and max(abs(a - lo), abs(b - hi)) <= (hi - lo) * 0.005


@pytest.mark.parametrize("options", [{"decimals": 1}, {"decimals": True}, {"decimals": 13}])
def test_honor_requested_places_or_reject(options):
    with pytest.raises(ValueError):
        _matrix_bound_labels(-0.001, 0.001, options)


@pytest.mark.parametrize("style, expected", [
    ({}, ("0.1181", "1.567")),
    ({"color_scale": {"decimals": 5}}, ("0.11813", "1.56705")),
])
def test_reopened_matrix_has_short_editable_labels_and_roundtrip_values(tmp_path, style, expected):
    values = [[0.11812955576368206, 0.2], [1.567047338141501, 0.31]]
    src = tmp_path / "field.csv"
    src.write_text("x,y,z\n" + "".join(f"{x},{y},{v}\n" for y,row in enumerate(values)
                                      for x,v in enumerate(row)))
    cfg = tmp_path / "job.json"
    quantity = "Signal 0.12345678901234567"
    cfg.write_text(json.dumps({"jobs": [dict(id="Field", mode="descriptor", source=src.name,
        x="x", y="y", z="z", axes=["X", "Y"], quantity=quantity, unit="V", **style)]}))
    out = tmp_path / "bundle"
    build("field_panels", cfg, out)
    slide = Presentation(out / "figures.pptx").slides[0]
    assert slide.shapes[0].text == quantity + " (V)"
    native = {s.name: s for s in slide.shapes[1].shapes}
    for key, text, value in zip(("minimum", "maximum"), expected, (values[0][0], values[1][0])):
        shape = native["Field / colorbar " + key]
        assert shape.text == text and len(shape.text_frame.paragraphs[0].runs) == 1
        assert shape._element.nvSpPr.cNvPr.get("descr") == "Unrounded colorbar value: " + str(value)
    assert np.array_equal(np.loadtxt(out / "panels/Field.csv", delimiter=","), values)
