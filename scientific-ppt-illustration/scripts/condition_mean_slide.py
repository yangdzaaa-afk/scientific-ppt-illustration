# SPDX-License-Identifier: MIT
"""Deliver one native chart of group means; its companion native table reports sample SD."""
import hashlib
import os
from pathlib import Path
from io import BytesIO
import math
from tempfile import TemporaryDirectory

def _add_sample_sd(chart, header, values):
    """Bind native custom positive/negative SD values to editable workbook cells."""
    from openpyxl import load_workbook
    from pptx.oxml.xmlchemy import OxmlElement

    payload = chart.part.chart_workbook
    with BytesIO(payload.xlsx_part.blob) as stream:
        book = load_workbook(stream)
    try:
        ws = book.active
        ws["C1"] = header
        for i, value in enumerate(values, 2):
            ws.cell(i, 3, value)
        stream = BytesIO()
        book.save(stream)
        payload.update_from_xlsx_blob(stream.getvalue())
    finally:
        book.close()

    def element(tag, val=None, text=None):
        node = OxmlElement("c:"+tag)
        if val is not None:
            node.set("val", str(val))
        if text is not None:
            node.text = str(text)
        return node

    error = element("errBars")
    for name, value in (("errDir","y"),("errBarType","both"),("errValType","cust"),("noEndCap","0")):
        error.append(element(name,value))
    for side in ("plus","minus"):
        bound = element(side)
        ref = element("numRef")
        ref.append(element("f",text=f"Sheet1!$C$2:$C${len(values)+1}"))
        cache = element("numCache")
        cache.append(element("formatCode",text="General"))
        cache.append(element("ptCount",len(values)))
        for i,value in enumerate(values):
            point = element("pt")
            point.set("idx", str(i))
            point.append(element("v",text=value))
            cache.append(point)
        ref.append(cache)
        bound.append(ref)
        error.append(bound)
    chart.series[0]._element.insert_element_before(error,"c:cat","c:val","c:shape","c:extLst")


def _verify_sample_sd(chart, header, values):
    from openpyxl import load_workbook

    nodes = chart._chartSpace.xpath(".//c:errBars")
    if len(nodes)!=1:
        raise ValueError("Expected one native custom SD error-bar definition")
    bar=nodes[0]
    ns={"c":"http://schemas.openxmlformats.org/drawingml/2006/chart"}
    for name,expect in (("errDir","y"),("errBarType","both"),("errValType","cust"),("noEndCap","0")):
        if bar.xpath(f"c:{name}/@val",namespaces=ns)!=[expect]:
            raise ValueError("Native SD error-bar definition changed")
    def same(numbers):
        from reference_chart_figure import _preserve_distinctions
        seen = {}
        for n,v in zip(numbers,values):
            if n is not None:
                _preserve_distinctions(seen,float(n),v,"Saved native sample SD")
        return len(numbers)==len(values) and all(
            math.isclose(float(n),v,rel_tol=2e-14,abs_tol=0.) for n,v in zip(numbers,values))
    for side in ("plus","minus"):
        refs=bar.xpath(f"c:{side}/c:numRef",namespaces=ns)
        if len(refs)!=1 or refs[0].xpath("c:f/text()",namespaces=ns)!=[f"Sheet1!$C$2:$C${len(values)+1}"]:
            raise ValueError("SD must be bound to the native workbook column")
        cache=refs[0]
        if (cache.xpath("c:numCache/c:ptCount/@val",namespaces=ns)!=[str(len(values))]
            or cache.xpath("c:numCache/c:pt/@idx",namespaces=ns)!=[str(i) for i in range(len(values))]
            or not same(cache.xpath("c:numCache/c:pt/c:v/text()",namespaces=ns))):
            raise ValueError("Native SD cache differs from computed group SD")
    with BytesIO(chart.part.chart_workbook.xlsx_part.blob) as stream:
        book=load_workbook(stream,read_only=True,data_only=False)
        try:
            ws=book.active
            if ws["C1"].value!=header or not same([ws.cell(i,3).value for i in range(2,len(values)+2)]):
                raise ValueError("Editable workbook SD column differs from source summaries")
        finally:
            book.close()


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
    # Keep the normal concise layout unless its displayed rounding would make
    # distinct group summaries read as identical. At 17 digits float roundtrips.
    digits=next(d for d in range(12,18) if all(
        len({format(g[key],f".{d}g") for g in summaries})>=len({g[key] for g in summaries})
        for key in ("mean","sample_sd")))
    table_data = [[x,"n","Mean: "+y,"Sample SD (n−1): "+y],
                  *[[g["condition"],str(g["n"]),format(g["mean"],f".{digits}g"),format(g["sample_sd"],f".{digits}g")] for g in summaries]]
    panel = dict(id="Group means",kind="column",axes=[x,header[1]])
    canvas = Canvas(1200,675,portable=True)
    shape = _chart(canvas,panel,header,np.array(data,dtype=object),1080,440)
    # In the tested LibreOffice build, the omitted OOXML flag (or True)
    # mirrored negative column heights above zero. Keep the uniform fill.
    chart=shape.chart
    chart.series[0].invert_if_negative=False
    means=[g["mean"] for g in summaries]
    deviations=[g["sample_sd"] for g in summaries]
    bars=spec.get("error_bars",False)
    lows=[m-s for m,s in zip(means,deviations)] if bars else means
    highs=[m+s for m,s in zip(means,deviations)] if bars else means
    if not all(map(math.isfinite,lows+highs)):
        raise ValueError("Mean ± SD exceeds supported numeric range")
    if bars:
        _add_sample_sd(chart,table_data[0][3],deviations)
        # Automatic host bounds may use only the means and clip an SD cap.
        # Include zero, both real error endpoints, and a small visual margin.
        lo,hi=min(0.,min(lows)),max(0.,max(highs))
        span=hi-lo
        if span==0:
            lo,hi=0.,1.
        else:
            if lo<0:lo-=.08*span
            if hi>0:hi+=.08*span
        span=hi-lo
        if not math.isfinite(span) or span<=0 or span/6==0:
            raise ValueError("Unsupported SD axis range")
        magnitude=10.**math.floor(math.log10(span/6))
        if magnitude==0:
            raise ValueError("Unsupported SD tick spacing")
        step=next(k*magnitude for k in (1.,2.,2.5,5.,10.) if k*magnitude>=span/6)
        # Round outward to readable ticks through zero, never an arbitrary
        # floating-point tick origin (e.g. −8.57985938430859 V).
        chart.value_axis.minimum_scale=math.floor(lo/step)*step
        chart.value_axis.maximum_scale=math.ceil(hi/step)*step
        chart.value_axis.major_unit=step
        from decimal import Decimal
        decimals=max(0,-Decimal(format(step,".12g")).normalize().as_tuple().exponent)
        chart.value_axis.tick_labels.number_format=("0.0E+00" if decimals>8 or step>=1e7
                                                     else "0"+("."+"0"*decimals if decimals else ""))
        # A dark error line over an opaque dark bar is unreadable.
        from pptx.dml.color import RGBColor
        chart.series[0].format.fill.fore_color.rgb=RGBColor.from_string("B0B0B0")
        chart.has_title=True
        chart.chart_title.text_frame.text="Mean ± sample SD"
    elif min(lows)>=0:chart.value_axis.minimum_scale=0
    elif max(highs)<=0:chart.value_axis.maximum_scale=0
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
        if bars:
            _verify_sample_sd(saved,table_data[0][3],deviations)
            if (saved.value_axis.minimum_scale>min(0.,min(lows)) or
                saved.value_axis.maximum_scale<max(0.,max(highs)) or
                saved.chart_title.text_frame.text!="Mean ± sample SD"):
                raise ValueError("SD display bounds or meaning changed")
        if (saved.chart_type!=XL_CHART_TYPE.COLUMN_CLUSTERED or (not bars and saved._chartSpace.xpath(".//c:errBars"))
                or saved.series[0].invert_if_negative or (min(lows)>=0 and saved.value_axis.minimum_scale!=0)
                or (min(lows)<0 and max(highs)<=0 and saved.value_axis.maximum_scale!=0)
                or [a.axis_title.text_frame.text for a in (saved.category_axis,saved.value_axis)]!=panel["axes"]
                or [[c.text for c in row.cells] for row in page.shapes[1].table.rows]!=table_data):
            raise ValueError("Chart type, axes or per-group n/mean/sample SD changed during native readback")
        if hashlib.sha256(source.read_bytes()).hexdigest()!=digest:raise ValueError("Source changed during chart generation")
        os.link(staged,destination)
    return destination,dict(chart=receipt,editable_table_rows=2,table_display_significant_digits=digits,
                            sd_denominator="n-1",error_bars=bars,negative_fill_inversion=False,zero_baseline=True)
