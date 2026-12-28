# SPDX-License-Identifier: MIT
"""Read narrowly identified, textual electrochemical measurement blocks. No vendor SDK or inference from curve shape."""
import csv
import hashlib
import math
import re

EXT={".idf",".cor"}
METHOD={"cyclic voltammetry":"CV","cyclicvoltammetry":"CV","cv":"CV","id_cv":"CV",
        "linear sweep":"LSV","linear sweep voltammetry":"LSV","lsv":"LSV",
        "chronoamperometry":"IT","i-t":"IT","it":"IT"}
UNITS={"potential":("V","mV","µV"),"applied_potential":("V","mV","µV"),
       "measured_potential":("V","mV","µV"),"current":("A","mA","µA","nA"),"time":("s","ms","min","h")}
LABELS={"potential":"Potential","applied_potential":"Applied potential","measured_potential":"Measured potential",
        "current":"Current","time":"Time"}
NUMBER=re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',re.ASCII)
LIMIT=2_000_000

def bounded(path):
    with path.open("rb") as f:data=f.read(LIMIT+1)
    if len(data)>LIMIT:raise ValueError("Instrument input exceeds 2 MB")
    return data

def _method(s):
    if s.strip().casefold() not in METHOD:
        raise ValueError("Unsupported declared instrument method (including EIS); do not infer time/current, frequency units or impedance sign.")
    return METHOD[s.strip().casefold()]

def _numeric(cells,n,line):
    if (len(cells)!=n or any(len(v)>64 or not NUMBER.fullmatch(v) or not math.isfinite(float(v)) for v in cells)):
        raise ValueError(f"Invalid instrument numeric column or row width at source line {line}")
    # Keep original decimal spellings; conversion is solely the checked native table reader's responsibility.
    from decimal import Decimal
    if any((Decimal(v) and abs(Decimal(v)).adjusted() not in range(-307,308)) or
           len(''.join(str(n) for n in Decimal(v).as_tuple().digits).rstrip('0'))>15 for v in cells):
        raise ValueError(f"Source exceeds supported native numeric precision at line {line}")
    return cells

def _idf(lines):
    method=None;version=None;blocks={};i=0
    while i<len(lines):
        line=lines[i].strip(); i+=1
        if not line:continue
        if line in ("pretreatment_data","primary_data"):
            if line in blocks or (line=="pretreatment_data" and "primary_data" in blocks):
                raise ValueError("Duplicate or out-of-order instrument measurement block")
            sizes=lines[i:i+2]
            if len(sizes)!=2 or not all(re.fullmatch(r"[0-9]{1,5}",v.strip()) for v in sizes):
                raise ValueError("Missing IDF block dimensions")
            width,count=map(int,sizes);i+=2
            if not 1<=width<=12 or not 0<=count<=10000 or i+count>len(lines):
                raise ValueError("Truncated or oversized IDF data block")
            rows=[_numeric(lines[j].split(),width,j+1) for j in range(i,i+count)]
            blocks[line]=(width,rows,i+1);i+=count
        elif not blocks and line.startswith("version=") and version is None:version=line.partition("=")[2]
        elif not blocks and line.startswith("method=") and method is None:method=line.partition("=")[2]
        else:raise ValueError(f"Unknown or extra IDF declaration/record at line {i}; use an identified text export")
    if version!="1" or not method or "primary_data" not in blocks:raise ValueError("Expected IDF text version=1, method and exactly one primary_data block")
    n,rows,start=blocks["primary_data"];pre=blocks.get("pretreatment_data")
    return method,n,rows,start,({"lines":[pre[2],pre[2]+len(pre[1])-1],"rows":len(pre[1])} if pre and pre[1] else None)

def _cor(lines):
    if not lines or lines[0].strip() not in {"CorrW ASCII","CorrWare CorrW ASCII"}:
        raise ValueError("Unsupported COR signature, encoding or wrapper; supply an identified plain-text COR export")
    i=1;meta={}
    while i<len(lines) and "=" in lines[i]:
        k,_,v=lines[i].strip().partition("=");i+=1
        if k not in ("ExpType","AxisType") or k in meta:raise ValueError("Unsupported or repeated COR declaration")
        meta[k]=v
    method=meta.get("ExpType","")
    if _method(method)!="CV" or meta.get("AxisType","IVSE")!="IVSE":raise ValueError("Only declared CV potential/current COR text is supported")
    if i>=len(lines):raise ValueError("Missing COR column headers with units")
    delimiter="\t" if "\t" in lines[i] else ","
    def parse(s):
        try:return [v.strip() for v in next(csv.reader([s],delimiter=delimiter,strict=True))]
        except csv.Error as exc:raise ValueError("Malformed COR delimited record") from exc
    names=parse(lines[i]);i+=1
    if len(names) not in (2,3):raise ValueError("Unsupported COR column inventory")
    fields=[]
    for name in names:
        v=re.fullmatch(r'(.+?)\s*(?:/\s*([^/()]+)|\(([^()]+)\))',name)
        if not v:raise ValueError("COR roles and units must be explicit in every column header")
        term=v[1].strip().casefold()
        role=next((r for r,label in LABELS.items() if label.casefold()==term),None)
        fields.append({"role":role,"unit":(v[2] or v[3]).strip(),"header":name})
    if len(lines)-i>10000:raise ValueError("Too many COR records")
    rows=[_numeric(parse(lines[j]),len(names),j+1) for j in range(i,len(lines))]
    return method,fields,rows,i+1

def read(path,reviewed=None,*,expected_method=None):
    from chi_lsv_text import EXT as CHI_TEXT
    if path.suffix.lower() not in EXT|CHI_TEXT:raise ValueError("Expected an identified text export, not a binary file")
    units,labels,extra=UNITS,LABELS,{}
    raw=bounded(path);sha=hashlib.sha256(raw).hexdigest()
    try:lines=raw.decode("utf-8-sig").splitlines()
    except UnicodeError as exc:raise ValueError("Unsupported instrument encoding or binary stream; use an identified text export") from exc
    if not lines or any(len(s)>2048 for s in lines):raise ValueError("Unsupported instrument text framing")
    if path.suffix.lower()==".idf":
        method,n,rows,start,pre=_idf(lines);tech=_method(method)
        if len(rows)<2:raise ValueError("Require at least two complete primary measurement rows")
        if expected_method and tech!=expected_method:raise ValueError(f"Requested {expected_method} disagrees with declared method {tech}")
        if not (isinstance(reviewed,dict) and set(reviewed)=={"sha256","columns"} and reviewed["sha256"]==sha and
                isinstance(reviewed["columns"],list) and len(reviewed["columns"])==n and
                all(isinstance(c,dict) and set(c)=={"role","unit"} for c in reviewed["columns"])):
            raise ValueError(f"{tech}: primary_data lines {start}–{start+len(rows)-1}, {len(rows)} rows × {n} columns, no measured headers/units. Bind instrument_columns.sha256={sha} and ordered columns with reviewed role/unit in figures; do not guess setpoint vs measured potential.")
        fields=reviewed["columns"];basis="user_reviewed_columns_bound_to_source_sha256";layout="IDF text v1 primary_data"
    elif path.suffix.lower() in CHI_TEXT:
        from chi_lsv_text import block
        if reviewed is not None:raise ValueError("Do not replace CHI export column names with an external mapping")
        method,fields,rows,start,extra=block(lines,_numeric,NUMBER)
        tech=_method(method);pre=None;basis="source_headers";layout="CHI labeled LSV text export"
        if expected_method and tech!=expected_method:raise ValueError("Requested method differs from the CHI text technique")
        units={**UNITS,"charge":("C",)};labels={**LABELS,"charge":"Charge"}
    else:
        if reviewed is not None:raise ValueError("Do not replace COR source headers with a sidecar")
        method,fields,rows,start=_cor(lines);pre=None;tech=_method(method)
        if expected_method and tech!=expected_method:raise ValueError(f"Requested {expected_method} disagrees with declared method {tech}")
        basis="source_headers";layout="CorrW ASCII CV"
    if len(rows)<2:raise ValueError("Require at least two complete primary measurement rows")
    if any(not isinstance(f["role"],str) or f["role"] not in units or f["unit"] not in units[f["role"]] for f in fields):
        raise ValueError("Unknown instrument role/unit; retain the exact supported physical quantity and case-sensitive SI unit")
    roles=[f["role"] for f in fields]
    if len(set(roles))!=len(roles) or "current" not in roles:raise ValueError("Duplicate roles or missing measured current")
    if tech=="IT" and ("time" not in roles or set(roles)-{"time","current","applied_potential","measured_potential"}):
        raise ValueError("A current/time trace needs reviewed time and current columns")
    if tech!="IT" and (not set(roles)&{"potential","applied_potential","measured_potential"} or "time" in roles):
        raise ValueError("CV/LSV needs an identified potential/current pair; do not infer a potential ramp")
    headers=[f"{labels[f['role']]} ({f['unit']})" for f in fields]
    receipt={"format":layout,"declared_method":method,"technique":tech,"source_sha256":sha,"columns":fields,
             "column_evidence":basis,"data_lines":[start,start+len(rows)-1],"rows":len(rows),"excluded_pretreatment":pre,
             "row_mapping":"worksheet data row k (1-based) = first data source line + k - 1; original order",
             "reference_electrode":"not established by this reader"}
    return headers,rows,{**receipt,**extra}
