# SPDX-License-Identifier: MIT
"""Bound an as-supplied, same-table XANES fit; never calibrate or normalize."""
import math
import re

# The LCF solver consumes just the common measured X, Y and standard columns.
# Keep the actual reader and derived-panel settings; reject scientific options
# the solver would otherwise copy into analysis.json without executing.
_JOB_FIELDS = set("""
    id mode source x y series axes residual_axis window energy_unit alignment normalization
    delimiter encoding sheet header_row rows columns missing
    colors residual_colors tick_direction minor_ticks max_ticks symbol_pt tick_length_pt
    text_bold legend_pt major_tick_pt minor_tick_pt
""".split())


def _unit_token(label):
    if not isinstance(label, str):
        return None
    matches = re.findall(r"(?<![A-Za-z])([A-Za-zµμ]*eV)(?![A-Za-z])", label, re.I)
    if not matches:
        # Some common *explicit* incompatible axes. An arbitrary bare column
        # ID remains usable for an as-supplied numeric fit without a unit claim.
        if re.search(r"(?:[/(\[]\s*)(?:s|ms|µs|μs|min|h|Hz|kHz|nm|pm|Å|"
                     r"Å[⁻^-]?[¹1]|deg|°|J|kJ|V|mV|cm[-^⁻]?[1¹])\s*[)\]]?\s*$", label):
            raise ValueError(f"LCF source or plot axis is not an eV/keV energy coordinate: {label}")
        return None
    units = {v.casefold() for v in matches}
    simple = re.search(r"(?:^|[\s_/(\[])k?eV\s*[)\]]?\s*$", label, re.I)
    if re.search(r"/\s*[\[(]?\s*k?eV\b", label, re.I):
        # "Energy / eV" is conventional; counts/eV or 1/eV are not energies.
        from spectral_inputs import energy_scale
        energy_scale(label)
    if not simple or len(matches) != 1 or not units <= {"ev", "kev"}:
        raise ValueError(f"LCF requires unambiguous eV or keV energy units: {label}")
    return "keV" if units == {"kev"} else "eV"


def check_location(config):
    # A job-specific range/transform must not disappear at the JSON root.
    misplaced = sorted(set(config) & {"window", "fit_window", "energy_unit", "alignment",
                                      "normalization", "energy_shift_eV"})
    if misplaced:
        raise ValueError(f"Misplaced XANES LCF fields {misplaced}: configure the individual job, "
                         "not the whole project. LCF performs no energy alignment or normalization.")


def settings(job):
    unknown = sorted(set(job) - _JOB_FIELDS)
    if unknown:
        raise ValueError(f"Unsupported XANES LCF job fields {unknown}; use window=[low,high] in source-axis units. "
                         "Supply spectra already on the intended common grid/scale; LCF does not align or normalize them.")
    for k in ("alignment", "normalization"):
        if k in job and job[k] not in ("none", "as_supplied"):
            raise ValueError(f"LCF does not perform {k}; prepare the data explicitly and use as_supplied")
    if job.get("y") == job.get("x") or job.get("x") in job.get("series", []):
        raise ValueError("The energy, observed signal and reference columns must be distinct")
    x = job.get("x")
    cols = job.get("columns")
    src = cols.get(x) if isinstance(cols, dict) else x  # XLSX positional aliases are not original headers.
    source_unit = _unit_token(src)
    declared = job.get("energy_unit")
    if "energy_unit" in job and declared not in ("eV", "keV"):
        raise ValueError("LCF energy_unit must be eV or keV; no implicit unit conversion")
    axes = job.get("axes")
    axis_unit = _unit_token(axes[0]) if isinstance(axes, list) and len(axes) == 2 else None
    if len({v for v in (source_unit, declared, axis_unit) if v}) > 1:
        raise ValueError("LCF source energy unit, declared energy_unit and plot axis conflict; no unit conversion applied")
    if "window" in job:
        w = job["window"]
        if (not isinstance(w, list) or len(w) != 2
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in w)
                or not w[0] < w[1]):
            raise ValueError("LCF window must be two increasing finite numbers in source-axis units")
    return {"energy_unit": source_unit or declared, "source_energy_column": src,
            "unit_evidence": [k for k,v in (("source_header",source_unit), ("job.energy_unit",declared)) if v],
            "display_axis_unit": axis_unit, "requested_window": job.get("window")}


def select(job, x, y, references):
    import numpy as np

    info = settings(job)
    low, high = float(x.min()), float(x.max())
    mask = np.ones(len(x), dtype=bool)
    if info["requested_window"] is not None:
        lo, hi = info["requested_window"]
        if not low <= lo < hi <= high:
            raise ValueError("LCF window outside supplied energy range; no clipping or extrapolation")
        mask = (x >= lo) & (x <= hi)
        if len(np.unique(x[mask])) < 2:
            raise ValueError("LCF window needs at least two distinct measured energies")
    fit_x = x[mask]
    info.update(input_range=[low, high], input_points=len(x),
                fitted_range=[float(fit_x.min()), float(fit_x.max())], fitted_points=len(fit_x),
                weighting="equal weight per selected input row; no interpolation",
                preprocessing="As supplied: no energy registration or absorption normalization performed or verified.",
                interpretation="fractions are constrained spectral fit coefficients for these references, "
                               "not independent measurements of composition or oxidation state; "
                               "a low RMSE does not establish energy alignment.")
    return fit_x, y[mask], {k: v[mask] for k, v in references.items()}, info
