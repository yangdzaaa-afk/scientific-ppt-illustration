# SPDX-License-Identifier: MIT
"""Build assets/xrd/phases.json from a local folder of COD CIF downloads.

The CIF files are not stored in the repository. Every record keeps its COD
identifier, source URL, CC0 license and SHA-256 so the asset can be rebuilt
from the same public crystal structures. Calculated diffraction lines are
labelled as simulations of published structures, never as ICDD PDF cards.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scientific-ppt-illustration" / "scripts"))

from xrd_library import from_cif  # noqa: E402

# Display names, formula spellings and aliases that a plain CIF does not carry.
# Only identity metadata lives here; structures and lines come from the CIF.
NOTES = {
    "1000043": ("CaF2 (fluorite)", None, ["fluorite", "萤石", "calcium fluoride"]),
    "1000054": ("Mg(OH)2 (brucite)", "Mg(OH)2", ["brucite", "氢氧化镁"]),
    "1008762": ("FeOOH (feroxyhyte)", "FeOOH", ["δ-FeOOH", "feroxyhyte"]),
    "1008766": ("FeOOH (goethite)", "FeOOH", ["α-FeOOH", "goethite", "针铁矿"]),
    "1011026": ("FeOOH (lepidocrocite)", "FeOOH", ["γ-FeOOH", "lepidocrocite", "纤铁矿"]),
    "1548811": ("Ni(OH)2 (theophrastite)", "Ni(OH)2", ["nickel hydroxide", "氢氧化镍"]),
    "9009112": ("Ni(OH)2 (theophrastite)", "Ni(OH)2", ["nickel hydroxide", "氢氧化镍"]),
    "9011314": ("Ni(OH)2 (theophrastite)", "Ni(OH)2", ["nickel hydroxide", "氢氧化镍"]),
    "1000062": ("SnO2 (cassiterite)", None, ["cassiterite", "锡石", "tin oxide"]),
    "1010486": ("Ag2O", None, ["silver oxide", "氧化银"]),
    "1011031": ("SiC (3C)", None, ["moissanite", "β-SiC", "silicon carbide", "碳化硅"]),
    "1011099": ("TiN", None, ["osbornite", "titanium nitride", "氮化钛"]),
    "1510113": ("CuAu (L10)", None, ["CuAu", "copper gold"]),
    "1514110": ("MnO2 (pyrolusite)", None, ["pyrolusite", "β-MnO2", "manganese dioxide", "二氧化锰"]),
    "1523590": ("NiPt (L10)", None, ["NiPt"]),
    "1524122": ("Cu3Sn", None, ["Cu3Sn", "ε-Cu3Sn", "copper tin"]),
    "1524232": ("CuNi", None, ["CuNi", "copper nickel"]),
    "1525331": ("CuPd (fcc)", None, ["CuPd"]),
    "1525472": ("CoPt (L10)", None, ["CoPt"]),
    "1531228": ("Pb", None, ["lead", "铅"]),
    "1533087": ("CoO", None, ["cobalt oxide", "氧化亚钴"]),
    "1534488": ("Sn (β)", None, ["β-Sn", "beta-Sn", "white tin", "tin", "锡"]),
    "1537576": ("Ni2P", None, ["nickel phosphide", "磷化镍"]),
    "1538064": ("SiO2 (α-quartz)", None, ["α-SiO2", "quartz", "quartz low", "二氧化硅", "石英"]),
    "1538153": ("IrO2", None, ["iridium dioxide", "氧化铱", "iridium oxide"]),
    "1538531": ("Co3O4", None, ["cobalt oxide", "四氧化三钴", "tricobalt tetraoxide"]),
    "1541745": ("Er2O3", None, ["erbium oxide", "氧化铒"]),
    "1559964": ("BaTiO3", None, ["barium titanate", "钛酸钡"]),
    "2100916": ("LiFePO4", None, ["olivine", "lithium iron phosphate", "磷酸铁锂"]),
    "2101211": ("Cu6Sn5 (monoclinic)", None, ["Cu6Sn5", "η′-Cu6Sn5"]),
    "2101212": ("Cu6Sn5 (hexagonal)", None, ["Cu6Sn5", "η-Cu6Sn5"]),
    "2101930": ("RuO2", None, ["ruthenium dioxide", "氧化钌", "ruthenium oxide"]),
    "2106382": ("WO3 (monoclinic)", None, ["tungsten trioxide", "氧化钨", "WO3"]),
    "2310889": ("Bi", None, ["bismuth", "铋"]),
    "2310945": ("MoSe2", None, ["molybdenum diselenide", "二硒化钼"]),
    "4002817": ("CuBi", None, ["CuBi"]),
    "5910053": ("Cu3Au (L12)", None, ["Cu3Au"]),
    "5910109": ("Cu3Pd (L12)", None, ["Cu3Pd"]),
    "7206075": ("TiO2 (anatase)", None, ["anatase", "锐钛矿"]),
    "9000095": ("CaCO3 (calcite)", None, ["calcite", "方解石", "calcium carbonate"]),
    "9000107": ("ZnS (sphalerite)", None, ["sphalerite", "闪锌矿", "zinc sulfide"]),
    "9000139": ("Fe2O3 (hematite)", None, ["hematite", "α-Fe2O3", "赤铁矿", "ferric oxide"]),
    "9000926": ("Fe3O4 (magnetite)", None, ["magnetite", "Fe3O4", "磁铁矿"]),
    "9003112": ("KCl", None, ["sylvite", "potassium chloride", "氯化钾"]),
    "9003308": ("NaCl", None, ["halite", "sodium chloride", "氯化钠"]),
    "9005767": ("MgAl2O4 (spinel)", None, ["spinel", "镁铝尖晶石"]),
    "9006588": ("Fe", None, ["iron", "α-Fe", "铁"]),
    "9006864": ("SrTiO3", None, ["tausonite", "strontium titanate", "钛酸锶"]),
    "9007432": ("TiO2 (rutile)", None, ["rutile", "金红石"]),
    "9007496": ("Al2O3 (corundum)", None, ["corundum", "α-Al2O3", "alumina", "氧化铝", "刚玉"]),
    "9007497": ("Cu2O", None, ["cuprite", "cuprous oxide", "氧化亚铜"]),
    "9008747": ("TiC", None, ["titanium carbide", "碳化钛"]),
    "9008813": ("CuPd (B2)", None, ["CuPd", "skaergaardite"]),
    "9008814": ("ZnCu (β-brass)", None, ["ZnCu", "CuZn"]),
    "9008877": ("ZnO", None, ["zincite", "zinc oxide", "氧化锌"]),
    "9008962": ("AgO", None, ["silver oxide", "氧化银"]),
    "9009008": ("CeO2", None, ["cerianite", "ceria", "cerium oxide", "二氧化铈"]),
    "9009087": ("TiO2 (brookite)", None, ["brookite", "板钛矿"]),
    "9009144": ("MoS2", None, ["molybdenite", "二硫化钼"]),
    "9009669": ("MoO3", None, ["molybdite", "molybdenum trioxide", "三氧化钼"]),
    "9010017": ("FeNi (L10)", None, ["tetrataenite", "FeNi"]),
    "9011068": ("Mn (α)", None, ["manganese", "α-Mn", "锰"]),
    "9011577": ("C (graphite)", None, ["graphite", "carbon", "石墨", "碳"]),
    "9012546": ("Bi2O3", None, ["bismite", "bismuth oxide", "氧化铋"]),
    "9013941": ("FeNi3 (L12)", None, ["awaruite", "FeNi3"]),
    "9015887": ("CuO", None, ["tenorite", "cupric oxide", "氧化铜"]),
    "1008767": ("FeOOH (goethite)", "FeOOH", ["goethite"]),
    "1008768": ("FeOOH (goethite)", "FeOOH", ["goethite"]),
    "1010093": ("NiO", None, ["nickel oxide", "氧化镍"]),
    "1011101": ("TiN", None, ["titanium nitride"]),
    "1538610": ("NiPt (L10)", None, ["NiPt"]),
    "1548818": ("RuO2", None, ["ruthenium dioxide"]),
    "2104737": ("Si", None, ["silicon", "硅"]),
    "4001308": ("Mo", None, ["molybdenum", "钼"]),
    "4001309": ("MgO", None, ["periclase", "magnesium oxide", "氧化镁"]),
    "4001362": ("V", None, ["vanadium", "钒"]),
    "4329325": ("NiO", None, ["nickel oxide"]),
    "5000216": ("Cu", None, ["copper", "铜"]),
    "5000220": ("Cr", None, ["chromium", "铬"]),
    "9008459": ("Ag", None, ["silver", "银"]),
    "9008463": ("Au", None, ["gold", "金"]),
    "9008470": ("Ir", None, ["iridium", "铱"]),
    "9008476": ("Ni", None, ["nickel", "镍"]),
    "9008478": ("Pd", None, ["palladium", "钯"]),
    "9008480": ("Pt", None, ["platinum", "铂", "platinum fcc"]),
    "9008482": ("Rh", None, ["rhodium", "铑"]),
    "9008492": ("Co", None, ["cobalt", "钴"]),
    "9008506": ("Mg", None, ["magnesium", "镁"]),
    "9008517": ("Ti", None, ["titanium", "钛"]),
    "9008522": ("Zn", None, ["zinc", "锌"]),
    "9008546": ("Nb", None, ["niobium", "铌"]),
    "9008558": ("W", None, ["tungsten", "钨"]),
    "9008565": ("Si", None, ["silicon", "硅"]),
    "9017842": ("Ru", None, ["ruthenium", "钌"]),
    "9017843": ("Os", None, ["osmium", "锇"]),
    "9008543": ("Mo", None, ["molybdenum"]),
    "7212245": ("SrTiO3", None, ["strontium titanate"]),
    "9013529": ("Fe3O4 (magnetite)", None, ["magnetite"]),
}
ELEMENTS = {
    "Cu", "Ag", "Au", "Pt", "Pd", "Rh", "Ru", "Ir", "Os", "Ni", "Co", "Fe", "Zn",
    "Sn", "Bi", "Pb", "Ti", "Al", "Mg", "Mn", "Cr", "Mo", "W", "V", "Nb", "Ta",
}


def build(cif_dir: Path, output: Path) -> dict:
    records, seen = {}, {}
    for path in sorted(cif_dir.glob("*.cif")):
        cod = path.stem
        try:
            name, formula, aliases = NOTES.get(cod, (None, None, []))
            row = from_cif(path, identifier=f"COD-{cod}", formula=formula)
        except Exception as exc:  # keep building; report skipped CIFs
            print(f"skip {path.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        key = (row["formula"], row["space_group"])
        if key in seen:
            continue
        seen[key] = cod
        row["name"] = name or row["formula"]
        keys = [row["formula"], row["name"], *aliases]
        row["aliases"] = sorted({a for a in keys if a and a != row["name"]} | set(row["aliases"]))
        row["source"] = {
            "type": "calculated from published crystal structure",
            "database": "COD",
            "number": cod,
            "license": "CC0-1.0",
            "url": f"https://www.crystallography.net/cod/{cod}.cif",
        }
        row["kind"] = "simulation"
        records[row["id"]] = row
    if len(records) < 50:
        raise SystemExit(f"Only {len(records)} phases built; check the CIF folder")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf8") as stream:
        json.dump({"schema": "spi-powder-1", "version": "2026-12-25.1",
                   "checked": "2026-12-25", "phases": list(records.values())},
                  stream, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return {"phases": len(records), "bytes": output.stat().st_size}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cif_dir", type=Path)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "scientific-ppt-illustration" / "assets" / "xrd" / "phases.json")
    args = parser.parse_args()
    print(json.dumps(build(args.cif_dir, args.output), ensure_ascii=False))
