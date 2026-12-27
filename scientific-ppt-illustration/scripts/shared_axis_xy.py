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
