# SPDX-License-Identifier: MIT
"""Apply one attested Y-column revision to a previously issued native XY figure."""
import csv
import json
import re
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

BOUNDARY = ("Only one panel's named Y column is revised in a new native figure. X values, other series' data, "
            "styles and saved axis settings are preserved. Automatic Y bounds can move ticks and traces with "
            "unchanged data. No live Origin, Office render, or Word-image synchronization.")
HELP = ("Provide the issued native PPTX, matching reconstruction.json, the original full CSV and a revised "
        "full CSV. Name the exact Y header; if it occurs in several panels, specify the panel ID. Do not revise X or another series.")


def requested(text):
    if "csv" not in text.casefold():return None
    from route_support import unquoted_text
    plain = unquoted_text(text)
    if not (re.search(r'修订\s*CSV|revised CSV', plain, re.I)
            and (re.search(r'面板|\bpanel\b', plain, re.I) or '只更新系列' in plain
                 or 'update only the y data of series' in plain.casefold())
            and re.search(r'系列|\bseries\b', plain, re.I)
            and re.search(r'更新|替换|修正|\b(?:update|replace|correct)\b', plain, re.I)):
        # A quoted instruction is an example, not a grant. If the literal
        # complete template is supplied, return clarification rather than
        # treating the attached source tables as a different scientific job.
        if ("用修订 CSV 只更新面板" in text or "用修订 CSV 只更新系列" in text or "Update only the Y data of series" in text) and "CSV" in text:
            return {"issue":HELP}
        return None
    # Only a complete affirmative command grants a write. Never use quoted content
    # as the instruction, or drop an extra requested/forbidden operation.
    name = r'(?:“([^“”"\r\n]{1,128})”|"([^“”"\r\n]{1,128})")'
    token = r'(?:“([A-Za-z0-9_-]{1,48})”|"([A-Za-z0-9_-]{1,48})")'
    text = text.strip()
    m = re.fullmatch(r'(?:请)?用修订\s*CSV\s*只更新(?:面板'+token+'中)?系列'+name+r'的\s*Y\s*数据[。.]?', text)
    if m:return {**({"panel":m[1] or m[2]} if m[1] or m[2] else {}), "series":m[3] or m[4]}
    m = re.fullmatch(r'Update only the Y data of series '+name+'(?: in panel '+token+r')? from the revised CSV[.]?', text)
    if m:return {"series":m[1] or m[2], **({"panel":m[3] or m[4]} if m[3] or m[4] else {})}
    return {"issue":HELP}


def _sha(blob):return sha256(blob).hexdigest()


def _table(blob):
    from reference_chart_figure import _read_table
    raw = blob.decode("utf-8")
    header, values = _read_table({"csv":raw, "sha256":_sha(blob), "provenance":"provided"})
    if len(values)*(len(header)-1)>100_000:raise ValueError("Source exceeds the issued chart budget")
    # Do not accept a change to an untouched column merely because its distinct
    # source decimal rounded to the same binary float. Excel measurements here
    # are limited to 15 significant decimal digits and the ordinary numeric range.
    reader = csv.reader(StringIO(raw.lstrip("\ufeff"),newline=""),strict=True);next(reader)
    rows = []
    for row in reader:
        numbers = []
        for token in row:
            if len(token)>64 or not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?',token.strip()):
                raise ValueError("Use ordinary finite decimal measurements")
            n = Decimal(token.strip())
            if n and (not -307<=n.adjusted()<=307 or len(''.join(map(str,n.as_tuple().digits)).rstrip('0'))>15):
                raise ValueError("Source value is outside this 15-significant-digit native Excel edit boundary")
            numbers.append(n if n else Decimal(0))
        rows.append(numbers)
    return header, rows


def _rewrite(blob, replacements):
    out = BytesIO()
    with ZipFile(BytesIO(blob)) as old, ZipFile(out,"w") as new:
        if not set(replacements)<=set(old.namelist()):raise ValueError("Missing chart package member")
        new.comment=old.comment
        for i in old.infolist():
            new.writestr(i,replacements[i.filename] if i.filename in replacements else old.read(i))
    return out.getvalue()


def _only(items, msg):
    if len(items)!=1:raise ValueError(msg)
    return items[0]


def _issued(blob, report):
    from pptx import Presentation
    from edit_native import _patch_input
    if (report.get("workflow")!="reference_figure_reconstruction" or report.get("backend")!="native_chart_figure"
            or report.get("delivery_mode")!="Native" or report.get("figure_sha256")!=_sha(blob)):
        raise ValueError("The attached deck is not the matching issued native figure")
    with ZipFile(BytesIO(blob)) as z:
        if len(z.infolist())>1500 or sum(x.file_size for x in z.infolist())>256*1024**2:
            raise ValueError("Native figure exceeds inspection budget")
    _patch_input(blob,[{"slide":1}])
    deck=Presentation(BytesIO(blob))
    if len(deck.slides)!=1:raise ValueError("Expected one issued slide")
    slide=deck.slides[0];panels=report["panels"];shapes=list(slide.shapes)
    charts=[s for s in shapes if s.has_chart];ids=[p["id"] for p in panels]
    if (not 1<=len(charts)<=16 or [s.name for s in charts]!=ids or len(set(ids))!=len(ids)
            or slide._element.get('show','1') not in ('1','true')
            or len({s.shape_id for s in shapes})!=len(shapes)
            or any(s._element.tag.endswith("}grpSp") for s in shapes)):
        raise ValueError("Missing, ambiguous or unsupported issued panel inventory")
    return deck,shapes,charts,ids


def _unique_visible_panel(issued, report, series):
    from edit_native import _identity
    _,_,charts,_=issued
    visible=[];matches=[]
    # Source-file order, matching CSV bytes, or an incomplete sidecar must
    # not silently decide between two visible charts that use the same label.
    for shape,panel in zip(charts,report["panels"],strict=True):
        native=shape.chart.series
        if not 1<=len(native)<=24:raise ValueError("Unsupported chart series inventory")
        names=[s.name for s in native]
        if names!=panel["series"]:
            raise ValueError("Native and reported chart series inventories disagree; supply the matching figure and report")
        hidden=_identity(shape._element).get("hidden","0")
        if hidden in ("1","true"):continue
        if hidden not in ("0","false"):raise ValueError("Unsupported chart visibility")
        visible.append(shape.name+": "+", ".join(names[:3])+(" …" if len(names)>3 else ""))
        matches.extend(shape.name for n in names if n==series)
    if len(matches)!=1:
        if matches:
            raise ValueError("Specify the panel ID for this series / 请指定此系列的面板 ID: "+", ".join(dict.fromkeys(matches)))
        raise ValueError("No visible series has that exact Y header. Visible panels and Y headers / 可见面板和列名: "+(", ".join(visible) or "(none)"))
    return matches[0]


def _inspect(blob, report, edit, table_sha, header, rows, update=None, *, apply=False, issued=None):
    from office_output import xml, serialize
    from openpyxl import load_workbook
    from openpyxl.utils.cell import get_column_letter
    from edit_native import META_NS,META_URI,N,_identity,_metadata
    from native_panel_charts import C,SS,_check_workbook
    from reference_anchor_move import _unique
    ns={**N,"c":C[1:-1]}
    def _one(el,path):return _only(el.findall(path,ns),"Missing or ambiguous "+path)

    deck,shapes,charts,ids=issued or _issued(blob,report)
    slide=deck.slides[0];panels=report["panels"]
    if edit["panel"] not in ids:raise ValueError("Missing, ambiguous or unsupported issued panel inventory")
    i=ids.index(edit["panel"]);sh,p=charts[i],panels[i]
    # An author ID must not also identify an unrelated chart, label or key.
    if [s.shape_id for s in shapes if _metadata(_identity(s._element)).get("id")==edit["panel"]]!=[sh.shape_id]:
        raise ValueError("Duplicate semantic panel ID")
    props=_identity(sh._element);meta=_metadata(props)
    ext=_only([e for e in props.findall("a:extLst/a:ext",N) if e.get("uri")==META_URI],"Ambiguous panel metadata")
    leaf=_only(list(ext),"Ambiguous panel metadata")
    if (leaf.tag!="{"+META_NS+"}metadata" or meta!=json.loads(leaf.text,object_pairs_hook=_unique)
            or meta!={"id":sh.name,"role":"quantitative_chart","table_sha256":table_sha}
            or props.get("hidden","0") not in ("0","false") or p["table_sha256"]!=table_sha
            or p.get("workbook_layout")!="source_columns" or p["kind"] not in ("line","line_symbol","scatter")
            or p["series"]!=header[1:] or p["rows"]!=len(rows) or edit["series"] not in header[1:]):
        raise ValueError("Panel metadata, original source digest, XY layout or series/rows disagree")
    readback=report["native_workbook_readback"][sh.name]
    if readback!={"rows":len(rows),"series":len(header)-1,"cache_and_workbook_rows_match":True,
                  "x_header":header[0],"x_range":f"Sheet1!$A$2:$A${len(rows)+1}","workbook_layout":"source_columns"}:
        raise ValueError("Original workbook receipt and selected source columns disagree")
    if sh._element.xpath("p:nvGraphicFramePr/p:cNvGraphicFramePr/a:graphicFrameLocks[@noSelect='1' or @noSelect='true']"):
        raise ValueError("Selected chart frame is locked")
    chart=sh.chart;cp=chart.part;wb=cp.chart_workbook.xlsx_part
    if wb is None or len(chart.plots)!=1 or chart.plots[0]._element.tag!=C+"scatterChart":
        raise ValueError("Expected a single native XY plot and embedded workbook")
    # Include all destination parts, not merely charts in the panel roster.
    # Two graphic frames can reference the SAME slide relationship.
    frame_refs=slide._element.xpath(".//c:chart/@r:id")
    rid=_one(sh._element,"a:graphic/a:graphicData/c:chart").get("{"+N["r"]+"}id")
    if (frame_refs.count(rid)!=1 or len(frame_refs)!=len(charts) or
            any(sum(not rel.is_external and rel.target_part is part for rel in deck.part.package.iter_rels())!=1
                for part in (cp,wb))):
        raise ValueError("Chart/workbook is not independently owned by the selected frame")
    from native_chart_evidence import ChartEvidence
    slide_part=str(slide.part.partname).lstrip("/")
    with ZipFile(BytesIO(blob)) as z:
        evidence=ChartEvidence(z.read,set(z.namelist()),lambda k:z.getinfo(k).file_size).frame(sh._element,slide_part)
    if not evidence or evidence.get("state")!="internal_workbook" or len(wb.rels):
        raise ValueError("Only a verified internal editable XLSX is supported")
    chart_part=evidence["chart_part"];book_part=evidence["workbook_part"]
    plot=chart.plots[0]._element
    if (len(chart.series)!=len(header)-1 or [s.name for s in chart.series]!=header[1:]
            or len(cp._element.xpath(".//c:f"))!=3*len(chart.series)
            or cp._element.xpath(".//c:errBars|.//c:trendline|.//c:extLst|.//c:dLbls")):
        raise ValueError("Expected ordinary XY series without derived or separately linked data")
    formulas=[f.text for f in cp._element.iter(C+"f")]
    _check_workbook(wb.blob,formulas)
    book=load_workbook(BytesIO(wb.blob),read_only=True,data_only=False)
    try:
        if (book.sheetnames!=["Sheet1"] or book.active.max_row!=len(rows)+1 or book.active.max_column!=len(header)
                or list(next(book.active.values))!=header):
            raise ValueError("Embedded source header or worksheet dimensions disagree")
    finally:book.close()
    with ZipFile(BytesIO(wb.blob)) as z:
        sheet_path=_only([n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet[0-9]+\.xml',n)],"Ambiguous source worksheet")
        sheet=xml(z.read(sheet_path))
        w=xml(z.read("xl/workbook.xml"))
        if any(sheet.find(SS+tag) is not None for tag in ("sheetProtection","protectedRanges")) or any(
                w.find(SS+tag) is not None for tag in ("workbookProtection","fileSharing")):
            raise ValueError("Embedded workbook or worksheet is protected; no source refresh")
    cells={}
    for cell in sheet.iter(SS+"c"):
        a=cell.get("r")
        if a in cells:raise ValueError("Duplicate worksheet cell")
        cells[a]=cell
    j=header.index(edit["series"]);changes=update[0] if update else {}
    for k,s in enumerate(chart.series,1):
        col=get_column_letter(k+1);se=s._element
        for role,kind in (("tx","strRef"),("xVal","numRef"),("yVal","numRef")):
            part=_only(se.findall(C+role),"Ambiguous or missing series "+role)
            if [child.tag for child in part]!=[C+kind]:
                raise ValueError("Expected a unique cell-backed series "+role)
        if (_one(se,"c:idx").get("val")!=str(k-1) or _one(se,"c:order").get("val")!=str(k-1)
                or _one(se,"c:tx/c:strRef/c:f").text!=f"Sheet1!${col}$1"
                or _one(se,"c:tx/c:strRef/c:strCache/c:ptCount").get("val")!="1"
                or _one(se,"c:tx/c:strRef/c:strCache/c:pt").get("idx")!="0"
                or _one(se,"c:tx/c:strRef/c:strCache/c:pt/c:v").text!=header[k]):
            raise ValueError("Chart series order or actual header reference disagrees")
        for role,index,letter in (("xVal",0,"A"),("yVal",k,col)):
            ref=_one(se,"c:"+role+"/c:numRef")
            if (_one(ref,"c:f").text!=f"Sheet1!${letter}$2:${letter}${len(rows)+1}"
                    or _one(ref,"c:numCache/c:ptCount").get("val")!=str(len(rows))):
                raise ValueError("Series does not point to its distinct source column or shared X")
            pts=ref.findall("c:numCache/c:pt",ns)
            if len(pts)!=len(rows):raise ValueError("Incomplete numeric cache")
            for r,(row,pt) in enumerate(zip(rows,pts,strict=True)):
                cell=cells.get(f"{letter}{r+2}");v=_one(pt,"c:v")
                value=None if cell is None else _only(cell.findall(SS+"v"),"Invalid workbook value")
                if (pt.get("idx")!=str(r) or value is None or cell.get("t","n")!="n"
                        or Decimal(v.text)!=row[index] or Decimal(value.text)!=row[index]):
                    raise ValueError("Source CSV, native cache and workbook must agree exactly before editing")
                if apply and index==j and r in changes:
                    value.text=v.text=str(changes[r])
    receipt={"panel_id":sh.name,"slide_id":slide.slide_id,"shape_id":sh.shape_id,"series":edit["series"],
             "series_column":get_column_letter(j+1),"chart_part":chart_part,"workbook_part":book_part,
             "native_series_idx":j-1,"rows":len(rows),"x_header":header[0]}
    if not update:return receipt,None
    axis_ids=plot.xpath("c:axId/@val")
    if len(axis_ids)!=2 or len(set(axis_ids))!=2:raise ValueError("Ambiguous XY axes")
    y_axis=_only([ax for ax in plot.getparent().xpath("c:valAx") if ax.xpath("c:axId/@val")==axis_ids[1:]],"Missing Y axis")
    scale=_one(y_axis,"c:scaling")
    receipt["saved_y_bounds"] = {}
    for cut,conflicts in (("min",lambda n,b:n<b),("max",lambda n,b:n>b)):
        limits=[n.get("val") for n in scale.findall("c:"+cut,ns)]
        bound = _only(limits,"Ambiguous Y range") if limits else None
        receipt["saved_y_bounds"][cut] = bound  # absent = host-selected, not an observed rendered limit
        if limits and any(conflicts(n,Decimal(bound)) for n in changes.values()):
            raise ValueError("Revised value outside the saved Y axis; review axis range separately")
    if scale.findall("c:logBase",ns) and min(changes.values())<=0:raise ValueError("Nonpositive value on saved log axis")
    if not apply:return receipt,None
    meta["table_sha256"]=update[1];leaf.text=json.dumps(meta,sort_keys=True,ensure_ascii=False)
    embedded=_rewrite(wb.blob,{sheet_path:serialize(sheet)})
    return receipt,{chart_part:cp.blob,book_part:embedded,slide_part:slide.part.blob}


def _capture(paths, edit, frozen, *, apply=False):
    from lxml import etree
    from reference_anchor_move import _unique
    if edit.get("issue"):raise ValueError(edit["issue"])
    if set(edit) not in ({"panel","series"},{"series"}):raise ValueError(HELP)
    paths=list(map(Path,paths))
    if sorted(p.suffix.lower() for p in paths)!=[".csv",".csv",".json",".pptx"] or len(set(paths))!=4:
        raise ValueError(HELP)
    blobs={}
    for p in paths:
        limit={".pptx":96*1024**2,".json":4*1024**2,".csv":2_000_000}[p.suffix.lower()]
        if p.stat().st_size>limit:raise ValueError("Source exceeds edit budget")
        b=p.read_bytes()
        if _sha(b)!=frozen.get(p):raise ValueError("Frozen source changed")
        blobs[p]=b
    ppt,side=(next(p for p in paths if p.suffix.lower()==ext) for ext in (".pptx",".json"))
    try:
        rep=json.loads(blobs[side].decode('utf-8-sig'),object_pairs_hook=_unique)
        issued=None
        if "panel" not in edit:
            issued=_issued(blobs[ppt],rep)
            edit={**edit,"panel":_unique_visible_panel(issued,rep,edit["series"])}
        panel=_only([p for p in rep["panels"] if p["id"]==edit["panel"]],"Select exactly one issued panel ID")
        if "source_set_sha256" in panel:
            raise ValueError("Independent XY tables do not have a single shared-X CSV to refresh")
        files=[p for p in paths if p.suffix.lower()==".csv"]
        old=_only([p for p in files if frozen[p]==panel["table_sha256"]],"Exactly one original CSV must match the selected panel digest")
        new=next(p for p in files if p!=old)
        names,rows=_table(blobs[old]);names2,rows2=_table(blobs[new])
        if names!=names2 or len(rows)!=len(rows2) or edit["series"] not in names[1:]:
            raise ValueError("Column identities, row count or selected series differ")
        j=names.index(edit["series"]);changes={}
        for r,(before,after) in enumerate(zip(rows,rows2,strict=True)):
            if before[:j]+before[j+1:]!=after[:j]+after[j+1:]:raise ValueError("Outside the selected Y column; X and other series cannot change")
            if before[j]!=after[j]:changes[r]=after[j]
        if not changes:raise ValueError("No revised Y measurements")
        receipt,parts=_inspect(blobs[ppt],rep,edit,frozen[old],names,rows,(changes,frozen[new]),apply=apply,issued=issued)
        receipt.update(before_table_sha256=frozen[old],after_table_sha256=frozen[new],original_figure_sha256=frozen[ppt],
                       original_report_sha256=frozen[side],changed_points=len(changes),
                       changed_worksheet_rows_sample=[r+2 for r in list(changes)[:16]],worksheet_row_sample_truncated=len(changes)>16)
        if not apply:return receipt
        data=_rewrite(blobs[ppt],parts);rep.update(figure_sha256=_sha(data),chart_source_refresh=receipt,visual_validation="not_run",
            powerpoint_validation="not_run",powerpoint_review=None,delivery_status="draft_pending_visual_review",
            review_required=["Compare the rendered ticks and all curves at print size, including series whose data did not change. "
                             "Review any affected claims before re-registering linked Word images; they were not updated."])
        panel.update(table_sha256=frozen[new],provenance="provided")
        _inspect(data,rep,edit,frozen[new],names,rows2)  # independently parse the candidate; no cache-only success
        return receipt,rep,data
    except (KeyError, TypeError, IndexError, AttributeError, StopIteration, RecursionError, InvalidOperation, BadZipFile, csv.Error, etree.LxmlError) as e:
        raise ValueError("Incomplete or unsupported issued chart, source or workbook") from e


def bind(paths,edit,frozen):
    return _capture(paths,edit,frozen)


def execute(paths,edit,frozen,destination,expected):
    from cli_runtime import publish_new_directory
    from reference_anchor_move import output_path
    dest=output_path(Path(destination))
    if dest.suffix or dest.exists() or dest.is_symlink():raise ValueError("Supply a new output directory")
    receipt,report,data=_capture(paths,edit,frozen,apply=True)
    if receipt!=expected:raise ValueError("Source refresh binding changed")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        stage=Path(tmp)/"candidate";stage.mkdir()
        (stage/"figure.pptx").write_bytes(data)
        (stage/"reconstruction.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        if any(_sha(p.read_bytes())!=v for p,v in frozen.items()):raise ValueError("Source changed before publication")
        publish_new_directory(stage,dest)
    return {"workflow":"chart_source_refresh","chart_source_refresh":receipt,"delivery_mode":"Native",
            "review_required":True,"visual_validation":"not_run","boundary":BOUNDARY}
