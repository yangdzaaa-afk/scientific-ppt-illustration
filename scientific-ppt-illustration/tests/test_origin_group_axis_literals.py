# SPDX-License-Identifier: MIT
"""The grouped-table grammar must not normalize an author's quoted display text."""
import hashlib
from pathlib import Path
import struct
import sys
from unittest.mock import patch

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_native import origin_text
from route_support import grouped_raw_request
from scientific_ppt import plan_request, run_request


Q = '用 Origin 在同一图层绘制原生分组折线，第一列为 X，其余列为 Y，纵轴为“{}”，组内批量换色'
EMBED = '，并作为可编辑 Origin 对象嵌入新建 PPT，保留原始数据和图例'
HEAD = ["Time (h)", "replicate ¹", "replicate 1"]
ROWS = [(0, .125, 1.25), (1, .25, .75), (2, .5, .125)]
EXPECTED = hashlib.sha256(b"".join(struct.pack("<3d", *row) for row in ROWS)).hexdigest()


@pytest.fixture
def source(tmp_path):
    p = tmp_path / "isotopes.csv"
    p.write_text(",".join(HEAD) + "\n" + "\n".join(",".join(map(str, row)) for row in ROWS), encoding="utf-8")
    return p


@pytest.mark.parametrize(("title", "native"), [
    ("¹³CO₂ / ¹²CO₂", r"\+(13)CO\-(2) / \+(12)CO\-(2)"),
    ("13CO2 / 12CO2", "13CO2 / 12CO2"),     # true numeric labels are not inferred
    ("CO_{2} / CO^{2}", r"CO\-(2) / CO\+(2)"),  # existing explicit formula authoring still works
    ("Intensity (s⁻¹)", r"Intensity (s\+(−1))"),
    ("¹³CO₂／¹²CO₂", r"\+(13)CO\-(2)／\+(12)CO\-(2)"),
    ("e\u0301 / ㎚", "e\u0301 / ㎚"),            # no canonical/compatibility substitution
    ("G' / G\"", "G' / G\""),                   # different quotes are literal inside “...”
])
def test_scientific_title_and_coordinates_are_separate(source, title, native):
    frozen = source.read_bytes()
    bind = plan_request(Q.format(title), sources=source)["source_binding"]
    assert bind["parameters"]["panel"] == {"kind": "line", "group_curves": "require",
                                          "axes": [HEAD[0], title]}
    assert bind["table"] == {"columns": HEAD, "rows": len(ROWS), "numbers_sha256": EXPECTED}
    assert bind["missing_inputs"] == ["allow_host"] and source.read_bytes() == frozen
    assert origin_text(bind["parameters"]["panel"]["axes"][1]) == native


@pytest.mark.parametrize(("opening", "closing"), [('“','”'), ('‘','’'), ('"','"'), ("'","'"), ('＂','＂'), ('＇','＇')])
def test_fullwidth_syntax_does_not_change_the_axis_or_hide_operations(source, opening, closing):
    title = "¹³CO₂"
    q = Q.replace("Origin","Ｏｒｉｇｉｎ").replace(" X"," Ｘ").replace(" Y"," Ｙ")
    q = q.replace("纵轴为“","Ｙ轴标题＝"+opening).replace("”，",closing+"，").format(title)
    assert grouped_raw_request(q,source)["panel"]["axes"] == [HEAD[0], title]
    assert "missing" in grouped_raw_request(q+"，另做拟合",source)
    assert "missing" in grouped_raw_request(q+"，纵轴为“other”",source)


@pytest.mark.parametrize("payload", ["“”", "‘¹³CO₂”", '“'+"x"*97+'”', "“a\nb”"])
def test_invalid_title_does_not_yield_a_partial_group(source, payload):
    q = Q.replace("“{}”", payload)
    assert "missing" in grouped_raw_request(q, source)


@pytest.mark.parametrize("embed", [False, True])
def test_exact_bound_panel_is_forwarded_to_builder_without_starting_host(tmp_path, source, embed):
    target = tmp_path/("bundle" if embed else "copy.opju")
    query = Q.format("¹³CO₂ / ¹²CO₂") + (EMBED if embed else "")
    frozen = source.read_bytes()
    with patch("workflow_actions._origin_build", side_effect=RuntimeError("Stop at native boundary")) as build:
        status = run_request(query, sources=[source], destination=target, allow_host=True)
    assert status["status"] == "failed" and not target.exists() and source.read_bytes() == frozen
    assert build.call_count == 1
    panel = build.call_args.kwargs["group_panel"]
    assert panel["group_curves"] == "require" and panel["axes"] == [HEAD[0], "¹³CO₂ / ¹²CO₂"]
    if embed:
        assert build.call_args.kwargs["required_group"]["table"]["numbers_sha256"] == EXPECTED

def test_uncached_excel_formula_is_not_reinterpreted_as_a_reading(tmp_path):
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.append(HEAD)
    sheet.append([0, "=1+1", 3])
    sheet.append([1, 2, 4])
    source = tmp_path/"formula.xlsx"
    book.save(source)
    book.close()
    frozen = source.read_bytes()
    bound = grouped_raw_request(Q.format("¹³CO₂ / ¹²CO₂"), source)
    assert "missing" in bound and "panel" not in bound and source.read_bytes() == frozen


def test_named_measurement_unit_conflict_is_not_a_sample_condition(tmp_path):
    # Only unconverted raw grouped curves. Numeric condition names and ordinary
    # sample labels are NOT measurement declarations; same units do not prove
    # the same scientific quantity. Non-grouped/multi-axis contracts are separate.
    rows = '0,1,20\n1,2,21\n'
    src = tmp_path / 'source.csv'
    cases = [
        ('R8 change (%)', 'Temperature (°C)', 'Resistance change (%)', True),
        ('A', 'Current [mA]', 'Current (A)', True),
        ('A', 'Current density (mA/cm²)', 'Current density (A/m²)', True),
        ('A', 'Temperature (K)', 'Temperature (°C)', True),
        ('A', 'Current [μA]', 'Current (µA)', False),
        ('R8 change (%)', 'Temperature (°C)', 'Unspecified response', False),
        ('R8 change (%)', 'Relative humidity (%)', 'Resistance change (%)', False),
        ('A', 'Series (K)', 'Current (A)', False),
        ('A', 'Temperature (25 °C)', 'Current (A)', False),
        ('A', 'T_{sample}', 'Current (A)', False),
        ('A', 'Temperature (°C)', 'Temperature (°C)', False),
    ]
    for i, (a, b, title, conflict) in enumerate(cases):
        source = f'Time (s),{a},{b}\n{rows}'.encode()
        src.write_bytes(source)
        for tail in ('', EMBED):
            bind = plan_request(Q.format(title) + tail, sources=src)['source_binding']
            if conflict:
                assert 'table' not in bind and b in str(bind['missing_inputs']) and title in str(bind['missing_inputs'])
                dest = tmp_path / f'no-{i}'
                result = run_request(Q.format(title) + tail, sources=src, destination=dest)
                assert result['status'] == 'needs_input' and not dest.exists()
            else:
                assert bind['parameters']['series_in_source_order'] == [a, b]
                assert bind['missing_inputs'] == ['allow_host']
            assert src.read_bytes() == source
