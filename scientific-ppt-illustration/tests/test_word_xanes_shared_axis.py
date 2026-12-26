# SPDX-License-Identifier: MIT
"""A single measured energy coordinate remains a *single editable cell* across series."""
from io import BytesIO
import json
from pathlib import Path
import sys

from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries
from pptx import Presentation
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request
from test_word_xanes_report import Q, fixture, digest
from reference_chart_figure import verify_chart_tables
from shared_axis_xy import SharedAxisXY


def ref(series, node):
    return series._element.xpath(f"c:{node}/*/c:f")[0]


def addresses(sheet, formula):
    col, first, col2, last = range_boundaries(formula.split("!", 1)[1])
    assert col == col2
    return [sheet.cell(row, col) for row in range(first, last+1)]


@pytest.mark.parametrize("ascending,stated", [(False, False), (True, True)])
def test_shared_source_becomes_one_editable_x_column_not_three_copies(tmp_path, ascending, stated):
    paths = fixture(tmp_path)
    h, *rows = paths[2].read_text().splitlines()
    rows = [",".join([str(float(r.split(",")[0])/1000), *r.split(",")[1:]]) for r in rows]
    if ascending:
        rows.reverse()
    paths[2].write_text("\n".join([h.replace("(eV)", "(keV)"), *rows])+"\n")
    frozen = [digest(x) for x in paths]
    q = Q.replace("能量是 eV", "能量是 keV") + ("各条谱线共用一列能量。" if stated else "")
    dest = tmp_path/"new"
    assert run_request(q, sources=paths[::-1], destination=dest)["status"] == "succeeded"
    assert frozen == [digest(x) for x in paths]
    ppt = dest/"briefing.pptx"
    slide = Presentation(ppt).slides[0]
    chart = next(s.chart for s in slide.shapes if s.has_chart)
    expected = [[float(r.split(",")[0])*1000, *map(float, r.split(",")[1:])] for r in rows]
    names = h.split(",")[1:]
    with BytesIO(chart.part.chart_workbook.xlsx_part.blob) as stream:
        wb = load_workbook(stream)
    sheet = wb.active
    assert [c.value for c in sheet[1]] == ["Photon energy (eV)", *names]
    assert (sheet.max_row, sheet.max_column) == (len(rows)+1, len(names)+1)
    for cells, row in zip(list(sheet.values)[1:], expected, strict=True):
        assert cells == pytest.approx(row)
    for i, (s, name) in enumerate(zip(chart.series, names, strict=True), 1):
        assert s.name == sheet[ref(s,"tx").text.split("!")[1].replace("$","")].value == name
        for tag, col in (("xVal",0), ("yVal",i)):
            assert [c.value for c in addresses(sheet, ref(s,tag).text)] == pytest.approx([r[col] for r in expected])
            assert [float(n.text) for n in s._element.xpath(f"c:{tag}/*/*/c:pt/c:v")] == pytest.approx([r[col] for r in expected])
    # Exercise the cell each series would consume, *not* its already-written numeric cache.
    sheet["A4"].value = 123.456
    assert [addresses(sheet, ref(s,"xVal").text)[2].value for s in chart.series] == [123.456]*len(names)
    sheet["C4"].value = .12345
    assert [addresses(sheet, ref(s,"yVal").text)[2].value for s in chart.series] == [expected[2][1], .12345, expected[2][3]]
    assert json.loads((dest/"crossings.json").read_text())["crossings"][0]["first_up_eV"] == pytest.approx(9002)
    receipt = json.loads((dest/"receipt.json").read_text())
    assert receipt["chart_data_binding"] == "one_shared_energy_column_eV"
    assert receipt["crossing_table_updates"] == "static_snapshot_rerun_from_sources"
    assert json.loads((dest/"references.json").read_text())["companion"]["source_sha256"] == frozen[1]
    wb.close()


@pytest.mark.parametrize("suffix", [
    "原生图的两条谱线共用一列能量。", "不要让各条谱线共用一列能量。",
    "原生图的三条谱线共用一列能量，然后自动更改 Word 图注。", "原生图的三条谱线各用单独的能量列。",
])
def test_wrong_count_negation_or_extra_operations_do_not_partially_publish(tmp_path, suffix):
    sources = fixture(tmp_path)
    before = [digest(s) for s in sources]
    out = tmp_path/"new"
    assert run_request(Q+suffix, sources=sources, destination=out)["status"] != "succeeded"
    assert not out.exists() and [digest(s) for s in sources] == before


def test_equal_numeric_values_must_not_mask_wrong_binding(tmp_path):
    import numpy as np
    paths = fixture(tmp_path)
    out = tmp_path/"ok"
    assert run_request(Q, sources=paths, destination=out)["status"] == "succeeded"
    p = Presentation(out/"briefing.pptx")
    shape = next(s for s in p.slides[0].shapes if s.has_chart)
    # Duplicate numerical Y columns AND their caches, then bind the second
    # series to the first's Y cells. Values still agree; editable ownership does not.
    chart = shape.chart
    v = list(chart.series[0].values)
    with BytesIO(chart.part.chart_workbook.xlsx_part.blob) as stream:
        book = load_workbook(stream)
    for cell, y in zip(addresses(book.active,ref(chart.series[1],"yVal").text),v,strict=True):
        cell.value = y
    buf = BytesIO(); book.save(buf); book.close()
    chart.part.chart_workbook.update_from_xlsx_blob(buf.getvalue())
    for pt,y in zip(chart.series[1]._element.xpath("c:yVal/*/*/c:pt/c:v"),v,strict=True):
        pt.text = str(y)
    ref(chart.series[1],"yVal").text = ref(chart.series[0],"yVal").text
    altered = tmp_path/"misbound.pptx"; p.save(altered)
    header, *raw = paths[2].read_text().splitlines()
    vals = np.array([[float(v) for v in row.split(",")] for row in raw])
    vals[:,2] = vals[:,1]
    entries = [(dict(id=shape.name,kind="line"),header.split(","),vals)]
    verify_chart_tables(altered, entries)  # ordinary value-only check cannot see this
    with pytest.raises(ValueError, match="separate Y column"):
        verify_chart_tables(altered, entries, shared_x_title="Photon energy (eV)")


def test_nonshared_observations_do_not_gain_one_axis():
    d = SharedAxisXY("Photon energy (eV)")
    for name, x in (("Sample A", 120.25), ("Sample B", 120.30)):
        s = d.add_series(name); s.add_data_point(x, .3)
    with pytest.raises(ValueError, match="Independent XY"):
        _ = d.xlsx_blob
