# SPDX-License-Identifier: MIT
"""Role-bound raw Excel percentage points on native stacked/overlay axes."""
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_combo import organization
from origin_native import create, table

HEAD = ["Potential (V)", "Overlay A", "Stack B", "Overlay B", "Stack A"]
ROWS = [[-.55, .81, .245, .53, .365], [-.61, .88, .27, .56, .402]]
PANEL = dict(kind="stacked_combo", axes=[HEAD[0], "Stack (fraction)"],
             stack=["Stack A", "Stack B"], right_title="Overlay (fraction)",
             right=[dict(column="Overlay B", kind="line"), dict(column="Overlay A", kind="scatter")],
             sheet="Measured", header_row=2)


def source(folder, formats, *, text=None):
    book = Workbook()
    book.active["A1"] = "Unselected"
    sheet = book.create_sheet("Measured")
    sheet.append(["Run 12"])
    sheet.append(HEAD)
    for row in ROWS:
        sheet.append(row)
    for cell, fmt in formats.items():
        sheet[cell].number_format = fmt
    if text:
        sheet[text] = "36.5%"
    p = folder/"signal.xlsx"
    book.save(p)
    book.close()
    return p


@pytest.mark.parametrize("axis,cell,side", [("left","C3","左轴"),("left","E4","左轴"),
                                             ("right","B3","右轴"),("right","D4","右轴"),
                                             ("x","A3","X 轴")])
def test_displayed_fraction_on_its_own_percent_axis_fails_before_any_new_project(tmp_path, axis, cell, side):
    p = source(tmp_path, {cell: "0.0%"})
    before = p.read_bytes()
    panel = dict(PANEL, axes=list(PANEL["axes"]))
    if axis == "right":
        panel["right_title"] = "Recovery [%]"
    else:
        panel["axes"][axis == "left"] = "Dose (%)"
    # create() must reject in its real reader, before op.new().
    with pytest.raises(ValueError, match="Measured!"+cell+".*"+side):
        create(None, p, panel, {}, {})
    assert p.read_bytes() == before


@pytest.mark.parametrize("axis,formats", [
    ("left", {"B3":"0.0%", "D4":"0.0%"}),
    ("right", {"C3":"0.0%", "E4":"0.0%"}),
    ("both", {"B3":'0.0"%"', "D4":r"0.0\%", "E4":"0.00;[Red]0%"}),
    ("neither", {"B3":"0.0%", "C4":"0.0%", "E4":"0.0%"}),
    ("both", {}),
])
def test_raw_points_fraction_opposite_axis_and_source_order_are_not_modified(tmp_path, axis, formats):
    p = source(tmp_path, formats)
    before = p.read_bytes()
    panel = dict(PANEL, axes=[HEAD[0], "Stack (%)" if axis in ("left","both") else "Stack (fraction)"],
                 right_title="Overlay (%)" if axis in ("right","both") else "Signal at 10% strain")
    headers, values = table(p, panel)
    assert headers == HEAD and values.tolist() == ROWS
    assert organization(headers, values, panel) == [4, 2, 3, 1]
    assert p.read_bytes() == before


def test_text_percentage_not_coerced_or_rescaled(tmp_path):
    p = source(tmp_path, {}, text="C4")
    with pytest.raises(ValueError):
        create(None, p, dict(PANEL, axes=[HEAD[0],"Composition (%)"]), {}, {})
