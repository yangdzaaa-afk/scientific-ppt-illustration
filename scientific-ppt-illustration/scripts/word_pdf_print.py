# SPDX-License-Identifier: MIT
"""One saved Word image bookmark checked against actual raster placement in a final PDF."""
from hashlib import sha256
from io import BytesIO
import math
from pathlib import Path
import re
from zipfile import ZipFile

HELP = ("请提供一份最终 PDF 和一份 Word DOCX，明确一个图片书签及自行确认的最低有效分辨率（ppi）；"
        "只读对照原稿图框与 PDF 放置尺寸，不自动采用期刊阈值或修改文件。")
BOUNDARY = ("Saved main-story inline Word raster versus decoded PDF image placements at the PDF's own size. "
            "No semantic figure-number inference, DPI-tag assumption, OCR, resampling, document edit or host. "
            "Does not certify cropping/clipping, overlays, visible pixels, journal acceptance or scientific truth.")
_NAME = r'[^\W\d]\w{0,39}'
_MARK = re.compile(r'书签\s*(?:“('+_NAME+r')”|"('+_NAME+r')"|`('+_NAME+r')`)',re.I)
_LIMIT = re.compile(r'(?:不低于|低于|小于|最低(?:为)?|阈值(?:为)?|至少)\s*(\d{1,5}(?:\.\d{1,4})?)\s*ppi(?![a-z0-9_])',re.I)


def parameters(text):
    if not (re.search(r'PDF',text,re.I) and re.search(r'Word|DOCX',text,re.I)
            and re.search(r'书签|bookmark',text,re.I)
            and re.search(r'分辨率|ppi|dpi|印刷尺寸|放置尺寸',text,re.I)):
        return None
    marks, limits = list(_MARK.finditer(text)), list(_LIMIT.finditer(text))
    if len(marks)!=1 or len(limits)!=1 or not (0<float(limits[0][1])<=10000):
        return {"issue":HELP}
    mark = next(v for v in marks[0].groups() if v)
    rest = _MARK.sub("",_LIMIT.sub("",text))
    # Consume the full remaining request; a page, second figure, export,
    # mandatory target width or another edit must not be silently discarded.
    terms = (r'只读|请|检查|核查|核对|比较|对照|标出|判断|确认|最终|投稿|现有|所附|保存的|实际|印刷|放置|'
             r'出版|图片|图像|插图|尺寸|宽高|有效分辨率|有效像素密度|阈值|所指|对应|原稿|文稿|'
             r'正文|补充材料|情况|是否|不足|像素|中的|中|的|和|与|及|不修改(?:任何|原)?文件|'
             r'不改(?:原稿|文件)|PDF|Word|DOCX|[，,。.;；、\s]')
    if (not re.search(r'检查|核查|核对|比较|对照',rest) or not re.search(r'图片|图像|插图',rest)
            or re.sub(terms,'',rest,flags=re.I)):
        return {"issue":HELP}
    return {"bookmark":mark, "min_ppi":float(limits[0][1]), "relation":"strictly_below"}


def paths(items, *, help_text=HELP):
    files=[Path(f).resolve(strict=True) for f in items]
    if len(files)!=2 or {p.suffix.lower() for p in files}!={".docx",".pdf"}:
        raise ValueError(help_text)
    return (next(p for p in files if p.suffix.lower()==".pdf"),
            next(p for p in files if p.suffix.lower()==".docx"))


def _clip_of_direct_image(raw, index, xref):
    """Bounded optional check for direct image paints under saved q/Q and ordinary rect clips.

    Compare in the PDF's shared user space, before the page's coordinate transform.
    Do not infer a complex path or a clip inherited through unknown form resources.
    """
    try:
        from pypdf import PdfReader
        from pypdf.generic import ContentStream
        from pypdf.errors import PdfReadError
    except ImportError:
        return "pdf_clip_scope_unverified"
    try:
        reader=PdfReader(BytesIO(raw));page=reader.pages[index]
        # A 0.25 pt edge allowance is for application rounding, not substantial frame crops.
        tol=0.25/float(page.get("/UserUnit",1))
        if not (math.isfinite(tol) and tol>0):return "pdf_clip_scope_unverified"
        objects=page["/Resources"]["/XObject"].get_object()
        def pt(m,x,y):return (m[0]*x+m[2]*y+m[4],m[1]*x+m[3]*y+m[5])
        def concat(m,n):
            a,b,c,d,e,f=n
            return (m[0]*a+m[2]*b,m[1]*a+m[3]*b,m[0]*c+m[2]*d,m[1]*c+m[3]*d,*pt(m,e,f))
        m=(1,0,0,1,0,0);clips=();stack=[];shape=[];matches=[]
        ops=ContentStream(page.get_contents(),reader).operations
        if len(ops)>100000:return "pdf_clip_scope_unverified"
        for args,op in ops:
            if op==b"q":stack.append((m,clips))
            elif op==b"Q":m,clips=stack.pop()
            elif op==b"cm":m=concat(m,tuple(map(float,args)))
            elif op==b"re":
                x,y,w,h=map(float,args)
                shape.append((*pt(m,x,y),*pt(m,x+w,y+h)) if
                             ((m[1]==m[2]==0) or (m[0]==m[3]==0)) else None)
            elif op in {b"m",b"l",b"c",b"v",b"y"}:shape.append(None)
            elif op in {b"W",b"W*"}:clips+=((shape[0] if len(shape)==1 else None),)
            elif op in {b"n",b"S",b"s",b"f",b"F",b"f*",b"B",b"B*",b"b",b"b*"}:shape=[]
            elif op==b"Tr" and int(args[0])>=4:clips+=(None,)
            elif op==b"Do" and getattr(objects.raw_get(args[0]),"idnum",None)==xref:
                corners=[pt(m,x,y) for x,y in ((0,0),(1,0),(1,1),(0,1))]
                issue=None
                for clip in clips:
                    if clip is None:issue="pdf_clip_scope_unverified";break
                    x1,y1,x2,y2=clip
                    if any(not(min(x1,x2)-tol<=x<=max(x1,x2)+tol and
                               min(y1,y2)-tol<=y<=max(y1,y2)+tol) for x,y in corners):
                        issue="placed_image_clipped";break
                matches.append(issue)
        return matches[0] if len(matches)==1 and not stack else "pdf_clip_scope_unverified"
    except (PdfReadError, KeyError, ValueError, TypeError, IndexError, ArithmeticError, OSError):
        return "pdf_clip_scope_unverified"


def inspect(pdf,word,scope,pins):
    import pymupdf
    from office_output import xml
    from paper_pdf_review import _image, effective_ppi
    from paper_pdf_figures import check_figures
    if (set(pins)!={pdf,word} or any(p.stat().st_size>128*1024**2 for p in pins)):
        raise ValueError("Use the two frozen source packages within the inspection limit")
    data={p:p.read_bytes() for p in pins}
    if any(sha256(v).hexdigest()!=pins[p] for p,v in data.items()):
        raise ValueError("Source changed since the Word/PDF comparison was bound")
    with ZipFile(BytesIO(data[word])) as z, pymupdf.open(stream=data[pdf],filetype="pdf") as doc:
        if (not doc.is_pdf or doc.needs_pass or not 0<doc.page_count<=300
                or len(set(z.namelist()))!=len(z.namelist())
                or z.getinfo("word/document.xml").file_size>16*1024**2
                or z.getinfo("word/_rels/document.xml.rels").file_size>4*1024**2):
            raise ValueError("Use one readable ordinary DOCX and a final PDF within the review limits")
        root=xml(z.read("word/document.xml"))
        pages_read=count=0
        def page_images():
            nonlocal pages_read,count
            seen=set();pixels=0
            for index,page in enumerate(doc,1):
                images=[]
                for info in page.get_image_info(xrefs=True):
                    im=_image(info);count+=1
                    n=im["pixels"][0]*im["pixels"][1];key=im["xref"] or (index,count)
                    if key not in seen:pixels+=n;seen.add(key)
                    if count>1500 or n>16_000_000 or pixels>80_000_000:
                        raise ValueError("PDF exceeds the scoped image-inspection budget; no partial match claimed")
                    images.append(im)
                pages_read+=1
                yield {"page":index,"images":images}
        figure,=check_figures(z,root,doc,{"pages":page_images(),"min_ppi":None},{scope["bookmark"]:{}},ordinary_print=True)
        placed=figure.get("placement",{})
        selected=placed.get("xref")
        if selected:
            page=doc[placed["page"]-1];unrotated=page.rect*page.derotation_matrix
            bounds=pymupdf.Rect(placed["box_pt"])
            if not unrotated.contains(bounds):
                figure["issues"].append("placement_outside_page")
            # A later paint intersecting this saved frame can obscure it. This
            # conservative check is not a general clipping / transparency proof.
            if any(item.get("type")=="clip" for item in page.get_cdrawings(extended=True)):
                issue=_clip_of_direct_image(data[pdf],placed["page"]-1,selected)
                if issue:figure["issues"].append(issue)
            paints=page.get_bboxlog(layers=True)
            slots=[i for i,(kind,box,*_) in enumerate(paints) if kind=="fill-image"
                   and max(abs(a-b) for a,b in zip(box,bounds))<0.01]
            if len(slots)!=1:
                figure["issues"].append("unverified_pdf_paint_slot")
            elif paints[slots[0]][2]:
                figure["issues"].append("unverified_optional_layer")
            elif any(kind!="ignore-text" and bounds.intersects(pymupdf.Rect(box))
                     for kind,box,*_ in paints[slots[0]+1:]):
                figure["issues"].append("possible_later_overpaint")
        if selected and any(doc.xref_get_key(selected,k)[0] != "null" for k in ("Decode","Alternates","OPI","SMaskInData")):
            figure["issues"].append("pdf_sample_mapping_unverified")
    out={"schema":"word-pdf-raster-print-v1","source_sha256":pins[pdf],"pdf":pdf.name,
         "word":{"file":word.name,"sha256":pins[word]},"bookmark":scope["bookmark"],"min_ppi":scope["min_ppi"],
         "pages_inspected":pages_read,"placements_inspected":count,"evidence":figure,
         "status":"source_or_placement_unverified","review_required":True,"visible_appearance_certified":False,"boundary":BOUNDARY}
    candidates=figure.get("candidates")
    if candidates is not None:
        figure["candidate_count"]=len(candidates)
        if len(candidates)>8:
            figure["candidates"]=candidates[:8]
            figure["additional_candidates_not_shown"]=len(candidates)-8
    if ws:=figure.get("word_size_pt"):out["word_frame_mm"]=[n*25.4/72 for n in ws]
    image=figure.get("placement")
    if (figure.get("content")!="identical_rgb" or image is None or not ws or
            set(figure["issues"])-{"physical_size_changed","transformed"}):
        return out  # a candidate (even a similar/cropped graph) is not a bound threshold verdict
    a,b,c,d,*_=image["transform"];actual=effective_ppi(image["pixels"],image["transform"])
    if any(v is None or not math.isfinite(v) or v<=0 for v in actual):
        return out
    if abs(a*c+b*d)>1e-6*math.hypot(a,b)*math.hypot(c,d):
        figure["issues"].append("nonorthogonal_image_axes");return out
    # All ppi decisions use the unrounded axes, not placement["ppi"] (display to 1 dp).
    low=[axis for axis,v in zip(("x","y"),actual) if v<scope["min_ppi"]]
    if low:figure["issues"].append("image_resolution")
    return dict(out,status="below_user_threshold" if low else "meets_user_threshold",
                review_required=bool(low or figure["issues"]),page=image["page"],
                pdf_image_axes_mm=[math.hypot(a,b)*25.4/72,math.hypot(c,d)*25.4/72],
                effective_ppi=actual,below_threshold_axes=low,
                physical_size_changed="physical_size_changed" in figure["issues"])
