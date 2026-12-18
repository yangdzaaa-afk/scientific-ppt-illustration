# SPDX-License-Identifier: MIT
"""Explicit, offline transformations. No automatic selection of models or windows."""

import numpy as np


def increasing(x):
    if not np.all(np.diff(x) > 0):
        raise ValueError("Require strictly increasing coordinates")


def positive(v):
    if type(v) not in (int, float) or not np.isfinite(v) or v <= 0:
        raise ValueError("Expected a positive finite number")
    return v


def bet(job, col, graph):
    x = col(job["relative_pressure"])
    uptake = col(job["uptake_mmol_g"])
    a, b = job["range"]
    if not 0 < a < b < 1:
        raise ValueError("Choose an explicit BET interval within (0,1)")
    mask = (x >= a) & (x <= b)
    x, v = x[mask], uptake[mask]
    increasing(x)
    if len(x) < 3 or min(v) <= 0:
        raise ValueError("Need three positive adsorption measurements")
    y = x / ((1 - x) * v)
    slope, intercept = np.polynomial.polynomial.polyfit(x, y, 1)[::-1]
    if min(intercept, slope) <= 0 or np.ptp(y) == 0:
        raise ValueError("Unsupported BET fit, check interval and adsorption branch")
    fit = slope * x + intercept
    vm = 1 / (slope + intercept)
    c = 1 + slope / intercept
    xm = 1 / (1 + np.sqrt(c))
    info = dict(
        slope=slope,
        intercept=intercept,
        C=c,
        monolayer_mmol_g=vm,
        r2=1 - np.sum((fit - y) ** 2) / np.sum((y - y.mean()) ** 2),
        points=len(x),
        monolayer_pressure=xm,
        pressure_in_window=bool(x[0] <= xm <= x[-1]),
        rouquerol_increasing=bool(np.all(np.diff(v * (1 - x)) > 0)),
    )
    if "cross_section_nm2" in job:
        area = vm * 602.214076 * positive(job["cross_section_nm2"])
        if info["pressure_in_window"] and info["rouquerol_increasing"]:
            info["area_m2_g"] = area
        else:
            info["warning"] = "Area withheld. Review pressure interval."
    graph(
        "",
        job.get("axes", ["Relative pressure", "BET ordinate (g/mmol)"]),
        x,
        {"Observed": y, "BET fit": fit},
        ["scatter", "line"],
    )
    return info


def eis(job, col, graph):
    from scipy.optimize import least_squares

    f = col(job["frequency"])
    sign = job["imaginary"]
    if (
        sign not in ("Im", "-Im")
        or min(f) <= 0
        or len(f) < 5
        or not (np.all(np.diff(f) > 0) or np.all(np.diff(f) < 0))
    ):
        raise ValueError(
            "Require Im or -Im and at least five ordered positive frequencies in Hz"
        )
    z = col(job["real"]) + (1j if sign == "Im" else -1j) * col(job["imag"])
    keys = {
        "Rs+(Rct||C)": ["Rs", "Rct", "C"],
        "Rs+(Rct||CPE)": ["Rs", "Rct", "Q", "alpha"],
    }.get(job["circuit"])
    if not keys or set(job["initial"]) != set(keys):
        raise ValueError("Supply circuit and matching initial values in SI")
    init = [positive(job["initial"][k]) for k in keys]
    upper = np.full(len(keys), np.inf)
    if len(keys) == 4:
        if init[-1] > 1:
            raise ValueError("Require 0 < alpha <= 1")
        upper[-1] = 0

    def predict(a):
        rs, rct, q, *alpha = np.exp(a)
        return rs + 1 / (1 / rct + q * (2j * np.pi * f) ** (alpha[0] if alpha else 1))

    def residual(a):
        dz = predict(a) - z
        return np.r_[dz.real, dz.imag]

    res = least_squares(
        residual, np.log(init), bounds=(-np.inf, upper), max_nfev=5000, x_scale="jac"
    )
    if not res.success or np.linalg.matrix_rank(res.jac) < len(keys):
        raise ValueError("EIS fit failed or locally rank deficient")
    fit = predict(res.x)
    dz = z - fit
    graph(
        "",
        job.get("axes", ["Z′ (Ω)", "−Z″ (Ω)"]),
        z.real,
        {"Observed": -z.imag, "Fit": -fit.imag},
        ["scatter", "line"],
        reference=fit.real,
    )
    graph(
        "_residual",
        ["Frequency (Hz)", "Residual (Ω)"],
        f,
        {"Real": dz.real, "Imaginary": dz.imag},
        x_scale="log10",
    )
    return dict(
        parameters=dict(zip(keys, np.exp(res.x).tolist(), strict=True)),
        complex_rmse_ohm=float(np.mean(abs(dz) ** 2) ** 0.5),
        condition=float(np.linalg.cond(res.jac)),
        at_bounds=res.active_mask.tolist(),
    )


def wavelet(job, col, graphs):
    k = col(job["k"])
    increasing(k)
    dk = k[1] - k[0]
    weight = job["kweight"]
    order = job["order"]
    lo, hi, n = job["r_grid"]
    if (
        len(k) < 16
        or min(k) < 0
        or not np.allclose(np.diff(k), dk, rtol=1e-6, atol=1e-12)
        or type(weight) != int
        or not 0 <= weight <= 3
        or type(order) != int
        or not 2 <= order <= 200
        or type(n) != int
        or not 2 <= n <= 2048
        or n * len(k) > 2000000
        or len(k) > 65536
        or not 0 < lo < hi < np.pi / (2 * dk)
    ):
        raise ValueError("Check uniform k, weight, order, R sampling and Nyquist limit")
    # Positive-frequency Cauchy filters with unit gain at omega=2R.
    size = 1 << (2 * len(k) - 1).bit_length()
    omega = 2 * np.pi * np.fft.fftfreq(size, d=dk)
    bins = omega > 0
    if lo < omega[1] / 2:
        raise ValueError("R below first nonzero Fourier bin")
    spectrum = np.fft.fft(col(job["chi"]) * k**weight, n=size)
    filtered = np.zeros_like(spectrum)
    out = np.empty((n, len(k)))
    for i, r in enumerate(np.linspace(lo, hi, n)):
        q = omega[bins] / (2 * r)
        filtered[bins] = spectrum[bins] * np.exp(order * (np.log(q) - q + 1))
        out[i] = np.abs(np.fft.ifft(filtered)[: len(k)])
    if not np.isfinite(out).all() or not out.any():
        raise ValueError("Empty or invalid transform")
    graphs.append(
        (
            "",
            [],
            out,
            dict(
                kind="contour",
                xymap=[k[0], k[-1], lo, hi],
                axes=job.get("axes", ["k (Å⁻¹)", "R (Å)"]),
                fill_only=True,
            ),
        )
    )
    return dict(
        kernel="Cauchy, peak-normalized modulus, zero padding",
        fft_size=size,
        phase_corrected=False,
    )


def specialize(job, col, graph, graphs):
    mode = job["mode"]
    if mode == "bet":
        return bet(job, col, graph)
    if mode == "eis_fit":
        return eis(job, col, graph)
    if mode == "wt_exafs":
        return wavelet(job, col, graphs)
    if mode != "xrd_waterfall":
        raise ValueError("Unsupported transformation")
    x = col(job["x"])
    increasing(x)
    fields = job["series"]
    if (
        not isinstance(fields, list)
        or len(set(fields)) != len(fields)
        or len(fields) < 2
        or job["x"] in fields
    ):
        raise ValueError("Supply distinct intensity columns")
    offsets = {k: i * positive(job["offset"]) for i, k in enumerate(fields)}
    graph(
        "",
        job.get("axes", ["2 Theta (°)", "Intensity (a.u.)"]),
        x,
        {k: col(k) + v for k, v in offsets.items()},
    )
    return dict(vertical_offsets=offsets)
