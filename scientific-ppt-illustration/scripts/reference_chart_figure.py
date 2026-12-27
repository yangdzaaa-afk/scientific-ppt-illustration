# SPDX-License-Identifier: MIT
"""Rebuild a reviewed quantitative reference with real native PowerPoint charts.

Only supplied numerical tables can seed a chart. The reference image is layout
evidence, never a source of estimated points or an embedded page background.
"""
import csv
import json
import math
import re
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory


def _box(v):
    if not isinstance(v, list) or len(v) != 4 or any(type(x) not in (int, float)
            or not math.isfinite(x) for x in v):
        raise ValueError("Supply a normalized panel box [x,y,w,h]")
    x,y,w,h = v
    if min(x,y) < 0 or min(w,h) <= 0 or x+w > 1+1e-9 or y+h > 1+1e-9:
        raise ValueError("Chart or legend box lies outside the reference")
    return v


def _text(v):
    if not isinstance(v, str) or not 0 < len(v.strip()) <= 128 or any(ord(c)<32 for c in v):
        raise ValueError("Use short, legible chart labels")
    return v


# Equal measured values (including differently written replicates) may repeat;
# two different observations must not silently become one position or response.
# X and the Y series belong to separate numerical axes. Do not compare the
# numeric spelling of a time with that of an unrelated response.
def _preserve_distinctions(seen, stored, original, location):
    if seen.setdefault(stored, original) != original:
        raise ValueError(f"{location}: distinct measured values collapse to one numeric value. "
                         "Provide a reviewed representation, e.g. elapsed time with its original time origin; "
                         "no values were automatically rebased.")


def precision_scope():
    return {"source_decimal_distinctions": "verified before conversion in X and across response series",
            "native_numeric_distinctions": "verified in reopened chart caches and embedded Excel cells",
            "scope": "No merged measurements or nonzero-to-zero conversion; ordinary numeric serialization "
                     "tolerance still applies. This is not arbitrary decimal precision or a desktop application test."}


def _read_table(table, *, seen=None, min_rows=2):
    if not isinstance(table,dict) or set(table) != {"csv","sha256","provenance"}:
        raise ValueError("Supply inline UTF-8 CSV, sha256 and provenance; do not infer data from pixels")
    raw = table["csv"]
    if (table["provenance"] not in ("provided","public","synthetic") or not isinstance(raw,str)
            or len(raw)>2_000_000 or sha256(raw.encode()).hexdigest()!=table["sha256"]):
        raise ValueError("Chart table provenance or SHA256 mismatch")
    reader = csv.reader(StringIO(raw.lstrip("\ufeff"), newline=""),strict=True)
    header = next(reader, [])
    if (not 2 <= len(header) <= 25 or len(set(header)) != len(header)
            or any(_text(n).lstrip().startswith(("=", "{=")) for n in header)):
        raise ValueError("Use one named numeric X and distinct labeled numeric Y columns")
    rows = []
    if seen is None:
        seen = [{}, {}]
    for row in reader:
        if len(row)!=len(header) or len(rows)>=10_000:
            raise ValueError("Expected a bounded rectangular CSV with no missing rows")
        nums = [float(x) for x in row]
        if not all(map(math.isfinite,nums)):raise ValueError("Original numeric rows must be finite, without gaps")
        for j, (token, stored) in enumerate(zip(row, nums, strict=True)):
            try:
                original = Decimal(token)
            except InvalidOperation as exc:
                raise ValueError(f"Cannot verify the decimal value in {header[j]!r} at CSV row {reader.line_num}") from exc
            location = f"Source {header[j]!r}, CSV row {reader.line_num}"
            if stored == 0 and not original.is_zero():
                raise ValueError(f"{location}: a nonzero measurement underflows to zero in the native numeric chart")
            _preserve_distinctions(seen[min(j,1)], stored, original, location)
        rows.append(nums)
    if len(rows)<min_rows:
        raise ValueError("A chart needs at least two numeric rows" if min_rows==2 else "The marker series needs an observed point")
    return header,rows


def _read_category_table(table):
    """Original ordered categorical positions; empty response cell means missing."""
    if not isinstance(table,dict) or set(table)!={"csv","sha256","provenance"}:
        raise ValueError("Supply a source-bound category table")
    raw=table["csv"]
    if (table["provenance"] not in ("provided","public","synthetic") or not isinstance(raw,str)
            or len(raw)>2_000_000 or sha256(raw.encode()).hexdigest()!=table["sha256"]):
        raise ValueError("Chart table provenance or SHA256 mismatch")
    reader=csv.reader(StringIO(raw.lstrip("\ufeff"),newline=""),strict=True)
    header=next(reader,[])
    if not 2<=len(header)<=25 or len(set(header))!=len(header) or any(
            _text(x).lstrip().startswith(("=","{=")) for x in header):
        raise ValueError("Use a category header and unique source series names")
    rows=[];labels=set();seen={}
    for row in reader:
        if len(row)!=len(header) or len(rows)>=1000:
            raise ValueError("Expected a bounded category table with the original columns")
        label=_text(row[0])
        if label in labels or label.lstrip().startswith(("=","{=")):
            raise ValueError("Use unique literal category labels, not formula-like text")
        labels.add(label);values=[]
        for j,v in enumerate(row[1:],1):
            if v=="":values.append(None);continue
            try:original=Decimal(v);number=float(v)
            except (InvalidOperation,ValueError) as exc:raise ValueError("A category response must be numeric or empty") from exc
            if not original.is_finite() or not math.isfinite(number) or (number==0 and not original.is_zero()):
                raise ValueError("Invalid or unrepresentable measured response")
            _preserve_distinctions(seen,number,original,f"{header[j]} / {label}")
            values.append(number)
        rows.append([label,*values])
    if len(rows)<2 or any(not any(row[j] is not None for row in rows) for j in range(1,len(header))):
        raise ValueError("Need at least two categories and one measured response per series")
    return header,rows


def _panel_tables(panel):
    """Read either one rectangular table or one measured XY table per named trace."""
    if ("table" in panel) == ("xy_tables" in panel):
        raise ValueError("Supply either one shared-X table or independent xy_tables, not both")
    if "table" in panel:
        header, rows = (_read_category_table(panel["table"]) if panel["kind"]=="category_line"
                        else _read_table(panel["table"]))
        return header, rows, len(rows) * (len(header) - 1)
    tables = panel["xy_tables"]
    if (panel["kind"] in ("column","category_line") or "workbook_layout" in panel
            or not isinstance(tables, list) or not 2 <= len(tables) <= 24):
        raise ValueError("Independent X requires 2–24 numeric XY tables in separate X/Y column pairs")
    header, rowsets, seen = [], [], [{}, {}]
    marker_only = panel.get("xy_marker_only", {})
    if "xy_marker_only" in panel and (panel["kind"]!="line" or not isinstance(marker_only,dict) or not marker_only):
        raise ValueError("Explicit named marker-only observations require independent XY tables and a line panel")
    for table in tables:
        names, rows = _read_table(table, seen=seen, min_rows=1 if marker_only else 2)
        if len(names) != 2 or (header and names[0] != header[0]) or names[1] in header:
            raise ValueError("Each XY table needs the same named X quantity and one uniquely named response")
        if len(rows)<2 and names[1] not in marker_only:
            raise ValueError("Only an explicitly unconnected marker series may have one point")
        if not header:
            header.append(names[0])
        header.append(names[1])
        rowsets.append(rows)
    if marker_only:
        # Readers can truncate caches to the first physical series. Moving series would
        # make chart legendEntry indexes refer to different labels across applications.
        if len(rowsets[0])!=max(map(len,rowsets)):
            raise ValueError("For mixed native lines/observations the declared first series must own the longest cache. No series or measurements were reordered.")
        if set(marker_only)-set(header[1:]) or len(marker_only)>=len(tables):
            raise ValueError("Bind every marker by its exact series name, leaving at least one connected trace")
        for value in marker_only.values():
            if (not isinstance(value,dict) or set(value)!={"symbol","legend"} or
                    value["symbol"] not in ("circle","square","triangle","diamond") or type(value["legend"]) is not bool):
                raise ValueError("Choose an open native circle/square/triangle/diamond and explicit legend membership")
    return header, rowsets, sum(map(len, rowsets))


def _xy_marker_roles(chart,panel,*,write=False):
    """Only named observations lose their line. The key remains part of the chart."""
    if not (roles:=panel.get("xy_marker_only")):return
    from pptx.enum.chart import XL_MARKER_STYLE
    from pptx.dml.color import RGBColor
    from pptx.oxml.xmlchemy import OxmlElement
    hidden=[]
    for i,series in enumerate(chart.series):
        if (role:=roles.get(series.name)) is None:continue
        rgb=RGBColor.from_string(panel["colors"][i][1:])
        mark=XL_MARKER_STYLE[role["symbol"].upper()]
        if write:
            series.format.line.fill.background()
            series.marker.style=mark;series.marker.size=6
            series.marker.format.fill.background()
            series.marker.format.line.color.rgb=rgb
        else:
            if (not series._element.xpath("./c:spPr/a:ln/a:noFill") or series.marker.style!=mark
                    or series.marker.format.line.color.rgb!=rgb or not series._element.xpath("./c:marker/c:spPr/a:noFill")):
                raise ValueError("An observed point acquired a connecting line or lost its declared marker")
        if not role["legend"]:hidden.append(int(series._element.idx.val))
    physical=chart.plots[0]._element.xpath("./c:ser/c:idx/@val")
    order=chart.plots[0]._element.xpath("./c:ser/c:order/@val")
    if physical!=order or physical!=[str(i) for i in range(len(chart.series))]:
        raise ValueError("Physical and logical mixed-series order must agree for a portable native legend")
    if not chart.has_legend:raise ValueError("Missing native key for mixed model/measurement series")
    legend=chart.legend._element
    if write:
        for idx in hidden:
            item=OxmlElement("c:legendEntry")
            for tag,val in (("idx",str(idx)),("delete","1")):
                v=OxmlElement("c:"+tag);v.set("val",val);item.append(v)
            legend.insert_element_before(item,"c:layout","c:overlay","c:spPr","c:txPr","c:extLst")
    elif sorted(legend.xpath("./c:legendEntry[c:delete[@val='1']]/c:idx/@val"))!=sorted(map(str,hidden)):
        raise ValueError("The saved native legend changed the reviewed membership")


def _binding(panel):
    if "table" in panel:
        return {"table_sha256": panel["table"]["sha256"]}
    # Hash an ordered list of fixed-width digests, not a synthetic merged CSV.
    digests = b"".join(bytes.fromhex(t["sha256"]) for t in panel["xy_tables"])
    return {"source_set_sha256": sha256(b"independent-xy-tables-v1\0" + digests).hexdigest()}


def _source_summary(panel, header, data):
    if "table" in panel:
        result={**_binding(panel), "rows": len(data), "provenance": panel["table"]["provenance"]}
        if panel["kind"]=="category_line":
            result.update(categories=[r[0] for r in data],missing_by_series={
                name:[data[i][0] for i,row in enumerate(data) if row[j] is None]
                for j,name in enumerate(header[1:],1)},missing_policy="gap; no zero, interpolation or pairing inference")
        return result
    return {**_binding(panel), "x_header": header[0], "series_sources": [
        {"name": name, "rows": len(rows), "sha256": table["sha256"], "provenance": table["provenance"]}
        for name, rows, table in zip(header[1:], data, panel["xy_tables"], strict=True)]}


_DASH = {"solid":"SOLID", "dash":"DASH", "dot":"ROUND_DOT", "dash_dot":"DASH_DOT"}


def _line_styles(panel):
    return panel.get("line_styles", ["solid"] * len(panel["colors"]))


def _key_kind(panels):
    kinds = {p["kind"] for p in panels}
    return kinds.pop() if len(kinds) == 1 else "color_only"


def _apply_dash(line, key):
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    line.dash_style = MSO_LINE_DASH_STYLE[_DASH[key]]


def _draw_key(canvas, name, kind, color, dash, box, line_pt, marker_pt):
    """Match the data mark. A mixed-kind legend may only claim common colors."""
    from pptx.util import Pt
    from pptx_primitives import U
    x, y, w, h = box
    mid = x + w/2
    if kind in ("line","line_symbol","category_line"):
        key = canvas.path(name,[("M",x,y),("L",x+w,y)],None,color)
        key.line.width = Pt(line_pt)
        _apply_dash(key.line, dash)
    if kind in ("scatter", "line_symbol","category_line"):
        diam = min(float(Pt(marker_pt))/U, w, .8*h)
        canvas.ellipse(name if kind=="scatter" else name+" marker",
                       mid-diam/2,y-diam/2,diam,diam,color)
    elif kind in ("column","color_only"):
        side = min(w, .64*h, float(Pt(6))/U)
        canvas.rect(name,mid-side/2,y-side/2,side,side,color)


_LEGEND_POSITIONS = ("top", "bottom", "left", "right")


def _native_legend(config):
    if "native_legend" not in config:return None
    pos=config["native_legend"];panels=config.get("panels")
    if isinstance(pos, dict):
        if (set(pos)!={"each"} or pos["each"] not in _LEGEND_POSITIONS
                or config.get("shared_legend") is not None or not isinstance(panels,list)
                or not 2<=len(panels)<=16 or any(not isinstance(p,dict)
                    or not isinstance(p.get("colors"),list) or len(p["colors"])<2 for p in panels)):
            raise ValueError("Per-chart native legends require 2–16 separate multi-series panels, one common position and no shared_legend box")
        return pos["each"]
    if (pos not in (*_LEGEND_POSITIONS,"top_right") or config.get("shared_legend") is not None
            or not isinstance(panels,list) or len(panels)!=1 or not isinstance(panels[0],dict)
            or not isinstance(panels[0].get("colors"),list) or len(panels[0]["colors"])<2):
        raise ValueError("native_legend needs one chart with at least two named series, one top/bottom/left/right/top_right position and no shared_legend box")
    return pos


def _legend_after_series_edit(clause):
    """Only an explicit series-edit condition AND an automatic legend outcome.

    Scoping both parts to the same complete, unquoted statement avoids treating
    a legend redraw request, a change to the axes, or a negated wish as a live key.
    """
    edits=r"(?:改名|重命名|改色|换色|更改线型|修改线型|更换标记)"
    fields=r"(?:名称|名字|颜色|线型|标记)"
    zh_list=lambda token: token+rf"(?:(?:、|或|和|及){token})*"
    series=r"(?:一条|某条|一个|某个)?(?:曲线|系列)"
    action=rf"(?:(?:给)?{series}{zh_list(edits)}|(?:修改|更改|改变){series}的?{zh_list(fields)})"
    cond=rf"(?:当|在)?(?:我|我们)?{action}(?:以后|之后|后|时)"
    effect=r"(?:对应的)?图例(?:也)?(?:应当|应该|必须|需要|应|须|要)?(?:自动|同步|随之)(?:更新|改变|变化)"
    # Allow the condition either before or after the outcome; do not span another instruction.
    if re.fullmatch(rf"{cond}[，,]?{effect}|{effect}[，,]?{cond}",re.sub(r"\s+","",clause)):
        return True
    verbs=r"(?:rename|recolou?r|restyle)"
    target=r"(?:(?:a|the|one|any) (?:chart )?series)"
    cond=rf"(?:when|after) (?:i|we|you) {verbs}(?: (?:or|and) {verbs})* {target}"
    effect=(r"(?:the|its|that) (?:chart )?legend (?:should|must|needs to) (?:also )?"
            r"(?:update automatically|automatically update|stay in sync)")
    text=" ".join(clause.split())
    return bool(re.fullmatch(rf"{cond},? {effect}|{effect},? {cond}",text))


def _ftir_units(label, axis):
    """Only explicit spectral identities; never identify an unlabeled channel by magnitude."""
    import unicodedata
    t=unicodedata.normalize("NFKC",str(label)).casefold().replace("−","-")
    if axis=="x":
        wave=bool(re.search(r"wave\s*length|波长",t))
        number=bool(re.search(r"wave\s*number|波数|(?<![a-z])(?:cm|m)\s*(?:\^\s*)?-1|1\s*/\s*(?:cm|m)(?![a-z])",t))
        if wave and number:raise ValueError("Contradictory wavelength and wavenumber label")
        return "wavelength" if wave else "wavenumber" if number else None
    signals=[name for name,pattern in (("percent_transmittance",r"%\s*t(?:[^a-z]|$)|percent(?:age)?[- ]*transmittance|百分(?:透过率|透射率)|(?:transmittance|transmission|透过率|透射率)[^()]{0,5}\(\s*%\s*\)"),
            ("absorbance",r"\babsorbance\b|吸光度"),("fraction_transmittance",r"fraction(?:al)?[- ]*transmittance|(?:transmittance|透过率|透射率)[ (]*fraction")) if re.search(pattern,t)]
    if len(signals)>1:raise ValueError("Contradictory spectral ordinate declaration")
    return signals[0] if signals else None


def _axis_unit(label,quantity):
    """Distinguish explicit units without assigning any to a bare series name."""
    import unicodedata
    t=unicodedata.normalize("NFKC",str(label)).casefold().replace("−","-").replace("μ","u").replace("µ","u")
    if quantity=="wavenumber":
        m=re.search(r"(?<![a-z])(nm|um|mm|cm|m)\s*(?:\^\s*)?-1(?![0-9])|1\s*/\s*(nm|um|mm|cm|m)(?![a-z])",t)
        if not m and re.search(r"(?<![a-z])(?:nm|um|mm|cm|m)(?![a-z])",t):
            raise ValueError("Wavenumber requires reciprocal length, not a wavelength unit")
        return (m[1] or m[2]) if m else None
    if quantity=="wavelength":
        m=re.search(r"(?<![a-z])(nm|um|mm|cm|m)(?![a-z])",t)
        return m[1] if m else None


def _numeric_xy(panel):
    return panel.get("kind") in ("scatter","line","line_symbol")


def _check_spectral_labels(p,header):
    if not _numeric_xy(p):return
    for dim,target,labels in (("x",p["axes"][0],header[:1]),("y",p["axes"][1],header[1:])):
        known={v for label in [target,*labels] if (v:=_ftir_units(label,dim))}
        scales={scale for label in [target,*labels] if (scale:=_axis_unit(label,_ftir_units(label,dim)))}
        if len(known)>1 or len(scales)>1:raise ValueError(f"Conflicting spectral {dim} quantities in source headers/axis: {sorted(known|scales)}; no numerical conversion was requested or applied")


def bind_chart_instructions(spec, request):
    """Bind explicit display direction; do not reverse rows, negate X, or relabel an ordinate."""
    from route_support import unquoted_text
    spec=bind_live_legend(spec,request)
    explicit_windows=_window_request(spec,request)
    config=spec.get("chart_figure",{}); panels=config.get("panels")
    if not isinstance(panels,list) or not all(isinstance(p,dict) for p in panels):return spec
    text=unquoted_text(request).casefold()
    from polarization_voltage import scan_plot_context
    if scan_plot_context(text):
        # Same plot-only contract as the Origin route: do not draw unchanged
        # measurements under a request to correct iR or change electrodes.
        from polarization_sources import check_intent,axis_instruction_fields,current
        from polarization_voltage import requested, _CHANGE,WORDS,canonical
        from rrde_potential import _label, _VOLT
        check_intent(text)
        # Unlike a prepared Origin job this native reference writer does not scale voltage data.
        # Use the original capitalization for V/mV and compare a real source header, not a series name.
        original=unquoted_text(request);target=requested(original)
        for clause in re.split(r"[。；;，,!?！？]",original):
            if _CHANGE.search(clause) and requested(clause) and re.search(r"换算|折算|转换|从",clause):
                raise ValueError("This plot-only native chart does not convert coordinates; supply already verified columns in the display unit")
        # Use the actual title (including a quoted value), but never interpret an example inside quotations as an instruction.
        fields=[(h,v) for m,h,v in axis_instruction_fields(request) if original[m.start():m.end(1)]==m[1]]
        for panel in panels:
            axes=panel.get("axes");tables=panel.get("xy_tables",[panel.get("table")])
            if not isinstance(axes,list) or len(axes)!=2 or not isinstance(axes[0],str) or not isinstance(tables,list):raise ValueError("Expected reviewed CV axes and source tables")
            for horizontal,literal in fields:
                if horizontal and re.fullmatch(WORDS,literal,re.I):
                    if canonical(literal)!=_label(axes[0])[0]:
                        raise ValueError("The requested display unit does not match the actual CV coordinates")
                elif horizontal:
                    if (claimed:=_label(literal))!=_label(axes[0]) or claimed==(None,None):
                        raise ValueError("The requested CV potential/reference title differs from the actual axis; do not imply electrode calibration")
                if not horizontal:
                    stated=current("Current ("+literal+")" if literal in ("A","mA","µA","μA","uA","nA","pA") else literal)
                    existing=current(axes[1])
                    if not stated["unit"] or any(stated[k]!=existing[k] for k in ("kind","unit","form","basis")):
                        raise ValueError("The requested CV current title differs from the actual ordinate; do not imply scaling or normalization")
            for t in tables:
                if not isinstance(t,dict) or not isinstance(t.get("csv"),str):raise ValueError("Expected a literal CV source table")
                row=next(csv.reader(StringIO(t["csv"].lstrip("\ufeff")),strict=True),[])
                if not row:raise ValueError("Missing reviewed CV source header")
                if not (target or _VOLT.search(row[0]) or _VOLT.search(axes[0])):continue
                source,display=_label(row[0]),_label(axes[0])
                if source!=display or (target and (source[0]!=target or display[0]!=target)):
                    raise ValueError("Preserve the source voltage unit and original reference in native XY figures; no numerical conversion or electrode calibration is inferred")
    # Separate clauses, not decimal points. Numeric endpoints require exactly matching reviewed bounds.
    clauses=re.split(r"[。；;！!？?，,\n]",text)
    axis=r"(?:横(?:坐标|轴)|x\s*[- ]?axis|波数轴)"
    direction=r"大到小|高到低|小到大|低到高|递减|递增|倒序|逆序|降序|升序|decreasing|increasing|descending|ascending"
    number=r"([+−-]?\d+(?:\.\d+)?)"
    endpoint_clause=(r"(?:(两个面板|所有面板|全部面板)的?)?"+axis+r"\s*(?:从\s*)?"+number
                     +r"\s*(?:到|→|->)\s*"+number+r"\s*(cm[⁻−-]¹|cm\^-1|cm-1)?")
    present=bool(re.search(axis,text,re.I) and (re.search(direction,text,re.I) or re.search(endpoint_clause,text,re.I)))
    # A specific spectrum ordinate in prose must not be published under the opposite label.
    for c in clauses:
        if re.search(r"纵轴|y[- ]?axis",c):
            claimed=_ftir_units(c,"y")
            if claimed and any(_ftir_units(p["axes"][1],"y")!=claimed for p in panels if _numeric_xy(p) and isinstance(p.get("axes"),list) and len(p["axes"])==2):
                raise ValueError("The requested spectral ordinate conflicts with, or is not bound by, the reviewed axis")
    if not present:return spec
    if (re.search(r"(?:转换|换算)(?:为|成)|convert to",text) or (not explicit_windows and
            re.search(r"缺测|断点|缺失区间|不要连线|do not connect|unmeasured gap",text))):
        raise ValueError("Bind additional conversion or missing-segment evidence separately; axis direction alone cannot implement it")
    rules=[]
    endpoints=None; scope=None
    for c in clauses:
        c=c.strip().strip(".")
        if not (re.search(axis,c,re.I) or re.search(direction,c,re.I)):continue
        if re.fullmatch(r"从左(?:向|往|到)右(?:递减|递增)",c):
            rules.append(c.endswith("递减"));continue
        rx=r"(?:(两个面板|所有面板|全部面板)的?)?"+axis+r"(?:按波数)?(?:从|按)?(大到小|高到低|小到大|低到高|递减|递增|倒序|逆序|降序|升序)(?:方向)?(?:显示|排列)?"
        m=re.fullmatch(rx,c,re.I)
        if m:
            rules.append(m[2] in ("大到小","高到低","递减","倒序","逆序","降序"));scope=m[1] or scope;continue
        m=re.fullmatch(endpoint_clause,c,re.I)
        if m:
            ab=[float(a.replace("−","-")) for a in (m[2],m[3])]
            if ab[0]==ab[1] or endpoints is not None:raise ValueError("Bind one non-degenerate axis direction and range")
            endpoints=sorted(ab);rules.append(ab[0]>ab[1]);scope=m[1] or scope
            if m[4] and any(not p.get("axes") or _ftir_units(p["axes"][0],"x")!="wavenumber" or _axis_unit(p["axes"][0],"wavenumber")!="cm" for p in panels):raise ValueError("Requested cm-1 range requires a wavenumber axis")
            continue
        m=re.fullmatch(r"(?:display (?:the )?)?x[- ]?axis (?:in )?(descending|ascending)(?: order)?(?: (?:in|for) (both|all) panels)?",c,re.I)
        if m:rules.append(m[1]=="descending");scope=m[2] or scope;continue
        raise ValueError("Ambiguous X-axis direction or scope; bind a single direction and reviewed panel-specific range")
    if not rules or len(set(rules))!=1 or (len(panels)>1 and not scope) or (scope in ("两个面板","both") and len(panels)!=2):
        raise ValueError("Bind an unambiguous display direction to one or explicitly all numeric panels")
    if any(not _numeric_xy(p) or ("reverse_x" in p and (type(p["reverse_x"]) is not bool or p["reverse_x"]!=rules[0]))
           or (endpoints is not None and p.get("ranges",{}).get("x",[])[:2]!=endpoints) for p in panels):
        raise ValueError("X-axis direction/range conflicts with the reviewed numeric chart plan")
    return dict(spec,chart_figure=dict(config,panels=[dict(p,reverse_x=rules[0]) for p in panels]))


def _window_slots(panel, rows):
    """1-based inclusive *source data* rows. Never infer windows from X increments."""
    cfg=panel["data_windows"]
    if (panel.get("kind") not in ("line","line_symbol") or "xy_tables" in panel or "workbook_layout" in panel
            or not isinstance(cfg,dict) or set(cfg)!={"basis","windows"} or cfg["basis"] not in ("selected","measured")):
        raise ValueError("Explicit windows need one shared numeric source table, line series and selected or measured basis")
    windows=cfg["windows"];xs=[r[0] for r in rows]
    if (not isinstance(windows,list) or not 2<=len(windows)<=64 or not
            (all(a<b for a,b in zip(xs,xs[1:])) or all(a>b for a,b in zip(xs,xs[1:])))):
        raise ValueError("Bind 2–64 windows on a strictly monotone source X; do not infer or sort segments")
    result=[]; prior=0; seen=set()
    for w in windows:
        if not isinstance(w,dict) or set(w)!={"id","source_rows"} or not isinstance(w["id"],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}",w["id"]):
            raise ValueError("Window requires a unique literal ID and inclusive source_rows")
        name=w["id"];ab=w["source_rows"]
        if (name.casefold() in seen or not isinstance(ab,list) or len(ab)!=2 or any(type(i) is not int for i in ab)
                or not prior<ab[0]<ab[1]<=len(rows) or (cfg["basis"]=="measured" and ab[0]!=prior+1)):
            raise ValueError("Named source windows must lie in row order, have >=2 points and never overlap; measured windows partition all rows")
        if result:result.append(None)
        result.extend((i,name) for i in range(ab[0]-1,ab[1]));seen.add(name.casefold());prior=ab[1]
    if cfg["basis"]=="measured" and prior!=len(rows):raise ValueError("Measured windows cannot omit source rows")
    return result


def _window_request(spec, request):
    from route_support import unquoted_text
    config=spec.get("chart_figure",{});ps=config.get("panels",[]) if isinstance(config,dict) else []
    if not isinstance(ps,list):return
    jobs=[p for p in ps if isinstance(p,dict) and "data_windows" in p]
    original=unquoted_text(request);q=original.casefold()
    require=bool(re.search(r"窗|段|缺测|区间|中间|window|gap|interval",q) and
                 re.search(r"不(?:要|得|应)?(?:跨[^，。；]{0,8})?(?:连线|连接|桥接)|断开|do not connect|do not bridge|leave (?:a |the )?gap",q))
    if not jobs:
        if require:raise ValueError("Specify verified disjoint source-row windows before drawing: no inferred gaps or cross-gap lines")
        return
    allowed=re.sub(r"不(?:要|做|作)?插值|without interpolation|no interpolation|do not interpolate","",q)
    if re.search(r"插值|interpolat|桥接缺测|连接所有观测|connect all points",allowed):
        raise ValueError("Interpolation or bridging conflicts with the reviewed no-connection windows")
    if require and len(ps)>1:
        if len(ps)==2 and re.search(r"下图|第二(?:个)?面板|lower panel",q):
            if ps[1] not in jobs or ps[0] in jobs:raise ValueError("Bind the requested lower windowed panel without changing the companion")
        elif len(jobs)!=len(ps) or not re.search(r"所有面板|两个面板|all panels|both panels",q):
            raise ValueError("Identify the panel(s) to which the no-connection request applies")
    for p in jobs:
        header,observations,_=_panel_tables(p);_window_slots(p,observations)
        basis=p["data_windows"]["basis"]
        # Negated acquisition statements describe display selections, not physical missingness.
        semantic=re.sub(r"(?:(?:并)?不(?:代表|表示|等于|意味着|是)|并非)\s*(?:缺测|未采集|未测量)|(?:not|does not imply) (?:an? )?(?:unmeasured interval|acquisition gap)", "", q)
        if semantic!=q and basis=="measured" and re.search(r"显示|展示|选定|裁取|原始数据都有测量|original data (?:are|were) complete",q):
            raise ValueError("A display-only selection with no declared acquisition gap must use selected windows")
        if ((re.search(r"缺测|未(?:采集|测量)|分.{0,2}段采集|(?:测量|采集)窗|unmeasured|acquisition windows",semantic) and basis!="measured")
            or (re.search(r"显示窗|裁取|选定窗|selected windows",semantic) and basis!="selected")):
            raise ValueError("Selected display windows are not evidence of unmeasured or separately acquired intervals")
        counts=re.findall(r"([一二两三四五六七八九十百0-9]+)个?(?:选定|显示|测量|采集)?(?:窗(?:口)?|段采集)",semantic)
        if counts:
            names={"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10}
            n=len(p["data_windows"].get("windows",[])) if isinstance(p["data_windows"],dict) else 0
            if any((int(d) if d.isdigit() else names.get(d))!=n for d in counts):raise ValueError("Declared number of windows differs from the request")
        if re.search(r"(?:一项|一个)图例|one legend",q) and (config.get("shared_legend") is not None or p.get("legend")=="hide"):
            raise ValueError("Windowed logical spectra need native legend entries when requested")
        # Explicit gap quantities must match adjacent real endpoints and their unit, or be declined.
        # Other range syntax is deliberately not treated as an unqualified request.
        for clause in re.split(r"[，,。；;!?！？\n]",original):
            if not re.search(r"\d",clause):continue
            interval=("之间" in clause or re.search(r"\bbetween\b",clause,re.I))
            if not interval:
                if len(re.findall(r"\d+(?:\.\d+)?",clause))>=2 and re.search(r"[-–—→]|到|至| to ",clause,re.I) and re.search(r"选|窗|段|缺测|不(?:要)?连线|空档|gap|window",clause,re.I):
                    raise ValueError("Review the literal numeric window limits in the source-row plan")
                continue
            number=r"([+−-]?\d+(?:\.\d+)?)"
            unit=r"\s*([^\d\s与和到至,，;；]*?)\s*"
            m=re.fullmatch(r"\s*(?:在)?"+number+unit+r"(?:与|和|到|至|→|–)\s*"+number+unit+r"之间(?:缺测|未采集|未测量|不要连线|不连线|不连接|留空)?\s*[.。]?",clause)
            if not m:raise ValueError("A requested numeric gap must match verified adjacent source endpoints and their original units")
            ww=p["data_windows"]["windows"]
            actual={tuple(sorted((observations[a["source_rows"][1]-1][0],observations[b["source_rows"][0]-1][0]))) for a,b in zip(ww,ww[1:])}
            from unicodedata import normalize
            def axisunit(t):
                t=normalize("NFKC",t).replace("−","-").replace("^","").replace(" ","")
                return {"秒":"s"}.get(t,t)
            stated={axisunit(v) for v in (m[2],m[4]) if v}
            if stated:
                observed=set()
                for label in (header[0],p["axes"][0]):
                    u=re.search(r"[(\[]([^()\[\]]+)[)\]]\s*$",label)
                    if not u:raise ValueError("The numeric gap unit is not bound in the axis header")
                    observed.add(axisunit(u[1]))
                if stated!=observed or len(observed)!=1:raise ValueError("Requested gap units differ from the source; no conversion is inferred")
            if tuple(sorted(float(i.replace("−","-")) for i in (m[1],m[3]))) not in actual:
                raise ValueError("The stated gap limits disagree with the observed source points that bracket the break")
    return require  # Only a positively bound, validated window request can discharge a separate gap instruction.



def bind_live_legend(spec, request):
    """Bind explicit live-key intent to this reviewed chart only, never move a detached key silently."""
    config=spec.get("chart_figure")
    if not isinstance(config,dict):return spec
    _native_legend(config)
    # Accept an explicit distribution, not a vague request for one "live" key
    # on a multi-chart slide. Only a complete, unquoted placement clause counts.
    from route_support import unquoted_text
    instruction=unquoted_text(request).casefold()
    clauses=[c.strip() for c in re.split(r"[。；;.!?！？\n，,]",instruction) if c.strip()]
    positions={"上方":"top","顶部":"top","下方":"bottom","底部":"bottom","左侧":"left","右侧":"right"}
    own=r"(?:请)?(?:把|将)?每个(?:面板|图表)(?:各自|自己)的(?:联动图例|原生图表图例)(?:都|分别)?(?:放在|放到|置于|位于)(?:各自(?:的)?)?(?:图表)?"
    per=[(i,m[1]) for i,c in enumerate(clauses) if (m:=re.fullmatch(own+"("+"|".join(positions)+")",c))]
    if per:
        i,word=per[0]; value={"each":positions[word]}
        if len(per)!=1 or any(re.search(r"图例|legend|(?:放在|改放|移到|置于|放到)(?:图表)?[上下左右]",c)
                              for j,c in enumerate(clauses) if j!=i):
            raise ValueError("Specify only one independent legend placement for all panels; a shared key is a different request")
        if "native_legend" in config and config["native_legend"]!=value:
            raise ValueError("Per-chart placement conflicts with the reviewed native_legend")
        updated=dict(config,native_legend=value);_native_legend(updated)
        return dict(spec,chart_figure=updated)
    affirmative=(r"联动图例|图例(?:应|需|须|要|必须|自动|能|会|跟)*随(?:着)?(?:修改的)?(?:曲线|系列)"
                 r"|图例[^，,不]{0,12}[，,]并(?:自动)?跟?随(?:修改的)?(?:曲线|系列)"
                 r"|\blive[- ]linked (?:chart )?legend\b|\blegend (?:that |must |should |automatically )*"
                 r"(?:tracks?|follows?) (?:the )?(?:chart )?series")
    requested_position=None
    for clause in re.split(r"[。；;.!?！？\n]", instruction):
        after_edit=_legend_after_series_edit(clause)
        # An explicitly reviewed key per chart already follows its own series;
        # an unplaced edit condition neither requests a shared key nor moves it.
        if after_edit and isinstance(config.get("native_legend"),dict):continue
        active=after_edit
        for hit in re.finditer(affirmative,clause):
            before=clause[:hit.start()]
            if re.search(r"(?:不要|不能|禁止|不使用|不采用|不用|\bdo not|\bdon['’]t|\bnever|\bwithout)"
                         r"\s*(?:让|用|使用|启用|采用|(?:use|using|add|want|require)\s+)?(?:a |an |any )?\s*$",before):
                if "native_legend" in config:
                    raise ValueError("Explicit prohibition of a live-linked legend conflicts with native_legend.")
                continue
            if not re.search(r"(?:无需|不需要|不要求|不必|并非|不是|不|\bnot|\bno)\s*(?:使用|启用|a |an |any )?\s*$",before):
                active=True
        if not active:continue
        if config.get("shared_legend") is not None:
            raise ValueError("A detached shared_legend cannot follow chart-series edits. For one live key, "
                             "omit shared_legend and review a native_legend position; external slide-key geometry is not retained.")
        panels=config.get("panels")
        if not isinstance(panels,list) or len(panels)!=1:
            raise ValueError("Explicit live legend placement needs one reviewed chart; separate chart legends cannot act as one cross-chart key.")
        if not isinstance(panels[0],dict) or not isinstance(panels[0].get("colors"),list) or len(panels[0]["colors"])<2:
            raise ValueError("The live legend contract needs at least two named series.")
        directions={"top_right":r"右上角|\btop[- ]right\b","top":r"上方|顶部|上侧|置顶|\btop\b(?![- ]right)|\babove\b","bottom":r"下方|底部|下侧|置底|\bbottom\b|\bbelow\b",
                    "left":r"左侧|左边|\bleft\b","right":r"右侧|右边|\bright\b"}
        # Only read a position immediately attached to the legend, not a
        # statement about a curve, axis or source feature elsewhere in the brief.
        positions=[k for k,v in directions.items() if re.search(
            r"(?:图例(?:位置)?(?:位于|放在|放到|在|居)?(?:图表|绘图区|图框)?|legend (?:at |on |to |is |positioned |the |chart |plot )*)(?:"+v+r")",clause)]
        if len(positions)>1:raise ValueError("Review one native chart legend position.")
        if positions:
            if "native_legend" in config and config["native_legend"]!=positions[0]:
                raise ValueError("Requested live legend position conflicts with the reviewed chart plan.")
            if requested_position and requested_position!=positions[0]:
                raise ValueError("Review one native chart legend position.")
            requested_position=positions[0]
    return dict(spec,chart_figure=dict(config,native_legend=requested_position)) if requested_position else spec


def _log_axes(panel, rows):
    """A display transform, never a substitute for the measured workbook coordinates."""
    if "log_axes" not in panel:return {}
    scales=panel["log_axes"]
    if (not isinstance(scales,dict) or not scales or set(scales)-{"x","y"}
            or panel["kind"] not in {"line","line_symbol","scatter"}):
        raise ValueError("Use log_axes only for named numeric XY axes")
    groups=rows if "xy_tables" in panel else (rows,)
    for dim,bounds in scales.items():
        if (dim in panel.get("ranges",{}) or not isinstance(bounds,list) or len(bounds)!=2
                or any(type(x) not in (int,float) or not math.isfinite(x) for x in bounds)
                or not 0 < bounds[0] < bounds[1]):
            raise ValueError("A log axis needs positive ascending bounds, without a linear tick increment")
        lo,hi=bounds
        for group in groups:
            for row in group:
                if any(not lo<=x<=hi for x in (row[:1] if dim=="x" else row[1:])):
                    raise ValueError("All measurements on a log axis must be positive and within its reviewed bounds; no clipping or omission")
    return scales


def _set_log_axes(chart, scales):
    from pptx.oxml.xmlchemy import OxmlElement
    for dim,(lo,hi) in scales.items():
        axis=chart.category_axis if dim=="x" else chart.value_axis
        scaling=axis._element.xpath("./c:scaling")[0]
        base=OxmlElement("c:logBase");base.set("val","10")
        scaling.insert(0,base)  # ECMA-376 CT_Scaling: logBase precedes orientation, max and min.
        axis.minimum_scale=lo;axis.maximum_scale=hi


def _verify_log_axes(chart,panel):
    expected=panel.get("log_axes",{})
    if not chart._chartSpace.xpath(".//c:scaling/c:logBase") and not expected:return
    if not expected:raise ValueError("Unrequested native log axis")
    # valAx element order need not equal XY role order. Check the actual scatterChart references.
    plot=chart.plots[0]._element
    ids=plot.xpath("./c:axId/@val")
    if len(ids)!=2 or len(set(ids))!=2:raise ValueError("Ambiguous native XY log axis IDs")
    for dim,aid in zip(("x","y"),ids,strict=True):
        axes=[ax for ax in plot.getparent().xpath("./c:valAx") if ax.xpath("./c:axId/@val")==[aid]]
        if len(axes)!=1:raise ValueError("Missing or ambiguous native XY log axis")
        axis=axes[0]
        native=axis.xpath("./c:scaling/c:logBase/@val");bounds=expected.get(dim)
        if bounds is None:
            if native:raise ValueError("Unrequested native log axis")
        elif (len(native)!=1 or float(native[0])!=10 or
              [list(map(float,axis.xpath("./c:scaling/c:"+k+"/@val"))) for k in ("min","max")]!=[[n] for n in bounds]):
            raise ValueError("Native log axis or bounds differ from the reviewed scale")


def _prepare(request,spec):
    from reference_reconstruction import inspect_reference
    if (set(spec)-{"source","sha256","chart_figure","width_mm","delivery_mode","embed_reference","require_split","visual_review","style_policy"}
            or not isinstance(spec.get("source"),str) or spec["delivery_mode"]!="Native" or spec["embed_reference"]):
        raise ValueError("Use a Native chart_figure plan without legacy objects or embedded reference pixels")
    from reference_style import contract
    if contract(spec.get("style_policy"))["mode"] != "preserve":
        raise ValueError("Native chart_figure supports reviewed flat chart styling, not an unbound enhancement effect")
    source = (Path(request).parent / spec["source"]).resolve(strict=True)
    reference=inspect_reference(source)
    if spec.get("sha256")!=reference["sha256"]:raise ValueError("Reference hash changed")
    width=spec.get("width_mm",180)
    if type(width) not in (int,float) or not 45 <= width <= 480:raise ValueError("Chart figure width_mm outside 45..480")
    config=spec["chart_figure"]
    if not isinstance(config,dict) or set(config)-{"panels","shared_legend","native_legend","style"}:
        raise ValueError("Unknown chart figure setting")
    style=config.get("style",{})
    if (not isinstance(style,dict) or set(style)-{"body_pt","line_pt","mark_pt"}
            or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<v<=72 for v in style.values())):
        raise ValueError("Use positive physical body_pt, line_pt and mark_pt up to 72pt")
    panels=config.get("panels")
    if not isinstance(panels,list) or not 1<=len(panels)<=16:raise ValueError("Expected 1–16 editable chart panels")
    from chart_source_columns import validate as validate_layout
    seen=set(); compiled=[]; total=0
    for p in panels:
        if not isinstance(p,dict) or set(p)-{"id","mark","box","kind","axes","title","colors","table","xy_tables","ranges","frame","line_styles","workbook_layout","legend","markers","log_axes","reverse_x","data_windows","xy_marker_only"}:
            raise ValueError("Unknown chart panel setting")
        if (not isinstance(p.get("id"),str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}",p["id"])
                or seen.intersection((p["id"],p["id"]+"_mark"))):
            raise ValueError("Use unique chart panel IDs")
        seen.update((p["id"],p["id"]+"_mark"))
        if p["mark"]!="" or len(panels)!=1:_text(p["mark"])
        _box(p["box"])
        if p.get("kind") not in {"line","line_symbol","scatter","column","category_line"}:raise ValueError("Unsupported native chart type")
        if p.get("frame","axes") not in ("axes","box"):raise ValueError("Use axes or box")
        if p.get("legend","auto") not in ("auto","hide") or (p.get("legend")=="hide" and ("native_legend" in config or config.get("shared_legend") is not None)):
            raise ValueError("Explicitly hidden legend conflicts with a requested native/shared legend")
        if not isinstance(p.get("axes"),list) or len(p["axes"])!=2:raise ValueError("Supply both axis labels with known units")
        for name in p["axes"]:_text(name)
        if "title" in p:_text(p["title"])
        if not isinstance(p.get("ranges",{}),dict):raise ValueError("Ranges must be an axis mapping")
        for dim,vals in p.get("ranges",{}).items():
            if (dim not in ("x","y") or (dim=="x" and p["kind"] in ("column","category_line")) or
                    not isinstance(vals,list) or len(vals)!=3 or any(type(v) not in (int,float)
                    or not math.isfinite(v) for v in vals) or not vals[0]<vals[1] or vals[2]<=0
                    or (vals[1]-vals[0])/vals[2]>1000):
                raise ValueError("Ranges require an ascending finite numeric range and a positive tick increment")
        if "reverse_x" in p and (not _numeric_xy(p) or type(p["reverse_x"]) is not bool):
            raise ValueError("reverse_x is a boolean display choice for numeric XY panels only")
        validate_layout(p)
        header,rows,count=_panel_tables(p)
        _check_spectral_labels(p,header);total+=count
        if "data_windows" in p:
            if config.get("shared_legend") is not None:raise ValueError("Use chart-owned series and legend for windowed spectra")
            if len({h.strip().casefold() for h in header})!=len(header) or {h.strip().casefold() for h in header}&{"window id","source data row","window basis"}:
                raise ValueError("Use distinct source headers, not the reserved window mapping labels")
            _window_slots(p,rows)
        if "xy_marker_only" in p and ("xy_tables" not in p or config.get("shared_legend") is not None
                or p.get("legend")=="hide" or "line_styles" in p):
            raise ValueError("Independent marker roles require a chart-owned legend and no conflicting all-series dash policy")
        _log_axes(p,rows)
        if total>100_000:raise ValueError("Chart figure point budget exceeded")
        if not isinstance(p.get("colors"),list) or len(p["colors"])!=len(header)-1 or any(
                not isinstance(s,str) or not re.fullmatch("#[A-Fa-f0-9]{6}",s) for s in p["colors"]):
            raise ValueError("Supply one explicit RGB color per measured series")
        if "markers" in p and (p["kind"]!="category_line" or config.get("shared_legend") is not None
                or not isinstance(p["markers"],list) or len(p["markers"])!=len(header)-1
                or any(k not in ("circle","diamond","square","triangle") for k in p["markers"])):
            raise ValueError("Use one explicit native marker per category-line series, without detached shared legend")
        if "line_styles" in p and (p["kind"] not in ("line","line_symbol","category_line")
                or not isinstance(p["line_styles"],list) or len(p["line_styles"])!=len(header)-1
                or any(not isinstance(k,str) or k not in _DASH for k in p["line_styles"])):
            raise ValueError("Supply one solid/dash/dot/dash_dot per line series only")
        compiled.append((p,header,rows))
    legend=config.get("shared_legend")
    _native_legend(config)
    if legend is not None:
        _box(legend)
        if any(h[1:]!=compiled[0][1][1:] or [c.upper() for c in p["colors"]]!=
               [c.upper() for c in panels[0]["colors"]] for p,h,_ in compiled):
            raise ValueError("Shared legend requires exactly the same ordered series identities and colors")
        if _key_kind(panels)=="color_only":
            colors=[c.upper() for c in panels[0]["colors"]]
            if len(set(colors))!=len(colors) or any(any(k!="solid" for k in _line_styles(p)) for p in panels):
                raise ValueError("Mixed chart kinds can share only distinct colors, not a line-style key; omit shared_legend for per-chart legends")
        elif any(_line_styles(p)!=_line_styles(panels[0]) for p in panels):
            raise ValueError("Shared legend requires matching ordered line styles; omit shared_legend for per-chart legends")
    boxes=[p["box"] for p,_,_ in compiled]+([legend] if legend is not None else [])
    for i,(x,y,w,h) in enumerate(boxes):
        for a,b,c,d in boxes[:i]:
            if min(x+w,a+c)-max(x,a)>1e-8 and min(y+h,b+d)-max(y,b)>1e-8:
                raise ValueError("Chart and shared legend boxes must not overlap; insets need a separate plan")
    return source,reference,width,compiled,legend


def chart_plan(request,spec):
    _,ref,width,entries,legend=_prepare(request,spec)
    return _summary(ref,width,entries,legend,spec["chart_figure"].get("native_legend"))


def _summary(ref,width,entries,legend,native_legend=None):
    return {"workflow":"reference_figure_reconstruction","backend":"native_chart_figure",
            "source_sha256":ref["sha256"],"size_px":ref["size_px"],"width_mm":width,
            "delivery_mode":"Native","panels":[{"id":p["id"],"mark":p["mark"],"kind":p["kind"],
               "series":headers[1:],**_source_summary(p,headers,data),"box":p["box"],
               **({"title":p["title"]} if "title" in p else {}),
               **({"workbook_layout":p["workbook_layout"]} if "workbook_layout" in p else {}),
               **({"line_styles":p["line_styles"]} if "line_styles" in p else {}),
               **({"log_axes":p["log_axes"]} if "log_axes" in p else {}),
               **({"reverse_x":p["reverse_x"]} if "reverse_x" in p else {}),
               **({"data_windows":p["data_windows"]} if "data_windows" in p else {}),
               **({"xy_marker_only":p["xy_marker_only"]} if "xy_marker_only" in p else {}),
               **({"markers":p["markers"]} if "markers" in p else {}),
               **({"legend":"hide"} if p.get("legend")=="hide" else {})} for p,headers,data in entries],
            **({"native_legend":{"position":native_legend["each"] if isinstance(native_legend,dict) else native_legend,
                **({"scope":"one per chart","panels":[p["id"] for p,_,_ in entries]} if isinstance(native_legend,dict) else {}),
                "style_source":"chart series","layout":"inside chart; host lays out key and plot"}} if native_legend else {}),
            "shared_legend_encoding":_key_kind([p for p,_,_ in entries]) if legend else None,
            "shared_legend":"editable labels; not cross-chart style-linked" if legend else None,
            "next_edit":"PowerPoint Edit Data opens each chart's embedded workbook; stable slide shape IDs support scoped edits."
                        + (" To change one shared series across all panels and its key, supply this PPTX and its matching reconstruction.json through scientific_ppt.py (references/local-editing.md#shared-chart-series)." if legend else "")}


def build_chart_reference(request,output,spec):
    import numpy as np
    from pptx.util import Pt
    from pptx_primitives import Canvas,U
    from panel_delivery import _chart
    from edit_native import set_semantic_metadata
    from audit_pptx import validate_delivery_mode
    from cli_runtime import publish_new_directory

    out=Path(output)
    if out.exists() or out.is_symlink():raise FileExistsError(out)
    source,ref,width,panels,legend=_prepare(request,spec)
    w=width*36000/U;h=w*ref["size_px"][1]/ref["size_px"][0]
    if not 90<=h<=5040:raise ValueError("Chart page is too small or large for a readable projection")
    c=Canvas(w,h,portable=True)
    style=spec["chart_figure"].get("style",{})
    body_pt=style.get("body_pt",max(5,min(10,width/21)))
    line_pt=style.get("line_pt",1.5)
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_TICK_MARK
    from native_scripts import normalize_runs
    def diagram_box(v):return tuple(a*b for a,b in zip(v,(w,h,w,h)))
    marker_pt=3
    for p,header,rows in panels:
        x,y,pw,ph=diagram_box(p["box"])
        if min(pw,ph)<80:raise ValueError("Panel too small for a chart, labels and native workbook")
        inputs={"id":p["id"],"kind":p["kind"],"axes":p["axes"],"colors":p["colors"],
                "legend":"hide" if legend else p.get("legend","auto"),"drawing":{k+"lim":v for k,v in p.get("ranges",{}).items()}}
        xy_data=None
        if p.get("workbook_layout")=="source_columns":
            from shared_axis_xy import SharedAxisXY
            xy_data=SharedAxisXY(header[0])
        if "data_windows" in p:
            from shared_axis_xy import WindowedAxisXY
            slots=_window_slots(p,rows);xy_data=WindowedAxisXY(header,rows,slots,p["data_windows"]["basis"])
            projected=[rows[v[0]] if v is not None else [None]*len(header) for v in slots]
            chart_shape=_chart(c,inputs,header,np.asarray(projected,dtype=object),pw,ph,xy_data=xy_data)
        elif "xy_tables" in p:
            from shared_axis_xy import IndependentAxisXY
            chart_shape=_chart(c,inputs,header,None,pw,ph,xy_data=IndependentAxisXY(header[0]),xy_rowsets=rows)
        else:
            chart_shape=_chart(c,inputs,header,np.array(rows,dtype=object if p["kind"]=="category_line" else None),pw,ph,xy_data=xy_data)
        chart_shape.left,chart_shape.top=round(x*U),round(y*U)
        chart_shape.width,chart_shape.height=round(pw*U),round(ph*U)
        chart=chart_shape.chart
        _set_log_axes(chart,p.get("log_axes",{}))
        # General formatting exposes binary noise for large log coordinates (e.g. 3.999999999999997E+17).
        # A compact scientific display changes no source coordinates or bounds.
        for dim,bounds in p.get("log_axes",{}).items():
            if bounds[0]>=1e6 or bounds[1]<=1e-4:
                ax=chart.category_axis if dim=="x" else chart.value_axis
                ax.tick_labels.number_format="0.###E+00";ax.tick_labels.number_format_is_linked=False
        if p.get("reverse_x"):
            from pptx.enum.chart import XL_AXIS_CROSSES,XL_TICK_LABEL_POSITION
            chart.category_axis.reverse_order=True
            chart.value_axis.tick_label_position=XL_TICK_LABEL_POSITION.NEXT_TO_AXIS
            chart.category_axis.crosses=XL_AXIS_CROSSES.MAXIMUM  # left side of the descending numeric scale

        if "xy_tables" in p and not p.get("xy_marker_only"):
            from shared_axis_xy import longest_cache_first
            longest_cache_first(chart,rows)
        if "title" in p:
            chart.has_title=True
            tf=chart.chart_title.text_frame;tf.text=p["title"]
            for paragraph in tf.paragraphs:
                for run in paragraph.runs:
                    run.font.size=Pt(body_pt);run.font.bold=False;run.font.name="Arial"
                    run.font.color.rgb=RGBColor.from_string("202020")
        if "native_legend" in spec["chart_figure"]:
            from pptx.enum.chart import XL_LEGEND_POSITION
            setting=spec["chart_figure"]["native_legend"]
            word=setting["each"] if isinstance(setting,dict) else setting
            position=XL_LEGEND_POSITION.CORNER if word=="top_right" else XL_LEGEND_POSITION[word.upper()]
            if chart.legend.position!=position:chart.legend.position=position
            if not isinstance(setting,dict):
                chart.legend.include_in_layout=(word=="top_right")  # only a specifically requested corner overlays the plot
                chart.legend.font.size=Pt(body_pt)
            # Each existing chart-owned legend already has its font and layout.
            # For an explicit per-panel move change the anchor only.
        # Figure typography is set in final physical points, not scaled down a
        # second time because a chart occupies half a page. Suppress the default
        # template's bold titles and unsolicited minor marks on flat journal plots.
        for axis in (chart.category_axis, chart.value_axis):
            axis.minor_tick_mark=XL_TICK_MARK.NONE
            axis.tick_labels.font.size=Pt(body_pt)
            axis.tick_labels.font.color.rgb=RGBColor.from_string("202020")
            axis.format.line.width=Pt(.8)
            axis.format.line.color.rgb=RGBColor.from_string("202020")
            frame=axis.axis_title.text_frame
            for paragraph in frame.paragraphs:
                paragraph.font.size=Pt(body_pt)
                paragraph.font.bold=False
                for run in paragraph.runs:
                    run.font.name="Arial";run.font.size=Pt(body_pt);run.font.bold=False
                    run.font.color.rgb=RGBColor.from_string("202020")
            normalize_runs(frame._txBody,braced=True)
        if p["kind"] in ("line","line_symbol","category_line"):
            for series,dash in zip(chart.series,_line_styles(p),strict=True):
                series.format.line.width=Pt(line_pt)
                if "line_styles" in p:_apply_dash(series.format.line,dash)
        _xy_marker_roles(chart,p,write=True)
        if "markers" in p:
            from pptx.enum.chart import XL_MARKER_STYLE
            for series,marker in zip(chart.series,p["markers"],strict=True):
                series.marker.style=XL_MARKER_STYLE[marker.upper()]
        if p is panels[0][0] and p["kind"] in ("line_symbol","scatter","category_line"):
            marker_pt=chart.series[0].marker.size
        set_semantic_metadata(chart_shape,{"id":p["id"],"role":"quantitative_chart",**_binding(p)})
        if p.get("frame","axes")=="axes":
            frame=chart_shape.chart._chartSpace.chart.plotArea
            for prop in frame.xpath("./c:spPr"):frame.remove(prop)
        if p["mark"]:
            mark=c.text(p["id"]+" / panel mark",p["mark"],x,y,pw*.13,ph*.095,
                        size=style.get("mark_pt",body_pt*1.34),bold=True,font_name="Arial")
            set_semantic_metadata(mark,{"id":p["id"]+"_mark","role":"panel_mark"})
    if legend:
        x,y,lw,lh=diagram_box(legend);p,header,_=panels[0]
        slot=lw/(len(header)-1)
        from pptx.enum.text import MSO_ANCHOR
        kind=_key_kind([panel for panel,_,_ in panels])
        for i,(name,color,dash) in enumerate(zip(header[1:],p["colors"],_line_styles(p),strict=True)):
            ox=x+i*slot
            _draw_key(c,f"legend {i+1} sample",kind,color[1:],dash,
                      (ox,y+lh*.5,slot*.18,lh),line_pt,marker_pt)
            label=c.text(f"legend {i+1} label",name,ox+slot*.21,y,slot*.78,lh,
                         size=body_pt,font_name="Arial")
            label.text_frame.vertical_anchor=MSO_ANCHOR.MIDDLE
            label.text_frame.margin_top=label.text_frame.margin_bottom=label.text_frame.margin_left=0
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as td:
        stage=Path(td)/"figure";stage.mkdir()
        deck=stage/"figure.pptx";c.save(deck)
        audit=validate_delivery_mode(deck,"Native",require_split=spec["require_split"])
        if audit["errors"]:raise ValueError(f"Native data chart audit failed: {audit['errors']}")
        verified = verify_chart_tables(deck,panels)
        report=_summary(ref,width,panels,legend,spec["chart_figure"].get("native_legend"))
        report.update(sha256=ref["sha256"],figure_sha256=sha256(deck.read_bytes()).hexdigest(),
                      reference_image_used=False,split_editable=all(s["editable_leaves"]>=2 for s in audit["slides"] if not s["hidden"]),delivery_status="draft_pending_visual_review",
                      powerpoint_validation="not_run",visual_validation="not_run",
                      data_boundary="Supplied numerical tables only. Excel workbooks embedded; no Origin OLE or inferred points.")
        report.update(region_px=[0,0,*ref["size_px"]],
                      review_regions={p["id"]:[v*ref["size_px"][j%2] for j,v in enumerate(p["box"])]
                                      for p,_,_ in panels},
                      delivery_boundary={"mode":"Native","chart_count":len(panels),
                                         "reference_image_used":False,"rendered_components":[]},
                      native_workbook_readback=verified, numeric_precision=({**precision_scope(),
                          "source_decimal_distinctions":"verified for numerical responses/XY axes; literal categories and empty positions checked separately"}
                          if any(p["kind"]=="category_line" for p,_,_ in panels) else precision_scope()), objects=[],powerpoint_review=None,
                      review_required=["Compare native chart labels, frame spacing, data and legend against the reference"],
                      quality_gate={"visual_risks":[],"label_feedback":{"status":"not_run"},
                                    "scientific_fidelity":"supplied data and chart caches verified; visual review required"})
        if spec.get("visual_review"):
            from powerpoint_visual_review import review
            checked=review(deck,stage/"review")
            report["powerpoint_validation"]=checked.get("powerpoint_reopen","not_run")
            report["powerpoint_review"]={**checked,"output_dir":"review","file":"figure.pptx"}
        (stage/"reconstruction.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        if sha256(source.read_bytes()).hexdigest()!=ref["sha256"]:raise ValueError("Reference changed during build")
        publish_new_directory(stage,out)
    return report

def verify_chart_tables(deck,entries, *, shared_x_title=None):
    """Verify the data cache AND the referenced cells in each embedded workbook."""
    from io import BytesIO
    from openpyxl import load_workbook
    from openpyxl.utils.cell import range_boundaries
    from pptx import Presentation

    prs=Presentation(deck)
    if len(prs.slides)!=1:raise ValueError("Expected one multi-panel slide")
    shapes=[sh for sh in prs.slides[0].shapes if sh.has_chart]
    if [s.name for s in shapes]!=[p["id"] for p,_,_ in entries]:
        raise ValueError("Native chart panel order or identities changed")
    books=[sh.chart.part.chart_workbook.xlsx_part for sh in shapes]
    results={}
    for shape,(p,header,data) in zip(shapes,entries,strict=True):
        independent = "xy_tables" in p
        rows = data  # shared table unless selected per series below
        chart=shape.chart
        _verify_log_axes(chart,p)
        _xy_marker_roles(chart,p)
        if _numeric_xy(p):
            plot=chart.plots[0]._element;ids=plot.xpath("./c:axId/@val");axes=plot.getparent().xpath("./c:valAx")
            matched=[[a for a in axes if a.xpath("./c:axId/@val")==[i]] for i in ids]
            if len(matched)!=2 or len(set(ids))!=2 or any(len(m)!=1 for m in matched):raise ValueError("Ambiguous numeric chart axis IDs")
            xa,ya=[v[0] for v in matched];rev=p.get("reverse_x",False)
            if (xa.xpath("./c:scaling/c:orientation/@val") or ["minMax"])!=["maxMin" if rev else "minMax"] or (rev and (ya.xpath("./c:crosses/@val")!=["max"] or ya.xpath("./c:tickLblPos/@val")!=["nextTo"])):
                raise ValueError("Native numeric X display or its ordinate crossing differs from the reviewed direction")

        x_title=header[0] if p.get("workbook_layout")=="source_columns" else shared_x_title
        if (x_title is not None or independent) and books.count(chart.part.chart_workbook.xlsx_part)!=1:
            raise ValueError("Each chart needs its own independent source workbook")
        if [s.name for s in chart.series]!=header[1:]:raise ValueError("Series bindings changed")
        if "data_windows" in p:
            from shared_axis_xy import verify_windowed
            if books.count(chart.part.chart_workbook.xlsx_part)!=1:raise ValueError("Windowed chart must own its workbook")
            if chart.has_legend!=(p.get("legend")!="hide") or chart._chartSpace.xpath(".//c:legendEntry/c:delete[@val='1']"):raise ValueError("Native legend differs from logical windowed spectra")
            results[p["id"]]=verify_windowed(chart,header,rows,_window_slots(p,rows),p["data_windows"],_preserve_distinctions)
            continue

        with BytesIO(chart.part.chart_workbook.xlsx_part.blob) as f:
            book=load_workbook(f,read_only=False,data_only=False)
            if x_title is not None and (book.sheetnames != ["Sheet1"] or
                    book.active.max_row != len(rows)+1 or book.active.max_column != len(header) or
                    book.active["A1"].value != x_title):
                raise ValueError("Shared-X workbook header or table shape differs from its source binding")
            if p["kind"]=="category_line":
                from pptx.enum.chart import XL_CHART_TYPE,XL_MARKER_STYLE
                if (book.sheetnames!=["Sheet1"] or book.active["A1"].value!=header[0] or
                        book.active.max_row!=len(rows)+1 or book.active.max_column!=len(header) or
                        chart.chart_type!=XL_CHART_TYPE.LINE_MARKERS or
                        chart._chartSpace.xpath(".//c:dispBlanksAs/@val")!=["gap"] or
                        (p.get("legend")=="hide" and chart.has_legend)):
                    raise ValueError("Category header, native chart type or missing-value display policy changed")
                if "markers" in p and [s.marker.style for s in chart.series]!=[XL_MARKER_STYLE[k.upper()] for k in p["markers"]]:
                    raise ValueError("Native category markers differ from reviewed series identities")
            seen = [[{}, {}], [{}, {}]]  # X / response; independently workbook / cache
            for n,series in enumerate(chart.series,1):
                if independent:
                    rows = data[n-1]
                    if x_title is not None:
                        raise ValueError("An independent XY series cannot share a source X column")
                ct="{http://schemas.openxmlformats.org/drawingml/2006/chart}"
                label_formula=series._element.findtext(ct+"tx/"+ct+"strRef/"+ct+"f")
                if p["kind"]=="category_line":
                    from openpyxl.utils.cell import get_column_letter
                    category_yc=get_column_letter(n+1)
                    if label_formula!=f"Sheet1!${category_yc}$1":
                        raise ValueError("Category series label is not bound to its own column")
                if independent:
                    from openpyxl.utils.cell import get_column_letter
                    xc, yc = get_column_letter(2*n-1), get_column_letter(2*n)
                    if (label_formula != f"Sheet1!${yc}$1" or book.sheetnames != ["Sheet1"]
                            or book.active[f"{xc}1"].value != header[0]):
                        raise ValueError("Independent series must bind its own named X/Y workbook columns")
                if x_title is not None:
                    from openpyxl.utils.cell import get_column_letter
                    y_col = get_column_letter(n+1)
                    if label_formula != f"Sheet1!${y_col}$1":
                        raise ValueError("Shared-X series name is not bound to its own column")
                label_sheet,label_cell=label_formula.split("!",1)
                if book[label_sheet.strip("'")][label_cell.replace("$","")].value != header[n]:
                    raise ValueError("Native workbook series label differs from chart cache")
                categorical=p["kind"] in ("column","category_line")
                keys=("cat","val") if categorical else ("xVal","yVal")
                for role,col in zip(keys,(0,n),strict=True):
                    ref=series._element.xpath("./c:"+role+"/*")[0]
                    formula=ref.findtext(ct+"f")
                    if p["kind"]=="category_line":
                        wanted_column="A" if role=="cat" else category_yc
                        if formula!=f"Sheet1!${wanted_column}$2:${wanted_column}${len(rows)+1}":
                            raise ValueError("Category series is not bound to its own source column")
                    if independent:
                        target = xc if role=="xVal" else yc
                        if formula != (f"Sheet1!${target}$2" if len(rows)==1 else f"Sheet1!${target}$2:${target}${1+len(rows)}"):
                            raise ValueError("Independent series must bind its own XY workbook ranges")
                    if x_title is not None:
                        target = "A" if role=="xVal" else y_col
                        if formula != f"Sheet1!${target}$2:${target}${len(rows)+1}":
                            raise ValueError("Expected one shared X range and a separate Y column for each series")
                    sheet,cell_range=formula.split("!",1)
                    col1,row1,col2,row2=range_boundaries(cell_range)
                    if col1!=col2 or row2-row1+1!=len(rows):raise ValueError("Workbook range changed")
                    actual=[v[0] for v in book[sheet.strip("'")].iter_rows(min_col=col1,max_col=col1,
                                      min_row=row1,max_row=row2,values_only=True)]
                    if independent:
                        count_node=ref.find("./"+ct+"numCache/"+ct+"ptCount")
                        if ref.tag!=ct+"numRef" or count_node is None or count_node.get("val")!=str(len(rows)):
                            raise ValueError("Independent XY cache count differs from its source")
                    pts=ref.findall("./*/"+ct+"pt")
                    expected_indices=[i for i,row in enumerate(rows) if not (p["kind"]=="category_line" and role=="val" and row[col] is None)]
                    if [int(v.get("idx")) for v in pts]!=expected_indices:
                        raise ValueError("Chart cache indices changed")
                    if p["kind"]=="category_line":
                        count_node=ref.find("./*/"+ct+"ptCount")
                        if count_node is None or count_node.get("val")!=str(len(rows)):
                            raise ValueError("Category cache length differs from original stages")
                    by_idx={int(v.get("idx")):v for v in pts}
                    for i,(data_row,cell) in enumerate(zip(rows,actual,strict=True)):
                        wanted=data_row[1 if independent and col else col];pt=by_idx.get(i)
                        if p["kind"]=="category_line" and role=="val" and wanted is None:
                            if cell is not None or pt is not None:raise ValueError("Missing observation was replaced")
                            continue
                        if role=="cat" and isinstance(wanted,str):
                            if cell!=wanted or pt.findtext(ct+"v")!=wanted or ref.tag!=ct+"strRef":
                                raise ValueError("Native text category differs in workbook or chart cache")
                            continue
                        if type(cell) not in (float, int):
                            raise ValueError("Expected a numeric native workbook cell for a measured value")
                        for source, v, record in zip(("workbook","cache"), (cell,pt.findtext(ct+"v")),
                                                     seen[int(col != 0)], strict=True):
                            value = float(v)
                            if not math.isclose(value, wanted, rel_tol=2e-14, abs_tol=0):
                                raise ValueError(f"Native workbook/cache differs from supplied data ({source})")
                            _preserve_distinctions(record, value, wanted, f"Native {source}, {header[col]!r}")
            book.close()
        counts = {"series_rows": list(map(len, data))} if independent else {"rows":len(rows)}
        results[p["id"]]={**counts,"series":len(header)-1,"cache_and_workbook_rows_match":True}
        if p.get("workbook_layout")=="source_columns":
            results[p["id"]].update(x_header=x_title,x_range=f"Sheet1!$A$2:$A${len(rows)+1}",workbook_layout="source_columns")
    return results
