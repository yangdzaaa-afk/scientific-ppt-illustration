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
    existing = job.get("input_weight", 0)
    kernel = job.get("kernel", "cauchy")
    lo, hi, n = job["r_grid"]
    if (
        len(k) < 16
        or min(k) < 0
        or not np.allclose(np.diff(k), dk, rtol=1e-6, atol=1e-12)
        or type(weight) != int
        or not 0 <= weight <= 3
        or type(existing) != int
        or not 0 <= existing <= weight
        or type(n) != int
        or not 2 <= n <= 2048
        or n * len(k) > 2000000
        or len(k) > 65536
        or not 0 <= lo < hi < np.pi / (2 * dk)
    ):
        raise ValueError(
            "Check uniform k, existing and target weights, R grid and Nyquist limit"
        )
    limit = job.get("output_columns", len(k))
    if type(limit) != int or not 2 <= limit <= len(k):
        raise ValueError("output_columns must select existing k samples")
    size = 1 << (2 * len(k) - 1).bit_length()
    spectrum = np.fft.fft(col(job["chi"]) * k ** (weight - existing), n=size)
    if kernel == "cauchy":
        order = job["order"]
        if "width" in job or type(order) != int or not 2 <= order <= 200:
            raise ValueError("Supply Cauchy order 2–200")
        omega = 2 * np.pi * np.fft.fftfreq(size, d=dk)
        if lo < omega[1] / 2:
            raise ValueError("R below first nonzero Fourier bin")
        freq = omega[1 : size // 2]
    elif kernel == "morlet":
        width = positive(job["width"])
        if "order" in job:
            raise ValueError("order is only for Cauchy")
        # Lag zero first. Padding to >=2N-1 prevents circular overlap on retained columns.
        lag = (
            np.r_[
                np.arange(len(k)),
                np.zeros(size - 2 * len(k) + 1),
                np.arange(1 - len(k), 0),
            ]
            * dk
        )
    else:
        raise ValueError("Choose cauchy or morlet")
    out = np.empty((n, limit))
    grid = np.linspace(lo, hi, n)
    batch = max(1, min(8, n, 16384 // size))
    for i in range(0, n, batch):
        r = grid[i : i + batch, None]
        if kernel == "morlet":
            u = r * lag
            filt = np.fft.fft(np.exp(2j * u - 0.5 * (u / width) ** 2), axis=1)
            filt *= dk * np.sqrt(r) / (width * np.sqrt(2 * np.pi))
        else:
            q = freq / (2 * r)
            filt = np.zeros((len(r), size))
            filt[:, 1 : size // 2] = np.exp(order * (np.log(q) - q + 1))
        out[i : i + len(r)] = np.abs(np.fft.ifft(filt * spectrum, axis=1)[:, :limit])
    if not np.isfinite(out).all() or not out.any():
        raise ValueError("Empty or invalid transform")
    graphs.append(
        (
            "",
            [],
            out,
            dict(
                kind="contour",
                xymap=[k[0], k[limit - 1], lo, hi],
                axes=job.get("axes", ["k (Å⁻¹)", "R (Å)"]),
                fill_only=True,
            ),
        )
    )
    return dict(
        kernel=kernel,
        fft_size=size,
        phase_corrected=False,
        input_weight=existing,
        applied_weight=weight - existing,
        input_samples=len(k),
        output_columns=limit,
    )


def compare_matrix(job, base, graph):
    """Compare only declared, coincident grids. No resampling or rescaling."""
    from origin_package import digest

    ref = job["reference_matrix"]
    _, _, values, panel = graph
    if (
        ref["kernel"] != job.get("kernel", "cauchy")
        or ref["kweight"] != job["kweight"]
        or len(ref["xymap"]) != 4
        or not np.allclose(ref["xymap"], panel["xymap"], rtol=0, atol=1e-9)
    ):
        raise ValueError("Reference grid, weights or kernel mismatch")
    param = "width" if ref["kernel"] == "morlet" else "order"
    if ref[param] != job[param]:
        raise ValueError("Different wavelet parameters")
    path = base / ref["source"]
    raw = path.read_bytes()
    lines = raw.decode("utf-8-sig").splitlines()
    first, last = ref.get("rows", [1, len(lines)])
    if (
        type(first) != int
        or type(last) != int
        or not 1 <= first <= last <= len(lines)
        or last - first + 1 != len(values)
    ):
        raise ValueError(
            "Provide matching reference rows, including explicit range for stacked matrices"
        )
    selected = (
        line.strip().removeprefix(",").removesuffix(",")
        if ref.get("edge_commas") is True
        else line
        for line in lines[first - 1 : last]
    )
    other = np.loadtxt(selected, delimiter=",", ndmin=2, comments=None)
    if other.shape != values.shape or not np.isfinite(other).all():
        raise ValueError("Require one numeric reference value per output cell")
    delta = other - values
    return dict(
        sha256=digest(raw),
        rows=[first, last],
        source_rows=len(lines),
        cells=values.size,
        max_abs_error=float(abs(delta).max()),
        rmse=float(np.mean(delta**2) ** 0.5),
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
