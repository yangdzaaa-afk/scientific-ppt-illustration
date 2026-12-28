# SPDX-License-Identifier: MIT
"""Full, already transformed Bruker 1D real spectrum, never an acquisition FID."""
from decimal import Decimal
from hashlib import sha256
import math
import os
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory

HELP = ("Attach the two original files <experiment number>/pdata/<processing number>/1r and procs from the same "
        "preserved processing directory. Only a complete processed 1D real spectrum is plotted; "
        "no FID processing, re-referencing, integration or peak assignment.")
KEYS=set("AXTYPE AXLEFT AXRIGHT AXUNIT AXNUC BYTORDP DTYPP FT_mod FTSIZE NC_proc OFFSET PPARMOD REVERSE SF SI STSI STSR SW_p XDIM YMAX_p YMIN_p".split())
NUM=r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d{1,3})?"
EXP=r"[1-9][0-9]{0,8}"


def has_instrument_source(paths):
    return any(Path(p).name in ('1r','procs','fid','acqus','ser','2rr','proc2s') for p in paths)


def explicit(request,paths):
    # A complete task and an actual named source role (or no attachment) can
    # override a fuzzy scene ranking. Names, incidental mentions, and generic
    # extra attachments cannot do so on their own.
    if not paths and not re.search(r'bruker|1r.{0,8}procs|procs.{0,8}1r',request,re.I):return False
    return (not paths or has_instrument_source(paths)) and requested(request)


def intent(text,paths):
    if explicit(text,paths):return True
    # Raw acquisition is a distinct request/diagnostic, never a ppm plot.
    if not {Path(p).name for p in paths}.intersection({'fid','ser','acqus'}):return False
    s=text.casefold()
    return bool(re.search(r'nmr|核磁|bruker|fid|ppm',s) and re.search(r'画|绘|生成|做成|\b(?:plot|draw)\b',s)
                and re.search('ppt|powerpoint',s) and not re.search(r'图注|标题|配色|参考|\b(?:caption|title|style|reference)\b',s))


def requested(text):
    q=re.sub(r'[\s。.!！]+','',text.casefold())
    zh=(r'(?:请)?(?:把|将|用)?(?:这组|这份|这些|本次)?(?:同次处理的)?(?:bruker)?'
        r'(?:已处理的?(?:一维|1d)?(?:核磁|nmr)(?:共振)?谱(?:图)?|(?:一维|1d)(?:核磁|nmr)谱(?:图)?|'
        r'(?:1r(?:与|和|及|、|\+)procs|procs(?:与|和|及|、|\+)1r)(?:的?(?:一维|1d)?(?:核磁|nmr)?谱(?:图)?)?)'
        r'(?:画成|画为|绘制为|绘成|生成|做成|输出为)(?:一张)?(?:原生)?(?:可编辑)?(?:的)?(?:pptx?|powerpoint)(?:图表|曲线图|单页)?')
    en=r'(?:please)?(?:plot|draw|render)(?:the|this|my)?bruker(?:processed1dnmr(?:spectrum)?|1dnmrprocessedspectrum|1randprocs)(?:as|in|to)(?:an?)?(?:native)?(?:editable)?(?:powerpoint|pptx?)(?:chart|slide)?'
    return bool(re.fullmatch(zh,q) or re.fullmatch(en,q))


def _pair(paths):
    p=[Path(v) for v in paths]
    if any(v.name in ('fid','ser','acqus') for v in p):
        raise ValueError("FID/ser plus acqus is a time-domain acquisition, not a processed ppm spectrum. "+HELP)
    if len(p)!=2 or {v.name for v in p}!={'1r','procs'}:raise ValueError(HELP)
    binary,params=(next(v for v in p if v.name==key) for key in ('1r','procs'))
    folder=binary.parent
    if (binary.is_symlink() or params.is_symlink() or folder!=params.parent or folder.parent.name!='pdata'
        or not re.fullmatch(EXP,folder.name) or not re.fullmatch(EXP,folder.parent.parent.name)):
        raise ValueError(HELP)
    return binary,params


def _status(raw):
    if not 1<len(raw)<=1_048_576:raise ValueError("Unsupported procs size")
    lines=raw.decode('latin1').splitlines()
    if (not re.match(r'^##TITLE=\s*Parameter file,\s*TopSpin\b',lines[0],re.I) or
        not any(re.fullmatch(r'##DATATYPE=\s*Parameter Values\s*',x,re.I) for x in lines) or
        not any(re.match(r'^##ORIGIN=\s*Bruker\b',x,re.I) for x in lines) or not re.fullmatch(r'##END=\s*',lines[-1])):
        raise ValueError("Expected complete TopSpin processing-status JCAMP parameters")
    d={};last=None
    for line in lines:
        clean=line.split('$$',1)[0].strip()
        if not clean:continue
        if not clean.startswith('##'):
            if last in KEYS:raise ValueError("Unrecognized continued status parameter "+last)
            continue
        m=re.fullmatch(r"##\$([A-Za-z0-9_]+)=(.*)",clean);last=m[1] if m else None
        if last in KEYS:
            if last in d or len(m[2])>96:raise ValueError("Ambiguous processing-status field "+last)
            d[last]=m[2].strip()
    if KEYS-d.keys():raise ValueError('Missing procs fields: '+', '.join(sorted(KEYS-d.keys())))
    return d


def read(paths):
    binary,params=_pair(paths)
    if params.stat().st_size>1_048_576:raise ValueError('Unsupported procs size')
    status_bytes=params.read_bytes();d=_status(status_bytes)
    def integer(k):
        if not re.fullmatch(r'[+-]?\d{1,11}',d[k]):raise ValueError("Expected integer "+k)
        return int(d[k])
    def dec(k):
        if not re.fullmatch(NUM,d[k]):raise ValueError("Expected finite number "+k)
        v=Decimal(d[k])
        if not v.is_finite() or not math.isfinite(float(v)):raise ValueError("Non-finite "+k)
        return v
    n=integer('SI');xd=integer('XDIM');endian=integer('BYTORDP');nc=integer('NC_proc')
    # TopSpin documents XDIM for multidimensional submatrices. A complete
    # 1D 1r can report zero (no reordering); never use it to size or pad data.
    # Keep nonzero layouts within the existing checked positive range.
    if (not 2<=n<=65536 or integer('PPARMOD')!=0 or integer('FT_mod')!=6 or integer('DTYPP')!=0 or
        endian not in (0,1) or not -32<=nc<=32 or integer('STSR')!=0 or integer('STSI')!=n or integer('FTSIZE')!=n
        or (xd!=0 and (not 1<=xd<=n or n%xd)) or d['REVERSE'].casefold()!='no' or integer('AXTYPE')!=0
        or dec('AXLEFT')!=0 or dec('AXRIGHT')!=0 or d['AXUNIT'] not in ('<>','<ppm>')):
        raise ValueError('Unsupported, clipped, padded, reversed, non-ppm or non-1D processing layout. '+HELP)
    if d['AXNUC'] not in ('<1H>','<13C>'):raise ValueError('Use a declared supported nucleus (1H or 13C)')
    width,frequency,left=dec('SW_p'),dec('SF'),dec('OFFSET')
    if not (0<width<=10_000_000 and 0<frequency<=2_000 and abs(left)<=10_000):
        raise ValueError('Unsupported positive sweep/reference or ppm offset')
    if binary.stat().st_size!=n*4:raise ValueError('1r byte length must be exactly 4 × SI; no padding or truncation inferred')
    data=binary.read_bytes()
    if len(data)!=n*4:raise ValueError('1r changed during read')
    words=[v for v, in struct.iter_unpack(('>' if endian else '<')+'i',data)]
    if min(words)>=max(words) or (min(words),max(words))!=(integer('YMIN_p'),integer('YMAX_p')):
        raise ValueError('1r signed extrema do not corroborate this procs. Check run, byte order and status; no automatic substitution.')
    step=width/(frequency*n)
    rows=[(float(left-i*step),math.ldexp(float(y),nc)) for i,y in enumerate(words)]
    if any(x2>=x1 for (x1,_),(x2,_) in zip(rows,rows[1:])):raise ValueError('Unresolvable ppm grid')
    src_hash=sha256(data).hexdigest();phash=sha256(status_bytes).hexdigest()
    info={'mode':'bruker_processed_1d','file':binary.name,'source_sha256':src_hash,'procs_sha256':phash,
          'experiment_number':binary.parents[2].name,'processing_number':binary.parent.name,
          'source_pairing':'explicit files from the same native experiment/pdata/process directory; checked length and stored extrema, no embedded pair ID',
          'stored_extrema':[min(words),max(words)],'points':n,'nucleus':d['AXNUC'][1:-1],
          'x_label':'Chemical shift (ppm)','y_label':'Processed intensity (arbitrary units)','x_first':rows[0][0],'x_last':rows[-1][0],
          'x_mapping':'OFFSET - i * SW_p / (SF * SI), zero-based index; stored reference, not a new calibration',
          'y_mapping':'float(stored signed int32) * 2**NC_proc; sampled byte offset 4*i',
          'record_bytes':4,'source_order':'unchanged, decreasing ppm; high ppm at left','parameters':{k:d[k] for k in sorted(KEYS)},
          'transformations':'no FFT, phase, baseline, new reference, normalization, integration or assignment'}
    return info,rows


def inspect(request,paths):
    if any(Path(p).name in ('fid','ser','acqus') for p in paths):return {},'FID/ser and acqus describe time-domain data; do not infer a processed ppm spectrum. '+HELP
    if not requested(request):return {},'This path only plots the existing 1D processed spectrum unchanged. '+HELP
    try:return read(paths)[0],None
    except (ValueError,OSError,OverflowError) as e:return {},str(e)


def build(request,frozen,dest,expected):
    from workflow_engine import _digest
    from tabular_slide import build_sampled_line
    if not requested(request):raise ValueError(HELP)
    binary,params=_pair(frozen)
    info,rows=read(frozen)
    if info!=expected or frozen[binary]!=info['source_sha256'] or frozen[params]!=info['procs_sha256']:
        raise ValueError('Frozen 1r/procs pair changed before drawing')
    if dest.suffix.casefold()!='.pptx' or dest.exists() or dest.is_symlink():raise ValueError('Supply one new .pptx path')
    dest.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=dest.parent) as td:
        tmp,report=build_sampled_line(binary,frozen[binary],Path(td)/'native.pptx',info,rows,
                        title=info['nucleus']+' NMR — processed spectrum',chart_name='Processed real spectrum',mode=info['mode'])
        if any(_digest(p)!=h for p,h in frozen.items()):raise ValueError('Source pair changed during spectrum assembly')
        os.link(tmp,dest)
    return dest,report
