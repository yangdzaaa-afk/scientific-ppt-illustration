# SPDX-License-Identifier: MIT
"""Coordinates for the existing measured Mott–Schottky OLS; never determine a flat-band potential or doping."""
import math
import re
import unicodedata

from rrde_potential import conditions as potential_conditions,_label as potential_label,_unit as voltage_unit,_SCALE,_CROSS
from polarization_voltage import joined_title

FARAD={'pF':1e-12,'nF':1e-9,'µF':1e-6,'mF':1e-3,'F':1.}
AREA={'mm':1e-6,'cm':1e-4,'m':1.} # square metres per square unit
INVERSE='inverse_capacitance_squared'
OPTIONS={INVERSE,'inverse_capacitance_unit','capacitance_unit','mott_area_basis'}
UNSUPPORTED={'area','active_area_cm2','electrode_area_cm2','calculate_carrier_density','flatband','epsilon_r','relative_permittivity','fit_range','window','fit_window','range','flatband_correction','carrier_density','donor_density','doping_density','normalize_by_area','electrode_area','area_cm2'}
INV_LABEL=re.compile(r"(?:1\s*/\s*\(?\s*C(?:\s*(?:sc|dl|a))?\s*\)?\s*\^?2(?!\d)|(?:C(?:\s*(?:sc|dl|a))?|capacitance)\s*\^?-2(?!\d)|inverse[- ]?(?:square(?:d)?|squared)\s+(?:areal\s+)?capacitance|反平方|平方倒数)",re.I)
F_TOKEN=re.compile(r"(?<![A-Za-z0-9])(?:[µμupnmMk]?F|farads?)(?![A-Za-z])")
BAD_Q=re.compile(r"\b(?:CPE|impedance|admittance|conductance|current|capacity|permittivity|voltage|potential|frequency|mass[- ]specific|gravimetric)\b|电流|电阻|阻抗|电位|质量比|比容量|/(?:(?:k|m|u)?g)\b|%|(?:\bln\b|\blog(?:10)?\b|√|sqrt\s*\()",re.I)
def norm(v):
    return unicodedata.normalize('NFKC',str(v)).replace('μ','µ').replace('−','-').replace('·','*').replace('⋅','*').strip()
def compact(v):
    return re.sub(r"[\s\^{}*]","",norm(v)).replace('uF','µF')
def unit_specs():
    out={}
    for fp,f in FARAD.items():
        for lk,area in [(None,None),*AREA.items()]:
            a=lk+'2' if lk else None;kind='areal' if a else 'total';c=fp+'/'+a if a else fp
            raw=[fp+'/'+a,fp+lk+'-2'] if a else [fp]
            inv=[fp+'-2','1/'+fp+'2','1/('+fp+'2)'] if not a else [lk+'4/'+fp+'2',lk+'4'+fp+'-2',fp+'-2'+lk+'4','('+a+'/'+fp+')2','('+c+')-2','1/('+c+')2','('+fp+lk+'-2)-2']
            for code,words in [('capacitance',raw),('inverse',inv)]:
                for w in words:
                    out[compact(w)]={'form':code,'kind':kind,'farad':fp,'length':lk,'basis_unit':c,'si_per_unit':f/(area or 1.)}
    return out
UNITS=unit_specs()
def split_units(label):
    t=norm(label);end=len(t)-1
    if end>=0 and t[end] in (')',']'):
        level=0
        for i in reversed(range(len(t))):
            if t[i] in ')]':level+=1
            elif t[i] in '([':
                level-=1
                if not level:return t[:i].strip(),t[i+1:end].strip()
    # Permit plain declared units and common "C / µF" or "C_µF" column names.
    if compact(t) in UNITS:return '',t
    for m in re.finditer(r"(?<=[\s_:/])(?=[(µμupnmF1cm])",t):
        if compact(t[m.start():]) in UNITS:return t[:m.start()].strip(),t[m.start():]
    return t,None
def bound(role,*values):
    s={v for v in values if v is not None}
    if len(s)>1:raise ValueError(f"Conflicting Mott {role}: {sorted(s)}")
    return next(iter(s),None)
def cap(label):
    if not isinstance(label,str) or not label.strip():raise ValueError("Select named Mott source columns")
    t=norm(label);prefix,term=split_units(t)
    if BAD_Q.search(t):raise ValueError(f"Not a measured capacitance/inverse square: {label!r}")
    u=UNITS.get(compact(term)) if term is not None else None
    if term is not None and not u or term is None and (F_TOKEN.search(t) or re.search(r"[/^%]",INV_LABEL.sub('',t))):
        raise ValueError(f"Unsupported or scaled capacitance unit: {label!r}")
    check=prefix if term is not None else t
    if u and (F_TOKEN.search(check) or re.search(r"(?:\b10\s*\^\s*[-+]?\d+|\b\d+(?:\.\d+)?\s*[×*])",check)):
        raise ValueError(f"Competing or multiplied capacitance units: {label!r}")
    symbol=check.replace('_','')
    symbolic='inverse' if INV_LABEL.search(symbol) else None
    if re.search(r"1\s*/\s*\(?\s*C|(?<![a-z])C(?:sc|dl|a)?\s*(?:\^|[-+]\d)",INV_LABEL.sub('',symbol),re.I):
        raise ValueError(f"Unsupported reciprocal/power of capacitance: {label!r}")
    if not symbolic and u and u['form']=='inverse' and re.fullmatch(r"(?:total |areal |geometric )?(?:capacitance|C(?:sc|dl)?)",symbol.strip(),re.I):
        raise ValueError(f"A raw capacitance name conflicts with an inverse-squared unit: {label!r}")
    if symbolic and u and u['form']!=symbolic:raise ValueError(f"1/C² label conflicts with a raw capacitance unit: {label!r}")
    typehint='areal' if re.search(r"areal|per area|area[- ]normali[sz]ed|\bC\s*/\s*A\b|面积比|按面积",check,re.I) else 'total' if re.search(r"total capacitance|总电容",check,re.I) else None
    basis=bound("normalization basis",*([k for k,pat in [('geometric',r'geometric|几何面积'),('ecsa',r'\bECSA\b|电化学活性面积'),('bet',r'\bBET\b')] if re.search(pat,check,re.I)]))
    kind=bound("total vs areal capacitance",typehint,'areal' if basis else None,u['kind'] if u else None)
    return u,symbolic or (u['form'] if u else None),kind,basis
def declared(value,form):
    u=UNITS.get(compact(value)) if isinstance(value,str) else None
    if not u or u['form']!=form:raise ValueError("Provide an explicitly dimensioned capacitance unit (or squared reciprocal unit for already inverted data)")
    return u
def label_inv(u):
    return f"1/C² ({u['length']}⁴/{u['farad']}²)" if u['length'] else f"1/C² ({u['farad']}⁻²)"
FREQ_ROLE=re.compile(r"(?:frequency|freq)(?:\s*$|\s*[(\[/_])|f\s*[(\[/]",re.I)
FREQUENCY=re.compile(r'(?:frequency|freq|f)\s*(?:\(\s*(k?Hz)\s*\)|\[\s*(k?Hz)\s*\]|/\s*(k?Hz))',re.I)
def source_headers(job,path):
    mapping=job.get('columns')
    if not isinstance(mapping,dict):return {}
    if path.suffix.lower()=='.xlsx':
        from eis_units import positional_headers
        h=positional_headers(job,path,technique='Mott')
        if h is None:raise ValueError('Identify the actual source header_row for positional Mott measurements')
        if 'frequency' not in job:
            from openpyxl import load_workbook
            book=load_workbook(path,read_only=True,data_only=True)
            try:row=next(book[job['sheet']].iter_rows(min_row=job['header_row'],max_row=job['header_row'],values_only=True),())
            finally:book.close()
            omitted=any(FREQ_ROLE.match(str(t)) and i not in mapping.values() for i,t in enumerate(row,1))
        else:omitted=False
    else:
        import csv
        from itertools import islice
        h=mapping;idx=job.get('header_row',1)
        if type(idx)!=int or idx<1:raise ValueError('Confirm a one-based Mott header row')
        with path.open(encoding=job.get('encoding','utf-8-sig'),newline='') as f:
            row=next(islice(csv.reader(f,delimiter=job.get('delimiter','\t' if path.suffix.lower() in ('.txt','.tsv') else ',')),idx-1,idx),())
        omitted='frequency' not in job and any(FREQ_ROLE.match(str(t)) and t not in mapping.values() for t in row)
    if omitted:raise ValueError("The source names a measurement frequency outside the selected projection. Include that column for a common-frequency check; no unselected readings are used.")
    return h
def location(job,cfg):
    if job.get("mode")=="mott" and (OPTIONS|_CROSS|{"frequency_hz","potential_unit","potential_reference"}).intersection(cfg) or job.get("mode")!="mott" and (OPTIONS-{"capacitance_unit"}).intersection(job):
        raise ValueError("Declare Mott measurements on the individual mott job, not globally or on another method")
def settings(job,original=None):
    if UNSUPPORTED.intersection(job) or _CROSS.intersection(job):
        raise ValueError("Select only the actual input rows for one uncorrected Mott OLS; no automated fit window, area conversion, reference offsets or carrier-density model")
    if sum(k in job for k in ('capacitance',INVERSE))!=1:raise ValueError("Select exactly one raw capacitance or inverse_capacitance_squared column")
    form='inverse' if INVERSE in job else 'capacitance';ck=INVERSE if form=='inverse' else 'capacitance';cn=job[ck];xn=job.get('x')
    if not all(isinstance(v,str) and v.strip() for v in (cn,xn)) or cn==xn:raise ValueError('Select distinct Mott potential and capacitance measurements')
    original=original or {};x=original.get(xn,xn);y=original.get(cn,cn)
    if not all(isinstance(v,str) and v.strip() for v in (x,y)):raise ValueError("Original Mott headers are not verified")
    raw,sform,kind,area_basis=cap(y)
    if sform and sform!=form:raise ValueError("A capacitance is not a precomputed 1/C² ordinate; use the matching selector, never invert twice")
    dk='inverse_capacitance_unit' if form=='inverse' else 'capacitance_unit';wrong='capacitance_unit' if form=='inverse' else 'inverse_capacitance_unit'
    if wrong in job:raise ValueError(f"Use {dk} for the selected data form")
    if dk in job:
        author=declared(job[dk],form)
        if raw and raw!=author:raise ValueError("Supplied capacitance unit differs from the selected header")
        raw=author;kind=bound('source kind',kind,raw['kind'])
    if 'mott_area_basis' in job:
        if job['mott_area_basis'] not in ('geometric','ecsa','bet') or kind!='areal':raise ValueError('mott_area_basis only describes a measured area-specific capacitance')
        area_basis=bound('source area basis',area_basis,job['mott_area_basis'])
    ax=job.get('axes')
    if ax is not None and (not isinstance(ax,list) or len(ax)!=2 or not all(isinstance(v,str) and v.strip() for v in ax)):raise ValueError("Give two Mott plot axes")
    ex,eref=potential_label(x);opts={k:job[k] for k in ('potential_unit','potential_reference') if k in job}
    if 'potential_unit' in opts:ex=bound('source potential unit',ex,voltage_unit(opts['potential_unit']))
    if 'potential_reference' in opts:
        a,ref=potential_label(opts['potential_reference'])
        if a or not ref:raise ValueError("Give an explicit original source reference")
        eref=bound('source reference',eref,ref)
    if any(re.search(r"EIS amplitude|excitation|perturbation|overpotential|CPE|(?<!\w)Δ[EV]|(?<!\w)-\s*E\b|绝对值|过电位|扰动|激励",str(s),re.I) for s in (x,ax[0] if ax else '')):
        raise ValueError("Select the measured bias coordinate, not a perturbation amplitude or a different voltage quantity")
    xaxis=ax[0] if ax else None
    if not xaxis or (xaxis in ('X','x') and ex):xaxis=joined_title(x,eref,'V') if ex else None
    if not xaxis:raise ValueError("Declare the original potential unit before defaulting to V")
    device=lambda t:bool(re.search(r"device bias|junction bias|terminal (?:bias|voltage)|cell voltage|two[- ]terminal|器件(?:偏压|电压)|端电压",t,re.I))
    dx,dr=potential_label(xaxis)
    if (device(x) and (eref or dr or re.search(r"electrode|参比|电极",xaxis,re.I)) or device(xaxis) and eref):
        raise ValueError("Two-terminal device bias is not an electrode potential versus a chemical reference")
    if (dx or dr) and not ex:raise ValueError("Declare measured source voltage units; a plotted axis title is not evidence")
    if (dx or ex) and not dx:xaxis=joined_title(xaxis,eref,'V')
    elif dx and eref and not dr:xaxis=joined_title(xaxis,eref,dx)
    if device(x) or device(xaxis):
        if device(xaxis) and not device(x) or not ex or not dx:raise ValueError("Confirm the recorded two-terminal device bias and its units")
        pr={"source_unit":ex,"axis_unit":dx,"source_reference":None,"axis_reference":None,"multiplier":_SCALE[ex]/_SCALE[dx]}
    else:
        try:pr=potential_conditions({'x':x,'axes':[xaxis,'ordinate'],**opts})
        except ValueError as exc:raise ValueError(str(exc).replace("RRDE","Mott")) from exc
    if pr['axis_reference'] and pr['axis_reference']!=pr['source_reference']:raise ValueError("No cross-electrode Mott coordinate conversion")
    yaxis=ax[1] if ax else None
    if not yaxis or (yaxis in ('Y','y') and raw):
        if not raw:raise ValueError("Declare the measured capacitance unit and area basis for an inferred ordinate")
        u={**raw,'farad':'F'};yaxis=label_inv(u)
    target,tf,tk,tbasis=cap(yaxis)
    if tf and tf!='inverse':raise ValueError("A Mott ordinate must be inverse squared capacitance, not capacitance")
    if target and not raw:raise ValueError("The displayed inverse square cannot establish source capacitance units")
    if raw and not target:raise ValueError("Specify the squared-reciprocal display unit corresponding to the measured capacitance")
    bound('total vs area-normalized dimension',kind,tk)
    if tbasis and tbasis!=area_basis:raise ValueError("Do not infer geometric/ECSA/BET normalization from a plot title")
    scale=raw['si_per_unit']/target['si_per_unit'] if raw and target else 1.
    return {"source_x":x,"source_capacitance":y,"input_form":form,"raw_field":cn,"axes":[xaxis,yaxis],"potential_unit":pr["source_unit"],
            "x_unit":pr["axis_unit"],"reference":pr['source_reference'],"plot_reference":pr['axis_reference'],"x_factor":pr['multiplier'],
            "source_basis_unit":raw['basis_unit'] if raw else None,"plot_basis_unit":target['basis_unit'] if target else None,
            "capacitance_kind":kind,"area_basis":area_basis,"capacitance_factor":scale,"inverse_squared_factor":(1/scale)**2,
            "scope":"OLS of selected measured points; x-intercept only, no automated depletion interval, flat-band correction, carrier density, permittivity, pH or area inferred."}
def frequencies(job,names,col,headers):
    def detect(t):return FREQUENCY.fullmatch(str(t))
    key=job.get('frequency');cand=[name for name in names if FREQ_ROLE.match(str(headers.get(name,name)))]
    if not key and len(cand)>1:raise ValueError("Choose one measured frequency column")
    key=key or (cand[0] if cand else None);f=None
    if key:
        if key in (job.get('x'),job.get('capacitance'),job.get(INVERSE)):raise ValueError("Frequency must be a distinct selected channel")
        match=detect(headers.get(key,key));unit=next((s.lower() for s in match.groups() if s),None) if match else None
        if 'frequency_unit' in job:
            declared=job['frequency_unit']
            if declared not in ('Hz','kHz') or (not match and re.search(r"[(\[/]",str(headers.get(key,key)))):raise ValueError("Unverified measured frequency unit")
            unit=bound('frequency unit',unit,declared.lower())
        if unit not in ('hz','khz'):raise ValueError("Supply measured frequency units Hz/kHz; no frequency guessed")
        data=col(key)
        if not len(data) or not all(v==data[0] for v in data):raise ValueError("Do not pool different measured frequencies; select each frequency's original observations in a separate job")
        f=float(data[0])*(1000 if unit=='khz' else 1.)
    if 'frequency_unit' in job and not key:raise ValueError('frequency_unit needs a measured frequency column')
    if 'frequency_hz' in job:
        stated=job['frequency_hz']
        if type(stated) not in (float,int) or not math.isfinite(stated) or stated<=0 or f is not None and f!=stated:raise ValueError("Declared frequency_hz must match the selected frequency and be positive")
        f=float(stated)
    if f is not None and (not math.isfinite(f) or f<=0):raise ValueError("Frequency must be finite and positive")
    return {"Hz":f,"basis":"selected source column" if key else "explicit job.frequency_hz" if f is not None else "not supplied or tested","column":key}
def values(job,col,names,headers=None):
    import numpy as np
    h=headers if headers is not None else job.get('columns',{});proof=settings(job,h)
    proof['frequency']=frequencies(job,names,col,h);x0=col(job['x']);c=col(proof['raw_field']);f=proof['capacitance_factor']
    if not np.all(np.isfinite(c)) or np.any(c<=0):raise ValueError("Positive finite raw capacitance or already squared reciprocal required")
    with np.errstate(over='ignore',under='ignore',divide='ignore',invalid='ignore'):
        x=x0*proof['x_factor']
        y=np.square(1/(c*f)) if proof['input_form']=='capacitance' else c*proof['inverse_squared_factor']
    if not np.all(np.isfinite(x)) or np.any((x0!=0)&(x==0)) or not np.all(np.isfinite(y)) or np.any(y<=0):
        raise ValueError("Mott conversion exceeds finite measurement precision")
    return x,y,proof


def check_workbook(job,path,names,data,headers):
    if path.suffix.lower()!='.xlsx':return
    from xps_peak_track import check_workbook_fields
    cols=[job['x'],job.get('capacitance',job.get(INVERSE))]
    if job.get('frequency'):cols.append(job['frequency'])
    else:cols.extend(k for k in names if FREQ_ROLE.match(str(headers.get(k,k))))
    try:check_workbook_fields(job,path,names,data,cols)
    except ValueError as exc:raise ValueError("Mott: "+str(exc).replace("XPS","Mott").replace("binding energies and measurements","potential and capacitance measurements")) from exc
