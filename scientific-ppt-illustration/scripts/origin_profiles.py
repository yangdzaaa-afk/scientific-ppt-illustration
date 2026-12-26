# SPDX-License-Identifier: MIT
"""Domain-specific display conventions. Never transform input numbers."""

import re
from pathlib import Path

from figure_panels import artwork
from origin_layout import plan

DUAL = {
    "rhe": "Potential (V vs. RHE)",
    "rawReference": "Potential (V, raw ref)",
    "voltage": "Voltage (V)",
}
CURRENT = {
    "geometricArea": "Current density (mA cm⁻²)",
    "ecsa": "Current density_(ECSA) (mA cm⁻²)",
}
PROFILES = {
    "dems": (
        "dems",
        {"seconds": "Time (s)", "minutes": "Time (min)"},
        {
            "raw": "Signal",
            "normalized": "Normalized signal (a.u.)",
            "arbitraryIntensity": "Intensity (a.u.)",
        },
    ),
    "lsv": ("polarization", DUAL, CURRENT),
    "cv": ("polarization", DUAL, CURRENT),
    "it": ("it", {"seconds": "Time (s)", "hours": "Time (h)"}, CURRENT),
    "gitt": (
        "gitt",
        {"seconds": "Time (s)", "hours": "Time (h)"},
        {"voltage": "Potential (V)"},
    ),
    "eis": (
        "eis_nyquist",
        {"ohm": "Z′ (Ω)", "areaNormalized": "Z′ (Ω·cm²)"},
        {"ohm": "−Z″ (Ω)", "areaNormalized": "−Z″ (Ω·cm²)"},
    ),
    "xps": ("xps", "Binding energy (eV)", "Intensity (a.u.)"),
    "xrd": ("xrd", "2 Theta (°)", "Intensity (a.u.)"),
    "insitu": (
        "insitu_spectra",
        {"raman": "Raman shift (cm⁻¹)", "ftir": "Wavenumber (cm⁻¹)"},
        {"intensity": "Intensity (a.u.)", "absorbance": "Absorbance"},
    ),
}


def chart(item, preset):
    if "technique" not in item:
        return
    kind = re.sub(r"[-–_ ]", "", item["technique"].lower())
    if item.get("kind", "line") not in (
        "line",
        "line_symbol",
        "scatter",
    ):
        raise ValueError("Expected a supported XY technique")
    if kind in PROFILES:
        name, x, y = PROFILES[kind]
    else:
        from origin_domains import profile

        name, x, y = profile(kind, item)
    item.setdefault("kind", "scatter" if kind == "eis" else "line")
    if kind == "xps":
        item.setdefault("reverse_x", True)
    if "axes" in item:
        if (
            not isinstance(item["axes"], list)
            or len(item["axes"]) != 2
            or not all(isinstance(a, str) and a.strip() for a in item["axes"])
        ):
            raise ValueError("Supply two explicit axis labels")
        return
    if kind == "tafel":
        # Its X title depends on the source log-density basis. Resolve with the table, never guess it here.
        return
    if kind == "eis" and (
        item.get("imaginary") != "negative_imaginary"
        or item.get("x_unit") != item.get("y_unit")
    ):
        raise ValueError(
            "Nyquist expects matching units and already negated imaginary data. Otherwise specify axes explicitly."
        )
    labels = preset.get("axisLabels", {}).get(name, {})

    def title(axis, fallback, option):
        values = labels.get(axis, fallback)
        if isinstance(values, str):
            return values
        key = item.get(option)
        if key not in values:
            raise ValueError(
                f"{item['id']}: specify {option} from {list(values)} or supply axes"
            )
        return values[key]

    item["axes"] = [
        title("x", x, "x_unit"),
        title("signalAxis" if kind == "insitu" else "y", y, "y_unit"),
    ]


def prepare_profiles(cfg, preset):
    """Bind by stable series identity, independent of Y column order."""
    registry = {}
    assignments = []

    def bind(name, color):
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(color, str)
            or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color)
        ):
            raise ValueError("Expected series names and #RRGGBB colors")
        if registry.setdefault(name, color.upper()) != color.upper():
            raise ValueError(f"Conflicting series color for {name}")

    if "semantic_palette" in cfg:
        from semantic_palette import merge_palette_colors, origin_series_styles

        for name, color in merge_palette_colors(
            cfg.get("series_colors", {}), cfg["semantic_palette"]
        ).items():
            bind(name, color)
        styles = cfg.setdefault("series_styles", {})
        if not isinstance(styles, dict):
            raise TypeError("series_styles maps series identities to visual styles")
        for name, style in origin_series_styles(cfg["semantic_palette"]).items():
            styles.setdefault(name, style)
    for k, v in cfg.get("series_colors", {}).items():
        bind(k, v)
    palette = cfg.get("palette")
    if "palette" in cfg and not isinstance(palette, dict):
        raise ValueError("Specify a palette object")
    for sheet in cfg["figures"]:
        explicit = {}
        if palette is not None:
            for field in ("project", "profile", "journal", "request"):
                for layer in (cfg, sheet):
                    if layer.get(field, {}).get("colors") is not None:
                        explicit["colors"] = layer[field]["colors"]
        for p in sheet["panels"]:
            if "legend_policy" in p:
                if (
                    artwork(p)
                    or "template" in p
                    or Path(p.get("source", "")).suffix.lower()
                    in (".opju", ".opj", ".pptx")
                    or p.get("kind") in ("contour", "dual_y")
                ):
                    raise ValueError("Legend policy requires a new XY chart")
                from origin_legend import policy

                policy(p["legend_policy"])
                if p.get("legend", "auto") != "auto":
                    raise ValueError("legend_policy requires legend auto")
                p.setdefault("legend", "auto")
            if not ("series" in p or "technique" in p):
                continue
            if (
                artwork(p)
                or Path(p["source"]).suffix.lower() in (".opju", ".opj", ".pptx")
                or p.get("kind") == "contour"
            ):
                raise ValueError("Profiles and series identities need raw XY data")
            chart(p, preset)
            if "series" not in p:
                continue
            names = p["series"]
            if (
                not isinstance(names, list)
                or not names
                or not all(isinstance(n, str) and n.strip() for n in names)
            ):
                raise ValueError("Specify one substance identity per Y column")
            if "colors" not in p and explicit:
                values = explicit["colors"]
                if not isinstance(values, list) or not values:
                    raise ValueError("Supply a nonempty colors list")
                p["colors"] = [values[i % len(values)] for i in range(len(names))]
            if "colors" in p:
                for n, c in zip(names, p["colors"], strict=True):
                    bind(n, c)
            assignments.append(p)
    if palette is not None:
        from origin_palette import plan_palette

        plan_palette(palette, cfg["figures"], registry)
    for p in assignments:
        if registry:
            missing = set(p["series"]) - registry.keys()
            if missing:
                raise ValueError(f"Missing series colors for {sorted(missing)}")
            p["colors"] = [registry[n] for n in p["series"]]
    from origin_series import bind_styles

    bind_styles(cfg)
    return registry


def _ranges(items, opts, cap):
    from functools import lru_cache
    from itertools import pairwise

    @lru_cache(None)
    def fits(start, end):
        chunk = items[start:end]
        try:
            layout = plan(chunk, opts)
        except ValueError as e:
            if not str(e).startswith("No fit."):
                raise
            return False
        return not any(
            not artwork(p)
            and "tick_pt" in p
            and p["tick_pt"]
            * p.get("layer_factor", 1)
            * layout["frames"][p["id"]][3]
            / p["layer_mm"][1]
            + 1e-7
            < opts.get("min_tick_pt", 0)
            for p in chunk
        )

    bounds = [0]
    while bounds[-1] < len(items):
        start = end = bounds[-1]
        for stop in range(start + 1, min(start + cap, len(items)) + 1):
            if not fits(start, stop):
                break
            end = stop
        if start == end:
            raise ValueError(
                f"{items[start]['id']}: cannot fit one panel at requested minimum tick size"
            )
        bounds.append(end)
    if opts.get("flow") == "balanced":
        # Move trailing panels to sparse following pages without adding pages
        # or crossing an explicit row break at the current boundary.
        for _ in range(len(bounds) - 2):
            moved = False
            for index in range(len(bounds) - 2, 0, -1):
                left, cut, right = bounds[index - 1 : index + 2]
                if items[cut].get("break_before"):
                    continue
                for j in range((left + right + 1) // 2, cut):
                    if fits(left, j) and fits(j, right):
                        bounds[index] = j
                        moved = True
                        break
            if not moved:
                break
    return pairwise(bounds)


def paging(cfg, sheets):
    pages = []
    for index, s in enumerate(sheets, 1):
        opts = s["options"]
        cap = s.get("max_panels", cfg.get("max_panels", len(s["panels"])))
        if type(cap) is not int or cap < 1:
            raise ValueError("Invalid max_panels")
        auto = s.get(
            "paginate",
            cfg.get("paginate", s.get("projection", False) or cap < len(s["panels"])),
        )
        if type(auto) is not bool:
            raise ValueError("Invalid pagination settings")
        if not auto or any("box_mm" in p for p in s["panels"]):
            pages.append(s)
            continue
        items = s["panels"]
        for start, end in _ranges(items, opts, cap):
            page = dict(
                s,
                panels=items[start:end],
                source_figure=index,
                panel_start=start,
                options=opts.copy(),
                decision_sources=s["decision_sources"].copy(),
            )
            for j, p in enumerate(page["panels"], start):
                p.setdefault("label", chr(97 + j) if j < 26 else str(j + 1))
            pages.append(page)
    return pages


def shared_style(sheets):
    """Require shared native style and common final scale for publication sets."""
    common = labels = None
    for s in sheets:
        if s["options"].get("labels", True):
            current = tuple(s["options"].get(k) for k in ("font", "label_pt"))
            if labels is not None and labels != current:
                raise ValueError("Inconsistent panel label style")
            labels = current
        for p in s["panels"]:
            if artwork(p):
                continue
            style = p["native_style"]
            layout = s["layout"]
            height = (
                layout["frames"][p["id"]][3]
                if "frames" in layout else layout["layer_height"]
            )
            scale = p.get("layer_factor", 1) * height / p["layer_mm"][1]
            if common is None:
                common = style, scale
            if style != common[0] or abs(scale / common[1] - 1) > 0.01:
                raise ValueError(
                    f"{p['id']}: inconsistent final style. Match font, tick/title size, line width and frame height across figures."
                )
