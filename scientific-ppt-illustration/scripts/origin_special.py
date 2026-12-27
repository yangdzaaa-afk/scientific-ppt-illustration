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


def integrate(y, x):
    return float(np.sum(np.diff(x) * (y[1:] + y[:-1]) * 0.5))


def gitt_diffusion(job, col, graph):
    """Weppner–Huggins apparent diffusion coefficients for explicit GITT pulses."""
    if len({job["duration_s"], job["delta_steady_v"], job["delta_transient_v"]}) != 3:
        raise ValueError("Select distinct GITT duration and voltage change columns")
    from gitt_pulse_inputs import binding
    pulse_inputs = binding(job)
    tau = col(job["duration_s"])
    steady = np.abs(col(job["delta_steady_v"]))
    transient = np.abs(col(job["delta_transient_v"]))
    constants = [
        positive(job[key])
        for key in (
            "active_mass_g",
            "molar_mass_g_mol",
            "molar_volume_cm3_mol",
            "area_cm2",
        )
    ]
    mass, molar_mass, molar_volume, area = constants
    if (
        len(tau) < 2
        or not np.isfinite([tau, steady, transient]).all()
        or np.any(tau <= 0)
        or np.any(steady <= 0)
        or np.any(transient <= 0)
        or np.any(steady > transient)
    ):
        raise ValueError(
            "Require at least two pulses with positive duration and 0 < |ΔEs| ≤ |ΔEt|"
        )
    diffusion = (
        4
        / (np.pi * tau)
        * (mass * molar_volume / (molar_mass * area)) ** 2
        * (steady / transient) ** 2
    )
    if "x" in job:
        if "axes" not in job:
            raise ValueError("Supply axes with units for the selected GITT coordinate")
        pulse = col(job["x"])
    else:
        pulse = np.arange(1, len(tau) + 1, dtype=float)
    result = {
        "model": "Weppner–Huggins semi-infinite diffusion approximation",
        "diffusion_cm2_s": diffusion.tolist(),
        "pulses": len(tau),
        "pulse_inputs": pulse_inputs,
        "assumptions": [
            "one-dimensional semi-infinite diffusion",
            "small composition change during each pulse",
            "explicit ΔEt excludes the instantaneous IR drop",
        ],
    }
    graph(
        "",
        job.get("axes", ["Pulse number", "Apparent diffusion coefficient (cm² s⁻¹)"]),
        pulse,
        {"Apparent diffusion coefficient": diffusion},
        ["scatter"],
        y_scale="log10",
    )
    return result


def _half_width(x, signal, peak):
    half = signal[peak] / 2
    left = np.flatnonzero(signal[:peak] <= half)
    right = np.flatnonzero(signal[peak + 1 :] <= half)
    if not len(left) or not len(right):
        return {"fwhm": None, "fwhm_status": "outside_window"}

    def crossing(i):
        scale = (half - signal[i]) / (signal[i + 1] - signal[i])
        return x[i] + scale * (x[i + 1] - x[i])

    def contact(i, step):
        # Moving away from the peak, a whole segment at exactly half height
        # has infinitely many intersections. Never choose an inner endpoint
        # by array order or merge merely close readings using a tolerance.
        if signal[i] != half:
            v = float(crossing(min(i, i-step)))
            return [v, v], True
        j = i
        while 0 <= j+step < len(x) and signal[j+step] == half:
            j += step
        bracketed = 0 <= j+step < len(x) and signal[j+step] < half
        return [float(x[min(i,j)]), float(x[max(i,j)])], bracketed

    a, left_below = contact(left[-1], -1)
    b, right_below = contact(peak+1+right[0], 1)
    if a[0] == a[1] and b[0] == b[1]:
        return {"fwhm": float(crossing(peak + right[0]) - crossing(left[-1])), "fwhm_status": "measured"}
    report = {"fwhm": None, "fwhm_status": "unbracketed_half_height_plateau",
              "half_height_contacts": {"left": a, "right": b}}
    if left_below and right_below:
        report.update(fwhm_status="half_height_plateau", fwhm_range=[b[0]-a[1], b[1]-a[0]],
                      fwhm_range_basis="Piecewise-linear half-height crossings in the selected window; not a confidence interval.")
    return report


def spectral_metrics(job, col, graph):
    """Integrate explicit Raman/FTIR bands and report baseline-aware metrics."""
    from origin_operando import area_uncertainty, peak_location, window, window_signal

    x, y = col(job["x"]), col(job["y"])
    if len(x) < 5 or not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)):
        raise ValueError("Require at least five points on a strictly monotone spectrum")
    baseline_mode = job["baseline"]
    if baseline_mode == "column":
        base = col(job["baseline_column"])
    elif baseline_mode in ("endpoints", "zero"):
        base = None
    else:
        raise ValueError("Choose baseline endpoints, zero or column explicitly")
    bands = job["bands"]
    if not isinstance(bands, list) or not bands:
        raise ValueError("Supply uniquely named spectral bands")
    names = [band.get("name") for band in bands]
    if len(set(names)) != len(names) or any(
        not isinstance(name, str) or not name.strip() for name in names
    ):
        raise ValueError("Supply uniquely named spectral bands")
    order = slice(None, None, 1 if x[0] < x[-1] else -1)
    axis = x[order]
    observed = np.asarray(y, float)[order]
    if base is not None:
        observed = observed - base[order]
    sigma = None
    if "sigma_column" in job:
        if "sigma" in job:
            raise ValueError("Specify scalar sigma or sigma_column")
        sigma = col(job["sigma_column"])[order]
    elif "sigma" in job:
        if type(job["sigma"]) not in (int, float):
            raise ValueError("Use a finite nonnegative scalar sigma")
        sigma = np.full(len(x), job["sigma"], dtype=float)
    if sigma is not None and (not np.isfinite(sigma).all() or np.any(sigma < 0)):
        raise ValueError("Use finite nonnegative standard uncertainty")

    intervals = sorted(band["range"] for band in bands)
    if any(a[1] > b[0] for a, b in zip(intervals, intervals[1:])):
        raise ValueError("Band windows must not overlap")
    values = {}
    for band in bands:
        low, high = band["range"]
        polarity = band.get("polarity", "positive")
        if polarity not in ("positive", "negative"):
            raise ValueError("Band polarity must be positive or negative")
        sl, xx, bx = window(axis, low, high)
        if np.count_nonzero((low <= xx) & (xx <= high)) < 5:
            raise ValueError(f"{band['name']}: require at least five in-window samples")
        raw = window_signal(xx, bx, observed[sl], baseline_mode)
        peak = peak_location(xx, bx, observed[sl], raw, polarity)
        signal = raw if polarity == "positive" else -raw
        area = integrate(signal, bx)
        if not np.isfinite(area) or area <= 0:
            raise ValueError(f"{band['name']}: check band polarity and baseline")
        # Exact first moment of each linear segment. Integrating sampled x*y
        # with trapezoids would bias a centroid on an irregular grid.
        dx = np.diff(bx)
        moment = np.sum(
            dx * (bx[:-1] - low) * (signal[:-1] + signal[1:]) / 2
            + dx**2 * (signal[:-1] + 2 * signal[1:]) / 6
        )
        height = float(signal.max())
        width = {"fwhm": None, "fwhm_status": peak["status"]}
        if peak["status"] == "resolved":
            width = _half_width(bx, signal, int(np.argmax(signal)))
        metrics = {
            "range": [float(low), float(high)],
            "polarity": polarity,
            "area": area,
            "signed_area": area if polarity == "positive" else -area,
            "maximum_intensity": height,
            "maximum_position": peak["position"],
            "position_status": peak["status"],
            "centroid_position": float(low + moment / area),
            **width,
        }
        if sigma is not None:
            metrics["area_se"] = area_uncertainty(xx, bx, baseline_mode, sigma[sl])
        values[band["name"]] = metrics
    ratios = {}
    for pair in job.get("ratios", []):
        numerator, denominator = pair["numerator"], pair["denominator"]
        if numerator not in values or denominator not in values:
            raise ValueError("Peak ratios must reference declared band names")
        key = f"{numerator}/{denominator} area ratio"
        if key in ratios or values[denominator]["area"] <= 0:
            raise ValueError("Invalid or duplicate peak area ratio")
        ratios[key] = values[numerator]["area"] / values[denominator]["area"]
    graph(
        "",
        job["axes"],
        x,
        {"Observed spectrum": y},
        ["line"],
        reverse_x=job.get("reverse_x", bool(x[0] > x[-1])),
    )
    return {
        "baseline": baseline_mode,
        "bands": values,
        "area_ratios": ratios,
        "fwhm_note": "Requires a unique interior extremum and two half-height crossings. See fwhm_status.",
    }


def bet(job, col, graph):
    from bet_monolayer import conditions, observed_monolayer

    units = conditions(job)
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
    if not np.isfinite([slope, intercept]).all() or min(intercept, slope) <= 0 or np.ptp(y) == 0:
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
    read = observed_monolayer(x, v, vm, np.flatnonzero(mask)+1)
    info.update(observed_monolayer=read, input_basis=units, selected_range=[a,b],
                monolayer_pressure_basis="BET model: 1/(1+sqrt(C)); not an observed point",
                area_status="not_requested", area_withheld_reasons=[])
    if "cross_section_nm2" in job:
        area = vm * 602.214076 * positive(job["cross_section_nm2"])
        reasons = [name for name, ok in (
            ("model_pressure_outside_window",info["pressure_in_window"]),
            ("n_times_one_minus_p_not_increasing",info["rouquerol_increasing"]),
            ("no_unique_measured_monolayer_in_window",read["unique"])) if not ok]
        info["area_withheld_reasons"] = reasons
        if reasons:
            info["area_status"] = "withheld"
            info["warning"] = "Area withheld. Review the declared fit window and measured adsorption branch: " + ", ".join(reasons)
        else:
            info.update(area_m2_g=area, area_status="reported")
    graph(
        "",
        units["axes"],
        x,
        {"Observed": y, "BET fit": fit},
        ["scatter", "line"],
    )
    return info


def eis(job, col, graph, *, source_headers=None):
    from scipy.optimize import least_squares

    from eis_units import si_columns
    f, z, contract, components = si_columns(job, col, source_headers, with_components=True)
    if (len(f) < 5 or min(f) <= 0
            or not (np.all(np.diff(f) > 0) or np.all(np.diff(f) < 0))):
        raise ValueError("Require at least five ordered positive EIS frequencies")
    if not np.any(z.imag < 0):
        raise ValueError("No capacitive response for this circuit. Check Im or -Im")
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
        {"Observed": components["nyquist_factor"]*z.imag, "Fit": components["nyquist_factor"]*fit.imag},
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
        source_units=contract, impedance_components=components,
        parameters=dict(zip(keys, np.exp(res.x).tolist(), strict=True)),
        parameter_units={k: {"Rs": "Ω", "Rct": "Ω", "C": "F", "Q": "S s^α", "alpha": "1"}[k] for k in keys},
        inductive_rows=np.flatnonzero(z.imag > 0).tolist(),
        complex_rmse_ohm=float(np.mean(abs(dz) ** 2) ** 0.5),
        condition=float(np.linalg.cond(res.jac)),
        at_bounds=res.active_mask.tolist(),
    )


def wavelet(job, col, graphs):
    from wt_exafs_contract import settings
    bound = settings(job)
    k = col(job["k"])
    chi = col(job["chi"])
    increasing(k)
    if not 16<=len(k)<=65536 or not np.isfinite(k).all() or not np.isfinite(chi).all() or k[0]<0:
        raise ValueError("WT needs 16–65536 finite increasing nonnegative k samples and finite chi")
    dk = k[1] - k[0]
    if not np.allclose(np.diff(k),dk,rtol=1e-6,atol=1e-12):
        raise ValueError("WT requires uniform measured k spacing; no resampling")
    if bound["declared_delta_k"] is not None and not np.isclose(dk,bound["declared_delta_k"],rtol=1e-6,atol=1e-12):
        raise ValueError("delta_k disagrees with source spacing; no resampling")
    bound.update(source_samples=len(k),source_k_range=[float(k[0]),float(k[-1])],delta_k=float(dk))
    if (window:=bound["requested_k_range"]) is not None:
        if window[0]<k[0] or window[1]>k[-1]:
            raise ValueError("Requested k_range extends beyond the supplied source; no extrapolation")
        region=(k>=window[0]) & (k<=window[1])
        k,chi=k[region],chi[region]
        if len(k)<16:raise ValueError("k_range must enclose at least 16 actual samples")
    bound["used_k_range"]=[float(k[0]),float(k[-1])]
    weight = job["kweight"]
    existing = job.get("input_weight", 0)
    kernel = job.get("kernel", "cauchy")
    lo, hi, n = job["r_grid"]
    if (
        len(k) < 16
        or min(k) < 0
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
    spectrum = np.fft.fft(chi * k ** (weight - existing), n=size)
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
        **bound,
        resampled=False,
        target_weight=weight,
        output_k_range=[float(k[0]),float(k[limit-1])],
        input_weight=existing,
        applied_weight=weight - existing,
        input_samples=len(k),
        output_columns=limit,
    )


def compare_matrix(job, base, graph, actual_conditions):
    """Compare only declared, coincident grids. No resampling or rescaling."""
    from origin_package import digest
    from wt_exafs_contract import condition_check

    ref = job["reference_matrix"]
    check = condition_check(actual_conditions, ref.get("conditions", {}))
    # A historical export can carry unrecognized metadata. Retain its raw
    # error diagnostics rather than treating an unconsumed claim as verified.
    param = "width" if ref["kernel"] == "morlet" else "order"
    extra = sorted(k for k in set(ref) - {"source","kernel","kweight",param,"xymap","rows","edge_commas","conditions"}
                   if ref[k] is not None)
    if extra:
        check["unassessed_reference_fields"] = extra
        if check["status"] == "matched":
            check["status"] = "unverified"
    _, _, values, panel = graph
    if (
        type(ref["kweight"]) not in (int, float)
        or ref["kernel"] != job.get("kernel", "cauchy")
        or ref["kweight"] != job["kweight"]
        or len(ref["xymap"]) != 4
        or not np.allclose(ref["xymap"], panel["xymap"], rtol=0, atol=1e-9)
    ):
        raise ValueError("Reference grid, weights or kernel mismatch")
    if type(ref[param]) not in (int,float) or ref[param] != job[param]:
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
        condition_check=dict(check, basis="executed transform vs caller-declared reference conditions",
                             scope="Cell errors on coincident displayed axes; neither numerical agreement nor matched declarations prove historical preprocessing, source identity or scientific equivalence."),
        rows=[first, last],
        source_rows=len(lines),
        cells=values.size,
        max_abs_error=float(abs(delta).max()),
        rmse=float(np.mean(delta**2) ** 0.5),
    )


def specialize(job, col, graph, graphs, *, eis_headers=None):
    mode = job["mode"]
    if mode == "gitt_diffusion":
        return gitt_diffusion(job, col, graph)
    if mode == "spectral_metrics":
        return spectral_metrics(job, col, graph)
    if mode == "bet":
        return bet(job, col, graph)
    if mode == "eis_fit":
        return eis(job, col, graph, source_headers=eis_headers)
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
