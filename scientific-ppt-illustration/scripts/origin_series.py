# SPDX-License-Identifier: MIT
"""Native series styling and axis windows for new XY graphs.

A logical curve can occupy two Origin plot indices (Y and Y error).
Keep the indices with the working panel through every reframe and reopen.
"""

import math
from pathlib import Path

MARKERS = {"square": 1, "circle": 2, "triangle": 3, "triangle_down": 4}
FILLS = {"solid": 0, "open": 1, "hollow": 2}
XY = {"line", "scatter", "line_symbol"}


def _validate_style(style):
    if (
        not isinstance(style, dict)
        or not style
        or style.keys() - {"marker", "fill", "line_style", "marker_every"}
    ):
        raise ValueError(
            "Use marker, fill, line_style or marker_every in a series style"
        )
    for key, choices in (("marker", MARKERS), ("fill", FILLS)):
        if key in style and (
            not isinstance(style[key], str) or style[key] not in choices
        ):
            raise ValueError(f"Select {key} from {list(choices)}")
    for key, maximum in (("line_style", 5), ("marker_every", 1000000)):
        if key in style and (
            type(style[key]) is not int or not 1 <= style[key] <= maximum
        ):
            raise ValueError(f"{key} must be an integer from 1 to {maximum}")


def _inherited(style, panel, i):
    # A global series can appear in a line chart, a scatter and an error
    # panel. Apply only properties actually present on this particular trace.
    if (
        panel.get("template")
        or panel.get("drawing")
        or panel.get("kind", "line") not in XY
    ):
        return {}
    curves = panel.get("curves", [])
    curve = curves[i] if i < len(curves) else {}
    kind = curve.get("kind") or panel.get("kind", "line")
    allowed = set()
    if kind in ("line", "line_symbol"):
        allowed.add("line_style")
    if kind in ("scatter", "line_symbol"):
        allowed.update(("marker", "fill"))
    if kind == "line_symbol" and "yerr" not in curve:
        allowed.add("marker_every")
    return {key: value for key, value in style.items() if key in allowed}


def bind_styles(config):
    """Use the panel's series identities, not the order of registration."""
    styles = config.get("series_styles", {})
    if not isinstance(styles, dict):
        raise TypeError("series_styles maps series identities to visual styles")
    for name, spec in styles.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Expected a nonempty series identity")
        _validate_style(spec)
    for sheet in config["figures"]:
        for p in sheet["panels"]:
            if "axis_options" in p:
                validate_windows(p)
            local = p.get("curve_styles")
            if "curve_styles" in p:
                if not isinstance(local, list) or not local:
                    raise ValueError("curve_styles needs one object per Y curve")
                for spec in local:
                    if spec != {}:
                        _validate_style(spec)
            names = p.get("series", [])
            if styles and any(n in styles for n in names):
                if local is not None and len(local) != len(names):
                    raise ValueError("Expected one style per series")
                selected = [
                    _inherited(styles.get(n, {}), p, i) | (local[i] if local else {})
                    for i, n in enumerate(names)
                ]
                if local is not None or any(selected):
                    p["curve_styles"] = selected
            if ("curve_styles" in p or "axis_options" in p) and (
                p.get("kind", "line") not in XY
                or p.get("template")
                or p.get("drawing")
                or Path(p.get("source", "")).suffix.lower()
                not in (".csv", ".tsv", ".txt", ".xlsx")
            ):
                raise ValueError(
                    "Series styling and axis_options require new, ordinary XY plots"
                )


def validate_windows(panel):
    windows = panel["axis_options"]
    if not isinstance(windows, dict) or not windows or windows.keys() - {"x", "y"}:
        raise ValueError("axis_options requires x and/or y")
    for axis, options in windows.items():
        if (
            not isinstance(options, dict)
            or not options
            or options.keys() - {"range", "step", "minor_count"}
        ):
            raise ValueError("Axis settings support range, step and minor_count")
        log = panel.get(axis + "_scale") == "log10"
        if "range" in options:
            bounds = options["range"]
            if (
                not isinstance(bounds, list)
                or len(bounds) != 2
                or any(
                    type(v) not in (int, float) or not math.isfinite(v) for v in bounds
                )
                or bounds[0] >= bounds[1]
                or log
                and bounds[0] <= 0
            ):
                raise ValueError(f"Invalid {axis} display range")
        if "step" in options:
            value = options["step"]
            if (
                log
                or type(value) not in (int, float)
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError("Use a positive step on a linear axis")
        if "minor_count" in options:
            count = options["minor_count"]
            if log or type(count) is not int or not 0 <= count <= 99:
                raise ValueError("Use 0..99 minor ticks on a linear axis")
            if count and (
                panel.get("minor_ticks") is False
                or panel.get("tick_direction") == "none"
            ):
                raise ValueError(
                    "Cannot set a positive minor_count with minor ticks disabled"
                )


def windows(layer, panel, *, verify=False):
    """Adjust display limits only after auto-ranging. Do not reorder observations."""
    from origin_algorithms import compute_nice_linear_step

    for axis, spec in panel.get("axis_options", {}).items():
        target = layer.axis(axis)
        bounds = spec.get("range", target.limits[:2])
        step = spec.get("step")
        if step is None and "range" in spec and target.scale == 1:
            step = compute_nice_linear_step(*bounds, panel.get("max_ticks", 5))
        if step and (bounds[1] - bounds[0]) / step > 1000:
            raise ValueError("Axis step would request over 1000 intervals")
        if verify:
            actual = target.limits
            for a, b in zip(actual, (*bounds, step)):
                if b is not None and not math.isclose(
                    a, b, rel_tol=1e-8, abs_tol=1e-12
                ):
                    raise ValueError(f"Origin {axis} window changed during save")
        elif "range" in spec or step is not None:
            target.set_limits(*bounds, step=step)
        if "minor_count" in spec:
            prop = f"{axis}.minorTicks"
            count = spec["minor_count"]
            if verify:
                if layer.get_int(prop) != count:
                    raise ValueError(f"Origin {axis} minor tick count changed")
            else:
                layer.lt_exec(f"layer.{prop}={count};")


def resolve_plots(item, bindings):
    """Track only regular XY plots; never style error bars as independent traces."""
    if item.get("kind", "line") not in XY:
        return
    styles = item.get("curve_styles", [{} for _ in bindings])
    if len(styles) != len(bindings):
        raise ValueError("Expected one style per logical curve")
    rows = []
    index = 0
    for binding, style in zip(bindings, styles, strict=True):
        kind = binding.get("kind") or item.get("kind", "line")
        if style:
            _validate_style(style)
            if style.keys() & {"fill", "marker", "marker_every"} and kind not in (
                "scatter",
                "line_symbol",
            ):
                raise ValueError("Marker styling requires symbols")
            if "line_style" in style and kind not in ("line", "line_symbol"):
                raise ValueError("Line styling requires a line")
            if "marker_every" in style and (
                kind != "line_symbol" or binding["yerr"] >= 0
            ):
                raise ValueError("marker_every requires line_symbol without error bars")
        rows.append({"index": index, "kind": kind, "style": style})
        index += 1 + int(binding["yerr"] >= 0)
    item["xy_plots"] = rows


def apply_series(layer, item, *, symbol_pt=None, verify=False):
    plots = layer.plot_list()
    for row in item.get("xy_plots", []):
        plot = plots[row["index"]]
        style = row["style"]
        settings = {}
        if "marker" in style:
            settings["symbol.kind"] = MARKERS[style["marker"]]
        if "fill" in style:
            settings["symbol.interior"] = FILLS[style["fill"]]
        if "line_style" in style:
            settings["line.type"] = style["line_style"]
        for prop, value in settings.items():
            if verify:
                if plot.get_int(prop) != value:
                    raise ValueError(f"Origin {prop} changed during save")
            else:
                plot.set_int(prop, value)
        if symbol_pt is not None and row["kind"] in ("scatter", "line_symbol"):
            if verify:
                if not math.isclose(plot.symbol_size, symbol_pt, abs_tol=0.01):
                    raise ValueError("Origin symbol diameter changed during save")
            else:
                plot.symbol_size = symbol_pt
        if "marker_every" in style:
            every = style["marker_every"]
            if verify:
                observed = (
                    plot.get_int("symbol.skippts") if plot.get_int("symbol.skip") else 1
                )
                if observed != every:
                    raise ValueError("Origin marker interval changed during save")
            else:
                plot.set_cmd(f"-skip {every}")
