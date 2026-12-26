# SPDX-License-Identifier: MIT
"""Bound frequency and impedance units for SI impedance analysis; never infer from numerical magnitudes."""
import re
import unicodedata

FREQ = {'mHz': 1e-3, 'Hz': 1., 'kHz': 1e3, 'MHz': 1e6}
OHM = {'µΩ': 1e-6, 'mΩ': 1e-3, 'Ω': 1., 'kΩ': 1e3, 'MΩ': 1e6}
_WORDS = {
    'hertz':'Hz', 'millihertz':'mHz', 'kilohertz':'kHz', 'megahertz':'MHz',
    'microohm':'µΩ', 'milliohm':'mΩ', 'kiloohm':'kΩ', 'megaohm':'MΩ', 'megohm':'MΩ',
}
UNIT_KEYS = {'frequency_unit','impedance_unit','real_unit','imag_unit'}
_TOKEN = re.compile(r'(?<![A-Za-z0-9])(?:[pnuμµmkMGT]?(?:Hz|Ω|[Oo][Hh][Mm][Ss]?)|rad(?:ian)?s?[/· ]+s(?:ec)?|rpm|(?:[a-z]+-?)?hertz|(?:[a-z]+-?)?ohms?)(?![A-Za-z0-9])',re.I)
_END = re.compile(r'(?:\(\s*([^()]*)\s*\)|\[\s*([^\[\]]*)\s*\]|[/_\s]([^\s/()\[\]]+))\s*$')


def _norm(s):
    return unicodedata.normalize('NFKC',s).strip().replace('μ','µ')


def _unit(s, role):
    text=_norm(s) if isinstance(s,str) else ''
    spelled=text.lower().replace('-','')
    text=_WORDS.get(spelled, _WORDS.get(spelled.removesuffix('s'),text))
    if role!='frequency':
        m=re.fullmatch(r'([uµmkM]?)(?:Ω|[Oo][Hh][Mm][Ss]?)',text)
        if m:text=m[1].replace('u','µ')+'Ω'
    units=FREQ if role=='frequency' else OHM
    if text not in units:
        raise ValueError(f'EIS {role}: unsupported unit {s!r}; require '+', '.join(units))
    return text


def _header_unit(header, role):
    if header is None:return None
    text=_norm(header)
    # A recognized stand-alone unit or one terminal header annotation. Preserve
    # SI prefix case. Do not read Ω out of Ω·cm², or Hz out of a divided quantity.
    if (re.search(r'(?:angular|角频率|omega|(?-i:ω)|log(?:10)?(?:[ _(]|$)|area[- ]?(?:specific|normali[sz]ed)|cm(?:\^?2)|m(?:\^?2))',text,re.I)
            or '%' in text):
        raise ValueError(f'EIS {role}: require linear frequency and total impedance, not {header!r}')
    tokens=list(_TOKEN.finditer(text))
    if not tokens:
        tail=_END.search(text)
        if tail and (tail[1] is not None or tail[2] is not None):
            annotation=(tail[1] or tail[2] or '').strip()
            if annotation not in ('Z','z','f','ln τ'):  # Re(Z)/Im(Z) are not units.
                raise ValueError(f'EIS {role}: unverified unit annotation in {header!r}')
        if re.search(r'(?:rad\s*[/· ]\s*s|radian|rpm|cm(?:\^?2)|m(?:\^?2)|s\s*[-−]\s*1|/)',text,re.I):
            raise ValueError(f'EIS {role}: unsupported or composite unit in {header!r}')
        return None
    m=tokens[0]
    end=_END.search(text)
    terminal=next((v.strip() for v in end.groups() if v is not None),'') if end else ''
    if len(tokens)!=1 or (text!=m[0] and terminal!=m[0]):
        raise ValueError(f'EIS {role}: ambiguous, composite or non-terminal units in {header!r}')
    return _unit(m[0],role)


def positional_headers(job, path, *, technique="EIS"):
    """Read only an explicitly identified XLSX header, not a guessed row or projected alias."""
    cols=job.get('columns')
    if path.suffix.lower()!='.xlsx' or not isinstance(cols,dict) or 'header_row' not in job:
        return None
    import openpyxl
    at=job['header_row']; rows=job.get('rows')
    if (type(at)!=int or not isinstance(rows,list) or len(rows)!=2 or type(rows[0])!=int
            or not 1<=at<rows[0] or not cols or any(type(i)!=int or not 1<=i<=16384 for i in cols.values())):
        raise ValueError(f'{technique} XLSX header_row must precede the declared data rows and columns')
    book=openpyxl.load_workbook(path,read_only=True,data_only=True)
    try:
        if not isinstance(job.get('sheet'),str) or job['sheet'] not in book.sheetnames:
            raise ValueError(f'Select the exact {technique} worksheet for positional headers')
        values=next(book[job['sheet']].iter_rows(min_row=at,max_row=at,max_col=max(cols.values()),values_only=True),())
        if len(values)<max(cols.values()):raise ValueError(f'Missing selected {technique} XLSX source header')
        return {k:values[i-1] for k,i in cols.items()}
    finally:book.close()


def conditions(job, source_headers=None, *, with_components=False):
    """Normalize into Hz and Ω. Legacy unannotated named inputs retain the documented SI contract."""
    cfg={}
    for role in ('frequency','real','imag'):
        selected=job.get(role);cols=job.get('columns')
        if not isinstance(selected,str) or not selected.strip() or isinstance(cols,dict) and selected not in cols:
            raise ValueError(f'Supply a bound EIS {role} column')
        label=cols[selected] if isinstance(cols,dict) else selected
        positional=type(label) is int
        header=source_headers.get(selected) if source_headers is not None else None if positional else label
        if header is not None and not isinstance(header,str):
            raise ValueError('EIS source column header must be text')
        found={}
        unit=_header_unit(header,role)
        if unit:found['source_header']=unit
        for key in ([role+'_unit'] if role=='frequency' else [role+'_unit','impedance_unit']):
            if key in job:found[key]=_unit(job[key],role)
        if len(set(found.values()))>1:raise ValueError(f'EIS {role} unit conflict: {found}')
        if not found and positional:
            raise ValueError(f'EIS positional XLSX selection needs a verified header_row with units or explicit {role}_unit')
        base='Hz' if role=='frequency' else 'Ω'
        use=next(iter(found.values()),base)
        cfg[role]={'field':selected,'source_header':header,'input_unit':use,'output_unit':base,
                   'scale':(FREQ if role=='frequency' else OHM)[use],
                   'basis':list(found) or ['documented_SI_for_unannotated_named_input']}
    # Axis titles describe output; never use them as input-unit provenance.
    axes=job.get('axes')
    if axes is not None:
        if not isinstance(axes,list) or len(axes)!=2 or not all(isinstance(s,str) and s.strip() for s in axes):
            raise ValueError('Supply two EIS output axis titles')
        if job.get('mode')=='drt':
            time=_norm(axes[0])
            match=_END.search(time)
            if match:
                suffix=next(v.strip() for v in match.groups() if v is not None)
                explicit=match[1] is not None or match[2] is not None or match[0].startswith(('/','_'))
                if (explicit or re.fullmatch(r'[unµmkM]?s|min|h|Hz',suffix)) and suffix not in ('s','sec','second','seconds'):
                    raise ValueError('DRT time coordinates are in seconds, not the supplied axis unit')
            axes=axes[1:]
        for axis in axes:
            unit=_header_unit(axis,'real')
            if unit and unit!='Ω':raise ValueError('EIS impedance output uses Ω; axis units disagree')
    components=component_contract(job,cfg)
    return (cfg,components) if with_components else cfg


def si_columns(job, col, source_headers=None, *, with_components=False):
    """Return new arrays in SI, retaining source convention for the imaginary sign."""
    import numpy as np
    contract,components=conditions(job,source_headers,with_components=True)
    if job.get('imaginary') not in ('Im','-Im') or len({job[k] for k in ('frequency','real','imag')})!=3:
        raise ValueError('Declare Im or -Im and select distinct frequency, real and imaginary columns')
    with np.errstate(over='ignore',invalid='ignore',under='ignore'):
        arrays=[]
        for role in ('frequency','real','imag'):
            original=col(job[role]);converted=original*contract[role]['scale']
            if not np.isfinite(converted).all() or np.any((original!=0)&(converted==0)):
                raise ValueError('EIS values overflow or underflow after SI conversion')
            arrays.append(converted)
    f,real,imag=arrays
    result=(f, real + (1j if job['imaginary']=='Im' else -1j)*imag, contract)
    return (*result,components) if with_components else result

# A unit (Ω) does not identify a complex component. E.g., Gamry exports
# Zreal, Zimag and Zmod in the SAME unit. Never guess sign from sample values.
_REAL = re.compile(r"(?<![a-z0-9])(?:re\s*\(\s*z\s*\)|re\s*z|z[\s_.]*(?:real|re|prime)|z\s*'(?!')|real(?:\s+part)?|re|实部)(?![a-z0-9'])",re.I)
_IMAG = re.compile(r"(?<![a-z0-9])(?:im\s*\(\s*z\s*\)|im\s*z|z[\s_.]*(?:imaginary|imag|im|double\s*prime)|z\s*''(?!')|imaginary(?:\s+part)?|imag|im|虚部)(?![a-z0-9'])",re.I)
_MAG = re.compile(r"\|[^|]*\||\b(?:abs|modulus|magnitude|z[\s_.]*(?:mag|mod)|mod\s*\(\s*z\s*\))\b|幅值|模值|绝对值",re.I)
_PHASE = re.compile(r'\b(?:zphz|phase|phz|phi|angle|arg\s*\()|φ|ϕ|相位|相角',re.I)
_FREQUENCY = re.compile(r'\b(?:frequency|freq)\b|频率',re.I)
_OTHER = re.compile(r'\b(?:capacitance|potential|voltage|admittance|current|reactance magnitude|residual|uncertainty|Rct|CPE|sqrt|log(?:10)?|abs)\b|电位|电容|残差|不确定度|(?<![a-z])(?:Δ|delta\s*)[rz]',re.I)

def component(label,*,axis=False):
    """Return (known physical role, explicit component sign). Bare channel IDs are not calibration."""
    if not isinstance(label,str):return None,None
    t=_norm(label).replace('−','-').replace('–','-').replace('′',"'").replace('″',"''").replace('’',"'").replace('”',"''").replace('_',' ').strip()
    if any(arg.strip().casefold()!='z' for arg in re.findall(r'(?<![a-z])(?:re|im)\s*\(([^()]*)\)',t,re.I)):
        raise ValueError(f'Select a direct measured Re(Z) or Im(Z), not {label!r}')
    if _MAG.search(t) or re.search(r'\bmod\s*\(\s*z\s*\)',t,re.I):return 'magnitude',None
    if _PHASE.search(t):return 'phase',None
    if re.search(r'(?<![a-z0-9])(?:\d+(?:\.\d+)?|\.\d+)\s*[×*]\s*(?:re|im|z)|(?:^|\s)conj\s*\(',t,re.I):
        return 'other',None
    if re.search(r'(?:[×*]\s*10\s*(?:\^|[-+]?\d)|10\s*\^\s*[-+]?\d+|\bnormalized\b|归一化)',t,re.I):
        return 'other',None
    if _OTHER.search(t):return 'other',None
    evidence=[]
    for role,pattern in [('real',_REAL),('imag',_IMAG)]:
        for m in pattern.finditer(t):
            pre=t[:m.start()];after=t[m.end():]
            if re.search(r'-\s*\(\s*-\s*$',pre):raise ValueError(f'Unsupported double negation in {label!r}')
            neg=bool(re.search(r'(?:-|\(\s*-\s*\)|\b(?:negative|negated|neg|minus)\b|负)\s*(?:\(\s*)?$',pre,re.I) or re.match(r'\s*(?:\(\s*-\s*\)|(?:\(\s*)?(?:negative|negated|neg|minus)\b)',after,re.I))
            pos=bool(re.search(r'(?:\+|\bpositive\b|正)\s*(?:\(\s*)?$',pre,re.I))
            if pos and neg:raise ValueError(f'Conflicting explicit signs in {label!r}')
            # Instruments sometimes say only "Imaginary channel": this names
            # the role, not whether the vendor stored Im or -Im. The existing
            # explicit job.imaginary remains mandatory for such a source.
            generic=(not axis and not neg and not pos and m[0].casefold() in ('imag','imaginary','虚部')
                     and not re.search(r'\bpart\b|imaginary impedance|阻抗虚部',t,re.I))
            evidence.append((role,None if generic else -1 if neg else 1))
    if not evidence and _FREQUENCY.search(t):evidence.append(('frequency',None))
    roles={k for k,v in evidence};signs={v for k,v in evidence if v is not None}
    if len(roles)>1 or len(signs)>1 or evidence and re.search(r'(?:\b(?:or|versus)\b|\+\s*/\s*-|±|或)',t,re.I):
        raise ValueError(f'Ambiguous complex-component expression {label!r}; select one measured component')
    return next(iter(roles),None),next(iter(signs),None)

def component_contract(job, units):
    declared=job.get('imaginary')
    if declared not in ('Im','-Im'):raise ValueError('Declare whether the selected imaginary source stores Im(Z) or −Im(Z)')
    sign=(-1 if declared=='-Im' else 1)
    actual=None
    for role in ('frequency','real','imag'):
        field=job[role];original=units[role]['source_header']
        # Use the selected measurement's header, not an alias that can name
        # any input column. A source-less positional alias is not independent
        # evidence, but must not explicitly contradict the declared role.
        for label in [original if original is not None else field]:
            found,mark=component(label)
            if found and (role!=found or role=='real' and mark==-1 or role=='imag' and mark is not None and mark!=sign):
                raise ValueError(f'EIS {role} binding conflicts with {label!r} or declared {declared}. No absolute value or sign guessed.')
            if role=='imag' and label==original:actual=mark
    ny='-Im'
    if job.get('mode')=='eis_fit' and job.get('axes') is not None:
        axes=job['axes']
        xr,xs=component(axes[0],axis=True);yr,ys=component(axes[1],axis=True)
        if xr not in (None,'real') or xs==-1 or yr not in (None,'imag'):
            raise ValueError('Nyquist fit axes need Re(Z) horizontally and Im(Z) or −Im(Z) vertically; phase, modulus and switched axes are not this plot')
        if yr=='imag' and ys==1:ny='Im'
    return {'source_imaginary':declared,'independent_source_sign':'Im' if actual==1 else '-Im' if actual==-1 else None,
            'nyquist_ordinate':ny,'nyquist_factor':1 if ny=='Im' else -1,'residual_imaginary':'Im(observed) − Im(model)',
            'scope':'Selected measured component/sign and display convention only; no absolute values, electrode assignment or equivalent-circuit validation inferred.'}
