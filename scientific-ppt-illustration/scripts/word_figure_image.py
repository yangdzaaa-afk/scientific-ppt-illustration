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
from origin_package import R
from office_pictures import ordinary_inline_docpr, word_drawing_id, locate
from office_output import xml
from manuscript_objects import _objects, _structure, _text
from linked_figure_identity import _S_PREFIX, _caption, _caption_style, _ordinary

_SI=r"(?:si|补充材料|补充信息|supportinginformation|supplementaryinformation)"
_MAIN=r"(?:正文|主文稿?|主稿)"
_DOC=rf"(?:(?:word|docx)(?:文档|稿件)?(?:{_SI}|{_MAIN})?|{_SI}|{_MAIN})"
_LABEL=r"(?:figure|fig\.?|图)\s*(?P<number>s?[1-9][0-9]*)"
_PICTURE = r"(?:这张|这幅|提供的|给定的|所附的?|附件(?:中的?|的)?|新的?)?(?:新图(?:片)?|图片|图像|图|(?:新)?png(?:图像|图片)?|(?:新)?jpe?g(?:图像|图片)?)"
_KEEP = r"(?:现有|已有|原有|原来的?|原始|原)?(?:图注|题注|图号|交叉引用|交叉参考|引用|正文|主文|si|补充材料|其他图片|其他图|其余图片|其余内容|其他内容|域|格式|图框尺寸|图片位置)"
_SEP = r"(?:、|和|与|及|以及|,)"


def intent(request, *, doc_context=False):
    # Reuse the manuscript workflow's exact, case-sensitive pair declaration.
    # Only peel it here; bind_pair below must verify both actual source names.
    declarations=None
    split=re.match(r"^\s*((?:正文|主文|主稿|SI|补充材料|补充信息)\s*[:：=][^；;\n]{1,520})[；;]\s*",request,re.I)
    if split:declarations,request=split[1],request[split.end():]
    normalized=unicodedata.normalize("NFKC",request)
    s="".join(normalized.casefold().split())
    if not ((doc_context or re.search(r"word|docx",s) or re.search(rf"(?:{_SI}|{_MAIN})(?:中|里)?的?(?:figure|fig|图)",s)) and re.search(r"图|fig",s)
            and re.search(r"替换|更换|换成|换为|换图",s)
            and re.search(r"新图|这张|这幅|图片|图像|png|jpe?g|附件",s)):
        return None
    # Multi-asset registrations have separate source/identity contracts.
    if re.search(r"pptx?|powerpoint|origin|同步.{0,6}(?:si|补充材料)|(?:si|补充材料).{0,6}同步",s,re.I):
        return None
    items=rf"{_KEEP}(?:{_SEP}{_KEEP})*"
    preserve=rf"(?:(?:保留|保持|不改(?:动)?|不修改|不要修改|勿改动|不动){items}(?:不变)?|{items}(?:保持不变|维持不变|保持原样|不变|不动))"
    keep=rf"(?:[,;](?:(?:并|同时))?{preserve})*"
    scope=rf"(?:(?:这份|该)?(?P<doc>{_DOC})(?:中|里)?的?)"
    if doc_context:scope+=r"?"
    m=re.fullmatch(rf"(?:请(?:帮我)?|帮我)?(?:只|仅)?(?:把|将)?{scope}{_LABEL}(?:(?:的)?(?:图片|图像))?(?:替换为|替换成|更换为|换成|换为){_PICTURE}{keep}[。.!]?",s,re.I)
    if m:
        label=m["number"].upper();doc=m["doc"] or ""
        role="si" if re.search(_SI,doc) else "main" if re.search(_MAIN,doc) else None
        if label.startswith("S") and not re.search(_S_PREFIX+re.escape(label)+r"(?![A-Za-z0-9])",normalized,re.I):
            return {"issue":"须明确写出 Figure S2、Fig. S2 或图 S2；不把复数 Figures 2 猜成 SI 编号。"}
        if role=="si" and not label.startswith("S"):
            return {"issue":"请明确 SI 的完整 S 编号；不会将普通 Figure 2 自动改作 Figure S2。"}
        return {"figure":label,**({"document_role":role} if role else {}),
                **({"declared_names":declarations} if declarations else {})}
    return {"issue":"请指定一份 Word 稿件的唯一整图编号（如 Figure 2 或 Figure S2）及一张替换图；不猜多图或子图。"}


def image_sources(paths,edit):
    """Choose one document; a second attachment needs distinct, verified filename roles."""
    from journal_document_roles import _hint,bind_pair
    paths=[Path(p).resolve(strict=True) for p in paths]
    docs=[p for p in paths if p.suffix.lower()==".docx"]
    ims=[p for p in paths if p.suffix.lower() in {".png",".jpg",".jpeg"}]
    role=edit.get("document_role")
    if role not in {None,"main","si"} or len(set(paths))!=len(paths) or len(ims)!=1 or len(paths)!=len(docs)+1:
        raise ValueError("Supply one replacement PNG/JPEG and one target DOCX; no unrelated or duplicate inputs")
    if edit.get("declared_names"):
        if len(docs)!=2 or not role:raise ValueError("声明两份文稿时请提供两份文件，并在修改指令中只点名正文或 SI。")
        main,si,remaining=bind_pair(edit["declared_names"]+"；@target",docs)
        if remaining!="@target":raise ValueError("正文/SI 声明须与实际两个附件的文件名逐字一致。")
        return (si,ims[0],main) if role=="si" else (main,ims[0],si)
    if len(docs)==1:
        if role and _hint(docs[0]) not in (None,role):raise ValueError("请求的正文/SI 角色与唯一附件名称矛盾，不换图。")
        return docs[0],ims[0],None
    if len(docs)==2 and role:
        named={_hint(p):p for p in docs}
        if set(named)=={"main","si"} and not named["main"].samefile(named["si"]):
            return named[role],ims[0],named["main" if role=="si" else "si"]
    raise ValueError("两份文稿须明确指定只改正文或 SI，且两份文件名须能确认不同角色（如 main.docx、SI.docx）；也可只提供目标稿。")


def _one_run_child(run):
    if run.tag!=W+"r":return None
    prop=run.find(W+"rPr")
    if prop is not None and any(prop.find(W+k) is not None for k in ("vanish","webHidden","specVanish","vertAlign","position","rPrChange")):
        return None
    children=[c for c in run if c.tag!=W+"rPr"]
    return children[0] if len(children)==1 else None


def _number(p, *, supplemental=False):
    """Bound visible ordinary number, a simple SEQ, or its limited complex equivalent."""
    if p.getparent().tag!=W+"body": return None
    direct=_caption(p,supplemental=supplemental)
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
    return _caption(copy,supplemental=supplemental)


def _candidate(p, number):
    if p.tag!=W+"p":return False
    if re.match(r"\s*(?:Figure\s*|Fig\.?\s*|图\s*)"+re.escape(number)+r"(?![\da-z])",_text(p),re.I) is None:
        return False
    return _caption_style(p) or any(re.match(r"\s*SEQ\s+Figure\b",t,re.I) for t in
            [n.get(W+"instr","") for n in p.iter(W+"fldSimple")]+[n.text or "" for n in p.iter(W+"instrText")])



def _select(z,number, *, scheme=False, qualified=False):
    supplemental=isinstance(number,str) and number.startswith("S")
    if not re.fullmatch(r"S?[1-9][0-9]*",str(number)) or supplemental and (not qualified or scheme):
        raise ValueError("Select one ordinary main figure, or an explicitly bound whole Figure S number")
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
    if len(candidates)!=1 or (not scheme and _number(candidates[0],supplemental=supplemental)!=number):
        raise ValueError("Need one verified whole-Figure caption or SEQ Figure label; a subpanel or ambiguous label cannot authorize replacing the entire artwork")
    caption=candidates[0]
    from word_figure_label_style import require_label_style
    require_label_style(z,root,caption,number,scheme=scheme)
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
    if len(picture_neighbors)!=1 or (pr:=ordinary_inline_docpr(picture_neighbors[0])) is None:
        raise ValueError("Figure caption needs exactly one unambiguous adjacent ordinary inline raster picture")
    picture=picture_neighbors[0]
    other=picture.getprevious() if picture.getnext() is caption else picture.getnext()
    if other is not None and other.tag==W+"p" and (_caption_style(other) or
            any("seq figure" in str(v).casefold() for v in other.xpath(".//w:instrText/text()|.//w:fldSimple/@w:instr",namespaces={"w":W[1:-1]}))):
        raise ValueError("The picture is adjacent to another caption; use an explicit named-picture binding instead")
    selector={"name":pr.get("name")}
    if qualified:
        selector["drawing_id"]=word_drawing_id(pr.get("id"))
        if selector["drawing_id"] is None:raise ValueError("Captioned occurrence lacks a supported main-story drawing ID")
    owner,_,_,part=locate(z,selector)
    if owner!="word/document.xml" or not re.fullmatch(r"word/media/[^/]+\.(?:png|jpe?g)",part,re.I):
        raise ValueError("Target is not a supported embedded Word raster")
    ids={n.get(W+"name","").casefold() for n in caption.iter(W+"bookmarkStart")}
    if ids:
        _,_,_,bookmarks=_structure(root)
        if not ids<=bookmarks.keys() or not supplemental and any(r["target"].casefold() in ids and r["status"]!="found" for r in _objects(root)["references"]):
            raise ValueError("Ambiguous caption bookmark or stale REF cache; review the source first")
        from word_ref_audit import inspect_local_refs
        for ref in inspect_local_refs(root)["fields"]:
            if ref.get("bookmark", "").casefold() not in ids:
                continue
            status = ref["status"]
            # Cached "2" == bookmarked "2" does not establish that the
            # author's "Table 2" cites this Figure. Check the same evidence as
            # the read-only review, only for the selected caption's bookmarks.
            # Preserve the old main-story handling of contextual switches;
            # SI still requires a proven REF text or a locally bound PAGEREF.
            conflict = status in {"caption_kind_mismatch", "caption_series_mismatch", "caption_panel_mismatch"}
            allowed_si = status == "saved_text_matches" or (ref["field"] == "PAGEREF" and status == "local_target_cache_unverified")
            if conflict or ref.get("cache_review") or (supplemental and not allowed_si):
                raise ValueError(f"Figure {number}: {ref['field']} {ref['bookmark']} ({status}"
                                 f"{'; cache flagged for review' if ref.get('cache_review') else ''}); "
                                 "所选题注的引用与图号冲突或缓存待核；不刷新、不换图。")
    return {"figure":number,"drawing":selector["name"],**({"drawing_id":selector["drawing_id"]} if qualified else {}),
            "original_part":part,"original_image_sha256":sha256(z.read(part)).hexdigest(),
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


def bind(doc,image,number,pins,*,edit=None):
    from office_text import edit_text
    doc,image=Path(doc).resolve(),Path(image).resolve()
    if doc.suffix.lower()!=".docx" or image.suffix.lower() not in {".png",".jpg",".jpeg"}:
        raise ValueError("Supply exactly one saved DOCX and one PNG or JPEG")
    docbytes,new=doc.read_bytes(),image.read_bytes()
    dh,ih=sha256(docbytes).hexdigest(),sha256(new).hexdigest()
    if edit is None:edit={"figure":number}
    if not isinstance(edit,dict) or edit.keys()-{"figure","document_role","declared_names"} or edit.get("figure")!=number:
        raise ValueError("Inconsistent bound Word figure scope or label")
    role=edit.get("document_role")
    if role=="si" and not str(number).startswith("S"):raise ValueError("SI edits require an explicitly named S-series Figure")
    bound_doc,bound_image,companion=image_sources(pins,edit)
    if (bound_doc,bound_image)!=(doc,image):raise ValueError("Frozen target document does not match the requested role")
    expected={doc:dh,image:ih}
    if companion:
        expected[companion]=sha256(companion.read_bytes()).hexdigest()
        if expected[companion]==dh:raise ValueError("Same DOCX bytes cannot establish different main/SI identities")
    if pins!=expected:raise ValueError("Frozen manuscript, companion or image changed")
    with ZipFile(BytesIO(docbytes)) as z:
        _check_working_copy(z)
        who=_select(z,number,qualified=True)
    if ih==who["original_image_sha256"]:raise ValueError("Selected Word image already has these exact bytes; no image was changed")
    spec={"name":who["drawing"],"drawing_id":who["drawing_id"],"source":str(image),"expected_sha256":who["original_image_sha256"],"isolate":True}
    # The same low-level reader checks sharing, real image format and aspect ratio.
    edit_text(doc,{"images":[spec]})
    return dict(who,source_sha256=dh,replacement_sha256=ih,target_document=doc.name,document_scope=role or "provided",
                **({"unchanged_companion":{"file":companion.name,"sha256":expected[companion]}} if companion else {}))


def apply_bound(doc,image,target,number,pins,receipt,*,edit=None):
    from office_text import edit_text
    doc,image,target=map(Path,(doc,image,target))
    if target.suffix.lower()!=".docx" or target.exists() or target.is_symlink() or target.resolve() in pins:
        raise ValueError("Supply a new DOCX output; never overwrite the source or an earlier edit")
    now=bind(doc,image,number,pins,edit=edit)
    if now!=receipt:raise ValueError("Word Figure/image binding changed")
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent)as temp:
        root=Path(temp);snap=root/"source.docx";incoming=root/("image"+image.suffix.lower());stage=root/"result.docx"
        snap.write_bytes(doc.read_bytes());incoming.write_bytes(image.read_bytes())
        if sha256(snap.read_bytes()).hexdigest()!=now["source_sha256"] or sha256(incoming.read_bytes()).hexdigest()!=now["replacement_sha256"]:
            raise ValueError("Source changed while staging")
        selector={"name":now["drawing"],"drawing_id":now["drawing_id"]}
        edit_text(snap,{"images":[{**selector,"source":str(incoming),"expected_sha256":now["original_image_sha256"],"isolate":True}]},stage)
        with ZipFile(snap) as old, ZipFile(stage) as out:
            after=_select(out,number,qualified=True)
            if (after["drawing_id"]!=now["drawing_id"] or after["drawing"]!=now["drawing"] or after["original_image_sha256"]!=now["replacement_sha256"] or
                    after["caption_body_index"]!=now["caption_body_index"]):raise ValueError("Saved Figure binding mismatch")
            _,r1,b1,_=locate(old,selector); _,r2,b2,_=locate(out,selector)
            b2.set(R+"embed",b1.get(R+"embed"))
            if etree.tostring(r1,method="c14n")!=etree.tostring(r2,method="c14n"):
                raise ValueError("Text, drawing geometry or protected Word fields changed")
            names=set(old.namelist())|set(out.namelist())
            changed=sorted(n for n in names if n not in old.namelist()or n not in out.namelist()or old.read(n)!=out.read(n))
            allowed={"word/document.xml","word/_rels/document.xml.rels","docProps/core.xml","[Content_Types].xml","_rels/.rels",after["original_part"]}
            if not set(changed)<=allowed:raise ValueError("Unexpected non-target DOCX part changed")
        if any(sha256(p.read_bytes()).hexdigest()!=h for p,h in pins.items()):
            raise ValueError("Frozen source changed before publication")
        os.link(stage,target)
    return {**now,"new_part":after["original_part"],"changed_parts":changed,"image_occurrence_only":True,
            "completion":"One embedded raster occurrence updated; caption text, field codes/caches and frame geometry unchanged. No Word field refresh or desktop render."}
