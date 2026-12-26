# SPDX-License-Identifier: MIT
"""Prepare *measured* Nyquist XY coordinates. No simulation, fitting or sign inference from numeric values."""
import re
from eis_units import OHM,_norm,_unit,component,_IMAG,_REAL
from polarization_voltage import selected
BOUNDARY="Nyquist 原始曲线只取已绑定的 Re(Z) 与 Im(Z)/−Im(Z)；默认显示 −Im(Z)，按实测符号换显示时不取绝对值。只换已知单位，不换面积、不拟合电路/DRT；原生 OPJU 须 Windows Origin 验证。"
AREA={"mm":1e-6,"cm":1e-4,"m":1.}
UNIT=re.compile(r"(?<![a-z0-9])(?:[µμupnmkMGT]?(?:Ω|ohms?)|(?:micro|milli|kilo|mega)ohms?)(?![a-z0-9])",re.I)
SIGNS={'negative_imaginary':-1,'-Im':-1,'Im':1}
def active(p):return isinstance(p,dict) and re.sub(r'[-–_ ]','',str(p.get('technique',''))).casefold()=='eis'
def pretty(u):return u[0]+('·'+u[1]+'²' if u[1] else '')
def factor(u):return OHM[u[0]]*(AREA[u[1]] if u[1] else 1.)
def dim(v):
    t=_norm(v).replace('·','*').replace('⋅','*');m=re.fullmatch(r'([^\s*/.]+?)(?:\s*(?:[*\.]\s*)?(cm|mm|m)\s*\^?2)?',t)
    if not m:raise ValueError(f"Unsupported Nyquist impedance unit {v!r}; use total Ω or measured Ω·area")
    return _unit(m[1],'real'),m[2]
def units(label):
    """An isolated terminal unit, with an optional positive square area, not Ω/cm² or an unknown SI multiplier."""
    if not isinstance(label,str) or not label.strip():raise ValueError("Name the measured Nyquist column")
    t=_norm(label).strip();ms=list(UNIT.finditer(t))
    if len(ms)>1:raise ValueError(f"Ambiguous impedance units in {label!r}")
    if not ms:
        tail=re.search(r"\(([^()]*)\)\s*$|\[([^\[\]]*)\]\s*$",t)
        if tail and (tail[1] or tail[2]).strip().casefold()!='z' or re.search(r'%|/|\b(?:volts?|amps?|hertz|degrees?|rad|mS|Hz|mV)\b',t,re.I):
            raise ValueError(f"Unknown or non-impedance unit in {label!r}")
        return None,t
    m=ms[0];lead=t[:m.start()].strip();tail=t[m.start():];op=lead[-1:] if lead else ''
    if op in ('(', '['):
        end=')' if op=='(' else ']'
        if not tail.endswith(end):raise ValueError(f"Impedance unit must be one terminal annotation in {label!r}")
        lead=lead[:-1].rstrip();tail=tail[:-1].strip()
    elif op in ('/','_'):lead=lead[:-1].rstrip()
    if re.search(r'(?:\d+\s*[×*]|10\s*\^\s*[+-]?\d+)\s*$',lead) or op not in ('(','[') and re.search(r'(?<![A-Za-z0-9])\d+(?:\.\d+)?\s*$',lead):
        raise ValueError(f"Unbound numeric impedance scale in {label!r}")
    u=dim(tail)
    if re.search(r"(?:cm|mm|m)\s*\^?[-+]?2|area[- ]normali[sz]ed|面积归一",lead,re.I) and not u[1]:
        raise ValueError("The source area qualifier is not represented by the impedance unit")
    return u,lead
def match(a,b,message):
    if a is not None and b is not None and a!=b:raise ValueError(message)
    return a if a is not None else b
def measured_role(stem,unit,*,axis=False):
    if unit and unit[1]:
        # Verified Ω·area may legitimately say “area-normalized”. This
        # exception never interprets arbitrary normalization as impedance.
        stem=re.sub(r"area[- ]normali[sz]ed|(?:geometric|ECSA|BET)[- ]normali[sz]ed|面积归一(?:化)?","",stem,flags=re.I)
    return component(stem,axis=axis)
def measured(p,name,role):
    raw,stem=units(name);u=raw
    for key in ('impedance_unit',role+'_unit'):
        if key in p:u=match(u,dim(p[key]),f"Nyquist {key} conflicts with measured {name!r}")
    if u is None:raise ValueError(f"Supply original impedance units for {name!r}; a plot axis is not proof of source scale")
    if re.search(r"\bfit(?:ted)?\b|\bpredicted\b|拟合",stem,re.I):raise ValueError("A fitted/predicted curve is not the selected measured impedance channel")
    found,sign=measured_role(stem,u)
    if found and found!=role or role=='real' and sign==-1:raise ValueError(f"Cannot use {name!r} as measured {role} impedance")
    if not found and 'curves' not in p:raise ValueError("For unnamed Nyquist physical components explicitly select the original X/Y columns in a figures config")
    declared=SIGNS.get(p.get('imaginary'))
    if 'imaginary' in p and declared is None:raise ValueError("Declare Im or -Im (legacy negative_imaginary means source is already negated)")
    if role=='imag':
        sign=match(sign,declared,f"Original imaginary sign conflicts with the declared sign in {name!r}")
        if sign is None:raise ValueError(f"Specify measured Im or −Im for {name!r}; do not infer the sign from a capacitive-looking curve")
    return u,sign,found
def area_basis(label):
    kinds={n for n,r in [('geometric',r'geometric|几何面积'),('ecsa',r'\bECSA\b|电化学活性面积'),('bet',r'\bBET\b')] if re.search(r,label,re.I)}
    if len(kinds)>1:raise ValueError(f"Conflicting measured impedance normalization area in {label!r}")
    return next(iter(kinds),None)
def requested(req):
    """Only explicit axis instructions are projected onto this chart; do not silently discard a fit or polar conversion."""
    out={}
    for clause in re.split(r"[,，;；。]",req):
        if re.search(r'拟合|等效电路|\bDRT\b|平滑|插值|取模|取绝对值|Bode|波特|归一化|fit\s+(?:a|the)\s+circuit',clause,re.I) and (not re.match(r'\s*(?:(?:并且|并|且|请)\s*)?(?:不|无需|勿|without|no\b)',clause,re.I) or re.search(r'但|而要|再做|同时做',clause)):
            raise ValueError(BOUNDARY)
        if re.search(r'(?:横轴|[Xx]\s*轴).*?(?:误差棒|不确定度)|\bx[- ]?error',clause,re.I):raise ValueError("X-error columns are not implemented; no uncertainties dropped")
        m=re.search(r'(横轴|纵轴|[XxYy]\s*轴)\s*(?:使用|用|为|采用|设为|标为|显示为|改为|保留|[：:=])\s*(.+)',clause)
        if m:
            role='real' if m[1][0].lower() in ('横','x') else 'imag';t=m[2].strip(' “”“‘’');u,_=units(t);k,s=component(t,axis=True)
            if k!=role or role=='real' and s!=1 or not s:raise ValueError(f"Unsupported requested Nyquist {role} axis: {t!r}")
            value=[s,pretty(u) if u else None];match(out.get(role),value,"Conflicting natural-language Nyquist axes");out[role]=value
    return out
def _default(u):return ('Ω',u[1])
def resolve(p,path,preset,opts=None,*,bare=False):
    opts=opts or {};triples=selected(path,p,include_yerr=True);pairs=[(x,y) for x,y,e in triples]
    if not pairs or bare and len(pairs)!=1:raise ValueError("A bare Nyquist table needs exactly two named Re/Im columns; use curves for multichannel instrument tables")
    if {'area_cm2','electrode_area','normalize_by_area','xerr','x_error','invert_imag','absolute_imaginary'} & p.keys():raise ValueError(BOUNDARY)
    if 'axes' in p and (not isinstance(p['axes'],list) or len(p['axes'])!=2 or not all(isinstance(k,str) and k.strip() for k in p['axes'])):raise ValueError("Give two explicit Nyquist axis titles")
    sets=[[measured(p,name,role)[0] for name in cols] for role,cols in zip(('real','imag'),zip(*pairs))]
    if len({bool(v[1]) for group in sets for v in group})!=1:raise ValueError("Cannot combine total impedance with measured area-specific impedance")
    bases={area_basis(label) for pair in pairs for label in pair}
    if len(bases)>1 or any(bases) and not sets[0][0][1]:raise ValueError("Nyquist data have inconsistent area normalization identities")
    titles=[];preset_axes=preset.get('axisLabels',{}).get('eis_nyquist',{})
    for ix,(role,axis_key,style) in enumerate([('real','x','x_unit'),('imag','y','y_unit')]):
        key=p.get(style)
        if key not in (None,'ohm','areaNormalized'):raise ValueError("Select ohm or areaNormalized, or give explicit unit-bearing axes")
        if key and (key=='areaNormalized')!=bool(sets[ix][0][1]):raise ValueError("An axis profile cannot normalize or unnormalize impedance by renaming it")
        source_unit=sets[ix][0];units_override=('Ω','cm' if key=='areaNormalized' else None) if key else None
        preset_label=preset_axes.get(axis_key,{})
        title=p['axes'][ix] if 'axes' in p else preset_label.get(key or ('areaNormalized' if source_unit[1] else 'ohm')) if isinstance(preset_label,dict) else preset_label
        if title:
            display,stem=units(title);found,sign=measured_role(stem,display,axis=True)
            if found!=role or not sign or role=='real' and sign<0:raise ValueError(f"Nyquist {role} axis does not describe the plotted component: {title!r}")
            if area_basis(title) and area_basis(title) not in bases:raise ValueError("Cannot introduce another impedance normalization area in an axis title")
        else:display=None;sign=1 if role=='real' else -1
        unit=display or units_override or _default(source_unit)
        target=opts.get(role)
        if target:
            if target[0]!=sign or (target[1] and dim(target[1])!=unit):title=None
            sign=target[0];unit=dim(target[1]) if target[1] else unit
        if bool(unit[1])!=bool(source_unit[1]):raise ValueError("Measured impedance and plot dimension differ: do not infer an electrode area")
        if title and not display:title=f'{title} ({pretty(unit)})'
        titles.append(title or f"{'Re(Z)' if role=='real' else 'Im(Z)' if sign>0 else '−Im(Z)'} ({pretty(unit)})")
    old_axes=p.get('axes');preview={**p,'axes':titles};labels=[];transformed=False
    for ix,(x,y,err) in enumerate(triples):
        proof=binding(preview,x,y,err);source_spec=p['curves'][ix] if 'curves' in p else {}
        labels.append(alias(source_spec['name'],proof) if 'name' in source_spec else proof['plot_y'])
        f=proof['column_multipliers'];transformed|=f['x']!=1 or f['y']!=1
    verify_labels(labels)
    if p.get('drawing') or any({'range','step'}.intersection(v) for v in (p.get('axis_options') or {}).values()):
        if (old_axes is None and transformed) or (old_axes is not None and old_axes!=titles):
            raise ValueError("Numeric Nyquist windows/drawings require confirmed final signed axis titles in their actual units")
    p['axes']=titles;return titles

def rendered(name,role,u,to,sign,target,*,explicit=False):
    """Keep a neutral display alias; rewrite only the source component/unit when its physical representation changes."""
    old,stem=units(name);found,shown=measured_role(stem,old or u)
    if explicit and not old and re.fullmatch(r"(?:Re|Im)\s+(?:catalyst|sample|alloy)(?:\s+.*)?",name.strip(),re.I):return name
    if found and found!=role:raise ValueError(f"Nyquist display alias {name!r} contradicts the measured component")
    if explicit and not found and not old:return name
    if explicit and old and old not in (u,to):raise ValueError("Unbound impedance unit in a curve display alias")
    current=shown if shown is not None else sign
    if old==to and current==target:return name
    if found and current!=target:
        pat=_IMAG if role=='imag' else _REAL;body=_norm(stem).replace('−','-').replace('–','-').replace('′',"'").replace('’',"'").replace('”',"''").replace('_',' ')
        matches=list(pat.finditer(body))
        if len(matches)==1:
            m=matches[0];pre=re.sub(r'(?:(?:[-+]|negative|negated|neg|minus|positive)\s*\(?\s*|\(\s*[-+]\s*\)\s*)$','',body[:m.start()],flags=re.I);post=re.sub(r'^\s*(?:\(\s*[-+]\s*\)|(?:negative|negated|neg|minus)\b)','',body[m.end():],flags=re.I)
            stem=(pre+('−Im(Z)' if target<0 else 'Im(Z)')+post).strip()
        else:raise ValueError("Select an unambiguous original component column; its converted worksheet label cannot be verified")
    return f"{stem or ('Re(Z)' if role=='real' else 'Im(Z)' if target>0 else '−Im(Z)')} ({pretty(to)})"

def binding(p,x,y,err=None):
    xu,_,xr=measured(p,x,'real');yu,old,yr=measured(p,y,'imag')
    dx,_=units(p['axes'][0]);dy,stem=units(p['axes'][1]);_,sign=measured_role(stem,dy,axis=True)
    if not dx or not dy or not sign:raise ValueError("Expected resolved Nyquist plot axes")
    su,sy=units(y);_,original_sign=measured_role(sy,su or yu)
    eu=None;error_header=None
    if err is not None:
        eu,stem=units(err)
        if 'imag_error_unit' in p:eu=match(eu,dim(p['imag_error_unit']),"Uncertainty units disagree with source header")
        if (not eu or bool(eu[1])!=bool(dy[1]) or re.search(r'\bRSD\b|relative|%|相对',err,re.I)
                or not re.search(r'(?:\b(?:sd|std(?:ev)?|se|sem|err(?:or)?|uncertainty|sigma)\b|σ|标准差|不确定度|误差)',stem,re.I)):
            raise ValueError("Require a named absolute Y uncertainty column in measured impedance units")
        clean=re.sub(r'(?:\b(?:sd|std(?:ev)?|se|sem|err(?:or)?|uncertainty|sigma)\b|σ|标准差|不确定度|误差)','',stem,flags=re.I)
        if area_basis(err) and area_basis(err)!=area_basis(y):raise ValueError("The measured Y uncertainty has another normalization area")
        if component(clean)[0] not in (None,'imag'):raise ValueError("Not an imaginary-component uncertainty")
        error_header=err if eu==dy else f"{stem} ({pretty(dy)})"
    return {"family":"nyquist","source_reference":None,"source_x":x,"source_y":y,"source_yerr":err,"source_x_unit":pretty(xu),"source_y_unit":pretty(yu),"source_yerr_unit":pretty(eu) if eu else None,
            "plot_x_unit":pretty(dx),"plot_y_unit":pretty(dy),"independent_source_roles":[xr,yr],
            "independent_source_sign":'Im' if original_sign==1 else '-Im' if original_sign==-1 else None,
            "source_unit_evidence":['original_header' if units(k)[0] else 'explicit_panel_declaration' for k in (x,y)],
            "source_imaginary":'Im' if old>0 else '-Im',"nyquist_ordinate":'Im' if sign>0 else '-Im',
            "column_multipliers":{"x":factor(xu)/factor(dx),"y":old*sign*factor(yu)/factor(dy),"yerr":factor(eu)/factor(dy) if eu else None},
            "plot_x":rendered(x,'real',xu,dx,1,1),"plot_y":rendered(y,'imag',yu,dy,old,sign),"plot_yerr":error_header}
def alias(name,proof):
    return rendered(name,'imag',dim(proof['source_y_unit']),dim(proof['plot_y_unit']),1 if proof['source_imaginary']=='Im' else -1,
                    1 if proof['nyquist_ordinate']=='Im' else -1,explicit=True)

def verify_labels(labels):
    if len({v.strip().casefold() for v in labels})!=len(labels):
        raise ValueError("Converted Nyquist series names collide; explicitly select distinct original display aliases")
