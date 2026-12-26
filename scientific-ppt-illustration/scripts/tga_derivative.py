# SPDX-License-Identifier: MIT
"""Bind the sign and independent variable of an unsmoothed thermogravimetric derivative."""
import re
from collections import Counter

import numpy as np

# Scales relative to µg, percentage points, seconds, or kelvin DIFFERENCES.
MASS = {"%": ("relative", 1.), "fraction": ("relative", 100.), "kg": ("absolute", 1.e9),
        "g": ("absolute", 1.e6), "mg": ("absolute", 1000.), "µg": ("absolute", 1.)}
COORD = {"s": ("time", 1.), "min": ("time", 60.), "h": ("time", 3600.),
         "K": ("temperature", 1.), "°C": ("temperature", 1.)}
SPELL = {"℃":"°C", "degC":"°C", "° C":"°C", "Celsius":"°C", "Kelvin":"K", "μg":"µg", "ug":"µg",
         "wt.%":"%", "wt%":"%", "wt.% mass":"%", "sec":"s", "second":"s", "seconds":"s",
         "minute":"min", "minutes":"min", "hour":"h", "hours":"h"}


def unit(s, choices):
    if not isinstance(s, str):
        raise ValueError("Provide a textual DTG unit")
    s = s.strip()
    s = SPELL.get(s, s)
    if s not in choices:
        raise ValueError(f"Unsupported DTG unit {s!r}; do not infer a new mass basis or heating rate")
    return s


def annotation(label, choices):
    if not isinstance(label, str) or not label.strip():
        raise ValueError("Supply a nonempty label for the selected DTG source")
    s = label.strip()
    # One terminal unit, not a conversion of whatever quantity is bracketed.
    m = re.search(r"\(([^()]*)\)$|\[([^\[\]]*)\]$|\s/\s*([^/]+)$", s)
    if m:
        return unit(next(a for a in m.groups() if a is not None), choices)
    tokens=s.replace("_"," ").split()
    last=SPELL.get(tokens[-1], tokens[-1]) if tokens else ""
    if last in choices:
        return last
    if re.search(r"[%°⁻/\[\]()]",s):
        raise ValueError(f"Unresolved DTG source unit in {label!r}")
    return None


def bound(role, declarations):
    seen={k:v for k,v in declarations.items() if v is not None}
    if len(set(seen.values()))>1:
        raise ValueError(f"DTG {role} source declarations conflict: {seen}")
    return next(iter(seen.values()),None), list(seen)


def axis(label):
    """Entire sign/formula and rate unit must agree. Lowercase t and uppercase T differ."""
    if not isinstance(label,str) or not label.strip():
        raise ValueError("Supply a DTG axis title")
    s=label.strip().replace("−","-").replace("–","-").replace("⁻¹","^-1").replace("d(m)","dm")
    u=re.search(r"\(([^()]+)\)$|\[([^\[\]]+)\]$",s)
    mu=cu=None
    if u:
        content=(u[1] or u[2]).strip()
        pair=re.fullmatch(r"(.+?)\s*/\s*([^/]+)",content) or re.fullmatch(r"(.+?)[\s·*]+([^\s·*]+?)\^?-1",content)
        if not pair:
            raise ValueError("DTG rate axis requires mass per time or mass per temperature")
        mu,cu=unit(pair[1],MASS),unit(pair[2],COORD)
        s=s[:u.start()].strip()
    formula=re.search(r"([+-]?)\s*d[mw]\s*/\s*d([tT])\s*$",s)
    signs=[];dimension=None
    if formula:
        signs.append("mass_loss" if formula[1]=="-" else "mass_change")
        dimension="time" if formula[2]=="t" else "temperature"
        s=s[:formula.start()].strip()
    text=re.sub(r"[\s-]+","",s).casefold()
    if text in ("masslossrate","weightlossrate","质量损失速率","失重速率","质量损失率"):
        signs.append("mass_loss")
    elif text in ("masschangerate","weightchangerate","质量变化速率","质量变化率"):
        signs.append("mass_change")
    elif text not in ("","dtg","dtgcurve","derivative","differentialthermogravimetry","微商热重","导数","微分热重"):
        raise ValueError("Specify the DTG quantity as dm/dT, −dm/dt, or an unambiguous mass-change/loss rate")
    if len(set(signs))>1 or cu and dimension and COORD[cu][0]!=dimension:
        raise ValueError("DTG title gives conflicting sign, independent variable, or output unit")
    return next(iter(signs),None), dimension, mu, cu


def conditions(job):
    if "mass" not in job or "dtg_axis" not in job:
        raise ValueError("A TGA derivative needs the mass column and dtg_axis; no derivative was performed")
    opts=job.get("dtg",{})
    if not isinstance(opts,dict) or set(opts)-{"coordinate","quantity","mass_unit","coordinate_unit"}:
        raise ValueError("Specify only the measured dtg.coordinate, quantity, mass_unit and coordinate_unit")
    if any(k in job for k in ("heating_rate","heating_rate_K_min","dtg_coordinate","dtg_smoothing")):
        raise ValueError("No inferred heating rate or smoothing; bind dtg.coordinate to a measured column")
    x,m,q=job["x"],job["mass"],opts.get("coordinate",job["x"])
    if any(not isinstance(k,str) or not k.strip() for k in (x,m,q)) or m in (x,q):
        raise ValueError("Select a mass channel distinct from X and the differentiation coordinate")
    mapping=job.get("columns")
    def header(k):
        v=mapping.get(k) if isinstance(mapping,dict) else k
        if not isinstance(v,str) or not v.strip():
            raise ValueError("Bind the physical XLSX header_row or named TGA source headers")
        return v
    mh,qh=header(m),header(q)
    mass_label = mh + " " + (job["titles"][m] if m in job.get("series", []) else "")
    if re.search(r"mass[\s_-]*(?:loss|change|rate)|weight[\s_-]*(?:loss|change|rate)|\bdtg\b|d[mw]/d|失重|质量(?:损失|变化)",mass_label,re.I):
        raise ValueError("Use the remaining mass, not a cumulative loss, difference, or existing derivative")
    if re.search(r"ramp[\s_-]*rate|heating[\s_-]*rate|升温速率|dT/dt",qh,re.I):
        raise ValueError("Use the measured coordinate, not a heating rate")
    source_m,mb=bound("mass",{"source_header":annotation(mh,MASS),
        "plotted_mass_title":annotation(job["titles"][m],MASS) if m in job.get("series",[]) else None,
        "dtg.mass_unit":unit(opts["mass_unit"],MASS) if "mass_unit" in opts else None})
    source_q,qb=bound("coordinate",{"source_header":annotation(qh,COORD),
        "plotted_x_title":annotation(job["axes"][0],COORD) if q==x else None,
        "dtg.coordinate_unit":unit(opts["coordinate_unit"],COORD) if "coordinate_unit" in opts else None})
    if source_q:
        quantity = COORD[source_q][0]
        if (quantity == "time" and re.search(r"temperature|温度", qh, re.I)
                or quantity == "temperature" and re.search(r"elapsed|time|时间", qh, re.I)
                or re.search(r"(?:ln|log(?:10)?)[(\[ ]|inverse|reciprocal|倒数|对数", qh, re.I)):
            raise ValueError("Require raw measured time or temperature; coordinate identity conflicts with its unit")
    if q!=x:
        # Display X remains raw. Never relabel recorded seconds as minutes or
        # Celsius as kelvin when the *derivative* happens to use another column.
        xh=header(x)
        if xh!=job["axes"][0]:
            bound("plotted X",{"source_header":annotation(xh,COORD),"plotted_x_title":annotation(job["axes"][0],COORD)})
    inferred,dimension,outm,outq=axis(job["dtg_axis"])
    requested=opts.get("quantity")
    if "quantity" in opts and requested not in ("mass_change","mass_loss"):
        raise ValueError("dtg.quantity must be mass_change or mass_loss")
    if requested and inferred and requested!=inferred:
        raise ValueError("DTG requested quantity disagrees with the written sign")
    sign=requested or inferred or "mass_change"
    if dimension and (not source_q or COORD[source_q][0]!=dimension):
        raise ValueError("DTG 公式与所选微分坐标不符。请在 dtg.coordinate 中明确指定实测时间或温度列；不会从横轴或升温速率猜测。")
    if outq and (not source_q or COORD[source_q][0]!=COORD[outq][0]):
        raise ValueError("DTG 时间/温度量纲不符：请用 dtg.coordinate 绑定相应的实测列；不猜测升温速率")
    if outm and (not source_m or MASS[source_m][0]!=MASS[outm][0]):
        raise ValueError("DTG mass basis mismatch: absolute mass and percentage need an explicit reference; no normalization inferred")
    if q!=x and not source_q:
        raise ValueError("Declare the unit of the independently selected DTG coordinate")
    outm,outq=outm or source_m,outq or source_q
    factor=(MASS[source_m][1]/MASS[outm][1] if source_m else 1.)*(COORD[outq][1]/COORD[source_q][1] if source_q else 1.)
    return {"mass_field":m,"mass_header":mh,"mass_unit":source_m,"mass_unit_basis":mb,
            "coordinate_field":q,"coordinate_header":qh,"coordinate_unit":source_q,"coordinate_unit_basis":qb,
            "display_x_field":x,"display_axes":[job["axes"][0],job["dtg_axis"]],"quantity":sign,
            "output_mass_unit":outm,"output_coordinate_unit":outq,"signed_scale":-factor if sign=="mass_loss" else factor,
            "method":"First derivative on the measured coordinate in file order; three-point nonuniform interior, one-sided first-order endpoints; no smoothing or heating rate inferred."}


def emit(job,col,graph):
    c=conditions(job);q=col(c["coordinate_field"]);m=col(c["mass_field"])
    if len(q)<2 or not np.isfinite([q,m]).all() or not (np.all(np.diff(q)>0) or np.all(np.diff(q)<0)):
        raise ValueError("DTG requires a strictly monotone measured differentiation coordinate; do not sort or bridge duplicate times/temperatures")
    values=c["signed_scale"]*np.gradient(m-m[0],q-q[0],edge_order=1)
    graph("_dtg",c["display_axes"],col(job["x"]),{"Derivative":values},legend="hide")
    return {"dtg_conditions":{**c,"rows":len(q),"coordinate_order":"increasing" if q[-1]>q[0] else "decreasing"}}


def prepare(job,path,names,data):
    """Resolve selected XLSX headers and native % cells without mutating a cached input."""
    if path.suffix.lower()!=".xlsx":
        return job,data,None
    from eis_units import positional_headers
    from openpyxl import load_workbook
    from workbook_percent import read_percent
    mapping=job.get("columns")
    if mapping is not None:
        headers=positional_headers(job,path,technique="DTG")
        if headers is None:
            raise ValueError("Specify the physical header_row for positional TGA workbook readings")
        options={**job,"columns":headers}
    else:
        options=job
    c=conditions(options)
    mass=c["mass_field"]
    fields=list(dict.fromkeys((job["x"],c["coordinate_field"],mass)))
    if any(names.count(k)!=1 for k in fields):
        raise ValueError("Ambiguous TGA worksheet fields")
    physical=[mapping[k] if mapping is not None else names.index(k)+1 for k in fields]
    first=job["rows"][0] if mapping is not None else job.get("header_row",1)+1
    last=first+len(data)-1
    book=load_workbook(path,read_only=True,data_only=True)
    counts=Counter();new=data
    try:
        sheet=book[job.get("sheet",book.sheetnames[0])]
        for i,row in enumerate(sheet.iter_rows(min_row=first,max_row=last,min_col=min(physical),max_col=max(physical))):
            for k,j in zip(fields,physical):
                cell=row[j-min(physical)];src=data[i,names.index(k)]
                if isinstance(cell.value,bool) or cell.value is None or float(cell.value)!=src:
                    raise ValueError("Selected DTG reading disagrees with its frozen worksheet cell")
                raw=str(cell.value)
                ev=read_percent({"status":"read","raw":raw,"value":raw},cell,("fraction","0.01","%"))
                if ev["status"]!="read":
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: unverified native percent scale")
                basis=ev["excel_percent"]["basis"]
                if basis in ("stored_fraction_as_percent","stored_numeric_literal_percent") and (k!=mass or c["mass_unit"] not in ("%","fraction")):
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: Excel percentage format conflicts with DTG source units")
                if k!=mass:continue
                counts[basis]+=1
                if basis=="stored_numeric_literal_percent" and c["mass_unit"]=="fraction":
                    raise ValueError("A literal percentage-point suffix is not a stored mass fraction")
                if basis=="stored_fraction_as_percent" and c["mass_unit"]=="%":
                    if new is data:new=data.copy()
                    new[i,names.index(k)]=float(ev["value"])
        if sum(counts.values())!=len(data):
            raise ValueError("Missing physical DTG mass readings")
        return options,new,{"sheet":sheet.title,"rows":[first,last],"mass_column":physical[fields.index(mass)],
                            "mass_storage":dict(counts),"scope":"Selected saved mass values only; no formula recalculation; other channels and input unchanged."}
    finally:
        book.close()
