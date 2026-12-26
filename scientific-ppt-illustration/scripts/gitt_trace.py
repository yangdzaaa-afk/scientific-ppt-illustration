# SPDX-License-Identifier: MIT
"""Existing GITT time/voltage plots: index real measurements, never derive diffusion or infer an electrode."""
import hashlib
import re
import unicodedata

from rrde_potential import _label,_unit,_SCALE
from polarization_voltage import joined_title,shown,selected,requested as voltage_request

BOUNDARY="GITT 电压–时间图只显示选中的实测列。电压默认 V；确认时间/电压单位才缩放，保留脉冲、弛豫和原行序。未换参比、抵消 IR、分割脉冲或计算扩散系数。原生 OPJU 须 Windows Origin 验证。"
T={'µs':1e-6,'ms':.001,'s':1.,'min':60.,'h':3600.}
TT=re.compile(r"(?<![A-Za-z0-9])(?:microseconds?|milliseconds?|seconds?|minutes?|hours?|[µμu]s|ms|secs?|mins?|hrs?|s|h)(?![A-Za-z0-9])",re.I)
def active(p):return isinstance(p,dict) and re.sub(r"[-–_ ]","",str(p.get("technique",""))).casefold()=="gitt"
def tu(v):
    if not isinstance(v,str):raise ValueError("Specify a time unit for GITT: µs, ms, s, min or h")
    t=v.strip().lower();names={'µs':['µs','μs','us','microsecond','microseconds','微秒'],'ms':['ms','millisecond','milliseconds','毫秒'],
      's':['s','sec','secs','second','seconds','秒'],'min':['min','mins','minute','minutes','分钟','分'],'h':['h','hr','hrs','hour','hours','小时','时']}
    for u,vals in names.items():
        if t in vals:return u
    raise ValueError(f"Unsupported GITT time unit {v!r}")
def clean(t):return unicodedata.normalize('NFKC',str(t)).replace('−','-').replace('_',' ')
def one(desc,a,b):
    if a is not None and b is not None and a!=b:raise ValueError(f"GITT {desc} conflict: {a!r} versus {b!r}")
    return a if a is not None else b
def timeinfo(label,decl=None):
    t=clean(label);units=list(TT.finditer(t))
    if (len(units)>1 or re.search(r"date|timestamp|wall.clock|capacity|SOC|%|(?<![A-Za-z0-9])(?:[µμum]?A|[µμum]?Ah|Hz)(?![A-Za-z0-9])|cycle\s*(?:no|index)|step\s*(?:no|index)|frequency|current|voltage|potential|scan rate|temperature|\bsqrt|√|\blog|时间戳|容量|频率|电压|电流|步骤编号|(?:ms|s|min|hr|h)\s*[-^]\s*1\b",t,re.I) or _label(t)[0]):
        raise ValueError(f"Not a raw, numeric measured time coordinate: {label!r}")
    if units:
        m=units[0]
        if re.search(r"\d+(?:\.\d+)?\s*[×*]?\s*$",t[:m.start()]) or re.match(r"\s*[/^*·]",t[m.end():]):raise ValueError(f"Unverified time scale {label!r}")
    elif re.search(r"/|\([^)]+\)|\[[^]]+\]",t):raise ValueError(f"Unverified time unit {label!r}")
    u=one("time unit",tu(units[0][0]) if units else None,tu(decl) if decl is not None else None)
    kind="step" if re.search(r"(?:step|pulse|segment)\s*time|步(?:骤)?时间|脉冲时间",t,re.I) else "total" if re.search(r"(?:total|experiment|absolute|overall)\s*time|总时间",t,re.I) else None
    return u,kind
def timetitle(text,u):
    old,_=timeinfo(text)
    if old==u:return text
    return TT.sub(u,text,count=1) if old else f"{text} ({u})"
def voltinfo(label,decl=None,refdecl=None,*,error=False):
    t=clean(label)
    if re.search(r"(?:overpotential|过电位|η|Tafel|pulse (?:amplitude|height)|impedance|(?:iR|voltage)\s*drop|电压降|电流|current|capacity|容量|SOC|%|scan\s*rate|diffusi|d[UEV]\s*/|Δ[UEV]|\bdelta\b|\blog|\babs\s*\(|\|\s*[EVU]\s*\||(?:^|\s)-\s*[EVU]\b|frequency|temperature|\brms\b|RSD|relative error|相对误差)",t,re.I):
        raise ValueError(f"Select a measured voltage, not a derivative, perturbation, overpotential or relative error: {label!r}")
    if not error and re.search(r"\b(?:SD|SE|SEM|stderr|uncertainty|error)\b|标准差|不确定度",t,re.I):
        raise ValueError(f"An uncertainty column is not the sampled GITT voltage: {label!r}")
    if re.search(r"(?<![A-Za-z0-9])(?:[µμunm]A|[µμum]?Ah|Hz|kHz|Ω)(?![A-Za-z0-9])|(?:[(\[/]\s*A\s*[)\]]?)(?![A-Za-z0-9])",t):raise ValueError(f"GITT voltage selection is a different quantity: {label!r}")
    u,ref=_label(t);u=one('voltage unit',u,_unit(decl) if decl is not None else None)
    if refdecl is not None:
        ru,rr=_label(refdecl)
        if ru or not rr or re.search(r"[+−-]\s*\d",refdecl):raise ValueError("Supply an explicit measured electrode reference without a voltage offset")
        ref=one("electrode reference",ref,rr)
    cell=bool(re.search(r"(?:whole[- ]cell|two[- ]electrode|terminal voltage|cell voltage|Ucell|Vcell|全电池|端电压|槽压)",t,re.I))
    if cell and ref:raise ValueError("An explicit cell voltage is not a working-electrode potential versus a reference")
    electrode=bool(ref or re.search(r"working electrode|electrode potential|Ewe|工作电极|电极电位",t,re.I))
    return u,ref,"cell" if cell else "electrode" if electrode else None

def requested(req):
    if not req:return {}
    # Use the common voltage parser on an explicitly vertical voltage role,
    # not on the time coordinate. Refuse a request that puts voltage on time.
    xaxis=r"(?:横轴|[Xx]\s*轴|时间)\s*(?:的?单位)?\s*(?:用|为|采用|设为|显示为|转换为|换算为|[：:=])\s*([^，,。;；]+)"
    times={tu(m[1]) for m in re.finditer(r"(?:时间|横轴|[Xx]轴)\s*(?:从\s*(?:[µμum]?s|min|h|秒|分钟|小时)\s*)?(?:换算|转换|折算)(?:为|成)\s*([µμum]?s|min|h|秒|分钟|小时)(?![A-Za-z])",req,re.I)}
    time_basis=None;ref=None;yr=None
    for m in re.finditer(xaxis,req,re.I):
        arg=m[1].strip(" “”“‘’");word=re.fullmatch(r"(微秒|毫秒|秒|分钟|小时)",arg)
        if word:times.add(tu(word[0]));continue
        t,tk=timeinfo(arg);time_basis=one("requested clock",time_basis,tk)
        if not t:raise ValueError("A GITT horizontal axis must identify a measured time unit")
        times.add(t)
    if len(times)>1:raise ValueError("Conflicting requested GITT time units")
    altered=re.sub(xaxis,"",req,flags=re.I)
    for m in re.finditer(r"(?:纵轴|[Yy]\s*轴|电压|电位)\s*(?:的?单位)?\s*(?:用|为|采用|设为|显示为|改为|[：:=])\s*([^，,。;；]+)",req,re.I):
        arg=m[1].strip(" “‘’");_,ref1,kind1=voltinfo(arg)
        ref=one("requested electrode reference",ref,ref1);yr=one("requested voltage role",yr,kind1)
    return {k:v for k,v in {"time":next(iter(times),None),"voltage":voltage_request(re.sub(r"(?:纵轴|[Yy]\s*轴)","电压",altered)),
                            "reference":ref,"voltage_role":yr,"time_basis":time_basis}.items() if v is not None}
def check_intent(req):
    from polarization_sources import check_intent as existing
    # The raw profile does not solve for D or choose a kinetic model.
    for clause in re.split(r"[,，;；。]",req):
        m=re.search(r"(?:计算|求|拟合|推算|估计|反算).{0,8}(?:扩散系数|diffusivity|动力学)|(?:extract|fit|calculate|estimate)\s+(?:a\s+)?diffus",clause,re.I)
        if m and not re.search(r"(?:不(?:要|用|必|需)?|无须|无需|do not|without)\s*$",clause[:m.start()],re.I):
            raise ValueError(BOUNDARY)
    remainder=re.sub(r"(?:时间|横轴|[Xx]轴)\s*(?:从\s*(?:[µμum]?s|min|h|秒|分钟|小时)\s*)?(?:换算|转换|折算)(?:为|成)\s*(?:[µμum]?s|min|h|秒|分钟|小时)(?![A-Za-z])","横轴时间显示",req)
    existing(re.sub(r"(?:电位|电压).{0,3}(?:误差棒?|不确定度)","纵轴误差",remainder))

def resolve(p,path,preset,options=None,*,bare=False):
    pairs=selected(path,p);options=options or {};authored='axes' in p
    if not pairs or bare and len(pairs)!=1:raise ValueError("Use two named numeric columns (time, voltage), or select every curve in a GITT figures request")
    if p.get('x_unit') not in (None,'hours','seconds') or p.get('y_unit') not in (None,'voltage'):raise ValueError("Only time vs voltage belongs to the GITT profile")
    tx=[timeinfo(x,p.get('time_unit')) for x,y in pairs];vy=[voltinfo(y,p.get('potential_unit'),p.get('potential_reference')) for x,y in pairs]
    if any(not u for u,k in tx) or any(not u for u,r,k in vy):raise ValueError("Identify source time and voltage units in the measured columns or time_unit / potential_unit")
    if len(set(k for u,k in tx))>1:raise ValueError("A common GITT axis cannot combine a step clock and a whole-experiment clock")
    if len(set((r,k) for u,r,k in vy))>1:raise ValueError("A GITT plot cannot mix cell/working-electrode identities or electrode references")
    ref=vy[0][1];tk=tx[0][1];vk=vy[0][2]
    if options.get("reference") and ref!=options["reference"] or options.get("voltage_role") and vk!=options["voltage_role"] or options.get("time_basis") and tk!=options["time_basis"]:
        raise ValueError("The requested electrode, cell voltage, or clock does not match the measured source")
    if not authored and preset.get("axisLabels",{}).get("gitt"):
        from copy import deepcopy
        from origin_profiles import chart
        tmp=deepcopy(p);tmp.setdefault("x_unit","seconds");tmp.setdefault("y_unit","voltage");chart(tmp,preset)
        p["axes"]=tmp["axes"]
        return resolve(p,path,{},dict({"voltage":"V"},**options),bare=bare)
    if authored:
        ax=p['axes']
        if not isinstance(ax,list) or len(ax)!=2 or not all(isinstance(s,str) and s.strip() for s in ax):raise ValueError("Declare two GITT display axes")
        au,ak=timeinfo(ax[0]);vu,vr,kind=voltinfo(ax[1])
        if ak and tk!=ak or tk=='step' and ak!='step':raise ValueError("Do not label a step clock as cumulative time")
        if vr and ref!=vr or kind and kind!=vk:raise ValueError("GITT source and displayed reference/cell role differ")
    else:
        au=tu(p['x_unit']) if 'x_unit' in p else tx[0][0];vu='V'
        ax=[pairs[0][0] if len({x for x,y in pairs})==1 else ("Step time" if tk=='step' else "Total time" if tk=='total' else "Time"),
            pairs[0][1] if len({y for x,y in pairs})==1 else ("Cell voltage" if vk=='cell' else "Electrode potential" if vk=='electrode' else "Voltage")]
    xu=options.get("time") or au or tx[0][0];yu=options.get("voltage") or vu or "V"
    for axis,original,target,us in [('x',au,xu,{u for u,k in tx}),('y',vu,yu,{u for u,r,k in vy})]:
        if (original!=target or not authored and target not in us) and (p.get('drawing') or {'range','step'}.intersection((p.get('axis_options') or {}).get(axis,{}))):
            raise ValueError("Provide explicit, already converted GITT display-window/annotation coordinates")
    p['axes']=[timetitle(ax[0],xu),joined_title(ax[1],ref,yu)]
    if vk=='cell' and authored and re.search(r"potential|电位",p['axes'][1],re.I) and 'cell' not in p['axes'][1].casefold():raise ValueError("Do not relabel full-cell terminal voltage as working-electrode potential")
    return p['axes']
def binding(p,x,y,err=None):
    from polarization_sources import CALIBRATE
    if set(p)&(CALIBRATE|{"xerr","x_error","xerr_plus","xerr_minus"}):raise ValueError(BOUNDARY)
    xu,tk=timeinfo(x,p.get('time_unit'));du,_=timeinfo(p['axes'][0])
    vu,ref,vk=voltinfo(y,p.get('potential_unit'),p.get('potential_reference'));target,display,_=voltinfo(p['axes'][1])
    if not all((xu,du,vu,target)) or ref!=display:raise ValueError("Unverified GITT time, voltage unit or electrode identity")
    eu=None
    if err is not None:
        eu,er,_=voltinfo(err,p.get('potential_error_unit'),error=True)
        if not eu or er and er!=ref:raise ValueError("Give absolute measured voltage error units on the same reference")
    return {"family":"gitt","source_x":x,"source_y":y,"source_yerr":err,"source_time_unit":xu,"plot_time_unit":du,"time_basis":tk,
            "time_multiplier":T[xu]/T[du],"source_voltage_unit":vu,"voltage_unit":target,"voltage_multiplier":_SCALE[vu]/_SCALE[target],
            "source_reference":ref,"axis_reference":display,"coordinate_quantity":vk,"plot_x":timetitle(x,du),"plot_y":joined_title(y,ref,target),
            "source_yerr_unit":eu,"yerr_multiplier":_SCALE[eu]/_SCALE[target] if eu else None,"plot_yerr":shown(err,target) if err is not None else None}
def scaled(raw,proof,role):
    import numpy as np
    f=proof['column_multipliers'][role] if 'column_multipliers' in proof else proof[{'x':'time_multiplier','y':'voltage_multiplier','yerr':'yerr_multiplier'}[role]]
    with np.errstate(over='ignore',under='ignore',invalid='ignore'):out=raw if f==1 else raw*f
    # In a declared ragged curve policy, preserve legitimate missing Y/error positions, never manufacture a gap/zero.
    valid=~np.isnan(raw)
    if not np.all(np.isfinite(out[valid])) or np.any((raw[valid]!=0)&(out[valid]==0)):raise ValueError("Electrochemical coordinate conversion exceeds finite precision")
    proof["source_"+role+"_sha256"]=hashlib.sha256(raw.astype("<f8").tobytes()).hexdigest()
    proof["plot_"+role+"_sha256"]=hashlib.sha256(out.astype("<f8").tobytes()).hexdigest();return out
def alias(name,proof):
    if not isinstance(name,str) or not name.strip():raise ValueError("Name the GITT trace")
    u,r,k=voltinfo(name)
    if (r and r!=proof['source_reference']) or (k and k!=proof['coordinate_quantity']) or u and u not in (proof['voltage_unit'],proof['source_voltage_unit']):raise ValueError("GITT display alias has conflicting physical units or electrode identity")
    return shown(name,proof['voltage_unit']) if u else name

def check_errors(request,profiles):
    if not re.search(r"(?:误差棒|[Yy][- ]?error bars?|电压不确定度)",request,re.I):return
    if re.search(r"(?:不要|无需|不画|不需要)\s*(?:电压|纵轴|Y轴)?误差棒",request):return
    if any(not curve["source_yerr"] for panel in profiles for curve in panel["curves"]):
        raise ValueError("A requested GITT error bar needs an explicit source yerr column in measured voltage units; no implicit or missing uncertainty is drawn")
