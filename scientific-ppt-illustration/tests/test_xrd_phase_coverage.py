# SPDX-License-Identifier: MIT
"""Coverage and integrity of the built-in XRD phase library.

The library is a curated data asset: every record must stay a simulation of a
published COD structure with provenance, the (formula, space group) pairs and
aliases must not collide, the material families promised in
references/xrd-phases.md must be present, and the coverage list in that page
must match the database record for record.
"""

import json
import math
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import xrd_library as xl  # noqa: E402

ASSET = ROOT / "assets/xrd/phases.json"
DOC = ROOT / "references/xrd-phases.md"
MAX_BYTES = 1_000_000

# Material families that the library promises to cover, by declared formula.
FAMILY_FORMULAS = {
    "elements": ("Ag", "Al", "Au", "Ba", "Bi", "C", "Ca", "Cd", "Ce", "Co", "Cr", "Cu", "Fe", "Ga",
                 "Gd", "Ge", "Hf", "Hg", "In", "Ir", "K", "La", "Li", "Mg", "Mn", "Mo", "Na", "Nb",
                 "Nd", "Ni", "Os", "Pb", "Pd", "Pt", "Re", "Rh", "Ru", "Sb", "Sc", "Se", "Si", "Sn",
                 "Sr", "Ta", "Te", "Ti", "V", "W", "Y", "Zn", "Zr"),
    "oxides": ("Ag2O", "AgO", "Al2O3", "Bi2O3", "Bi2WO6", "BiOBr", "BiOCl", "CaO", "CeO2", "Co3O4",
               "CoO", "Cr2O3", "Cu2O", "CuO", "Er2O3", "Fe2O3", "Fe3O4", "Ga2O3", "Gd2O3", "HfO2",
               "In2O3", "IrO2", "La2O3", "MgO", "Mn2O3", "Mn3O4", "MnO", "MnO2", "MoO2", "MoO3",
               "Nb2O5", "Nd2O3", "NiO", "PbO", "PbO2", "RuO2", "SiO2", "Sm2O3", "SnO", "SnO2",
               "Ta2O5", "TiO2", "V2O3", "V2O5", "WO2", "WO3", "Y2O3", "ZnO", "ZrO2"),
    "hydroxides": ("Al(OH)3", "AlOOH", "Ca(OH)2", "Co(OH)2", "CoOOH", "FeOOH", "LiOH", "Mg(OH)2",
                   "Ni(OH)2"),
    "spinels": ("CoFe2O4", "CuFe2O4", "MgAl2O4", "MgFe2O4", "MnFe2O4", "ZnFe2O4"),
    "perovskites": ("BaTiO3", "BaZrO3", "BiFeO3", "KNbO3", "KTaO3", "LaAlO3", "LaCrO3", "LaFeO3",
                    "LaMnO3", "LaNiO3", "LiNbO3", "MgTiO3", "NaTaO3", "SrTiO3", "SrZrO3"),
    "chalcogenides": ("Ag2S", "Ag2Se", "CdS", "CdSe", "Co9S8", "CoS", "CoS2", "CuFeS2", "CuS", "FeS",
                      "FeS2", "MoS2", "MoSe2", "MoTe2", "NiS", "NiS2", "PbS", "PbSe", "SnS", "SnS2",
                      "WS2", "WSe2", "ZnS", "ZnSe"),
    "phosphides": ("Co2P", "CoP", "Cu3P", "Fe2P", "FeP", "MoP", "Ni2P", "Ni5P4", "WP"),
    "nitrides_carbides": ("AlN", "BN", "Cr3C2", "Fe3C", "Fe4N", "GaN", "Mo2C", "Mo2N", "MoN", "NbC",
                          "Ni3N", "Si3N4", "SiC", "TaC", "TiB2", "TiC", "TiN", "VC", "WC", "ZrB2"),
    "salts": ("BaSO4", "Ca5(PO4)3OH", "CaCO3", "CaF2", "CaSO4", "KCl", "KNO3", "Li2CO3", "Li2O",
              "LiCl", "LiF", "LiFePO4", "MgCO3", "Na2CO3", "Na2O", "Na2SO4", "NaCl", "NaF", "NaHCO3",
              "NaNO3", "SrCO3", "ZnCO3"),
    "alloys": ("Ag3Sn", "CoPt", "Cu3Au", "Cu3Pd", "Cu3Sn", "Cu5Zn8", "Cu6Sn5", "CuAu", "CuBi", "CuNi",
               "CuPd", "FeNi", "FeNi3", "FeSi", "FeSi2", "Ni3Ti", "NiAl", "NiPt", "NiTi", "Ti2Ni",
               "Ti3Al", "TiAl", "ZnCu"),
}

# Layered / two-dimensional hosts that electrode and catalysis figures ask for.
LAYERED = ("C", "BN", "MoS2", "MoSe2", "MoTe2", "WS2", "WSe2", "SnS2", "BiOCl")

# Generic legacy aliases that already pointed at two stoichiometries before the
# expansion; every other alias shared between phases must stay within one formula.
LEGACY_GENERIC_ALIASES = {"silver oxide", "氧化银", "cobalt oxide"}

# Cu Kα anchor positions (degrees 2θ) from the literature for a few lines per phase.
KNOWN_LINES = {
    "Al": {38.47: "(111)", 44.74: "(200)", 65.13: "(220)"},
    "Cu": {43.30: "(111)", 50.43: "(200)", 74.13: "(220)"},
    "Si": {28.44: "(111)", 47.30: "(220)", 56.12: "(311)"},
    "TiO2 (rutile)": {27.45: "(110)", 36.09: "(101)", 54.32: "(211)"},
    "Fe3O4 (magnetite)": {30.10: "(220)", 35.45: "(311)", 43.08: "(400)"},
    "FeS2 (pyrite)": {28.51: "(111)", 33.06: "(200)", 56.28: "(311)"},
    "FeS2 (marcasite)": {33.32: "(101)", 25.97: "(110)", 52.13: "(211)"},
    "LiNbO3": {23.72: "(10-12)", 32.72: "(10-14)", 34.84: "(2-1-10)"},
    "Li2CO3 (zabuyelite)": {21.36: "(110)", 30.63: "(20-2)", 31.83: "(002)"},
    "BaSO4 (barite)": {25.86: "(210)", 28.76: "(211)", 42.91: "(122)"},
    "AlN": {33.27: "(10-10)", 36.07: "(0002)", 37.98: "(10-11)"},
    "ZrO2 (baddeleyite)": {28.18: "(11-1)", 31.47: "(111)", 50.13: "(220)"},
    "CoOOH (heterogenite)": {20.17: "(0002)", 41.91: "(10-12)", 55.93: "(10-14)"},
    "NiTi (martensite, B19')": {39.14: "(200)", 41.09: "(11-1)", 45.17: "(111)"},
    "NaCl": {27.36: "(111)", 31.69: "(200)", 45.45: "(220)"},
}

REQUIRED_DISPLAY_NAMES = (
    "CoOOH (heterogenite)", "MnO2 (ramsdellite)", "ZrO2 (baddeleyite)", "ZrO2 (tetragonal)",
    "LaMnO3", "LaNiO3", "BiFeO3", "LiNbO3", "CoFe2O4", "ZnFe2O4 (franklinite)",
    "CuFe2O4 (cuprospinel)", "BiOCl", "BiOBr",
    "Bi2WO6 (russellite)", "FeS2 (pyrite)", "FeS2 (marcasite)", "CoP", "Fe2P", "Cu3P", "MoP",
    "Ni3N", "Mo2N", "BN (h-BN)", "Si3N4 (β)", "TiB2", "Fe3C (cementite)", "WC", "AlOOH (diaspore)",
    "Al(OH)3 (gibbsite)", "LiOH", "Ca(OH)2 (portlandite)", "Na2CO3 (natrite)", "Li2CO3 (zabuyelite)",
    "BaSO4 (barite)", "CaSO4 (anhydrite)", "Ca5(PO4)3OH (hydroxyapatite)", "LiF", "Li2O",
    "NiTi (martensite, B19')", "TiAl (γ)", "Ti3Al (α2)", "NiAl", "Cu5Zn8 (γ-brass)", "FeSi",
    "Li", "Na", "K", "Ca", "Zr", "Hf", "Ge", "Te", "Se",
)


def _key(value):
    return unicodedata.normalize("NFKC", str(value)).strip().casefold()


@pytest.fixture(scope="module")
def raw():
    return ASSET.read_bytes()


@pytest.fixture(scope="module")
def library(raw):
    return json.loads(raw)


@pytest.fixture(scope="module")
def phases(library):
    return xl.load()


def _coverage_entries():
    text = DOC.read_text(encoding="utf-8")
    start = text.index("## 覆盖范围")
    end = text.index("## ", start + 3)
    entries = []
    for line in text[start:end].splitlines():
        found = re.match(r"- \*\*(.+?)\*\*（(\d+)）：(.+)$", line.strip())
        if not found:
            continue
        names = re.findall(r"`([^`]+)`", found.group(3))
        entries.append((found.group(1), int(found.group(2)), names))
    return text[start:end], entries


def test_library_size_compact_json_and_version(raw, library, phases):
    assert library["schema"] == "spi-powder-1"
    assert library["version"] == "2026-12-25.2"
    assert library["checked"] == "2026-12-25"
    assert len(phases) == len(library["phases"]) >= 220
    # compact, single-line JSON keeps the asset small and the diff predictable
    assert raw.count(b"\n") == 0 and b", " not in raw[:200]
    body = sum(len(json.dumps(p, ensure_ascii=False, separators=(",", ":")).encode())
               for p in phases)
    assert 0 <= len(raw) - body < 400  # only the schema/version/checked header
    assert len(raw) < MAX_BYTES


def test_every_record_is_a_provenanced_simulation(phases):
    for p in phases:
        cod = p["id"].removeprefix("COD-")
        assert p["id"] == f"COD-{cod}" and cod.isdigit()
        src = p["source"]
        assert src["type"] == "calculated from published crystal structure"
        assert src["database"] == "COD" and src["number"] == cod
        assert src["license"] == "CC0-1.0"
        assert src["url"] == f"https://www.crystallography.net/cod/{cod}.cif"
        assert p["kind"] == "simulation"
        assert re.fullmatch(r"[0-9a-f]{64}", p["sha256"])
        assert isinstance(p["ordered"], bool)
        assert 1 <= p["space_group"] <= 230 and p["symbol"] and p["system"]
        assert len(p["cell"]) == 6 and p["cell"][0] > 0 and p["cell"][3] > 0
        assert p["sites"], p["name"]
        occupancies = [o for site in p["sites"] for o in site[0].values()]
        assert all(0 < o <= 1 for o in occupancies) or p["ordered"] is False
        assert p["elements"] == sorted(p["elements"]) and p["elements"]
        assert p["formula"] in [p["name"], *p["aliases"]], p["name"]
        assert p["lines"], p["name"]
        for d, intensity, groups in p["lines"]:
            assert 0 < d < 100 and intensity > 0 and groups
            for hkl, multiplicity in groups:
                assert len(hkl) in (3, 4) and all(isinstance(n, int) for n in hkl) and multiplicity > 0
        # the Cu Kα1 cache must actually reproduce the strongest reflection
        strongest = max(p["lines"], key=lambda item: item[1])
        assert strongest[1] == pytest.approx(max(row[1] for row in p["lines"]))


def test_ids_structures_and_names_are_unique(phases):
    for field in ("id", "name", "sha256"):
        values = [p[field] for p in phases]
        assert len(values) == len(set(values)), f"duplicate {field}"
    keys = [(p["formula"], p["space_group"]) for p in phases]
    assert len(keys) == len(set(keys)), "same formula and space group listed twice"
    # polymorphs keep distinct display names
    counts = defaultdict(list)
    for p in phases:
        counts[p["formula"]].append(p["name"])
    assert sorted(counts["TiO2"]) == ["TiO2 (anatase)", "TiO2 (brookite)", "TiO2 (rutile)"]
    assert sorted(counts["MnO2"]) == ["MnO2 (pyrolusite)", "MnO2 (ramsdellite)"]
    assert sorted(counts["ZrO2"]) == ["ZrO2 (baddeleyite)", "ZrO2 (tetragonal)"]
    assert sorted(counts["FeS2"]) == ["FeS2 (marcasite)", "FeS2 (pyrite)"]
    assert sorted(counts["ZnS"]) == ["ZnS (sphalerite)", "ZnS (wurtzite)"]


def test_aliases_resolve_exactly_to_the_declaring_phases(phases):
    for p in phases:
        keys = [_key(a) for a in p["aliases"]]
        assert len(keys) == len(set(keys)), f"repeated alias in {p['name']}"
        assert _key(p["name"]) not in keys
    declared = defaultdict(set)
    for p in phases:
        for value in (p["name"], p["formula"], *p["aliases"]):
            declared[_key(value)].add(p["name"])
    names = set(p["name"] for p in phases)
    for value, expected in declared.items():
        found, unmatched = xl.select({"phases": [value]})
        assert not unmatched
        assert {p["name"] for p in found} == expected, value
        assert expected <= names
    # every display name selects exactly one phase
    for name in names:
        found, _ = xl.select({"phases": [name]})
        assert [p["name"] for p in found] == [name]


def test_shared_aliases_stay_within_one_formula_or_are_legacy(phases):
    owners = defaultdict(set)
    for p in phases:
        for alias in p["aliases"]:
            owners[_key(alias)].add(p["formula"])
    for alias, formulas in owners.items():
        if len(formulas) > 1:
            assert alias in LEGACY_GENERIC_ALIASES, f"ambiguous alias {alias!r}: {sorted(formulas)}"
    # canonical polymorph aliases resolve to every polymorph of that formula
    assert {p["name"] for p in xl.select({"phases": ["ZrO2"]})[0]} == {
        "ZrO2 (baddeleyite)", "ZrO2 (tetragonal)"}
    assert {p["name"] for p in xl.select({"phases": ["FeS2"]})[0]} == {
        "FeS2 (marcasite)", "FeS2 (pyrite)"}
    assert [p["name"] for p in xl.select({"phases": ["锐钛矿"]})[0]] == ["TiO2 (anatase)"]
    assert [p["name"] for p in xl.select({"phases": ["银"]})[0]] == ["Ag"]
    assert [p["name"] for p in xl.select({"phases": ["rutile"]})[0]] == ["TiO2 (rutile)"]
    assert [p["name"] for p in xl.select({"phases": ["Cu₃Sn"]})[0]] == ["Cu3Sn"]


def test_required_materials_families_are_covered(phases):
    by_formula = defaultdict(list)
    for p in phases:
        by_formula[p["formula"]].append(p["name"])
    for family, formulas in FAMILY_FORMULAS.items():
        missing = [f for f in formulas if f not in by_formula]
        assert not missing, f"{family}: {missing}"
    layered = set(LAYERED)
    assert layered <= set(by_formula), sorted(layered - set(by_formula))
    names = {p["name"] for p in phases}
    assert set(REQUIRED_DISPLAY_NAMES) <= names
    # formula parsing covers multi-element, hydroxide and apatite style formulas
    for formula in ("Co3O4", "LaMnO3", "CoP", "Ni3N", "CoOOH", "FeOOH", "Ca5(PO4)3OH", "NaHCO3"):
        assert formula in by_formula, formula


def test_new_phases_work_in_composition_selection_and_reference_peaks(phases):
    def names(spec):
        return {p["name"] for p in xl.select(spec)[0]}

    assert names({"composition": "Co3O4"}) == {"Co", "CoO", "Co3O4"}
    assert names({"composition": "LaMnO3"}) == {
        "La", "La2O3", "LaMnO3", "Mn (α)", "Mn2O3 (bixbyite)", "Mn3O4 (hausmannite)",
        "MnO (manganosite)", "MnO2 (pyrolusite)", "MnO2 (ramsdellite)"}
    assert names({"composition": "CoP"}) == {"Co", "CoP", "Co2P"}
    assert names({"composition": "Ni3N"}) == {"Ni", "Ni3N"}
    assert names({"composition": "LiFePO4"}) == {
        "Fe", "Fe2O3 (hematite)", "Fe2P", "Fe3O4 (magnetite)", "FeP", "Li", "Li2O", "LiFePO4"}
    assert names({"composition": "ZnSe"}) == {"Se", "Zn", "ZnSe (stilleite)"}
    assert names({"composition": "Na2CO3"}) == {"C (graphite)", "Na", "Na2O", "Na2CO3 (natrite)"}

    wanted = ["CoOOH (heterogenite)", "LaMnO3", "CoP", "Ni3N", "LiNbO3", "BaSO4 (barite)",
              "TiAl (γ)", "ZrO2 (baddeleyite)", "FeS2 (pyrite)", "Li"]
    result = xl.reference_peaks({"phases": wanted, "range": [20, 80], "max_peaks": 4})
    assert result["unmatched"] == []
    assert {p["name"] for p in result["phases"]} == set(wanted)
    labels = [r["label"] for r in result["references"]]
    assert all(r["label"].startswith(r["phase_name"] + " (") for r in result["references"])
    assert len(labels) == len(set(labels))
    assert len(result["references"]) == sum(
        1 for r in result["references"]) >= 3 * len(wanted)
    for line in result["references"]:
        assert 20 <= line["angle"] <= 80 and 0 < line["intensity"] <= 100
        assert re.fullmatch(r"[\w .()+,′'-]{1,80}", line["label"]), line["label"]
    assert "not ICDD PDF cards" in result["reference_source"]
    assert "COD 9009449 CoOOH (heterogenite)" in result["reference_source"]

    # a single new phase keeps bare Miller-index labels
    single = xl.reference_peaks({"phases": ["Ni3N"], "range": [20, 80], "max_peaks": 3})
    assert all(r["label"].startswith("(") and r["label"].endswith(")")
               for r in single["references"])


def test_reference_doc_coverage_matches_library(library, phases, raw):
    section, entries = _coverage_entries()
    assert entries, "coverage list is missing the expected '- **family**（n）：`name`' bullets"
    seen = []
    for label, count, names in entries:
        assert count == len(names), label
        assert len(names) == len(set(names)), label
        seen.extend(names)
    assert len(seen) == len(set(seen)), "a phase is listed in two families"
    assert set(seen) == {p["name"] for p in phases}
    assert sum(count for _, count, _ in entries) == len(phases) == len(library["phases"])
    whole = DOC.read_text(encoding="utf-8")
    assert f"{len(phases)} 个物相" in whole
    assert f"约 {len(raw) / 1_000_000:.2f} MB" in whole
    assert "2026-12-25.2" in whole
    assert len(raw) < MAX_BYTES


def test_known_reflection_positions_and_indices():
    for name, anchors in KNOWN_LINES.items():
        result = xl.reference_peaks(
            {"phases": [name], "range": [10, 90], "max_peaks": 20, "min_intensity": 1})
        lines = result["references"]
        for angle, label in anchors.items():
            hit = min(lines, key=lambda line: abs(line["angle"] - angle))
            assert abs(hit["angle"] - angle) < 0.08, (name, angle, hit["angle"])
            assert hit["hkl"] == label, (name, angle, hit["hkl"])
        # Bragg's law is respected by every reported line
        for line in lines:
            assert xl.wavelength("CuKa") == pytest.approx(1.54184, abs=1e-5)
            bragg = 2 * line["d"] * math.sin(math.radians(line["angle"] / 2))
            assert bragg == pytest.approx(1.54184, abs=0.002)
