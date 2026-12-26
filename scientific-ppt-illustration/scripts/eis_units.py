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


def conditions(job, source_headers=None):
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
    return cfg


def si_columns(job, col, source_headers=None):
    """Return new arrays in SI, retaining source convention for the imaginary sign."""
    import numpy as np
    contract=conditions(job,source_headers)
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
    return f, real + (1j if job['imaginary']=='Im' else -1j)*imag, contract
