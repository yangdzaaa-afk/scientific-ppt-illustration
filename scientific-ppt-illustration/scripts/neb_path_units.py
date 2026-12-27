# SPDX-License-Identifier: MIT
"""Resolve explicit units on selected NEB columns; never infer them from signal magnitude."""
import re
import unicodedata

_LENGTH = {"Å": 1., "nm": 10.}          # Å per named length unit
_ENERGY = {"eV": 1., "meV": .001}       # eV per named energy unit
_BARE = r"(?<![A-Za-z0-9])(?:[A-Za-zµμÅ]+(?:/(?:mol|atom|cell|Å|nm))?)$"
# Recognize common *unsupported* bare units so they cannot fall back to a
# header-less declaration (Ha, for example, is not an abbreviation for eV).
_KNOWN = {"Å", "nm", "eV", "meV", "keV", "MeV", "Ha", "Ry", "Bohr", "bohr", "pm", "cm", "mm",
          "m", "μm", "µm", "V", "mV", "fs", "ps", "s", "N", "eV/Å", "eV/nm", "eV/atom", "eV/cell",
          "kJ/mol", "kcal/mol", "J"}
_INDEX = re.compile(r"^(?:(?:neb|path)\s+)?(?:image|replica)\s*$|"
                    r"\b(?:image|replica)[ _-]+(?:index|no\.?|number|id)\b|图像(?:序号|编号)", re.I)
_NORMALIZED = re.compile(r"(?:normali[sz]ed|fractional)\s+(?:reaction\s+)?coordinate|归一化(?:反应)?坐标", re.I)


def _canonical(v):
    if v.casefold() in {"angstrom", "angstroms", "ångström", "ångströms"}:
        return "Å"
    if v.casefold() in {"dimensionless", "unitless", "1", "-"}:
        return "dimensionless"
    return v


def _heading(label, axis):
    """Bare arbitrary names remain author declarations; explicit physical tags must agree."""
    if not isinstance(label, str) or not label.strip():
        raise ValueError("Supply a nonempty NEB column or axis label")
    label = unicodedata.normalize("NFC", label).strip()
    tokens = []
    # Final parenthesized/bracketed tags and recognized bare suffixes.
    # Energy(sigma->0) describes the energy definition rather than a unit.
    remainder = label
    while m := re.search(r"(?:\(([^()]*)\)|\[([^\[\]]*)\])\s*$", remainder):
        v = (m[1] if m[1] is not None else m[2]).strip()
        if not (axis == "energy" and re.fullmatch(r"sigma\s*[-=]>\s*0", v, re.I)):
            tokens.append(_canonical(v))
        remainder = remainder[:m.start()].rstrip()
    if re.search(r"[()\[\]]", remainder):
        raise ValueError(f"Unverified NEB unit or qualification in {label!r}")
    if re.search(r"\bper\s+(?:atom|cell|mol|mole|particle)\b", remainder, re.I):
        raise ValueError("Per-atom/cell/mole quantities cannot silently share an eV reference")
    # Preserve case: MeV is not meV. Slash units, unlike arbitrary column
    # names, are an explicit physical declaration even when unsupported.
    slash = re.search(r"\s+/\s*(\S+)\s*$", remainder)
    if slash:
        tokens.append(_canonical(slash[1]))
    bare = re.search(_BARE, remainder)
    if bare:
        v = _canonical(bare[0])
        if v not in _KNOWN and v.casefold() in {k.casefold() for k in _KNOWN}:
            raise ValueError(f"Ambiguous unit capitalization in {label!r}")
        if v in _KNOWN or v in _LENGTH or v == "dimensionless":
            tokens.append(v)
    units = set(tokens)
    domain = set(_ENERGY) if axis == "energy" else set(_LENGTH) | {"dimensionless"}
    if len(units) > 1 or units - domain:
        raise ValueError(f"Ambiguous or unsupported NEB {axis} unit in {label!r}")
    unit = next(iter(units), None)
    words = remainder.replace("_", " ")
    noise = re.search(r"\b(?:force|residual|uncertainty|error|stderr|std|sd|sem|standard deviation)\b", words, re.I)
    if noise or (axis == "energy" and (_INDEX.search(words) or
            re.search(r"\b(?:distance|length|coordinate)\b|路径长度|坐标", words, re.I))) or (
            axis == "coordinate" and re.search(r"\benergy\b|能量", words, re.I)):
        raise ValueError(f"Selected NEB {axis} label identifies a different quantity: {label}")
    if axis == "coordinate" and (_INDEX.search(words) or _NORMALIZED.search(words)):
        if unit in _LENGTH:
            raise ValueError("An image index or normalized coordinate is not a distance")
        unit = "image_index" if _INDEX.search(words) else "dimensionless"
    return unit


def bind(coordinate, energy, axes):
    if not isinstance(axes, (list, tuple)) or len(axes) != 2:
        raise ValueError("Specify two NEB axis titles")
    x, e = _heading(coordinate, "coordinate"), _heading(energy, "energy")
    view_x, view_e = _heading(axes[0], "coordinate"), _heading(axes[1], "energy")
    length_word = r"\b(?:distance|length)\b|距离|长度"
    if ((x in {"image_index", "dimensionless"} and re.search(length_word, axes[0], re.I)) or
            (view_x in {"image_index", "dimensionless"} and re.search(length_word, coordinate, re.I)) or
            (x and view_x and x != view_x and not (x in _LENGTH and view_x in _LENGTH))):
        raise ValueError("A saved image index, normalized coordinate and physical distance are not interchangeable")
    target = view_x or x
    return {"coordinate_column": coordinate, "energy_column": energy,
            "coordinate_unit": x, "plot_coordinate_unit": target,
            "coordinate_to_plot": _LENGTH[x] / _LENGTH[target] if x in _LENGTH and target in _LENGTH else 1.,
            "energy_unit": e or "eV", "energy_basis": "source_label" if e else "declared_energy_eV",
            "energy_to_eV": _ENERGY[e or "eV"], "plot_energy_unit": view_e or "eV",
            "eV_to_plot": 1. / _ENERGY[view_e or "eV"]}


def selected_columns(reader, coordinate, energy):
    """Resolve both exact selectors once; an unrelated QC/text channel is not a numeric observation."""
    header = next(reader, [])
    if coordinate == energy or any(not isinstance(k, str) or not k.strip() or header.count(k) != 1
                                   for k in (coordinate, energy)):
        raise ValueError("Select distinct, unique NEB coordinate and energy columns")
    x, y = (header.index(k) for k in (coordinate, energy))
    result = []
    for row in reader:
        if len(row) != len(header):
            raise ValueError("Expected a rectangular NEB CSV")
        result.append((row[x], row[y]))
    if len(result) < 3:
        raise ValueError("Specify initial, intermediate and final NEB images")
    return result, [x + 1, y + 1]
