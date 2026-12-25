# SPDX-License-Identifier: MIT
"""Span-based material names. Composition describes spelling, not structure or activity."""

import re
from formula_identity_text import chemical_text
from bisect import bisect_left
from functools import lru_cache
from html import unescape

from scientific_entities import canonicalize
from structure_data import _ELEMENTS

_DASH = str.maketrans({c: "-" for c in "−‐‑‒–—﹣"})
_NAMES = {
    "titanium dioxide": "TiO2", "titania": "TiO2", "二氧化钛": "TiO2",
    "copper(i) oxide": "Cu2O", "cuprous oxide": "Cu2O", "氧化亚铜": "Cu2O",
    "copper(ii) oxide": "CuO", "cupric oxide": "CuO", "氧化铜": "CuO",
    "copper": "Cu", "silver": "Ag", "platinum": "Pt", "gold": "Au", "titanium": "Ti",
    "palladium": "Pd", "nickel": "Ni", "iron": "Fe", "cobalt": "Co", "tin": "Sn",
    "zinc": "Zn", "铜": "Cu", "银": "Ag", "钛": "Ti", "铂": "Pt", "金箔": "Au foil",
    "铜箔": "Cu foil", "银箔": "Ag foil", "钛网": "Ti mesh", "钛箔": "Ti foil",
    "铜银": "Cu&Ag", "镍泡沫": "NF", "泡沫镍": "NF", "nickel foam": "NF",
    "carbon dioxide": "CO2", "二氧化碳": "CO2", "硝酸根": "NO3-", "nitrate": "NO3-",
    "氢气": "H2", "hydrogen": "H2",
}
_START, _END = r"(?<![a-zA-Z0-9_])", r"(?![a-zA-Z0-9_])"
_WORDS = re.compile("|".join(
    (_START + re.escape(k) + _END if k.isascii() else re.escape(k))
    for k in sorted(_NAMES, key=len, reverse=True)
), re.IGNORECASE)
_NUMBER = r"\d+(?:\.\d+)?"
_LOADING = rf"{_NUMBER}\s*(?:(?i:wt|at|mol)\.?\s*)?%"
_RATIO = rf"{_NUMBER}(?::{_NUMBER})+"
_TEMP = rf"{_NUMBER}\s*(?:°\s*C|K)"
_UNIT = rf"(?:{_LOADING}|{_RATIO}|{_TEMP}|{_NUMBER}\s*(?:mM|M))"
_FORMULA = r"(?:[A-Z][a-z]?(?:\d+(?:\.\d+)?)?){1,24}"
_PART = rf"(?:{_FORMULA}|\((?:{_FORMULA})\)\d*)"
_BODY = rf"{_FORMULA}(?:\({_FORMULA}\)\d*)?(?:[/&@-](?:{_PART}|[xδ]|(?i:doped carbon)|\d+[A-Z]?(?![\d:°]|\s*°))){{0,10}}"
# Keep hydrates and explicit oxidation-state/ionic charges with the material:
# flattening these can silently bind two chemically different samples together.
_BODY = rf"{_BODY}(?:\(0\))?(?:·(?:{_NUMBER})?{_FORMULA})*"
_CHARGE = r"(?:\^\d*[+-]|[+-](?![a-zA-Z0-9]))?"
_SUFFIX = r"(?i:single atoms?|nanoparticles?|nanorods?|nanosheets?|NPs?|SAs?|foil|mesh|foam|powder|film|wire|support|substrate)"
_STATE = r"(?i:annealed|pristine|as-prepared|reduced|oxidized|amorphous|anatase|rutile|brookite|control)"
_CANDIDATE = re.compile(
    r"(?<![a-zA-Z0-9_&/@·^])"
    + rf"(?:(?P<prefix>{_UNIT}|{_STATE}|[αβγδ])-?\s*)?"
    + rf"(?P<core>\*?{_BODY}{_CHARGE}\*?)"
    + rf"(?: (?P<suffix>{_SUFFIX}))?"
    + r"(?:\s?(?P<facet>\([0-9−-]{3,6}\)))?"
    + rf"(?P<detail>(?:[ -]?(?:\((?:{_UNIT}|#?[A-Z]{{1,8}}-?\d+)\)|{_UNIT}|#\d+)){{0,2}})"
    + r"(?![a-zA-Z0-9_&/@·^])"
)
_SAMPLE = re.compile(r"(?:Sample|Catalyst|Trace|样品|催化剂)\s+[A-Z0-9][A-Za-z0-9-]*" + _END)
_ACRONYMS = {"LDH", "NF", "CNT", "CNTs", "GO", "MOF", "MXene", "NC", "GDL"}
_ELEMENT = re.compile(r"[A-Z][a-z]?")
_EXCLUDE = {"SI", "UV", "IR", "NOE", "XPS", "XRD", "XANES", "EXAFS", "NMR", "HPLC", "ICP", "CV", "LSV", "BET", "SE", "SEM", "TEM", "HER", "OER", "ORR", "PDF", "FE"}
_AMBIGUOUS = {"As", "He", "In", "At", "No", "Be", "Am", "I", "A", "B", "C", "S", "F", "N", "P", "O", "K", "H", "V", "W", "Y", "U"}
_BLANK = re.compile(r"\s+")


def normalize(value):
    """Only collapse typographic variants. Keep case, ratios, stoichiometry and separators."""
    value = unescape(value)
    value = chemical_text(value).translate(_DASH)
    value = _BLANK.sub(" ", value).strip()
    value = _WORDS.sub(lambda m: _NAMES.get(m.group().casefold(), m.group()), value)
    value = re.sub(r"(?<=[A-Za-z0-9])\s*([&/@:])\s*(?=[A-Za-z0-9])", r"\1", value)
    value = re.sub(r"(?<=[A-Za-z0-9])\s*-\s*(?=[A-Zxδ])", "-", value)
    value = re.sub(r"(?<=[A-Za-z0-9]) LDH\b", "-LDH", value)
    return value


def _part_symbols(part):
    if part in _ACRONYMS or part in {"x", "δ", "doped carbon"}:
        return ()
    # e.g. Pd(IV) is one palladium site, not a compound of Pd, I and V.
    oxidation = re.fullmatch(r"([A-Z][a-z]?)\((?:0|I{1,3}|IV|VI{0,3}|IX|X)\)", part)
    if oxidation:
        part = oxidation[1]
    atoms = _ELEMENT.findall(part)
    return tuple(atoms) if all(s in _ELEMENTS for s in atoms) else None


def _detail(value):
    return re.sub(r"\s+|\.(?=%)", "", value)


def _record(m, standalone):
    core = m["core"]
    if core in _EXCLUDE or (not standalone and core in _AMBIGUOUS and m.group() == core):
        return None
    if re.fullmatch(r"[A-Z][a-z]?\d+[+-]", core):
        # Baseline-only Cu2+ may denote either a charge or an atom count.
        # Explicitly supplied sample aliases can still resolve it.
        return None
    core_body = re.sub(r"\^\d*[+-]$", "", core.strip("*")).rstrip("+-")
    parts = re.split(r"[/&@-]", core_body)
    symbols = [_part_symbols(p) for p in parts]
    if any(s is None for s in symbols) or (not any(symbols) and core not in _ACRONYMS):
        return None
    if (len(parts) == 1 and len(core) > 2 and core.isupper() and core.isalpha()
            and not standalone and not m["prefix"] and core not in {"KOH", "HCN"}):
        return None
    prefix = m["prefix"] or ""
    suffix = (m["suffix"] or "").lower()
    detail = m["detail"]
    identity = core
    if prefix:
        identity = (_detail(prefix) if prefix[0].isdigit() else prefix.lower()) + " " + identity
    if suffix:
        suffix = {"sa": "SA", "sas": "SA", "single atom": "SA", "single atoms": "SA",
                  "np": "NPs", "nps": "NPs", "nanoparticle": "NPs", "nanoparticles": "NPs"}.get(suffix, suffix)
        identity += " " + suffix
    if m["facet"]:
        identity += m["facet"]
    if detail:
        identity += " " + _detail(detail).lstrip("-")
    if not any((prefix, suffix, m["facet"], detail)):
        identity = canonicalize(identity)
    roles = []
    if m["facet"]:
        roles.append("facet")
    if "*" in core:
        roles.append("adsorbate")
    if "doped" in core:
        roles.append("doped_material")
    if core.endswith(("-x", "-δ")):
        roles.append("defect")
    if suffix == "SA":
        roles.append("single_atom")
    if suffix == "NPs":
        roles.append("nanoparticle")
    if suffix in {"foil", "mesh", "foam", "substrate", "support"}:
        roles.append("substrate")
    if prefix.lower() in {"anatase", "rutile", "brookite", "amorphous"}:
        roles.append("phase")
    if prefix.lower() == "control":
        roles.append("control")
    if re.fullmatch(r"\d+(?:\.\d+)?\s*m?M", prefix):
        roles.append("solution")
    if prefix or detail:
        roles.append("condition")
    roles.append("sample" if identity != canonicalize(core) or len(parts) > 1 else
                 "element" if core in _ELEMENTS else "compound")
    return {
        "id": identity,
        "roles": roles,
        "elements": list(dict.fromkeys(a for s in symbols for a in s)),
        "parts": parts,
        "separators": re.findall(r"[/&@-]", core_body),
    }


@lru_cache(maxsize=32)
def _alias_pattern(keys):
    return re.compile(r"(?<![a-zA-Z0-9_&/@·^-])(?:"
                      + "|".join(re.escape(k) for k in sorted(keys, key=len, reverse=True))
                      + r")(?![a-zA-Z0-9_&/@·^-])")


def mentions(text, aliases=None):
    """Return maximal nonoverlapping identities and their typed, unassigned constituents."""
    source = normalize(text)
    spans = []
    for m in _CANDIDATE.finditer(source):
        if re.fullmatch(r"S\d+[a-z]?", m.group()) and re.search(
            r"(?:fig(?:ure)?s?\.?|tables?|schemes?|eq(?:uation)?s?\.?|图|表|式)\s*$",
            source[max(0, m.start()-15):m.start()], re.I
        ):
            continue
        record = _record(m, m.span() == (0, len(source)))
        if record:
            context = source[max(0,m.start()-28):m.start()].casefold()
            for pattern, role in (
                (r"(?:substrate|反应底物)\s*[:=]?\s*$", "reactant"),
                (r"(?:products?|产物)\s*[:=]?\s*$", "product"),
                (r"(?:electrolyte|电解液)\s*[:=]?\s*$", "electrolyte"),
                (r"(?:ligand|配体)\s*[:=]?\s*$", "ligand"),
                (r"(?:dopant|掺杂元素)\s*[:=]?\s*$", "dopant"),
                (r"(?:control|对照样品)\s*[:=]?\s*$", "control"),
                (r"(?:support|载体)\s*[:=]?\s*$", "support"),
                (r"(?:active (?:component|phase)|活性组分)\s*[:=]?\s*$", "active_component"),
                (r"(?:phase|物相)\s*[:=]?\s*$", "phase"),
                (r"(?:substrate foil|基底)\s*[:=]?\s*$", "substrate"),
            ):
                if re.search(pattern, context) and role not in record["roles"]:
                    record["roles"].insert(0,role)
            spans.append((m.start(), m.end(), 1, record))
    starts = [lo for lo, *_ in spans]
    for m in _SAMPLE.finditer(source):
        index = bisect_left(starts, m.start())
        if index < len(starts) and starts[index] < m.end():
            continue
        spans.append((m.start(), m.end(), 1, {"id": m.group(), "roles": ["sample"]}))
    if aliases:
        for m in _alias_pattern(tuple(aliases)).finditer(source):
            spans.append((m.start(), m.end(), 0, {"id": aliases[m.group()], "roles": ["alias"]}))
    # A declared alias wins at equal length. Never split a longer material to
    # obtain an otherwise convenient match against a short element name.
    end = 0
    for lo, hi, _, record in sorted(spans, key=lambda s: (s[0], -s[1], s[2])):
        if lo < end:
            continue
        end = hi
        yield {**record, "text": source[lo:hi], "span": [lo, hi]}


def unresolved_charge(text, aliases=None):
    """An explicitly ambiguous flattened ion blocks an otherwise convenient binding."""
    source = normalize(text)
    return any(re.fullmatch(r"[A-Z][a-z]?\d+[+-]", m["core"])
               and m["core"] not in (aliases or {}) for m in _CANDIDATE.finditer(source))


def alias_index(records):
    if not isinstance(records, dict):
        raise TypeError("sample_aliases must map identities to lists of names")
    index = {}
    for name, aliases in records.items():
        if not isinstance(name, str) or not isinstance(aliases, (list, tuple)):
            raise TypeError("Use a sample name and a list of aliases")
        for alias in (name, *aliases):
            if not isinstance(alias, str) or not alias.strip():
                raise ValueError("Use nonempty sample aliases")
            key = normalize(alias)
            if not key or index.setdefault(key, name) != name:
                raise ValueError(f"Alias collision on {alias}")
    return index
