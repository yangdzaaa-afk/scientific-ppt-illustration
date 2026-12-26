# SPDX-License-Identifier: MIT
"""Unit evidence for the ORR two-/four-electron RRDE magnitude equations."""
import math
import re

_TO_A = {"A": 1., "mA": 1e-3, "µA": 1e-6, "nA": 1e-9}
_TOKEN = re.compile(r"(?<![A-Za-z0-9])(?:[fpnuµμmkMG]?A)(?![A-Za-z0-9])")
# Only terminal, standalone SI units are evidence; never pick 'mA' out of mA/cm².
_END_UNIT = re.compile(r"(?:\(\s*([^()]*)\s*\)|\[\s*([^\[\]]*)\s*\]|[\s/_]([fpnuµμmkMG]?A))\s*$")


def _unit(value, where):
    u = value.strip().replace("μA", "µA").replace("uA", "µA") if isinstance(value, str) else None
    if u not in _TO_A:
        raise ValueError(f"RRDE {where}: use a total current in A, mA, µA or nA; not density or a corrected current")
    return u


def _header_unit(label):
    # Use a bound original source header, never a projected alias or an axis title.
    if not isinstance(label, str):
        return None  # positional XLSX selections do not certify source column units
    if label.strip() in _TO_A:
        return None  # a bare "A" can also simply be a column ID
    m = _END_UNIT.search(label)
    tokens = _TOKEN.findall(label)
    if re.search(r"(?:density|电流密度|/\s*N\b)", label, re.I):
        raise ValueError(f"RRDE requires total currents before collection correction: {label}")
    if m:
        suffix = next(s.strip() for s in m.groups() if s is not None)
        if tokens or re.fullmatch(r"%|[fpnuµμmkMG]?(?:[VvWwCc]|[aA][hH]|[aA])", suffix):
            if len(tokens) != 1 or tokens[0] != suffix:
                raise ValueError(f"RRDE conflicting or non-total-current source header: {label}")
            return _unit(suffix, label)
    if tokens:  # unsupported label containing a current unit; do not override the source
        raise ValueError(f"RRDE ambiguous or non-total-current source header: {label}")
    return None


def conditions(job, config=None, *, headers=None):
    """Resolve only declarations attached to this job or its selected current columns."""
    cfg = config if config is not None else {}
    sign = job.get("current_sign", "disk_negative_ring_positive")
    if sign not in ("disk_negative_ring_positive", "disk_positive_ring_negative", "magnitudes"):
        raise ValueError("RRDE current_sign: use disk_negative_ring_positive, disk_positive_ring_negative, or magnitudes")
    efficiency = job.get("collection")
    if (type(efficiency) not in (int, float) or not 0 < efficiency <= 1
            or not math.isfinite(efficiency)):
        raise ValueError("Supply RRDE collection as a finite fraction in (0,1], not a percentage")
    same = job.get("same_current_unit", False)
    if type(same) is not bool:
        raise ValueError("RRDE same_current_unit must be an explicit boolean")
    units, evidence = {}, {}
    for channel in ("disk", "ring"):
        field = job.get(channel)
        if not isinstance(field, str) or not field.strip():
            raise ValueError(f"Supply the RRDE {channel} current column")
        cols = job.get("columns")
        label = headers.get(field) if headers is not None else cols.get(field) if isinstance(cols, dict) else field
        found = {}
        hdr = _header_unit(label)
        if hdr:
            found["source header: "+label] = hdr
        for obj, key, origin in ((job, channel+"_unit", channel+"_unit"),
                                 (job, "current_unit", "job.current_unit"),
                                 (cfg, "current_unit", "config.current_unit")):
            if key in obj:
                found[origin] = _unit(obj[key], origin)
        if len(set(found.values())) > 1:
            raise ValueError(f"RRDE {channel} current unit conflict: {found}")
        units[channel] = next(iter(found.values()), None)
        evidence[channel] = list(found)
    if same:
        named = {u for u in units.values() if u}
        if len(named) > 1:
            raise ValueError("RRDE same_current_unit conflicts with different disk and ring units")
        for channel,u in units.items():
            if u is None:
                units[channel] = next(iter(named), None)
            evidence[channel].append("same_current_unit")
    else:
        missing = [c+"_unit" for c,u in units.items() if u is None]
        if missing:
            raise ValueError("RRDE: supply "+", ".join(missing)+" for the selected total-current columns, "
                             "or current_unit / same_current_unit:true if both truly use the same unit")
    return {"units": units, "evidence": evidence, "current_sign": sign, "collection": efficiency}


def magnitudes(job, col, contract):
    import numpy as np

    d, r = col(job["disk"]), col(job["ring"])
    sign = contract["current_sign"]
    invalid = ((d > 0) | (r < 0) if sign == "disk_negative_ring_positive" else
               (d < 0) | (r > 0) if sign == "disk_positive_ring_negative" else
               (d < 0) | (r < 0))
    if invalid.any():
        rows = np.flatnonzero(invalid)
        raise ValueError(f"RRDE currents contradict current_sign={sign} at zero-based row {rows[0]}; "
                         "check polarity/background or explicitly declare magnitudes/reversed polarity")
    # The unknown common scale cancels only when explicitly declared equal.
    u = contract["units"]
    return abs(d) * _TO_A.get(u["disk"], 1.), abs(r) * _TO_A.get(u["ring"], 1.)
