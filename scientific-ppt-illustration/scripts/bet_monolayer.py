# SPDX-License-Identifier: MIT
"""Evidence for the BET monolayer in the supplied adsorption interval, not a phase/material claim."""
import re

import numpy as np


def _compact(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Give named BET source columns and axes")
    # Do not flatten subscripts into powers or interpret mL(STP) as mmol.
    return re.sub(r"\s+", "", text.replace("⁻¹","^-1").replace("−","-").replace("₀","0").replace("⁰","0"))


def _pressure(text):
    compact = _compact(text)
    if compact.casefold() in ("p0","psat") or re.search(r"saturation pressure|饱和压",text,re.I):
        raise ValueError("BET uses relative pressure p/p0, not saturation pressure alone")
    if (re.search(r"(?:[kMGmµu]?Pa|[mk]?bar|atm|torr|mmHg)(?![a-z])", text, re.I)
            or re.search(r"%|percent|绝对压|absolute|log(?:10)?|\bln\b|倒数|百分",text,re.I)):
        raise ValueError("BET 需要分数形式的相对压力 p/p0，不把绝对压力、百分数或对数直接当作 p/p0。请提供已核对的源列。")
    m = re.search(r"\(([^()]*)\)$|\[([^\[\]]*)\]$", compact)
    if m and (m[1] or m[2]).casefold() not in ("p/p0","1","-","dimensionless","relative","无量纲"):
        raise ValueError("Unverified BET relative-pressure unit; no saturation pressure is inferred")
    if "/" in compact and "p/p0" not in compact.casefold():
        raise ValueError("Select measured p/p0, not another pressure ratio")


def _amount(text, *, ordinate=False):
    compact = _compact(text)
    allowed = (("g/mmol","kg/mol","gmmol^-1","kgmol^-1") if ordinate else
               ("mmol/g","mol/kg","mmolg^-1","molkg^-1"))
    # Only the canonical numerical scale (mol/kg = mmol/g) is accepted.
    # An explicit incompatible unit cannot be discarded because a column was aliased.
    if (re.search(r"STP|NTP|standard.?volume|gas.?volume|adsorbed.?volume|体积|[cn]m[³^]?3|[cm]m³|m[Ll]/|%",text,re.I)
            or re.search(r"log(?:10)?|\bln\b|对数",text,re.I)
            or ordinate and re.search(r"raw.*(?:uptake|loading)|amount\s+adsorbed|原始吸附量",text,re.I)):
        raise ValueError("BET 需要按质量计的吸附物质的量；体积/标准状态、质量百分比或原始吸附量不能当作另一物理量。")
    m = re.search(r"\(([^()]*)\)$|\[([^\[\]]*)\]$", compact)
    if m:
        if (m[1] or m[2]).replace("·","") not in allowed:
            raise ValueError("BET ordinate is g/mmol (kg/mol)" if ordinate else "BET uptake is mmol/g (mol/kg); no unit or gas-state conversion is implicit")
    elif re.search(r"mol|/|[−⁻₋]|\^|litre|liter|gram",compact,re.I):
        # Headers without brackets need one explicit terminal unit, without
        # stripping an extra SI prefix or an extra denominator off it.
        token = re.search(r"(?:^|\s|_)([^\s_]+(?:\s+[a-z]+(?:\^-1|⁻¹))?)\s*$",text)
        conventional = ("_g_mmol","_kg_mol") if ordinate else ("_mmol_g","_mol_kg")
        if not compact.endswith(conventional) and (not token or _compact(token[1]).replace("·","") not in allowed):
            raise ValueError("Unverified BET uptake or transformed ordinate unit")


def conditions(job):
    if {"pressure_unit","uptake_unit","p0","saturation_pressure","molar_volume","standard_state"} & job.keys():
        raise ValueError("Supply prepared p/p0 and mmol/g columns; this BET job does not convert raw pressure or STP gas volumes")
    fields = [job.get("relative_pressure"), job.get("uptake_mmol_g")]
    if any(not isinstance(v,str) or not v.strip() for v in fields) or fields[0] == fields[1]:
        raise ValueError("Select distinct relative pressure and adsorbed amount columns")
    mapping = job.get("columns")
    heads = [mapping.get(v) if isinstance(mapping,dict) else v for v in fields]
    if heads[0] == heads[1]:
        raise ValueError("BET pressure and uptake cannot be the same source column")
    _pressure(heads[0]); _amount(heads[1])
    axes = job.get("axes",["Relative pressure","BET ordinate (g/mmol)"])
    if not isinstance(axes,list) or len(axes)!=2:
        raise ValueError("Supply the two BET plot axes")
    _pressure(axes[0]); _amount(axes[1],ordinate=True)
    return {"pressure_field":fields[0], "pressure_header":heads[0], "uptake_field":fields[1],
            "uptake_header":heads[1], "pressure_unit":"p/p0 (fraction)", "uptake_unit":"mmol/g",
            "plotted_ordinate":"(p/p0)/(n*(1-p/p0)) (g/mmol)", "axes":list(axes),
            "basis":"Selected roles and source headers, not numerical magnitudes. No gas-state or absolute-pressure conversion."}


def source_job(job, path, names, nrows, cfg):
    if {"pressure_unit","uptake_unit","p0","saturation_pressure","molar_volume","standard_state"} & cfg.keys():
        raise ValueError("This BET job takes prepared p/p0 and mmol/g, not global pressure or standard-state settings")
    if path.suffix.lower() != ".xlsx":
        return job
    from openpyxl import load_workbook
    from workbook_percent import _possible_format_override, read_percent

    mapping = job.get("columns")
    options = job
    if isinstance(mapping, dict):
        from eis_units import positional_headers
        heads = positional_headers(job,path,technique="BET")
        if heads is None:
            raise ValueError("Declare the physical XLSX header_row for positional BET readings")
        options = {**job,"columns":heads}
    c = conditions(options)
    fields = [c["pressure_field"],c["uptake_field"]]
    columns = [mapping[k] if mapping is not None else names.index(k)+1 for k in fields]
    first = job["rows"][0] if mapping is not None else job.get("header_row",1)+1
    book = load_workbook(path,read_only=True,data_only=True)
    try:
        sheet = book[job.get("sheet",book.sheetnames[0])]
        start = min(columns)
        for row in sheet.iter_rows(min_row=first,max_row=first+nrows-1,min_col=start,max_col=max(columns)):
            for role, col in enumerate(columns):
                cell = row[col-start]
                if _possible_format_override(cell):
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: unverified BET percentage scale")
                if "%" not in (cell.number_format or ""):
                    continue
                raw = str(cell.value)
                info = read_percent({"status":"read","raw":raw,"value":raw},cell,("fraction","1","ratio"))
                basis = info.get("excel_percent",{}).get("basis")
                if info["status"]!="read" or basis not in (("stored_numeric","stored_fraction_as_percent") if role==0 else ("stored_numeric",)):
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: BET needs raw fractional pressure and a mass-specific molar loading")
                # A native percentage pressure cell with raw .12 is still the
                # dimensionless ratio .12, not 12; do not modify either array.
    finally:
        book.close()
    return options


def observed_monolayer(p, n, vm, source_rows):
    """Locate vm on the measured, piecewise-linear uptake branch, without extrapolation."""
    # Permit only last-bit coincidence at a measured sample (bounded by the
    # actual window spread). Never use an absolute epsilon or spread-based
    # chemical tolerance to turn a physically out-of-window capacity into a hit.
    span = float(np.ptp(n))
    eps = np.finfo(float).eps
    tol = min(8*eps*max(abs(float(vm)),float(np.max(abs(n)))),32*eps*span)
    d = n-vm
    zero = abs(d)<=tol
    signs = np.where(zero,0,np.sign(d))
    points = np.flatnonzero(zero)
    intervals = np.flatnonzero(signs[:-1]*signs[1:]<0)
    count = len(points)+len(intervals)
    def sample(i):
        return {"input_data_row":int(source_rows[i]), "p_over_p0":float(p[i]), "uptake_mmol_g":float(n[i])}
    out = {"window_pressure_span":[float(p[0]),float(p[-1])],"window_uptake_span_mmol_g":[float(n.min()),float(n.max())],
           "pressure_read":None, "bracket":[], "unique":count==1,
           "point_matches":len(points),"bracketing_segments":len(intervals),
           "row_basis":"1-based observation in the selected input table, before the BET window mask; not a worksheet address"}
    if count==0:
        above = vm>n.max()
        out.update(status="above_measured_uptake" if above else "below_measured_uptake",
                   nearest=sample(np.argmax(n) if above else np.argmin(n)))
    elif count!=1:
        out["status"]="ambiguous_or_plateau"
    elif len(points):
        i=int(points[0])
        out.update(status="at_measured_point",pressure_read=float(p[i]),bracket=[sample(i)])
    else:
        i=int(intervals[0]); z=(vm-n[i])/(n[i+1]-n[i])
        out.update(status="bracketed", pressure_read=float(p[i]+z*(p[i+1]-p[i])), bracket=[sample(i),sample(i+1)])
    return out
