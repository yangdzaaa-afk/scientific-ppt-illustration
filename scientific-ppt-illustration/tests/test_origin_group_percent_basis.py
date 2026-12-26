# SPDX-License-Identifier: MIT
"""Percent tick units and raw Excel values must agree before an Origin host handoff."""
import csv
import hashlib
from pathlib import Path
import struct
import sys
from unittest.mock import patch

from openpyxl import Workbook
from openpyxl.formatting.rule import Rule
from openpyxl.styles import Font
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.numbers import NumberFormat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_native import table
from scientific_ppt import plan_request, run_request

REQUEST = "用 Origin 在同一图层绘制原生分组折线，第一列为 X，其余列为 Y，纵轴为“产率 (%)”，组内批量换色，并作为可编辑 Origin 对象嵌入新建 PPT，保留原始数据和图例"
HEAD = ["Time (h)", "sample_1", "sample_2"]
ROWS = [(0, 0.125, 20), (1, 0.375, 50), (2, 0.6125, 70)]


def bookfile(path, *, head=HEAD, cell_formats=(), conditional=None, column_style=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "Replicates"
    sheet.append(head)
    for row in ROWS:
        sheet.append(row)
    for addr, fmt in cell_formats:
        sheet[addr].number_format = fmt
    if column_style:
        sheet.column_dimensions["B"].number_format = "0.0%"
    if conditional:
        style = (DifferentialStyle(numFmt=NumberFormat(numFmtId=164,formatCode="0.0%"))
                 if conditional == "format" else DifferentialStyle(font=Font(color="FF0000")))
        sheet.conditional_formatting.add("B2:B3", Rule(type="expression",formula=["TRUE"],dxf=style))
    book.save(path)
    book.close()
    return path


def expected():
    return hashlib.sha256(b"".join(struct.pack("<3d",*row) for row in ROWS)).hexdigest()


@pytest.mark.parametrize("axis", ["产率 (%)", "Yield [%]", "Yield / %", "收率（％）", "百分比", "Yield, %", "Yield %"])
def test_mixed_scale_refuses_before_host(tmp_path, axis):
    source = bookfile(tmp_path/"raw.xlsx", cell_formats=[("B3","0.00%"),("C3",'0.00"%"')])
    frozen = source.read_bytes()
    query = REQUEST.replace("产率 (%)",axis)
    binding = plan_request(query, sources=source)["source_binding"]
    assert "table" not in binding and "Replicates!B3" in str(binding["missing_inputs"])
    assert "0.375" in str(binding["missing_inputs"]) and "分数" in str(binding["missing_inputs"])
    with patch("origin_figures.build") as native:
        dest=tmp_path/"new"
        state=run_request(query, sources=source, destination=dest, allow_host=True)
    assert state["status"]=="needs_input" and not native.called and not dest.exists()
    assert source.read_bytes()==frozen


@pytest.mark.parametrize("fmt", ["General", "0.000", '0.00"%"', r"0.000\%", "0.0;[Red]0.0%"])
def test_raw_points_and_literal_or_unused_percent_marker_are_not_rescaled(tmp_path,fmt):
    source=bookfile(tmp_path/"raw.xlsx",cell_formats=[("B2",fmt),("B3",fmt),("B4",fmt)],conditional="color")
    binding=plan_request(REQUEST,sources=source)["source_binding"]
    assert binding["table"]["columns"]==HEAD and binding["table"]["numbers_sha256"]==expected()
    assert binding["missing_inputs"]==["allow_host"]
    assert binding["parameters"]["series_in_source_order"]==HEAD[1:]
    assert binding["parameters"]["panel"]["group_curves"]=="require"


@pytest.mark.parametrize("kwargs,cell", [
    (dict(conditional="format"),"B2"),(dict(column_style=True),"B2"),
    (dict(cell_formats=[("B4","[>0.5]0%;0.00")]),"B4"),
])
def test_unresolved_formats_name_the_selected_cell(tmp_path,kwargs,cell):
    raw=bookfile(tmp_path/"raw.xlsx",**kwargs)
    with pytest.raises(ValueError,match="Replicates!"+cell):
        table(raw, {"group_curves":"require","axes":[HEAD[0],"Yield (%)"]})


def test_x_and_y_axis_scope_and_raw_fraction_escape(tmp_path):
    raw=bookfile(tmp_path/"raw.xlsx",head=["Dose (%)",*HEAD[1:]],cell_formats=[("A3","0%")])
    assert "Replicates!A3" in str(plan_request(REQUEST,sources=raw)["source_binding"]["missing_inputs"])
    raw=bookfile(tmp_path/"control.xlsx",cell_formats=[("B2","0.00%"),("A3","0%")])
    # The user is requesting the underlying fraction: don't multiply by 100.
    for title in ("Yield (fraction)","Signal at 10% strain"):
        binding=plan_request(REQUEST.replace("产率 (%)",title),sources=raw)["source_binding"]
        assert binding["missing_inputs"]==["allow_host"] and binding["table"]["numbers_sha256"]==expected()
    plain=tmp_path/"points.csv"
    with plain.open("w",newline="") as stream:
        writer=csv.writer(stream);writer.writerow(HEAD);writer.writerows(ROWS)
    assert plan_request(REQUEST,sources=plain)["source_binding"]["table"]["numbers_sha256"]==expected()
