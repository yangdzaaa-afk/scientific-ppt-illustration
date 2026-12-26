# SPDX-License-Identifier: MIT
"""Portable coverage for the advanced Origin path."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]
from origin_algorithms import (
    compute_nice_linear_step,
    match_sheet_name,
    resolve_origin_tick_bitmask,
    resolve_strict_col_index,
)
from origin_curves import validate_scales
from origin_curves_demo import example
from origin_legend import best_position
from origin_native import read_xy, table
from origin_profiles import chart, prepare_profiles
from origin_style import load_profile


def test_native_bindings(tmp_path):
    root = tmp_path / "demo"
    example(root)
    cfg = json.loads((root / "request.json").read_text(encoding="utf-8"))
    prepare_profiles(cfg, {})
    a, b, c, d = cfg["figures"][0]["panels"]
    assert a["x_scale"] == b["x_scale"] == "log10"
    assert a["y_scale"] == "log10" and "y_scale" not in b
    assert a["colors"] == b["colors"][::-1]
    assert c["kind"] == "scatter"
    headers, x = table(root / c["source"], c)
    assert headers == ["log10(|j|/(mA cm⁻²))", "A", "SD (V)", "log10(|j|/(mA cm⁻²))", "B", "SD (V)"]
    assert [(m["x"], m["y"], m["yerr"], m["rows"]) for m in c["column_map"]] == [
        (0, 1, 2, 21),
        (3, 4, 5, 17),
    ]
    assert x.shape == (21, 6) and np.isnan(x[17:, 3:]).all()
    assert np.count_nonzero(np.isfinite(x)) == 114

    class Sheet:
        def to_list(self, i):
            return x[: 21 if i < 3 else 17, i].tolist()

    np.testing.assert_array_equal(read_xy(Sheet(), x), x)
    assert d["axes"][0].startswith("Raman")


def test_sheet_and_column_selection():
    assert match_sheet_name(["a", "b "], "B") == "b "
    assert match_sheet_name(["a", "b"], 0) == "a"
    with pytest.raises(ValueError):
        match_sheet_name([" A", "a "], "a")
    with pytest.raises(KeyError):
        resolve_strict_col_index(["X", "X"], "X")
    with pytest.raises(TypeError):
        resolve_strict_col_index(["X"], False)
    assert resolve_strict_col_index(["A", " B "], "B") == 1


def test_instrument_and_missing(tmp_path):
    p = tmp_path / "input.txt"
    p.write_text("仪器\n时间;I;SD\n3;1;0.1\n2;;\n1;2;0.5\n", encoding="gb18030")
    item = {
        "encoding": "gb18030",
        "delimiter": ";",
        "curves": [{"x": "时间", "y": "I", "yerr": 2}],
        "header_row": 2,
    }
    with pytest.raises(ValueError, match="row 4"):
        table(p, item)
    item["missing"] = "gap"
    headers, x = table(p, item)
    assert headers == ["时间", "I", "SD"]
    assert list(x[:, 0]) == [3, 2, 1]
    assert np.isnan(x[1, 1:]).all()
    assert item["column_map"][0]["gaps"] == 1
    validate_scales(x, item["column_map"], {"y_scale": "log10"})
    x[0, 2] = 1
    with pytest.raises(ValueError):
        validate_scales(x, item["column_map"], {"y_scale": "log10"})


@pytest.mark.parametrize(
    "row", ["0;4;-1", "0;4;", ";4;1", "0;nan;1", "0;inf;1", "0;;1"]
)
def test_bad_cells(tmp_path, row):
    p = tmp_path / "a.csv"
    p.write_text("X;Y;SD\n1;2;3\n2;1;2\n" + row)
    with pytest.raises(ValueError):
        table(
            p,
            {
                "delimiter": ";",
                "missing": "gap",
                "curves": [{"x": 0, "y": 1, "yerr": 2}],
            },
        )


@pytest.mark.parametrize(
    "fields",
    [
        {"technique": "Tafel"},
        {"technique": "Bode phase", "x_unit": "frequencyValues", "y_unit": "degrees"},
        {
            "technique": "Bode magnitude",
            "x_unit": "log10Values",
            "x_scale": "log10",
            "y_unit": "ohm",
        },
    ],
)
def test_axis_guards(fields):
    with pytest.raises(ValueError):
        chart(fields, {})


def test_axes_and_legend():
    assert resolve_origin_tick_bitmask("in") == 5
    assert resolve_origin_tick_bitmask("out", show_minor=False) == 2
    assert compute_nice_linear_step(-10, 10, 5) == 5
    assert compute_nice_linear_step(1, 1) is None
    mask = np.zeros((200, 400), dtype=bool)
    mask[:120, :] = True
    mask[:, 200:] = True
    a, b, hits = best_position(mask, 80, 30)
    assert hits == 0 and a < 120 and b > 120
    assert best_position(mask, 500, 100) is None
    assert best_position(np.ones_like(mask), 80, 30)[2] > 0


def test_inheritance():
    r = {
        "format": "origin-style-1",
        "profile": {"font": "Arial", "line_pt": 3},
        "observed": {"colors": ["#112233"]},
    }
    assert load_profile(r) == r["profile"]
    r["profile"]["colors"] = ["#112233"]
    with pytest.raises(ValueError):
        load_profile(r)


def test_clipboard_retry_and_external_change(monkeypatch):
    from unittest.mock import Mock

    import origin_figures as figures

    cb = Mock()
    cb.error = OSError
    cb.OpenClipboard.side_effect = [OSError(), None]
    monkeypatch.setitem(sys.modules, "win32clipboard", cb)
    monkeypatch.setattr(figures.time, "sleep", Mock())
    dll = Mock()
    monkeypatch.setattr(figures.ctypes, "windll", dll, raising=False)
    dll.user32.GetClipboardSequenceNumber.return_value = 9
    figures.restore({1: "copy"}, 8)
    assert cb.OpenClipboard.call_count == 2
    cb.EmptyClipboard.assert_not_called()
    cb.CloseClipboard.assert_called_once()


def test_simple_tables_have_no_extra_stages(tmp_path):
    import subprocess

    p = tmp_path / "plain.csv"
    p.write_text("Time,Signal\n1,2\n2,3\n")
    code = """from origin_native import table
import sys
from pathlib import Path
assert table(Path(sys.argv[1]),{})[1].shape==(2,2)
assert not {'origin_curves','origin_algorithms','origin_style','origin_legend','origin_domains'} & sys.modules.keys()
"""
    subprocess.run(
        [sys.executable, "-c", code, str(p)], cwd=ROOT / "scripts", check=True
    )
