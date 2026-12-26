# SPDX-License-Identifier: MIT
"""Sampled XPS maxima on explicitly identified binding-energy axes, not fitted centers."""
from bisect import bisect_left, bisect_right
from decimal import Decimal
import math
import re
import unicodedata
import numpy as np

ROLE = r"(?:binding[\s_-]*energy|B\.?E\.?|结合能|束缚能)"
GENERIC = r"(?:energy|E|能量)"
AMBIGUOUS = {"energy_offset_eV","energy_offsets_eV","energy_shift_eV","reference_eV","zero_shift",
             "charge_correction_eV","align","alignment","calibration","energy_calibration","charge_correction"}


def physical(job, key):
    cols=job.get("columns")
    return cols.get(key) if isinstance(cols,dict) else key


def _role(value):
    return isinstance(value,str) and bool(re.search(r"binding[\s_-]*energy|结合能|束缚能|(?<![A-Za-z])BE(?![A-Za-z])",value,re.I))


def candidate(job):
    if "technique" in job and str(job["technique"]).casefold()!="xps" and "xps_energy" not in job:
        return False
    axes=job.get("axes");y=axes[1] if isinstance(axes,list) and len(axes)==2 else None
    return job.get("mode")=="peak_track" and ("xps_energy" in job or str(job.get("technique","")).casefold()=="xps"
            or _role(physical(job,job.get("x"))) or _role(y))


def source_job(job, path):
    if "technique" in job and str(job["technique"]).casefold()!="xps" and "xps_energy" not in job:
        return job
    if path.suffix.lower()==".xlsx" and isinstance(job.get("columns"),dict):
        from eis_units import positional_headers
        h=positional_headers(job,path,technique="Peak position")
        if h is None:
            if candidate(job):raise ValueError("For positional XPS readings specify the actual worksheet header_row")
        else:return {**job,"columns":h}
    return job


def check_workbook(job,path,names,data):
    return check_workbook_fields(job,path,names,data,[job["x"],*job["series"]])


def check_workbook_fields(job,path,names,data,fields):
    """Inspect numerical storage on the physically selected columns only; never rescale."""
    if path.suffix.lower()!=".xlsx":return
    from openpyxl import load_workbook
    from workbook_percent import read_percent
    mapping=job.get("columns")
    if any(names.count(k)!=1 for k in fields):
        raise ValueError("Select unique physical XPS source columns")
    ix=[names.index(k) for k in fields];cols=[mapping[k] if mapping is not None else i+1 for k,i in zip(fields,ix)]
    first=job["rows"][0] if mapping is not None else job.get("header_row",1)+1;start=min(cols)
    book=load_workbook(path,read_only=True,data_only=True)
    try:
        sheet=book[job.get("sheet",book.sheetnames[0])]
        for i,row in enumerate(sheet.iter_rows(min_row=first,max_row=first+len(data)-1,min_col=start,max_col=max(cols))):
            for col,j in zip(cols,ix):
                cell=row[col-start];raw=str(cell.value)
                if float(cell.value)!=data[i,j]:raise ValueError("Frozen XPS cell disagrees with the selected numeric table")
                item=read_percent({"status":"read","raw":raw,"value":raw},cell,("fraction","1","ratio"))
                if item["status"]!="read" or item["excel_percent"]["basis"] not in ("stored_numeric","text_value_no_numeric_percent_scaling"):
                    raise ValueError(f"{sheet.title}!{cell.coordinate}: supply verified numeric binding energies and measurements, not a percent/scaled/ambiguous Excel display")
    finally:
        book.close()


def _num(v):
    if type(v) not in (float,int) or not math.isfinite(v):raise ValueError("Use finite numeric XPS energy values or conditions (not booleans)")
    return float(v)


def _label(v):
    if not isinstance(v,str) or not v.strip():raise ValueError("Give named physical XPS columns")
    return unicodedata.normalize("NFKC",v).strip()


def _energy_header(text, *, quantity=False, output=False):
    s=_label(text)
    role=r"(?:(?:measured|reported|sampled)\s+|实测|报告的?)?"+ROLE+(r"(?:\s*(?:peak\s*)?position|峰位)?" if output else "")
    unit=r"\s*(?:\(\s*eV\s*\)|\[\s*eV\s*\]|[_/\s]+eV)"
    if re.fullmatch("(?i:"+role+")"+unit,s):return "source_header" if not output else "trajectory_title"
    if quantity and (re.fullmatch("(?i:"+GENERIC+")"+unit,s) or re.fullmatch(r"(?i:E|energy|x|能量)",s)):
        return "explicit_binding_energy_eV_for_generic_column"
    if output and re.fullmatch(r"(?i:(?:peak\s*)?position|峰位)"+unit,s):return "trajectory_title"
    raise ValueError("XPS 峰位需要明确的结合能 eV 原列与峰位纵轴；不把动能、keV、光子能量或不明能量列当作结合能。")


def _intensity(text, *, measured=True):
    s=_label(text)
    from xps_energy_provenance import measured_ordinate
    measured_ordinate(s)
    if measured and re.search(r"(?:^|[^A-Za-z])(?:fit(?:ted)?|envelope|baseline|background|model)(?:$|[^A-Za-z])|拟合|包络|背景|基线",s,re.I):
        raise ValueError("Select measured XPS spectra, not a fitted envelope, model or background")
    # Preserve exponent vs subscript, and the distinction between counts^-1 and
    # count s^-1. Only unambiguous counts or counts-per-second spellings alias.
    raw=text.strip().replace("（","(").replace("）",")").replace("［","[").replace("］","]").replace("⁻¹","^-1").replace("−","-")
    m=re.search(r"\(([^()]+)\)$|\[([^\[\]]+)\]$",raw)
    u=(m[1] or m[2]).strip() if m else None
    if not m:
        end=re.search(r"(?:^|[\s_/])((?:counts?|cts|cps)(?:\s*/\s*s(?:ec(?:ond)?)?|[\s·*]+s\^?-1|\s+per\s+second)?)$",raw,re.I)
        if end:u=end[1]
    if u is None:return None
    if u.casefold()=="cps" or re.fullmatch(r"(?:counts?|cts)\s*(?:/\s*s(?:ec(?:ond)?)?|[\s·*]+s\s*\^?-1|per\s+second)",u,re.I):
        return "cps"
    return "counts" if u.casefold() in {"count","counts","cts"} else u


def settings(job):
    if str(job.get("technique","XPS")).casefold()!="xps" or AMBIGUOUS.intersection(job):
        raise ValueError("只在 xps_energy 中给带符号的加性偏移与窗口坐标系；不推测电荷校正、校准方向或化学态。")
    opts=job.get("xps_energy",{})
    if not isinstance(opts,dict) or set(opts)-{"expected_series_headers","source_state","source_reference_label","offsets_eV","offset_eV","window_basis","source_reference_eV","compare_to","source_quantity","include_spectra","intensity_axis","reverse_display"}:
        raise ValueError("Unsupported or ambiguous XPS peak comparison option")
    if "source_quantity" in opts and opts["source_quantity"]!="binding_energy_eV":raise ValueError("Only declared binding_energy_eV source coordinates are supported")
    xname=job["x"];header=physical(job,xname)
    from xps_energy_provenance import source
    core,history=source(header,job,opts)
    basis=_energy_header(core,quantity="source_quantity" in opts)
    axes=job.get("axes")
    if not isinstance(axes,list) or len(axes)!=2 or _role(axes[0]):
        raise ValueError("Peak trajectory X is the supplied sample condition; Y is the sampled binding-energy position")
    _energy_header(axes[1],output=True)
    keys=job.get("series")
    if (not isinstance(keys,list) or len(keys)<2 or any(not isinstance(k,str) or not k.strip() for k in keys)
            or len(set(keys))!=len(keys) or xname in keys or "xps_comparison" in keys):
        raise ValueError("Select two or more distinct measured spectra on the shared binding-energy column")
    heads=[physical(job,k) for k in keys]
    if len(set([header,*heads]))!=len(keys)+1:raise ValueError("XPS comparison cannot reuse the energy/measurement column identities")
    t=job.get("conditions");win=job.get("window")
    if not isinstance(t,list) or len(t)!=len(keys):raise ValueError("Supply exactly one condition per named measured spectrum")
    t=[_num(v) for v in t]
    if not isinstance(win,list) or len(win)!=2 or not _num(win[0])<_num(win[1]):raise ValueError("Supply an ordered finite measured peak window")
    if "offset_eV" in opts and "offsets_eV" in opts:raise ValueError("Do not mix global and per-spectrum offsets")
    declared="offset_eV" in opts or "offsets_eV" in opts
    if "offsets_eV" in opts:
        mapping=opts["offsets_eV"]
        if not isinstance(mapping,dict) or set(mapping)!=set(keys):raise ValueError("Map every selected spectrum to its explicit signed additive eV offset; omit none")
        offsets={k:_num(mapping[k]) for k in keys}
    else:offsets=dict.fromkeys(keys,_num(opts.get("offset_eV",0)))
    if history["source_state"]=="already_corrected" and any(offsets.values()):
        raise ValueError("Already-corrected XPS binding energy cannot be shifted a second time in this plot-only comparison; select a verified raw energy column or keep the measured corrected axis unchanged")
    frame=opts.get("window_basis","source")
    if frame not in ("source","reported") or (any(offsets.values()) and "window_basis" not in opts):
        raise ValueError("An explicit XPS offset requires window_basis = source or reported; do not guess which peak lies inside")
    ref_values=[_num(o["source_reference_eV"]) for o in (job,opts) if "source_reference_eV" in o]
    if history["header_reference_eV"] is not None:ref_values.append(history["header_reference_eV"])
    from xps_energy_provenance import series_roles
    units,series_refs,reference=series_roles(keys,heads,opts,history,ref_values)
    ref=opts.get("compare_to")
    if "compare_to" in opts and ref not in keys:raise ValueError("Compare only with an explicitly named measured spectrum")
    overlay=opts.get("include_spectra",False);reverse=opts.get("reverse_display",job.get("reverse_x",True))
    if (type(overlay) is not bool or type(reverse) is not bool or
        "reverse_x" in job and (type(job["reverse_x"]) is not bool or reverse!=job["reverse_x"]) or
        not overlay and ({"reverse_display","intensity_axis"} & opts.keys() or "reverse_x" in job)):
        raise ValueError("Spectral reverse display applies only to the requested spectral panel, never its source data or the condition axis")
    title=None
    if overlay:
        title=_label(opts.get("intensity_axis"))
        combined={v for v in [*units.values(),_intensity(title)] if v is not None}
        if len(combined)>1:raise ValueError("Overlay observed spectra only with a consistent ordinate unit; no intensity normalization is implied")
    return {**history,"source_field":xname,"source_header":header,"source_quantity_basis":basis,"series":keys,
            "series_headers":dict(zip(keys,heads)),"series_intensity_units":units,"series_reference_evidence":series_refs,"technique_basis":"declared_XPS" if str(job.get("technique","")).casefold()=="xps" else "binding_energy_comparison; acquisition method not independently established","conditions":t,"window_eV":list(win),"window_basis":frame,
            "offsets_eV":offsets,"offset_declared":declared,"source_reference_eV":reference,
            "compare_to":ref,"overlay":overlay,"reverse_display":reverse if overlay else None,"intensity_axis":title}


def track(job,col,graph,graphs):
    c=settings(job);x=col(c["source_field"]);lo,hi=c["window_eV"]
    if len(x)<3 or not np.isfinite(x).all() or not (np.all(np.diff(x)>0) or np.all(np.diff(x)<0)):raise ValueError("Require strictly monotone measured XPS binding energies in acquisition order")
    positions={};details={};all_x=[];all_y=[]
    ascending=x[-1]>x[0]
    increasing=x if ascending else x[::-1]
    dec=lambda v:Decimal(str(float(v)))
    for key in c["series"]:
        y=col(key)
        if y.shape!=x.shape or not np.isfinite(y).all():
            raise ValueError("Measured XPS counts and binding energy must share the same finite source rows")
        if c["series_intensity_units"][key] in ("counts","cps") and np.any(y<0):
            raise ValueError("Explicit raw counts/count rates cannot be negative; identify corrected intensities separately")
        offset=c["offsets_eV"][key];reported=x if offset==0 else x+offset
        if not np.isfinite(reported).all() or not (np.all(np.diff(reported)>0) or np.all(np.diff(reported)<0)):
            raise ValueError("Unrepresentable XPS shift would lose measured energy coordinates")
        if offset and np.any(reported==x):
            raise ValueError("A requested XPS energy shift is below the representable precision of the output column")
        # Translate the TWO requested bounds into source coordinates, not the
        # data into a new sampling grid. Compare round-trip decimal readings at
        # the boundary (binary64 .1+.2 can round past the declared .3).
        shift=dec(offset) if c["window_basis"]=="reported" else Decimal(0)
        lower,upper=dec(lo)-shift,dec(hi)-shift
        if not dec(increasing[0])<=lower<upper<=dec(increasing[-1]):
            raise ValueError(f"{key}: window outside measured XPS coverage in its declared coordinates")
        start=bisect_left(increasing,lower,key=dec);end=bisect_right(increasing,upper,key=dec)
        rows=np.arange(start,end) if ascending else np.arange(len(x)-end,len(x)-start)
        if len(rows)<3:raise ValueError(f"{key}: need at least three measured energies in the selected window")
        winners=rows[y[rows]==y[rows].max()]
        if len(winners)!=1 or winners[0] in (rows[0],rows[-1]):raise ValueError(f"{key}: tied or boundary maximum; cannot claim a unique interior XPS comparison")
        i=int(winners[0]);pos=float(reported[i]);positions[key]=pos
        details[key]={"input_data_row":i+1,"condition":c["conditions"][len(details)],"source_energy_eV":float(x[i]),**({"raw_energy_eV":float(x[i])} if c["source_state"]!="already_corrected" else {}),"offset_eV":offset,
                      "reported_energy_eV":pos,"measured_intensity":float(y[i]),"included_rows":len(rows),
                      "included_source_row_span":[int(rows[0])+1,int(rows[-1])+1]}
        if c["overlay"]:all_x.append(reported);all_y.append(y)
    if ref:=c["compare_to"]:
        for k in details:
            details[k]["delta_vs_reference_series_eV"]=positions[k]-positions[ref]
    graph("",job["axes"],c["conditions"],{"Position":list(positions.values())},["line_symbol"],legend="hide")
    if c["overlay"]:
        shared=len(set(c["offsets_eV"].values()))==1
        hs=["BE"] if shared else [];cols=[all_x[0]] if shared else [];curves=[]
        for i,(key,energy,y) in enumerate(zip(c["series"],all_x,all_y),1):
            ex,iy="BE" if shared else "BE"+str(i),"Measured"+str(i)
            if not shared:hs.append(ex);cols.append(energy)
            hs.append(iy);cols.append(y);curves.append({"x":ex,"y":iy,"name":key,"kind":"line"})
        xt="Reported binding energy (eV)" if any(c["offsets_eV"].values()) else "Binding energy (eV)"
        if c["source_state"]=="already_corrected":
            xt=c["source_header"] if c["source_state_evidence"].get("source_header") else "Corrected binding energy (eV)"
        graphs.append(("_spectra",hs,np.column_stack(cols),dict(axes=[xt,c["intensity_axis"]],curves=curves,reverse_x=c["reverse_display"],legend="auto")))
    return {**positions,"xps_comparison":{**c,"peaks":details,"source_order":"ascending" if x[-1]>x[0] else "descending",
        "definition":"E_reported = E_source + declared offset for that spectrum. Source reference is metadata only; signed differences are sample minus selected reference spectrum. Sampled interior maxima, not fitted centers, calibration verification or chemical-state assignments."}}
