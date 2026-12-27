# SPDX-License-Identifier: MIT
"""Scoped edits of the common encoding in a previously issued native chart bundle.

The issued report binds the exact saved deck and deliberate common legend. Real
chart/workbook/legend identities corroborate it; names alone are not an edit group.
"""
import json
import re
from io import BytesIO
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile

DASH = {"solid":"solid","dash":"dash","dot":"sysDot","dash_dot":"dashDot"}
ZH = {"实线":"solid","虚线":"dash","点线":"dot","点划线":"dash_dot"}
BOUNDARY = "Explicit saved chart-group edit only; preserved XLSX/data and chart types; no live Office synchronization, rebuild, or Origin host."


def requested(text):
    if re.search(r"origin(?:pro)?|\.opju?\b",re.sub(r'[“"][^”"\n]+[”"]',"",text),re.I):return None
    if not re.search(r"(?:共享|共用)图例",text) or not re.search(r"系列|曲线",text):return None
    # "保留共享图例，不要求随系列改色" waives future synchronization;
    # the word 改色 in that opt-out is not a current saved-group edit.
    # Keep any actual operation outside the complete bounded clause.
    cue_text=re.sub(r"(?:^|(?<=[。；;，,]))\s*(?:不要求|不需要|不必|无需)(?:图例)?(?:自动)?跟?随(?:系列|曲线)(?:改名[或和、])?改色\s*(?=[。；;，,]|$)","",text)
    if not re.search(r"改为|改成|设为|设置为|换为|改色",cue_text):return None
    issue={"issue":"指定整个共享系列、精确名称及一种修改（#RRGGBB 或线型）；不会只改一个面板、猜选系列或执行额外操作。"}
    # Only discard a copy-recipient marker, never an arbitrary leading instruction.
    q=re.sub(r'^\s*给(?:合作者|同事|审稿人|编辑)的另存版[：:]\s*','',text.strip())
    lead=re.match(r'^第[二三四五六七八九十0-9]+轮只[改换](颜色|线型)[：:]\s*',q)
    if lead:q=q[lead.end():]
    target=r'[“"]([^”"\n]{1,128})[”"]'
    value=r'(#[\da-fA-F]{6}|实线|虚线|点线|点划线)'
    scope=r'(?:请)?(?:把|将)?(?:所有|全部)面板'
    op=r'(?:改为|改成|设为|设置为)'
    pattern=scope+r'(?:和|及)(?:共享|共用)图例中(?:的)?系列'+target+r'(?:的)?(颜色|线型)'+op+value
    split=scope+r'(?:里|中)(?:的)?'+target+r'的(曲线|线型|颜色)'+op+value+r'[，,](?:共享|共用)图例(?:里|中)的对应(?:线段|标记)也(?:一起改|同步修改)'
    # Preservation clauses enumerate only untouched data/layout or another
    # named series. A contradiction or unknown trailing edit is not authorized.
    preserve=r'(?:[。；;]\s*(?:别改|不要改)(.+?))?[。.]?\s*'
    m=re.fullmatch(r'(?:'+pattern+r')'+preserve,q) or re.fullmatch(r'(?:'+split+r')'+preserve,q)
    if not m:return issue
    field="颜色" if m[3].startswith("#") else "线型"
    if m[2] not in ("曲线",field) or (lead and lead[1]!=field):return issue
    if m[4]:
        # Consume full tokens first: 和 / 及 / 、 inside a quoted series name
        # belong to that name, not to the surrounding protection list.
        token=re.compile(r'“([^“”"\n]{1,128})”|"([^“”"\n]{1,128})"|坐标轴|数值|数据|排列|布局|单位')
        pos=0
        while True:
            part=token.match(m[4],pos)
            if not part or m[1] in part.groups():return issue
            pos=part.end()
            if pos==len(m[4]):break
            if m[4][pos] not in "、和及":return issue
            pos+=1
    return {"series":m[1],**({"rgb":m[3][1:].upper()} if field=="颜色" else {"line_style":ZH[m[3]]})}


def _one(el,path):
    nodes=el.xpath(path)
    if len(nodes)!=1:raise ValueError("Missing or ambiguous issued chart/legend property: "+path)
    return nodes[0]


def _rgb(el,path):
    n=_one(el,path)
    fill=n.getparent();options={"noFill","solidFill","gradFill","pattFill","blipFill","grpFill"}
    if len(fill)!=1 or [c for c in fill.getparent() if c.tag.rsplit("}",1)[-1] in options]!=[fill]:
        raise ValueError("Conflicting native paints; no chart style was bound")
    if len(n) or set(n.attrib)!={"val"} or not re.fullmatch("[a-fA-F0-9]{6}",n.get("val","")):
        raise ValueError("Expected an untransformed explicit RGB, not a theme, effect or other paint")
    return n


def _dash(el,path):
    n=_one(el,path)
    if n.find("{*}custDash") is not None:raise ValueError("Custom dash arrays need a separate edit")
    ds=n.findall("{*}prstDash");val=ds[0].get("val") if ds else "solid"
    if len(ds)>1 or val not in DASH.values():raise ValueError("Unsupported native dash")
    return next(k for k,v in DASH.items() if v==val)


def _series(series,kind):
    el=series._element
    if el.xpath("c:dPt|c:trendline|c:errBars|c:extLst"):raise ValueError("Nonordinary per-point/derived series styling; need explicit review")
    rgbs=[];dash="solid"
    if kind in ("line","line_symbol"):
        rgbs.append(_rgb(el,"c:spPr/a:ln/a:solidFill/a:srgbClr"));dash=_dash(el,"c:spPr/a:ln")
    if kind in ("scatter","line_symbol"):
        if _one(el,"c:marker/c:symbol").get("val")!="circle":raise ValueError("Expected native circle marker")
        rgbs.extend([_rgb(el,"c:marker/c:spPr/"+p+"a:solidFill/a:srgbClr") for p in ("","a:ln/")])
    if kind=="scatter":_one(el,"c:spPr/a:ln/a:noFill")
    if kind=="line" and _one(el,"c:marker/c:symbol").get("val")!="none":raise ValueError("Unexpected line markers")
    if kind=="column":rgbs.append(_rgb(el,"c:spPr/a:solidFill/a:srgbClr"))
    if len({v.get("val").upper() for v in rgbs})!=1:raise ValueError("Native series paints disagree")
    return (rgbs[0].get("val").upper(),dash),rgbs


def _sample(shapes,ordinal,kind):
    key=shapes[f"legend {ordinal} sample"];el=key._element
    rgbs=[];dash="solid"
    if kind in ("line","line_symbol"):
        _one(el,"p:spPr/a:custGeom/a:pathLst/a:path/a:lnTo")
        rgbs.append(_rgb(el,"p:spPr/a:ln/a:solidFill/a:srgbClr"));dash=_dash(el,"p:spPr/a:ln")
    if kind in ("line_symbol","scatter","column","color_only"):
        marker=shapes[f"legend {ordinal} sample marker"] if kind=="line_symbol" else key
        expect="ellipse" if kind in ("line_symbol","scatter") else "rect"
        if _one(marker._element,"p:spPr/a:prstGeom").get("prst")!=expect:raise ValueError("Wrong shared legend mark geometry")
        rgbs.append(_rgb(marker._element,"p:spPr/a:solidFill/a:srgbClr"))
    if len({n.get("val").upper() for n in rgbs})!=1:raise ValueError("Shared legend paints disagree")
    return (rgbs[0].get("val").upper(),dash),rgbs,key


def _label_key(paragraph):
    """Ordered native glyphs + baseline, not a text-only chemical alias."""
    from native_scripts import A
    chars=[]
    for node in paragraph:
        if node.tag in (A+"pPr",A+"endParaRPr"):continue
        if node.tag!=A+"r" or len(node.findall(A+"t"))!=1:
            raise ValueError("Expected ordinary text runs in the issued shared key")
        props=node.find(A+"rPr")
        baseline=int(props.get("baseline","0")) if props is not None else 0
        chars.extend((c,baseline) for c in node.findtext(A+"t",""))
    return tuple(chars)


def _issued_label_key(name):
    # Use the same scientific text writer as the original figure. This is only
    # an independent expectation for its visible label, never a series lookup.
    from lxml import etree as E
    from native_scripts import A, normalize_runs
    p=E.Element(A+"p")
    E.SubElement(E.SubElement(p,A+"r"),A+"t").text=name
    normalize_runs(p,braced=True)
    return _label_key(p)


def _inspect(data,report,edit,apply=False,allow_same=False):
    from lxml import etree as E
    from pptx import Presentation
    from openpyxl.utils.cell import column_index_from_string
    from openpyxl import load_workbook
    from edit_native import _identity,_metadata,_patch_input
    from native_scripts import A
    from reference_chart_figure import _apply_dash,_key_kind
    with ZipFile(BytesIO(data)) as z:
        if len(z.infolist())>1500 or sum(n.file_size for n in z.infolist())>256*1024**2:raise ValueError("Chart package exceeds inspection budget")
    _patch_input(data,[{"slide":1}])  # also refuse signed input and duplicate ZIP entries
    if (report.get("workflow")!="reference_figure_reconstruction" or report.get("backend")!="native_chart_figure"
            or report.get("delivery_mode")!="Native" or not report.get("shared_legend")
            or report.get("figure_sha256")!=sha256(data).hexdigest()):
        raise ValueError("Need the exact issued native chart PPTX and matching shared-legend reconstruction.json; no ordinary chart-name matching or stale report")
    panels=report["panels"];deck=Presentation(BytesIO(data))
    if len(deck.slides)!=1 or not 2<=len(panels)<=16:raise ValueError("Expected a single issued slide with 2–16 explicitly shared panels")
    slide=deck.slides[0]; shapes={s.name:s for s in slide.shapes};charts=[s for s in slide.shapes if s.has_chart]
    if (len(shapes)!=len(slide.shapes) or len({s.shape_id for s in slide.shapes})!=len(shapes)
            or [sh.name for sh in charts]!=[p["id"] for p in panels] or slide._element.get("show","1") not in ("1","true")
            or any(_identity(s._element).get("hidden","0") not in ("0","false") for s in slide.shapes)):
        raise ValueError("Ambiguous, hidden or inconsistent panel inventory")
    kind=_key_kind(panels);names=panels[0]["series"]
    if (kind!=report.get("shared_legend_encoding") or kind not in ("line","line_symbol","scatter","column","color_only")
            or not 1<=len(names)<=24 or len(set(names))!=len(names) or edit["series"] not in names):
        raise ValueError("No unique declared shared series with this exact name/encoding")
    if "line_style" in edit and kind not in ("line","line_symbol"):
        raise ValueError("A point, column or mixed-kind color-only key cannot represent a shared line-style edit")
    idx=names.index(edit["series"]);keys=[];targets=[];parts={};books=set()
    label_keys=[_issued_label_key(name) for name in names]
    if len(set(label_keys))!=len(names):raise ValueError("Different source series render as the same shared key label")
    for i,key in enumerate(label_keys,1):
        lab=shapes[f"legend {i} label"]
        paragraphs=lab._element.txBody.findall(A+"p")
        if len(paragraphs)!=1 or _label_key(paragraphs[0])!=key:
            raise ValueError("Shared key label differs from actual named series; do not guess")
        keys.append(_sample(shapes,i,kind))
    for sh,p in zip(charts,panels,strict=True):
        k=p["kind"];md=_metadata(_identity(sh._element));chart=sh.chart
        digest = "source_set_sha256" if "source_set_sha256" in p else "table_sha256"
        if (k not in ("line","scatter","line_symbol","column") or md.get("id")!=p["id"] or md.get("role")!="quantitative_chart"
                or not re.fullmatch("[0-9a-f]{64}",str(md.get(digest,""))) or md[digest]!=p.get(digest)
                or p["series"]!=names or [s.name for s in chart.series]!=names or len(chart.plots)!=1 or chart.has_legend):
            raise ValueError("Native chart identity, bound table, group roster or shared legend scope disagrees")
        plot=chart.plots[0]._element
        if E.QName(plot).localname!=("barChart" if k=="column" else "scatterChart"):raise ValueError("Different native chart type")
        if k=="column" and _one(plot,"c:barDir").get("val")!="col":raise ValueError("Expected a column chart")
        cp=str(chart.part.partname).lstrip("/");wb=chart.part.chart_workbook.xlsx_part
        if cp in parts or wb is None or wb.partname in books:raise ValueError("Aliased chart or workbook")
        parts[cp]=chart.part;books.add(wb.partname)
        with ZipFile(BytesIO(wb.blob)) as z:
            if len(z.infolist())>128 or sum(n.file_size for n in z.infolist())>96*1024**2:raise ValueError("Chart workbook exceeds inspection budget")
        book=load_workbook(BytesIO(wb.blob),read_only=True,data_only=False)
        try:
            if len(book.sheetnames)!=1:raise ValueError("Expected issued single-sheet data workbook")
            sheet=book.active;headers={}
            for i,s in enumerate(chart.series):
                # Names on the chart, shared legend AND referenced workbook cells must agree.
                form=_one(s._element,"c:tx/c:strRef/c:f").text
                m=re.fullmatch(r"(?:'([^']+)'|([^'!]+))!\$?([A-Z]{1,3})\$?([1-9][0-9]{0,6})",form or "")
                if not m or (m[1] or m[2])!=sheet.title:raise ValueError("Missing local series-name cell")
                row,col=int(m[4]),column_index_from_string(m[3])
                if row>100100 or col>48 or col in headers.get(row,{}):raise ValueError("Ambiguous or out-of-scope source cells")
                headers.setdefault(row,{})[col]=names[i]
                style,rgbnodes=_series(s,k)
                declared=p.get("line_styles",["solid"]*len(names))
                if (style!=keys[i][0] or len(declared)!=len(names) or declared[i]!=style[1]):
                    raise ValueError("Plot and legend styles already differ; reconcile or split the legend explicitly")
                if i==idx:targets.append((s,rgbnodes))
            # XY workbooks may stack each series below the prior series; category
            # charts often share row 1. Read once, not once per named curve.
            for r,values in enumerate(sheet.iter_rows(max_row=max(headers),max_col=max(max(h) for h in headers.values()),values_only=True),1):
                if any(values[c-1]!=name for c,name in headers.pop(r,{}).items()):
                    raise ValueError("Workbook series name differs from its chart/key")
            if headers:raise ValueError("Series-name range outside the available worksheet")
        finally:book.close()
    before=keys[idx][0];after=(edit.get("rgb",before[0]),edit.get("line_style",before[1]))
    if before==after and not allow_same:raise ValueError("Series already has this appearance; no new figure")
    if any(v[0]==after for i,v in enumerate(keys) if i!=idx):
        raise ValueError("The requested style would make two named series indistinguishable; keep a distinct encoding")
    if apply:
        for s,rgbs in targets:
            if "rgb" in edit:
                for n in rgbs:n.set("val",after[0])
            else:_apply_dash(s.format.line,after[1])
        _,rgbs,key=keys[idx]
        if "rgb" in edit:
            for n in rgbs:n.set("val",after[0])
        else:_apply_dash(key.line,after[1])
    parts[str(slide.part.partname).lstrip("/")]=slide.part
    receipt={"parameters":edit,"panels":[p["id"] for p in panels],"series_index":idx,"kind":kind,
             "before":{"rgb":before[0],"line_style":before[1]},"after":{"rgb":after[0],"line_style":after[1]},
             "target_panels":len(targets),"shared_key_parts":len(keys[idx][1]),"workbooks":len(books)}
    return receipt,parts


def _capture(paths,edit,frozen,apply=False):
    from reference_anchor_move import _unique
    from lxml import etree as E
    if edit.get("issue"):raise ValueError(edit["issue"])
    if (set(edit) not in ({"series","rgb"},{"series","line_style"}) or not isinstance(edit["series"],str)
            or not 1<=len(edit["series"])<=128 or ("rgb" in edit and not re.fullmatch("[0-9A-F]{6}",str(edit["rgb"])))
            or ("line_style" in edit and edit["line_style"] not in DASH)):
        raise ValueError("Specify one exact series and one concrete RGB or dash style")
    ppt=[Path(p) for p in paths if Path(p).suffix.lower()==".pptx"];js=[Path(p) for p in paths if Path(p).suffix.lower()==".json"]
    if len(paths)!=2 or len(ppt)!=1 or len(js)!=1:raise ValueError("Attach one issued chart figure.pptx and its exact matching reconstruction.json only")
    deck,rp=ppt[0],js[0]
    if deck.stat().st_size>96*1024**2 or rp.stat().st_size>4*1024**2:raise ValueError("Encoded chart bundle exceeds edit scope")
    data=deck.read_bytes();raw=rp.read_bytes()
    hashes={deck:sha256(data).hexdigest(),rp:sha256(raw).hexdigest()}
    if hashes!=frozen:raise ValueError("Frozen source mismatch")
    try:
        original=json.loads(raw,object_pairs_hook=_unique);receipt,parts=_inspect(data,original,edit,apply)
    except (KeyError,TypeError,IndexError,AttributeError,BadZipFile,E.XMLSyntaxError) as err:raise ValueError("Incomplete chart/report or unsupported native encoding") from err
    receipt.update(source_sha256=hashes[deck],report_sha256=hashes[rp])
    return receipt,parts,data,original


def bind(paths,edit,frozen):
    return _capture(paths,edit,frozen)[0]


def execute(paths,edit,frozen,destination,expected):
    from cli_runtime import publish_new_directory
    from reference_anchor_move import output_path
    dest=output_path(Path(destination))
    if dest.suffix or dest.exists() or dest.is_symlink():raise ValueError("Supply a new directory for the edited deck and matching report")
    receipt,parts,data,report=_capture(paths,edit,frozen,apply=True)
    if receipt!=expected:raise ValueError("Series edit binding changed")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as td:
        stage=Path(td)/"candidate";stage.mkdir();out=stage/"figure.pptx"
        with ZipFile(BytesIO(data)) as src,ZipFile(out,"w") as z:
            z.comment=src.comment
            for info in src.infolist():
                z.writestr(info,parts[info.filename].blob if info.filename in parts else src.read(info.filename))
        new=out.read_bytes()
        with ZipFile(BytesIO(data)) as src, ZipFile(BytesIO(new)) as z:
            if src.namelist()!=z.namelist() or {n for n in src.namelist() if src.read(n)!=z.read(n)}!=set(parts):
                raise ValueError("Unexpected modified package part or missing intended chart/key change")
        # Rebind the just-written OPC bytes using the updated immutable issuance receipt.
        if "line_style" in edit:
            for p in report["panels"]:
                ds=list(p.get("line_styles",["solid"]*len(p["series"])));ds[receipt["series_index"]]=edit["line_style"];p["line_styles"]=ds
        report.update(figure_sha256=sha256(new).hexdigest(),shared_series_edit=receipt,visual_validation="not_run",
                      powerpoint_validation="not_run",powerpoint_review=None,delivery_status="draft_pending_visual_review",
                      review_required=["Review the intentional shared-series style change at output size; the original reference appearance is not a target for this one edit"])
        if _inspect(new,report,edit,allow_same=True)[0]["before"]!=receipt["after"]:raise ValueError("Saved series/key verification failed")
        (stage/"reconstruction.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        if any(sha256(Path(k).read_bytes()).hexdigest()!=v for k,v in frozen.items()):raise ValueError("Source changed before publication")
        publish_new_directory(stage,dest)
    return {"workflow":"shared_chart_series_edit","shared_series_edit":receipt,"delivery_mode":"Native",
            "review_required":True,"visual_validation":"not_run","boundary":BOUNDARY}
