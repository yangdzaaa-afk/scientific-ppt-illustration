# SPDX-License-Identifier: MIT
"""XRD multi-phase overlapping-peak attribution (unresolved reference doublets).

Synthetic ground truth: fcc Ag (311) at 77.4714 deg and hcp Ti (20-21) at
77.4429 deg (Cu Kalpha, calculated from the library structures) differ by
0.0285 deg - far below the width of an XRD reflection.  These tests pin down:

* such a peak is attributed jointly (never an aborted edit, never a 0.01 deg
  flip to the geometrically nearer line);
* weights come from independent phase evidence elsewhere in the pattern and
  from relative reference intensity, not from the peak position;
* Ag-only and Ti-only patterns still label the candidate they support, and
  genuinely resolvable lines are still attributed uniquely;
* remaining unambiguous peaks are labelled while overlaps stay pending;
* ``identify`` reports the same overlaps with the same weights;
* the Origin ``edit`` path writes one native composite label, reports it and
  only raises when nothing at all can be done.

Everything runs offline; the ``edit`` tests drive the real ``edit`` control
flow through a minimal in-process stand-in for the Origin COM layer.
"""
import contextlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import origin_native  # noqa: E402
import origin_panel_data  # noqa: E402
import origin_spectra as sp  # noqa: E402
import xrd_library as xl  # noqa: E402

AG_311 = 77.471376
TI_2021 = 77.442853
DATASET = "PanelData_B"


def gauss(x, center, fwhm, height):
    sigma = fwhm / 2.354820045
    return height * np.exp(-0.5 * ((x - center) / sigma) ** 2)


def phase_refs(phase, rng=(30, 90)):
    return xl.reference_peaks({
        "phases": [phase] if isinstance(phase, str) else list(phase),
        "range": list(rng), "min_intensity": 5.0, "max_peaks": 8,
    })["references"]


def overlap_refs():
    return phase_refs(["Ag", "Ti"])


def scan(peak_center, *, phases=("Ag",), rng=(30, 90), fwhm=0.18, step=0.01, noise=0.1, seed=1):
    """Synthetic scan: library lines of ``phases`` except the unresolved
    Ag(311)/Ti(20-21) pair, plus one peak at ``peak_center``.

    The test peak is placed on the sample point nearest ``peak_center`` (and the
    grid is built from an exact offset) so 77.46 and 77.45 are real, distinct
    sample positions rather than floating-point look-alikes.
    """
    x = rng[0] + step * np.arange(int(round((rng[1] - rng[0]) / step)))
    center = float(x[int(np.argmin(np.abs(x - peak_center)))])
    y = 20.0 + np.random.default_rng(seed).normal(0.0, noise, x.size)
    for phase in phases:
        for r in phase_refs(phase, rng):
            if abs(r["angle"] - AG_311) < 0.06:
                continue
            y = y + (40.0 + 0.5 * r["intensity"]) * gauss(x, r["angle"], fwhm, 1.0)
    y = y + 45.0 * gauss(x, center, fwhm, 1.0)
    return x, y


def signature(matches):
    """Position-independent attribution signature of a match list."""
    return [
        (
            m["label"], m["attribution"], m.get("label_format"), m.get("composite"),
            tuple(
                (c["phase"], c["hkl"], c["label"], c["weight"], c["independent_peaks"])
                for c in m["shared"]
            ),
        )
        for m in matches
    ]


def kinds(pending, kind):
    return [p for p in pending if p.get("kind") == kind]


# ---------------------------------------------------------------------------
# match_peaks: unresolved overlap is joint, stable and never aborts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("assign", ["unique", "nearest"])
def test_unresolved_overlap_does_not_flip_on_001_deg(assign):
    refs = overlap_refs()
    results, sigs, labels = {}, {}, {}
    for center in (77.46, 77.45):
        x, y = scan(center, phases=("Ag",))
        results[center] = sp.match_peaks(x, y, refs, 0.25, 5.0, assign=assign)
        sigs[center] = signature(results[center][0])
        labels[center] = [m["label"] for m in results[center][0]]
    # 0.01 deg shift of the same peak must not change any attribution
    assert sigs[77.46] == sigs[77.45]
    assert labels[77.46] == labels[77.45] == [
        "Ag (111)", "Ag (200)", "Ag (220)", "Ag (311)", "Ag (222)",
    ]
    matches, pending = results[77.46]
    shared = [m for m in matches if m["shared"]]
    assert len(shared) == 1
    m = shared[0]
    # Ag(111)/(200)/(220)/(222) confirm Ag; no other Ti line exists -> Ti weight 0
    assert m["label"] == "Ag (311)" and m["attribution"] == "weighted" and m["composite"] is False
    assert m["composite"] is False and m["label_format"] is None
    assert m["phase"] == "Ag" and m["hkl"] == "(311)"
    assert m["separation_deg"] == pytest.approx(0.0285, abs=1e-3)
    assert m["resolve_deg"] == 0.05 == sp.DEFAULT_RESOLVE
    assert [c["label"] for c in m["shared"]] == ["Ag (311)", "Ti (20-21)"]
    assert [c["phase"] for c in m["shared"]] == ["Ag", "Ti"]
    assert [c["hkl"] for c in m["shared"]] == ["(311)", "(20-21)"]
    assert [c["weight"] for c in m["shared"]] == [1.0, 0.0]
    assert m["weights"] == {"Ag (311)": 1.0, "Ti (20-21)": 0.0}
    assert [c["independent_peaks"] for c in m["shared"]] == [4, 0]
    assert [c["supported"] for c in m["shared"]] == [True, False]
    assert m["shared"][0]["reference_intensity"] == pytest.approx(34.6163, abs=1e-3)
    assert m["shared"][1]["reference_intensity"] == pytest.approx(11.9918, abs=1e-3)
    # the peak really is at 77.46 in this scan, and at 77.45 in the other one:
    # the attribution above did not change with that 0.01 deg shift
    assert m["sample_x"] == pytest.approx(77.46, abs=1e-6)
    assert results[77.45][0][3]["sample_x"] == pytest.approx(77.45, abs=1e-6)
    # peak position is reported for review but is not a weight term
    assert m["shared"][0]["position_offset_deg"] == pytest.approx(77.46 - AG_311, abs=2e-3)
    assert m["shared"][1]["position_offset_deg"] == pytest.approx(77.46 - TI_2021, abs=2e-3)
    other = [mm for mm in results[77.45][0] if mm["shared"]][0]
    assert other["shared"][0]["position_offset_deg"] == pytest.approx(77.45 - AG_311, abs=2e-3)
    assert other["shared"][1]["position_offset_deg"] == pytest.approx(77.45 - TI_2021, abs=2e-3)
    # the other candidate stays visible and explains the overlap
    overlap = kinds(pending, "unresolved_overlap")
    assert len(overlap) == 1
    assert overlap[0]["reference"]["label"] == "Ti (20-21)"
    assert overlap[0]["shared"] == ["Ag (311)", "Ti (20-21)"]
    assert "unresolved overlap of Ti (20-21) with Ag (311)" in overlap[0]["reason"]
    assert "Ag (311) has independent matched peaks, Ti (20-21) has none" in overlap[0]["reason"]


@pytest.mark.parametrize("assign", ["unique", "nearest"])
def test_two_supported_phases_get_one_composite_label(assign):
    refs = overlap_refs()
    results = {}
    for center in (77.46, 77.45):
        x, y = scan(center, phases=("Ag", "Ti"))
        results[center] = sp.match_peaks(x, y, refs, 0.25, 5.0, assign=assign)
    m46, p46 = results[77.46]
    m45, p45 = results[77.45]
    assert signature(m46) == signature(m45)
    assert [m["label"] for m in m46] == [m["label"] for m in m45]
    # 5 Ag + 8 Ti lines, the unresolved pair shares one label -> 12 native labels
    assert len(m46) == 12 and len([m for m in m46 if not m["shared"]]) == 11
    shared = [m for m in m46 if m["shared"]]
    assert len(shared) == 1
    m = shared[0]
    assert m["label"] == "Ag (311) + Ti (20-21)"
    assert m["attribution"] == "composite" and m["composite"] is True
    assert m["label_format"] == "plus"
    assert m["label_color"] == sp.COMPOSITE_COLOR
    assert m["phase"] == "Ag" and m["hkl"] == "(311)"  # dominant candidate (primary)
    assert m["separation_deg"] == pytest.approx(0.0285, abs=1e-3)
    assert [c["label"] for c in m["shared"]] == ["Ag (311)", "Ti (20-21)"]
    assert [c["phase"] for c in m["shared"]] == ["Ag", "Ti"]
    assert [c["hkl"] for c in m["shared"]] == ["(311)", "(20-21)"]
    # both phases have independent peaks; weight = reference-intensity share among them
    assert [c["independent_peaks"] for c in m["shared"]] == [4, 7]
    assert m["shared"][0]["supported"] is True and m["shared"][1]["supported"] is True
    assert m["shared"][0]["independent_evidence"] == pytest.approx(187.8901, abs=1e-3)
    assert m["shared"][1]["independent_evidence"] == pytest.approx(212.2775, abs=1e-3)
    expected = 34.6163 / (34.6163 + 11.9918)
    assert [c["weight"] for c in m["shared"]] == pytest.approx([expected, 1 - expected], abs=5e-4)
    assert m["weights"] == pytest.approx({"Ag (311)": expected, "Ti (20-21)": 1 - expected}, abs=5e-4)
    assert sum(m["weights"].values()) == pytest.approx(1.0, abs=1e-3)
    # weighted mean of the candidate angles, within the unresolved cluster
    assert m["angle"] == pytest.approx(expected * AG_311 + (1 - expected) * TI_2021, abs=0.01)
    # a single native label object carries the composite text, and the overlap is
    # still listed for review
    assert len([mm for mm in m46 if mm["x"] == pytest.approx(m["x"], abs=0.02)]) == 1
    overlap = kinds(p46, "unresolved_overlap")
    assert len(overlap) == 1 and overlap[0]["composite"] is True
    assert "co-labelled as 'Ag (311) + Ti (20-21)'" in overlap[0]["reason"]
    assert "0.7427" in overlap[0]["reason"]
    assert kinds(p45, "unresolved_overlap")[0]["reason"] == overlap[0]["reason"]


def test_single_independent_line_of_the_second_phase_is_enough_for_a_share():
    refs = overlap_refs()
    x = np.arange(30.0, 90.0, 0.01)
    y = 20.0
    for r in phase_refs("Ag"):
        if r["hkl"] != "(311)":
            y = y + (40.0 + 0.5 * r["intensity"]) * gauss(x, r["angle"], 0.18, 1.0)
    ti = next(r for r in phase_refs("Ti") if r["hkl"] == "(10-10)")
    y = y + 70.0 * gauss(x, ti["angle"], 0.18, 1.0) + 45.0 * gauss(x, 77.45, 0.18, 1.0)
    matches, pending = sp.match_peaks(x, y, refs, 0.25, 5.0)
    m = next(mm for mm in matches if mm["shared"])
    # Ti is present through one separate line: it keeps its intensity share
    assert m["attribution"] == "composite" and m["label"] == "Ag (311) + Ti (20-21)"
    assert [c["independent_peaks"] for c in m["shared"]] == [4, 1]
    expected = 34.6163 / (34.6163 + 11.9918)
    assert [c["weight"] for c in m["shared"]] == pytest.approx([expected, 1 - expected], abs=5e-4)
    assert len([mm for mm in matches if mm["label"] == "Ag (311) + Ti (20-21)"]) == 1


def test_single_phase_scans_still_label_the_right_candidate():
    # Ag-only references: no phase prefix, no composite, no shared record
    x, y = scan(77.45, phases=("Ag",))
    matches, pending = sp.match_peaks(x, y, phase_refs("Ag"), 0.25, 5.0)
    assert [m["label"] for m in matches] == ["(111)", "(200)", "(220)", "(311)", "(222)"]
    assert all(m["shared"] == [] and m["attribution"] == "unique" for m in matches)
    assert kinds(pending, "unresolved_overlap") == []
    # Ti-only references: the peak at 77.44 is Ti (20-21)
    matches_ti, pending_ti = sp.match_peaks(x, y, phase_refs("Ti"), 0.25, 5.0)
    assert "(20-21)" in [m["label"] for m in matches_ti]
    assert all(m["shared"] == [] for m in matches_ti)
    assert kinds(pending_ti, "unresolved_overlap") == []
    # Multi-phase reference set, Ti-only pattern: Ti is supported, Ag is not
    x_ti, y_ti = scan(77.44, phases=("Ti",))
    matches_ti2, pending_ti2 = sp.match_peaks(x_ti, y_ti, overlap_refs(), 0.25, 5.0)
    shared_ti = [m for m in matches_ti2 if m["shared"]]
    assert len(shared_ti) == 1 and shared_ti[0]["label"] == "Ti (20-21)"
    assert shared_ti[0]["attribution"] == "weighted"
    assert shared_ti[0]["weights"] == pytest.approx({"Ti (20-21)": 1.0, "Ag (311)": 0.0})
    assert [c["independent_peaks"] for c in shared_ti[0]["shared"]] == [7, 0]
    assert shared_ti[0]["label_format"] is None
    assert kinds(pending_ti2, "unresolved_overlap")[0]["reference"]["label"] == "Ag (311)"
    # Ag-only references against a pattern that only shows the pair's peak: still Ag
    ag_only, _ = sp.match_peaks(x_ti, y_ti, phase_refs("Ag"), 0.25, 5.0)
    assert [m["label"] for m in ag_only] == ["(311)"]


def test_resolvable_lines_are_attributed_uniquely():
    x = 70.0 + 0.01 * np.arange(1500)
    refs = [
        {"label": "A (311)", "angle": 77.30, "phase_name": "A", "hkl": "(311)", "intensity": 30.0},
        {"label": "B (220)", "angle": 77.60, "phase_name": "B", "hkl": "(220)", "intensity": 30.0},
    ]
    # Two observed peaks 0.3 deg apart, each on its own line: unique attribution,
    # never a composite label
    y2 = 10 + gauss(x, 77.30, 0.15, 100) + gauss(x, 77.60, 0.15, 100)
    for assign in ("unique", "nearest"):
        matches, pending = sp.match_peaks(x, y2, refs, 0.2, 5.0, assign=assign)
        assert [(m["label"], m["attribution"], m["shared"]) for m in matches] == [
            ("A (311)", "unique", []), ("B (220)", "unique", []),
        ]
        assert not kinds(pending, "resolvable_overlap")
        assert not kinds(pending, "unresolved_overlap")
    # One peak near line A with the resolvable line B inside tolerance: the peak
    # clearly sits on A (distance margin 0.30 > resolve 0.05), so unique still
    # attributes A and merely reports B; nothing is co-labelled.
    refs_b = [refs[0], dict(refs[1], angle=77.62)]
    y1 = 10 + gauss(x, 77.31, 0.15, 100)
    matches, pending = sp.match_peaks(x, y1, refs_b, 0.4, 5.0)
    assert [m["label"] for m in matches] == ["A (311)"] and matches[0]["shared"] == []
    assert matches[0]["attribution"] == "unique"
    assert kinds(pending, "resolvable_overlap") == []
    claimed = [p for p in pending if p["reference"]["label"] == "B (220)"]
    assert len(claimed) == 1 and "closer resolvable reference used" in claimed[0]["reason"]
    # One peak between the resolvable lines (0.15 from A, 0.17 from B: inside the
    # 0.05 deg tie band): no composite and no silent nearest pick under
    # assign="unique"; the peak stays pending for review.
    ymid = 10 + gauss(x, 77.45, 0.15, 100)
    matches, pending = sp.match_peaks(x, ymid, refs_b, 0.4, 5.0)
    assert matches == [] and len(pending) == 2
    assert all(p["kind"] == "resolvable_overlap" for p in pending)
    assert all(p["alternatives"] == ["A (311)", "B (220)"] for p in pending)
    assert all("resolvable reference lines" in p["reason"] for p in pending)
    assert all(p["reference"]["label"] in ("A (311)", "B (220)") for p in pending)
    # assign="nearest" keeps its explicit nearest-line rule and reports B
    near, near_pending = sp.match_peaks(x, ymid, refs_b, 0.4, 5.0, assign="nearest")
    assert [m["label"] for m in near] == ["A (311)"] and near[0]["shared"] == []
    assert near_pending[0]["reference"]["label"] == "B (220)"
    assert "closer reference" in near_pending[0]["reason"]
    # A smaller resolve makes the Ag/Ti pair resolvable (0.0285 > 0.01): a peak
    # sitting on the Ag line is no longer co-labelled, a peak on the Ti line goes
    # to Ti, and a peak in the tie band stays ambiguous.
    ag_ti = overlap_refs()
    xa, ya = scan(77.47, phases=("Ag", "Ti"))
    fine, fine_pending = sp.match_peaks(xa, ya, ag_ti, 0.25, 5.0, resolve=0.01)
    pick = next(m for m in fine if m["label"] in ("Ag (311)", "Ti (20-21)"))
    assert pick["shared"] == [] and pick["label"] == "Ag (311)"
    assert pick["attribution"] == "unique"
    dropped = [p for p in fine_pending if p["reference"]["label"] == "Ti (20-21)"]
    assert len(dropped) == 1 and "closer resolvable reference used" in dropped[0]["reason"]
    assert kinds(fine_pending, "resolvable_overlap") == []
    xb, yb = scan(77.45, phases=("Ag", "Ti"))
    ti_pick, ti_pending = sp.match_peaks(xb, yb, ag_ti, 0.25, 5.0, resolve=0.01)
    pick_ti = next(m for m in ti_pick if m["label"] in ("Ag (311)", "Ti (20-21)"))
    assert pick_ti["shared"] == [] and pick_ti["label"] == "Ti (20-21)"
    dropped = [p for p in ti_pending if p["reference"]["label"] == "Ag (311)"]
    assert len(dropped) == 1 and "closer resolvable reference used" in dropped[0]["reason"]
    xc, yc = scan(77.46, phases=("Ag", "Ti"))
    tie, tie_pending = sp.match_peaks(xc, yc, ag_ti, 0.25, 5.0, resolve=0.01)
    assert not any(m["label"] in ("Ag (311)", "Ti (20-21)") for m in tie)
    assert kinds(tie_pending, "resolvable_overlap")


def test_remaining_unambiguous_peaks_are_labelled_while_overlap_is_pending():
    x, y = scan(77.45, phases=("Ag",))
    matches, pending = sp.match_peaks(x, y, overlap_refs(), 0.25, 5.0)
    # all four unambiguous Ag lines plus the evidence-weighted Ag (311) are labelled
    assert [m["label"] for m in matches] == ["Ag (111)", "Ag (200)", "Ag (220)", "Ag (311)", "Ag (222)"]
    # ... while the overlap and the seven absent Ti lines are pending, not dropped
    assert len(kinds(pending, "unresolved_overlap")) == 1
    unmatched = [p for p in pending if "kind" not in p]
    assert len(unmatched) == 7 and all(p["candidates"] == [] for p in unmatched)
    assert sorted(p["reference"]["hkl"] for p in unmatched) == sorted(
        r["hkl"] for r in phase_refs("Ti") if r["hkl"] != "(20-21)"
    )


def test_co_label_off_and_long_labels_never_guess():
    x = np.arange(35.0, 45.0, 0.01)
    y = 10 + gauss(x, 40.0, 0.15, 100)
    refs = [{"label": "A (100)", "angle": 40.00}, {"label": "B (200)", "angle": 40.02}]
    # co_label=False: no composite text and no nearest-position guess
    matches, pending = sp.match_peaks(x, y, refs, 0.1, 5.0, co_label=False)
    assert matches == []
    assert [p["kind"] for p in pending] == ["unresolved_overlap", "unresolved_overlap"]
    assert all("co_label is disabled" in p["reason"] for p in pending)
    assert all(p["shared"] == ["A (100)", "B (200)"] for p in pending)
    assert all(p["weights"] == {"A (100)": 0.5, "B (200)": 0.5} for p in pending)
    # labels that cannot fit the plus form fall back to the comma form (<= 64 chars)
    long_refs = [
        {"label": "PhaseAlfa-Long (100)", "angle": 40.00},
        {"label": "PhaseBeta-Long (200)", "angle": 40.01},
        {"label": "PhaseGama-Long (300)", "angle": 40.02},
    ]
    assert all(len(r["label"]) == 20 for r in long_refs)
    matches, pending = sp.match_peaks(x, y, long_refs, 0.1, 5.0)
    assert len(matches) == 1
    m = matches[0]
    assert m["label_format"] == "comma" and m["attribution"] == "composite"
    assert m["label"] == "PhaseAlfa-Long (100), PhaseBeta-Long (200), PhaseGama-Long (300)"
    assert len(m["label"]) == 64
    assert [c["weight"] for c in m["shared"]] == pytest.approx([1 / 3] * 3, abs=2e-4)
    # even the comma form cannot exceed 64 characters: nothing is labelled
    huge = [dict(r, label=r["label"] + "XX") for r in long_refs]
    matches, pending = sp.match_peaks(x, y, huge, 0.1, 5.0)
    assert matches == []
    assert len(kinds(pending, "unresolved_overlap")) == 3
    assert all("composite label would exceed 64 characters" in p["reason"] for p in pending)


def test_match_peaks_validates_resolve_and_co_label():
    x = np.arange(38.0, 39.0, 0.01)
    y = 10 + gauss(x, 38.5, 0.1, 100)
    refs = [{"label": "(111)", "angle": 38.5}]
    with pytest.raises(ValueError, match="resolve"):
        sp.match_peaks(x, y, refs, 0.1, 5.0, resolve=0)
    with pytest.raises(ValueError, match="resolve"):
        sp.match_peaks(x, y, refs, 0.1, 5.0, resolve=2.0)
    with pytest.raises(ValueError, match="co_label"):
        sp.match_peaks(x, y, refs, 0.1, 5.0, co_label=1)
    # a positive resolve at the limit is accepted
    matches, _ = sp.match_peaks(x, y, refs, 0.1, 5.0, resolve=0.05)
    assert [m["label"] for m in matches] == ["(111)"]


# ---------------------------------------------------------------------------
# screen_peaks / identify_scan: shared reflections with the same weighting
# ---------------------------------------------------------------------------


def observed(phase):
    return [{"angle": r["angle"], "intensity": r["intensity"] + 15.0} for r in phase_refs(phase, (20, 90))]


def test_screen_peaks_reports_shared_reflections_for_single_phase_patterns():
    res = sp.screen_peaks(observed("Ag"), {"phases": ["Ag", "Ti"]})
    assert len(res["shared_reflections"]) == 1
    rec = res["shared_reflections"][0]
    assert rec["observed"] == pytest.approx(AG_311, abs=1e-3)
    assert rec["classification"] == "unresolved_overlap" and rec["unresolved"] is True
    assert rec["separation_deg"] == pytest.approx(0.0285, abs=1e-3)
    assert rec["attribution"] == "weighted" and rec["label"] == "Ag (311)"
    assert rec["label_format"] is None
    assert [(c["label"], c["weight"], c["independent_peaks"], c["supported"]) for c in rec["candidates"]] == [
        ("Ag (311)", 1.0, 4, True), ("Ti (20-21)", 0.0, 0, False),
    ]
    assert rec["weights"] == {"Ag (311)": 1.0, "Ti (20-21)": 0.0}
    assert [c["reference_intensity"] for c in rec["candidates"]] == [34.62, 11.99]
    assert "Only Ag (311) has independent matched peaks" in rec["note"]
    ag, ti = res["candidates"]
    assert (ag["name"], ag["status"], ag["shared_count"]) == ("Ag", "supported", 1)
    assert ti["name"] == "Ti" and ti["shared_count"] == 1
    ag311 = next(m for m in ag["matched"] if m["hkl"] == "(311)")
    assert ag311["shared_with"] == ["Ti (20-21)"]
    assert all(m["shared_with"] == [] for m in ag["matched"] if m["hkl"] != "(311)")
    assert any("coincide with lines of other candidate phases" in f for f in ag["findings"])
    assert res["assessment"]["shared_observed"] == [{
        "observed": pytest.approx(AG_311, abs=1e-3), "candidates": ["Ag (311)", "Ti (20-21)"],
        "attribution": "weighted", "label": "Ag (311)",
    }]
    assert res["shared_resolution_deg"] == 0.05
    assert any("shared_reflections" in c for c in res["caveats"])

    # Ti-only pattern: the 77.44 line is Ti's, and the resolvable Ag (111) /
    # Ti (0002) pair is reported as a separate, position-distinguished overlap
    res_ti = sp.screen_peaks(observed("Ti"), {"phases": ["Ag", "Ti"]})
    recs = res_ti["shared_reflections"]
    assert sorted(r["observed"] for r in recs) == pytest.approx([38.42, TI_2021], abs=1e-3)
    rec = next(r for r in recs if abs(r["observed"] - TI_2021) < 1e-3)
    assert rec["attribution"] == "weighted" and rec["label"] == "Ti (20-21)"
    assert rec["weights"] == {"Ti (20-21)": 1.0, "Ag (311)": 0.0}
    rec = next(r for r in recs if abs(r["observed"] - 38.42) < 1e-3)
    assert rec["classification"] == "resolvable_overlap" and rec["unresolved"] is False
    assert rec["attribution"] == "position_distinguished" and rec["label"] == "Ti (0002)"
    assert rec["separation_deg"] == pytest.approx(0.2735, abs=1e-3)
    assert rec["position_margin_deg"] > 0.05 and rec["nearest"] == "Ti (0002)"
    assert len(res_ti["shared_reflections"]) == 2
    assert res_ti["candidates"][0]["name"] == "Ti" and res_ti["candidates"][0]["status"] == "supported"


def test_screen_peaks_co_labels_when_both_phases_are_supported():
    res = sp.screen_peaks(observed("Ag") + observed("Ti"), {"phases": ["Ag", "Ti"]})
    assert len(res["shared_reflections"]) == 2  # the synthetic list has both library lines
    expected = 34.6163 / (34.6163 + 11.9918)
    for rec in res["shared_reflections"]:
        assert rec["classification"] == "unresolved_overlap"
        assert rec["attribution"] == "composite"
        assert rec["label"] == "Ag (311) + Ti (20-21)" and rec["label_format"] == "plus"
        assert rec["weights"] == pytest.approx({"Ag (311)": expected, "Ti (20-21)": 1 - expected}, abs=5e-4)
        assert [c["supported"] for c in rec["candidates"]] == [True, True]
        assert [c["label"] for c in rec["candidates"]] == ["Ag (311)", "Ti (20-21)"]
        assert "both phases have independent support" in rec["note"]
    status = {c["name"]: c["status"] for c in res["candidates"]}
    assert status["Ag"] in ("supported", "tentative") and status["Ti"] == "supported"
    assert all(c["shared_count"] >= 1 for c in res["candidates"] if c["name"] in ("Ag", "Ti"))
    shared = res["assessment"]["shared_observed"]
    assert len(shared) == 2 and all(s["label"] == "Ag (311) + Ti (20-21)" for s in shared)


def test_identify_scan_and_cli_report_one_composite_overlap():
    rng = np.random.default_rng(3)
    x = np.arange(30.0, 90.0, 0.02)
    y = 30 + rng.normal(0, 1.0, x.size)
    for phase, scale, bias in (("Ag", 0.8, 8.0), ("Ti", 0.6, 6.0)):
        for r in phase_refs(phase):
            y = y + (bias + scale * r["intensity"]) * gauss(x, r["angle"], 0.22, 1.0)
    x0, y0 = x.copy(), y.copy()
    spec = {"phases": ["Ag", "Ti"], "sigmas": 6.0}
    res = sp.identify_scan(x, y, spec)
    assert np.array_equal(x, x0) and np.array_equal(y, y0)  # raw scan untouched
    near = [p["angle"] for p in res["peaks"] if 77.0 <= p["angle"] <= 78.0]
    assert len(near) == 1 and near[0] == pytest.approx(77.45, abs=0.05)
    assert [p["angle"] for p in res["shoulders"]] == []
    recs = res["shared_reflections"]
    assert len(recs) == 1
    rec = recs[0]
    assert rec["observed"] == pytest.approx(near[0], abs=1e-3)
    assert rec["classification"] == "unresolved_overlap"
    assert rec["attribution"] == "composite" and rec["label"] == "Ag (311) + Ti (20-21)"
    expected = 34.6163 / (34.6163 + 11.9918)
    assert rec["weights"] == pytest.approx({"Ag (311)": expected, "Ti (20-21)": 1 - expected}, abs=5e-4)
    assert [c["candidate_status"] for c in rec["candidates"]] != ["insufficient_evidence"] * 2
    assert res["assessment"]["shared_observed"] == [{
        "observed": pytest.approx(near[0], abs=1e-3), "candidates": ["Ag (311)", "Ti (20-21)"],
        "attribution": "composite", "label": "Ag (311) + Ti (20-21)",
    }]
    labels = {c["name"]: c for c in res["candidates"]}
    assert labels["Ag"]["shared_count"] == 1 and labels["Ti"]["shared_count"] == 1
    # A stricter resolution classifies the same peak as resolvable: the position
    # then favours the nearer Ag line and nothing is co-labelled.
    fine = sp.identify_scan(x, y, {**spec, "resolve": 0.01})
    assert len(fine["shared_reflections"]) == 1
    rec_fine = fine["shared_reflections"][0]
    assert rec_fine["classification"] == "resolvable_overlap" and rec_fine["unresolved"] is False
    assert rec_fine["attribution"] in ("ambiguous", "position_distinguished")
    assert rec_fine["label"] != "Ag (311) + Ti (20-21)"
    with pytest.raises(ValueError, match="resolve"):
        sp.screen_peaks(observed("Ag"), {"phases": ["Ag", "Ti"], "resolve": 0})


def test_cli_identify_reports_shared_reflections(tmp_path, capsys):
    rng = np.random.default_rng(4)
    x = np.arange(34.0, 86.0, 0.02)
    y = 20 + rng.normal(0, 0.5, x.size)
    for r in phase_refs("Ag", (34, 86)):
        y = y + (20 + 0.8 * r["intensity"]) * gauss(x, r["angle"], 0.22, 1.0)
    scan_path = tmp_path / "ag.csv"
    scan_path.write_text("2theta,intensity\n" + "\n".join(f"{a:.4f},{b:.5f}" for a, b in zip(x, y)), encoding="utf-8")
    out = tmp_path / "identify.json"
    sp.main(["identify", str(scan_path), "--phases", "Ag", "Ti", "--output", str(out)])
    text = out.read_text(encoding="utf-8") + capsys.readouterr().out
    assert "NaN" not in text and "Infinity" not in text
    res = json.loads(out.read_text(encoding="utf-8"))
    assert len(res["shared_reflections"]) == 1
    rec = res["shared_reflections"][0]
    assert rec["label"] == "Ag (311)" and rec["attribution"] == "weighted"
    assert rec["weights"] == {"Ag (311)": 1.0, "Ti (20-21)": 0.0}
    # --resolve on the CLI: 0.01 deg makes the lines resolvable, so the peak is
    # no longer reported as an unresolved composite
    out2 = tmp_path / "identify_fine.json"
    sp.main(["identify", str(scan_path), "--phases", "Ag", "Ti", "--resolve", "0.01", "--output", str(out2)])
    fine = json.loads(out2.read_text(encoding="utf-8"))
    capsys.readouterr()
    rec2 = fine["shared_reflections"][0]
    assert rec2["classification"] == "resolvable_overlap" and rec2["unresolved"] is False
    assert rec2["label"] != "Ag (311) + Ti (20-21)"


# ---------------------------------------------------------------------------
# Origin edit() control flow (in-process stand-in for the Origin COM layer)
# ---------------------------------------------------------------------------


class _FakeLabel:
    def __init__(self, name, text):
        self.name = name
        self.text = text
        self.ints, self.floats = {}, {}

    def set_int(self, key, value):
        self.ints[key] = value

    def get_int(self, key):
        return self.ints.get(key, 0)

    def set_float(self, key, value):
        self.floats[key] = value

    def get_float(self, key):
        return self.floats.get(key, float("nan"))


class _FakeLine:
    def __init__(self, name):
        self.name = name
        self.ints = {}
        self.width = None

    def set_int(self, key, value):
        self.ints[key] = value


class _FakePlot:
    def __init__(self, name):
        self.name = name
        self.group = 0


class _FakeLayer:
    def __init__(self, dataset, xlim, ylim):
        self.plots = [_FakePlot(dataset)]
        self.xlim, self.ylim = xlim, ylim
        self.objects = []
        self.obj = SimpleNamespace(GraphObjects=self)

    @property
    def Count(self):  # layer.obj.GraphObjects.Count
        return len(self.objects)

    def activate(self):
        pass

    def plot_list(self):
        return list(self.plots)

    def label(self, name):
        return next((o for o in self.objects if o.name == name and isinstance(o, _FakeLabel)), None)

    def add_label(self, text):
        obj = _FakeLabel(f"Lab{len(self.objects) + 1}", text)
        self.objects.append(obj)
        return obj

    def add_line(self, x0, y0, x1, y1):
        ln = _FakeLine(f"Line{len(self.objects) + 1}")
        self.objects.append(ln)
        return ln

    def set_ylim(self, low, high):
        self.ylim = (low, high, 0.0)

    def lt_exec(self, command):
        return 0

    def get_int(self, key):
        return 0


class _FakeGraph:
    def __init__(self, layer, name="Graph1"):
        self.name = name
        self.layers = [layer]

    def __iter__(self):
        return iter(self.layers)

    def __getitem__(self, k):
        return self.layers[k]

    def __len__(self):
        return len(self.layers)


class _FakeOp:
    def __init__(self, folder):
        self.folder = folder

    def pages(self, kind):
        return []

    def graph_list(self, kind):
        return []

    def lt_float(self, key):
        return {"layer.unit": 4.0, "layer.width": 120.0, "layer.height": 80.0, "page.width": 120.0}.get(key, 0.0)

    def lt_exec(self, command):
        return 0

    def ocolor(self, rgb):
        return 100000 + 65536 * rgb[0] + 256 * rgb[1] + rgb[2]

    def save(self, path):
        Path(path).write_bytes(b"fake-opju")
        return True

    def new(self):
        pass


def install_fake_origin(monkeypatch, tmp_path, xs, ys):
    """Replace only the Origin COM calls used by the XRD label path of edit()."""
    folder = tmp_path / "origin-work"
    folder.mkdir(exist_ok=True)
    top = float(np.max(ys)) * 5.0
    layer = _FakeLayer(
        DATASET,
        (float(np.min(xs)) - 1.0, float(np.max(xs)) + 1.0, 0.0),
        (0.0, top, 0.0),
    )
    graph = _FakeGraph(layer)
    op = _FakeOp(folder)

    @contextlib.contextmanager
    def workspace(output):
        yield op, folder

    def publish(project, output):
        Path(output).write_bytes(Path(project).read_bytes())

    monkeypatch.setattr(sp, "workspace", workspace)
    monkeypatch.setattr(sp, "stage", lambda source, where: source)
    monkeypatch.setattr(sp, "publish", publish)
    monkeypatch.setattr(origin_native, "reopen", lambda op_, path, name: graph)
    monkeypatch.setattr(
        origin_panel_data, "_plots",
        lambda op_, g: {DATASET: (np.asarray(xs, float), np.asarray(ys, float))},
    )
    return layer, op


def edit_spec(**overrides):
    spec = {
        "technique": "XRD", "graph": "Graph1", "layer": 0, "dataset": DATASET,
        "phases": ["Ag", "Ti"], "tolerance": 0.25, "prominence": 5.0,
    }
    spec.update(overrides)
    return spec


def test_edit_labels_the_composite_overlap_as_one_native_label(monkeypatch, tmp_path):
    x, y = scan(77.45, phases=("Ag", "Ti"))
    layer, _ = install_fake_origin(monkeypatch, tmp_path, x, y)
    source = tmp_path / "source.opju"
    source.write_bytes(b"trusted source bytes")
    output = tmp_path / "revised.opju"
    report = sp.edit(source, edit_spec(), output)
    assert output.is_file() and output.read_bytes() == b"fake-opju"
    assert source.read_bytes() == b"trusted source bytes"
    labels = [m["label"] for m in report["labels"]]
    assert len(labels) == 12
    assert labels.count("Ag (311) + Ti (20-21)") == 1
    assert "Ag (311)" not in labels and "Ti (20-21)" not in labels
    composite = next(m for m in report["labels"] if m["label"] == "Ag (311) + Ti (20-21)")
    assert composite["attribution"] == "composite" and composite["composite"] is True
    assert composite["label_format"] == "plus"
    assert composite["label_color"] == sp.COMPOSITE_COLOR
    assert [c["label"] for c in composite["shared"]] == ["Ag (311)", "Ti (20-21)"]
    assert sum(c["weight"] for c in composite["shared"]) == pytest.approx(1.0, abs=1e-3)
    # exactly one native label object carries the composite text
    texts = [o.text for o in layer.objects if isinstance(o, _FakeLabel)]
    assert texts.count("Ag (311) + Ti (20-21)") == 1 and len(texts) == 12
    assert len(layer.objects) == 12 + sum(1 for m in report["labels"] if m["leader"])
    # top-level shared report mirrors the composite weights and candidates
    assert len(report["shared"]) == 1
    shared = report["shared"][0]
    assert shared["label"] == "Ag (311) + Ti (20-21)" and shared["composite"] is True
    assert shared["attribution"] == "composite" and shared["label_format"] == "plus"
    assert shared["separation_deg"] == pytest.approx(0.0285, abs=1e-3)
    assert shared["resolve_deg"] == 0.05
    assert shared["weights"] == pytest.approx(composite["weights"])
    assert [(c["phase"], c["hkl"], c["label"]) for c in shared["candidates"]] == [
        ("Ag", "(311)", "Ag (311)"), ("Ti", "(20-21)", "Ti (20-21)"),
    ]
    assert [c["independent_peaks"] for c in shared["candidates"]] == [4, 7]
    assert [c["weight"] for c in shared["candidates"]] == pytest.approx(
        [c["weight"] for c in composite["shared"]]
    )
    # the overlap is explained in pending and review stays required
    overlap = kinds(report["pending"], "unresolved_overlap")
    assert len(overlap) == 1 and overlap[0]["composite"] is True
    assert "Ag (311) + Ti (20-21)" in overlap[0]["reason"]
    assert report["review_required"] is True and report["data_verified"] is True
    assert report["reference_source"].startswith("COD")


def test_edit_labels_remaining_peaks_and_explains_the_overlap(monkeypatch, tmp_path):
    # Ag-only pattern analysed with phases [Ag, Ti]: every Ag line is labelled,
    # the unresolved Ti alternative is weighted to zero and stays pending.
    x, y = scan(77.45, phases=("Ag",))
    layer, _ = install_fake_origin(monkeypatch, tmp_path, x, y)
    source = tmp_path / "source.opju"
    source.write_bytes(b"trusted source bytes")
    output = tmp_path / "revised.opju"
    report = sp.edit(source, edit_spec(), output)
    assert [m["label"] for m in report["labels"]] == [
        "Ag (111)", "Ag (200)", "Ag (220)", "Ag (311)", "Ag (222)",
    ]
    ag311 = report["labels"][3]
    assert ag311["attribution"] == "weighted" and ag311["composite"] is False
    assert [c["label"] for c in ag311["shared"]] == ["Ag (311)", "Ti (20-21)"]
    assert ag311["weights"] == {"Ag (311)": 1.0, "Ti (20-21)": 0.0}
    assert ag311["label_color"] == sp.PHASE_PALETTE[0]  # Ag colour, not composite grey
    assert [o.text for o in layer.objects if isinstance(o, _FakeLabel)] == [
        m["label"] for m in report["labels"]
    ]
    assert len(layer.objects) == 5 + sum(1 for m in report["labels"] if m["leader"])
    assert all(o.get_int("attach") == 2 for o in layer.objects if isinstance(o, _FakeLabel))
    assert len(report["shared"]) == 1 and report["shared"][0]["attribution"] == "weighted"
    overlap = kinds(report["pending"], "unresolved_overlap")
    assert len(overlap) == 1
    assert overlap[0]["reference"]["label"] == "Ti (20-21)"
    assert "Ti (20-21) has none" in overlap[0]["reason"]
    # the 7 absent Ti lines are still listed as unmatched pending entries
    assert len([p for p in report["pending"] if "kind" not in p]) == 7


def test_edit_single_phase_labels_are_unchanged(monkeypatch, tmp_path):
    x, y = scan(77.45, phases=("Ag",))
    install_fake_origin(monkeypatch, tmp_path, x, y)
    source = tmp_path / "source.opju"
    source.write_bytes(b"trusted source bytes")
    report = sp.edit(source, edit_spec(phases=["Ag"]), tmp_path / "revised.opju")
    assert [m["label"] for m in report["labels"]] == ["(111)", "(200)", "(220)", "(311)", "(222)"]
    assert all(m["attribution"] == "unique" and m["shared"] == [] for m in report["labels"])
    assert "shared" not in report and report["pending"] == []


def test_edit_raises_only_when_nothing_at_all_can_be_done(monkeypatch, tmp_path):
    x = np.arange(30.0, 90.0, 0.01)
    y = 20.0 + 100.0 * gauss(x, 77.45, 0.2, 1.0)
    install_fake_origin(monkeypatch, tmp_path, x, y)
    source = tmp_path / "source.opju"
    source.write_bytes(b"trusted source bytes")

    # The only peak is the unresolved Ag(311)/Ti(20-21) overlap and co-labelling
    # is switched off: there is no label, no style change and no stick pattern,
    # so edit refuses instead of guessing; the pending list explains why.
    output = tmp_path / "nothing.opju"
    with pytest.raises(ValueError, match="No unambiguous edits") as excinfo:
        sp.edit(source, edit_spec(co_label=False), output)
    message = str(excinfo.value)
    assert "unresolved multi-phase overlap between Ag (311), Ti (20-21)" in message
    assert "co_label is disabled" in message
    assert not output.exists()

    # A peak half-way between two resolvable manual lines is likewise not guessed
    # under assign="unique" (and there is nothing else to do).
    manual = {
        "technique": "XRD", "graph": "Graph1", "layer": 0, "dataset": DATASET,
        "prominence": 5.0, "tolerance": 0.2,
        "references": [
            {"label": "A (100)", "angle": 77.30, "phase_name": "A", "hkl": "(100)"},
            {"label": "B (200)", "angle": 77.50, "phase_name": "B", "hkl": "(200)"},
        ],
        "reference_source": "manual test lines",
    }
    x2 = np.arange(70.0, 85.0, 0.01)
    y2 = 5.0 + 100.0 * gauss(x2, 77.40, 0.15, 1.0)
    install_fake_origin(monkeypatch, tmp_path, x2, y2)
    with pytest.raises(ValueError, match="No unambiguous edits") as excinfo:
        sp.edit(source, manual, tmp_path / "nothing2.opju")
    assert "resolvable_overlap" in str(excinfo.value) and "no unique attribution" in str(excinfo.value)

    # An ambiguous peak does not block the rest of the edit: with one more peak
    # on an unambiguous line, that line is labelled while the tie stays pending.
    x3 = np.arange(55.0, 85.0, 0.01)
    y3 = 5.0 + 100.0 * gauss(x3, 60.0, 0.15, 1.0) + 100.0 * gauss(x3, 77.40, 0.15, 1.0)
    install_fake_origin(monkeypatch, tmp_path, x3, y3)
    partial = {
        **manual,
        "references": manual["references"] + [
            {"label": "C (111)", "angle": 60.0, "phase_name": "C", "hkl": "(111)"},
        ],
    }
    report = sp.edit(source, partial, tmp_path / "partial.opju")
    assert [m["label"] for m in report["labels"]] == ["C (111)"]
    assert len(kinds(report["pending"], "resolvable_overlap")) == 2
    assert "shared" not in report and report["review_required"] is True


def test_edit_validates_resolve_and_co_label(monkeypatch, tmp_path):
    x, y = scan(77.45, phases=("Ag",))
    install_fake_origin(monkeypatch, tmp_path, x, y)
    source = tmp_path / "source.opju"
    source.write_bytes(b"trusted source bytes")
    with pytest.raises(ValueError, match="resolve"):
        sp.edit(source, edit_spec(resolve=0.0), tmp_path / "bad1.opju")
    with pytest.raises(ValueError, match="resolve"):
        sp.edit(source, edit_spec(resolve="wide"), tmp_path / "bad1b.opju")
    with pytest.raises(ValueError, match="co_label"):
        sp.edit(source, edit_spec(co_label="yes"), tmp_path / "bad2.opju")
    with pytest.raises(ValueError, match="Unsupported spectrum edit"):
        sp.edit(source, edit_spec(bogus=1), tmp_path / "bad3.opju")
    with pytest.raises(ValueError, match="assign must be unique or nearest"):
        sp.edit(source, edit_spec(assign="first"), tmp_path / "bad4.opju")
