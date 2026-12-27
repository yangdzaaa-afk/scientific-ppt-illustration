# SPDX-License-Identifier: MIT
"""Native XY chart data for an explicitly shared source axis, not coincident traces."""
from io import BytesIO

from pptx.chart.data import XyChartData
from xlsxwriter import Workbook
from xlsxwriter.utility import xl_range_abs, xl_rowcol_to_cell


class SharedAxisXY(XyChartData):
    """One visible X column, independent labelled Y columns, normal numeric XY caches."""

    def __init__(self, x_title):
        super().__init__()
        self.x_title = x_title

    def series_name_ref(self, series):
        return "Sheet1!" + xl_rowcol_to_cell(0, series.index + 1, True, True)

    def x_values_ref(self, series):
        return "Sheet1!" + xl_range_abs(1, 0, len(series), 0)

    def y_values_ref(self, series):
        col = series.index + 1
        return "Sheet1!" + xl_range_abs(1, col, len(series), col)

    @property
    def xlsx_blob(self):
        x = self[0].x_values
        out = BytesIO()
        with Workbook(out, {"in_memory": True}) as wb:
            sheet = wb.add_worksheet("Sheet1")
            sheet.write_string(0, 0, self.x_title)
            sheet.write_column(1, 0, x)
            for n, series in enumerate(self, 1):
                if series.x_values != x:
                    raise ValueError("Independent XY traces cannot share a workbook axis")
                sheet.write_string(0, n, series.name)
                sheet.write_column(1, n, series.y_values)
        return out.getvalue()


class IndependentAxisXY(XyChartData):
    """Adjacent X/Y columns per trace; unequal counts never create blank observations."""

    def __init__(self, x_title):
        super().__init__()
        self.x_title = x_title

    def series_name_ref(self, series):
        return "Sheet1!" + xl_rowcol_to_cell(0, 2 * series.index + 1, True, True)

    def x_values_ref(self, series):
        col = 2 * series.index
        return "Sheet1!" + xl_range_abs(1, col, len(series), col)

    def y_values_ref(self, series):
        col = 2 * series.index + 1
        return "Sheet1!" + xl_range_abs(1, col, len(series), col)

    @property
    def xlsx_blob(self):
        out = BytesIO()
        with Workbook(out, {"in_memory": True}) as wb:
            sheet = wb.add_worksheet("Sheet1")
            for i, series in enumerate(self):
                col = 2 * i
                sheet.write_string(0, col, self.x_title)
                sheet.write_string(0, col + 1, series.name)
                sheet.write_column(1, col, series.x_values)
                sheet.write_column(1, col + 1, series.y_values)
        return out.getvalue()


def longest_cache_first(chart,rowsets):
    """Some readers allocate per-series caches up to the first length encountered.
    Retain semantic idx/order, labels, formula bindings and workbook order; only
    physical XML order changes. A later, longer independent window must not erase an earlier trace.
    """
    plot=chart.plots[0]._element;nodes=plot.xpath("./c:ser")
    if len(nodes)!=len(rowsets):raise ValueError("Expected one saved chart series per rowset")
    first=plot.index(nodes[0])
    for n in nodes:plot.remove(n)
    for i in sorted(range(len(nodes)),key=lambda i:-len(rowsets[i])):
        plot.insert(first,nodes[i]);first+=1


class WindowedAxisXY(SharedAxisXY):
    """One native owner per real spectrum; blank X/Y slots disconnect it. Both views of the data remain editable."""
    explicit_empty_slots=True
    def __init__(self,headers,rows,slots,basis):
        super().__init__(headers[0]);self.headers=headers;self.source_rows=rows;self.slots=slots;self.basis=basis

    @property
    def xlsx_blob(self):
        out=BytesIO()
        with Workbook(out,{"in_memory":True}) as wb:
            src=wb.add_worksheet("Source");plot=wb.add_worksheet("Sheet1")
            for c,h in enumerate(self.headers):src.write_string(0,c,h);plot.write_string(0,c,h)
            n=len(self.headers);plot.write_string(0,n,"Window ID");plot.write_string(0,n+1,"Source data row");plot.write_string(0,n+2,"Window basis")
            for i,row in enumerate(self.source_rows,1):
                for c,v in enumerate(row):src.write_number(i,c,v)
            for i,slot in enumerate(self.slots,1):
                if slot is None:continue
                pos,window=slot
                plot.write_string(i,n,window);plot.write_number(i,n+1,pos+1);plot.write_string(i,n+2,self.basis)
                for c,v in enumerate(self.source_rows[pos]):
                    plot.write_formula(i,c,"=Source!"+xl_rowcol_to_cell(pos+1,c,True,True),None,v)
        return out.getvalue()


def verify_windowed(chart,header,rows,slots,config,preserve):
    """Read back source rows, displayed formula targets and caches, including genuinely empty separator slots."""
    import math
    from openpyxl import load_workbook
    def fail():raise ValueError("Broken window/source mapping, blank separator, native series or workbook evidence")
    if chart._chartSpace.xpath(".//c:dispBlanksAs/@val")!=["gap"]:fail()
    blob=chart.part.chart_workbook.xlsx_part.blob
    a=load_workbook(BytesIO(blob),read_only=False,data_only=False);b=load_workbook(BytesIO(blob),read_only=False,data_only=True)
    try:
        if a.sheetnames!=["Source","Sheet1"] or a.active.title!="Source":fail()
        source=a["Source"];plot=a["Sheet1"];cached=b["Sheet1"];n=len(header)
        if (source.max_row!=len(rows)+1 or source.max_column!=n or list(next(source.values))!=header
            or plot.max_row!=len(slots)+1 or plot.max_column!=n+3 or list(next(plot.values))!=[*header,"Window ID","Source data row","Window basis"]):fail()
        if [v.name for v in chart.series]!=header[1:]:fail()
        seen=[{},{}]
        for i,row in enumerate(rows,2):
            for c,x in enumerate(row,1):
                actual=source.cell(i,c).value
                if type(actual) not in (int,float) or not math.isclose(actual,x,rel_tol=2e-14,abs_tol=0):fail()
                preserve(seen[int(c!=1)],actual,x,"Windowed source workbook")
        formula_seen=[{},{}]
        for i,slot in enumerate(slots,2):
            if slot is None:
                if any(plot.cell(i,c).value is not None for c in range(1,n+4)):fail()
                continue
            pos,label=slot
            if plot.cell(i,n+1).value!=label or plot.cell(i,n+2).value!=pos+1 or plot.cell(i,n+3).value!=config["basis"]:fail()
            for c,x in enumerate(rows[pos]):
                if plot.cell(i,c+1).value!="=Source!"+xl_rowcol_to_cell(pos+1,c,True,True):fail()
                val=cached.cell(i,c+1).value
                if type(val) not in (float,int) or not math.isclose(val,x,rel_tol=2e-14,abs_tol=0):fail()
                preserve(formula_seen[int(c!=0)],val,x,"Windowed plotted workbook")
        idx=[i for i,v in enumerate(slots) if v is not None]
        seen=[{},{}]
        ct="{http://schemas.openxmlformats.org/drawingml/2006/chart}"
        for j,ser in enumerate(chart.series,1):
            for col,role in [(0,"xVal"),(j,"yVal")]:
                ref=ser._element.xpath("c:"+role+"/c:numRef")
                if len(ref)!=1 or ref[0].findtext(ct+"f")!="Sheet1!"+xl_range_abs(1,col,len(slots),col):fail()
                cache=ref[0].findall(ct+"numCache")
                if len(cache)!=1 or [t.get("val") for t in cache[0].findall(ct+"ptCount")]!=[str(len(slots))]:fail()
                pts=cache[0].findall(ct+"pt")
                if [int(v.get("idx")) for v in pts]!=idx:fail()
                for i,pt in zip(idx,pts,strict=True):
                    expected=rows[slots[i][0]][col];value=float(pt.findtext(ct+"v"))
                    if not math.isclose(value,expected,rel_tol=2e-14,abs_tol=0):fail()
                    preserve(seen[int(col!=0)],value,expected,"Windowed native cache")
        return {"source_rows":len(rows),"plotted_observations_per_series":len(idx),"structural_gaps":len(slots)-len(idx),
                "series":len(header)-1,"data_windows":config,"source_worksheet":"Source","plotted_worksheet":"Sheet1",
                "native_series_per_logical_spectrum":1,"cache_and_workbook_rows_match":True}
    finally:a.close();b.close()
