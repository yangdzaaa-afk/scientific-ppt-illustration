# SPDX-License-Identifier: MIT
"""Explicit conversion of supplied experimental tables. No implicit refits."""

import numpy as np
from origin_distributions import Panel, matrix

MODES = set(
    """cdl kl rrde mott arrhenius reaction_order calibration partial_current balance
stability xanes_lcf xanes_edge exafs_fit rietveld sticks nmr tauc correlation_2d
map pourbaix phase_map selectivity peak_track tga volcano benchmark chromatogram""".split()
)


def positive(v):
    if np.any(np.asarray(v) <= 0) or not np.isfinite(v).all():
        raise ValueError("Positive finite inputs required")
    return v


def grid(job, col):
    a, b, c = [col(job[k]) for k in ("x", "y", "z")]
    x, i = np.unique(a, return_inverse=True)
    y, j = np.unique(b, return_inverse=True)
    if len(x) * len(y) != len(c) or len(set(zip(i, j))) != len(c):
        raise ValueError("Provide exactly one value per grid point")
    z = np.empty((len(y), len(x)))
    z[j, i] = c
    return x, y, z


def measure(job, col, graph, graphs, *, rrde_config=None, rrde_headers=None, fe_points=None, cdl_headers=None):
    m = job["mode"]
    axes = job.get("axes")

    def get(k):
        return col(job[k])

    def series():
        names = job["series"]
        if not isinstance(names, list) or not names or len(set(names)) != len(names):
            raise ValueError("Supply distinct nonempty series")
        return {k: col(k) for k in names}

    def fit(x, y):
        from scipy.stats import linregress

        if len(x) < 3 or not np.ptp(x) or not np.ptp(y):
            raise ValueError("Need three points with variation")
        f = linregress(x, y)
        reference = np.sort(x, kind="stable")
        graph(
            "",
            axes,
            x,
            {"Observed": y, "OLS": f.intercept + f.slope * reference},
            ["scatter", "line"],
            reference=reference,
        )
        from scipy.stats import t

        residual = y - (f.intercept + f.slope * x)
        df = len(x) - 2
        half = t.ppf(0.975, df) * f.stderr
        return dict(
            slope=f.slope,
            intercept=f.intercept,
            r_squared=f.rvalue**2,
            slope_se=f.stderr,
            intercept_se=f.intercept_stderr,
            slope_ci95=[f.slope - half, f.slope + half],
            residual_sd=np.sqrt((residual @ residual) / df),
            n=len(x),
            fit_x_range=[float(x.min()), float(x.max())],
        )

    if m in ("map", "pourbaix", "phase_map", "selectivity"):
        x, y, z = grid(job, col)
        if m in ("phase_map", "pourbaix"):
            labels = job["phases"]
            if (not labels or len(set(labels)) != len(labels)
                    or not np.isin(z, np.arange(len(labels))).all()):
                raise ValueError("Supply distinct phases and zero-based phase codes")
            # A native 105 matrix draws a constant colour for each measured cell.
            graphs.append(matrix(axes, z, x, y, heatmap=True,
                                 levels=(np.arange(len(labels)+1)-0.5).tolist(),
                                 phases=labels))
            return dict(phase_codes=labels)
        graphs.append(matrix(axes, z, x, y, heatmap=True))
        return dict(z=job["z"], range=[z.min(), z.max()])
    if m == "cdl":
        from cdl_units import conditions
        bound = conditions(job, cdl_headers)
        axes = bound["axes"]
        scale = {k:v["factor_to_canonical"] for k,v in bound["inputs"].items()}
        rate = positive(get("rate_mv_s")) * scale["rate"] / bound["plot_x_to_mV_s"]
        ja = get("ja_ma_cm2") * scale["ja"]
        jc = get("jc_ma_cm2") * scale["jc"]
        r = fit(rate, abs(ja-jc) / (2*bound["plot_y_to_mA_cm2"]))
        r["cdl_F_cm2"] = positive(r["slope"] * bound["slope_to_F_cm2"])
        r["cdl_mF_cm2"] = 1000 * r["cdl_F_cm2"]
        if "cs_F_cm2" in job:
            r["ecsa_cm2"] = r["cdl_F_cm2"] * job["area_cm2"] / job["cs_F_cm2"]
        r["cdl_unit_contract"] = bound
        return r
    if m == "kl":
        speed = positive(get("rpm")) * 2 * np.pi / 60
        r = fit(speed ** (-0.5), 1 / positive(abs(get("current"))))
        r["kinetic_current_magnitude"] = (
            1 / r["intercept"] if r["intercept"] > 0 and r["slope"] > 0 else None
        )
        return r
    if m == "rrde":
        if len({job["x"], job["disk"], job["ring"]}) != 3:
            raise ValueError("Supply distinct potential, disk and ring columns")
        if not isinstance(axes, list) or len(axes) != 2:
            raise ValueError("Supply RRDE axes with the potential reference and unit")
        from rrde_currents import conditions, magnitudes

        contract = conditions(job, rrde_config, headers=rrde_headers)
        disk, ring = magnitudes(job, col, contract)
        from rrde_potential import values
        x, x_contract = values(job, col, rrde_config, headers=rrde_headers)
        efficiency = contract["collection"]
        total = positive(disk + ring / efficiency)
        n = 4 * disk / total
        peroxide = 200 * ring / efficiency / total
        graph(
            "", [axes[0], "Electron transfer number"], x, {"n": n}, legend="hide"
        )
        graph(
            "_peroxide",
            [axes[0], "H₂O₂ selectivity (%)"],
            x,
            {"H₂O₂": peroxide},
            legend="hide",
        )
        outside = (n < 2 - 1e-10) | (peroxide > 100 + 1e-10)
        return dict(
            n=n.tolist(),
            peroxide_pct=peroxide.tolist(),
            current_contract=contract,
            potential_contract=x_contract,
            model="Two-/four-electron ORR; total disk reduction and peroxide oxidation ring currents, before collection correction. No background or efficiency calibration inferred.",
            outside_two_four_e_rows=np.flatnonzero(outside).tolist(),
        )
    if m == "mott":
        r = fit(get("x"), 1 / positive(get("capacitance")) ** 2)
        r["x_intercept"] = -r["intercept"] / r["slope"] if r["slope"] else None
        return r
    if m == "arrhenius":
        from arrhenius_kinetics import coordinates
        x, y, contract = coordinates(job, col)
        axes = contract["axes"]
        r = fit(x, y)
        factor = contract["slope_to_Ea_kJ_mol"]
        r["Ea_kJ_mol"] = factor * r["slope"]
        r["Ea_ci95_kJ_mol"] = [factor * v for v in r["slope_ci95"][::-1]]
        r["arrhenius_conditions"] = contract
        return r
    if m == "reaction_order":
        axes = axes or ["ln(concentration)", "ln(rate)"]
        return fit(
            np.log(positive(get("concentration"))), np.log(positive(get("rate")))
        )
    if m == "calibration":
        r = fit(get("x"), get("y"))
        if "responses" in job:
            if not r["slope"]:
                raise ValueError("Cannot invert a zero-slope calibration")
            r["inverse"] = {}
            lower, upper = r["fit_x_range"]
            for name, value in job["responses"].items():
                if not np.isfinite(value):
                    raise ValueError("Finite calibration responses required")
                estimate = (value - r["intercept"]) / r["slope"]
                # Exact endpoint standards can round one ulp outside the range.
                tolerance = 16 * np.finfo(float).eps * max(abs(lower), abs(upper))
                inside = lower - tolerance <= estimate <= upper + tolerance
                if inside:
                    estimate = np.clip(estimate, lower, upper)
                r["inverse"][name] = {
                    "x": estimate if inside else None,
                    "outside_calibration": not inside,
                }
            r["slope_ci_includes_zero"] = bool(
                r["slope_ci95"][0] <= 0 <= r["slope_ci95"][1]
            )
        return r
    if m == "balance":
        feed = positive(get("feed"))
        products = series()
        if "Recovery" in products:
            raise ValueError("Reserved balance series name Recovery")
        if any((v < 0).any() for v in products.values()):
            raise ValueError("Negative amount")
        # All flows are already in moles of the balancing element.
        frac = {k: v / feed * 100 for k, v in products.items()}
        s = sum(frac.values())
        graph("", axes, get("x"), frac | {"Recovery": s})
        return dict(recovery_pct=s.tolist(), unaccounted_pct=(100 - s).tolist())
    if m == "partial_current":
        fe = series()
        if job["current"] in fe:
            raise ValueError("Provide separate total current and Faradaic-efficiency columns")
        # Only explicitly selected Excel FE cells can have materialized percent-point
        # arrays; never change the experimental X/current or cached raw source table.
        if fe_points:
            if not fe_points.keys() <= fe.keys():
                raise ValueError("Unbound Faradaic-efficiency series")
            fe.update(fe_points)
        if any((v < 0).any() or (v > 100).any() for v in fe.values()):
            raise ValueError("FE in percent required")
        graph("", axes, get("x"), {k: v * get("current") / 100 for k, v in fe.items()})
        total = sum(fe.values())
        return dict(
            sum_FE_pct=total.tolist(),
            over_100_rows=np.flatnonzero(total > 100 + 1e-10).tolist(),
        )
    if m in ("stability", "tga"):
        x = get("x")
        for i, (k, y) in enumerate(series().items()):
            graph(f"_p{i + 1}", [axes[0], job["titles"][k]], x, {k: y}, legend="hide")
        if m == "tga" and "mass" in job:
            if not np.all(np.diff(x) > 0):
                raise ValueError("Increasing X required")
            graph(
                "_dtg",
                [axes[0], job["dtg_axis"]],
                x,
                {"Derivative": np.gradient(get("mass"), x)},
                legend="hide",
            )
        return {}
    if m == "sticks":
        p = Panel(axes)
        p.segments(
            "Reflections", [[(x, 0), (x, y)] for x, y in zip(get("x"), get("y"))]
        )
        graphs.append(p.finish())
        return {}
    if m == "correlation_2d":
        x = get("x")
        a = np.array(list(series().values()), dtype=float)
        if np.all(np.diff(x) < 0):
            x, a = x[::-1], a[:, ::-1]
        if len(a) < 3:
            raise ValueError("At least three ordered spectra")
        a -= a.mean(axis=0)
        z = a.T @ a / (len(a) - 1)
        graphs.append(matrix(axes, z, x, x))
        asynchronous = job.get("asynchronous", False)
        if "correlation_axis_order" in job and (asynchronous is not True or job["correlation_axis_order"] is None):
            raise ValueError("Specify correlation_axis_order only for a requested asynchronous matrix")
        if type(asynchronous) is not bool:
            raise ValueError("asynchronous must be true or false")
        info = {"reference":"mean"}
        if asynchronous:
            orientation = _async_axis_roles(axes, job.get("correlation_axis_order"))
            t = np.asarray(job["perturbation"], float)
            if (
                t.shape != (len(a),)
                or not np.isfinite(t).all()
                or not np.all(np.diff(t) > 0)
                or not np.allclose(np.diff(t), np.diff(t)[0], rtol=1e-7, atol=0)
            ):
                raise ValueError("Ordered uniform perturbation required")
            n = np.arange(len(a))
            diff = n[None, :] - n[:, None]
            kernel = np.divide(
                1.0, np.pi * diff, out=np.zeros_like(diff, float), where=diff != 0
            )
            paired = a.T @ kernel @ a / (len(a) - 1)  # paired[first spectral argument, second]
            # The file stores Z[Y, X]. Transpose the *argument layout*, never
            # negate an observed feature, swap labels or reverse the perturbation.
            values = paired.T if orientation["x_argument"] == "nu1" else paired
            graphs.append(matrix(axes, values, x, x, "_async"))
            info["asynchronous_axes"] = orientation
        return info
    if m in ("xanes_lcf", "exafs_fit", "rietveld"):
        x, y = get("x"), get("y")
        r = {}
        components = series() if "series" in job else {}
        if m == "xanes_lcf":
            from scipy.optimize import minimize
            from xanes_lcf_contract import select

            x, y, components, r["fit_scope"] = select(job, x, y, components)
            if job["y"] in components or len(components) < 2:
                raise ValueError("Provide two or more independent reference standards")
            a = np.column_stack(list(components.values()))
            n = a.shape[1]
            # Remove the common offset under sum(w)=1 and normalize the objective
            # to avoid scale-dependent early convergence on weak spectra.
            delta = a - a[:, :1]
            if not np.any(delta):
                raise ValueError("Unidentifiable standards: identical on the fitted energy rows")
            scale = positive(np.max(abs(delta)))
            design = delta / scale
            target = (y - a[:, 0]) / scale
            if np.linalg.matrix_rank(design[:, 1:]) < n - 1:
                raise ValueError("Unidentifiable standards")
            r["condition_number"] = np.linalg.cond(design[:, 1:])
            f = minimize(
                lambda w: np.mean((design @ w - target) ** 2),
                np.ones(n) / n,
                method="SLSQP",
                jac=lambda w: 2 * design.T @ (design @ w - target) / len(y),
                bounds=[(0, 1)] * n,
                constraints={"type": "eq", "fun": lambda w: w.sum() - 1},
                tol=1e-12,
            )
            if not f.success:
                raise ValueError("LCF did not converge")
            r["fractions"] = dict(zip(components, f.x.tolist()))
            components = {k: v * w for (k, v), w in zip(components.items(), f.x)}
            fit_y = a @ f.x
        else:
            fit_y = get("fit")
        if {"Observed", "Fit"} & components.keys():
            raise ValueError("Reserved name")
        graph(
            "",
            axes,
            x,
            {"Observed": y, "Fit": fit_y, **components},
            ["scatter", "line"] + ["line"] * len(components),
        )
        graph(
            "_residual",
            [axes[0], job.get("residual_axis", axes[1])],
            x,
            {"Observed - fit": y - fit_y},
        )
        return dict(r, rmse=np.sqrt(np.mean((y - fit_y) ** 2)))
    if m in ("peak_track", "xanes_edge"):
        x = get("x")
        lo, hi = job["window"]
        if not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)):
            raise ValueError("Strictly monotone spectrum required")
        if not x.min() <= lo < hi <= x.max():
            raise ValueError("Window outside measured data")
        order = x.argsort()
        xx = x[order]
        mask = (lo <= xx) & (xx <= hi)
        if mask.sum() < 3:
            raise ValueError("Need three observed positions inside window")

        def position(y):
            ordered = y[order]
            signal = (np.gradient(ordered, xx) if m == "xanes_edge" else ordered)[mask]
            peaks = np.flatnonzero(np.isclose(signal, signal.max(), rtol=1e-12, atol=0))
            if len(peaks) != 1 or peaks[0] in (0, len(signal) - 1):
                raise ValueError(
                    "Ambiguous or boundary maximum, review spectrum and window"
                )
            if m == "xanes_edge" and signal.max() <= 0:
                raise ValueError("No positive absorption edge in window")
            return xx[mask][peaks[0]]

        peaks = {k: position(v) for k, v in series().items()}
        t = job["conditions"]
        if len(t) != len(peaks):
            raise ValueError("Supply one condition per spectrum")
        graph(
            "",
            axes,
            t,
            {"Position": list(peaks.values())},
            ["line_symbol"],
            legend="hide",
        )
        return peaks
    if m == "tauc":
        energy = 1239.841984 / positive(get("wavelength_nm"))
        alpha = get("alpha")
        if min(alpha) < 0:
            raise ValueError("Negative absorption coefficient")
        graph(
            "",
            axes,
            energy,
            {"Tauc": (alpha * energy) ** positive(job["exponent"])},
            legend="hide",
        )
        return {}
    if m in ("volcano", "benchmark"):
        graph("", axes, get("x"), series(), ["scatter"] * len(series()))
        return {}
    x, y = get("x"), get("y")
    if m == "nmr":
        axes = axes or ["ppm", job["y"]]
    graph(
        "",
        axes,
        x,
        {job["y"]: y},
        reverse_x=job.get("reverse_x", m == "nmr"),
        legend="hide",
    )
    if "labels" in job:
        graphs[-1][3]["drawing"] = {"labels": job["labels"]}
    if "standard" in job and (m != "nmr" or "regions" not in job):
        raise ValueError("Internal-standard nuclear counts apply only to NMR regions")
    if "regions" not in job:
        return {}
    # Integrate supplied, baseline-corrected intensities. Never auto-phase spectra.
    if not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)):
        raise ValueError("Non-monotone axis")
    from scipy.integrate import trapezoid

    idx = x.argsort()
    areas = {}
    for k, (lo, hi) in job["regions"].items():
        if not x.min() <= lo < hi <= x.max():
            raise ValueError("Region out of range")
        t = np.r_[lo, np.sort(x[(lo < x) & (x < hi)]), hi]
        areas[k] = trapezoid(np.interp(t, x[idx], y[idx]), t)
    r = dict(integrals=areas)
    if "standard" in job:
        ref = job["standard"]
        regions = sorted(job["regions"].values())
        if (
            ref not in areas
            or len(areas) < 2
            or any(a[1] > b[0] for a, b in zip(regions, regions[1:]))
        ):
            raise ValueError(
                "Give a standard and distinct non-overlapping analyte regions"
            )
        amounts = {
            k: positive(v) / positive(job["nuclei"][k]) for k, v in areas.items()
        }
        r["amount_mmol"] = {
            k: v * positive(job["standard_mmol"]) / amounts[ref]
            for k, v in amounts.items()
        }
        graph(
            "_quantity",
            ["Region", "Amount (mmol)"],
            np.arange(1, len(areas) + 1),
            {"Amount": list(r["amount_mmol"].values())},
            ["column"],
            drawing={"categories": list(areas)},
            legend="hide",
        )
    return r


def _async_axis_roles(axes, axis_order=None):
    """Map Noda argument order to Origin column-X/row-Y without renaming either axis.

    With no stated roles keep the old byte-level orientation: mathematical row
    argument nu1 was written as an Origin Y row. Tell the reader this explicitly.
    """
    import re
    import unicodedata

    if not isinstance(axes, list) or len(axes) != 2 or not all(isinstance(v, str) and v.strip() for v in axes):
        raise ValueError("Supply the two displayed X/Y spectral axis titles for the asynchronous matrix")
    declared = []
    for label in axes:
        # A superscript is a power (ν²), NOT argument ν₂. Never use NFKC
        # on the whole scientific label. Translate only actual subscript digits.
        text = unicodedata.normalize("NFC", label).casefold().translate(
            str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
        )
        # Match an argument symbol, not cm⁻¹, a sample named Menu1, an isotope,
        # or an ordinary digit elsewhere in a title. Accept nu1, ν₁ and TeX.
        matches = re.findall(r"(?<![a-z0-9])(?:ν|nu)\s*(?:_\s*\{\s*([0-9]+)\s*\}|"
                             r"_\s*\(\s*([0-9]+)\s*\)|_?\s*([0-9]+(?:\.[0-9]+)?))(?![a-z0-9])", text)
        roles = {next(v for v in m if v) for m in matches}
        if len(roles)>1 or roles - {"1","2"}:
            raise ValueError("Ambiguous spectral argument in axis title; use one ν₁ or ν₂ per axis")
        declared.append(next(iter(roles)) if roles else None)
    x, y = declared
    if axis_order is not None:
        if axis_order not in (["nu1", "nu2"], ["nu2", "nu1"]):
            raise ValueError("correlation_axis_order must give the X and Y argument: [nu1, nu2] or [nu2, nu1]")
        first, second = [v[-1] for v in axis_order]
        if (x and x != first) or (y and y != second):
            raise ValueError("correlation_axis_order conflicts with the spectral arguments in the displayed axis titles")
        x, y = first, second
        basis = "explicit job correlation_axis_order (X, Y)"
    elif x and y:
        if x == y:
            raise ValueError("Asynchronous X and Y cannot both name the same spectral argument")
        basis = "both spectral arguments specified in the axis titles"
    elif x or y:
        x = x or ("2" if y == "1" else "1")
        y = y or ("2" if x == "1" else "1")
        basis = "one spectral argument specified; the other is its unique complement"
    else:
        x, y = "2", "1"
        basis = "unqualified titles: historical first argument on Y rows, second on X columns"
    return {"x_argument": "nu"+x, "y_argument": "nu"+y, "matrix_storage": "Z[y_row, x_column]",
            "basis": basis, "transform": "mean-centered; N[j,k] = 1/(pi*(k-j)) off diagonal, 0 on diagonal; divide by m-1",
            "scope": "Signed correlation on the supplied ordered spectra; no kinetic sequence or causal assignment inferred."}
