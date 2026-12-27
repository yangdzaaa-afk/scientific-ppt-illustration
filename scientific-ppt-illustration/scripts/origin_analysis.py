# SPDX-License-Identifier: MIT
# pseudo_voigt_area adapted from OriginSci fitting.py, Copyright (c) 2026 Jakiec.
# See ../references/origin-algorithms-license.md.
"""Opt-in analyses and derived plotting coordinates, independent of native rendering."""

import csv
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from origin_native import check_workbook_readings, table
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


def shirley(x, y):
    """Iterative, endpoint-constrained background with trapezoidal integration."""
    if len(x) < 5 or not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)):
        raise ValueError(
            "Shirley requires a monotonic spectrum and two background endpoints"
        )
    ds = np.abs(np.diff(x))
    base = y[0] + (y[-1] - y[0]) * (x - x[0]) / (x[-1] - x[0])
    scale = float(np.ptp(y))
    for _ in range(200):
        r = y - base
        integral = np.r_[0, np.cumsum((r[1:] + r[:-1]) * 0.5 * ds)]
        if not np.isfinite(integral[-1]) or integral[-1] <= 1e-12 * scale * ds.sum():
            raise ValueError("No positive peak area for Shirley background")
        new = y[0] + (y[-1] - y[0]) * integral / integral[-1]
        if np.max(abs(new - base)) <= 1e-8 * scale:
            return new
        base = new
    raise ValueError("Shirley iteration did not converge. Review endpoints.")


def _area_design(unit_profiles, free, ties, names, background):
    """Linear response to each independently varied area, at fixed current shapes.

    Each area is fixed, free, or affine in one earlier area's root. A satellite
    tied to a root contributes its entire scaled unit-area profile to that
    column. Additive offsets belong to the prediction, not the derivative.
    """
    roots = [idx for idx in free if idx % 4 == 0]
    k = len(roots)
    base = 0 if background is None else background.shape[1]
    info = {'free_area_roots': [names[idx // 4] for idx in roots],
            'free_area_directions': k, 'joint_background_columns': base,
            'scope': 'Local sampled unit-area responses at the fitted shapes; '
                     'full column rank does not establish practical resolution, chemical identity or uniqueness.'}
    if not k:
        return info | {'sampled_area_rank': 0}
    owners = {idx: (i, 1.) for i, idx in enumerate(roots)}
    for target, parent, factor, _ in ties:
        if target % 4 == 0 and parent in owners:
            j, gain = owners[parent]
            owners[target] = j, gain * factor
    design = np.zeros((unit_profiles.shape[1], k + base))
    for idx, (j, gain) in owners.items():
        design[:, j] += gain * unit_profiles[idx // 4]
    if base:
        design[:, k:] = background
    if not np.isfinite(design).all():
        raise ValueError('Peak response exceeds finite precision; cannot certify component areas')
    # Same rank in exact arithmetic for strictly positive per-sample sigma.
    # Normalize columns, not peak separation or instrument resolution: use
    # only the usual float64 matrix-rank tolerance, not a subjective cutoff.
    scales = np.max(np.abs(design), axis=0)
    scaled = design / np.where(scales > 0, scales, 1.)
    singular = np.linalg.svd(scaled, compute_uv=False)
    tol = singular[0] * max(scaled.shape) * np.finfo(scaled.dtype).eps
    rank = int(np.count_nonzero(singular > tol))
    # Apply the *same* absolute tolerance when subtracting the background
    # subspace, instead of two dimension/scale-dependent rank cutoffs.
    background_rank = int(np.count_nonzero(np.linalg.svd(scaled[:, k:], compute_uv=False) > tol)) if base else 0
    area_rank = rank - background_rank
    if area_rank < k:
        raise ValueError(
            f'Peak areas are not independently identifiable on the supplied samples '
            f'(sampled area rank {area_rank}/{k}, free roots: {", ".join(info["free_area_roots"])}). '
            'A good total fit does not determine the separate areas; no component breakdown is published. '
            'Use only investigator-justified ties, fixed parameters, or a separately declared envelope model.'
        )
    return info | {'sampled_area_rank': area_rank,
                   'scaled_design_smin_over_smax': float(singular[-1] / singular[0])}


def deconvolve(x, y, spec, baseline=None, sigma=None):
    """Constrained least squares. Scalars freeze parameters, triples give bounds and initial value."""
    from scipy.optimize import least_squares

    if not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)):
        raise ValueError("Require strictly monotone X")
    design = None
    if sigma is not None and (
        len(sigma) != len(x) or not np.isfinite(sigma).all() or np.any(sigma <= 0)
    ):
        raise ValueError("Standard deviations must be finite and positive")
    if spec["baseline"] == "joint_polynomial":
        degree = spec["degree"]
        if type(degree) != int or not 0 <= degree <= 3:
            raise ValueError("Joint polynomial degree must be 0–3")
        design = np.polynomial.chebyshev.chebvander(
            2 * (x - x.min()) / np.ptp(x) - 1, degree
        )
        baseline = np.zeros_like(x, dtype=float)
    elif spec["baseline"] == "endpoints":
        baseline = y[0] + (y[-1] - y[0]) * (x - x[0]) / (x[-1] - x[0])
    elif spec["baseline"] == "zero":
        baseline = np.zeros_like(x)
    elif spec["baseline"] == "shirley":
        baseline = shirley(x, y)
    elif spec["baseline"] == "polynomial":
        degree = spec["degree"]
        mask = np.zeros(len(x), dtype=bool)
        for lo, hi in spec["windows"]:
            part = (x >= lo) & (x <= hi)
            if not lo < hi or not part.any() or (part & mask).any():
                raise ValueError("Use populated, non-overlapping baseline windows")
            mask |= part
        if type(degree) != int or not 0 <= degree <= 3 or mask.sum() <= degree + 1:
            raise ValueError("Supply enough background points for degree 0-3")
        baseline = np.polynomial.Polynomial.fit(x[mask], y[mask], degree)(x)
    elif spec["baseline"] != "column" or baseline is None:
        raise ValueError(
            "Choose shirley, polynomial, endpoints, zero or column baseline"
        )
    peaks = spec["peaks"]
    if not peaks:
        raise ValueError("Supply explicit peaks")
    models = []
    keys = []
    names = []
    initial = []
    free = []
    lower = []
    upper = []
    ties = []
    bounds = []
    for peak in peaks:
        model = peak.get("model", spec.get("model"))
        if model not in (
            "gaussian",
            "lorentzian",
            "pseudo_voigt",
            "voigt",
            "split_gaussian",
        ):
            raise ValueError("Specify a supported model for every peak")
        models.append(model)
        fields = (
            "area",
            "center",
            "fwhm",
            {"voigt": "lorentz_fwhm", "split_gaussian": "right_fwhm"}.get(model, "eta"),
        )
        keys.append(fields)
        peak = dict(peak)
        peak.pop("model", None)
        if model in ("gaussian", "lorentzian"):
            if "eta" in peak:
                raise ValueError("eta applies to pseudo_voigt only")
            peak["eta"] = int(model == "lorentzian")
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
            if isinstance(value, dict):
                parent = value.get("tie")
                if parent not in names[:-1] or set(value) - {"tie", "scale", "offset"}:
                    raise ValueError("Tie to an earlier peak with matching parameter")
                i = names.index(parent)
                if field not in keys[i]:
                    raise ValueError("Incompatible tied parameters")
                src = i * 4 + keys[i].index(field)
                factor = value.get("scale", 1)
                offset = value.get("offset", 0)
                if (
                    not all(
                        type(a) in (float, int) and np.isfinite(a)
                        for a in (factor, offset)
                    )
                    or factor <= 0
                ):
                    raise ValueError("Require positive finite scale and finite offset")
                ties.append((len(initial), src, factor, offset))
                lo, v, hi = [factor * a + offset for a in bounds[src]]
            elif isinstance(value, list):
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
                or field in ("fwhm", "lorentz_fwhm", "right_fwhm")
                and lo <= 0
                or field == "eta"
                and not 0 <= lo <= hi <= 1
                or field == "center"
                and not x.min() <= lo <= hi <= x.max()
            ):
                raise ValueError("Invalid " + field + " range")
            initial.append(v)
            bounds.append((lo, v, hi))
    count = len(free) + (design.shape[1] if design is not None else 0)
    if not 0 < count < len(x):
        raise ValueError(
            "Require more samples than free parameters and at least one free parameter"
        )
    start = np.asarray(initial, dtype=float)

    def unpack(values):
        params = start.copy()
        params[free] = values[: len(free)]
        for idx, source, factor, offset in ties:
            params[idx] = params[source] * factor + offset
        return params.reshape(-1, 4)

    def components(values, *, unit_area=False):
        from scipy.special import voigt_profile

        curves = []
        for model, p in zip(models, unpack(values), strict=True):
            if unit_area:
                p = p.copy()
                p[0] = 1.
            if model == "split_gaussian":
                area, mu, left, right = p
                width = np.where(x <= mu, left, right)
                curves.append(
                    pseudo_voigt_area(
                        x, area * 2 * width / (left + right), mu, width, 0
                    )
                )
            elif model == "voigt":
                area, mu, g, lw = p
                curves.append(
                    area * voigt_profile(x - mu, g / np.sqrt(8 * np.log(2)), lw / 2)
                )
            else:
                curves.append(pseudo_voigt_area(x, *p))
        return np.array(curves)

    def background(a):
        return design @ a[len(free) :] if design is not None else baseline

    def objective(a):
        delta = components(a).sum(axis=0) + background(a) - y
        return delta if sigma is None else delta / sigma

    guess = start[free]
    area_info = None
    if not any(idx % 4 == 0 for idx in free):
        area_info = _area_design(None, free, ties, names, design)
    elif all(idx % 4 == 0 for idx in free):
        # The supplied shape profiles cannot move. Refuse an invariant ambiguity
        # before optimization, independent of initial area guesses.
        area_info = _area_design(components(guess, unit_area=True), free, ties, names, design)
    if design is not None:
        coeff = np.linalg.lstsq(design, y - components(guess).sum(axis=0), rcond=None)[
            0
        ]
        guess = np.r_[guess, coeff]
        lower.extend([-np.inf] * len(coeff))
        upper.extend([np.inf] * len(coeff))
    loss = spec.get("loss", "linear")
    if loss not in ("linear", "soft_l1", "huber"):
        raise ValueError("Unsupported loss")
    scale = spec.get("loss_scale", 1 if loss == "linear" else None)
    if type(scale) not in (int, float) or not np.isfinite(scale) or scale <= 0:
        raise ValueError("Declare positive loss_scale")
    result = least_squares(
        objective,
        guess,
        loss=loss,
        f_scale=scale,
        bounds=(lower, upper),
        x_scale="jac",
        max_nfev=5000,
    )
    if not result.success:
        raise ValueError(result.message)
    if area_info is None:
        # Equal starting shapes need not remain equal: do not reject a model on
        # starting guesses when it actually allows shape parameters to vary.
        area_info = _area_design(components(result.x, unit_area=True), free, ties, names, design)
    parts = components(result.x)
    baseline = background(result.x)
    fit = baseline + parts.sum(axis=0)
    info = {
        "parameters": {
            name: dict(zip(fields, row.tolist(), strict=True))
            for name, fields, row in zip(names, keys, unpack(result.x), strict=True)
        },
        "models": dict(zip(names, models, strict=True)),
        "rmse": float(np.sqrt(np.mean((fit - y) ** 2))),
        "area_identifiability": area_info,
        "rank_basis": "Local optimizer Jacobian; full numerical rank is not experimental identification.",
        "rank": int(np.linalg.matrix_rank(result.jac)),
        "free": count,
        "loss": loss,
        "joint_chebyshev": result.x[len(free) :].tolist(),
        "free_order": [[names[j // 4], keys[j // 4][j % 4]] for j in free]
        + [["background", i] for i in range(count - len(free))],
        "reduced_chi_square": float(np.sum(result.fun**2) / (len(x) - count))
        if sigma is not None
        and loss == "linear"
        and np.linalg.matrix_rank(result.jac) == count
        else None,
        "at_bounds": result.active_mask.tolist(),
    }
    if info["rank"] < count:
        info["warning"] = "Rank-deficient fit. Do not assign unique component areas."
    return baseline, parts, fit, info


def derive(job, names, data, *, rrde_config=None, eis_headers=None, rrde_headers=None, fe_points=None, cdl_headers=None, dos_headers=None, mott_headers=None):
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

    if mode == "exafs_ft":
        from exafs_fourier import transform
        return graphs,transform(job,col,graph)
    if mode == "peaks":
        from xps_source_identity import fit_candidate, fit_binding
        axis_basis = fit_binding(job) if fit_candidate(job) else None
        x, y = col(job["x"]), col(job["y"])
        base, parts, total, result = deconvolve(
            x,
            y,
            job,
            col(job["baseline_column"]) if job["baseline"] == "column" else None,
            col(job["sigma_column"]) if "sigma_column" in job else None,
        )
        if axis_basis:
            result["xps_fit_axis"] = {**axis_basis, "source_order":"ascending" if x[-1]>x[0] else "descending"}
        series = {"Observed": y, "Fit": total, "Baseline": base}
        residuals = {"Observed - fit": y - total}
        if "reference_column" in job:
            reference = col(job["reference_column"])
            series["Reference fit"] = reference
            residuals["Observed - ref"] = y - reference
            result["reference_rmse"] = float(np.mean((y - reference) ** 2) ** 0.5)
        residuals["Zero"] = np.zeros_like(y)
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
            residuals,
            legend="auto" if "reference_column" in job else "hide",
            reverse_x=job.get("reverse_x", False),
        )
    elif mode in ("drt", "shap", "replicate_ci"):
        from origin_advanced import advanced

        result = advanced(job, col, graph, graphs, eis_headers=eis_headers)
    elif mode in (
        "xrd_waterfall",
        "wt_exafs",
        "bet",
        "eis_fit",
        "gitt_diffusion",
        "spectral_metrics",
    ):
        from origin_special import specialize

        result = specialize(job, col, graph, graphs, eis_headers=eis_headers)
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
    elif mode in ("dos","pdos"):
        from dos_coordinates import values
        energy,series,contract=values(job,col,dos_headers)
        graph("",job["axes"],energy,series)
        result={"energy_subtracted":contract["fermi_in_source_units"],"dos_coordinates":contract}
    elif mode == "bands":
        ef = job.get("fermi", 0)
        if type(ef) not in (float, int) or not np.isfinite(ef):
            raise ValueError("Invalid reference energy")
        curves = {k: col(k) for k in job["series"]}
        graph(
            "",
            job["axes"],
            col(job["distance"]),
            {k: v - ef for k, v in curves.items()},
            max_ticks=6,
        )
        result = {"energy_subtracted": ef}
    else:
        if mode == "sisso":
            from origin_sisso import sisso

            return sisso(job, col)
        if mode == "operando":
            from origin_operando import operando

            return operando(job, col)
        from origin_measurements import MODES, measure

        if mode in MODES:
            return graphs, measure(job, col, graph, graphs, rrde_config=rrde_config, rrde_headers=rrde_headers, fe_points=fe_points, cdl_headers=cdl_headers,mott_headers=mott_headers,mott_names=names)
        from origin_screening import MODES as MODELS
        from origin_screening import evaluate

        if mode in MODELS:
            return graphs, evaluate(job, col, graph, graphs)
        from origin_electronic import MODES as ELECTRONIC
        from origin_electronic import electronic

        if mode in ELECTRONIC:
            return electronic(job, col)
        from origin_distributions import distributions

        return distributions(job, col)
    return graphs, result


_DELIMITED = {".csv", ".tsv", ".txt"}


def _text_column_pairs(spec):
    """Return (analysis field, source header), without a position-based fallback."""
    if isinstance(spec, list):
        pairs = [(v, v) for v in spec]
    elif isinstance(spec, dict):
        pairs = list(spec.items())
    else:
        raise ValueError("Use a list of source headers or {analysis_field: source_header} for text columns")
    if not pairs or any(not isinstance(v, str) or not v.strip() for row in pairs for v in row):
        raise ValueError("Supply nonempty named text-table columns")
    if any(len({row[i].strip() for row in pairs}) != len(pairs) for i in (0, 1)):
        raise ValueError("Use distinct analysis fields and distinct source headers")
    return pairs


def _text_selection_options(path, job):
    """Normalize once for the reader and the neighboring-job table cache."""
    header_at = job.get("header_row", 1)
    if type(header_at) is not int or header_at < 1:
        raise ValueError("header_row is a positive one-based record number")
    if "sheet" in job or job.get("missing", "reject") != "reject":
        raise ValueError("Text analysis projection has no worksheets or missing-value imputation")
    first, last = header_at + 1, None
    if "rows" in job:
        region = job["rows"]
        if (not isinstance(region, list) or len(region) != 2
                or any(type(v) is not int for v in region)
                or not header_at < region[0] < region[1]):
            raise ValueError("rows must select at least two data records after the header (inclusive, one-based)")
        first, last = region
    delim = job.get("delimiter", "," if path.suffix.lower() == ".csv" else "\t")
    if not isinstance(delim, str) or len(delim) != 1 or delim in "\r\n":
        raise ValueError("Use a single delimiter character for a projected text table")
    encoding = job.get("encoding", "utf-8-sig")
    if not isinstance(encoding, str) or not encoding:
        raise ValueError("Use a named text encoding")
    return header_at, first, last, delim, encoding


def _project_text_table(path, job):
    """Read numeric cells on the same declared CSV records. No dropping or padding."""
    from itertools import islice
    from math import isfinite

    pairs = _text_column_pairs(job["columns"])
    header_at, first, last, delim, encoding = _text_selection_options(path, job)
    with path.open(encoding=encoding, newline="") as f:
        reader = csv.reader(f, delimiter=delim, strict=True)
        header = next(islice(reader, header_at-1, header_at), None)
        if not header:
            raise ValueError("Selected text-table header was not found")
        # Trim exterior whitespace only; duplicate normalized column names
        # cannot silently bind to the first matching measurement.
        names = [v.strip() for v in header]
        ix = []
        for _, source in pairs:
            name = source.strip()
            if names.count(name) != 1:
                raise ValueError(f"Missing or ambiguous source column: {source}")
            ix.append(names.index(name))
        values = []
        for record, row in enumerate(islice(reader, first-header_at-1,
                                            None if last is None else last-header_at), first):
            if len(row) != len(header):
                raise ValueError(f"Record {record} has a different field count; do not infer column alignment")
            selected = []
            for index in ix:
                try:
                    number = float(row[index])
                except (ValueError, TypeError):
                    number = float("nan")
                if not isfinite(number):
                    raise ValueError(f"Missing, non-numeric or nonfinite value in selected column {header[index]!r} at record {record}")
                selected.append(number)
            values.append(selected)
    if len(values) < 2 or last is not None and len(values) != last-first+1:
        raise ValueError("The requested data records must exist and include at least two rows")
    return [name for name, _ in pairs], np.asarray(values, dtype=float)


def read_source(path, job):
    from analysis_handoff import check_job_selection
    check_job_selection(job,path)
    if job["mode"] == "sisso":
        if "columns" in job:
            raise ValueError("SISSO binds its own numeric fields and sample IDs; do not supply a separate columns projection")
        from origin_sisso import read_sisso

        return read_sisso(path, job)
    if re.fullmatch(r"\.chik[123]", path.suffix.lower()):
        if "columns" in job:
            raise ValueError("Demeter exports have a dedicated k/chi contract, not a delimited table projection")
        if job["mode"] != "wt_exafs" or job["k"] != "k" or job["chi"] != "chi":
            raise ValueError("Demeter export requires wt_exafs with k and chi columns")
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            header = "".join(line for line in f if line.startswith("#"))
        m = re.search(r"Demeter.output_filetype:.*?k\^(\d)\s*\*\s*chi\(k\)", header)
        if (
            not m
            or int(m[1]) != int(path.suffix[-1])
            or job.get("input_weight") != int(m[1])
            or "Column.1: k inverse Angstrom" not in header
        ):
            raise ValueError(
                "Confirm input_weight and k units against the Demeter header and suffix"
            )
        data = np.loadtxt(path, comments="#", encoding="latin1", ndmin=2)
        if data.shape[1] != 3 or len(data) < 16 or not np.isfinite(data).all():
            raise ValueError(
                "Expected a single exported spectrum: k, energy, weighted chi"
            )
        return ["k", "energy", "chi"], data
    if path.suffix.lower() in _DELIMITED:
        if "columns" in job:
            return _project_text_table(path, job)
        if "rows" in job:
            raise ValueError("Use explicit named columns to apply a text-table row interval")
    if "columns" in job:
        import openpyxl

        if path.suffix.lower() != ".xlsx":
            raise ValueError("Use columns with XLSX")
        mapping = job["columns"]
        start, stop = job["rows"]
        if (
            not isinstance(mapping, dict)
            or not mapping
            or any(not k.strip() for k in mapping)
            or any(type(i) != int or i < 1 or i > 16384 for i in mapping.values())
            or len(set(mapping.values())) != len(mapping)
            or type(start) != int
            or type(stop) != int
            or not 1 <= start < stop <= 1048576
        ):
            raise ValueError(
                "Give distinct one-based columns and an inclusive row interval"
            )
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            rows = book[job["sheet"]].iter_rows(
                min_row=start,
                max_row=stop,
                max_col=max(mapping.values()),
                values_only=True,
            )
            columns = list(mapping.values())
            selected = [[row[i - 1] for i in columns] for row in rows]
            check_workbook_readings(selected, job["sheet"], start, columns)
            values = np.asarray(selected, dtype=float)
        finally:
            book.close()
        if len(values) != stop - start + 1 or not np.isfinite(values).all():
            raise ValueError("Missing or non-numeric cell in selected range")
        return list(mapping), values
    return table(
        path,
        {
            k: job[k]
            for k in ("delimiter", "encoding", "sheet", "header_row")
            if k in job
        },
    )


def _table_key(job):
    """Only reuse ordinary input tables with exactly the same column order."""
    if (
        job.get("mode") == "sisso"
        or "sources" in job
        or Path(job.get("source", "")).suffix.lower()
        not in (".xlsx", ".csv", ".tsv", ".txt")
    ):
        return None
    mapping = job.get("columns", {})
    if Path(job["source"]).suffix.lower() in _DELIMITED and "rows" in job and "columns" not in job:
        raise ValueError("Use explicit named columns to apply a text-table row interval")
    if "columns" in job and Path(job["source"]).suffix.lower() in _DELIMITED:
        # Parsing controls must match too; a cache hit must not bypass a
        # required refusal (for example reject vs an unimplemented drop policy).
        return ("text_selection", job["source"], _text_selection_options(Path(job["source"]), job),
                _text_column_pairs(mapping))
    if not isinstance(mapping, dict):
        raise ValueError("Use a mapping of column names to XLSX column numbers")
    options = ("source", "delimiter", "encoding", "sheet", "header_row", "rows")
    return [job.get(k) for k in options], list(mapping.items()), "columns" in job


def _group_requests(options):
    return {k: v for k, v in options.items() if k == "group_curves" or k.endswith("_group_curves")}


def analyze(config, folder):
    if folder.exists():
        raise FileExistsError(folder)
    cfg = json.loads(config.read_text(encoding="utf-8-sig"))
    from analysis_handoff import check_selection
    check_selection(cfg)
    from calibration_contract import settings as calibration_settings
    for job in cfg["jobs"]:
        if job.get("mode")=="exafs_ft":
            from exafs_fourier import settings as ft_settings
            ft_settings(job,cfg)
        if job.get("mode")=="calibration":calibration_settings(job,cfg)
    if "cdl_units" in cfg:
        raise ValueError("Declare cdl_units only on its individual Cdl job, not globally")
    if "correlation_axis_order" in cfg:
        raise ValueError("Specify correlation_axis_order on the individual correlation_2d job")
    if _group_requests(cfg):
        raise ValueError("Specify group_curves on a particular analysis job/panel, not globally")
    folder.parent.mkdir(exist_ok=True, parents=True)
    report = {}
    panels = []
    if "pr_connection" in cfg or any("pr_connection" in j and j.get("mode") != "pr" for j in cfg["jobs"]):
        raise ValueError("Specify pr_connection only on its individual precision-recall job")
    panel_owners = {}  # Whole portable output namespace, independent of the staging filesystem.
    with TemporaryDirectory(dir=folder.parent) as tmp:
        root = Path(tmp)
        last_table = None
        for index, job in enumerate(cfg["jobs"]):
            from dos_coordinates import location as dos_location
            dos_location(job,cfg)
            from mott_coordinates import location as mott_location
            mott_location(job,cfg)
            group_requests = _group_requests(job)
            if any(v not in ("off", "auto", "require") for v in group_requests.values()):
                raise ValueError("group_curves must be auto, require or off")
            if "cdl_units" in job and job["mode"] != "cdl":
                raise ValueError("cdl_units belongs only to a Cdl job")
            if "correlation_axis_order" in job and job["mode"] != "correlation_2d":
                raise ValueError("Specify correlation_axis_order only on a correlation_2d job")
            if "xps_energy" in cfg or "xps_energy" in job and job["mode"] != "peak_track":
                raise ValueError("xps_energy is only supported on an individual XPS peak_track job")
            if job["mode"] == "wt_exafs":
                from wt_exafs_contract import location
                location(cfg)
            if {"dtg", "dtg_axis"}.intersection(cfg) or job["mode"] != "tga" and "dtg" in job:
                raise ValueError("Declare DTG options on their individual TGA job")
            if job["mode"] == "xanes_lcf":
                from xanes_lcf_contract import check_location
                check_location(cfg)
            key = job["id"]
            if (
                not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,60}", key)
                or key.lower() in report
            ):
                raise ValueError("Unique short job ID required")
            if job["mode"] == "operando" and "sources" in job:
                if "columns" in job:
                    raise ValueError("Independent operando files already have explicit X/Y bindings; use one table for a shared columns projection")
                from origin_operando import operando_sources

                graphs, info, sha = operando_sources(job, config.parent)
                path = last_table = None
            else:
                path = config.parent / job["source"]
                sha = digest(path.read_bytes())
                table_key = _table_key(job)
                if last_table and last_table[:2] == (table_key, sha):
                    _, _, names, data = last_table
                else:
                    names, data = read_source(path, job)
                # Keep one unmodified table only while neighboring jobs need it.
                # A single job and the last consumer take no extra copy.
                last_table = None
                if (
                    table_key
                    and index + 1 < len(cfg["jobs"])
                    and table_key == _table_key(cfg["jobs"][index + 1])
                ):
                    last_table = (table_key, sha, names, data)
                    names, data = list(names), data.copy()
                if job["mode"] in ("eis_fit","drt"):
                    from eis_units import UNIT_KEYS, positional_headers
                    if UNIT_KEYS.intersection(cfg):
                        raise ValueError("Specify EIS input units on the particular EIS or DRT job, not globally")
                    graphs, info = derive(job, names, data, eis_headers=positional_headers(job, path))
                elif job["mode"] == "xanes_lcf":
                    from xanes_lcf_contract import source_job, source_receipt
                    selected=source_job(job,path)
                    if path.suffix.lower()==".xlsx":
                        from xps_peak_track import check_workbook_fields
                        try:check_workbook_fields(job,path,names,data,[job["x"]])
                        except ValueError as exc:raise ValueError("XANES LCF energy storage disagrees with a plain numeric energy: "+str(exc).replace("XPS","XANES LCF").replace("binding energies and measurements","incident-energy readings")) from exc
                    graphs,info=derive(selected,names,data)
                    if selected is not job:info["fit_scope"]["worksheet_bindings"]=source_receipt(job,selected)
                elif job["mode"] == "peak_track":
                    from xps_peak_track import AMBIGUOUS, candidate, check_workbook, source_job
                    selected = source_job(job,path)
                    if candidate(selected):
                        from xps_energy_provenance import STATE_KEYS
                        if (AMBIGUOUS|STATE_KEYS|{"xps_energy"}).intersection(cfg):
                            raise ValueError("Declare XPS energy options on their particular comparison job")
                        check_workbook(job,path,names,data)
                    graphs, info = derive(selected,names,data)
                    if path.suffix.lower()==".xlsx" and "xps_comparison" in info:
                        from xps_energy_provenance import workbook_receipt
                        workbook_receipt(job,info)
                elif job["mode"] in ("dos","pdos"):
                    from dos_coordinates import headers
                    graphs,info=derive(job,names,data,dos_headers=headers(job,path))
                elif job["mode"]=="mott":
                    from mott_coordinates import source_headers,check_workbook
                    bound=source_headers(job,path);check_workbook(job,path,names,data,bound)
                    graphs,info=derive(job,names,data,mott_headers=bound)
                elif job["mode"] == "cdl":
                    from eis_units import positional_headers
                    graphs, info = derive(job, names, data, cdl_headers=positional_headers(job, path, technique="Cdl"))
                elif job["mode"] == "peaks":
                    from xps_source_identity import fit_source_job
                    selected = fit_source_job(job, path, cfg, names, data)
                    graphs, info = derive(selected,names,data)
                elif job["mode"] == "rrde":
                    from eis_units import positional_headers
                    graphs, info = derive(job, names, data, rrde_config=cfg, rrde_headers=positional_headers(job, path, technique='RRDE'))
                elif job["mode"]=="tauc" and path.suffix.lower()==".xlsx" and "columns" in job:
                    from spectral_inputs import tauc_inputs
                    tauc_inputs(job,path)  # physical header, not just the worksheet alias
                    graphs,info=derive(job,names,data)
                elif job["mode"] == "tga" and {"mass", "dtg", "dtg_axis"}.intersection(job):
                    from tga_derivative import prepare as prepare_dtg
                    options, readings, workbook = prepare_dtg(job, path, names, data)
                    graphs, info = derive(options, names, readings)
                    if workbook:
                        info["dtg_conditions"]["workbook"] = workbook
                elif job["mode"] in ("nmr","chromatogram"):
                    from peak_window_integrals import source_job
                    options = source_job(job, path, cfg, names, len(data))
                    graphs, info = derive(options, names, data)
                elif job["mode"] == "partial_current" and path.suffix.lower() == ".xlsx":
                    from faradaic_percent import workbook_points
                    points, basis = workbook_points(path, job, names, data)
                    graphs, info = derive(job, names, data, fe_points=points)
                    info["faradaic_efficiency_input"] = basis
                else:
                    options = job
                    if job["mode"] == "arrhenius":
                        from arrhenius_kinetics import source_job
                        options = source_job(job, cfg, path)
                    elif job["mode"] == "reaction_order":
                        from reaction_order_inputs import source_job
                        options = source_job(job, path)
                    elif job["mode"] == "gitt_diffusion":
                        from gitt_pulse_inputs import projected
                        options = projected(job, path)
                    elif job["mode"] == "bet":
                        from bet_monolayer import source_job
                        options = source_job(job, path, names, len(data), cfg)
                    graphs, info = derive(options, names, data)
            if job["mode"] == "wt_exafs":
                from wt_exafs_contract import executed_conditions

                info["transform_conditions"] = executed_conditions(info)
            if "reference_matrix" in job:
                if job["mode"] != "wt_exafs":
                    raise ValueError("Matrix reference applies to WT only")
                from origin_special import compare_matrix

                info["comparison"] = compare_matrix(job, config.parent, graphs[0], info["transform_conditions"])
            if path is not None and digest(path.read_bytes()) != sha:
                raise ValueError("Source changed")
            report[key.lower()] = {"input": job, "source_sha256": sha, "results": info}
            if path is not None and path.suffix.lower() in _DELIMITED and "columns" in job:
                header_at = job.get("header_row", 1)
                first = job["rows"][0] if "rows" in job else header_at+1
                report[key.lower()]["input_projection"] = {
                    "columns": dict(_text_column_pairs(job["columns"])),
                    "header_record": header_at, "first_record": first,
                    "last_record": first+len(data)-1, "rows": len(data),
                    "order": "original CSV record order", "missing": "reject",
                }
            for suffix, headers, values, panel in graphs:
                stem = key + suffix
                filename = stem + ".csv"
                folded = stem.casefold()  # The next Origin batch also requires case-insensitively distinct panel IDs.
                if folded in panel_owners:
                    previous_job, previous_file = panel_owners[folded]
                    raise ValueError(f"Portable panel/CSV name collision: {previous_job!r} generated {previous_file!r}; "
                                     f"{key!r} generated {filename!r}. Choose distinct job IDs; no automatic renaming.")
                panel_owners[folded] = (key, filename)
                with (root / filename).open("x", encoding="utf-8", newline="") as f:
                    writer = csv.writer(f)
                    if headers:
                        writer.writerow(headers)
                    writer.writerows(values)
                palette = job.get(f"{suffix[1:]}_colors" if suffix else "colors")
                if palette is not None:
                    count = len(headers) if panel.get("kind") in ("box", "violin", "raincloud") else len(panel.get("curves", []))
                    if not count or len(palette) != count:
                        raise ValueError("One color per curve required")
                    panel["colors"] = palette
                elif len(panel.get("curves", [])) > 1 and job["mode"] in (
                    "drt",
                    "shap",
                    "peaks",
                ):
                    panel["series"] = [
                        f"{key}/{curve.get('name', curve['y'])}"
                        for curve in panel["curves"]
                    ]
                for key_style in (
                    "tick_direction", "minor_ticks", "max_ticks", "symbol_pt",
                    "tick_length_pt", "text_bold", "legend_pt", "major_tick_pt", "minor_tick_pt",
                ):
                    if key_style in job:
                        panel[key_style] = job[key_style]
                if panel.get("kind") == "contour":
                    if "scale_groups" in cfg and not suffix:
                        info["matrix_range"] = [float(np.min(values)), float(np.max(values))]
                    for key_style in ("levels", "level_minors", "color_scale"):
                        if key_style in job:
                            panel[key_style] = job[key_style]
                prefix = suffix[1:] + "_" if suffix else ""
                group_key = prefix + "group_curves"
                if group_key in group_requests:
                    from origin_series import check_line_group_palette, line_group_enabled
                    mode = group_requests.pop(group_key)
                    if mode != "off" and (cfg.get("series_styles") or
                            any(prefix + name in job for name in ("curve_styles", "template", "drawing"))):
                        raise ValueError(f"{stem}: cannot combine analysis grouping with unbound panel style, template or drawing instructions")
                    panel["group_curves"] = mode
                    curves = panel.get("curves", ())
                    try:
                        eligible = line_group_enabled(panel, ((c.get("kind") or panel.get("kind", "line"),
                                                                "yerr" in c) for c in curves))
                        if eligible and "colors" in panel:
                            check_line_group_palette(panel["colors"])
                    except ValueError as error:
                        raise ValueError(f"{stem}: {error}") from error
                    report[key.lower()].setdefault("group_requests", []).append({
                        "panel": stem, "mode": mode, "status": "requested_not_created" if eligible else
                        "disabled" if mode == "off" else "ineligible_independent"})
                panels.append(dict(id=stem, source=filename, **panel))
            if group_requests:
                raise ValueError(f"{key}: no generated panel for {', '.join(sorted(group_requests))}")
        if not panels:
            raise ValueError("Empty analysis")
        if "scale_groups" in cfg:
            from scientific_scales import apply_matrix_scales, scale_groups

            apply_matrix_scales(scale_groups(cfg["scale_groups"]), panels, report, root)
        request = {
            k: cfg[k]
            for k in (
                "purpose",
                "learn_pages",
                "learn_graph",
                "learn_layer",
                "embed_fonts",
                "publication_pt",
                "consistent_style",
                "layout_defaults",
                "project",
                "profile",
                "journal",
                "request",
                "palette",
                "series_colors",
                "paginate",
                "max_panels",
            )
            if k in cfg
        }
        # The prepared request lives in another directory. Keep external references valid.
        for key in ("learn_from", "preset", "style_source"):
            if key in cfg:
                request[key] = str((config.parent / cfg[key]).resolve())
        if "font_devices" in cfg:
            request["font_devices"] = [
                str((config.parent / p).resolve()) for p in cfg["font_devices"]
            ]
        request["figures"] = [{"panels": panels}]
        if any("series" in p for p in panels):
            request.setdefault("palette", {"mode": "auto"})
        for filename, obj in (
            ("analysis", report),
            ("request", request),
        ):
            (root / (filename + ".json")).write_text(
                json.dumps(obj, indent=2, allow_nan=False, ensure_ascii=False),
                encoding="utf-8",
            )
        if folder.exists():
            raise FileExistsError(folder)
        root.rename(folder)
