# SPDX-License-Identifier: MIT
"""Read stored Athena arrays, not a Perl interpreter or an XAFS analysis engine."""
import csv
import hashlib
import json
import re
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from decimal import Decimal, InvalidOperation

BOUNDARY = "Only stored project arrays and explicitly recorded state. No raw beamline-file claim, energy shift, rescaling, normalization, k weighting, Fourier transform or fit."
HELP = "列出这份 Athena PRJ 的谱组和通道；或：从 Athena PRJ 导出组 abcde 的 x 和 i0 为 CSV。使用读出的组 ID，不按显示标签猜选。"
LIMIT = 4_000_000
EXPANDED = 12_000_000
CHANNELS = ('x', 'y', 'i0', 'signal', 'stddev')
STATE = ('datatype','is_xmu','is_chi','is_xanes','is_xmudat','is_nor','is_merge','generated','rebinned','is_kev','bkg_eshift','bkg_kw','fft_kw','plot_scale','plot_yoffset')
ID = r'[a-zA-Z][a-zA-Z0-9_]{0,63}'
DEC = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z')
SIG = re.compile(r'#?\s*Athena project file\s*--\s*(?:Demeter|Athena) version\s+\d+(?:\.\d+){1,3}(?:\b|$)',re.I)
def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError('Duplicate Athena key; cannot establish identity')
        d[k]=v
    return d
def number(v):
    if not isinstance(v,str) or len(v)>80 or not DEC.fullmatch(v):raise ValueError('Stored channel contains a non-decimal record')
    try: n=Decimal(v)
    except InvalidOperation as exc:raise ValueError('Invalid numeric literal') from exc
    if not n.is_finite() or (n and abs(n.adjusted())>308):raise ValueError('Stored numeric literal is outside supported range')
    return v
def decode(raw):
    if not raw.startswith(b'\x1f\x8b'):return raw,'plain'
    obj=zlib.decompressobj(16+zlib.MAX_WBITS)
    try: body=obj.decompress(raw,EXPANDED+1)
    except zlib.error as exc: raise ValueError('Invalid gzip project') from exc
    if len(body)>EXPANDED or not obj.eof or obj.unconsumed_tail or obj.unused_data:
        raise ValueError('Need one complete bounded gzip member with no trailing data')
    return body,'gzip'
def json_budget(text):
    # Bound the tree before json.loads allocates per-element Python objects.
    depth=0;marks=0;quote=False;escape=False
    for ch in text:
        if quote:
            if escape:escape=False
            elif ch==chr(92):escape=True
            elif ch=='"':quote=False
        elif ch=='"': quote=True
        elif ch in '[{':
            depth+=1;marks+=1
            if depth>24:raise ValueError('Athena metadata nesting exceeds limit')
        elif ch in ']}':depth-=1
        elif ch in ',:':marks+=1
        if marks>520000:raise ValueError('Athena project inventory exceeds limit')
def declared_axes(state):
    tag=state.get('datatype')
    flags=lambda k:state.get(k) in ('1',True)
    known=[k for k in ('is_chi','is_xmu','is_xanes','is_xmudat') if flags(k)]
    if tag=='chi' and any(v!='is_chi' for v in known) or tag in ('xmu','xanes') and 'is_chi' in known:return 'unresolved: conflicting saved group declarations'
    if tag is None:
        if known==['is_chi']:tag='chi'
        elif known and set(known)<={'is_xmu','is_xanes'}:tag='xmu'
    if tag=='chi':return 'stored k / chi, according to saved group type; stored weighting not independently established'
    if tag in ('xmu','xanes'):return 'stored energy / absorption ordinate, according to saved group type; not evidence of raw or normalized state'
    return 'stored x / y; physical roles not established'
def project_data(path):
    p=Path(path)
    if p.suffix.lower()!='.prj' or not p.is_file() or p.is_symlink():raise ValueError('Attach one regular Athena .prj')
    with p.open('rb') as f:raw=f.read(LIMIT+1)
    if len(raw)>LIMIT:raise ValueError('Athena file exceeds 4 MB')
    data,pack=decode(raw)
    try:text=data.decode('utf-8-sig')
    except UnicodeError as exc:raise ValueError('Project is not supported UTF-8 text; export this group in Athena') from exc
    if '\0' in text:raise ValueError('Binary project not supported')
    if text.lstrip().startswith('{'):
        json_budget(text)
        try:
            obj=json.loads(text,object_pairs_hook=unique,parse_float=str,parse_int=str,parse_constant=lambda s: (_ for _ in ()).throw(ValueError('Nonfinite JSON number')))
        except RecursionError as exc:raise ValueError('Nested project exceeds limits') from exc
        if not isinstance(obj,dict) or not isinstance(obj.get('_____header1'),str) or not SIG.match(obj['_____header1']):raise ValueError('Missing Athena project header')
        order=obj.get('_____order')
        if not isinstance(order,list) or not 1<=len(order)<=128 or not all(isinstance(v,str) and re.fullmatch(ID,v) for v in order) or len(set(order))!=len(order) or set(order)!={k for k in obj if not k.startswith('_____')}:
            raise ValueError('Missing, duplicated or inconsistent Athena group order')
        records=[(k,obj[k],{c:f'/{k}/{c}' for c in CHANNELS}) for k in order];dialect='Athena JSON'
    else:
        from athena_text_records import records as old
        records=old(text);dialect='Athena legacy literal records'
    groups=[];arrays={}
    for k,g,loc in records:
        if not isinstance(g,dict) or not isinstance(g.get('args'),dict) or not {'x','y'}<=set(g):raise ValueError('Group needs stored x and y arrays and args')
        if set(g)-{'args','xdi',*CHANNELS}: raise ValueError('Unrecognized group field; do not silently omit possible arrays')
        args=g['args']; channels={}
        for c in CHANNELS:
            if c not in g: continue
            if not isinstance(g[c],list) or not 1<=len(g[c])<=100000:raise ValueError('Unsupported channel or channel length')
            channels[c]=[number(v) for v in g[c]]
        lengths={c:len(v) for c,v in channels.items()}
        mismatched=[c for c,n in lengths.items() if n!=lengths['x']]
        label=args.get('label'); state={}
        for a in STATE:
            if a in args:
                if not isinstance(args[a],(str,bool)) or len(str(args[a]))>128:raise ValueError('Non-scalar saved processing state')
                state[a]=args[a]
        if label is not None and (not isinstance(label,str) or len(label)>256 or any(ord(c)<32 for c in label)):raise ValueError('Unsupported display label')
        groups.append(dict(id=k,label=label,points=lengths['x'],channels=list(channels),channel_lengths=lengths,unaligned_with_x=mismatched,locations={c:loc[c] for c in channels},saved_parameters=state,declared_xy=declared_axes(state),
                           units='not independently established for the stored columns; input is_kev is not a stored-unit declaration'))
        arrays[k]=channels
    return dict(format=dialect,compression=pack,source_sha256=hashlib.sha256(raw).hexdigest(),groups=groups,group_count=len(groups),scope=BOUNDARY),arrays
def request(text,attached=False):
    # Literal actions only: never turn a processing, manuscript or mixed request into an export.
    if not isinstance(text,str) or len(text)>1500:return None
    q=text.strip().rstrip('。.!！').strip()
    if not re.search(r'Athena|(?<![A-Za-z])PRJ(?![A-Za-z])',q,re.I):return None
    if re.search(r'图注|论文|主文|改稿|审稿|manuscript|caption|reviewer',q,re.I):return None
    noun=r'(?:这份|这个|所附|我的)?\s*(?:Athena\s*(?:\.?(?:PRJ)|项目(?:文件)?)?|\.?PRJ(?:文件)?)'
    if re.fullmatch(r'(?:请)?(?:列出|清点|查看)\s*'+noun+r'\s*(?:里的|中的|的)?(?:所有)?(?:谱组|组)(?:和|及|与)(?:已保存的?)?(?:数组|通道)',q,re.I) or re.fullmatch(r'(?:inspect|list) (?:the |this )?Athena (?:project|PRJ)(?: file)? groups and (?:stored )?(?:arrays|channels)',q,re.I):return {'delivery':'inventory'}
    m=re.fullmatch(r'(?:请)?从\s*'+noun+r'\s*(?:中)?导出\s*(?:谱组|组)\s*('+ID+r')\s*(?:的)?\s*(?:已保存的?)?\s*x\s*(?:和|与)\s*(y|i0|signal|stddev)\s*(?:为|到)\s*CSV',q,re.I) or re.fullmatch(r'export stored x and (y|i0|signal|stddev) from (?:the )?Athena (?:PRJ|project) group ('+ID+r') to CSV',q,re.I)
    if m:
        a,b=m.groups(); key,chan=(b,a) if q.lower().startswith('export') else (a,b)
        return {'delivery':'csv','group':key,'channel':chan.lower()}
    if re.search(r'列出|清点|导出|查看|\blist\b|\bexport\b|\binspect\b',q,re.I):return {'issue':HELP}
    return None
def summary(index):
    shown=index.get('groups',[])[:16]
    remainder=max(0,index.get('group_count',0)-len(shown))
    return {k:index[k] for k in ('group_count','compression','format') if k in index}|({'remaining_groups':remainder,'details':'Run the read-only inventory with --execute for all groups'} if remainder else {})|{'groups':[{k:g[k] for k in ('id','label','channels','points','channel_lengths','unaligned_with_x','saved_parameters','declared_xy')} for g in shown]}
def pairing_issue(arrays,scope):
    group=arrays.get(scope.get('group'),{})
    column=scope.get('channel')
    if column not in group:return 'Select an exact stored group ID and channel from the inventory; labels may repeat'
    nx,ny=len(group['x']),len(group[column])
    if nx!=ny:return f'Stored x has {nx} points but {column} has {ny}; no row alignment is established. No truncation, padding, or resampling.'
    return None
def bind(path,scope):
    if scope.get('issue'):return {},scope['issue']
    index,arrays=project_data(path)
    return index,pairing_issue(arrays,scope) if scope['delivery']=='csv' else None
def run(path,expected,scope,out):
    index,all_values=project_data(path)
    if index['source_sha256']!=expected:raise ValueError('Athena project changed after source binding')
    if scope['delivery']=='inventory':
        if out:raise ValueError('Inventory only; omit output')
        return None,dict(index,delivery='athena_stored_inventory')
    group=scope['group'];channel=scope['channel']
    if issue:=pairing_issue(all_values,scope):raise ValueError(issue)
    dest=Path(out)
    if dest.exists() or dest.is_symlink() or dest.suffix or not dest.parent.is_dir():raise ValueError('Supply a new output directory')
    from cli_runtime import publish_new_directory
    selected=next(g for g in index['groups'] if g['id']==group)
    with TemporaryDirectory(dir=dest.parent) as d:
        stage=Path(d)/'bundle';stage.mkdir();csvpath=stage/'selected.csv'
        with csvpath.open('w',encoding='utf8',newline='') as f:
            w=csv.writer(f,lineterminator='\n');w.writerow(['x',channel]);w.writerows(zip(all_values[group]['x'],all_values[group][channel],strict=True))
        result=dict(delivery='athena_stored_csv',source_sha256=expected,format=index['format'],compression=index['compression'],
                    group=selected,column_keys=['x',channel],selected_csv_sha256=hashlib.sha256(csvpath.read_bytes()).hexdigest(),
                    row_mapping='CSV data row n (1-based) = stored array element n-1; no sorting or deduplication.',scope=BOUNDARY)
        (stage/'source.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
        publish_new_directory(stage,dest)
    return dest/'selected.csv',result
