# SPDX-License-Identifier: MIT
"""LSV/CV plot-only source/axis identity and dispatch for GITT time traces. Never calibrate a reference or normalize current."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re

from cdl_units import _norm, _unit as density_unit, _area_tag
from rrde_potential import conditions as potential_conditions, _CROSS as OTHER_REFERENCE_OPERATIONS

TYPES={"lsv","cv","gitt","eis","tafel"}; EXT={".csv",".tsv",".txt",".xlsx"}
AMP={"pA":1e-9,"nA":1e-6,"uA":.001,"mA":1.,"A":1000.}
BOUNDARY="LSV/CV 电压默认显示 V；只按已确认的源单位缩放电压坐标，保留原表、扫描顺序、电流及其误差；未执行参比、面积或 iR 换算及 Tafel 拟合。原生 OPJU 与交互效果须在 Windows Origin 验证。"
CALIBRATE={"reference_offset","reference_offset_v","potential_offset_v","reference_conversion","reference_shift_v",
           "potential_calibration","potential_shift_v","offset_v","output_reference","normalize_by_area",
           "ir_correction","iR_correction","ir_compensation","equilibrium_potential"} | OTHER_REFERENCE_OPERATIONS
def active(p):
    return isinstance(p,dict) and re.sub(r"[-–_ ]","",str(p.get("technique","")).lower()) in TYPES
def _form(t):
    if re.search(r"(?<![A-Za-z])(?:log(?:10)?|ln|sqrt)(?:$|[^a-z])|√|对数",t,re.I):return "transformed"
    if re.search(r"\|\s*[Ij]\s*\||abs\s*\(|absolute\s+current|magnitude|绝对值",t,re.I):return "magnitude"
    if re.search(r"(?:^|[\s(])[-−]\s*[Ij](?![a-z])",t,re.I):return "negated"
    return "signed"
def _basis(t):
    # The plot profile's own subscript is explicit; a sample called
    # "ECSA study" is not evidence of area normalization.
    try:return _area_tag(re.sub(r"density_\(ECSA\)", "ECSA-normalized density", t, flags=re.I))
    except ValueError as exc:raise ValueError(str(exc).replace("Cdl","LSV/CV")) from exc
def _current_unit(value):
    if val:=density_unit(value,"ja"):return "density",val[0],val[1]
    if value in AMP:return "total",value.replace("u","µ"),AMP[value]
    return None
def current(label):
    if not isinstance(label,str) or not label.strip():raise ValueError("Select a named current channel or error column")
    t=_norm(label);basis=_basis(t);form=_form(t)
    if re.search(r"\b(?:voltage|potential|frequency|time|impedance|temperature|energy)\b|电位|电压|频率|时间", t, re.I):
        raise ValueError(f"Not a current channel: {label!r}")
    if re.search(r"(?:mass[ -]?(?:activity|specific|normali[sz]ed)|质量归一|/\s*(?:[mun]?g|kg)(?![A-Za-z])|A\s*[mun]?g\s*\^?-1|%|mAh|(?:charge|capacity|capacitance)\b|电荷|电容|容量)",t,re.I):
        raise ValueError(f"Not a signed total current or area-based density: {label!r}")
    term=re.sub(r"((?:cm|mm|m)(?:\^?-?2)?)_\(?(?:geo|geometric|ecsa|bet)\)?",r"\1",t,flags=re.I)
    end=re.search(r"\(([^()]*)\)\s*$|\[([^\[\]]*)\]\s*$",term)
    val=None
    if end:
        unit=end[1] or end[2];val=_current_unit(unit.strip())
        if val is None:
            raise ValueError(f"Unverified polarization current/area unit {unit!r} in {label!r}")
        prefix=term[:end.start()]
    else:
        tokens=list(re.finditer(r"(?<![A-Za-z0-9])(?:pA|nA|uA|mA|A)(?![A-Za-z0-9])",term))
        # Bare 'A' is frequently a sample name; do not turn a series identity into proof of amperes.
        if len(tokens)==1 and term.strip()!="A":
            val=_current_unit(term[tokens[0].start():].strip());prefix=term[:tokens[0].start()]
            if val is None:raise ValueError(f"Unsupported current unit in {label!r}")
        elif tokens and term.strip()!="A":raise ValueError(f"Ambiguous current units in {label!r}")
        else:
            prefix=term
            if re.search(r"/|\b(?:volts?|potential|frequency|rpm|impedance|elapsed time|photons?)\b|(?<![A-Za-z])(?:m?V|s|Hz|Ω)(?![A-Za-z])",term,re.I):
                raise ValueError(f"Non-current or unverified units in {label!r}")
    annotations=[a or b for a,b in re.findall(r"\(([^()]*)\)|\[([^\[\]]*)\]",prefix)]
    if val and (any(_current_unit(s.strip()) for s in annotations) or
                re.search(r"(?<![A-Za-z0-9])[pnum]?A\s*(?:/|\(?(?:cm|mm|m)\^?-?2)",prefix)):
        raise ValueError(f"Ambiguous current scale in {label!r}")
    declared="density" if re.search(r"\bdensity\b|电流密度",t,re.I) or basis else "total" if re.search(r"\btotal current\b|总电流",t,re.I) else None
    if not val and re.fullmatch(r"(?:working electrode |disk |ring )?[Ii]",prefix.strip(),re.I):declared="total"
    if re.fullmatch(r"[jJ]",prefix.strip()):declared="density"
    if declared and val and declared!=val[0]:raise ValueError(f"Current quantity and unit conflict in {label!r}")
    return {"kind":val[0] if val else declared,"unit":val[1] if val else None,
            "scale":val[2] if val else None,"basis":basis,"form":form}
def _merge(role,items):
    found={a for a in items if a is not None}
    if len(found)>1:raise ValueError(f"Polarization {role} conflict: {sorted(found)}; no numerical transformation is performed")
    return next(iter(found),None)
def binding(p,x,y,err=None):
    from tafel_trace import active as tafel_profile, binding as bind_tafel
    if tafel_profile(p):return bind_tafel(p,x,y,err)
    from gitt_trace import active as time_profile, binding as bind_time
    if time_profile(p):return bind_time(p,x,y,err)
    from nyquist_trace import active as nyquist_profile,binding as bind_nyquist
    if nyquist_profile(p):return bind_nyquist(p,x,y,err)
    if "axes" not in p:
        from origin_profiles import chart
        p=deepcopy(p);chart(p,{})
    ax=p.get("axes")
    if not isinstance(ax,list) or len(ax)!=2 or any(not isinstance(v,str) or not v.strip() for v in ax):
        raise ValueError("Resolve both LSV/CV axis titles before binding selected measurements")
    if CALIBRATE.intersection(p):
        raise ValueError("此 LSV/CV 接口只绘制原表，不执行跨参比、iR 补偿或面积换算；请先提供经独立核实的列。")
    opts={k:p[k] for k in ("potential_unit","potential_reference") if k in p}
    # Two-electrode cell voltage / overpotential are not three-electrode potentials.
    coord=lambda t: "cell" if re.search(r"cell\s*voltage|two[- ]electrode|全电池电压|槽压",t,re.I) else "eta" if re.search(r"overpotential|过电位|η",t,re.I) else "electrode"
    def vform(label):
        if re.search(r"(?:log(?:10)?|ln|sqrt)\s*[(|]|√|对数",label,re.I):return "transformed"
        if re.search(r"abs\s*\(|\|(?:E(?:we)?|V|η)\||absolute (?:potential|voltage)|绝对值",label,re.I):return "magnitude"
        if re.search(r"(?<![A-Za-z0-9])[-−]\s*(?:E(?:we)?|V|η)(?![A-Za-z0-9])",label,re.I):return "negated"
        return "signed"
    if vform(x)!=vform(ax[0]) or vform(x)=="transformed":
        raise ValueError("Do not change the sign or transform a polarization potential by relabelling")
    a,b=coord(x),coord(ax[0]);xu=p.get("x_unit")
    if xu not in (None,"rhe","rawReference","voltage"):raise ValueError("Unknown LSV/CV potential role")
    if a!=b or a!="electrode" and (xu in ("rhe","rawReference") or "potential_reference" in opts):
        raise ValueError("Working-electrode potential, two-electrode cell voltage and overpotential cannot be interchanged")
    if a=="electrode":
        try:pot=potential_conditions({"x":x,"axes":ax,**opts})
        except ValueError as exc:raise ValueError(str(exc).replace("RRDE","LSV/CV")) from exc
    else:
        # Reuse the voltage unit/qualifier parser only; this is NOT a reference-electrode conversion.
        from rrde_potential import _label, _unit
        su,sr=_label(x);du,dr=_label(ax[0])
        if sr or dr:raise ValueError("Do not assign a reference electrode to a cell voltage/overpotential by renaming its axis")
        su=_merge("source voltage unit",(su,_unit(opts["potential_unit"]) if "potential_unit" in opts else None))
        from rrde_potential import _SCALE
        pot={"source_unit":su,"source_reference":None,"axis_unit":du,"axis_reference":None,"multiplier":_SCALE[su]/_SCALE[du] if su and du else 1.}
    if xu=="rhe":
        _merge("reference",(pot["source_reference"],pot["axis_reference"],"RHE"))
        if pot["axis_reference"]!="RHE":raise ValueError("The RHE profile and displayed reference must agree")
    from polarization_voltage import joined_title
    if set(p)&{"xerr","x_error","xerr_plus","xerr_minus"}:raise ValueError("Unbound X error; never reinterpret it as Y uncertainty")
    if not pot["source_unit"] or not pot["axis_unit"]:
        raise ValueError("Confirm the input voltage unit and display unit; no V/mV scale is inferred from the data magnitudes")
    plot_x=joined_title(x,pot["source_reference"],pot["axis_unit"])
    src,axis=current(y),current(ax[1]);refs=[src,axis]
    if err is not None:
        if re.search(r"\bRSD\b|relative (?:error|standard deviation|uncertainty)|相对(?:误差|标准差|不确定度)",err,re.I):
            raise ValueError("Relative uncertainty is not an absolute current/error bar without a declared conversion")
        refs.append(current(err))
    yu=p.get("y_unit")
    if yu not in (None,"geometricArea","ecsa"):raise ValueError("Unknown LSV/CV current normalization")
    kind=_merge("current vs area-normalized density",[*[v["kind"] for v in refs],"density" if yu else None])
    area=_merge("normalization area",[*[v["basis"] for v in refs],{"geometricArea":"geometric","ecsa":"ecsa"}.get(yu)])
    if len({v["scale"] for v in refs if v["scale"] is not None})>1:
        raise ValueError(f"LSV/CV current-unit mismatch: source {y!r}, axis {ax[1]!r}, error {err!r}; no rescaling is performed")
    if err is not None and refs[2]["form"]!="signed":raise ValueError("Require an absolute, linear-scale symmetric error in the same units, not a log or signed transformation")
    if src["form"]!=axis["form"] or src["form"]=="transformed":
        raise ValueError("Do not apply or undo logarithms, current polarity or absolute values in a plot-only LSV/CV request")
    return {"source_x":x,"plot_x":plot_x,"voltage_multiplier":pot["multiplier"],"source_y":y,"source_yerr":err,"source_voltage_unit":pot["source_unit"],
            "source_reference":pot["source_reference"],"axis_reference":pot["axis_reference"],"voltage_unit":pot["axis_unit"],
            "coordinate_quantity":a,"potential_evidence":pot.get("basis",["original_source_header"]),"source_current_unit":src["unit"],"display_current_unit":axis["unit"],
            "current_quantity":kind,"source_area_basis":src["basis"],"declared_area_basis":area,
            "source_yerr_unit":refs[2]["unit"] if err is not None else None,
            "unverified_source_fields":[k for k,val in (("potential_unit",pot["source_unit"]),("potential_reference",pot["source_reference"] if a=="electrode" else True),("current_unit",src["unit"]),("area_basis",src["basis"] if kind=="density" else True)) if not val]}
def shared(p,headers):
    p["polarization_basis"]=[binding(p,headers[0],h) for h in headers[1:]]


def config(path):
    path=Path(path)
    if path.suffix.lower()!=".json" or not path.is_file():return None
    try:cfg=json.loads(path.read_text("utf-8-sig"))
    except (ValueError,OSError):return None
    if not isinstance(cfg,dict) or not isinstance(cfg.get("figures"),list):return None
    return cfg if any(active(p) and isinstance(p.get("source"),str) and Path(p["source"]).suffix.lower() in EXT
                      for sh in cfg["figures"] if isinstance(sh,dict) and isinstance(sh.get("panels"),list) for p in sh["panels"]) else None
def _local(root,rel,ext):
    if (not isinstance(rel,str) or "\\" in rel or Path(rel).is_absolute() or PureWindowsPath(rel).drive or ".." in Path(rel).parts
            or any(z.startswith(".") for z in Path(rel).parts) or Path(rel).suffix.lower() not in ext):
        raise ValueError("Use explicit local polarization source tables under the figure configuration")
    src=root/rel
    if src.resolve()!=src or not src.is_file():raise ValueError("Missing or linked polarization source table")
    return src
def check_intent(request):
    # A figures request plots prepared numbers, not an implicit analysis job.
    from polarization_voltage import allow_unit_phrase
    if re.search(r"(?:横轴|[Xx]\s*轴|电位).{0,5}(?:误差棒?|不确定度)|\bx[- ]?err(?:or)?\b",request,re.I):
        raise ValueError("The native XY writer does not bind X uncertainty. Do not drop it or reinterpret Y errors as voltage errors")
    for clause in re.split(r"[，,；;。.!！]", allow_unit_phrase(request)):
        if re.search(r"(?:换算|折算|参比转换|转(?:为|成|换(?:为|到)?)\s*(?:RHE|SHE|SCE|Ag/AgCl)|面积归一化|iR\s*补偿|Tafel\s*拟合|convert\s+to|normalize\s+(?:by|to)|apply\s+iR|fit\s+(?:a\s+)?Tafel)",clause,re.I):
            if not re.fullmatch(r"\s*(?:(?:请|同时|并且|并|且)?\s*)?(?:不(?:要|做|用|作|需|进行|执行)?|无需|不必|do not|without|no)\s*[^但而且并;，,]*",clause,re.I):
                raise ValueError(BOUNDARY+" 要求另做转换或拟合时请提供已独立核实的派生列或单独的分析任务。")

def axis_instruction_fields(request):
    # Do not let a literal, explicitly requested axis role be lost behind a valid preset.
    for match in re.finditer(r"(横轴|纵轴|电位|电压|[XY]\s*轴)\s*(?:设为|用|使用|采用|标为|为|[:：=])\s*(.+?)(?=[,，。;；]|(?:横轴|纵轴|[XY]\s*轴)|$)",request,re.I):
        horizontal=match[1][0].lower() in ("横","电","x")
        title=match[2].strip(" 。“”‘’\"'")
        yield match,horizontal,title

def check_axis_instructions(request,panels):
    for match,horizontal,title in axis_instruction_fields(request):
        for p in panels:
            for measured in p["curves"]:
                from polarization_voltage import requested
                if horizontal and requested(match[0]) and re.fullmatch(r"(?:(?:微伏|毫伏|伏)(?:特)?(?:[mµμu]?V)?|[mµμu]?V)",title,re.I):
                    continue  # already bound against the exact requested display unit during resolve()
                axes=list(p["axes"]);axis=0 if horizontal else 1;axes[axis]=title
                opts={"axes":axes}
                opts.update(p.get("source_declarations",{}))
                evidence=binding(opts,measured["source_x"],measured["source_y"],measured["source_yerr"])
                keys=("voltage_unit","axis_reference","coordinate_quantity") if horizontal else ("display_current_unit","declared_area_basis","current_quantity")
                for key in keys:
                    value=evidence[key]
                    if value is not None and value!=measured[key]:
                        raise ValueError(f"LSV/CV requested axis {title!r} conflicts with configured figure axis {p['axes'][axis]!r}")
def matches(path,request):
    from polarization_voltage import raw_technique
    from instrument_origin import matches as instrument
    return bool(raw_technique(path,request) or config(path) is not None or instrument(path))
def inspect(path,supplied=(),request=""):
    from instrument_origin import matches as instrument, inspect as instrument_inspect
    if instrument(path):return instrument_inspect(path,supplied,request)
    from origin_profiles import chart
    from origin_native import table
    from zipfile import ZipFile,BadZipFile
    from polarization_voltage import requested,raw_technique,resolve
    path=Path(path).resolve();mode=raw_technique(path,request)
    if mode and mode not in ("CV","LSV","GITT","EIS","Tafel"):raise ValueError("Give one technique for this two-column raw polarization table")
    cfg={"figures":[{"panels":[{"id":"panel1","source":path.name,"technique":mode}]}]} if mode else config(path)
    if cfg is None or not mode and path.stat().st_size>2_097_152:raise ValueError("Expected a bounded LSV/CV figures request (2 MiB) or two-column raw data")
    specs=[p for sh in cfg["figures"] if isinstance(sh,dict) and isinstance(sh.get("panels"),list) for p in sh["panels"] if isinstance(p,dict)]
    polar=[p for p in specs if active(p) and isinstance(p.get("source"),str) and Path(p["source"]).suffix.lower() in EXT]
    from gitt_trace import active as time_profile,requested as time_request,check_intent as time_intent,BOUNDARY as TIME_BOUNDARY
    from nyquist_trace import active as nyquist_profile,requested as nyquist_request,BOUNDARY as NYQUIST_BOUNDARY
    chronos=[p for p in polar if time_profile(p)];nyquist=[p for p in polar if nyquist_profile(p)]
    from tafel_trace import active as tafel_profile, requested as tafel_request, BOUNDARY as TAFEL_BOUNDARY
    tafel=[p for p in polar if tafel_profile(p)]
    sweeps=[p for p in polar if not time_profile(p) and not nyquist_profile(p) and not tafel_profile(p)]
    from polarization_group import request_mode,prepare as group_prepare,bound as group_bound
    group=request_mode(request)
    glic=time_request(request) if chronos else None
    nq=nyquist_request(request) if nyquist else None
    if chronos:time_intent(request)
    choice=None
    if sweeps:check_intent(request);choice=requested(request)
    tafel_choice=tafel_request(request) if tafel else None
    if sum(bool(v) for v in (chronos,sweeps,nyquist,tafel))>1 and (choice or glic or nq or tafel_choice):
        raise ValueError("Mixed electrochemical profiles have different axes; declare display roles and units per panel")
    if not 1<=len(polar)<=64:raise ValueError("Check at most 64 polarization panels per request")
    ids=[p.get("id") for p in specs]
    if any(not isinstance(i,str) or not i for i in ids) or len({i.casefold() for i in ids})!=len(ids):raise ValueError("Supply unique panel identities")
    if CALIBRATE.intersection(cfg):raise ValueError("Global polarization calibration/normalization is not a plotting operation")
    pins={};receipts=[];total=0
    digest=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    origin=digest(path)
    preset={}
    if "preset" in cfg and any("axes" not in p for p in polar):
        # Templates, journal and appearance settings are allowed. Only an
        # explicit preset axis-label map can alter the built-in title lookup.
        try:
            pr=_local(path.parent,cfg["preset"],{".json"})
            if pr.stat().st_size>2_097_152:raise ValueError("Large axis preset")
            preset=json.loads(pr.read_text("utf-8-sig"))
            if not isinstance(preset,dict):raise ValueError("Invalid axis preset")
        except (OSError,ValueError) as exc:
            raise ValueError("Provide explicit LSV/CV axes or a bounded local declared JSON axis preset") from exc
    for spec in polar:
        item=deepcopy(spec);rel=item["source"];src=_local(path.parent,rel,EXT)
        if src.stat().st_size>32*1024**2:raise ValueError("Polarization preflight accepts bounded local numeric tables (32 MiB per input)")
        if rel not in pins:
            total+=src.stat().st_size
            if total>64*1024**2:raise ValueError("Polarization tables exceed the bounded preflight size")
            if src.suffix.lower()==".xlsx":
                try:
                    with ZipFile(src) as book:
                        if sum(e.file_size for e in book.infolist())>96*1024**2:raise ValueError("Workbook exceeds bounded expanded size")
                except BadZipFile as exc:raise ValueError("Invalid polarization XLSX package") from exc
            pins[rel]=digest(src)
        if not isinstance(item.get("curves",[]),list) or len(item.get("curves",[]))>256:raise ValueError("Limit one polarization panel to 256 selected curves")
        group_prepare(item,len(specs),request,group,bare=bool(mode))
        resolve(item,src,preset,tafel_choice if tafel_profile(item) else choice,bare=bool(mode) and group!="require",time_options=glic,nyquist_options=nq)
        chart(item,preset)
        headers,values=table(src,item,_polar_prepared=True)
        native_group=group_bound(item,headers,values,request) if group=="require" else None
        if digest(src)!=pins[rel]:raise ValueError("Polarization input changed during comparison")
        receipts.append({"id":item.get("id"),"source":rel,"technique":item["technique"],"axes":item["axes"],
                         "source_declarations":{k:item[k] for k in ("potential_reference","potential_unit") if k in item},
                         **({"native_line_group":native_group} if native_group else {}),
                         "curve_count":len(item["polarization_basis"]),"table_rows":len(values),
                         "curves":item["polarization_basis"],"numbers_sha256":hashlib.sha256(values.astype("<f8").tobytes()).hexdigest()})
    if any(Path(f).resolve() not in {path.parent/n for n in pins} for f in supplied):
        raise ValueError("Unexpected attached file not bound to a checked LSV/CV data source")
    # A named natural-language electrode cannot be silently dropped on a raw table.
    for m in re.finditer(r"(?:参比(?:电极)?\s*(?:使用|用|为|设为|[：:=])\s*([^，,。;；]+)|以\s*([^，,。;；]+?)\s*为参比)",request):
        from rrde_potential import _label
        _,ref=_label((m[1] or m[2]).strip())
        if not ref or any(v["source_reference"]!=ref for p in receipts for v in p["curves"]):
            raise ValueError("Requested reference is not the recorded source reference; no electrode conversion is performed")
    # A voltage-unit conversion phrase may still be accompanied by an
    # unsupported electrode change. Do not strip that part with the unit.
    from rrde_potential import _REF,_label as _label_ref
    from polarization_voltage import _CHANGE
    for clause in re.split(r"[，,。;；]",request):
        if not _CHANGE.search(clause):continue
        if re.match(r"\s*(?:不|无需|勿)",clause):continue
        for token in _REF.findall(clause):
            _,target=_label_ref(token)
            if any((v["source_reference"] or "").split(" [")[0]!=target for p in receipts for v in p["curves"]):
                raise ValueError("A voltage-unit change cannot move a trace to a different reference electrode")
    if chronos:
        from gitt_trace import check_errors
        check_errors(request,[p for p in receipts if time_profile(p)])
    if nyquist and re.search(r"误差棒|[Yy][- ]?error bars?",request) and not re.search(r"(?:不画|不要|无需|不需要).{0,5}误差棒",request):
        if any(not c["source_yerr"] for p in receipts if nyquist_profile(p) for c in p["curves"]):raise ValueError("Requested error bars require measured Nyquist Y uncertainties")
    if tafel and re.search(r"误差棒|error bars?",request,re.I) and not re.search(r"(?:不要|无需|不画|不需要)\s*误差棒",request):
        if any(not c["source_yerr"] for p in receipts if tafel_profile(p) for c in p["curves"]):raise ValueError("Requested Tafel error bars require explicit measured overpotential uncertainties")
    check_axis_instructions(request,[p for p in receipts if not time_profile(p) and not nyquist_profile(p) and not tafel_profile(p)])
    if digest(path)!=origin:raise ValueError("Polarization configuration changed during preflight")
    return {"source_sha256":origin,"table_sha256":pins,"panels":receipts,"raw_technique":mode,"requested_voltage_unit":tafel_choice or choice,**({"gitt_display":glic} if chronos else {}),**({"nyquist_display":nq} if nyquist else {}),
            "scope":" ".join(v for on,v in ((sweeps,BOUNDARY),(chronos,TIME_BOUNDARY),(nyquist,NYQUIST_BOUNDARY),(tafel,TAFEL_BOUNDARY)) if on)}


def require_effective(config, checked, panels):
    """The registered host may load a different preset. Check final titles/IDs and inputs before drawing."""
    if hashlib.sha256(config.read_bytes()).hexdigest()!=checked["source_sha256"]:
        raise ValueError("The selected polarization figure config changed")
    effective={p["id"]:p for p in panels if active(p) and isinstance(p.get("source"),str) and Path(p["source"]).suffix.lower() in EXT}
    if set(effective)!={p["id"] for p in checked["panels"]}:raise ValueError("Effective polarization panels changed")
    for wanted in checked["panels"]:
        p=effective[wanted["id"]];name=wanted["source"]
        if p["source"]!=name or p["axes"]!=wanted["axes"] or hashlib.sha256(_local(config.parent,name,EXT).read_bytes()).hexdigest()!=checked["table_sha256"][name]:
            raise ValueError("The effective LSV/CV data source, preset axis titles or source bytes differ from the bound request")
        if group:=wanted.get("native_line_group"):
            from polarization_group import verify
            verify(_local(config.parent,name,EXT),p,group)

def workbook_formats(path, selections):
    """Check native percentage storage only in rows and X/Y/error columns actually plotted."""
    from openpyxl import load_workbook
    from workbook_percent import _possible_format_override
    book=load_workbook(path,read_only=True,data_only=True)
    try:
        for name in {s["sheet"] for s in selections}:
            spans=[(s["header_row"]+1,s["header_row"]+s["rows"],s["source_columns"]) for s in selections if s["sheet"]==name]
            for rowno,row in enumerate(book[name].iter_rows(min_row=min(a for a,b,ix in spans),max_row=max(b for a,b,ix in spans)),min(a for a,b,ix in spans)):
                indices={i for a,b,ix in spans if a<=rowno<=b for i in ix}
                for i in indices:
                    c=row[i]
                    if c.value is not None and ("%" in (c.number_format or "") or _possible_format_override(c)):
                        raise ValueError(f"{name}!{c.coordinate}: percentage or unresolved format is not an electrode potential/current measurement")
    finally:book.close()
