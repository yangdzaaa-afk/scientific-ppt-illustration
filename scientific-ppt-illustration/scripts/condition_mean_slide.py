# SPDX-License-Identifier: MIT
"""Deliver one native chart of group means; its companion native table reports sample SD."""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

def build(source, digest, destination, spec, summaries):
    import numpy as np
    from pptx import Presentation
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Pt
    from panel_delivery import _chart
    from pptx_primitives import Canvas, U
    from reference_chart_figure import verify_chart_tables

    x, y = spec["condition_column"], spec["measurement_column"]
    header = [x, "Mean: "+y]
    data = [[g["condition"],g["mean"]] for g in summaries]
    table_data = [[x,"n","Mean: "+y,"Sample SD (n−1): "+y],
                  *[[g["condition"],str(g["n"]),format(g["mean"],".12g"),format(g["sample_sd"],".12g")] for g in summaries]]
    panel = dict(id="Group means",kind="column",axes=[x,header[1]])
    canvas = Canvas(1200,675,portable=True)
    shape = _chart(canvas,panel,header,np.array(data,dtype=object),1080,440)
    # In the tested LibreOffice build, the omitted OOXML flag (or True)
    # mirrored negative column heights above zero. Keep the uniform fill.
    chart=shape.chart
    chart.series[0].invert_if_negative=False
    means=[g["mean"] for g in summaries]
    if min(means)>=0:chart.value_axis.minimum_scale=0
    elif max(means)<=0:chart.value_axis.maximum_scale=0
    shape.left,shape.top = round(60*U),round(24*U)
    table_shape = canvas.slide.shapes.add_table(3,4,round(60*U),round(472*U),round(1080*U),round(175*U))
    table_shape.name = "Group summary"
    table = table_shape.table
    for col,width in zip(table.columns,(236,85,366,393),strict=True): col.width=round(width*U)
    for i,row in enumerate(table_data):
        for j,value in enumerate(row):
            cell=table.cell(i,j);cell.text=value
            para=cell.text_frame.paragraphs[0];para.font.name="Arial";para.font.size=Pt(16);para.font.bold=(i==0)
    with TemporaryDirectory(dir=destination.parent) as folder:
        staged = Path(folder)/"comparison.pptx"
        canvas.save(staged)
        receipt = verify_chart_tables(staged,[(panel,header,data)])
        page = Presentation(staged).slides[0]
        if len(page.shapes)!=2 or not page.shapes[0].has_chart or not page.shapes[1].has_table:
            raise ValueError("Expected one editable native chart and one editable table")
        saved=page.shapes[0].chart
        if (saved.chart_type!=XL_CHART_TYPE.COLUMN_CLUSTERED or saved._chartSpace.xpath(".//c:errBars")
                or saved.series[0].invert_if_negative or (min(means)>=0 and saved.value_axis.minimum_scale!=0)
                or (min(means)<0 and max(means)<=0 and saved.value_axis.maximum_scale!=0)
                or [a.axis_title.text_frame.text for a in (saved.category_axis,saved.value_axis)]!=panel["axes"]
                or [[c.text for c in row.cells] for row in page.shapes[1].table.rows]!=table_data):
            raise ValueError("Chart type, axes or per-group n/mean/sample SD changed during native readback")
        if hashlib.sha256(source.read_bytes()).hexdigest()!=digest:raise ValueError("Source changed during chart generation")
        os.link(staged,destination)
    return destination,dict(chart=receipt,editable_table_rows=2,table_display_significant_digits=12,
                            sd_denominator="n-1",error_bars=False,negative_fill_inversion=False,zero_baseline=True)
