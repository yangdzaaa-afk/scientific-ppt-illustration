# SPDX-License-Identifier: MIT
"""Explicit quantitative color scales for scientific figures."""

import math
import re


def _text(value, key):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be nonempty text")
    return value.strip()


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Scale values must be finite numbers")
    return float(value)


def scale(spec):
    """Validate a scale without inspecting or changing its underlying values."""
    if not isinstance(spec, dict) or spec.keys() - {
        "quantity", "unit", "domain", "normalization", "basis", "reference",
        "center", "out_of_range", "colors", "bands", "source",
    }:
        raise ValueError("Unknown quantitative color scale fields")
    quantity = _text(spec.get("quantity"), "quantity")
    unit = _text(spec.get("unit"), "unit (use 1 for dimensionless quantities)")
    domain = spec.get("domain")
    if not isinstance(domain, (list, tuple)) or len(domain) != 2:
        raise ValueError("Specify a fixed two-value scale domain")
    low, high = map(_number, domain)
    if low >= high or not math.isfinite(high - low):
        raise ValueError("Scale domain must be finite and strictly increasing")
    norm = spec.get("normalization", "linear")
    if norm not in ("linear", "log", "two_slope"):
        raise ValueError("Use linear, log or two_slope normalization")
    if norm == "log" and low <= 0:
        raise ValueError("A log color scale needs a positive domain")
    center = spec.get("center")
    if norm == "two_slope":
        center = _number(center)
        if not low < center < high:
            raise ValueError("A two_slope center must lie inside the domain")
    elif center is not None:
        raise ValueError("Specify a center only for two_slope normalization")
    basis = spec.get("basis", "absolute")
    if basis not in ("absolute", "shared_reference", "per_panel"):
        raise ValueError("Unknown scale comparison basis")
    reference = spec.get("reference")
    if basis != "absolute":
        reference = _text(reference, "normalization reference")
    elif reference is not None:
        raise ValueError("References are only used for pre-normalized quantities")
    policy = spec.get("out_of_range", "error")
    if policy not in ("error", "clip"):
        raise ValueError("Choose error or clip for out-of-range colors")
    colors = spec.get("colors")
    if not isinstance(colors, list) or not 2 <= len(colors) <= 256 or any(
        not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value)
        for value in colors
    ):
        raise ValueError("Supply 2 to 256 ordered #RRGGBB color stops")
    bands = spec.get("bands", 16)
    if type(bands) is not int or not 2 <= bands <= 128:
        raise ValueError("Choose 2 to 128 scale bands")
    if norm == "two_slope" and (bands < 3 or bands % 2 == 0):
        raise ValueError("A two_slope scale needs an odd band count with a central color")
    result = dict(
        quantity=quantity, unit=unit, domain=[low, high], normalization=norm,
        basis=basis, out_of_range=policy, colors=[c.upper() for c in colors],
        bands=bands, source=_text(spec.get("source", "caller"), "source"),
    )
    if center is not None:
        result["center"] = center
    if reference is not None:
        result["reference"] = reference
    # Catch tiny or extreme domains that collapse when discretized.
    edges, _ = levels_and_colors(result)
    if any(a >= b or not math.isfinite(a) for a, b in zip(edges, edges[1:])):
        raise ValueError("Scale band edges collapse at this precision")
    return result


def registry(mapping, assignments):
    """Return explicit scale bindings and reject sharing per-panel references."""
    if not isinstance(mapping, dict) or any(
        not isinstance(key, str) or not key.strip() for key in mapping
    ):
        raise ValueError("visual_scales must map IDs to scale specifications")
    scales = {key: scale(spec) for key, spec in mapping.items()}
    seen = set()
    for identity in assignments:
        if not isinstance(identity, str) or identity not in scales:
            raise ValueError(f"Unknown quantitative color scale {identity!r}")
        if identity in seen and scales[identity]["basis"] == "per_panel":
            raise ValueError(f"Per-panel scale {identity!r} cannot be shared")
        seen.add(identity)
    return scales


def check_range(spec, low, high):
    """Check the display range and report whether end colors will be used."""
    start, stop = spec["domain"]
    low, high = _number(low), _number(high)
    if low > high:
        raise ValueError("Invalid measured display range")
    clipped = low < start or high > stop
    if clipped and spec["out_of_range"] == "error":
        raise ValueError(f"Values [{low:g}, {high:g}] fall outside color domain {spec['domain']}")
    if low <= 0 and spec["normalization"] == "log":
        raise ValueError("Log color normalization is undefined for nonpositive data")
    return clipped


def levels_and_colors(spec):
    """Derive bin edges and sRGB midpoint colors from a validated scale."""
    low, high = spec["domain"]
    count = spec["bands"]
    mode = spec["normalization"]
    if mode == "log":
        a, b = math.log(low), math.log(high)
        edge = lambda t: math.exp(a + (b - a) * t)
    elif mode == "two_slope":
        center = spec["center"]
        edge = lambda t: (low + 2 * t * (center - low)
                          if t < .5 else center + (2 * t - 1) * (high - center))
    else:
        edge = lambda t: low + (high - low) * t
    edges = [low, *(edge(i / count) for i in range(1, count)), high]
    stops = [bytes.fromhex(color[1:]) for color in spec["colors"]]
    colors = []
    for i in range(count):
        position = (i + .5) * (len(stops) - 1) / count
        j = int(position)
        mix = position - j
        colors.append("#%02X%02X%02X" % tuple(
            round(a + (b - a) * mix) for a, b in zip(stops[j], stops[j + 1])
        ))
    return edges, colors


def origin_binding(item, spec):
    """Compile one matrix plot without altering worksheet data."""
    if item.get("kind") != "contour" or set(item) & {
        "levels", "level_minors", "palette", "color_scale", "visual_scale",
    }:
        raise ValueError("Bind visual_scale_id to a matrix contour/heatmap without palette overrides")
    levels, colors = levels_and_colors(spec)
    if max(map(abs, levels)) > 1e30:
        raise ValueError("Origin color levels must be within ±1e30")
    return dict(item, levels=levels, visual_scale=dict(spec, band_colors=colors))
