# SPDX-License-Identifier: MIT
"""Offline analysis coverage for origin_spectra: XRD peak finding and phase
evidence, XANES edge/feature/zoom selection, EXAFS k-weight labels and the
XPS style-only invariants.  All spectra here are synthetic with known ground
truth; no Origin instance is needed."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import origin_spectra as sp  # noqa: E402
import xrd_library as xl  # noqa: E402
from origin_lens import window_for_region  # noqa: E402


def gauss(x, center, fwhm, height):
    sigma = fwhm / 2.354820045
    return height * np.exp(-0.5 * ((x - center) / sigma) ** 2)


def library_refs(phase, rng=(20, 90), min_intensity=5.0, max_peaks=40):
    return xl.reference_peaks({
        "phases": [phase] if isinstance(phase, str) else list(phase),
        "range": list(rng), "min_intensity": min_intensity, "max_peaks": max_peaks,
    })["references"]


def ag_observations():
    return [{"angle": r["angle"], "intensity": 100.0 * r["intensity"] / 100.0 + 15} for r in library_refs("Ag")]


# ---------------------------------------------------------------------------
# XRD: raw XY reading, peak finding on synthetic ground truth
# ---------------------------------------------------------------------------


def test_read_xy_headers_delimiters_and_errors(tmp_path):
    csv_path = tmp_path / "scan.csv"
    csv_path.write_text("two_theta,intensity\n20.0, 5\n20.5, 7\n21.0, 6\n", encoding="utf-8")
    x, y = sp.read_xy(csv_path)
    assert x.tolist() == [20.0, 20.5, 21.0] and y.tolist() == [5.0, 7.0, 6.0]
    tsv = tmp_path / "scan.txt"
    tsv.write_text("20\t1.5\n21\t2.5\n22\t3.5\n", encoding="utf-8")
    assert sp.read_xy(tsv)[1].tolist() == [1.5, 2.5, 3.5]
    bare = tmp_path / "bare.txt"
    bare.write_text("30 4\n31 5\n32 6\n", encoding="utf-8")
    xb, yb = sp.read_xy(bare)
    assert xb.tolist() == [30.0, 31.0, 32.0] and yb.tolist() == [4.0, 5.0, 6.0]
    bad = tmp_path / "bad.csv"
    bad.write_text("x,y\n20,5\n21,abc\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Non-numeric"):
        sp.read_xy(bad)
    with pytest.raises(ValueError, match="columns"):
        sp.read_xy(csv_path, columns=(0, 0))


def test_find_peaks_synthetic_ground_truth():
    rng = np.random.default_rng(7)
    x = np.arange(20.0, 80.0, 0.02)
    y = 40 + 0.3 * (x - 20) + rng.normal(0, 2.0, x.size)
    y = y + gauss(x, 38.15, 0.35, 400) + gauss(x, 44.30, 0.40, 260)
    y = y + gauss(x, 64.40, 2.40, 90) + gauss(x, 77.20, 0.50, 150)
    x0, y0 = x.copy(), y.copy()
    res = sp.find_xrd_peaks(x, y, broad_fwhm=0.8)
    assert np.array_equal(x, x0) and np.array_equal(y, y0)  # input untouched
    peaks = res["peaks"]
    assert [p["angle"] for p in peaks] == pytest.approx([38.15, 44.30, 64.40, 77.20], abs=0.08)
    assert res["metadata"]["detected"] == 4 and res["metadata"]["ascending_input"] is True
    assert res["metadata"]["low_crystallinity_hint"] is False
    assert abs(res["noise"]["sigma"] - 2.0) < 0.35
    assert res["noise"]["smoothed_sigma"] < res["noise"]["sigma"]
    assert res["background"]["model"].startswith("asymmetric least squares")
    assert res["smoothing"]["window"] == 7 and res["smoothing"]["noise_gain"] < 1
    sharp, mid, broad, last = peaks
    assert sharp["fwhm"] == pytest.approx(0.35, rel=0.12) and sharp["fwhm_basis"] == "half_height"
    assert mid["fwhm"] == pytest.approx(0.40, rel=0.15)
    assert broad["fwhm"] == pytest.approx(2.40, rel=0.12) and broad["broad"] is True
    assert sharp["broad"] is False and last["broad"] is False
    assert all(p["kind"] == "peak" and p["area"] > 0 for p in peaks)
    # Area of an isolated Gaussian peak ~ height * FWHM * 1.0645
    assert last["area"] == pytest.approx(last["height"] * last["fwhm"] * 1.0645, rel=0.25)
    assert all(p["area_gaussian_equivalent"] > 0 for p in peaks)
    assert sharp["confirmed"] is True and sharp["strength"] == "strong" and sharp["significance"] > 100
    assert mid["confirmed"] is True and mid["strength"] == "strong"
    # Apex refinement moves off the sample maximum but stays on the peak summit
    assert sharp["apex_shift"] == pytest.approx(sharp["angle"] - sharp["sample_angle"])
    assert all(p["overlap"] is False for p in peaks) and res["shoulders"] == []

    # Descending energy / 2theta order gives the same result
    rev = sp.find_xrd_peaks(x[::-1], y[::-1], broad_fwhm=0.8)
    assert rev["metadata"]["ascending_input"] is False and rev["metadata"]["reversed_for_analysis"] is True
    assert [p["angle"] for p in rev["peaks"]] == pytest.approx([p["angle"] for p in peaks], abs=1e-6)


def test_find_peaks_overlap_shoulder_and_broad():
    rng = np.random.default_rng(11)
    x = np.arange(20.0, 80.0, 0.02)
    base = 50 + rng.normal(0, 1.0, x.size)

    # Resolved overlapping doublet (separation ~1.4 FWHM): both maxima kept and flagged
    yd = base + gauss(x, 40.0, 0.35, 300) + gauss(x, 40.49, 0.35, 240)
    rd = sp.find_xrd_peaks(x, yd, broad_fwhm=0.8)
    assert [p["angle"] for p in rd["peaks"]] == pytest.approx([40.0, 40.49], abs=0.04)
    assert all(p["overlap"] is True for p in rd["peaks"])
    assert rd["peaks"][0]["overlap_with"] == pytest.approx([40.4862], abs=0.02)
    assert rd["peaks"][1]["overlap_with"] == pytest.approx([39.9997], abs=0.02)
    assert [p["height"] for p in rd["peaks"]] == pytest.approx([300, 240], rel=0.06)

    # Shoulder on a flank: second-derivative minimum, not a resolved maximum
    ys = base + gauss(x, 40.0, 0.55, 300) + gauss(x, 40.6, 0.40, 100)
    rs = sp.find_xrd_peaks(x, ys, broad_fwhm=0.8)
    assert len(rs["peaks"]) == 1 and rs["peaks"][0]["angle"] == pytest.approx(40.0, abs=0.03)
    assert len(rs["shoulders"]) == 1
    sh = rs["shoulders"][0]
    assert sh["kind"] == "shoulder_candidate" and sh["angle"] == pytest.approx(40.64, abs=0.06)
    assert sh["relative_to"] == pytest.approx(rs["peaks"][0]["angle"], abs=1e-9)
    assert 0.5 <= sh["offset_in_fwhm"] <= 2.2 and sh["curvature"] > 0
    assert 0 < sh["height"] < rs["peaks"][0]["height"]

    # Broad peaks and low-crystallinity hint
    rng = np.random.default_rng(0)
    yb = 30 + rng.normal(0, 1.0, x.size) + gauss(x, 30.0, 3.0, 60) + gauss(x, 56.0, 2.5, 45)
    rb = sp.find_xrd_peaks(x, yb)
    assert [p["angle"] for p in rb["peaks"]] == pytest.approx([30.0, 56.0], abs=0.2)
    assert [p["fwhm"] for p in rb["peaks"]] == pytest.approx([3.0, 2.5], rel=0.12)
    assert all(p["broad"] for p in rb["peaks"]) and rb["metadata"]["low_crystallinity_hint"] is True


def test_find_peaks_rejects_noise_and_validates_options():
    x = np.arange(20.0, 80.0, 0.02)
    for seed in range(3):
        yn = 50 + np.random.default_rng(seed).normal(0, 1.5, x.size)
        rn = sp.find_xrd_peaks(x, yn)
        assert rn["peaks"] == [] and rn["shoulders"] == []
        assert rn["metadata"]["low_crystallinity_hint"] is False
    y = 10 + gauss(x, 40.0, 0.3, 100)
    with pytest.raises(ValueError, match="smoothing"):
        sp.find_xrd_peaks(x, y, smoothing=6)
    with pytest.raises(ValueError, match="smoothed size|finite|Expected"):
        sp.find_xrd_peaks(x, y[:-1])
    with pytest.raises(ValueError, match="monotone"):
        sp.find_xrd_peaks(np.r_[x[:-1], x[-2]], y)
    with pytest.raises(ValueError, match="polyorder|window"):
        sp.find_xrd_peaks(x, y, smoothing=3, polyorder=3)
    with pytest.raises(ValueError, match="broad_fwhm"):
        sp.find_xrd_peaks(x, y, broad_fwhm=0)
    # Explicit smoothing off keeps the raw (noisier) significance ordering
    raw = sp.find_xrd_peaks(x, y, smoothing=None)
    assert raw["smoothing"]["window"] is None and raw["smoothing"]["noise_gain"] == 1.0
    assert raw["noise"]["model_sigma"] == pytest.approx(raw["noise"]["sigma"])
    assert raw["noise"]["smoothed_sigma"] >= raw["noise"]["model_sigma"]
    assert raw["peaks"][0]["angle"] == pytest.approx(40.0, abs=0.01)


def test_estimate_background_is_smooth_lower_envelope():
    x = np.arange(0.0, 50.0, 0.05)
    rng = np.random.default_rng(3)
    y = 20 + 0.4 * x + 12 * np.exp(-((x - 25) / 1.2) ** 2) + rng.normal(0, 0.2, x.size)
    base = sp.estimate_background(y, lam=1e7)
    assert base.shape == y.shape and np.isfinite(base).all()
    assert base[0] == pytest.approx(20 + 0.4 * x[0], abs=0.6)
    assert base[-1] == pytest.approx(20 + 0.4 * x[-1], abs=0.6)
    # the peak is not absorbed by the background estimate
    assert (y - base)[500] > 10
    with pytest.raises(ValueError):
        sp.estimate_background(np.array([1.0, np.nan, 2.0, 3.0]))


# ---------------------------------------------------------------------------
# XRD: phase identification evidence on Cu / Ag / Ti-like patterns
# ---------------------------------------------------------------------------


def test_identify_ag_scan_from_synthetic_profile():
    rng = np.random.default_rng(5)
    xag = np.arange(30.0, 90.0, 0.02)
    y = 30 + rng.normal(0, 1.2, xag.size)
    for r in library_refs("Ag", (30, 90)):
        y = y + 6.0 * r["intensity"] * gauss(xag, r["angle"], 0.25, 1.0)
    x0, y0 = xag.copy(), y.copy()
    res = sp.identify_scan(xag, y, {"phases": ["Ag", "Ti"]})
    assert np.array_equal(xag, x0) and np.array_equal(y, y0)
    assert [p["angle"] for p in res["peaks"]] == pytest.approx([38.146, 44.337, 64.501, 77.471, 81.62], abs=0.02)
    assert all(p["strength"] in ("strong", "moderate") for p in res["peaks"])
    ag = res["candidates"][0]
    assert ag["name"] == "Ag" and ag["status"] == "supported" and ag["score"] > 0.9
    assert ag["matched_count"] == 5 and ag["strong_line_count"] >= 4
    assert ag["missing_count"] == 0 and ag["missing_intensity_fraction"] == 0
    assert ag["effective_observed_coverage"] == 1.0 and ag["unexplained_intensity_fraction"] == 0
    assert [m["hkl"] for m in ag["matched"]] == ["(111)", "(200)", "(220)", "(311)", "(222)"]
    assert all(m["observed_index"] is not None for m in ag["matched"])
    assert ag["intensity_evidence"]["preferred_orientation_possible"] is False
    assert ag["zero_shift_total"] == pytest.approx(0.0, abs=0.005)
    ti = next(c for c in res["candidates"] if c["name"] == "Ti")
    assert ti["status"] == "insufficient_evidence" and ti["strongest_reference_missing"] is True
    assert ti["missing_strong"] and ti["missing_intensity_fraction"] > 0.8
    assert res["assessment"]["confirmation"] == "none" and res["review_required"] is True
    assert res["assessment"]["supported"] == [{"id": ag["id"], "name": "Ag", "score": ag["score"], "matched_count": 5}]
    assert "Ti" in res["assessment"]["insufficient"] and res["assessment"]["unresolved_observed"] == []
    assert any("screening evidence, not phase confirmation" in c for c in res["caveats"])
    assert res["peak_finding"]["noise"]["sigma"] > 0 and res["peak_finding"]["background"]["lambda"] > 0


def test_identify_cu_and_ti_patterns_choose_the_right_phase():
    cu_refs = library_refs("Cu", (30, 90))
    obs_cu = [{"angle": r["angle"], "intensity": r["intensity"] + 10} for r in cu_refs]
    res = sp.screen_peaks(obs_cu, {"phases": ["Ag", "Cu", "Ti"]})
    names = [c["name"] for c in res["candidates"]]
    assert names[0] == "Cu" and res["candidates"][0]["status"] == "supported"
    assert [c["name"] for c in res["candidates"] if c["status"] == "supported"] == ["Cu"]
    assert "Ag" not in [c["name"] for c in res["candidates"] if c["status"] != "insufficient_evidence"]
    assert "Ti" in res["assessment"]["insufficient"]
    assert res["assessment"]["supported"][0]["name"] == "Cu"
    assert res["assessment"]["explained_observed_fraction"] == 1.0

    # Ti metal pattern: only Ti survives; Ag is present as a candidate only
    ti_refs = library_refs("Ti", (30, 90))
    obs_ti = [{"angle": r["angle"], "intensity": r["intensity"] + 8} for r in ti_refs]
    res_ti = sp.screen_peaks(obs_ti, {"phases": ["Ag", "Ti", "Cu"]})
    assert res_ti["candidates"][0]["name"] == "Ti" and res_ti["candidates"][0]["status"] == "supported"
    assert res_ti["candidates"][0]["strong_matched_non_substrate"] >= 2
    assert [c["name"] for c in res_ti["candidates"] if c["status"] == "supported"] == ["Ti"]
    assert "Ag" not in res_ti["assessment"]["supported"]
    # A single coincidental line is never confirmation
    res_one = sp.screen_peaks(obs_ti[:1], {"phases": ["Ag", "Ti"]})
    assert res_one["assessment"]["supported"] == [] and res_one["candidates"][0]["status"] == "insufficient_evidence"


def test_zero_shift_and_lattice_offset_correction():
    rng = np.random.default_rng(5)
    x = np.arange(30.0, 90.0, 0.02)
    y = 30 + rng.normal(0, 1.2, x.size)
    for r in library_refs("Ag", (30, 90)):
        y = y + 6.0 * r["intensity"] * gauss(x, r["angle"] + 0.15, 0.25, 1.0)
    spec = {"phases": ["Ag", "Ti"], "tolerance": 0.08, "shift": 0.05, "sigmas": 6.0}
    raw = sp.identify_scan(x, y, spec)
    assert raw["assessment"]["supported"] == [] and raw["zero_shift_deg"] == 0.0
    corrected = sp.identify_scan(x, y, {**spec, "zero_shift": 0.15})
    ag = corrected["candidates"][0]
    assert ag["name"] == "Ag" and ag["status"] == "supported"
    assert corrected["zero_shift_deg"] == 0.15
    assert ag["zero_shift_total"] == pytest.approx(0.15, abs=0.01)
    # A small lattice-like offset is absorbed by tolerance + shift search
    tolerant = sp.screen_peaks(
        [{"angle": p["angle"] + 0.06, "intensity": p["intensity"]} for p in ag_observations()],
        {"phases": ["Ag", "Ti"], "tolerance": 0.12, "shift": 0.12},
    )
    assert tolerant["candidates"][0]["name"] == "Ag" and tolerant["candidates"][0]["status"] == "supported"


def test_substrate_peaks_are_separate_from_sample_evidence():
    ag = ag_observations()
    ti = [{"angle": r["angle"], "intensity": 30 + r["intensity"]} for r in library_refs("Ti", (20, 90))]
    mix = ag + ti
    film = sp.screen_peaks(mix, {"phases": ["Ag"], "substrate": ["Ti"]})
    assert [c["name"] for c in film["candidates"]] == ["Ag"]
    assert film["candidates"][0]["status"] == "supported"
    sub = film["substrate"]
    assert [p["name"] for p in sub["phases"]] == ["Ti"] and sub["reference_source"].startswith("COD")
    assert len(sub["assigned_angles"]) >= 6
    assert sub["shift"] == pytest.approx(0.0, abs=0.01)
    # Ti reflections overlapping Ag lines are flagged, not silently mixed
    overlapped = [m for m in film["candidates"][0]["matched"] if m["substrate_overlap"]]
    assert overlapped and all(m["ref_intensity"] > 0 for m in overlapped)
    assert film["candidates"][0]["effective_observed_coverage"] == 1.0
    assert "substrate_overlap" in film["caveats"][-1]

    # Without declaring the substrate, the Ti lines are unexplained and Ag is only tentative
    undeclared = sp.screen_peaks(mix, {"phases": ["Ag"], "tolerance": 0.25})
    assert undeclared["candidates"][0]["status"] == "tentative"
    assert undeclared["candidates"][0]["unexplained_intensity_fraction"] > 0.5
    assert undeclared["substrate"] is None
    with pytest.raises(ValueError, match="substrate"):
        sp.screen_peaks(mix, {"phases": ["Ag"], "substrate": ["  "]})


def test_coexisting_phases_residual_and_missing_or_extra_peaks():
    ag = ag_observations()
    ti = [{"angle": r["angle"], "intensity": r["intensity"] + 20} for r in library_refs("Ti", (20, 90))]

    # Missing strongest line: reported, cannot be "supported"
    missing = sp.screen_peaks(ag[1:], {"phases": ["Ag", "Ti"]})
    cand = missing["candidates"][0]
    assert cand["name"] == "Ag" and cand["status"] == "tentative"
    assert cand["strongest_reference_missing"] is True
    assert [m["angle"] for m in cand["missing_strong"]] == pytest.approx([38.146], abs=0.01)
    assert cand["missing_intensity_fraction"] > 0.3
    assert any("strongest calculated line is not observed" in f for f in cand["findings"])

    # A strong experimental extra peak: kept in unexplained_observed and blocks support
    extra = sp.screen_peaks(ag + [{"angle": 30.6, "intensity": 420.0}], {"phases": ["Ag", "Ti"]})
    ec = extra["candidates"][0]
    assert ec["name"] == "Ag" and ec["status"] == "tentative"
    assert 30.6 in ec["unexplained_observed"] and ec["unexplained_intensity_fraction"] > 0.5
    assert extra["residual"]["peaks"] and extra["residual"]["candidates"] == []
    assert "Unexplained peaks remain" in extra["residual"]["note"]
    # A small extra peak leaves enough evidence but is still listed as unexplained
    small = sp.screen_peaks(ag + [{"angle": 30.6, "intensity": 12.0}], {"phases": ["Ag", "Ti"]})
    sc = small["candidates"][0]
    assert sc["status"] == "supported" and 30.6 in sc["unexplained_observed"]
    assert 0 < sc["unexplained_intensity_fraction"] < 0.1
    assert small["assessment"]["unresolved_observed"][0] == pytest.approx(30.6, abs=0.01)

    # Two phases present: both survive, residual screen finds the second phase
    both = sp.screen_peaks(ag + ti, {"phases": ["Ag", "Ti", "Cu"]})
    status = {c["name"]: c["status"] for c in both["candidates"]}
    assert status["Ag"] in ("supported", "tentative") and status["Ti"] == "supported"
    assert status.get("Cu", "insufficient_evidence") == "insufficient_evidence"
    leads = [c["name"] for c in both["candidates"] if c["status"] != "insufficient_evidence"]
    assert set(leads[:2]) == {"Ag", "Ti"}
    assert "Ag" in [c["name"] for c in both["coexisting"]] or "Ti" in [c["name"] for c in both["coexisting"]]
    resid = both["residual"]
    assert resid["peaks"] and resid["unexplained_by_supported"] == [p["angle"] for p in resid["peaks"]]
    assert resid["explained_by_supported"] == []
    assert "Residual candidates are screened" in resid["note"]


def test_preferred_orientation_is_reported_not_hidden():
    factors = {"(111)": 0.6, "(200)": 0.1, "(220)": 2.9, "(311)": 2.75, "(222)": 0.3}
    textured = [
        {"angle": r["angle"], "intensity": max(1.0, factors[r["label"]] * r["intensity"] * 1.5)}
        for r in library_refs("Ag")
    ]
    res = sp.screen_peaks(textured, {"phases": ["Ag", "Ti"]})
    ag = res["candidates"][0]
    assert ag["name"] == "Ag" and ag["status"] == "supported"
    ev = ag["intensity_evidence"]
    assert ev["preferred_orientation_possible"] is True
    assert len(ev["enhanced_observed"]) >= 2 and ev["suppressed_observed"]
    assert ev["spearman_rank"] is not None and ev["spearman_rank"] < 0.6
    assert any("preferred orientation or texture is possible" in f for f in ag["findings"])
    # The calculated pattern without texture shows no such flag
    plain = sp.screen_peaks(ag_observations(), {"phases": ["Ag"]})
    assert plain["candidates"][0]["intensity_evidence"]["preferred_orientation_possible"] is False
    assert plain["candidates"][0]["intensity_evidence"]["spearman_rank"] == pytest.approx(1.0, abs=0.05)


def test_screen_and_identify_validation_and_cli(tmp_path, capsys):
    rng = np.random.default_rng(6)
    x = np.arange(32.0, 86.0, 0.02)
    y = 20 + rng.normal(0, 0.4, x.size)
    for r in library_refs("Ag", (32, 86)):
        y = y + (15 + 0.5 * r["intensity"]) * gauss(x, r["angle"], 0.22, 1.0)
    scan = tmp_path / "ag_scan.csv"
    scan.write_text("two_theta,intensity\n" + "\n".join(f"{a:.4f},{b:.5f}" for a, b in zip(x, y)), encoding="utf-8")
    out = tmp_path / "identify.json"
    sp.main(["identify", str(scan), "--phases", "Ag", "Ti", "--output", str(out)])
    text = out.read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text
    res = json.loads(text)
    assert res["assessment"]["supported"][0]["name"] == "Ag"
    assert res["peaks"] and res["observed"]
    table = sp.identify_table(scan, {"phases": ["Ag", "Ti"]})
    assert table["assessment"]["supported"][0]["name"] == "Ag"
    captured = json.loads(capsys.readouterr().out)
    assert captured["assessment"]["supported"][0]["name"] == "Ag"

    with pytest.raises(ValueError, match="phases|composition"):
        sp.screen_peaks([{"angle": 38.1, "intensity": 10}], {})
    with pytest.raises(ValueError, match="observed peaks"):
        sp.screen_peaks([], {"phases": ["Ag"]})
    with pytest.raises(ValueError, match="angle"):
        sp.screen_peaks([{"angle": 190, "intensity": 1}], {"phases": ["Ag"]})
    with pytest.raises(ValueError, match="tolerance"):
        sp.screen_peaks([{"angle": 38.1, "intensity": 1}], {"phases": ["Ag"], "tolerance": 9})
    noisy = 5 + rng.normal(0, 1.0, 500)
    with pytest.raises(ValueError, match="No peaks exceed"):
        sp.identify_scan(np.linspace(20, 40, 500), noisy, {"phases": ["Ag"]})


# ---------------------------------------------------------------------------
# XRD annotation helpers: label layout, sticks, colours, matching
# ---------------------------------------------------------------------------


def test_layout_labels_avoids_collisions_and_flags_leaders():
    items = [
        {"index": 0, "x": 38.15, "y": 100, "label": "(111)"},
        {"index": 1, "x": 38.35, "y": 96, "label": "(200)"},
        {"index": 2, "x": 38.55, "y": 92, "label": "(220)"},
        {"index": 3, "x": 60.0, "y": 80, "label": "(311)"},
    ]
    kw = dict(xlim=(30, 70), ylim=(0, 120), width_mm=120.0, height_mm=80.0, font_pt=10.0)
    placed, overflow = sp.layout_labels(items, **kw)
    assert overflow == [] and len(placed) == 4
    by_index = {p["index"]: p for p in placed}
    # isolated label stays on the first row with no leader
    assert by_index[3]["row"] == 0 and by_index[3]["leader"] is False
    assert by_index[3]["label_y"] > 80
    # crowded cluster is stacked upward; every raised label is flagged with a leader segment
    rows = [by_index[k]["row"] for k in (0, 1, 2)]
    assert len(set(rows)) == 3 and max(rows) >= 2
    for k in (0, 1, 2):
        p = by_index[k]
        assert p["leader"] is (p["row"] > 0)
        if p["leader"]:
            assert p["leader_from"][0] == pytest.approx(p["x"])
            assert p["leader_from"][1] > p["y"]
            assert p["leader_to"][1] < p["label_y"] and p["leader_to"][1] > p["y"]
    # labels are ordered by height: no two labels occupy the same slot
    assert by_index[1]["label_y"] > by_index[0]["label_y"] and by_index[2]["label_y"] > by_index[1]["label_y"]

    # Without avoidance the labels overlap on the base row
    flat, _ = sp.layout_labels(items, avoid=False, **kw)
    assert [p["row"] for p in flat] == [0, 0, 0, 0]

    # No headroom: reported as overflow instead of silently clipped
    tight = dict(xlim=(30, 70), ylim=(90, 100), width_mm=120.0, height_mm=30.0, font_pt=12.0)
    _, over = sp.layout_labels(items[:3], **tight)
    assert over and all(o["reason"] == "no_headroom" for o in over)
    # rotated labels are narrower on the page and still collision-free
    low = [dict(items[0], y=55), dict(items[1], y=53)]
    rot, rot_over = sp.layout_labels(low, rotation=90, **kw)
    assert rot_over == [] and len(rot) == 2
    assert rot[1]["row"] >= 1 and rot[1]["label_y"] > rot[0]["label_y"] and rot[1]["leader"] is True
    # at the same height inside a tight axis, rotated labels overflow instead of being clipped
    _, tight_rot = sp.layout_labels(items[:3], rotation=90, **dict(tight, ylim=(88, 100)))
    assert tight_rot and all(o["reason"] == "no_headroom" for o in tight_rot)
    with pytest.raises(ValueError, match="rotation"):
        sp.layout_labels(items, rotation=45, **kw)
    with pytest.raises(ValueError, match="x, y and label"):
        sp.layout_labels([{"x": 1.0}], **kw)
    with pytest.raises(ValueError, match="1..64"):
        sp.layout_labels([{"x": 1.0, "y": 1.0, "label": "x" * 65}], **kw)


def test_stick_arrays_and_phase_colours():
    lines = [{"angle": 44.3, "intensity": 50.0}, {"angle": 38.1, "intensity": 100.0},
             {"angle": 60.0, "intensity": 0.0}]
    sx, sy = sp.stick_arrays(lines, baseline=10.0, span_y=100.0, height_frac=0.2)
    assert np.isnan(sx[-1]) and np.isnan(sy[-1])
    assert len(sx) == len(sy) == 2 * 3  # zero-intensity line skipped
    assert sx[0] == 38.1 and sy[0] == 10.0 and sy[1] == pytest.approx(10.0 + 20.0)
    assert sx[3] == 44.3 and sy[4] == pytest.approx(10.0 + 0.2 * 100.0 * 0.5)
    with pytest.raises(ValueError):
        sp.stick_arrays([], baseline=0, span_y=1, height_frac=0.1)

    cmap = sp.phase_color_map(["Ag", "Ti", "TiO2 (anatase)"])
    assert cmap["Ag"] == sp.PHASE_PALETTE[0] and cmap["Ti"] == sp.PHASE_PALETTE[1]
    assert len(set(cmap.values())) == 3
    overridden = sp.phase_color_map(["Ag", "Ti"], {"Ti": "#112233"})
    assert overridden["Ti"] == "#112233" and overridden["Ag"] == sp.PHASE_PALETTE[0]
    with pytest.raises(ValueError, match="#RRGGBB"):
        sp.phase_color_map(["Ag"], {"Ag": "red"})
    assert sp.SUBSTRATE_COLOR not in sp.PHASE_PALETTE


def test_match_peaks_zero_shift_nearest_and_uniqueness():
    x = np.arange(30.0, 60.0, 0.01)
    y = 10 + gauss(x, 38.31, 0.25, 100) + gauss(x, 44.50, 0.25, 60)
    refs = [
        {"label": "Ag (111)", "angle": 38.146, "phase_name": "Ag", "hkl": "111"},
        {"label": "Ag (200)", "angle": 44.337, "phase_name": "Ag", "hkl": "200"},
    ]
    # The unshifted references do not match the shifted peaks
    _, unshifted = sp.match_peaks(x, y, refs, 0.04, 5.0)
    assert len(unshifted) == 2
    matches, pending = sp.match_peaks(x, y, refs, 0.04, 5.0, zero_shift=0.16)
    assert [m["label"] for m in matches] == ["Ag (111)", "Ag (200)"] and pending == []
    assert matches[0]["sample_x"] == pytest.approx(38.31, abs=0.01)
    assert matches[0]["x"] == pytest.approx(38.31, abs=0.005)
    assert matches[0]["offset"] == pytest.approx(0.0, abs=0.01)
    assert matches[0]["phase"] == "Ag" and matches[0]["hkl"] == "111"
    assert matches[0]["row"] == int(np.argmin(abs(x - 38.31))) + 1
    # apex refinement: parabolic vertex lies between the sample maximum and the true centre
    assert abs(matches[0]["x"] - 38.31) <= abs(x[matches[0]["row"] - 1] - 38.31) + 1e-9

    # Two observed peaks within tolerance of one reference: unique refuses, nearest assigns
    y2 = 10 + gauss(x, 38.10, 0.06, 100) + gauss(x, 38.22, 0.06, 90)
    ref1 = [{"label": "Ag (111)", "angle": 38.146, "phase_name": "Ag", "hkl": "111"}]
    ambiguous, amb_pending = sp.match_peaks(x, y2, ref1, 0.08, 5.0)
    assert ambiguous == [] and len(amb_pending) == 1 and len(amb_pending[0]["candidates"]) == 2
    near, pend = sp.match_peaks(x, y2, ref1, 0.08, 5.0, assign="nearest")
    assert len(near) == 1 and near[0]["sample_x"] == pytest.approx(38.10, abs=0.02)
    assert pend and pend[0]["reference"]["label"] == "Ag (111)" and len(pend[0]["candidates"]) == 2
    assert "nearest assigned" in pend[0]["reason"]
    # Two unresolved references (0.01 deg apart) claiming one observed peak are
    # not a duplicate and not resolvable: they form one composite label instead
    # of aborting or silently picking the nearer line.  Neither unphased line
    # has independent support, so both keep the (missing -> uniform) intensity
    # share and the peak is co-labelled for review.
    ref2 = [{"label": "A (100)", "angle": 38.16}, {"label": "B (200)", "angle": 38.17}]
    y1 = 10 + gauss(x, 38.15, 0.12, 100)
    merged, merged_pending = sp.match_peaks(x, y1, ref2, 0.05, 5.0)
    assert len(merged) == 1 and merged[0]["label"] == "A (100) + B (200)"
    assert merged[0]["attribution"] == "composite" and merged[0]["composite"] is True
    assert merged[0]["label_format"] == "plus" and merged[0]["separation_deg"] == pytest.approx(0.01)
    assert [c["label"] for c in merged[0]["shared"]] == ["A (100)", "B (200)"]
    assert [c["weight"] for c in merged[0]["shared"]] == [0.5, 0.5]
    assert merged[0]["weights"] == {"A (100)": 0.5, "B (200)": 0.5}
    assert [p["kind"] for p in merged_pending] == ["unresolved_overlap"] and merged_pending[0]["composite"] is True
    # co_label off: no geometry-only guess, the overlap stays pending
    off, off_pending = sp.match_peaks(x, y1, ref2, 0.05, 5.0, co_label=False)
    assert off == [] and [p["kind"] for p in off_pending] == ["unresolved_overlap"] * 2
    # Resolvable lines claiming one peak: unique neither co-labels nor raises;
    # the peak stays pending for review.
    ref3 = [{"label": "A (100)", "angle": 38.05}, {"label": "B (200)", "angle": 38.25}]
    between, between_pending = sp.match_peaks(x, y1, ref3, 0.15, 5.0)
    assert between == [] and len(between_pending) == 2
    assert all(p["kind"] == "resolvable_overlap" for p in between_pending)
    assert between_pending[0]["alternatives"] == ["A (100)", "B (200)"]
    # The same reference listed twice is a data error, not a physical overlap.
    with pytest.raises(ValueError, match="Multiple references"):
        sp.match_peaks(x, y1, [ref2[0], dict(ref2[0])], 0.05, 5.0)
    with pytest.raises(ValueError, match="plain phase"):
        sp.match_peaks(x, y1, [{"label": "bad/label", "angle": 38.16}], 0.05, 5.0)
    with pytest.raises(ValueError, match="monotone"):
        sp.match_peaks(x[::-1][[0, 2, 1, 3]], y[:4], ref1, 0.05, 5.0)
    with pytest.raises(ValueError, match="assign"):
        sp.match_peaks(x, y1, ref1, 0.05, 5.0, assign="first")


# ---------------------------------------------------------------------------
# XANES: edge candidates, regions, white line, difference, zoom recommendation
# ---------------------------------------------------------------------------


def cu_xanes(x, edge=8979.0, shift=0.0, wl=(17.0, 4.5, 0.75), feats=((33.0, 6.0, 0.20),),
             pre=((-7.0, 2.2, 0.035),), slope=0.0016, noise=0.0015, seed=11):
    rng = np.random.default_rng(seed)
    e = edge + shift
    y = 0.12 + 0.0002 * (x - x[0])
    y = y + 0.5 * (1.0 + np.tanh((x - e) / 1.15))
    y = y + np.where(x > e + 4.0, slope * (x - e - 4.0) / (1.0 + 0.02 * (x - e - 4.0)), 0.0)
    y = y + gauss(x, e + wl[0], wl[1], wl[2])
    for de, fw, h in feats:
        y = y + gauss(x, e + de, fw, h)
    for de, fw, h in pre:
        y = y + gauss(x, e + de, fw, h)
    return y + rng.normal(0, noise, x.size)


def ag_xanes(x, shift=0.0, wl=(4.0, 4.0, 0.38), feats=((22.0, 7.0, 0.12),), noise=0.001, seed=21):
    rng = np.random.default_rng(seed)
    e = 25514.0 + shift
    y = 0.10 + 0.5 * (1.0 + np.tanh((x - e) / 1.1)) + np.where(x > e + 5, 0.0012 * (x - e - 5), 0.0)
    y = y + gauss(x, e + wl[0], wl[1], wl[2])
    for de, fw, h in feats:
        y = y + gauss(x, e + de, fw, h)
    return y + rng.normal(0, noise, x.size)


def test_xanes_cu_and_ag_k_edge_analysis():
    x = np.arange(8940.0, 9080.0, 0.25)
    y = cu_xanes(x)
    x0, y0 = x.copy(), y.copy()
    an = sp.analyze_xanes(x, y)
    assert np.array_equal(x, x0) and np.array_equal(y, y0)
    edge = an["edge"]
    assert edge["energy"] == pytest.approx(8979.0, abs=0.3)
    assert edge["onset"] < edge["energy"] < edge["end"]
    assert edge["onset"] == pytest.approx(8976.82, abs=0.3) and edge["end"] == pytest.approx(8981.14, abs=0.3)
    assert edge["derivative_peak"] > 0 and edge["method"].startswith("smoothed first derivative")
    assert len(edge["candidates"]) >= 2
    derivs = [c["derivative"] for c in edge["candidates"]]
    assert derivs == sorted(derivs, reverse=True) and edge["candidates"][0]["energy"] == edge["energy"]
    assert edge["candidates"][1]["energy"] == pytest.approx(8994.1, abs=0.6)
    reg = an["regions"]
    assert reg["pre_edge"][0] == x[0] and reg["pre_edge"][1] == reg["edge_rise"][0] == reg["near_edge"][0]
    assert reg["edge_rise"][1] == pytest.approx(edge["end"], abs=1e-6)
    assert reg["near_edge"][1] == pytest.approx(edge["energy"] + 50.0, abs=0.6)
    assert reg["post_edge"][0] == reg["near_edge"][1] and reg["post_edge"][1] == x[-1]
    assert x[0] < reg["pre_edge"][1] < reg["edge_rise"][1] < reg["post_edge"][1]
    # whiteline and secondary feature located from the data
    wl = an["white_line"]
    assert wl["role"] == "white_line" and wl["energy"] == pytest.approx(8996.0, abs=0.3)
    assert wl["fwhm"] == pytest.approx(4.5, rel=0.15)
    assert wl["step_fraction"] == pytest.approx(1.67, abs=0.1) and wl["height_above_pre_edge"] > 0.5
    assert an["edge_step"] == pytest.approx(1.0, rel=0.08) and wl["mu"] > an["pre_edge_mean"]
    feats = [f for f in an["features"] if f["role"] == "feature"]
    assert len(feats) == 1  # no duplicate derivative echo of the same feature
    assert feats[0]["energy"] == pytest.approx(9012.0, abs=0.5) and feats[0]["kind"] == "near_edge_peak"
    assert feats[0]["fwhm"] == pytest.approx(6.0, rel=0.3) and feats[0]["normalized_prominence"] > 0.1
    assert len(an["pre_edge_features"]) >= 1
    assert an["pre_edge_features"][0]["energy"] == pytest.approx(8972.0, abs=0.5)
    assert an["noise"]["sigma"] < 0.005 and an["smoothing"]["window"] == 11
    assert an["comparisons"] == [] and an["review_required"] is True

    # Ag K-edge, energy window far from Cu
    xa = np.arange(25500.0, 25600.0, 0.2)
    ya = ag_xanes(xa)
    ana = sp.analyze_xanes(xa, ya)
    assert ana["edge"]["energy"] == pytest.approx(25514.0, abs=0.4)
    assert ana["white_line"]["energy"] == pytest.approx(25518.0, abs=0.4)
    assert ana["white_line"]["fwhm"] == pytest.approx(4.0, rel=0.25)
    assert ana["white_line"]["step_fraction"] == pytest.approx(1.30, abs=0.08)
    wfeat = [f for f in ana["features"] if f["role"] == "feature"]
    assert len(wfeat) == 1 and wfeat[0]["energy"] == pytest.approx(25536.0, abs=0.6)
    # descending energy order gives the same edge
    descending = sp.analyze_xanes(xa[::-1], ya[::-1])
    assert descending["metadata"]["ascending_input"] is False
    assert descending["edge"]["energy"] == pytest.approx(ana["edge"]["energy"], abs=1e-6)


def test_xanes_edge_cases_and_errors():
    x = np.arange(25500.0, 25600.0, 0.2)
    with pytest.raises(ValueError, match="No positive absorption-edge derivative"):
        sp.analyze_xanes(x, 5.0 - 0.001 * (x - x[0]))
    with pytest.raises(ValueError, match="at least 20"):
        sp.analyze_xanes(x[:10], np.zeros(10))
    with pytest.raises(ValueError, match="smoothing"):
        sp.analyze_xanes(np.arange(8970.0, 9040.0, 0.25), cu_xanes(np.arange(8970.0, 9040.0, 0.25)), {"smoothing": 4})
    # A pure absorption step has no white line and no derivative feature
    xs = np.arange(8940.0, 9080.0, 0.25)
    step = 0.12 + 0.5 * (1.0 + np.tanh((xs - 8979.0) / 1.15)) + 0.00008 * (xs - xs[0])
    pure = sp.analyze_xanes(xs, step)
    assert pure["white_line"] is None and pure["features"] == []
    assert len(pure["edge"]["candidates"]) == 1
    with pytest.raises(ValueError, match="No near-edge maximum"):
        sp.xanes_zoom(xs, step, {"question": "white_line"})
    # With no features and no reference the inferred question falls back to the edge
    zoom = sp.xanes_zoom(xs, step, {})
    assert zoom["question"] == "edge_shift" and zoom["inferred"] is True
    with pytest.raises(ValueError, match="question"):
        sp.xanes_zoom(xs, step, {"question": "centre"})


def test_xanes_zoom_depends_on_the_question_not_the_axis_centre():
    x = np.arange(8940.0, 9080.0, 0.25)
    y = cu_xanes(x)
    xr = np.arange(8940.0, 9080.0, 0.25)
    yr = cu_xanes(xr, shift=0.9, wl=(16.6, 3.6, 0.95), seed=12)
    ref = ("Cu foil", xr, yr)
    base = sp.xanes_zoom(x, y, {})["analysis"]
    wl_e = base["white_line"]["energy"]
    feat_e = [f["energy"] for f in base["features"] if f["role"] == "feature"][0]
    edge = base["edge"]

    z = {q: sp.xanes_zoom(x, y, {"question": q}) for q in ("edge_shift", "white_line", "feature", "overall")}
    for q, item in z.items():
        lo, hi = item["region"]
        assert item["question"] == q and item["inferred"] is False
        assert x[0] <= lo < hi <= x[-1]
        assert item["y_range"][0] < item["y_range"][1]
        assert item["lens_region"] == [lo, hi, *item["y_range"]]
        assert item["window_fraction_of_span"] == pytest.approx((hi - lo) / (x[-1] - x[0]), abs=1e-3)
        assert lo < hi and item["review_required"] is True and item["evidence"]
        assert item["window_fraction_of_span"] < 0.6
    # regions prepared by the question
    assert z["edge_shift"]["region"][0] < edge["onset"] < edge["end"] < z["edge_shift"]["region"][1]
    assert z["white_line"]["region"][0] < wl_e < z["white_line"]["region"][1]
    assert z["white_line"]["region"][0] > edge["end"] and z["white_line"]["region"][1] < feat_e
    assert z["feature"]["region"][0] < feat_e < z["feature"]["region"][1]
    assert wl_e < z["feature"]["region"][0] and z["feature"]["region"][1] < base["regions"]["near_edge"][1]
    assert z["overall"]["region"][0] < edge["onset"] and z["overall"]["region"][1] == pytest.approx(
        base["regions"]["near_edge"][1], abs=0.01)
    widths = {q: round(item["region"][1] - item["region"][0], 2) for q, item in z.items()}
    assert len(set(widths.values())) == 4  # each question gets a different window
    # the white-line window is tied to the measured width and centred on the line
    fwhm = base["white_line"]["fwhm"]
    assert z["white_line"]["region"][1] - z["white_line"]["region"][0] == pytest.approx(2.0 * fwhm, abs=0.2)
    assert sum(z["white_line"]["region"]) / 2 == pytest.approx(wl_e, abs=0.01)
    assert sum(z["feature"]["region"]) / 2 == pytest.approx(feat_e, abs=0.01)
    # the overall window spans the near-edge region from the onset to the near-edge limit
    assert z["overall"]["region"][1] == pytest.approx(base["regions"]["near_edge"][1], abs=0.01)
    # explicit feature target moves the feature window
    other = sp.xanes_zoom(x, y, {"question": "feature", "feature_energy": wl_e})
    assert other["region"][0] < wl_e < other["region"][1] and other["evidence"]["feature_energy"] == pytest.approx(wl_e, abs=1e-6)
    assert "half-width" in other["reason"] or "FWHM" in other["reason"]
    # y range brackets the measured data inside the window with padding
    lo, hi = z["white_line"]["region"]
    inside = y[(x >= lo) & (x <= hi)]
    assert z["white_line"]["y_range"][0] < inside.min() and z["white_line"]["y_range"][1] > inside.max()
    # without a reference or a question the observed white line is inferred, not guessed
    inferred = sp.xanes_zoom(x, y, {})
    assert inferred["inferred"] is True and inferred["question"] == "white_line"
    assert inferred["region"] == z["white_line"]["region"]
    # difference needs a reference
    with pytest.raises(ValueError, match="difference"):
        sp.xanes_zoom(x, y, {"question": "difference"})
    # lens helper: the detail window avoids the selected data region
    region = z["white_line"]["lens_region"]
    win = window_for_region(region, xlim=(x[0], x[-1]), ylim=(z["white_line"]["y_range"][0], z["white_line"]["y_range"][1] + 1.0))
    assert 0 <= win[0] <= 100 - win[2] and 0 <= win[1] <= 100 - win[2] / 0.75
    assert "window_for_region" in z["white_line"]["lens_note"]


def test_xanes_reference_comparison_and_difference_zoom():
    x = np.arange(8940.0, 9080.0, 0.25)
    y = cu_xanes(x)
    xr = np.arange(8940.0, 9080.0, 0.25)
    yr = cu_xanes(xr, shift=0.9, wl=(16.6, 3.6, 0.95), seed=12)
    an = sp.analyze_xanes(x, y, reference=("Cu foil", xr, yr))
    assert len(an["comparisons"]) == 1
    c = an["comparisons"][0]
    assert c["name"] == "Cu foil" and c["resampled"] is False
    assert c["edge_energy"] == pytest.approx(8979.0, abs=0.3)
    assert c["reference_edge_energy"] == pytest.approx(8979.9, abs=0.3)
    assert c["edge_shift_eV"] == pytest.approx(-0.9, abs=0.25)
    assert c["white_line_shift_eV"] == pytest.approx(-0.5, abs=0.3)
    assert c["white_line_step_fraction_change"] < 0  # reference white line is taller
    assert c["max_normalized_difference"] > 0.2
    assert c["max_difference_energy"] == pytest.approx(8979.5, abs=1.5)
    lo, hi = c["difference_region"]
    assert lo < 8979.9 < hi or lo <= 8979.0 <= hi
    assert c["difference_region"] and lo < c["max_difference_energy"] < hi
    roles = {f["role"]: f for f in c["feature_shifts"]}
    assert roles["white_line"]["shift_eV"] == pytest.approx(-0.5, abs=0.3)
    assert roles["feature"]["shift_eV"] == pytest.approx(-0.8, abs=0.3)
    assert "identical grid" in c["note"]
    # sample itself is not modified and analysis kept the single-spectrum fields
    assert an["edge"]["energy"] == pytest.approx(8979.0, abs=0.3)

    # Resampled reference (different step) is interpolated for comparison only
    xr2 = np.arange(8940.0, 9080.0, 0.4)
    yr2 = cu_xanes(xr2, shift=0.9, wl=(16.6, 3.6, 0.95), seed=12)
    res = sp.analyze_xanes(x, y, reference=(xr2, yr2))
    c2 = res["comparisons"][0]
    assert c2["resampled"] is True and c2["name"] == "reference"
    assert c2["edge_shift_eV"] == pytest.approx(-0.9, abs=0.3) and c2["difference_region"]
    assert "interpolated for comparison only" in c2["note"]
    # List of references compares each one
    multi = sp.analyze_xanes(x, y, reference=[("shifted", xr, yr), (xr2, yr2)])
    assert [c["name"] for c in multi["comparisons"]] == ["shifted", "reference"]

    # Zoom selection: with a reference the difference region drives the difference question
    ref = ("Cu foil", xr, yr)
    dz = sp.xanes_zoom(x, y, {"question": "difference"}, reference=ref)
    dl, dh = an["comparisons"][0]["difference_region"]
    pad = 0.15 * (dh - dl)
    assert dz["region"] == pytest.approx([dl - pad, dh + pad], abs=0.02)
    assert dz["evidence"]["reference"] == "Cu foil"
    assert dz["evidence"]["edge_shift_eV"] == pytest.approx(-0.9, abs=0.25)
    assert 0.02 < dz["window_fraction_of_span"] < 0.1
    # Without an explicit question the clear difference wins over other questions
    inferred = sp.xanes_zoom(x, y, {}, reference=ref)
    assert inferred["inferred"] is True and inferred["question"] == "difference"
    assert inferred["region"] == dz["region"]
    # Other questions are unaffected by the reference
    assert sp.xanes_zoom(x, y, {"question": "white_line"}, reference=ref)["region"] == \
        sp.xanes_zoom(x, y, {"question": "white_line"})["region"]
    # Zoom y range includes the reference trace where it overlaps the window
    lo, hi = dz["region"]
    both = np.r_[y[(x >= lo) & (x <= hi)], yr[(xr >= lo) & (xr <= hi)]]
    assert dz["y_range"][0] < both.min() and dz["y_range"][1] > both.max()

    with pytest.raises(ValueError, match="overlap"):
        sp.analyze_xanes(x, y, reference=("far", x + 5000.0, yr))
    with pytest.raises(ValueError, match="reference"):
        sp.analyze_xanes(x, y, reference=5)
    with pytest.raises(ValueError, match="reference"):
        sp.analyze_xanes(x, y, reference=[("a", "b", x, y)])
    # Feature question falls back to the white line when no secondary feature exists
    xa = np.arange(25500.0, 25600.0, 0.2)
    yw = ag_xanes(xa, feats=())
    anw = sp.analyze_xanes(xa, yw)
    assert len(anw["features"]) == 1 and anw["white_line"]["role"] == "white_line"
    fz = sp.xanes_zoom(xa, yw, {"question": "feature"})
    assert fz["evidence"]["role"] == "requested_from_white_line"
    assert fz["region"][0] < anw["white_line"]["energy"] < fz["region"][1]
    diff = sp.analyze_xanes(x, y, reference=("same", x.copy(), y.copy()))
    assert diff["comparisons"][0]["max_normalized_difference"] == pytest.approx(0.0, abs=1e-9)
    assert diff["comparisons"][0]["difference_region"] is None
    # identical spectra leave no difference region -> no difference zoom
    with pytest.raises(ValueError, match="difference region"):
        sp.xanes_zoom(x, y, {"question": "difference"}, reference=("same", x.copy(), y.copy()))


# ---------------------------------------------------------------------------
# EXAFS: k-weight labels, units and the uncorrected-FT caveat
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", sp.EXAFS_KINDS)
@pytest.mark.parametrize("kweight", [0, 1, 2, 3])
def test_exafs_titles_round_trip_and_consistent(kind, kweight):
    x_title, y_title = sp.exafs_axis_titles(kind, kweight)
    assert x_title == ("R (Å)" if kind in ("magnitude", "real", "imag") else "k (Å⁻¹)")
    if kind in ("chi", "fit"):
        prefix = {"chi": "", "fit": "Fit "}[kind]
        powers = ("", "k", "k²", "k³")
        units = ("a.u.", "Å⁻¹", "Å⁻²", "Å⁻³")
        assert y_title == f"{prefix}{powers[kweight]}χ(k) ({units[kweight]})"
    else:
        ft = ("FT χ(R)", "FT kχ(R)", "FT k²χ(R)", "FT k³χ(R)")[kweight]
        wrap = {"magnitude": ft, "real": f"Re[{ft}]", "imag": f"Im[{ft}]"}[kind]
        assert y_title == f"{wrap} (a.u.)"
    desc = sp.check_exafs_label(kind, kweight, y_title, x_title)
    assert desc == {"kind": kind, "kweight": kweight, "x_title": x_title, "y_title": y_title}
    assert sp.exafs_kweight_from_text(y_title) == kweight


def test_exafs_kweight_parser_and_label_guard():
    parse = sp.exafs_kweight_from_text
    assert parse("k²χ(k) (Å⁻²)") == 2
    assert parse("k³χ(k) (Å⁻³)") == 3
    assert parse("kχ(k) (Å⁻¹)") == 1
    assert parse("χ(k)") == 0
    assert parse("Fit k²χ(k) (Å⁻²)") == 2
    assert parse(r"k\+(2)χ(k) (Å\-(2))") == 2  # Origin rich-text escape
    assert parse("FT k³χ(R) (a.u.)") == 3 and parse("FT χ(R)") == 0
    assert parse("k2-weighted χ(k)") == 2 and parse("k-weighted χ(k)") == 1 and parse("k^3 chi") == 3
    assert parse("k (Å⁻¹)") is None and parse("R (Å)") is None and parse("Intensity (a.u.)") is None

    # Escaped Origin titles of a 2nd-order spectrum are accepted ...
    esc = sp.check_exafs_label("chi", 2, r"k\+(2)χ(k) (Å\-(2))", r"k (Å\-(1))")
    assert esc["y_title"] == "k²χ(k) (Å⁻²)" and esc["x_title"] == "k (Å⁻¹)"
    assert sp.check_exafs_label("magnitude", 3, "FT k³χ(R) (a.u.)", "R (Å)")["kweight"] == 3
    # ... while contradictions or missing units raise
    with pytest.raises(ValueError, match="k\\^1 chi but kweight 2"):
        sp.check_exafs_label("chi", 2, "kχ(k) (Å⁻¹)", "k (Å⁻¹)")
    with pytest.raises(ValueError, match="needs unit Å⁻²"):
        sp.check_exafs_label("chi", 2, "k²χ(k) (Å⁻¹)", "k (Å⁻¹)")
    with pytest.raises(ValueError, match="needs unit Å⁻²"):
        sp.check_exafs_label("chi", 2, "k²χ(k)", "k (Å⁻¹)")
    with pytest.raises(ValueError, match="Å⁻²"):
        sp.check_exafs_label("fit", 2, "Fit k²χ(k) (Å⁻³)", "k (Å⁻¹)")
    with pytest.raises(ValueError, match="must not carry"):
        sp.check_exafs_label("chi", 0, "χ(k) (Å⁻²)", "k (Å⁻¹)")
    with pytest.raises(ValueError, match="k-space"):
        sp.check_exafs_label("chi", 2, "k²χ(k) (Å⁻²)", "2θ (°)")
    with pytest.raises(ValueError, match="R-space|in Å"):
        sp.check_exafs_label("magnitude", 2, "FT k²χ(R) (a.u.)", "2θ (°)")
    with pytest.raises(ValueError, match="states no k-weight"):
        sp.check_exafs_label("chi", 2, "Intensity (a.u.)", "k (Å⁻¹)")
    # strict=False tolerates an uninformative title (it is about to be rewritten) but not a wrong one
    assert sp.check_exafs_label("chi", 2, "Intensity (a.u.)", "k (Å⁻¹)", strict=False)["y_title"] == "k²χ(k) (Å⁻²)"
    with pytest.raises(ValueError, match="k\\^3 chi"):
        sp.check_exafs_label("chi", 2, "k³χ(k) (Å⁻³)", "k (Å⁻¹)", strict=False)
    with pytest.raises(ValueError, match="kweight"):
        sp.exafs_axis_titles("chi", 4)
    with pytest.raises(ValueError, match="kind"):
        sp.exafs_axis_titles("wavelet", 2)
    with pytest.raises(ValueError, match="kweight"):
        sp.exafs_axis_titles("chi", True)


def test_exafs_notes_carry_phase_and_distance_caveats():
    caveat = sp.EXAFS_FT_CAVEAT
    assert "0.3-0.5" in caveat and "phase" in caveat.lower() and "not literal bond lengths" in caveat
    notes = sp.exafs_notes("magnitude", 2)
    assert notes["x_title"] == "R (Å)" and notes["y_title"] == "FT k²χ(R) (a.u.)"
    assert notes["x_unit"] == "Å" and notes["y_unit"] == "a.u."
    assert notes["phase_corrected"] is False
    assert caveat in notes["caveats"] and any("same k-weight" in c for c in notes["caveats"])
    # real / imaginary parts keep the k-weight and the same caveat
    for kind in ("real", "imag"):
        n = sp.exafs_notes(kind, 1)
        assert "kχ(R)" in n["y_title"] and caveat in n["caveats"]
    # phase-corrected R-space drops the uncorrected-FT caveat but keeps comparability advice
    fixed = sp.exafs_notes("magnitude", 2, phase_corrected=True)
    assert fixed["phase_corrected"] is True and caveat not in fixed["caveats"]
    assert any("same k-weight" in c for c in fixed["caveats"])
    # k-space chi(k) has no FT caveat but states its k-weight and unit
    chi = sp.exafs_notes("chi", 2)
    assert chi["y_title"] == "k²χ(k) (Å⁻²)" and chi["y_unit"] == "Å⁻²" and chi["x_unit"] == "Å⁻¹"
    assert caveat not in chi["caveats"] and chi["caveats"]
    assert spine_units(chi) == ("Å⁻¹", "Å⁻²")
    assert spine_units(sp.exafs_notes("fit", 3)) == ("Å⁻¹", "Å⁻³")
    assert sp.exafs_notes("fit", 3)["y_title"].startswith("Fit k³χ(k)")
    assert sp.exafs_notes("chi", 0)["y_title"] == "χ(k) (a.u.)"
    assert caveat in sp.exafs_notes("chi", 2, phase_corrected=False)["caveats"]
    with pytest.raises(ValueError, match="boolean"):
        sp.exafs_notes("chi", 2, phase_corrected="yes")

    wt = sp.exafs_wt_notes({"kweight": 3})
    assert wt["kweight"] == 3 and wt["kweight_label"] == "k³χ(k)"
    assert wt["phase_corrected"] is False and wt["distance_note"] == caveat
    assert len(wt["wt_notes"]) == 2 and any("same k-weight" in t for t in wt["wt_notes"])
    assert "independent" in wt["wt_notes"][1]
    assert sp.exafs_wt_notes({"kweight": 0})["kweight_label"] == "χ(k)"
    with pytest.raises(ValueError, match="explicit kweight"):
        sp.exafs_wt_notes({"technique": "WT-EXAFS"})
    with pytest.raises(ValueError, match="explicit kweight"):
        sp.exafs_wt_notes({"kweight": 5})


def spine_units(notes):
    return notes["x_unit"], notes["y_unit"]


# ---------------------------------------------------------------------------
# XPS style-only invariants and origin_lens window placement
# ---------------------------------------------------------------------------


def _state(sheets, plots, graph="Graph1", layer=0):
    return dict(sheets), [(graph, [plots] if layer == 0 else [plots])]


def test_verify_unchanged_allows_only_declared_additions():
    plots = [("Book1_A", "1"), ("Book1_B", "1")]
    before = ({("Book1", "Sheet1"): "v1"}, [("Graph1", [list(plots)])])

    same = ({("Book1", "Sheet1"): "v1"}, [("Graph1", [list(plots)])])
    assert sp.verify_unchanged(before, same) is True

    # Stick rows: a new worksheet and appended plots on the target layer are fine
    added = ({("Book1", "Sheet1"): "v1", ("Book2", "Sheet1"): "v1"},
             [("Graph1", [list(plots) + [("Book2_B", "1")]])])
    assert sp.verify_unchanged(before, added, added_sheets=[("Book2", "Sheet1")],
                               added_plots=["Book2_B"], target=("Graph1", 0)) is True

    # Any changed source value / label / formula digest is a style-only violation
    changed = ({("Book1", "Sheet1"): "v2"}, [("Graph1", [list(plots)])])
    with pytest.raises(ValueError, match="Source worksheet"):
        sp.verify_unchanged(before, changed)
    # Missing worksheet
    with pytest.raises(ValueError, match="Source worksheet|removed"):
        sp.verify_unchanged(before, ({}, [("Graph1", [list(plots)])]))
    # Undeclared worksheet
    with pytest.raises(ValueError, match="Unexpected worksheets"):
        sp.verify_unchanged(before, added)
    with pytest.raises(ValueError, match="Unexpected worksheets"):
        sp.verify_unchanged(before, added, added_sheets=[("Book3", "Sheet1")], added_plots=["Book2_B"],
                            target=("Graph1", 0))
    # Changed plot binding on the target layer (not an appended plot)
    rebound = ({("Book1", "Sheet1"): "v1"}, [("Graph1", [[("Book1_A", "1"), ("Book2_B", "1")]])])
    with pytest.raises(ValueError, match="Original plot bindings"):
        sp.verify_unchanged(before, rebound, target=("Graph1", 0))
    # Reordering existing plots is not allowed either
    reorder = ({("Book1", "Sheet1"): "v1"}, [("Graph1", [[("Book1_B", "1"), ("Book1_A", "1")]])])
    with pytest.raises(ValueError, match="Original plot bindings"):
        sp.verify_unchanged(before, reorder, target=("Graph1", 0))
    # Without declaring the target layer nothing may be appended
    with pytest.raises(ValueError, match="Plot bindings changed on another layer"):
        sp.verify_unchanged(before, added, added_sheets=[("Book2", "Sheet1")], added_plots=["Book2_B"])
    # New layer / new graph / changed graph name
    with pytest.raises(ValueError, match="Layer count"):
        sp.verify_unchanged(before, ({("Book1", "Sheet1"): "v1"},
                                     [("Graph1", [list(plots), [("Book2_B", "1")]])]))
    with pytest.raises(ValueError, match="Graph pages changed"):
        sp.verify_unchanged(before, ({("Book1", "Sheet1"): "v1"}, [("Graph2", [list(plots)])]))


def test_window_for_region_keeps_detail_window_off_the_selection():
    xlim, ylim = (8940.0, 9080.0), (0.0, 2.0)
    # selection in the upper-left corner of the plot: window goes to the opposite corner
    win = window_for_region([8950.0, 8975.0, 1.5, 2.0], xlim=xlim, ylim=ylim, diameter=28.0, page_ratio=0.75)
    assert win == [70.0, 2.0, 28.0]
    # selection on the right half: window moves to the left
    left = window_for_region([9000.0, 9060.0, 0.0, 2.0], xlim=xlim, ylim=ylim)
    assert left[0] == 2.0 and left[1] == 2.0
    assert left[0] + left[2] <= 100 and left[1] + left[2] / 0.75 <= 100
    # a full-page selection still returns a feasible, least-overlapping window
    full = window_for_region([8940.0, 9080.0, 0.0, 2.0], xlim=xlim, ylim=ylim)
    assert 0 <= full[0] <= 100 - full[2] and 0 <= full[1] <= 100 - full[2] / 0.75
    # preference order and explicit aspect ratio are honoured
    pref = window_for_region([8950.0, 8975.0, 1.5, 2.0], xlim=xlim, ylim=ylim, diameter=20.0,
                             page_ratio=0.6, prefer="bottom-left")
    assert pref == pytest.approx([2.0, 100.0 - 20.0 / 0.6 - 2.0, 20.0], abs=0.01)
    with pytest.raises(ValueError, match="prefer"):
        window_for_region([1, 2, 3, 4], xlim=(0, 10), ylim=(0, 10), prefer="middle")
    with pytest.raises(ValueError, match="ordered"):
        window_for_region([5, 1, 3, 4], xlim=(0, 10), ylim=(0, 10))
    with pytest.raises(ValueError, match="diameter|page height"):
        window_for_region([1, 2, 3, 4], xlim=(0, 10), ylim=(0, 10), diameter=80)
    with pytest.raises(ValueError, match="diameter|page height"):
        window_for_region([1, 2, 3, 4], xlim=(0, 10), ylim=(0, 10), diameter=40, page_ratio=0.4)


# ---------------------------------------------------------------------------
# XANES multi-sample: shared-X several samples -> difference region -> zoom
# ---------------------------------------------------------------------------


def test_xanes_multisample_analysis_and_zoom_questions():
    x = np.arange(8940.0, 9080.0, 0.25)
    curves = (cu_xanes(x, seed=11), cu_xanes(x, shift=1.5, seed=12), cu_xanes(x, wl=(17.0, 4.5, 1.05), seed=13))
    data = dict(zip(("base", "shifted", "tall"), ((x, c) for c in curves)))
    an = sp.analyze_xanes_multi(["base", "shifted", "tall"], [(x, c) for c in curves])
    assert an["edges"]["energy"]["base"] == pytest.approx(8979.0, abs=0.3)
    assert an["edges"]["energy"]["shifted"] == pytest.approx(8980.5, abs=0.3)
    assert an["edges"]["shift_vs_reference"]["shifted"] == pytest.approx(1.5, abs=0.3)
    assert an["white_lines"]["tallest"] == "tall" and an["white_lines"]["ordering_by_height"][0] == "tall"
    assert an["difference"]["region"] and len(an["difference"]["regions"]) >= 2
    zoom = {q: sp.xanes_zoom(data, None, {"question": q}) for q in ("edge_shift", "white_line", "difference")}
    assert len({tuple(item["region"]) for item in zoom.values()}) == 3
    assert abs(np.mean(zoom["edge_shift"]["region"]) - 9010.0) > 5.0  # not the axis centre
    for item in zoom.values():
        lo, hi = item["region"]
        inside = np.concatenate([c[(x >= lo) & (x <= hi)] for c in curves])
        assert item["y_range"][0] < inside.min() and item["y_range"][1] > inside.max()
        assert item["lens_region"] == [lo, hi, *item["y_range"]]
    # single-spectrum calls are unchanged by the multi-sample extension
    single = sp.xanes_zoom(x, cu_xanes(x, seed=11), {"question": "white_line"})
    assert "samples" not in single and single["evidence"]["white_line_energy"] == pytest.approx(8996.0, abs=0.3)
