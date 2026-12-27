# SPDX-License-Identifier: MIT
"""Measured spectra, true-condition trajectories and calibrated maps. No implicit fits."""

import csv
from io import StringIO
from pathlib import Path

import numpy as np
from origin_algorithms import resolve_strict_col_index
from origin_distributions import Panel, linear_matrix_axis, matrix
from origin_package import digest


def monotone(values):
    delta = np.diff(values)
    return np.all(delta > 0) or np.all(delta < 0)


def uniform(values):
    delta = np.diff(values)
    return (len(delta) > 0 and monotone(values)
            and np.allclose(delta, delta[0], rtol=1e-7, atol=0)
            and linear_matrix_axis(values if delta[0] > 0 else values[::-1]))


def window(x, lo, hi):
    """Two interpolation stencils and interior indices on the observed abscissa."""
    if not x[0] <= lo < hi <= x[-1]:
        raise ValueError("Band must lie within the measured coordinate range")
    left = np.searchsorted(x, lo, side="right") - 1
    right = np.searchsorted(x, hi, side="left")
    if right - left < 2 or len(np.unique(x[(lo <= x) & (x <= hi)])) < 3:
        raise ValueError("At least three measured positions required per band")
    xx = x[left : right + 1]
    t = np.array(xx, dtype=float, copy=True)
    t[0], t[-1] = lo, hi
    return slice(left, right + 1), xx, t


def window_signal(x, t, y, baseline):
    """Keep observations intact, interpolating only the requested boundaries."""
    raw = np.array(y, dtype=float, copy=True)
    raw[0], raw[-1] = np.interp(t[[0, -1]], x, y)
    if baseline == "endpoints":
        u = (t - t[0]) / (t[-1] - t[0])
        raw -= raw[0] * (1 - u) + raw[-1] * u
    return raw


def area_uncertainty(x, t, baseline, sigma):
    """Linear trapezoid and baseline weights refer to actual independent measurements."""
    weights = np.diff(t) / 2
    weights = np.r_[weights, 0] + np.r_[0, weights]
    if baseline == "endpoints":
        weights[[0, -1]] -= (t[-1] - t[0]) / 2
    # Propagate endpoint interpolation back onto the source samples. This
    # includes covariance induced by reusing both samples in the baseline.
    for i, j in ((0, 1), (-1, -2)):
        fraction = (t[i] - x[i]) / (x[j] - x[i])
        weights[j] += weights[i] * fraction
        weights[i] *= 1 - fraction
    return float(np.linalg.norm(weights * sigma))


def band_metrics(x, t, y, baseline, polarity, sigma):
    raw = window_signal(x, t, y, baseline)
    area = np.sum(np.diff(t) * (raw[1:] + raw[:-1]) * 0.5)
    result = {"signed_area": float(area)}
    if sigma is not None:
        result["area_se"] = area_uncertainty(x, t, baseline, sigma)
    result.update(peak_location(x, t, y, raw, polarity))
    return result


def peak_location(x, t, y, raw, polarity):
    signal = raw if polarity == "positive" else -raw
    height = signal.max()
    tolerance = 16 * np.finfo(float).eps * np.max(abs(y))
    ties = np.flatnonzero(np.isclose(signal, height, rtol=1e-12, atol=tolerance))
    if height <= tolerance or np.ptp(signal) <= tolerance:
        status = "no_contrast"
    elif len(ties) > 1:
        status = "tied_extrema"
    elif ties[0] in (0, len(t) - 1):
        status = "window_boundary"
    else:
        status = "resolved"
    result = dict(status=status, position=None)
    if status == "resolved":
        i = ties[0]
        # A rounded instrument export may repeat the peak coordinate. Nearest
        # distinct samples bound resolution, never a zero-width interval.
        before = np.searchsorted(x, x[i], side="left") - 1
        after = np.searchsorted(x, x[i], side="right")
        result.update(
            position=float(t[i]),
            signed_height=float(raw[i]),
            sampling_interval=[
                float((x[before] + x[i]) / 2),
                float((x[i] + x[after]) / 2),
            ],
        )
    elif status == "tied_extrema":
        result["tied_positions"] = t[ties].tolist()
    return result


def _conditions(job):
    names = job["series"]
    axes = job["axes"]
    condition = job["condition_axis"]
    if (
        not isinstance(axes, list)
        or len(axes) != 2
        or not all(isinstance(a, str) and a.strip() for a in [*axes, condition])
    ):
        raise ValueError("Give spectral axes and condition_axis with units")
    if (
        not isinstance(names, list)
        or len(names) < 2
        or len(set(names)) != len(names)
        or not all(isinstance(s, str) and s.strip() for s in names)
    ):
        raise ValueError("Supply distinct spectrum columns")
    q = np.asarray(job["conditions"], float)
    if (
        type(job.get("heatmap", True)) != bool
        or type(job.get("reverse_x", False)) != bool
    ):
        raise ValueError("heatmap and reverse_x must be boolean")
    if q.shape != (len(names),) or not np.isfinite(q).all() or not np.ptp(q):
        raise ValueError(
            "One finite condition per spectrum, with at least two distinct values"
        )
    return q


def operando(job, col):
    q = _conditions(job)
    names, axes, condition = job["series"], job["axes"], job["condition_axis"]
    if job["x"] in names:
        raise ValueError("Supply distinct spectrum columns")
    x = np.asarray(col(job["x"]), float)
    y = np.array([col(name) for name in names], float)
    if (
        len(x) < 2
        or not monotone(x)
        or y.shape != (len(names), len(x))
        or not np.isfinite(x).all()
        or not np.isfinite(y).all()
    ):
        raise ValueError("Use finite spectra on a strictly monotone shared X axis")

    # Preserve the original measured data and acquisition sequence.
    curves = [{"x": job["x"], "y": name, "kind": "line"} for name in names]
    raw = {
        "axes": axes,
        "curves": curves,
        "reverse_x": job.get("reverse_x", bool(x[0] > x[-1])),
        "legend": "auto",
    }
    graphs = [("", [job["x"], *names], np.column_stack((x, y.T)), raw)]
    result = {"series": names, "conditions": q.tolist(), "map": "disabled"}
    if "map_duplicates" in job:
        raise ValueError("Shared coordinates must be strictly monotone")
    if "map_grid" in job:
        if not job.get("heatmap", True):
            raise ValueError("map_grid conflicts with heatmap false")
        graphs.append(_interpolated_map(job, [(x, v, None) for v in y], q))
        result.update(
            map="linear_interpolation_no_extrapolation", map_grid=job["map_grid"]
        )
    elif job.get("heatmap", True):
        if uniform(x) and uniform(q):
            ix = np.argsort(x)
            iq = np.argsort(q)
            graphs.append(
                matrix(
                    [axes[0], condition],
                    y[np.ix_(iq, ix)],
                    x[ix],
                    q[iq],
                    "_map",
                    heatmap=True,
                    reverse_x=raw["reverse_x"],
                )
            )
            result["map"] = "ascending_measured_grid"
        else:
            result["map"] = "omitted_nonuniform_or_repeated_coordinates"
    if "bands" not in job:
        return graphs, result

    baseline = job.get("baseline")
    if baseline not in ("zero", "endpoints", "column"):
        raise ValueError("Declare baseline zero, endpoints or column")
    if "sigma" in job and "sigma_columns" in job:
        raise ValueError("Specify scalar sigma or sigma_columns")
    sigma = None
    if "sigma" in job:
        if type(job["sigma"]) not in (int, float):
            raise ValueError("Use a finite nonnegative scalar sigma")
        sigma = np.full(y.shape, float(job["sigma"]))
    if "sigma_columns" in job:
        sigma = np.array([col(k) for k in job["sigma_columns"]], float)
    if sigma is not None and (
        sigma.shape != y.shape or not np.isfinite(sigma).all() or np.any(sigma < 0)
    ):
        raise ValueError(
            "Supply a finite nonnegative standard uncertainty per observation"
        )
    if baseline == "column":
        y = y - np.asarray(col(job["baseline_column"]), float)
        if not np.isfinite(y).all():
            raise ValueError("Nonfinite supplied baseline")

    rows = [(x, v, None if sigma is None else sigma[j]) for j, v in enumerate(y)]
    _bands(job, q, rows, result, graphs)
    return graphs, result


def _bands(job, q, rows, result, graphs):
    axes, condition, baseline = job["axes"], job["condition_axis"], job["baseline"]
    bands = job["bands"]
    labels = [b["name"] for b in bands]
    if (
        not labels
        or len(set(labels)) != len(labels)
        or not all(isinstance(v, str) and v.strip() for v in labels)
    ):
        raise ValueError("Supply distinct nonempty band names")
    area_axis = job.get("area_axis", f"{axes[1]} × {axes[0]}")
    areas = Panel([condition, area_axis])
    positions = Panel([condition, job.get("position_axis", axes[0])])
    result["bands"] = {}
    result["baseline"] = baseline
    result["uncertainty_model"] = (
        "Independent intensity errors. X and any external baseline fixed. Endpoint reuse included."
        if rows[0][2] is not None
        else "No intensity uncertainty supplied"
    )
    result["position_resolution"] = (
        "Sample midpoint interval only. No statistical position uncertainty estimated."
    )
    for i, band in enumerate(bands):
        k = band["name"]
        polarity = band.get("polarity", "positive")
        if polarity not in ("positive", "negative"):
            raise ValueError("Band polarity must be positive or negative")
        values = []
        for x, y, sigma in rows:
            order = slice(None, None, -1 if x[0] > x[-1] else 1)
            sl, xx, t = window(x[order], *band["range"])
            values.append(
                band_metrics(
                    xx,
                    t,
                    y[order][sl],
                    baseline,
                    polarity,
                    None if sigma is None else sigma[order][sl],
                )
            )
        result["bands"][k] = values
        areas.trace(k, q, [v["signed_area"] for v in values], "scatter", i)
        resolved = [
            (value, v["position"])
            for value, v in zip(q, values)
            if v["position"] is not None
        ]
        if resolved:
            positions.trace(k, *zip(*resolved), kind="scatter", group=i)
    if rows[0][2] is not None:
        # Append after all XY pairs so Panel.trace keeps its pair indexing.
        # Error plots get their colours from the associated native XY series.
        areas.options.pop("drawing")
        for i, name in enumerate(labels):
            header = f"area_se_{i}"
            areas.headers.append(header)
            areas.columns.append([v["area_se"] for v in result["bands"][name]])
            areas.options["curves"][i]["yerr"] = header
    for panel, suffix in ((areas, "_area"), (positions, "_position")):
        if panel.columns:
            panel.options["legend"] = (
                "auto" if len(panel.options["curves"]) > 1 else "hide"
            )
            graphs.append(panel.finish(suffix))


def _source_xy(path, job):
    content = path.read_bytes()
    header = job.get("header", True)
    if type(header) != bool or "header_row" in job:
        raise ValueError("Use header true or false for independent CSV files")
    reader = csv.reader(
        StringIO(content.decode(job.get("encoding", "utf-8-sig")), newline=""),
        delimiter=job.get("delimiter", ","),
        strict=True,
    )
    rows = list(reader)
    if len(rows) < 2 + int(header):
        raise ValueError("Each CSV needs at least two measured pairs")
    labels = rows.pop(0) if header else [""] * len(rows[0])
    try:
        ix, iy = (resolve_strict_col_index(labels, job[key]) for key in ("x", "y"))
        if ix == iy:
            raise ValueError("Select distinct X and Y columns")
        x, y = np.asarray([(row[ix], row[iy]) for row in rows], float).T
    except (TypeError, IndexError, KeyError, ValueError) as exc:
        raise ValueError("Select distinct numeric X and Y columns in each CSV") from exc
    if (
        not np.isfinite(x).all()
        or not np.isfinite(y).all()
        or x[0] == x[-1]
        or (np.any(np.diff(x) < 0) and np.any(np.diff(x) > 0))
    ):
        raise ValueError("Use finite spectra with monotone, nonconstant X")
    return x, y, digest(content)


def _interpolated_map(job, rows, q):
    grid = job["map_grid"]
    if (
        not isinstance(grid, list)
        or len(grid) != 3
        or type(grid[2]) != int
        or grid[2] < 2
        or any(type(v) not in (int, float) or not np.isfinite(v) for v in grid[:2])
    ):
        raise ValueError("map_grid requires [start, stop, integer count >= 2]")
    lo, hi, n = grid
    if not all(x.min() <= lo < hi <= x.max() for x, _, _ in rows):
        raise ValueError("map_grid must stay within the measured overlap")
    if not uniform(q):
        raise ValueError("map_grid requires monotone equally spaced conditions")
    target = np.linspace(lo, hi, n)
    z = []
    for i in np.argsort(q):
        x, y, _ = rows[i]
        if x[0] > x[-1]:
            x, y = x[::-1], y[::-1]
        if not monotone(x):
            if job.get("map_duplicates") != "mean":
                raise ValueError(
                    "Repeated X in heatmap requires explicit map_duplicates mean"
                )
            x, starts, counts = np.unique(x, return_index=True, return_counts=True)
            y = np.add.reduceat(y, starts) / counts
        z.append(np.interp(target, x, y, left=np.nan, right=np.nan))
    return matrix(
        [job["axes"][0], job["condition_axis"]],
        z,
        target,
        np.sort(q),
        "_map",
        heatmap=True,
        reverse_x=job.get("reverse_x", bool(rows[0][0][0] > rows[0][0][-1])),
    )


def operando_sources(job, base):
    """Keep each input on its native grid. Interpolate only the requested matrix."""
    q = _conditions(job)
    names = job["series"]
    sources = job["sources"]
    if (
        "source" in job
        or not isinstance(sources, list)
        or len(sources) != len(names)
        or not all(isinstance(p, str) and p.strip() for p in sources)
    ):
        raise ValueError("Provide exactly one CSV path per series")
    if "map_grid" in job and not job.get("heatmap", True):
        raise ValueError("map_grid conflicts with heatmap false")
    if "map_duplicates" in job and (
        "map_grid" not in job or job["map_duplicates"] != "mean"
    ):
        raise ValueError("map_duplicates mean applies only to a requested map_grid")
    if "bands" in job and (
        job.get("baseline") not in ("zero", "endpoints") or "sigma_columns" in job
    ):
        raise ValueError(
            "Independent files support zero or endpoints baseline and optional scalar sigma"
        )
    sigma = job.get("sigma")
    if "sigma" in job and (
        type(sigma) not in (int, float) or not np.isfinite(sigma) or sigma < 0
    ):
        raise ValueError("Use a finite nonnegative scalar sigma")
    raw = Panel(job["axes"])
    rows, sha, metadata = [], {}, []
    paths = [Path(base) / p for p in sources]
    for name, path in zip(names, paths):
        x, y, sha[name] = _source_xy(path, job)
        rows.append((x, y, None if sigma is None else np.full_like(y, sigma)))
        raw.trace(name, x, y)
        metadata.append(
            {
                "series": name,
                "rows": len(x),
                "distinct_x": len(np.unique(x)),
                "first_x": float(x[0]),
                "last_x": float(x[-1]),
                "sha256": sha[name],
            }
        )
    # Panel.trace assigns each independent line its own color slot.  With
    # explicit native grouping the group palette owns those same slots;
    # do not let this internal identity map masquerade as an authored drawing.
    if (job.get("group_curves") in ("require", "auto")
            and raw.options.get("drawing") == {"groups": list(range(len(names)))}):
        del raw.options["drawing"]
    raw.options.update(
        legend="auto",
        reverse_x=job.get("reverse_x", bool(rows[0][0][0] > rows[0][0][-1])),
    )
    graphs = [raw.finish()]
    info = {
        "series": names,
        "conditions": q.tolist(),
        "sources": metadata,
        "map": "omitted_independent_grids" if job.get("heatmap", True) else "disabled",
    }
    if "map_grid" in job:
        graphs.append(_interpolated_map(job, rows, q))
        info.update(
            map="linear_interpolation_no_extrapolation",
            map_grid=job["map_grid"],
            map_duplicates=job.get("map_duplicates", "reject"),
        )
    if "bands" in job:
        _bands(job, q, rows, info, graphs)
    if any(digest(p.read_bytes()) != sha[name] for p, name in zip(paths, names)):
        raise ValueError("Source changed")
    return graphs, info, sha
