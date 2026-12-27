# SPDX-License-Identifier: MIT
"""Stream a literal worksheet selection for current–time analysis. Never read a chart or a formula cache as measurements."""
import io
from decimal import Decimal,InvalidOperation
import re
from zipfile import ZipFile, BadZipFile

HELP="请绑定可见工作表、单位行、时间列/单位、电流列/单位和明确的原表行范围或带同单位的实测时间边界作为展示窗口；不猜活动表、跨表单位或缺测段。"
_START=r"(?P<start>(?:请)?(?:使用|用|根据|读取|分析)(?:这[份张]|所附|原始)?计时电流(?:原始)?(?:表|数据))(?:，|,)"
_DECL=(r"工作表[“\"](?P<sheet>[^\r\n”\"]{1,31})[”\"][，,]第(?P<urow>\d{1,7})行是单位[，,]"
       r"(?P<x>[A-Z]{1,3})列为时间[(（](?P<tu>ms|s|min|h)[)）][，,](?P<y>[A-Z]{1,3})列为电流[(（](?P<iu>[µμunmp]?A)[)）][，,]"
       r"选取(?P<selection>[^，,。；;]{1,210})作为展示窗口[，,](?P<tail>.+)")
def selection(text):
    # Preserve spaces inside a quoted real sheet name; no literal in the name is an operation.
    m=re.fullmatch(_START+_DECL,text.strip(),re.S)
    if not m:return None
    from openpyxl.utils.cell import column_index_from_string as index
    g=m.groupdict();ur=int(g["urow"]);kind=g["selection"].replace(" ","");n=r"([+−-]?\d{1,15}(?:\.\d{1,15})?)"
    if g["x"]==g["y"] or max(index(g["x"]),index(g["y"]))>16384 or not 1<=ur<=1024:raise ValueError(HELP)
    meta=dict(sheet=g["sheet"],unit_row=ur,time_col=g["x"],current_col=g["y"],time_unit=g["tu"],current_unit=g["iu"])
    if kind.startswith("原表"):
        items=kind[2:].split("和");hits=[re.fullmatch(r"第(\d{1,7})(?:–|-|至)(\d{1,7})行",a) for a in items]
        if len(items)>8 or not all(hits):raise ValueError(HELP)
        bounds=[list(map(int,m.groups())) for m in hits]
        if any(not ur<a<b<=1048576 for a,b in bounds) or any(b[0]<=a[1] for a,b in zip(bounds,bounds[1:])) or sum(b-a+1 for a,b in bounds)>20000:raise ValueError(HELP)
        meta["row_windows"]=bounds
    elif kind.startswith("时间窗"):
        items=kind[3:].split("和");hits=[re.fullmatch(n+r"(?:–|-|至)"+n+r"(ms|s|min|h)",v) for v in items]
        if len(items)>8 or not all(hits) or any(v[3]!=g["tu"] for v in hits):raise ValueError(HELP)
        bounds=[[v[i].replace("−","-") for i in (1,2)] for v in hits]
        if any(Decimal(a)>=Decimal(b) for a,b in bounds) or any(Decimal(b[0])<=Decimal(a[1]) for a,b in zip(bounds,bounds[1:])):raise ValueError(HELP)
        meta["time_windows"]=bounds
    else:raise ValueError(HELP)
    return g["start"]+"，"+g["tail"],meta

def _units(t):return t.replace("μ","µ").replace("uA","µA") if isinstance(t,str) else t

def extract(path,binding,*,header_only=False):
    from openpyxl import load_workbook
    from openpyxl.utils.cell import column_index_from_string as col, range_boundaries
    from lxml import etree as ET
    from hashlib import sha256
    if path.suffix.lower()!=".xlsx" or not path.is_file() or path.stat().st_size>32*1024**2:raise ValueError("Attach exactly the bound ordinary XLSX, <=32 MiB")
    S="{http://schemas.openxmlformats.org/spreadsheetml/2006/main}";x,y=binding["time_col"],binding["current_col"]
    cs=[col(x),col(y)];u=binding["unit_row"];ranges=binding.get("row_windows",[]);by_time="time_windows" in binding;titles=[f"Time ({binding['time_unit']})",f"Current ({binding['current_unit']})","Selected window"]
    select={i:str(k+1) for k,(a,b) in enumerate(ranges) for i in range(a,b+1)};relevant=set(select)|{u}
    windows=[tuple(map(Decimal,win)) for win in binding.get("time_windows",[])];found=[[] for _ in windows]
    previous_time=None;last_row=u;inspected_times=0
    def intersect(bounds):
        a,b,c,d=bounds
        if by_time and a<=cs[0]<=c and d>=u:return True
        use=ranges if not by_time else [(v[0],v[-1]) for v in found if v]
        return any(a<=cc<=c for cc in cs) and (b<=u<=d or any(not (d<l or b>h) for l,h in use))
    def invalid(reason):raise ValueError(f"{binding['sheet']}: {reason}; no formula evaluation, visibility guessing or row substitution")
    # For planning, inspect only the selected worksheet's unit row. No plan-time numeric integration.
    # During execution freeze the compressed source once, then stream the worksheet XML; no full numeric sheet in RAM.
    frozen=None if header_only else path.read_bytes()
    archive=path if header_only else io.BytesIO(frozen);actual=path if header_only else io.BytesIO(frozen)
    try:
        with ZipFile(archive) as z:
            info=z.infolist()
            if len(info)>1800 or len(set(z.namelist()))!=len(info) or sum(i.file_size for i in info)>192*1024**2 or any(i.flag_bits&1 for i in info):invalid("unverified workbook package or resource limit")
            if any(i.filename in ("xl/sharedStrings.xml","xl/styles.xml") and i.file_size>8*1024**2 for i in info):invalid("header/style resource limit")
        wb=load_workbook(actual,read_only=True,data_only=False,keep_links=False)
        try:
            if binding["sheet"] not in wb.sheetnames:invalid("no exact worksheet by that name")
            ws=wb[binding["sheet"]]
            if getattr(ws,"sheet_state",None)!="visible" or not hasattr(ws,"_get_source"):invalid("not a visible worksheet")
            cells=next(ws.iter_rows(min_row=u,max_row=u,min_col=min(cs),max_col=max(cs)),())
            for ci,unit in zip(cs,[binding['time_unit'],binding['current_unit']]):
                if len(cells)<=ci-min(cs):invalid("missing declared unit cell")
                c=cells[ci-min(cs)]
                if c.data_type not in ("s","inlineStr") or _units(c.value)!=_units(unit):invalid(f"unit at {x if ci==cs[0] else y}{u} does not match {unit}")
            if header_only:return
            def safe_style(v):
                try:
                    idx=int(v or 0)
                    if not 0<=idx<len(wb._cell_styles):invalid("unknown style index")
                    fmt=wb._cell_styles[idx].numFmtId
                except (IndexError,ValueError,TypeError):invalid("unknown cell display style")
                if fmt not in (0,1,2,3,4,11,48):invalid("unsupported display units or numeric mask (percentage, date, scaling, etc.)")
            vals=[];retained=set();unitseen=False
            tags=["row","col","sheetFormatPr","mergeCell","conditionalFormatting","autoFilter"]
            with ws._get_source() as stream:
                for _,el in ET.iterparse(stream,events=("end",),tag=tuple(S+t for t in tags),resolve_entities=False,no_network=True):
                    tag=el.tag[len(S):]
                    hidden=el.get("hidden") not in (None,"0","false")
                    if tag=="col" and any(int(el.get("min"))<=ci<=int(el.get("max")) for ci in cs):
                        if hidden or el.get("width") is not None and float(el.get("width"))==0:invalid("hidden selected column")
                        safe_style(el.get("style"))
                    elif tag=="sheetFormatPr" and el.get("zeroHeight") not in (None,"0","false"):invalid("default zero-height rows")
                    elif tag in ("mergeCell","conditionalFormatting","autoFilter"):
                        ref=el.get("sqref") or el.get("ref")
                        if not ref or any(intersect(range_boundaries(s.replace("$",""))) for s in ref.split()):invalid("selected cells intersect "+tag)
                    elif tag=="row":
                        i=int(el.get("r",0))
                        if i in relevant or by_time and i>u:
                            if hidden or el.get("ht") is not None and float(el.get("ht"))==0:invalid(f"hidden coordinate row {i}")
                            safe_style(el.get("s"));bound={}
                            # A bound time cell has to be a literal in order to locate exact times.
                            # Keep an ordinate only when its row is actually selected.
                            for cell in el.iterchildren(S+"c"):
                                addr=cell.get("r","")
                                if addr not in (x+str(i),y+str(i)):continue
                                name=x if addr==x+str(i) else y
                                if name in bound:invalid("duplicate selected cell "+addr)
                                bound[name]=cell
                            def value(name):
                                if name not in bound:invalid("missing "+name+str(i))
                                cell=bound[name];safe_style(cell.get("s"))
                                if cell.find(S+"f") is not None:invalid("formula (including saved cache) at "+name+str(i))
                                v=cell.findtext(S+"v")
                                if i!=u and (cell.get("t","n")!="n" or v is None):invalid("not a literal number at "+name+str(i))
                                return v
                            if i==u:
                                if unitseen:invalid("duplicate unit row")
                                value(x);value(y);unitseen=True
                            else:
                                t=value(x)
                                if by_time:
                                    if len(t)>64 or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?",t):invalid("unverified time coordinate")
                                    stamp=Decimal(t)
                                    if not -300<=stamp.adjusted()<=300 or i!=last_row+1 or previous_time is not None and stamp<=previous_time:
                                        invalid("time selector requires a contiguous, strictly increasing literal time column; never reorder")
                                    previous_time=stamp;last_row=i;inspected_times+=1
                                    for k,(lo,hi) in enumerate(windows):
                                        if lo<=stamp<=hi:
                                            if not found[k] and stamp!=lo:invalid("window start is not a measured time")
                                            found[k].append(i);select[i]=str(k+1)
                                            if len(select)>20000:invalid("more than 20000 selected readings")
                                            break
                                if i in select:
                                    if i in retained:invalid("duplicate worksheet row")
                                    retained.add(i);vals.append((i,[t,value(y),"W"+select[i]]))
                    el.clear()
                    while el.getprevious() is not None:del el.getparent()[0]
            if by_time:
                if any(len(v)<2 for v in found):invalid("fewer than two samples or absent requested endpoint")
                times_by_row={i:Decimal(row[0]) for i,row in vals}
                if any(times_by_row[v[0]]!=lo or times_by_row[v[-1]]!=hi for v,(lo,hi) in zip(found,windows)):
                    invalid("a time-window endpoint was not observed; no interpolation or rounding")
                ranges=[[v[0],v[-1]] for v in found]
            if not unitseen or [v[0] for v in vals]!=list(select):invalid("selection is absent, duplicated or out of worksheet order")
        finally:wb.close()
    except (BadZipFile,ET.XMLSyntaxError,KeyError,IndexError,TypeError,InvalidOperation) as exc:raise ValueError("Could not establish a visible, ordinary, bounded workbook selection") from exc
    return titles,[v[1] for v in vals],sha256(frozen).hexdigest(),{**binding,"row_windows":ranges,"worksheet_rows_retained":len(vals),"time_coordinates_checked_for_range_selection":inspected_times,"source_file":path.name,"source_size_bytes":len(frozen),"basis":"selected display windows, not claims of unmeasured acquisition gaps","digest_basis":"original compressed XLSX, not a generated CSV"}
