# SPDX-License-Identifier: MIT
"""Explicit DRT, attribution and replicate analyses for Origin XY output."""

from math import comb

import numpy as np


def positive(value, name):
    if type(value) not in (int, float) or not np.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be positive and finite")
    return value


def drt(job, col, graph):
    """Debye integral over ln(tau), trapezoid quadrature, optional complex Huber IRLS."""
    from scipy.optimize import nnls

    f = col(job["frequency"])
    sign = job["imaginary"]
    if (
        sign not in ("Im", "-Im")
        or len({job["real"], job["imag"], job["frequency"]}) != 3
    ):
        raise ValueError("Declare Im or -Im and three distinct EIS columns")
    if (
        not 12 <= len(f) <= 20000
        or np.any(f <= 0)
        or not (np.all(np.diff(f) > 0) or np.all(np.diff(f) < 0))
    ):
        raise ValueError(
            "Supply 12–20000 strictly monotonic positive frequencies in Hz"
        )
    z = col(job["real"]) + (1j if sign == "Im" else -1j) * col(job["imag"])
    if not np.isfinite(f).all() or not np.isfinite(z).all() or np.all(z.imag >= 0):
        raise ValueError(
            "Need a finite capacitive response. Verify imaginary sign and EIS units"
        )
    points = job.get("points", 81)
    if type(points) != int or not 12 <= points <= 256:
        raise ValueError("Specify 12–256 relaxation grid points")
    omega = 2 * np.pi * f
    low, high = job.get("tau_seconds", [1 / float(max(omega)), 1 / float(min(omega))])
    if not positive(low, "lower time") < positive(high, "upper time"):
        raise ValueError("Increasing tau bounds required")
    tau = np.geomspace(low, high, points)
    dt = (np.log(high) - np.log(low)) / (points - 1)
    q = np.full(points, dt)
    q[[0, -1]] *= 0.5
    inductance = job.get("series_inductance", False)
    if type(inductance) != bool:
        raise ValueError("series_inductance must be boolean")
    a = np.column_stack([q / (1 + 1j * omega[:, None] * tau), np.ones(len(f))])
    if inductance:
        a = np.column_stack([a, 1j * omega / max(omega)])
    alpha = positive(job["alpha"], "DRT roughness penalty")
    rough = np.diff(np.eye(points), n=2, axis=0) / dt**2
    penalty = np.pad(rough * np.sqrt(dt * alpha), ((0, 0), (0, a.shape[1] - points)))
    weight = np.ones(len(z))
    cutoff = positive(job["huber_ohm"], "Huber cutoff") if "huber_ohm" in job else None
    for iteration in range(60):
        b = a * weight[:, None]
        target = z * weight
        solution, _ = nnls(
            np.vstack([b.real, b.imag, penalty]),
            np.r_[target.real, target.imag, np.zeros(len(penalty))],
            maxiter=20 * a.shape[1],
        )
        fit = a @ solution
        residual = z - fit
        if not cutoff:
            break
        new = np.sqrt(cutoff / np.maximum(cutoff, abs(residual)))
        if np.max(np.abs(new - weight)) < 1e-6:
            break
        weight = new
    else:
        raise ValueError(
            "Huber weights did not converge. Review outliers and threshold"
        )
    density = solution[:points]
    rp = float(q @ density)
    if rp <= 0:
        raise ValueError("No resolved capacitive component")
    graph(
        "",
        job.get("axes", ["Relaxation time (s)", "γ(ln τ) (Ω)"]),
        tau,
        {"DRT": density},
        x_scale="log10",
        legend="hide",
    )
    graph(
        "_nyquist",
        ["Z′ (Ω)", "−Z″ (Ω)"],
        z.real,
        {"Observed": -z.imag, "DRT fit": -fit.imag},
        ["scatter", "line"],
        reference=fit.real,
    )
    graph(
        "_residual",
        ["Frequency (Hz)", "Residual (Ω)"],
        f,
        {"Real": residual.real, "Imaginary": residual.imag},
        x_scale="log10",
    )
    return {
        "rs_ohm": float(solution[points]),
        "rp_ohm": rp,
        "series_inductance_H": float(solution[-1] / max(omega)) if inductance else None,
        "complex_rmse_ohm": float(np.sqrt(np.mean(np.abs(residual) ** 2))),
        "roughness": float(dt * np.sum((rough @ density) ** 2)),
        "iterations": iteration + 1,
        "downweighted_rows_1based": (np.flatnonzero(weight < 1 - 1e-6) + 1).tolist(),
        "edge_mass_fraction": float(q[[0, -1]] @ density[[0, -1]] / rp),
        "tau_seconds": [float(low), float(high)],
        "points": points,
        "max_density_tau_s": float(tau[np.argmax(density)]),
    }


def exact_shap(predict, samples, background):
    """Enumerate interventional coalitions for a trusted scalar prediction function."""
    x = np.asarray(samples, float)
    ref = np.asarray(background, float)
    if (
        x.ndim != 2
        or ref.ndim != 2
        or not len(x)
        or not len(ref)
        or ref.shape[1] != x.shape[1]
        or not np.isfinite(x).all()
        or not np.isfinite(ref).all()
    ):
        raise ValueError("Finite feature matrices of the same width required")
    n, p = x.shape
    if not 1 <= p <= 12 or n * len(ref) * (1 << p) > 2000000:
        raise ValueError(
            "Exact SHAP budget exceeded. Use verified precomputed attributions"
        )
    masks = np.arange(1 << p)
    values = np.empty((len(masks), n))
    for mask in masks:
        batch = np.where(
            (mask & (1 << np.arange(p))) != 0, x[:, None, :], ref[None, :, :]
        ).reshape(-1, p)
        out = np.asarray(predict(batch), float)
        if out.shape != (len(batch),) or not np.isfinite(out).all():
            raise ValueError("Select one scalar model output per row")
        values[mask] = out.reshape(n, len(ref)).mean(axis=1)
    phi = np.empty_like(x)
    for i in range(p):
        off = masks[masks & (1 << i) == 0]
        w = np.array([1 / (p * comb(p - 1, int(m).bit_count())) for m in off])
        phi[:, i] = w @ (values[off + (1 << i)] - values[off])
    return phi, values[0], values[-1]


def fields_of(job, key):
    fields = job[key]
    if (
        not isinstance(fields, list)
        or len(fields) < 2
        or any(not isinstance(f, str) or not f.strip() for f in fields)
        or len(set(fields)) != len(fields)
    ):
        raise ValueError(f"Supply at least two distinct {key}")
    return fields


def shap_analysis(job, col, graph, graphs):
    fields = fields_of(job, "features")
    if len(fields) > 256:
        raise ValueError("Maximum 256 features")
    x = np.column_stack([col(k) for k in fields])
    if len(x) < 2 or not np.isfinite(x).all():
        raise ValueError("Require finite samples")
    method = job["method"]
    pred = col(job["prediction"])
    if method == "linear":

        def vector(key):
            if set(job[key]) != set(fields):
                raise ValueError(f"{key} must match feature names")
            return np.array([job[key][k] for k in fields], float)

        coeff = vector("coefficients")
        means = vector("background_mean")
        phi = (x - means) * coeff
        base = float(job["intercept"]) + means @ coeff
    elif method == "provided":
        keys = job["contributions"]
        if set(keys) != set(fields) or len(set(keys.values())) != len(fields):
            raise ValueError("Map each feature to one SHAP column")
        phi = np.column_stack([col(keys[k]) for k in fields])
        base = col(job["base_column"])
    else:
        raise ValueError("Specify linear or provided SHAP values")
    err = np.abs(base + phi.sum(axis=1) - pred)
    if not np.isfinite(err).all() or not np.allclose(
        base + phi.sum(axis=1), pred, rtol=1e-6, atol=1e-8
    ):
        raise ValueError(
            "SHAP additivity failed. Verify model version and output units"
        )
    means = np.mean(abs(phi), axis=0)
    order = np.argsort(-means, kind="stable")
    top = job.get("top", min(6, len(order)))
    if type(top) != int or not 2 <= top <= min(12, len(order)):
        raise ValueError("Choose 2–12 features within the ranking")
    rows = []
    curves = []
    headers = []
    for rank, i in enumerate(order[:top], 1):
        # Spread points only in the categorical direction inside narrow value bins.
        v = phi[:, i]
        levels = np.full(len(x), top + 1 - rank, dtype=float)
        bins = np.round((v - v.min()) / (np.ptp(v) or 1) * 40)
        for label in np.unique(bins):
            ix = np.flatnonzero(bins == label)
            if len(ix) > 1:
                span = min(0.28, 0.045 * (len(ix) - 1))
                levels[ix] += np.linspace(-span, span, len(ix))
        rows.extend([v, levels])
        headers.extend([f"phi{rank}", f"level{rank}"])
        curves.append(
            {
                "x": headers[-2],
                "y": headers[-1],
                "name": f"{top + 1 - rank}  {fields[i]}",
                "kind": "scatter",
            }
        )
    axes = job["axes"]
    if (
        not isinstance(axes, list)
        or len(axes) != 2
        or not all(isinstance(s, str) and s.strip() for s in axes)
    ):
        raise ValueError("Give SHAP units and feature axis")
    graphs.append(
        ("", headers, np.column_stack(rows), {"axes": axes, "curves": curves})
    )
    if "dependence" in job:
        i = fields.index(job["dependence"])
        graph(
            "_dependence",
            [job["feature_axis"], axes[0]],
            x[:, i],
            {"Attribution": phi[:, i]},
            ["scatter"],
            legend="hide",
        )
    return {
        "method": method,
        "max_additivity_error": float(np.max(err)),
        "ranking": [
            {"feature": fields[i], "mean_abs_shap": float(means[i])} for i in order
        ],
        "displayed_top_to_bottom": [fields[i] for i in order[:top]],
    }


def replicate_ci(job, col, graphs):
    from scipy.stats import t

    keys = fields_of(job, "replicates")
    conf = job["confidence"]
    if job["x"] in keys or type(conf) not in (float, int) or not 0 < conf < 1:
        raise ValueError("Require independent replicate columns and 0 < confidence < 1")
    x = col(job["x"])
    if not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)):
        raise ValueError("Require strictly ordered abscissa")
    y = np.column_stack([col(k) for k in keys])
    mean = y.mean(axis=1)
    half = (
        y.std(axis=1, ddof=1)
        / np.sqrt(len(keys))
        * t.ppf((1 + conf) / 2, len(keys) - 1)
    )
    values = np.column_stack([x, mean, half])
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite confidence bounds")
    axes = job["axes"]
    if (
        not isinstance(axes, list)
        or len(axes) != 2
        or not all(isinstance(s, str) and s.strip() for s in axes)
    ):
        raise ValueError("Give both axis titles")
    graphs.append(
        (
            "",
            ["X", "Mean", "HalfCI"],
            values,
            {
                "axes": axes,
                "curves": [
                    {
                        "x": "X",
                        "y": "Mean",
                        "yerr": "HalfCI",
                        "name": f"Mean ({conf:.3%} CI)",
                        "kind": "line_symbol",
                    }
                ],
            },
        )
    )
    return {"replicates": len(keys), "df": len(keys) - 1, "pointwise_confidence": conf}


def advanced(job, col, graph, graphs):
    if job["mode"] == "drt":
        return drt(job, col, graph)
    if job["mode"] == "shap":
        return shap_analysis(job, col, graph, graphs)
    return replicate_ci(job, col, graphs)
