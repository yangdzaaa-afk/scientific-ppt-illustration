# SPDX-License-Identifier: MIT
"""Draw already prepared Tafel coordinates. No logarithm, equilibrium correction, or kinetic regression."""
import re
import unicodedata

from polarization_voltage import selected, shown, requested as voltage_request
from rrde_potential import _label, _SCALE, _VOLT

BOUNDARY = "Tafel 只画已给出的对数电流密度与过电位；保留原始顺序，只换算过电位及其绝对误差的单位（默认 V）。不从原始电流求对数，不求平衡电位、斜率或交换电流。OPJU/OLE 仍需 Windows Origin 验证。"
LOG = re.compile(r"(?<![a-z0-9])(log(?:10)?|lg)\s*[\[(]?\s*\|?\s*(?:j(?![a-z0-9])|current density\b|电流密度)", re.I)
ETA = re.compile(r"\boverpotential\b|\beta\b|η|过电位", re.I)
ERR = re.compile(r"\b(?:SD|SE|SEM|uncertainty|error)\b|标准差|标准误|误差|不确定度", re.I)


def active(item):
    return isinstance(item, dict) and re.sub(r"[-–_ ]", "", str(item.get("technique",""))).casefold() == "tafel"


def norm(label):
    return unicodedata.normalize("NFKC", label).replace("−", "-")


def x_label(label, declared):
    text = norm(label)
    m=LOG.match(text)
    if not m or m[1].casefold() == "log" and declared != "log10CurrentDensity":
        raise ValueError("Tafel X needs already prepared log10 current density, not raw I/j or an unconfirmed log base")
    # Only recognize a logged current density with a literal measured unit.
    # Do not let dη/dlogj, log10(current), or mass activity pass as log10(j).
    from cdl_units import _unit as density_unit
    tail=re.sub(r"^_(?:geo|ecsa|bet)\b","",text[m.end():],flags=re.I)
    tail=tail.strip(" |[]()/")
    if not density_unit(tail,"ja"):
        raise ValueError(f"Identify the source log10 current-density normalization (e.g. mA/cm²), not {label!r}")
    # Keep the full expression including unit prefix and named area basis:
    # log10(j in A/cm²) and log10(j in mA/cm²) differ by 3, not a multiplier.
    return re.sub(r"\s+", "", text)


def eta_unit(label, *, error=False):
    text = norm(label)
    if (not error and (not ETA.search(text) or ERR.search(text))
            or error and (not ERR.search(text) or re.search(r"cell voltage|electrode potential|电池电压|电极电位",text,re.I))
            or re.search(r"Δ\s*(?:η|eta)|d\s*η\s*/|\b(?:relative|RSD|log(?:10)?|ln|abs|slope|impedance|current|scan rate|rms|absolute|variance)\b|%|/\s*(?:dec|s)\b|\||相对|斜率|绝对值|电流|(?<![\w])[-−]\s*(?:η|eta\b|overpotential)", text, re.I)):
        raise ValueError(f"Select signed overpotential or its absolute symmetric uncertainty, not {label!r}")
    unit, ref = _label(text)
    match = _VOLT.search(text)
    if not unit or ref or match and re.match(r"\s*[a-zA-Z0-9µμΩ°/%⋅·*^⁻²]",text[match.end():]):
        raise ValueError(f"Identify measured overpotential in V, mV or µV (not electrode potential versus a reference): {label!r}")
    return unit


def requested(text):
    from polarization_sources import check_intent
    check_intent(text)
    # Split opposing instructions. A negative fit clause must not authorize
    # a separately requested slope or kinetic inference.
    analysis = r"拟合|回归|斜率|交换电流(?:密度)?|平衡电位|\b(?:fit(?:ting)?|regress\w*|slope)\b|exchange current"
    for clause in re.split(r"[，,;；。.!！]|但(?:是)?|然而|同时|而且|并(?:且)?|\b(?:and|but)\b",text,flags=re.I):
        if re.search(analysis,clause,re.I) and not re.search(r"(?:不(?:要|用|需|再|必|做|作|进行|执行)?|无需|勿|\bno(?:t)?|without|don't)\s*(?:再|做|计算|求|估计|calculate|estimate)?\s*(?:"+analysis+")",clause,re.I):
            raise ValueError(BOUNDARY)
    if re.search(r"(?:横轴|[Xx]轴|x[- ]axis).{0,10}(?:[mµμu]?V(?![a-z])|过电位|毫伏|微伏)",text,re.I):
        raise ValueError("Tafel X is log10 current density, not voltage")
    # Remove any explicit Y-display wording from the fallback X parser and
    # accept the usual 'overpotential in mV' as well as '纵轴用毫伏'.
    role = re.sub(r"过电位|纵轴|[Yy]\s*轴", "电压", text)
    role = re.sub(r"(?:overpotential|y[- ]axis)\s+(?:in|use|uses|as)\s+", "电压用 ", role,flags=re.I)
    role = re.sub(r"(?:use|keep|display in)\s+([mµμu]?V)\s+(?:for|on)\s+(?:the )?(?:overpotential|y[- ]axis)",r"电压用 \1",role,flags=re.I)
    keep = re.search(r"(?:纵轴|[Yy]轴|过电位)\s*(?:仍|请)?(?:保留|保持|沿用)\s*原(?:始|有)?(?:电压|过电位)?单位",text)
    role = re.sub(r"(?:电压|过电位)\s*(?:保留|保持|沿用)\s*原(?:始|有)?\s*(?=[mµμu]?V|毫伏|微伏|伏)", "电压用 ",role)
    choice = voltage_request(role)
    if keep and choice:raise ValueError("Choose either the input overpotential unit or an explicit display unit")
    for clause in re.split(r"[,，。;；]",role):
        if re.search(r"电压\s*(?:用|为|标为|显示为|改为|设为)|y[- ]axis",clause,re.I) and re.search(r"\bvs\b|参比|RHE|SHE|SCE|Ag/AgCl|Hg/HgO",clause,re.I):
            raise ValueError("A Tafel ordinate is overpotential, not a reference electrode potential")
    return "source" if keep else choice


def resolve(item, path, preset, choice=None, *, bare=False):
    roles = selected(path, item, include_yerr=True)
    if not roles or bare and len(roles) != 1:
        raise ValueError("Supply one two-column prepared Tafel table or a figures JSON with explicit curve roles")
    if set(item)&{"y_unit","potential_unit","potential_reference"}:
        raise ValueError("Use measured Tafel overpotential units in source headers and specify the display unit via Y axis; do not declare an electrode reference")
    decl = item.get("x_unit")
    if decl not in (None, "log10CurrentDensity") or item.get("x_scale","linear") != "linear" or item.get("y_scale","linear") != "linear":
        raise ValueError("Display prepared Tafel coordinates on linear axes; no double-log or hidden unit transform")
    xs = {x_label(x,decl) for x,y,e in roles}
    us = {eta_unit(y) for x,y,e in roles}
    if len(xs) != 1:
        raise ValueError("Mixed Tafel log-density expressions cannot share one X axis; retain their exact normalization basis")
    labels = preset.get("axisLabels",{}).get("tafel",{})
    axes = item.get("axes")
    if axes is None:
        if not isinstance(labels,dict):raise ValueError("Provide literal Tafel X/Y axis titles")
        axes=[labels.get("x",roles[0][0]), labels.get("y",roles[0][1] if len({y for x,y,e in roles})==1 else "Overpotential (V)")]
    if (not isinstance(axes,list) or len(axes)!=2 or not all(isinstance(a,str) and a.strip() for a in axes)
        or x_label(axes[0],decl) not in xs):
        raise ValueError("Keep the exact source log-density axis including its unit/basis; do not shift the log by relabelling it")
    original=eta_unit(axes[1]);explicit_y="axes" in item or "y" in labels
    if choice=="source":
        if len(us)!=1:raise ValueError("Mixed measured overpotential units cannot all remain unchanged on one axis")
        choice=next(iter(us))
    target=choice or (original if explicit_y else "V")
    if (original!=target or not explicit_y and us!={target}) and (item.get("drawing") or {"step","range"}.intersection((item.get("axis_options") or {}).get("y",{}))):
        raise ValueError("Specify the converted Tafel ordinate/window explicitly before adding bounds or annotations")
    item["x_unit"]="log10CurrentDensity"
    item["axes"]=[axes[0],shown(axes[1],target)]
    item.setdefault("kind","scatter")
    return item["axes"]


def binding(item,x,y,err=None):
    from polarization_sources import CALIBRATE
    if set(item)&(CALIBRATE|{"xerr","x_error","xerr_plus","xerr_minus"}):
        raise ValueError(BOUNDARY)
    src=eta_unit(y);dst=eta_unit(item["axes"][1]);eu=eta_unit(err,error=True) if err else None
    return {"family":"tafel","source_x":x,"plot_x":x,"source_y":y,"plot_y":shown(y,dst),
            "source_yerr":err,"plot_yerr":shown(err,dst) if err else None,
            "source_voltage_unit":src,"voltage_unit":dst,"source_yerr_unit":eu,
            "source_reference":None,"axis_reference":None,"coordinate_quantity":"overpotential",
            "column_multipliers":{"x":1.,"y":_SCALE[src]/_SCALE[dst],"yerr":_SCALE[eu]/_SCALE[dst] if eu else None}}


def alias(name,proof):
    if not isinstance(name,str) or not name.strip():raise ValueError("Name the prepared Tafel trace")
    u,r=_label(name)
    if r or u and u not in (proof["source_voltage_unit"],proof["voltage_unit"]):raise ValueError("Tafel series alias conflicts with the selected coordinates")
    return shown(name,proof["voltage_unit"]) if u else name
