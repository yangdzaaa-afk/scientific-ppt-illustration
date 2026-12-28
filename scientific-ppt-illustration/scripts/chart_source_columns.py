# SPDX-License-Identifier: MIT
"""Bind the original worksheet layout inside each separate reviewed native XY chart."""
import csv
import re


def validate(panel):
    if "workbook_layout" not in panel:return
    layout=panel["workbook_layout"];colors=panel.get("colors")
    if (layout not in ("source_columns", "series_blocks")
            or panel.get("kind") not in ("line", "line_symbol", "scatter")
            or not isinstance(colors,list) or len(colors)<(1 if layout=="source_columns" else 2)):
        raise ValueError("Use source_columns for a reviewed numeric XY table, or series_blocks for multiple series")
    if len(colors)==1:
        # A truncated palette is not a reason to discard neighbouring Y columns.
        # Check the first CSV record here; the normal builder still verifies the
        # full source digest, numeric rows, series identity and reopened workbook.
        table=panel.get("table");raw=table.get("csv") if isinstance(table,dict) else None
        if not isinstance(raw,str) or len(raw)>2_000_000 or "xy_tables" in panel or "data_windows" in panel:
            raise ValueError("Single-series source_columns needs one ordinary reviewed X/Y table")
        first=re.match(r"[^\r\n]*",raw).group().lstrip("\ufeff")
        try:header=next(csv.reader([first],strict=True),[])
        except csv.Error as error:raise ValueError("Invalid single-series CSV header") from error
        if len(header)!=2 or header[0]==header[1] or not all(h.strip() for h in header):
            raise ValueError("Single-series source_columns needs one named X and one distinct Y column")


def bind(spec, request):
    cfg=spec["chart_figure"]
    if not isinstance(cfg,dict) or not isinstance(cfg.get("panels"),list):return spec
    panels=cfg["panels"]
    for p in panels:
        if isinstance(p,dict):validate(p)
    # A label/caption can quote the instruction verbatim. It never grants permission.
    request=re.sub(r'“[^”\n]*”|「[^」\n]*」|"[^"\n]*"', ' ', request)
    clauses=[s.strip() for s in re.split(r"[。.!?！？；;\n]",request) if s.strip()]
    relevant=[s for s in clauses if re.search(r"(?:[xX]\s*(?:数据)?列|列\s*[xX])",s)
              and re.search(r"共用|共享|独立|单独|各用",s)]
    if not relevant:return spec
    if not any("工作表" in s or "工作簿" in s for s in relevant) and not any(
            isinstance(p,dict) and "workbook_layout" in p for p in panels):return spec
    # This is a per-chart table relationship, not an instruction to concatenate tables,
    # transform measurements, or merge distinct axes merely because their numbers match.
    declaration=(r"(?:请)?(?P<each>每(?:个|张)图(?:表)?的)?内嵌工作(?:表|簿)中[，,]?"
                 r"(?:各系列|各条曲线|所有系列)(?:共用|共享)原表的(?:\s*[xX]\s*列|一列\s*[xX])"
                 r"(?:[，,]保留原始列名和列顺序)?")
    if len(relevant)!=1 or not (m:=re.fullmatch(declaration,relevant[0])) or (len(panels)>1 and not m['each']):
        raise ValueError("Specify the shared original X column inside each chart workbook; no cross-chart sharing, separate axes or partial-panel inference")
    if any(not re.fullmatch(r"(?:请)?(?:按|按照)参考图重建可编辑\s*PPTX?",s,re.I)
           for s in clauses if s!=relevant[0]):
        raise ValueError("Give the workbook layout as a standalone chart reconstruction request, without other edits")
    if not panels or any(not isinstance(p,dict) or p.get("workbook_layout","source_columns")!="source_columns"
                         for p in panels):
        raise ValueError("The requested source columns conflict with the reviewed panel workbook layout")
    bound=[dict(p,workbook_layout="source_columns") for p in panels]
    for p in bound:validate(p)
    return dict(spec,chart_figure=dict(cfg,panels=bound))
