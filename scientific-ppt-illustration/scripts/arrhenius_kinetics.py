# SPDX-License-Identifier: MIT
"""Bind a raw rate and absolute temperature to both the displayed OLS and Ea.

Neither temperature nor log base can be recovered from the numbers. No
Eyring transform, mechanism, prefactor conversion or kinetic window is inferred.
"""
import math
import re

import numpy as np

R_KJ = 0.008314462618
DEFAULT = ["1/T (K⁻¹)", "ln(rate)"]


def norm(s):
    if not isinstance(s, str) or not s.strip():
        raise ValueError("Arrhenius column names and axis titles must be nonempty text")
    # Do not NFKC all mathematical superscripts and subscripts into ordinary
    # digits. A subscript on K is not a reciprocal unit; log₁₀ is a base.
    return re.sub(r"\s+", "", s.strip().replace("−", "-").replace("⁻¹", "^-1")
                  .replace("₁₀", "10").replace("℃", "°C").replace("K","K")).casefold()


def _temperature(header, unit):
    if header is None:
        return
    t = norm(header)
    if (re.search(r"(?<![a-z])(?:delta|change|difference|ramp|relative|inverse|reciprocal)(?![a-z])", header, re.I)
            or re.search(r"^(?:delta|inverse|reciprocal)(?:t|temperature)(?:$|[^a-z])|(?:ln|log(?:10)?)(?:t|[(\[])|"
                         r"升温速率|温差|倒数|[δΔ]|⁻|\^|[-₋]1|(?:\d|k)/t", t, re.I)):
        raise ValueError(f"Provide the absolute thermometer readings, not {header!r}")
    # An isolated terminal annotation belongs to the bound *physical* header.
    # Named unannotated columns retain the explicit temperature_K/C role.
    m = re.search(r"\(([^()]*)\)$|\[([^\[\]]*)\]$|[/_]([^/_]+)$", t)
    known = {"k":"K","kelvin":"K","°c":"°C","degc":"°C","celsius":"°C","摄氏度":"°C","摄氏":"°C","开尔文":"K"}
    tail = next((v for v in m.groups() if v is not None), None) if m else None
    found = known.get(t)
    if tail == "c" and re.fullmatch(r"(?:t|temperature|温度)(?:_c|/c|\(c\)|\[c\])", t):
        found = "°C"
    elif tail in known:
        found = known[tail]
    elif m and (m[1] is not None or m[2] is not None or "/" in t):
        raise ValueError(f"Unsupported temperature unit or expression: {header!r}")
    elif not found:
        # Allow descriptive unlabeled identifiers, but never strip a prefix
        # from mK or accept another scale as an unannotated temperature.
        m2 = re.search(r"(?:^|[\s_/])(kelvin|celsius|k|degc|°c)\s*$", header, re.I)
        if m2:
            found = known[m2[1].casefold()]
        elif re.search(r"°[cf]|°|kelvin|fahrenheit|celsius|rankine|摄氏|华氏|开尔文|(?:^|[\s(/_])(?:[munµμ]?k|deg[cf]|[cf])(?![a-z])",header,re.I):
            raise ValueError(f"Unverified temperature unit in {header!r}")
    if re.search(r"[)\]].+[)\]]", t):
        raise ValueError(f"Multiple temperature annotations in {header!r}; select one thermometer column")
    if found is not None and found != unit:
        role = "temperature_C" if found == "°C" else "temperature_K"
        raise ValueError(f"Arrhenius header {header!r} is {found}, not {unit}; bind {role} instead")


def _rate_header(header):
    if header is None:
        return None
    t = norm(header)
    if (re.search(r"(?:^|[\s_(\[])(?:ln|log(?:10|2)?|lg)\s*(?:k|rate|[(\[])",header,re.I)
            or re.search(r"(?:^|[^a-z])(?:ln|log(?:10|2)?|lg)(?:[^a-z]|$)", t)
            or re.search(r"(?:logarithm|对数|/t(?:$|[(_\[])|/temperature|/温度)", t)):
        raise ValueError(f"Supply the original positive rate rather than {header!r}")
    # Keep source SI unit case (S is not s); output normalization must not
    # turn an incompatible unit into a valid one.
    raw = header.strip().replace("⁻¹", "^-1").replace("−", "-")
    m = re.search(r"\(([^()]*)\)$|\[([^\[\]]*)\]$", raw)
    if m:
        return re.sub(r"\s+", "", m[1] or m[2])
    m = re.search(r"(?:/|_|\s)(1/(?:s|min|h)|(?:s|min|h)(?:\^-1|-1))\s*$", raw)
    if m:
        return m[1]
    if "/" in raw or re.search(r"(?:\^|⁻|[-−]1)", raw):
        return raw  # nontrivial, unverified annotation: never treat as unitless
    return None


def _time_rate_unit(s):
    for u in ("s","min","h"):
        if s in ("1/"+u,u+"^-1",u+"-1"):
            return "1/"+u
    return s


def _axes(axes, rate_field, rate_header, input_rate_unit):
    if not isinstance(axes,list) or len(axes)!=2:
        raise ValueError("Supply both Arrhenius plot axes")
    x,y = map(norm,axes)
    # 1000/T is 1000 times the numeric reciprocal of T in kelvin; do
    # not interpret 1/(1000 T) or 10^-3/T by a substring match.
    suffix = r"(?:\((?:k(?:\^?-1)|1/k)\)|\[(?:k(?:\^?-1)|1/k)\])?"
    if x in ("x","coordinate","坐标"):
        scale = 1.0
    elif m := re.fullmatch(r"(1000|1)/t"+suffix,x):
        scale = float(m[1])
    elif re.fullmatch(r"(?:reciprocaltemperature|inversetemperature|温度倒数|t\^-1)"+suffix,x):
        scale = 1.0
    else:
        raise ValueError("Specify an Arrhenius X axis as 1/T (K⁻¹) or 1000/T (K⁻¹)")
    reference = None
    if y in ("y","response","响应"):
        log = "ln"
    else:
        # Match the whole inner expression, not just a 'log' prefix: ln(k/T)
        # is Eyring, not Arrhenius. Bare log(k) does not establish a base.
        m = re.fullmatch(r"(ln|log10)(?:\((.+)\)|\[(.+)\])",y)
        if not m:
            raise ValueError("Specify ln(rate) or log10(rate); an unqualified log is ambiguous")
        log,arg = m[1], m[2] or m[3]
        ref = re.fullmatch(r"([^/]+)\/\(([^()]+)\)",arg)
        if ref:
            arg,reference=ref[1],ref[2]
            # An unannotated rate may be explicitly expressed in s^-1, etc.
            # An arbitrary denominator (e.g. T, k0, concentration) is not a unit.
            # Only support the documented dimensionless first-order references.
            # Capture their unit with its original SI case, before formula folding.
            raw_y = re.sub(r"\s+", "", axes[1].replace("⁻¹", "^-1").replace("−", "-"))
            raw_ref = re.search(r"/\(([^()]+)\)[)\]]$", raw_y)
            reference = raw_ref[1] if raw_ref else None
            if _time_rate_unit(reference) not in ("1/s", "1/min", "1/h"):
                raise ValueError("Use an explicit first-order rate unit, not an unverified normalization")
            if input_rate_unit and _time_rate_unit(reference) != _time_rate_unit(input_rate_unit):
                raise ValueError("Rate units in raw source and plotted logarithm disagree; no implicit rate-unit conversion")
        allowed = {"k","rate","rateconstant","reactionrate","速率","速率常数",norm(rate_field)}
        if rate_header:
            allowed.add(re.split(r"[\[(]",norm(rate_header),maxsplit=1)[0])
        if arg not in allowed or re.search(r"[/^*+]|⁻",arg):
            raise ValueError("Arrhenius logarithm must act on the selected raw rate, not another quantity")
    return scale,log,reference


def source_job(job, cfg, path):
    """Bind actual selected headers; do not alter source readings, aliases, cache or recorded job."""
    if any(k in cfg for k in ("temperature_unit", "temperature_K", "temperature_C", "log_base", "rate_unit")):
        raise ValueError("Keep temperature, rate and display declarations on the individual Arrhenius job")
    if path.suffix.lower() == ".xlsx" and isinstance(job.get("columns"), dict):
        from eis_units import positional_headers

        headers = positional_headers(job, path, technique="Arrhenius")
        if headers is None:
            raise ValueError("Declare header_row for positional Arrhenius columns; an alias is not a source header")
        return {**job, "columns": headers}
    return job


def conditions(job):
    if {"temperature_unit", "log_base", "temperature_scale", "temperature", "rate_unit"} & job.keys():
        raise ValueError("Use temperature_K or temperature_C, the measured rate header and explicit plot axes; do not supply independent, unbound unit or log options")
    keys = [k for k in ("temperature_K","temperature_C") if k in job]
    if len(keys)!=1 or not isinstance(job.get("rate"),str):
        raise ValueError("Select one temperature_K or temperature_C column and a separate raw rate")
    key = keys[0];unit = "K" if key=="temperature_K" else "°C"
    fields=[job[key],job["rate"]]
    if any(not isinstance(v,str) or not v.strip() for v in fields) or len(set(fields))!=2:
        raise ValueError("Select distinct temperature and rate columns")
    mapping=job.get("columns")
    heads=[]
    for field in fields:
        value=mapping.get(field) if isinstance(mapping,dict) else field
        if value is None:
            raise ValueError("Missing Arrhenius source column")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Provide verified, named temperature and rate headers")
        heads.append(value)
    _temperature(heads[0],unit)
    source_rate_unit=_rate_header(heads[1])
    axes=job.get("axes",DEFAULT)
    scale,log,ref=_axes(axes,fields[1],heads[1],source_rate_unit)
    return dict(axes=list(axes),temperature_field=fields[0],temperature_header=heads[0],
                rate_field=fields[1],rate_header=heads[1],input_temperature_unit=unit,temperature_offset_to_K=273.15 if unit=="°C" else 0.,
                reciprocal_temperature_scale=scale,rate_logarithm=log,source_rate_annotation=source_rate_unit,
                plotted_rate_reference=ref,gas_constant_kJ_mol_K=R_KJ,
                slope_to_Ea_kJ_mol=-R_KJ*scale*(math.log(10) if log=="log10" else 1.),
                scope="Apparent Arrhenius energy from the supplied rows (unweighted OLS); no mechanism or rate-unit conversion inferred.")


def coordinates(job, col):
    c=conditions(job)
    temp=col(c["temperature_field"])+c["temperature_offset_to_K"]
    rate=col(c["rate_field"])
    if not np.isfinite(temp).all() or not np.isfinite(rate).all() or (temp<=0).any() or (rate<=0).any():
        raise ValueError("Arrhenius requires T > 0 K and positive finite raw rates")
    return c["reciprocal_temperature_scale"]/temp,(np.log10 if c["rate_logarithm"]=="log10" else np.log)(rate),c
