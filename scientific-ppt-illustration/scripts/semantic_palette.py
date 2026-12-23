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
from pathlib import Path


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
    "phase": "cyclic",
    "angle": "cyclic",
}
_MARKERS = ("circle", "square", "triangle", "diamond", "plus", "cross", "hexagon", "star")
_LINES = ("solid", "dash", "dot", "dashdot")
_MODES = tuple(_MACHADO)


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


def _candidate_score(candidate, used, background):
    if contrast_ratio(candidate, background) < 3:
        return -math.inf
    if not used:
        return contrast_ratio(candidate, background)
    values = []
    for mode in _MODES:
        screened = simulate_color(candidate, mode)
        values.extend(ciede2000(screened, simulate_color(other, mode)) for other in used)
    return min(values) + 0.2 * contrast_ratio(candidate, background)


def _validate_entities(entities):
    if not isinstance(entities, list) or not entities:
        raise ValueError("entities must be a nonempty list")
    seen = set()
    prepared = []
    for index, entity in enumerate(entities, 1):
        if not isinstance(entity, dict) or not isinstance(entity.get("id"), str) or not entity["id"].strip():
            raise ValueError(f"entities[{index}] needs a nonempty id")
        if entity.keys() - {"id", "role", "meaning", "scale_type", "domain", "unit", "center", "polarity", "confidence", "source", "color_policy"}:
            raise ValueError(f"Unknown fields on entities[{index}]")
        identity = entity["id"].strip()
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
        })
    return prepared


def _visual_encoding(entity, index, family):
    continuous = entity["scale_type"] in {"sequential", "diverging", "cyclic"} or family in {"sequential", "diverging", "cyclic"}
    return {
        "marker": "none" if continuous else _MARKERS[index % len(_MARKERS)],
        "line_style": "solid" if continuous else _LINES[(index // len(_MARKERS)) % len(_LINES)],
        "redundancy": "color_scale" if continuous else "color_plus_marker_and_line",
        "semantic_role": entity["role"],
        "scale_type": entity["scale_type"],
    }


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
    return {
        "background_contrast": {key: round(contrast_ratio(value, background), 3) for key, value in values.items()},
        "minimum_pair_ciede2000": round(min((item["minimum"] for item in pairs), default=0), 3),
        "pairs": pairs,
        "modes": list(_MODES),
        "screening_thresholds": {"minimum_background_contrast": 3, "minimum_pair_ciede2000": 12},
    }


def plan_semantic_palette(spec):
    """Plan colors and redundant encodings from explicit entity semantics."""
    if not isinstance(spec, dict):
        raise ValueError("palette request must be an object")
    if spec.keys() - {"background", "palette", "mode", "entities", "existing", "seed"}:
        raise ValueError("Unknown palette request field")
    background = spec.get("background", "#FFFFFF").upper()
    _rgb(background, "background")
    entities = _validate_entities(spec.get("entities"))
    family = _palette_family(spec)
    existing = spec.get("existing", {})
    if not isinstance(existing, dict):
        raise ValueError("existing must be a color mapping")
    existing = {str(key): str(value).upper() for key, value in existing.items()}
    unknown = set(existing) - {entity["id"] for entity in entities}
    if unknown:
        raise ValueError(f"existing contains unknown entities: {sorted(unknown)}")
    for key, value in existing.items():
        _rgb(value, key)
    candidates = list(_PALETTES[family])
    if family == "diverging":
        polarity_order = {"negative": 0, "neutral": 3, "positive": 6}
        entities = sorted(entities, key=lambda item: (polarity_order.get(item["polarity"], 1), item["id"]))
    else:
        entities = sorted(entities, key=lambda item: item["id"])
    colors = dict(existing)
    used = list(colors.values())
    warnings = []
    for entity in entities:
        identity = entity["id"]
        if identity in colors:
            continue
        preferred = _ROLE_FAMILIES.get(entity["role"], family)
        pool = list(_PALETTES[preferred]) if preferred in _PALETTES else candidates
        pool = [value for value in pool if value not in used]
        if not pool:
            pool = [value for value in candidates if value not in used]
        if not pool:
            warnings.append(f"palette exhausted for {identity}")
            pool = candidates
        selected = max(pool, key=lambda value: _candidate_score(value, used, background))
        if not math.isfinite(_candidate_score(selected, used, background)):
            warnings.append(f"{identity} has no candidate meeting the background contrast screen")
        colors[identity] = selected
        used.append(selected)
    metrics = evaluate_palette(colors, background)
    for item in metrics["pairs"]:
        if item["minimum"] < metrics["screening_thresholds"]["minimum_pair_ciede2000"]:
            warnings.append(f"pair {item['pair']} needs marker or line redundancy")
    return {
        "schema": "scientific-ppt-semantic-palette-v1",
        "background": background,
        "palette_family": family,
        "colors": colors,
        "encodings": {entity["id"]: _visual_encoding(entity, index, family) for index, entity in enumerate(entities)},
        "entities": entities,
        "metrics": metrics,
        "warnings": list(dict.fromkeys(warnings)),
        "provenance": {
            "algorithm": "deterministic maximin CIEDE2000 screening with explicit Machado simulations",
            "semantic_inference": "none; roles and polarity are caller-provided",
            "palette_source": "project-owned seed palettes",
        },
    }


def export_palette(result, directory):
    """Write small interoperable palette assets without adding dependencies."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "palette.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["entity_id,color,marker,line_style,role,scale_type,confidence,source"]
    for entity in result["entities"]:
        identity = entity["id"]
        encoding = result["encodings"][identity]
        values = (
            identity,
            result["colors"][identity],
            encoding["marker"],
            encoding["line_style"],
            entity["role"],
            entity["scale_type"],
            entity["confidence"],
            entity["source"],
        )
        lines.append(",".join('"' + str(value).replace('"', '""') + '"' for value in values))
    (directory / "palette.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    css = [":root {"]
    for entity in result["entities"]:
        identity = re.sub(r"[^a-zA-Z0-9_-]+", "-", entity["id"]).strip("-").lower() or "entity"
        css.append(f"  --scientific-{identity}: {result['colors'][entity['id']]};")
    css.append("}")
    (directory / "palette.css").write_text("\n".join(css) + "\n", encoding="utf-8")
    return [str(directory / name) for name in ("palette.json", "palette.csv", "palette.css")]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--export-dir", type=Path)
    args = parser.parse_args(argv)
    request = json.loads(args.request.read_text(encoding="utf-8-sig"))
    result = plan_semantic_palette(request)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.export_dir:
        export_palette(result, args.export_dir)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
