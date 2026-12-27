# SPDX-License-Identifier: MIT
"""A prepared GITT diffusion job operates on one row per pulse, not every time/voltage column."""
import csv
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from openpyxl import Workbook
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_analysis import derive
from origin_native import table
from scientific_ppt import run_request

Q = "按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin"
HEAD = ["Total time (s)", "Current pulse duration (s)", "Rest time (s)", "ΔEs (V)",
        "ΔEt including instantaneous iR drop (V)", "ΔEt excluding instantaneous iR drop (V)",
        "Instantaneous iR drop (V)", "Relaxed end potential (V)"]
ROWS = [[2400, 600, 1800, .02, .12, .08, .04, 3.52],
        [4980, 480, 2100, -.024, -.15, -.09, -.06, 3.496]]
CONST = dict(active_mass_g=.012, molar_mass_g_mol=120, molar_volume_cm3_mol=24, area_cm2=1.2)


def write(root, fmt, tau=1, transient=5, steady=3):
    cols = {"time": tau, "change": transient, "steady": steady, "end": 7}
    raw = root / ("pulse." + fmt)
    j = dict(mode="gitt_diffusion", id="Pulse", source=raw.name, duration_s="time",
             delta_transient_v="change", delta_steady_v="steady", x="end",
             axes=["Relaxed potential (V)", "D (cm² s⁻¹)"], **CONST)
    if fmt == "csv":
        with raw.open("w", newline="") as f:
            w = csv.writer(f); w.writerow(HEAD); w.writerows(ROWS)
        j["columns"] = {k: HEAD[i] for k, i in cols.items()}
    else:
        b = Workbook()
        b.active.title = "Notes"
        b.active.append(["Synthetic pulses, not instrument data"])
        s = b.create_sheet("Pulses")
        s.append(["metadata"]); s.append(HEAD)
        for row in ROWS: s.append(row)
        b.save(raw); b.close()
        j.update(columns={k: i + 1 for k, i in cols.items()}, sheet="Pulses", header_row=2, rows=[3, 4])
    return raw, j


def execute(root, raw, jobs):
    cfg = root / "jobs.json"; cfg.write_text(json.dumps({"jobs": jobs}, ensure_ascii=False))
    original = [p.read_bytes() for p in (cfg, raw)]; dst = root/"derived"
    result = run_request(Q, sources=[cfg], destination=dst)
    assert [p.read_bytes() for p in (cfg, raw)] == original
    return result, dst


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_source_channels_report_and_origin_adapter(fmt, tmp_path):
    raw, j = write(tmp_path, fmt)
    st, out = execute(tmp_path, raw, [j])
    assert st["status"] == "succeeded"
    rpt = json.loads((out/"analysis.json").read_bytes())["pulse"]
    assert rpt["input"] == j and rpt["source_sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest()
    bound = rpt["results"]["pulse_inputs"]
    assert bound == {key: {"field": j[key], "source_header": HEAD[i]}
                     for key, i in [("duration_s", 1), ("delta_steady_v", 3), ("delta_transient_v", 5)]}
    D = [(4 / (np.pi*r[1])) * (.012*24 / (120*1.2))**2 * (r[3]/r[5])**2 for r in ROWS]
    np.testing.assert_allclose(rpt["results"]["diffusion_cm2_s"], D, rtol=1e-14, atol=0)
    panel = json.loads((out/"request.json").read_bytes())["figures"][0]["panels"][0]
    _, data = table(out/panel["source"], panel)
    assert panel["curves"] == [{"kind":"scatter", "x":"X", "y":"Apparent diffusion coefficient"}]
    assert panel["y_scale"] == "log10" and panel["axes"] == j["axes"]
    np.testing.assert_allclose(data[:, 0], [r[7] for r in ROWS], rtol=0, atol=0)
    np.testing.assert_allclose(data[:, 1], D, rtol=1e-14, atol=0)
    hand = json.loads((out/"handoff.json").read_bytes())
    assert not hand["figure_created"] and not hand["host_started"]


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("tau,tr,code", [(0,5,"duration_s"), (2,5,"duration_s"),
                                        (1,4,"delta_transient_v"), (1,6,"delta_transient_v")])
def test_conflicting_physical_header_never_publishes(fmt, tau, tr, code, tmp_path):
    raw, j = write(tmp_path, fmt, tau, tr)
    st, out = execute(tmp_path, raw, [j])
    assert st["status"] == "failed" and not out.exists() and code in str(st["nodes"])


def test_positional_alias_does_not_substitute_for_missing_header_row(tmp_path):
    raw, j = write(tmp_path, "xlsx"); j.pop("header_row")
    st, out = execute(tmp_path, raw, [j])
    assert st["status"] == "failed" and not out.exists() and "header_row" in str(st["nodes"])


def test_conflicting_second_job_rolls_back_whole_delivery(tmp_path):
    raw, j = write(tmp_path, "csv")
    other = {**j, "id": "Wrong", "columns": {**j["columns"], "change": HEAD[4]}}
    st, out = execute(tmp_path, raw, [j, other])
    assert st["status"] == "failed" and not out.exists()


@pytest.mark.parametrize("role,title,valid", [
    ("duration_s","脉冲时长（秒）",True), ("duration_s","Duration (min)",False),
    ("duration_s","Pulse duration excluding rest time (s)",True), ("duration_s","Pulse end time (s)",False),
    ("duration_s","静置时长（秒）",False), ("duration_s","Cumulative clock (s)",False),
    ("delta_transient_v","ΔEt_no_IR_V",True), ("delta_transient_v","ΔEt − iR (V)",True), ("delta_transient_v","ΔEt (IR correction applied) (V)",True),
    ("delta_transient_v","瞬态电压变化（扣除 iR 压降）(V)",True),
    ("delta_transient_v","ΔEt excluding the instantaneous voltage jump (V)",True),
    ("delta_transient_v","瞬态电位变化（未扣除 iR 压降）(V)",False),
    ("delta_transient_v","ΔEt without IR correction (V)",False),
    ("delta_transient_v","ΔEt without IR drop subtraction (V)",False),
    ("delta_transient_v","ΔEt not excluding the iR drop (V)",False),
    ("delta_transient_v","ΔEt excluding iR drop but including ohmic jump (V)",False),
    ("delta_transient_v","Instantaneous voltage jump (V)",False),
    ("delta_transient_v","iR drop removed (V)",False),
    ("delta_transient_v","Pulse voltage drop after iR correction (V)",True),
    ("delta_transient_v","Relaxed end potential (V)",False), ("delta_transient_v","Delta Et (mV)",False),
    ("delta_transient_v","Delta Es (V)",False), ("delta_steady_v","Delta Et (V)",False),
    ("delta_steady_v","Δ E_τ (V)",False), ("delta_steady_v","Run A",True),
])
def test_selected_summary_quantities_direct_and_legacy(role, title, valid):
    roles = ["duration_s", "delta_steady_v", "delta_transient_v"]
    j = dict(mode="gitt_diffusion", **dict(zip(roles, roles)), **CONST)
    j[role] = title; names = [j[k] for k in roles]
    values = np.asarray(ROWS)[:,[1,3,5]]; before = values.copy()
    if valid:
        _, info = derive(j, names, values)
        assert info["pulse_inputs"][role]["source_header"] == title
    else:
        with pytest.raises(ValueError): derive(j, names, values)
    assert np.array_equal(values,before)
