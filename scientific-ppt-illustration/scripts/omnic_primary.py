# SPDX-License-Identifier: MIT
"""Bounded OMNIC SPA primary spectrum -> an editable quantitative XY chart.

Independent implementation of the counted record directory / spectral-header facts
documented by SpectroChemPy. No vendor library, filename heuristic or scan for
plausible numeric blocks. Coordinates are derived from the declared endpoints.
"""
from hashlib import sha256
import math
from pathlib import Path
import re
import struct

HELP = ('请明确要求把一份 SPA 的主谱按原始横轴和信号画成原生可编辑 PPT。'
        '仅支持已核的一般头与唯一主谱；不做背景扣除、变换、叠谱或寻峰。')
LIMIT = 16 * 1024 * 1024
X_KIND = {1: 'Wavenumber (cm⁻¹)'}  # Restrict to the documented SPA spectral-order family.
Y_KIND = {15: 'Single beam', 16: 'Transmittance (%)', 17: 'Absorbance'}

def _scope(request):
    # Do not turn a more complex request (interpretation, matching, other files,
    # baseline subtraction, unit conversion or a negation) into a simple plot.
    q = re.sub(r'\s+', '', request).casefold().strip('。.!！')
    ref = r'(?:(?:这份|这个|附件中的?|提供的|一份|这张|这个附件的))?(?:(?:omnic)?spa(?:文件)?)(?:的)?(?:(?:红外)?(?:主光谱|主谱|原始主谱|光谱))?'
    preserve = r'(?:(?:按|保持)(?:原始|原)(?:横轴和信号|采集顺序|始顺序|顺序))?'
    ppt = r'(?:(?:原生(?:可编辑)?|可编辑(?:的原生)?)(?:的)?)?(?:pptx?|powerpoint)(?:原生)?(?:图表|折线图|曲线图|单页)?'
    return bool(re.fullmatch(r'(?:请)?(?:把|将|用)?'+ref+preserve+r'(?:画成|绘成|绘为|绘制为|生成|做成|输出为|转为|转换为)'+ppt,q)
                or re.fullmatch(r'(?:请)?用'+ppt+r'(?:画|绘制)'+ref,q)
                or re.fullmatch(r'(?:please)?(?:plot|draw|render|export)(?:the)?(?:primaryspectrum|spectrum)from(?:this|the|my|theattached)?(?:omnic)?spa(?:file)?(?:as|to|in)(?:an?)?(?:native|editable|nativeeditable)?(?:powerpoint|pptx?)(?:chart|slide)?',q))

def read(path):
    path = Path(path)
    if path.suffix.lower() != '.spa':
        raise ValueError('Expected one OMNIC .spa file.')
    with path.open('rb') as f:
        raw = f.read(LIMIT+1)
    if len(raw) > LIMIT or len(raw)<320 or raw[:18]!=b'Spectral Data File':
        raise ValueError('Unsupported SPA signature, size or counted-directory layout.')
    count, = struct.unpack_from('<H', raw, 294)
    end = 304 + 16*count
    if not 2<=count<=512 or end>len(raw):
        raise ValueError('Invalid or unsupported SPA record count.')
    records=[]; spans=[]
    for i in range(count):
        at=304+16*i
        kind, pos, size=struct.unpack_from('<BxII',raw,at)
        if size==0 and kind in (0,1) and pos==0 and i==count-1:
            continue
        if size==0 or pos<end or pos+size>len(raw):
            raise ValueError('Truncated or unsupported SPA directory entry.')
        records.append((kind,pos,size,i)); spans.append((pos,pos+size))
    ordered=sorted(spans)
    if any(next_start<stop for (_,stop),(next_start,_) in zip(ordered,ordered[1:])):
        raise ValueError('Overlapping SPA directory records not supported.')
    def single(k,what):
        hits=[v for v in records if v[0]==k]
        if len(hits)!=1:
            raise ValueError('Need one '+what+' record, not an interferogram, an auxiliary channel or an ambiguous primary.')
        return hits[0]
    _,head,hs,hi=single(2,'SPA general header')
    _,data,ds,di=single(3,'SPA primary spectrum')
    if hs<24:
        raise ValueError('Truncated SPA general header.')
    n,=struct.unpack_from('<I',raw,head+4)
    xk,yk=raw[head+8],raw[head+12]
    x0,x1=struct.unpack_from('<ff',raw,head+16)
    if not 2<=n<=10_000 or ds!=4*n:
        raise ValueError('SPA primary sample count and float32 block length must agree (2–10,000 points).')
    if xk not in X_KIND or yk not in Y_KIND or not all(map(math.isfinite,(x0,x1))) or not x0>x1:
        raise ValueError('Unsupported or ambiguous SPA axis/quantity or endpoints; supply a reviewed export.')
    ys=[y for (y,) in struct.iter_unpack('<f', memoryview(raw)[data:data+ds])]
    if not all(map(math.isfinite,ys)):
        raise ValueError('Nonfinite primary observations; no interpolation or substitution.')
    xs=[x0+i*(x1-x0)/(n-1) for i in range(n)]
    xs[-1]=x1
    if len(set(xs))!=n:
        raise ValueError('Declared SPA grid collapses distinct sample positions.')
    info=dict(mode='omnic_primary_spectrum',file=path.name,source_sha256=sha256(raw).hexdigest(),
              layout='OMNIC counted 16-byte records',record_count=count,header_record_index0=hi,
              header_byte_offset=head,primary_record_index0=di,primary_key=3,primary_byte_offset=data,
              primary_byte_count=ds,primary_sha256=sha256(raw[data:data+ds]).hexdigest(),
              ignored_associated_ifgs=sum(k in (102,103) for k,_,_,_ in records),
              points=n,x_code=xk,y_code=yk,x_label=X_KIND[xk],y_label=Y_KIND[yk],
              x_first=x0,x_last=x1,source_order='descending' if x1<x0 else 'ascending',
              x_mapping='linear grid from general-header endpoints and point count; not pointwise measured x',
              y_mapping='index i (zero-based) -> little-endian float32 at primary_byte_offset + 4*i',
              transformations='none; original primary signal and sampling order; no baseline or peak assignment')
    return info,list(zip(xs,ys))

def inspect(request,paths):
    if len(paths)!=1 or not _scope(request):
        return {},HELP
    try:
        return read(paths[0])[0],None
    except (OSError,ValueError,struct.error) as exc:
        return {},str(exc)

def build(request,frozen,dest,expected):
    if not _scope(request) or len(frozen)!=1 or dest.suffix.lower()!='.pptx':
        raise ValueError(HELP)
    path,digest=next(iter(frozen.items()))
    info,rows=read(path)
    if info!=expected or info['source_sha256']!=digest:
        raise ValueError('Frozen SPA input changed before native chart generation.')
    from tabular_slide import build_sampled_line
    return build_sampled_line(path,digest,dest,info,rows,title='Primary spectrum',
                              chart_name='OMNIC primary spectrum',mode='native_spa_primary_chart')
