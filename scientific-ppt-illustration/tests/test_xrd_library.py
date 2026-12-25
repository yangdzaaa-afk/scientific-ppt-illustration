# SPDX-License-Identifier: MIT
"""Powder reference library, calculated patterns and phase screening."""

import hashlib
import json
import math
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import xrd_library as xl


def test_asset_records_carry_provenance_and_calculated_lines():
    phases = xl.load()
    assert len(phases) >= 80
    ids = [p["id"] for p in phases]
    assert len(ids) == len(set(ids))
    for phase in phases:
        assert phase["id"].startswith("COD-")
        assert phase["source"]["database"] == "COD"
        assert phase["source"]["license"] == "CC0-1.0"
        assert phase["source"]["url"].endswith(phase["id"].removeprefix("COD-") + ".cif")
        assert len(phase["sha256"]) == 64
        assert phase["kind"] == "simulation"
        assert phase["formula"] in [phase["name"], *phase["aliases"]]
        assert phase["lines"] and phase["sites"] and len(phase["cell"]) == 6
        for d, intensity, groups in phase["lines"]:
            assert 0 < d < 100 and intensity >= 0 and groups
        assert phase["name"]


def test_select_by_name_alias_polymorph_and_composition():
    names = lambda spec: [p["name"] for p in xl.select(spec)[0]]  # noqa: E731
    assert names({"phases": ["Ag"]}) == ["Ag"]
    assert names({"phases": ["银"]}) == ["Ag"]
    assert names({"phases": ["Cu₃Sn"]}) == ["Cu3Sn"]
    assert set(names({"phases": ["TiO2"]})) == {
        "TiO2 (anatase)", "TiO2 (rutile)", "TiO2 (brookite)",
    }
    assert names({"phases": ["rutile"]}) == ["TiO2 (rutile)"]
    found, unmatched = xl.select({"phases": ["Ag", "not-a-phase"]})
    assert [p["name"] for p in found] == ["Ag"] and unmatched == ["not-a-phase"]
    allowed = xl.select({"composition": "AgTi"})[0]
    assert allowed and all(set(p["elements"]) <= {"Ag", "Ti"} for p in allowed)
    assert {"Ag", "Ti"} <= {_ for p in allowed for _ in p["elements"]}


def test_reference_peaks_bragg_positions_and_radiation():
    result = xl.reference_peaks({"phases": ["Ag"], "range": [30, 80], "max_peaks": 5})
    (phase,) = result["phases"]
    assert phase["id"] == "COD-9008459"
    assert "COD 9008459" in result["reference_source"]
    assert "not ICDD PDF cards" in result["reference_source"]
    lines = result["references"]
    assert [line["hkl"] for line in lines][:4] == ["(111)", "(200)", "(220)", "(311)"]
    d111 = 4.085 / math.sqrt(3)  # fcc Ag cell in the COD entry
    for line in lines:
        theta = math.radians(line["angle"] / 2)
        assert math.isclose(2 * d111 * math.sin(theta), xl.wavelength("CuKa"),
                            abs_tol=0.02) or line["hkl"] != "(111)"
    single = xl.reference_peaks({"phases": ["Ag"], "radiation": "CuKa1", "range": [30, 50]})
    weighted = xl.reference_peaks({"phases": ["Ag"], "radiation": "CuKa", "range": [30, 50]})
    double = xl.reference_peaks({"phases": ["Ag"], "radiation": "CuKa-doublet", "range": [30, 50]})
    assert single["references"][0]["angle"] < weighted["references"][0]["angle"] - 0.02
    assert {round(r["wavelength"], 5) for r in double["references"]} == {
        round(xl.wavelength("CuKa1"), 5), round(xl.wavelength("CuKa2"), 5),
    }
    assert len(double["references"]) > len(single["references"])


def test_multi_phase_labels_include_phase_name():
    result = xl.reference_peaks({"phases": ["Ag", "Ti"], "range": [30, 50], "max_peaks": 3})
    labels = [r["label"] for r in result["references"]]
    assert any(label.startswith("Ag (") for label in labels)
    assert any(label.startswith("Ti (") for label in labels)
    assert all(re.fullmatch(r"[\w .()+,−-]{1,64}", label) for label in labels)
    assert xl.reference_peaks({"phases": ["Ag"], "range": [30, 50]})["references"][0]["label"].startswith("(")
    with pytest.raises(ValueError, match="phase"):
        xl.reference_peaks({"phases": ["??"]})
    with pytest.raises(ValueError, match="min_intensity"):
        xl.reference_peaks({"phases": ["Ag"], "min_intensity": 120})


def _pattern(phase_name, range_=(20, 90), minimum=3.0):
    rows, _ = xl.select({"phases": [phase_name]})
    return [
        {"angle": r["angle"], "intensity": r["intensity"]}
        for r in xl.reflections(rows[0], {"range": list(range_)})
        if r["intensity"] >= minimum
    ]


def test_identify_screens_mixture_and_keeps_absent_phase_out():
    peaks = _pattern("Ag", minimum=5) + _pattern("Ti", minimum=5)
    result = xl.identify(peaks, {"composition": "AgTiCu", "top": 8, "shift": 0})
    ranked = [c["name"] for c in result["candidates"]]
    assert set(ranked[:2]) == {"Ag", "Ti"}
    assert result["review_required"] is True
    assert "not ICDD PDF cards" in result["reference_note"]
    assert [c["name"] for c in xl.identify(
        peaks, {"phases": ["Ag", "Ti", "Cu"], "top": 3}
    )["candidates"][:2]] and "Cu" not in [
        c["name"] for c in xl.identify(peaks, {"phases": ["Ag", "Ti", "Cu"], "top": 3})["candidates"][:2]
    ]


def test_identify_distinguishes_titania_polymorphs():
    rutile = _pattern("rutile", minimum=5)
    ranked = xl.identify(rutile, {"phases": ["TiO2"], "top": 3, "shift": 0})
    assert ranked["candidates"][0]["name"] == "TiO2 (rutile)"
    assert ranked["candidates"][0]["score"] > ranked["candidates"][1]["score"] + 0.3
    anatase = xl.identify(_pattern("anatase", minimum=5), {"phases": ["TiO2"], "top": 3, "shift": 0})
    assert anatase["candidates"][0]["name"] == "TiO2 (anatase)"


def test_identify_allows_instrument_shift_and_explains_missing_lines():
    peaks = [{"angle": p["angle"] + 0.07, "intensity": p["intensity"]}
             for p in _pattern("Ag", minimum=5)]
    result = xl.identify(peaks, {"phases": ["Ag"], "top": 1, "shift": 0.15})
    top = result["candidates"][0]
    assert top["name"] == "Ag" and top["shift"] == pytest.approx(0.07, abs=0.01)
    assert all(abs(m["delta"]) < 0.02 for m in top["matched"])
    partial = [p for p in peaks if p["angle"] < 50]
    screened = xl.identify(
        partial, {"phases": ["Ag"], "top": 1, "shift": 0, "range": [20, 90]}
    )["candidates"][0]
    assert screened["missing"]
    with pytest.raises(ValueError, match="composition"):
        xl.identify(peaks, {})
    with pytest.raises(ValueError, match="tolerance"):
        xl.identify(peaks, {"phases": ["Ag"], "tolerance": 9})


def test_from_cif_reads_local_structure_and_rejects_mismatch(tmp_path):
    source = ROOT / "examples/data/r12-cod1000041-original.cif"
    row = xl.from_cif(source, identifier="local-test")
    assert row["formula"] and row["space_group"] and row["lines"]
    assert row["kind"] == "simulation" and len(row["sha256"]) == 64
    again = xl.from_cif(source, identifier="local-test2")
    assert again["sha256"] == row["sha256"]
    with pytest.raises(ValueError, match="stoichiometry"):
        xl.from_cif(source, formula="C12H22O11")
    bad = tmp_path / "bad.cif"
    bad.write_text("data_bad\n_cell_length_a 1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        xl.from_cif(bad)
    local = xl.reference_peaks({"cifs": [str(source)], "range": [10, 60], "max_peaks": 3})
    assert len(local["phases"]) == 1
    assert local["phases"][0]["id"].startswith("local-")
    assert "local-" in local["reference_source"] and "not ICDD PDF cards" in local["reference_source"]


def test_import_library_validates_provenance_and_dedupes(tmp_path):
    export = tmp_path / "card.json"
    export.write_text(json.dumps({
        "id": "local-card-1", "formula": "Ag", "kind": "licensed-card",
        "source": {"citation": "local license", "type": "user licensed card"},
        "reflections": [{"d": 2.359, "intensity": 100, "hkl": [1, 1, 1]}],
    }), encoding="utf-8")
    original = export.read_text(encoding="utf-8")
    output = tmp_path / "phases.json"
    result = xl.import_library([export], output)
    assert result["phases"] == 1 and result["local_only"] is True
    bad = json.dumps({
        "id": "local-card-2", "formula": "Ag", "kind": "licensed-card",
        "source": {}, "reflections": [{"d": 2.359, "intensity": 100, "hkl": [1, 1, 1]}],
    })
    with pytest.raises(ValueError, match="citation"):
        export.write_text(bad, encoding="utf-8")
        xl.import_library([export], tmp_path / "other.json")
    export.write_text(original, encoding="utf-8")
    merged = xl.import_library([export], tmp_path / "merged.json", previous=output)
    assert merged["phases"] == 1
    export.write_text(json.dumps({
        "id": "local-card-1", "formula": "Ag", "kind": "licensed-card",
        "source": {"citation": "local license"},
        "reflections": [{"d": 2.35, "intensity": 100, "hkl": [1, 1, 1]}],
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="revision"):
        xl.import_library([export], tmp_path / "rev.json", previous=output)


def test_cli_lines_and_lookup(capsys):
    xl.main(["lines", "Ag", "--range", "30", "50", "--max-peaks", "2"])
    payload = json.loads(capsys.readouterr().out)
    assert [r["hkl"] for r in payload["references"]] == ["(111)", "(200)"]
    xl.main(["list", "--search", "rutile"])
    listing = json.loads(capsys.readouterr().out)
    assert [p["name"] for p in listing["phases"]] == ["TiO2 (rutile)"]


def test_xrd_requests_route_to_spectrum_route():
    import task_router

    for text in (
        "帮我把这组 XRD 标注好晶面，加上对应的参考物相。",
        "给这个 XRD 自动标注晶面",
        "只标注 Ag 的晶面",
        "把 Ti 基底的峰单独标注出来",
        "识别一下有哪些可能的物相",
        "根据这个 CIF 自动生成参考衍射谱",
        "在下面加上 Ag 和 Ti 的标准衍射棒图",
    ):
        assert task_router.route(text)["route"] == "origin_spectra", text
    assert task_router.route("这个 XRD 只读核对，不要修改")["route"] == "figure_source_inspection"
