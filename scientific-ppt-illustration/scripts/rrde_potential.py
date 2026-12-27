# SPDX-License-Identifier: MIT
"""Validate the measured RRDE x coordinate. A label is never a reference calibration."""
import re
import unicodedata

_SCALE = {'V':1., 'mV':1e-3, 'µV':1e-6}
_VOLT = re.compile(r'(?<![A-Za-z0-9])(?:[fpnuµmkMGT]?V|(?:micro|milli|kilo)?volts?)(?![A-Za-z0-9])',re.I)
_NAMES = {'rhe':'RHE','she':'SHE','nhe':'NHE','sce':'SCE','ag/agcl':'Ag/AgCl',
          'ag/agno3':'Ag/AgNO3','hg/hgo':'Hg/HgO','hg/hg2so4':'Hg/Hg2SO4','li/li+':'Li/Li+','fc/fc+':'Fc/Fc+'}
_REF = re.compile(r'(?<![A-Za-z0-9])(?:RHE|SHE|NHE|SCE|Ag\s*/\s*Ag(?:Cl|NO3)|Hg\s*/\s*Hg(?:O|2SO4)|Li\s*/\s*Li\+|Fc\s*/\s*Fc\+)(?![A-Za-z0-9])',re.I)
_VS = re.compile(r'(?<![A-Za-z])(?:vs\.?|versus)(?![A-Za-z])|相对于|参比(?:电极)?[：:=]',re.I)
_OTHER = re.compile(r'\b(?:time|rpm|current|scan rate|frequency|energy|overpotential|cell voltage)\b|过电位|扫描速率|电流|转速|时间|频率|全电池电压|η|(?<![A-Za-z0-9])(?:eV|[mµkn]?Hz|[mµn]?A|rpm|ms|min)(?![A-Za-z0-9])',re.I)
_QUALIFIER = re.compile(r'KCl|NaOH|KOH|saturated|saturat(?:ed|ion)|sat\.|\d\s*(?:M\b|mM\b|°|mol\b)|pH\s*\d',re.I)
_CROSS = {'reference_offset','reference_offset_v','potential_offset_v','potential_calibration',
          'reference_conversion','reference_shift_v','potential_shift_v','offset_v','output_reference',
          'input_reference','source_reference','input_potential_unit','reference_electrode'}
_DECL = {'potential_unit','potential_reference'}


def _norm(s):
    return unicodedata.normalize('NFKC',s).strip().replace('μ','µ')


def _unit(s):
    if not isinstance(s,str):raise ValueError('RRDE potential_unit must be V, mV or µV')
    unit=_norm(s)
    unit={'volts':'V','volt':'V','millivolts':'mV','millivolt':'mV','microvolts':'µV','microvolt':'µV'}.get(unit.casefold(),unit)
    if unit=='uV':unit='µV'
    if unit not in _SCALE:raise ValueError('Unsupported RRDE potential unit: '+s)
    return unit


def _label(label):
    """Read standalone voltage units and a literal reference, keeping stated electrode conditions."""
    if not isinstance(label,str):return None,None
    text=_norm(label); volts=list(_VOLT.finditer(text)); refs=list(_REF.finditer(text)); markers=list(_VS.finditer(text))
    if len(volts)>1 or len(refs)>1 or len(markers)>1:
        raise ValueError(f'Ambiguous RRDE potential scale or reference: {label}')
    unit=None
    if volts:
        v=volts[0];unit=_unit(v[0])
        if re.search(r'(?:10\s*[\^+−-]\s*[+−-]?\d+|\d+(?:\.\d+)?(?:[Ee][+−-]?\d+)?)\s*(?:[×*]\s*)?$',text[:v.start()]):
            raise ValueError(f'RRDE potential: numeric scale attached to the voltage unit is unsupported: {label}')
        if re.match(r'\s*(?:[/·×*]\s*[^\s)\]]|s\s*[-−]\s*1)',text[v.end():],re.I):
            raise ValueError(f'RRDE potential requires voltage, not a compound unit: {label}')
    if not refs:
        if markers:raise ValueError(f'Unverified RRDE reference identity: {label}')
        return unit,None
    ref=refs[0]
    if (markers and (ref.start()<markers[0].end() or text[markers[0].end():ref.start()].strip(' \t([,:'))
            or _QUALIFIER.search(text[:ref.start()])):
        raise ValueError(f'Unverified RRDE potential reference qualification: {label}')
    # A trailing scale is not part of the reference. All other qualifier
    # content survives; never equate Ag/AgCl (sat. KCl) with Ag/AgCl (3 M KCl).
    tail=text[ref.end():]
    if volts and volts[0].start()>=ref.end():
        i=volts[0].start()-ref.end();tail=tail[:i]+tail[i+len(volts[0][0]):]
    qualifier=''.join(ch for ch in tail if not ch.isspace() and ch not in '()[],;:').rstrip('/_')
    key=_NAMES[re.sub(r'\s+','',ref[0]).casefold()]
    return unit, key + (' ['+qualifier+']' if qualifier else '')


def conditions(job, config=None, *, headers=None):
    cfg=config or {}
    if (_DECL|_CROSS).intersection(cfg) or _CROSS.intersection(job):
        raise ValueError('Declare source potential units/reference per RRDE job; reference calibration/offset is not performed here')
    x=job.get('x');axes=job.get('axes')
    if (not isinstance(x,str) or not x.strip() or not isinstance(axes,list) or len(axes)!=2
            or not all(isinstance(a,str) and a.strip() for a in axes)):
        raise ValueError('Supply the RRDE x column and two explicit axes')
    cols=job.get('columns')
    sel=cols.get(x) if isinstance(cols,dict) else x
    if sel is None:raise ValueError('Missing bound RRDE potential column')
    raw=headers.get(x) if headers is not None else sel if isinstance(sel,str) else None
    # A bare channel ID such as "v" is not independent instrument evidence.
    src,ref=(None,None) if isinstance(raw,str) and raw.strip() in ('v','V') else _label(raw)
    dst,target=_label(axes[0]); evidence=[]
    if src or ref:evidence.append('original_source_header')
    if 'potential_unit' in job:
        u=_unit(job['potential_unit'])
        if src and src!=u:raise ValueError('RRDE potential unit conflicts with the source header')
        src=u;evidence.append('job.potential_unit')
    if 'potential_reference' in job:
        s=job['potential_reference']
        if not isinstance(s,str) or not _REF.match(_norm(s)):
            raise ValueError('Give an explicit RRDE source electrode reference')
        u,declared=_label(s)
        if u or not declared or ref and declared!=ref:
            raise ValueError('RRDE potential reference conflicts with the source header or is unverified')
        ref=declared;evidence.append('job.potential_reference')
    if any((src,ref,dst,target)) and any(_OTHER.search(_norm(v)) for v in (raw,axes[0]) if isinstance(v,str)):
        raise ValueError('RRDE electrode potential and a different physical coordinate cannot be relabelled')
    if ref and target and ref!=target:
        raise ValueError(f'RRDE potential reference mismatch ({ref} vs {target}); supply already calibrated data, not a relabelled axis')
    if evidence and ((target and not ref) or (dst and not src)):
        raise ValueError('Incomplete RRDE source potential identity; supply the missing potential_unit or potential_reference')
    return {'x':x,'source_header':raw,'source_unit':src,'source_reference':ref,'axis_title':axes[0],
            'axis_unit':dst,'axis_reference':target,'output_unit':dst or src,'multiplier':_SCALE[src]/_SCALE[dst] if src and dst else 1.,
            'basis':evidence or ['legacy_verbatim_coordinate_no_independent_source_evidence'],
            'reference_conversion':'none; no electrode offset, pH, temperature or calibration inferred'}


def values(job,col,config=None,*,headers=None):
    import numpy as np
    proof=conditions(job,config,headers=headers);raw=col(job['x'])
    with np.errstate(over='ignore',invalid='ignore',under='ignore'):x=raw*proof['multiplier']
    if not np.isfinite(x).all() or np.any((raw!=0)&(x==0)):
        raise ValueError('RRDE potential exceeds finite precision during unit conversion')
    return x, proof
