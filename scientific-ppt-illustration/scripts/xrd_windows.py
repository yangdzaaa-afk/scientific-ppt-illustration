# SPDX-License-Identifier: MIT
"""Explicit acquisition windows on measured XRD tables. Never split from step size alone."""
from itertools import groupby
from math import isfinite
from statistics import median


def spans(x, ids):
    if len(x)!=len(ids) or any(not isfinite(v) or not 1<=v<=1_000_000 or int(v)!=v for v in ids):
        raise ValueError("scan_window must name each measured row with a positive integer")
    if len(x)<5 or not (all(b>a for a,b in zip(x,x[1:])) or all(b<a for a,b in zip(x,x[1:]))):
        raise ValueError("Acquisition window coordinates must preserve a strictly monotone measured axis")
    runs=[];seen=set();start=0
    for k,g in groupby(ids):
        stop=start+sum(1 for _ in g)
        if k in seen or stop-start<5 or len(runs)>=64:raise ValueError("Use up to 64 non-repeated contiguous scan windows of at least five observations")
        seen.add(k);runs.append((int(k),start,stop));start=stop
    return runs



def verify_window_codes(path,expected):
    """Never round distinct text IDs into the same group through an intermediate float."""
    import csv,re
    if path.suffix.lower() not in (".csv",".tsv"):raise ValueError("Use a CSV/TSV with an explicit integer scan_window column")
    with path.open(encoding="utf-8-sig",newline="") as f:
        rd=csv.reader(f,delimiter="," if path.suffix.lower()==".csv" else "\t",strict=True)
        header=next(rd,[])
        if len(header)!=3 or header[2]!="scan_window":raise ValueError("Use a literal third scan_window column")
        seen=[]
        for row in rd:
            if not row or all(not v.strip() for v in row):continue
            if len(row)!=3 or not re.fullmatch(r"[1-9][0-9]{0,5}|1000000",row[2].strip()):
                raise ValueError("Use literal positive integer scan_window codes, not rounded numbers")
            seen.append(int(row[2]))
        if seen!=list(expected):raise ValueError("Window code rows differ from measured values")


def ambiguous_jump(x):
    """Ask, don't split: only a conspicuous jump bracketed by two locally regular runs."""
    d=[abs(b-a) for a,b in zip(x,x[1:])]
    if len(d)<9:return False
    mid=median(d)
    for i in range(4,len(d)-4):
        if d[i]<=max(.25,50*mid):continue
        left,right=d[i-4:i],d[i+1:i+5]
        if all(max(v)<=1.25*min(v) for v in (left,right)) and d[i]>50*max(left+right):return True
    return False


def checked_intervals(v):
    if not isinstance(v,(list,tuple)) or not 1<=len(v)<=64:raise ValueError("Provide measured coverage intervals")
    prior=-1.
    for pair in v:
        if (not isinstance(pair,(list,tuple)) or len(pair)!=2 or any(type(x) not in (float,int) or not isfinite(x) for x in pair)
                or not 0<pair[0]<pair[1]<180 or pair[0]<=prior):
            raise ValueError("Measured coverage intervals must be finite, sorted, disjoint 2theta bounds")
        prior=pair[1]
    return v


def local_peaks(x,y,runs,options,finder,tolerance):
    if not runs or runs[0][1]!=0 or runs[-1][2]!=len(x) or len(x)!=len(y) or any(
        a<0 or b-a<5 or (i and a!=runs[i-1][2]) for i,(k,a,b) in enumerate(runs)):
        raise ValueError("Window blocks must partition every source row in acquisition order")
    p=[];s=[];reports=[];coverage=[]
    for window,a,b in runs:
        obs=finder(x[a:b],y[a:b],**options)
        lo,hi=sorted(map(float,(x[a],x[b-1])))
        # Conservative edges: a matching cone must not cross into an unmeasured interval.
        if lo+tolerance<hi-tolerance:coverage.append([lo+tolerance,hi-tolerance])
        for key,where in (("peaks",p),("shoulders",s)):
            where.extend(dict(v,row=int(v["row"])+a,scan_window=window) for v in obs[key])
        reports.append({"window":window,"source_rows_1based":[a+1,b],"measured_range_deg":[lo,hi],
                        "peaks":len(obs["peaks"]),"shoulders":len(obs["shoulders"]),"noise":obs["noise"],"smoothing":obs["smoothing"]})
    return {"peaks":sorted(p,key=lambda v:v["angle"]),"shoulders":sorted(s,key=lambda v:v["angle"]),"per_window":reports},checked_intervals(sorted(coverage))
