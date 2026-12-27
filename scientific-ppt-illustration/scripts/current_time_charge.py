# SPDX-License-Identifier: MIT
"""Signed charge over supplied time-current rows and explicit windows; no calibration or baseline fitting."""
import csv
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import hashlib
import io
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

BOUNDARY="按原时间和有符号总电流逐间隔梯形积分；明确窗口之间不连线、不积分；不做基线、面积、FE或参比换算。"
HELP="请给出有单位的原始时间/电流 CSV、明确选择窗口/采集段（或确认单段连续），要求带符号电荷积分和原生可编辑 I–t PPT；绝对值、插值和其他操作须另行确认。"
_TIME={"s":1,"ms":Fraction(1,1000),"min":60,"h":3600}
_CUR={s:Fraction(10)**e for s,e in (("A",0),("mA",-3),("µA",-6),("μA",-6),("uA",-6),("nA",-9),("pA",-12))}
def request(text):
    from route_support import unquoted_text
    if "工作表" in text and re.search(r"计时电流|chronoamperometr",text,re.I) and "电荷积分" in text:
        from current_time_workbook import selection,HELP as workbook_help
        try:parsed=selection(text)
        except ValueError:return {"issue":workbook_help}
        if not parsed:return {"issue":workbook_help}
        rest,bound=parsed;scope=request(rest)
        if not scope or scope.get("issue") or scope.get("single") or scope.get("basis") not in (None,"selected"):
            return {"issue":workbook_help}
        return {"basis":"selected","single":False,"workbook":bound}
    q=re.sub(r"\s+","",unquoted_text(text))
    if not re.search(r"计时电流|chronoamperometr",q,re.I) or not re.search(r"电荷积分|积分电荷|integratecharge",q,re.I):return None
    parts=[p for p in re.split(r"[，,。；;！？!?]|并(?=生成|输出|绘制|出|画|计算|求)",q) if p]
    verb=r"(?:计算|求|求取)";fig=r"(?:生成|输出|绘制|出|画)(?:一[张页])?(?:原生可编辑|可编辑原生|原生|可编辑)(?:的)?(?:I[-–－−]t(?:图)?(?:PPTX?)?|PPTX?(?:的)?I[-–－−]t图)"
    calc=r"(?:(?:按|对)表中(选定窗口|采集段)(?:分别)?)?"+verb+r"(?:各段|各窗|观测区间)?(?:的)?(?:有符号|带符号)?(?:电荷积分|积分电荷)"
    cv=any(re.fullmatch(calc,p) for p in parts);plot=any(re.fullmatch(fig,p,re.I) for p in parts)
    keep=r"(?:保留|保持)(?:原始?|实测)?时间采样、单位和电流符号|(?:保留|保持)电流符号|只按原始采样|各段之间不连线|不跨段积分"
    start=r"(?:请)?(?:使用|用|根据|读取|分析)(?:这[份张]|所附|原始)?计时电流(?:原始)?(?:表|数据)"
    single="确认单段连续采集"
    if not cv or not plot or not all(re.fullmatch(calc,p) or re.fullmatch(fig,p,re.I) or re.fullmatch(keep,p) or re.fullmatch(start,p) or p==single for p in parts):return {"issue":HELP}
    roles={m[1] for p in parts if (m:=re.fullmatch(calc,p)) and m[1]}
    if len(roles)>1 or roles and single in parts:return {"issue":HELP}
    return {"basis":({"选定窗口":"selected","采集段":"measured"}.get(next(iter(roles),None))),"single":single in parts}

def source(path,scope,*,workbook_literals=None):
    """Require explicit column roles; never fill missing values, sort time, or infer gaps from an arbitrary interval."""
    metadata={}
    if scope.get("workbook"):
        from current_time_workbook import extract
        h,it,digest,mapping=extract(path,scope["workbook"]);metadata["workbook_selection"]=mapping
        if workbook_literals is not None:workbook_literals.extend(it)
    else:
        if path.suffix.lower()==".xlsx":
            from current_time_workbook import HELP as workbook_help
            raise ValueError(workbook_help)
        if path.suffix.lower()!='.csv' or not path.is_file() or path.stat().st_size>8_000_000:raise ValueError("Supply one bounded original UTF-8 CSV (8 MB maximum)")
        data=path.read_bytes()
        def records():
            try:yield from csv.reader(io.StringIO(data.decode('utf-8-sig')),strict=True)
            except csv.Error as exc:raise ValueError("Malformed original CSV; no records silently dropped") from exc
        it=records();h=next(it,[]);digest=hashlib.sha256(data).hexdigest()
    def unit(label,pattern,units):
        m=re.fullmatch(pattern+r"\s*[\(\[]([^()\[\]]+)[\)\]]",label.strip(),re.I)
        if not m or m[1] not in units:raise ValueError("Require explicitly named elapsed time and signed total current with verified units (not density): "+label)
        return m[1]
    if len(h) not in (2,3):raise ValueError("Use exactly time, current, and optionally the explicit Segment/Selected window column")
    tu=unit(h[0],r"(?:Time|Elapsed time|时间)",_TIME);iu=unit(h[1],r"(?:Current|I|电流)",_CUR)
    basis={"Selected window":"selected","Acquisition segment":"measured"}.get(h[2]) if len(h)==3 else "single"
    if basis is None or ((basis=="single")!=scope["single"]) or (scope["basis"] and scope["basis"]!=basis):
        raise ValueError("Confirm single contiguous acquisition or bind Selected window / Acquisition segment; display selection is not evidence of acquisition gaps")
    def represented(q):
        try:v=float(q)
        except OverflowError:raise ValueError("Unrepresentable charge in C")
        if not math.isfinite(v) or q and not v:raise ValueError("Unrepresentable charge in C")
        return v
    rows=[];groups=[];chosen=set();seen_current={};prior=None;q=Fraction(0);q_total=Fraction(0)
    def num(text):
        try:
            if len(text)>64 or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?",text):raise ValueError
            d=Decimal(text)
            if not -300<=d.adjusted()<=300 or not math.isfinite(float(d)):raise ValueError
            return Fraction(d)
        except (ValueError,InvalidOperation):raise ValueError("Time/current must contain valid finite measured numbers")
    for idx,r in enumerate(it,1):
        if idx>20_000 or len(r)!=len(h):raise ValueError("Use 2..20000 selected readings with no blank or ragged records; do not silently decimate")
        t,i=map(num,r[:2]);name=r[2] if len(h)==3 else "trace"
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}",name):raise ValueError("Require an explicit simple segment identifier on every row")
        if prior and (t<=prior[0] or float(t)<=float(prior[0])):raise ValueError("Time must rise in acquisition order and remain distinct in the native chart; do not sort, merge or rebase")
        native_i=float(i)
        if native_i in seen_current and seen_current[native_i]!=i:raise ValueError("Distinct observed currents collapse in the native chart; supply a reviewed representation")
        seen_current[native_i]=i
        if not groups or groups[-1]["id"]!=name:
            if name.casefold() in chosen or len(groups)>=64:raise ValueError("Split or repeated segment identities and >64 groups are not supported")
            if groups:groups[-1]["signed_C"]=q
            q=Fraction(0);groups.append({"id":name,"start_row":idx,"end_row":idx});chosen.add(name.casefold())
        else:
            dq=(t-prior[0])*(i+prior[1])/2*_TIME[tu]*_CUR[iu];q+=dq;q_total+=dq
            groups[-1]["end_row"]=idx
        prior=t,i;rows.append((float(t),float(i)))
    if not groups or any(g["start_row"]>=g["end_row"] for g in groups):raise ValueError("Each interval requires at least two measured points")
    groups[-1]["signed_C"]=q
    for g in groups:
        g["signed_C"]=represented(g["signed_C"])
        a,b=g["start_row"]-1,g["end_row"]-1;g.update(start_time=rows[a][0],end_time=rows[b][0],n=b-a+1)
    return h[:2],rows,{**metadata,"source_sha256":digest,"n":len(rows),"basis":basis,"time_unit":tu,"current_unit":iu,"intervals":groups,"signed_charge_C":represented(q_total),
        "revision":"Charge is a computed snapshot, not an embedded live formula. Re-run this calculation from the revised source after changing measurements; native style edits do not affect charge.",
        "method":"Signed piecewise-linear integral on actual adjacent observations in each explicit interval only; original displayed units, no assumed fixed step, extrapolation, baseline, reference shift or FE."}

def run(path,expected,text,out):
    scope=request(text)
    if not scope or scope.get("issue"):raise ValueError(HELP)
    literals=[];headers,rows,r=source(path,scope,workbook_literals=literals)
    if r["source_sha256"]!=expected:raise ValueError("Input current table changed since binding")
    out=Path(out)
    if out.exists() or out.is_symlink() or out.suffix or not out.parent.is_dir():raise ValueError("Supply a new output directory under an existing parent")
    import numpy as np
    from pptx.util import Pt
    from pptx_primitives import Canvas,U
    from panel_delivery import _chart
    from reference_chart_figure import _window_slots,verify_chart_tables
    from shared_axis_xy import SharedAxisXY,WindowedAxisXY
    from cli_runtime import publish_new_directory
    with TemporaryDirectory(dir=out.parent) as temp:
        stage=Path(temp)/"delivery";stage.mkdir();c=Canvas(900,560,portable=True)
        c.text("Title","Chronoamperometry | measured current",40,12,835,42,size=23,bold=True,font_name="Arial")
        displayed={"measured":"declared acquisition segments","selected":"selected display windows","single":"one confirmed continuous segment"}[r["basis"]]
        net=r["signed_charge_C"]
        label,scale=next(((label,scale) for label,scale in (("C",1),("mC",1e3),("µC",1e6),("nC",1e9),("pC",1e12)) if abs(net)*scale>=1),("C",1))
        c.text("Integration scope",f"{displayed.capitalize()}   |   Signed charge over included observations: {net*scale:.6g} {label}",40,59,835,26,size=13,font_name="Arial")
        panel={"id":"current_time","kind":"line","axes":headers,"legend":"hide","colors":["#246780"]}
        values=np.asarray(rows);xy=SharedAxisXY(headers[0])
        if len(r["intervals"])>1:
            panel["data_windows"]={"basis":r["basis"],"windows":[{"id":g["id"],"source_rows":[g["start_row"],g["end_row"]]} for g in r["intervals"]]}
            slots=_window_slots(panel,rows);xy=WindowedAxisXY(headers,rows,slots,r["basis"])
            values=np.array([rows[p[0]] if p else [None,None] for p in slots],dtype=object)
        else:panel["workbook_layout"]="source_columns"
        shape=_chart(c,panel,headers,values,900,560,xy_data=xy);shape.name=panel["id"];shape.left=38*U;shape.top=98*U;shape.width=822*U;shape.height=420*U
        from origin_algorithms import compute_nice_linear_step
        axis=shape.chart.value_axis;low=min(v[1] for v in rows);high=max(v[1] for v in rows)
        if low<high:
            tick=compute_nice_linear_step(low,high,5)
            if tick and math.isfinite(tick):
                axis.minimum_scale=math.floor(low/tick)*tick;axis.maximum_scale=math.ceil(high/tick)*tick;axis.major_unit=tick
        shape.chart.series[0].format.line.width=Pt(1.35)
        file_label="".join(ch for ch in path.name if ch.isprintable())[:64]
        scope_note="   |   Selected windows only; intervals between them excluded." if r["basis"]=="selected" and len(r["intervals"])>1 else ""
        c.text("Window evidence","Source: "+file_label+scope_note,40,527,825,22,size=11,font_name="Arial")
        if "workbook_selection" in r:
            m=r["workbook_selection"]
            with (stage/"selected-readings.csv").open("w",newline="",encoding="utf-8") as f:
                wr=csv.writer(f,lineterminator="\n");wr.writerow([*headers,"Selected window"]);wr.writerows(literals)
            m["reusable_csv_sha256"]=hashlib.sha256((stage/"selected-readings.csv").read_bytes()).hexdigest()
            from edit_native import set_semantic_metadata
            set_semantic_metadata(shape,{"id":panel["id"],"role":"quantitative_chart","source_sha256":expected,"workbook_selection":m})
            with (stage/"source-selection.csv").open("w",newline="",encoding="utf-8") as f:
                writer=csv.writer(f);writer.writerow(["Worksheet","Source row","Time cell","Current cell","Window ID",*headers])
                for g,(lo,hi) in zip(r["intervals"],m["row_windows"],strict=True):
                    for k,j in enumerate(range(lo,hi+1),g["start_row"]-1):
                        writer.writerow([m["sheet"],j,m["time_col"]+str(j),m["current_col"]+str(j),g["id"],*literals[k][:2]])
        deck=stage/"figure.pptx";c.save(deck);verify_chart_tables(deck,[(panel,headers,rows)])
        with (stage/"charge.csv").open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=list(r["intervals"][0])+["time_unit","charge_unit","basis"]);w.writeheader()
            for g in r["intervals"]:w.writerow({**g,"time_unit":r["time_unit"],"charge_unit":"C","basis":r["basis"]})
        r["delivery"]="signed_current_time_charge";r["pptx_sha256"]=hashlib.sha256(deck.read_bytes()).hexdigest();(stage/"charge.json").write_text(json.dumps(r,indent=2,ensure_ascii=False))
        publish_new_directory(stage,out)
    return out/"figure.pptx",r
