# SPDX-License-Identifier: MIT
"""Plan semantic, accessible visual encodings for publication figures.

The planner consumes explicit scientific entities and meanings supplied by the
caller. It never infers a scientific conclusion from a color name. Colors are
chosen deterministically, existing mappings are preserved, and marker/line
redundancy is returned alongside color so the figure remains readable in gray
or under common color-vision simulations.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from functools import lru_cache
from pathlib import Path

from scientific_entities import aliases_for, canonicalize, extend_registry


_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_MACHADO = {
    "normal": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "gray": ((0.2126, 0.7152, 0.0722),) * 3,
    "protan": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deutan": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritan": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}

# Small project-owned starting palettes. They are explicit seed colors, not a
# claim that a palette is universally optimal or a redistribution of a library.
_PALETTES = {
    "categorical": (
        "#0072B2", "#D55E00", "#009E73", "#CC79A7",
        "#E69F00", "#56B4E9", "#F0E442", "#332288",
        "#732352", "#8C5412", "#6C7961", "#009299",
        "#B74563", "#7259AE", "#355F34", "#495463",
        "#FDB0A3", "#73DBBD", "#BACBFF", "#C7EA8B",
        "#F59EDF", "#DDB67E", "#C8C8C8", "#7F96BE",
    ),
    "sequential": (
        "#F7FBFF", "#DEEBF7", "#C6DBEF", "#9ECAE1",
        "#6BAED6", "#4292C6", "#2171B5", "#084594",
    ),
    "diverging": (
        "#3B4CC0", "#688AEB", "#A7C7F4", "#F7F7F7",
        "#F2A7A0", "#D84A4A", "#B40426",
    ),
    "cyclic": (
        "#3B4CC0", "#2A9D8F", "#F4A261", "#E76F51",
        "#9B5DE5", "#3B4CC0",
    ),
}
_ROLE_FAMILIES = {
    "catalyst": "categorical",
    "sample": "categorical",
    "element": "categorical",
    "substrate": "categorical",
    "branch": "categorical",
    "time": "sequential",
    "temperature": "sequential",
    "potential": "sequential",
    "concentration": "sequential",
    "intensity": "sequential",
    "charge": "diverging",
    "difference": "diverging",
    "residual": "diverging",
    "shap": "diverging",
    "phase": "categorical",
    "angle": "cyclic",
}
_MARKERS = ("circle", "square", "triangle", "diamond", "plus", "cross", "hexagon", "star")
# Primaries never use "dash": it is reserved for caller-declared controls so a
# control can never be confused with a main sample even in pure grayscale.
_PRIMARY_LINES = ("solid", "dot", "dashdot")
_LINES = ("solid", "dash", "dot", "dashdot")
_CONTROL_LINE = "dash"
# OKLCH chroma ceiling for a muted control color. The seed palette has only a
# few low-chroma colors, so controls draw from them before the full pool.
_CONTROL_CHROMA = 0.11
_MODES = tuple(_MACHADO)
_SCHEMA = "scientific-ppt-semantic-palette-v1"
_ORIGIN_MARKERS = {"circle": "circle", "square": "square", "triangle": "triangle"}
_ORIGIN_LINES = {"solid": 1, "dash": 2, "dot": 3, "dashdot": 4}


def _rgb(value, label="color"):
    if not isinstance(value, str) or not _HEX.fullmatch(value):
        raise ValueError(f"{label} must be a six-digit #RRGGBB color")
    return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))


def _hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(value))):02X}" for value in rgb)


def _linear_channel(value):
    value /= 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _srgb_channel(value):
    value = max(0.0, min(1.0, value))
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def relative_luminance(color):
    """Return WCAG relative luminance for an sRGB color."""
    red, green, blue = (_linear_channel(value) for value in _rgb(color))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first, second):
    """Return the WCAG contrast ratio between two sRGB colors."""
    a, b = relative_luminance(first), relative_luminance(second)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _xyz(color):
    red, green, blue = (_linear_channel(value) for value in _rgb(color))
    return (
        red * 0.4124564 + green * 0.3575761 + blue * 0.1804375,
        red * 0.2126729 + green * 0.7151522 + blue * 0.0721750,
        red * 0.0193339 + green * 0.1191920 + blue * 0.9503041,
    )


def _lab(color):
    values = [value / reference for value, reference in zip(_xyz(color), (0.95047, 1.0, 1.08883))]
    delta = 6 / 29

    def transform(value):
        return value ** (1 / 3) if value > delta ** 3 else value / (3 * delta ** 2) + 4 / 29

    fx, fy, fz = (transform(value) for value in values)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def ciede2000_lab(first, second):
    """Calculate CIEDE2000 for two CIE Lab D65 triples."""
    if len(first) != 3 or len(second) != 3:
        raise ValueError("Lab colors must contain L, a and b")
    l1, a1, b1 = (float(value) for value in first)
    l2, a2, b2 = (float(value) for value in second)
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    mean_c = (c1 + c2) / 2
    g = 0.5 * (1 - math.sqrt(mean_c ** 7 / (mean_c ** 7 + 25 ** 7)))
    ap1, ap2 = (1 + g) * a1, (1 + g) * a2
    cp1, cp2 = math.hypot(ap1, b1), math.hypot(ap2, b2)

    def hue(a, b):
        if a == 0 and b == 0:
            return 0.0
        value = math.degrees(math.atan2(b, a)) % 360
        return value

    hp1, hp2 = hue(ap1, b1), hue(ap2, b2)
    dl, dc = l2 - l1, cp2 - cp1
    dh = hp2 - hp1
    if cp1 * cp2 == 0:
        dh = 0.0
    elif dh > 180:
        dh -= 360
    elif dh < -180:
        dh += 360
    dh_term = 2 * math.sqrt(cp1 * cp2) * math.sin(math.radians(dh / 2))
    mean_l, mean_cp = (l1 + l2) / 2, (cp1 + cp2) / 2
    if cp1 * cp2 == 0:
        mean_hp = hp1 + hp2
    elif abs(hp1 - hp2) <= 180:
        mean_hp = (hp1 + hp2) / 2
    elif hp1 + hp2 < 360:
        mean_hp = (hp1 + hp2 + 360) / 2
    else:
        mean_hp = (hp1 + hp2 - 360) / 2
    t = (
        1 - 0.17 * math.cos(math.radians(mean_hp - 30))
        + 0.24 * math.cos(math.radians(2 * mean_hp))
        + 0.32 * math.cos(math.radians(3 * mean_hp + 6))
        - 0.20 * math.cos(math.radians(4 * mean_hp - 63))
    )
    sl = 1 + 0.015 * (mean_l - 50) ** 2 / math.sqrt(20 + (mean_l - 50) ** 2)
    sc = 1 + 0.045 * mean_cp
    sh = 1 + 0.015 * mean_cp * t
    rt = -2 * math.sqrt(mean_cp ** 7 / (mean_cp ** 7 + 25 ** 7)) * math.sin(math.radians(60 * math.exp(-((mean_hp - 275) / 25) ** 2)))
    return math.sqrt(
        (dl / sl) ** 2
        + (dc / sc) ** 2
        + (dh_term / sh) ** 2
        + rt * (dc / sc) * (dh_term / sh)
    )


def ciede2000(first, second):
    """Calculate CIEDE2000 for two sRGB colors using the CIE Lab transform."""
    return ciede2000_lab(_lab(first), _lab(second))


def oklab(color):
    """Return the OKLab triple for an sRGB color."""
    red, green, blue = (_linear_channel(value) for value in _rgb(color))
    l = 0.4122214708 * red + 0.5363325363 * green + 0.0514459929 * blue
    m = 0.2119034982 * red + 0.6806995451 * green + 0.1073969566 * blue
    s = 0.0883024619 * red + 0.2817188376 * green + 0.6299787005 * blue
    l, m, s = (math.copysign(abs(value) ** (1 / 3), value) for value in (l, m, s))
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def oklch(color):
    """Return the OKLCH triple for an sRGB color."""
    lightness, a_value, b_value = oklab(color)
    return lightness, math.hypot(a_value, b_value), math.degrees(math.atan2(b_value, a_value)) % 360


def simulate_color(color, mode):
    """Apply a Machado-style severity-1 screen for a named vision mode."""
    if mode not in _MACHADO:
        raise ValueError(f"Unknown color-vision mode {mode!r}")
    linear = [_linear_channel(value) for value in _rgb(color)]
    matrix = _MACHADO[mode]
    output = [sum(row[index] * linear[index] for index in range(3)) for row in matrix]
    return _hex([255 * _srgb_channel(value) for value in output])


def _palette_family(spec):
    requested = spec.get("palette", spec.get("mode", "categorical"))
    if requested not in _PALETTES:
        raise ValueError(f"Unknown palette family {requested!r}")
    return requested


@lru_cache(maxsize=2048)
def _screen_distance(candidate, other):
    return min(ciede2000(simulate_color(candidate, mode), simulate_color(other, mode))
               for mode in _MODES)


def _candidate_score(candidate, used, background):
    if contrast_ratio(candidate, background) < 3:
        return -math.inf
    if not used:
        return contrast_ratio(candidate, background)
    return min(_screen_distance(candidate, other) for other in used) + 0.2 * contrast_ratio(candidate, background)


def _validate_entities(entities):
    if not isinstance(entities, list) or not entities:
        raise ValueError("entities must be a nonempty list")
    registry = extend_registry({
        item.get("id"): item.get("aliases", [])
        for item in entities
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    })
    seen = set()
    prepared = []
    for index, entity in enumerate(entities, 1):
        if not isinstance(entity, dict) or not isinstance(entity.get("id"), str) or not entity["id"].strip():
            raise ValueError(f"entities[{index}] needs a nonempty id")
        if entity.keys() - {"id", "role", "meaning", "scale_type", "domain", "unit", "center", "polarity", "confidence", "source", "color_policy", "aliases", "order", "value"}:
            raise ValueError(f"Unknown fields on entities[{index}]")
        identity = canonicalize(entity["id"], registry)
        if identity in seen:
            raise ValueError(f"Duplicate entity id {identity!r}")
        seen.add(identity)
        role = entity.get("role", "sample")
        if not isinstance(role, str) or not role.strip():
            raise ValueError(f"{identity}.role must be text")
        meaning = entity.get("meaning")
        if meaning is not None and (not isinstance(meaning, str) or not meaning.strip()):
            raise ValueError(f"{identity}.meaning must be text")
        scale_type = entity.get("scale_type", "categorical")
        if scale_type not in {"categorical", "sequential", "diverging", "cyclic"}:
            raise ValueError(f"{identity}.scale_type is unsupported")
        domain = entity.get("domain")
        if domain is not None:
            if not isinstance(domain, list) or len(domain) != 2 or any(type(value) not in (int, float) or not math.isfinite(value) for value in domain) or domain[0] >= domain[1]:
                raise ValueError(f"{identity}.domain must be an increasing finite pair")
            domain = [float(value) for value in domain]
        unit = entity.get("unit")
        if unit is not None and (not isinstance(unit, str) or not unit.strip()):
            raise ValueError(f"{identity}.unit must be text")
        center = entity.get("center")
        if center is not None and (type(center) not in (int, float) or not math.isfinite(center)):
            raise ValueError(f"{identity}.center must be finite")
        polarity = entity.get("polarity")
        if polarity is not None and polarity not in {"negative", "neutral", "positive"}:
            raise ValueError(f"{identity}.polarity must be negative, neutral or positive")
        confidence = entity.get("confidence", "proposal")
        if confidence not in {"proposal", "confirmed", "inherited"}:
            raise ValueError(f"{identity}.confidence must be proposal, confirmed or inherited")
        source = entity.get("source", "caller")
        if not isinstance(source, str) or not source.strip():
            raise ValueError(f"{identity}.source must be text")
        color_policy = entity.get("color_policy", "preserve")
        if color_policy not in {"preserve", "propose", "locked"}:
            raise ValueError(f"{identity}.color_policy is unsupported")
        aliases = entity.get("aliases", [])
        if not isinstance(aliases, list) or any(not isinstance(alias, str) or not alias.strip() for alias in aliases):
            raise ValueError(f"{identity}.aliases must be a list of nonempty text")
        order = entity.get("order", entity.get("value"))
        if order is not None and (type(order) not in (int, float) or not math.isfinite(order)):
            raise ValueError(f"{identity}.order must be finite")
        if entity.get("value") is not None and domain is not None and not domain[0] <= float(entity["value"]) <= domain[1]:
            raise ValueError(f"{identity}.value must lie inside domain")
        prepared.append({
            "id": identity,
            "role": role.strip().casefold(),
            "meaning": meaning.strip() if meaning else None,
            "scale_type": scale_type,
            "domain": domain,
            "unit": unit.strip() if unit else None,
            "center": float(center) if center is not None else None,
            "polarity": polarity,
            "confidence": confidence,
            "source": source.strip(),
            "color_policy": color_policy,
            "aliases": list(dict.fromkeys([*aliases_for(identity, registry), *aliases])),
            "order": float(order) if order is not None else None,
            "value": float(entity["value"]) if entity.get("value") is not None else None,
        })
    return prepared


def _entity_registry(entities):
    return extend_registry({item["id"]: item.get("aliases", []) for item in entities})


def _visual_encoding(entity, index, family):
    """Return one joint color/marker/line encoding for a categorical entity.

    ``index`` counts entities inside the same hierarchy level, so the first
    control starts at the circle marker again.  For the first 24 primaries the
    (marker, line_style) pair is unique; controls always use a dashed line.
    """
    control = entity["role"] == "control"
    continuous = entity["scale_type"] in {"sequential", "diverging", "cyclic"} or family in {"sequential", "diverging", "cyclic"}
    if continuous:
        marker, line_style, redundancy = "none", "solid", "color_scale"
    else:
        marker = _MARKERS[index % len(_MARKERS)]
        if control:
            line_style = _CONTROL_LINE
        else:
            line_style = _PRIMARY_LINES[(index + 2 * (index // len(_MARKERS))) % len(_PRIMARY_LINES)]
        redundancy = "color_plus_marker_and_line"
    return {
        "marker": marker,
        "line_style": line_style,
        "redundancy": redundancy,
        "hierarchy": "control" if control else "primary",
        "semantic_role": entity["role"],
        "scale_type": entity["scale_type"],
    }


def _pair_objective(values):
    """Worst-mode minimum pair distance, then the summed separation."""
    distances = [
        _screen_distance(first, second)
        for position, first in enumerate(values)
        for second in values[position + 1:]
    ]
    if not distances:
        return (math.inf, 0.0)
    return (round(min(distances), 9), round(sum(distances), 6))


def _categorical_pool(entity, taken, background, family):
    """Allowed seed colors for one entity, excluding colors already in use."""
    preferred = _ROLE_FAMILIES.get(entity["role"], family)
    base = list(_PALETTES[preferred]) if preferred in _PALETTES else list(_PALETTES[family])
    pool = [value for value in base if value not in taken and contrast_ratio(value, background) >= 3]
    if entity["role"] == "control":
        muted = [value for value in pool if oklch(value)[1] <= _CONTROL_CHROMA]
        if muted:
            pool = muted
    return pool


def _assign_categorical(entities, colors, used, background, warnings):
    """Assign categorical colors by maximin screening, then swap-refine.

    Greedy maximin is deterministic but can lock a poor early choice.  A
    deterministic coordinate ascent from every allowed first color (author
    colors and reserved colors are never touched) recovers the worst-mode
    CIEDE2000 separation, including grayscale and simulated color-vision
    deficiency.
    """
    free = [entity for entity in entities if entity["id"] not in colors]
    if not free:
        return
    # Controls choose first from the muted pool so primaries cannot consume it.
    free.sort(key=lambda item: (item["role"] != "control", item["id"]))
    order = [entity["id"] for entity in free]
    by_id = {entity["id"]: entity for entity in free}
    fixed = list(colors.values())

    def greedy(first=None):
        chosen, taken = {}, list(used)
        for position, entity in enumerate(free):
            pool = _categorical_pool(entity, taken, background, "categorical")
            if not pool:
                pool = [value for value in _PALETTES["categorical"] if value not in taken]
            if not pool:
                pool = list(_PALETTES["categorical"])
            if position == 0 and first is not None and first in pool:
                selected = first
            else:
                selected = max(pool, key=lambda value: _candidate_score(value, taken, background))
            chosen[entity["id"]] = selected
            taken.append(selected)
        return chosen

    def score(chosen):
        return _pair_objective([*fixed, *(chosen[key] for key in order)])

    def ascend(chosen):
        best = score(chosen)
        if len(order) < 2:
            return chosen, best
        limit = max(4, len(order) * len(_PALETTES["categorical"]))
        for _ in range(limit):
            improved = False
            for key in order:
                taken_others = [*used, *(value for name, value in chosen.items() if name != key)]
                for candidate in _categorical_pool(by_id[key], taken_others, background, "categorical"):
                    if candidate == chosen[key]:
                        continue
                    trial = dict(chosen)
                    trial[key] = candidate
                    value = score(trial)
                    if value > best:
                        chosen, best, improved = trial, value, True
            if not improved:
                break
        return chosen, best

    starts = [None, *_categorical_pool(free[0], used, background, "categorical")]
    best_chosen, best_value = None, None
    for first in starts:
        chosen, value = ascend(greedy(first))
        if best_chosen is None or value > best_value:
            best_chosen, best_value = chosen, value
    selected_values = list(best_chosen.values())
    for key, value in best_chosen.items():
        if contrast_ratio(value, background) < 3:
            warnings.append(f"{key} has no candidate meeting the background contrast screen")
    if len(set(selected_values)) != len(selected_values):
        warnings.append("palette exhausted; some entities share a color")
    colors.update(best_chosen)
    used.extend(selected_values)


def evaluate_palette(colors, background="#FFFFFF"):
    """Return pairwise and color-vision screening metrics for a color mapping."""
    if not isinstance(colors, dict) or not colors:
        raise ValueError("colors must be a nonempty mapping")
    _rgb(background, "background")
    values = {key: value.upper() for key, value in colors.items()}
    for key, value in values.items():
        _rgb(value, key)
    pairs = []
    keys = list(values)
    for index, first in enumerate(keys):
        for second in keys[index + 1:]:
            distances = {mode: round(ciede2000(simulate_color(values[first], mode), simulate_color(values[second], mode)), 3) for mode in _MODES}
            first_ok, second_ok = oklab(values[first]), oklab(values[second])
            ok_distance = math.sqrt(sum((a - b) ** 2 for a, b in zip(first_ok, second_ok)))
            pairs.append({"pair": [first, second], "ciede2000": distances, "oklab_distance": round(ok_distance, 5), "minimum": min(distances.values())})
    thresholds = {
        "minimum_background_contrast": 3,
        "minimum_pair_ciede2000": 12,
        "minimum_cvd_pair_ciede2000": 8,
        "minimum_grayscale_pair_ciede2000": 8,
    }
    contrasts = {key: round(contrast_ratio(value, background), 3) for key, value in values.items()}
    mode_minimums = {
        mode: round(min((item["ciede2000"][mode] for item in pairs), default=0), 3)
        for mode in _MODES
    }
    if len(values) < 2:
        screen = {"background_contrast": all(value >= thresholds["minimum_background_contrast"] for value in contrasts.values()),
                  "normal": True, "cvd": True, "grayscale": True}
    else:
        screen = {
            "background_contrast": all(value >= thresholds["minimum_background_contrast"] for value in contrasts.values()),
            "normal": mode_minimums["normal"] >= thresholds["minimum_pair_ciede2000"],
            "cvd": min(mode_minimums["protan"], mode_minimums["deutan"]) >= thresholds["minimum_cvd_pair_ciede2000"],
            "grayscale": mode_minimums["gray"] >= thresholds["minimum_grayscale_pair_ciede2000"],
        }
    return {
        "background_contrast": contrasts,
        "relative_luminance": {key: round(relative_luminance(value), 4) for key, value in values.items()},
        "minimum_pair_ciede2000": round(min((item["minimum"] for item in pairs), default=0), 3),
        "mode_minimums": mode_minimums,
        "screen": screen,
        "pairs": pairs,
        "modes": list(_MODES),
        "screening_thresholds": thresholds,
    }


def load_palette(source):
    """Load and validate a semantic palette result for downstream consumers.

    ``source`` may be a result mapping or a JSON path.  This intentionally
    accepts the result produced by :func:`plan_semantic_palette` instead of a
    loose color dictionary so downstream files keep the entity provenance and
    can reject incompatible mappings before changing a figure.
    """
    if isinstance(source, (str, Path)):
        path = Path(source).resolve(strict=True)
        try:
            result = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid semantic palette JSON: {path}") from exc
    elif isinstance(source, dict):
        result = source
    else:
        raise ValueError("semantic palette must be a mapping or JSON path")
    if not isinstance(result, dict):
        raise ValueError("semantic palette JSON must contain an object")
    if result.get("schema") != _SCHEMA:
        raise ValueError(f"Unsupported semantic palette schema {result.get('schema')!r}")
    colors = result.get("colors")
    if not isinstance(colors, dict) or not colors:
        raise ValueError("semantic palette needs a nonempty colors mapping")
    raw_entities = result.get("entities", [])
    if raw_entities and not isinstance(raw_entities, list):
        raise ValueError("semantic palette entities must be a list")
    registry = extend_registry({
        item.get("id"): item.get("aliases", [])
        for item in raw_entities
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }) if raw_entities else None
    normalized = {}
    for identity, color in colors.items():
        if not isinstance(identity, str) or not identity.strip():
            raise ValueError("semantic palette entity IDs must be nonempty text")
        value = str(color).upper()
        _rgb(value, identity)
        identity = canonicalize(identity, registry)
        if identity in normalized and normalized[identity] != value:
            raise ValueError(f"Conflicting colors for aliases of {identity}")
        normalized[identity] = value
    entities = raw_entities
    if entities:
        entity_ids = set()
        normalized_entities = []
        for item in entities:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                raise ValueError("semantic palette entities need string IDs")
            copy = dict(item)
            copy["id"] = canonicalize(copy["id"], registry)
            copy["aliases"] = list(dict.fromkeys([*aliases_for(copy["id"], registry), *copy.get("aliases", [])]))
            if copy["id"] in entity_ids:
                raise ValueError(f"Duplicate semantic palette entity {copy['id']}")
            entity_ids.add(copy["id"])
            normalized_entities.append(copy)
        entities = normalized_entities
        if entity_ids != set(normalized):
            raise ValueError("semantic palette entities and colors must have the same IDs")
    return dict(result, colors=normalized, entities=entities)


def palette_colors(source):
    """Return a normalized entity-to-hex mapping from a semantic palette."""
    return dict(load_palette(source)["colors"])


def merge_palette_colors(existing, source, *, locked=None):
    """Merge semantic colors with explicit colors and reject conflicts.

    Explicit mappings are retained when they match.  A different color for
    the same scientific entity is rejected because silently choosing one would
    break cross-figure identity.
    """
    if existing is None:
        existing = {}
    if not isinstance(existing, dict):
        raise ValueError("series_colors must be a mapping")
    palette = load_palette(source)
    semantic = palette["colors"]
    locked_ids = {
        item["id"] for item in palette.get("entities", [])
        if item.get("color_policy") == "locked"
    }
    if locked:
        locked_ids.update(canonicalize(str(key)) for key in locked)
    merged = {str(key): str(value).upper() for key, value in semantic.items()}
    for identity, color in existing.items():
        if not isinstance(identity, str) or not identity.strip():
            raise ValueError("series color identities must be nonempty text")
        value = str(color).upper()
        _rgb(value, identity)
        key = canonicalize(identity.strip())
        if key in merged and merged[key] != value:
            if key in locked_ids:
                raise ValueError(f"Locked semantic palette color cannot change for {key}")
            raise ValueError(
                f"Conflicting semantic palette color for {key}: {merged[key]} vs {value}"
            )
        merged[key] = value
    return merged


def apply_palette_to_config(config, source):
    """Attach a validated semantic palette to an Origin-style request.

    The full palette metadata remains available for audit and future document
    consumers.  Existing explicit ``series_colors`` must agree with it.
    """
    if not isinstance(config, dict):
        raise ValueError("Origin configuration must be a mapping")
    result = load_palette(source)
    config["series_colors"] = merge_palette_colors(config.get("series_colors"), result)
    config["semantic_palette"] = {
        "schema": result["schema"],
        "colors": result["colors"],
        "encodings": result.get("encodings", {}),
        "entities": result.get("entities", []),
        "metrics": result.get("metrics", {}),
        "provenance": result.get("provenance", {}),
    }
    return config


def origin_series_styles(source):
    """Translate supported redundant encodings to Origin series styles.

    The semantic planner intentionally has a larger marker vocabulary than
    Origin's portable native API. Unsupported marker names are omitted while
    a compatible line style is retained, so the caller still gets a valid
    request and can choose a richer style explicitly.
    """
    result = load_palette(source)
    styles = {}
    for identity, encoding in result.get("encodings", {}).items():
        if not isinstance(encoding, dict):
            continue
        style = {}
        marker = _ORIGIN_MARKERS.get(encoding.get("marker"))
        line_style = _ORIGIN_LINES.get(encoding.get("line_style"))
        if marker:
            style["marker"] = marker
        if line_style:
            style["line_style"] = line_style
        if style:
            styles[identity] = style
    return styles


def plan_semantic_palette(spec):
    """Plan colors and redundant encodings from explicit entity semantics."""
    if not isinstance(spec, dict):
        raise ValueError("palette request must be an object")
    if spec.keys() - {"background", "palette", "mode", "entities", "existing", "existing_encodings", "seed", "reserved"}:
        raise ValueError("Unknown palette request field")
    background = spec.get("background", "#FFFFFF").upper()
    _rgb(background, "background")
    entities = _validate_entities(spec.get("entities"))
    registry = _entity_registry(entities)
    family = _palette_family(spec)
    if family != "categorical":
        for entity in entities:
            if entity["scale_type"] == "categorical" and _ROLE_FAMILIES.get(entity["role"]) == family:
                entity["scale_type"] = family
        incompatible = [entity["id"] for entity in entities if entity["scale_type"] != family]
        if incompatible:
            raise ValueError(f"{family} palette requires matching scale_type for {incompatible}")
        if family == "sequential" and len(entities) > 1 and any(entity["order"] is None for entity in entities):
            raise ValueError("Sequential entities need an explicit order or value")
        if family == "diverging" and any(entity["polarity"] is None for entity in entities):
            raise ValueError("Diverging entities need explicit negative, neutral or positive polarity")
    existing = spec.get("existing", {})
    default_encodings = {}
    if isinstance(existing, (str, Path)):
        existing = load_palette(existing)
    if not isinstance(existing, dict):
        raise ValueError("existing must be a color mapping or a saved palette")
    if existing.get("schema") == _SCHEMA and isinstance(existing.get("colors"), dict):
        # A prior round may be extended directly instead of re-keying colors.
        previous = load_palette(existing)
        default_encodings = dict(previous.get("encodings", {}))
        existing = dict(previous["colors"])
    existing = {canonicalize(str(key), registry): str(value).upper() for key, value in existing.items()}
    existing_encodings = spec.get("existing_encodings", default_encodings)
    if not isinstance(existing_encodings, dict):
        raise ValueError("existing_encodings must be a mapping")
    existing_encodings = {canonicalize(str(key), registry): value for key, value in existing_encodings.items()}
    unknown_encodings = set(existing_encodings) - {entity["id"] for entity in entities}
    if unknown_encodings:
        raise ValueError(f"existing_encodings contains unknown entities: {sorted(unknown_encodings)}")
    unknown = set(existing) - {entity["id"] for entity in entities}
    if unknown:
        raise ValueError(f"existing contains unknown entities: {sorted(unknown)}")
    for key, value in existing.items():
        _rgb(value, key)
    reserved = spec.get("reserved", [])
    if not isinstance(reserved, list) or any(not isinstance(value, str) or not _HEX.fullmatch(value) for value in reserved):
        raise ValueError("reserved must be a list of #RRGGBB colors")
    reserved = list(dict.fromkeys(value.upper() for value in reserved))
    locked = [entity["id"] for entity in entities if entity["color_policy"] == "locked"]
    missing_locked = [identity for identity in locked if identity not in existing]
    if missing_locked:
        raise ValueError(f"Locked entities require an existing color: {missing_locked}")
    candidates = list(_PALETTES[family])
    if family == "diverging":
        polarity_order = {"negative": 0, "neutral": 1, "positive": 2}
        entities = sorted(entities, key=lambda item: (polarity_order[item["polarity"]], item["id"]))
    elif family == "sequential":
        entities = sorted(entities, key=lambda item: (item["order"], item["id"]))
    else:
        # Main samples precede controls; the id tie-break keeps reordering stable.
        entities = sorted(entities, key=lambda item: (item["role"] == "control", item["id"]))
    colors = dict(existing)
    used = list(dict.fromkeys([*colors.values(), *reserved]))
    warnings = []
    continuous_scales = {}
    if family == "categorical":
        _assign_categorical(entities, colors, used, background, warnings)
    else:
        for position, entity in enumerate(entities):
            identity = entity["id"]
            if identity in colors:
                continue
            pool = list(_PALETTES[family])
            pool = [value for value in pool if value not in used]
            if (entity.get("domain") is not None and entity.get("value") is not None
                    and family in {"sequential", "diverging", "cyclic"}):
                from scalar_fields import interpolate_color
                domain = tuple(entity["domain"])
                center = entity.get("center") if family == "diverging" else None
                selected = "#" + interpolate_color(entity["value"], domain, _PALETTES[family],
                                                    space="oklab", center=center)
                continuous_scales[identity] = {
                    "domain": list(domain), "center": center, "value": entity["value"],
                    "interpolation_space": "oklab", "stops": list(_PALETTES[family]),
                }
            else:
                # Preserve the scientific ordering of a scale. Maximin selection is
                # appropriate for categories, but it silently scrambles low/high
                # and negative/neutral/positive positions on ordered scales.
                base = list(_PALETTES[family])
                target = round(position * (len(base) - 1) / max(1, len(entities) - 1))
                selected = next((base[index] for index in sorted(range(len(base)), key=lambda index: abs(index - target)) if base[index] not in used), None)
            if selected is None:
                warnings.append(f"palette exhausted for {identity}")
                selected = candidates[len(colors) % len(candidates)]
            if not math.isfinite(_candidate_score(selected, used, background)):
                warnings.append(f"{identity} has no candidate meeting the background contrast screen")
            colors[identity] = selected
            used.append(selected)
    metrics = evaluate_palette(colors, background)
    thresholds = metrics["screening_thresholds"]
    for item in metrics["pairs"]:
        if item["ciede2000"]["normal"] < thresholds["minimum_pair_ciede2000"]:
            warnings.append(f"pair {item['pair']} needs marker or line redundancy")
    if len(colors) > 1:
        if metrics["mode_minimums"]["gray"] < thresholds["minimum_grayscale_pair_ciede2000"]:
            warnings.append(
                f"grayscale print separation {metrics['mode_minimums']['gray']} below screen "
                f"{thresholds['minimum_grayscale_pair_ciede2000']}; rely on marker and line style"
            )
        for mode in ("protan", "deutan", "tritan"):
            if metrics["mode_minimums"][mode] < thresholds["minimum_cvd_pair_ciede2000"]:
                warnings.append(
                    f"{mode} separation {metrics['mode_minimums'][mode]} below screen "
                    f"{thresholds['minimum_cvd_pair_ciede2000']}; rely on marker and line style"
                )
    hierarchy = {
        "primary": [entity["id"] for entity in entities if entity["role"] != "control"],
        "control": [entity["id"] for entity in entities if entity["role"] == "control"],
    }
    positions = {"primary": 0, "control": 0}
    encodings = {}
    for entity in entities:
        level = "control" if entity["role"] == "control" else "primary"
        index = positions[level]
        positions[level] += 1
        encodings[entity["id"]] = existing_encodings.get(
            entity["id"], _visual_encoding(entity, index, family)
        )
    return {
        "schema": _SCHEMA,
        "background": background,
        "palette_family": family,
        "colors": colors,
        "encodings": encodings,
        "entities": entities,
        "hierarchy": hierarchy,
        "reserved_colors": sorted(reserved),
        "metrics": metrics,
        "warnings": list(dict.fromkeys(warnings)),
        "locked_entities": locked,
        "continuous_scales": continuous_scales,
        "provenance": {
            "algorithm": "deterministic maximin CIEDE2000 screening with explicit Machado simulations",
            "refinement": "deterministic pairwise-swap ascent on worst-mode separation" if family == "categorical" else "ordered scale positions",
            "semantic_inference": "none; roles and polarity are caller-provided",
            "palette_source": "project-owned seed palettes",
            "ordering": "explicit entity order for sequential; explicit polarity for diverging; primary samples before controls for categorical",
            "control_encoding": "muted low-chroma color with dashed line; primaries never use dash",
        },
    }


def sample_identity(name, *, strict=True):
    """Resolve one full sample identity with the shared material parser.

    ``Cu&Ag–TiO2/Ti`` stays the full sample identity instead of collapsing to
    the element fragments ``Cu``, ``Ag``, ``Ti`` or ``O``.  Names the parser
    does not recognise (for example an internal batch label) fall back to the
    parser's typographic normalization, never to an element guess.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Sample names must be nonempty text")
    from material_identity import mentions, normalize

    found = list(mentions(name))
    normalized = normalize(name)
    if len(found) == 1 and found[0]["span"] == [0, len(normalized)]:
        return found[0]["id"], list(found[0]["roles"])
    if not found or not strict:
        return normalized, []
    raise ValueError(f"Supply one complete sample identity, not a sentence: {name!r}")


def plan_sample_palette(spec):
    """Plan a paper-level palette keyed by full sample identities.

    ``samples`` lists the sample names as they appear in the manuscript or a
    figure.  ``controls`` lists the subset the caller declares as controls;
    they receive a muted low-chroma color and a dashed line while main samples
    keep the full palette and never use a dashed line.  ``existing`` may be an
    author color mapping or the saved result of an earlier round; colors of
    samples that were dropped in this round stay reserved so a later round can
    restore them unchanged.
    """
    fields = {"samples", "controls", "existing", "background", "palette", "aliases"}
    if not isinstance(spec, dict) or spec.keys() - fields or "samples" not in spec:
        raise ValueError("Supply samples and optional controls, existing, background or aliases")
    if spec.get("palette", "categorical") != "categorical":
        raise ValueError("Sample palettes are categorical; use plan_semantic_palette for ordered scales")
    samples, controls = spec["samples"], spec.get("controls", [])
    for label, values in (("samples", samples), ("controls", controls)):
        if not isinstance(values, list) or any(not isinstance(name, str) or not name.strip() for name in values):
            raise ValueError(f"{label} must list nonempty sample names")
    if not samples:
        raise ValueError("samples must list at least one sample")
    spelled = {}
    for name in samples:
        identity, _ = sample_identity(name)
        if identity in spelled:
            raise ValueError(f"{name!r} and {spelled[identity]!r} resolve to the same sample identity {identity}")
        spelled[identity] = name
    control_ids = []
    for name in controls:
        identity, _ = sample_identity(name)
        if identity not in spelled:
            raise ValueError(f"control {name!r} must also be listed in samples")
        if identity not in control_ids:
            control_ids.append(identity)
    aliases = spec.get("aliases", {})
    if not isinstance(aliases, dict):
        raise ValueError("aliases must map a sample identity to a list of names")
    alias_map = {}
    for key, values in aliases.items():
        identity, _ = sample_identity(key, strict=False)
        if identity not in spelled:
            raise ValueError(f"aliases contains unknown sample: {key!r}")
        if not isinstance(values, list) or any(not isinstance(alias, str) or not alias.strip() for alias in values):
            raise ValueError("Sample aliases must be a list of nonempty names")
        alias_map[identity] = list(values)

    existing = spec.get("existing", {})
    encodings, retired, reserved = {}, {}, []
    if isinstance(existing, (str, Path)):
        existing = load_palette(existing)
    if not isinstance(existing, dict):
        raise ValueError("existing must be a color mapping or a saved palette")
    if existing.get("schema") == _SCHEMA:
        previous = load_palette(existing)
        encodings = dict(previous.get("encodings", {}))
        existing = {}
        for key, value in previous.get("retired_colors", {}).items():
            identity, _ = sample_identity(key, strict=False)
            retired[identity] = value
        for key, value in previous["colors"].items():
            identity, _ = sample_identity(key, strict=False)
            if identity in spelled:
                existing[identity] = value
            else:
                retired.setdefault(identity, value)
        for identity in list(retired):
            if identity in spelled:
                existing[identity] = retired.pop(identity)
        reserved = [value for value in previous.get("reserved_colors", [])
                    if value not in {*retired.values(), *existing.values()}]
    else:
        mapped = {}
        for key, value in existing.items():
            identity, _ = sample_identity(key, strict=False)
            if identity not in spelled:
                raise ValueError(f"existing contains unknown sample: {key!r}")
            mapped[identity] = value
        existing = mapped
    reserved.extend(retired.values())

    entities = []
    for name in samples:
        identity, hints = sample_identity(name)
        entity = {"id": identity, "role": "control" if identity in control_ids else "sample",
                  "source": "material_identity", "meaning": name}
        if identity in alias_map:
            entity["aliases"] = alias_map[identity]
        entities.append(entity)
    request = {"background": spec.get("background", "#FFFFFF"), "palette": "categorical", "entities": entities}
    if existing:
        request["existing"] = existing
    if encodings:
        request["existing_encodings"] = {key: value for key, value in encodings.items() if key in spelled}
    if reserved:
        request["reserved"] = list(dict.fromkeys(reserved))
    result = plan_semantic_palette(request)
    result["sample_identities"] = {spelled[identity]: identity for identity in spelled}
    result["sample_evidence"] = {
        sample_identity(name)[0]: {"spelling": name, "parser_roles": sample_identity(name)[1]}
        for name in samples
    }
    if retired:
        result["retired_colors"] = retired
    result["provenance"] = dict(result["provenance"], identity="material_identity full sample identity; element fragments are not used as keys")
    return result


def export_palette(result, directory, *, formats=("json", "csv", "css"),
                   publication_style="compact", publication_column="double", output=None):
    """Export selected formats, importing rendering backends only when requested."""
    from palette_assets import export

    return export(result, directory, formats, publication_style, publication_column, output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--export-dir", type=Path)
    parser.add_argument("--formats", nargs="+", help="json csv css ase pal png pdf pptx style or all")
    parser.add_argument("--publication-style", default="compact")
    parser.add_argument("--publication-column", choices=("single", "double"), default="double")
    args = parser.parse_args(argv)
    if args.formats and args.export_dir is None:
        parser.error("--formats requires --export-dir")
    request = json.loads(args.request.read_text(encoding="utf-8-sig"))
    if isinstance(request, dict) and isinstance(request.get("existing"), str):
        candidate = (args.request.parent / request["existing"]).resolve()
        if candidate.is_file():
            request = dict(request, existing=str(candidate))
    if isinstance(request, dict) and request.get("schema") == _SCHEMA:
        result = load_palette(request)
    elif isinstance(request, dict) and "samples" in request:
        result = plan_sample_palette(request)
    else:
        result = plan_semantic_palette(request)
    if args.export_dir:
        export_palette(result, args.export_dir, formats=args.formats or ("json", "csv", "css"),
                       publication_style=args.publication_style, publication_column=args.publication_column,
                       output=args.output)
    else:
        data = (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("xb") as stream:
            try:
                stream.write(data)
            except OSError:
                stream.close()
                args.output.unlink(missing_ok=True)
                raise
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
