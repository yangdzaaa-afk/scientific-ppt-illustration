# SPDX-License-Identifier: MIT
"""Resolve proved voltage units for raw CV/LSV plots; never convert electrode references or currents."""
import csv
from copy import deepcopy
import hashlib
from pathlib import Path
import re

from rrde_potential import _label, _unit, _VOLT, _SCALE

RAW={".csv",".tsv",".txt",".xlsx"}
WORDS=r"(?:微伏(?:特)?|毫伏(?:特)?|伏(?:特)?|[µμu]?V|mV|microvolts?|millivolts?|volts?)"
def canonical(word):
    token=word.strip()
    return {"伏":"V","伏特":"V","毫伏":"mV","毫伏特":"mV","微伏":"µV","微伏特":"µV"}.get(token) or _unit(token)

def raw_technique(path,request):
    if Path(path).suffix.lower() not in RAW:return None
    if not re.search(r"绘|画|作图|plot|graph",request,re.I) or re.search(r"变异系数|交叉验证|coefficient of variation|cross[- ]validation",request,re.I):return None
    found={q for q,r in (("CV",r"(?<![A-Za-z])CV(?![A-Za-z])|循环伏安"),("LSV",r"(?<![A-Za-z])LSV(?![A-Za-z])|线性扫描伏安"),("GITT",r"(?<![A-Za-z])GITT(?![A-Za-z])|恒流间歇滴定"),("Tafel",r"(?<![A-Za-z])Tafel(?![A-Za-z])|塔菲尔"),("EIS",r"(?<![A-Za-z])Nyquist(?![A-Za-z])|奈奎斯特")) if re.search(r,request,re.I)}
    return "/".join(sorted(found)) if found else None

# An explicit plot request may rule out postprocessing. Never turn a prohibition
# on calculation into consent to draw, or silently perform an implied conversion.
def scan_plot_context(text):
    return bool(re.search(r"循环伏安|线性扫描伏安|\b(?:cyclic voltammetry|linear sweep voltammetry)\b|(?<![A-Za-z])(?:CV|LSV)(?![A-Za-z])",text,re.I)
                and not re.search(r"变异系数|交叉验证|coefficient of variation|cross[- ]validation",text,re.I))

def excludes_processing(clause):
    operation=r"(?:iR\s*补偿|参比(?:电极)?(?:换算|转换))"
    return bool(re.fullmatch(r"\s*(?:请)?(?:不做|不作|不进行|不执行|不(?:要|用|必)|无需)\s*"
                             +operation+r"(?:\s*(?:或|和|及|、)\s*"+operation+r")*\s*",clause,re.I))

# Remove just an explicit voltage-unit change, not a neighbouring reference,
# current or calibration instruction. Preserve contradictions and prohibitions.
_CHANGE=re.compile(rf"(?:(?:将|把)\s*)?(?:(?:横轴|[Xx]轴|电位|电压)\s*)?(?:从\s*)?(?:{WORDS}\s*)?(?:换算|折算|转换|改|转)(?:为|成|到)\s*({WORDS})(?![A-Za-z])",re.I)
_DIRECT=re.compile(rf"(?:横轴|[Xx]\s*轴|电位|电压)\s*(?:的?单位)?\s*(?:(?:统一)?(?:使用|采用|显示为|标为|设为|改为|用|为|以|按|[：:=]))\s*({WORDS})(?![A-Za-z])",re.I)
def requested(request):
    values=set()
    for pat in (_CHANGE,_DIRECT):
        for m in pat.finditer(request):
            if re.search(r"(?:不(?:要|用|必|做|再)?|无需|勿)\s*$",request[:m.start()]):continue
            values.add(canonical(m[1]))
    # A full scientific axis name may follow the directive instead of a bare unit.
    for m in re.finditer(r"(?:横轴|[Xx]\s*轴|电位|电压)\s*(?:的?单位)?\s*(?:(?:一般|默认)?(?:使用|采用|显示为|标为|设为|改为|用|为|是|以|按|[：:=]))\s*([^,，。;；]+)",request,re.I):
        arg=m[1].strip(" “‘’”“\"'")
        if re.search(r"(?:不(?:要|用|必|做|再)?|无需|勿)\s*$",request[:m.start()]):continue
        if _CHANGE.search(arg):continue
        # "伏V" and "毫伏mV" are one, not two physical units.
        if re.match(r"^(?:伏(?:特)?\s*V|毫伏(?:特)?\s*mV|微伏(?:特)?\s*[µμu]V)(?![A-Za-z])",arg,re.I):
            values.add("mV" if arg.startswith("毫") else "µV" if arg.startswith("微") else "V")
        elif _VOLT.search(arg):
            u,_=_label(arg)
            if u:values.add(u)
        elif re.match(r"^(?:微伏|毫伏|伏)(?:特)?",arg):values.add(canonical(re.match(r"^(?:微伏|毫伏|伏)(?:特)?",arg)[0]))
    if re.search(r"(?:不用|不要(?:使用)?|不使用)\s*(?:毫伏(?:特)?|mV)(?![A-Za-z])",request):
        if "mV" in values:raise ValueError("The request both requires and excludes mV")
        if not values:values.add("V")
    if len(values)>1:raise ValueError("Conflicting requested display voltage units; give one of V, mV or µV")
    return next(iter(values),None)
def allow_unit_phrase(request):
    return _CHANGE.sub("（同参比电压单位显示）",request)

def selected(path,item,*,include_yerr=False):
    """Only read the requested header row(s), never use curve/series display aliases as physical evidence."""
    from contextlib import ExitStack
    from itertools import islice
    from origin_algorithms import resolve_strict_col_index,match_sheet_name
    xlsx=path.suffix.lower()==".xlsx";specs=item.get("curves")
    with ExitStack() as st:
        if xlsx:
            import openpyxl
            book=openpyxl.load_workbook(path,read_only=True,data_only=True);st.callback(book.close)
        cache={}
        def header(s):
            h=s.get("header_row",item.get("header_row",1));sheet=s.get("sheet",item.get("sheet"))
            if type(h)!=int or h<1:raise ValueError("Use a real one-based header row for polarization measurements")
            if xlsx:
                if sheet is None and len(book.sheetnames)!=1:raise ValueError("Select the source worksheet for each polarization trace")
                name=match_sheet_name(book.sheetnames,0 if sheet is None else sheet)
            else:
                if sheet is not None:raise ValueError("Text tables do not have worksheets")
                name=None
            if (name,h) not in cache:
                if xlsx:row=next(book[name].iter_rows(min_row=h,max_row=h,values_only=True),())
                else:
                    with path.open(encoding=item.get("encoding","utf-8-sig"),newline="") as f:
                        row=next(islice(csv.reader(f,delimiter=item.get("delimiter","\t" if path.suffix.lower() in {".txt",".tsv"} else ",")),h-1,h),())
                cache[name,h]=["" if v is None else str(v) for v in row]
            return cache[name,h]
        if specs is None:
            h=header({});return [(h[0],y,None) if include_yerr else (h[0],y) for y in h[1:]]
        if not isinstance(specs,list) or not specs or len(specs)>256:raise ValueError("Select 1–256 explicit polarization traces")
        out=[]
        for spec in specs:
            if not isinstance(spec,dict) or not {"x","y"}<=spec.keys():raise ValueError("Select named X and Y measurements")
            if set(spec)&{"xerr","x_error","xerr_plus","xerr_minus"}:raise ValueError("The native curve writer supports symmetric Y error only; X uncertainty cannot be dropped or put on Y")
            h=header(spec);coords=tuple(h[resolve_strict_col_index(h,spec[r])] for r in ("x","y"))
            out.append((*coords,h[resolve_strict_col_index(h,spec["yerr"])] if "yerr" in spec else None) if include_yerr else coords)
        return out

def shown(label,unit):
    old,_=_label(label)
    if old==unit:return label
    if old:return _VOLT.sub(unit,label,count=1)
    return f"{label} ({unit})"
def joined_title(source,ref,target):
    out=shown(source,target)
    return out if not ref or _label(out)[1] else f"{out} vs {ref}"

def resolve(item,path,preset,choice=None,*,bare=False,time_options=None,nyquist_options=None):
    from tafel_trace import active as tafel_profile, resolve as resolve_tafel
    if tafel_profile(item):return resolve_tafel(item,path,preset,choice,bare=bare)
    from gitt_trace import active as time_profile,resolve as resolve_time
    if time_profile(item):return resolve_time(item,path,preset,time_options,bare=bare)
    from nyquist_trace import active as nyquist_profile,resolve as resolve_nyquist
    if nyquist_profile(item):return resolve_nyquist(item,path,preset,nyquist_options,bare=bare)
    from origin_profiles import chart
    from polarization_sources import current
    if set(item)&{"xerr","x_error","xerr_plus","xerr_minus"}:raise ValueError("An X-error binding is unsupported; no uncertainty is silently discarded")
    sel=selected(path,item)
    if not sel or (bare and len(sel)!=1):raise ValueError("A bare CV/LSV table needs exactly two named numeric columns (potential, current). For other roles attach an explicit figures JSON")
    authored="axes" in item;tmp=deepcopy(item)
    if not authored:
        tmp.setdefault("x_unit","rawReference");tmp.setdefault("y_unit","geometricArea")
    chart(tmp,preset);axes=list(tmp["axes"])
    # An explicit axis string or an explicitly selected custom preset can
    # specify a non-default scale. Otherwise use volts, not the raw prefix.
    du,dr=_label(axes[0]);target=choice or (du if authored else None) or "V"
    if (du and target!=du) and (item.get("drawing") or {"range","step"}.intersection((item.get("axis_options") or {}).get("x",{}))):
        raise ValueError("This axis already has numeric display bounds, step or drawing coordinates. Reissue them in the requested voltage unit; no silent reinterpretation.")
    if target not in _SCALE:raise ValueError("Display polarization potential in V, mV or µV")
    references=[];source_units=set()
    for x,y in sel:
        su,sr=(None,None) if x.strip() in ("V","v") else _label(x)
        if "potential_unit" in item:
            given=_unit(item["potential_unit"])
            if su and su!=given:raise ValueError("Declared potential_unit conflicts with the measured header")
            su=given
        if not su:raise ValueError(f"Unknown source voltage unit for {x!r}; supply measured V/mV/µV in the header or declare potential_unit")
        if "potential_reference" in item:
            _,given=_label(item["potential_reference"])
            if not given or (sr and given!=sr):raise ValueError("Declared potential_reference conflicts with the selected source")
            sr=given
        source_units.add(su);references.append(sr)
    if not authored and source_units!={target} and (item.get("drawing") or {"range","step"}.intersection((item.get("axis_options") or {}).get("x",{}))):
        raise ValueError("Mixed source/display voltage units with numeric windows or drawing coordinates require an explicit display-axis title in the window unit")
    if len(set(references))!=1:raise ValueError("A common polarization axis cannot combine different or unverified references")
    ref=references[0]
    if dr and ref!=dr:raise ValueError(f"LSV/CV source reference {ref!r} differs from plot reference {dr!r}; voltage units do not calibrate electrodes")
    if not authored and not dr and item.get("x_unit")!="rhe":
        if len({x for x,_ in sel})==1:axes[0]=joined_title(sel[0][0],ref,target)
        else:axes[0]=f"Potential ({target}"+(f" vs {ref}" if ref else "")+")"
    else:axes[0]=joined_title(axes[0],ref,target)
    if not authored and "y_unit" not in item:
        parsed=[current(y) for _,y in sel]
        if any(not y["unit"] for y in parsed):raise ValueError("Supply an explicit current axis/units; no total-to-density or area conversion is inferred")
        if len({y for _,y in sel})==1:axes[1]=sel[0][1]
        elif len({(v["kind"],v["unit"],v["basis"],v["form"]) for v in parsed})==1 and parsed[0]["form"]=="signed":
            v=parsed[0];nature=("Current" if v["kind"]=="total" else {"ecsa":"ECSA-normalized current density","geometric":"Geometric current density","bet":"BET-normalized current density"}.get(v["basis"],"Current density"))
            axes[1]=f"{nature} ({v['unit']})"
        else:raise ValueError("The source series do not identify one common current/area axis; provide explicit bindings and units")
    item["axes"]=axes
    return axes

def convert(x,proof):
    import numpy as np
    factor=proof["voltage_multiplier"]
    with np.errstate(over="ignore",under="ignore",invalid="ignore"):
        out=x if factor==1. else x*factor
    if not np.all(np.isfinite(out)) or np.any((x!=0)&(out==0)):raise ValueError("Voltage conversion exceeds finite precision")
    proof["source_x_sha256"]=hashlib.sha256(x.astype("<f8").tobytes()).hexdigest()
    proof["plot_x_sha256"]=hashlib.sha256(out.astype("<f8").tobytes()).hexdigest()
    return out
