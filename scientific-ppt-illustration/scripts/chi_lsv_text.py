# SPDX-License-Identifier: MIT
"""One labeled, undivided CHI LSV text export. No binary layout, scan reconstruction or electrode assumption."""
import re

EXT={".txt",".csv"}
_METHOD="Linear Sweep Voltammetry"
_MODEL=re.compile(r"Instrument Model\s*:\s*(CHI[0-9]{1,4}[A-Za-z]?)",re.I)
_PREFIX=16384
_COLUMN=re.compile(r"(Potential|Current|Charge)\s*/\s*([^\s/]+)")
_DATE=re.compile(r"(?:[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}|\d{1,4}[-/]\d{1,2}[-/]\d{1,4})\s+\d{1,2}:\d{2}:\d{2}(?:\s*[AP]M)?",re.I)
_SETTINGS={"Init E (V)","Final E (V)","Scan Rate (V/s)","Sample Interval (V)"}

def matches(p):
    """A .txt/.csv suffix alone is never a CHI format identity; only probe a bounded prefix."""
    if p.suffix.lower() not in EXT or not p.is_file() or p.is_symlink():return False
    with p.open("rb") as f:
        first=f.readline(2049)
        s=first.removeprefix(b"\xef\xbb\xbf").decode("ascii",errors="replace").strip()
        # Do not scan ordinary header-first tables for a vendor name in a later label.
        if s and not (_MODEL.fullmatch(s) or s.casefold()==_METHOD.casefold() or _DATE.fullmatch(s)
                      or "=" in s or re.match(r"(?:File|Header|Note|Operator|Data Source):",s,re.I)):
            return False
        prefix=first+f.read(_PREFIX-len(first))
    lines=prefix.removeprefix(b"\xef\xbb\xbf").decode("ascii",errors="replace").splitlines()
    return any(_MODEL.fullmatch(s.strip()) for s in lines) and any(s.strip().casefold()==_METHOD.casefold() for s in lines)

def check_channel(text,declared):
    """No channel selector/multiplexer: an explicit endorsement must name this single source label."""
    cue=r"通道|(?<![A-Za-z])channels?(?![A-Za-z])"
    if not re.search(cue,text,re.I):return
    # Keep decimal points, channel lists and ambiguous qualifiers attached; never accept their first ID alone.
    parts=re.split(r"[。；;！？!?\n]|\.(?![0-9])|[，,](?!\s*[+−-]?[0-9])",text)
    choices=[part.strip() for part in parts if re.search(cue,part,re.I)]
    m=re.fullmatch(r"(?:(?:请)?(?:只|仅)?(?:绘制|画|选择|用)?通道\s*|(?:(?:please |only )?(?:plot |draw |select |use ))?(?:only )?channel\s+)([0-9]+)(?:\s+only)?",choices[0],re.I) if len(choices)==1 else None
    if not (declared and m and m[1]==declared["number_text"]):
        label="Channel "+declared["number_text"] if declared else "no declared channel"
        raise ValueError(f"Cannot bind that channel selection to this single CHI export ({label}); "
                         "请提供指定通道的单独原厂导出，不能推测编号或合并通道。")

def block(lines,numeric,number):
    method=None;model=None;date=None;settings={};table=None;data_source=None;results=None;channel=None
    for index,raw in enumerate(lines):
        line=raw.strip()
        if not line:continue
        if line=="Results:":
            if not (method and model) or results is not None:raise ValueError("Misplaced or duplicate CHI Results: section")
            results=index+1;continue
        if results is not None and (m:=re.fullmatch(r"Channel ([0-9]+):",line)):
            if channel is not None:raise ValueError("More than one CHI result channel; do not merge or choose between acquisitions")
            channel={"number_text":m[1],"line":index+1};continue
        if results is not None and not _COLUMN.fullmatch(re.split(r"[,\t]",line,maxsplit=1)[0].strip()):
            raise ValueError("Expected the unit-labeled measurement table after the CHI Results: heading or its single channel label; result listings are not acquired rows")
        if line.casefold()==_METHOD.casefold():
            if method:raise ValueError("Multiple CHI technique declarations")
            method=(line,index+1)
        elif m:=_MODEL.fullmatch(line):
            if model:raise ValueError("Multiple CHI instrument declarations")
            model=(m[1],index+1)
        elif _DATE.fullmatch(line):
            if date:raise ValueError("Multiple CHI time declarations")
            date={"text":line,"line":index+1,"timezone":"not declared"}
        elif line.casefold().startswith("data source:"):
            if data_source is not None:raise ValueError("Multiple CHI source declarations")
            data_source=line.partition(":")[2].strip()
            if data_source.casefold()!="experiment":raise ValueError("Non-experimental or unidentified CHI data source; do not label it an acquired trace")
        elif re.match(r"(?:File|Header|Note|Operator):",line,re.I):continue
        elif "=" in line:
            name,_,value=line.partition("=");name=name.strip();value=value.strip()
            if name in _SETTINGS:
                if name in settings or not number.fullmatch(value):raise ValueError("Invalid or repeated CHI acquisition setting")
                settings[name]={"source_value":value,"line":index+1}
            elif not re.fullmatch(r"[A-Za-z][A-Za-z0-9 ()./µμ-]{0,80}",name):raise ValueError("Unsupported CHI parameter declaration")
        else:
            delimiter="\t" if "\t" in line else ","
            names=[v.strip() for v in line.split(delimiter)]
            fields=[]
            for name in names:
                m=_COLUMN.fullmatch(name)
                if not m:raise ValueError("Expected one explicitly labeled comma/tab CHI Potential/Current (and optional Charge) table; re-export as a text table with units")
                fields.append({"role":m[1].lower(),"unit":m[2],"header":name})
            roles=[f["role"] for f in fields]
            if sorted(roles) not in (["current","potential"],["charge","current","potential"]):
                raise ValueError("Duplicate or unsupported CHI table columns; do not substitute Q for current")
            table=index+1;break
    if not table or not model or not method:raise ValueError("Require a declared CHI model, Linear Sweep Voltammetry and one header with explicit units")
    start=table;end=len(lines)
    while start<end and not lines[start].strip():start+=1
    while end>start and not lines[end-1].strip():end-=1
    if not 2<=end-start<=10000:raise ValueError("Require 2–10000 rows in the single CHI export block")
    rows=[numeric([v.strip() for v in lines[j].split(delimiter)],len(fields),j+1) for j in range(start,end)]
    return method[0],fields,rows,start+1,{"declared_model":model[0],"model_line":model[1],"method_line":method[1],
        "header_line":table,**({"results_heading_line":results} if results is not None else {}),
        **({"declared_result_channel":channel} if channel is not None else {}),
        "unplotted_source_columns":[f["header"] for f in fields if f["role"]=="charge"],"source_timestamp":date,"reported_settings":settings,"declared_data_source":data_source,
        "binary_pair":"not assessed; no companion lookup","data_basis":"exported column values, at the precision and sampling of this text; not inferred from acquisition settings"}
