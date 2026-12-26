# SPDX-License-Identifier: MIT
"""Quantitative display scales. No data transforms are inferred from labels."""

from dataclasses import asdict, dataclass
from math import isfinite
from numbers import Real


def _number(value):
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise ValueError("Expected finite scale bounds and center")
    return float(value)


@dataclass(frozen=True)
class Scale:
    quantity: str
    unit: str
    input_range: tuple
    domain: tuple
    mode: str
    normalization: str
    divisor: float
    center: float | None
    clip: bool

    def record(self):
        lo, hi = self.input_range
        return dict(
            asdict(self),
            display_unit="1" if self.normalization == "panel_max" else self.unit,
            shared_input_mapping=self.mode == "shared" and self.normalization == "none",
            below=lo / self.divisor < self.domain[0],
            above=hi / self.divisor > self.domain[1],
        )

    def levels(self, intervals):
        if type(intervals) is not int or not 2 <= intervals <= 4095:
            raise ValueError("Use 2 to 4095 scale intervals")

        def edges(lo, hi, n):
            return [lo] + [lo * (1 - i / n) + hi * (i / n) for i in range(1, n)] + [hi]

        low, high = self.domain
        if self.center is None:
            result = edges(low, high, intervals)
        else:
            if intervals % 2:
                raise ValueError("Centered scales need an even number of intervals")
            n = intervals // 2
            result = edges(low, self.center, n)[:-1] + edges(self.center, high, n)
        if any(a >= b for a, b in zip(result, result[1:])):
            raise ValueError("Scale intervals collapse at this precision")
        return result


def plan_scales(fields, *, mode="shared", normalization="none", domain=None,
                center=None, clip=False):
    """Map panel IDs to scales from (quantity, unit, minimum, maximum) records."""
    if not fields or mode not in ("shared", "independent"):
        raise ValueError("Choose shared or independent scales for named panels")
    if type(clip) is not bool or normalization not in ("none", "panel_max"):
        raise ValueError("Use a boolean clip and normalization none or panel_max")
    if center is not None:
        center = _number(center)
        if normalization == "panel_max":
            raise ValueError("panel_max is for nonnegative magnitude, without a center")
    ranges = {}
    for key, (quantity, unit, lo, hi) in fields.items():
        if any(not isinstance(s, str) or not s.strip() for s in (quantity, unit)):
            raise ValueError(f"{key}: specify quantity and unit, using 1 if dimensionless")
        lo, hi = _number(lo), _number(hi)
        if hi < lo:
            raise ValueError(f"{key}: reversed input range")
        if normalization == "panel_max" and (lo < 0 or hi <= 0):
            raise ValueError("panel_max requires nonnegative data with a positive maximum")
        ranges[key] = lo, hi
    if mode == "shared" and len({(q, u) for q, u, *_ in fields.values()}) != 1:
        raise ValueError("Shared scales require identical quantity and unit")
    if domain is not None:
        if not isinstance(domain, (tuple, list)) or len(domain) != 2:
            raise ValueError("Specify a two-value scale domain")
        domain = tuple(map(_number, domain))
    elif normalization == "panel_max":
        domain = (0.0, 1.0)
    common = min(low for low, _ in ranges.values()), max(high for _, high in ranges.values())
    result = {}
    for key, (quantity, unit, *_) in fields.items():
        lo, hi = ranges[key]
        low, high = domain or (common if mode == "shared" else (lo, hi))
        if center is not None and domain is None:
            radius = max(abs(low - center), abs(high - center))
            low, high = center - radius, center + radius
        if not isfinite(low) or not isfinite(high) or low >= high:
            raise ValueError("Choose a finite increasing domain for a constant or extreme field")
        if center is not None and not low < center < high:
            raise ValueError("The center must lie inside the color domain")
        divisor = hi if normalization == "panel_max" else 1.0
        if not clip and (lo / divisor < low or hi / divisor > high):
            raise ValueError(f"{key}: domain excludes data. Widen it or explicitly set clip")
        result[key] = Scale(quantity, unit, (lo, hi), (low, high), mode, normalization,
                            divisor, center, clip)
    return result


def scale_groups(groups):
    if not isinstance(groups, list):
        raise ValueError("scale_groups must be a list")
    seen = set()
    for group in groups:
        if not isinstance(group, dict) or group.keys() - {
            "panels", "mode", "normalization", "domain", "center", "clip", "palette", "intervals"
        }:
            raise ValueError("Unknown scale group options")
        keys = group.get("panels")
        if not isinstance(keys, list) or not keys:
            raise ValueError("Choose a nonempty list of panel IDs")
        for key in keys:
            if not isinstance(key, str) or not key or key in seen:
                raise ValueError("Each panel must belong to only one scale group")
            seen.add(key)
        palette = group.get("palette")
        if palette is not None and (not isinstance(palette, str) or not palette.strip()):
            raise ValueError("Expected a named palette")
        if group.get("center") is not None and not palette:
            raise ValueError("Choose a diverging palette for a centered scale")
        options = {k: v for k, v in group.items() if k not in ("panels", "palette", "intervals")}
        yield keys, options, palette, group.get("intervals", 10)


def apply_matrix_scales(groups, panels, report, root):
    """Bind Origin levels to prepared scalar matrices without editing input files."""
    lookup = {p["id"]: p for p in panels if p.get("kind") == "contour"}
    for keys, options, palette, intervals in groups:
        palette = palette or "Viridis.PAL"
        fields = {}
        signatures = set()
        wt, methods = {}, {}
        for key in keys:
            if key not in lookup or key.lower() not in report:
                raise ValueError(f"{key}: expected a named matrix job")
            panel = lookup[key]
            job = report[key.lower()]["input"]
            if ("levels" in panel or "level_minors" in panel
                    or panel.get("palette", palette) != palette or job.get("palette", palette) != palette
                    or panel.get("color_scale", {}).get("flip")):
                raise ValueError(f"{key}: conflicting local scale and group settings")
            if job["mode"] == "wt_exafs":
                wt[key] = report[key.lower()]["results"]["transform_conditions"]
                methods[key] = {"kernel":job.get("kernel", "cauchy"), "order":job.get("order"),
                                "width":job.get("width"), "kweight":job["kweight"]}
                signatures.add(tuple(methods[key].values()))
            else:
                signatures.add((job["mode"],))
            fields[key] = (job.get("quantity"), job.get("unit"),
                           *report[key.lower()]["results"]["matrix_range"])
        if options.get("mode", "shared") == "shared" and len(signatures) > 1:
            raise ValueError("Shared matrix scales require matching methods and WT parameters")
        checks = {}
        if len(wt) == len(keys) and len(wt) > 1:
            from wt_exafs_contract import condition_check

            for key in keys:
                checks[key] = condition_check(wt[key], wt[keys[0]])
                for name, value in methods[key].items():
                    if value != methods[keys[0]][name]:
                        checks[key]["differing"][name] = {"actual":value, "declared":methods[keys[0]][name]}
            differences = sorted({name for c in checks.values() for name in c["differing"]})
            if (differences and options.get("mode","shared") == "shared"
                    and options.get("normalization","none") == "none"):
                raise ValueError(f"Shared raw WT amplitude scale needs matching executed conditions: {differences}; "
                                 "choose matching inputs, independent scales or explicit panel_max for relative patterns")
        for key, scale in plan_scales(fields, **options).items():
            panel = lookup[key]
            levels = scale.levels(intervals)
            if max(abs(v) for v in levels) > 1e30:
                raise ValueError("Origin contour levels exceed the supported range")
            panel.update(levels=levels, palette=palette)
            record = dict(scale.record(), palette=palette, intervals=intervals, panels=keys)
            if checks:
                record["condition_check"] = {
                    "status":"conflict" if differences else "matched",
                    "reference_panel":keys[0], "different_within_group":differences,
                    "different_from_reference":checks[key]["differing"],
                    "scope":"Executed transform settings only; panel_max shows relative patterns, not absolute amplitudes. Upstream sample preparation is not verified."}
            if scale.normalization == "panel_max":
                import numpy as np

                # Keep the original derived matrix available for quantitative work.
                source = panel["source"]
                values = np.loadtxt(root / source, delimiter=",", ndmin=2)
                panel["source"] = key + ".relative.csv"
                with (root / panel["source"]).open("x", encoding="utf-8") as stream:
                    np.savetxt(stream, values / scale.divisor, delimiter=",")
                record.update(raw_matrix=source, display_matrix=panel["source"])
            report[key.lower()]["results"]["scale"] = record
