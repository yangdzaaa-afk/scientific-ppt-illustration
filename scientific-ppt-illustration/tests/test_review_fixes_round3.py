# SPDX-License-Identifier: MIT
"""Regression tests for the three issues found in the second independent review.

1. xrd_pipeline intermediates must not touch files already in the output folder.
2. one multi-column CSV with "突出样品差异" needs no second reference CSV; naming a
   column of the same file as reference is honoured.
3. natural XRD phrasing "负载在 Ti 网基底上的 Ag" separates sample and substrate.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from route_support import raw_spectra_plan  # noqa: E402


# ---- 1. no overwrite / delete of user files by xrd_pipeline -----------------

def _write_xy(path, x, y, kind="xrd"):
    if kind == "xrd":
        header = "2theta intensity"
    else:
        header = "Energy_eV Normalized_absorption"
    np.savetxt(path, np.column_stack([x, y]), fmt="%.4f", header=header)


def test_xrd_pipeline_does_not_touch_existing_files_next_to_output(tmp_path, monkeypatch):
    import xrd_pipeline as xp

    x = np.arange(30.0, 90.0, 0.05)
    y = 20 + 0.1 * (x - 30) + 80 * np.exp(-0.5 * ((x - 38.14) / 0.12) ** 2)
    scan = tmp_path / "scan.xy"
    _write_xy(scan, x, y)
    out = tmp_path / "result.opju"
    # Files that previously collided with pipeline intermediates.
    colliding = {
        tmp_path / "scan_plotdata.csv": b"keep csv",
        tmp_path / "result_plot.json": b"keep json",
        tmp_path / "result_base.opju": b"keep opju",
    }
    for path, payload in colliding.items():
        path.write_bytes(payload)

    def fake_build(plot_file, base):
        spec = json.loads(Path(plot_file).read_text(encoding="utf-8"))
        src = Path(spec["figures"][0]["panels"][0]["source"])
        assert src.is_file() and src.name == "scan_plotdata.csv"
        assert src.parent != tmp_path, "intermediate CSV must live in a private temp dir"
        Path(base).write_bytes(b"base opju")
        return base

    def fake_edit(base, spec, target):
        assert Path(base).is_file()
        Path(target).write_text("final opju", encoding="utf-8")
        return {"labels": [{"label": "Ag (111)"}], "pending": [], "sticks": {"rows": []}, "data_verified": True}

    monkeypatch.setattr("origin_figures.build", fake_build)
    monkeypatch.setattr("origin_spectra.edit", fake_edit)
    monkeypatch.setattr(xp, "_single_graph_name", lambda p: "Graph1")
    monkeypatch.setattr(xp, "_first_dataset", lambda p: "PanelData_B")

    report = xp.run(scan, out, phases=["Ag"], max_peaks=6)
    assert report["labels_added"] == ["Ag (111)"]
    # every pre-existing file is untouched byte-for-byte, none removed
    for path, payload in colliding.items():
        assert path.is_file() and path.read_bytes() == payload, path.name
    # and no debris left next to the outputs
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        ["scan.xy", "result.opju", "scan_plotdata.csv", "result_plot.json", "result_base.opju"])
    # intermediates lived in a temp dir and are reported as not kept
    assert report["intermediate"]["kept"] is False


def test_keep_intermediate_needs_a_new_directory_and_never_deletes(tmp_path, monkeypatch):
    import xrd_pipeline as xp

    x = np.arange(30.0, 90.0, 0.05)
    scan = tmp_path / "scan.xy"
    _write_xy(scan, x, 20 + 50 * np.exp(-0.5 * ((x - 38.14) / 0.12) ** 2))
    keep = tmp_path / "keep"
    keep.mkdir()
    (keep / "old.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(FileExistsError):
        xp.run(scan, tmp_path / "o.opju", phases=["Ag"], keep_intermediate=keep)
    assert (keep / "old.txt").read_text(encoding="utf-8") == "mine"
    assert not (tmp_path / "o.opju").exists()


# ---- 2. multi-sample single-CSV difference zoom -----------------------------

def _write_multi_xanes(path):
    x = np.arange(25460.0, 25620.0, 0.25)

    def spec(edge, wl, seed):
        rng = np.random.default_rng(seed)
        y = 0.1 + 0.5 * (1 + np.tanh((x - edge) / 1.1)) + np.where(x > edge + 5, 0.001 * (x - edge - 5), 0)
        y += wl * np.exp(-0.5 * ((x - (edge + 4)) / 4.0) ** 2)
        return y + rng.normal(0, 0.001, x.size)

    cols = [spec(25514.3, 0.35, 1), spec(25514.5, 0.33, 2), spec(25514.0, 0.38, 3)]
    with path.open("w", encoding="utf-8") as f:
        f.write("Energy_eV,Cu&Ag-TiO2/Ti,Ag-TiO2/Ti,Ag foil\n")
        for i in range(len(x)):
            f.write(f"{x[i]:.4f},{cols[0][i]:.6f},{cols[1][i]:.6f},{cols[2][i]:.6f}\n")
    return x


REQUEST = "把这三条 Ag K-edge XANES 的近边放大，突出样品之间的差异，保留 Origin 联动。"


def test_single_multi_column_csv_difference_needs_no_second_file(tmp_path):
    data = tmp_path / "xanes3.csv"
    _write_multi_xanes(data)
    plan = raw_spectra_plan(REQUEST, [data], "origin_lens")
    assert plan["question"] == "difference"
    assert plan["reference"] is None and plan["columns"] is None
    assert "reference_column" not in plan


def test_single_column_csv_still_requires_a_reference_for_difference(tmp_path, monkeypatch):
    import origin_lens as ol

    data = tmp_path / "one.csv"
    x = np.arange(25460.0, 25620.0, 0.25)
    with data.open("w", encoding="utf-8") as f:
        f.write("Energy_eV,Normalized_absorption\n")
        for a in x:
            f.write(f"{a:.4f},{0.5 + 0.5 * np.tanh((a - 25514.0) / 1.1):.6f}\n")
    with pytest.raises(ValueError, match="参考"):
        raw_spectra_plan(REQUEST, [data], "origin_lens")


def test_named_column_of_same_csv_is_reference_without_driving_difference(tmp_path, monkeypatch):
    import origin_lens as ol
    import origin_spectra as sp

    data = tmp_path / "xanes3.csv"
    _write_multi_xanes(data)
    request = "把这三条 Ag K-edge XANES 的近边放大，突出样品之间的差异，以 Ag foil 为参考，保留 Origin 联动。"
    plan = raw_spectra_plan(request, [data], "origin_lens")
    assert plan["question"] == "difference"
    assert plan["reference"] is None and plan["reference_column"] == 3
    assert plan["reference_name"] == "Ag foil"

    called = {}

    def fake_build(source, output, region, window, axes=None, columns=None):
        called["columns"] = columns
        Path(output).write_text("opju", encoding="utf-8")
        return {"graph": "Graph1", "region": list(region), "series": 3 if columns is None else len(columns) - 1,
                "move_test": "passed", "window_drag": "passed"}

    monkeypatch.setattr(ol, "build", fake_build)
    report = ol.magnify_from_data(data, tmp_path / "out.opju", technique="XANES", question="difference",
                                  spec={"reference_series": "Ag foil"})
    assert report["mapping"]["question"] == "difference"
    assert report["mapping"].get("reference_series") == "Ag foil"
    assert report["sample_names"] == ["Cu&Ag-TiO2/Ti", "Ag-TiO2/Ti"]
    assert report["plotted_series"] == [*report["sample_names"], "Ag foil"]
    assert "Ag foil" not in report["analysis"]["samples"]
    # the difference region still comes from the sample envelope (foil compared separately)
    diff = report["analysis"]["difference"]
    assert diff.get("region")
    assert called["columns"] is None or len(called["columns"]) >= 3


# ---- 3. natural phrasing: sample and substrate separated --------------------

@pytest.mark.parametrize("text,phases,composition,substrate", [
    ("这是负载在 Ti 网基底上的 Ag，使用 Cu Kα，给 XRD 标注晶面并在下面画 Ag、Ti 的参考棒图。", ["Ag"], None, ["Ti"]),
    ("把 Ag 负载在 Ti 上，用 Cu Kα 做 XRD 并标注晶面", ["Ag"], None, ["Ti"]),
    ("负载在 Ti 网上的 Ag，Cu Kα", ["Ag"], None, ["Ti"]),
    ("负载在Ti网上面的Ag，Cu Kα", ["Ag"], None, ["Ti"]),
    ("Ag 负载在泡沫镍上，做 XRD 标注", ["Ag"], None, ["Ni"]),
    ("Pt/C 负载在碳布上的 XRD，Cu Kα，标注晶面", [], "Pt/C", ["C (graphite)"]),
    ("样品是 Ag，基底是 Ti，使用 Cu Kα", ["Ag"], None, ["Ti"]),
])
def test_natural_xrd_phrasing_separates_sample_and_substrate(text, phases, composition, substrate):
    from route_support import _xrd_request_spec

    spec = _xrd_request_spec(text)
    assert spec["phases"] == phases
    assert spec["composition"] == composition
    assert spec["substrate"] == substrate
    assert "Cu" not in spec["substrate"]  # radiation never leaks into substrate
