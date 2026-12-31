"""Synthetic XLSX through preflight, the public build CLI and Origin call boundary."""
import json
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from openpyxl import Workbook

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import origin_figures
import origin_session
from origin_errors import preview
from origin_native import table, verify_axes


def book(tmp_path, headers, rows=None):
    path = tmp_path / "原表.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "测试"
    ws.append(headers)
    for row in rows or [list(range(len(headers))), list(range(10, 10 + len(headers)))]:
        ws.append(row)
    wb.save(path)
    wb.close()
    return path


def request(path, **options):
    config = path.with_suffix(".json")
    panel = dict(id="panel1", source=path.name, **options)
    config.write_text(json.dumps({"figures": [{"panels": [panel]}]}), encoding="utf8")
    return config


@pytest.mark.parametrize("headers", [
    ["X", "Cu10_SEM", "Cu1", "Cu_SD", "Cu10", "Cu1_SD", "Cu"],
    ["X", "Cu1_SD", "Cu", "Cu10", "Cu_SD", "Cu10_SEM", "Cu1"],
])
def test_reordered_exact_source_and_cli(tmp_path, headers):
    src = book(tmp_path, headers)
    before = src.read_bytes()
    out = subprocess.run([sys.executable, SCRIPTS/"origin_errors.py", src], text=True,
                         check=True, capture_output=True)
    result = json.loads(out.stdout)
    assert result["axes"] is None
    pairs = result["error_pairing"]["pairs"]
    assert {p["y_header"]: p["error_header"] for p in pairs} == {
        "Cu": "Cu_SD", "Cu1": "Cu1_SD", "Cu10": "Cu10_SEM"}
    assert [m["source_columns"] for m in result["column_map"]] == [
        [0, headers.index(p["y_header"]), headers.index(p["error_header"])] for p in pairs]
    assert src.read_bytes() == before


@pytest.mark.parametrize("headers,reason", [
    (["x", "Cu1", "Cu10", "Cu_SD"], "同名样品"),
    (["x", "A (mA)", "A_SD(A)"], "单位"),
    (["x", "a (mA)", "a_SD(MA)"], "单位"),
    (["x", "A", "A_SD", "A_SE"], "不唯一"),
    (["x", "A", "A_SD", "A_SD"], "不唯一"),
    (["x", "A", "A", "A_SD"], "不唯一"),
    (["x", "A", "SD"], "同名样品"),
    (["x", "A", "A_CI_lower", "A_CI_upper"], "同名样品"),
    (["x", "Cu₁", "Cu1_SD"], "同名样品"),
    (["x", "Cu", "cu_SD"], "同名样品"),
])
def test_no_guess(tmp_path, headers, reason):
    with pytest.raises(ValueError, match=reason) as exc:
        preview(book(tmp_path, headers))
    assert "curves" in str(exc.value) and "索引" in str(exc.value)


def test_chinese_and_roles(tmp_path):
    path = book(tmp_path, ["时间", "样品甲平均值（伏）", "样品乙", "样品甲标准差（伏）", "样品乙标准误",
                           "C 95% CI [mV]", "C [mV]", "SeO2"])
    panel = {}
    headers, data = table(path, panel)
    assert [p["role"] for p in panel["error_pairing"]["pairs"]] == ["SD", "SE", "CI"]
    assert data.shape == (2, 11)
    assert headers[1::3][:3] == ["样品甲平均值（伏）", "样品乙", "C [mV]"]
    np.testing.assert_array_equal(data[0], [0, 1, 3, 0, 2, 4, 0, 6, 5, 0, 7])
    assert panel["column_map"][-1]["yerr"] == -1
    again = table(path, panel)
    np.testing.assert_array_equal(data, again[1])
    assert all(p["method"] == "auto" for p in panel["error_pairing"]["pairs"])


def test_explicit_wins_no_ghost_signals(tmp_path):
    path = book(tmp_path, ["X", "A", "A_SD", "A_SD", "A_SE", "B_SEM", "B", "C_SD"])
    cfg = request(path, auto_yerr=True, curves=[dict(x=0, y="A", yerr=3), dict(x=0, y="B", name="A alias")])
    result = preview(cfg)
    assert result["headers"] == ["X", "A", "A_SD", "X", "A alias", "B_SEM"]
    assert [b["source_columns"] for b in result["column_map"]] == [[0, 1, 3], [0, 6, 5]]
    assert [p["method"] for p in result["error_pairing"]["pairs"]] == ["explicit", "auto"]
    assert [p["column"] for p in result["error_pairing"]["unused"]] == [2, 4, 7]


def test_explicit_cannot_bypass_units(tmp_path):
    path = book(tmp_path, ["X", "A (mA)", "A_SD(A)"])
    with pytest.raises(ValueError, match="单位"):
        table(path, {"curves": [{"x": 0, "y": 1, "yerr": 2}]})


@pytest.mark.parametrize("error", [-1, None, True, "nan"])
def test_reading_checks(tmp_path, error):
    path = book(tmp_path, ["x", "A", "A_SD"], [[1, 10, .1], [2, 20, error]])
    with pytest.raises(ValueError, match="Invalid yerr at row 3"):
        preview(path)


def test_sheet_scope(tmp_path):
    wb = Workbook()
    wb.active.title = "一"
    for ws in (wb.active, wb.create_sheet("二")):
        ws.append(["备注"])
        ws.append(["x", "A", "A_SD" if ws.title == "一" else "A_SE"])
        ws.append([1, 10, 1])
        ws.append([2, 15, 2])
    path = tmp_path/"two.xlsx"
    wb.save(path)
    wb.close()
    with pytest.raises(ValueError, match="worksheet"):
        preview(path)
    opts = dict(auto_yerr=True, header_row=2, curves=[dict(sheet=s, x=0, y=1) for s in ("二", "一")])
    result = preview(request(path, **opts))
    assert [(p["sheet"], p["role"]) for p in result["error_pairing"]["pairs"]] == [("二", "SE"), ("一", "SD")]


@pytest.mark.parametrize("bare", [True, False])
def test_public_build_to_native_plot(tmp_path, monkeypatch, bare):
    path = book(tmp_path, ["X", "Cu1_SD", "Cu1"])
    cfg = path if bare else request(path, auto_yerr=True, kind="scatter")
    op = MagicMock()
    ws = op.new_sheet.return_value
    layer = op.new_graph.return_value[0]

    class ReachedNativePlot(Exception):
        pass

    layer.add_plot.side_effect = ReachedNativePlot
    monkeypatch.setattr(origin_session, "origin_session", lambda: nullcontext(op))
    monkeypatch.setattr(sys, "argv", ["origin_figures.py", "build", str(cfg), str(tmp_path/"new.opju")])
    with pytest.raises(ReachedNativePlot):
        origin_figures.main()
    layer.add_plot.assert_called_once_with(ws, 1, 0, type="l" if bare else "s", colyerr=2)
    assert [c.kwargs["axis"] for c in ws.from_list.call_args_list] == ["X", "Y", "E"]
    assert ws.from_list.call_args_list[-1].args == (2, [1., 11.])
    panel = {}
    table(path, panel)
    graph = MagicMock()
    graph[0].plot_list.return_value = []
    with pytest.raises(ValueError, match="Changed Origin Y or error binding"):
        verify_axes(graph, panel)


def test_percent_format_not_absolute_error(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["x", "A (%)", "A_SD (%)"])
    ws.append([1, 12, .01])
    ws.append([2, 15, .02])
    ws["C2"].number_format = "0.0%"
    path = tmp_path / "format.xlsx"
    wb.save(path)
    wb.close()
    with pytest.raises(ValueError, match="C2.*百分比"):
        preview(path)


def test_reject_bound_or_relative_error(tmp_path):
    for name in ("A_CI95_upper", "A_RSD", "A置信区间下限"):
        with pytest.raises(ValueError, match="半宽"):
            preview(book(tmp_path, ["x", "A", name]))
    p = preview(book(tmp_path, ["x", "A", "A_CI95_half_width"]))
    assert p["error_pairing"]["pairs"][0]["role"] == "CI"


def test_error_as_first_column_requires_real_x(tmp_path):
    path = book(tmp_path, ["A_SD", "X", "A"])
    with pytest.raises(ValueError, match="第一列"):
        preview(path)
    cfg = request(path, auto_yerr=True, curves=[dict(x="X", y="A")])
    assert preview(cfg)["column_map"][0]["source_columns"] == [1, 2, 0]
