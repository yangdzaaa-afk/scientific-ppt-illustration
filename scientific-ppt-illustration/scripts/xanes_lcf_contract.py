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


def source_job(job,path):
    """Resolve positional XLSX channels on the actual selected sheet, not their aliases."""
    if path.suffix.lower()!=".xlsx" or not isinstance(job.get("columns"),dict):
        return job
    from eis_units import positional_headers
    headers=positional_headers(job,path,technique="XANES LCF")
    if headers is None:
        raise ValueError("Positional XANES LCF requires the actual header_row before the selected data rows; do not guess an energy unit from a plot title")
    refs=job.get("series")
    if not isinstance(refs,list) or len(refs)<2:raise ValueError("Positional XANES LCF needs at least two independent reference columns")
    fields=[job.get("x"),job.get("y"),*refs]
    if (not all(isinstance(f,str) and isinstance(headers.get(f),str) and headers[f].strip() for f in fields)
            or len({job["columns"][k] for k in fields})!=len(fields)):
        raise ValueError("Select distinct named energy, observed and reference columns on the original LCF worksheet")
    axes=job.get("axes")
    if (isinstance(axes,list) and len(axes)==2 and _unit_token(axes[0]) and not _unit_token(headers[job["x"]]) and not job.get("energy_unit")):
        raise ValueError("A display label alone cannot establish the unit of a projected LCF energy column; provide energy_unit or measured units in its header")
    return {**job,"columns":headers}


def source_receipt(job,checked):
    """Record logical roles and original physical fields without inferring chemical identity."""
    def binding(k):
        return {"field":k,"one_based_column":job["columns"][k],"source_header":checked["columns"][k]}
    return {"sheet":job["sheet"],"header_row":job["header_row"],"data_rows":job["rows"],
            "energy":binding(job["x"]),"observed":binding(job["y"]),
            "references":[binding(k) for k in job["series"]]}


def _coordinate(label):
    """A matching energy dimension does not turn a photoelectron coordinate into XANES energy."""
    if not isinstance(label,str):return None
    import unicodedata
    t=unicodedata.normalize("NFKC",label).replace("_"," ").replace("−","-")
    if re.search(r"(?:binding|kinetic|loss|emission)\s*energy|energy\s+loss|结合能|动能|能量损失|发射能量|^\s*(?:BE|KE)(?=$|[ /\[(])",t,re.I):
        raise ValueError("XANES LCF requires the supplied incident/photon energy coordinate, not binding, kinetic, loss or emission energy")
    if re.search(r"(?<![A-Za-z])E\s*-\s*E\s*0(?![A-Za-z0-9])",t,re.I):
        return "relative_to_E0"
    if re.search(r"(?<![A-Za-z])Δ\s*E(?![A-Za-z])|relative (?:photon )?energy|energy (?:offset|shift)|相对能量|能量位移",t,re.I):
        return "relative_unspecified"
    if re.search(r"(?:photon|incident|excitation)\s*energy|光子能量|入射能量",t,re.I):return "photon_energy"
    return None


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
    import unicodedata
    clean=unicodedata.normalize("NFKC",label)
    if re.search(r"(?<![a-zA-Z0-9])(?:10\s*\^\s*[+-]?\d+|\d+(?:\.\d+)?)\s*[×*·]?\s*k?eV(?![a-z])",clean,re.I):
        raise ValueError("LCF does not convert numeric multiples of an energy unit; provide the actual eV/keV coordinates")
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
    if isinstance(src,int):raise ValueError("Unbound positional XANES LCF energy: supply the actual measured header, not an Excel column number")
    source_unit = _unit_token(src)
    declared = job.get("energy_unit")
    if "energy_unit" in job and declared not in ("eV", "keV"):
        raise ValueError("LCF energy_unit must be eV or keV; no implicit unit conversion")
    axes = job.get("axes")
    axis_unit = _unit_token(axes[0]) if isinstance(axes, list) and len(axes) == 2 else None
    source_quantity=_coordinate(src)
    display_quantity=_coordinate(axes[0]) if isinstance(axes,list) and len(axes)==2 else None
    if ((source_quantity or "").startswith("relative") or (display_quantity or "").startswith("relative")) and source_quantity!=display_quantity:
        raise ValueError("Do not relabel an absolute energy as relative (or drop its E0 origin); supply already matched LCF coordinates")
    if len({v for v in (source_unit, declared, axis_unit) if v}) > 1:
        raise ValueError("LCF source energy unit, declared energy_unit and plot axis conflict; no unit conversion applied")
    if "window" in job:
        w = job["window"]
        if (not isinstance(w, list) or len(w) != 2
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in w)
                or not w[0] < w[1]):
            raise ValueError("LCF window must be two increasing finite numbers in source-axis units")
    return {"energy_unit": source_unit or declared, "source_energy_column": src,
            "source_energy_quantity":source_quantity,"display_energy_quantity":display_quantity,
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
