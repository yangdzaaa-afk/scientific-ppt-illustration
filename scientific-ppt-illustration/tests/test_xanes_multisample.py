# SPDX-License-Identifier: MIT
"""Multi-sample XANES: common-grid comparison of several samples, the data-derived
difference region, per-question zoom windows and the shared-X multi-series
Origin magnifier entry point.

All spectra are synthetic with known ground truth (Cu K-edge: base sample,
one sample with the edge shifted by +1.5 eV and one with a taller white line).
The offline tests need no Origin instance; the one real-Origin build is opt-in
with ``ORIGIN_LENS_REAL=1``."""

import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import origin_spectra as sp  # noqa: E402
from test_spectra_analysis import cu_xanes  # noqa: E402

EDGE = 8979.0
SHIFT = 1.5
TALL = 1.05
AXIS_CENTRE = 9010.0  # geometric centre of 8940-9080 eV; must never drive a region
NAMES = ("S-A", "S-B", "S-C")


def three_samples():
    """Base / edge shifted +1.5 eV / taller white line (1.05 vs 0.75)."""
    x = np.arange(8940.0, 9080.0, 0.25)
    base = cu_xanes(x, seed=11)
    shifted = cu_xanes(x, shift=SHIFT, seed=12)
    tall = cu_xanes(x, wl=(17.0, 4.5, TALL), seed=13)
    return x, [base, shifted, tall]


def write_csv(path, x, curves, header=("Energy_eV",) + NAMES):
    with path.open("w", encoding="utf-8") as fh:
        fh.write(",".join(header) + "\n")
        for i in range(len(x)):
            fh.write(f"{x[i]:.4f}," + ",".join(f"{c[i]:.6f}" for c in curves) + "\n")
    return path


# ---------------------------------------------------------------------------
# analyze_xanes_multi: edges, white lines, features, difference region
# ---------------------------------------------------------------------------


def test_multisample_edges_white_lines_and_difference_region():
    x, (a, b, c) = three_samples()
    keep = [arr.copy() for arr in (x, a, b, c)]
    an = sp.analyze_xanes_multi(list(NAMES), [(x, a), (x, b), (x, c)])

    # inputs are private copies and never modified
    for arr, ref in zip((x, a, b, c), keep):
        assert np.array_equal(arr, ref)
    assert an["samples"] == list(NAMES)
    assert an["grid"]["same_grid"] is True and an["grid"]["resampled"] is False
    assert an["grid"]["common_range"] == [x[0], x[-1]]

    # per-sample edge energies: derivative peak within 0.3 eV of the truth
    edges = an["edges"]
    assert edges["energy"]["S-A"] == pytest.approx(EDGE, abs=0.3)
    assert edges["energy"]["S-B"] == pytest.approx(EDGE + SHIFT, abs=0.3)
    assert edges["energy"]["S-C"] == pytest.approx(EDGE, abs=0.3)
    assert edges["reference"] == "S-A" and edges["shift_reference"] == "first"
    assert edges["shift_vs_reference"]["S-B"] == pytest.approx(SHIFT, abs=0.3)
    assert abs(edges["shift_vs_reference"]["S-C"]) <= 0.15
    assert edges["span_eV"] == pytest.approx(SHIFT, abs=0.35)
    assert edges["ordering"][-1] == "S-B" and edges["ordering"][0] in ("S-A", "S-C")
    for name in NAMES:
        assert edges["onset"][name] < edges["energy"][name] < edges["end"][name]

    # white-line heights: taller sample > shifted sample ~ base sample
    wl = an["white_lines"]
    assert wl["present"] == list(NAMES) and wl["missing"] == []
    assert wl["tallest"] == "S-C" and wl["shortest"] == "S-A"
    assert wl["ordering_by_height"][0] == "S-C"
    assert wl["step_fraction"]["S-C"] > wl["step_fraction"]["S-A"] + 0.15
    assert wl["step_fraction_range"][0] == wl["step_fraction"]["S-A"]
    assert wl["step_fraction_range"][1] == wl["step_fraction"]["S-C"]
    assert wl["step_fraction_change_vs_reference"]["S-C"] == pytest.approx(
        wl["step_fraction"]["S-C"] - wl["step_fraction"]["S-A"], abs=1e-4)
    assert abs(wl["step_fraction_change_vs_reference"]["S-B"]) < 0.08
    assert wl["energy"]["S-C"] == pytest.approx(EDGE + 17.0, abs=0.3)
    assert wl["energy"]["S-B"] == pytest.approx(EDGE + SHIFT + 17.0, abs=0.3)
    assert wl["shift_vs_reference"]["S-B"] == pytest.approx(SHIFT, abs=0.35)
    assert abs(wl["shift_vs_reference"]["S-C"]) <= 0.2

    # features matched across samples: the secondary feature follows the edge shift
    groups = an["features"]["groups"]
    roles = sorted(g["role"] for g in groups)
    assert roles == ["feature", "white_line"]
    feat = next(g for g in groups if g["role"] == "feature")
    assert feat["energy"]["S-B"] == pytest.approx(EDGE + SHIFT + 33.0, abs=0.6)
    assert feat["energy"]["S-C"] == pytest.approx(EDGE + 33.0, abs=0.6)
    assert feat["shift_vs_first_present"]["S-B"] == pytest.approx(SHIFT, abs=0.6)
    assert feat["samples"] == list(NAMES)
    assert [f["role"] for f in an["features"]["per_sample"]["S-B"]] == ["white_line", "feature"]

    # difference region: data-derived envelope of the normalised samples
    diff = an["difference"]
    assert diff["region"] is not None and diff["regions"][0]["region"] == diff["region"]
    assert len(diff["regions"]) >= 2  # edge-shift window and white-line window stay separate
    edge_run = next(r for r in diff["regions"] if r["region"][1] <= 8990.0)
    wl_run = next(r for r in diff["regions"] if r["region"][0] >= 8988.0)
    # they cover the true differing intervals
    assert edge_run["region"][0] <= 8978.25 and edge_run["region"][1] >= 8981.25
    assert wl_run["region"][0] <= 8994.5 and wl_run["region"][1] >= 8998.5
    assert edge_run["width_eV"] < 12.0 and wl_run["width_eV"] < 16.0
    for run in diff["regions"]:
        assert run["max_difference"] >= diff["threshold"] - 1e-9
        assert run["region"][0] < run["max_difference_energy"] < run["region"][1]
        assert set(run["driving_pair"]) <= set(NAMES) and len(set(run["driving_pair"])) == 2
    # every region sits in the near-edge band, never in the flat pre/post-edge tails
    band_lo, band_hi = diff["band"]
    assert band_lo < diff["region"][0] and diff["region"][1] < band_hi
    assert band_lo >= min(edges["onset"].values()) - 3.0
    assert band_hi == pytest.approx(EDGE + SHIFT + 50.0, abs=0.6)
    assert diff["max_difference"] > 0.3
    assert diff["threshold"] >= diff["floor"] == 0.05
    # the differences are in the near-edge, not at the geometric centre of the axis
    for run in diff["regions"]:
        assert not run["region"][0] <= AXIS_CENTRE <= run["region"][1]
    assert "max-min envelope" in diff["method"] and diff["note"] is None

    # spec constants are echoed and overridable
    assert an["constants"]["shift_reference"] == "first"
    assert an["constants"]["difference_pad"] == 0.15
    assert an["constants"]["y_pad"] == 0.10
    assert an["inference_thresholds"] == {"white_line_step_fraction_range": 0.2, "edge_span_eV": 0.3}
    assert an["review_required"] is True and an["foils"] == []

    centred = sp.analyze_xanes_multi(list(NAMES), [(x, a), (x, b), (x, c)], {"shift_reference": "mean"})
    assert centred["edges"]["reference"] == "mean"
    assert centred["edges"]["reference_energy"] == pytest.approx(
        np.mean([centred["edges"]["energy"][n] for n in NAMES]), abs=1e-3)
    assert sum(centred["edges"]["shift_vs_reference"].values()) == pytest.approx(0.0, abs=1e-3)
    lowest = sp.analyze_xanes_multi(list(NAMES), [(x, a), (x, b), (x, c)], {"shift_reference": "lowest"})
    assert lowest["edges"]["energy"][lowest["edges"]["reference"]] == min(lowest["edges"]["energy"].values())
    assert lowest["edges"]["shift_vs_reference"][lowest["edges"]["reference"]] == 0.0


def test_multisample_foil_reference_is_reported_but_does_not_drive_the_difference():
    x, (a, b, c) = three_samples()
    spectra = [(x, a), (x, b), (x, c)]
    plain = sp.analyze_xanes_multi(list(NAMES), spectra)
    with_foil = sp.analyze_xanes_multi(list(NAMES), spectra, reference=("Cu foil", x, a))
    assert with_foil["difference"]["region"] == plain["difference"]["region"]
    assert with_foil["difference"]["regions"] == plain["difference"]["regions"]
    assert len(with_foil["foils"]) == 1
    foil = with_foil["foils"][0]
    assert foil["name"] == "Cu foil"
    assert foil["edge_energy"] == pytest.approx(EDGE, abs=0.3)
    assert foil["samples"]["S-A"]["edge_shift_eV"] == pytest.approx(0.0, abs=0.05)
    assert foil["samples"]["S-B"]["edge_shift_eV"] == pytest.approx(SHIFT, abs=0.3)
    assert foil["samples"]["S-B"]["max_normalized_difference"] > 0.3
    assert foil["samples"]["S-A"]["white_line_shift_eV"] == pytest.approx(0.0, abs=0.05)
    # a far-away foil cannot overlap the samples
    with pytest.raises(ValueError, match="overlap"):
        sp.analyze_xanes_multi(list(NAMES), spectra, reference=("far", x + 5000.0, a))


def test_multisample_accepts_dict_and_named_forms_and_resamples_private_copies():
    x, (a, b, c) = three_samples()
    ref = sp.analyze_xanes_multi(list(NAMES), [(x, a), (x, b), (x, c)])
    by_dict = sp.analyze_xanes_multi({"S-A": (x, a), "S-B": (x, b), "S-C": (x, c)})
    named = sp.analyze_xanes_multi([("S-A", x, a), ("S-B", x, b), ("S-C", x, c)])
    positional = sp.analyze_xanes_multi(None, {"S-A": (x, a), "S-B": (x, b), "S-C": (x, c)})
    for other in (by_dict, named, positional):
        assert other["samples"] == list(NAMES)
        assert other["edges"] == ref["edges"] and other["difference"] == ref["difference"]
    auto = sp.analyze_xanes_multi([(x, a), (x, b)])
    assert auto["samples"] == ["Sample 1", "Sample 2"]

    # distinct energy grids: resampled onto the common overlap on private copies
    xb = np.arange(8950.0, 9070.0, 0.5)
    xc = np.arange(8930.0, 9090.0, 0.2)
    xb_copy, xc_copy = xb.copy(), xc.copy()
    b_curve = cu_xanes(xb, shift=SHIFT, seed=12)
    c_curve = cu_xanes(xc, wl=(17.0, 4.5, TALL), seed=13)
    b_keep, c_keep = b_curve.copy(), c_curve.copy()
    mixed = sp.analyze_xanes_multi(
        ["S-A", "S-B", "S-C"], [(x, a), (xb[::-1], b_curve[::-1]), (xc, c_curve)])
    assert np.array_equal(xb, xb_copy) and np.array_equal(b_curve, b_keep)
    assert np.array_equal(xc, xc_copy) and np.array_equal(c_curve, c_keep)
    grid = mixed["grid"]
    assert grid["resampled"] is True and grid["same_grid"] is False
    assert grid["common_range"] == [8950.0, 9069.5] and grid["overlap"] == [8950.0, 9069.5]
    assert grid["points"] == len(xc) and "for comparison only" in mixed["grid"]["note"]
    assert grid["source_ranges"]["S-C"] == [xc[0], xc[-1]]
    assert mixed["edges"]["energy"]["S-A"] == pytest.approx(EDGE, abs=0.3)
    assert mixed["edges"]["energy"]["S-B"] == pytest.approx(EDGE + SHIFT, abs=0.35)
    assert mixed["edges"]["energy"]["S-C"] == pytest.approx(EDGE, abs=0.3)
    assert mixed["edges"]["shift_vs_reference"]["S-B"] == pytest.approx(SHIFT, abs=0.35)
    assert mixed["white_lines"]["tallest"] == "S-C"
    assert mixed["difference"]["region"] is not None
    assert 8950.0 <= mixed["difference"]["region"][0] < mixed["difference"]["region"][1] <= 9069.5
    assert abs(np.mean(mixed["difference"]["region"]) - AXIS_CENTRE) > 4.0


def test_multisample_threshold_constants_change_the_difference_decision():
    x = np.arange(8940.0, 9080.0, 0.25)
    a = cu_xanes(x, seed=11)
    b = cu_xanes(x, shift=SHIFT, seed=12)
    spectra = [("S-A", (x, a)), ("S-B", (x, b))]
    strict = sp.analyze_xanes_multi(dict(spectra), spec={"difference_floor": 0.9})
    assert strict["difference"]["region"] is None and strict["difference"]["regions"] == []
    assert "below difference_floor" in strict["difference"]["note"]
    assert strict["difference"]["max_difference"] > 0.3  # measured, just below the requested floor
    relaxed = sp.analyze_xanes_multi(dict(spectra), spec={"difference_fraction": 0.6})
    assert relaxed["difference"]["region"] is not None
    assert relaxed["difference"]["threshold"] == pytest.approx(
        max(0.05, 0.6 * relaxed["difference"]["max_difference"],
            relaxed["constants"]["difference_noise_sigmas"] * relaxed["difference"]["noise_sigma"]), abs=1e-3)
    assert relaxed["constants"]["difference_fraction"] == 0.6
    # identical spectra: no difference region at all
    same = sp.analyze_xanes_multi({"S-A": (x, a), "S-B": (x, a)})
    assert same["difference"]["region"] is None
    assert same["edges"]["span_eV"] == 0.0 and same["difference"]["max_difference"] < 0.05


# ---------------------------------------------------------------------------
# xanes_zoom / xanes_zoom_multi: data-derived region per question
# ---------------------------------------------------------------------------


def test_multisample_zoom_regions_come_from_the_data_per_question():
    x, (a, b, c) = three_samples()
    data = {"S-A": (x, a), "S-B": (x, b), "S-C": (x, c)}
    an = sp.analyze_xanes_multi(data)

    z = {q: sp.xanes_zoom(data, None, {"question": q})
         for q in ("edge_shift", "white_line", "feature", "difference", "overall")}
    # dispatch forms agree
    assert sp.xanes_zoom_multi(None, data, {"question": "difference"})["region"] == z["difference"]["region"]
    assert sp.xanes_zoom(list(data.items()), None, {"question": "difference"})["region"] == z["difference"]["region"]

    for q, item in z.items():
        lo, hi = item["region"]
        assert item["question"] == q and item["inferred"] is False
        assert item["samples"] == list(NAMES)
        assert x[0] <= lo < hi <= x[-1]
        assert item["lens_region"] == [lo, hi, *item["y_range"]]
        assert item["window_fraction_of_span"] == pytest.approx((hi - lo) / (x[-1] - x[0]), abs=1e-3)
        assert item["window_fraction_of_span"] < 0.5
        assert item["reason"] and item["evidence"] and item["review_required"] is True
        assert "window_for_region" in item["lens_note"]
        assert set(item["points_in_window"]) == set(NAMES)
        assert min(item["points_in_window"].values()) >= 2
        # y_range brackets every sample inside the window with padding
        for curve in (a, b, c):
            mask = (x >= lo) & (x <= hi)
            assert item["y_range"][0] < curve[mask].min() and item["y_range"][1] > curve[mask].max()
        if q in ("edge_shift", "white_line", "difference"):
            # the synthetic secondary feature (9012 eV) and the wide overall window legitimately
            # contain 9010 eV; these three narrow windows must not sit on the axis centre
            assert abs(np.mean(item["region"]) - AXIS_CENTRE) > 5.0
            assert not lo <= AXIS_CENTRE <= hi
    # every question gives a different window (no axis-centre or fixed fallback)
    assert len({tuple(item["region"]) for item in z.values()}) == 5
    assert z["difference"]["region"] != z["white_line"]["region"]
    assert z["edge_shift"]["region"] != z["difference"]["region"]

    # edge_shift spans every sample's edge between its baseline and plateau
    edges = an["edges"]
    lo, hi = z["edge_shift"]["region"]
    assert lo < min(edges["onset"].values()) and hi > max(edges["end"].values())
    assert z["edge_shift"]["evidence"]["edge_span_eV"] == edges["span_eV"]
    assert z["edge_shift"]["evidence"]["edge_energy"] == edges["energy"]
    # white_line covers the outermost white lines with half-width of the widest FWHM
    wl = an["white_lines"]
    half = z["white_line"]["evidence"]["half_width"]
    lo, hi = z["white_line"]["region"]
    assert lo == pytest.approx(min(wl["energy"].values()) - 2.0 * half, abs=0.02)
    assert hi == pytest.approx(max(wl["energy"].values()) + 2.0 * half, abs=0.02)
    assert z["white_line"]["evidence"]["tallest"] == "S-C"
    # feature targets the secondary feature group that varies most
    feat = next(g for g in an["features"]["groups"] if g["role"] == "feature")
    lo, hi = z["feature"]["region"]
    assert lo < min(feat["energy"].values()) and hi > max(feat["energy"].values())
    assert z["feature"]["evidence"]["feature_energy"] == feat["energy"]
    # difference is the primary difference region plus the configured padding
    dl, dh = an["difference"]["region"]
    pad = an["constants"]["difference_pad"] * (dh - dl)
    lo, hi = z["difference"]["region"]
    assert [lo, hi] == pytest.approx([dl - pad, dh + pad], abs=0.02)
    assert z["difference"]["evidence"]["difference_region"] == [dl, dh]
    assert z["difference"]["evidence"]["difference_regions"] == [r["region"] for r in an["difference"]["regions"]]
    assert z["difference"]["evidence"]["driving_pair"] == an["difference"]["driving_pair"]
    # overall runs from before the earliest onset to the latest near-edge end
    lo, hi = z["overall"]["region"]
    assert lo < min(edges["onset"].values()) and hi == pytest.approx(EDGE + SHIFT + 50.0, abs=0.6)

    # the magnifier detail window can be placed from the lens region
    from origin_lens import window_for_region

    region = z["difference"]["lens_region"]
    win = window_for_region(region, xlim=(x[0], x[-1]), ylim=(a.min(), a.max()))
    assert 0 <= win[0] <= 100 - win[2] and 0 <= win[1] <= 100 - win[2] / 0.75
    # y pad is a spec constant (10% by default, 0 keeps the raw envelope)
    tight = sp.xanes_zoom(data, None, {"question": "white_line", "y_pad": 0.0})
    vals = np.concatenate([curve[(x >= tight["region"][0]) & (x <= tight["region"][1])] for curve in (a, b, c)])
    assert tight["y_range"][0] == pytest.approx(vals.min(), abs=1e-5)
    assert tight["y_range"][1] == pytest.approx(vals.max(), abs=1e-5)


def test_multisample_zoom_infers_the_question_and_reports_it():
    x, (a, b, c) = three_samples()
    data = {"S-A": (x, a), "S-B": (x, b), "S-C": (x, c)}
    inferred = sp.xanes_zoom(data, None, {})
    assert inferred["inferred"] is True and inferred["question"] == "difference"
    assert inferred["region"] == sp.xanes_zoom(data, None, {"question": "difference"})["region"]

    # floor above the measured envelope removes the difference -> next signal wins
    high = {"difference_floor": 0.95}
    only_wl = sp.xanes_zoom({"S-A": (x, a), "S-C": (x, c)}, None, high)
    assert only_wl["inferred"] is True and only_wl["question"] == "white_line"
    only_edge = sp.xanes_zoom({"S-A": (x, a), "S-B": (x, b)}, None, high)
    assert only_edge["inferred"] is True and only_edge["question"] == "edge_shift"
    feats = [("A", (x, cu_xanes(x, feats=((33.0, 6.0, 0.20),), seed=11))),
             ("B", (x, cu_xanes(x, feats=((33.0, 6.0, 0.20), (33.0, 6.0, 0.06)), seed=17)))]
    only_feature = sp.xanes_zoom(dict(feats), None, {"difference_floor": 0.6})
    assert only_feature["inferred"] is True and only_feature["question"] == "feature"
    # pure absorption steps with no difference: the whole near-edge is inferred
    step_a = 0.12 + 0.5 * (1.0 + np.tanh((x - EDGE) / 1.15))
    step_b = 0.12 + 0.5 * (1.0 + np.tanh((x - EDGE) / 1.15)) + 0.00008 * (x - x[0])
    pure = sp.xanes_zoom({"P1": (x, step_a), "P2": (x, step_b)}, None, {})
    assert pure["inferred"] is True and pure["question"] == "overall"
    assert pure["region"][0] < EDGE < pure["region"][1]
    # explicit question and feature target are honoured
    target = EDGE + 33.0 + 0.5
    with_target = sp.xanes_zoom(data, None, {"question": "feature", "feature_energy": target})
    assert with_target["evidence"]["role"] == "feature"
    assert with_target["region"][0] < target < with_target["region"][1]
    requested = sp.xanes_zoom(data, None, {"question": "feature", "feature_energy": 9040.0})
    assert requested["evidence"]["role"] == "requested"
    assert requested["evidence"]["requested_feature_energy"] == 9040.0
    assert requested["region"][0] < 9040.0 < requested["region"][1]


def test_multisample_zoom_edge_cases():
    x, (a, b, c) = three_samples()
    data = {"S-A": (x, a), "S-B": (x, b), "S-C": (x, c)}
    with pytest.raises(ValueError, match="question must be one of"):
        sp.xanes_zoom(data, None, {"question": "centre"})
    with pytest.raises(ValueError, match="difference region"):
        sp.xanes_zoom(data, None, {"question": "difference", "difference_floor": 0.95})
    with pytest.raises(ValueError, match="No near-edge maximum"):
        sp.xanes_zoom({"P1": (x, 0.12 + 0.5 * (1.0 + np.tanh((x - EDGE) / 1.15))),
                       "P2": (x, 0.12 + 0.5 * (1.0 + np.tanh((x - EDGE) / 1.15)) + 0.001)},
                      None, {"question": "white_line"})
    steps = {"P1": (x, 0.12 + 0.5 * (1.0 + np.tanh((x - EDGE) / 1.15))),
             "P2": (x, 0.12 + 0.5 * (1.0 + np.tanh((x - EDGE) / 1.15)) + 0.001)}
    with pytest.raises(ValueError, match="No secondary near-edge feature"):
        sp.xanes_zoom(steps, None, {"question": "feature"})
    # a sample without any near-edge maximum is listed as missing, not invented
    pure = 0.12 + 0.5 * (1.0 + np.tanh((x - EDGE) / 1.15)) + 0.00008 * (x - x[0])
    mixed = sp.analyze_xanes_multi({"S-A": (x, a), "P": (x, pure)})
    assert mixed["white_lines"]["missing"] == ["P"] and mixed["white_lines"]["present"] == ["S-A"]
    assert mixed["white_lines"]["tallest"] == "S-A"
    wl_zoom = sp.xanes_zoom({"S-A": (x, a), "P": (x, pure)}, None, {"question": "white_line"})
    assert wl_zoom["region"][0] < mixed["white_lines"]["energy"]["S-A"] < wl_zoom["region"][1]
    assert wl_zoom["evidence"]["missing"] == ["P"]
    # a single series never takes the multi path
    with pytest.raises(ValueError, match="at least two samples"):
        sp.xanes_zoom_multi(["only"], [(x, a)])
    with pytest.raises(ValueError, match="spectra"):
        sp.xanes_zoom(x, None, {})


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------


def test_multisample_validation_errors():
    x, (a, b, c) = three_samples()
    good = [(x, a), (x, b)]
    with pytest.raises(ValueError, match="at least two samples"):
        sp.analyze_xanes_multi(["S-A"], [(x, a)])
    with pytest.raises(ValueError, match="at least two samples"):
        sp.analyze_xanes_multi({"S-A": (x, a)})
    with pytest.raises(ValueError, match="unique"):
        sp.analyze_xanes_multi(["S-A", "S-A"], good)
    with pytest.raises(ValueError, match="non-empty strings"):
        sp.analyze_xanes_multi(["S-A", "  "], good)
    with pytest.raises(ValueError, match="non-empty strings"):
        sp.analyze_xanes_multi(["S-A", 3], good)
    with pytest.raises(ValueError, match="same length"):
        sp.analyze_xanes_multi(["S-A", "S-B", "S-C"], good)
    with pytest.raises(ValueError, match="\\(x, y\\) pair"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [x, (x, b)])
    with pytest.raises(ValueError, match="spectra"):
        sp.analyze_xanes_multi(5, None)
    with pytest.raises(ValueError, match="spectra"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [])
    # non-monotone x (one swapped pair) and duplicate energies are rejected
    swapped = x.copy()
    swapped[[100, 101]] = swapped[[101, 100]]
    with pytest.raises(ValueError, match="monotone"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [(swapped, a), (x, b)])
    dup = x.copy()
    dup[50] = dup[49]
    with pytest.raises(ValueError, match="monotone"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [(x, a), (dup, b)])
    # non-finite values, length mismatch and too few samples
    bad = a.copy()
    bad[10] = np.nan
    with pytest.raises(ValueError, match="finite"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [(x, bad), (x, b)])
    with pytest.raises(ValueError, match="equal length"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [(x, a[:-1]), (x, b)])
    with pytest.raises(ValueError, match="at least 20"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [(x[:10], a[:10]), (x[:10], b[:10])])
    with pytest.raises(ValueError, match="overlap"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [(x, a), (x + 5000.0, b)])
    with pytest.raises(ValueError, match="overlap"):
        sp.analyze_xanes_multi(["S-A", "S-B"], [(x[:100], a[:100]), (x[150:], b[150:])])
    # constants and options are validated
    for bad_spec, message in (
        ({"shift_reference": "tallest"}, "shift_reference"),
        ({"shift_reference": None}, "shift_reference"),
        ({"difference_floor": 2.0}, "difference_floor"),
        ({"difference_fraction": 0}, "difference_fraction"),
        ({"difference_noise_sigmas": -1}, "difference_noise_sigmas"),
        ({"difference_gap_eV": "wide"}, "difference_gap_eV"),
        ({"difference_pad": 1.5}, "difference_pad"),
        ({"feature_tolerance": 0}, "feature_tolerance"),
        ({"pre_edge_pad": -2}, "pre_edge_pad"),
        ({"y_pad": 1.2}, "y_pad"),
        ({"max_difference_regions": 0}, "max_difference_regions"),
        ({"max_difference_regions": 2.0}, "max_difference_regions"),
        ({"envelope_smoothing": 4}, "envelope_smoothing"),
        ({"smoothing": 4}, "smoothing"),
    ):
        with pytest.raises(ValueError, match=message):
            sp.analyze_xanes_multi(["S-A", "S-B"], good, bad_spec)
    # explicit odd envelope smoothing and no smoothing both work
    for value in (0, 7, "auto"):
        assert sp.analyze_xanes_multi(["S-A", "S-B"], good, {"envelope_smoothing": value})["difference"]["region"]


# ---------------------------------------------------------------------------
# Shared-X table reader and the origin_spectra xanes CLI
# ---------------------------------------------------------------------------


def test_xanes_table_reader_and_cli_multisample(tmp_path, capsys):
    x, (a, b, c) = three_samples()
    path = write_csv(tmp_path / "samples.csv", x, [a, b, c])
    names, table = sp._xanes_table(path)
    assert names == ["Energy_eV", "S-A", "S-B", "S-C"]
    assert len(table) == 4 and len(table[0]) == len(x)
    assert sp._xanes_table(path, [0, 1])[0] == ["Energy_eV", "S-A"]
    assert sp._xanes_table(path, [0, 2, 3])[1][1] == pytest.approx(b.tolist(), abs=1e-5)
    with pytest.raises(ValueError, match="columns must be"):
        sp._xanes_table(path, [0])
    with pytest.raises(ValueError, match="columns must be"):
        sp._xanes_table(path, [0, 9])
    with pytest.raises(ValueError, match="columns must be"):
        sp._xanes_table(path, [0, 1, 1])
    with pytest.raises(ValueError, match="columns must be"):
        sp._xanes_table(path, [True, 1])
    # headerless and ragged tables
    headerless = tmp_path / "headerless.csv"
    np.savetxt(headerless, np.column_stack([x, a, b]), delimiter=",", fmt="%.6f")
    h_names, h_table = sp._xanes_table(headerless)
    assert h_names == ["X", "Y1", "Y2"] and len(h_table) == 3
    ragged = tmp_path / "ragged.csv"
    ragged.write_text("E,A,B\n1,2,3\n4,5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="complete shared-X table"):
        sp._xanes_table(ragged)
    texty = tmp_path / "texty.csv"
    texty.write_text("E,A,B\n8970,1.0,2.0\n8971,abc,3.0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Non-numeric"):
        sp._xanes_table(texty)
    blank = tmp_path / "blank.csv"
    blank.write_text("\n\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Empty"):
        sp._xanes_table(blank)

    # CLI: all columns of a shared-X table -> multi-sample analysis
    sp.main(["xanes", str(path), "--question", "difference"])
    out = json.loads(capsys.readouterr().out)
    assert out["question"] == "difference" and out["samples"] == list(NAMES)
    assert out["analysis"]["difference"]["region"] is not None
    assert len(out["analysis"]["series"]) == 3
    # explicit column pick: subset of samples
    sp.main(["xanes", str(path), "--question", "white_line", "--columns", "0", "1", "2"])
    picked = json.loads(capsys.readouterr().out)
    assert picked["samples"] == ["S-A", "S-B"] and picked["question"] == "white_line"
    # two selected columns keep the single-spectrum result shape
    sp.main(["xanes", str(path), "--question", "white_line", "--columns", "0", "3"])
    single = json.loads(capsys.readouterr().out)
    assert "samples" not in single and single["question"] == "white_line"
    assert single["evidence"]["white_line_step_fraction"] > 1.8
    # a plain 2-column file still takes the single-spectrum path
    two = tmp_path / "two.csv"
    write_csv(two, x, [a], header=("Energy_eV", "S-A"))
    sp.main(["xanes", str(two), "--question", "edge_shift", "--output", str(tmp_path / "zoom.json")])
    two_out = json.loads(capsys.readouterr().out)
    assert "samples" not in two_out and two_out["evidence"]["edge_energy"] == pytest.approx(EDGE, abs=0.3)
    assert json.loads((tmp_path / "zoom.json").read_text(encoding="utf-8"))["region"] == two_out["region"]


# ---------------------------------------------------------------------------
# origin_lens: multi-column shared-X CSV -> analysis -> linked magnifier
# ---------------------------------------------------------------------------


@pytest.fixture
def offline_build(monkeypatch):
    import origin_lens as ol

    calls = []

    def fake_build(source, output, region, window, axes=None, columns=None):
        calls.append({"source": Path(source), "columns": columns, "region": list(region), "window": list(window)})
        Path(output).write_text("opju", encoding="utf-8")
        return {"graph": "Graph1", "region": list(region), "series": (len(columns) - 1) if columns else 3,
                "axes": axes or {}, "move_test": "passed", "window_drag": "passed"}

    monkeypatch.setattr(ol, "build", fake_build)
    return calls


def test_magnify_from_data_multisample_uses_data_derived_region(tmp_path, offline_build):
    import origin_lens as ol

    x, (a, b, c) = three_samples()
    csv = write_csv(tmp_path / "samples.csv", x, [a, b, c])
    out = tmp_path / "lens.opju"
    report = ol.magnify_from_data(csv, out, technique="XANES", question="difference")
    analysis = report["analysis"]
    dl, dh = analysis["difference"]["region"]
    assert report["region_source"] == "xanes_analysis"
    assert report["mapping"]["multi_sample"] is True
    assert report["mapping"]["question"] == "difference" and report["mapping"]["inferred_question"] is False
    assert report["mapping"]["sample_names"] == list(NAMES) and report["sample_names"] == list(NAMES)
    assert report["params"]["columns"] == [0, 1, 2, 3]
    # the sampling region is the multi-sample difference window (padded), not the axis centre
    pad = analysis["constants"]["difference_pad"] * (dh - dl)
    assert report["mapping"]["zoom_x_range"] == pytest.approx([dl - pad, dh + pad], abs=0.02)
    assert report["region"][:2] == pytest.approx([dl - pad, dh + pad], abs=0.02)
    assert not dl <= AXIS_CENTRE <= dh
    assert report["mapping"]["difference_region"] == [dl, dh]
    assert report["mapping"]["edges"]["S-B"] == pytest.approx(EDGE + SHIFT, abs=0.3)
    assert report["mapping"]["edge"] == report["mapping"]["edges"]["S-A"]
    assert report["mapping"]["white_lines"]["S-C"] == pytest.approx(EDGE + 17.0, abs=0.3)
    assert report["mapping"]["white_line"] == report["mapping"]["white_lines"]["S-A"]
    assert report["mapping"]["driving_pair"] == analysis["difference"]["driving_pair"]
    assert "envelope" in report["mapping"]["reason"]
    assert report["mapping"]["xlim"] == [x[0], x[-1]]
    assert report["mapping"]["ylim"] == pytest.approx(
        [min(a.min(), b.min(), c.min()), max(a.max(), b.max(), c.max())], abs=1e-5)
    # the y range covers all three samples inside the zoomed x window
    ylo, yhi = report["mapping"]["y_range"]
    for curve in (a, b, c):
        mask = (x >= dl) & (x <= dh)
        assert ylo < curve[mask].min() and yhi > curve[mask].max()
    # the full three columns are passed through unchanged (no subset argument)
    assert len(offline_build) == 1 and offline_build[0]["columns"] is None
    assert offline_build[0]["region"] == pytest.approx(report["region"], abs=1e-9)
    # detail window avoids the selection and stays on the page
    left, top, diameter = offline_build[0]["window"]
    assert diameter == 28.0 and 0 <= left <= 100 - diameter and 0 <= top <= 100 - diameter / 0.75
    assert report["move_test"] == "passed" and report["window_drag"] == "passed" and report["series"] == 3
    assert report["params"]["technique"] == "XANES" and report["review_required"] is True
    assert out.exists()


def test_magnify_from_data_multisample_questions_and_column_picks(tmp_path, offline_build):
    import origin_lens as ol

    x, (a, b, c) = three_samples()
    csv = write_csv(tmp_path / "samples.csv", x, [a, b, c])
    seen = {}
    for q in ("edge_shift", "white_line", "feature", "difference", "overall"):
        rep = ol.magnify_from_data(csv, tmp_path / f"{q}.opju", technique="XANES", question=q)
        seen[q] = rep["mapping"]["zoom_x_range"]
        assert rep["mapping"]["question"] == q and rep["region"][:2] == pytest.approx(rep["mapping"]["zoom_x_range"], abs=0.02)
    assert len({tuple(v) for v in seen.values()}) == 5

    # inferred question when none is given
    inferred = ol.magnify_from_data(csv, tmp_path / "auto.opju", technique="XANES")
    assert inferred["mapping"]["question"] == "difference" and inferred["mapping"]["inferred_question"] is True

    # column pick: X=0 with S-A and S-C (column 3) only -> subset passed to build
    picked = ol.magnify_from_data(csv, tmp_path / "pick.opju", technique="XANES", question="white_line",
                                  columns=(0, 1, 3))
    assert picked["sample_names"] == ["S-A", "S-C"]
    assert picked["mapping"]["multi_sample"] is True
    assert offline_build[-1]["columns"] == [0, 1, 3]
    assert picked["params"]["columns"] == [0, 1, 3]
    # the subset drives the analysis: S-B's +1.5 eV shift is not in the edge span
    assert picked["analysis"]["edges"]["span_eV"] < 0.2

    # picking exactly two columns keeps the single-spectrum path (unchanged shape)
    single = ol.magnify_from_data(csv, tmp_path / "one.opju", technique="XANES", question="white_line",
                                  columns=(0, 1))
    assert "multi_sample" not in single["mapping"]
    assert single["mapping"]["question"] == "white_line"
    assert offline_build[-1]["columns"] == [0, 1]
    assert single["region"][:2] == pytest.approx(single["mapping"]["zoom_x_range"], abs=0.02)

    # explicit region on a multi-column CSV now builds every series without analysis
    explicit = ol.magnify_from_data(csv, tmp_path / "explicit.opju", technique="XANES",
                                    region=[8975.0, 8990.0, 0.0, 2.0])
    assert explicit["analysis"] is None and explicit["region_source"] == "explicit"
    assert explicit["region"] == [8975.0, 8990.0, 0.0, 2.0]
    assert offline_build[-1]["columns"] is None  # all columns, no subset
    assert explicit["sample_names"] == list(NAMES)

    # a two-column CSV still works exactly as before
    two = tmp_path / "two.csv"
    write_csv(two, x, [a], header=("Energy_eV", "S-A"))
    solo = ol.magnify_from_data(two, tmp_path / "solo.opju", technique="XANES", question="white_line")
    assert solo["region_source"] == "xanes_analysis" and "multi_sample" not in solo["mapping"]
    assert solo["sample_names"] == ["S-A"] and offline_build[-1]["columns"] is None

    # reference foil: single-sample comparison reaches build through the same mapping
    foil = tmp_path / "foil.csv"
    write_csv(foil, x, [cu_xanes(x, shift=0.9, seed=12)], header=("Energy_eV", "Cu-foil"))
    with_ref = ol.magnify_from_data(two, tmp_path / "ref.opju", technique="XANES", question="difference",
                                    reference=foil)
    assert with_ref["mapping"]["question"] == "difference"
    dl, dh = with_ref["analysis"]["comparisons"][0]["difference_region"]
    assert with_ref["mapping"]["zoom_x_range"] == pytest.approx([dl - 0.15 * (dh - dl), dh + 0.15 * (dh - dl)], abs=0.02)
    # multi-sample with a foil: the foil is compared, the region still comes from the samples
    base = ol.magnify_from_data(csv, tmp_path / "nofoil.opju", technique="XANES", question="difference")
    multi_ref = ol.magnify_from_data(csv, tmp_path / "mref.opju", technique="XANES", question="difference",
                                     reference=foil)
    assert multi_ref["analysis"]["foils"][0]["name"] == "Cu-foil"
    assert multi_ref["mapping"]["difference_region"] == base["mapping"]["difference_region"]
    assert multi_ref["region"][:2] == pytest.approx(base["region"][:2], abs=0.02)


def test_magnify_from_data_multisample_errors(tmp_path, offline_build):
    import origin_lens as ol

    x, (a, b, c) = three_samples()
    csv = write_csv(tmp_path / "samples.csv", x, [a, b, c])
    for bad, message in (
        ((0,), "columns must be"),
        ((0, 9), "columns must be"),
        ((0, 1, 1), "columns must be"),
        ((0, 1, True), "columns must be"),
        (tuple(range(11)), "columns must be"),
    ):
        with pytest.raises(ValueError, match=message):
            ol.magnify_from_data(csv, tmp_path / "bad.opju", columns=bad)
    with pytest.raises(ValueError, match="region"):
        ol.magnify_from_data(csv, tmp_path / "xps.opju", technique="XPS")
    with pytest.raises(ValueError, match="columns must be"):
        ol.select_columns((0,), 4)
    with pytest.raises(ValueError, match="columns must be"):
        ol.select_columns((0, 1, 1), 4)
    with pytest.raises(ValueError, match="difference region"):
        ol.magnify_from_data(csv, tmp_path / "d.opju", technique="XANES", question="difference",
                             spec={"difference_floor": 0.95})
    # one Y column only is a single-series table, not a multi-sample one
    with pytest.raises(ValueError, match="at least two samples"):
        sp.analyze_xanes_multi(["only"], [(x, a)])
    assert offline_build == []  # nothing was built after the failed validations


# ---------------------------------------------------------------------------
# Real Origin 2027 verification (opt-in): 3-series magnifier build + drag tests
# ---------------------------------------------------------------------------


@pytest.mark.skipif(os.environ.get("ORIGIN_LENS_REAL") != "1",
                    reason="set ORIGIN_LENS_REAL=1 to boot Origin and build the real magnifier")
def test_real_origin_three_series_magnifier(tmp_path):
    import origin_lens as ol

    x, (a, b, c) = three_samples()
    csv = write_csv(tmp_path / "samples.csv", x, [a, b, c])
    out = tmp_path / "three-lens.opju"
    report = ol.magnify_from_data(csv, out, technique="XANES", question="difference")
    assert out.exists() and out.stat().st_size > 0
    assert report["series"] == 3 and report["sample_names"] == list(NAMES)
    assert report["move_test"] == "passed" and report["window_drag"] == "passed"
    assert report["mapping"]["multi_sample"] is True and report["mapping"]["question"] == "difference"
    assert report["region"][:2] == pytest.approx(report["mapping"]["zoom_x_range"], rel=0.02)
    assert report["region"][2:] == pytest.approx(report["mapping"]["y_range"], abs=0.05)


def test_saved_lens_rejects_stale_legend_and_occupied_output(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import origin_lens as ol

    main = SimpleNamespace(activate=lambda:None,
                           label=lambda _:SimpleNamespace(text="Static sample name"),
                           plot_list=lambda:[SimpleNamespace(name="Data_B")])
    monkeypatch.setattr(ol, "verify", lambda graph:[0,1,0,1])
    monkeypatch.setattr(ol, "_window_box", lambda layer:[10,10,30,30])
    with pytest.raises(ValueError,match="linked legend"):
        ol._linked_state([main,object()])
    src=tmp_path/"existing.opju";src.write_bytes(b"preserve")
    with pytest.raises(ValueError,match="new OPJU"):
        ol.check_saved_move(src,src)
    assert src.read_bytes()==b"preserve"


@pytest.mark.skipif(os.environ.get("ORIGIN_LENS_REAL")!="1", reason="Requires private Origin")
def test_saved_move_round_trip_public_xanes(tmp_path):
    from origin_lens import build, check_saved_move

    csv=ROOT.parent/"docs/gallery/xas-study/xanes.csv"
    # Installed skills may not include the repository's gallery.
    if not csv.is_file():
        x, curves=three_samples()
        csv=write_csv(tmp_path/"synthetic.csv",x,curves)
    out=tmp_path/"lens.opju"
    build(csv,out,[8920,9050,.82,1.22],[60,45,25])
    before=out.read_bytes()
    report=check_saved_move(out,tmp_path/"moved.opju")
    a,b=report["before"],report["after"]
    assert report["mouse_drag"]=="not_tested" and out.read_bytes()==before
    assert a["window"][0]!=b["window"][0] and a["window"][2:]==b["window"][2:]
    assert a["region"][0]<b["region"][0] and a["datasets"]==b["datasets"]
    assert len(a["legend"])==3 and a["legend"]==b["legend"]
