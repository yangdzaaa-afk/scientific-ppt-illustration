# SPDX-License-Identifier: MIT
"""Convert explicit plot requests into native Origin XY series and matrix pages."""

from itertools import zip_longest

import numpy as np


class Panel:
    def __init__(self, axes, **options):
        self.options = dict(axes=axes, legend="hide", curves=[], drawing={}, **options)
        self.columns = []
        self.headers = []

    def trace(self, name, x, y, kind="line", group=None):
        x, y = list(x), list(y)
        if len(x) == len(y) == 1 and kind == "scatter":
            x.append(x[0])
            y.append(None)
        if (
            len(x) != len(y)
            or len(x) < 2
            or not np.isfinite(x).all()
            or not np.isfinite([v for v in y if v is not None]).all()
        ):
            raise ValueError("Expected finite pairs")
        i = len(self.columns) // 2
        a, b = f"x{i}", f"y{i}"
        self.columns.extend([x, y])
        self.headers.extend([a, b])
        self.options["curves"].append(
            dict(
                x=a,
                y=b,
                name=str(name),
                kind=kind,
                missing="gap" if None in y else "reject",
            )
        )
        self.options["drawing"].setdefault("groups", []).append(
            i if group is None else group
        )
        return i

    def segments(self, name, parts, group=0):
        pairs = []
        for part in parts:
            pairs.extend(part)
            pairs.append((part[-1][0], None))
        return self.trace(name, *zip(*pairs[:-1]), group=group)

    def finish(self, suffix=""):
        return suffix, self.headers, list(zip_longest(*self.columns)), self.options


def _same_grid_coordinates(actual, expected, cell, tolerance):
    # Compare physical errors in fractions of a cell. An absolute tolerance
    # in unspecified axis units (or relative to a large origin) moves data.
    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        return (np.isfinite(cell) and cell > 0
                and np.isfinite(actual).all() and np.isfinite(expected).all()
                and np.all(np.abs(actual - expected) <= cell * tolerance))


def matrix_map_matches(actual, expected, shape):
    """Read back both ordered bounds per axis in units of their own cell size."""
    try:
        actual, expected = np.asarray(actual, float), np.asarray(expected, float)
    except (TypeError, ValueError, OverflowError):
        return False
    if actual.shape != (4,) or expected.shape != (4,) or len(shape) != 2 or min(shape) < 2:
        return False
    for start, count in ((0, shape[1]), (2, shape[0])):
        observed = actual[start:start + 2]
        saved = expected[start:start + 2]
        with np.errstate(over="ignore", invalid="ignore"):
            cell = (saved[1] - saved[0]) / (count - 1)
        if observed[1] <= observed[0] or not _same_grid_coordinates(observed, saved, cell, 1e-12):
            return False
    return True


def linear_matrix_axis(values):
    """Can an ascending measured axis be encoded by just its two endpoints?"""
    vals = np.asarray(values, float)
    if (vals.ndim != 1 or len(vals) < 2 or not np.isfinite(vals).all()
            or not np.all(vals[1:] > vals[:-1])):
        return False
    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        cell = (vals[-1] - vals[0]) / (len(vals) - 1)
        linear = np.linspace(vals[0], vals[-1], len(vals))
    return _same_grid_coordinates(vals, linear, cell, 1e-7)


def matrix(axes, z, x=None, y=None, suffix="", **options):
    z = np.asarray(z, float)
    if z.ndim != 2 or min(z.shape) < 2 or not np.isfinite(z).all():
        raise ValueError("Need a complete 2D grid")
    bounds = []
    for axis, vals, n in (("X", x, z.shape[1]), ("Y", y, z.shape[0])):
        vals = np.arange(1, n + 1, dtype=float) if vals is None else np.asarray(vals, float)
        # An Origin matrix stores endpoints, not irregular cell locations.
        # Never reorder or interpolate Z to make a requested map pass.
        if vals.shape != (n,) or not linear_matrix_axis(vals):
            raise ValueError(
                "Origin matrix requires uniformly spaced, ascending coordinates; "
                f"the {axis} positions cannot be represented by the linear grid without resampling"
            )
        bounds.extend(map(float, [vals[0], vals[-1]]))
    return (
        suffix,
        [],
        z,
        dict(axes=axes, kind="contour", xymap=bounds, fill_only=True, **options),
    )


def validate_compositions(values, total):
    if (
        values.shape[1] != 3
        or not np.isfinite(total)
        or total <= 0
        or np.min(values) < 0
        or np.any(values.sum(axis=1) <= 0)
        or not np.allclose(values.sum(axis=1), total, rtol=1e-5, atol=1e-10)
    ):
        raise ValueError(
            "Three nonnegative components must sum to the supplied positive total"
        )


def joint_counts(job, col):
    """Binned observations on identical Cartesian axes, without density smoothing."""
    axes, bins = job["axes"], job["bins"]
    fields = job.get("series", [job.get("y")])
    if (
        ("series" in job and "y" in job)
        or not isinstance(fields, list)
        or not fields
        or not all(isinstance(k, str) and k for k in fields)
        or len(set(fields)) != len(fields)
    ):
        raise ValueError("Supply one y column or a list of distinct series")
    if (
        not isinstance(axes, list)
        or len(axes) != 2
        or not all(isinstance(k, str) and k.strip() for k in axes)
    ):
        raise ValueError("Supply x and y titles with units")
    if isinstance(bins, int):
        bins = [bins, bins]
    if (
        not isinstance(bins, list)
        or len(bins) != 2
        or any(type(n) is not int or not 2 <= n <= 2048 for n in bins)
    ):
        raise ValueError("Use an integer or [nx, ny] with 2 to 2048 bins per axis")
    x = np.asarray(col(job["x"]), float)
    series = [np.asarray(col(k), float) for k in fields]
    if (
        not len(x)
        or x.ndim != 1
        or any(v.shape != x.shape or not np.isfinite(v).all() for v in (x, *series))
    ):
        raise ValueError("Expected aligned finite paired samples")
    limits = job.get(
        "range",
        [
            [x.min(), x.max()],
            [min(y.min() for y in series), max(y.max() for y in series)],
        ],
    )
    bounds = np.asarray(limits, dtype=float)
    if (
        bounds.shape != (2, 2)
        or not np.isfinite(bounds).all()
        or np.any(bounds[:, 1] <= bounds[:, 0])
    ):
        raise ValueError("Supply increasing finite bin ranges on both axes")
    report = {
        "bins": bins,
        "range": bounds.tolist(),
        "observations": len(x),
        "series": {},
    }
    graphs = []
    for i, (name, y) in enumerate(zip(fields, series, strict=True)):
        # histogram2d indexes X first. An Origin matrix indexes rows by Y.
        counts, xe, ye = np.histogram2d(x, y, bins=bins, range=bounds)
        total = int(counts.sum())
        if not total:
            raise ValueError(f"No paired samples in the displayed range for {name}")
        suffix = "" if len(fields) == 1 else f"_{i + 1}"
        graph = matrix(
            axes,
            counts.T,
            (xe[1:] + xe[:-1]) / 2,
            (ye[1:] + ye[:-1]) / 2,
            suffix,
            heatmap=True,
            palette=job.get("palette", "Viridis.PAL"),
        )
        graph[3]["label"] = name
        graph[3]["drawing"] = dict(zip(("xlim", "ylim"), bounds.tolist(), strict=True))
        graphs.append(graph)
        report["series"][name] = {
            "suffix": suffix,
            "included": total,
            "outside": len(x) - total,
            "peak_count": int(counts.max()),
        }
    if "levels" not in job:
        # One common scale, including empty cells, across the whole comparison.
        peak = max(s["peak_count"] for s in report["series"].values())
        step = max(1, int(np.ceil(peak / 5)))
        for *_, options in graphs:
            options["levels"] = list(range(0, peak + step, step))
            options["level_minors"] = min(step - 1, 15)
    return graphs, report


def distributions(job, col):
    mode = job["mode"]
    if mode == "joint_counts":
        return joint_counts(job, col)
    axes = job.get("axes") if mode == "ternary" else job["axes"]
    p = Panel(axes)
    d = p.options["drawing"]
    result = {}
    # Keep the actual samples in the editable project. Explicit KDE options or
    # XY geometry are a request for reproducible, precomputed coordinates.
    if mode in ("box", "violin", "raincloud", "ternary"):
        route = job.get("backend", "xy" if "bandwidth" in job else "native")
        if route not in ("native", "xy") or (route == "native" and "bandwidth" in job):
            raise ValueError("Custom KDE bandwidth needs backend=xy")
        fields = job["series"]
        if not fields or len(set(fields)) != len(fields):
            raise ValueError("Specify distinct sample columns")
        if route == "native":
            values = np.column_stack([col(k) for k in fields])
            panel = dict(axes=axes, kind=mode, legend="hide")
            if mode == "ternary":
                validate_compositions(values, job["total"])
                panel["total"] = job["total"]
                result["vertices_left_right_top"] = fields
            else:
                if mode != "box" and (np.ptp(values, axis=0) == 0).any():
                    raise ValueError("KDE needs variation")
                for key, sample in zip(fields, values.T):
                    result[key] = dict(
                        n=len(sample),
                        median=float(np.median(sample)),
                        mean=float(sample.mean()),
                        sd=float(sample.std(ddof=1)),
                    )
            return [("", fields, values, panel)], result
    if mode in ("box", "violin", "raincloud"):
        fields = job["series"]
        from scipy.stats import gaussian_kde

        d.update(xlim=[0.5, len(fields) + 0.5, 1], categories=fields)
        for i, k in enumerate(fields, 1):
            a = col(k)
            q, m, r = np.quantile(a, [0.25, 0.5, 0.75])
            inside = a[(a >= q - 1.5 * (r - q)) & (a <= r + 1.5 * (r - q))]
            l, h = min(inside), max(inside)
            result[k] = dict(n=len(a), quartiles=[q, m, r], whiskers=[l, h])
            w = 0.19 if mode == "box" else 0.05
            if mode != "box":
                if np.ptp(a) == 0:
                    raise ValueError("KDE needs variation")
                kde = gaussian_kde(a, bw_method=job.get("bandwidth", "scott"))
                yy = np.linspace(a.min(), a.max(), 121)
                f = kde(yy)
                f = 0.33 * f / f.max()
                right = i + f if mode == "violin" else np.full_like(f, i - 0.075)
                left = i - f if mode == "violin" else right - f
                p.trace(
                    k,
                    np.r_[left, right[::-1], left[0]],
                    np.r_[yy, yy[::-1], yy[0]],
                    group=i - 1,
                )
                result[k]["kde_factor"] = float(kde.factor)
            parts = [
                [(i - w, q), (i + w, q), (i + w, r), (i - w, r), (i - w, q)],
                [(i - w, m), (i + w, m)],
            ]
            for edge, v in [(q, l), (r, h)]:
                parts.extend(
                    [[(i, edge), (i, v)], [(i - w * 0.6, v), (i + w * 0.6, v)]]
                )
            p.segments(k, parts, i - 1)
            points = a if mode == "raincloud" else a[(a < l) | (a > h)]
            if len(points):
                # A singleton is a symbol with one empty trailing position.
                offsets = (
                    np.zeros(len(points))
                    if mode != "raincloud"
                    else 0.12 + 0.24 * ((np.arange(len(points)) * 0.618034) % 1)
                )
                p.trace(k, i + offsets, points, "scatter", i - 1)
    elif mode in ("interval", "asymmetric"):
        x, y, lo, hi = (col(job[k]) for k in ("x", "y", "lower", "upper"))
        if (lo > y).any() or (hi < y).any():
            raise ValueError("Provide lower and upper endpoints around each estimate")
        if mode == "interval":
            if not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)):
                raise ValueError("Band needs a monotone X")
            p.trace("Upper", x, hi, group=0)
            p.trace("Lower", x, lo, group=0)
            d["fills"] = [0]
            p.trace(job["y"], x, y, group=1)
        else:
            w = np.ptp(x) * 0.012
            if w == 0:
                raise ValueError("Specify different X positions")
            p.segments(
                "Limits",
                [
                    line
                    for t, a, b in zip(x, lo, hi)
                    for line in [
                        [(t, a), (t, b)],
                        [(t - w, a), (t + w, a)],
                        [(t - w, b), (t + w, b)],
                    ]
                ],
            )
            p.trace(job["y"], x, y, "scatter", 0)
    elif mode in ("bubble", "fat_band"):
        x, y, z = (col(job[k]) for k in ("x", "y", "size"))
        if np.min(z) < 0 or np.max(z) <= 0:
            raise ValueError("Area weights must be nonnegative with a positive maximum")
        diameter = float(job.get("diameter_pt", 32))
        if not 0 < diameter <= 144:
            raise ValueError("Invalid bubble diameter")
        p.trace(job["y"], x, y, "scatter")
        d["diameters"] = (diameter * np.sqrt(z / z.max())).tolist()
        result = dict(max_weight=z.max(), max_diameter_pt=diameter, area=job["size"])
    elif mode in ("inset", "broken_axis", "marginal"):
        x, y = col(job["x"]), col(job["y"])
        p.trace(
            job["y"], x, y, job.get("kind", "scatter" if mode == "marginal" else "line")
        )
        d[mode] = (
            job.get("limits", []) if mode != "marginal" else int(job.get("bins", 10))
        )
    elif mode == "ternary":
        a, b, c = [col(k) for k in job["series"]]
        total = a + b + c
        validate_compositions(np.column_stack((a, b, c)), job["total"])
        h = np.sqrt(3) / 2
        p.trace("Simplex", [0, 1, 0.5, 0], [0, 0, h, 0], group=0)
        parts = []
        for t in np.arange(1, 5) / 5:
            parts.extend(
                [
                    [(0.5 * t, h * t), (1 - 0.5 * t, h * t)],
                    [(t, 0), (0.5 + 0.5 * t, h * (1 - t))],
                    [(t, 0), (0.5 * t, h * t)],
                ]
            )
        p.segments("20% grid", parts, 1)
        p.trace("Composition", (b + c / 2) / total, h * c / total, "scatter", 2)
        d.update(
            equal_units=True,
            xlim=[-0.15, 1.15],
            ylim=[-0.14, 1.03],
            labels=[
                [*xy, k]
                for xy, k in zip(
                    [(-0.04, -0.025), (0.98, -0.025), (0.47, 1.0)], job["series"]
                )
            ],
            hide_ticks=True,
            muted=[1],
        )
        result["vertices_left_right_top"] = job["series"]
    elif mode in ("radar", "parallel", "polar"):
        if mode == "polar":
            theta = np.deg2rad(col(job["degrees"]))
            radii = [col(job["radius"])]
            top = max(radii[0])
            if top <= 0 or min(radii[0]) < 0:
                raise ValueError("Use nonnegative radii")
        else:
            fields = job["features"]
            z = np.column_stack([col(k) for k in fields])
            lo, hi = np.array(job["ranges"], float).T
            if (
                len(fields) < 3
                or len(lo) != len(fields)
                or np.any(hi <= lo)
                or (z < lo).any()
                or (z > hi).any()
            ):
                raise ValueError("Specify enclosing feature ranges")
            radii = (z - lo) / (hi - lo)
            theta = np.pi / 2 - np.arange(len(fields)) * 2 * np.pi / len(fields)
            top = 1
            result["ranges"] = dict(zip(fields, job["ranges"]))
        if mode == "parallel":
            xx = np.arange(1, len(fields) + 1)
            d.update(
                categories=fields, xlim=[0.8, len(fields) + 0.2, 1], ylim=[-0.04, 1.04]
            )
            p.segments("Axes", [[(v, 0), (v, 1)] for v in xx])
            for i, v in enumerate(radii):
                p.trace(f"Row {i + 1}", xx, v, "line_symbol")
        else:
            angles = theta if mode == "radar" else np.linspace(0, 2 * np.pi, 121)
            guides = [
                [(0, 0), (top * np.cos(t), top * np.sin(t))]
                for t in (theta if mode == "radar" else angles[::15])
            ]
            for f in [0.25, 0.5, 0.75, 1]:
                guides.append(
                    [
                        (f * top * np.cos(t), f * top * np.sin(t))
                        for t in np.r_[angles, angles[0]]
                    ]
                )
            p.segments("Grid", guides)
            d.update(
                equal_units=True,
                xlim=[-top * 1.35, top * 1.35, top * 0.5],
                ylim=[-top * 1.3, top * 1.3, top * 0.5],
                muted=[0],
                hide_ticks=mode == "radar",
            )
            if mode == "radar":
                d["labels"] = [
                    [1.1 * np.cos(t) - 0.07, 1.1 * np.sin(t) + 0.06, k]
                    for k, t in zip(fields, theta)
                ]
            for i, v in enumerate(radii):
                x, y = v * np.cos(theta), v * np.sin(theta)
                if mode == "radar":
                    x, y = np.r_[x, x[0]], np.r_[y, y[0]]
                p.trace(f"Trace {i + 1}", x, y, "line_symbol")
    elif mode == "sankey":
        # Two-stage flows. Stacking offsets are conserved independently at each end.
        src, dst, w = (col(job[k]) for k in ("from", "to", "weight"))
        if min(w) <= 0:
            raise ValueError("Positive flows required")
        ends = []
        d.update(labels=[], fills=[], hide_ticks=True, xlim=[-0.25, 1.25])
        for side, keys in enumerate((src, dst)):
            start = 0
            offsets = {}
            for t in np.unique(keys):
                offsets[t] = start
                value = w[keys == t].sum()
                d["labels"].append(
                    [
                        1.015 if side else -0.21,
                        start + value / 2 + 0.025 * w.sum(),
                        job.get("nodes", {}).get(f"{t:g}", f"{t:g}"),
                    ]
                )
                start += value + 0.055 * w.sum()
            ends.append(offsets)
        x = np.linspace(0, 1, 61)
        for a, b, v in zip(src, dst, w):
            l, r = ends[0][a], ends[1][b]
            y = l + (r - l) * x * x * (3 - 2 * x)
            index = int(np.searchsorted(np.unique(src), a))
            d["fills"].append(p.trace(f"{a:g} to {b:g}", x, y + v, group=index))
            p.trace("Base", x, y, group=index)
            ends[0][a] += v
            ends[1][b] += v
        result["total"] = w.sum()
    else:
        raise ValueError("Unknown analysis")
    return [p.finish()], result
