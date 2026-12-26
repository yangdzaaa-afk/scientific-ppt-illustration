# SPDX-License-Identifier: MIT
"""Replace one numbered, adjacent inline Word raster from an explicitly supplied image."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
import os
import re
import unicodedata

from lxml import etree
from native_scripts import W
from origin_package import A, R
from office_pictures import PIC, WP, locate
from office_output import xml
from manuscript_objects import _objects, _structure, _text
from linked_figure_identity import _caption, _caption_style, _ordinary

_DOC = r"(?:word(?:文档|稿件)?|docx(?:文档)?|正文|主文稿?)"
_LABEL = r"(?:figure|fig\.?|图)\s*([1-9]\d*)"
_PICTURE = r"(?:这张|这幅|提供的|给定的|所附的?|附件(?:中的?|的)?|新的?)?(?:新图(?:片)?|图片|图像|图|(?:新)?png(?:图像|图片)?|(?:新)?jpe?g(?:图像|图片)?)"
_KEEP = r"(?:现有|已有|原有|原来的?|原始|原)?(?:图注|题注|图号|交叉引用|交叉参考|引用|正文|其他图片|其他图|其余图片|其余内容|其他内容|域|格式|图框尺寸|图片位置)"
_SEP = r"(?:、|和|与|及|以及|,)"


def intent(request, *, doc_context=False):
    s = "".join(unicodedata.normalize("NFKC", request).casefold().split())
    if not ((doc_context or re.search(r"word|docx",s)) and re.search(r"图|fig",s)
            and re.search(r"替换|更换|换成|换为|换图",s)
            and re.search(r"新图|这张|这幅|图片|图像|png|jpe?g|附件",s)):
        return None
    # Multi-asset registrations have separate source/identity contracts.
    if re.search(r"pptx?|powerpoint|origin|同步.{0,6}(?:si|补充材料)|(?:si|补充材料).{0,6}同步",s,re.I):
        return None
    items=rf"{_KEEP}(?:{_SEP}{_KEEP})*"
    preserve=rf"(?:(?:保留|保持|不改(?:动)?|不修改|不要修改|勿改动|不动){items}(?:不变)?|{items}(?:保持不变|维持不变|保持原样|不变|不动))"
    keep=rf"(?:[,;](?:(?:并|同时))?{preserve})*"
    scope=rf"(?:(?:这份|该)?{_DOC}(?:中|里)?的?)"
    if doc_context:scope+=r"?"
    m=re.fullmatch(rf"(?:请(?:帮我)?|帮我)?(?:把|将)?{scope}{_LABEL}(?:(?:的)?(?:图片|图像))?(?:替换为|替换成|更换为|换成|换为){_PICTURE}{keep}[。.!]?",s,re.I)
    if m:return {"figure":m[1]}
    return {"issue":"选定一个 Word 主文图片编号及一张替换图；不猜多个编号、子图或未明确的修改，不写回文件。"}


def _one_run_child(run):
    if run.tag!=W+"r":return None
    prop=run.find(W+"rPr")
    if prop is not None and any(prop.find(W+k) is not None for k in ("vanish","webHidden","specVanish","vertAlign","position","rPrChange")):
        return None
    children=[c for c in run if c.tag!=W+"rPr"]
    return children[0] if len(children)==1 else None


def _number(p):
    """Bound visible ordinary number, a simple SEQ, or its limited complex equivalent."""
    if p.getparent().tag!=W+"body": return None
    direct=_caption(p)
    complex_fields=list(p.iter(W+"fldChar"))
    if not complex_fields:return direct
    # Never refresh or rewrite a field in the real manuscript. Adapt only this
    # strict contiguous equivalent for the same existing numeric caption check.
    if len(complex_fields)!=3 or p.find(".//"+W+"fldSimple") is not None:return None
    if any(set(n.attrib)!={W+"fldCharType"} for n in complex_fields):return None
    if [n.get(W+"fldCharType") for n in complex_fields]!=["begin","separate","end"]:return None
    runs=list(p); markers=[x.getparent() for x in complex_fields]
    if any(x.getparent() is not p or _one_run_child(x) is not n for x,n in zip(markers,complex_fields)):return None
    a,b,c=[runs.index(x) for x in markers]
    code=[_one_run_child(x) for x in runs[a+1:b]]
    if not code or any(x is None or x.tag!=W+"instrText" for x in code):return None
    cache=[_ordinary(x) for x in runs[b+1:c]]
    if not cache or any(x is None for x in cache):return None
    seq=etree.Element(W+"fldSimple",{W+"instr":"".join(x.text or "" for x in code)})
    etree.SubElement(etree.SubElement(seq,W+"r"),W+"t").text="".join(cache)
    body=etree.Element(W+"body");copy=deepcopy(p);body.append(copy)
    for item in list(copy)[a:c+1]:copy.remove(item)
    copy.insert(a,seq)
    return _caption(copy)


def _candidate(p, number):
    if p.tag!=W+"p":return False
    if re.match(r"\s*(?:Figure\s*|Fig\.?\s*|图\s*)"+re.escape(number)+r"(?![\da-z])",_text(p),re.I) is None:
        return False
    return _caption_style(p) or any(re.match(r"\s*SEQ\s+Figure\b",t,re.I) for t in
            [n.get(W+"instr","") for n in p.iter(W+"fldSimple")]+[n.text or "" for n in p.iter(W+"instrText")])



def _ordinary_picture(p):
    if p is None or p.tag!=W+"p" or p.getparent().tag!=W+"body":return None
    # A floating anchor, text box, OLE preview, multiple pictures or a diagram
    # embedded inside text cannot be inferred to be the caption's figure.
    children=[n for n in p if n.tag not in (W+"pPr",W+"bookmarkStart",W+"bookmarkEnd")]
    content=[n for r in children for n in r if n.tag!=W+"rPr" and not (n.tag==W+"t" and not (n.text or "").strip())]
    if any(r.tag!=W+"r" for r in children) or len(content)!=1 or content[0].tag!=W+"drawing":return None
    if any(n.tag in {W+k for k in ("vanish","webHidden","specVanish","rPrChange")} for r in children for n in r.iter()):
        return None
    drawing=content[0];inline=drawing.find(WP+"inline")
    if inline is None or len(drawing)!=1:return None
    graphic=inline.find(A+"graphic/"+A+"graphicData")
    if graphic is None or graphic.get("uri")!=PIC[1:-1] or len(graphic)!=1 or graphic[0].tag!=PIC+"pic":
        return None  # a chart, OLE preview or group with one picture is not an ordinary picture
    pr=inline.find(WP+"docPr");blips=list(inline.iter(A+"blip"))
    if pr is None or len(blips)!=1 or blips[0].getparent().tag!=PIC+"blipFill":return None
    return pr.get("name") or None


def _select(z,number, *, scheme=False):
    if not re.fullmatch(r"[1-9]\d*",str(number)):raise ValueError("Select one positive main Figure number")
    root=xml(z.read("word/document.xml"));body=root.find(W+"body")
    if body is None:raise ValueError("Missing DOCX main story")
    if scheme:
        # Only a plain, styled Scheme caption. Never reinterpret a Figure SEQ.
        prefix = re.compile(r"^\s*Scheme\s*" + re.escape(number) + r"(?=[.:：。|、]|$)", re.I)
        candidates = [p for p in body.iter(W+"p") if prefix.match(_text(p))]
        if len(candidates) != 1 or not _caption_style(candidates[0]) or candidates[0].getparent() is not body:
            raise ValueError("Expected one unambiguous styled Scheme caption")
        runs = [n for n in candidates[0] if n.tag not in (W+"pPr", W+"bookmarkStart", W+"bookmarkEnd")]
        if any(_ordinary(n) is None for n in runs):
            raise ValueError("Only plain Scheme caption runs supported")
    else:
        candidates=[p for p in body.iter(W+"p") if _candidate(p,number)]
    if len(candidates)!=1 or (not scheme and _number(candidates[0])!=number):
        raise ValueError("Need one verified whole-Figure caption or SEQ Figure label; a subpanel or ambiguous label cannot authorize replacing the entire artwork")
    caption=candidates[0]
    ambiguous_label=re.compile(r"^\s*(?:figure|fig\.?|图)\s*"+re.escape(number)+r"(?=\s*(?:[.。:：|、]|$))", re.I)
    for p in body.iter(W+"p"):
        if p is caption or not (prefix if scheme else ambiguous_label).match(_text(p)):continue
        if any(side is not None and any(n.tag in (W+"drawing",W+"object",W+"pict") for n in side.iter())
               for side in (p.getprevious(),p.getnext())):
            raise ValueError("Another figure-like label beside artwork claims this number; no replacement")
    neighbors=[p for p in (caption.getprevious(),caption.getnext()) if p is not None]
    # Any adjacent drawing-like container may be the intended figure, including
    # an unsupported floating, linked or composite drawing. Don't prefer the
    # other side merely because its image happens to be editable.
    picture_neighbors=[p for p in neighbors if any(x.tag in (W+"drawing",W+"pict",W+"object") for x in p.iter())]
    if len(picture_neighbors)!=1 or not (name:=_ordinary_picture(picture_neighbors[0])):
        raise ValueError("Figure caption needs exactly one unambiguous adjacent ordinary inline raster picture")
    picture=picture_neighbors[0]
    other=picture.getprevious() if picture.getnext() is caption else picture.getnext()
    if other is not None and other.tag==W+"p" and (_caption_style(other) or
            any("seq figure" in str(v).casefold() for v in other.xpath(".//w:instrText/text()|.//w:fldSimple/@w:instr",namespaces={"w":W[1:-1]}))):
        raise ValueError("The picture is adjacent to another caption; use an explicit named-picture binding instead")
    owner,_,_,part=locate(z,{"name":name})
    if owner!="word/document.xml" or not re.fullmatch(r"word/media/[^/]+\.(?:png|jpe?g)",part,re.I):
        raise ValueError("Target is not a supported embedded Word raster")
    ids={n.get(W+"name","").casefold() for n in caption.iter(W+"bookmarkStart")}
    if ids:
        _,_,_,bookmarks=_structure(root)
        if not ids<=bookmarks.keys() or any(r["target"].casefold() in ids and r["status"]!="found" for r in _objects(root)["references"]):
            raise ValueError("Ambiguous caption bookmark or stale REF cache; review the source first")
    return {"figure":number,"drawing":name,"original_part":part,"original_image_sha256":sha256(z.read(part)).hexdigest(),
            "caption_body_index":body.index(caption)+1,"caption_position":"before" if caption.getnext() is picture_neighbors[0] else "after"}


def _check_working_copy(z):
    """Ordinary unsigned, macro-free DOCX only; never disable Word protection."""
    from origin_package import relationships
    names=z.namelist()
    lowered={n.casefold() for n in names}
    if (len(lowered)!=len(names) or any(n.startswith("_xmlsignatures/") for n in lowered)
            or any(n.rsplit("/",1)[-1]=="vbaproject.bin" for n in lowered)):
        raise ValueError("Supply an unsigned, non-duplicate, macro-free Word working copy")
    if "word/document.xml" not in names or "[Content_Types].xml" not in names:
        raise ValueError("Missing ordinary DOCX content types or main-document part")
    types=xml(z.read("[Content_Types].xml"))
    declared=[t.get("ContentType","").casefold() for t in types]
    main=[t.get("ContentType","").casefold() for t in types if t.get("PartName","").casefold()=="/word/document.xml"]
    if (main!=["application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"]
            or any("macroenabled" in t or "vbaproject" in t or "vbadata" in t for t in declared)):
        raise ValueError("Unsupported main content type or VBA declaration; use an ordinary macro-free DOCX")
    rels=relationships(z,"word/document.xml")
    if any(kind.casefold() in {"vbaproject","vbadata","vbaprojectsignature"} for _,kind in rels.values()):
        raise ValueError("Refusing a macro-linked Word project")
    # Inspect the ordinary settings part and the actual internal settings
    # relation; only read the enforcement flag, never password material.
    settings={part for part,kind in rels.values() if kind=="settings"}
    if "word/settings.xml" in names:settings.add("word/settings.xml")
    for part in settings:
        root=xml(z.read(part))
        if root.tag!=W+"settings":
            raise ValueError("Invalid Word settings part")
        if any(n.get(W+"enforcement","").casefold() not in {"","0","off","false"}
               for n in root.iter(W+"documentProtection")):
            raise ValueError("Word document protection is enforced or unrecognized; no image replacement")


def bind(doc,image,number,pins):
    from office_text import edit_text
    doc,image=Path(doc).resolve(),Path(image).resolve()
    if doc.suffix.lower()!=".docx" or image.suffix.lower() not in {".png",".jpg",".jpeg"}:
        raise ValueError("Supply exactly one saved DOCX and one PNG or JPEG")
    docbytes,new=doc.read_bytes(),image.read_bytes()
    dh,ih=sha256(docbytes).hexdigest(),sha256(new).hexdigest()
    if pins!={doc:dh,image:ih}:raise ValueError("Frozen manuscript or image changed")
    with ZipFile(BytesIO(docbytes)) as z:
        _check_working_copy(z)
        who=_select(z,number)
    if ih==who["original_image_sha256"]:raise ValueError("Selected Word image already has these exact bytes; no image was changed")
    spec={"name":who["drawing"],"source":str(image),"expected_sha256":who["original_image_sha256"],"isolate":True}
    # The same low-level reader checks sharing, real image format and aspect ratio.
    edit_text(doc,{"images":[spec]})
    return dict(who,source_sha256=dh,replacement_sha256=ih)


def apply_bound(doc,image,target,number,pins,receipt):
    from office_text import edit_text
    doc,image,target=map(Path,(doc,image,target))
    if target.suffix.lower()!=".docx" or target.exists() or target.is_symlink() or target.resolve() in (doc.resolve(),image.resolve()):
        raise ValueError("Supply a new DOCX output; never overwrite the source or an earlier edit")
    now=bind(doc,image,number,pins)
    if now!=receipt:raise ValueError("Word Figure/image binding changed")
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent)as temp:
        root=Path(temp);snap=root/"source.docx";incoming=root/("image"+image.suffix.lower());stage=root/"result.docx"
        snap.write_bytes(doc.read_bytes());incoming.write_bytes(image.read_bytes())
        if sha256(snap.read_bytes()).hexdigest()!=now["source_sha256"] or sha256(incoming.read_bytes()).hexdigest()!=now["replacement_sha256"]:
            raise ValueError("Source changed while staging")
        edit_text(snap,{"images":[{"name":now["drawing"],"source":str(incoming),"expected_sha256":now["original_image_sha256"],"isolate":True}]},stage)
        with ZipFile(snap) as old, ZipFile(stage) as out:
            after=_select(out,number)
            if (after["drawing"]!=now["drawing"] or after["original_image_sha256"]!=now["replacement_sha256"] or
                    after["caption_body_index"]!=now["caption_body_index"]):raise ValueError("Saved Figure binding mismatch")
            _,r1,b1,_=locate(old,{"name":now["drawing"]}); _,r2,b2,_=locate(out,{"name":now["drawing"]})
            b2.set(R+"embed",b1.get(R+"embed"))
            if etree.tostring(r1,method="c14n")!=etree.tostring(r2,method="c14n"):
                raise ValueError("Text, drawing geometry or protected Word fields changed")
            names=set(old.namelist())|set(out.namelist())
            changed=sorted(n for n in names if n not in old.namelist()or n not in out.namelist()or old.read(n)!=out.read(n))
            allowed={"word/document.xml","word/_rels/document.xml.rels","docProps/core.xml","[Content_Types].xml","_rels/.rels",after["original_part"]}
            if not set(changed)<=allowed:raise ValueError("Unexpected non-target DOCX part changed")
        if sha256(doc.read_bytes()).hexdigest()!=now["source_sha256"] or sha256(image.read_bytes()).hexdigest()!=now["replacement_sha256"]:
            raise ValueError("Frozen source changed before publication")
        os.link(stage,target)
    return {**now,"new_part":after["original_part"],"changed_parts":changed,"image_occurrence_only":True,
            "completion":"One embedded raster occurrence updated; caption text, field codes/caches and frame geometry unchanged. No Word field refresh or desktop render."}
