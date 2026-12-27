# SPDX-License-Identifier: MIT
"""Compact powder reference library and peak screening for native XRD work.

Phases store fractional sites and d-spacings for published crystal structures.
Diffraction lines are calculated for an explicit radiation; they are never
labelled as ICDD PDF cards and no commercial card number is inferred.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / "assets/xrd/phases.json"
# Angstrom; values follow pymatgen.analysis.diffraction.xrd.WAVELENGTHS
SOURCES = {
    "CuKa": 1.54184, "CuKa1": 1.54056, "CuKa2": 1.54439,
    "CoKa": 1.79026, "CoKa1": 1.78896, "CoKa2": 1.79285,
    "MoKa": 0.71073, "MoKa1": 0.70930, "MoKa2": 0.71359,
}
DEFAULT_RANGE = [5.0, 90.0]


def wavelength(value):
    if isinstance(value, str):
        key = unicodedata.normalize("NFKC", value).replace("α", "a").replace(" ", "")
        try:
            value = SOURCES[key] if key in SOURCES else float(key)
        except ValueError:
            value = None
    if type(value) not in (int, float) or not 0.05 <= value <= 5:
        raise ValueError("Specify radiation (CuKa/CuKa1/CuKa2/CoKa/MoKa or wavelength in Å)")
    return float(value)


def radiation(spec):
    name = spec.get("radiation", "CuKa")
    if isinstance(name, str) and name.endswith("-doublet"):
        base = name.removesuffix("-doublet")
        return [(wavelength(base + "1"), 1.0), (wavelength(base + "2"), 0.5)]
    return [(wavelength(name), 1.0)]


def _lines(structure, lam, limits):
    from pymatgen.analysis.diffraction.xrd import XRDCalculator

    low, high = limits
    if not 0 <= low < high < 180:
        raise ValueError("Expected an ordered 2θ interval in degrees")
    if structure.volume * (2 * math.sin(math.radians(high / 2)) / lam) ** 3 > 40000:
        raise ValueError("Large reciprocal search. Narrow the 2θ interval for this cell.")
    try:
        pattern = XRDCalculator(wavelength=lam).get_pattern(
            structure, two_theta_range=(low, high), scaled=False
        )
    except ValueError as exc:
        if "max() arg is an empty sequence" in str(exc):
            return []
        raise
    return [
        [round(float(d), 8), round(float(y), 5),
         [[list(map(int, h["hkl"])), int(h["multiplicity"])] for h in family]]
        for d, y, family in zip(pattern.d_hkls, pattern.y, pattern.hkls, strict=True)
    ]


def _citation(block):
    authors = block.get("_publ_author_name", [])
    if isinstance(authors, str):
        authors = [authors]
    title = block.get("_publ_section_title", "")
    if isinstance(title, list):
        title = " ".join(str(item) for item in title)
    journal = block.get("_journal_name_full")
    if isinstance(journal, list):
        journal = journal[0]
    return {
        "authors": [str(a).strip() for a in authors if str(a).strip()],
        "title": " ".join(str(title).split()),
        "journal": journal,
        "year": block.get("_journal_year"),
        "doi": block.get("_journal_paper_doi"),
    }


def from_cif(path, *, identifier=None, formula=None, aliases=(), source=None):
    """Read one CIF, validate its symmetry, and cache calculated Cu Kα1 lines."""
    from pymatgen.core import Composition
    from pymatgen.io.cif import CifParser
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    raw = Path(path).read_bytes()
    if len(raw) > 5_000_000:
        raise ValueError("Use a single small CIF")
    digest = hashlib.sha256(raw).hexdigest()
    parser = CifParser.from_str(raw.decode("utf-8-sig"))
    blocks = parser.as_dict()
    if len(blocks) != 1:
        raise ValueError("Select one CIF data block")
    block = next(iter(blocks.values()))
    (structure,) = parser.parse_structures(primitive=False, on_error="raise")
    sg = SpacegroupAnalyzer(structure, symprec=0.01)
    number = sg.get_space_group_number()
    given = block.get("_space_group_IT_number", block.get("_symmetry_Int_Tables_number"))
    if given and str(given).isdigit() and int(given) != number:
        raise ValueError(f"Space group disagrees with expanded sites: {given} vs {number}")
    if not structure.is_valid() or len(structure) > 512:
        raise ValueError("Check CIF positions or use a smaller cell")
    if formula:
        if not Composition(formula).fractional_composition.almost_equals(
            structure.composition.element_composition.fractional_composition,
            rtol=1e-4, atol=1e-5,
        ):
            raise ValueError("CIF stoichiometry differs from catalog")
    structure.remove_oxidation_states()
    return {
        "id": identifier or "local-" + digest[:12],
        "formula": formula or structure.composition.reduced_formula,
        "name": formula or structure.composition.reduced_formula,
        "aliases": list(aliases),
        "elements": sorted(e.symbol for e in structure.composition.elements),
        "source": source or {"type": "user CIF", "name": Path(path).name, "license": "local use only"},
        "citation": _citation(block),
        "sha256": digest,
        "space_group": number,
        "symbol": sg.get_space_group_symbol(),
        "system": sg.get_crystal_system(),
        "cell": [round(float(v), 8) for v in structure.lattice.parameters],
        "sites": [[site.species.as_dict(), [round(float(n), 10) for n in site.frac_coords]]
                  for site in structure],
        "ordered": structure.is_ordered,
        "kind": "simulation",
        "lines": _lines(structure, 1.54056, (0, 120)),
    }


def _structure(row):
    from pymatgen.core import Lattice, Structure

    return Structure(Lattice.from_parameters(*row["cell"]),
                     *[list(v) for v in zip(*row["sites"], strict=True)])


def _lp(angle):
    t = math.radians(angle / 2)
    return (1 + math.cos(2 * t) ** 2) / (math.sin(t) ** 2 * math.cos(t))


def _hkl_text(hkl):
    if any(abs(n) > 9 for n in hkl):
        body = " ".join(str(n) for n in hkl)
    else:
        body = "".join(str(n) for n in hkl)
    return f"({body})"


def reflections(row, spec):
    """Calculated lines of one phase at the requested radiation, 2θ range and weights."""
    low, high = spec.get("range", DEFAULT_RANGE)
    if not 0 <= low < high < 180:
        raise ValueError("Check 2θ range")
    windows=spec.get("coverage_windows")
    if windows is not None:
        from xrd_windows import checked_intervals
        windows=checked_intervals(windows)
    out = []
    for lam, ratio in radiation(spec):
        lines, reference = row["lines"], 1.54056
        if row["kind"] == "simulation" and (
            math.sin(math.radians(high / 2)) / lam
            > math.sin(math.pi / 3) / reference
        ):
            lines = _lines(_structure(row), lam, (low, high))
            reference = lam
        for d, weight, groups in lines:
            if lam >= 2 * d:
                continue
            angle = math.degrees(2 * math.asin(lam / (2 * d)))
            if not low <= angle <= high or (windows is not None and not any(a<=angle<=b for a,b in windows)):
                continue
            if row["kind"] == "simulation":
                weight *= _lp(angle) / _lp(math.degrees(2 * math.asin(reference / (2 * d))))
            labels = list(dict.fromkeys(_hkl_text(h) for h, _ in groups))
            out.append({
                "angle": round(angle, 6), "d": d, "intensity": weight * ratio,
                "hkl": labels, "multiplicity": [m for _, m in groups], "wavelength": lam,
            })
    peak = max((r["intensity"] for r in out), default=1) or 1
    for item in out:
        item["intensity"] = round(100 * item["intensity"] / peak, 4)
    return sorted(out, key=lambda r: r["angle"])


@lru_cache(maxsize=3)
def _load(path, mtime, size):
    library = json.loads(Path(path).read_bytes())
    if library.get("schema") != "spi-powder-1":
        raise ValueError("Unknown powder library")
    return library["phases"]


def load(path=LIBRARY):
    p = Path(path).resolve()
    st = p.stat()
    return _load(p, st.st_mtime_ns, st.st_size)


def _key(value):
    return unicodedata.normalize("NFKC", str(value)).strip().casefold()


def metadata(row):
    return {k: v for k, v in row.items() if k not in ("sites", "lines")}


def card_receipts(rows):
    """Stable identities + provenance for user-declared, calculated reference cards."""
    return [{"id":p["id"], "name":p["name"], "kind":p["kind"], "source":p["source"],
             "cif_sha256":p["sha256"]} for p in rows]


def select(spec, base=Path(".")):
    """Select catalog phases by identifier, name/alias, formula or element set."""
    phases = list(load())
    for path in spec.get("libraries", []):
        phases.extend(load(base / path))
    for path in spec.get("cifs", []):
        phases.append(from_cif(base / path))
    if len({p["id"] for p in phases}) != len(phases):
        raise ValueError("Repeated phase identifier")
    names = spec.get("phases", [])
    if isinstance(names, str):
        names = [names]
    matched, result = set(), []
    elements = set(re.findall(r"[A-Z][a-z]?", spec.get("composition", "")))
    wanted = {_key(n) for n in names}
    for p in sorted(phases, key=lambda item: item["id"]):
        keys = {_key(v) for v in (p["id"], p.get("name", ""), p["formula"], *p.get("aliases", []))}
        hits = {n for n in names if _key(n) in keys}
        if (names and not hits) or (not names and elements and not set(p["elements"]) <= elements):
            continue
        matched.update(_key(h) for h in hits)
        result.append(p)
    return result, sorted(wanted - matched)


def _phase_label(row):
    return row.get("name") or row["formula"]


def reference_peaks(spec, base=Path(".")):
    """Build label references for selected phases at the requested radiation."""
    if not spec.get("phases", []) and not spec.get("cifs", []):
        raise ValueError('List at least one phase, for example ["Ag", "Ti"]')
    if spec.get("phases", []):
        phases, unmatched = select(spec, base)
    else:
        phases, unmatched = [from_cif(base / path) for path in spec["cifs"]], []
    if not phases:
        raise ValueError(f"No library phase matches: {unmatched}")
    low, high = spec.get("range", DEFAULT_RANGE)
    if not 0 <= low < high < 180:
        raise ValueError("Check 2θ range")
    minimum = float(spec.get("min_intensity", 5.0))
    if not 0 <= minimum < 100:
        raise ValueError("min_intensity is a percentage below 100")
    limit = int(spec.get("max_peaks", 8))
    if not 1 <= limit <= 40:
        raise ValueError("max_peaks must be between 1 and 40")
    merge = float(spec.get("merge", 0.06))
    multiple = len(phases) > 1
    references, summaries = [], []
    for row in phases:
        lines = [r for r in reflections(row, spec) if r["intensity"] >= minimum]
        lines.sort(key=lambda r: r["intensity"], reverse=True)
        kept = []
        for line in sorted(lines[: max(limit * 3, limit)], key=lambda r: r["angle"]):
            if kept and line["angle"] - kept[-1]["angle"] < merge:
                if line["intensity"] > kept[-1]["intensity"]:
                    kept[-1] = line
                continue
            kept.append(line)
        kept = sorted(kept, key=lambda r: r["intensity"], reverse=True)[:limit]
        label_phase = _phase_label(row)
        for line in sorted(kept, key=lambda r: r["angle"]):
            text = (f"{label_phase} " if multiple else "") + line["hkl"][0]
            references.append({
                "label": text, "angle": line["angle"], "d": line["d"],
                "intensity": line["intensity"], "hkl": line["hkl"][0],
                "wavelength": line["wavelength"],
                "phase": row["id"], "phase_name": label_phase,
            })
        summaries.append({
            "id": row["id"], "name": label_phase, "formula": row["formula"],
            "space_group": row["symbol"], "source": row["source"],
        })
    def cite(item):
        src = item.get("source", {})
        if src.get("database") == "COD":
            return f"COD {item['id'].removeprefix('COD-')} {item['name']}"
        return f"{item['id']} {item['name']} ({src.get('name') or src.get('type') or 'local reference'})"

    provenance = "; ".join(cite(s) for s in summaries)
    rad = spec.get("radiation", "CuKa")
    if isinstance(rad, str) and rad.endswith("-doublet"):
        base = rad.removesuffix("-doublet")
        wl_text = f"{wavelength(base + '1')}/{wavelength(base + '2')} Å"
    else:
        wl_text = f"{wavelength(rad)} Å"
    return {
        "references": references,
        "phases": summaries,
        "unmatched": unmatched,
        "reference_source": (
            f"{provenance}; lines calculated from published crystal structures "
            f"at {rad} ({wl_text}), not ICDD PDF cards"
        ),
    }


def identify(peaks, spec=None, base=Path(".")):
    """Screen observed peak positions against candidate structures.

    Returns ranked candidates with matched and missing lines. This is a
    screening aid, not an identification certificate; absence of a phase in
    the ranking does not prove it is absent from the sample.
    """
    spec = dict(spec or {})
    if not isinstance(peaks, list) or not peaks:
        raise ValueError("Provide observed peaks as [{angle, intensity}, ...]")
    if spec.get("coverage_windows") is not None:
        if spec.get("shift",0)!=0:raise ValueError("Fit shifts only on a continuously assessed scan")
        spec["shift"]=0.0
    observed = []
    for item in peaks:
        angle = float(item["angle"])
        intensity = float(item.get("intensity", 1.0))
        if not 0 < angle < 180 or not math.isfinite(intensity) or intensity < 0:
            raise ValueError("Check observed peak angles and intensities")
        observed.append({"angle": angle, "intensity": intensity})
    peak = max(p["intensity"] for p in observed) or 1
    minimum = float(spec.get("min_intensity", 2.0))
    obs = [
        {"angle": p["angle"], "intensity": 100 * p["intensity"] / peak}
        for p in observed if 100 * p["intensity"] / peak >= minimum
    ]
    if not obs:
        raise ValueError("No observed peak reaches min_intensity")
    tolerance = float(spec.get("tolerance", 0.25))
    if not 0 < tolerance <= 5:
        raise ValueError("tolerance must be within (0, 5] degrees")
    shift_limit = float(spec.get("shift", 0.15))
    if not 0 <= shift_limit <= 1:
        raise ValueError("shift must be within [0, 1] degrees")
    if not any(k in spec for k in ("phases", "composition")):
        raise ValueError("Narrow candidates with sample composition or explicit phases")
    phases, unmatched = select(spec, base)
    if not phases:
        raise ValueError(f"No library phase matches: {unmatched}")
    span = spec.get("range") or [
        max(5.0, min(p["angle"] for p in obs) - 8),
        min(170.0, max(p["angle"] for p in obs) + 8),
    ]
    results = []
    for row in phases:
        refs = [
            r for r in reflections(row, {"radiation": spec.get("radiation", "CuKa"), "range": span, "coverage_windows":spec.get("coverage_windows")})
            if r["intensity"] >= 1.0
        ]
        if not refs:
            continue
        strong = [r for r in refs if r["intensity"] >= 5.0] or refs
        best = None
        for shift in _shift_candidates(obs, refs, tolerance, shift_limit):
            matched = []
            for p in obs:
                near = [
                    (abs(p["angle"] - shift - r["angle"]), r)
                    for r in refs
                    if abs(p["angle"] - shift - r["angle"]) <= tolerance
                ]
                if near:
                    _, r = min(near, key=lambda item: item[0])
                    dev = p["angle"] - shift - r["angle"]
                    matched.append((p, r, dev))
            if not matched:
                continue
            obs_cov = sum(p["intensity"] for p, _, _ in matched) / sum(p["intensity"] for p in obs)
            used_strong = [
                r for r in strong
                if any(abs(p["angle"] - shift - r["angle"]) <= tolerance for p in obs)
            ]
            ref_cov = (sum(r["intensity"] for r in used_strong) /
                       sum(r["intensity"] for r in strong)) if strong else 0.0
            agreement = sum(max(0.0, 1 - abs(dev) / tolerance) for _, _, dev in matched) / len(matched)
            score = 0.50 * obs_cov + 0.35 * ref_cov + 0.15 * agreement
            if best is None or score > best["score"]:
                best = {
                    "score": round(score, 4), "shift": round(shift, 4),
                    "matched": [
                        {"observed": round(p["angle"], 4), "hkl": r["hkl"][0],
                         "d": r["d"], "delta": round(dev, 4)}
                        for p, r, dev in matched
                    ],
                    "missing": [
                        {"angle": round(r["angle"], 4), "hkl": r["hkl"][0],
                         "intensity": round(r["intensity"], 2)}
                        for r in strong
                        if not any(abs(p["angle"] - shift - r["angle"]) <= tolerance for p in obs)
                    ][:12],
                    "unexplained": [
                        round(p["angle"], 4) for p in obs
                        if not any(abs(p["angle"] - shift - r["angle"]) <= tolerance for r in refs)
                    ],
                }
        if best:
            results.append({
                "id": row["id"], "name": _phase_label(row), "formula": row["formula"],
                "space_group": row["symbol"], **best,
            })
    results.sort(key=lambda c: (-c["score"], c["id"]))
    top = int(spec.get("top", 5))
    if not 1 <= top <= 20:
        raise ValueError("top must be between 1 and 20")
    return {
        "candidates": results[:top],
        "unmatched": unmatched,
        "observed_peaks": len(obs),
        "radiation": spec.get("radiation", "CuKa"),
        "reference_note": (
            "Calculated from published structures; not ICDD PDF cards. "
            "Candidate ranking only; confirm with composition, all observed peaks "
            "and, where relevant, amorphous or non-crystalline phases."
        ),
        "review_required": True,
    }


def _shift_candidates(observed, refs, tolerance, shift_limit):
    if not shift_limit:
        return [0.0]
    deltas = []
    for p in observed[:8]:
        near = [
            p["angle"] - r["angle"] for r in refs
            if abs(p["angle"] - r["angle"]) <= tolerance + shift_limit
        ]
        if near:
            deltas.append(min(near, key=abs))
    values = [0.0]
    if deltas:
        median = sorted(deltas)[len(deltas) // 2]
        values.append(max(-shift_limit, min(shift_limit, median)))
    return list(dict.fromkeys(round(v, 4) for v in values))


def import_library(inputs, output, previous=None):
    """Merge local CIFs or provenance-labelled d/I/hkl exports into a new snapshot."""
    records = list(load(previous)) if previous else []
    for path in inputs:
        path = Path(path)
        if path.suffix.lower() == ".cif":
            row = from_cif(path)
        else:
            raw = path.read_bytes()
            data = json.loads(raw.decode("utf-8-sig"))
            if (data["kind"] not in
                    {"licensed-card", "experimental-reference", "calculated-reference"}
                    or not data["source"].get("citation")):
                raise ValueError("Identify local reference type and citation")
            lines = []
            for item in data["reflections"]:
                d, intensity, h = float(item["d"]), float(item["intensity"]), item["hkl"]
                if (len(h) not in (3, 4) or any(type(n) is not int for n in h)
                        or not any(h) or not 0 < d < 1e4 or not 0 < intensity < 1e12):
                    raise ValueError("Check d, intensity and hkl")
                lines.append([d, intensity, [[h, None]]])
            if not lines:
                raise ValueError("No reference lines")
            row = {k: data[k] for k in ("id", "formula", "kind", "source")}
            row.update(
                aliases=data.get("aliases", []),
                elements=re.findall("[A-Z][a-z]?", row["formula"]),
                lines=lines, sha256=hashlib.sha256(raw).hexdigest(),
            )
        if any(old["sha256"] == row["sha256"] for old in records):
            continue
        if any(old["id"] == row["id"] for old in records):
            raise ValueError("Use a new revision ID")
        records.append(row)
    with Path(output).open("x", encoding="utf8") as stream:
        json.dump({"schema": "spi-powder-1", "phases": records}, stream,
                  ensure_ascii=False, allow_nan=False)
    return {"phases": len(records), "local_only": True}


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="List library phases or aliases")
    listing.add_argument("--search", default="")
    lines = sub.add_parser("lines", help="Reference lines and labels for phases")
    lines.add_argument("phases", nargs="*")
    lines.add_argument("--cif", action="append", default=[])
    lines.add_argument("--radiation", default="CuKa")
    lines.add_argument("--range", nargs=2, type=float, default=DEFAULT_RANGE)
    lines.add_argument("--min-intensity", type=float, default=5.0)
    lines.add_argument("--max-peaks", type=int, default=8)
    lines.add_argument("--output", type=Path)
    ident = sub.add_parser("identify", help="Screen observed peaks against candidate phases")
    ident.add_argument("peaks", type=Path, help="JSON list of {angle, intensity}")
    ident.add_argument("--phases", nargs="*")
    ident.add_argument("--composition")
    ident.add_argument("--radiation", default="CuKa")
    ident.add_argument("--tolerance", type=float, default=0.25)
    ident.add_argument("--shift", type=float, default=0.15)
    ident.add_argument("--top", type=int, default=5)
    args = parser.parse_args(argv)
    if args.command == "list":
        needle = _key(args.search)
        rows = [
            {k: p.get(k) for k in ("id", "name", "formula", "space_group", "aliases", "elements")}
            for p in load()
            if not needle
            or needle in _key(json.dumps([p["id"], p["name"], p["formula"], p.get("aliases")]))
        ]
        print(json.dumps({"count": len(rows), "phases": rows}, ensure_ascii=False, indent=2))
    elif args.command == "lines":
        if not args.phases and not args.cif:
            parser.error("lines needs phase names or --cif files")
        spec = {"phases": args.phases, "cifs": args.cif, "radiation": args.radiation,
                "range": args.range, "min_intensity": args.min_intensity,
                "max_peaks": args.max_peaks}
        result = reference_peaks(spec)
        if args.output:
            from spectral_inputs import new_output

            with new_output(args.output, *args.cif).open("x", encoding="utf8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "identify":
        spec = {"radiation": args.radiation, "tolerance": args.tolerance,
                "shift": args.shift, "top": args.top}
        if args.phases:
            spec["phases"] = args.phases
        if args.composition:
            spec["composition"] = args.composition
        peaks = json.loads(args.peaks.read_text(encoding="utf-8-sig"))
        if isinstance(peaks, dict):
            peaks = peaks.get("peaks", [])
        print(json.dumps(identify(peaks, spec), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
