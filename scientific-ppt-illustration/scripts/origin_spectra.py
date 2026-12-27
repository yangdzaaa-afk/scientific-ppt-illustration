# SPDX-License-Identifier: MIT
"""Native spectral edits on a verified copy of a worksheet-backed Origin graph.

Besides the native edit, this module provides offline analysis used before or
after an edit:

* XRD: robust peak finding on a raw scan (baseline, noise, optional smoothing,
  apex refinement, FWHM/area, overlapping peaks, shoulders, broad peaks) and
  candidate-phase evidence on top of :mod:`xrd_library`.
* XANES: edge candidates from the smoothed first derivative, region
  segmentation, white-line / feature location, sample-reference comparison and
  a question-dependent zoom region for the linked magnifier.
* EXAFS: k-weight label/unit checks and the uncorrected-FT distance caveat.

All analysis runs on private copies of the arrays. Source worksheets and
plotted XY data are never resampled, smoothed or rewritten in place.
"""

import csv
import json
import math
import re
from pathlib import Path

import numpy as np

from origin_projects import fingerprint, index, number, patch_graph, publish, stage, workspace

# ---------------------------------------------------------------------------
# Small numeric helpers
# ---------------------------------------------------------------------------


def _finite(value, name):
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a finite number") from None
    if not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    return v


def _number(v, lo, hi, name="value"):
    if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name} must be a finite number in [{lo}, {hi}]")
    return float(v)


def _mad_sigma(v):
    v = np.asarray(v, float)
    if v.size == 0:
        return 0.0
    med = float(np.median(v))
    return 1.4826 * float(np.median(np.abs(v - med)))


def _noise_sigma(y):
    """Robust white-noise sigma from second differences, lowest-quartile windows."""
    y = np.asarray(y, float)
    d2 = np.diff(y, 2)
    if d2.size < 96:
        return _mad_sigma(d2) / math.sqrt(6)
    w = max(8, min(256, d2.size // 12))
    est = [_mad_sigma(d2[k : k + w]) / math.sqrt(6) for k in range(0, d2.size - w + 1, w)]
    return float(np.percentile(est, 25))


def _parabolic_vertex(x, s, i):
    """Sub-sample apex of the parabola through samples i-1, i, i+1 (any x order)."""
    if i <= 0 or i >= len(x) - 1:
        return float(x[i]), float(s[i]), 0.0
    xs = [float(x[i - 1]), float(x[i]), float(x[i + 1])]
    ys = [float(s[i - 1]), float(s[i]), float(s[i + 1])]
    flip = xs[0] > xs[2]
    x0, x1, x2 = (xs[0], xs[1], xs[2]) if not flip else (xs[2], xs[1], xs[0])
    y0, y1, y2 = (ys[0], ys[1], ys[2]) if not flip else (ys[2], ys[1], ys[0])
    den = (x0 - x1) * (x0 - x2) * (x1 - x2)
    if den == 0:
        return xs[1], ys[1], 0.0
    a = (x2 * (y1 - y0) + x1 * (y0 - y2) + x0 * (y2 - y1)) / den
    if a >= 0:
        return xs[1], ys[1], 0.0
    b = (x2 * x2 * (y0 - y1) + x1 * x1 * (y2 - y0) + x0 * x0 * (y1 - y2)) / den
    xv = -b / (2 * a)
    if not x0 <= xv <= x2:
        return xs[1], ys[1], 0.0
    yv = a * xv * xv + b * xv + (y1 - a * x1 * x1 - b * x1)
    return float(xv), float(max(yv, ys[1])), float(2 * a)


def _prepare_xy(x, y, *, minimum=5):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.ndim != 1 or y.ndim != 1 or len(x) != len(y):
        raise ValueError("Expected one-dimensional X and Y arrays of equal length")
    if len(x) < minimum or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError(f"Expected at least {minimum} finite samples")
    d = np.diff(x)
    if not (np.all(d > 0) or np.all(d < 0)):
        raise ValueError("Use a strictly monotone scan")
    if np.all(d < 0):
        return x[::-1].copy(), y[::-1].copy(), True
    return x.copy(), y.copy(), False


def _savgol_gain(window, polyorder, deriv=0, delta=1.0):
    from scipy.signal import savgol_coeffs

    c = savgol_coeffs(window, polyorder, deriv=deriv, delta=delta, pos=window // 2)
    return float(np.sqrt(np.sum(c * c)))


# ---------------------------------------------------------------------------
# Raw XY reading
# ---------------------------------------------------------------------------


def read_xy(path, *, columns=(0, 1), delimiter=None, sheet=None, axis_kind=None):
    """Read two numeric columns from CSV/TSV/TXT or XLSX without modifying the file.

    A first row that cannot be parsed as numbers is treated as a header.  Blank
    rows are ignored; non-finite or non-numeric data cells are rejected.
    """
    path = Path(path)
    if (
        not isinstance(columns, (list, tuple))
        or len(columns) != 2
        or any(type(c) is not int or c < 0 for c in columns)
        or columns[0] == columns[1]
    ):
        raise ValueError("columns must be two distinct non-negative integers")
    c0, c1 = columns

    def numeric(row):
        if len(row) <= max(c0, c1):
            raise ValueError("Row has fewer cells than the selected columns")
        try:
            a = float(row[c0])
            b = float(row[c1])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(a) and math.isfinite(b)):
            return None
        return a, b

    rows = []
    if path.suffix.lower() == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            from spectral_inputs import scan_worksheet
            for row in scan_worksheet(book, sheet).iter_rows(values_only=True):
                if row is None or all(v is None or v == "" for v in row):
                    continue
                rows.append(list(row))
        finally:
            book.close()
    else:
        if sheet is not None:
            raise ValueError("A worksheet selector requires an XLSX input")
        text = path.read_text(encoding="utf-8-sig")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if lines and lines[0].lstrip().startswith("#"):
            lines[0] = lines[0].lstrip().lstrip("#").strip()
        if not lines:
            raise ValueError("Empty scan file")
        if delimiter is None:
            first = lines[0]
            counts = {d: first.count(d) for d in (",", "\t", ";")}
            best = max(counts, key=lambda d: counts[d])
            delimiter = best if counts[best] else None
        for ln in lines:
            rows.append(ln.split(delimiter) if delimiter else ln.split())
    if not rows:
        raise ValueError("Empty scan file")
    start = 0 if numeric(rows[0]) is not None else 1
    scale = 1.0
    if start and axis_kind:
        from spectral_inputs import energy_scale, check_twotheta, check_xrd_observation

        header = str(rows[0][c0]).lstrip("#").strip()
        if axis_kind == "energy":
            scale = energy_scale(header)
        elif axis_kind == "2theta":
            check_twotheta(header)
            check_xrd_observation(rows[0][c1])
    xs, ys = [], []
    for k in range(start, len(rows)):
        pair = numeric(rows[k])
        if pair is None:
            raise ValueError(f"Non-numeric or non-finite X/Y value at data row {k - start + 1}")
        xs.append(pair[0] * scale)
        ys.append(pair[1])
    if len(xs) < 2:
        raise ValueError("Expected at least two data rows")
    return np.asarray(xs, float), np.asarray(ys, float)


# ---------------------------------------------------------------------------
# XRD: background, smoothing, peak finding
# ---------------------------------------------------------------------------


def estimate_background(y, *, lam=None, p=0.002, niter=15):
    """Asymmetric least squares baseline (Eilers) of a 1-D trace."""
    from scipy import sparse
    from scipy.sparse.linalg import spsolve

    y = np.asarray(y, float)
    if y.ndim != 1 or y.size < 4 or not np.isfinite(y).all():
        raise ValueError("Background estimation needs a finite 1-D trace of 4+ values")
    n = y.size
    if lam is None:
        lam = 1e5 * (n / 1000.0) ** 4
    lam = _finite(lam, "baseline_lambda")
    if lam <= 0 or not 0 < p < 0.5 or type(niter) is not int or niter < 1:
        raise ValueError("Check baseline lambda, p and iterations")
    D = sparse.diags([1.0, -2.0, 1.0], [0, 1, 2], shape=(n - 2, n), format="csc")
    penalty = lam * (D.T @ D)
    w = np.ones(n)
    z = y.copy()
    tol = 1e-8 * max(float(np.ptp(y)), 1.0)
    for _ in range(niter):
        z_new = spsolve(sparse.diags(w, 0, format="csc") + penalty, w * y)
        if not np.isfinite(z_new).all():
            raise ValueError("Baseline estimation failed; supply a different baseline_lambda")
        done = float(np.max(np.abs(z_new - z))) <= tol
        z = z_new
        if done:
            break
        w = np.where(y > z, p, 1.0 - p)
    return z


def _half_height_width(x, s, i, height):
    """Left/right half-height crossings around sample i, or None if contaminated."""
    half = 0.5 * height
    n = len(s)
    if not height > 0:
        return None
    j = i
    while j > 0 and s[j] >= half:
        j -= 1
        if s[j] > height:
            return None
    if s[j] >= half or s[j + 1] == s[j]:
        return None
    xl = x[j] + (half - s[j]) / (s[j + 1] - s[j]) * (x[j + 1] - x[j])
    j = i
    while j < n - 1 and s[j] >= half:
        j += 1
        if s[j] > height:
            return None
    if s[j] >= half or s[j - 1] == s[j]:
        return None
    xr = x[j - 1] + (s[j - 1] - half) / (s[j - 1] - s[j]) * (x[j] - x[j - 1])
    return float(xl), float(xr)


def find_xrd_peaks(
    x,
    y,
    *,
    smoothing="auto",
    polyorder=3,
    baseline_lambda=None,
    baseline_p=0.002,
    sigmas=5.0,
    min_snr=5.0,
    confirm_sigmas=10.0,
    min_separation=None,
    min_fwhm=None,
    broad_fwhm=0.4,
    shoulders=True,
    shoulder_sigmas=5.0,
    area_factor=1.0645,
):
    """Find significant XRD peaks on a private copy of a raw scan.

    The trace is analysed in ascending order.  Detection uses an asymmetric
    least squares baseline and an optional Savitzky-Golay smoothed signal;
    apex positions come from a local parabola on the smoothed net signal,
    widths from half-height crossings (falling back to the half-prominence
    width for overlapping peaks), and areas from the integrated net intensity
    inside each peak's assigned interval.  The input arrays are not modified.
    """
    from scipy.signal import find_peaks, peak_widths, savgol_filter

    xa, ya, flipped = _prepare_xy(x, y)
    n = len(xa)
    steps = np.diff(xa)
    step = float(np.median(steps))
    uniform = bool(np.allclose(steps, step, rtol=1e-3, atol=1e-9))
    if step <= 0:
        raise ValueError("Degenerate X sampling")

    if smoothing in ("auto", True):
        smoothing = 7 if n >= 40 else (5 if n >= 15 else 0)
    if smoothing in (None, False):
        win = 0
    elif type(smoothing) is int and smoothing >= 3 and smoothing % 2 and smoothing <= n:
        win = smoothing
    else:
        raise ValueError("smoothing must be an odd sample count >= 3 or 'auto'")
    if type(polyorder) is not int or not 2 <= polyorder <= 5:
        raise ValueError("polyorder must be an integer from 2 to 5")
    if win and win <= polyorder:
        raise ValueError("smoothing window must exceed polyorder")
    for name, value in (("sigmas", sigmas), ("min_snr", min_snr), ("confirm_sigmas", confirm_sigmas),
                        ("shoulder_sigmas", shoulder_sigmas)):
        _number(value, 0, 1e6, name)
    if not (type(broad_fwhm) in (int, float) and broad_fwhm > 0):
        raise ValueError("broad_fwhm must be positive")
    if min_separation is not None and not (type(min_separation) in (int, float) and min_separation > 0):
        raise ValueError("min_separation must be a positive 2theta interval")
    if min_fwhm is not None and not (type(min_fwhm) in (int, float) and min_fwhm > 0):
        raise ValueError("min_fwhm must be a positive 2theta interval")
    if not 0 < baseline_p < 0.5:
        raise ValueError("baseline_p must lie in (0, 0.5)")

    sigma = _noise_sigma(ya)
    floor = 1e-9 * max(float(np.ptp(ya)), 1.0)
    sigma = max(sigma, floor)

    lam = baseline_lambda if baseline_lambda is not None else 1e5 * (n / 1000.0) ** 4
    base = estimate_background(ya, lam=lam, p=baseline_p)
    net = ya - base
    if win:
        net_s = savgol_filter(net, win, polyorder, mode="interp")
        gain = _savgol_gain(win, polyorder)
    else:
        net_s = net.copy()
        gain = 1.0
    model_s = max(sigma * gain, floor)
    # The smoothed net can carry slightly more noise than sigma*gain (baseline
    # flexibility, correlated noise); the robust spread of the smoothed net sets
    # the working noise scale whenever it is larger than the model value.
    spread_s = _mad_sigma(net_s)
    noise_s = max(model_s, spread_s, floor)
    # The asymmetric baseline tracks the lower envelope of the noise, so the
    # peak-free net level sits a few sigma above zero.  Recentre on the noise
    # centre (1st percentile + 2.33 sigma, clipped to [0, 5 sigma]) so heights
    # and significance are measured from the noise floor, not from the envelope.
    noise_center = float(np.percentile(net_s, 1.0)) + 2.3263 * noise_s
    noise_center = float(min(max(noise_center, 0.0), 5.0 * noise_s))
    det = net_s - noise_center

    kw = {"prominence": float(sigmas * noise_s)}
    if min_snr * noise_s > 0:
        kw["height"] = float(min_snr * noise_s)
    if min_separation is not None:
        kw["distance"] = max(1, int(round(float(min_separation) / step)))
    if min_fwhm is not None:
        kw["width"] = float(min_fwhm) / step
    idx, props = find_peaks(det, **kw)
    idx = np.asarray(idx, dtype=int)

    peaks = []
    if idx.size:
        widths_prom, _, left_ips, right_ips = peak_widths(
            det, idx, rel_height=0.5,
            prominence_data=(props["prominences"], props["left_bases"], props["right_bases"]),
        )
        grid_index = np.arange(n, dtype=float)
        for k, i in enumerate(idx):
            i = int(i)
            height = float(det[i])
            prom = float(props["prominences"][k])
            x_ap, _, curvature = _parabolic_vertex(xa, det, i)
            hw = _half_height_width(xa, det, i, height)
            if hw is not None:
                fwhm = hw[1] - hw[0]
                basis = "half_height"
                left, right = hw
            elif widths_prom[k] > 0:
                left = float(np.interp(left_ips[k], grid_index, xa))
                right = float(np.interp(right_ips[k], grid_index, xa))
                fwhm = right - left
                basis = "half_prominence"
            else:
                fwhm, basis, left, right = None, "unresolved", None, None
            significance = prom / noise_s
            snr = height / noise_s
            strength = (
                "strong" if significance >= confirm_sigmas and snr >= confirm_sigmas
                else "moderate" if significance >= sigmas and snr >= min_snr else "weak"
            )
            peaks.append({
                "angle": float(x_ap),
                "sample_angle": float(xa[i]),
                "apex_shift": float(x_ap - xa[i]),
                "row": n - i if flipped else i + 1,
                "height": height,
                "raw_height": float(ya[i]),
                "prominence": prom,
                "snr": float(snr),
                "significance": float(significance),
                "fwhm": fwhm,
                "fwhm_basis": basis,
                "fwhm_left": left,
                "fwhm_right": right,
                "area": None,
                "area_gaussian_equivalent": float(height * fwhm * area_factor) if fwhm else None,
                "area_basis": None,
                "strength": strength,
                "confirmed": bool(significance >= confirm_sigmas and snr >= confirm_sigmas and fwhm is not None),
                "kind": "peak",
                "overlap": False,
                "overlap_with": [],
                "shoulder": False,
                "broad": bool(fwhm is not None and fwhm >= broad_fwhm),
                "_i": i,
                "_curvature": curvature,
            })

    # Areas: integrate non-negative net intensity over each peak's own interval.
    for k, peak in enumerate(peaks):
        i = peak["_i"]
        left_b = (peaks[k - 1]["_i"] + i) // 2 if k else int(props["left_bases"][k])
        right_b = (i + peaks[k + 1]["_i"]) // 2 if k + 1 < len(peaks) else int(props["right_bases"][k])
        left_b = max(0, min(left_b, i))
        right_b = min(n - 1, max(right_b, i))
        if right_b - left_b < 1:
            left_b, right_b = max(0, i - 1), min(n - 1, i + 1)
        seg_x = xa[left_b : right_b + 1]
        seg_y = np.maximum(det[left_b : right_b + 1], 0.0)
        area = float(np.sum((seg_y[1:] + seg_y[:-1]) * 0.5 * np.diff(seg_x))) if len(seg_x) > 1 else 0.0
        peak["area"] = area
        peak["area_basis"] = (
            "integrated net intensity over the assigned interval; overlapping "
            "neighbours share intensity inside it"
        )
        peak["_left_b"], peak["_right_b"] = int(left_b), int(right_b)

    # Overlap and shoulder classification between detected maxima.
    for a in range(len(peaks)):
        for b in range(a + 1, len(peaks)):
            pa, pb = peaks[a], peaks[b]
            ia, ib = pa["_i"], pb["_i"]
            valley = float(np.min(det[ia : ib + 1]))
            sep = pb["angle"] - pa["angle"]
            ref_w = max(pa["fwhm"] or 0.0, pb["fwhm"] or 0.0)
            near = ref_w > 0 and sep <= 2.5 * ref_w
            shared = valley > max(0.05 * min(pa["height"], pb["height"]), 2.0 * noise_s)
            if near and shared:
                pa["overlap"] = pb["overlap"] = True
                pa["overlap_with"].append(round(float(pb["angle"]), 4))
                pb["overlap_with"].append(round(float(pa["angle"]), 4))
                weak, strong = (pa, pb) if pa["height"] <= pb["height"] else (pb, pa)
                sw = strong["fwhm"] or ref_w
                if weak["height"] < 0.5 * strong["height"] and sep <= 1.6 * sw:
                    weak["shoulder"] = True

    # Unresolved shoulders: minima of the second derivative on peak flanks.
    shoulder_list = []
    if shoulders and peaks:
        d2_order = max(polyorder, 3)
        if win and win > d2_order and uniform:
            d2 = savgol_filter(det, win, d2_order, deriv=2, delta=step, mode="interp")
            noise_d2 = max(sigma * _savgol_gain(win, d2_order, deriv=2, delta=step), floor / step**2)
        elif win and win > d2_order:
            d2 = np.gradient(np.gradient(det, xa), xa)
            noise_d2 = max(_mad_sigma(np.diff(d2, 2)), floor / step**2) / math.sqrt(6)
        else:
            d2 = np.gradient(np.gradient(det, xa), xa)
            noise_d2 = max(_noise_sigma(d2), floor / step**2)
        thr = float(shoulder_sigmas * noise_d2)
        if thr > 0:
            cand, _ = find_peaks(-d2, prominence=thr, height=thr)
        else:
            cand = find_peaks(-d2)[0]
        accepted = []
        for j in cand:
            j = int(j)
            if d2[j] >= 0:
                continue
            x_c, _, _ = _parabolic_vertex(xa, -d2, j)
            nearest = min(peaks, key=lambda p: abs(p["angle"] - x_c))
            fw = nearest["fwhm"] or 0.0
            if fw <= 0:
                continue
            dist = abs(x_c - nearest["angle"])
            if not 0.5 * fw <= dist <= 2.2 * fw:
                continue
            if det[j] <= max(3.0 * noise_s, 0.01 * nearest["height"]):
                continue
            if any(abs(x_c - p["angle"]) <= 0.4 * (p["fwhm"] or 0.0) for p in peaks):
                continue
            candidate = {
                "angle": float(x_c),
                "sample_angle": float(xa[j]),
                "row": n - j if flipped else j + 1,
                "height": float(det[j]),
                "curvature": float(-d2[j]),
                "relative_to": float(nearest["angle"]),
                "offset": float(x_c - nearest["angle"]),
                "offset_in_fwhm": float(abs(x_c - nearest["angle"]) / fw),
                "kind": "shoulder_candidate",
                "note": "second-derivative minimum on a peak flank without a resolved maximum; "
                        "confirm with peak fitting before assigning a separate reflection",
            }
            duplicate = next((q for q in accepted if abs(x_c - q["angle"]) <= 0.25 * fw), None)
            if duplicate is not None:
                if candidate["curvature"] > duplicate["curvature"]:
                    accepted[accepted.index(duplicate)] = candidate
                continue
            accepted.append(candidate)
        shoulder_list = sorted(accepted, key=lambda q: q["angle"])

    for peak in peaks:
        for key in [k for k in peak if k.startswith("_")]:
            del peak[key]
    broad = [p for p in peaks if p["broad"]]
    tallest = max(peaks, key=lambda p: p["height"]) if peaks else None
    low_crystallinity_hint = bool(
        broad and (len(broad) >= max(1, math.ceil(0.5 * len(peaks))) or (tallest and tallest["broad"]))
    )
    return {
        "peaks": peaks,
        "shoulders": shoulder_list,
        "noise": {
            "sigma": float(sigma),
            "smoothed_sigma": float(noise_s),
            "model_sigma": float(model_s),
            "spread_sigma": float(spread_s),
            "method": "robust MAD of second differences, lowest-quartile windows; smoothed noise is "
                      "the larger of the propagation model and the robust spread of the smoothed net",
        },
        "background": {
            "model": "asymmetric least squares (Eilers)",
            "lambda": float(lam),
            "p": float(baseline_p),
            "min": float(base.min()),
            "max": float(base.max()),
        },
        "smoothing": {
            "window": win or None,
            "polyorder": polyorder if win else None,
            "noise_gain": float(gain),
            "note": "detection and derivatives use the smoothed net signal; raw data are not modified",
        },
        "metadata": {
            "samples": n,
            "ascending_input": not flipped,
            "reversed_for_analysis": bool(flipped),
            "x_range": [float(xa[0]), float(xa[-1])],
            "step_deg": step,
            "noise_center_offset": round(noise_center, 6),
            "uniform_step": uniform,
            "detected": len(peaks),
            "shoulder_candidates": len(shoulder_list),
            "broad_peaks": len(broad),
            "low_crystallinity_hint": low_crystallinity_hint,
            "thresholds": {
                "sigmas": float(sigmas), "min_snr": float(min_snr),
                "confirm_sigmas": float(confirm_sigmas), "broad_fwhm": float(broad_fwhm),
            },
        },
    }


# ---------------------------------------------------------------------------
# XRD: candidate-phase evidence
# ---------------------------------------------------------------------------


def _align_to_references(obs, ref_lines, tolerance, shift_limit):
    """Single-shift alignment of observed peaks to a reference line list."""
    deltas = []
    for p in obs[:8]:
        near = [
            p["angle"] - r["angle"] for r in ref_lines
            if abs(p["angle"] - r["angle"]) <= tolerance + shift_limit
        ]
        if near:
            deltas.append(min(near, key=abs))
    shift = 0.0
    if deltas:
        shift = sorted(deltas)[len(deltas) // 2]
    shift = max(-shift_limit, min(shift_limit, shift))
    matched = []
    for i, p in enumerate(obs):
        near = [
            (abs(p["angle"] - shift - r["angle"]), r) for r in ref_lines
            if abs(p["angle"] - shift - r["angle"]) <= tolerance
        ]
        if near:
            _, r = min(near, key=lambda t: t[0])
            matched.append({
                "source_index": i,
                "hkl": r["hkl"][0],
                "phase": r.get("phase_name"),
                "reference": float(r["angle"]),
                "reference_intensity": float(r["intensity"]),
                "residual": float(p["angle"] - shift - r["angle"]),
            })
    return float(shift), matched


def _substrate_definition(spec):
    raw = spec.get("substrate")
    if raw is None:
        return []
    if isinstance(raw, str):
        names = [raw]
    elif isinstance(raw, (list, tuple)):
        names = [str(v) for v in raw]
    elif isinstance(raw, dict):
        names = [str(v) for v in raw.get("phases", [])]
    else:
        raise ValueError("substrate must be a phase name or list of phase names")
    if any(not n.strip() for n in names):
        raise ValueError("substrate phase names must be non-empty")
    return names


def _reference_key(line):
    return line["angle"], line["wavelength"], tuple(line["hkl"])


def _withhold_nearby_families(pairs, refs, shift, tolerance):
    """Flag possibilities within ONE observed half-height interval; never deblend or assert contributors."""
    from bisect import bisect_left, bisect_right
    occupied = {_reference_key(line): e["observed_index"] for e, line, peak in pairs if peak is not None}
    ordered = sorted(refs, key=lambda r: r["angle"])
    centers = [r["angle"] for r in ordered]
    withheld = set()
    for entry, primary, peak in pairs:
        if not peak or peak.get("fwhm_basis") != "half_height":
            continue
        lo, hi = peak.get("fwhm_left"), peak.get("fwhm_right")
        if not (all(type(v) in (float,int) and math.isfinite(v) for v in (lo,hi)) and lo < peak["angle"] < hi):
            continue
        # Intersect the measured asymmetric interval with the match cone,
        # then search the local neighborhood rather than every card line.
        lower = max(lo,peak["angle"]-tolerance)-shift
        upper = min(hi,peak["angle"]+tolerance)-shift
        if not lower <= primary["angle"] <= upper:
            continue
        neighborhood = ordered[bisect_left(centers,lower):bisect_right(centers,upper)]
        others = [r for r in neighborhood if set(r["hkl"]) != set(primary["hkl"])
                  and occupied.get(_reference_key(r), entry["observed_index"]) == entry["observed_index"]]
        if not others:
            continue
        choices = sorted([primary, *others], key=lambda v: v["angle"])
        withheld.update(_reference_key(r) for r in choices)
        entry.update(position_match_hkl=entry["hkl"], hkl=None,
                     hkl_families=list(dict.fromkeys(h for r in choices for h in r["hkl"])),
                     possible_references=[{"angle": r["angle"], "d": r["d"],
                         "hkl_families": list(r["hkl"]), "wavelength": r["wavelength"]} for r in choices],
                     measured_half_height_deg=[lo, hi])
    return withheld


def _candidate_evidence(
    candidate, obs, row, *, radiation, span, tolerance, zero_shift, substrate_lines, substrate_assigned, coverage_windows=None
):
    from xrd_library import reflections

    refs = [
        r for r in reflections(row, {"radiation": radiation, "range": span, "coverage_windows":coverage_windows})
        if r["intensity"] >= 1.0
    ]
    if not refs:
        return None
    strong = [r for r in refs if r["intensity"] >= 5.0] or refs[:1]
    matched_raw = candidate["matched"]
    deltas = [float(m["delta"]) for m in matched_raw]
    median_delta = float(np.median(deltas))
    zero_internal = float(candidate["shift"]) + median_delta
    zero_total = float(zero_shift) + zero_internal
    def locate(ang):
        # xrd_library.identify reports matched angles rounded to 4 decimals, so
        # recover the observed peak by nearest angle (well inside tolerance).
        k, p = None, None
        for j, q in enumerate(obs):
            if p is None or abs(q["angle"] - ang) < abs(p["angle"] - ang):
                k, p = j, q
        if p is not None and abs(p["angle"] - ang) <= min(2e-3, tolerance):
            return k, p
        return None, None

    entries = []; pairs = []
    for m in matched_raw:
        ang = float(m["observed"])
        ref_angle = ang - (float(candidate["shift"]) + float(m["delta"]))
        hkl = m["hkl"]
        same = [r for r in refs if hkl in r["hkl"]]
        rline = min(same or refs, key=lambda r: abs(r["angle"] - ref_angle))
        k, p = locate(ang)
        residual = float(m["delta"]) - median_delta
        sub_overlap = any(abs(ang - zero_internal - s["angle"]) <= tolerance for s in substrate_lines)
        entries.append({
            "observed": round(ang, 4),
            "hkl": hkl, "hkl_families":list(rline["hkl"]),
            "reference": round(ref_angle, 4),
            "residual": round(residual, 4),
            "ref_intensity": round(float(rline["intensity"]), 2),
            "ref_d": round(float(rline["d"]), 4) if "d" in rline else None,
            "observed_rel_intensity": round(float(p["relative"]), 2) if p is not None else None,
            "significance": round(float(p["significance"]), 2)
            if p is not None and p.get("significance") is not None else None,
            "substrate_overlap": bool(sub_overlap),
            "observed_overlap": bool(p.get("overlap", False)) if p is not None else False,
            "observed_shoulder": bool(p.get("shoulder", False)) if p is not None else False,
            "observed_index": k,
        })

        pairs.append((entries[-1], rline, p))

    # Edge-trimmed reference centers cannot be scored as present or missing,
    # but may lie inside a measured width and prevent a unique identification.
    near_refs = {_reference_key(r): r for r in refs}
    if coverage_windows and any(p and p.get("fwhm_basis")=="half_height" for _,_,p in pairs):
        full = reflections(row, {"radiation": radiation, "range": span})
        # reflections() normalizes each returned range. Keep the 1% cutoff
        # relative to assessed lines; a strong line in an unmeasured gap must
        # not suppress a plausible neighbor on a measured width.
        scale = max((r["intensity"] for r in full if _reference_key(r) in near_refs), default=0.0)
        for r in full:
            if r["intensity"] >= .01*scale:near_refs.setdefault(_reference_key(r), r)
    withheld = _withhold_nearby_families(pairs, near_refs.values(), float(candidate["shift"]), tolerance)
    non_sub = [e for e in entries if not e["substrate_overlap"]]
    unique = [e for e in non_sub if e["hkl"] is not None]
    strong_matched = [e for e in unique if e["ref_intensity"] >= 20.0]
    matched_ref_angles = [e["reference"] for e in entries]

    missing = [
        r for r in strong
        if _reference_key(r) not in withheld and not any(abs(r["angle"] - a) <= 1e-3 for a in matched_ref_angles)
    ]
    missing.sort(key=lambda r: (-r["intensity"], r["angle"]))
    total_strong = sum(float(r["intensity"]) for r in strong)
    missing_frac = (sum(float(r["intensity"]) for r in missing) / total_strong) if total_strong else 0.0
    strongest = max(strong, key=lambda r: r["intensity"])
    strongest_unresolved = _reference_key(strongest) in withheld
    strongest_missing = not strongest_unresolved and not any(abs(strongest["angle"] - a) <= 1e-3 for a in matched_ref_angles)

    n_obs = len(obs)
    matched_idx = {e["observed_index"] for e in entries if e["observed_index"] is not None}
    non_sub_idx = [k for k in range(n_obs) if k not in substrate_assigned]
    effective_n = len(non_sub_idx)
    unexplained_idx = [k for k in non_sub_idx if k not in matched_idx]
    obs_coverage = len(matched_idx) / n_obs if n_obs else 0.0
    effective_coverage = (
        len([k for k in matched_idx if k not in substrate_assigned]) / effective_n
    ) if effective_n else 0.0
    total_rel = sum(obs[k]["relative"] for k in non_sub_idx)
    unexplained_rel = sum(obs[k]["relative"] for k in unexplained_idx)
    unexplained_frac = (unexplained_rel / total_rel) if total_rel > 0 else 0.0

    # Relative-intensity consistency (preferred orientation / texture screen).
    enhanced, suppressed = [], []
    obs_rel, ref_rel = [], []
    for e in non_sub:
        if e["ref_intensity"] >= 5.0 and e["observed_rel_intensity"] is not None:
            obs_rel.append(e["observed_rel_intensity"])
            ref_rel.append(e["ref_intensity"])
        if e["ref_intensity"] >= 10.0 and e["observed_rel_intensity"] is not None:
            ratio = e["observed_rel_intensity"] / e["ref_intensity"]
            if ratio >= 2.5 and e["observed_rel_intensity"] >= 10.0:
                enhanced.append(e["observed"])
            elif ratio <= 0.35 and e["ref_intensity"] >= 20.0:
                suppressed.append(e["observed"])
    spearman = None
    if len(obs_rel) >= 3 and np.ptp(obs_rel) > 0 and np.ptp(ref_rel) > 0:
        try:
            from scipy.stats import spearmanr

            rho = spearmanr(ref_rel, obs_rel).statistic
            if rho is not None and math.isfinite(float(rho)):
                spearman = float(rho)
        except Exception:  # pragma: no cover - scipy is present in supported environments
            spearman = None
    po_possible = bool(
        (len(enhanced) >= 2 and (spearman is None or spearman <= 0.6))
        or (len(enhanced) >= 3 and spearman is not None and spearman <= 0.3)
    )

    # Multiple maxima or Kα doublets at one reflection are not independent hkl evidence.
    families = {e["hkl"] for e in unique}
    strong_families = {e["hkl"] for e in strong_matched}
    supported = (
        len(families) >= 3
        and len(strong_families) >= 2
        and not strongest_missing
        and missing_frac <= 0.45
        and effective_coverage >= 0.6
        and unexplained_frac <= 0.5
        and any(not e["observed_overlap"] for e in unique)
    )
    if len(families) < 2:
        status = "insufficient_evidence"
    elif supported:
        status = "supported"
    else:
        status = "tentative"

    findings = [
        f"{len(entries)} observed peak(s) within {tolerance:g} deg of calculated lines; "
        f"{len(strong_matched)} on strong lines (>=20% I).",
        f"{len(missing)} of {len(strong)} strong reference lines not observed "
        f"({missing_frac:.0%} of strong-line intensity).",
    ]
    if withheld:
        findings.append("Distinct calculated families fit a single measured half-height interval and match tolerance; "
                        "their presence is unresolved. No unique hkl, missing-line penalty or individual intensity comparison for that feature.")
    if strongest_missing:
        findings.append("The strongest calculated line is not observed.")
    if unexplained_idx:
        findings.append(f"{len(unexplained_idx)} non-substrate observed peak(s) are not explained by this phase.")
    if len(entries) - len(non_sub):
        findings.append(f"{len(entries) - len(non_sub)} match(es) coincide with substrate lines and are discounted.")
    if po_possible:
        findings.append("Relative intensities deviate from the calculated powder pattern; "
                        "preferred orientation or texture is possible.")
    summary = (
        f"{status}: {len(entries)} matched, {len(missing)}/{len(strong)} strong lines missing, "
        f"effective observed coverage {effective_coverage:.0%}, unexplained intensity {unexplained_frac:.0%}"
    )
    return {
        "status": status,
        "score": candidate["score"],
        "shift": candidate["shift"],
        "zero_shift_total": round(zero_total, 4),
        "zero_residual_offset": round(zero_internal, 4),
        "matched": entries,
        "matched_count": len(entries),
        "independent_non_substrate_reflections": len(families),
        "independent_strong_non_substrate_reflections": len(strong_families),
        "matched_non_substrate": len(non_sub),
        "strong_matched_non_substrate": len(strong_matched),
        "strong_line_count": len(strong),
        "observed_coverage": round(obs_coverage, 4),
        "effective_observed_coverage": round(effective_coverage, 4),
        "missing_strong": [
            {"angle": round(float(r["angle"]), 4), "hkl": r["hkl"][0], "intensity": round(float(r["intensity"]), 2)}
            for r in missing[:8]
        ],
        "missing_count": len(missing),
        "missing_intensity_fraction": round(missing_frac, 4),
        "strongest_reference_missing": bool(strongest_missing),
        **({"strongest_reference_unresolved": strongest_unresolved} if withheld else {}),
        "unexplained_observed": [round(float(obs[k]["angle"]), 4) for k in unexplained_idx],
        "unexplained_intensity_fraction": round(unexplained_frac, 4),
        "overlap_affected_matches": sum(1 for e in non_sub if e["observed_overlap"]),
        "substrate_overlapped_matches": len(entries) - len(non_sub),
        "intensity_evidence": {
            "spearman_rank": round(spearman, 3) if spearman is not None else None,
            "enhanced_observed": enhanced,
            "suppressed_observed": suppressed,
            "preferred_orientation_possible": po_possible,
            "note": "Relative intensities depend on texture, sample preparation, overlap and "
                    "structure factors; a mismatch is screening evidence only.",
        },
        "summary": summary,
        "findings": findings,
    }


def _scan_shared_reflections(obs, candidates, *, resolve, co_label=True):
    """Observed peaks claimed by reference lines of more than one candidate phase.

    Uses the same weighting as :func:`match_peaks` (:func:`_shared_weights`):
    unresolved lines (all within ``resolve`` degrees 2θ) get weights from
    independent phase evidence elsewhere in the pattern and from relative
    reference intensity - never from the peak position.  Resolvable lines that
    share one observed peak are reported as ambiguous, or as position-
    distinguished when the peak is closer to one line than to the others by
    more than ``resolve``.  ``obs`` are the sorted observed peaks with
    ``relative`` intensities and ``_idx``; ``candidates`` are the enriched
    phase candidates with ``name``, ``shift`` and ``matched`` entries.
    """
    claims = {}
    for c in candidates:
        for entry in c.get("matched", []):
            k = entry.get("observed_index")
            if k is not None:
                claims.setdefault(k, []).append((c, entry))
    # Independent evidence: peaks only this phase explains (and that do not
    # coincide with a declared substrate line).
    evidence = {}
    seen_families = set()
    for items in claims.values():
        if len(items) == 1 and not items[0][1].get("substrate_overlap"):
            c, entry = items[0]
            family = (c["id"], entry["hkl"])
            if family in seen_families:
                continue
            seen_families.add(family)
            rec = evidence.setdefault(c["name"], {"independent_peaks": 0, "evidence": 0.0})
            rec["independent_peaks"] += 1
            rec["evidence"] += float(entry.get("ref_intensity") or 0.0)

    shared = []
    for k in sorted(claims):
        items = claims[k]
        if len(items) < 2:
            continue
        peak_x = float(obs[k]["angle"])
        cands = []
        for c, entry in items:
            ref_angle = float(entry["reference"])
            cands.append({
                "phase": c["name"], "hkl": entry["hkl"],
                "label": f"{c['name']} {entry['hkl']}",
                "angle": ref_angle, "intensity": entry.get("ref_intensity"),
                "substrate": False, "label_color": None,
                "position_offset": peak_x - (ref_angle + float(c.get("shift") or 0.0)),
            })
        weighted = _shared_weights(cands, evidence)
        for r, (c, entry) in zip(weighted, items):
            r["residual_deg"] = round(
                peak_x - (float(entry["reference"]) + float(c.get("shift") or 0.0)), 4
            )
            r["substrate_overlap"] = bool(entry.get("substrate_overlap"))
            r["candidate_status"] = c.get("status")
        ordered = sorted(weighted, key=lambda r: (-r["weight"], r["angle"], r["label"]))
        positive = [r for r in ordered if r["weight"] > 0]
        names = [r["label"] for r in ordered]
        sep = round(max(r["angle"] for r in weighted) - min(r["angle"] for r in weighted), 4)
        by_offset = sorted(ordered, key=lambda r: abs(r["position_offset_deg"] or 0.0))
        nearest = by_offset[0]
        margin = round(abs(by_offset[1]["position_offset_deg"] or 0.0)
                       - abs(nearest["position_offset_deg"] or 0.0), 4)
        sep_text = f"{sep:.3f}° ≤ resolve {resolve:g}°"
        record = {
            "observed": round(peak_x, 4),
            "observed_index": k,
            "observed_relative_intensity": round(float(obs[k]["relative"]), 2),
            "separation_deg": sep,
            "resolve_deg": resolve,
            "unresolved": bool(sep <= resolve + 1e-12),
            "candidates": ordered,
            "weights": {r["label"]: r["weight"] for r in ordered},
            "nearest": nearest["label"],
            "position_margin_deg": margin,
        }
        if record["unresolved"]:
            record["classification"] = "unresolved_overlap"
            text, fmt = (None, None)
            if len(positive) >= 2 and co_label:
                text, fmt = _composite_label([r["label"] for r in positive])
            if len(positive) == 1:
                record["attribution"] = "weighted"
                record["label"] = positive[0]["label"]
                record["label_format"] = None
                record["note"] = (
                    f"{', '.join(names)} lie within {sep_text}; the peak cannot separate them. "
                    f"Only {positive[0]['label']} has independent matched peaks elsewhere in the "
                    f"pattern, so it carries the weight; alternatives without independent support "
                    "get weight 0. Candidate attribution for review, not a phase confirmation."
                )
            elif text is not None:
                record["attribution"] = "composite"
                record["label"] = text
                record["label_format"] = fmt
                record["note"] = (
                    f"{', '.join(names)} lie within {sep_text}; the peak cannot separate them and "
                    "both phases have independent support. Weights are the relative reference-"
                    "intensity share among supported phases; the composite label is a screening "
                    "suggestion, not a phase confirmation."
                )
            else:
                why = ("composite label would exceed 64 characters"
                       if co_label and len(positive) >= 2 else "co_label is disabled")
                record["attribution"] = "ambiguous"
                record["label"] = None
                record["label_format"] = None
                record["note"] = (
                    f"{', '.join(names)} lie within {sep_text}; the peak cannot separate them "
                    f"({why}); no label assigned. Weights: {_weight_text(ordered)}."
                )
        else:
            record["classification"] = "resolvable_overlap"
            if margin > resolve:
                record["attribution"] = "position_distinguished"
                record["label"] = nearest["label"]
                record["label_format"] = None
                record["note"] = (
                    f"{', '.join(names)} are separated by {sep:.3f}° (> resolve {resolve:g}°), but "
                    f"one observed peak matches them. The peak is closer to {nearest['label']} than "
                    f"to the other line(s) by {margin:.3f}° (> resolve {resolve:g}°), so that line is "
                    "favoured; the other line(s) may be missing or below detection."
                )
            else:
                record["attribution"] = "ambiguous"
                record["label"] = None
                record["label_format"] = None
                record["note"] = (
                    f"{', '.join(names)} are separated by {sep:.3f}° (> resolve {resolve:g}°), but "
                    f"one observed peak matches them and lies within resolve of the tie "
                    f"(margin {margin:.3f}°). Check for a missing or unresolvable peak; weights "
                    f"({_weight_text(ordered)}) are relative-intensity shares only."
                )
        shared.append(record)
    return shared


def screen_peaks(observed, spec, base=Path("."), *, zero_shift=0.0):
    """Score observed peaks against candidate phases and return evidence per candidate.

    ``observed`` holds ``{"angle", "intensity", ...}`` items.  Candidate lists,
    matched/missing lines and scores come from :func:`xrd_library.identify`;
    this function adds coverage, missing-strong-line, overlap, substrate,
    preferred-orientation and residual (second-phase) evidence.  No candidate
    is ever confirmed automatically.  Observed peaks claimed by reference
    lines of several candidate phases are reported in ``shared_reflections``
    with the same weighting as :func:`match_peaks` (``resolve`` degrees 2θ,
    default 0.05); an unresolved overlap is never attributed by peak position.
    """
    from xrd_library import identify, reference_peaks, select

    spec = dict(spec or {})
    if spec.get("coverage_windows") is not None and (spec.get("shift",0)!=0 or zero_shift!=0 or _substrate_definition(spec)):
        raise ValueError("Window coverage requires fixed coordinates and no substrate expansion")
    if spec.get("coverage_windows") is not None:spec["shift"]=0.0
    if not isinstance(observed, list) or not observed:
        raise ValueError("Provide observed peaks as [{angle, intensity}, ...]")
    obs = []
    for item in observed:
        if not isinstance(item, dict) or "angle" not in item:
            raise ValueError("Each observed peak needs angle and intensity")
        angle = _finite(item["angle"], "angle")
        inten = _finite(item.get("intensity", 1.0), "intensity")
        if not 0 < angle < 180 or inten < 0:
            raise ValueError("Check observed peak angles (0 < angle < 180) and non-negative intensities")
        obs.append({**item, "angle": angle, "intensity": inten})
    obs.sort(key=lambda p: p["angle"])
    peak_height = max(p["intensity"] for p in obs) or 1.0
    for k, p in enumerate(obs):
        p["relative"] = 100.0 * p["intensity"] / peak_height
        p["_idx"] = k
    if not any(k in spec for k in ("phases", "composition")):
        raise ValueError("Narrow candidates with sample composition or explicit candidate phases")
    radiation = spec.get("radiation", "CuKa")
    tolerance = _number(spec.get("tolerance", 0.25), 1e-9, 5.0, "tolerance")
    shift_limit = _number(spec.get("shift", 0.15), 0.0, 1.0, "shift")
    resolve = _number(spec.get("resolve", DEFAULT_RESOLVE), 1e-9, 1.0, "resolve")
    co_label = spec.get("co_label", True)
    if type(co_label) is not bool:
        raise ValueError("co_label must be true or false")
    if "top" in spec and (type(spec["top"]) is not int or not 1 <= spec["top"] <= 20):
        raise ValueError("top must be an integer from 1 to 20")
    top = int(spec.get("top", 5))
    zero_shift = _finite(zero_shift, "zero_shift")
    span = spec.get("range") or [
        max(5.0, min(p["angle"] for p in obs) - 8.0),
        min(170.0, max(p["angle"] for p in obs) + 8.0),
    ]
    if (
        not isinstance(span, (list, tuple))
        or len(span) != 2
        or not 0 <= float(span[0]) < float(span[1]) < 180
    ):
        raise ValueError("range must be an ordered 2theta interval inside (0, 180)")
    span = [float(span[0]), float(span[1])]

    id_spec = {
        k: spec[k] for k in ("phases", "composition", "cifs", "libraries", "radiation",
                             "tolerance", "shift", "range", "min_intensity", "coverage_windows")
        if k in spec
    }
    id_spec.update(tolerance=tolerance, shift=shift_limit, radiation=radiation, top=max(top, 12))
    base_result = identify(
        [{"angle": p["angle"], "intensity": p["intensity"]} for p in obs], id_spec, base
    )

    # Substrate lines are identified separately and excluded from sample evidence.
    substrate_names = _substrate_definition(spec)
    substrate = None
    substrate_lines = []
    substrate_assigned = set()
    if substrate_names:
        sub = reference_peaks({
            "phases": substrate_names, "radiation": radiation, "range": span,
            "max_peaks": 16, "min_intensity": 3.0,
        }, base)
        substrate_lines = sub["references"]
        sub_shift, sub_matches = _align_to_references(obs, substrate_lines, tolerance, shift_limit)
        substrate_assigned = {m["source_index"] for m in sub_matches}
        substrate = {
            "phases": sub["phases"],
            "shift": round(sub_shift, 4),
            "matched": sub_matches,
            "assigned_angles": [round(float(obs[i]["angle"]), 4) for i in sorted(substrate_assigned)],
            "reference_source": sub["reference_source"],
            "note": "Substrate peaks are reported separately and excluded from sample-phase "
                    "coverage and unexplained-intensity accounting.",
        }

    enriched = []
    for c in base_result["candidates"]:
        rows, _ = select({"phases": [c["id"]]}, base)
        if len(rows) != 1:
            continue
        evidence = _candidate_evidence(
            c, obs, rows[0], radiation=radiation, span=span, tolerance=tolerance,
            zero_shift=zero_shift, substrate_lines=substrate_lines,
            substrate_assigned=substrate_assigned, coverage_windows=spec.get("coverage_windows"),
        )
        if evidence is None:
            continue
        enriched.append({
            "id": c["id"], "name": c["name"], "formula": c["formula"],
            "space_group": c["space_group"], **evidence,
        })
    rank = {"supported": 2, "tentative": 1, "insufficient_evidence": 0}
    enriched.sort(key=lambda c: (-rank[c["status"]], -c["score"], c["id"]))
    candidates = enriched[:top]

    # Shared reflections: one observed peak claimed by reference lines of
    # several candidate phases, weighted like match_peaks (evidence, intensity).
    shared_reflections = _scan_shared_reflections(obs, enriched, resolve=resolve, co_label=co_label)
    shared_by_peak = {
        r["observed_index"]: [c["label"] for c in r["candidates"]] for r in shared_reflections
    }
    for c in enriched:
        c["shared_count"] = 0
        for m in c["matched"]:
            mine = f"{c['name']} {m.get('position_match_hkl', m['hkl'])}"
            others = [label for label in shared_by_peak.get(m.get("observed_index"), []) if label != mine]
            m["shared_with"] = others
            if others:
                c["shared_count"] += 1
        if c["shared_count"]:
            c["findings"].append(
                f"{c['shared_count']} matched peak(s) coincide with lines of other candidate phases "
                "(see shared_reflections); shared peaks are not exclusive evidence for this phase."
            )

    # Residual / coexisting-phase screen using the leading non-trivial candidate.
    residual = {"peaks": [], "candidates": [], "note": None}
    lead = next((c for c in enriched if c["matched_count"] >= 2 and c["status"] != "insufficient_evidence"), None)
    if lead is not None:
        claimed = {e["observed_index"] for e in lead["matched"] if e["observed_index"] is not None}
        residual_idx = [k for k in range(len(obs)) if k not in claimed and k not in substrate_assigned]
        residual_peaks = [obs[k] for k in residual_idx]
        residual["peaks"] = [
            {"angle": round(float(p["angle"]), 4), "relative_intensity": round(float(p["relative"]), 2)}
            for p in residual_peaks
        ]
        if len(residual_peaks) >= 2:
            res_spec = {
                k: spec[k] for k in ("phases", "composition", "cifs", "libraries", "radiation",
                                     "tolerance", "shift", "range", "min_intensity", "coverage_windows")
                if k in spec
            }
            res_spec.update(tolerance=tolerance, shift=shift_limit, radiation=radiation, top=6)
            res_height = max(p["intensity"] for p in residual_peaks) or 1.0
            residual_obs = [{**p, "intensity": 100.0 * p["intensity"] / res_height} for p in residual_peaks]
            for p in residual_obs:
                p["relative"] = p["intensity"]
            try:
                res_result = identify(
                    [{"angle": p["angle"], "intensity": p["intensity"]} for p in residual_obs],
                    res_spec, base,
                )
            except ValueError:
                res_result = {"candidates": []}
            seen = {lead["id"]} | {c["id"] for c in enriched if c["status"] == "supported"}
            for c in res_result.get("candidates", []):
                if c["id"] in seen:
                    continue
                rows, _ = select({"phases": [c["id"]]}, base)
                if len(rows) != 1:
                    continue
                ev = _candidate_evidence(
                    c, residual_obs, rows[0], radiation=radiation, span=span,
                    tolerance=tolerance, zero_shift=0.0, substrate_lines=[], substrate_assigned=set(),
                    coverage_windows=spec.get("coverage_windows"),
                )
                if ev is None or ev["matched_count"] < 2 or ev["status"] == "insufficient_evidence":
                    continue
                residual["candidates"].append({
                    "id": c["id"], "name": c["name"], "formula": c["formula"],
                    "space_group": c["space_group"], "score": c["score"],
                    "status": ev["status"], "matched": ev["matched"],
                    "matched_count": ev["matched_count"],
                    "missing_intensity_fraction": ev["missing_intensity_fraction"],
                    "explains_residual_coverage": ev["observed_coverage"],
                    "explains_residual_angles": [e["observed"] for e in ev["matched"]],
                    "summary": ev["summary"],
                })
            residual["candidates"].sort(key=lambda c: (-rank[c["status"]], -c["score"], c["id"]))
        sup_angles = {}
        for c in enriched:
            if c["status"] == "supported" and c["id"] != lead["id"]:
                for e in c["matched"]:
                    if e["observed_index"] is not None:
                        sup_angles[round(e["observed"], 4)] = c["name"]
        residual["explained_by_supported"] = sorted({
            sup_angles[round(p["angle"], 4)] for p in residual["peaks"] if round(p["angle"], 4) in sup_angles
        })
        residual["unexplained_by_supported"] = [
            p["angle"] for p in residual["peaks"] if round(p["angle"], 4) not in sup_angles
        ]
        if not residual["peaks"]:
            residual["note"] = "No unexplained non-substrate peaks remain after the leading candidate."
        elif not residual["unexplained_by_supported"]:
            residual["note"] = (
                "Residual peaks are accounted for by other supported candidate(s): "
                + ", ".join(residual["explained_by_supported"])
                + ". Candidates below are the additional possibilities left after the leading phase."
            )
        elif not residual["candidates"]:
            residual["note"] = ("Unexplained peaks remain; no candidate in the supplied pool explains two or "
                               "more of them. Expand the candidate phase list before drawing conclusions.")
        else:
            residual["note"] = "Residual candidates are screened only on peaks left by the leading candidate."

    claimed_total = set(substrate_assigned)
    supported = [c for c in candidates if c["status"] == "supported"]
    for c in supported:
        claimed_total |= {e["observed_index"] for e in c["matched"] if e["observed_index"] is not None}
    explained_fraction = len(claimed_total) / len(obs)
    unresolved = [round(float(obs[k]["angle"]), 4) for k in range(len(obs)) if k not in claimed_total]
    caveats = [
        "Candidate ranking is screening evidence, not phase confirmation. Confirm with composition, "
        "all reflections, sample history and, where relevant, amorphous or nanocrystalline content.",
        "A crystalline phase whose lines fall below detection or are broadened cannot be excluded by absence of peaks.",
        "Reference lines are calculated from published crystal structures; relative intensities are not certified "
        "and vary with preferred orientation, disorder and sample absorption.",
    ]
    if substrate_names:
        caveats.append("Lines of the declared substrate were excluded from sample-phase evidence; overlaps are "
                       "flagged per match as substrate_overlap.")
    if shared_reflections:
        caveats.append(
            f"Observed peaks matched by reference lines of several candidate phases are listed in "
            f"shared_reflections (resolve {resolve:g} deg). An unresolved overlap is weighted by independent "
            "phase evidence and relative reference intensity, never by peak position; it is not a phase "
            "confirmation and its composite suggestion still needs review."
        )
    return {
        "observed": [{k: v for k, v in p.items() if not k.startswith("_")} for p in obs],
        "candidates": candidates,
        "candidate_pool": len(enriched),
        "coexisting": residual["candidates"],
        "residual": residual,
        "substrate": substrate,
        "shared_reflections": shared_reflections,
        "shared_resolution_deg": resolve,
        "excluded_from_candidates": [c for c in enriched[top:] if c["status"] != "insufficient_evidence"][:5],
        "assessment": {
            "supported": [{"id": c["id"], "name": c["name"], "score": c["score"],
                           "matched_count": c["matched_count"]} for c in supported],
            "tentative": [{"id": c["id"], "name": c["name"], "score": c["score"],
                           "matched_count": c["matched_count"]}
                          for c in candidates if c["status"] == "tentative"],
            "insufficient": [c["name"] for c in candidates if c["status"] == "insufficient_evidence"],
            "coexisting_candidates": [c["name"] for c in residual["candidates"]],
            "explained_observed_fraction": round(explained_fraction, 4),
            "unresolved_observed": unresolved,
            "shared_observed": [
                {"observed": r["observed"], "candidates": [c["label"] for c in r["candidates"]],
                 "attribution": r["attribution"], "label": r["label"]}
                for r in shared_reflections
            ],
            "confirmation": "none",
            "note": "No phase is confirmed automatically; supported/tentative statuses summarise current evidence only.",
        },
        "radiation": radiation,
        "span": span,
        "tolerance": tolerance,
        "shift_limit": shift_limit,
        "zero_shift_deg": round(float(zero_shift), 4),
        "reference_note": base_result["reference_note"],
        "unmatched_phases": base_result.get("unmatched", []),
        "caveats": caveats,
        "review_required": True,
    }


def identify_scan(x, y, spec=None, base=Path("."), *, scan_windows=None):
    """Find peaks in a raw XRD scan and evaluate candidate phases with evidence."""
    spec = dict(spec or {})
    pf_keys = ("smoothing", "polyorder", "baseline_lambda", "baseline_p", "sigmas", "min_snr",
               "confirm_sigmas", "min_separation", "min_fwhm", "broad_fwhm", "shoulders", "shoulder_sigmas")
    options={k:spec[k] for k in pf_keys if k in spec}
    if scan_windows is None:
        scan=find_xrd_peaks(x,y,**options)
    else:
        from xrd_windows import local_peaks
        scan,coverage=local_peaks(x,y,scan_windows,options,find_xrd_peaks,float(spec.get("tolerance",.25)))
        if spec.get("shift",0)!=0 or spec.get("zero_shift",0)!=0 or _substrate_definition(spec):
            raise ValueError("Window-aware screening currently uses explicit candidates with no fitted shift or substrate")
        spec.update(coverage_windows=coverage,shift=0.0)
    zero_shift = _number(spec.get("zero_shift", 0.0), -5.0, 5.0, "zero_shift")
    include = bool(spec.get("include_shoulders", False))
    source_peaks = scan["peaks"] + (scan["shoulders"] if include else [])
    source_peaks = sorted(source_peaks, key=lambda p: p["angle"])
    if not source_peaks:
        raise ValueError("No peaks exceed the significance thresholds; review smoothing, sigmas or data")
    observed = []
    for p in source_peaks:
        observed.append({
            "angle": float(p["angle"]) - zero_shift,
            "intensity": float(p["height"]),
            "measured_angle": float(p["angle"]),
            "fwhm": p.get("fwhm"),
            "fwhm_basis": p.get("fwhm_basis"),
            # Same zero-corrected coordinates as observed.angle; do not infer a symmetric width.
            "fwhm_left": None if p.get("fwhm_left") is None else float(p["fwhm_left"])-zero_shift,
            "fwhm_right": None if p.get("fwhm_right") is None else float(p["fwhm_right"])-zero_shift,
            "area": p.get("area"),
            "significance": p.get("significance"),
            "overlap": bool(p.get("overlap", False)),
            "shoulder": bool(p.get("shoulder", False) or p.get("kind") == "shoulder_candidate"),
            "kind": p.get("kind", "peak"),
        })
    # Missing reflections must be assessed across the measured scan, not only
    # between detected peaks. Range is expressed on the zero-corrected axis.
    spec.setdefault("range", [max(0.0, float(min(x)) - zero_shift),
                              min(179.999999, float(max(x)) - zero_shift)])
    result = screen_peaks(observed, spec, base, zero_shift=zero_shift)
    result["peaks"] = scan["peaks"]
    result["shoulders"] = scan["shoulders"]
    result["peak_finding"] = ({"per_window":scan["per_window"],"coverage_windows_deg":coverage,
        "scope":"Each declared scan window is searched separately. Only reference centers at least one matching tolerance from an acquired edge are assessed; gaps and edges are not missing reflections. No shift fitted."}
        if scan_windows is not None else {k:scan[k] for k in ("noise","background","smoothing","metadata")})
    result["zero_shift_deg"] = zero_shift
    return result


def identify_table(path, spec=None, base=Path(".")):
    x, y = read_xy(path, axis_kind="2theta")
    return identify_scan(x, y, spec, base)


# ---------------------------------------------------------------------------
# XANES: edge candidates, regions, features, comparisons, zoom recommendation
# ---------------------------------------------------------------------------

XANES_QUESTIONS = ("edge_shift", "white_line", "feature", "difference", "overall")


def _auto_savgol_window(n, cap=11):
    w = min(cap, n // 3)
    if w % 2 == 0:
        w -= 1
    return w if w >= 5 else 0


def _is_xy_pair(obj):
    if isinstance(obj, (tuple, list)) and len(obj) == 2 and not isinstance(obj[0], str):
        try:
            a = np.asarray(obj[0], dtype=float)
            b = np.asarray(obj[1], dtype=float)
        except (TypeError, ValueError):
            return False
        return a.ndim == 1 and b.ndim == 1 and a.size >= 2 and b.size >= 2
    return False


def _reference_list(reference):
    if reference is None:
        return []
    if _is_xy_pair(reference):
        return [("reference", reference[0], reference[1])]
    if isinstance(reference, tuple) and len(reference) == 3 and isinstance(reference[0], str):
        return [(reference[0], reference[1], reference[2])]
    if isinstance(reference, (list, tuple)):
        out = []
        for item in reference:
            if _is_xy_pair(item):
                out.append(("reference", item[0], item[1]))
            elif (
                isinstance(item, (list, tuple))
                and len(item) == 3
                and isinstance(item[0], str)
            ):
                out.append((item[0], item[1], item[2]))
            else:
                raise ValueError("reference entries must be (x, y) or (name, x, y)")
        return out
    raise ValueError("reference must be (x, y), (name, x, y) or a list of them")


class XanesUnsupportedEdge(ValueError):
    """A reproducible numerical observation is possible, not an interpolated physical edge."""
    def __init__(self,message,**evidence):
        super().__init__(message)
        self.evidence=evidence


def _isolated_energy_gaps(x):
    """Question an isolated step >12 times *both* neighboring local step medians.
    This does not split variable-step scans or assert what happened in the gap.
    """
    d=np.diff(x)
    if len(d)<7:return []
    # Preselect against the immediate neighbors; check two local three-step medians.
    pos=np.nonzero((d[3:-3]>12*d[2:-4])&(d[3:-3]>12*d[4:-2]))[0]+3
    return [(int(i),float(x[i]),float(x[i+1])) for i in pos
            if d[i]>12*max(float(np.median(d[i-3:i])),float(np.median(d[i+1:i+4])))]


def _reject_xanes_gap(low,high):
    raise XanesUnsupportedEdge(f"No measured energies between {low:g} and {high:g} eV; "
        "do not interpolate a unique edge or a complete rise through this gap.",
        status="unsampled_energy_interval",sampled_bracket_eV=[low,high],main_edge_assignment="unassigned")


def _reversing_rise_review(x, y, derivative, candidates, first_onset, first_end, near_end, sigma_y,
                           cross_left, cross_right):
    """Conservative display warning, not edge assignment or a model for oxidation state.

    Use the current smoothed signal, measured noise and the existing 10%-of-local-slope
    definition for each rise. A resolved early maximum must give back at least two
    thirds of its excursion, then another broader rise must stay high in two sampled
    intervals. No extrapolation, interpolation through data gaps or element-specific E0.
    """
    if len(candidates)<2:return None
    first=candidates[0];i=first["sample_index"];first_width=first_end-first_onset
    if first_width<=0:return None

    def band(a,b):
        if b<=a or a<x[0] or b>x[-1]:return None
        idx=np.flatnonzero((x>=a)&(x<=b))
        if len(idx)<3:return None
        # Reject poorly sampled support, including a large internal gap.
        if np.max(np.diff(np.r_[a,x[idx],b]))>.45*(b-a):return None
        return float(np.median(y[idx])),float(np.percentile(y[idx],25))

    before=band(first_onset-first_width,first_onset)
    if before is None:return None
    baseline=before[0]; noise_floor=max(8*float(sigma_y),1e-12)
    results=[]
    for c in sorted(candidates[1:],key=lambda v:v["energy"]):
        k=c["sample_index"]
        if not first_end<c["energy"]<near_end or derivative[k]<.12*derivative[i]:continue
        level=.1*derivative[k]
        lo,hi=cross_left(level,k),cross_right(level,k)
        width=hi-lo
        if lo<=first_end or width<1.5*first_width or hi+width>near_end:continue
        j=int(np.searchsorted(x,lo));last=int(np.searchsorted(x,hi+width,side="right"))
        if j<=i+2 or last<=j or np.max(np.diff(x[i:last]))>.45*min(first_width,width):continue
        peak=i+int(np.argmax(y[i:j+1]))
        valley=peak+int(np.argmin(y[peak:k+1]))
        if valley<=peak+1:continue
        excursion=float(y[peak]-baseline);fall=float(y[peak]-y[valley])
        if excursion<noise_floor or fall<max(noise_floor,2*excursion/3):continue
        bands=[(hi,hi+.5*width),(hi+.5*width,hi+width)]
        support=[band(a,b) for a,b in bands]
        if any(row is None for row in support):continue
        floor=max(baseline+.5*excursion,float(y[valley])+.5*excursion)
        if min(row[1] for row in support)<floor:continue
        if any(abs(r["rise_bounds_eV"][0]-lo)<.03*width and abs(r["rise_bounds_eV"][1]-hi)<.03*width for r in results):continue
        results.append({"rise_bounds_eV":[round(float(lo),4),round(float(hi),4)],
                        "positive_derivative_features_eV":[v["energy"] for v in candidates if lo<=v["energy"]<=hi],
                        "early_peak_eV":round(float(x[peak]),4),"return_eV":round(float(x[valley]),4),
                        "early_excursion":round(excursion,6),"returned_fraction":round(fall/excursion,4),
                        "post_checks_eV":[[round(float(a),4),round(float(b),4)] for a,b in bands],
                        "post_check_lower_quartiles":[round(v[1],6) for v in support]})
    if not results:return None
    return {"decision":"review_multiple_rises","main_edge_assignment":"unassigned",
            "strongest_derivative_eV":first["energy"],"first_rise_eV":[round(first_onset,4),round(first_end,4)],
            "local_baseline_interval_eV":[round(first_onset-first_width,4),round(first_onset,4)],"local_baseline_median":round(baseline,6),
            "signal_noise_floor_8sigma":round(noise_floor,7),"later_rises":results,
            "scope":"A sharp rise reversed before a broader, sustained rise. These are observed feature candidates, not automatically assigned physical edges."}


def analyze_xanes(x, y, spec=None, reference=None):
    """Analyse one XANES spectrum; optionally compare against reference spectra.

    ``reference`` is ``(x_ref, y_ref)``, ``(name, x_ref, y_ref)`` or a list of
    such items.  Energy values are treated as eV as supplied.  Regions come
    from the data (derivative edge candidates, onset/end of the steep rise and
    the near-edge width), never from the geometric centre of the axis.
    """
    from scipy.signal import find_peaks, savgol_filter

    spec = dict(spec or {})
    xa, ya, flipped = _prepare_xy(x, y, minimum=20)
    n = len(xa)
    steps = np.diff(xa)
    step = float(np.median(steps))
    uniform = bool(np.allclose(steps, step, rtol=1e-3, atol=1e-9))
    span = float(xa[-1] - xa[0])

    smoothing = spec.get("smoothing", "auto")
    if smoothing == "auto":
        win = _auto_savgol_window(n)
    elif smoothing in (0, False, None):
        win = 0
    elif type(smoothing) is int and smoothing >= 5 and smoothing % 2 and smoothing <= n:
        win = smoothing
    else:
        raise ValueError("XANES smoothing must be an odd sample count >= 5 or 'auto'")
    ys = savgol_filter(ya, win, 3, mode="interp") if win else ya.copy()
    sigma_y = max(_noise_sigma(ya), 1e-9 * max(float(np.ptp(ya)), 1.0))
    gain = _savgol_gain(win, 3) if win else 1.0
    sigma_ys = max(sigma_y * gain, 1e-12 * max(float(np.ptp(ya)), 1.0))

    d1 = np.gradient(ys, xa)
    if win and uniform:
        sigma_d1 = max(sigma_y * _savgol_gain(win, 3, deriv=1, delta=step), 1e-12)
    else:
        sigma_d1 = max(_noise_sigma(d1), 1e-12)
    d1max = float(d1.max())
    if not d1max > 0 or not math.isfinite(d1max):
        raise XanesUnsupportedEdge("No positive absorption-edge derivative in the measured spectrum.",status="no_positive_derivative",main_edge_assignment="unassigned")

    cand, cprops = find_peaks(
        d1,
        prominence=max(5.0 * sigma_d1, 0.02 * d1max),
        height=max(3.0 * sigma_d1, 0.05 * d1max),
        distance=max(1, int(round(max(1.0, 0.0005 * span) / step))),
    )
    if cand.size == 0:
        raise XanesUnsupportedEdge("No resolved positive feature in the first derivative.",status="no_resolved_positive_derivative",main_edge_assignment="unassigned")
    order = np.argsort(d1[cand])[::-1]
    candidates = []
    for oi in order:
        k = int(oi)
        j = int(cand[k])
        xe, _, _ = _parabolic_vertex(xa, d1, j)
        candidates.append({
            "energy": round(float(xe), 4),
            "derivative": round(float(d1[j]), 6),
            "prominence": round(float(cprops["prominences"][k]), 6),
            "sample_index": j,
        })
    edge = candidates[0]
    e_idx = edge["sample_index"]
    edge_e = edge["energy"]
    d1p = float(d1[e_idx])
    thresh = 0.1 * d1p

    def cross_left(level, start):
        j = start
        while j > 0 and d1[j] >= level:
            j -= 1
        if d1[j] >= level:
            return float(xa[0])
        if d1[j + 1] == d1[j]:
            return float(xa[j])
        frac = (level - d1[j]) / (d1[j + 1] - d1[j])
        return float(xa[j] + frac * (xa[j + 1] - xa[j]))

    def cross_right(level, start):
        j = start
        m = len(xa)
        while j < m - 1 and d1[j] >= level:
            j += 1
        if d1[j] >= level:
            return float(xa[-1])
        if d1[j - 1] == d1[j]:
            return float(xa[j])
        frac = (d1[j - 1] - level) / (d1[j - 1] - d1[j])
        return float(xa[j - 1] + frac * (xa[j] - xa[j - 1]))

    onset = cross_left(thresh, e_idx)
    edge_end = cross_right(thresh, e_idx)
    # A derivative/vertex reconstructed across a large, locally unsupported interval
    # is not a measured energy. A remote gap does not invalidate an unrelated local rise.
    for gi,lo,hi in _isolated_energy_gaps(xa):
        if lo<edge_e<hi or (gi>=e_idx-max(2,win//2+1) and gi<=e_idx+max(2,win//2+1)
                               and lo<edge_end and hi>onset):
            _reject_xanes_gap(lo,hi)
    if not edge_end > onset:
        edge_end = min(float(xa[-1]), edge_e + max(1.0, 0.001 * span))
    near_width = _number(spec.get("near_edge_width", 50.0), 1.0, 500.0, "near_edge_width")
    near_end = min(float(xa[-1]), edge_e + near_width)
    if near_end <= edge_end:
        near_end = min(float(xa[-1]), edge_end + near_width)

    pre_mask = xa <= onset
    pre_mean = float(np.mean(ya[pre_mask])) if pre_mask.any() else float(ya[0])
    post_mask = xa >= edge_end
    post_median = float(np.median(ya[post_mask])) if post_mask.any() else float(ya[-1])
    jump = float(post_median - pre_mean)
    if jump<=max(8*sigma_ys,1e-12):
        raise XanesUnsupportedEdge("No supported positive net step in the sampled pre-/post-regions. "
            "The local derivative maximum is not a physical edge; do not normalize by an invented step.",
            status="no_supported_positive_net_step",main_edge_assignment="unassigned",
            local_derivative_feature_eV=edge_e,observed_pre_region_mean=pre_mean,
            observed_post_region_median=post_median,observed_net_change=jump,
            pre_region_eV=[float(xa[0]),float(onset)],post_region_eV=[float(edge_end),float(xa[-1])],
            post_median_basis="median of the observed intensities in the stated post-region")

    # Near-edge features (white line and secondary peaks) from the smoothed trace.
    feat_thr = max(4.0 * sigma_ys, 0.02 * jump)
    idx_near = np.flatnonzero((xa >= edge_e) & (xa <= near_end))
    y_feats, feat_indices = [], []
    if len(idx_near) >= 3:
        seg = ys[idx_near[0] : idx_near[-1] + 1]
        pks, pr = find_peaks(seg, prominence=feat_thr)
        for k, j in enumerate(pks):
            gi = int(idx_near[0] + j)
            xe, ye, _ = _parabolic_vertex(xa, ys, gi)
            y_feats.append({
                "energy": round(float(xe), 4), "mu": round(float(ys[gi]), 6),
                "prominence": round(float(pr["prominences"][k]), 6),
                "normalized_prominence": round(float(pr["prominences"][k] / jump), 4),
                "kind": "near_edge_peak", "_i": gi, "_mu": float(ys[gi]),
            })
            feat_indices.append(gi)
    # Detect other resolved maxima beyond the *selection* window as well.
    # An isolated resonance may cross half height outside that window; a
    # crossing past another resolved resonance is not local to this peak.
    # Use the same prominence/noise criterion as for selecting features,
    # not an arbitrary maximum width or a fixed number of eV on either side.
    maxima = frozenset(feat_indices)
    guards = np.union1d(feat_indices, find_peaks(ys, prominence=feat_thr)[0]).astype(int)

    def local_crossings(i, height):
        if i not in maxima:
            return None  # a derivative shoulder is not an absorption maximum
        pos = int(np.searchsorted(guards, i))
        left = int(guards[pos - 1]) if pos else 0
        right = int(guards[pos + 1]) if pos + 1 < len(guards) else len(xa) - 1
        interval = slice(left, right + 1)
        baseline = ys[i] - height
        return _half_height_width(xa[interval], ys[interval] - baseline, i - left, height)

    i_edge = int(np.searchsorted(xa, edge_end))
    i_edge = min(max(i_edge, 0), n - 1)

    half_span = max(2, int(round(3.0 / step)))

    def apply_local_width(f):
        gi = f["_i"]
        if gi >= i_edge:
            # Step-side continuum between the edge end and the feature ...
            base_level = float(np.min(ys[i_edge : gi + 1]))
            # ... or the lower edge of a +/-3 eV neighbourhood, whichever is lower:
            # a white line sitting right on the step has no step-side continuum.
            base_level = min(
                base_level,
                float(np.min(ys[max(0, gi - half_span) : min(n - 1, gi + half_span) + 1])),
            )
        else:
            base_level = float(np.min(ys[max(0, gi - half_span) : min(n - 1, gi + half_span) + 1]))
        c = local_crossings(gi, ys[gi] - base_level)
        f["fwhm"] = round(c[1] - c[0], 4) if c else None
        f["fwhm_crossings_eV"] = [round(v, 4) for v in c] if c else None
        f["fwhm_status"] = ("resolved_local_half_height" if c else
                            "unresolved_local_crossings" if gi in maxima else "not_an_absorption_maximum")
        pc = local_crossings(gi, f["prominence"]) if f["prominence"] else None
        f["width_half_prominence_eV"] = round(pc[1] - pc[0], 4) if pc else None
        f["local_baseline"] = round(base_level, 6)

    for f in y_feats:
        apply_local_width(f)

    # First-derivative features beyond the edge rise (shoulders without a y maximum).
    for c in candidates[1:]:
        if not edge_end < c["energy"] <= near_end:
            continue
        j = c["sample_index"]
        if c["prominence"] < max(5.0 * sigma_d1, 0.08 * d1max):
            continue
        # A derivative peak on the flank of an existing near-edge maximum is
        # part of that peak, not a separate feature.
        if any(
            abs(xa[j] - xa[g]) <= max(2.0 * step, 0.5 * (y_feats[k].get("fwhm") or 0.0), 1.5)
            for k, g in enumerate(feat_indices)
        ):
            continue
        item = {
            "energy": round(float(c["energy"]), 4), "mu": round(float(ys[j]), 6),
            "prominence": None, "normalized_prominence": None,
            "kind": "derivative_feature", "_i": j, "_mu": float(ys[j]),
        }
        apply_local_width(item)
        y_feats.append(item)
        feat_indices.append(j)
    # A derivative shoulder (including a scan cut off on a rising flank) is
    # not an observed absorption maximum and cannot be identified as a white line.
    wl = max((f for f in y_feats if f["kind"] == "near_edge_peak"),
             key=lambda f: f["_mu"], default=None)
    if wl is not None and not (wl["energy"] >= edge_e and wl["_mu"] > pre_mean):
        wl = None

    features = []
    white_line = None
    for f in y_feats:
        item = {k: v for k, v in f.items() if not k.startswith("_")}
        item["role"] = "white_line" if f is wl else "feature"
        if f is wl:
            item["height_above_pre_edge"] = round(float(f["_mu"] - pre_mean), 6)
            item["step_fraction"] = round(float((f["_mu"] - pre_mean) / jump), 4)
            white_line = dict(item)
        features.append(item)

    # Pre-edge features (e.g. weak 1s -> 3d transitions).
    pre_features = []
    pre_idx = np.flatnonzero((xa >= xa[0]) & (xa <= onset))
    if len(pre_idx) >= 5:
        seg = ys[pre_idx[0] : pre_idx[-1] + 1]
        pre_thr = max(4.0 * sigma_ys, 0.005 * jump)
        pks, pr = find_peaks(seg, prominence=pre_thr)
        for k, j in enumerate(pks):
            gi = int(pre_idx[0] + j)
            xe, _, _ = _parabolic_vertex(xa, ys, gi)
            pre_features.append({
                "energy": round(float(xe), 4), "mu": round(float(ys[gi]), 6),
                "prominence": round(float(pr["prominences"][k]), 6),
                "normalized_prominence": round(float(pr["prominences"][k] / jump), 4),
            })

    analysis = {
        "edge": {
            "energy": round(float(edge_e), 4),
            "onset": round(float(onset), 4),
            "end": round(float(edge_end), 4),
            "derivative_peak": round(d1p, 6),
            "candidates": candidates,
            "method": "smoothed first derivative maximum; onset/end where the derivative crosses 10% of the peak",
        },
        "edge_step": round(float(jump), 6) or float(jump),
        "pre_edge_mean": round(float(pre_mean), 6),
        "post_edge_median": round(float(post_median), 6),
        "regions": {
            "pre_edge": [round(float(xa[0]), 4), round(float(onset), 4)],
            "edge_rise": [round(float(onset), 4), round(float(edge_end), 4)],
            "near_edge": [round(float(onset), 4), round(float(near_end), 4)],
            "post_edge": [round(float(near_end), 4), round(float(xa[-1]), 4)],
        },
        "white_line": white_line,
        "features": features,
        "pre_edge_features": pre_features,
        "noise": {
            "sigma": float(sigma_y), "smoothed_sigma": float(sigma_ys), "derivative_sigma": float(sigma_d1),
        },
        "smoothing": {
            "window": win or None, "polyorder": 3 if win else None,
            "note": "smoothed trace used for derivative/feature location only; raw values are not modified",
        },
        "metadata": {
            "samples": n, "ascending_input": not flipped, "x_range": [float(xa[0]), float(xa[-1])],
            "step": step, "uniform_step": uniform, "energy_unit": "as supplied (assumed eV)",
        },
        "comparisons": [],
        "review_required": True,
    }
    review=_reversing_rise_review(xa,ys,d1,candidates,onset,edge_end,near_end,sigma_y,cross_left,cross_right)
    analysis["edge"]["interpretation"]="Operational maximum of the smoothed first derivative, not a unique physical main-edge assignment or oxidation state."
    if review is not None:
        analysis["edge"]["feature_review"]=review
        # Largest absorption peak after the derivative landmark is not necessarily a white line.
        if analysis["white_line"] is not None:
            analysis["local_maximum_candidate"]={**analysis["white_line"],"role":"local_maximum_candidate"}
            analysis["white_line"]=None
            for f in analysis["features"]:
                if f["role"]=="white_line":f["role"]="local_maximum_candidate"
    core = analysis

    for ref_name, rx, ry in _reference_list(reference):
        rxa, rya, _ = _prepare_xy(rx, ry, minimum=20)
        for _,low,high in _isolated_energy_gaps(xa)+_isolated_energy_gaps(rxa):
            if high>max(xa[0],rxa[0]) and low<min(xa[-1],rxa[-1]):_reject_xanes_gap(low,high)
        sub_spec = {k: spec[k] for k in ("smoothing", "near_edge_width") if k in spec}
        ref_an = analyze_xanes(rxa, rya, sub_spec)
        lo = max(float(xa[0]), float(rxa[0]))
        hi = min(float(xa[-1]), float(rxa[-1]))
        if not hi > lo:
            raise ValueError("Spectra do not overlap in energy")
        same_grid = len(xa) == len(rxa) and bool(np.allclose(xa, rxa, rtol=0, atol=1e-9))
        if same_grid:
            grid = xa.copy()
            s_vals, r_vals = ya.copy(), rya.copy()
        else:
            m = min(len(xa), len(rxa), 2001)
            grid = np.linspace(lo, hi, m)
            s_vals = np.interp(grid, xa, ya)
            r_vals = np.interp(grid, rxa, rya)
        norm_s = (s_vals - core["pre_edge_mean"]) / core["edge_step"]
        norm_r = (r_vals - ref_an["pre_edge_mean"]) / ref_an["edge_step"]
        delta = norm_s - norm_r
        k_max = int(np.argmax(np.abs(delta)))
        max_dev = float(abs(delta[k_max]))
        e_max = float(grid[k_max])

        # Difference interval near the edge and near-edge region.
        w_lo = max(lo, core["edge"]["onset"] - 0.5 * max(core["edge"]["end"] - core["edge"]["onset"], 2.0))
        w_hi = min(hi, max(core["regions"]["near_edge"][1], ref_an["regions"]["near_edge"][1]))
        delta_region = None
        if max_dev >= 0.05:
            win = (grid >= w_lo) & (grid <= w_hi)
            absd = np.abs(delta) * win
            thr = max(0.05, 0.3 * float(absd.max()))
            marked = np.flatnonzero((absd >= thr) & win)
            if marked.size:
                runs = []
                start = prev = int(marked[0])
                for kk in marked[1:]:
                    kk = int(kk)
                    if kk - prev <= 3:
                        prev = kk
                        continue
                    runs.append((start, prev))
                    start = prev = kk
                runs.append((start, prev))
                a, b = max(runs, key=lambda r: float(np.sum(absd[r[0] : r[1] + 1])))
                while a > 0 and win[a - 1] and abs(delta[a - 1]) >= 0.02:
                    a -= 1
                while b < len(grid) - 1 and win[b + 1] and abs(delta[b + 1]) >= 0.02:
                    b += 1
                delta_region = [round(float(grid[a]), 4), round(float(grid[b]), 4)]

        feature_shifts = []
        for f in core["features"]:
            if not ref_an["features"]:
                continue
            nearest = min(ref_an["features"], key=lambda g: abs(g["energy"] - f["energy"]))
            if abs(nearest["energy"] - f["energy"]) <= 8.0:
                feature_shifts.append({
                    "sample_energy": f["energy"], "reference_energy": nearest["energy"],
                    "shift_eV": round(float(f["energy"] - nearest["energy"]), 4),
                    "role": f["role"],
                })
        wl_s, wl_r = core["white_line"], ref_an["white_line"]
        analysis["comparisons"].append({
            "name": ref_name,
            "common_grid": [round(lo, 4), round(hi, 4)],
            "resampled": not same_grid,
            "edge_energy": core["edge"]["energy"],
            "reference_edge_energy": ref_an["edge"]["energy"],
            "derivative_feature_shift_eV":round(float(core["edge"]["energy"]-ref_an["edge"]["energy"]),4),
            "shift_definition":"difference of operational derivative landmarks; not proof of homologous physical edges",
            **({"reference_feature_review":ref_an["edge"]["feature_review"]} if ref_an["edge"].get("feature_review") else {}),
            "edge_shift_eV": (None if core["edge"].get("feature_review") or ref_an["edge"].get("feature_review")
                              else round(float(core["edge"]["energy"]-ref_an["edge"]["energy"]),4)),
            "white_line_shift_eV": round(float(wl_s["energy"] - wl_r["energy"]), 4)
            if wl_s and wl_r else None,
            "white_line_step_fraction_change": round(float(wl_s["step_fraction"] - wl_r["step_fraction"]), 4)
            if wl_s and wl_r else None,
            "max_normalized_difference": round(max_dev, 4),
            "max_difference_energy": round(e_max, 4),
            "difference_region": delta_region,
            "feature_shifts": feature_shifts,
        })
        core["comparisons"][-1]["note"] = (
            "Normalized difference (each spectrum divided by its edge step) on the common energy grid; "
            + ("interpolated for comparison only" if not same_grid else "identical grid, no interpolation")
        )
    return analysis


def xanes_zoom(x, y=None, spec=None, reference=None):
    """Recommend a zoom region for a specific XANES question.

    ``spec["question"]`` is one of ``edge_shift``, ``white_line``, ``feature``,
    ``difference`` or ``overall``.  Each selects a different data-derived
    window; the region never comes from the geometric centre or a fixed
    fraction of the axis.  With no question, the choice is inferred from the
    observed features and reported as inferred.

    For several spectra call ``xanes_zoom(names_and_spectra, None, spec)``
    where ``names_and_spectra`` is ``[(x, y), ...]`` or ``{name: (x, y)}``;
    that dispatches to :func:`xanes_zoom_multi` and never falls back to the
    single-spectrum path.  With a single spectrum ``y`` is required and the
    behaviour is unchanged.
    """
    if y is None:
        return xanes_zoom_multi(None, x, spec, reference)
    spec = dict(spec or {})
    xa, ya, _ = _prepare_xy(x, y, minimum=20)
    question = spec.get("question")
    analysis = analyze_xanes(xa, ya, spec, reference)
    step = float(analysis["metadata"]["step"])
    inferred = False
    wl = analysis["white_line"]
    edge = analysis["edge"]
    xmin, xmax = analysis["metadata"]["x_range"]
    span = xmax - xmin
    onset, edge_e, edge_end = edge["onset"], edge["energy"], edge["end"]
    near_end = analysis["regions"]["near_edge"][1]
    others = [f for f in analysis["features"] if f["role"] != "white_line"]
    good_cmp = [c for c in analysis["comparisons"] if c.get("difference_region")]
    if question is None:
        inferred = True
        if good_cmp:
            question = "difference"
        elif wl is not None and wl.get("step_fraction") is not None and wl["step_fraction"] >= 1.25:
            question = "white_line"
        elif others:
            question = "feature"
        else:
            question = "edge_shift"
    if question not in XANES_QUESTIONS:
        raise ValueError("question must be one of " + ", ".join(XANES_QUESTIONS))
    rise = max(edge_end - onset, 1.0)

    if question == "edge_shift":
        pad = max(3.0, 0.5 * rise)
        lo = onset - pad
        hi = edge_end + max(pad, rise)
        reason = (
            f"edge position: steep rise runs {onset:.2f} to {edge_end:.2f} eV with inflection {edge_e:.2f} eV; "
            f"window spans the pre-edge baseline, the full rise and the plateau right after it (pad {pad:.1f} eV)"
        )
        evidence = {"edge_energy": edge_e, "onset": onset, "steep_rise_end": edge_end}
        reviews=[v for v in [edge.get("feature_review"),*[c.get("reference_feature_review") for c in analysis["comparisons"]]] if v]
        if reviews:
            evidence["derivative_feature_only_window_eV"]=[round(lo,4),round(hi,4)]
            evidence["main_edge_assignment"]="unassigned"
            lo=min(lo,min(v["first_rise_eV"][0] for v in reviews))
            hi=max(hi,max(b["post_checks_eV"][-1][1] for v in reviews for b in v["later_rises"]))
            reason=(f"Sample derivative maximum: {edge_e:.2f} eV. A sharp feature reverses before a later broader sustained rise in the sample or reference. "
                    "The display includes both; neither is automatically assigned as the main absorption edge.")

    elif question == "white_line":
        if wl is None:
            raise ValueError("No near-edge maximum above the edge for a white-line zoom; "
                             "use edge_shift, feature or overall")
        fwhm = wl.get("fwhm")
        if fwhm and fwhm > 0:
            half = 0.5 * fwhm
            basis = f"measured FWHM {fwhm:.2f} eV"
        elif wl.get("width_half_prominence_eV"):
            half = wl["width_half_prominence_eV"] / 2
            basis = f"unresolved FWHM; local half-prominence width {2 * half:.2f} eV for display only"
        else:
            right = min(near_end, max(wl["energy"] + 1.0, edge_end + 0.5 * rise))
            left = max(edge_end, edge_e)
            half = max(1.0, 0.5 * max(right - left, 2.0))
            basis = f"no measurable FWHM; half-width from edge-to-near-edge span ({half:.2f} eV)"
        lo = wl["energy"] - 2.0 * half
        hi = wl["energy"] + 2.0 * half
        reason = (
            f"white line at {wl['energy']:.2f} eV ({basis}); window is +/-2 half-widths around the white line "
            "to show its height, width and any shift"
        )
        evidence = {"white_line_energy": wl["energy"], "white_line_step_fraction": wl.get("step_fraction"),
                    "white_line_fwhm": fwhm, "half_width": half}
    elif question == "feature":
        chosen = None
        target = spec.get("feature_energy")
        if target is not None:
            target = _finite(target, "feature_energy")
            pool = analysis["features"] or []
            if pool:
                nearest = min(pool, key=lambda f: abs(f["energy"] - target))
                chosen = nearest if abs(nearest["energy"] - target) <= 15.0 else None
            if chosen is None:
                chosen = {"energy": target, "fwhm": None, "role": "requested"}
        else:
            differ = [c for c in good_cmp if c.get("difference_region")]
            near_diff = []
            if differ:
                dl, dh = differ[0]["difference_region"]
                near_diff = [f for f in others if dl <= f["energy"] <= dh]
            pool = near_diff or others
            if pool:
                chosen = max(pool, key=lambda f: (f.get("normalized_prominence") or 0.0))
            elif wl is not None:
                chosen = dict(wl, role="requested_from_white_line")
        if chosen is None:
            raise ValueError("No secondary near-edge feature found; supply feature_energy or choose another question")
        fe = float(chosen["energy"])
        fwhm = chosen.get("fwhm")
        if fwhm and fwhm > 0:
            half = 0.5 * fwhm
            basis = f"measured FWHM {fwhm:.2f} eV"
        elif chosen.get("width_half_prominence_eV"):
            half = chosen["width_half_prominence_eV"] / 2
            basis = f"unresolved FWHM; local half-prominence width {2 * half:.2f} eV for display only"
        else:
            bounds = [edge_end, near_end] + [f["energy"] for f in analysis["features"] if abs(f["energy"] - fe) > 0.5]
            near = min((b for b in bounds if abs(b - fe) > 0.5), key=lambda b: abs(b - fe))
            half = max(1.0, 0.5 * abs(near - fe))
            basis = f"no measurable FWHM; half-width from distance to the neighbouring feature/edge ({half:.2f} eV)"
        lo = fe - 2.0 * half
        hi = fe + 2.0 * half
        reason = (
            f"feature at {fe:.2f} eV (role {chosen.get('role')}, {basis}); window is +/-2 half-widths around the "
            "feature to compare its position, splitting and intensity"
        )
        evidence = {"feature_energy": fe, "role": chosen.get("role"), "feature_fwhm": fwhm, "half_width": half}
    elif question == "difference":
        if not good_cmp:
            raise ValueError("No sample-reference difference region >= 0.05 normalized units; "
                             "choose edge_shift, white_line, feature or overall")
        cmp_best = max(good_cmp, key=lambda c: c["max_normalized_difference"])
        dl, dh = cmp_best["difference_region"]
        pad = 0.15 * (dh - dl)
        lo, hi = dl - pad, dh + pad
        reason = (
            f"largest sample-reference difference ({cmp_best['max_normalized_difference']:.2f} normalized units at "
            f"{cmp_best['max_difference_energy']:.2f} eV) lies between {dl:.2f} and {dh:.2f} eV; window adds 15% padding"
        )
        evidence = {"reference": cmp_best["name"], "edge_shift_eV": cmp_best["edge_shift_eV"],
                    "white_line_shift_eV": cmp_best["white_line_shift_eV"],
                    "difference_region": [dl, dh]}
    else:  # overall near-edge
        lo = onset - max(2.0, 0.25 * rise)
        hi = near_end
        reason = (
            f"whole near-edge region from just before the onset ({onset:.2f} eV) to {near_end:.2f} eV, "
            "covering pre-edge, edge rise and near-edge features"
        )
        evidence = {"onset": onset, "near_edge_end": near_end}

    lo = max(float(xmin), float(lo))
    hi = min(float(xmax), float(hi))
    if not hi - lo > 0:
        raise ValueError("Computed zoom window is empty after clamping to the measured range")
    if hi - lo < 4.0 * step:
        mid = 0.5 * (lo + hi)
        lo = max(float(xmin), mid - 2.0 * step)
        hi = min(float(xmax), mid + 2.0 * step)
    mask = (xa >= lo) & (xa <= hi)
    if mask.sum() < 2:
        raise ValueError("Zoom window contains fewer than two data points")
    vals = [ya[mask]]
    for _, rx, ry in _reference_list(reference):
        rxa, rya, _ = _prepare_xy(rx, ry, minimum=20)
        rmask = (rxa >= lo) & (rxa <= hi)
        if rmask.any():
            vals.append(rya[rmask])
    allv = np.concatenate(vals)
    vlo, vhi = float(allv.min()), float(allv.max())
    pad_y = 0.06 * (vhi - vlo) if vhi > vlo else max(abs(vlo) * 0.05, 1e-9)
    y_lo, y_hi = vlo - pad_y, vhi + pad_y
    return {
        "question": question,
        "inferred": inferred,
        "region": [round(lo, 4), round(hi, 4)],
        "y_range": [round(y_lo, 6), round(y_hi, 6)],
        "lens_region": [round(lo, 4), round(hi, 4), round(y_lo, 6), round(y_hi, 6)],
        "window_fraction_of_span": round((hi - lo) / span, 4),
        "reason": reason,
        "evidence": evidence,
        "analysis": analysis,
        "review_required": True,
        "lens_note": "Pass lens_region [xlo, xhi, ylo, yhi] as origin_lens 'region' and choose the "
                     "detail window with origin_lens.window_for_region(region, xlim=..., ylim=...), "
                     "which returns the [left, top, diameter] window away from the selected data.",
    }


# ---------------------------------------------------------------------------
# XANES multi-sample: common grid, edge/white-line/feature comparison,
# difference region and one zoom window covering every sample
# ---------------------------------------------------------------------------

XANES_SHIFT_REFERENCES = ("first", "mean", "lowest")
XANES_MULTI_DEFAULTS = {
    "shift_reference": "first",
    "feature_tolerance": 8.0,
    "difference_floor": 0.05,
    "difference_fraction": 0.3,
    "difference_noise_sigmas": 5.0,
    "difference_gap_eV": 0.8,
    "difference_pad": 0.15,
    "difference_tail": 0.02,
    "max_difference_regions": 3,
    "pre_edge_pad": 2.0,
    "envelope_smoothing": "auto",
    "y_pad": 0.10,
}
XANES_MULTI_INFER = {"white_line_step_fraction_range": 0.2, "edge_span_eV": 0.3}
_XANES_LENS_NOTE = (
    "Pass lens_region [xlo, xhi, ylo, yhi] as origin_lens 'region' and choose the "
    "detail window with origin_lens.window_for_region(region, xlim=..., ylim=...), "
    "which returns the [left, top, diameter] window away from the selected data."
)


def _xanes_multi_constants(spec):
    """Validate and resolve the multi-sample constants (all overridable in spec)."""
    spec = dict(spec or {})
    ref = spec.get("shift_reference", XANES_MULTI_DEFAULTS["shift_reference"])
    if ref not in XANES_SHIFT_REFERENCES:
        raise ValueError("shift_reference must be one of " + ", ".join(XANES_SHIFT_REFERENCES))
    out = {"shift_reference": ref}
    limits = {
        "feature_tolerance": (0.05, 100.0),
        "difference_floor": (0.0, 1.0),
        "difference_fraction": (0.01, 1.0),
        "difference_noise_sigmas": (0.0, 100.0),
        "difference_gap_eV": (0.0, 50.0),
        "difference_pad": (0.0, 1.0),
        "difference_tail": (0.0, 1.0),
        "pre_edge_pad": (0.0, 50.0),
        "y_pad": (0.0, 1.0),
    }
    for key, (lo, hi) in limits.items():
        out[key] = _number(spec.get(key, XANES_MULTI_DEFAULTS[key]), lo, hi, key)
    regions = spec.get("max_difference_regions", XANES_MULTI_DEFAULTS["max_difference_regions"])
    if type(regions) is not int or not 1 <= regions <= 8:
        raise ValueError("max_difference_regions must be an integer in [1, 8]")
    out["max_difference_regions"] = regions
    out["envelope_smoothing"] = spec.get(
        "envelope_smoothing", XANES_MULTI_DEFAULTS["envelope_smoothing"]
    )
    return out


def _normalize_multi(names, spectra):
    """Validate multi-sample input into ``(names, [(x, y), ...])``.

    Accepted forms: ``(names, [(x, y), ...])``, ``(names, {name: (x, y)})``,
    ``({name: (x, y)}, )``, ``([(x, y), ...], )`` and
    ``([(name, x, y), ...], )``.  Names are stripped; 2 or more spectra are
    required and names must be unique, non-empty strings.
    """
    if spectra is None:
        if isinstance(names, dict):
            spectra, names = names, None
        elif isinstance(names, (list, tuple)) and names and all(
            isinstance(item, (list, tuple)) and len(item) in (2, 3) for item in names
        ):
            spectra, names = names, None
        else:
            raise ValueError("spectra must be a list of (x, y) arrays or a {name: (x, y)} mapping")
    if isinstance(spectra, dict):
        items = list(spectra.items())
        for key, _ in items:
            if not isinstance(key, str) or not key.strip():
                raise ValueError("Sample names must be non-empty strings")
        if names is not None and list(names) != [key for key, _ in items]:
            raise ValueError("names must match the keys of the spectra mapping")
        names = [key for key, _ in items]
        spectra = [value for _, value in items]
    if not isinstance(spectra, (list, tuple)) or len(spectra) == 0:
        raise ValueError("spectra must be a non-empty list of (x, y) pairs")
    if names is None:
        if all(
            isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[0], str)
            and _is_xy_pair(item[1])
            for item in spectra
        ):
            names = [item[0] for item in spectra]
            spectra = [item[1] for item in spectra]
        elif all(
            isinstance(item, (list, tuple)) and len(item) == 3 and isinstance(item[0], str)
            for item in spectra
        ):
            names = [item[0] for item in spectra]
            spectra = [item[1:] for item in spectra]
        else:
            names = [f"Sample {k + 1}" for k in range(len(spectra))]
    if not isinstance(names, (list, tuple)) or len(names) != len(spectra):
        raise ValueError("names and spectra must be lists of the same length")
    clean = []
    for name in names:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Sample names must be non-empty strings")
        if name.strip() in clean:
            raise ValueError(f"Duplicate sample name {name.strip()!r}; names must be unique")
        clean.append(name.strip())
    if len(spectra) < 2:
        raise ValueError(
            "Multi-sample XANES analysis needs at least two samples "
            "(a shared-X table with an X column plus two or more sample columns)"
        )
    pairs = []
    for name, item in zip(clean, spectra):
        if not (isinstance(item, (list, tuple)) and len(item) == 2):
            raise ValueError(f"Spectrum {name!r} must be an (x, y) pair")
        pairs.append((item[0], item[1]))
    return clean, pairs


def _xanes_columns(columns, count, *, maximum=9):
    """Validate a 0-based column pick: X column first, then 1..8 Y columns."""
    if (
        not isinstance(columns, (list, tuple))
        or not 2 <= len(columns) <= maximum
        or any(type(c) is not int or not 0 <= c < count for c in columns)
        or len(set(columns)) != len(columns)
    ):
        raise ValueError(
            f"columns must be 2 to {maximum} distinct 0-based indices: an X column followed by "
            f"1 to {maximum - 1} Y columns inside a table with {count} columns"
        )
    return list(columns)


def _xanes_table(path, columns=None):
    """Read a shared-X XANES delimited table into ``(names, [X, Y1, ...])``.

    The header row is optional (generated names otherwise).  ``columns`` is
    ``None`` for every column or a 0-based pick with the X column first.
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Multi-sample XANES tables must be delimited text (CSV, TSV or TXT)") from None
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("Empty scan file")
    first = lines[0]
    counts = {d: first.count(d) for d in (",", "\t", ";")}
    best = max(counts, key=lambda d: counts[d])
    delimiter = best if counts[best] else None
    rows = [ln.split(delimiter) if delimiter else ln.split() for ln in lines]
    try:
        [float(v) for v in rows[0]]
        header, data = None, rows
    except ValueError:
        header, data = [cell.strip() for cell in rows[0]], rows[1:]
    cells = len(rows[0])
    if header is None:
        header = ["X"] + [f"Y{k}" for k in range(1, cells)]
    if (len(header) != cells or any(not name for name in header)
            or any(len(row) != cells for row in data)):
        raise ValueError("Supply a complete shared-X table: one non-empty header per column and no ragged rows")
    if len(data) < 2:
        raise ValueError("Expected at least two data rows")
    try:
        table = [[float(row[k]) for row in data] for k in range(cells)]
    except ValueError:
        raise ValueError("Non-numeric XANES table cell") from None
    if not all(math.isfinite(v) for col in table for v in col):
        raise ValueError("Non-finite XANES table value")
    picked = list(range(cells)) if columns is None else _xanes_columns(columns, cells)
    return [header[k] for k in picked], [table[k] for k in picked]


def analyze_xanes_multi(names, spectra=None, spec=None, reference=None):
    """Analyse several XANES spectra on a common energy grid and compare them.

    ``names`` / ``spectra`` are as accepted by :func:`_normalize_multi`
    (e.g. ``analyze_xanes_multi(["A", "B"], [(x1, y1), (x2, y2)])`` or
    ``analyze_xanes_multi({"A": (x1, y1), "B": (x2, y2)})``).  Spectra on
    different grids are linearly resampled onto a common grid *on private
    copies*; the inputs are never modified.  ``reference`` accepts foil
    spectrum(s) exactly like :func:`analyze_xanes` and is compared with every
    sample but does not drive the sample difference region.

    Returns per-sample edge (derivative maximum, onset, steep-rise end),
    white-line energy/height and feature list; edge shifts against the
    ``shift_reference`` sample (first / mean / lowest); white-line height
    ordering and change; feature groups matched across samples within
    ``feature_tolerance``; the data-derived ``difference`` region where the
    max-min envelope of the step-normalised samples is largest inside the
    near-edge band; and foil comparisons.  All constants are listed in
    ``XANES_MULTI_DEFAULTS`` and can be overridden through ``spec``.
    """
    from scipy.signal import savgol_filter

    spec = dict(spec or {})
    names, pairs = _normalize_multi(names, spectra)
    const = _xanes_multi_constants(spec)
    sub_spec = {k: spec[k] for k in ("smoothing", "near_edge_width") if k in spec}

    xs, ys = [], []
    for name, (x, y) in zip(names, pairs):
        xa, ya, _ = _prepare_xy(x, y, minimum=20)
        xs.append(xa)
        ys.append(ya)

    lo = max(float(x[0]) for x in xs)
    hi = min(float(x[-1]) for x in xs)
    if not hi > lo:
        raise ValueError("Spectra do not overlap in energy")
    same_grid = all(
        len(x) == len(xs[0]) and bool(np.allclose(x, xs[0], rtol=0, atol=1e-9)) for x in xs[1:]
    )
    for axis in xs:
        for _,low,high in _isolated_energy_gaps(axis):
            if high>lo and low<hi:_reject_xanes_gap(low,high)
    if same_grid:
        grid = xs[0].copy()
        values = [y.copy() for y in ys]
    else:
        m = min(max(len(x) for x in xs), 2001)
        grid = np.linspace(lo, hi, m)
        values = [np.interp(grid, x, y) for x, y in zip(xs, ys)]
    m = len(grid)
    if m < 20:
        raise ValueError("Spectra overlap too little for a common energy grid (need at least 20 points)")
    step = float(np.median(np.diff(grid)))
    if not step > 0:
        raise ValueError("Common energy grid is not increasing")

    series = []
    for name, gy in zip(names, values):
        item = analyze_xanes(grid, gy, sub_spec)
        item["name"] = name
        series.append(item)
    by_name = dict(zip(names, series))
    stack = np.vstack(
        [(gy - an["pre_edge_mean"]) / an["edge_step"] for gy, an in zip(values, series)]
    )

    # --- edge positions and shifts -----------------------------------------
    edge_e = {n: float(by_name[n]["edge"]["energy"]) for n in names}
    onsets = {n: float(by_name[n]["edge"]["onset"]) for n in names}
    ends = {n: float(by_name[n]["edge"]["end"]) for n in names}
    choice = const["shift_reference"]
    if choice == "first":
        ref_name, ref_edge = names[0], edge_e[names[0]]
    elif choice == "lowest":
        ref_name = min(names, key=lambda n: edge_e[n])
        ref_edge = edge_e[ref_name]
    else:
        ref_name, ref_edge = "mean", float(np.mean(list(edge_e.values())))
    edges = {
        "energy": {n: round(edge_e[n], 4) for n in names},
        "onset": {n: round(onsets[n], 4) for n in names},
        "end": {n: round(ends[n], 4) for n in names},
        "shift_reference": choice,
        "reference": ref_name,
        "reference_energy": round(ref_edge, 4),
        "shift_vs_reference": {n: round(edge_e[n] - ref_edge, 4) for n in names},
        "span_eV": round(max(edge_e.values()) - min(edge_e.values()), 4),
        "ordering": sorted(names, key=lambda n: (edge_e[n], names.index(n))),
    }

    reviews={n:by_name[n]["edge"]["feature_review"] for n in names if "feature_review" in by_name[n]["edge"]}
    if reviews:
        edges["feature_reviews"]=reviews;edges["main_edge_assignment"]="unassigned"
        edges["energy_definition"]="Strongest derivative features are not established as homologous main edges."
        edges["derivative_feature_energy_eV"]=dict(edges["energy"])
        edges["energy"]={n:(None if n in reviews else e) for n,e in edges["energy"].items()}
        edges["derivative_feature_reference_eV"]=edges["reference_energy"];edges["reference_energy"]=None
        edges["derivative_feature_span_eV"]=edges["span_eV"];edges["span_eV"]=None
        edges["derivative_feature_shift_vs_reference"]=dict(edges["shift_vs_reference"])
        edges["shift_vs_reference"]={n:None for n in names}
        edges["derivative_feature_ordering"]=edges["ordering"];edges["ordering"]=[]

    # --- white lines --------------------------------------------------------
    wl = {n: by_name[n]["white_line"] for n in names}
    present = [n for n in names if wl[n]]
    missing = [n for n in names if not wl[n]]
    if present:
        wl_e = {n: float(wl[n]["energy"]) for n in present}
        wl_sf = {n: wl[n].get("step_fraction") for n in present}
        wl_ok = [n for n in present if wl_sf[n] is not None]
        if choice == "mean" and wl_ok:
            wl_ref_name, wl_ref_e = "mean", float(np.mean([wl_e[n] for n in wl_ok]))
            wl_ref_sf = float(np.mean([wl_sf[n] for n in wl_ok]))
        else:
            wl_ref_name = ref_name if ref_name in present else present[0]
            wl_ref_e = wl_e[wl_ref_name]
            wl_ref_sf = wl_sf[wl_ref_name]
        ordering = sorted(
            wl_ok, key=lambda n: (-wl_sf[n], wl_e[n], names.index(n))
        ) if wl_ok else []
        white_lines = {
            "present": present,
            "missing": missing,
            "energy": {n: round(wl_e[n], 4) for n in present},
            "shift_vs_reference": {n: round(wl_e[n] - wl_ref_e, 4) for n in present},
            "step_fraction": {n: wl_sf[n] for n in present},
            "step_fraction_change_vs_reference": {
                n: round(wl_sf[n] - wl_ref_sf, 4) if wl_sf[n] is not None and wl_ref_sf is not None else None
                for n in present
            },
            "height_above_pre_edge": {n: wl[n].get("height_above_pre_edge") for n in present},
            "fwhm": {n: wl[n].get("fwhm") for n in present},
            "width_half_prominence_eV": {n: wl[n].get("width_half_prominence_eV") for n in present},
            "reference": wl_ref_name,
            "reference_energy": round(wl_ref_e, 4),
            "reference_step_fraction": wl_ref_sf,
            "ordering_by_height": ordering,
            "tallest": ordering[0] if ordering else None,
            "shortest": ordering[-1] if ordering else None,
            "step_fraction_range": [wl_sf[ordering[-1]], wl_sf[ordering[0]]] if len(ordering) >= 2 else None,
        }
    else:
        white_lines = {
            "present": [], "missing": missing, "energy": {}, "shift_vs_reference": {},
            "step_fraction": {}, "step_fraction_change_vs_reference": {},
            "height_above_pre_edge": {}, "fwhm": {}, "width_half_prominence_eV": {}, "reference": None,
            "reference_energy": None, "reference_step_fraction": None,
            "ordering_by_height": [], "tallest": None, "shortest": None,
            "step_fraction_range": None,
        }

    # --- features matched across samples ------------------------------------
    tolerance = const["feature_tolerance"]
    raw_groups = []
    for name in names:
        for f in sorted(by_name[name]["features"], key=lambda item: item["energy"]):
            best = None
            for g in raw_groups:
                if g["role"] != f["role"]:
                    continue
                gap = abs(f["energy"] - g["center"])
                if gap <= tolerance and (best is None or gap < best[0]):
                    best = (gap, g)
            if best is None:
                group = {"role": f["role"], "energy": {}, "intensity": {}, "fwhm": {}, "center": 0.0}
                raw_groups.append(group)
            else:
                group = best[1]
            group["energy"][name] = float(f["energy"])
            group["intensity"][name] = (
                f.get("step_fraction") if f["role"] == "white_line" else f.get("normalized_prominence")
            )
            if f.get("fwhm") is not None:
                group["fwhm"][name] = float(f["fwhm"])
            group["center"] = float(np.mean(list(group["energy"].values())))
    groups = []
    for g in raw_groups:
        ens = g["energy"]
        first = next(n for n in names if n in ens)
        vals = [v for v in g["intensity"].values() if v is not None]
        groups.append({
            "role": g["role"],
            "energy": {n: round(e, 4) for n, e in ens.items()},
            "mean_energy": round(float(np.mean(list(ens.values()))), 4),
            "energy_range_eV": round(max(ens.values()) - min(ens.values()), 4),
            "shift_vs_first_present": {n: round(e - ens[first], 4) for n, e in ens.items()},
            "intensity": {n: v for n, v in g["intensity"].items()},
            "intensity_range": round(max(vals) - min(vals), 4) if len(vals) >= 2 else 0.0,
            "fwhm": {n: round(v, 4) for n, v in g["fwhm"].items()},
            "samples": [n for n in names if n in ens],
        })
    groups.sort(key=lambda g: (g["mean_energy"], g["role"]))

    # --- difference region from the max-min envelope ------------------------
    spread = stack.max(axis=0) - stack.min(axis=0)
    env = const["envelope_smoothing"]
    if env == "auto":
        win_e = _auto_savgol_window(m, cap=11)
    elif env in (0, False, None):
        win_e = 0
    elif type(env) is int and env >= 5 and env % 2 and env <= m:
        win_e = env
    else:
        raise ValueError("envelope_smoothing must be 'auto', 0 or an odd sample count >= 5")
    spread_s = savgol_filter(spread, win_e, 3, mode="interp") if win_e else spread
    sigma_env = max(_noise_sigma(spread), 1e-12)
    min_onset = min(onsets.values())
    max_rise = max(ends[n] - onsets[n] for n in names)
    near_hi = max(min(float(grid[-1]), by_name[n]["regions"]["near_edge"][1]) for n in names)
    band_lo = max(float(grid[0]), min_onset - max(const["pre_edge_pad"], 0.25 * max_rise))
    band = (grid >= band_lo) & (grid <= near_hi)
    band_idx = np.flatnonzero(band)
    difference = {
        "region": None,
        "regions": [],
        "max_difference": None,
        "max_difference_energy": None,
        "driving_pair": None,
        "threshold": None,
        "noise_sigma": float(sigma_env),
        "band": [round(float(grid[band_idx[0]]), 4), round(float(grid[band_idx[-1]]), 4)] if band_idx.size else None,
        "floor": const["difference_floor"],
        "envelope_window": win_e or None,
        "method": (
            "max-min envelope of the step-normalised sample curves, smoothed like the spectra; "
            "contiguous runs at or above max(difference_floor, difference_fraction * peak, "
            "difference_noise_sigmas * envelope sigma) inside the near-edge band, ranked by "
            "envelope area with weight 1.0 after the earliest onset tapering to 0.5 at the band start"
        ),
        "note": None,
    }
    if band_idx.size >= 5:
        peak = float(spread_s[band].max())
        k_peak = int(band_idx[int(np.argmax(spread_s[band_idx]))])
        thr = max(
            const["difference_floor"],
            const["difference_fraction"] * peak,
            const["difference_noise_sigmas"] * sigma_env,
        )
        difference.update({
            "max_difference": round(peak, 4),
            "max_difference_energy": round(float(grid[k_peak]), 4),
            "driving_pair": [
                names[int(np.argmin(stack[:, k_peak]))], names[int(np.argmax(stack[:, k_peak]))]
            ],
            "threshold": round(float(thr), 4),
        })
        marked = band_idx[spread_s[band_idx] >= thr]
        runs = []
        if marked.size:
            gap = max(1, int(round(const["difference_gap_eV"] / step)))
            start = prev = int(marked[0])
            for kk in marked[1:]:
                kk = int(kk)
                if kk - prev <= gap:
                    prev = kk
                    continue
                runs.append((start, prev))
                start = prev = kk
            runs.append((start, prev))
        weight = np.ones(m)
        pre = grid < min_onset
        span_pre = max(min_onset - band_lo, 1e-9)
        weight[pre] = 0.5 + 0.5 * np.clip((grid[pre] - band_lo) / span_pre, 0.0, 1.0)
        tail = max(const["difference_tail"], 2.0 * sigma_env)
        scored = []
        for a, b in runs:
            lo_i, hi_i = a, b
            while lo_i - 1 >= int(band_idx[0]) and spread_s[lo_i - 1] >= tail:
                lo_i -= 1
            while hi_i + 1 <= int(band_idx[-1]) and spread_s[hi_i + 1] >= tail:
                hi_i += 1
            seg = slice(lo_i, hi_i + 1)
            score = float(np.sum(spread_s[seg] * weight[seg])) * step
            k = lo_i + int(np.argmax(spread_s[seg]))
            scored.append({
                "region": [round(float(grid[lo_i]), 4), round(float(grid[hi_i]), 4)],
                "width_eV": round(float(grid[hi_i] - grid[lo_i]), 4),
                "score": round(score, 4),
                "max_difference": round(float(spread_s[k]), 4),
                "max_difference_energy": round(float(grid[k]), 4),
                "driving_pair": [
                    names[int(np.argmin(stack[:, k]))], names[int(np.argmax(stack[:, k]))]
                ],
            })
        scored.sort(key=lambda r: (-r["score"], r["region"][0]))
        kept = scored[: const["max_difference_regions"]]
        if kept:
            difference["region"] = list(kept[0]["region"])
            difference["regions"] = kept
        if peak < const["difference_floor"]:
            difference["note"] = (
                f"max-min envelope peaks at {peak:.3f} normalized units, below difference_floor "
                f"{const['difference_floor']}; the samples are not distinguishable near the edge"
            )
        elif not kept:
            difference["note"] = "no contiguous run reached the envelope threshold"
    else:
        difference["note"] = "near-edge band holds fewer than five points on the common grid"

    # --- reference foils -----------------------------------------------------
    foils = []
    for foil_name, rx, ry in _reference_list(reference):
        rxa, rya, _ = _prepare_xy(rx, ry, minimum=20)
        ref_an = analyze_xanes(rxa, rya, sub_spec)
        olo = max(float(grid[0]), float(rxa[0]))
        ohi = min(float(grid[-1]), float(rxa[-1]))
        if not ohi > olo:
            raise ValueError("Spectra do not overlap in energy")
        mask = (grid >= olo) & (grid <= ohi)
        sub_grid = grid[mask]
        r_norm = (np.interp(sub_grid, rxa, rya) - ref_an["pre_edge_mean"]) / ref_an["edge_step"]
        per = {}
        for i, name in enumerate(names):
            delta = stack[i][mask] - r_norm
            j = int(np.argmax(np.abs(delta)))
            wl_s, wl_r = by_name[name]["white_line"], ref_an["white_line"]
            per[name] = {
                "derivative_feature_shift_eV":round(edge_e[name]-ref_an["edge"]["energy"],4),
                "edge_shift_eV":(None if reviews.get(name) or ref_an["edge"].get("feature_review")
                                 else round(edge_e[name]-ref_an["edge"]["energy"],4)),
                "white_line_shift_eV": round(wl_s["energy"] - wl_r["energy"], 4) if wl_s and wl_r else None,
                "white_line_step_fraction_change": round(wl_s["step_fraction"] - wl_r["step_fraction"], 4)
                if wl_s and wl_r else None,
                "max_normalized_difference": round(float(abs(delta[j])), 4),
                "max_difference_energy": round(float(sub_grid[j]), 4),
            }
        foils.append({
            "name": foil_name,
            "edge_energy": ref_an["edge"]["energy"],
            "white_line": ref_an["white_line"],
            "edge_step": ref_an["edge_step"],
            "common_grid": [round(olo, 4), round(ohi, 4)],
            "samples": per,
            "note": "sample minus foil; normalized by each spectrum's own edge step on the overlap grid",
        })

    return {
        "samples": names,
        "series": series,
        "grid": {
            "common_range": [round(float(grid[0]), 4), round(float(grid[-1]), 4)],
            "overlap": [round(lo, 4), round(hi, 4)],
            "points": m,
            "step": step,
            "same_grid": same_grid,
            "resampled": not same_grid,
            "source_ranges": {n: [float(x[0]), float(x[-1])] for n, x in zip(names, xs)},
            "source_points": {n: int(len(x)) for n, x in zip(names, xs)},
            "note": (
                "identical energy grid, no interpolation"
                if same_grid
                else "linear interpolation onto the common overlap grid for comparison only; inputs are unchanged"
            ),
        },
        "edges": edges,
        "white_lines": white_lines,
        "features": {
            "groups": groups,
            "per_sample": {n: by_name[n]["features"] for n in names},
            "pre_edge": {n: by_name[n]["pre_edge_features"] for n in names},
        },
        "difference": difference,
        "foils": foils,
        "constants": const,
        "inference_thresholds": dict(XANES_MULTI_INFER),
        "review_required": True,
    }


def xanes_zoom_multi(names, spectra=None, spec=None, reference=None):
    """Recommend one zoom region for several XANES spectra.

    ``spec["question"]`` selects the window from all samples together:

    * ``edge_shift`` - earliest onset to latest steep-rise end plus padding,
      so every sample's edge position is visible side by side;
    * ``white_line`` - outermost white-line positions +/- 2 half-widths (the
      widest measured FWHM), so the lines can be compared in height and shift;
    * ``feature`` - the secondary near-edge feature whose height varies most
      between samples (or ``spec["feature_energy"]``);
    * ``difference`` - the multi-sample difference region plus
      ``difference_pad``; needs a difference region above ``difference_floor``;
    * ``overall`` - whole common near-edge region.

    With no question the choice is inferred from the comparison and flagged
    ``inferred``.  The region is clamped to the common energy range, never the
    axis centre, and ``y_range`` covers every sample (and reference) inside the
    window padded by ``y_pad``.
    """
    spec = dict(spec or {})
    names, pairs = _normalize_multi(names, spectra)
    const = _xanes_multi_constants(spec)
    question = spec.get("question")
    analysis = analyze_xanes_multi(names, pairs, spec, reference)
    prepared = [_prepare_xy(x, y, minimum=20)[:2] for x, y in pairs]

    series = analysis["series"]
    by_name = dict(zip(names, series))
    edges = analysis["edges"]
    wls = analysis["white_lines"]
    diff = analysis["difference"]
    feat_groups = analysis["features"]["groups"]
    xmin, xmax = (float(v) for v in analysis["grid"]["common_range"])
    step = float(analysis["grid"]["step"])
    span = xmax - xmin
    edge_e,onsets,ends=edges.get("derivative_feature_energy_eV",edges["energy"]),edges["onset"],edges["end"]
    min_onset = min(onsets.values())
    min_edge, max_edge = min(edge_e.values()), max(edge_e.values())
    max_end = max(ends.values())
    rise = max(max_end - min_onset, 1.0)
    near_hi = max(min(xmax, by_name[n]["regions"]["near_edge"][1]) for n in names)
    inferred = False
    wl_range = wls.get("step_fraction_range")
    wl_change = (wl_range[1] - wl_range[0]) if wl_range else 0.0
    if question is None:
        inferred = True
        if diff.get("region"):
            question = "difference"
        elif wl_change >= XANES_MULTI_INFER["white_line_step_fraction_range"]:
            question = "white_line"
        elif edges.get("feature_reviews") or edges["span_eV"] >= XANES_MULTI_INFER["edge_span_eV"]:
            question = "edge_shift"
        elif any(g["role"] != "white_line" for g in feat_groups):
            question = "feature"
        else:
            question = "overall"
    if question not in XANES_QUESTIONS:
        raise ValueError("question must be one of " + ", ".join(XANES_QUESTIONS))

    if question == "edge_shift":
        pad = max(3.0, 0.5 * rise)
        lo = min_onset - pad
        hi = max_end + max(pad, rise)
        reason = (
            f"edge positions of the {len(names)} samples span {min_edge:.2f}-{max_edge:.2f} eV "
            f"(operational derivative span = {edges.get('derivative_feature_span_eV',edges['span_eV']):.2f} eV); window runs from the earliest onset ({min_onset:.2f} eV) "
            f"minus {pad:.1f} eV to the latest steep-rise end ({max_end:.2f} eV) plus {max(pad, rise):.1f} eV "
            "so every edge sits between its own pre-edge baseline and plateau"
        )
        evidence = {
            "edge_energy": dict(edge_e),
            "edge_shift_vs_reference": dict(edges["shift_vs_reference"]),
            "edge_span_eV": edges["span_eV"],
            "reference": edges["reference"],
            "onset": dict(onsets),
            "steep_rise_end": dict(ends),
        }
        if reviews:=edges.get("feature_reviews"):
            hi=max(hi,max(bnd[1] for v in reviews.values() for rise in v["later_rises"] for bnd in rise["post_checks_eV"]))
            evidence.update(main_edge_assignment="unassigned",edge_energy=dict(edges["energy"]),
                            derivative_feature_energy_eV=dict(edges["derivative_feature_energy_eV"]),derivative_feature_span_eV=edges["derivative_feature_span_eV"],
                            derivative_feature_shift_vs_reference=dict(edges["derivative_feature_shift_vs_reference"]))
            reason="The strongest derivative features and later sustained rises are both shown. An inter-sample main-edge shift is not assigned."
    elif question == "white_line":
        present = wls.get("present") or []
        if not present:
            raise ValueError("No near-edge maximum above the edge for a white-line zoom; "
                             "use edge_shift, feature or overall")
        ens = wls["energy"]
        half_widths = {}
        prominence_display = []
        for n in present:
            fwhm = wls["fwhm"].get(n)
            display_width = fwhm or wls["width_half_prominence_eV"].get(n)
            if not fwhm and display_width:
                prominence_display.append(n)
            half_widths[n] = 0.5 * display_width if display_width else None
        known = [h for h in half_widths.values() if h]
        spread_wl = max(ens.values()) - min(ens.values())
        if known:
            half = max(known)
            basis = (f"widest available display width {2.0 * half:.2f} eV; local half-prominence used for unresolved FWHM"
                     if prominence_display else f"widest measured FWHM {2.0 * half:.2f} eV")
        else:
            half = max(1.0, 0.5 * max(spread_wl, 2.0))
            basis = f"no measurable FWHM; half-width from the white-line spread ({half:.2f} eV)"
        lo = min(ens.values()) - 2.0 * half
        hi = max(ens.values()) + 2.0 * half
        reason = (
            f"white lines lie at {min(ens.values()):.2f}-{max(ens.values()):.2f} eV across "
            f"{len(present)} sample(s) ({basis}); window is +/-2 half-widths around the outermost lines "
            "to compare height, width and shift"
        )
        evidence = {
            "white_line_energy": dict(ens),
            "white_line_step_fraction": dict(wls["step_fraction"]),
            "white_line_fwhm": dict(wls["fwhm"]),
            "white_line_width_half_prominence_eV": dict(wls["width_half_prominence_eV"]),
            "half_prominence_display_samples": prominence_display,
            "white_line_ordering_by_height": list(wls["ordering_by_height"]),
            "tallest": wls["tallest"],
            "shortest": wls["shortest"],
            "half_width": round(half, 4),
            "missing": list(wls["missing"]),
        }
    elif question == "feature":
        target = spec.get("feature_energy")
        pool = [g for g in feat_groups if g["role"] != "white_line"]
        chosen = None
        if target is not None:
            target = _finite(target, "feature_energy")
            if pool:
                nearest = min(pool, key=lambda g: abs(g["mean_energy"] - target))
                chosen = nearest if abs(nearest["mean_energy"] - target) <= 15.0 else None
        elif pool:
            chosen = max(pool, key=lambda g: (g["intensity_range"], g["energy_range_eV"], -g["mean_energy"]))
        elif wls.get("present"):
            chosen = next((g for g in feat_groups if g["role"] == "white_line"), None)
        if target is not None and chosen is None:
            energies = [target]
            fwhm_map, role, intensity = {}, "requested", {}
        elif chosen is not None:
            energies = list(chosen["energy"].values())
            fwhm_map, role, intensity = chosen["fwhm"], chosen["role"], chosen["intensity"]
        else:
            raise ValueError("No secondary near-edge feature found in any sample; "
                             "supply feature_energy or choose another question")
        fmin, fmax = min(energies), max(energies)
        halves = [0.5 * v for v in fwhm_map.values() if v and v > 0]
        if halves:
            half = max(halves)
            basis = f"widest measured FWHM {2.0 * half:.2f} eV"
        else:
            mid = 0.5 * (fmin + fmax)
            bounds = [min_onset, max_end, near_hi] + [
                g["mean_energy"] for g in feat_groups
                if g is not chosen and abs(g["mean_energy"] - mid) > 0.5
            ]
            near = min((b for b in bounds if abs(b - mid) > 0.5), key=lambda b: abs(b - mid))
            half = max(1.0, 0.5 * abs(near - mid), 0.5 * (fmax - fmin))
            basis = f"no measurable FWHM; half-width from the neighbouring feature/edge ({half:.2f} eV)"
        lo = fmin - 2.0 * half
        hi = fmax + 2.0 * half
        reason = (
            f"feature at {fmin:.2f}-{fmax:.2f} eV across samples (role {role}, {basis}); window is "
            "+/-2 half-widths around the group to compare its position, splitting and intensity"
        )
        evidence = {
            "feature_energy": {n: float(e) for n, e in (chosen or {}).get("energy", {}).items()},
            "requested_feature_energy": target if role == "requested" else None,
            "role": role,
            "feature_fwhm": dict(fwhm_map),
            "half_width": round(half, 4),
            "intensity": dict(intensity),
        }
    elif question == "difference":
        if not diff.get("region"):
            raise ValueError("No multi-sample difference region at or above difference_floor; "
                             "choose edge_shift, white_line, feature or overall")
        dl, dh = diff["region"]
        pad = const["difference_pad"] * (dh - dl)
        lo, hi = dl - pad, dh + pad
        pair = diff.get("driving_pair") or ["", ""]
        reason = (
            f"the samples differ most between {dl:.2f} and {dh:.2f} eV: max-min envelope "
            f"{diff['max_difference']:.2f} normalized units at {diff['max_difference_energy']:.2f} eV "
            f"({pair[0]} vs {pair[1]}); window adds {round(100 * const['difference_pad']):.0f}% padding"
        )
        evidence = {
            "difference_region": [dl, dh],
            "difference_regions": [r["region"] for r in diff["regions"]],
            "max_difference": diff["max_difference"],
            "max_difference_energy": diff["max_difference_energy"],
            "driving_pair": diff["driving_pair"],
            "threshold": diff["threshold"],
        }
    else:  # overall common near-edge
        pad = max(2.0, 0.25 * rise)
        lo = min_onset - pad
        hi = near_hi
        reason = (
            f"whole near-edge region common to the samples: {pad:.2f} eV before the earliest onset "
            f"({min_onset:.2f} eV) to the latest near-edge end ({near_hi:.2f} eV), covering pre-edge, "
            "edge rise and near-edge features of every sample"
        )
        evidence = {"onset": dict(onsets), "near_edge_end": near_hi}

    lo = max(xmin, float(lo))
    hi = min(xmax, float(hi))
    if not hi - lo > 0:
        raise ValueError("Computed zoom window is empty after clamping to the measured range")
    if hi - lo < 4.0 * step:
        mid = 0.5 * (lo + hi)
        lo = max(xmin, mid - 2.0 * step)
        hi = min(xmax, mid + 2.0 * step)
    vals = []
    points = {}
    for name, (px, py) in zip(names, prepared):
        mask = (px >= lo) & (px <= hi)
        points[name] = int(mask.sum())
        if mask.any():
            vals.append(py[mask])
    for _, rx, ry in _reference_list(reference):
        rxa, rya, _ = _prepare_xy(rx, ry, minimum=20)
        mask = (rxa >= lo) & (rxa <= hi)
        if mask.any():
            vals.append(rya[mask])
    if not vals or sum(v.size for v in vals) < 2:
        raise ValueError("Zoom window contains fewer than two data points")
    allv = np.concatenate(vals)
    vlo, vhi = float(allv.min()), float(allv.max())
    pad_y = const["y_pad"] * (vhi - vlo) if vhi > vlo else max(abs(vlo) * 0.05, 1e-9)
    y_lo, y_hi = vlo - pad_y, vhi + pad_y
    return {
        "question": question,
        "inferred": inferred,
        "samples": names,
        "region": [round(lo, 4), round(hi, 4)],
        "y_range": [round(y_lo, 6), round(y_hi, 6)],
        "lens_region": [round(lo, 4), round(hi, 4), round(y_lo, 6), round(y_hi, 6)],
        "window_fraction_of_span": round((hi - lo) / span, 4),
        "points_in_window": points,
        "reason": reason,
        "evidence": evidence,
        "analysis": analysis,
        "review_required": True,
        "lens_note": _XANES_LENS_NOTE,
    }


# ---------------------------------------------------------------------------
# EXAFS: k-weight labels, units and uncorrected-FT caveat
# ---------------------------------------------------------------------------

EXAFS_KINDS = ("chi", "fit", "magnitude", "real", "imag")
EXAFS_FT_CAVEAT = (
    "Uncorrected Fourier-transform peaks are apparent radial distances, not literal bond lengths: "
    "the photoelectron phase shift moves first-shell maxima to lower R by roughly 0.3-0.5 Angstrom. "
    "Do not quote them as distances without phase correction or a fit."
)
_K_POWERS = ("", "k", "k²", "k³")
_Y_UNITS = ("a.u.", "Å⁻¹", "Å⁻²", "Å⁻³")


def exafs_axis_titles(kind, kweight):
    """Canonical (x_title, y_title) with the k-weight and its unit for an EXAFS curve."""
    if type(kweight) is not int or not 0 <= kweight <= 3:
        raise ValueError("kweight must be an integer from 0 to 3")
    base = _K_POWERS[kweight]
    unit = _Y_UNITS[kweight]
    if kind == "chi":
        return "k (Å⁻¹)", f"{base}χ(k) ({unit})"
    if kind == "fit":
        return "k (Å⁻¹)", f"Fit {base}χ(k) ({unit})"
    if kind in ("magnitude", "real", "imag"):
        ft = f"FT {base}χ(R)" if kweight else "FT χ(R)"
        if kind == "magnitude":
            label = f"{ft} (a.u.)"
        elif kind == "real":
            label = f"Re[{ft}] (a.u.)"
        else:
            label = f"Im[{ft}] (a.u.)"
        return "R (Å)", label
    raise ValueError("Choose EXAFS kind chi, fit, magnitude, real or imag")


def _plain_label(text):
    s = str(text or "")
    s = re.sub(r"\\\+\(([^()]*)\)", r"^\1", s)  # Origin \+(2) -> ^2
    s = re.sub(r"\\-\(([^()]*)\)", "⁻" + r"\1", s)  # Origin \-(2) -> superscript minus
    return s.replace("{", "").replace("}", "").replace("^", "")


_SUPERSCRIPTS = {"⁰": "0", "¹": "1", "²": "2", "³": "3"}


def _desuper(text):
    for k, v in _SUPERSCRIPTS.items():
        text = text.replace(k, v)
    return text


def exafs_kweight_from_text(text):
    """Parse the k-weight stated by an EXAFS label; ``None`` if it states none."""
    s = _desuper(_plain_label(text)).strip()
    m = re.search(r"(?<![A-Za-z0-9])k\s*[\^·*⋅]?\s*([0-3])?\s*[·*⋅]?\s*(?:χ|chi)", s, flags=re.I)
    if m:
        d = m.group(1)
        return 1 if d is None else int(d)
    m = re.search(r"(?<![A-Za-z0-9])k\s*\^?\s*([0-3])?\s*[-\s]?weight(?:ed|ing)?", s, flags=re.I)
    if m:
        d = m.group(1)
        return 1 if d is None else int(d)
    if re.search(r"χ|chi", s, flags=re.I):
        return 0
    return None


def _unit_exponent(text):
    """Exponent n of a Å⁻ⁿ unit in a label, ``None`` when absent."""
    s = _plain_label(text).replace("⁻", "-").replace("−", "-").replace("–", "-")
    s = _desuper(s)
    reciprocal = re.search(r"1\s*/\s*Å\s*([1-9])?", s)
    if reciprocal:
        return -int(reciprocal[1] or "1")
    m = re.search(r"Å\s*\(?\s*([+-]?)\s*([0-9])\s*\)?", s)
    if not m:
        return None
    value = int(m.group(2))
    return -value if m.group(1) == "-" else value


def check_exafs_label(kind, kweight, y_text=None, x_text=None, *, strict=True):
    """Raise when an EXAFS label contradicts the declared kind/k-weight or its unit.

    With ``strict=False`` an axis title that carries no k-weight information is
    accepted (it is about to be rewritten), but any stated contradiction still
    raises.  Returns the parsed descriptor and the canonical titles.
    """
    x_exp, y_exp = exafs_axis_titles(kind, kweight)
    if y_text is not None:
        got = exafs_kweight_from_text(y_text)
        if got is None:
            if strict:
                raise ValueError(f"Label {y_text!r} states no k-weight; expected {y_exp!r}")
        elif got != kweight:
            raise ValueError(
                f"Label {y_text!r} states k^{got} chi but kweight {kweight} was requested; expected {y_exp!r}")
        if got is not None and kind in ("chi", "fit"):
            exp = _unit_exponent(y_text)
            if kweight == 0:
                if exp not in (None, 0):
                    raise ValueError(f"Unweighted chi(k) must not carry Å^-n units: {y_text!r}")
            elif exp != -kweight:
                need = f"Å⁻{kweight}" if kweight == 1 else "Å⁻²" if kweight == 2 else "Å⁻³"
                raise ValueError(f"Label {y_text!r} needs unit {need} for kweight {kweight} (expected {y_exp!r})")
    if x_text is not None:
        quantity = _plain_label(x_text).strip()
        if kind in ("chi", "fit"):
            if not re.match(r"k(?:\b|\s|\()", quantity, re.I) or _unit_exponent(x_text) != -1:
                raise ValueError(f"EXAFS k-space axis must be k (Å⁻¹), got {x_text!r}")
        elif (not re.match(r"R(?:\b|\s|\()", quantity, re.I) or "Å" not in quantity
              or _unit_exponent(x_text) not in (None, 1)):
            raise ValueError(f"EXAFS R-space axis must be in Å, got {x_text!r}")
    return {"kind": kind, "kweight": kweight, "x_title": x_exp, "y_title": y_exp}


def exafs_notes(kind, kweight, *, phase_corrected=None):
    """Labels, units and caveats for an EXAFS curve or fit."""
    desc = check_exafs_label(kind, kweight, strict=False)
    if phase_corrected is not None and type(phase_corrected) is not bool:
        raise ValueError("phase_corrected must be boolean")
    r_space = kind in ("magnitude", "real", "imag")
    if r_space and phase_corrected is None:
        phase_corrected = False
    notes = {
        "kind": kind,
        "kweight": kweight,
        "kweight_label": f"{_K_POWERS[kweight]}χ(k)" if kweight else "χ(k)",
        "x_title": desc["x_title"],
        "y_title": desc["y_title"],
        "x_unit": "Å" if r_space else "Å⁻¹",
        "y_unit": "a.u." if r_space or kweight == 0 else _Y_UNITS[kweight],
        "phase_corrected": phase_corrected,
        "caveats": [],
    }
    if (r_space and phase_corrected is not True) or phase_corrected is False:
        notes["caveats"].append(EXAFS_FT_CAVEAT)
    if r_space:
        notes["caveats"].append(
            "Compare Fourier transforms only at the same k-weight, k-range, window and padding; "
            "magnitudes are not interchangeable between k-weights."
        )
    else:
        notes["caveats"].append(
            "State the k-weight on the axis; higher k-weights emphasise high-k scattering and change "
            "relative peak amplitudes."
        )
    return notes


def exafs_wt_notes(job):
    """k-weight label and distance caveat for a WT-EXAFS result."""
    weight = job.get("kweight")
    if type(weight) is not int or not 0 <= weight <= 3:
        raise ValueError("WT-EXAFS requires an explicit kweight 0-3")
    return {
        "kweight": weight,
        "kweight_label": f"{_K_POWERS[weight]}χ(k)" if weight else "χ(k)",
        "phase_corrected": False,
        "distance_note": EXAFS_FT_CAVEAT,
        "wt_notes": [
            "Wavelet magnitude is not phase corrected; maxima in R are apparent distances.",
            "Compare wavelet maps only at the same k-weight, kernel, width and R grid; colour scales are "
            "independent normalisations and must be declared per panel.",
        ],
    }


# ---------------------------------------------------------------------------
# XRD annotation: reference matching, label layout, stick patterns
# ---------------------------------------------------------------------------


# Reference lines closer than this (degrees 2θ) cannot be separated by one
# observed reflection (typical XRD FWHM is 0.1-0.3°); they form an unresolved
# doublet/multiplet that is attributed jointly instead of by nearest position.
DEFAULT_RESOLVE = 0.05
# Neutral colour for a composite label that carries several phases at once.
COMPOSITE_COLOR = "#4D4D4D"
_COMPOSITE_MAX = 64


def _reference_phase(ref):
    """Phase identity of a reference line; None for unphased manual lines."""
    name = ref.get("phase_name") or ref.get("phase")
    return str(name) if name not in (None, "") else None


def _line_clusters(targets, resolve):
    """Complete-linkage groups of reference positions closer than ``resolve``.

    ``targets`` are zero-shift-corrected line positions.  All lines in one
    group are within ``resolve`` of each other (an observed peak cannot
    separate them); lines in different groups are separated by more than
    ``resolve`` (they are resolvable in principle).
    """
    order = sorted(range(len(targets)), key=lambda k: targets[k])
    clusters = []
    for k in order:
        if clusters and targets[k] - targets[clusters[-1][0]] <= resolve + 1e-12:
            clusters[-1].append(k)
        else:
            clusters.append([k])
    return clusters


def _composite_label(labels, *, max_len=_COMPOSITE_MAX):
    """One native label for a composite peak, e.g. ``Ag (311) + Ti (20-21)``.

    The plus form is preferred; when it would exceed the 64-character native
    label limit the comma form (``Ag (311), Ti (20-21)``) is used.  Returns
    ``(text, format)`` or ``(None, None)`` when neither fits.
    """
    labels = [str(v).strip() for v in labels]
    for joiner, fmt in ((" + ", "plus"), (", ", "comma")):
        text = joiner.join(labels)
        if len(text) <= max_len:
            return text, fmt
    return None, None


def _shared_weights(candidates, evidence):
    """Weights for reference lines that one observed peak cannot separate.

    ``candidates`` are alternative lines (``phase``, ``hkl``, ``label``,
    ``angle``, ``intensity`` = relative reference intensity 0-100,
    ``substrate``, ``label_color``, ``position_offset``).  ``evidence`` maps a
    phase name to its independent support elsewhere in the pattern
    (``independent_peaks`` count, ``evidence`` = summed reference intensity).

    Weight rules
    ------------
    * a candidate phase with independent matched peaks elsewhere keeps its
      share; a candidate phase without any independent support gets weight 0
      when another candidate phase is supported (the rest of the pattern
      decides, e.g. Ag(111)/(200) confirm Ag while no other Ti line exists);
    * among the active candidates the weight is the relative reference
      intensity share - the expected contribution of each line to one
      composite peak at equal phase abundance;
    * when no candidate phase has independent support every candidate stays
      positive (intensity share), so the peak is co-labelled as ambiguous;
    * the observed peak position is deliberately NOT a weight term: inside
      ``resolve`` the line separation is far below the peak width, so a small
      position change must never flip the attribution or the label text.

    Returns the candidate records with ``weight``, ``supported``,
    ``independent_peaks``, ``independent_evidence`` and ``position_offset_deg``.
    """
    named = any(c.get("phase") is not None for c in candidates)
    rows = []
    for c in candidates:
        phase = c.get("phase")
        if named and phase is not None:
            ev = (evidence or {}).get(phase) or {}
            peaks = int(ev.get("independent_peaks", 0))
            strength = float(ev.get("evidence", 0.0))
            supported = peaks > 0
        else:
            peaks, strength, supported = None, None, None
        intensity = c.get("intensity")
        rows.append({
            "phase": phase,
            "hkl": c.get("hkl"),
            "label": str(c["label"]),
            "angle": float(c["angle"]),
            "reference_intensity": round(float(intensity), 4) if intensity is not None else None,
            "substrate": bool(c.get("substrate", False)),
            "label_color": c.get("label_color"),
            "independent_peaks": peaks,
            "independent_evidence": round(strength, 4) if strength is not None else None,
            "supported": supported,
            "position_offset_deg": (
                round(float(c["position_offset"]), 4) if c.get("position_offset") is not None else None
            ),
        })
    if named:
        active = [bool(r["supported"]) for r in rows]
        if not any(active):
            active = [True] * len(rows)
    else:
        active = [True] * len(rows)
    known = [max(float(r["reference_intensity"] or 0.0), 0.0) for r in rows]
    if any(k > 0 for k, on in zip(known, active) if on):
        raw = [(k if k > 0 else 1e-6) if on else 0.0 for k, on in zip(known, active)]
    else:
        raw = [1.0 if on else 0.0 for on in active]
    total = sum(raw)
    for r, share in zip(rows, raw):
        r["weight"] = round(share / total, 4) if total > 0 else 0.0
    return rows


def _weight_text(rows):
    return ", ".join(f"{r['label']} {r['weight']:g}" for r in rows)


def _radiation_labels(matches, references):
    """Keep one native label per resolved multi-wavelength reflection."""
    lookup = {}
    for ref in references:
        if all(ref.get(k) for k in ("phase", "phase_name", "hkl", "d", "wavelength")):
            key = (ref["phase_name"], ref["hkl"], ref["angle"], bool(ref.get("substrate")))
            lookup.setdefault(key, []).append(ref)
    families = {}
    for i, match in enumerate(matches):
        key = (match.get("phase"), match.get("hkl"), match.get("angle"), bool(match.get("substrate")))
        refs = lookup.get(key, [])
        if len(refs) != 1 or match.get("shared") or match.get("composite"):
            continue
        ref = refs[0]
        family = (ref["phase"], ref["hkl"], ref["d"], key[-1], match["label"])
        families.setdefault(family, []).append((i, ref["wavelength"]))
    omitted = set()
    siblings = []
    for members in families.values():
        if len(members) < 2 or len({wave for _, wave in members}) != len(members):
            continue
        keep = max(members, key=lambda pair: matches[pair[0]]["height"])[0]
        for i, wave in members:
            if i != keep:
                omitted.add(i)
                siblings.append(dict(matches[i], wavelength=wave, representative_x=matches[keep]["x"]))
    return [m for i, m in enumerate(matches) if i not in omitted], siblings


def match_peaks(x, y, references, tolerance, prominence, *, assign="unique", zero_shift=0.0,
                apex_refine=True, resolve=DEFAULT_RESOLVE, co_label=True):
    """Match XRD reference lines to peaks of a monotone scan.

    Returns ``(matches, pending)``.  ``zero_shift`` is the measured-minus-true
    zero offset (measured position = reference + zero_shift).  Apex positions
    are refined by a local parabola; ``row`` stays the 1-based sample row of
    the observed maximum.

    Reference lines of different phases lying within ``resolve`` degrees 2θ
    (default 0.05, far below a typical XRD peak width) cannot be separated by
    an observed peak.  When such unresolved lines claim the same peak, the peak
    is attributed jointly instead of raising or silently picking the nearest
    line:

    * ``shared`` lists every alternative (``phase``, ``hkl``, ``label``,
      ``angle``, ``reference_intensity``, ``weight``, ``independent_peaks``,
      ``supported``, ``position_offset_deg`` ...);
    * ``attribution`` is ``"weighted"`` when exactly one candidate phase has
      independent matched peaks elsewhere in the pattern (the label is that
      phase's line, e.g. ``Ag (311)``) or ``"composite"`` when several phases
      are independently supported: with ``co_label=True`` (default) one native
      composite label such as ``Ag (311) + Ti (20-21)`` is written, with
      ``label_format`` ``"plus"`` or ``"comma"`` and a neutral label colour;
    * weights are the relative reference-intensity share among independently
      supported candidates; the peak position is not a weight term inside
      ``resolve``, so a 0.01 degree change cannot flip attribution or text;
    * every overlap stays in ``pending`` with ``kind="unresolved_overlap"`` and
      the alternatives for review; with ``co_label=False`` nothing is labelled.

    Lines farther apart than ``resolve`` are resolvable and never co-labelled:
    with ``assign="unique"`` one peak claimed by them stays unlabelled in
    ``pending`` unless it is closer to one line than to the others by more than
    ``resolve``; with ``assign="nearest"`` the nearest line is used and the
    others are listed in ``pending``.  Identical duplicate references on one
    peak still raise ``ValueError``.  ``assign="nearest"`` also resolves the
    legacy case of one reference seeing several observed peaks.
    """
    from scipy.signal import find_peaks

    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if (
        len(x) != len(y)
        or len(x) < 3
        or not np.isfinite([x, y]).all()
        or not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0))
    ):
        raise ValueError("Use a finite monotone two-theta scan")
    tolerance = number(tolerance, 1e-9, 180)
    prominence = number(prominence, 0, 1e30)
    if assign not in ("unique", "nearest"):
        raise ValueError("assign must be unique or nearest")
    zero_shift = _finite(zero_shift, "zero_shift")
    resolve = _number(resolve, 1e-9, 1.0, "resolve")
    if type(co_label) is not bool:
        raise ValueError("co_label must be true or false")
    peaks = find_peaks(y, prominence=prominence)[0]
    apex = {
        int(i): (_parabolic_vertex(x, y, int(i))[0] if apex_refine else float(x[int(i)]))
        for i in peaks
    }
    proposals, pending = [], []
    for ref in references:
        if not re.fullmatch(r"[\w .()+,−-]{1,64}", ref["label"]):
            raise ValueError("Use plain phase and Miller-index labels")
        angle = number(ref["angle"], 0, 180)
        target = angle + zero_shift
        selected = [int(i) for i in peaks if abs(x[i] - target) <= tolerance + 1e-12]
        if len(selected) == 1:
            i = selected[0]
            proposals.append((i, abs(float(x[i]) - target), ref, target))
            continue
        if assign == "nearest" and selected:
            i = min(selected, key=lambda k: abs(float(x[k]) - target))
            proposals.append((i, abs(float(x[i]) - target), ref, target))
            pending.append({
                "reference": ref, "candidates": [float(x[k]) for k in selected],
                "reason": "multiple observed peaks within tolerance; nearest assigned",
            })
            continue
        pending.append({"reference": ref, "candidates": [float(x[k]) for k in selected]})
    by_row = {}
    for i, dist, ref, target in proposals:
        by_row.setdefault(i, []).append((dist, ref, target))

    # Independent phase evidence seen so far: phases confirmed by unambiguous
    # peaks elsewhere in the pattern (settled before the shared peaks).
    evidence = {}

    seen_reflections = set()

    def note_evidence(ref):
        phase = _reference_phase(ref)
        family = (phase, ref.get("hkl") or ref["label"])
        if phase is None or family in seen_reflections:
            return
        seen_reflections.add(family)
        rec = evidence.setdefault(phase, {"independent_peaks": 0, "evidence": 0.0})
        rec["independent_peaks"] += 1
        rec["evidence"] += float(ref.get("intensity") or 0.0)

    def plain_match(i, ref, target):
        return {
            "row": i + 1,
            "x": float(apex[i]),
            "sample_x": float(x[i]),
            "height": float(y[i]),
            "label": ref["label"],
            "angle": float(ref["angle"]),
            "offset": float(x[i] - target),
            "phase": ref.get("phase_name"),
            "hkl": ref.get("hkl"),
            "substrate": bool(ref.get("substrate", False)),
            "label_color": ref.get("label_color"),
            "attribution": "unique",
            "composite": False,
            "shared": [],
        }

    def pend_claimed(i, ref, reason):
        pending.append({"reference": ref, "candidates": [float(x[i])], "reason": reason})

    matches, shared_groups = [], []
    for i, opts in sorted(by_row.items()):
        if len(opts) > 1 and len({o[1]["label"] for o in opts}) < len(opts):
            # A reference line listed twice is a data error, not a physical overlap.
            raise ValueError("Multiple references identify the same peak")
        opts = sorted(opts, key=lambda t: (t[0], float(t[2]), t[1]["label"]))
        targets = [float(t[2]) for t in opts]
        clusters = _line_clusters(targets, resolve)
        nearest = min(
            clusters,
            key=lambda c: (min(opts[k][0] for k in c), min(float(opts[k][2]) for k in c)),
        )
        members = sorted(
            (opts[k] for k in nearest), key=lambda t: (float(t[2]), t[1]["label"], t[0])
        )
        losers = sorted(
            (opts[k] for c in clusters if c is not nearest for k in c),
            key=lambda t: (t[0], float(t[2]), t[1]["label"]),
        )
        if len(members) == 1 and not losers:
            matches.append(plain_match(i, opts[0][1], opts[0][2]))
            note_evidence(opts[0][1])
            continue
        if len(members) == 1:
            # Resolvable lines claim one observed peak: only position can
            # separate them, and only when it clearly favours one line.
            dist, ref, target = members[0]
            if assign == "unique" and not (losers[0][0] - dist > resolve):
                span = max(targets) - min(targets)
                alternatives = [o[1]["label"] for o in sorted(opts, key=lambda t: float(t[2]))]
                for _, other, _ in members + losers:
                    pending.append({
                        "reference": other, "candidates": [float(x[i])],
                        "reason": (
                            "observed peak lies between resolvable reference lines "
                            f"(separation {span:.3f} deg > resolve {resolve:g} deg); "
                            "no unique attribution, not labelled"
                        ),
                        "kind": "resolvable_overlap",
                        "alternatives": alternatives,
                    })
                continue
            matches.append(plain_match(i, ref, target))
            note_evidence(ref)
            reason = (
                "same observed peak claimed by a closer reference" if assign == "nearest"
                else "closer resolvable reference used; this line is not observed at this peak"
            )
            for _, other, _ in losers:
                pend_claimed(i, other, reason)
            continue
        phases = {_reference_phase(t[1]) for t in members}
        if len(phases) == 1 and None not in phases:
            # Unresolved lines of one phase: keep the strongest line.
            best = max(
                range(len(members)),
                key=lambda k: (float(members[k][1].get("intensity") or 0.0), -members[k][0]),
            )
            matches.append(plain_match(i, members[best][1], members[best][2]))
            note_evidence(members[best][1])
            for k, (_, other, _) in enumerate(members):
                if k != best:
                    pending.append({
                        "reference": other, "candidates": [float(x[i])],
                        "reason": (
                            f"unresolved same-phase lines within {resolve:g} deg of "
                            f"{members[best][1]['label']}; highest-intensity line kept"
                        ),
                        "kind": "same_phase_unresolved",
                    })
            for _, other, _ in losers:
                pend_claimed(i, other, "same observed peak claimed by a closer reference")
            continue
        shared_groups.append((i, members, losers))

    # Joint attribution of unresolved multi-phase overlaps.
    for i, members, losers in shared_groups:
        peak_x = float(x[i])
        ref_by_label = {ref["label"]: ref for _, ref, _ in members}
        for _, other, _ in losers:
            pend_claimed(i, other, "same observed peak claimed by a closer reference")
        cands = [{
            "phase": _reference_phase(ref),
            "hkl": ref.get("hkl"),
            "label": ref["label"],
            "angle": float(ref["angle"]),
            "intensity": ref.get("intensity"),
            "substrate": bool(ref.get("substrate", False)),
            "label_color": ref.get("label_color"),
            "position_offset": peak_x - float(target),
        } for _, ref, target in members]
        weighted = _shared_weights(cands, evidence)
        ordered = sorted(weighted, key=lambda r: (-r["weight"], r["angle"], r["label"]))
        positive = [r for r in ordered if r["weight"] > 0]
        weights = {r["label"]: r["weight"] for r in ordered}
        names = [r["label"] for r in ordered]
        sep = round(max(r["angle"] for r in weighted) - min(r["angle"] for r in weighted), 4)
        text, fmt = (None, None)
        if len(positive) >= 2 and co_label:
            text, fmt = _composite_label([r["label"] for r in positive])
        if len(positive) == 1:
            primary, composite = positive[0], False
            label, label_color = primary["label"], primary["label_color"]
            angle = primary["angle"]
        elif text is not None:
            primary, composite, label, label_color, fmt = positive[0], True, text, COMPOSITE_COLOR, fmt
            angle = sum(r["weight"] * r["angle"] for r in positive) / sum(r["weight"] for r in positive)
        else:
            why = (
                "composite label would exceed 64 characters"
                if co_label and len(positive) >= 2 else "co_label is disabled"
            )
            for r in ordered:
                pending.append({
                    "reference": ref_by_label[r["label"]], "candidates": [peak_x],
                    "reason": (
                        f"unresolved multi-phase overlap between {', '.join(names)} "
                        f"(Δ2θ {sep:.3f}° ≤ resolve {resolve:g}°); {why}; not labelled "
                        f"(weights {_weight_text(ordered)})"
                    ),
                    "kind": "unresolved_overlap",
                    "shared": names,
                    "weights": weights,
                })
            continue
        if composite:
            pending.append({
                "reference": ref_by_label[primary["label"]], "candidates": [peak_x],
                "reason": (
                    f"unresolved multi-phase overlap between {', '.join(names)} "
                    f"(Δ2θ {sep:.3f}° ≤ resolve {resolve:g}°); co-labelled as '{label}' with "
                    f"weights {_weight_text(positive)} (reference-intensity share among phases "
                    "with independent matched peaks); verify phase presence and relative intensities"
                ),
                "kind": "unresolved_overlap",
                "shared": names,
                "weights": weights,
                "composite": True,
            })
        for r in ordered:
            if r["weight"] > 0:
                continue
            pending.append({
                "reference": ref_by_label[r["label"]], "candidates": [peak_x],
                "reason": (
                    f"unresolved overlap of {r['label']} with {label} "
                    f"(Δ2θ {sep:.3f}° ≤ resolve {resolve:g}°); "
                    + (
                        f"not included in '{label}': no independent matched peak supports {r['label']}"
                        if composite else
                        f"not labelled: {label} has independent matched peaks, {r['label']} has none"
                    )
                ),
                "kind": "unresolved_overlap",
                "shared": names,
                "weights": weights,
            })
        matches.append({
            "row": i + 1,
            "x": float(apex[i]),
            "sample_x": peak_x,
            "height": float(y[i]),
            "label": label,
            "angle": float(angle),
            "offset": float(peak_x - (angle + zero_shift)),
            "phase": primary["phase"],
            "hkl": primary["hkl"],
            "substrate": all(r["substrate"] for r in positive) if composite else primary["substrate"],
            "label_color": label_color,
            "attribution": "composite" if composite else "weighted",
            "composite": composite,
            "label_format": fmt,
            "separation_deg": sep,
            "resolve_deg": resolve,
            "weights": weights,
            "shared": ordered,
        })
    matches.sort(key=lambda m: (m["x"], m["label"]))
    return matches, pending


PHASE_PALETTE = ("#1F5A99", "#C0504D", "#3F8F4F", "#7B52AB", "#D98E04", "#2A9D8F", "#8C564B", "#4D4D4D")
SUBSTRATE_COLOR = "#6E6E6E"


def phase_color_map(phase_names, overrides=None):
    """Stable phase -> #RRGGBB colours with optional explicit overrides."""
    overrides = dict(overrides or {})
    bad = [k for k, v in overrides.items() if not isinstance(v, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", v)]
    if bad:
        raise ValueError("colors must map phase names to #RRGGBB strings")
    result, k = {}, 0
    for nm in phase_names:
        if nm in result:
            continue
        if nm in overrides:
            result[nm] = overrides[nm].upper()
        else:
            result[nm] = PHASE_PALETTE[k % len(PHASE_PALETTE)]
            k += 1
    for nm, v in overrides.items():
        result.setdefault(nm, v.upper())
    return result


def _text_em(text):
    total = 0.0
    for ch in str(text):
        if ch == " ":
            total += 0.28
        elif ch in "il.,:;|!'()[]":
            total += 0.32
        elif ch in "MWm@%":
            total += 0.86
        elif ch in "χ²³⁻¹":
            total += 0.5
        else:
            total += 0.56
    return total


def layout_labels(items, *, xlim, ylim, width_mm, height_mm, font_pt, rotation=0,
                  max_rows=4, avoid=True, min_gap_mm=0.8, top_clear_mm=0.8):
    """Place peak labels above their peaks with automatic collision avoidance.

    Label widths are estimated in mm from the font size and character widths
    and converted through the physical axis size.  A label that would collide
    with an already placed one is raised by whole line steps; raised labels are
    flagged for a leader line.  Labels that still do not fit below the top of
    the axis are returned as ``overflow`` (they are not silently clipped).
    """
    x0, x1 = float(xlim[0]), float(xlim[1])
    y0, y1 = float(ylim[0]), float(ylim[1])
    if not (x1 > x0 and y1 > y0 and width_mm > 0 and height_mm > 0 and font_pt > 0):
        raise ValueError("layout_labels needs ordered limits and positive sizes")
    if rotation not in (0, 90):
        raise ValueError("rotation must be 0 or 90")
    if type(max_rows) is not int or max_rows < 0:
        raise ValueError("max_rows must be a non-negative integer")
    if type(avoid) is not bool:
        raise ValueError("avoid must be boolean")
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    mm_x = width_mm / (x1 - x0)
    mm_y = height_mm / (y1 - y0)
    em_mm = font_pt * 25.4 / 72.0
    line_mm = 1.25 * em_mm
    placed, overflow = [], []
    for it in sorted(items, key=lambda r: (float(r["x"]), str(r.get("label", "")))):
        if not {"x", "y", "label"} <= set(it):
            raise ValueError("Each label item needs x, y and label")
        x, y_peak = float(it["x"]), float(it["y"])
        text = str(it["label"])
        if not (text and len(text) <= 64) or not (math.isfinite(x) and math.isfinite(y_peak)):
            raise ValueError("Label text must be 1..64 characters with finite x and y")
        n_em = _text_em(text)
        if rotation == 0:
            half_w_mm = 0.5 * n_em * em_mm
            height_units = line_mm / mm_y
            base_gap = (0.55 * line_mm + min_gap_mm) / mm_y
            step = 1.08 * line_mm / mm_y
            top_clear = (0.25 * line_mm + top_clear_mm) / mm_y
        else:
            half_w_mm = 0.5 * line_mm
            height_units = (n_em * em_mm + 0.5 * line_mm) / mm_y
            base_gap = (0.6 * line_mm + min_gap_mm) / mm_y
            step = (n_em * em_mm * 1.05 + min_gap_mm) / mm_y
            top_clear = (0.3 * line_mm + top_clear_mm) / mm_y
        half_w = half_w_mm / mm_x
        base_y = y_peak + base_gap
        top_limit = y1 - top_clear
        chosen = None
        for row in range(0, max_rows + 1):
            y = base_y + row * step
            if y > top_limit:
                break
            clash = False
            if avoid:
                for p in placed:
                    horiz = abs(x - p["x"]) < half_w + p["_half_w"] + 0.15 * line_mm / mm_x
                    vert = abs(y - p["y"]) < 0.95 * max(height_units, p["_height_units"])
                    if horiz and vert:
                        clash = True
                        break
            if not clash:
                chosen = (row, y)
                break
        if chosen is None:
            overflow.append({**it, "reason": "no_headroom"})
            continue
        row, y = chosen
        record = {
            **it, "label_x": x, "label_y": float(y), "row": row,
            "leader": bool(row > 0),
            "_half_w": half_w, "_height_units": height_units,
        }
        if row > 0:
            record["leader_from"] = [x, y_peak + 0.004 * (y1 - y0)]
            record["leader_to"] = [x, y - (0.15 * line_mm / mm_y if rotation == 0 else 0.05 * line_mm / mm_y)]
        placed.append(record)
    clean = [{k: v for k, v in p.items() if not k.startswith("_")} for p in placed]
    return clean, overflow


def stick_arrays(lines, *, baseline, span_y, height_frac):
    """NaN-separated vertical sticks for a reference pattern (intensity 0-100)."""
    xs, ys = [], []
    for line in sorted(lines, key=lambda r: float(r["angle"])):
        a, h = float(line["angle"]), float(line["intensity"])
        if not (math.isfinite(a) and 0 <= h < 1e4):
            raise ValueError("Stick lines need finite angles and non-negative intensities")
        if h <= 0:
            continue
        xs += [a, a, float("nan")]
        ys += [float(baseline), float(baseline + height_frac * span_y * (h / 100.0)), float("nan")]
    if not xs:
        raise ValueError("No reference lines for the stick pattern")
    return np.asarray(xs, float), np.asarray(ys, float)


# ---------------------------------------------------------------------------
# Native Origin helpers
# ---------------------------------------------------------------------------


def _label_text(layer, name):
    obj = layer.label(name)
    return None if obj is None else obj.text


def _origin_color(hex_color):
    if not isinstance(hex_color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", hex_color):
        raise ValueError("Expected #RRGGBB colour")
    return tuple(bytes.fromhex(hex_color[1:]))


def _layer_geometry_mm(op, layer):
    """Axis/layer width, height and page width in mm (Origin layer.unit=4)."""
    layer.activate()
    old = int(op.lt_float("layer.unit"))
    try:
        op.lt_exec("layer.unit=4;")
        width = float(op.lt_float("layer.width"))
        height = float(op.lt_float("layer.height"))
        page = float(op.lt_float("page.width"))
    finally:
        op.lt_exec(f"layer.unit={old};")
    if not (math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0):
        raise ValueError("Cannot read layer size in mm from Origin")
    if not (math.isfinite(page) and page > 0):
        page = width
    return width, height, page


def _project_state(op):
    """Digest of every worksheet (values, labels, formulas) and graph plot bindings."""
    from origin_package import digest
    from origin_projects import column_formulas, worksheet_rows

    sheets = {}
    for book, sheet, labels, formulas, _rows in worksheet_rows(op):
        payload = json.dumps(
            [labels, formulas, [list(col) for col in (_rows or [])]],
            default=str, sort_keys=True,
        )
        sheets[(book, sheet)] = digest(payload.encode())
    graphs = sorted(
        (g.name, [[(p.name, str(p.group)) for p in l.plot_list()] for l in g])
        for g in op.graph_list("p")
    )
    return sheets, graphs


def verify_unchanged(before, after, *, added_sheets=(), added_plots=None, target=None):
    """Raise if any original worksheet or plot binding changed.

    ``before``/``after`` come from :func:`_project_state`.  ``added_sheets``
    lists (book, sheet) keys created by the edit; ``target`` is the
    ``(graph, layer index)`` whose plot list may grow by ``added_plots`` in
    order.  Everything else must be byte-for-byte identical at digest level.
    """
    b_sheets, b_graphs = before
    a_sheets, a_graphs = after
    for key, sig in b_sheets.items():
        if a_sheets.get(key) != sig:
            raise ValueError(f"Source worksheet values, labels or formulas changed: {key}")
    allowed = {tuple(s) for s in added_sheets}
    extra = set(a_sheets) - set(b_sheets)
    if not extra <= allowed:
        raise ValueError(f"Unexpected worksheets created: {sorted(extra - allowed)}")
    missing = set(b_sheets) - set(a_sheets)
    if missing:
        raise ValueError(f"Worksheets removed: {sorted(missing)}")
    def names(items):
        # Plots are (name, group) pairs; callers may pass either a name or a pair.
        return [item[0] if isinstance(item, (tuple, list)) else item for item in items]

    new_plots = names(added_plots or [])
    b_map, a_map = dict(b_graphs), dict(a_graphs)
    if set(b_map) != set(a_map):
        raise ValueError("Graph pages changed")
    for name, layers in b_map.items():
        other = a_map[name]
        if len(layers) != len(other):
            raise ValueError("Layer count changed")
        for li, (bp, ap) in enumerate(zip(layers, other)):
            if target == (name, li):
                if (ap[: len(bp)] != bp or len(ap) != len(bp) + len(new_plots)
                        or names(ap[len(bp):]) != new_plots):
                    raise ValueError("Original plot bindings or order changed")
            elif ap != bp:
                raise ValueError("Plot bindings changed on another layer")
    return True


def _find_sheet(op, book_name, sheet_name):
    for book in op.pages("w"):
        if book.name == book_name:
            for sheet in book:
                if sheet.name == sheet_name:
                    return sheet
    return None


# ---------------------------------------------------------------------------
# Native edit (XRD labels/sticks, XPS style-only, EXAFS labels, XANES style)
# ---------------------------------------------------------------------------


def fill(op, folder, plot, rule, verify):
    from lxml import etree

    op.set_lt_str("spiSpectrumC", str(Path(__file__).with_suffix(".c").resolve()))
    if op.lt_float('run.LoadOC("%(spiSpectrumC$)",16)') != 0:
        raise RuntimeError("Cannot load the Origin line format reader")
    path = folder / "fill.xml"
    path.unlink(missing_ok=True)
    op.set_lt_str("spiSpectrumXML", str(path))
    try:
        op.lt_float(f'spi_spectrum_fill({plot},"%(spiSpectrumXML$)",0)')
        tree = etree.parse(
            str(path), etree.XMLParser(resolve_entities=False, no_network=True)
        )
        values = {"Line/LineFillAreaAuto": 0, "Line/LineFillArea": int(rule["enabled"])}
        if "color" in rule:
            if not re.fullmatch("#[0-9a-fA-F]{6}", rule["color"]):
                raise ValueError("Expected #RRGGBB")
            values["Patterns/Above/Fill/FillColor"] = op.ocolor(
                tuple(bytes.fromhex(rule["color"][1:]))
            )
        if "transparency" in rule:
            # Fill transparency is an explicit pattern property (0 = opaque, 100 = clear);
            # stop the fill from following the line transparency so the value takes effect.
            values["Patterns/Above/Transparency"] = int(rule["transparency"])
            values["Patterns/Above/FollowLineTransparency"] = 0
        for key, value in values.items():
            field = tree.find("Root/" + key)
            if field is None or (verify and int(field.text) != value):
                raise ValueError("Missing or changed fill property " + key)
            field.text = str(value)
        if not verify:
            tree.write(str(path), encoding="UTF-8", xml_declaration=True)
            op.lt_float(f'spi_spectrum_fill({plot},"%(spiSpectrumXML$)",1)')
    finally:
        op.set_lt_str("spiSpectrumC", "")
        op.set_lt_str("spiSpectrumXML", "")


def edit(source, spec, output):
    from origin_native import reopen
    from origin_package import digest
    from origin_panel_data import _plots

    if not isinstance(spec, dict) or spec.get("technique") not in {"XPS", "XANES", "EXAFS", "XRD"}:
        raise ValueError("Specify XRD, XPS, XANES or EXAFS")
    if spec.keys() - {
        "graph", "layer", "technique", "dataset", "references", "tolerance", "prominence",
        "fill", "style", "plot", "x", "y", "source_sha256", "reference_source",
        "phases", "cifs", "radiation", "range", "min_intensity", "max_peaks",
        "assign", "annotate", "rotation", "label_pt", "print_width_mm", "colors", "substrate",
        "sticks", "max_label_rows", "reverse", "reverse_x", "doublets", "exafs", "zero_shift",
        "resolve", "co_label",
    }:
        raise ValueError("Unsupported spectrum edit")
    if output.suffix.lower() != ".opju" or output.is_symlink():
        raise ValueError("Use a new OPJU")
    with workspace(output) as (op, folder):
        original = stage(source, folder)
        pin = digest(original.read_bytes())
        if spec.get("source_sha256", pin) != pin:
            raise ValueError("Source changed")
        graph = reopen(op, original, spec.get("graph"))
        name, j = graph.name, spec.get("layer", 0)
        layer = index(graph, j)
        layer.activate()
        ids = [p.name for p in layer.plot_list()]
        dataset = spec["dataset"]
        if ids.count(dataset) != 1:
            raise ValueError("Expected a unique dataset on this layer")
        i = ids.index(dataset)
        coordinates = _plots(op, graph)
        state = _project_state(op)
        patch = {k: spec[k] for k in ("layer", "style", "x", "y") if k in spec}
        if spec.get("plot"):
            if spec["plot"].keys() - {"color", "line_pt", "symbol_size", "line_style", "group"}:
                raise ValueError("Unsupported curve property")
            patch["plots"] = [{"dataset": dataset, "index": i, **spec["plot"]}]
        changed = bool(patch.keys() - {"layer"})
        rule = spec.get("fill")
        if rule is not None:
            if (not isinstance(rule, dict) or type(rule.get("enabled")) is not bool
                    or rule.keys() - {"enabled", "color", "transparency"}):
                raise ValueError("Specify enabled and optional fill color or transparency")
            rule = dict(rule)
            if "transparency" in rule:
                tr = rule["transparency"]
                if type(tr) not in (int, float) or not 0 <= tr <= 100:
                    raise ValueError("fill.transparency must be a number from 0 (opaque) to 100")
                rule["transparency"] = int(round(tr))
        reverse = spec.get("reverse")
        reverse_x = spec.get("reverse_x")
        if reverse is not None and type(reverse) is not bool:
            raise ValueError("reverse must be true or false")
        if reverse_x is not None and type(reverse_x) is not bool:
            raise ValueError("reverse_x must be true or false")
        if reverse is not None and reverse_x is not None and reverse != reverse_x:
            raise ValueError("reverse and reverse_x disagree")
        if reverse is None:
            reverse = reverse_x
        if reverse is None and spec["technique"] == "XPS" and not bool(layer.get_int("x.reverse")):
            # Binding-energy axes read high -> low by default; an already
            # reversed axis needs no change, so style-only XPS edits stay no-ops.
            reverse = True
        if reverse is not None:
            changed = True
        xs, ys = coordinates[dataset]

        # ---- EXAFS: enforce consistent k-weight labels/units and add caveats.
        exafs_info = None
        if spec.get("exafs") is not None:
            if spec["technique"] != "EXAFS":
                raise ValueError("exafs options apply to EXAFS only")
            ex = spec["exafs"]
            if not isinstance(ex, dict) or ex.keys() - {"kind", "kweight", "phase_corrected", "label"}:
                raise ValueError("exafs accepts kind, kweight, phase_corrected and label")
            kind = ex.get("kind", "chi")
            kweight = ex.get("kweight", 2)
            phase_corrected = ex.get("phase_corrected", False)
            if type(phase_corrected) is not bool:
                raise ValueError("phase_corrected must be boolean")
            if "label" in ex and type(ex["label"]) is not bool:
                raise ValueError("exafs.label must be boolean")
            x_exp, y_exp = exafs_axis_titles(kind, kweight)
            cur_x = _label_text(layer, "XB")
            cur_y = _label_text(layer, "YL")
            check_exafs_label(kind, kweight, cur_y, cur_x, strict=False)
            exafs_info = exafs_notes(kind, kweight, phase_corrected=phase_corrected)
            if ex.get("label", True):
                patch["x"] = {**patch.get("x", {}), "title": x_exp}
                patch["y"] = {**patch.get("y", {}), "title": y_exp}
                changed = True

        # ---- XRD reference lines (library phases, CIFs, substrate or manual).
        if spec.get("references") is not None and spec["technique"] != "XRD":
            raise ValueError("Supply XRD two-theta reference provenance")
        sub_names = _substrate_definition(spec)
        phases_given = spec.get("phases")
        cifs_given = spec.get("cifs", [])
        manual = spec.get("references")
        if manual is not None and (phases_given or cifs_given):
            raise ValueError("Use references or phases, not both")
        references = [dict(r) for r in manual] if manual else None
        source_note = spec.get("reference_source")
        phase_summary, substrate_summary, common = [], None, None
        sample_names, sub_resolved = [], []
        sample_refs, sub_refs = [], []
        if phases_given or cifs_given or sub_names:
            if spec["technique"] != "XRD":
                raise ValueError("Library phases apply to XRD only")
            from xrd_library import reference_peaks

            common = {
                "radiation": spec.get("radiation", "CuKa"),
                "range": spec.get("range", [max(0.0, float(min(xs)) - 1.0), min(180.0, float(max(xs)) + 1.0)]),
                "min_intensity": spec.get("min_intensity", 5.0),
                "max_peaks": spec.get("max_peaks", 8),
            }
            sub_names_found = set()
            # Sample phases AND a declared substrate mean the figure carries
            # several phases, so each label keeps its phase name ("Ag (111)",
            # "Ti (10-10) (substrate)"); a substrate-only or lone-phase figure
            # keeps the plain "(hkl)" form.
            multi_phase = bool(phases_given or cifs_given)
            if sub_names:
                subd = reference_peaks({"phases": sub_names, **common})
                sub_names_found = {p["name"].casefold() for p in subd["phases"]}
                for ref in subd["references"]:
                    item = dict(ref)
                    item["substrate"] = True
                    label = ref["label"]
                    phase = str(ref.get("phase_name") or "")
                    if multi_phase and phase and not label.casefold().startswith(phase.casefold() + " "):
                        label = f"{phase} {label}"
                    item["label"] = f"{label} (substrate)"
                    if len(item["label"]) > 64:
                        raise ValueError("Substrate label exceeds 64 characters; reduce max_peaks")
                    sub_refs.append(item)
                substrate_summary = {
                    "phases": subd["phases"], "references": len(sub_refs),
                    "reference_source": subd["reference_source"],
                }
                source_note = subd["reference_source"]
            if phases_given or cifs_given:
                sd = reference_peaks({"phases": phases_given or [], "cifs": cifs_given or [], **common})
                phase_summary = sd["phases"]
                sample_refs = [
                    r for r in sd["references"]
                    if not (r.get("phase_name") and r["phase_name"].casefold() in sub_names_found)
                ]
                if sub_names:
                    for r in sample_refs:
                        phase = str(r.get("phase_name") or "")
                        if phase and not r["label"].casefold().startswith(phase.casefold() + " "):
                            r["label"] = f"{phase} {r['label']}"
                source_note = sd["reference_source"]
            sample_names = list(dict.fromkeys(r["phase_name"] for r in sample_refs if r.get("phase_name")))
            sub_resolved = list(dict.fromkeys(r["phase_name"] for r in sub_refs if r.get("phase_name")))
            references = sample_refs + sub_refs + (references or [])

        colors = spec.get("colors") or {}
        if not isinstance(colors, dict):
            raise ValueError("colors maps phase names to #RRGGBB values")
        all_names = list(dict.fromkeys(
            [r.get("phase_name") for r in (references or []) if r.get("phase_name")]
        ))
        cmap = phase_color_map(all_names, colors)
        for r in references or []:
            nm = r.get("phase_name")
            if nm:
                r["label_color"] = (
                    colors[nm].upper() if nm in colors
                    else SUBSTRATE_COLOR if r.get("substrate") else cmap.get(nm)
                )

        # ---- Peak matching for labels.
        matches, pending = [], []
        annotate = spec.get("annotate", True)
        if type(annotate) is not bool:
            raise ValueError("annotate must be true or false")
        resolve = _number(spec.get("resolve", DEFAULT_RESOLVE), 1e-9, 1.0, "resolve")
        co_label = spec.get("co_label", True)
        if type(co_label) is not bool:
            raise ValueError("co_label must be true or false")
        if references:
            if spec["technique"] != "XRD" or not str(source_note or "").strip():
                raise ValueError("Supply XRD two-theta reference provenance")
            if annotate:
                matches, pending = match_peaks(
                    xs, ys, references, spec.get("tolerance", 0.25), spec.get("prominence", 0),
                    assign=spec.get("assign", "unique"), zero_shift=spec.get("zero_shift", 0.0),
                    resolve=resolve, co_label=co_label,
                )

        matches, radiation_siblings = _radiation_labels(matches, sample_refs + sub_refs)

        # ---- Planned axes, physical size, font size for label layout.
        cur_xlim = [float(v) for v in layer.xlim[:2]]
        cur_ylim = [float(v) for v in layer.ylim[:2]]
        plan_xlim = [float(v) for v in spec["x"]["range"]] if isinstance(spec.get("x"), dict) and "range" in spec["x"] else cur_xlim
        plan_ylim = [float(v) for v in spec["y"]["range"]] if isinstance(spec.get("y"), dict) and "range" in spec["y"] else cur_ylim
        if not (plan_xlim[0] < plan_xlim[1] and plan_ylim[0] < plan_ylim[1]):
            raise ValueError("Check planned axis limits")
        rotation = spec.get("rotation", 0)
        if rotation not in (0, 90):
            raise ValueError("rotation must be 0 or 90")
        label_pt = spec.get("label_pt")
        if label_pt is not None:
            label_pt = _number(label_pt, 3.0, 72.0, "label_pt")
        print_width = spec.get("print_width_mm")
        if print_width is not None:
            print_width = _number(print_width, 10.0, 2000.0, "print_width_mm")
        width_mm, height_mm, page_mm = _layer_geometry_mm(op, layer)
        source_pt = None
        if label_pt is not None:
            source_pt = label_pt * (page_mm / print_width) if print_width else label_pt
            source_pt = max(3.0, min(96.0, round(source_pt, 2)))
        # Origin labels live in native page units (usually pt at page width).  Without an
        # explicit label_pt the fallback 14 pt is a print size, not a page size, so scale
        # it to the page instead of upscaling to page/print.
        if source_pt is not None:
            font_pt = source_pt
        elif print_width and page_mm > 1.5 * width_mm:
            font_pt = 14.0 * (width_mm / print_width)
        else:
            font_pt = 14.0
        explicit_y = isinstance(spec.get("y"), dict) and "range" in spec["y"]
        # ---- Stick patterns are planned before the label layout so that labels see
        # the final (extended) Y range.  The rows are inserted at the bottom later.
        sticks_plan = None
        sticks_spec = spec.get("sticks")
        if sticks_spec:
            if spec["technique"] != "XRD":
                raise ValueError("sticks apply to XRD only")
            opts = {} if sticks_spec is True else dict(sticks_spec) if isinstance(sticks_spec, dict) else None
            if opts is None:
                raise ValueError("sticks must be true or an options object")
            if opts.keys() - {"phases", "height", "row_step", "base", "min_intensity",
                              "line_pt", "substrate_line_style"}:
                raise ValueError("Unsupported sticks option")
            from xrd_library import reference_peaks

            src = [(nm, False) for nm in sample_names] + [(nm, True) for nm in sub_resolved]
            if opts.get("phases") is not None:
                wanted = [str(w) for w in opts["phases"]]
                pool = {nm.casefold(): (nm, is_sub) for nm, is_sub in src}
                missing = [w for w in wanted if w.casefold() not in pool]
                if missing:
                    raise ValueError(f"sticks phases must be requested phases or substrate: {missing}")
                src = [pool[w.casefold()] for w in wanted]
            if not src:
                raise ValueError("sticks need declared phases or substrate phases")
            if common is None:
                raise ValueError("sticks need library phases or CIFs")
            height_frac = _number(opts.get("height", 0.14), 0.01, 0.6, "sticks.height")
            row_step = _number(opts.get("row_step", 0.18), 0.02, 1.0, "sticks.row_step")
            base = _number(opts.get("base", 0.02), 0.0, 1.0, "sticks.base")
            line_pt = _number(opts.get("line_pt", 1.5), 0.1, 20.0, "sticks.line_pt")
            sub_style = opts.get("substrate_line_style", 2)
            if type(sub_style) is not int or not 1 <= sub_style <= 5:
                raise ValueError("substrate_line_style must be an integer from 1 to 5")
            if height_frac > row_step:
                raise ValueError("sticks.height must not exceed row_step")
            n_rows = len(src)
            span_y = plan_ylim[1] - plan_ylim[0]
            zone = n_rows * row_step + base + 0.02
            if explicit_y and zone > 0.6:
                raise ValueError("Stick rows do not fit the explicit Y range; enlarge it or reduce row_step")
            extra = 0.0 if explicit_y else zone * span_y
            zone_bottom = plan_ylim[0] - extra
            rows = []
            for r_index, (nm, is_sub) in enumerate(src):
                stick_data = reference_peaks({
                    "phases": [nm], "radiation": common["radiation"], "range": common["range"],
                    "min_intensity": opts.get("min_intensity", 2.0), "max_peaks": 40,
                })
                lines = [
                    r for r in stick_data["references"]
                    if plan_xlim[0] <= r["angle"] <= plan_xlim[1]
                ]
                if not lines:
                    raise ValueError(f"No reference lines for {nm!r} inside the plotted 2theta range")
                baseline = zone_bottom + (base + r_index * row_step) * span_y
                sx, sy = stick_arrays(lines, baseline=baseline, span_y=span_y, height_frac=height_frac)
                color = colors.get(nm, SUBSTRATE_COLOR if is_sub else cmap.get(nm, PHASE_PALETTE[r_index % len(PHASE_PALETTE)]))
                rows.append({
                    "phase": nm, "substrate": bool(is_sub),
                    "label": f"{nm} (substrate)" if is_sub else nm,
                    "color": color.upper(), "line_style": sub_style if is_sub else 1,
                    "line_pt": line_pt, "x": sx, "y": sy, "lines": len(lines),
                })
            sticks_plan = {
                "rows": rows, "new_low": zone_bottom,
                "ylim": [zone_bottom, plan_ylim[1]],
                "height": height_frac, "row_step": row_step, "base": base,
            }
            plan_ylim = [zone_bottom, plan_ylim[1]]

        # ---- Label layout (collision avoidance, optional leaders).
        placed, overflow = [], []
        if matches:
            items = [
                {"index": k, "x": m["x"], "y": m["height"], "label": m["label"],
                 "label_color": m.get("label_color"), "phase": m.get("phase"),
                 "substrate": bool(m.get("substrate")), "hkl": m.get("hkl")}
                for k, m in enumerate(matches)
            ]
            placed, overflow = layout_labels(
                items, xlim=plan_xlim, ylim=plan_ylim, width_mm=width_mm, height_mm=height_mm,
                font_pt=font_pt, rotation=rotation, max_rows=spec.get("max_label_rows", 4),
            )
            by_index = {p["index"]: p for p in placed}
            kept = []
            for k, m in enumerate(matches):
                if k in by_index:
                    p = by_index[k]
                    kept.append({
                        **m, "label_x": p["label_x"], "label_y": p["label_y"],
                        "row": p["row"], "leader": p["leader"],
                    })
            matches = kept
            for o in overflow:
                pending.append({
                    "reference": references[o["index"]], "candidates": [o["x"]],
                    "reason": "no_headroom",
                })

        # ---- XPS spin-orbit doublet labels (binding energy, intensity from the plotted curve).
        doublet_placed = []
        doublet_spec = spec.get("doublets")
        if doublet_spec is not None:
            if spec["technique"] != "XPS":
                raise ValueError("doublets apply to XPS only")
            if not isinstance(doublet_spec, list) or not doublet_spec:
                raise ValueError("doublets must be a non-empty list of {name, components}")
            order = np.argsort(xs)
            sx, sy = xs[order], ys[order]
            if not (np.all(np.isfinite(sx)) and np.all(np.isfinite(sy))):
                raise ValueError("XPS doublet labels need finite plotted data")
            doublet_items = []
            for k, d in enumerate(doublet_spec):
                if not isinstance(d, dict) or d.keys() - {"name", "components", "color", "splitting_eV"}:
                    raise ValueError("Each doublet accepts name, components, color and splitting_eV")
                nm = str(d.get("name", "")).strip()
                if not nm or not re.fullmatch(r"[\w .()+,/−-]{1,24}", nm):
                    raise ValueError("Doublet name must be 1..24 plain characters")
                comps = d.get("components")
                if not isinstance(comps, list) or len(comps) != 2:
                    raise ValueError("A spin-orbit doublet needs exactly two components")
                raw_color = d.get("color") or colors.get(nm)
                if raw_color is None:
                    raw_color = PHASE_PALETTE[k % len(PHASE_PALETTE)]
                if not isinstance(raw_color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", raw_color):
                    raise ValueError("Doublet color must be #RRGGBB")
                energies = []
                for c in comps:
                    if not isinstance(c, dict) or c.keys() - {"energy", "branch", "label"} or "energy" not in c:
                        raise ValueError("Each doublet component needs energy and optional branch or label")
                    e = _finite(c["energy"], "doublet energy")
                    if not (float(sx[0]) <= e <= float(sx[-1])):
                        raise ValueError(f"Doublet energy {e} eV lies outside the plotted axis")
                    text = str(c["label"]) if "label" in c else f"{nm} {str(c.get('branch', '')).strip()}".strip()
                    if not re.fullmatch(r"[\w .()+,/−-]{1,64}", text):
                        raise ValueError("Doublet label must be 1..64 plain characters")
                    energies.append(e)
                    doublet_items.append({
                        "x": float(e), "y": float(np.interp(e, sx, sy)), "label": text,
                        "label_color": raw_color.upper(), "name": nm,
                    })
                if "splitting_eV" in d:
                    declared = _number(d["splitting_eV"], 0.0, 100.0, "splitting_eV")
                    got = abs(energies[0] - energies[1])
                    if abs(got - declared) > 0.05:
                        raise ValueError(f"Doublet splitting {got:.2f} eV does not match declared {declared:g} eV")
            doublet_placed, doublet_overflow = layout_labels(
                doublet_items, xlim=plan_xlim, ylim=plan_ylim, width_mm=width_mm, height_mm=height_mm,
                font_pt=font_pt, rotation=rotation, max_rows=spec.get("max_label_rows", 4),
            )
            for o in doublet_overflow:
                pending.append({"doublet": o["name"], "label": o["label"], "candidates": [o["x"]],
                                "reason": "no_headroom"})

        if (not matches and not doublet_placed and not changed and rule is None
                and sticks_plan is None and exafs_info is None):
            raise ValueError(f"No unambiguous edits: {pending}")

        placed = (sorted(placed, key=lambda p: p["index"]) if placed else []) + doublet_placed
        n_leaders = sum(1 for p in placed if p["leader"])
        original_objects = layer.obj.GraphObjects.Count
        span_y = plan_ylim[1] - plan_ylim[0]
        line_h_units = (1.25 * font_pt * 25.4 / 72.0) / (height_mm / span_y)
        span_x = plan_xlim[1] - plan_xlim[0]

        def apply(g, check):
            active = g[j]
            active.activate()
            if changed:
                patch_graph(g, patch, check, op)
            if rule is not None:
                fill(op, folder, i, rule, check)
            if reverse is not None:
                if not check:
                    active.lt_exec(f"layer.x.reverse={int(reverse)};")
                elif bool(active.get_int("x.reverse")) != reverse:
                    raise ValueError("Axis direction readback mismatch")
            if sticks_plan is not None:
                if check:
                    got = [float(active.ylim[0]), float(active.ylim[1])]
                    if any(not math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6)
                           for a, b in zip(got, sticks_plan["ylim"], strict=True)):
                        raise ValueError("Stick axis range readback mismatch")
                    names_now = [p.name for p in active.plot_list()]
                    if names_now != ids + [r["plot"] for r in sticks_plan["rows"]]:
                        raise ValueError("Stick plots missing or reordered after reopen")
                    for r in sticks_plan["rows"]:
                        sheet = _find_sheet(op, r["book"], r["sheet"])
                        if sheet is None:
                            raise ValueError("Stick worksheet missing after reopen")
                        gx = np.asarray(sheet.to_list(0), float)
                        gy = np.asarray(sheet.to_list(1), float)
                        if not (np.array_equal(gx, r["x"], equal_nan=True)
                                and np.array_equal(gy, r["y"], equal_nan=True)):
                            raise ValueError("Stick worksheet data changed")
                else:
                    for r in sticks_plan["rows"]:
                        sheet = op.new_sheet("w")
                        sheet.cols = 2
                        sheet.from_list(0, r["x"].tolist(), lname="2θ (°)", axis="X")
                        sheet.from_list(1, r["y"].tolist(), lname=r["label"], axis="Y")
                        r["book"] = sheet.get_book().name
                        r["sheet"] = sheet.name
                        plot = active.add_plot(sheet, coly=1, colx=0, type="l")
                        if not plot:
                            raise ValueError("Origin rejected the stick plot")
                        r["plot"] = plot.name
                        plot.color = r["color"]
                        plot.set_float("line.width", r["line_pt"])
                        plot.set_int("line.type", r["line_style"])
                    active.set_ylim(sticks_plan["ylim"][0], sticks_plan["ylim"][1])
            if placed:
                for p in placed:
                    color_int = (
                        op.ocolor(_origin_color(p["label_color"])) if p.get("label_color") else None
                    )
                    if check:
                        obj = active.label(p["object"])
                        if (
                            not obj
                            or obj.text != p["label"]
                            or obj.get_int("attach") != 2
                            or (source_pt is not None and not math.isclose(obj.get_float("fsize"), source_pt, abs_tol=0.06))
                            or (rotation and not math.isclose(obj.get_float("rotate"), float(rotation), abs_tol=1.0))
                            or (color_int is not None and obj.get_int("color") != color_int)
                        ):
                            raise ValueError("Native peak label changed")
                        tol_x = abs(span_x) * (0.08 if rotation else 0.004)
                        tol_y = abs(span_y) * (0.10 if rotation else 0.004)
                        position_ok = (
                            math.isclose(obj.get_float("x"), p["label_x"], abs_tol=tol_x)
                            and math.isclose(obj.get_float("y"), p["label_y"], abs_tol=tol_y)
                        )
                        if not position_ok and not rotation and source_pt is not None:
                            # Origin re-anchors a label when its font size is changed after
                            # placement; re-apply the planned anchor once and re-read.
                            obj.set_float("x", p["label_x"])
                            obj.set_float("y", p["label_y"])
                            position_ok = (
                                math.isclose(obj.get_float("x"), p["label_x"], abs_tol=tol_x)
                                and math.isclose(obj.get_float("y"), p["label_y"], abs_tol=tol_y)
                            )
                        if not position_ok:
                            raise ValueError("Native peak label position changed")
                    else:
                        obj = active.add_label(p["label"])
                        if not obj:
                            raise ValueError("Cannot add native label")
                        obj.set_int("attach", 2)
                        obj.set_float("x", p["label_x"])
                        obj.set_float("y", p["label_y"])
                        if source_pt is not None:
                            obj.set_float("fsize", source_pt)
                        if rotation:
                            obj.set_float("rotate", float(rotation))
                            # Origin keeps the unrotated anchor when a label is rotated:
                            # re-apply the planned anchor so the rotated glyphs stay on the peak.
                            obj.set_float("x", p["label_x"])
                            obj.set_float("y", p["label_y"])
                        if color_int is not None:
                            obj.set_int("color", color_int)
                        if (
                            obj.text != p["label"]
                            or not math.isclose(obj.get_float("x"), p["label_x"], abs_tol=0.02 * abs(span_x) * (0.3 if rotation else 1.0))
                            or not math.isclose(obj.get_float("y"), p["label_y"], abs_tol=0.02 * abs(span_y) * (0.3 if rotation else 1.0))
                        ):
                            raise ValueError("Native peak label readback mismatch")
                        p["object"] = obj.name
                        if p["leader"]:
                            ln = active.add_line(
                                p["leader_from"][0], p["leader_from"][1],
                                p["leader_to"][0], p["leader_to"][1],
                            )
                            if not ln:
                                raise ValueError("Cannot add leader line")
                            ln.set_int("attach", 2)
                            ln.width = 0.6
                            if color_int is not None:
                                ln.set_int("color", color_int)
                    if p["leader"] and p.get("object"):
                        p["line_object"] = True
                if check and active.obj.GraphObjects.Count != original_objects + len(placed) + n_leaders:
                    raise ValueError("Native label/leader object count changed")

        apply(graph, False)
        result = folder / "revised.opju"
        if not op.save(str(result)):
            raise RuntimeError("Cannot save spectrum")
        graph = reopen(op, result, name)
        apply(graph, True)

        state_after = _project_state(op)
        added_sheets = [(r["book"], r["sheet"]) for r in sticks_plan["rows"]] if sticks_plan else []
        added_plots = [r["plot"] for r in sticks_plan["rows"]] if sticks_plan else []
        verify_unchanged(state, state_after, added_sheets=added_sheets, added_plots=added_plots,
                         target=(name, j))
        try:
            after_plots = _plots(op, graph)
        except ValueError:
            if sticks_plan is None:
                raise
            after_plots = None
        if after_plots is not None:
            for key in coordinates:
                if key not in after_plots:
                    raise ValueError("Original dataset missing after edit")
                ex, ey = coordinates[key]
                ax, ay = after_plots[key]
                if not (np.array_equal(ex, ax, equal_nan=True) and np.array_equal(ey, ay, equal_nan=True)):
                    raise ValueError("Plotted XY data changed")
        if digest(source.read_bytes()) != pin:
            raise ValueError("Source data or bindings changed")
        op.new()
        publish(result, output)

    # Unresolved multi-phase overlaps: one native label may carry several
    # candidate lines; report each composite/weighted peak and its weights.
    shared_report = [
        {
            "label": m["label"],
            "x": m["x"],
            "sample_x": m["sample_x"],
            "attribution": m["attribution"],
            "composite": bool(m.get("composite")),
            "label_format": m.get("label_format"),
            "separation_deg": m.get("separation_deg"),
            "resolve_deg": m.get("resolve_deg"),
            "weights": m.get("weights", {}),
            "candidates": [
                {
                    k: c.get(k) for k in (
                        "phase", "hkl", "label", "angle", "reference_intensity", "weight",
                        "independent_peaks", "independent_evidence", "supported",
                        "position_offset_deg", "substrate",
                    )
                }
                for c in m.get("shared", [])
            ],
        }
        for m in matches if m.get("shared")
    ]
    report = {
        "graph": name,
        "layer": j,
        "dataset": dataset,
        "labels": matches,
        "pending": pending,
        "reference_source": source_note,
        **({"phases": phase_summary} if phase_summary else {}),
        "review_required": True,
        "data_verified": True,
    }
    if radiation_siblings:
        report["radiation_siblings"] = radiation_siblings
    if shared_report:
        report["shared"] = shared_report
    if substrate_summary is not None:
        report["substrate"] = substrate_summary
    if sticks_plan is not None:
        report["sticks"] = {
            "ylim": [float(v) for v in sticks_plan["ylim"]],
            "height_fraction": float(sticks_plan["height"]),
            "rows": [
                {"phase": r["phase"], "label": r["label"], "substrate": r["substrate"],
                 "color": r["color"], "line_style": r["line_style"], "reflections": r["lines"],
                 "plot": r["plot"], "book": r["book"], "sheet": r["sheet"]}
                for r in sticks_plan["rows"]
            ],
        }
    if doublet_placed:
        report["doublets"] = [
            {"name": p["name"], "label": p["label"], "energy": p["x"], "label_color": p["label_color"],
             "label_x": p["label_x"], "label_y": p["label_y"], "row": p["row"], "leader": p["leader"]}
            for p in doublet_placed
        ]
    if exafs_info is not None:
        report["exafs"] = exafs_info
    if reverse is not None:
        report["axis_reversed"] = bool(reverse)
    if placed:
        report["label_layout"] = {
            "placed": len(placed),
            "stacked": sum(1 for p in placed if p["row"] > 0),
            "leaders": n_leaders,
            "rotation": rotation,
            "font_pt_source": source_pt,
            "font_pt_at_print": label_pt,
            "print_width_mm": print_width,
            "page_width_mm": round(float(page_mm), 3),
        }
    return report


# ---------------------------------------------------------------------------
# Command line (no Origin required for analysis)
# ---------------------------------------------------------------------------


def raw_xanes_report(source, *, expected_sha256, energy_unit=None, declared_absorption=False, question="edge_shift", sample_count=None, xdi_mode=None):
    """Use the existing numerical solver on a frozen *absorption* trace, not detector counts."""
    report, _ = raw_xanes_report_with_table(source, expected_sha256=expected_sha256, energy_unit=energy_unit,
                        declared_absorption=declared_absorption, question=question, sample_count=sample_count, xdi_mode=xdi_mode)
    return report


def raw_xanes_report_with_table(source, *, expected_sha256, energy_unit=None, declared_absorption=False, question="edge_shift", sample_count=None, xdi_mode=None):
    """Report and the same validated input table for source-bound native charts."""
    from hashlib import sha256
    from route_support import xanes_source_table
    source = Path(source)
    if sha256(source.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError("Source changed since the workflow was frozen")
    table, factor = xanes_source_table(source, energy_unit=energy_unit, declared_absorption=declared_absorption,
                                       question=question, sample_count=sample_count, xdi_mode=xdi_mode)
    if "xdi_binding" in table and table["xdi_binding"]["source_sha256"] != expected_sha256:
        raise ValueError("XDI source changed between freezing and channel selection")
    binding = {"xdi_binding":table["xdi_binding"]} if "xdi_binding" in table else {}
    if question == "half_height":
        energy, *signals = table["columns"]
        step = 1 if energy[0] < energy[-1] else -1
        x = np.asarray(energy)[::step] * factor
        questionable={n:(lo,hi) for n,lo,hi in _isolated_energy_gaps(x)}
        results = []
        for name, values in zip(table["header"][1:], signals, strict=True):
            y = np.asarray(values)[::step]
            if np.any((y[:-1] == .5) & (y[1:] == .5)):
                raise ValueError(f"{name}: plateau at 0.5")
            # Exact samples count once and only if the trace changes sides.
            nz = np.flatnonzero(y != .5)
            events = []
            for i, j in zip(nz, nz[1:]):
                if (y[i] < .5) == (y[j] < .5):
                    continue
                if j==i+1 and i in questionable:
                    _reject_xanes_gap(*questionable[i])
                energy_at_level = (x[i+1] if j-i == 2 else
                                   x[i] + (.5-y[i])*(x[j]-x[i])/(y[j]-y[i]))
                events.append(dict(direction="up" if y[i]<.5 else "down",
                                   energy_eV=float(energy_at_level), bracket_eV=[float(x[i]), float(x[j])]))
            rises = [e["energy_eV"] for e in events if e["direction"]=="up"]
            if not rises:
                raise ValueError(f"{name}: no upward crossing at 0.5")
            results.append(dict(sample=name, first_up_eV=rises[0], ambiguous=len(events)>1, events=events))
        if sha256(source.read_bytes()).hexdigest() != expected_sha256:
            raise ValueError("Source changed during analysis")
        return dict(scope="numerical_report_only", question=question, source=source.name,
                    source_sha256=expected_sha256, columns=table["header"], source_rows=len(x),
                    energy_scale_to_eV=factor, analysis_unit="eV", crossings=results,
                    method="All crossings of 0.5 by linear interpolation in ascending energy. First rise is a convention, not a unique edge.",
                    assumption="Half-height only for absorption normalized to a 0–1 edge step. Verify normalization.",
                    review_required=True), table
    x_name, y_name = table["header"]
    xs, ys = table["columns"]
    try:
        result=xanes_zoom(np.asarray(xs)*factor,ys,{"question":question})
    except XanesUnsupportedEdge as exc:
        if sha256(source.read_bytes()).hexdigest()!=expected_sha256:raise ValueError("Source changed during analysis")
        return {**binding,"scope":"numerical_report_only","question":question,"source":source.name,"source_sha256":expected_sha256,
                "columns":[x_name,y_name],"source_rows":len(xs),"source_x_unit":"keV" if factor==1000 else "eV",
                "analysis_unit":"eV","energy_scale_to_eV":factor,"edge_eV":None,"recommended_lens_region":None,
                "derivative_feature_eV":exc.evidence.get("local_derivative_feature_eV"),
                "feature_evidence":exc.evidence,"region_reason":str(exc),"review_required":True},table
    if sha256(source.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError("Source changed during analysis")
    return {**binding,"scope": "numerical_report_only", "question": question, "source": source.name, "source_sha256": expected_sha256,
            "columns": [x_name, y_name], "source_rows": len(xs), "energy_scale_to_eV": factor,
            "source_x_unit": "keV" if factor == 1000 else "eV", "analysis_unit": "eV",
            "edge_eV": (None if result["analysis"]["edge"].get("feature_review") else result["analysis"]["edge"]["energy"]),
            "derivative_feature_eV":result["analysis"]["edge"]["energy"], "analysis": result["analysis"],
            "edge_energy_definition":"strongest retained positive first-derivative feature, not a unique physical main edge",
            "edge_feature_review":result["analysis"]["edge"].get("feature_review"),
            "recommended_lens_region": result["lens_region"], "region_reason": result["reason"],
            "review_required": True}, table


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    idp = sub.add_parser("identify", help="Find XRD peaks in a raw XY scan and screen candidate phases")
    idp.add_argument("scan", type=Path)
    idp.add_argument("--spec", type=Path)
    idp.add_argument("--sheet", help="exact worksheet name when identifying an XLSX scan")
    idp.add_argument("--phases", nargs="*")
    idp.add_argument("--composition")
    idp.add_argument("--substrate", nargs="*")
    idp.add_argument("--radiation", default=None)
    idp.add_argument("--tolerance", type=float, default=None)
    idp.add_argument("--shift", type=float, default=None)
    idp.add_argument("--resolve", type=float, default=None,
                     help="reference lines closer than this (deg 2theta) are treated as one unresolved overlap")
    idp.add_argument("--zero-shift", type=float, default=None)
    idp.add_argument("--top", type=int, default=None)
    idp.add_argument("--output", type=Path)
    xp = sub.add_parser("xanes", help="Locate XANES edge/features and recommend a zoom region")
    xp.add_argument("scan", type=Path)
    xp.add_argument("--spec", type=Path)
    xp.add_argument("--reference", type=Path)
    xp.add_argument("--question")
    xp.add_argument("--columns", type=int, nargs="+", metavar="COL",
                    help="X column followed by one or more Y columns (0-based); default: all columns of a shared-X CSV")
    xp.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    spec = json.loads(args.spec.read_text(encoding="utf-8-sig")) if args.spec else {}
    if args.output:
        from spectral_inputs import new_output
        new_output(args.output, args.scan, args.spec, getattr(args, "reference", None))
    axis_kind = "2theta" if args.command == "identify" else "energy"
    if args.command == "identify":
        sheet = args.sheet
        if "sheet" in spec:
            if not isinstance(spec["sheet"], str) or not spec["sheet"] or (sheet is not None and sheet != spec["sheet"]):
                raise ValueError("Specify one exact worksheet; the CLI and spec must agree")
            sheet = spec.pop("sheet")
        x, y = read_xy(args.scan, sheet=sheet, axis_kind=axis_kind)
        for key in ("phases", "composition", "radiation", "tolerance", "shift", "top", "resolve"):
            value = getattr(args, key)
            if value is not None:
                spec[key] = value
        if args.substrate is not None:
            spec["substrate"] = args.substrate
        if args.zero_shift is not None:
            spec["zero_shift"] = args.zero_shift
        result = identify_scan(x, y, spec, args.scan.parent)
        if sheet is not None:
            result["source_sheet"] = sheet
    else:
        if args.question is not None:
            spec["question"] = args.question
        reference = read_xy(args.reference, axis_kind="energy") if args.reference else None
        from route_support import _read_raw_table
        from spectral_inputs import energy_scale

        table = _read_raw_table(args.scan)
        names, values = table["header"], table["columns"]
        picked = list(range(len(names))) if args.columns is None else _xanes_columns(args.columns, len(names))
        samples = [names[k] for k in picked[1:]]
        if len({n.strip().casefold() for n in samples}) != len(samples):
            raise ValueError("Sample column names must be unique")
        xs = np.asarray(values[picked[0]], float) * energy_scale(names[picked[0]])
        if len(samples) > 1:
            result = xanes_zoom({name: (xs, values[k]) for name, k in zip(samples, picked[1:])},
                                None, spec, reference)
        else:
            result = xanes_zoom(xs, values[picked[1]], spec, reference)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
