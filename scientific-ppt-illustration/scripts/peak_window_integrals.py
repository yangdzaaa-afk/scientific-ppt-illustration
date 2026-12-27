# SPDX-License-Identifier: MIT
"""Measured LC/NMR window integrals; no automatic peak fitting, phasing or baseline selection."""
import math
import re
import numpy as np

DEFAULT = "provided_corrected"


def source_job(job, path, cfg, names, nrows):
    if {"baseline","baseline_column","regions","standard_mmol"} & cfg.keys():
        raise ValueError("Put each peak-integration window and baseline on its own job")
    if path.suffix.lower()!=".xlsx" or "regions" not in job:
        return job
    mapping=job.get("columns")
    result=job
    if isinstance(mapping,dict):
        from eis_units import positional_headers
        h=positional_headers(job,path,technique="Peak integration")
        if h is None and (job.get("baseline")=="column" or "baseline_column" in job):
            raise ValueError("For a supplied workbook baseline, bind the physical header_row of the selected signal and blank")
        if h is not None:
            result={**job,"columns":h}
    # A mixed numeric percentage mask can scale a signal relative to its blank.
    # This workflow does not format Excel percentages or infer intensity units.
    # Reject hidden/ambiguous scaling only on bound readings, never the QC sheet.
    from openpyxl import load_workbook
    from workbook_percent import _possible_format_override
    fields=[job["x"],job["y"]]+([job["baseline_column"]] if isinstance(job.get("baseline_column"),str) else [])
    if any(names.count(k)!=1 for k in fields):
        raise ValueError("Missing or ambiguous peak/blank worksheet field")
    cols=[mapping[k] if mapping is not None else names.index(k)+1 for k in fields]
    first=job["rows"][0] if mapping is not None else job.get("header_row",1)+1
    book=load_workbook(path,read_only=True,data_only=True)
    try:
        sheet=book[job.get("sheet",book.sheetnames[0])]
        for row in sheet.iter_rows(min_row=first,max_row=first+nrows-1,min_col=min(cols),max_col=max(cols)):
            for i in cols:
                cell=row[i-min(cols)]
                if "%" in (cell.number_format or "") or _possible_format_override(cell):
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: provide the peak/blank readings in explicit numeric units, not an Excel percent display")
    finally:
        book.close()
    return result


def _unit(label):
    """Recognize explicit unit declarations, not automatic conversions or guessed magnitudes."""
    if label is None:return None
    if not isinstance(label,str) or not label.strip():
        raise ValueError("Expected textual peak-source headers")
    s=label.strip().replace("μ","µ")
    m=re.search(r"\(([^()]+)\)$|\[([^\[\]]+)\]$",s)
    if m:
        u=(m[1] or m[2]).strip()
    else:
        m=re.search(r"(?:^|[/_\s])((?:[munµkM]?V|m?AU|ppm|[kM]?Hz|ms|s|min|h|seconds?|minutes?|hours?|m/z|a\.u\.|counts?|cps))\s*$",s)
        if not m:return None
        u=m[1]
    return {"seconds":"s","second":"s","minutes":"min","minute":"min","hours":"h","hour":"h",
            "counts":"count","a. u.":"a.u."}.get(u,u)


def _agree(which, *units):
    known={v for v in units if v is not None}
    if len(known)>1:
        raise ValueError(f"Peak integration {which} units disagree: {sorted(known)}; use consistent source, blank and displayed units")
    return next(iter(known),None)


_DONE = re.compile(
    r"(?<![a-z])(?:baseline[- ]?(?:corrected|subtracted)|blank[- ]?subtracted)(?![a-z])"
    r"|(?:已(?:经)?(?:扣除?|减去)了?(?:基线|空白)|(?:基线|空白)已(?:经)?(?:扣除|校正)|基线校正后)", re.I)
_NEGATED = re.compile(r"(?:\b(?:not(?: yet)?|never|non|without)[ -]*|(?:尚未|未经|没有|未))$", re.I)


def _corrected_heading(label):
    if not isinstance(label, str):
        return False
    label = re.sub("[‐‑–]", "-", label)
    return any(not _NEGATED.search(label[:m.start()]) for m in _DONE.finditer(label))


def _binding(job,axes):
    baseline=job.get("baseline",DEFAULT)
    if baseline not in (DEFAULT,"zero","column","endpoints"):
        raise ValueError("Use a provided corrected trace, zero, a selected column or per-window endpoints; no automatic/polynomial baseline is inferred")
    if ("baseline_column" in job)!=(baseline=="column"):
        raise ValueError("baseline_column must be selected explicitly with baseline='column'")
    if {"baseline_windows","baseline_degree","integration_baseline","baseline_source","baseline_x","smoothing","phase_correction"} & job.keys():
        raise ValueError("Window integrals do not perform background fits, smoothing or phase correction")
    fields=[job["x"],job["y"]]+([job["baseline_column"]] if baseline=="column" else [])
    if any(not isinstance(v,str) or not v.strip() for v in fields) or len(set(fields))!=len(fields):
        raise ValueError("Select distinct coordinate, measured signal and blank columns")
    mapping=job.get("columns")
    heads=[mapping.get(v) if isinstance(mapping,dict) else v for v in fields]
    if (isinstance(mapping,dict) and any(v is None for v in heads)) or len(set(heads))!=len(heads):
        raise ValueError("Ambiguous physical integration columns")
    heads=[None if type(h) is int else h for h in heads]
    if baseline in ("column", "endpoints"):
        if _corrected_heading(heads[1]):
            raise ValueError(f"Selected source signal {heads[1]!r} declares prior baseline/blank correction. "
                             "Cannot distinguish a second correction from repeating the first; "
                             "bind the raw signal or integrate the supplied corrected trace without another subtraction.")
        if re.search(r"baseline[- ]?(?:corrected|subtracted)|blank[- ]?subtracted|(?:已扣|扣除)基线", axes[1], re.I):
            raise ValueError("Integration corrects the areas, not the displayed raw source curve; choose an unambiguous raw signal title")
    xu=_agree("coordinate",_unit(heads[0]),_unit(axes[0]))
    yu=_agree("signal/blank",_unit(heads[1]),_unit(axes[1]),_unit(heads[2]) if len(heads)>2 else None)
    return {"baseline":baseline,"coordinate_field":fields[0],"signal_field":fields[1],
            "coordinate_header":heads[0],"signal_header":heads[1],"coordinate_unit":xu,"signal_unit":yu,
            "baseline_field":fields[2] if len(fields)>2 else None,"baseline_header":heads[2] if len(heads)>2 else None,
            "scope":"Signed trapezoidal areas in the supplied coordinate and signal units; raw source trace is plotted. No automatic baseline, peak/compound assignment, calibration, recovery or phase correction."}


def _positive(v):
    if type(v) not in (float,int) or not math.isfinite(v) or v<=0:
        raise ValueError("Use positive finite numeric standard amount/nuclear weights, not a logical value")
    return v


def integrate(job,col,axes,graph):
    if "standard" in job and (job["mode"]!="nmr" or "regions" not in job):
        raise ValueError("Internal-standard nuclear counts apply only to NMR regions")
    if "regions" not in job:
        if {"baseline","baseline_column","nuclei","standard_mmol"} & job.keys():
            raise ValueError("Declare the integration regions; baseline or quantitation options are not raw-plot operations")
        return {}
    regions=job["regions"]
    if not isinstance(regions,dict) or not regions or any(not isinstance(k,str) or not k.strip() for k in regions):
        raise ValueError("Supply named, nonempty integration regions")
    if "standard" not in job and {"nuclei","standard_mmol"} & job.keys():
        raise ValueError("Select the NMR standard region before requesting quantitation")
    c=_binding(job,axes);mode=c["baseline"]
    x=col(job["x"]);y=col(job["y"])
    if len(x)<2 or not (np.all(np.diff(x)>0) or np.all(np.diff(x)<0)):
        raise ValueError("Require a strictly monotone peak coordinate without duplicate readings")
    order=np.arange(len(x)) if x[0]<x[-1] else np.arange(len(x)-1,-1,-1)
    xp=x[order];yp=y[order];blank=col(job["baseline_column"])[order] if mode=="column" else None
    integral=lambda values,steps:float(np.dot((values[:-1]+values[1:])*0.5,steps))
    areas={};evidence={}
    for name,win in regions.items():
        if (not isinstance(win,(list,tuple)) or len(win)!=2 or
                any(type(v) not in (int,float) or not math.isfinite(v) for v in win) or not xp[0]<=win[0]<win[1]<=xp[-1]):
            raise ValueError("Region out of range or not two finite increasing coordinates")
        lo,hi=win
        left=int(np.searchsorted(xp,lo,side="right"))-1
        right=int(np.searchsorted(xp,hi,side="left"))
        xx=xp[left:right+1];yy=yp[left:right+1]
        t=np.r_[lo,xx[(xx>lo)&(xx<hi)],hi];dx=np.diff(t)
        # Preserve small peaks on large detector offsets; subtract an explicit
        # blank on aligned source rows BEFORE interpolating the cut boundaries.
        delta=np.interp(t,xx,yy-yy[0]);raw_area=math.fsum((yy[0]*(hi-lo),integral(delta,dx)))
        if mode=="column":
            bg=blank[left:right+1];bb=np.interp(t,xx,bg-bg[0])
            edge_base=[float(bg[0]+bb[i]) for i in (0,-1)]
            base_area=math.fsum((bg[0]*(hi-lo),integral(bb,dx)))
            area=integral(np.interp(t,xx,yy-bg),dx)
        elif mode=="endpoints":
            chord=delta[0]+(delta[-1]-delta[0])*(t-lo)/(hi-lo)
            edge_base=[float(yy[0]+delta[i]) for i in (0,-1)]
            base_area=math.fsum((yy[0]*(hi-lo),integral(chord,dx)))
            area=integral(delta-chord,dx)
        else:
            edge_base=[0.,0.];base_area=0.;area=raw_area
        if not all(math.isfinite(v) for v in [area,raw_area,base_area,*edge_base]):
            raise ValueError("Unrepresentable integration result; explicitly rescale the measured units")
        first=int(np.searchsorted(xp,lo,side="left"));end=int(np.searchsorted(xp,hi,side="right"))
        n=end-first
        # Without a pair of actual in-window readings the numerical interpolant
        # still exists, but no measured segment supports a peak area or amount.
        status="sampled" if n>=2 else "one_sample_interpolated" if n==1 else "interpolation_only"
        rows=lambda inds:[int(order[i])+1 for i in inds]
        areas[name]=area if n>=2 else None
        evidence[name]={"range":[lo,hi],"status":status,"observations":n,
                        "interior_observations":int(np.count_nonzero((xx>lo)&(xx<hi))),
                        "largest_source_step":float(np.max(np.diff(xx))),
                        "measured_row_span":sorted(rows((first,end-1))) if n else [],
                        "boundary_rows":[rows([left] if lo==xx[0] else [left,left+1]),
                                         rows([right] if hi==xx[-1] else [right-1,right])],
                        "raw_area":raw_area,"baseline_area":base_area,"baseline_at_bounds":edge_base,
                        "piecewise_linear_area":area}
    r={"integrals":areas,"integration":{**c,"regions":evidence,
       "row_basis":"1-based observation in the selected source table, before ordering. Edges use local linear interpolation, no extrapolation; sampling is not peak identification."}}
    if "standard" not in job:return r
    standard=job["standard"];bounds=sorted(regions.values());weights=job.get("nuclei")
    if standard not in areas or len(areas)<2 or any(a[1]>b[0] for a,b in zip(bounds,bounds[1:])):
        raise ValueError("Give a standard and distinct non-overlapping analyte regions")
    if not isinstance(weights,dict) or set(weights)!=set(areas):
        raise ValueError("Bind one declared nuclear weight to each selected NMR region")
    weights={k:_positive(v) for k,v in weights.items()};known=_positive(job.get("standard_mmol"))
    lacking=[k for k,v in areas.items() if v is None]
    if lacking:
        return {**r,"quantitation_status":"withheld_insufficient_measurements","unsupported_regions":lacking}
    if any(v<=0 for v in areas.values()):
        raise ValueError("Positive baseline-corrected NMR reference and analyte areas required")
    amounts={k:(v/weights[k])*(known/(areas[standard]/weights[standard])) for k,v in areas.items()}
    r.update(quantitation_status="reported",amount_mmol=amounts)
    graph("_quantity",["Region","Amount (mmol)"],np.arange(1,len(areas)+1),{"Amount":list(amounts.values())},["column"],
          drawing={"categories":list(areas)},legend="hide")
    return r
