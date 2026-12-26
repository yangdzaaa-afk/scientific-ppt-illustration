# SPDX-License-Identifier: MIT
"""Unit contract for the existing scan-rate OLS. Never synthesize a CV window or divide a total current by a guessed area."""
import re
from math import isfinite

_KEYS = {"rate": "rate_mv_s", "ja": "ja_ma_cm2", "jc": "jc_ma_cm2"}
_DEFAULT = {"rate":"mV/s", "ja":"mA/cm²", "jc":"mA/cm²"}
_V = {"V":1000., "mV":1., "uV":.001}
_I = {"A":1000., "mA":1., "uA":.001, "nA":.000001}
_CM2 = {"m":10000., "cm":1., "mm":.01}
_TAG = {"geometric":r"(?<![a-z])geo(?:m(?:etric(?:al)?)?)?(?![a-z])|几何",
        "ecsa":r"(?<![a-z])ecsa(?![a-z])|electrochemically\s+active\s+(?:surface\s+)?area|电化学活性面积",
        "bet":r"(?<![a-z])bet(?![a-z])"}
_TOKEN=re.compile(r"(?<![A-Za-z0-9])(?:[pnumkMGT]?[AV])(?=$|[^A-Za-z0-9]|cm|mm|m\^?-?2|s\^?-1|min\^?-1)")
_END=re.compile(r"(?:\(([^()]*)\)|\[([^\[\]]*)\])\s*$")


def _norm(s):
    # Superscripts are exponents, not subscript sample identifiers. Preserve prefix case.
    return re.sub(r"\^(?:\{([+-]?[0-9]+)\}|\(([+-]?[0-9]+)\))",
                  lambda m:"^"+(m[1] or m[2]),
                  s.strip().translate(str.maketrans({"μ":"u","µ":"u","−":"-","⁻":"-","¹":"1","²":"2","·":"*","⋅":"*"})))


def _unit(source, role):
    if not isinstance(source,str):return None
    t=_norm(source)
    if role=="rate":
        m=re.fullmatch(r"(uV|mV|V)\s*(?:/\s*(s|min)|(?:\*\s*)?(s|min)\s*\^?\s*-\s*1)",t)
        if m:
            denominator=m[2] or m[3]
            return m[1].replace("u","µ")+"/"+denominator, _V[m[1]]/(60 if denominator=="min" else 1)
    else:
        m=re.fullmatch(r"(nA|uA|mA|A)\s*(?:/\s*(cm|mm|m)\s*\^?\s*2|(?:\*\s*)?(cm|mm|m)\s*\^?\s*-\s*2)",t)
        if m:
            length=m[2] or m[3]
            return m[1].replace("u","µ")+"/"+length+"²", _I[m[1]]/_CM2[length]
    return None


def _area_tag(label):
    values=[k for k,pat in _TAG.items() if re.search(pat,label,re.I)]
    if len(values)>1:raise ValueError(f"Cdl conflicting normalization areas in {label!r}")
    if values and values[0] in ("ecsa","bet"):
        # A sample called "ECSA study" is not proof it was area-normalized.
        # Only bind a conventional subscript or an explicit normalization statement.
        t=label.casefold()
        token=values[0]
        if not (re.search(token+r"[-_ ]*(?:normali[sz]ed|basis|归一)",t)
                or re.search(r"(?:normali[sz]ed (?:to|by)|per|按)\s*"+token,t)
                or re.search(r"(?:j[ac]?|(?:cm|mm|m)(?:\^?-?2)?)_\(?"+token+r"\)?(?![a-z])",t)
                or "电化学活性面积归一" in label or "normalized to electrochemically active" in t):
            raise ValueError(f"Cdl unresolved normalization-area mention in {label!r}; need explicit matching area bases")
    return values[0] if values else None


def _label(label,role,*,display=False):
    if label is None:return None,None
    if not isinstance(label,str) or not label.strip():raise ValueError("Cdl source/axis needs a real text label or an explicit unit without a header row")
    t=_norm(label)
    if re.search(r"(?:(?<![a-z])(?:log(?:10|₁₀)?|ln)(?![a-z])|inverse\s+scan|total\s+current|总电流|mass[- ]?(?:activity|specific|normali[sz]ed)|质量归一)",t,re.I):
        raise ValueError(f"Cdl needs a linear scan rate and area-normalized current densities, not {label!r}")
    if re.search(r"sqrt\s*\(|√|(?<![a-z0-9])1\s*/\s*(?:ν|scan[ _-]*rate|rate)(?![a-z])",t,re.I):
        raise ValueError(f"Cdl requires untransformed scan rates and branch densities, not {label!r}")
    if role != "rate" and not display and re.search(r"absolute|magnitude|绝对值|\babs\s*\(|\|[^|]*[jJiI][^|]*\|",t,re.I):
        raise ValueError(f"Cdl needs actual signed branch measurements, not an independently rectified magnitude {label!r}")
    area=_area_tag(t) if role!="rate" else None
    compact=t.replace(" ","")
    if role=="rate" and compact in ("dE/dt","dV/dt"):
        return None,None
    if display and role!="rate" and compact in ("|Δj|/2","|ΔI|/2","|ja-jc|/2","|j_a-j_c|/2"):
        return None,area
    if area:
        # A source can qualify the area symbol itself: cm²_geo or cm_ECSA⁻².
        # Record its basis above, then interpret only the remaining dimensional expression.
        t=re.sub(r"(cm|mm|m)(\^?-?2)?_(?:\((?:geo|geom|ecsa|bet)\)|(?:geo|geom|ecsa|bet))(?![a-z])",
                 lambda m:m[1]+(m[2] or ""),t,flags=re.I)
    if t in (_KEYS[role],_KEYS[role].replace("mv","mV").replace("ma","mA")):
        return _unit(_DEFAULT[role],role),area
    if u:=_unit(t,role):return u,area
    end=_END.search(t)
    if end:
        term=next(v for v in end.groups() if v is not None)
        if not (u:=_unit(term,role)):
            raise ValueError(f"Cdl {role}: unverified or incompatible unit in {label!r}; require scan rate or current per area")
        prefix=t[:end.start()]
    else:
        u=None;prefix=t
        for token in _TOKEN.finditer(t):
            possible=_unit(t[token.start():],role)
            if possible:
                u=possible;prefix=t[:token.start()];break
        if u is None and (_TOKEN.search(t) or re.search(r"/|(?:cm|mm)\s*\^?-?[23]|\brpm\b|\bHz\b|%",t)):
            raise ValueError(f"Cdl {role}: unsupported or composite unit in {label!r}")
    # Refuse competing unit expressions, not incidental specimen names or a
    # note like "(at 0.2 V vs RHE)"; this contract does not validate the CV window.
    annotations=[a or b for a,b in re.findall(r"\(([^()]*)\)|\[([^\[\]]*)\]",prefix)]
    if u and (any(_unit(term,role) or re.fullmatch(r"[pnumkMGT]?[AV]",term.strip()) for term in annotations)
              or re.search(r"(?<![A-Za-z0-9])[pnumkMGT]?[AV]\s*(?:/|\s+|\*)\s*(?:s|min|kg|mg|g|cm|mm|m)(?:\b|\^|-|[23])",prefix)):
        raise ValueError(f"Cdl {role}: multiple/conflicting unit annotations in {label!r}")
    return u,area


def conditions(job, headers=None):
    if set(job) & {"rate_unit","scan_rate_unit","current_unit","current_density_unit","ja_unit","jc_unit","cs_unit","area_unit"}:
        raise ValueError("Use job.cdl_units for Cdl rate and current-density units, and explicit area_cm2 / cs_F_cm2 for ECSA")
    units=job.get("cdl_units",{})
    if not isinstance(units,dict) or units.keys()-{"rate","ja","jc","area_basis"}:
        raise ValueError("cdl_units accepts rate, ja, jc, and optional common area_basis")
    fields=[job[k] for k in _KEYS.values()]
    if any(not isinstance(k,str) or not k.strip() for k in fields) or len(set(fields))!=3:
        raise ValueError("Select distinct measured scan-rate, anodic and cathodic columns")
    area_declaration=units.get("area_basis")
    if "area_basis" in units and (not isinstance(area_declaration,str) or area_declaration.casefold() not in _TAG):
        raise ValueError("cdl_units.area_basis must be geometric, ECSA or BET")
    explicit_area=area_declaration.casefold() if area_declaration else None
    area_roles={};roles={}
    for role,k in _KEYS.items():
        field=job[k];columns=job.get("columns")
        selected=columns[field] if isinstance(columns,dict) else field
        positional=type(selected) is int
        header=headers.get(field) if headers is not None else None if positional else selected
        observed,area=_label(header,role)
        if explicit_area and area and area!=explicit_area:
            raise ValueError(f"Cdl {role} area normalization contradicts the declared area_basis")
        if role!="rate":area_roles[role]=area or explicit_area
        found={}
        if observed:found["source_header"]=observed
        if role in units:
            declared=_unit(units[role],role)
            if not declared:raise ValueError(f"Cdl {role}: unsupported declared unit {units[role]!r}")
            found["cdl_units."+role]=declared
        if len({v[1] for v in found.values()})>1:
            raise ValueError(f"Cdl {role}: input-unit declaration conflicts with the actual source header")
        if not found and positional:
            raise ValueError(f"Cdl positional {role} requires an explicitly selected header_row with units or cdl_units.{role}")
        unit,factor=next(iter(found.values()),_unit(_DEFAULT[role],role))
        roles[role]=dict(field=field,source_header=header,input_unit=unit,canonical_unit=_DEFAULT[role],
                         factor_to_canonical=factor,basis={k:v[0] for k,v in found.items()} or
                         {"documented_canonical_for_unannotated_named_input":unit})
        if role != "rate":
            roles[role]["source_area_annotation"] = area
    if area_roles["ja"]!=area_roles["jc"]:
        raise ValueError("Cdl branch currents do not have the same established normalization area")
    area=area_roles['ja']
    if "cs_F_cm2" in job:
        if area in ("ecsa","bet"):
            raise ValueError("Cannot infer ECSA by multiplying ECSA/BET-normalized current densities by a geometric area")
        for k in ("area_cm2","cs_F_cm2"):
            v=job.get(k)
            if type(v) not in (int,float) or not isfinite(v) or v<=0:
                raise ValueError(f"Supply a positive finite investigator-defined {k} for ECSA")
    axes=job.get("axes", ["Scan rate (mV s⁻¹)", "|Δj|/2 (mA cm⁻²)"])
    if not isinstance(axes,list) or len(axes)!=2 or not all(isinstance(v,str) and v.strip() for v in axes):
        raise ValueError("Supply two Cdl plot axis titles")
    xu,_=_label(axes[0],"rate",display=True);yu,yarea=_label(axes[1],"ja",display=True)
    if yarea and yarea!=area:raise ValueError("Cdl output-area label cannot establish a different or unknown source area normalization")
    x_unit,xf=xu or _unit(_DEFAULT["rate"],"rate");y_unit,yf=yu or _unit(_DEFAULT["ja"],"ja")
    return dict(inputs=roles,axes=axes,area_basis=area or "not separately verified",
                declared_common_area_basis=explicit_area,
                plot_x_unit=x_unit,plot_y_unit=y_unit,plot_x_to_mV_s=xf,plot_y_to_mA_cm2=yf,
                slope_to_F_cm2=yf/xf,
                ecsa_basis=("supplied normalization area and Cs; explicit geometric area basis" if area == "geometric"
                            else "assumes both densities correspond to the supplied geometric area; source basis not independently verified")
                           if "cs_F_cm2" in job else "not requested",
                scope="OLS uses |ja-jc|/2 at the supplied scan rates. Matching potential and non-Faradaic behavior are not verified; "
                      "no CV window, baseline or specific capacitance inferred. "
                      "slope, intercept, intervals and fit range refer to the displayed units. ECSA, if requested, uses only the supplied normalization area and Cs.")
