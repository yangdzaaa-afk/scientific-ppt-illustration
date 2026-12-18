# SPDX-License-Identifier: MIT
# pseudo_voigt_area adapted from OriginSci fitting.py, Copyright (c) 2026 Jakiec.
# See ../references/origin-algorithms-license.md.
"""Opt-in analyses and derived plotting coordinates, independent of native rendering."""

import csv
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from origin_native import table
from origin_package import digest


def pseudo_voigt_area(
    x: np.ndarray, area: float, center: float, fwhm: float, eta: float
) -> np.ndarray:
    """Area-normalized Pseudo-Voigt profile: integral over (-inf, +inf) equals `area`."""
    w = fwhm
    sigma = w / (2.0 * np.sqrt(2.0 * np.log(2.0)))
    gauss = (1.0 / (sigma * np.sqrt(2.0 * np.pi))) * np.exp(
        -0.5 * ((x - center) / sigma) ** 2
    )
    gamma = 0.5 * w
    lorentz = (1.0 / np.pi) * (gamma / ((x - center) ** 2 + gamma**2))
    return area * ((1.0 - eta) * gauss + eta * lorentz)


def deconvolve(x, y, spec, baseline=None):
    """Constrained least squares. Scalars freeze parameters, triples give bounds and initial value."""
    from scipy.optimize import least_squares

    if spec["model"] != "pseudo_voigt" or not (
        np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)
    ):
        raise ValueError("Require pseudo_voigt and strictly monotone X")
    if spec["baseline"] == "endpoints":
        baseline = y[0] + (y[-1] - y[0]) * (x - x[0]) / (x[-1] - x[0])
    elif spec["baseline"] == "zero":
        baseline = np.zeros_like(x)
    elif spec["baseline"] != "column" or baseline is None:
        raise ValueError("Choose endpoints, zero or column baseline")
    peaks = spec["peaks"]
    if not peaks:
        raise ValueError("Supply explicit peaks")
    fields = ("area", "center", "fwhm", "eta")
    names = []
    initial = []
    free = []
    lower = []
    upper = []
    for peak in peaks:
        name = peak["name"]
        if (
            not isinstance(name, str)
            or not name.strip()
            or name in names
            or set(peak) != {"name", *fields}
        ):
            raise ValueError("Invalid peak identity or parameters")
        names.append(name)
        for field in fields:
            value = peak[field]
            if isinstance(value, list):
                lo, v, hi = value
                if not lo < hi or not lo <= v <= hi:
                    raise ValueError("Require [lower, initial, upper]")
                free.append(len(initial))
                lower.append(lo)
                upper.append(hi)
            else:
                lo = v = hi = value
            if not all(type(a) in (int, float) and np.isfinite(a) for a in (lo, v, hi)):
                raise ValueError("Non-finite peak parameter")
            if (
                field == "area"
                and lo < 0
                or field == "fwhm"
                and lo <= 0
                or field == "eta"
                and not 0 <= lo <= hi <= 1
                or field == "center"
                and not x.min() <= lo <= hi <= x.max()
            ):
                raise ValueError("Invalid " + field + " range")
            initial.append(v)
    if not 0 < len(free) < len(x):
        raise ValueError(
            "Require more samples than free parameters and at least one free parameter"
        )
    start = np.asarray(initial, dtype=float)

    def unpack(values):
        params = start.copy()
        params[free] = values
        return params.reshape(-1, 4)

    def components(values):
        return np.array([pseudo_voigt_area(x, *p) for p in unpack(values)])

    result = least_squares(
        lambda a: components(a).sum(axis=0) + baseline - y,
        start[free],
        bounds=(lower, upper),
        x_scale="jac",
        max_nfev=5000,
    )
    if not result.success:
        raise ValueError(result.message)
    parts = components(result.x)
    fit = baseline + parts.sum(axis=0)
    info = {
        "parameters": {
            name: dict(zip(fields, row.tolist(), strict=True))
            for name, row in zip(names, unpack(result.x), strict=True)
        },
        "rmse": float(np.sqrt(np.mean((fit - y) ** 2))),
        "rank": int(np.linalg.matrix_rank(result.jac)),
        "free": len(free),
        "at_bounds": result.active_mask.tolist(),
    }
    return baseline, parts, fit, info


def derive(job, names, data):
    mode = job["mode"]

    def col(k):
        if names.count(k) != 1:
            raise ValueError(f"Missing or ambiguous column {k}")
        return data[:, names.index(k)]

    result = {}
    graphs = []
    if mode in ("free_energy", "dos", "pdos", "bands"):
        columns = job["paths" if mode == "free_energy" else "series"]
        if (
            not isinstance(columns, list)
            or not columns
            or len(set(columns)) != len(columns)
        ):
            raise ValueError("Provide distinct series names")
    if mode == "bands" and np.any(np.diff(col(job["distance"])) < 0):
        raise ValueError("Use a continuous non-decreasing band distance")

    def graph(suffix, axes, x, ys, styles=None, reference=None, **options):
        if (
            not isinstance(axes, list)
            or len(axes) != 2
            or not all(isinstance(a, str) and a.strip() for a in axes)
        ):
            raise ValueError("Supply both axis titles with units")
        styles = styles or ["line"] * len(ys)
        h = ["X", *ys]
        values = np.column_stack([x, *ys.values()])
        if not np.isfinite(values).all() or len(set(h)) != len(h):
            raise ValueError("Invalid derived table")
        curves = [
            {"x": "X", "y": y, "kind": k} for y, k in zip(ys, styles, strict=True)
        ]
        if reference is not None:
            h.append("Reference")
            curves[-1]["x"] = "Reference"
            values = np.column_stack([values, reference])
        graphs.append((suffix, h, values, dict(axes=axes, curves=curves, **options)))

    if mode == "peaks":
        x, y = col(job["x"]), col(job["y"])
        base, parts, total, result = deconvolve(
            x,
            y,
            job,
            col(job["baseline_column"]) if job["baseline"] == "column" else None,
        )
        series = {"Observed": y, "Fit": total, "Baseline": base}
        for peak, values in zip(job["peaks"], parts, strict=True):
            series["Peak " + peak["name"]] = base + values
        graph(
            "",
            job["axes"],
            x,
            series,
            ["scatter"] + ["line"] * (len(series) - 1),
            reverse_x=job.get("reverse_x", False),
        )
        graph(
            "_residual",
            [job["axes"][0], job["residual_axis"]],
            x,
            {"Observed - fit": y - total, "Zero": np.zeros_like(y)},
            legend="hide",
            reverse_x=job.get("reverse_x", False),
        )
    elif mode == "parity":
        x, y = col(job["actual"]), col(job["predicted"])
        residual = y - x
        a, b = min(x.min(), y.min()), max(x.max(), y.max())
        if a == b:
            raise ValueError("Constant parity range")
        # Independent X coordinates keep the reference line ordered.
        ref = np.linspace(a, b, len(x))
        graph(
            "",
            job["axes"],
            x,
            {"Predictions": y, "Identity": ref},
            ["scatter", "line"],
            reference=ref,
        )
        graph(
            "_residual",
            [job["axes"][0], job["residual_axis"]],
            x,
            {"Prediction - actual": residual, "Zero": np.zeros_like(x)},
            ["scatter", "line"],
            legend="hide",
        )
        result = {
            "mae": float(np.mean(abs(residual))),
            "rmse": float(np.mean(residual**2) ** 0.5),
        }
    elif mode == "pca":
        fields = job["features"]
        if (
            len(set(fields)) != len(fields)
            or len(fields) < 2
            or len(data) < 3
            or type(job["standardize"]) is not bool
        ):
            raise ValueError(
                "Require unique features, at least 3 rows and explicit standardization choice"
            )
        a = np.column_stack([col(k) for k in fields])
        means = a.mean(axis=0)
        a -= means
        scale = a.std(axis=0, ddof=1) if job["standardize"] else np.ones(len(fields))
        if np.any(scale == 0):
            raise ValueError("Constant feature")
        a /= scale
        if np.linalg.matrix_rank(a) < 2:
            raise ValueError("Need two independent components")
        _, s, v = np.linalg.svd(a, full_matrices=False)
        v = v[:2]
        v *= np.sign(v[np.arange(2), np.argmax(abs(v), axis=1)])[:, None]
        scores = a @ v.T
        fractions = s[:2] ** 2 / np.sum(s**2)
        graph(
            "",
            [f"PC{i + 1} ({f:.1%})" for i, f in enumerate(fractions)],
            scores[:, 0],
            {"Scores": scores[:, 1]},
            ["scatter"],
            legend="hide",
        )
        result = {
            "mean": means.tolist(),
            "scale": scale.tolist(),
            "components": v.tolist(),
            "variance_ratio": fractions.tolist(),
        }
    elif mode == "free_energy":
        x = col(job["step"])
        if np.any(np.diff(x) <= 0):
            raise ValueError("Steps must be increasing")
        span = job["half_width"]
        if not 0 < span < np.diff(x).min() / 2:
            raise ValueError("Invalid plateau width")
        xx = np.column_stack((x - span, x + span)).ravel()
        graph("", job["axes"], xx, {k: np.repeat(col(k), 2) for k in job["paths"]})
    elif mode in ("dos", "pdos", "bands"):
        energy = col(job["energy"]) if mode != "bands" else None
        ef = job.get("fermi", 0)
        if type(ef) not in (float, int) or not np.isfinite(ef):
            raise ValueError("Invalid reference energy")
        curves = {k: col(k) for k in job["series"]}
        if mode == "bands":
            graph(
                "",
                job["axes"],
                col(job["distance"]),
                {k: v - ef for k, v in curves.items()},
                max_ticks=6,
            )
        else:
            graph("", job["axes"], energy - ef, curves)
        result = {"energy_subtracted": ef}
    else:
        raise ValueError("Unknown analysis")
    return graphs, result


def analyze(config, folder):
    if folder.exists():
        raise FileExistsError(folder)
    cfg = json.loads(config.read_text(encoding="utf-8-sig"))
    folder.parent.mkdir(exist_ok=True, parents=True)
    report = {}
    panels = []
    with TemporaryDirectory(dir=folder.parent) as tmp:
        root = Path(tmp)
        for job in cfg["jobs"]:
            key = job["id"]
            if (
                not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,60}", key)
                or key.lower() in report
            ):
                raise ValueError("Unique short job ID required")
            path = config.parent / job["source"]
            sha = digest(path.read_bytes())
            names, data = table(
                path,
                {
                    k: job[k]
                    for k in ("delimiter", "encoding", "sheet", "header_row")
                    if k in job
                },
            )
            graphs, info = derive(job, names, data)
            if digest(path.read_bytes()) != sha:
                raise ValueError("Source changed")
            report[key.lower()] = {"input": job, "source_sha256": sha, "results": info}
            for suffix, headers, values, panel in graphs:
                stem = key + suffix
                filename = stem + ".csv"
                with (root / filename).open("x", encoding="utf-8", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(headers)
                    writer.writerows(values)
                if "colors" in job and not suffix:
                    if len(job["colors"]) != len(panel["curves"]):
                        raise ValueError("One color per curve required")
                    panel["colors"] = job["colors"]
                panels.append(dict(id=stem, source=filename, **panel))
        if not panels:
            raise ValueError("Empty analysis")
        for filename, obj in (
            ("analysis", report),
            ("request", {"figures": [{"panels": panels}]}),
        ):
            (root / (filename + ".json")).write_text(
                json.dumps(obj, indent=2, allow_nan=False, ensure_ascii=False),
                encoding="utf-8",
            )
        shutil.copytree(root, folder)
