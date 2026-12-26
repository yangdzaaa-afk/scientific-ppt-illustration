# SPDX-License-Identifier: MIT
"""DOS/PDOS coordinate and reciprocal density contract. No electronic-structure calculation."""
import math
import re
import unicodedata

# CODATA 2022 Rydberg constant times h c in eV. Not an experimentally inferred energy zero.
EV={"eV":1., "Ry":13.605693122990}
MODES={"dos","pdos"}
KEYS={"dos_conversion","dos_reference"}
# Other common scales/normalizations must not pass as unqualified source names.
UNSUPPORTED=re.compile(r"(?<![A-Za-z])(?:Ha|Hartrees?|[munµμkM]eV|joules?|J|kcal|kJ|cm\s*[-−]\s*1|a\.?\s*u\.?)(?![A-Za-z])",re.I)
UNIT=re.compile(r"(?<![A-Za-z0-9])(?:eV|Ry|Rydbergs?|electron[- ]?volts?)(?![A-Za-z0-9])",re.I)
REL=re.compile(r"(?:\b(?:energy|E)\s*-\s*(?:E\s*[_ ]?\s*\{?F(?:ermi)?\}?|Fermi\s+(?:energy|level))\b|(?:relative|referenced|shifted)\s+to\s+(?:the\s+)?(?:Fermi(?:\s+(?:energy|level))?|E[_ ]?F)|Fermi[- ]referenced|相对(?:于)?费米(?:能级|能)|以费米能级为零)",re.I)
ABS=re.compile(r"\b(?:absolute|unshifted|unreferenced)\b|未平移|未扣(?:除)?费米|绝对能量",re.I)
ALT=re.compile(r"vacuum|\b(?:VBM|CBM|SHE|RHE|NHE)\b|binding energy|kinetic energy|conduction band minimum|valence band maximum|真空能级|导带底|价带顶|结合能",re.I)
REF_UNBOUND=re.compile(r"\bfermi\b|\bE[_ ]?F(?:ermi)?\b|费米",re.I)
INTEGRAL=re.compile(r"integrat(?:ed|al)?\s*(?:DOS|density|states)|\b(?:IDOS|Int\s*\.?\s*DOS|NOS|cumulative|occupation|occupancy|transmittance|intensity)\b|积分态密度|累积(?:态数|态密度)",re.I)
MIXED=re.compile(r"(?<![A-Za-z])(?:momentum|k[- ]?(?:path|distance|point)|frequency|wavelength|temperature|time|potential|energy loss|binding energy|DOS|states|intensity)(?![A-Za-z])|波长|频率|态密度|动量",re.I)
def norm(label):
    return unicodedata.normalize("NFKC",label).replace("−","-").replace("–","-").replace("_"," ").strip()
def unit(token):
    if not isinstance(token,str):raise ValueError("Expected DOS energy unit eV or Ry")
    found={"ev":"eV","electronvolt":"eV","electronvolts":"eV","ry":"Ry","rydberg":"Ry","rydbergs":"Ry"}.get(token.lower().replace("-","").replace(" ",""))
    if not found:raise ValueError(f"Unsupported DOS energy unit {token!r}; use eV or Ry")
    return found
def one(role,*candidates):
    found={v for v in candidates if v is not None}
    if len(found)>1:raise ValueError(f"Conflict in DOS {role}: {sorted(found)}")
    return next(iter(found),None)
def quantity(text,role):
    if text is None:return None,None
    if not isinstance(text,str) or not text.strip():raise ValueError("Select named DOS energy and series columns")
    t=norm(text)
    if UNSUPPORTED.search(t):raise ValueError(f"Unsupported {role} physical scale in {text!r}")
    mv=list(UNIT.finditer(t))
    if len(mv)>1:raise ValueError(f"Ambiguous DOS {role} units in {text!r}")
    u=unit(mv[0][0]) if mv else None
    if role=="energy":
        if MIXED.search(t) or (ALT.search(t) and not re.search(r"vacuum|真空能级|\bVBM\b|价带顶|\bCBM\b|导带底",t,re.I)):raise ValueError(f"Unsupported DOS energy coordinate in {text!r}; do not change physical quantity/energy zero")
        if mv:
            bef=t[:mv[0].start()];aft=t[mv[0].end():]
            if re.search(r"[-+]?\d+(?:\.\d+)?\s*[x×*]?\s*$",bef) or re.match(r"\s*(?:[/^*]|-\s*[12])",aft):
                raise ValueError(f"Scaled or compound energy unit in {text!r}")
            if re.match(r"\s*(?:per\b|(?:atom|cell|mol)\s*\^?-1)",aft,re.I):raise ValueError(f"Energy per material amount is not a DOS energy coordinate: {text!r}")
        elif re.search(r"[([][^()\[\]]+[])]|/|%",t):raise ValueError(f"Unverified DOS coordinate unit in {text!r}")
        rel=bool(REL.search(t));absolute=bool(ABS.search(t))
        if rel and absolute or not(rel or absolute) and REF_UNBOUND.search(t):
            raise ValueError(f"Unverified Fermi-energy expression {text!r}")
        if re.search(r"(?:[+*/]\s*\d|[+-]\s*\d+(?:\.\d+)?\s*(?:eV|Ry)|(?:\b(?:E|energy)\s*[-+]|relative to)\s*[^ ]+)",REL.sub("",t),re.I) and not ALT.search(t):
            raise ValueError(f"Unverified offset/reference in {text!r}")
        alternative=one("energy zero",*("vacuum" if a in ("vacuum","真空能级") else "VBM" if a in ("vbm","价带顶") else "CBM"
                    for a in re.findall(r"vacuum|真空能级|\bVBM\b|价带顶|\bCBM\b|导带底",t.casefold(),re.I)))
        return u,one("energy reference",alternative,"fermi_relative" if rel else "unshifted" if absolute else None)
    if INTEGRAL.search(t):raise ValueError(f"Integrated state counts or another signal are not differential DOS: {text!r}")
    if re.search(r"\b(?:charge|voltage|absorbance|energy|frequency|transmission)\b",t,re.I):
        raise ValueError(f"Not a DOS ordinate: {text!r}")
    # A separately stated denominator such as /atom, /cell or /volume is
    # part of the plotted physical quantity. Do not normalize or sum samples.
    basis=None
    if mv:
        before=t[:mv[0].start()];after=t[mv[0].end():]
        starts=list(re.finditer(r"(?<![A-Za-z0-9])(?:states?|1)(?![A-Za-z0-9])",before,re.I))
        if starts:expr=before[starts[-1].end():]+"E"+after
        elif re.match(r"\s*\^?-\s*1",after) and not re.search(r"/\s*[(]?\s*$",before):
            expr="E"+after
        else:
            raise ValueError(f"Expected density of states per energy, not another numerator or energy: {text!r}")
        # Bound accepted dimension grammar: /E, E^-1, /E/atom, /(E·atom),
        # or E^-1 atom^-1 (and respective cell/spin/volume counterparts).
        expr=re.sub(r"\bper\b","/",expr,flags=re.I).strip()
        expr=expr.replace("formula unit","f.u.").replace("formula-unit","f.u.")
        expr=re.sub(r"(?<=\w)\s+(?=\w)","*",expr)
        expr=re.sub(r"\s+","",expr).replace("·","*").replace("⋅","*").replace("^","")
        # Terminal labels often put the dimension inside ordinary brackets.
        expr=expr.rstrip("]");expr=expr[:-1] if expr.endswith(")") and expr.count(")")>expr.count("(") else expr
        group=r"(atom|cell|spin|f\.u\.|Å3|nm3|cm3)"
        if expr in ("/E","E-1","*E-1","(E-1)"):pass
        else:
            m=(re.fullmatch(r"/E/"+group,expr,re.I) or re.fullmatch(r"/"+group+r"/E",expr,re.I)
               or re.fullmatch(r"/\(E\*"+group+r"\)",expr,re.I) or re.fullmatch(r"/\("+group+r"\*E\)",expr,re.I)
               or re.fullmatch(r"(?:\*?E-1|/E)\*?(atom|cell|spin|f\.u\.)-1",expr,re.I)
               or re.fullmatch(r"(?:\*?E-1|/E)\*?(Å|nm|cm)-3",expr,re.I))
            if not m:raise ValueError(f"Unverified density unit or normalization in {text!r}")
            basis=m[1].casefold();basis+= "3" if basis in ("å","nm","cm") else ""
    elif re.search(r"/|%|\b(?:states|counts)\s*[)\]]\s*$",t,re.I) or any(a not in ("E","e") and not re.fullmatch(r"(?:l|m)\s*=\s*[-+]?\d+",a) for a in re.findall(r"[([]([^()\[\]]+)[])]",t)):
        raise ValueError(f"Unknown or non-differential DOS ordinate in {text!r}")
    return u,(basis,) if basis else None

def location(job,cfg):
    if KEYS.intersection(cfg) or (KEYS.intersection(job) and job.get("mode") not in MODES):
        raise ValueError("Declare DOS coordinate options only on their individual dos/pdos job")
def headers(job,path):
    from eis_units import positional_headers
    if path.suffix.lower()==".xlsx" and isinstance(job.get("columns"),dict):
        h=positional_headers(job,path,technique="DOS/PDOS")
        if h is None:raise ValueError("Supply the actual XLSX header_row; a projected DOS alias cannot establish coordinates")
        return h
    return job.get("columns",{})
def settings(job,original=None):
    original=original or {}
    fields=job.get("series");x=job.get("energy");axes=job.get("axes")
    if (not isinstance(x,str) or not isinstance(fields,list) or not fields or not all(isinstance(s,str) and s for s in fields)
            or len(set([x,*fields]))!=len(fields)+1 or not isinstance(axes,list) or len(axes)!=2 or not all(isinstance(y,str) and y.strip() for y in axes)):
        raise ValueError("Declare distinct DOS energy and density columns and both display axes")
    if {"fermi_unit","energy_unit","density_unit","energy_reference","fermi_eV","energy_shift","fermi_offset"}.intersection(job):
        raise ValueError("Use only fermi (in the source energy unit; optional dos_conversion.fermi_unit) and per-job dos_reference/dos_conversion")
    actual=[original.get(k,k) for k in [x,*fields]]
    if not all(isinstance(v,str) and v.strip() for v in actual):raise ValueError("Bind real textual DOS column headers")
    xu,sref=quantity(actual[0],"energy");out,oref=quantity(axes[0],"energy");dy,display_basis=quantity(axes[1],"density")
    parsed=[quantity(name,"density") for name in actual[1:]]
    declared=job.get("dos_reference")
    if "dos_reference" in job and declared not in ("fermi_relative","unshifted"):raise ValueError("dos_reference: use fermi_relative or unshifted")
    ref=one("source zero",sref,declared);has="fermi" in job;f=job.get("fermi",0)
    try:finite=type(f) in (int,float) and math.isfinite(f)
    except OverflowError:finite=False
    if not finite:raise ValueError("Expected one explicit finite Fermi energy")
    if ref in ("vacuum","VBM","CBM") and (has or oref!=ref):
        raise ValueError("This source uses a distinct named reference. Preserve it; do not infer a Fermi level on that zero.")
    if f!=0 and ref=="fermi_relative":raise ValueError("The selected energy is already E−E_F; refusing a second nonzero Fermi subtraction")
    real_ref="fermi_relative" if has else ref
    if has and f==0 and ref=="unshifted" and oref=="unshifted":real_ref=ref
    if oref and oref!=real_ref:
        raise ValueError("Requested DOS energy zero does not follow from the source coordinate and explicit Fermi subtraction")
    c=job.get("dos_conversion")
    if "dos_conversion" in job and (not isinstance(c,dict) or not {"energy_from","energy_to","density_from","density_to"}<=c.keys()
            or c.keys()-{"energy_from","energy_to","density_from","density_to","fermi_unit"}):
        raise ValueError("A DOS conversion requires energy_from/to and density_from/to (eV or Ry; states per energy); optional fermi_unit")
    if c:
        source=one("input energy",xu,unit(c["energy_from"]));target=one("output energy",out,unit(c["energy_to"]))
        def den(token):
            if not isinstance(token,str) or not (m:=re.fullmatch(r"states\s*/\s*(\w+)",token,re.I)):raise ValueError("Expected states/eV or states/Ry")
            return unit(m[1])
        din=den(c["density_from"]);dout=one("output density",dy,den(c["density_to"]))
        if din!=source or dout!=target:raise ValueError("The bounded conversion requires matching energy and reciprocal DOS units on each side")
        if not (out and dy):raise ValueError("An explicit conversion needs unit-bearing output axes")
        if "fermi_unit" in c and not has:raise ValueError("fermi_unit requires a supplied fermi value")
        fu=unit(c["fermi_unit"]) if "fermi_unit" in c else source
    else:
        if xu and out and xu!=out:raise ValueError("No DOS unit conversion requested; supply a matching axis or explicit dos_conversion")
        source=xu;target=xu or out;fu=source;din=None;dout=dy
    xf=EV[source]/EV[target] if source and target else 1.
    fs=f*(EV[fu]/EV[source]) if c else f
    if not math.isfinite(fs) or (f!=0 and fs==0):raise ValueError("Fermi value exceeds finite precision in the input unit")
    ys={};seen=set()
    for name,raw,(u,basis) in zip(fields,actual[1:],parsed,strict=True):
        yfrom=one("input density",u,din) if c else u
        if (u and dy and u!=dy and not c) or (basis!=display_basis and (basis or display_basis)):
            raise ValueError(f"Inconsistent DOS density energy/normalization for {raw!r}; do not relabel state counts")
        if yfrom:seen.add(yfrom)
        yto=dout or yfrom
        # The derived CSV header is used as the actual Origin worksheet long
        # name and legend. Do not leave a source-unit string on converted data.
        alias_unit,alias_basis=quantity(name,"density")
        if alias_unit and yto and alias_unit not in (yfrom,yto) or alias_basis and alias_basis!=basis:
            raise ValueError(f"DOS display alias {name!r} has incompatible units/normalization")
        output=UNIT.sub(yto,name,count=1) if c and alias_unit and alias_unit!=yto else name
        ys[name]={"source_header":raw,"plot_column":output,"source_per":yfrom,"plot_per":yto,"basis":list(basis or ()),
                  "factor":EV[yto]/EV[yfrom] if c else 1.}
    labels=[v["plot_column"].casefold() for v in ys.values()]
    if len(set(labels))!=len(labels) or "x" in labels:raise ValueError("Converted DOS worksheet labels collide; supply distinct bound series aliases")
    if len(seen)>1:raise ValueError("Do not overlay DOS series per different energy units on one axis")
    return {"energy_header":actual[0],"source_unit":source,"plot_unit":target,"source_reference":ref,"plot_reference":real_ref,
            "fermi_supplied":has,"fermi_value":f if has else None,"fermi_unit":fu if has else None,
            "fermi_in_source_units":fs,"energy_factor":xf,"density":ys,
            "unverified_source_units":[name for name,u in ((x,xu),*zip(fields,(v[0] for v in parsed),strict=True)) if not u],
            "explicit_conversion":bool(c),"unit_constant":"CODATA 2022: 1 Ry = 13.605693122990 eV" if c else None,
            "scope":"Numbers only: no inference of Fermi level, vacuum zero, gap, spin sign or unstated experimental normalization."}

def values(job,col,original=None):
    import numpy as np
    spec=settings(job,original);series=spec["density"]
    def scale(v,factor):
        with np.errstate(over="ignore",under="ignore",invalid="ignore"):r=v*factor
        if not np.all(np.isfinite(r)) or np.any((v!=0)&(r==0)):raise ValueError("DOS transform exceeds finite numerical precision")
        return r
    with np.errstate(over="ignore",invalid="ignore"):offset=col(job["energy"])-spec["fermi_in_source_units"]
    return scale(offset,spec["energy_factor"]),{v["plot_column"]:scale(col(key),v["factor"]) for key,v in series.items()},spec
