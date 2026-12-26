# SPDX-License-Identifier: MIT
"""An unweighted linear calibration and bounded inverse in local coordinates."""
import math

import numpy as np
from scipy.stats import t


def _axis(values):
    low, high = float(values.min()), float(values.max())
    span = high - low
    if not 0 < span < math.inf:
        raise ValueError("Require a finite nonzero measured calibration span")
    # Scale by an exact power of two. Unit changes and narrow windows far from
    # the origin should not destroy the regression's spread or manufacture SE.
    scale = math.ldexp(1.0, math.frexp(span)[1] - 1)
    return low, high, scale, (values - low) / scale


def calibration(job, x, y, graph):
    from calibration_contract import settings
    contract=settings(job);confidence=contract["slope_confidence"]
    if job["x"] == job["y"] or len(x) < 3 or not np.isfinite([x, y]).all():
        raise ValueError("Select distinct, finite standard X/response columns and at least three observations")
    lo, hi, sx, u = _axis(x)
    y0, _, sy, z = _axis(y)
    n = len(x)
    ubar = math.fsum(u) / n
    zbar = math.fsum(z) / n
    du, dz = u - ubar, z - zbar
    xx = math.fsum(du * du)
    b = math.fsum(du * dz) / xx
    a = zbar - b * ubar
    # Center the observations BEFORE summing squared errors; rounded original
    # coordinates or evaluating intercept + slope * absolute X loses contrast.
    residual = dz - b * du
    sse = math.fsum(residual * residual)
    sd = math.sqrt(sse / (n - 2))
    sem = sd / math.sqrt(xx)
    slope = (b * sy) / sx
    intercept = math.fsum([y0, sy * a, -slope * lo])
    se = (sem * sy) / sx
    # Standard error of the intercept at ORIGINAL x=0 (not at the centered origin).
    intercept_se = (sy * sd) * math.hypot(1 / math.sqrt(n), (lo / sx + ubar) / math.sqrt(xx))
    critical=float(t.ppf(0.975,n-2) if confidence==0.95 else t.isf((1.-confidence)/2,n-2))
    half = critical * se
    bounds = [slope - half, slope + half]
    if (not all(math.isfinite(v) for v in [slope, intercept, se, intercept_se, *bounds, sy * sd])
            or (b != 0 and slope == 0)):
        raise ValueError("Calibration coefficients not representable; explicitly rescale the recorded units")

    # y = y0 + sy * (a + b * ((x-lo)/sx)). Use the very same forward model
    # for the native line and for inversion; preserve every measured X and Y.
    order = np.argsort(x, kind="stable")
    fitted = y0 + sy * (a + b * u[order])
    graph("", job["axes"], x, {"Observed": y, "OLS": fitted}, ["scatter", "line"], reference=x[order])
    umax = (hi - lo) / sx
    model = {**contract, "x_origin": lo, "x_scale": sx, "y_origin": y0, "y_scale": sy,
             "scaled_intercept": a, "scaled_slope": b,
             "equation": "y = y_origin + y_scale * (scaled_intercept + scaled_slope * ((x - x_origin)/x_scale))",
             "fitted_response_at_x_limits": [float(fitted[0]), float(fitted[-1])],
             "scope": "Unweighted OLS on every supplied standard; inverse restricted to the measured X interval, not the observed response extrema. No limit of detection or inverse prediction interval inferred."}
    r = dict(slope=slope, intercept=intercept, r_squared=max(0., 1.-sse/math.fsum(dz*dz)),
             slope_se=se, intercept_se=intercept_se, residual_sd=sy*sd,
             slope_interval={"confidence":confidence,"df":n-2,"bounds":bounds,
                             "kind":"two_sided_student_t_slope","includes_zero":bool(bounds[0]<=0<=bounds[1])},
             n=n, fit_x_range=[lo, hi], calibration_model=model)
    if confidence==0.95:r["slope_ci95"]=bounds  # default, backward-compatible exact meaning
    if "responses" not in job:
        return r
    if not isinstance(job["responses"], dict) or b == 0:
        raise ValueError("A named response mapping and nonzero slope are required for inverse calibration")
    inverse = {}
    for name, value in job["responses"].items():
        if not isinstance(name, str) or not name.strip() or type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Use named, finite numeric sample responses (not booleans)")
        # Check BEFORE adding the absolute coordinate back. A response outside
        # by a meaningful fraction of the scan must not round to the endpoint.
        uz = (((value - y0) / sy) - a) / b
        # Endpoint arithmetic may differ by a handful of machine epsilons of
        # the *window*. Never derive this tolerance from the arbitrary X origin.
        tol = 16 * np.finfo(float).eps * umax
        inside = bool(-tol <= uz <= umax + tol)
        estimate = (lo if uz <= 0 else hi if uz >= umax else lo + sx*uz) if inside else None
        inverse[name] = {"x": estimate, "outside_calibration": not inside}
    r["inverse"] = inverse
    r["slope_ci_includes_zero"] = bool(bounds[0] <= 0 <= bounds[1])
    return r
