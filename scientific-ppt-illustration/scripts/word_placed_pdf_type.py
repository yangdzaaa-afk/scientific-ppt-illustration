# SPDX-License-Identifier: MIT
"""Project extractable label sizes from a single figure PDF into its verified Word picture."""
from hashlib import sha256
from io import BytesIO
import math
import re
from zipfile import ZipFile

HELP = ("请提供一份独立单页 Figure PDF 和一份 Word 稿，指定图片的实际显示名及严格的 pt 字号下限；"
        "只按已保存的完整图框投影可提取文字，不猜图号或投稿规则，不改原稿。")
BOUNDARY = ("Projected extractable PDF span point sizes at the saved Word frame. The Word occurrence "
            "is a raster, not Word text. No OCR, page-layout measurement, physical glyph-ink height, "
            "VESTA/Office host or journal-compliance certification; smaller scripts may be intentional.")
_QUOTED = re.compile(r'(?:图片|插图|图形)(?:名为|名称为|名)?\s*(?:“([^”\n]{1,160})”|"([^"\n]{1,160})"|`([^`\n]{1,160})`)')
_LIMIT = re.compile(r'(?:低于|小于)\s*(\d{1,3}(?:\.\d{1,4})?)\s*(?:pt(?![a-z0-9_])|磅)', re.I)


def parameters(text):
    from route_support import unquoted_text, request_documents
    plain=unquoted_text(text)
    if not (re.search(r"PDF",plain,re.I) and re.search(r"Word|DOCX",plain,re.I)
            and re.search(r"图片|插图|图形",plain) and re.search(r"放置|置入|插入|排版尺寸",plain)
            and re.search(r"文字|字体|字号|文本|标签",plain)):
        return None
    names, limits=list(_QUOTED.finditer(text)),list(_LIMIT.finditer(plain))
    if (len(names)!=1 or len(limits)!=1 or {"main","si"} <= set(request_documents(plain))
            or not (0<float(limits[0][1])<=300)):
        return {"issue":HELP}
    name=next(v for v in names[0].groups() if v)
    rest=_LIMIT.sub("",_QUOTED.sub("",text))
    # A second file/width/action or a request for nonextractable labels is not this check.
    terms=(r'只读|请|检查|核查|核对|单页|整页|独立|源图|源|图稿|图版|最终|按|在|当前|实际|'
           r'放置|置入|插入|排版尺寸|尺寸|大小|宽度|作为|后|列出|找出|所有|可提取|文字|字体|字号|文本|'
           r'原稿|文稿|正文|主文|补充材料|中|的|不修改(?:任何|原)?文件|不改(?:原稿|文件)|'
           r'Figure|PDF|Word|DOCX|SI|[，,。.;；\s]')
    if (not re.search(r'检查|核查|核对',rest) or not re.search(r'单页|整页|独立',rest)
            or not re.search(r'可提取',rest) or re.sub(terms,'',rest,flags=re.I)):
        return {"issue":HELP}
    return {"drawing":name,"min_pt":float(limits[0][1]),"relation":"strictly_below"}


def inspect(pdf, word, scope, pins):
    import pymupdf
    from PIL import Image
    from office_pictures import locate
    from paper_pdf_figures import ordinary_word_frame
    from paper_pdf_review import _runs

    if set(pins)!={word,pdf} or any(p.stat().st_size>128*1024**2 for p in pins):
        raise ValueError("Use one bounded frozen figure PDF and Word manuscript")
    data={p:p.read_bytes() for p in pins}
    if any(sha256(v).hexdigest()!=pins[p] for p,v in data.items()):
        raise ValueError("Source changed since Word figure-label binding")
    report={"schema":"word-placed-figure-type-v1","status":"projection_unverified","review_required":True,
            "pdf":{"file":pdf.name,"sha256":pins[pdf]},"word":{"file":word.name,"sha256":pins[word]},
            "drawing":scope["drawing"],"min_pt":scope["min_pt"],"final_manuscript_pdf_measured":False,
            "boundary":BOUNDARY}
    with ZipFile(BytesIO(data[word])) as z:
        if (len(z.namelist())!=len(set(z.namelist())) or z.getinfo("word/document.xml").file_size>16*1024**2
                or z.getinfo("word/_rels/document.xml.rels").file_size>4*1024**2):
            raise ValueError("Ambiguous or oversized Word package")
        try:
            _,root,blip,part=locate(z,{"name":scope["drawing"]})
            frame=ordinary_word_frame(root,blip)
        except (ValueError,KeyError,TypeError,AttributeError):
            return dict(report,reason="no_unique_ordinary_named_word_picture")
        if z.getinfo(part).file_size>32*1024**2:return dict(report,reason="word_png_limit")
        raw=z.read(part)
        try:
            with Image.open(BytesIO(raw)) as img:
                w,h=img.size
                if (img.format!="PNG" or img.mode not in {"RGB","L"} or "transparency" in img.info or
                        img.info.get("icc_profile") or getattr(img,"is_animated",False) or
                        img.getexif().get(274,1)!=1 or w*h>16_000_000):
                    return dict(report,reason="ordinary_opaque_png_required")
                rgb=sha256(img.convert("RGB").tobytes()).hexdigest()
        except (ValueError,OSError,Image.DecompressionBombError):
            return dict(report,reason="word_png_unreadable")
    report["word"].update(frame_mm=[n*25.4/72 for n in frame],pixels=[w,h],part=part,
                          image_sha256=sha256(raw).hexdigest(),rgb_sha256=rgb)
    with pymupdf.open(stream=data[pdf],filetype="pdf") as doc:
        if not doc.is_pdf or doc.needs_pass or doc.page_count!=1:
            return dict(report,reason="one_readable_source_figure_page_required")
        page=doc[0];rect=page.rect
        if (page.rotation or page.cropbox!=page.mediabox or page.mediabox.x0 or page.mediabox.y0
                or rect.is_empty or rect.is_infinite or page.first_annot or page.first_widget or page.first_link):
            return dict(report,reason="rotated_cropped_or_annotated_source_page")
        sx,sy=frame[0]/rect.width,frame[1]/rect.height
        report["pdf"].update(page_mm=[rect.width*25.4/72,rect.height*25.4/72])
        # Pixel rasterization can round up the secondary extent by a single pixel.
        # Do not silently assume that two materially different axis scales are one type size.
        if (abs(sx/sy-1)>0.0025 or abs(rect.height*w/rect.width-h)>1.00001
                or abs(rect.height*sx-frame[1])>frame[1]/h+1e-6):
            return dict(report,reason="picture_or_page_aspect_not_uniform")
        # The project exports an uncropped opaque whole page at a recorded pixel width.
        # Proof is exact rendered samples, not basename, shared aspect, PDF metadata or a visual score.
        scale=w/rect.width
        if rect.height*scale*w>16_005_000:return dict(report,reason="page_render_limit")
        pix=page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),colorspace=pymupdf.csRGB,alpha=False,annots=False)
        pdf_rgb=sha256(pix.samples_mv).hexdigest()
        report["pdf"].update(render_pixels=[pix.width,pix.height],render_rgb_sha256=pdf_rgb)
        if (pix.width,pix.height)!=(w,h) or pdf_rgb!=rgb:
            return dict(report,reason="source_page_render_differs_from_word_picture")
        report.update(exact_whole_page_rgb=True,frame_scale_xy=[sx,sy],
                      binding_basis="Exact current whole-page RGB render; not proof of unique source authorship")
        if any(t.get("type")==3 or t.get("opacity",1)<=0 for t in page.get_texttrace()):
            return dict(report,reason="nonpainting_source_text_cannot_establish_placed_label_sizes")
        spans=list(_runs(page,measured=True))
        if not spans:return dict(report,reason="no_extractable_source_spans",extractable_spans=0)
        if len(spans)>20000:return dict(report,reason="single_figure_text_limit")
        small=[];edge=[];minimum=None
        for row in spans:
            size=row["size_pt"]
            if not (math.isfinite(size) and size>0):return dict(report,reason="unverified_extracted_span_size")
            lo,hi=sorted((size*sx,size*sy));minimum=lo if minimum is None else min(minimum,lo)
            if lo>=scope["min_pt"]:continue
            item={"text":row["text"],"family":row["family"],"source_pt":size,
                  "placed_pt_range":[lo,hi],"source_box_pt":row["box_pt"]}
            if row["position_hint"]:item["position_hint"]=row["position_hint"]
            (small if hi<scope["min_pt"] else edge).append(item)
        return dict(report,status="below_user_threshold" if small else "threshold_boundary_unverified" if edge else
                    "no_extractable_span_below_threshold",review_required=bool(small or edge),
                    extractable_spans=len(spans),smallest_projected_lower_pt=minimum,
                    below_count=len(small),below=small,boundary_count=len(edge),at_scale_boundary=edge)
